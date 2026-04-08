add_executable(bench_causal_attention main.cpp)
target_link_libraries(bench_causal_attention PRIVATE agentmark_common)
target_include_directories(bench_causal_attention PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
