add_executable(bench_vocab_sampling main.cpp)
target_link_libraries(bench_vocab_sampling PRIVATE agentmark_common)
target_include_directories(bench_vocab_sampling PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
