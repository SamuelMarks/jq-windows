"""Regression tests for CI workflow, zero-patch CMake, and MS-DOS configuration."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CERTIFIED_AUTO_WIN_MSVC_SHA = "7c663269c7d511fc4a0f3e33bd6a20d6fde66a55"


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


def test_cmake_zero_patch_and_certified_auto_win_msvc() -> None:
    """Verify ``CMakeLists.txt`` pins certified ``auto-win-msvc`` and out-of-tree CST lowering."""
    cmake_text = (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")

    assert "GIT_REPOSITORY https://github.com/SamuelMarks/auto-win-msvc.git" in cmake_text
    assert re.search(rf"GIT_TAG\s+{CERTIFIED_AUTO_WIN_MSVC_SHA}\b", cmake_text) is not None
    assert "GIT_REMOTE_UPDATE_STRATEGY CHECKOUT" in cmake_text
    assert "../auto-win-msvc/CMakeLists.txt" in cmake_text
    assert "FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC" in cmake_text

    assert "AutoWinMsvcTransform.cmake" in cmake_text
    assert "auto_win_msvc_transform_sources(" in cmake_text
    assert "TRANSFORM_HEADERS" in cmake_text
    assert "test_upstream_immutability" in cmake_text
    assert "scripts.verify_upstream_immutability" in cmake_text

    assert "apply_patches" not in cmake_text
    assert "PATCH_COMMAND" not in cmake_text
    assert "JQ_DOS_COMPAT_SOURCES" not in cmake_text
    assert not (REPO_ROOT / "patches").exists()
    assert not (REPO_ROOT / "scripts" / "apply_patches.py").exists()


def test_precommit_config_forbids_patches() -> None:
    """Verify ``.pre-commit-config.yaml`` enforces zero-patch and CMake immutability hooks."""
    precommit_text = (REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")

    assert "id: forbid-patch-and-diff-files" in precommit_text
    assert "id: forbid-cmake-patch-commands" in precommit_text
    assert "scripts.verify_upstream_immutability --repo-root ." in precommit_text
