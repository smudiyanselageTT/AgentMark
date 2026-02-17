# Worker binary: executed by the sandbox benchmark (simulates WASM execution)
add_executable(sandbox_worker worker.cpp)
target_link_libraries(sandbox_worker PRIVATE)

# Benchmark: spawn worker repeatedly and measure roundtrip (default: process-based)
add_executable(bench_tool_wasm_sandbox main.cpp)
target_link_libraries(bench_tool_wasm_sandbox PRIVATE agentmark_common)
target_include_directories(bench_tool_wasm_sandbox PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)

# Optional: WAMR-based WASM sandbox (build with -DAGENTMARK_USE_WAMR=ON)
# Requires FetchContent to download wasm-micro-runtime; same verification as process worker.
option(AGENTMARK_USE_WAMR "Build WAMR-based WASM sandbox benchmark (optional)" ON)
if(AGENTMARK_USE_WAMR)
  enable_language(C)
  include(FetchContent)
  FetchContent_Declare(
    wasm-micro-runtime
    GIT_REPOSITORY https://github.com/bytecodealliance/wasm-micro-runtime.git
    GIT_TAG WAMR-2.4.4
  )
  FetchContent_Populate(wasm-micro-runtime)
  set(WAMR_ROOT_DIR ${wasm-micro-runtime_SOURCE_DIR} PARENT_SCOPE)
  set(WAMR_ROOT_DIR ${wasm-micro-runtime_SOURCE_DIR})
  string(TOLOWER ${CMAKE_SYSTEM_NAME} WAMR_PLATFORM)
  if(CMAKE_SYSTEM_NAME STREQUAL "Darwin")
    set(WAMR_BUILD_PLATFORM "darwin")
  elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set(WAMR_BUILD_PLATFORM "linux")
  elseif(CMAKE_SYSTEM_NAME STREQUAL "Windows")
    set(WAMR_BUILD_PLATFORM "windows")
  else()
    set(WAMR_BUILD_PLATFORM "${WAMR_PLATFORM}")
  endif()
  set(WAMR_BUILD_INTERP 1)
  set(WAMR_BUILD_FAST_INTERP 1)
  set(WAMR_BUILD_AOT 0)
  set(WAMR_BUILD_JIT 0)
  set(WAMR_BUILD_LIBC_BUILTIN 1)
  set(WAMR_BUILD_LIBC_WASI 0)
  set(WAMR_BUILD_SIMD 0)
  include(${WAMR_ROOT_DIR}/build-scripts/runtime_lib.cmake)
  add_library(wamr_agentmark_runtime STATIC ${WAMR_RUNTIME_LIB_SOURCE})
  target_include_directories(wamr_agentmark_runtime PUBLIC ${IWASM_DIR}/include ${SHARED_DIR})
  target_link_libraries(wamr_agentmark_runtime PUBLIC -lm -ldl)
  add_executable(bench_tool_wasm_sandbox_wamr main_wamr.cpp)
  target_compile_definitions(bench_tool_wasm_sandbox_wamr PRIVATE AGENTMARK_WAMR_AVAILABLE)
  target_link_libraries(bench_tool_wasm_sandbox_wamr PRIVATE agentmark_common wamr_agentmark_runtime)
  target_include_directories(bench_tool_wasm_sandbox_wamr PRIVATE
    ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  )
endif()
