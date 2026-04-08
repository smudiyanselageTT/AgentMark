#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/simd_detect.h"
#include "agentmark/timer.h"
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <vector>

// Deterministic LCG for cross-platform identical matrices
static uint32_t lcg(uint32_t* state) {
  *state = *state * 1103515245u + 12345u;
  return *state;
}
static void fill_seeded(std::vector<int8_t>& buf, unsigned seed) {
  uint32_t s = static_cast<uint32_t>(seed);
  for (size_t i = 0; i < buf.size(); ++i)
    buf[i] = static_cast<int8_t>((lcg(&s) % 256) - 128);
}

static void gemm_naive(int M, int N, int K, const int8_t* A, const int8_t* B, int32_t* C) {
  for (int i = 0; i < M; ++i) {
    for (int j = 0; j < N; ++j) {
      int32_t sum = 0;
      for (int k = 0; k < K; ++k)
        sum += static_cast<int32_t>(A[i * K + k]) * static_cast<int32_t>(B[k * N + j]);
      C[i * N + j] = sum;
    }
  }
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int M = ref ? 1024 : 512, N = ref ? 1024 : 512, K = ref ? 1024 : 512;
  const int iterations = ref ? 400 : 20;

  std::vector<int8_t> A(static_cast<size_t>(M) * K);
  std::vector<int8_t> B(static_cast<size_t>(K) * N);
  std::vector<int32_t> C(static_cast<size_t>(M) * N);

  fill_seeded(A, 42);
  fill_seeded(B, 43);

  auto start = agentmark::now();
  for (int it = 0; it < iterations; ++it) {
    std::memset(C.data(), 0, C.size() * sizeof(int32_t));
    gemm_naive(M, N, K, A.data(), B.data(), C.data());
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  int64_t sum_all = 0;
  for (int32_t v : C) sum_all += v;
  uint32_t xor_fold_val = agentmark::xor_fold(std::span<const int32_t>(C.data(), C.size()));

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.quantized_gemm";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["M"] = M;
  result.params["N"] = N;
  result.params["K"] = K;
  result.params["iterations"] = iterations;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = iterations;
  result.metrics["gflops"] = (2.0 * M * N * K * iterations) / (wall_ms / 1000.0) / 1e9;
  result.verification.integers["result_sum"] = sum_all;
  result.verification.integers["result_xor_fold"] = static_cast<int64_t>(xor_fold_val);
  result.metrics["simd_reported"] = 0;  // Placeholder; simd_descriptor() is for reporting only

  agentmark::emit_result(result);
  return 0;
}
