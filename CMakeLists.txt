# =============================================================================
# CMakeLists.txt - jq Native Windows (MSVC) & OpenWatcom 32-bit DOS Build
#
# Orchestrates fetching upstream jq (1.8.2) and Oniguruma (6.9.9), declarative
# patch application, build-time header generation (version.h, config.h,
# config_opts.inc, builtin.inc), C99-to-C89 AST source transformation via
# auto-win-msvc, POSIX/BSD/Linux polyfill linking, CPack installer packaging
# (ZIP, NSIS, WiX), and CTest functional verification.
#
# Parameters / Cache Variables:
#   JQ_SOURCE_DIR                         - Path to upstream jq source tree.
#   FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC - Path to local auto-win-msvc tree.
#   BUILD_TESTING                         - Enables CTest functional tests.
# =============================================================================

cmake_minimum_required(VERSION 3.24)

# Required for upstream Oniguruma 6.9.9 (cmake_minimum_required(VERSION 3.1)) on CMake 4.0+
set(CMAKE_POLICY_VERSION_MINIMUM 3.10)
set(CMAKE_POLICY_DEFAULT_CMP0077 NEW)

if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin" AND CMAKE_SYSTEM_NAME MATCHES "^(Windows|DOS)$")
    set(CMAKE_OSX_ARCHITECTURES "")
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "DOS" AND NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "I86")
    if(NOT DEFINED CMAKE_SYSTEM_PROCESSOR OR CMAKE_SYSTEM_PROCESSOR STREQUAL "")
        set(CMAKE_SYSTEM_PROCESSOR "I386")
    endif()
    if(NOT DEFINED CMAKE_C_COMPILER)
        find_program(_jq_wcl386 NAMES wcl386)
        if(_jq_wcl386)
            set(CMAKE_C_COMPILER "${_jq_wcl386}")
        endif()
    endif()
endif()

project(jq-windows VERSION 1.8.2 LANGUAGES C)

include(FetchContent)
include(CTest)

find_package(Python3 REQUIRED COMPONENTS Interpreter)

if(CMAKE_SYSTEM_NAME STREQUAL "DOS" OR (CMAKE_C_COMPILER_ID MATCHES "Watcom" AND NOT WIN32))
    set(JQ_TARGET_DOS TRUE)
else()
    set(JQ_TARGET_DOS FALSE)
endif()

if(JQ_TARGET_DOS)
    add_library(jq_dos_flags INTERFACE)
    target_compile_options(jq_dos_flags INTERFACE
        -bt=dos
        -mf
        -3r
        -zq
        $<$<CONFIG:Debug>:-d0>
    )
endif()

# Scope dependency build options locally without mutating user cache variables
set(_jq_had_build_shared_libs FALSE)
if(DEFINED BUILD_SHARED_LIBS)
    set(_jq_had_build_shared_libs TRUE)
    set(_jq_saved_build_shared_libs "${BUILD_SHARED_LIBS}")
endif()
set(_jq_saved_build_testing "${BUILD_TESTING}")

set(BUILD_SHARED_LIBS OFF)
set(BUILD_TESTING OFF)
set(ENABLE_POSIX_API OFF)
set(ENABLE_BINARY_COMPATIBLE_POSIX_API OFF)
set(INSTALL_DOCUMENTATION OFF)
set(INSTALL_EXAMPLES OFF)
set(BUILD_TEST OFF)
set(AUTO_WIN_MSVC_BUILD_TESTING OFF)
if(JQ_TARGET_DOS)
    set(AUTO_WIN_MSVC_SINGLE_THREADED ON)
endif()

set(_jq_fc_exclude)
if(CMAKE_VERSION VERSION_GREATER_EQUAL "3.28")
    set(_jq_fc_exclude EXCLUDE_FROM_ALL)
endif()

# -----------------------------------------------------------------------------
# 1. Fetch Oniguruma (Regular Expression Engine)
# -----------------------------------------------------------------------------
FetchContent_Declare(
    oniguruma
    URL https://github.com/kkos/oniguruma/releases/download/v6.9.9/onig-6.9.9.tar.gz
    ${_jq_fc_exclude}
)
FetchContent_MakeAvailable(oniguruma)

