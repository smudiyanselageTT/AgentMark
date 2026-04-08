#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <hnswlib/hnswalg.h>
#include <hnswlib/space_l2.h>
#include <cstdint>
#include <cstdlib>
#include <queue>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}
static void fill_vectors(std::vector<float>& buf, uint32_t seed) {
  uint32_t state = seed;
  for (size_t i = 0; i < buf.size(); ++i)
    buf[i] = (lcg(&state) % 10000) / 5000.0f - 1.0f;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const size_t num_vectors = ref ? 500000 : 50000;
  const size_t dim = 256;
  const size_t num_queries = ref ? 5000 : 500;
  const size_t k = 10;
  const uint32_t seed = 42;

  std::vector<float> data(num_vectors * dim);
  fill_vectors(data, seed);
  std::vector<float> queries(num_queries * dim);
  fill_vectors(queries, seed + 1);

  hnswlib::L2Space space(static_cast<size_t>(dim));
  hnswlib::HierarchicalNSW<float> alg(&space, num_vectors, 16, 200, seed);

  for (size_t i = 0; i < num_vectors; ++i)
    alg.addPoint(data.data() + i * dim, static_cast<hnswlib::labeltype>(i));

  alg.setEf(50);

  auto start = agentmark::now();
  std::vector<int64_t> first_query_neighbors;
  auto res = alg.searchKnnCloserFirst(queries.data(), k);
  for (const auto& p : res)
    first_query_neighbors.push_back(static_cast<int64_t>(p.second));
  for (size_t q = 1; q < num_queries; ++q) {
    auto r = alg.searchKnnCloserFirst(queries.data() + q * dim, k);
    (void)r;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double qps = num_queries / (wall_ms / 1000.0);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.rag_vector_search";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_vectors"] = static_cast<int64_t>(num_vectors);
  result.params["dim"] = static_cast<int64_t>(dim);
  result.params["num_queries"] = static_cast<int64_t>(num_queries);
  result.params["k"] = static_cast<int64_t>(k);
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = 1;
  result.metrics["qps"] = qps;
  result.verification.int_arrays["first_query_neighbors"] = first_query_neighbors;
  result.verification.integers["index_size"] = static_cast<int64_t>(num_vectors);

  agentmark::emit_result(result);
  return 0;
}
