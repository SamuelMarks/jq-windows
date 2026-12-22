#!/usr/bin/env python3
"""Verify upstream ``jq`` source immutability and zero-patch repository hygiene.

Asserts that ``${JQ_SOURCE_DIR}`` contains zero modified, missing, or untracked
files (via ``git status --porcelain`` when ``.git`` exists and/or deterministic
SHA-256 verification against the upstream ``.tar.gz`` archive and configure-time
manifest), and enforces that ``jq-windows`` contains zero ``*.patch`` / ``*.diff``
files and zero ``apply_patches`` / ``PATCH_COMMAND`` directives in CMake files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from scripts.errors import ErrorCode, UpstreamImmutabilityError

FORBIDDEN_UPSTREAM_SUFFIXES = (".patch", ".diff", ".orig", ".rej")
FORBIDDEN_UPSTREAM_NAMES = ("jq_patches.stamp",)
FORBIDDEN_CMAKE_PATTERNS = (
    re.compile(r"\bapply_patches\b"),
    re.compile(r"\bPATCH_COMMAND\b"),
    re.compile(r"\bstring\s*\(\s*(?:REGEX\s+)?REPLACE\b", re.IGNORECASE),
)
IGNORED_REPO_DIR_PREFIXES = (
    ".git",
    "build",
    "_CPack_Packages",
    ".vagrant",
    ".watcom",
    ".dos_watcom_matrix",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".vscode",
    ".idea",
    "auto-win-msvc",
)


def clean_git_env(target_dir: Path) -> dict[str, str]:
    """Return a sanitized ``os.environ`` copy safe for isolated ``git -C`` checks.

    Args:
        target_dir: Directory being inspected with ``git -C``.

    Returns:
        Environment dictionary without parent ``GIT_*`` variables and with
        ``GIT_CEILING_DIRECTORIES`` pinned to ``target_dir``'s parent.
    """
    env = {key: val for key, val in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(target_dir.resolve().parent)
    return env


def _normalize_tar_path(raw_name: str) -> str:
    """Normalize a tar member path by stripping leading ``./`` and ``/`` segments.

    Args:
        raw_name: Raw tar member path string.

    Returns:
        Normalized POSIX-style relative path string.
    """
    cleaned = "/".join(raw_name.split("\\"))
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    return "" if cleaned == "." else cleaned


def _strip_common_top_dir(entries: Sequence[str]) -> str:
    """Determine the common single top-level directory prefix in a tar archive.

    Args:
        entries: Normalized file/symlink member paths in the archive.

    Returns:
        Top-level prefix ending with ``"/"`` if all entries share one directory,
        otherwise ``""``.
    """
    if not entries:
        return ""
    first_parts = [entry.split("/", 1)[0] for entry in entries if "/" in entry]
    if len(first_parts) != len(entries):
        return ""
    unique_roots = set(first_parts)
    if len(unique_roots) == 1:
        root = next(iter(unique_roots))
        return f"{root}/"
    return ""


def compute_directory_hashes(source_dir: Path) -> dict[str, str]:
    """Compute SHA-256 digests for every file and symlink under ``source_dir``.

    Args:
        source_dir: Upstream source directory to hash recursively.

    Returns:
        Sorted mapping of relative POSIX file paths to SHA-256 hex digests.

    Raises:
        UpstreamImmutabilityError: If ``source_dir`` is missing or contains
            forbidden patch artifacts (``*.patch``, ``*.diff``, ``*.orig``,
            ``*.rej``, ``jq_patches.stamp``).
    """
    if not source_dir.is_dir():
        raise UpstreamImmutabilityError(
            ErrorCode.UPSTREAM_DIR_NOT_FOUND,
            f"Upstream source directory not found: {source_dir}",
        )

    hashes: dict[str, str] = {}
    for root, dirs, files in os.walk(source_dir, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        root_path = Path(root)
        for dname in list(dirs):
            dpath = root_path / dname
            if dpath.is_symlink():
                rel_symlink_dir = dpath.relative_to(source_dir).as_posix()
                link_target = os.readlink(dpath)
                hashes[rel_symlink_dir] = hashlib.sha256(
                    f"symlink:{link_target}".encode()
                ).hexdigest()
                dirs.remove(dname)

        for fname in sorted(files):
            fpath = root_path / fname
            rel_posix = fpath.relative_to(source_dir).as_posix()
            lower_name = fname.lower()
            if lower_name.endswith(FORBIDDEN_UPSTREAM_SUFFIXES) or (
                fname in FORBIDDEN_UPSTREAM_NAMES
            ):
                raise UpstreamImmutabilityError(
                    ErrorCode.FORBIDDEN_PATCH_ARTIFACT,
                    f"Forbidden patch artifact found in upstream tree: {rel_posix}",
                )
            if fpath.is_symlink():
                link_target = os.readlink(fpath)
                hashes[rel_posix] = hashlib.sha256(f"symlink:{link_target}".encode()).hexdigest()
            else:
                digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
                hashes[rel_posix] = digest

    return dict(sorted(hashes.items()))


def compute_tar_archive_hashes(archive_path: Path) -> dict[str, str]:
    """Compute expected SHA-256 digests directly from an upstream tar archive.

    Args:
        archive_path: Path to upstream ``.tar.gz`` / ``.tar`` archive.

    Returns:
        Sorted mapping of stripped relative POSIX paths to SHA-256 hex digests.

    Raises:
        UpstreamImmutabilityError: If ``archive_path`` does not exist.
    """
    if not archive_path.is_file():
        raise UpstreamImmutabilityError(
            ErrorCode.UPSTREAM_ARCHIVE_NOT_FOUND,
            f"Upstream archive not found: {archive_path}",
        )

    raw_hashes: dict[str, str] = {}
    hardlinks: list[tuple[str, str]] = []

    with tarfile.open(archive_path, "r:*") as tar:
        for member in tar.getmembers():
            norm_name = _normalize_tar_path(member.name)
            if not norm_name:
                continue
            if member.issym():
                raw_hashes[norm_name] = hashlib.sha256(
                    f"symlink:{member.linkname}".encode()
                ).hexdigest()
            elif member.islnk():
                hardlinks.append((norm_name, _normalize_tar_path(member.linkname)))
            elif member.isfile():
                extracted = tar.extractfile(member)
                if extracted is not None:
                    raw_hashes[norm_name] = hashlib.sha256(extracted.read()).hexdigest()

    for link_src, link_dst in hardlinks:
        if link_dst in raw_hashes:
            raw_hashes[link_src] = raw_hashes[link_dst]

    prefix = _strip_common_top_dir(list(raw_hashes.keys()))
    prefix_len = len(prefix)
    stripped = {
        (key[prefix_len:] if prefix and key.startswith(prefix) else key): val
        for key, val in raw_hashes.items()
    }
    return dict(sorted(stripped.items()))


def verify_git_clean(source_dir: Path) -> None:
    """Verify ``git status --porcelain`` is empty when ``source_dir`` has ``.git``.

    Args:
        source_dir: Upstream source directory to inspect.

    Raises:
        UpstreamImmutabilityError: If ``git status --porcelain`` fails or reports
            modified/untracked files.
    """
    if not (source_dir / ".git").exists():
        return

    res = subprocess.run(
        ["git", "-C", str(source_dir), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
        check=False,
        env=clean_git_env(source_dir),
    )
    if res.returncode != 0:
        raise UpstreamImmutabilityError(
            ErrorCode.UPSTREAM_GIT_DIRTY,
            f"git status failed in {source_dir}: {res.stderr.strip()}",
        )
    dirty = res.stdout.strip()
    if dirty:
        raise UpstreamImmutabilityError(
            ErrorCode.UPSTREAM_GIT_DIRTY,
            f"Upstream git tree {source_dir} has modified or untracked files: {dirty}",
        )


def _compare_hash_maps(
    actual: Mapping[str, str],
    expected: Mapping[str, str],
    reference_label: str,
) -> None:
    """Assert two ``{rel_path: sha256}`` mappings match identically.

    Args:
        actual: Computed SHA-256 map from ``source_dir``.
        expected: Reference SHA-256 map from archive or manifest.
        reference_label: Human-readable label of the reference source.

    Raises:
        UpstreamImmutabilityError: If any file is missing, extra/untracked, or modified.
    """
    actual_keys = set(actual.keys())
    expected_keys = set(expected.keys())

    missing = sorted(expected_keys - actual_keys)
    extra = sorted(actual_keys - expected_keys)
    modified = sorted(k for k in (actual_keys & expected_keys) if actual[k] != expected[k])

    if missing or extra or modified:
        details: list[str] = []
        if modified:
            details.append(f"modified={modified[:5]}")
        if extra:
            details.append(f"untracked={extra[:5]}")
        if missing:
            details.append(f"missing={missing[:5]}")
        summary = ", ".join(details)
        raise UpstreamImmutabilityError(
            ErrorCode.UPSTREAM_SHA256_MISMATCH,
            f"Upstream source tree differs from {reference_label} ({summary})",
        )


def verify_source_immutability(
    source_dir: Path,
    archive_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, str]:
    """Verify that ``source_dir`` is completely unmodified and clean.

    Args:
        source_dir: Path to upstream ``jq`` source directory.
        archive_path: Optional upstream ``.tar.gz`` archive for SHA-256 verification.
        manifest_path: Optional JSON SHA-256 manifest recorded at configure time.

    Returns:
        Verified ``{rel_path: sha256}`` dictionary for ``source_dir``.

    Raises:
        UpstreamImmutabilityError: If ``source_dir`` is missing, dirty in Git,
            contains patch artifacts, or mismatches ``archive_path`` / ``manifest_path``.
    """
    actual_hashes = compute_directory_hashes(source_dir)
    verify_git_clean(source_dir)

    if archive_path is not None:
        archive_hashes = compute_tar_archive_hashes(archive_path)
        _compare_hash_maps(actual_hashes, archive_hashes, f"archive {archive_path.name}")

    if manifest_path is not None:
        if not manifest_path.is_file():
            raise UpstreamImmutabilityError(
                ErrorCode.UPSTREAM_MANIFEST_NOT_FOUND,
                f"Upstream manifest not found: {manifest_path}",
            )
        raw_loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_hashes: dict[str, str] = {str(k): str(v) for k, v in raw_loaded.items()}
        _compare_hash_maps(actual_hashes, manifest_hashes, f"manifest {manifest_path.name}")

    return actual_hashes


def write_source_manifest(
    source_dir: Path,
    manifest_path: Path,
    archive_path: Path | None = None,
) -> dict[str, str]:
    """Verify ``source_dir`` and write its SHA-256 manifest JSON to ``manifest_path``.

    Args:
        source_dir: Path to upstream ``jq`` source directory.
        manifest_path: Destination JSON file path for the SHA-256 manifest.
        archive_path: Optional upstream ``.tar.gz`` archive to validate against first.

    Returns:
        Verified ``{rel_path: sha256}`` dictionary written to ``manifest_path``.
    """
    hashes = verify_source_immutability(source_dir, archive_path=archive_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(hashes, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return hashes


def _is_ignored_repo_dir(dirname: str) -> bool:
    """Check whether a directory name should be skipped during repo hygiene scans.

    Args:
        dirname: Directory basename to test.

    Returns:
        ``True`` if ``dirname`` is a build/cache/VCS directory, ``False`` otherwise.
    """
    return any(
        dirname == prefix or (prefix == "build" and dirname.startswith("build"))
        for prefix in IGNORED_REPO_DIR_PREFIXES
    )


def verify_repo_zero_patch_policy(repo_root: Path) -> None:
    """Enforce zero ``.patch``/``.diff`` files and zero CMake patch directives in ``repo_root``.

    Args:
        repo_root: Root directory of ``jq-windows``.

    Raises:
        UpstreamImmutabilityError: If ``repo_root`` does not exist or violates the
            zero-patch policy.
    """
    if not repo_root.is_dir():
        raise UpstreamImmutabilityError(
            ErrorCode.UPSTREAM_DIR_NOT_FOUND,
            f"Repository root directory not found: {repo_root}",
        )

    if (repo_root / "patches").exists():
        raise UpstreamImmutabilityError(
            ErrorCode.FORBIDDEN_PATCH_ARTIFACT,
            f"Forbidden patches/ directory exists in {repo_root}",
        )

    if (repo_root / "scripts" / "apply_patches.py").exists():
        raise UpstreamImmutabilityError(
            ErrorCode.FORBIDDEN_PATCH_ARTIFACT,
            f"Forbidden scripts/apply_patches.py exists in {repo_root}",
        )

    for root, dirs, files in os.walk(repo_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not _is_ignored_repo_dir(d))
        root_path = Path(root)
        for fname in sorted(files):
            fpath = root_path / fname
            rel_posix = fpath.relative_to(repo_root).as_posix()
            lower_name = fname.lower()
            if lower_name.endswith((".patch", ".diff")):
                raise UpstreamImmutabilityError(
                    ErrorCode.FORBIDDEN_PATCH_ARTIFACT,
                    f"Forbidden patch/diff file in repository: {rel_posix}",
                )
            if fname == "CMakeLists.txt" or lower_name.endswith(".cmake"):
                cmake_text = fpath.read_text(encoding="utf-8")
                for pattern in FORBIDDEN_CMAKE_PATTERNS:
                    match = pattern.search(cmake_text)
                    if match is not None:
                        raise UpstreamImmutabilityError(
                            ErrorCode.FORBIDDEN_PATCH_ARTIFACT,
                            f"Forbidden '{match.group(0)}' directive in {rel_posix}",
                        )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments for ``verify_upstream_immutability``.

    Args:
        argv: Optional CLI argument list.

    Returns:
        Parsed ``argparse.Namespace``.
    """
    parser = argparse.ArgumentParser(
        description="Verify upstream jq source immutability and zero-patch repository policy."
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="Path to upstream jq source directory (${JQ_SOURCE_DIR}).",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        default=None,
        help="Optional upstream jq .tar.gz archive for SHA-256 verification.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional SHA-256 JSON manifest to verify --source-dir against.",
    )
    parser.add_argument(
        "--write-manifest",
        type=Path,
        default=None,
        help="Optional destination JSON path to write verified SHA-256 manifest.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Optional jq-windows repository root to check for zero-patch hygiene.",
    )
    return parser.parse_args(argv)


