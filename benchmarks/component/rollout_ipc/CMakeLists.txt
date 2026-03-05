add_executable(bench_rollout_ipc main.cpp)
target_link_libraries(bench_rollout_ipc PRIVATE agentmark_common)
target_include_directories(bench_rollout_ipc PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
if(UNIX AND NOT APPLE)
  target_link_libraries(bench_rollout_ipc PRIVATE pthread)
endif()
