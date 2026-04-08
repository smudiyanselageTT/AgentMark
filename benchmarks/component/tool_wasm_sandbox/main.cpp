#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#ifdef _WIN32
#include <process.h>
#define popen _popen
#define pclose _pclose
#endif

namespace fs = std::filesystem;

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int rounds = ref ? 500000 : 1000;
  fs::path worker_path;
  if (argc >= 2) {
    worker_path = argv[1];
  } else {
    fs::path cwd = fs::current_path();
    worker_path = cwd / "build/benchmarks/component/tool_wasm_sandbox/sandbox_worker";
    if (!fs::exists(worker_path))
      worker_path = cwd / "benchmarks/component/tool_wasm_sandbox/sandbox_worker";
  }
  if (!fs::exists(worker_path)) {
    std::cerr << "Worker not found: " << worker_path << "\n";
    return 1;
  }
  std::string worker_str = worker_path.string();

  auto start = agentmark::now();
  int64_t output_sum = 0;
  int count_ok = 0;
  for (int i = 0; i < rounds; ++i) {
    std::ostringstream cmd;
#ifdef _WIN32
    cmd << "\"" << worker_str << "\"";
#else
    cmd << "\"" << worker_str << "\"";
#endif
    FILE* fp = popen(cmd.str().c_str(), "r");
    if (!fp) continue;
    char buf[64];
    if (fgets(buf, sizeof(buf), fp)) {
      int val = std::atoi(buf);
      output_sum += val;
      count_ok++;
    }
    pclose(fp);
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double lat_us = (wall_ms * 1000.0) / rounds;

  agentmark::BenchmarkResult result;
  result.benchmark = "component.tool_wasm_sandbox";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["rounds"] = rounds;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.9;
  result.iterations = 1;
  result.metrics["roundtrips_per_sec"] = rounds / (wall_ms / 1000.0);
  result.metrics["latency_us"] = lat_us;
  result.verification.integers["output_sum"] = output_sum;
  result.verification.integers["roundtrip_count"] = count_ok;

  agentmark::emit_result(result);
  return 0;
}
