add_executable(bench_tokenizer main.cpp)
target_link_libraries(bench_tokenizer PRIVATE agentmark_common)
target_include_directories(bench_tokenizer PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
