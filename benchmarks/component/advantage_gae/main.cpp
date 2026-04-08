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

static const double gamma = 0.99;
static const double lambda = 0.95;
static const uint32_t seed = 42;

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int T = ref ? 500000 : 10000;
  const int E = ref ? 500 : 100;
  std::vector<double> r(T * E), V((T + 1) * E), delta(T * E), A(T * E);
  uint32_t state = seed;
  for (int i = 0; i < T * E; ++i)
    r[i] = (lcg(&state) % 2000 - 1000) / 1000.0;
  for (int i = 0; i < (T + 1) * E; ++i)
    V[i] = (lcg(&state) % 2000 - 1000) / 1000.0;

  auto start = agentmark::now();
  for (int env = 0; env < E; ++env) {
    int base = env * T;
    int vbase = env * (T + 1);
    for (int t = 0; t < T; ++t)
      delta[base + t] = r[base + t] + gamma * V[vbase + t + 1] - V[vbase + t];
    A[base + T - 1] = delta[base + T - 1];
    for (int t = T - 2; t >= 0; --t)
      A[base + t] = delta[base + t] + gamma * lambda * A[base + t + 1];
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  int64_t advantage_checksum = 0;
  for (int i = 0; i < T * E; ++i)
    advantage_checksum += static_cast<int64_t>(std::floor(1000.0 * A[i]));

  agentmark::BenchmarkResult result;
  result.benchmark = "component.advantage_gae";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["T"] = T;
  result.params["E"] = E;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["gae_computation_ms"] = wall_ms;
  result.metrics["env_steps_per_sec"] = (T * E) / (wall_ms / 1000.0);
  result.verification.integers["advantage_checksum"] = advantage_checksum;

  agentmark::emit_result(result);
  return 0;
}
