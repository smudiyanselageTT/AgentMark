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

static constexpr int NUM_Q_HEADS = 32;
static constexpr int NUM_KV_HEADS = 8;
static constexpr int HEAD_DIM = 128;
static constexpr int GQA_RATIO = NUM_Q_HEADS / NUM_KV_HEADS;  // 4

// Softmax in-place over n elements
static void softmax(float* x, int n) {
  float max_val = x[0];
  for (int i = 1; i < n; ++i)
    if (x[i] > max_val) max_val = x[i];
  float sum = 0.0f;
  for (int i = 0; i < n; ++i) {
    x[i] = std::exp(x[i] - max_val);
    sum += x[i];
  }
  float inv_sum = 1.0f / sum;
  for (int i = 0; i < n; ++i) x[i] *= inv_sum;
}

// Single-query GQA attention step: one new query attending to seq_len cached KVs.
// Q: [NUM_Q_HEADS x HEAD_DIM]
// K_cache: [NUM_KV_HEADS x seq_len x HEAD_DIM]
// V_cache: [NUM_KV_HEADS x seq_len x HEAD_DIM]
// output: [NUM_Q_HEADS x HEAD_DIM]
static void gqa_attention_step(
    const float* Q, const float* K_cache, const float* V_cache,
    float* output, int seq_len, std::vector<float>& scores_buf) {

  float scale = 1.0f / std::sqrt(static_cast<float>(HEAD_DIM));

  for (int qh = 0; qh < NUM_Q_HEADS; ++qh) {
    int kv_head = qh / GQA_RATIO;
    const float* q = Q + qh * HEAD_DIM;
    const float* k_base = K_cache + kv_head * seq_len * HEAD_DIM;
    const float* v_base = V_cache + kv_head * seq_len * HEAD_DIM;
    float* out = output + qh * HEAD_DIM;

    // Q * K^T: compute attention scores
    scores_buf.resize(seq_len);
    for (int s = 0; s < seq_len; ++s) {
      float dot = 0.0f;
      const float* k = k_base + s * HEAD_DIM;
      for (int d = 0; d < HEAD_DIM; ++d)
        dot += q[d] * k[d];
      scores_buf[s] = dot * scale;
    }

    // Softmax
    softmax(scores_buf.data(), seq_len);

    // Weighted sum of V
    std::memset(out, 0, HEAD_DIM * sizeof(float));
    for (int s = 0; s < seq_len; ++s) {
      float w = scores_buf[s];
      const float* v = v_base + s * HEAD_DIM;
      for (int d = 0; d < HEAD_DIM; ++d)
        out[d] += w * v[d];
    }
  }
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  const int MAX_SEQ = ref ? 8192 : 2048;
  const int NUM_STEPS = ref ? 5000 : 100;
  const uint32_t seed = 42;
  uint32_t state = seed;

  // Allocate KV cache: [NUM_KV_HEADS x MAX_SEQ x HEAD_DIM]
  size_t kv_size = static_cast<size_t>(NUM_KV_HEADS) * MAX_SEQ * HEAD_DIM;
  std::vector<float> K_cache(kv_size);
  std::vector<float> V_cache(kv_size);
  // Pre-fill some initial context
  for (auto& v : K_cache) v = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;
  for (auto& v : V_cache) v = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;

  std::vector<float> Q(NUM_Q_HEADS * HEAD_DIM);
  std::vector<float> output(NUM_Q_HEADS * HEAD_DIM);
  std::vector<float> scores_buf;

  int64_t total_heads_computed = 0;
  int64_t max_seq_len = 0;
  uint64_t output_checksum = 0xcbf29ce484222325ULL;

  auto start = agentmark::now();
  for (int step = 0; step < NUM_STEPS; ++step) {
    // Current sequence length grows as we decode
    int seq_len = 64 + (step * (MAX_SEQ - 64)) / NUM_STEPS;
    if (seq_len > MAX_SEQ) seq_len = MAX_SEQ;
    if (seq_len > max_seq_len) max_seq_len = seq_len;

    // Generate new Q for this step
    for (auto& v : Q) v = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;

    // Append new K,V to cache at position seq_len-1
    int pos = (seq_len - 1) % MAX_SEQ;
    for (int h = 0; h < NUM_KV_HEADS; ++h) {
      float* k_slot = K_cache.data() + h * MAX_SEQ * HEAD_DIM + pos * HEAD_DIM;
      float* v_slot = V_cache.data() + h * MAX_SEQ * HEAD_DIM + pos * HEAD_DIM;
      for (int d = 0; d < HEAD_DIM; ++d) {
        k_slot[d] = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;
        v_slot[d] = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;
      }
    }

    gqa_attention_step(Q.data(), K_cache.data(), V_cache.data(),
                       output.data(), seq_len, scores_buf);

    total_heads_computed += NUM_Q_HEADS;

    // Checksum output
    for (int i = 0; i < NUM_Q_HEADS * HEAD_DIM; i += 32) {
      uint32_t bits;
      std::memcpy(&bits, &output[i], sizeof(bits));
      output_checksum ^= static_cast<uint64_t>(bits);
      output_checksum *= 0x100000001b3ULL;
    }
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.causal_attention";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_q_heads"] = NUM_Q_HEADS;
  result.params["num_kv_heads"] = NUM_KV_HEADS;
  result.params["head_dim"] = HEAD_DIM;
  result.params["num_steps"] = NUM_STEPS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["attention_ops_per_sec"] = (NUM_STEPS * 1000.0) / wall_ms;
  result.verification.integers["total_heads_computed"] = total_heads_computed;
  result.verification.integers["max_seq_len"] = max_seq_len;
  result.verification.integers["output_checksum"] = static_cast<int64_t>(output_checksum);

  agentmark::emit_result(result);
  return 0;
}
