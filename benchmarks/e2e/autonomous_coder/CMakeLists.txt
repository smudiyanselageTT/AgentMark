add_executable(bench_autonomous_coder main.cpp)
target_link_libraries(bench_autonomous_coder PRIVATE agentmark_common)
target_include_directories(bench_autonomous_coder PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