target_compile_definitions(onig
    PUBLIC  ONIG_STATIC=1
    PRIVATE inline=__inline
)
if(JQ_TARGET_DOS)
    target_compile_options(onig PRIVATE
        -w0
        $<TARGET_PROPERTY:jq_dos_flags,INTERFACE_COMPILE_OPTIONS>
    )
endif()

# -----------------------------------------------------------------------------
# 2. Load auto-win-msvc Compatibility Layer
# -----------------------------------------------------------------------------
if(NOT FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC)
    if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/auto-win-msvc/CMakeLists.txt")
        get_filename_component(_awm_dir "${CMAKE_CURRENT_SOURCE_DIR}/auto-win-msvc" ABSOLUTE)
        set(FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC "${_awm_dir}" CACHE PATH "Path to local auto-win-msvc checkout")
    elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../auto-win-msvc/CMakeLists.txt")
        get_filename_component(_awm_dir "${CMAKE_CURRENT_SOURCE_DIR}/../auto-win-msvc" ABSOLUTE)
        set(FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC "${_awm_dir}" CACHE PATH "Path to local auto-win-msvc checkout")
    endif()
elseif(NOT IS_ABSOLUTE "${FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC}")
    get_filename_component(
        _awm_dir
        "${FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC}"
        ABSOLUTE
        BASE_DIR "${CMAKE_CURRENT_SOURCE_DIR}"
    )
    set(FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC "${_awm_dir}" CACHE PATH "Path to local auto-win-msvc checkout" FORCE)
endif()
if(FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC AND NOT FETCHCONTENT_SOURCE_DIR_AUTO-WIN-MSVC)
    set(FETCHCONTENT_SOURCE_DIR_AUTO-WIN-MSVC "${FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC}" CACHE PATH "Path to local auto-win-msvc checkout")
endif()

set(_jq_awm_subdir_args)
if(JQ_TARGET_DOS)
    # On DOS, populate auto-win-msvc sources/cmake helpers without configuring Windows targets
    set(_jq_awm_subdir_args SOURCE_SUBDIR _dos_populate_only)
endif()

FetchContent_Declare(
    auto_win_msvc
    GIT_REPOSITORY https://github.com/SamuelMarks/auto-win-msvc.git
    GIT_TAG        master
    GIT_REMOTE_UPDATE_STRATEGY CHECKOUT
    ${_jq_fc_exclude}
    ${_jq_awm_subdir_args}
)
FetchContent_MakeAvailable(auto_win_msvc)

