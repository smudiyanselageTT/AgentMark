add_executable(bench_composite main.cpp)
target_link_libraries(bench_composite PRIVATE agentmark_common nlohmann_json::nlohmann_json re2::re2)
target_include_directories(bench_composite PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
