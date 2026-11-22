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
cmake_policy(SET CMP0135 NEW)
set(CMAKE_POLICY_VERSION_MINIMUM 3.5)

if((CMAKE_SYSTEM_NAME STREQUAL "Windows" OR CMAKE_SYSTEM_NAME STREQUAL "DOS") AND CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin")
    set(CMAKE_OSX_ARCHITECTURES "")
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "DOS")
    set(CMAKE_SYSTEM_PROCESSOR "I386" CACHE STRING "32-bit Protected-Mode DOS" FORCE)
    set(CMAKE_SYSTEM_PROCESSOR "I386")
    set(_jq_watcom_bin_hints)
    if(DEFINED ENV{WATCOM} AND NOT "$ENV{WATCOM}" STREQUAL "")
        foreach(_sub armo64 bino64 arml64 binl64 binl binnt64 binnt)
            if(IS_DIRECTORY "$ENV{WATCOM}/${_sub}")
                list(APPEND _jq_watcom_bin_hints "$ENV{WATCOM}/${_sub}")
            endif()
        endforeach()
    endif()
    if(NOT CMAKE_C_COMPILER OR CMAKE_C_COMPILER MATCHES "(^|[/\\\\])wcl(\\.exe)?$")
        find_program(_jq_wcl386 NAMES wcl386 wcl386.exe NO_DEFAULT_PATH HINTS ${_jq_watcom_bin_hints})
        if(NOT _jq_wcl386)
            find_program(_jq_wcl386 NAMES wcl386 wcl386.exe)
        endif()
        if(_jq_wcl386)
            set(CMAKE_C_COMPILER "${_jq_wcl386}" CACHE FILEPATH "OpenWatcom 32-bit C compiler" FORCE)
            set(CMAKE_C_COMPILER "${_jq_wcl386}")
            set(CMAKE_C_COMPILER_ID "OpenWatcom")
            set(CMAKE_C_COMPILER_VERSION "2.0")
            set(CMAKE_C_COMPILER_FORCED TRUE)
        endif()
    endif()
    if(NOT CMAKE_C_FLAGS_INIT MATCHES "-3r")
        set(CMAKE_C_FLAGS_INIT "-bt=dos -mf -3r -zq")
    endif()
endif()

project(jq-windows VERSION 1.8.2 LANGUAGES C)

if(CMAKE_SYSTEM_NAME STREQUAL "DOS")
    set(CMAKE_SYSTEM_PROCESSOR "I386" CACHE STRING "32-bit Protected-Mode DOS" FORCE)
    set(CMAKE_SYSTEM_PROCESSOR "I386")
    if(CMAKE_C_COMPILER MATCHES "(^|[/\\\\])wcl(\\.exe)?$")
        find_program(_jq_wcl386_post NAMES wcl386 wcl386.exe NO_DEFAULT_PATH HINTS ${_jq_watcom_bin_hints})
        if(NOT _jq_wcl386_post)
            find_program(_jq_wcl386_post NAMES wcl386 wcl386.exe)
        endif()
        if(_jq_wcl386_post)
            set(CMAKE_C_COMPILER "${_jq_wcl386_post}" CACHE FILEPATH "OpenWatcom 32-bit C compiler" FORCE)
            set(CMAKE_C_COMPILER "${_jq_wcl386_post}")
        endif()
    endif()
    if(CMAKE_LINKER MATCHES "bin_wrap[/\\\\]wlink")
        find_program(_jq_wlink_post NAMES wlink wlink.exe NO_DEFAULT_PATH HINTS ${_jq_watcom_bin_hints})
        if(_jq_wlink_post)
            set(CMAKE_LINKER "${_jq_wlink_post}" CACHE FILEPATH "OpenWatcom linker" FORCE)
            set(CMAKE_LINKER "${_jq_wlink_post}")
        endif()
    endif()
    set(CMAKE_C_FLAGS "-bt=dos -mf -3r -zq" CACHE STRING "Flags used by the C compiler" FORCE)
    set(CMAKE_C_FLAGS "-bt=dos -mf -3r -zq")
    set(CMAKE_C_FLAGS_DEBUG "-d0" CACHE STRING "Flags used by the C compiler during debug builds" FORCE)
    set(CMAKE_C_FLAGS_DEBUG "-d0")
    set(CMAKE_EXE_LINKER_FLAGS "system dos4g option stack=524288" CACHE STRING "Flags used by the linker" FORCE)
    set(CMAKE_EXE_LINKER_FLAGS "system dos4g option stack=524288")
    set(CMAKE_EXE_LINKER_FLAGS_DEBUG "" CACHE STRING "Flags used by the linker during debug builds" FORCE)
    set(CMAKE_EXE_LINKER_FLAGS_DEBUG "")
