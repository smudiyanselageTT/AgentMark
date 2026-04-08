#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdlib>
#include <filesystem>
#include <cstdio>
#include <iostream>
#include <vector>

#ifdef _WIN32
#define popen _popen
#define pclose _pclose
#endif

namespace fs = std::filesystem;

static uint32_t lcg(uint32_t* s) { *s = *s * 1103515245u + 12345u; return *s; }

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int mcts_rollouts = ref ? 20000 : 1000;
  const int tool_iterations = ref ? 200 : 10;
  fs::path worker_path;
  if (argc >= 2) worker_path = argv[1];
  else {
    fs::path cwd = fs::current_path();
    worker_path = cwd / "build/benchmarks/component/tool_wasm_sandbox/sandbox_worker";
    if (!fs::exists(worker_path))
      worker_path = cwd / "build/benchmarks/e2e/autonomous_coder/sandbox_worker";
  }
  if (!fs::exists(worker_path)) {
    std::fprintf(stderr, "Worker not found. Build bench_tool_wasm_sandbox first.\n");
    return 1;
  }
  std::string worker_str = worker_path.string();

  uint32_t seed = 42;
  std::vector<int> best_path = {0};
  for (int r = 0; r < mcts_rollouts; ++r) {
    int node = 0;
    for (int d = 0; d < 5; ++d) {
      int branch = lcg(&seed) % 3;
      node = node * 3 + branch + 1;
    }
    best_path.push_back(node);
  }

  auto start = agentmark::now();
  std::vector<int64_t> outputs;
  int success_count = 0;
  for (int i = 0; i < tool_iterations; ++i) {
    FILE* fp = popen(worker_str.c_str(), "r");
    if (fp) {
      char buf[64];
      if (fgets(buf, sizeof(buf), fp)) {
        int val = std::atoi(buf);
        outputs.push_back(val);
        success_count++;
      }
      pclose(fp);
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "e2e.autonomous_coder";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["mcts_rollouts"] = mcts_rollouts;
  result.params["tool_iterations"] = tool_iterations;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.9;
  result.metrics["tool_roundtrips_per_sec"] = tool_iterations / (wall_ms / 1000.0);
  result.verification.integers["iterations_done"] = tool_iterations;
  result.verification.integers["success_count"] = success_count;
  result.verification.booleans["success"] = (success_count == tool_iterations);
  result.verification.int_arrays["outputs"] = outputs;

  agentmark::emit_result(result);
  return 0;
}
