add_executable(bench_provider_roundtrip main.cpp)
target_link_libraries(bench_provider_roundtrip PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_provider_roundtrip PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
