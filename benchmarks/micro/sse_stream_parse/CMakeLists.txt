add_executable(bench_sse_stream_parse main.cpp)
target_link_libraries(bench_sse_stream_parse PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_sse_stream_parse PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
