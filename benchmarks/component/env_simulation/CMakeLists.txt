add_executable(bench_env_simulation main.cpp)
target_link_libraries(bench_env_simulation PRIVATE agentmark_common)
target_include_directories(bench_env_simulation PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
