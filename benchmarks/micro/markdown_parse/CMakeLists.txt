add_executable(bench_markdown_parse main.cpp)
target_link_libraries(bench_markdown_parse PRIVATE agentmark_common cmark)
target_include_directories(bench_markdown_parse PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${cmark_SOURCE_DIR}/src
  ${cmark_BINARY_DIR}/src
)
