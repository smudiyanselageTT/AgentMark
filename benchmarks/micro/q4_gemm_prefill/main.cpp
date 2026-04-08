#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

struct BlockQ4K {
  float scale;
  float min;
  uint8_t sub_scales[8];
  uint8_t sub_mins[8];
  uint8_t qs[128];  // 256 x 4-bit packed
};

static constexpr int Q4K_BLOCK_SIZE = 256;

static void fill_q4k_blocks(std::vector<BlockQ4K>& blocks, uint32_t* state) {
  for (auto& b : blocks) {
    b.scale = static_cast<float>(lcg(state) % 1000) / 500.0f - 1.0f;
    b.min = static_cast<float>(lcg(state) % 1000) / 1000.0f - 0.5f;
    for (int i = 0; i < 8; ++i) {
      b.sub_scales[i] = static_cast<uint8_t>(lcg(state) % 64);
      b.sub_mins[i] = static_cast<uint8_t>(lcg(state) % 64);
    }
    for (int i = 0; i < 128; ++i)
      b.qs[i] = static_cast<uint8_t>(lcg(state) % 256);
  }
}

// Dequantize one Q4_K block into float output
static void dequantize_block(const BlockQ4K& blk, float* out) {
  int offset = 0;
  for (int sb = 0; sb < 8; ++sb) {
    float s = blk.scale * (blk.sub_scales[sb] + 1);
    float m = blk.min * (blk.sub_mins[sb] + 1);
    int byte_offset = sb * 16;
    for (int j = 0; j < 32; j += 2) {
      uint8_t packed = blk.qs[byte_offset + j / 2];
      out[offset++] = s * static_cast<float>(packed & 0x0F) + m;
      out[offset++] = s * static_cast<float>(packed >> 4) + m;
    }
  }
}

// Tiled GEMM: C[batch x M] = X[batch x K] * W^T[M x K] (W in Q4_K format)
// Process in tiles for cache efficiency.
static void q4k_gemm(const std::vector<std::vector<BlockQ4K>>& W_rows,
                     int batch, int M, int K,
                     const float* X, float* C) {
  int blocks_per_row = K / Q4K_BLOCK_SIZE;
  std::vector<float> dequant_buf(Q4K_BLOCK_SIZE);

  constexpr int TILE_B = 32;  // batch tile
  constexpr int TILE_M = 16;  // output row tile

  for (int bi = 0; bi < batch; bi += TILE_B) {
    int b_end = std::min(bi + TILE_B, batch);
    for (int mi = 0; mi < M; mi += TILE_M) {
      int m_end = std::min(mi + TILE_M, M);
      for (int blk = 0; blk < blocks_per_row; ++blk) {
        int k_start = blk * Q4K_BLOCK_SIZE;
        for (int m = mi; m < m_end; ++m) {
          dequantize_block(W_rows[m][blk], dequant_buf.data());
          for (int b = bi; b < b_end; ++b) {
            float sum = 0.0f;
            const float* x_row = X + b * K + k_start;
            for (int j = 0; j < Q4K_BLOCK_SIZE; ++j)
              sum += x_row[j] * dequant_buf[j];
            C[b * M + m] += sum;
          }
        }
      }
    }
  }
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  const int BATCH = 256;
  const int M = 22016;  // Qwen3-8B FFN up_proj output dim
  const int K = 4096;   // Qwen3-8B hidden dim
  const int num_ops = ref ? 500 : 10;
  const uint32_t seed = 42;
  uint32_t state = seed;

  int blocks_per_row = K / Q4K_BLOCK_SIZE;
  std::vector<std::vector<BlockQ4K>> W_rows(M, std::vector<BlockQ4K>(blocks_per_row));
  for (int i = 0; i < M; ++i)
    fill_q4k_blocks(W_rows[i], &state);

  std::vector<float> X(static_cast<size_t>(BATCH) * K);
  for (auto& v : X) v = static_cast<float>(lcg(&state) % 2000 - 1000) / 1000.0f;

  std::vector<float> C(static_cast<size_t>(BATCH) * M);
  int64_t total_elements = 0;
  uint64_t output_checksum = 0xcbf29ce484222325ULL;

  auto start = agentmark::now();
  for (int op = 0; op < num_ops; ++op) {
    std::memset(C.data(), 0, C.size() * sizeof(float));
    X[op % X.size()] += 0.001f;
    q4k_gemm(W_rows, BATCH, M, K, X.data(), C.data());
    total_elements += static_cast<int64_t>(BATCH) * M * K;

    for (int i = 0; i < BATCH * M; i += 256) {
      uint32_t bits;
      std::memcpy(&bits, &C[i], sizeof(bits));
      output_checksum ^= static_cast<uint64_t>(bits);
      output_checksum *= 0x100000001b3ULL;
    }
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);
  double gflops = (2.0 * total_elements) / (wall_ms / 1000.0) / 1e9;

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.q4_gemm_prefill";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["batch"] = BATCH;
  result.params["M"] = M;
  result.params["K"] = K;
  result.params["num_ops"] = num_ops;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["gflops"] = gflops;
  result.verification.integers["total_ops"] = num_ops;
  result.verification.integers["total_elements"] = total_elements;
  result.verification.integers["output_checksum"] = static_cast<int64_t>(output_checksum);

  agentmark::emit_result(result);
  return 0;
}