endif()

set(JQ_VERSION "1.8.2")
set(_jq_unused_ci_vars
    "${JQ_WINDOWS_TESTING}"
    "${JQ_WINDOWS_BUILD_TESTING}"
    "${jq_windows_TESTING}"
)

set(CMAKE_C_STANDARD 90)
if(NOT (CMAKE_C_COMPILER_ID MATCHES "Watcom"))
    set(CMAKE_C_STANDARD_REQUIRED ON)
endif()
set(CMAKE_C_EXTENSIONS OFF)

include(FetchContent)
include(CTest)

find_package(Python3 REQUIRED COMPONENTS Interpreter)

if(CMAKE_SYSTEM_NAME STREQUAL "DOS" OR (CMAKE_C_COMPILER_ID MATCHES "Watcom" AND NOT WIN32))
    set(AUTO_WIN_MSVC_SINGLE_THREADED ON CACHE BOOL "Single-threaded DOS mode" FORCE)
    set(JQ_TARGET_DOS TRUE)
else()
    set(JQ_TARGET_DOS FALSE)
endif()

set(_saved_build_shared_libs "${BUILD_SHARED_LIBS}")
set(_saved_build_testing "${BUILD_TESTING}")
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF)
set(BUILD_TESTING OFF CACHE BOOL "" FORCE)
set(BUILD_TESTING OFF)
set(AUTO_WIN_MSVC_BUILD_TESTING OFF CACHE BOOL "" FORCE)
set(AUTO_WIN_MSVC_BUILD_TESTING OFF)

set(_jq_pre_dos_build "${CMAKE_CURRENT_SOURCE_DIR}/build_dos_watcom")
set(_jq_reuse_pre_dos FALSE)
if(JQ_TARGET_DOS
   AND NOT "${CMAKE_CURRENT_BINARY_DIR}" STREQUAL "${_jq_pre_dos_build}"
   AND EXISTS "${_jq_pre_dos_build}/_deps/oniguruma-build/onig.lib"
   AND EXISTS "${_jq_pre_dos_build}/_deps/oniguruma-src/src/oniguruma.h"
   AND EXISTS "${_jq_pre_dos_build}/jq_dos_compat.lib"
   AND EXISTS "${_jq_pre_dos_build}/src_gen/main.c")
    set(_jq_reuse_pre_dos TRUE)
endif()

# -----------------------------------------------------------------------------
# 1. Fetch Oniguruma (Regular Expression Engine)
# -----------------------------------------------------------------------------
add_compile_definitions(inline=__inline)
set(ENABLE_POSIX_API OFF CACHE BOOL "" FORCE)
set(ENABLE_BINARY_COMPATIBLE_POSIX_API OFF CACHE BOOL "" FORCE)
set(INSTALL_DOCUMENTATION OFF CACHE BOOL "" FORCE)
set(INSTALL_EXAMPLES OFF CACHE BOOL "" FORCE)
set(BUILD_TEST OFF CACHE BOOL "" FORCE)
set(BUILD_TEST OFF)
if(_jq_reuse_pre_dos)
    set(oniguruma_SOURCE_DIR "${_jq_pre_dos_build}/_deps/oniguruma-src")
    add_library(onig STATIC IMPORTED GLOBAL)
    set_target_properties(onig PROPERTIES
        IMPORTED_LOCATION "${_jq_pre_dos_build}/_deps/oniguruma-build/onig.lib"
        INTERFACE_COMPILE_DEFINITIONS "ONIG_STATIC=1"
    )
