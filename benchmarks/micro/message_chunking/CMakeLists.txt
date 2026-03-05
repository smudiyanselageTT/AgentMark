add_executable(bench_message_chunking main.cpp)
target_link_libraries(bench_message_chunking PRIVATE agentmark_common)
target_include_directories(bench_message_chunking PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
