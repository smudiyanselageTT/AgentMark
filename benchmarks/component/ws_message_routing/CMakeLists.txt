add_executable(bench_ws_message_routing main.cpp)
target_link_libraries(bench_ws_message_routing PRIVATE agentmark_common)
target_include_directories(bench_ws_message_routing PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
