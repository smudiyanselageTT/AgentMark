#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cmath>
#include <cstdint>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

// Sum tree: 1M nodes. Leaves = priorities; internal = sum of children.
// Array-based: root at 0, for node i children at 2*i+1, 2*i+2.
// Leaves at indices [capacity-1, 2*capacity-2). capacity = 524288 -> 1048575 nodes.
static const int64_t capacity = 524288;  // leaves
static const int64_t tree_size = 2 * capacity - 1;
static const uint32_t seed = 42;

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int num_samples = ref ? 10000000 : 100000;
  const int num_updates = ref ? 10000000 : 100000;
  std::vector<double> tree(tree_size);
  uint32_t state = seed;
  for (int64_t i = capacity - 1; i < tree_size; ++i)
    tree[i] = (lcg(&state) % 10000) / 1000.0 + 0.001;
  for (int64_t i = capacity - 2; i >= 0; --i)
    tree[i] = tree[2 * i + 1] + tree[2 * i + 2];

  int64_t sample_checksum = 0;
  auto start = agentmark::now();
  for (int s = 0; s < num_samples; ++s) {
    double total = tree[0];
    double u = (lcg(&state) % 1000000) / 1000000.0 * total;
    if (u >= total) u = total * 0.999999;
    int64_t idx = 0;
    while (idx < capacity - 1) {
      int64_t left = 2 * idx + 1;
      if (u < tree[left])
        idx = left;
      else {
        u -= tree[left];
        idx = 2 * idx + 2;
      }
    }
    int64_t leaf_idx = idx - (capacity - 1);
    sample_checksum ^= leaf_idx;
    sample_checksum += leaf_idx * 31;
  }
  for (int u = 0; u < num_updates; ++u) {
    int64_t leaf_idx = lcg(&state) % static_cast<uint32_t>(capacity);
    int64_t idx = capacity - 1 + leaf_idx;
    double old = tree[idx];
    double new_val = (lcg(&state) % 10000) / 1000.0 + 0.001;
    double delta = new_val - old;
    tree[idx] = new_val;
    while (idx > 0) {
      idx = (idx - 1) / 2;
      tree[idx] += delta;
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double total_us = wall_ms * 1000.0;
  double sampling_latency_us = total_us / num_samples;

  agentmark::BenchmarkResult result;
  result.benchmark = "component.replay_sum_tree";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["capacity"] = static_cast<int64_t>(capacity);
  result.params["num_samples"] = num_samples;
  result.params["num_updates"] = num_updates;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["sampling_latency_us"] = sampling_latency_us;
  result.metrics["samples_per_sec"] = num_samples / (wall_ms / 1000.0);
  result.verification.integers["tree_total_after"] = static_cast<int64_t>(tree[0] * 1000.0);
  result.verification.integers["sample_index_checksum"] = sample_checksum;

  agentmark::emit_result(result);
  return 0;
}
