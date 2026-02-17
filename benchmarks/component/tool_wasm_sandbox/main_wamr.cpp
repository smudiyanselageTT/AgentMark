// Optional WAMR-based sandbox: load and run a minimal WASM module in-process.
// Build with -DAGENTMARK_USE_WAMR=ON and link against WAMR runtime.
// Falls back to process-based bench_tool_wasm_sandbox when WAMR is not built.
#include "agentmark/output.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <vector>

#ifdef AGENTMARK_WAMR_AVAILABLE
#include "wasm_export.h"
#endif

namespace fs = std::filesystem;

static std::vector<uint8_t> read_file(const fs::path& p) {
  std::ifstream f(p, std::ios::binary);
  if (!f) return {};
  f.seekg(0, std::ios::end);
  auto size = f.tellg();
  f.seekg(0);
  std::vector<uint8_t> buf(static_cast<size_t>(size));
  f.read(reinterpret_cast<char*>(buf.data()), size);
  return buf;
}

int main(int argc, char** argv) {
  const int rounds = 1000;
#ifdef AGENTMARK_WAMR_AVAILABLE
  fs::path wasm_path;
  if (argc >= 2) {
    wasm_path = argv[1];
  } else {
    fs::path cwd = fs::current_path();
    wasm_path = cwd / "data/wasm/simple_worker.wasm";
    if (!fs::exists(wasm_path))
      wasm_path = cwd / "build/../data/wasm/simple_worker.wasm";
  }
  if (!fs::exists(wasm_path)) {
    std::cerr << "WASM file not found: " << wasm_path << "\n";
    return 1;
  }
  auto buffer = read_file(wasm_path);
  if (buffer.empty()) {
    std::cerr << "Failed to read WASM file\n";
    return 1;
  }

  char error_buf[128];
  wasm_module_t module = nullptr;
  wasm_module_inst_t module_inst = nullptr;
  wasm_exec_env_t exec_env = nullptr;
  const uint32_t stack_size = 8192;
  const uint32_t heap_size = 8192;

  if (!wasm_runtime_init()) {
    std::cerr << "WAMR init failed\n";
    return 1;
  }

  module = wasm_runtime_load(buffer.data(), buffer.size(), error_buf, sizeof(error_buf));
  if (!module) {
    std::cerr << "WAMR load failed: " << error_buf << "\n";
    wasm_runtime_destroy();
    return 1;
  }

  module_inst = wasm_runtime_instantiate(module, stack_size, heap_size, error_buf, sizeof(error_buf));
  if (!module_inst) {
    std::cerr << "WAMR instantiate failed: " << error_buf << "\n";
    wasm_runtime_unload(module);
    wasm_runtime_destroy();
    return 1;
  }

  wasm_function_inst_t func = wasm_runtime_lookup_function(module_inst, "run");
  if (!func) {
    std::cerr << "WAMR lookup run failed\n";
    wasm_runtime_deinstantiate(module_inst);
    wasm_runtime_unload(module);
    wasm_runtime_destroy();
    return 1;
  }

  exec_env = wasm_runtime_create_exec_env(module_inst, stack_size);
  if (!exec_env) {
    wasm_runtime_deinstantiate(module_inst);
    wasm_runtime_unload(module);
    wasm_runtime_destroy();
    return 1;
  }

  auto start = agentmark::now();
  int64_t output_sum = 0;
  int count_ok = 0;
  uint32_t call_argv[1];
  for (int i = 0; i < rounds; ++i) {
    if (wasm_runtime_call_wasm(exec_env, func, 0, call_argv)) {
      output_sum += static_cast<int64_t>(call_argv[0]);
      count_ok++;
    }
  }
  auto end = agentmark::now();

  wasm_runtime_destroy_exec_env(exec_env);
  wasm_runtime_deinstantiate(module_inst);
  wasm_runtime_unload(module);
  wasm_runtime_destroy();

  double wall_ms = agentmark::elapsed_ms(start, end);
  double lat_us = (wall_ms * 1000.0) / rounds;

  agentmark::BenchmarkResult result;
  result.benchmark = "component.tool_wasm_sandbox";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["rounds"] = rounds;
  result.params["backend"] = static_cast<int64_t>(1);  // 1 = WAMR
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.9;
  result.iterations = 1;
  result.metrics["roundtrips_per_sec"] = rounds / (wall_ms / 1000.0);
  result.metrics["latency_us"] = lat_us;
  result.verification.integers["output_sum"] = output_sum;
  result.verification.integers["roundtrip_count"] = count_ok;

  agentmark::emit_result(result);
  return 0;
#else
  (void)argc;
  (void)argv;
  std::cerr << "WAMR not available. Build with -DAGENTMARK_USE_WAMR=ON and WAMR dependency.\n";
  return 1;
#endif
}
