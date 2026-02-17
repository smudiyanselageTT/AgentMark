add_executable(bench_edge_voice main.cpp)
target_link_libraries(bench_edge_voice PRIVATE agentmark_common)
target_include_directories(bench_edge_voice PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
