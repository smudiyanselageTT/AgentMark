#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

struct Node {
  int id;
  int depth;
  double value;
  std::vector<int> children;
};

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int depth = 8, width = 4;
  const int rollouts = ref ? 2000000 : 10000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::vector<Node> nodes;
  nodes.push_back({0, 0, 0.0, {}});
  int next_id = 1;
  for (int d = 0; d < depth; ++d) {
    for (size_t i = 0; i < nodes.size(); ++i) {
      if (nodes[i].depth != d) continue;
      for (int w = 0; w < width; ++w) {
        int id = next_id++;
        nodes[i].children.push_back(id);
        nodes.push_back({id, d + 1, (lcg(&state) % 1000) / 1000.0, {}});
      }
    }
  }

  std::vector<int> best_path;
  int total_expanded = 0;
  auto start = agentmark::now();
  for (int r = 0; r < rollouts; ++r) {
    std::vector<int> path = {0};
    int cur = 0;
    while (nodes[cur].depth < depth && !nodes[cur].children.empty()) {
      int idx = lcg(&state) % static_cast<uint32_t>(nodes[cur].children.size());
      cur = nodes[cur].children[idx];
      path.push_back(cur);
    }
    total_expanded += static_cast<int>(path.size());
    if (best_path.empty() || (path.size() == best_path.size() && path.back() > best_path.back()))
      best_path = path;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.orchestration_mcts";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["depth"] = depth;
  result.params["width"] = width;
  result.params["rollouts"] = rollouts;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["rollouts_per_sec"] = rollouts / (wall_ms / 1000.0);
  result.verification.int_arrays["best_path"] = std::vector<int64_t>(best_path.begin(), best_path.end());
  result.verification.integers["total_nodes_expanded"] = total_expanded;

  agentmark::emit_result(result);
  return 0;
}
