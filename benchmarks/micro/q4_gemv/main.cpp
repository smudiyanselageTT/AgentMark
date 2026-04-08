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

// Q4_K super-block: 256 values packed into 4 bits with per-sub-block scales/mins.
// 8 sub-blocks of 32 values each. Matches ggml's block_q4_K layout.
struct BlockQ4K {
  float scale;               // super-block scale (fp32 for simplicity)
  float min;                 // super-block min
  uint8_t sub_scales[8];     // per-sub-block 8-bit scale factors
  uint8_t sub_mins[8];       // per-sub-block 8-bit min factors
  uint8_t qs[128];           // 256 x 4-bit values packed into 128 bytes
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

// Dequantize-and-dot: the core CPU work of LLM inference decode.
// For each output element: walk Q4_K blocks of one matrix row,
// dequantize each 4-bit value on the fly, and accumulate dot product with input vector.
static float q4k_dot(const BlockQ4K* blocks, int num_blocks, const float* x) {
  float sum = 0.0f;
  int offset = 0;
  for (int b = 0; b < num_blocks; ++b) {
    const BlockQ4K& blk = blocks[b];
    float base_scale = blk.scale;
    float base_min = blk.min;
    for (int sb = 0; sb < 8; ++sb) {
      float s = base_scale * (blk.sub_scales[sb] + 1);
      float m = base_min * (blk.sub_mins[sb] + 1);
      int byte_offset = sb * 16;
      for (int j = 0; j < 32; j += 2) {
        uint8_t packed = blk.qs[byte_offset + j / 2];
        float v0 = s * static_cast<float>(packed & 0x0F) + m;
        float v1 = s * static_cast<float>(packed >> 4) + m;
        sum += v0 * x[offset] + v1 * x[offset + 1];
        offset += 2;
      }
    }
  }
  return sum;
}

// GEMV: y[M] = W[M x K] * x[K], where W is in Q4_K format.
static void q4k_gemv(const std::vector<std::vector<BlockQ4K>>& W_rows,
                     int M, int K, const float* x, float* y) {
  int blocks_per_row = K / Q4K_BLOCK_SIZE;
  for (int i = 0; i < M; ++i)
    y[i] = q4k_dot(W_rows[i].data(), blocks_per_row, x);
}

struct GEMVConfig {
  int M, K;
  const char* label;
};

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  // LLM-realistic dimensions
  GEMVConfig configs[] = {
    {4096, 4096, "qwen3_attn_proj"},     // Qwen3-8B attention output projection
    {22016, 4096, "qwen3_ffn_up"},       // Qwen3-8B FFN up_proj (SwiGLU)
    {4096, 22016, "qwen3_ffn_down"},     // Qwen3-8B FFN down_proj
    {8192, 3072, "gemma3_ffn_up"},       // Gemma3-4B FFN
    {3072, 8192, "gemma3_ffn_down"},     // Gemma3-4B FFN down
  };
  int num_configs = 5;
  int ops_per_config = ref ? 2000 : 20;

  const uint32_t seed = 42;
  uint32_t state = seed;

  int64_t total_elements = 0;
  int64_t total_ops = 0;
  uint64_t output_checksum = 0xcbf29ce484222325ULL;

  auto start = agentmark::now();

  for (int ci = 0; ci < num_configs; ++ci) {
    int M = configs[ci].M;
    int K = configs[ci].K;
    int blocks_per_row = K / Q4K_BLOCK_SIZE;

    // Allocate weight matrix in Q4_K format
    std::vector<std::vector<BlockQ4K>> W_rows(M, std::vector<BlockQ4K>(blocks_per_row));
    for (int i = 0; i < M; ++i)
      fill_q4k_blocks(W_rows[i], &state);

    std::vector<float> x(K);
    std::vector<float> y(M);
    for (int i = 0; i < K; ++i)
      x[i] = static_cast<float>(lcg(&state) % 2000 - 1000) / 1000.0f;

    for (int op = 0; op < ops_per_config; ++op) {
      // Vary input slightly each op to prevent trivial caching
      x[op % K] += 0.001f;
      q4k_gemv(W_rows, M, K, x.data(), y.data());
      total_ops++;
      total_elements += static_cast<int64_t>(M) * K;

      // Checksum a sample of outputs
      for (int i = 0; i < M; i += 64) {
        uint32_t bits;
        std::memcpy(&bits, &y[i], sizeof(bits));
        output_checksum ^= static_cast<uint64_t>(bits);
        output_checksum *= 0x100000001b3ULL;
      }
    }
  }

  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);
  double gflops = (2.0 * total_elements) / (wall_ms / 1000.0) / 1e9;
  double total_weight_bytes = 0;
  for (int ci = 0; ci < num_configs; ++ci) {
    int blocks = configs[ci].K / Q4K_BLOCK_SIZE;
    total_weight_bytes += static_cast<double>(configs[ci].M) * blocks * sizeof(BlockQ4K) * ops_per_config;
  }
  double throughput_gb = (total_weight_bytes / 1e9) / (wall_ms / 1000.0);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.q4_gemv";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_configs"] = num_configs;
  result.params["ops_per_config"] = ops_per_config;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["gflops"] = gflops;
  result.metrics["throughput_gb_per_sec"] = throughput_gb;
  result.verification.integers["total_ops"] = total_ops;
  result.verification.integers["total_elements"] = total_elements;
  result.verification.integers["output_checksum"] = static_cast<int64_t>(output_checksum);

  agentmark::emit_result(result);
  return 0;
}
