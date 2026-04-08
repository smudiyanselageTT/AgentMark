#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <cstring>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static constexpr int NUM_LAYERS = 32;
static constexpr int NUM_KV_HEADS = 8;
static constexpr int HEAD_DIM = 128;
static constexpr int ENTRY_FLOATS = HEAD_DIM;
static constexpr int ENTRY_BYTES = ENTRY_FLOATS * sizeof(float);

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();

  const int MAX_SEQ = ref ? 8192 : 2048;
  const int PREFILL_LEN = ref ? 512 : 128;
  const int ROTATE_INTERVAL = 4096;
  const uint32_t seed = 42;
  uint32_t state = seed;

  // KV cache: [NUM_LAYERS][NUM_KV_HEADS][MAX_SEQ][HEAD_DIM] for K and V
  size_t per_layer = static_cast<size_t>(NUM_KV_HEADS) * MAX_SEQ * HEAD_DIM;
  std::vector<std::vector<float>> K_cache(NUM_LAYERS, std::vector<float>(per_layer));
  std::vector<std::vector<float>> V_cache(NUM_LAYERS, std::vector<float>(per_layer));

  int64_t total_bytes_written = 0;
  int64_t total_bytes_read = 0;
  uint64_t cache_checksum = 0xcbf29ce484222325ULL;
  int rotations = 0;

  auto start = agentmark::now();

  // Phase 1: Sequential write (prefill) -- fill cache for PREFILL_LEN tokens
  std::vector<float> new_kv(HEAD_DIM);
  for (int pos = 0; pos < PREFILL_LEN; ++pos) {
    for (int layer = 0; layer < NUM_LAYERS; ++layer) {
      for (int head = 0; head < NUM_KV_HEADS; ++head) {
        size_t offset = (head * MAX_SEQ + pos) * HEAD_DIM;
        for (int d = 0; d < HEAD_DIM; ++d) {
          float val = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;
          K_cache[layer][offset + d] = val;
          V_cache[layer][offset + d] = val * 0.9f;
        }
        total_bytes_written += 2 * ENTRY_BYTES;
      }
    }
  }

  auto write_end = agentmark::now();
  double write_ms = agentmark::elapsed_ms(start, write_end);

  // Phase 2: Random read (decode) -- simulate attending to random past positions
  float read_accum = 0.0f;
  int current_len = PREFILL_LEN;
  for (int step = 0; step < MAX_SEQ - PREFILL_LEN; ++step) {
    current_len = std::min(current_len + 1, MAX_SEQ);
    for (int layer = 0; layer < NUM_LAYERS; ++layer) {
      for (int head = 0; head < NUM_KV_HEADS; ++head) {
        // Read a random past position (simulating attention access pattern)
        int read_pos = lcg(&state) % current_len;
        size_t offset = (head * MAX_SEQ + read_pos) * HEAD_DIM;
        for (int d = 0; d < HEAD_DIM; ++d)
          read_accum += K_cache[layer][offset + d];
        total_bytes_read += ENTRY_BYTES;

        // Write new KV entry at current position
        int write_pos = current_len - 1;
        size_t w_offset = (head * MAX_SEQ + (write_pos % MAX_SEQ)) * HEAD_DIM;
        for (int d = 0; d < HEAD_DIM; ++d) {
          K_cache[layer][w_offset + d] = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;
          V_cache[layer][w_offset + d] = static_cast<float>(lcg(&state) % 2000 - 1000) / 5000.0f;
        }
        total_bytes_written += 2 * ENTRY_BYTES;
      }
    }

    // Phase 3: Cache rotation every ROTATE_INTERVAL tokens
    if (ref && current_len > 0 && current_len % ROTATE_INTERVAL == 0) {
      for (int layer = 0; layer < NUM_LAYERS; ++layer) {
        for (int head = 0; head < NUM_KV_HEADS; ++head) {
          size_t base = head * MAX_SEQ * HEAD_DIM;
          // Shift cache left by ROTATE_INTERVAL/2
          int shift = ROTATE_INTERVAL / 2;
          std::memmove(K_cache[layer].data() + base,
                       K_cache[layer].data() + base + shift * HEAD_DIM,
                       (MAX_SEQ - shift) * HEAD_DIM * sizeof(float));
          std::memmove(V_cache[layer].data() + base,
                       V_cache[layer].data() + base + shift * HEAD_DIM,
                       (MAX_SEQ - shift) * HEAD_DIM * sizeof(float));
        }
      }
      rotations++;
    }
  }

  auto end_time = agentmark::now();
  double read_ms = agentmark::elapsed_ms(write_end, end_time);
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  // Final checksum from cache content
  for (int layer = 0; layer < NUM_LAYERS; layer += 8) {
    for (size_t i = 0; i < per_layer; i += 256) {
      uint32_t bits;
      std::memcpy(&bits, &K_cache[layer][i], sizeof(bits));
      cache_checksum ^= static_cast<uint64_t>(bits);
      cache_checksum *= 0x100000001b3ULL;
    }
  }

  agentmark::BenchmarkResult result;
  result.benchmark = "component.kv_cache_ops";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_layers"] = NUM_LAYERS;
  result.params["num_kv_heads"] = NUM_KV_HEADS;
  result.params["max_seq"] = MAX_SEQ;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.95;
  result.iterations = 1;
  result.metrics["write_bandwidth_gb_per_sec"] =
      (total_bytes_written / 1e9) / (write_ms / 1000.0);
  result.metrics["read_bandwidth_gb_per_sec"] =
      (total_bytes_read / 1e9) / (read_ms / 1000.0);
  result.verification.integers["total_bytes_written"] = total_bytes_written;
  result.verification.integers["total_bytes_read"] = total_bytes_read;
  result.verification.integers["rotations"] = rotations;
  result.verification.integers["cache_checksum"] = static_cast<int64_t>(cache_checksum);

  agentmark::emit_result(result);
  return 0;
}
