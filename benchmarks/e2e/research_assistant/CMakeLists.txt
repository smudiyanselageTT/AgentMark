add_executable(bench_research_assistant main.cpp)
target_link_libraries(bench_research_assistant PRIVATE agentmark_common hnswlib)
target_include_directories(bench_research_assistant PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${hnswlib_SOURCE_DIR}
)
