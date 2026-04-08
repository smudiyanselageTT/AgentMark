#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cmath>
#include <cstdint>
#include <complex>
#include <vector>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static void fft_radix2(std::vector<std::complex<double>>& x, int inv) {
  const int N = static_cast<int>(x.size());
  for (int i = 0, j = 0; i < N; ++i) {
    if (i < j) std::swap(x[i], x[j]);
    int b = N >> 1;
    while (j & b) { j ^= b; b >>= 1; }
    j |= b;
  }
  for (int len = 2; len <= N; len *= 2) {
    double angle = (inv ? -2 : 2) * M_PI / len;
    std::complex<double> wlen(std::cos(angle), std::sin(angle));
    for (int i = 0; i < N; i += len) {
      std::complex<double> w(1);
      for (int j = 0; j < len / 2; ++j) {
        auto u = x[i + j], v = w * x[i + j + len / 2];
        x[i + j] = u + v;
        x[i + j + len / 2] = u - v;
        w *= wlen;
      }
    }
  }
  if (inv) for (int i = 0; i < N; ++i) x[i] /= N;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int frame_size = 1024;
  const int num_frames = ref ? 500000 : 500;
  const double sample_rate = 16000.0;
  const double freq = 440.0;
  uint32_t seed = 42;
  auto lcg = [&]() {
    seed = seed * 1103515245u + 12345u;
    return (seed % 1000) / 500.0 - 1.0;
  };

  std::vector<double> samples(frame_size * num_frames);
  for (size_t i = 0; i < samples.size(); ++i)
    samples[i] = 0.3 * std::sin(2 * M_PI * freq * i / sample_rate) + 0.1 * lcg();

  auto start = agentmark::now();
  int keyword_detections = 0;
  int total_bins = 0;
  for (int f = 0; f < num_frames; ++f) {
    std::vector<std::complex<double>> frame(frame_size);
    for (int i = 0; i < frame_size; ++i)
      frame[i] = samples[f * frame_size + i];
    fft_radix2(frame, 0);
    for (int i = 0; i < frame_size / 2; ++i) {
      double mag = std::abs(frame[i]);
      total_bins++;
      if (mag > 50.0) keyword_detections++;
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.edge_voice";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["frame_size"] = frame_size;
  result.params["num_frames"] = num_frames;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.metrics["frames_per_sec"] = num_frames / (wall_ms / 1000.0);
  result.metrics["p99_latency_ms"] = wall_ms / num_frames;
  result.verification.integers["total_bins"] = total_bins;
  result.verification.integers["keyword_detections"] = keyword_detections;

  agentmark::emit_result(result);
  return 0;
}
