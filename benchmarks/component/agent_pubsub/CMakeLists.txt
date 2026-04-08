add_executable(bench_agent_pubsub main.cpp)
target_link_libraries(bench_agent_pubsub PRIVATE agentmark_common)
target_include_directories(bench_agent_pubsub PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
if(UNIX)
  target_link_libraries(bench_agent_pubsub PRIVATE pthread)
endif()
