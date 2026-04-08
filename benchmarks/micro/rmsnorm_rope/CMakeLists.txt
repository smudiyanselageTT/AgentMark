add_executable(bench_rmsnorm_rope main.cpp)
target_link_libraries(bench_rmsnorm_rope PRIVATE agentmark_common)
target_include_directories(bench_rmsnorm_rope PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
