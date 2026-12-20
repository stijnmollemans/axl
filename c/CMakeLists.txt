# AXL C core. Originated by Stijn Mollemans. Apache-2.0.
# Works with MSVC, clang-cl, MinGW, GCC and Clang; Windows, Linux, macOS, cross toolchains.
#   cmake -B build && cmake --build build && ctest --test-dir build
cmake_minimum_required(VERSION 3.13)
project(axl VERSION 0.8.1 LANGUAGES C)

option(AXL_ASM "Use assembly hot paths where available (GCC/Clang-style assemblers)" OFF)
option(AXL_HYBRID "Hybrid handshakes: X25519 + ML-KEM-768 (vendored mlkem-native). OFF for the Nano profile" ON)
option(AXL_FORTRAN "Build and test the Fortran binding" OFF)
option(AXL_TESTS "Build tests and benchmarks" ON)
option(AXL_NO_OS_RNG "No operating-system random source (bare metal; register one with axl_set_random)" OFF)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_library(axl STATIC
  src/axl_cbor.c src/axl_msg.c src/axl_noise.c src/axl_token.c
  src/axl_session.c src/axl_crypto.c src/axl_util.c src/axl_pico.c src/axl_guard.c
  third_party/monocypher/monocypher.c third_party/monocypher/monocypher-ed25519.c
  third_party/blake2/axl_blake2s.c)
target_include_directories(axl PUBLIC include
  PRIVATE src third_party/monocypher third_party/blake2 third_party/mlkem-native)
if(AXL_HYBRID)
  target_sources(axl PRIVATE third_party/mlkem-native/axl_mlkem.c)
  # PUBLIC: the handshake state in axl.h is larger with AXL_HYBRID, so applications need it too
  target_compile_definitions(axl PUBLIC AXL_HYBRID)
endif()
if(WIN32 AND NOT AXL_NO_OS_RNG)
  target_link_libraries(axl PUBLIC bcrypt)
endif()
if(AXL_NO_OS_RNG)
  target_compile_definitions(axl PRIVATE AXL_NO_OS_RNG)
endif()
if(MSVC)
  target_compile_options(axl PRIVATE /W3)
else()
  target_compile_options(axl PRIVATE -Wall -Wextra)
endif()

if(AXL_ASM AND NOT MSVC)
  string(TOLOWER "${CMAKE_SYSTEM_PROCESSOR}" _cpu)
  set(_asm "")
  if(_cpu MATCHES "x86_64|amd64")
    set(_asm asm/x86_64/axl_hot.S)
    set(_name x86_64)
  elseif(_cpu MATCHES "aarch64|arm64")
    set(_asm asm/aarch64/axl_hot.S)
    set(_name aarch64)
  elseif(_cpu MATCHES "riscv64")
    set(_asm asm/riscv64/axl_hot.S)
    set(_name riscv64)
  elseif(_cpu MATCHES "cortex-m[3-9]|armv7e?m|armv8m")
    set(_asm asm/armv7m/axl_hot.S)
    set(_name armv7m)
  endif()
  if(_asm)
    enable_language(ASM)
    target_sources(axl PRIVATE ${_asm})
    target_compile_definitions(axl PUBLIC AXL_ASM AXL_ASM_NAME="${_name}")
    message(STATUS "AXL: assembly hot paths for ${_name}")
  else()
    message(STATUS "AXL: no assembly for ${CMAKE_SYSTEM_PROCESSOR}, using C")
  endif()
endif()

if(AXL_TESTS)
  enable_testing()
  add_executable(test_axl tests/test_axl.c)
  target_link_libraries(test_axl axl)
  target_include_directories(test_axl PRIVATE tests third_party/monocypher)
  add_test(NAME axl_vectors COMMAND test_axl)

  add_executable(axl_bench bench/bench.c)
  target_link_libraries(axl_bench axl)

  if(AXL_FORTRAN)
    enable_language(Fortran)
    add_executable(test_axl_f fortran/axl.f90 fortran/test_axl.f90)
    target_link_libraries(test_axl_f axl)
    add_test(NAME axl_fortran COMMAND test_axl_f)
  endif()
endif()
