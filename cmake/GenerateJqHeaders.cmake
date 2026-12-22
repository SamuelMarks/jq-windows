#[=======================================================================[.rst:
GenerateJqHeaders
-----------------

Pure CMake build-time header and ``builtin.inc`` generator for ``jq-windows``.

Generates ``version.h``, ``config.h``, ``config_opts.inc``, and ``builtin.inc``
(both at the top level of ``<out_dir>`` and inside ``<out_dir>/src/`` where
upstream ``jq`` translation units include ``"src/version.h"``,
``"src/config_opts.inc"``, and ``"src/builtin.inc"``) using native CMake file
and list primitives without Python or in-place substring/regex substitution
rewrites.

Can be included as a CMake module during project configuration or executed
directly in ``cmake -P`` script mode from custom build rules.

Functions
^^^^^^^^^

.. command:: jq_format_hex_byte_lines

  Formats a hexadecimal byte string (from ``file(READ ... HEX)``) into
  newline-separated C hex byte array initializer rows::

    jq_format_hex_byte_lines(<raw_hex> <bytes_per_line> <out_var>)

  Parameters:
    ``<raw_hex>``
      Hexadecimal string containing two hex digits per input byte.
    ``<bytes_per_line>``
      Positive integer count of ``0xNN`` byte literals emitted per line.
    ``<out_var>``
      Name of parent-scope variable receiving the formatted initializer text.

.. command:: jq_generate_build_files

  Generates ``version.h``, ``config.h``, ``config_opts.inc``, and
  ``builtin.inc`` into ``<out_dir>`` and ``<out_dir>/src/``::

    jq_generate_build_files(
        BUILTIN_JQ <path/to/src/builtin.jq>
        OUT_DIR <output_directory>
        [VERSION <semver>]
        [BYTES_PER_LINE <count>]
    )

  Parameters:
    ``BUILTIN_JQ``
      Path to upstream ``src/builtin.jq``. Must exist as a regular file.
    ``OUT_DIR``
      Destination directory for generated headers and ``src/`` copies.
    ``VERSION``
      Semantic version string written to ``JQ_VERSION`` (default: ``1.8.2``).
    ``BYTES_PER_LINE``
      Number of hex byte literals per line in ``builtin.inc`` (default: ``16``).

Script Mode Variables (``cmake -P GenerateJqHeaders.cmake``)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  ``JQ_BUILTIN_JQ``
    Required path to upstream ``src/builtin.jq``.
  ``JQ_OUT_DIR``
    Required output directory path.
  ``JQ_VERSION``
    Optional version string (defaults to ``1.8.2``).
  ``JQ_BYTES_PER_LINE``
    Optional integer bytes-per-line count (defaults to ``16``).
#]=======================================================================]

cmake_minimum_required(VERSION 3.24)

function(jq_format_hex_byte_lines _raw_hex _bytes_per_line _out_var)
    if(NOT "${_bytes_per_line}" MATCHES "^[1-9][0-9]*$")
        message(FATAL_ERROR "BYTES_PER_LINE must be a positive integer, got: '${_bytes_per_line}'")
    endif()

    string(TOLOWER "${_raw_hex}" _lower_hex)
    string(REGEX MATCHALL "[0-9a-f][0-9a-f]" _all_bytes "${_lower_hex}")
    list(LENGTH _all_bytes _total_bytes)
    if(_total_bytes EQUAL 0)
        set(${_out_var} "\n" PARENT_SCOPE)
        return()
    endif()

    list(TRANSFORM _all_bytes PREPEND "0x")
    math(EXPR _last_idx "${_total_bytes} - 1")
    set(_lines "")
    foreach(_idx RANGE 0 ${_last_idx} ${_bytes_per_line})
        math(EXPR _rem "${_total_bytes} - ${_idx}")
        if(_rem LESS ${_bytes_per_line})
            set(_take "${_rem}")
        else()
            set(_take "${_bytes_per_line}")
        endif()
        list(SUBLIST _all_bytes ${_idx} ${_take} _chunk)
        list(JOIN _chunk ", " _line)
        list(APPEND _lines "${_line},")
    endforeach()

    list(JOIN _lines "\n" _joined)
    set(${_out_var} "${_joined}\n" PARENT_SCOPE)
