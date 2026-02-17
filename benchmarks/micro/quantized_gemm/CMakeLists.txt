add_executable(bench_quantized_gemm main.cpp)
target_link_libraries(bench_quantized_gemm PRIVATE agentmark_common)
target_include_directories(bench_quantized_gemm PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
