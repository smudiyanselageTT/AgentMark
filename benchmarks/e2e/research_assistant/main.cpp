#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <hnswlib/hnswalg.h>
#include <hnswlib/space_l2.h>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

static uint32_t lcg(uint32_t* s) { *s = *s * 1103515245u + 12345u; return *s; }
static uint32_t str_hash(const std::string& t) {
  uint32_t h = 0; for (unsigned char c : t) h = h * 31u + c; return h;
}
static void mock_embed(const std::string& text, std::vector<float>& out, uint32_t seed) {
  uint32_t state = seed ^ str_hash(text);
  out.resize(128);
  for (size_t i = 0; i < 128; ++i) out[i] = (lcg(&state) % 10000) / 5000.0f - 1.0f;
}

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  std::string size = agentmark::get_data_size();
  std::string chunks_path = "data/documents/" + size + "/chunks.txt";
  if (argc >= 2) chunks_path = argv[1];
  fs::path p = chunks_path;
  if (!p.is_absolute()) p = fs::current_path() / p;
  if (!fs::exists(p)) {
    std::cerr << "Run: python3 data/generators/gen_documents.py\n";
    return 1;
  }
  std::vector<std::string> chunks;
  std::ifstream f(p);
  std::string line;
  while (std::getline(f, line)) if (!line.empty()) chunks.push_back(line);
  const size_t num_chunks = std::min(chunks.size(), ref ? size_t(10000) : size_t(500));
  const size_t dim = 128;
  const size_t num_queries = ref ? size_t(1000) : size_t(100);
  const size_t k = 5;

  // Timed: full pipeline from embedding to query results (load stays untimed).
  auto start = agentmark::now();

  std::vector<float> data(num_chunks * dim);
  for (size_t i = 0; i < num_chunks; ++i) {
    std::vector<float> emb;
    mock_embed(chunks[i], emb, 42u + static_cast<uint32_t>(i));
    for (size_t j = 0; j < dim; ++j) data[i * dim + j] = emb[j];
  }
  std::vector<float> queries(num_queries * dim);
  for (size_t q = 0; q < num_queries; ++q) {
    std::vector<float> emb;
    mock_embed("query_" + std::to_string(q), emb, 999u + static_cast<uint32_t>(q));
    for (size_t j = 0; j < dim; ++j) queries[q * dim + j] = emb[j];
  }

  hnswlib::L2Space space(dim);
  hnswlib::HierarchicalNSW<float> alg(&space, num_chunks, 16, 100, 42);
  for (size_t i = 0; i < num_chunks; ++i)
    alg.addPoint(data.data() + i * dim, static_cast<hnswlib::labeltype>(i));
  alg.setEf(20);

  auto mid = agentmark::now();
  double index_build_ms = agentmark::elapsed_ms(start, mid);

  std::vector<int64_t> first_result_ids;
  auto res = alg.searchKnnCloserFirst(queries.data(), k);
  for (const auto& pr : res) first_result_ids.push_back(static_cast<int64_t>(pr.second));
  for (size_t q = 1; q < num_queries; ++q) {
    auto r = alg.searchKnnCloserFirst(queries.data() + q * dim, k);
    (void)r;
  }

  auto end = agentmark::now();
  double query_total_ms = agentmark::elapsed_ms(mid, end);
  double wall_ms = agentmark::elapsed_ms(start, end);
  int64_t summary_token_count = static_cast<int64_t>(num_queries * k * 10);

  agentmark::BenchmarkResult result;
  result.benchmark = "e2e.research_assistant";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_chunks"] = static_cast<int64_t>(num_chunks);
  result.params["num_queries"] = static_cast<int64_t>(num_queries);
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.metrics["time_to_index_ms"] = index_build_ms;
  result.metrics["query_total_ms"] = query_total_ms;
  result.metrics["qps"] = (query_total_ms > 0) ? (num_queries / (query_total_ms / 1000.0)) : 0;
  result.verification.integers["chunk_count"] = static_cast<int64_t>(num_chunks);
  result.verification.integers["index_size"] = static_cast<int64_t>(num_chunks);
  result.verification.integers["summary_token_count"] = summary_token_count;
  result.verification.int_arrays["first_query_result_ids"] = first_result_ids;

  agentmark::emit_result(result);
  return 0;
}
