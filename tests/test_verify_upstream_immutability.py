"""Unit tests for ``scripts.verify_upstream_immutability``."""

from __future__ import annotations

import io
import runpy
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from scripts.errors import ErrorCode, UpstreamImmutabilityError
from scripts.verify_upstream_immutability import (
    _normalize_tar_path,
    _strip_common_top_dir,
    clean_git_env,
    compute_directory_hashes,
    compute_tar_archive_hashes,
    main,
    parse_args,
    verify_git_clean,
    verify_repo_zero_patch_policy,
    verify_source_immutability,
    write_source_manifest,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _add_tar_bytes(tar: tarfile.TarFile, name: str, payload: bytes) -> None:
    """Add an in-memory regular file entry to ``tar``.

    Args:
        tar: Open writable ``TarFile`` handle.
        name: Member path inside archive.
        payload: Raw file byte contents.
    """
    info = tarfile.TarInfo(name=name)
    info.size = len(payload)
    tar.addfile(info, io.BytesIO(payload))


def test_clean_git_env_and_path_helpers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Git environment sanitization and tar path normalization helpers.

    Args:
        tmp_path: Pytest temporary directory fixture.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setenv("GIT_DIR", "/fake/git/dir")
    monkeypatch.setenv("GIT_INDEX_FILE", "/fake/index")
    env = clean_git_env(tmp_path / "sub")
    assert "GIT_DIR" not in env
    assert "GIT_INDEX_FILE" not in env
    assert env["GIT_CEILING_DIRECTORIES"] == str(tmp_path.resolve())

    assert _normalize_tar_path("././jq-1.8.2\\src/main.c") == "jq-1.8.2/src/main.c"
    assert _normalize_tar_path("./") == ""
    assert _strip_common_top_dir([]) == ""
    assert _strip_common_top_dir(["flat.c", "src/main.c"]) == ""
    assert _strip_common_top_dir(["a/x.c", "b/y.c"]) == ""
    assert _strip_common_top_dir(["jq-1.8.2/src/a.c", "jq-1.8.2/README"]) == "jq-1.8.2/"


def test_directory_and_tar_hashing_with_symlinks_and_hardlinks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify directory and tar hashing across files, symlinks, hardlinks, and errors.

    Args:
        tmp_path: Pytest temporary directory fixture.
        monkeypatch: Pytest monkeypatch fixture.
    """
    with pytest.raises(UpstreamImmutabilityError) as missing_dir_exc:
        compute_directory_hashes(tmp_path / "nonexistent")
    assert missing_dir_exc.value.code == ErrorCode.UPSTREAM_DIR_NOT_FOUND

    with pytest.raises(UpstreamImmutabilityError) as missing_tar_exc:
        compute_tar_archive_hashes(tmp_path / "missing.tar.gz")
    assert missing_tar_exc.value.code == ErrorCode.UPSTREAM_ARCHIVE_NOT_FOUND

    src_dir = tmp_path / "jq_src"
    (src_dir / "src").mkdir(parents=True)
    (src_dir / "real_dir").mkdir()
    (src_dir / "real_dir" / "nested.txt").write_bytes(b"nested")
    (src_dir / "src" / "main.c").write_bytes(b"int main(void) { return 0; }\n")
    (src_dir / "src" / "copy.c").write_bytes(b"int main(void) { return 0; }\n")
    (src_dir / "src" / "link.c").symlink_to("main.c")
    (src_dir / "dir_link").symlink_to("real_dir")

    dir_hashes = compute_directory_hashes(src_dir)
    assert "src/main.c" in dir_hashes
    assert "src/link.c" in dir_hashes
    assert "dir_link" in dir_hashes
    assert dir_hashes["src/main.c"] == dir_hashes["src/copy.c"]

    archive_prefixed = tmp_path / "jq-1.8.2.tar.gz"
    with tarfile.open(archive_prefixed, "w:gz") as tar:
        root_dir_info = tarfile.TarInfo(name="./")
        root_dir_info.type = tarfile.DIRTYPE
        tar.addfile(root_dir_info)

        sub_dir_info = tarfile.TarInfo(name="jq-1.8.2/src")
        sub_dir_info.type = tarfile.DIRTYPE
        tar.addfile(sub_dir_info)

        _add_tar_bytes(tar, "jq-1.8.2/real_dir/nested.txt", b"nested")
        _add_tar_bytes(tar, "jq-1.8.2/src/main.c", b"int main(void) { return 0; }\n")

        hardlink_ok = tarfile.TarInfo(name="jq-1.8.2/src/copy.c")
        hardlink_ok.type = tarfile.LNKTYPE
        hardlink_ok.linkname = "jq-1.8.2/src/main.c"
        tar.addfile(hardlink_ok)

        hardlink_dangling = tarfile.TarInfo(name="jq-1.8.2/src/dangling_hard.c")
        hardlink_dangling.type = tarfile.LNKTYPE
        hardlink_dangling.linkname = "jq-1.8.2/src/missing_target.c"
        tar.addfile(hardlink_dangling)

        sym_file = tarfile.TarInfo(name="jq-1.8.2/src/link.c")
        sym_file.type = tarfile.SYMTYPE
        sym_file.linkname = "main.c"
        tar.addfile(sym_file)

        sym_dir = tarfile.TarInfo(name="jq-1.8.2/dir_link")
        sym_dir.type = tarfile.SYMTYPE
        sym_dir.linkname = "real_dir"
        tar.addfile(sym_dir)

    tar_hashes = compute_tar_archive_hashes(archive_prefixed)
    assert tar_hashes == dir_hashes

    # Flat archive without common top-level directory and extractfile returning None
    archive_flat = tmp_path / "flat.tar"
    with tarfile.open(archive_flat, "w") as tar:
        _add_tar_bytes(tar, "alpha.c", b"alpha")
        _add_tar_bytes(tar, "beta.c", b"beta")

    flat_hashes = compute_tar_archive_hashes(archive_flat)
    assert set(flat_hashes.keys()) == {"alpha.c", "beta.c"}

    orig_open = tarfile.open

    class _NullExtractTar:
        """Context-manager wrapper returning ``None`` from ``extractfile``."""

        def __init__(self, inner: tarfile.TarFile) -> None:
            """Store underlying ``TarFile`` handle.

            Args:
                inner: Wrapped ``TarFile`` object.
            """
            self._inner = inner

        def __enter__(self) -> _NullExtractTar:
            """Enter context manager.

            Returns:
                Self instance.
            """
            return self

        def __exit__(self, *_exc: object) -> None:
            """Close wrapped ``TarFile`` on context exit."""
            self._inner.close()

        def getmembers(self) -> list[tarfile.TarInfo]:
            """Delegate ``getmembers`` to wrapped ``TarFile``.

            Returns:
                Archive member list.
            """
            return self._inner.getmembers()

        def extractfile(self, _member: tarfile.TarInfo) -> io.BufferedReader | None:
            """Return ``None`` to exercise the ``extracted is None`` guard.

            Returns:
                Always ``None``.
            """
            return None

    monkeypatch.setattr(
        tarfile,
        "open",
        lambda p, m="r:*": _NullExtractTar(orig_open(p, m)),
    )
    assert compute_tar_archive_hashes(archive_flat) == {}
    monkeypatch.setattr(tarfile, "open", orig_open)

    # Forbidden artifact inside upstream source directory
    bad_orig = src_dir / "src" / "main.c.orig"
    bad_orig.write_text("leftover", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError) as patch_art_exc:
        compute_directory_hashes(src_dir)
    assert patch_art_exc.value.code == ErrorCode.FORBIDDEN_PATCH_ARTIFACT
    bad_orig.unlink()


def test_git_clean_manifest_and_mismatch_detection(tmp_path: Path) -> None:
    """Verify Git status verification, manifest round-trip, and SHA-256 mismatch diagnostics.

    Args:
        tmp_path: Pytest temporary directory fixture.
    """
    src_dir = tmp_path / "git_jq"
    (src_dir / "src").mkdir(parents=True)
    main_c = src_dir / "src" / "main.c"
    main_c.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    # Non-git directory passes verify_git_clean immediately
    verify_git_clean(src_dir)

    archive = tmp_path / "jq.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        _add_tar_bytes(tar, "jq-1.8.2/src/main.c", main_c.read_bytes())

    manifest = tmp_path / "manifests" / "jq_manifest.json"
    written = write_source_manifest(src_dir, manifest, archive_path=archive)
    assert "src/main.c" in written
    assert manifest.is_file()

    verified = verify_source_immutability(src_dir, archive_path=archive, manifest_path=manifest)
    assert verified == written

    # Missing manifest raises UPSTREAM_MANIFEST_NOT_FOUND
    with pytest.raises(UpstreamImmutabilityError) as no_man_exc:
        verify_source_immutability(src_dir, manifest_path=tmp_path / "absent.json")
    assert no_man_exc.value.code == ErrorCode.UPSTREAM_MANIFEST_NOT_FOUND

    # 1. Modified file mismatch
    main_c.write_text("int main(void) { return 42; }\n", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="modified=") as mod_exc:
        verify_source_immutability(src_dir, manifest_path=manifest)
    assert mod_exc.value.code == ErrorCode.UPSTREAM_SHA256_MISMATCH
    main_c.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    # 2. Extra untracked file mismatch
    extra_c = src_dir / "src" / "extra.c"
    extra_c.write_text("int x;\n", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="untracked=") as ext_exc:
        verify_source_immutability(src_dir, manifest_path=manifest)
    assert ext_exc.value.code == ErrorCode.UPSTREAM_SHA256_MISMATCH
    extra_c.unlink()

    # 3. Missing file mismatch
    main_c.unlink()
    with pytest.raises(UpstreamImmutabilityError, match="missing=") as mis_exc:
        verify_source_immutability(src_dir, manifest_path=manifest)
    assert mis_exc.value.code == ErrorCode.UPSTREAM_SHA256_MISMATCH
    main_c.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    # Initialize real Git repo and test clean, dirty, and broken .git states
    env = clean_git_env(src_dir)
    subprocess.run(["git", "-C", str(src_dir), "init", "-q"], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(src_dir), "config", "user.email", "t@example.com"],
        check=True,
        env=env,
    )
    subprocess.run(
        ["git", "-C", str(src_dir), "config", "user.name", "Tester"],
        check=True,
        env=env,
    )
    subprocess.run(["git", "-C", str(src_dir), "add", "."], check=True, env=env)
    subprocess.run(["git", "-C", str(src_dir), "commit", "-q", "-m", "init"], check=True, env=env)

    verify_git_clean(src_dir)

    untracked = src_dir / "dirty.txt"
    untracked.write_text("dirty", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="modified or untracked") as dirty_exc:
        verify_git_clean(src_dir)
    assert dirty_exc.value.code == ErrorCode.UPSTREAM_GIT_DIRTY
    untracked.unlink()

    # Corrupt .git pointer file triggers git status returncode != 0
    broken_dir = tmp_path / "broken_git"
    broken_dir.mkdir()
    (broken_dir / ".git").write_text("gitdir: /nonexistent/gitdir/path\n", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="git status failed") as fail_exc:
        verify_git_clean(broken_dir)
    assert fail_exc.value.code == ErrorCode.UPSTREAM_GIT_DIRTY


def test_verify_repo_zero_patch_policy_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify repository zero-patch policy checks and CLI entry points.

    Args:
        tmp_path: Pytest temporary directory fixture.
        capsys: Pytest stdout/stderr capture fixture.
    """
    # Real jq-windows repository passes zero-patch policy
    verify_repo_zero_patch_policy(REPO_ROOT)

    with pytest.raises(UpstreamImmutabilityError) as no_repo_exc:
        verify_repo_zero_patch_policy(tmp_path / "missing_repo")
    assert no_repo_exc.value.code == ErrorCode.UPSTREAM_DIR_NOT_FOUND

    fake_repo = tmp_path / "repo"
    (fake_repo / "scripts").mkdir(parents=True)
    (fake_repo / "build_ignored").mkdir()
    # Patch inside build_* directory must be ignored
    (fake_repo / "build_ignored" / "ignored.patch").write_text("ignored", encoding="utf-8")
    (fake_repo / "README.md").write_text("# Clean\n", encoding="utf-8")
    (fake_repo / "CMakeLists.txt").write_text("project(clean C)\n", encoding="utf-8")
    verify_repo_zero_patch_policy(fake_repo)

    # 1. patches/ directory rejected
    (fake_repo / "patches").mkdir()
    with pytest.raises(UpstreamImmutabilityError, match="patches/ directory"):
        verify_repo_zero_patch_policy(fake_repo)
    (fake_repo / "patches").rmdir()

    # 2. scripts/apply_patches.py rejected
    legacy_script = fake_repo / "scripts" / "apply_patches.py"
    legacy_script.write_text("# forbidden\n", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="apply_patches.py"):
        verify_repo_zero_patch_policy(fake_repo)
    legacy_script.unlink()

    # 3. *.patch or *.diff file rejected
    stray_diff = fake_repo / "fix.diff"
    stray_diff.write_text("--- a\n+++ b\n", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="fix.diff"):
        verify_repo_zero_patch_policy(fake_repo)
    stray_diff.unlink()

    # 4. PATCH_COMMAND, apply_patches, or string(REPLACE in CMakeLists.txt / *.cmake rejected
    helper_cmake = fake_repo / "helper.cmake"
    helper_cmake.write_text("ExternalProject_Add(foo PATCH_COMMAND git apply)\n", encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match="PATCH_COMMAND"):
        verify_repo_zero_patch_policy(fake_repo)
    helper_cmake.write_text('string(REPLACE "a" "b" out "${in}")\n', encoding="utf-8")
    with pytest.raises(UpstreamImmutabilityError, match=r"string\(REPLACE"):
        verify_repo_zero_patch_policy(fake_repo)
    helper_cmake.unlink()

    # CLI argument parsing and execution branches
    parsed = parse_args(["--repo-root", str(fake_repo)])
    assert parsed.repo_root == fake_repo

    assert main([]) == 1
    assert "At least one of --source-dir or --repo-root" in capsys.readouterr().err

    assert main(["--repo-root", str(fake_repo)]) == 0

    src_tree = tmp_path / "src_tree"
    src_tree.mkdir()
    (src_tree / "builtin.jq").write_text("def id: .;\n", encoding="utf-8")
    man_out = tmp_path / "man.json"

    assert main(["--source-dir", str(src_tree), "--write-manifest", str(man_out)]) == 0
    assert man_out.is_file()
    assert main(["--source-dir", str(src_tree), "--manifest", str(man_out)]) == 0
    assert main(["--source-dir", str(src_tree)]) == 0

    old_argv = sys.argv
    sys.argv = ["verify_upstream_immutability.py"]
    try:
        script_path = REPO_ROOT / "scripts" / "verify_upstream_immutability.py"
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_path(str(script_path), run_name="__main__")
        assert exc_info.value.code == 1
    finally:
        sys.argv = old_argv
    capsys.readouterr()
