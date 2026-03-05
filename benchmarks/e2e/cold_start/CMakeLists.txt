add_executable(bench_cold_start main.cpp)
target_link_libraries(bench_cold_start PRIVATE agentmark_common sqlite3_lib nlohmann_json::nlohmann_json)
target_include_directories(bench_cold_start PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
