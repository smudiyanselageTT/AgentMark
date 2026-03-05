add_executable(bench_crypto_aead main.cpp)
target_link_libraries(bench_crypto_aead PRIVATE agentmark_common)
target_include_directories(bench_crypto_aead PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
)
