add_executable(bench_kv_cache_ops main.cpp)
target_link_libraries(bench_kv_cache_ops PRIVATE agentmark_common)
target_include_directories(bench_kv_cache_ops PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
