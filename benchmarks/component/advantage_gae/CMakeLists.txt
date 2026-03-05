add_executable(bench_advantage_gae main.cpp)
target_link_libraries(bench_advantage_gae PRIVATE agentmark_common)
target_include_directories(bench_advantage_gae PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
