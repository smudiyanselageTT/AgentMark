#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <chrono>
#include <cstdint>
#include <thread>

int main() {
  agentmark::init_thread_config();
  auto start = agentmark::now();
  // Trivial work so we have non-zero timing
  volatile int x = 0;
  for (int i = 0; i < 1000; ++i) x += i;
  std::this_thread::sleep_for(std::chrono::milliseconds(10));
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.noop";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["iterations"] = 1;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.9;
  result.iterations = 1;
  result.metrics["noop_checksum"] = static_cast<double>(x & 0x7FFFFFFF);
  result.verification.integers["constant"] = 42;
  result.verification.booleans["success"] = true;
  result.verification.int_arrays["shape"] = {1, 1};

  agentmark::emit_result(result);
  return 0;
}