if(JQ_TARGET_DOS)
    set(JQ_DOS_FWD_DIR "${CMAKE_CURRENT_BINARY_DIR}/dos_posix_fwd")
    file(MAKE_DIRECTORY "${JQ_DOS_FWD_DIR}/sys" "${JQ_DOS_FWD_DIR}/bsd")
    foreach(_hdr
        posix-core/include/posix-core.h
        posix-time/include/posix-time.h
        posix-libgen/include/posix-libgen.h
        posix-stat/include/posix-stat.h
        posix-pthread/include/posix-pthread.h
        posix-semaphore/include/semaphore.h
        posix-stdint/include/posix-stdint.h
        posix-inttypes/include/posix-inttypes.h
        posix-stdbool/include/posix-stdbool.h
        posix-types/include/posix-types.h
        linux-getopt/include/linux-getopt.h
    )
        if(EXISTS "${auto_win_msvc_SOURCE_DIR}/${_hdr}")
            configure_file("${auto_win_msvc_SOURCE_DIR}/${_hdr}" "${JQ_DOS_FWD_DIR}/" COPYONLY)
        endif()
    endforeach()
    configure_file(
        "${auto_win_msvc_SOURCE_DIR}/bsd-string/include/bsd/string.h"
        "${JQ_DOS_FWD_DIR}/bsd/string.h"
        COPYONLY
    )
    file(WRITE "${JQ_DOS_FWD_DIR}/sys/time.h"
[[#include "posix-time.h"
]])
    file(WRITE "${JQ_DOS_FWD_DIR}/libgen.h"
[[#include "posix-libgen.h"
]])
    file(WRITE "${JQ_DOS_FWD_DIR}/getopt.h"
[[#include "linux-getopt.h"
]])
    file(WRITE "${JQ_DOS_FWD_DIR}/pthread.h"
[[#include <sys/types.h>
#ifdef SCHED_PARAM_DEFINED
#ifndef _SCHED_PARAM_DEFINED
#define _SCHED_PARAM_DEFINED 1
#endif
#endif
#include "posix-pthread.h"
]])

    set(JQ_DOS_COMPAT_SOURCES
        "${auto_win_msvc_SOURCE_DIR}/posix-core/src/posix-core.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-time/src/posix-time.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-libgen/src/posix-libgen.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-stat/src/posix-stat.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-pthread/src/posix-pthread.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-stdint/src/posix-stdint.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-inttypes/src/posix-inttypes.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-stdbool/src/posix-stdbool.c"
        "${auto_win_msvc_SOURCE_DIR}/posix-types/src/posix-types.c"
        "${auto_win_msvc_SOURCE_DIR}/bsd-string/src/bsd_string.c"
        "${auto_win_msvc_SOURCE_DIR}/linux-getopt/src/linux-getopt.c"
    )
    foreach(_extra_core_src
        posix-core/src/posix_read_write.c
        posix-core/src/posix_asprintf.c
        posix-core/src/posix_dprintf.c
    )
        if(EXISTS "${auto_win_msvc_SOURCE_DIR}/${_extra_core_src}")
            list(APPEND JQ_DOS_COMPAT_SOURCES "${auto_win_msvc_SOURCE_DIR}/${_extra_core_src}")
        endif()
    endforeach()

    add_library(jq_dos_compat STATIC ${JQ_DOS_COMPAT_SOURCES})
    target_link_libraries(jq_dos_compat PUBLIC jq_dos_flags)
    target_include_directories(jq_dos_compat PUBLIC
        "${JQ_DOS_FWD_DIR}"
        "${auto_win_msvc_SOURCE_DIR}/include"
    )
    target_compile_definitions(jq_dos_compat
        PUBLIC
            _SINGLE_THREAD=1
            ETIMEDOUT=60
            EWOULDBLOCK=18
        PRIVATE
            AUTO_WIN_MSVC_MEGA_LIBRARY=1
            inline=__inline
    )
    target_compile_options(jq_dos_compat
        PRIVATE   -w0
        INTERFACE "-fi=${JQ_DOS_FWD_DIR}/posix-core.h"
    )
endif()

# Restore top-level option state after subproject population
if(_jq_had_build_shared_libs)
    set(BUILD_SHARED_LIBS "${_jq_saved_build_shared_libs}")
else()
    unset(BUILD_SHARED_LIBS)
endif()
set(BUILD_TESTING "${_jq_saved_build_testing}")

