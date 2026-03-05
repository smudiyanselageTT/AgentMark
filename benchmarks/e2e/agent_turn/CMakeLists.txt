add_executable(bench_agent_turn main.cpp)
target_link_libraries(bench_agent_turn PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_agent_turn PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
