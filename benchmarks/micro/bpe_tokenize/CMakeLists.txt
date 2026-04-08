add_executable(bench_bpe_tokenize main.cpp)
target_link_libraries(bench_bpe_tokenize PRIVATE agentmark_common)
target_include_directories(bench_bpe_tokenize PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
