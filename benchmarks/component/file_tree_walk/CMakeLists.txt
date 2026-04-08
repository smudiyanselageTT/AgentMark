add_executable(bench_file_tree_walk main.cpp)
target_link_libraries(bench_file_tree_walk PRIVATE agentmark_common)
target_include_directories(bench_file_tree_walk PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
