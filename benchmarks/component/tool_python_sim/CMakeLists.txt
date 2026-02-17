add_executable(bench_tool_python_sim main.cpp)
target_link_libraries(bench_tool_python_sim PRIVATE agentmark_common)
target_include_directories(bench_tool_python_sim PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
