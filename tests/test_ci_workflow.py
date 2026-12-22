"""Regression tests for CI workflow, zero-patch CMake, and MS-DOS configuration."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_ci_workflow_msdos_and_zero_patch_hygiene() -> None:
    """Verify CI workflow clones DOS Bento branch, uses hyphenated OS targets, and zero patches."""
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    awm_blocks = re.findall(
        r"repository:\s*SamuelMarks/auto-win-msvc\s+ref:\s*(\S+)",
        ci_text,
    )
    assert len(awm_blocks) >= 4
    assert all(ref == "master" for ref in awm_blocks)

    assert "apply_patches" not in ci_text
    assert "patches/" not in ci_text

    assert 'for ref_cand in "multi-os-qemu-aarch64" "dos" "main"; do' in ci_text
    assert 'if [ -f "$RUNNER_TEMP/bento/msdos-builder.sh" ]; then' in ci_text
    assert 'echo "BENTO_HEAD_SHA=${bento_sha}" >> "$GITHUB_ENV"' in ci_text

    assert '--os "msdos-${{ matrix.dos_version }}"' in ci_text
    assert "msdos:${{" not in ci_text

    assert "DOS_WATCOM_ROOT: ${{ runner.temp }}/watcom-cache" in ci_text
    assert "path: ${{ runner.temp }}/watcom-cache" in ci_text


def test_cmake_zero_patch_and_unpinned_auto_win_msvc() -> None:
    """Verify ``CMakeLists.txt`` uses unpinned ``auto-win-msvc`` at ``master`` and CST lowering."""
    cmake_text = (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")

    assert "GIT_REPOSITORY https://github.com/SamuelMarks/auto-win-msvc.git" in cmake_text
    assert re.search(r"GIT_TAG\s+master\b", cmake_text) is not None
    assert re.search(r"GIT_TAG\s+[0-9a-fA-F]{40}\b", cmake_text) is None
    assert "../auto-win-msvc/CMakeLists.txt" in cmake_text
    assert "FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC" in cmake_text

    assert "AutoWinMsvcTransform.cmake" in cmake_text
    assert "cmake/GenerateJqHeaders.cmake" in cmake_text
    assert "jq_generate_build_files(" in cmake_text
    assert "auto_win_msvc_transform_sources(" in cmake_text
    assert "TRANSFORM_HEADERS" in cmake_text
    assert "test_upstream_immutability" in cmake_text
    assert "scripts.verify_upstream_immutability" in cmake_text

    assert "generate_jq_headers" not in cmake_text
    assert "apply_patches" not in cmake_text
    assert "PATCH_COMMAND" not in cmake_text
    assert "string(REPLACE" not in cmake_text
    assert "string(REGEX REPLACE" not in cmake_text
    assert "JQ_DOS_COMPAT_SOURCES" not in cmake_text
    assert 'PASS_REGULAR_EXPRESSION "(^|[\\r\\n])12([\\r\\n]|$)"' in cmake_text
    assert 'PASS_REGULAR_EXPRESSION "(^|[\\r\\n])1793889045([\\r\\n]|$)"' in cmake_text
    assert 'FAIL_REGULAR_EXPRESSION "Errno::|Connection refused"' in cmake_text
    assert not (REPO_ROOT / "patches").exists()
    assert not (REPO_ROOT / "scripts" / "apply_patches.py").exists()
    assert not (REPO_ROOT / "scripts" / "generate_jq_headers.py").exists()


def test_precommit_config_forbids_patches() -> None:
    """Verify ``.pre-commit-config.yaml`` enforces zero-patch, I386 DOS arch, and immutability."""
    precommit_text = (REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")

    assert "id: forbid-patch-and-diff-files" in precommit_text
    assert "id: forbid-cmake-patch-commands" in precommit_text
    assert "scripts.verify_upstream_immutability --repo-root ." in precommit_text
    assert precommit_text.count("os.environ.setdefault('MSDOS_ARCHS', 'I386')") == 2


def test_dos_ctest_emulator_supports_unix_serial_sockets_and_vm_scoped_cache() -> None:
    """Verify ``jq_ctest_emulator.rb`` handles ``DOS_SERIAL_SOCKET``, port 0, and VM scoping."""
    emulator_text = (REPO_ROOT / "vagrant" / "dos" / "jq_ctest_emulator.rb").read_text(
        encoding="utf-8"
    )

    assert 'ENV["DOS_SERIAL_SOCKET"]' in emulator_text
    assert "cfg.transport     = :unix_socket" in emulator_text
    assert "cfg.serial_socket = serial_socket" in emulator_text
    assert "parsed_port.positive? ? parsed_port : default_port" in emulator_text
    assert "DOS_UPLOAD_CACHE_FILE" in emulator_text
    assert '".dos_guest_cache", vm_cache_key' in emulator_text
