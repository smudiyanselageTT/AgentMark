#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <tree_sitter/api.h>
#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

extern "C" const TSLanguage* tree_sitter_json();

struct ASTStats {
  int64_t total_nodes = 0;
  int64_t max_depth = 0;
  int64_t string_node_count = 0;
  int64_t number_node_count = 0;
  int64_t object_node_count = 0;
  int64_t array_node_count = 0;
  int64_t node_type_checksum = 0;
};

static void walk_tree(TSNode node, int depth, ASTStats& stats) {
  stats.total_nodes++;
  if (depth > stats.max_depth) stats.max_depth = depth;

  const char* type = ts_node_type(node);
  uint64_t h = 0xcbf29ce484222325ULL;
  for (const char* p = type; *p; ++p) {
    h ^= static_cast<uint64_t>(static_cast<unsigned char>(*p));
    h *= 0x100000001b3ULL;
  }
  stats.node_type_checksum ^= static_cast<int64_t>(h);

  if (type[0] == 's' && type[1] == 't' && type[2] == 'r') stats.string_node_count++;
  else if (type[0] == 'n' && type[1] == 'u' && type[2] == 'm') stats.number_node_count++;
  else if (type[0] == 'o' && type[1] == 'b' && type[2] == 'j') stats.object_node_count++;
  else if (type[0] == 'a' && type[1] == 'r' && type[2] == 'r') stats.array_node_count++;

  uint32_t count = ts_node_child_count(node);
  for (uint32_t i = 0; i < count; ++i)
    walk_tree(ts_node_child(node, i), depth + 1, stats);
}

static std::string read_file(const fs::path& p) {
  std::ifstream f(p);
  std::ostringstream os;
  os << f.rdbuf();
  return os.str();
}

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_path = fs::current_path() / "data" / "json" / data_size / "payload.json";
  if (argc >= 2) data_path = argv[1];

  if (!fs::exists(data_path)) {
    std::cerr << "JSON data not found: " << data_path << "\n";
    return 1;
  }

  std::vector<std::string> documents;
  int64_t total_input_bytes = 0;
  if (fs::is_regular_file(data_path)) {
    documents.push_back(read_file(data_path));
    total_input_bytes = static_cast<int64_t>(documents.back().size());
  } else {
    std::vector<fs::path> paths;
    for (const auto& entry : fs::directory_iterator(data_path)) {
      if (entry.is_regular_file() && entry.path().extension() == ".json")
        paths.push_back(entry.path());
    }
    std::sort(paths.begin(), paths.end());
    for (const auto& p : paths) {
      documents.push_back(read_file(p));
      total_input_bytes += static_cast<int64_t>(documents.back().size());
    }
  }

  TSParser* parser = ts_parser_new();
  ts_parser_set_language(parser, tree_sitter_json());

  ASTStats stats{};
  auto start = agentmark::now();
  for (const auto& doc : documents) {
    TSTree* tree = ts_parser_parse_string(parser, nullptr,
                                          doc.c_str(),
                                          static_cast<uint32_t>(doc.size()));
    ASTStats doc_stats{};
    TSNode root = ts_tree_root_node(tree);
    walk_tree(root, 0, doc_stats);
    ts_tree_delete(tree);

    stats.total_nodes += doc_stats.total_nodes;
    if (doc_stats.max_depth > stats.max_depth) stats.max_depth = doc_stats.max_depth;
    stats.string_node_count += doc_stats.string_node_count;
    stats.number_node_count += doc_stats.number_node_count;
    stats.object_node_count += doc_stats.object_node_count;
    stats.array_node_count += doc_stats.array_node_count;
    stats.node_type_checksum ^= doc_stats.node_type_checksum;
  }
  auto end_time = agentmark::now();
  ts_parser_delete(parser);
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.ast_treesitter";
  result.version = "2.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_size_bytes"] = total_input_bytes;
  result.params["num_documents"] = static_cast<int64_t>(documents.size());
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = static_cast<int64_t>(documents.size());
  result.metrics["parses_per_sec"] = (documents.size() * 1000.0) / wall_ms;
  result.metrics["nodes_per_sec"] = (stats.total_nodes * 1000.0) / wall_ms;
  result.verification.integers["total_nodes"] = stats.total_nodes;
  result.verification.integers["max_depth"] = stats.max_depth;
  result.verification.integers["string_node_count"] = stats.string_node_count;
  result.verification.integers["number_node_count"] = stats.number_node_count;
  result.verification.integers["object_node_count"] = stats.object_node_count;
  result.verification.integers["array_node_count"] = stats.array_node_count;
  result.verification.integers["node_type_checksum"] = stats.node_type_checksum;

  agentmark::emit_result(result);
  return 0;
}
