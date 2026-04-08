add_executable(bench_jsonl_transcript main.cpp)
target_link_libraries(bench_jsonl_transcript PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_jsonl_transcript PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
