add_executable(bench_html_dom_parse main.cpp)
target_link_libraries(bench_html_dom_parse PRIVATE agentmark_common)
target_include_directories(bench_html_dom_parse PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
