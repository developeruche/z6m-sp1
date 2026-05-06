cmake_minimum_required(VERSION 3.28)

cmake_policy(SET CMP0169 OLD)
include(FetchContent)

# ── Fetch zilkworm (same tag as ere-guests/cpp) ────────────────────────────────
FetchContent_Declare(
    zilkworm
    GIT_REPOSITORY https://github.com/developeruche/zilkworm.git
    GIT_TAG        feat/spec-v0.1
    GIT_SHALLOW    TRUE
)
FetchContent_GetProperties(zilkworm)
if(NOT zilkworm_POPULATED)
    FetchContent_Populate(zilkworm)
endif()

# Bootstrap Cable before project()
include(${zilkworm_SOURCE_DIR}/third_party/evmone/cmake/cable/bootstrap.cmake)
include(CableBuildType)
cable_set_build_type(DEFAULT Release CONFIGURATION_TYPES Release)

project(z6m_guest C CXX ASM)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_EXTENSIONS OFF)

# SP1 define — activates accelerated ecalls in zilkworm
add_compile_definitions(SP1)

set(SILKWORM_MAIN_DIR "${zilkworm_SOURCE_DIR}")
set(SW_BIN "${CMAKE_BINARY_DIR}/zilkworm")

# sp1_syscalls.hpp is included by evmone + zilk_core when SP1 is defined.
# It must be on the global include path BEFORE any subdirectory is added.
include_directories("${CMAKE_CURRENT_SOURCE_DIR}/src/include")

add_subdirectory("${zilkworm_SOURCE_DIR}/third_party" "${SW_BIN}/third_party")
add_subdirectory("${zilkworm_SOURCE_DIR}/zilk_core"   "${SW_BIN}/zilk_core")

# Fetch the z6m core library (stateless.cpp / ssz.hpp / etc.)
FetchContent_Declare(
    z6m_core
    GIT_REPOSITORY https://github.com/developeruche/ere-guests.git
    GIT_TAG        feat/zilkworm
    GIT_SHALLOW    TRUE
    SOURCE_SUBDIR  cpp/core
)
FetchContent_MakeAvailable(z6m_core)

set(LINKER_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/elf64lriscv.xn")

add_executable(z6m_guest
    src/sp1_entrypoint.S
    src/sp1_runtime.cpp
    src/main.cpp
    src/memmove.cpp
)

target_include_directories(z6m_guest PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src/include"
    "${zilkworm_SOURCE_DIR}/third_party/evmone/lib"
)

target_link_libraries(z6m_guest PRIVATE
    z6m_core
    silkworm_dev
    silkworm_core
    evmone
    blst::blst
    stdc++ c m gcc nosys
)

target_link_options(z6m_guest PRIVATE
    -nostdlib
    -nostartfiles
    -T${LINKER_SCRIPT}
    -z norelro
    -Wl,--gc-sections
    -Wl,-e,_start
)

execute_process(
    COMMAND ${CMAKE_C_COMPILER} -march=rv64im -mabi=lp64 -print-sysroot
    OUTPUT_VARIABLE _SYSROOT OUTPUT_STRIP_TRAILING_WHITESPACE
)
execute_process(
    COMMAND ${CMAKE_C_COMPILER} -march=rv64im -mabi=lp64 -print-multi-directory
    OUTPUT_VARIABLE _MULTIDIR OUTPUT_STRIP_TRAILING_WHITESPACE
)
execute_process(
    COMMAND ${CMAKE_C_COMPILER} -march=rv64im -mabi=lp64 -print-libgcc-file-name
    OUTPUT_VARIABLE _LIBGCC_FILE OUTPUT_STRIP_TRAILING_WHITESPACE
)
get_filename_component(_LIBGCC_DIR "${_LIBGCC_FILE}" DIRECTORY)
target_link_directories(z6m_guest PRIVATE
    "${_SYSROOT}/lib/${_MULTIDIR}"
    "${_LIBGCC_DIR}"
)

target_compile_options(z6m_guest PRIVATE
    -fno-asynchronous-unwind-tables
    $<$<COMPILE_LANGUAGE:CXX>:
        -fno-exceptions
        -fno-rtti
        -Wno-unused-parameter
        -Wno-missing-field-initializers
        -Wno-unused-variable
        -Wno-narrowing
        -Wno-register
        -Wno-psabi
    >
)

set_target_properties(z6m_guest PROPERTIES
    SUFFIX ".elf"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
)

# Locate objcopy from the same xPack bin dir as the compiler.
# We cannot rely on PATH for xPack tools, so derive the path from the
# compiler executable that the toolchain file already found.
get_filename_component(_RISCV_BIN "${CMAKE_C_COMPILER}" DIRECTORY)
set(OBJCOPY "${_RISCV_BIN}/riscv-none-elf-objcopy")
if(NOT EXISTS "${OBJCOPY}")
    message(FATAL_ERROR "riscv-none-elf-objcopy not found in ${_RISCV_BIN}")
endif()

add_custom_command(TARGET z6m_guest POST_BUILD
    COMMAND ${OBJCOPY} -O binary
        "$<TARGET_FILE:z6m_guest>" "${CMAKE_BINARY_DIR}/z6m_guest.bin"
    COMMENT "Creating flat binary"
)
