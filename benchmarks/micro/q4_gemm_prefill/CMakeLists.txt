add_executable(bench_q4_gemm_prefill main.cpp)
target_link_libraries(bench_q4_gemm_prefill PRIVATE agentmark_common)
target_include_directories(bench_q4_gemm_prefill PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
