add_executable(bench_json_schema_validate main.cpp)
target_link_libraries(bench_json_schema_validate PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_json_schema_validate PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${valijson_SOURCE_DIR}/include
)
