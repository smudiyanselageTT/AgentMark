add_executable(bench_ast_treesitter main.cpp)
target_link_libraries(bench_ast_treesitter PRIVATE agentmark_common tree_sitter_runtime tree_sitter_json_lang)
target_include_directories(bench_ast_treesitter PRIVATE
  ${CMAKE_SOURCE_DIR}/benchmarks/common/include
  ${tree_sitter_SOURCE_DIR}/lib/include
)
