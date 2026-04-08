add_executable(bench_q4_gemv main.cpp)
target_link_libraries(bench_q4_gemv PRIVATE agentmark_common)
target_include_directories(bench_q4_gemv PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
