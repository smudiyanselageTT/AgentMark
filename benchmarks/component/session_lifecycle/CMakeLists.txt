add_executable(bench_session_lifecycle main.cpp)
target_link_libraries(bench_session_lifecycle PRIVATE agentmark_common sqlite3_lib)
target_include_directories(bench_session_lifecycle PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
