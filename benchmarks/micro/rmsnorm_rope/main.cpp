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

// RMSNorm: x_out = x / sqrt(mean(x^2) + eps) * weight
static void rms_norm(const float* x, const float* weight, float* out,
                     int dim, float eps = 1e-6f) {
  float sum_sq = 0.0f;
  for (int i = 0; i < dim; ++i)
    sum_sq += x[i] * x[i];
  float rms = 1.0f / std::sqrt(sum_sq / dim + eps);
  for (int i = 0; i < dim; ++i)
    out[i] = x[i] * rms * weight[i];
}

// RoPE: apply rotary position embeddings to Q or K vector
// Processes pairs (x[2i], x[2i+1]) with rotation by position-dependent angle
static void apply_rope(float* x, int dim, int position, float theta_base = 10000.0f) {
  int half = dim / 2;
  for (int i = 0; i < half; ++i) {
    float freq = 1.0f / std::pow(theta_base, static_cast<float>(2 * i) / dim);
    float angle = static_cast<float>(position) * freq;
    float cos_a = std::cos(angle);
    float sin_a = std::sin(angle);
    float x0 = x[i];
    float x1 = x[i + half];
    x[i] = x0 * cos_a - x1 * sin_a;
    x[i + half] = x0 * sin_a + x1 * cos_a;
  }
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  const int HIDDEN_DIM = 4096;   // Qwen3-8B
  const int NUM_LAYERS = 36;
  const int HEAD_DIM = 128;
  const int NUM_Q_HEADS = 32;
  const int NUM_TOKENS = ref ? 50000 : 1000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  // Norm weights (one per layer, two norms per layer: pre-attention + pre-FFN)
  std::vector<std::vector<float>> norm_weights(NUM_LAYERS * 2, std::vector<float>(HIDDEN_DIM));
  for (auto& w : norm_weights)
    for (auto& v : w) v = 0.5f + static_cast<float>(lcg(&state) % 1000) / 1000.0f;

  std::vector<float> hidden(HIDDEN_DIM);
  std::vector<float> normed(HIDDEN_DIM);
  std::vector<float> q_vec(NUM_Q_HEADS * HEAD_DIM);

  int64_t total_norms = 0;
  int64_t total_rope = 0;
  uint64_t output_checksum = 0xcbf29ce484222325ULL;

  auto start = agentmark::now();
  for (int tok = 0; tok < NUM_TOKENS; ++tok) {
    // Generate hidden state for this token
    for (int i = 0; i < HIDDEN_DIM; ++i)
      hidden[i] = static_cast<float>(lcg(&state) % 2000 - 1000) / 2000.0f;

    for (int layer = 0; layer < NUM_LAYERS; ++layer) {
      // Pre-attention RMSNorm
      rms_norm(hidden.data(), norm_weights[layer * 2].data(), normed.data(), HIDDEN_DIM);
      total_norms++;

      // Generate Q vectors and apply RoPE
      for (int h = 0; h < NUM_Q_HEADS; ++h)
        std::memcpy(q_vec.data() + h * HEAD_DIM, normed.data() + (h % 8) * HEAD_DIM,
                    HEAD_DIM * sizeof(float));
      for (int h = 0; h < NUM_Q_HEADS; ++h)
        apply_rope(q_vec.data() + h * HEAD_DIM, HEAD_DIM, tok);
      total_rope += NUM_Q_HEADS;

      // Pre-FFN RMSNorm
      rms_norm(hidden.data(), norm_weights[layer * 2 + 1].data(), normed.data(), HIDDEN_DIM);
      total_norms++;

      // Simulate residual update
      for (int i = 0; i < HIDDEN_DIM; ++i)
        hidden[i] = hidden[i] * 0.99f + normed[i] * 0.01f;
    }

    // Checksum every 100th token
    if (tok % 100 == 0) {
      for (int i = 0; i < HIDDEN_DIM; i += 64) {
        uint32_t bits;
        std::memcpy(&bits, &hidden[i], sizeof(bits));
        output_checksum ^= static_cast<uint64_t>(bits);
        output_checksum *= 0x100000001b3ULL;
      }
    }
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);
  double total_data_gb = static_cast<double>(NUM_TOKENS) * NUM_LAYERS * 2.0 *
                         HIDDEN_DIM * sizeof(float) / 1e9;

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.rmsnorm_rope";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["hidden_dim"] = HIDDEN_DIM;
  result.params["num_layers"] = NUM_LAYERS;
  result.params["num_tokens"] = NUM_TOKENS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["ops_per_sec"] = ((total_norms + total_rope) * 1000.0) / wall_ms;
  result.metrics["throughput_gb_per_sec"] = total_data_gb / (wall_ms / 1000.0);
  result.verification.integers["total_norms"] = total_norms;
  result.verification.integers["total_rope_applications"] = total_rope;
  result.verification.integers["output_checksum"] = static_cast<int64_t>(output_checksum);

  agentmark::emit_result(result);
  return 0;
}
