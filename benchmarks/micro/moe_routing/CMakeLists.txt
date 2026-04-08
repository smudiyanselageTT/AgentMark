add_executable(bench_moe_routing main.cpp)
target_link_libraries(bench_moe_routing PRIVATE agentmark_common)
target_include_directories(bench_moe_routing PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
