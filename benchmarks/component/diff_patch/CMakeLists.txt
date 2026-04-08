add_executable(bench_diff_patch main.cpp)
target_link_libraries(bench_diff_patch PRIVATE agentmark_common)
target_include_directories(bench_diff_patch PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${dtl_SOURCE_DIR}
)
