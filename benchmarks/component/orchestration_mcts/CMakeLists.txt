add_executable(bench_orchestration_mcts main.cpp)
target_link_libraries(bench_orchestration_mcts PRIVATE agentmark_common)
target_include_directories(bench_orchestration_mcts PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
