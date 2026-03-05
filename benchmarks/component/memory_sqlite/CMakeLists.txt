add_executable(bench_memory_sqlite main.cpp)
target_link_libraries(bench_memory_sqlite PRIVATE agentmark_common sqlite3_lib)
target_include_directories(bench_memory_sqlite PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
