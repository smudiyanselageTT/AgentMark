# Reuse component edge_voice logic as the E2E persona (latency-critical voice pipeline)
add_executable(bench_edge_voice_agent main.cpp)
target_link_libraries(bench_edge_voice_agent PRIVATE agentmark_common)
target_include_directories(bench_edge_voice_agent PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