# -----------------------------------------------------------------------------
# 3. Upstream jq Source Location Discovery & Declarative Patching
# -----------------------------------------------------------------------------
if(NOT DEFINED JQ_SOURCE_DIR)
    if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/jq/src/builtin.jq")
        get_filename_component(JQ_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/jq" ABSOLUTE)
    elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../jq/src/builtin.jq")
        get_filename_component(JQ_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../jq" ABSOLUTE)
    endif()
endif()

if(NOT DEFINED JQ_SOURCE_DIR OR NOT EXISTS "${JQ_SOURCE_DIR}/src/builtin.jq")
    FetchContent_Declare(
        jq_upstream
        URL https://github.com/jqlang/jq/releases/download/jq-${PROJECT_VERSION}/jq-${PROJECT_VERSION}.tar.gz
        SOURCE_SUBDIR _jq_autotools_only
    )
    FetchContent_MakeAvailable(jq_upstream)
    set(JQ_SOURCE_DIR "${jq_upstream_SOURCE_DIR}")
endif()

set(JQ_PATCH_STAMP "${CMAKE_CURRENT_BINARY_DIR}/jq_patches.stamp")
execute_process(
    COMMAND "${Python3_EXECUTABLE}" -m scripts.apply_patches
            "${JQ_SOURCE_DIR}"
            "${CMAKE_CURRENT_SOURCE_DIR}/patches"
            "--stamp" "${JQ_PATCH_STAMP}"
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RESULT_VARIABLE _patch_rc
)
if(NOT _patch_rc EQUAL 0)
    message(FATAL_ERROR "Failed to apply jq compatibility patches via scripts/apply_patches.py")
endif()

# -----------------------------------------------------------------------------
# 4. Generate Build-Time Headers & Transform C99 Sources
# -----------------------------------------------------------------------------
set(JQ_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/jq_generated")
set(JQ_GENERATED_FILES
    "${JQ_GEN_DIR}/config.h"
    "${JQ_GEN_DIR}/version.h"
    "${JQ_GEN_DIR}/config_opts.inc"
    "${JQ_GEN_DIR}/builtin.inc"
)

add_custom_command(
    OUTPUT ${JQ_GENERATED_FILES}
    COMMAND "${Python3_EXECUTABLE}" -m scripts.generate_jq_headers
            "--builtin-jq" "${JQ_SOURCE_DIR}/src/builtin.jq"
            "--out-dir" "${JQ_GEN_DIR}"
            "--version" "${PROJECT_VERSION}"
    DEPENDS
        "${JQ_SOURCE_DIR}/src/builtin.jq"
        "${CMAKE_CURRENT_SOURCE_DIR}/scripts/generate_jq_headers.py"
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    COMMENT "Generating jq headers and builtin.inc"
    VERBATIM
)
add_custom_target(jq_generated_headers DEPENDS ${JQ_GENERATED_FILES})

set(JQ_RAW_SOURCES
    "${JQ_SOURCE_DIR}/src/builtin.c"
    "${JQ_SOURCE_DIR}/src/bytecode.c"
    "${JQ_SOURCE_DIR}/src/compile.c"
    "${JQ_SOURCE_DIR}/src/execute.c"
    "${JQ_SOURCE_DIR}/src/jq_test.c"
    "${JQ_SOURCE_DIR}/src/jv.c"
    "${JQ_SOURCE_DIR}/src/jv_alloc.c"
    "${JQ_SOURCE_DIR}/src/jv_aux.c"
    "${JQ_SOURCE_DIR}/src/jv_dtoa.c"
    "${JQ_SOURCE_DIR}/src/jv_dtoa_tsd.c"
    "${JQ_SOURCE_DIR}/src/jv_file.c"
    "${JQ_SOURCE_DIR}/src/jv_parse.c"
    "${JQ_SOURCE_DIR}/src/jv_print.c"
    "${JQ_SOURCE_DIR}/src/jv_unicode.c"
    "${JQ_SOURCE_DIR}/src/lexer.c"
    "${JQ_SOURCE_DIR}/src/linker.c"
    "${JQ_SOURCE_DIR}/src/locfile.c"
    "${JQ_SOURCE_DIR}/src/main.c"
    "${JQ_SOURCE_DIR}/src/parser.c"
    "${JQ_SOURCE_DIR}/src/util.c"
    "${JQ_SOURCE_DIR}/vendor/decNumber/decContext.c"
    "${JQ_SOURCE_DIR}/vendor/decNumber/decNumber.c"
)

include("${auto_win_msvc_SOURCE_DIR}/cmake/AutoWinMsvcTransform.cmake")
auto_win_msvc_transform_sources(
    OUTPUT_VAR JQ_TRANSFORMED_SOURCES
    SOURCES ${JQ_RAW_SOURCES}
    INCLUDE_DIRS "${JQ_SOURCE_DIR}/src" "${JQ_SOURCE_DIR}/vendor/decNumber"
)
# AutoWinMsvcTransform adds a directory-wide include_directories(BEFORE ...);
# clear the directory property so include paths remain strictly target-scoped.
set_property(DIRECTORY PROPERTY INCLUDE_DIRECTORIES "")

add_executable(jq ${JQ_TRANSFORMED_SOURCES})
add_dependencies(jq jq_generated_headers)

if(EXISTS "${CMAKE_CURRENT_BINARY_DIR}/src_gen/include")
    target_include_directories(jq BEFORE PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/src_gen/include")
endif()

target_include_directories(jq PRIVATE
    "${JQ_GEN_DIR}"
    "${JQ_SOURCE_DIR}/src"
    "${JQ_SOURCE_DIR}/vendor"
    "${JQ_SOURCE_DIR}/vendor/decNumber"
)

if(CMAKE_C_COMPILER_ID MATCHES "Watcom")
    target_compile_options(jq PRIVATE
        -w0
        -za99
        -ze
        -aa
        "-fi=${JQ_GEN_DIR}/config.h"
    )
    if(JQ_TARGET_DOS)
        target_link_options(jq PRIVATE
            "SHELL:option stack=524288"
            $<$<CONFIG:Debug>:SHELL:option symfile>
        )
    endif()
elseif(MSVC)
    set_target_properties(jq PROPERTIES C_STANDARD 90 C_EXTENSIONS OFF)
    target_compile_options(jq PRIVATE /W0 "/FI${JQ_GEN_DIR}/config.h")
else()
    target_compile_features(jq PRIVATE c_std_99)
    set_target_properties(jq PROPERTIES C_EXTENSIONS ON)
    target_compile_options(jq PRIVATE -w -include "${JQ_GEN_DIR}/config.h")
endif()

target_compile_definitions(jq PRIVATE
    HAVE_CONFIG_H=1
    HAVE_LIBONIG=1
    USE_DECNUM=1
    IEEE_8087=1
    HAVE_STRPTIME=1
    HAVE_STRFTIME=1
    HAVE_GMTIME=1
    HAVE_GMTIME_R=1
    HAVE_LOCALTIME=1
    HAVE_LOCALTIME_R=1
    HAVE_GETTIMEOFDAY=1
    HAVE_ISATTY=1
    HAVE_SETENV=1
    HAVE_SETLOCALE=1
    HAVE_ATEXIT=1
    HAVE_PTHREAD_KEY_CREATE=1
    HAVE_PTHREAD_ONCE=1
    posix_fopen=jq_posix_fopen
    $<$<C_COMPILER_ID:MSVC>:inline=__inline>
    $<$<BOOL:${JQ_TARGET_DOS}>:HAVE_FORK=0>
    $<$<BOOL:${JQ_TARGET_DOS}>:HAVE_PIPE=0>
)

target_link_libraries(jq PRIVATE onig)

if(JQ_TARGET_DOS)
    target_link_libraries(jq PRIVATE jq_dos_compat)
else()
    target_link_libraries(jq PRIVATE auto-win-msvc::auto-win-msvc)
endif()

if(WIN32)
    target_link_libraries(jq PRIVATE shlwapi)
elseif(NOT JQ_TARGET_DOS)
    find_library(JQ_MATH_LIBRARY m)
    if(JQ_MATH_LIBRARY)
        target_link_libraries(jq PRIVATE "${JQ_MATH_LIBRARY}")
    endif()
endif()

# -----------------------------------------------------------------------------
# 5. Install Rules & CPack Configuration
# -----------------------------------------------------------------------------
install(TARGETS jq RUNTIME DESTINATION bin)

if(JQ_TARGET_DOS AND DEFINED ENV{WATCOM})
    foreach(_dos_extender dos32a.exe dos4gw.exe)
        if(EXISTS "$ENV{WATCOM}/binw/${_dos_extender}")
            install(FILES "$ENV{WATCOM}/binw/${_dos_extender}" DESTINATION bin)
        endif()
    endforeach()
endif()

foreach(_doc_file README.md LICENSE-APACHE LICENSE-MIT LICENSE-CC0)
    if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/${_doc_file}")
        install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/${_doc_file}" DESTINATION .)
    endif()
endforeach()

include("${CMAKE_CURRENT_SOURCE_DIR}/CPackConfig.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/CPackSourceConfig.cmake")
include(CPack)

# -----------------------------------------------------------------------------
# 6. CTest Functional Verification Suite
# -----------------------------------------------------------------------------
if(JQ_TARGET_DOS AND CMAKE_CROSSCOMPILING_EMULATOR AND NOT "${CMAKE_CROSSCOMPILING_EMULATOR}" MATCHES [[msdos_ctest_emulator\.rb]])
    find_program(JQ_RUBY_EXECUTABLE NAMES ruby)
    if(JQ_RUBY_EXECUTABLE)
        set_target_properties(jq PROPERTIES
            CROSSCOMPILING_EMULATOR "${JQ_RUBY_EXECUTABLE};${CMAKE_CURRENT_SOURCE_DIR}/vagrant/dos/jq_ctest_emulator.rb"
        )
    endif()
endif()

if(BUILD_TESTING)
    add_test(NAME jq_version COMMAND jq --version)
    add_test(NAME jq_null_input COMMAND jq -n "{a: 1, b: [2, 3]}")
    add_test(NAME jq_math_filter COMMAND jq -n "[1, 2, 3] | map(. * 2) | add")
    add_test(NAME jq_iso8601_date COMMAND jq -n "1793889045 | todateiso8601 | fromdateiso8601")
    add_test(NAME jq_regex_test COMMAND jq -e -n [=[123 | tostring | test("^[0-9]+$")]=])
endif()
