add_executable(bench_rag_vector_search main.cpp)
target_link_libraries(bench_rag_vector_search PRIVATE agentmark_common hnswlib)
target_include_directories(bench_rag_vector_search PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${hnswlib_SOURCE_DIR}
)
