cmake_minimum_required(VERSION 3.20)
project(openfield LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(OPENFIELD_BUILD_TESTS "Build the Catch2 C++ test suite" OFF)
option(OPENFIELD_ENABLE_SANITIZERS "Build openfield_core with ASan/UBSan" OFF)

add_subdirectory(engine)
add_subdirectory(bindings)

if(OPENFIELD_BUILD_TESTS)
  enable_testing()
  add_subdirectory(engine/tests)
endif()
