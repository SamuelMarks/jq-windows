# =============================================================================
# CMakeLists.txt - jq Native Windows (MSVC) & OpenWatcom 32-bit DOS Build
#
# Orchestrates fetching pristine upstream jq (1.8.2) and Oniguruma (6.9.9) with
# zero patches, build-time header generation (version.h, config.h,
# config_opts.inc, builtin.inc), out-of-tree C99-to-C89 CST source and header
# transformation via cdd-c-transform / auto-win-msvc, POSIX/BSD/Linux polyfill
# linking, CPack installer packaging (ZIP, NSIS, WiX), upstream immutability
# verification, and CTest functional verification.
#
# Parameters / Cache Variables:
#   JQ_SOURCE_DIR                         - Path to upstream jq source tree.
#   FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC - Path to local auto-win-msvc tree.
#   BUILD_TESTING                         - Enables CTest functional tests.
# =============================================================================

cmake_minimum_required(VERSION 3.24)
cmake_policy(SET CMP0135 NEW)
if(POLICY CMP0091)
    cmake_policy(SET CMP0091 NEW)
    set(CMAKE_POLICY_DEFAULT_CMP0091 NEW)
endif()
if(POLICY CMP0141)
    cmake_policy(SET CMP0141 NEW)
    set(CMAKE_POLICY_DEFAULT_CMP0141 NEW)
endif()

# Required for upstream Oniguruma 6.9.9 (cmake_minimum_required(VERSION 3.1)) on CMake 4.0+
set(CMAKE_POLICY_VERSION_MINIMUM 3.10)
set(CMAKE_POLICY_DEFAULT_CMP0077 NEW)

if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin" AND CMAKE_SYSTEM_NAME MATCHES "^(Windows|DOS)$")
    set(CMAKE_OSX_ARCHITECTURES "")
endif()
if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin" AND CMAKE_SYSTEM_NAME STREQUAL "Windows")
    set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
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
    string(APPEND CMAKE_C_FLAGS_INIT " -bt=dos -mf -3r -zq")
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

if(JQ_TARGET_DOS AND NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "I86")
    foreach(_dos_flag -bt=dos -mf -3r)
        if(NOT CMAKE_C_FLAGS MATCHES "(^| )${_dos_flag}( |$)")
            set(CMAKE_C_FLAGS "${CMAKE_C_FLAGS} ${_dos_flag}")
        endif()
    endforeach()
    string(REPLACE "-d2" "-d0" CMAKE_C_FLAGS_DEBUG "${CMAKE_C_FLAGS_DEBUG}")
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
set(AUTO_WIN_MSVC_BUILD_TESTING OFF CACHE BOOL "Disable auto-win-msvc unit tests" FORCE)
if(JQ_TARGET_DOS)
    set(AUTO_WIN_MSVC_SINGLE_THREADED ON CACHE BOOL "Single-threaded DOS mode" FORCE)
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
target_compile_options(onig PRIVATE
    $<$<C_COMPILER_ID:MSVC>:/wd4028>
)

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

FetchContent_Declare(
    auto_win_msvc
    GIT_REPOSITORY https://github.com/SamuelMarks/auto-win-msvc.git
    GIT_TAG        7c663269c7d511fc4a0f3e33bd6a20d6fde66a55
    GIT_REMOTE_UPDATE_STRATEGY CHECKOUT
    ${_jq_fc_exclude}
)
FetchContent_MakeAvailable(auto_win_msvc)

# Restore top-level option state after subproject population
if(_jq_had_build_shared_libs)
    set(BUILD_SHARED_LIBS "${_jq_saved_build_shared_libs}")
else()
    unset(BUILD_SHARED_LIBS)
endif()
set(BUILD_TESTING "${_jq_saved_build_testing}")

# -----------------------------------------------------------------------------
# 3. Upstream jq Source Location Discovery & Immutability Baseline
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

set(JQ_UPSTREAM_MANIFEST "${CMAKE_CURRENT_BINARY_DIR}/jq_upstream_manifest.json")
set(JQ_UPSTREAM_ARCHIVE "${CMAKE_BINARY_DIR}/_deps/jq_upstream-subbuild/jq_upstream-populate-prefix/src/jq-${PROJECT_VERSION}.tar.gz")
set(_jq_immut_init_cmd
    "${Python3_EXECUTABLE}" -m scripts.verify_upstream_immutability
    "--source-dir" "${JQ_SOURCE_DIR}"
    "--write-manifest" "${JQ_UPSTREAM_MANIFEST}"
)
if(EXISTS "${JQ_UPSTREAM_ARCHIVE}")
    list(APPEND _jq_immut_init_cmd "--archive" "${JQ_UPSTREAM_ARCHIVE}")
endif()
execute_process(
    COMMAND ${_jq_immut_init_cmd}
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RESULT_VARIABLE _immut_init_rc
)
if(NOT _immut_init_rc EQUAL 0)
    message(FATAL_ERROR "Upstream jq source immutability check failed at configure time")
endif()

