add_executable(bench_conversation_tree main.cpp)
target_link_libraries(bench_conversation_tree PRIVATE agentmark_common)
target_include_directories(bench_conversation_tree PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
