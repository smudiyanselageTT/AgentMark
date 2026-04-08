add_executable(bench_image_decode main.cpp)
target_link_libraries(bench_image_decode PRIVATE agentmark_common)
target_include_directories(bench_image_decode PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${stb_SOURCE_DIR}
)