else()
    if(NOT DEFINED FETCHCONTENT_SOURCE_DIR_ONIGURUMA AND EXISTS "${_jq_pre_dos_build}/_deps/oniguruma-src/CMakeLists.txt")
        set(FETCHCONTENT_SOURCE_DIR_ONIGURUMA "${_jq_pre_dos_build}/_deps/oniguruma-src" CACHE PATH "" FORCE)
    endif()
    FetchContent_Declare(
        oniguruma
        URL https://github.com/kkos/oniguruma/releases/download/v6.9.9/onig-6.9.9.tar.gz
    )
    FetchContent_MakeAvailable(oniguruma)
    target_compile_definitions(onig PUBLIC ONIG_STATIC=1)
endif()

# -----------------------------------------------------------------------------
# 2. Load auto-win-msvc Compatibility Layer
# -----------------------------------------------------------------------------
if(NOT DEFINED FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC)
    if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/auto-win-msvc/CMakeLists.txt")
        get_filename_component(_awm_dir "${CMAKE_CURRENT_SOURCE_DIR}/auto-win-msvc" ABSOLUTE)
        set(FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC "${_awm_dir}" CACHE PATH "" FORCE)
    elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../auto-win-msvc/CMakeLists.txt")
        get_filename_component(_awm_dir "${CMAKE_CURRENT_SOURCE_DIR}/../auto-win-msvc" ABSOLUTE)
        set(FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC "${_awm_dir}" CACHE PATH "" FORCE)
    endif()
endif()
if(DEFINED FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC AND NOT DEFINED FETCHCONTENT_SOURCE_DIR_AUTO-WIN-MSVC)
    set(FETCHCONTENT_SOURCE_DIR_AUTO-WIN-MSVC "${FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC}" CACHE PATH "" FORCE)
endif()

if(JQ_TARGET_DOS)
    add_compile_definitions(ETIMEDOUT=60 EWOULDBLOCK=18)
endif()

if(_jq_reuse_pre_dos)
    if(DEFINED FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC)
        set(auto_win_msvc_SOURCE_DIR "${FETCHCONTENT_SOURCE_DIR_AUTO_WIN_MSVC}")
    elseif(EXISTS "${_jq_pre_dos_build}/_deps/auto_win_msvc-src/CMakeLists.txt")
        set(auto_win_msvc_SOURCE_DIR "${_jq_pre_dos_build}/_deps/auto_win_msvc-src")
    endif()
    set(JQ_DOS_FWD_DIR "${_jq_pre_dos_build}/dos_posix_fwd")
    add_library(jq_dos_compat STATIC IMPORTED GLOBAL)
    set_target_properties(jq_dos_compat PROPERTIES
        IMPORTED_LOCATION "${_jq_pre_dos_build}/jq_dos_compat.lib"
        INTERFACE_INCLUDE_DIRECTORIES "${JQ_DOS_FWD_DIR};${auto_win_msvc_SOURCE_DIR}/include"
    )
else()
    FetchContent_Declare(
        auto_win_msvc
        GIT_REPOSITORY https://github.com/SamuelMarks/auto-win-msvc.git
        GIT_TAG        master
    )
    FetchContent_MakeAvailable(auto_win_msvc)

    if(JQ_TARGET_DOS)
        if(TARGET auto-win-msvc)
            set_target_properties(auto-win-msvc PROPERTIES EXCLUDE_FROM_ALL TRUE)
        endif()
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
        file(WRITE "${JQ_DOS_FWD_DIR}/sys/time.h" "#include \"posix-time.h\"\n")
        file(WRITE "${JQ_DOS_FWD_DIR}/libgen.h" "#include \"posix-libgen.h\"\n")
        file(WRITE "${JQ_DOS_FWD_DIR}/getopt.h" "#include \"linux-getopt.h\"\n")
        file(WRITE "${JQ_DOS_FWD_DIR}/pthread.h"
            "#include <sys/types.h>\n#ifdef SCHED_PARAM_DEFINED\n#ifndef _SCHED_PARAM_DEFINED\n#define _SCHED_PARAM_DEFINED 1\n#endif\n#endif\n#include \"posix-pthread.h\"\n"
        )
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
        target_include_directories(jq_dos_compat PUBLIC
            "${JQ_DOS_FWD_DIR}"
            "${auto_win_msvc_SOURCE_DIR}/include"
        )
        target_compile_definitions(jq_dos_compat PRIVATE
            _SINGLE_THREAD=1
            AUTO_WIN_MSVC_MEGA_LIBRARY=1
        )
    endif()
