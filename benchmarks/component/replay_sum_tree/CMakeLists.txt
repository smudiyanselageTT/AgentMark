add_executable(bench_replay_sum_tree main.cpp)
target_link_libraries(bench_replay_sum_tree PRIVATE agentmark_common)
target_include_directories(bench_replay_sum_tree PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
