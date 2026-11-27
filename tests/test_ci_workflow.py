"""Regression tests for CI workflow and CMake ``auto-win-msvc`` / MS-DOS configuration."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_ci_workflow_msdos_and_unpinned_auto_win_msvc() -> None:
    """Verify CI workflow clones DOS Bento branch, uses hyphenated OS targets, and unpins master."""
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    # Every auto-win-msvc checkout in CI must track unpinned master
    awm_blocks = re.findall(
        r"repository:\s*SamuelMarks/auto-win-msvc\s+ref:\s*(\S+)",
        ci_text,
    )
    assert len(awm_blocks) >= 4
    assert all(ref == "master" for ref in awm_blocks)

    # SamuelMarks/bento must resolve a branch containing msdos-builder.sh
    assert 'for ref_cand in "multi-os-qemu-aarch64" "dos" "main"; do' in ci_text
    assert 'if [ -f "$RUNNER_TEMP/bento/msdos-builder.sh" ]; then' in ci_text
    assert 'echo "BENTO_HEAD_SHA=${bento_sha}" >> "$GITHUB_ENV"' in ci_text

    # run_dos_watcom_matrix.sh requires hyphenated msdos-<ver>, never colon msdos:<ver>
    assert '--os "msdos-${{ matrix.dos_version }}"' in ci_text
    assert "msdos:${{" not in ci_text

    # OpenWatcom cache path must match DOS_WATCOM_ROOT
    assert "DOS_WATCOM_ROOT: ${{ runner.temp }}/watcom-cache" in ci_text
    assert "path: ${{ runner.temp }}/watcom-cache" in ci_text


def test_cmake_tracks_unpinned_auto_win_msvc_master() -> None:
    """Verify ``CMakeLists.txt`` tracks unpinned ``auto-win-msvc`` ``master`` with clean updates."""
    cmake_text = (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")

    assert "GIT_REPOSITORY https://github.com/SamuelMarks/auto-win-msvc.git" in cmake_text
    assert re.search(r"GIT_TAG\s+master\b", cmake_text) is not None
    assert "GIT_REMOTE_UPDATE_STRATEGY CHECKOUT" in cmake_text
