add_executable(bench_guardrail_pii_scan main.cpp)
target_link_libraries(bench_guardrail_pii_scan PRIVATE agentmark_common re2::re2)
target_include_directories(bench_guardrail_pii_scan PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