def _validate_cli_args(args: argparse.Namespace) -> None:
    """Validate that required CLI action arguments were supplied.

    Args:
        args: Parsed CLI argument namespace.

    Raises:
        UpstreamImmutabilityError: If neither ``--source-dir`` nor ``--repo-root``
            was supplied.
    """
    if args.source_dir is None and args.repo_root is None:
        raise UpstreamImmutabilityError(
            ErrorCode.INVALID_CLI_ARGUMENTS,
            "At least one of --source-dir or --repo-root must be provided.",
        )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``verify_upstream_immutability`` CLI entry point.

    Args:
        argv: Optional sequence of CLI arguments.

    Returns:
        Exit status code (``0`` on success, ``1`` on failure).
    """
    args = parse_args(argv)
    try:
        _validate_cli_args(args)

        if args.repo_root is not None:
            verify_repo_zero_patch_policy(args.repo_root.resolve())

        if args.source_dir is not None:
            resolved_src = args.source_dir.resolve()
            if args.write_manifest is not None:
                write_source_manifest(
                    resolved_src,
                    args.write_manifest.resolve(),
                    archive_path=args.archive.resolve() if args.archive is not None else None,
                )
            if args.manifest is not None or args.write_manifest is None:
                verify_source_immutability(
                    resolved_src,
                    archive_path=args.archive.resolve() if args.archive is not None else None,
                    manifest_path=args.manifest.resolve() if args.manifest is not None else None,
                )
    except UpstreamImmutabilityError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
