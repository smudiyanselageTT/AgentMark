add_executable(bench_pdf_text_extract main.cpp)
target_link_libraries(bench_pdf_text_extract PRIVATE agentmark_common)
target_include_directories(bench_pdf_text_extract PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
