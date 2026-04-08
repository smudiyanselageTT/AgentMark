add_executable(bench_session_serialize main.cpp)
target_link_libraries(bench_session_serialize PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_session_serialize PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
