add_executable(bench_toolcall_xml_parse main.cpp)
target_link_libraries(bench_toolcall_xml_parse PRIVATE agentmark_common nlohmann_json::nlohmann_json)
target_include_directories(bench_toolcall_xml_parse PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
