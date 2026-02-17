add_executable(bench_regex_extract main.cpp)
target_link_libraries(bench_regex_extract PRIVATE agentmark_common re2::re2)
target_include_directories(bench_regex_extract PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