endfunction()

function(jq_generate_build_files)
    cmake_parse_arguments(_JQ_GEN
        ""
        "BUILTIN_JQ;OUT_DIR;VERSION;BYTES_PER_LINE"
        ""
        ${ARGN}
    )

    if("${_JQ_GEN_BUILTIN_JQ}" STREQUAL "")
        message(FATAL_ERROR "jq_generate_build_files requires BUILTIN_JQ")
    endif()
    if("${_JQ_GEN_OUT_DIR}" STREQUAL "")
        message(FATAL_ERROR "jq_generate_build_files requires OUT_DIR")
    endif()
    if(NOT EXISTS "${_JQ_GEN_BUILTIN_JQ}" OR IS_DIRECTORY "${_JQ_GEN_BUILTIN_JQ}")
        message(FATAL_ERROR "builtin.jq not found: ${_JQ_GEN_BUILTIN_JQ}")
    endif()

    if("${_JQ_GEN_VERSION}" STREQUAL "")
        set(_JQ_GEN_VERSION "1.8.2")
    endif()
    if("${_JQ_GEN_BYTES_PER_LINE}" STREQUAL "")
        set(_JQ_GEN_BYTES_PER_LINE 16)
    endif()

    set(_src_subdir "${_JQ_GEN_OUT_DIR}/src")
    file(MAKE_DIRECTORY "${_src_subdir}")

    set(_version_text "#define JQ_VERSION \"${_JQ_GEN_VERSION}\"\n")
    file(WRITE "${_JQ_GEN_OUT_DIR}/version.h" "${_version_text}")
    file(WRITE "${_src_subdir}/version.h" "${_version_text}")

    set(_config_opts_text "#define JQ_CONFIG \"--with-oniguruma=builtin\"\n")
    file(WRITE "${_JQ_GEN_OUT_DIR}/config_opts.inc" "${_config_opts_text}")
    file(WRITE "${_src_subdir}/config_opts.inc" "${_config_opts_text}")

    set(_config_lines
        "/* Generated config.h for jq via auto-win-msvc */"
        "#ifndef JQ_AUTO_WIN_MSVC_CONFIG_H"
        "#define JQ_AUTO_WIN_MSVC_CONFIG_H"
        "#if defined(_MSC_VER)"
        "#ifndef WIN32_LEAN_AND_MEAN"
        "#define WIN32_LEAN_AND_MEAN"
        "#endif"
        "#include <winsock2.h>"
        "#ifdef WIN32"
        "#undef WIN32"
        "#endif"
        "#endif"
        "#define JQ_VERSION \"${_JQ_GEN_VERSION}\""
        "#undef HAVE_MEMMEM"
        "#define HAVE_TIMEGM 1"
        "#define HAVE_STRPTIME 1"
        "#define HAVE_STRFTIME 1"
        "#define HAVE_GMTIME 1"
        "#define HAVE_GMTIME_R 1"
        "#define HAVE_LOCALTIME 1"
        "#define HAVE_LOCALTIME_R 1"
        "#define HAVE_GETTIMEOFDAY 1"
        "#ifndef __WATCOMC__"
        "#define HAVE_ISATTY 1"
        "#endif"
        "#define HAVE_SETENV 1"
        "#define HAVE_SETLOCALE 1"
        "#define HAVE_ATEXIT 1"
        "#define HAVE_PTHREAD_KEY_CREATE 1"
        "#define HAVE_PTHREAD_ONCE 1"
        "#define HAVE_LIBONIG 1"
        "#define HAVE_ONIGURUMA 1"
        "#define USE_DECNUM 1"
        "#define IEEE_8087 1"
        "#define ONIG_STATIC 1"
        "#define HAVE_ACOS 1"
        "#define HAVE_ACOSH 1"
        "#define HAVE_ASIN 1"
        "#define HAVE_ASINH 1"
        "#define HAVE_ATAN 1"
        "#define HAVE_ATAN2 1"
        "#define HAVE_ATANH 1"
        "#define HAVE_CBRT 1"
        "#define HAVE_CEIL 1"
        "#define HAVE_COPYSIGN 1"
        "#define HAVE_COS 1"
        "#define HAVE_COSH 1"
        "#define HAVE_ERF 1"
        "#define HAVE_ERFC 1"
        "#define HAVE_EXP 1"
        "#define HAVE_EXP2 1"
        "#define HAVE_EXPM1 1"
        "#define HAVE_FABS 1"
        "#define HAVE_FDIM 1"
        "#define HAVE_FLOOR 1"
        "#define HAVE_FMA 1"
        "#define HAVE_FMAX 1"
        "#define HAVE_FMIN 1"
        "#define HAVE_FMOD 1"
        "#define HAVE_FREXP 1"
        "#define HAVE_HYPOT 1"
        "#define HAVE_ILOGB 1"
        "#define HAVE_LDEXP 1"
        "#define HAVE_LGAMMA 1"
        "#define HAVE_LOG 1"
        "#define HAVE_LOG10 1"
        "#define HAVE_LOG1P 1"
        "#define HAVE_LOG2 1"
        "#define HAVE_LOGB 1"
        "#define HAVE_MODF 1"
        "#define HAVE_NEARBYINT 1"
        "#define HAVE_NEXTAFTER 1"
        "#ifndef __WATCOMC__"
        "#define HAVE_NEXTTOWARD 1"
        "#define HAVE_SCALBLN 1"
        "#endif"
        "#define HAVE_POW 1"
        "#define HAVE_REMAINDER 1"
        "#define HAVE_RINT 1"
        "#define HAVE_ROUND 1"
        "#define HAVE_SCALBN 1"
        "#define HAVE_SIN 1"
        "#define HAVE_SINH 1"
        "#define HAVE_SQRT 1"
        "#define HAVE_TAN 1"
        "#define HAVE_TANH 1"
        "#define HAVE_TGAMMA 1"
        "#define HAVE_TRUNC 1"
        "#endif"
    )
    list(JOIN _config_lines "\n" _config_h_body)
    file(WRITE "${_JQ_GEN_OUT_DIR}/config.h" "${_config_h_body}\n")

    file(READ "${_JQ_GEN_BUILTIN_JQ}" _raw_hex HEX)
    jq_format_hex_byte_lines("${_raw_hex}" "${_JQ_GEN_BYTES_PER_LINE}" _inc_text)
    file(WRITE "${_JQ_GEN_OUT_DIR}/builtin.inc" "${_inc_text}")
    file(WRITE "${_src_subdir}/builtin.inc" "${_inc_text}")
endfunction()

if(CMAKE_SCRIPT_MODE_FILE AND "${CMAKE_SCRIPT_MODE_FILE}" STREQUAL "${CMAKE_CURRENT_LIST_FILE}")
    set(_script_args
        BUILTIN_JQ "${JQ_BUILTIN_JQ}"
        OUT_DIR "${JQ_OUT_DIR}"
    )
    if(DEFINED JQ_VERSION AND NOT "${JQ_VERSION}" STREQUAL "")
        list(APPEND _script_args VERSION "${JQ_VERSION}")
    endif()
    if(DEFINED JQ_BYTES_PER_LINE AND NOT "${JQ_BYTES_PER_LINE}" STREQUAL "")
        list(APPEND _script_args BYTES_PER_LINE "${JQ_BYTES_PER_LINE}")
    endif()
    jq_generate_build_files(${_script_args})
endif()