# -----------------------------------------------------------------------------
# 4. Generate Build-Time Headers & Transform C99 Sources Out-of-Tree
# -----------------------------------------------------------------------------
set(JQ_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/jq_generated")
set(JQ_GENERATED_FILES
    "${JQ_GEN_DIR}/config.h"
    "${JQ_GEN_DIR}/version.h"
    "${JQ_GEN_DIR}/config_opts.inc"
    "${JQ_GEN_DIR}/builtin.inc"
)

execute_process(
    COMMAND "${Python3_EXECUTABLE}" -m scripts.generate_jq_headers
            "--builtin-jq" "${JQ_SOURCE_DIR}/src/builtin.jq"
            "--out-dir" "${JQ_GEN_DIR}"
            "--version" "${PROJECT_VERSION}"
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RESULT_VARIABLE _jq_hdr_rc
)
if(NOT _jq_hdr_rc EQUAL 0)
    message(FATAL_ERROR "Failed to generate jq build headers via scripts/generate_jq_headers.py")
endif()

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
    TRANSFORM_HEADERS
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
    "${JQ_SOURCE_DIR}"
    "${JQ_SOURCE_DIR}/vendor"
    "${JQ_SOURCE_DIR}/vendor/decNumber"
    "${oniguruma_SOURCE_DIR}/src"
    "${auto_win_msvc_SOURCE_DIR}/include"
)

if(CMAKE_C_COMPILER_ID MATCHES "Watcom")
    target_compile_options(jq PRIVATE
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
    if(MSVC_VERSION GREATER_EQUAL 1925)
        target_compile_options(jq PRIVATE /Zc:preprocessor)
    endif()
    target_compile_options(jq PRIVATE "/FI${JQ_GEN_DIR}/config.h")
else()
    target_compile_features(jq PRIVATE c_std_99)
    set_target_properties(jq PROPERTIES C_EXTENSIONS ON)
    target_compile_options(jq PRIVATE
        $<$<C_COMPILER_ID:AppleClang,Clang>:-Wno-unknown-warning-option>
        -include "${JQ_GEN_DIR}/config.h"
    )
endif()

target_compile_definitions(jq PRIVATE
    HAVE_CONFIG_H=1
    HAVE_LIBONIG=1
    USE_DECNUM=1
    IEEE_8087=1
    ONIG_STATIC=1
    HAVE_STRPTIME=1
    HAVE_STRFTIME=1
    HAVE_GMTIME=1
    HAVE_GMTIME_R=1
    HAVE_LOCALTIME=1
    HAVE_LOCALTIME_R=1
    HAVE_GETTIMEOFDAY=1
    $<$<NOT:$<BOOL:${JQ_TARGET_DOS}>>:HAVE_ISATTY=1>
    HAVE_SETENV=1
    HAVE_SETLOCALE=1
    HAVE_ATEXIT=1
    HAVE_PTHREAD_KEY_CREATE=1
    HAVE_PTHREAD_ONCE=1
    posix_fopen=jq_posix_fopen
    $<$<C_COMPILER_ID:MSVC>:inline=__inline>
    $<$<BOOL:${JQ_TARGET_DOS}>:HAVE_FORK=0>
    $<$<BOOL:${JQ_TARGET_DOS}>:HAVE_PIPE=0>
    $<$<BOOL:${JQ_TARGET_DOS}>:_SINGLE_THREAD=1>
)

target_link_libraries(jq PRIVATE
    onig
    auto-win-msvc::auto-win-msvc
)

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
# 6. CTest Functional & Upstream Immutability Verification Suite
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
    set(_jq_test_immut_cmd
        "${Python3_EXECUTABLE}" -m scripts.verify_upstream_immutability
        "--source-dir" "${JQ_SOURCE_DIR}"
        "--manifest" "${JQ_UPSTREAM_MANIFEST}"
        "--repo-root" "${CMAKE_CURRENT_SOURCE_DIR}"
    )
    if(EXISTS "${JQ_UPSTREAM_ARCHIVE}")
        list(APPEND _jq_test_immut_cmd "--archive" "${JQ_UPSTREAM_ARCHIVE}")
    endif()
    add_test(
        NAME test_upstream_immutability
        COMMAND ${_jq_test_immut_cmd}
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    )

    string(ASCII 27 _jq_ansi_esc)

    add_test(NAME jq_version COMMAND jq --version)
    set_tests_properties(jq_version PROPERTIES
        PASS_REGULAR_EXPRESSION "jq-${PROJECT_VERSION}"
    )

    add_test(NAME jq_null_input COMMAND jq -n "{a: 1, b: [2, 3]}")
    set_tests_properties(jq_null_input PROPERTIES
        PASS_REGULAR_EXPRESSION "\"a\": 1"
        FAIL_REGULAR_EXPRESSION "${_jq_ansi_esc}[[]"
    )

    add_test(NAME jq_math_filter COMMAND jq -n "[1, 2, 3] | map(. * 2) | add")
    set_tests_properties(jq_math_filter PROPERTIES
        PASS_REGULAR_EXPRESSION "12"
    )

    add_test(
        NAME jq_bytecoded_builtins
        COMMAND jq -e -n "([10, 20, 30] | last == 30) and (false | not) and ([empty] | length == 0) and (({a: 1} | path(.a) | length) == 1)"
    )

    add_test(
        NAME jq_module_path
        COMMAND jq -L . -e -n "builtins | length > 10"
    )

    add_test(NAME jq_iso8601_date COMMAND jq -n "1793889045 | todateiso8601 | fromdateiso8601")
    set_tests_properties(jq_iso8601_date PROPERTIES
        PASS_REGULAR_EXPRESSION "1793889045"
    )

    add_test(NAME jq_regex_test COMMAND jq -e -n [=[123 | tostring | test("^[0-9]+$")]=])
endif()
