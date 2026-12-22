"""Unit tests for pure-CMake header generation in ``cmake/GenerateJqHeaders.cmake``."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATE_CMAKE = REPO_ROOT / "cmake" / "GenerateJqHeaders.cmake"


def _run_cmake_script(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Invoke ``cmake`` with ``args`` and return the completed subprocess result.

    Args:
        args: Command-line arguments forwarded after ``cmake``.

    Returns:
        Completed ``subprocess.CompletedProcess`` with captured ``stdout`` and ``stderr``.
    """
    return subprocess.run(
        ["cmake", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cmake_script_mode_generates_all_headers_and_hex_chunks(tmp_path: Path) -> None:
    """Verify ``cmake -P GenerateJqHeaders.cmake`` emits headers, hex lines, and empty output.

    Args:
        tmp_path: Pytest temporary directory fixture.
    """
    nl = chr(10)
    builtin_abc = tmp_path / "builtin.jq"
    builtin_abc.write_bytes(b"ABC")
    out_abc = tmp_path / "out_abc"

    res_abc = _run_cmake_script(
        [
            f"-DJQ_BUILTIN_JQ={builtin_abc.as_posix()}",
            f"-DJQ_OUT_DIR={out_abc.as_posix()}",
            "-DJQ_BYTES_PER_LINE=2",
            "-P",
            GENERATE_CMAKE.as_posix(),
        ]
    )
    assert res_abc.returncode == 0, res_abc.stderr

    for rel in (
        "version.h",
        "src/version.h",
        "config.h",
        "config_opts.inc",
        "src/config_opts.inc",
        "builtin.inc",
        "src/builtin.inc",
    ):
        assert (out_abc / rel).is_file()

    expected_inc = f"0x41, 0x42,{nl}0x43,{nl}"
    assert (out_abc / "builtin.inc").read_text(encoding="utf-8") == expected_inc
    assert (out_abc / "src" / "builtin.inc").read_text(encoding="utf-8") == expected_inc
    assert (out_abc / "version.h").read_text(encoding="utf-8") == f'#define JQ_VERSION "1.8.2"{nl}'
    assert (out_abc / "config_opts.inc").read_text(encoding="utf-8") == (
        f'#define JQ_CONFIG "--with-oniguruma=builtin"{nl}'
    )

    config_h = (out_abc / "config.h").read_text(encoding="utf-8")
    assert "#undef HAVE_MEMMEM" in config_h
    assert "#define HAVE_TIMEGM 1" in config_h
    assert f"#ifndef __WATCOMC__{nl}#define HAVE_ISATTY 1{nl}#endif" in config_h
    assert "#if defined(_MSC_VER)" in config_h
    assert "#define WIN32_LEAN_AND_MEAN" in config_h
    assert "#include <winsock2.h>" in config_h
    assert config_h.index("#include <winsock2.h>") < config_h.index("#undef WIN32")

    # Empty builtin.jq and custom JQ_VERSION
    builtin_empty = tmp_path / "empty.jq"
    builtin_empty.write_bytes(b"")
    out_empty = tmp_path / "out_empty"
    res_empty = _run_cmake_script(
        [
            f"-DJQ_BUILTIN_JQ={builtin_empty.as_posix()}",
            f"-DJQ_OUT_DIR={out_empty.as_posix()}",
            "-DJQ_VERSION=1.8.2-custom",
            "-P",
            GENERATE_CMAKE.as_posix(),
        ]
    )
    assert res_empty.returncode == 0, res_empty.stderr
    assert (out_empty / "builtin.inc").read_text(encoding="utf-8") == nl
    assert '#define JQ_VERSION "1.8.2-custom"' in (out_empty / "version.h").read_text(
        encoding="utf-8"
    )


def test_cmake_module_include_mode_and_validation_errors(tmp_path: Path) -> None:
    """Verify ``include(GenerateJqHeaders.cmake)`` and argument validation failures.

    Args:
        tmp_path: Pytest temporary directory fixture.
    """
    nl = chr(10)
    builtin_jq = tmp_path / "builtin.jq"
    builtin_jq.write_text(f"def halt: halt;{nl}", encoding="utf-8")
    out_mod = tmp_path / "out_mod"

    wrapper_cmake = tmp_path / "wrapper.cmake"
    wrapper_cmake.write_text(
        nl.join(
            [
                f'include("{GENERATE_CMAKE.as_posix()}")',
                "jq_generate_build_files(",
                f'    BUILTIN_JQ "{builtin_jq.as_posix()}"',
                f'    OUT_DIR "{out_mod.as_posix()}"',
                '    VERSION "1.8.2"',
                ")",
                "",
            ]
        ),
        encoding="utf-8",
    )
    res_mod = _run_cmake_script(["-P", wrapper_cmake.as_posix()])
    assert res_mod.returncode == 0, res_mod.stderr
    assert (out_mod / "config.h").is_file()
    assert (out_mod / "src" / "builtin.inc").is_file()

    # 1. Missing BUILTIN_JQ
    res_no_in = _run_cmake_script(
        [f"-DJQ_OUT_DIR={out_mod.as_posix()}", "-P", GENERATE_CMAKE.as_posix()]
    )
    assert res_no_in.returncode != 0
    assert "requires BUILTIN_JQ" in res_no_in.stderr

    # 2. Missing OUT_DIR
    res_no_out = _run_cmake_script(
        [f"-DJQ_BUILTIN_JQ={builtin_jq.as_posix()}", "-P", GENERATE_CMAKE.as_posix()]
    )
    assert res_no_out.returncode != 0
    assert "requires OUT_DIR" in res_no_out.stderr

    # 3. Non-existent BUILTIN_JQ file and directory BUILTIN_JQ
    missing_jq = tmp_path / "missing.jq"
    res_missing = _run_cmake_script(
        [
            f"-DJQ_BUILTIN_JQ={missing_jq.as_posix()}",
            f"-DJQ_OUT_DIR={out_mod.as_posix()}",
            "-P",
            GENERATE_CMAKE.as_posix(),
        ]
    )
    assert res_missing.returncode != 0
    assert "builtin.jq not found" in res_missing.stderr

    res_dir = _run_cmake_script(
        [
            f"-DJQ_BUILTIN_JQ={tmp_path.as_posix()}",
            f"-DJQ_OUT_DIR={out_mod.as_posix()}",
            "-P",
            GENERATE_CMAKE.as_posix(),
        ]
    )
    assert res_dir.returncode != 0
    assert "builtin.jq not found" in res_dir.stderr

    # 4. Invalid BYTES_PER_LINE
    res_bad_bpl = _run_cmake_script(
        [
            f"-DJQ_BUILTIN_JQ={builtin_jq.as_posix()}",
            f"-DJQ_OUT_DIR={out_mod.as_posix()}",
            "-DJQ_BYTES_PER_LINE=0",
            "-P",
            GENERATE_CMAKE.as_posix(),
        ]
    )
    assert res_bad_bpl.returncode != 0
    assert "BYTES_PER_LINE must be a positive integer" in res_bad_bpl.stderr
