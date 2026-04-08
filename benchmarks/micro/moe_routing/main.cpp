#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <numeric>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static constexpr int NUM_EXPERTS = 128;
static constexpr int TOP_K = 8;
static constexpr int HIDDEN_DIM = 4096;
static constexpr int EXPERT_DIM = 1408;  // Qwen3-MoE per-expert FFN dim

// Softmax over num_experts
static void softmax_experts(float* scores, int n) {
  float max_val = *std::max_element(scores, scores + n);
  float sum = 0.0f;
  for (int i = 0; i < n; ++i) {
    scores[i] = std::exp(scores[i] - max_val);
    sum += scores[i];
  }
  float inv = 1.0f / sum;
  for (int i = 0; i < n; ++i) scores[i] *= inv;
}

struct ExpertSelection {
  int expert_id;
  float gate_weight;
};

// Top-K expert selection using partial sort
static void select_top_k(const float* scores, ExpertSelection* selected) {
  std::vector<int> indices(NUM_EXPERTS);
  std::iota(indices.begin(), indices.end(), 0);
  std::partial_sort(indices.begin(), indices.begin() + TOP_K, indices.end(),
                    [scores](int a, int b) { return scores[a] > scores[b]; });

  float total_weight = 0.0f;
  for (int i = 0; i < TOP_K; ++i) total_weight += scores[indices[i]];
  float inv_weight = 1.0f / total_weight;
  for (int i = 0; i < TOP_K; ++i) {
    selected[i].expert_id = indices[i];
    selected[i].gate_weight = scores[indices[i]] * inv_weight;
  }
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  const int NUM_LAYERS = 60;  // Qwen3-235B MoE layers
  const int NUM_TOKENS = ref ? 50000 : 500;
  const uint32_t seed = 42;
  uint32_t state = seed;

  // Gate projection weights: [NUM_EXPERTS x HIDDEN_DIM] per layer
  // (too large to store all layers -- reuse one gate per layer for CPU work simulation)
  std::vector<float> gate_weights(static_cast<size_t>(NUM_EXPERTS) * HIDDEN_DIM);
  for (auto& v : gate_weights)
    v = static_cast<float>(lcg(&state) % 2000 - 1000) / 10000.0f;

  // Simulated expert outputs for sparse gather
  std::vector<float> expert_outputs(static_cast<size_t>(NUM_EXPERTS) * EXPERT_DIM);
  for (auto& v : expert_outputs)
    v = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;

  std::vector<float> hidden(HIDDEN_DIM);
  std::vector<float> scores(NUM_EXPERTS);
  ExpertSelection selected[TOP_K];
  std::vector<float> combined_output(EXPERT_DIM);

  int64_t total_expert_activations = 0;
  uint64_t routing_checksum = 0xcbf29ce484222325ULL;
  std::vector<int64_t> expert_counts(NUM_EXPERTS, 0);

  auto start = agentmark::now();
  for (int tok = 0; tok < NUM_TOKENS; ++tok) {
    for (int i = 0; i < HIDDEN_DIM; ++i)
      hidden[i] = static_cast<float>(lcg(&state) % 2000 - 1000) / 2000.0f;

    for (int layer = 0; layer < NUM_LAYERS; ++layer) {
      // Gate projection: scores = hidden * gate_weights^T
      for (int e = 0; e < NUM_EXPERTS; ++e) {
        float dot = 0.0f;
        const float* gw = gate_weights.data() + e * HIDDEN_DIM;
        for (int d = 0; d < HIDDEN_DIM; ++d)
          dot += hidden[d] * gw[d];
        scores[e] = dot;
      }

      // Softmax + top-K selection
      softmax_experts(scores.data(), NUM_EXPERTS);
      select_top_k(scores.data(), selected);
      total_expert_activations += TOP_K;

      // Sparse gather + weighted combine
      std::memset(combined_output.data(), 0, EXPERT_DIM * sizeof(float));
      for (int k = 0; k < TOP_K; ++k) {
        int eid = selected[k].expert_id;
        float w = selected[k].gate_weight;
        expert_counts[eid]++;
        const float* exp_out = expert_outputs.data() + eid * EXPERT_DIM;
        for (int d = 0; d < EXPERT_DIM; ++d)
          combined_output[d] += w * exp_out[d];
      }

      // Checksum routing decisions
      for (int k = 0; k < TOP_K; ++k) {
        routing_checksum ^= static_cast<uint64_t>(selected[k].expert_id);
        routing_checksum *= 0x100000001b3ULL;
      }
    }
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  // Compute load balance score (Gini coefficient approximation)
  double mean_count = static_cast<double>(total_expert_activations) / NUM_EXPERTS;
  double sum_abs_diff = 0.0;
  for (int i = 0; i < NUM_EXPERTS; ++i)
    sum_abs_diff += std::abs(static_cast<double>(expert_counts[i]) - mean_count);
  double gini = sum_abs_diff / (2.0 * NUM_EXPERTS * mean_count);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.moe_routing";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_experts"] = NUM_EXPERTS;
  result.params["top_k"] = TOP_K;
  result.params["num_layers"] = NUM_LAYERS;
  result.params["num_tokens"] = NUM_TOKENS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["routings_per_sec"] =
      (static_cast<double>(NUM_TOKENS) * NUM_LAYERS * 1000.0) / wall_ms;
  result.metrics["tokens_per_sec"] = (NUM_TOKENS * 1000.0) / wall_ms;
  result.verification.integers["total_expert_activations"] = total_expert_activations;
  result.verification.integers["routing_checksum"] = static_cast<int64_t>(routing_checksum);

  agentmark::emit_result(result);
  return 0;
}
