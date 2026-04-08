add_executable(bench_context_compaction main.cpp)
target_link_libraries(bench_context_compaction PRIVATE agentmark_common)
target_include_directories(bench_context_compaction PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
