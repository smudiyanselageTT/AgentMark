add_executable(bench_rag_embedding main.cpp)
target_link_libraries(bench_rag_embedding PRIVATE agentmark_common)
target_include_directories(bench_rag_embedding PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
