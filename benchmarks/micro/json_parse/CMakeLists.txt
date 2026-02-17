add_executable(bench_json_parse main.cpp)
target_link_libraries(bench_json_parse PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_json_parse PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
