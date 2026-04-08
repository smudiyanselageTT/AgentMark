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

static float lcg_float(uint32_t* s) {
  return static_cast<float>(lcg(s)) / static_cast<float>(UINT32_MAX);
}

struct SamplingParams {
  float temperature;
  int top_k;
  float top_p;
};

// Top-k + top-p + temperature sampling from logit vector
static int sample_token(float* logits, int vocab_size, const SamplingParams& params,
                        uint32_t* rng_state) {
  // 1. Temperature scaling
  if (params.temperature != 1.0f) {
    float inv_temp = 1.0f / params.temperature;
    for (int i = 0; i < vocab_size; ++i)
      logits[i] *= inv_temp;
  }

  // 2. Top-k filtering: partial sort to find k-th largest
  std::vector<int> indices(vocab_size);
  std::iota(indices.begin(), indices.end(), 0);
  int k = std::min(params.top_k, vocab_size);
  std::partial_sort(indices.begin(), indices.begin() + k, indices.end(),
                    [logits](int a, int b) { return logits[a] > logits[b]; });

  // 3. Softmax over top-k
  float max_val = logits[indices[0]];
  float sum = 0.0f;
  std::vector<float> probs(k);
  for (int i = 0; i < k; ++i) {
    probs[i] = std::exp(logits[indices[i]] - max_val);
    sum += probs[i];
  }
  float inv_sum = 1.0f / sum;
  for (int i = 0; i < k; ++i)
    probs[i] *= inv_sum;

  // 4. Top-p (nucleus) filtering
  float cumulative = 0.0f;
  int p_cutoff = k;
  for (int i = 0; i < k; ++i) {
    cumulative += probs[i];
    if (cumulative >= params.top_p) {
      p_cutoff = i + 1;
      break;
    }
  }

  // Re-normalize after top-p cutoff
  if (p_cutoff < k) {
    sum = 0.0f;
    for (int i = 0; i < p_cutoff; ++i) sum += probs[i];
    inv_sum = 1.0f / sum;
    for (int i = 0; i < p_cutoff; ++i) probs[i] *= inv_sum;
  }

  // 5. Weighted random selection
  float r = lcg_float(rng_state);
  cumulative = 0.0f;
  for (int i = 0; i < p_cutoff; ++i) {
    cumulative += probs[i];
    if (r <= cumulative) return indices[i];
  }
  return indices[p_cutoff - 1];
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  // Two vocabulary sizes matching real models
  const int QWEN3_VOCAB = 151936;
  const int GEMMA3_VOCAB = 262144;
  const int NUM_SAMPLES = ref ? 500000 : 10000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  SamplingParams params;
  params.temperature = 0.7f;
  params.top_k = 40;
  params.top_p = 0.9f;

  // Alternate between vocab sizes
  std::vector<float> logits_qwen(QWEN3_VOCAB);
  std::vector<float> logits_gemma(GEMMA3_VOCAB);

  int64_t total_samples = 0;
  uint64_t sampling_checksum = 0xcbf29ce484222325ULL;

  auto start = agentmark::now();
  for (int s = 0; s < NUM_SAMPLES; ++s) {
    bool use_gemma = (s % 3 == 0);  // ~33% Gemma, ~67% Qwen
    int vocab = use_gemma ? GEMMA3_VOCAB : QWEN3_VOCAB;
    float* logits = use_gemma ? logits_gemma.data() : logits_qwen.data();

    // Generate fresh logits (sparse: most values near 0, a few peaks)
    for (int i = 0; i < vocab; ++i)
      logits[i] = static_cast<float>(lcg(&state) % 1000) / 500.0f - 1.0f;
    // Add a few strong peaks to simulate typical logit distribution
    for (int p = 0; p < 20; ++p)
      logits[lcg(&state) % vocab] += 5.0f + static_cast<float>(lcg(&state) % 100) / 10.0f;

    // Vary temperature occasionally
    if (s % 100 == 0)
      params.temperature = 0.3f + static_cast<float>(lcg(&state) % 100) / 100.0f;

    int token_id = sample_token(logits, vocab, params, &state);
    total_samples++;
    sampling_checksum ^= static_cast<uint64_t>(token_id);
    sampling_checksum *= 0x100000001b3ULL;
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.vocab_sampling";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["qwen3_vocab"] = QWEN3_VOCAB;
  result.params["gemma3_vocab"] = GEMMA3_VOCAB;
  result.params["num_samples"] = NUM_SAMPLES;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["samples_per_sec"] = (total_samples * 1000.0) / wall_ms;
  result.verification.integers["total_samples"] = total_samples;
  result.verification.integers["sampling_checksum"] = static_cast<int64_t>(sampling_checksum);

  agentmark::emit_result(result);
  return 0;
}