endif()

# -----------------------------------------------------------------------------
# 3. Upstream jq Source Location Discovery & Declarative Patching
# -----------------------------------------------------------------------------
if(NOT DEFINED JQ_SOURCE_DIR)
    if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/jq/src/builtin.jq")
        get_filename_component(JQ_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/jq" ABSOLUTE)
    elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../jq/src/builtin.jq")
        get_filename_component(JQ_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../jq" ABSOLUTE)
    elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/build_dos_watcom/_deps/jq_upstream-src/src/builtin.jq")
        get_filename_component(JQ_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/build_dos_watcom/_deps/jq_upstream-src" ABSOLUTE)
    endif()
endif()

if(NOT DEFINED JQ_SOURCE_DIR OR NOT EXISTS "${JQ_SOURCE_DIR}/src/builtin.jq")
    FetchContent_Declare(
        jq_upstream
        URL https://github.com/jqlang/jq/releases/download/jq-1.8.2/jq-1.8.2.tar.gz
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

set(BUILD_SHARED_LIBS "${_saved_build_shared_libs}")
set(BUILD_TESTING "${_saved_build_testing}" CACHE BOOL "" FORCE)
set(BUILD_TESTING "${_saved_build_testing}")

# -----------------------------------------------------------------------------
# 4. Generate Build-Time Headers & Transform C99 Sources
# -----------------------------------------------------------------------------
if(_jq_reuse_pre_dos AND EXISTS "${_jq_pre_dos_build}/jq_generated/config.h")
    set(JQ_GEN_DIR "${_jq_pre_dos_build}/jq_generated")
else()
    set(JQ_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/jq_generated")
    file(MAKE_DIRECTORY "${JQ_GEN_DIR}")

    execute_process(
        COMMAND "${Python3_EXECUTABLE}" -m scripts.generate_jq_headers
                "--builtin-jq" "${JQ_SOURCE_DIR}/src/builtin.jq"
                "--out-dir" "${JQ_GEN_DIR}"
                "--version" "${JQ_VERSION}"
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        RESULT_VARIABLE _builtin_rc
    )
    if(NOT _builtin_rc EQUAL 0)
        message(FATAL_ERROR "Failed to generate jq headers and builtin.inc")
    endif()
endif()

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

if(_jq_reuse_pre_dos)
    set(JQ_TRANSFORMED_SOURCES)
    foreach(_raw_src ${JQ_RAW_SOURCES})
        get_filename_component(_raw_name "${_raw_src}" NAME)
        set(_pre_obj "${_jq_pre_dos_build}/CMakeFiles/jq.dir/src_gen/${_raw_name}.obj")
        if(NOT "${_raw_name}" STREQUAL "main.c" AND EXISTS "${_pre_obj}")
            set_source_files_properties("${_pre_obj}" PROPERTIES EXTERNAL_OBJECT TRUE GENERATED TRUE)
            list(APPEND JQ_TRANSFORMED_SOURCES "${_pre_obj}")
        else()
            list(APPEND JQ_TRANSFORMED_SOURCES "${_jq_pre_dos_build}/src_gen/${_raw_name}")
        endif()
    endforeach()
else()
    include("${auto_win_msvc_SOURCE_DIR}/cmake/AutoWinMsvcTransform.cmake")
    auto_win_msvc_transform_sources(
        OUTPUT_VAR JQ_TRANSFORMED_SOURCES
        SOURCES ${JQ_RAW_SOURCES}
        INCLUDE_DIRS "${JQ_SOURCE_DIR}/src" "${JQ_SOURCE_DIR}/vendor/decNumber"
    )
endif()

add_executable(jq ${JQ_TRANSFORMED_SOURCES})
if(CMAKE_C_COMPILER_ID MATCHES "Watcom")
    target_compile_options(jq PRIVATE
        -za99
        -ze
        -aa
        -fi=${JQ_GEN_DIR}/config.h
        -fi=${JQ_DOS_FWD_DIR}/posix-core.h
    )
    target_link_options(jq PRIVATE option stack=524288)
elseif(MSVC)
    target_compile_options(jq PRIVATE /W0 /FI${JQ_GEN_DIR}/config.h)
else()
    set_target_properties(jq PROPERTIES C_STANDARD 99 C_EXTENSIONS ON)
    target_compile_options(jq PRIVATE -w -include "${JQ_GEN_DIR}/config.h")
endif()

target_include_directories(jq PRIVATE
    "${JQ_GEN_DIR}"
    "${JQ_SOURCE_DIR}/src"
    "${JQ_SOURCE_DIR}/vendor"
    "${JQ_SOURCE_DIR}/vendor/decNumber"
    "${oniguruma_SOURCE_DIR}/src"
    "${auto_win_msvc_SOURCE_DIR}/include"
)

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
    HAVE_ISATTY=1
    HAVE_SETENV=1
    HAVE_SETLOCALE=1
    HAVE_ATEXIT=1
    HAVE_PTHREAD_KEY_CREATE=1
    HAVE_PTHREAD_ONCE=1
    posix_fopen=jq_posix_fopen
)

if(JQ_TARGET_DOS)
    target_compile_definitions(jq PRIVATE
        HAVE_FORK=0
        HAVE_PIPE=0
        _SINGLE_THREAD=1
    )
    target_link_libraries(jq PRIVATE
        onig
        jq_dos_compat
    )
else()
    target_link_libraries(jq PRIVATE
        onig
        auto-win-msvc
    )
endif()

if(WIN32)
    target_link_libraries(jq PRIVATE shlwapi)
endif()

# -----------------------------------------------------------------------------
# 5. Install Rules & CPack Configuration
# -----------------------------------------------------------------------------
install(TARGETS jq RUNTIME DESTINATION bin)
if(JQ_TARGET_DOS AND DEFINED ENV{WATCOM})
    if(EXISTS "$ENV{WATCOM}/binw/dos32a.exe")
        install(FILES "$ENV{WATCOM}/binw/dos32a.exe" DESTINATION bin)
    endif()
    if(EXISTS "$ENV{WATCOM}/binw/dos4gw.exe")
        install(FILES "$ENV{WATCOM}/binw/dos4gw.exe" DESTINATION bin)
    endif()
endif()
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/README.md")
    install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/README.md" DESTINATION .)
endif()
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE-APACHE")
    install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE-APACHE" DESTINATION .)
endif()
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE-MIT")
    install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE-MIT" DESTINATION .)
endif()
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE-CC0")
    install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE-CC0" DESTINATION .)
endif()

include("${CMAKE_CURRENT_SOURCE_DIR}/CPackConfig.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/CPackSourceConfig.cmake")
include(CPack)

# -----------------------------------------------------------------------------
# 6. CTest Functional Verification Suite
# -----------------------------------------------------------------------------
if(JQ_TARGET_DOS AND CMAKE_CROSSCOMPILING_EMULATOR AND NOT "${CMAKE_CROSSCOMPILING_EMULATOR}" MATCHES "msdos_ctest_emulator\\.rb")
    set(JQ_DOS_EMULATOR_RB "${CMAKE_CURRENT_BINARY_DIR}/jq_dos_ctest_emulator.rb")
    file(WRITE "${JQ_DOS_EMULATOR_RB}"
"#!/usr/bin/env ruby
# frozen_string_literal: true

require \"digest\"
require \"fileutils\"
require \"tempfile\"

bento_candidates = [
  ENV[\"BENTO_LIB_DIR\"],
  File.expand_path(\"../bento/lib\", \"${CMAKE_CURRENT_SOURCE_DIR}\"),
  File.expand_path(\"../../bento/lib\", \"${CMAKE_CURRENT_SOURCE_DIR}\")
].compact
bento_candidates.each do |dir|
  \$LOAD_PATH.unshift(dir) if File.directory?(dir) && !\$LOAD_PATH.include?(dir)
end

vagrantfile_p = \"${CMAKE_CURRENT_SOURCE_DIR}/vagrant/dos/Vagrantfile\"
load vagrantfile_p if !defined?(MSDOSOpenWatcomCI) && File.exist?(vagrantfile_p)

exe_path = ARGV.shift
abort(\"Usage: jq_dos_ctest_emulator.rb <dos-exe> [args...]\") unless exe_path && File.exist?(exe_path)

bs          = [92].pack(\"C\")
dos_flavor  = (ENV[\"DOS_FLAVOR\"] || \"msdos\").downcase
dos_ver     = ENV[\"DOS_VERSION\"] || (dos_flavor == \"msdos\" ? \"4.0\" : \"1.3\")
serial_host = ENV[\"DOS_SERIAL_HOST\"] || ENV[\"MSDOS_SERIAL_HOST\"] || ENV[\"FREEDOS_SERIAL_HOST\"] || \"127.0.0.1\"
serial_port = (ENV[\"DOS_SERIAL_PORT\"] || ENV[\"MSDOS_SERIAL_PORT\"] || ENV[\"FREEDOS_SERIAL_PORT\"] || (dos_flavor == \"msdos\" ? \"2324\" : \"2323\")).to_i
is_v4       = (dos_flavor != \"msdos\") || dos_ver.to_s.start_with?(\"4\")
cache_dir   = \"${CMAKE_CURRENT_BINARY_DIR}/.dos_guest_cache\"
FileUtils.mkdir_p(cache_dir)

if dos_flavor == \"msdos\"
  require \"bento/vagrant_msdos\"
  cfg = Bento::VagrantMsdos::Config.new
  cfg.host = serial_host
  cfg.port = serial_port
  cfg.dos_version = dos_ver
  cfg.finalize!
  vm_s   = Struct.new(:communicator, :guest).new(:msdos, :msdos)
  conf_s = Struct.new(:vm, :msdos).new(vm_s, cfg)
  mach_s = Struct.new(:config, :data_dir).new(conf_s, nil)
  comm   = Bento::VagrantMsdos::Communicator.new(mach_s)
else
  require \"bento/vagrant_freedos\"
  cfg = Bento::VagrantFreedos::Config.new
  cfg.host = serial_host
  cfg.port = serial_port
  cfg.finalize!
  vm_s   = Struct.new(:communicator, :guest).new(:freedos, :freedos)
  conf_s = Struct.new(:vm, :freedos).new(vm_s, cfg)
  mach_s = Struct.new(:config, :data_dir).new(conf_s, nil)
  comm   = Bento::VagrantFreedos::Communicator.new(mach_s)
end

begin
  raw_stem = File.basename(exe_path, \".*\").upcase.gsub(/[^A-Z0-9_]/, \"\")[0, 8]
  raw_stem = \"DOSTEST\" if raw_stem.empty?
  dos_name = \"\#{raw_stem}.EXE\"
  dos_dir  = is_v4 ? \"C:\#{bs}TEMP\" : \"C:\"
  dos_path = \"\#{dos_dir}\#{bs}\#{dos_name}\"
  cmd_exe  = is_v4 ? dos_path : dos_name

  if is_v4
    comm.execute(\"IF NOT EXIST C:\#{bs}TEMP\#{bs}NUL MKDIR C:\#{bs}TEMP\", error_check: false)
  end

  dos32a_stamp = File.join(cache_dir, \"DOS32A.stamped\")
  unless File.exist?(dos32a_stamp)
    if ENV[\"DOS_TARGET_ARCH\"].to_s.upcase != \"I386\" && ENV[\"WATCOM\"]
      d32_src = [
        File.join(ENV[\"WATCOM\"], \"binw\", \"dos32a.exe\"),
        File.join(ENV[\"WATCOM\"], \"binw\", \"DOS32A.EXE\")
      ].find { |p| File.file?(p) }
      if d32_src
        raw_d32 = File.binread(d32_src)
        d32_bytes = is_v4 ? raw_d32 : MSDOSOpenWatcomCI.patch_dos32a_for_legacy_dos(raw_d32)
        dest_d32 = is_v4 ? \"C:\#{bs}BENTO\#{bs}DOS32A.EXE\" : \"C:\#{bs}DOS32A.EXE\"
        Tempfile.create([\"dos32a_staged\", \".exe\"]) do |tf|
          tf.binmode
          tf.write(d32_bytes)
          tf.flush
          comm.fast_upload_file!(tf.path, dest_d32)
        end
      end
    end
    File.write(dos32a_stamp, \"ok\")
  end

  exe_sha = Digest::SHA256.file(exe_path).hexdigest
  stamp_file = File.join(cache_dir, \"\#{dos_name}.sha256\")
  unless File.exist?(stamp_file) && File.read(stamp_file).strip == exe_sha
    comm.fast_upload_file!(exe_path, dos_path)
    File.write(stamp_file, exe_sha)
  end

  dos_args = []
  filter_staged = false
  ARGV.each do |arg|
    is_complex_filter = (%w[| \" ' { } [ ]].any? { |c| arg.include?(c) } || arg.include?(\" \"))
    if raw_stem == \"JQ\" && !filter_staged && !arg.start_with?(\"-\") && is_complex_filter
      flt_upload = \"\#{dos_dir}\#{bs}JQFLT.JQ\"
      flt_arg    = is_v4 ? flt_upload : \"JQFLT.JQ\"
      Tempfile.create([\"jqflt\", \".jq\"]) do |tf|
        tf.binmode
        tf.write(\"\#{arg}\\r\\n\")
        tf.flush
        comm.fast_upload_file!(tf.path, flt_upload)
      end
      dos_args << \"-f\" << flt_arg
      filter_staged = true
    else
      dos_args << arg
    end
  end

  arg_str = dos_args.join(\" \")
  dos32a_bin = is_v4 ? \"C:\#{bs}BENTO\#{bs}DOS32A.EXE\" : \"DOS32A.EXE\"
  run_line = arg_str.empty? ? \"\#{dos32a_bin} \#{cmd_exe}\" : \"\#{dos32a_bin} \#{cmd_exe} \#{arg_str}\"

  captured = +\"\"
  exit_code = comm.execute(run_line, error_check: false) do |_type, data|
    captured << data
    \$stdout.print(data)
    \$stdout.flush
  end
  if captured.include?(\"DOS/32A fatal\") || captured.include?(\"DOS/32A run-time\") || captured.include?(\"Program too big\")
    exit(1)
  end
  exit(exit_code.to_i)
ensure
  comm.send(:close_socket) if defined?(comm) && comm && comm.respond_to?(:close_socket, true)
end
")
    set_target_properties(jq PROPERTIES
        CROSSCOMPILING_EMULATOR "/usr/bin/env;ruby;${JQ_DOS_EMULATOR_RB}"
    )
endif()

if(BUILD_TESTING)
    add_test(NAME jq_version COMMAND jq --version)
    add_test(NAME jq_null_input COMMAND jq -n "{a: 1, b: [2, 3]}")
    add_test(NAME jq_math_filter COMMAND jq -n "[1, 2, 3] | map(. * 2) | add")
    add_test(NAME jq_iso8601_date COMMAND jq -n "1793889045 | todateiso8601 | fromdateiso8601")
    add_test(NAME jq_regex_test COMMAND jq -e -n "123 | tostring | test(\"^[0-9]+$\")")
endif()
