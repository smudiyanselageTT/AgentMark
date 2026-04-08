cmake_minimum_required(VERSION 3.20)
project(AgentMark VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Platform detection
if(CMAKE_SYSTEM_PROCESSOR MATCHES "x86_64|AMD64")
  set(AGENTMARK_ARCH "x86_64")
elseif(CMAKE_SYSTEM_PROCESSOR MATCHES "aarch64|arm64|ARM64")
  set(AGENTMARK_ARCH "arm64")
else()
  set(AGENTMARK_ARCH "unknown")
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  set(AGENTMARK_OS "linux")
elseif(CMAKE_SYSTEM_NAME STREQUAL "Darwin")
  set(AGENTMARK_OS "darwin")
elseif(CMAKE_SYSTEM_NAME STREQUAL "Windows")
  set(AGENTMARK_OS "windows")
else()
  set(AGENTMARK_OS "unknown")
endif()

# Compiler flags
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
  if(AGENTMARK_ARCH STREQUAL "x86_64" AND NOT DEFINED AGENTMARK_EXTRA_CXX_FLAGS)
    add_compile_options(-march=native)
  endif()
endif()

# Profile-driven extra flags (set by harness via -DAGENTMARK_EXTRA_CXX_FLAGS="...")
if(DEFINED AGENTMARK_EXTRA_CXX_FLAGS AND NOT AGENTMARK_EXTRA_CXX_FLAGS STREQUAL "")
  separate_arguments(_AM_EXTRA UNIX_COMMAND "${AGENTMARK_EXTRA_CXX_FLAGS}")
  add_compile_options(${_AM_EXTRA})
  message(STATUS "AgentMark extra CXX flags: ${AGENTMARK_EXTRA_CXX_FLAGS}")
endif()

# Optional: build type
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

# Export config for benchmarks
set(AGENTMARK_ROOT ${CMAKE_CURRENT_SOURCE_DIR})
set(AGENTMARK_BINARY_DIR ${CMAKE_CURRENT_BINARY_DIR})

# Third-party: FetchContent
include(FetchContent)

# Googletest (for tests)
FetchContent_Declare(
  googletest
  GIT_REPOSITORY https://github.com/google/googletest.git
  GIT_TAG v1.14.0
)
set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(googletest)

# simdjson
FetchContent_Declare(
  simdjson
  GIT_REPOSITORY https://github.com/simdjson/simdjson.git
  GIT_TAG v3.6.2
)
set(SIMDJSON_BUILD_TESTS OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(simdjson)

# nlohmann/json (header-only)
FetchContent_Declare(
  nlohmann_json
  GIT_REPOSITORY https://github.com/nlohmann/json.git
  GIT_TAG v3.11.3
)
FetchContent_MakeAvailable(nlohmann_json)

# RE2
FetchContent_Declare(
  re2
  GIT_REPOSITORY https://github.com/google/re2.git
  GIT_TAG 2024-06-01
)
set(RE2_BUILD_TESTING OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(re2)

# cmark (CommonMark C reference implementation for markdown parsing)
FetchContent_Declare(
  cmark
  GIT_REPOSITORY https://github.com/commonmark/cmark.git
  GIT_TAG 0.31.1
)
set(CMARK_TESTS OFF CACHE BOOL "" FORCE)
set(CMARK_SHARED OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(cmark)

# dtl (Diff Template Library, header-only)
FetchContent_Declare(
  dtl
  GIT_REPOSITORY https://github.com/cubicdaiya/dtl.git
  GIT_TAG v1.21
)
FetchContent_GetProperties(dtl)
if(NOT dtl_POPULATED)
  FetchContent_Populate(dtl)
endif()

# valijson (JSON Schema validation, header-only)
FetchContent_Declare(
  valijson
  GIT_REPOSITORY https://github.com/tristanpenman/valijson.git
  GIT_TAG v1.0.2
)
FetchContent_GetProperties(valijson)
if(NOT valijson_POPULATED)
  FetchContent_Populate(valijson)
endif()

# stb (single-header image decode)
FetchContent_Declare(
  stb
  GIT_REPOSITORY https://github.com/nothings/stb.git
  GIT_TAG master
)
FetchContent_GetProperties(stb)
if(NOT stb_POPULATED)
  FetchContent_Populate(stb)
endif()

# tree-sitter runtime (C library for incremental parsing)
FetchContent_Declare(
  tree_sitter
  GIT_REPOSITORY https://github.com/tree-sitter/tree-sitter.git
  GIT_TAG v0.22.6
)
FetchContent_GetProperties(tree_sitter)
if(NOT tree_sitter_POPULATED)
  FetchContent_Populate(tree_sitter)
endif()
add_library(tree_sitter_runtime STATIC ${tree_sitter_SOURCE_DIR}/lib/src/lib.c)
target_include_directories(tree_sitter_runtime PUBLIC ${tree_sitter_SOURCE_DIR}/lib/include)
target_include_directories(tree_sitter_runtime PRIVATE ${tree_sitter_SOURCE_DIR}/lib/src)
set_target_properties(tree_sitter_runtime PROPERTIES C_STANDARD 11)

# tree-sitter-json grammar
FetchContent_Declare(
  tree_sitter_json_grammar
  GIT_REPOSITORY https://github.com/tree-sitter/tree-sitter-json.git
  GIT_TAG v0.21.0
)
FetchContent_GetProperties(tree_sitter_json_grammar)
if(NOT tree_sitter_json_grammar_POPULATED)
  FetchContent_Populate(tree_sitter_json_grammar)
endif()
add_library(tree_sitter_json_lang STATIC ${tree_sitter_json_grammar_SOURCE_DIR}/src/parser.c)
target_include_directories(tree_sitter_json_lang PRIVATE ${tree_sitter_SOURCE_DIR}/lib/include)
target_include_directories(tree_sitter_json_lang PRIVATE ${tree_sitter_json_grammar_SOURCE_DIR}/src)
set_target_properties(tree_sitter_json_lang PROPERTIES C_STANDARD 11)

# hnswlib (header-only + one .cc; use our interface to avoid old CMake)
FetchContent_Declare(
  hnswlib
  GIT_REPOSITORY https://github.com/nmslib/hnswlib.git
  GIT_TAG v0.7.0
)
# SQLite3 amalgamation
FetchContent_Declare(
  sqlite3
  URL https://www.sqlite.org/2024/sqlite-amalgamation-3450100.zip
)
FetchContent_MakeAvailable(sqlite3)
add_library(sqlite3_lib STATIC ${sqlite3_SOURCE_DIR}/sqlite3.c)
target_include_directories(sqlite3_lib PUBLIC ${sqlite3_SOURCE_DIR})
set_target_properties(sqlite3_lib PROPERTIES C_STANDARD 11)
if(UNIX)
  target_link_libraries(sqlite3_lib PRIVATE dl pthread)
endif()

FetchContent_GetProperties(hnswlib)
if(NOT hnswlib_POPULATED)
  FetchContent_Populate(hnswlib)
endif()
file(GLOB HNSWLIB_SRCS "${hnswlib_SOURCE_DIR}/*.cc")
if(HNSWLIB_SRCS)
  add_library(hnswlib ${HNSWLIB_SRCS})
  target_include_directories(hnswlib PUBLIC ${hnswlib_SOURCE_DIR})
else()
  add_library(hnswlib INTERFACE)
  target_include_directories(hnswlib INTERFACE ${hnswlib_SOURCE_DIR})
endif()

# Subdirectories
add_subdirectory(benchmarks/common)
add_subdirectory(benchmarks/micro)
add_subdirectory(benchmarks/component)
add_subdirectory(benchmarks/e2e)
add_subdirectory(tests)
add_test(NAME test_common COMMAND test_common)

# Enable testing
enable_testing()
