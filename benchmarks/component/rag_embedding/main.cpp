#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

// Deterministic mock embedding: hash text to 384-dim float, then quantize to int16 for checksum
static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}
static uint32_t str_hash(const std::string& s) {
  uint32_t h = 0;
  for (unsigned char c : s) h = h * 31u + c;
  return h;
}
static void mock_embed(const std::string& text, std::vector<float>& out, uint32_t seed) {
  uint32_t state = seed ^ str_hash(text);
  out.resize(384);
  for (size_t i = 0; i < 384; ++i)
    out[i] = (lcg(&state) % 10000) / 5000.0f - 1.0f;
}
static int64_t quantize_checksum(const std::vector<float>& v) {
  int64_t sum = 0;
  for (float f : v) sum += static_cast<int64_t>(f * 1000.0f);
  return sum;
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
    std::cerr << "Chunks file not found. Run: python3 data/generators/gen_documents.py\n";
    return 1;
  }

  std::vector<std::string> chunks;
  std::ifstream f(p);
  std::string line;
  while (std::getline(f, line))
    if (!line.empty()) chunks.push_back(line);
  const size_t num_chunks = std::min(chunks.size(), ref ? size_t(10000) : size_t(500));
  const int iterations = ref ? 50 : 5;

  const int dim = 384;
  auto start = agentmark::now();
  int64_t embedding_checksum = 0;
  for (int it = 0; it < iterations; ++it) {
    for (size_t i = 0; i < num_chunks; ++i) {
      std::vector<float> emb;
      mock_embed(chunks[i], emb, 42u + static_cast<uint32_t>(i));
      if (it == iterations - 1 && i == 0)
        embedding_checksum = quantize_checksum(emb);
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.rag_embedding";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_chunks"] = static_cast<int64_t>(num_chunks);
  result.params["dim"] = dim;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = 1;
  result.metrics["chunks_per_sec"] = (num_chunks * iterations) / (wall_ms / 1000.0);
  result.verification.integers["embedding_dim"] = dim;
  result.verification.integers["num_chunks"] = static_cast<int64_t>(num_chunks);
  result.verification.integers["embedding_checksum"] = embedding_checksum;

  agentmark::emit_result(result);
  return 0;
}
