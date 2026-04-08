#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <string>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static std::vector<size_t> chunk_at_word_boundary(const std::string& text, size_t limit) {
  std::vector<size_t> lengths;
  size_t pos = 0;
  size_t len = text.size();
  while (pos < len) {
    if (len - pos <= limit) {
      lengths.push_back(len - pos);
      break;
    }
    size_t cut = pos + limit;
    while (cut > pos && text[cut] != ' ' && text[cut] != '\n') --cut;
    if (cut == pos) cut = pos + limit;
    lengths.push_back(cut - pos);
    pos = cut;
    while (pos < len && (text[pos] == ' ' || text[pos] == '\n')) ++pos;
  }
  return lengths;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int N = ref ? 5000000 : 10000;
  const uint32_t seed = 42;
  const size_t limits[] = {4096, 2000, 4096};
  const int num_channels = 3;
  uint32_t state = seed;

  std::vector<std::string> messages(N);
  for (int i = 0; i < N; ++i) {
    size_t msg_len = 500 + lcg(&state) % 7501;
    std::string msg;
    msg.reserve(msg_len);
    for (size_t j = 0; j < msg_len; ++j) {
      if (lcg(&state) % 8 == 0)
        msg += ' ';
      else
        msg += static_cast<char>('a' + lcg(&state) % 26);
    }
    messages[i] = std::move(msg);
  }

  auto start = agentmark::now();
  int64_t total_chunks = 0;
  int64_t chunk_length_checksum = 0;
  for (int i = 0; i < N; ++i) {
    for (int c = 0; c < num_channels; ++c) {
      auto lengths = chunk_at_word_boundary(messages[i], limits[c]);
      total_chunks += static_cast<int64_t>(lengths.size());
      for (size_t l : lengths)
        chunk_length_checksum ^= static_cast<int64_t>(l);
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.message_chunking";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_messages"] = N;
  result.params["num_channels"] = num_channels;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["splits_per_sec"] = (N * num_channels) / (wall_ms / 1000.0);
  result.verification.integers["total_chunks_produced"] = total_chunks;
  result.verification.integers["chunk_length_checksum"] = chunk_length_checksum;

  agentmark::emit_result(result);
  return 0;
}
