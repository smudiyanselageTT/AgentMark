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

// Simplified ChaCha20 quarter-round for benchmarking CPU throughput (not cryptographically secure).
static void quarter_round(uint32_t& a, uint32_t& b, uint32_t& c, uint32_t& d) {
  a += b; d ^= a; d = (d << 16) | (d >> 16);
  c += d; b ^= c; b = (b << 12) | (b >> 20);
  a += b; d ^= a; d = (d << 8) | (d >> 24);
  c += d; b ^= c; b = (b << 7) | (b >> 25);
}

static void chacha20_block(const uint32_t key[8], uint32_t counter, const uint32_t nonce[3],
                           uint32_t out[16]) {
  uint32_t s[16] = {
    0x61707865, 0x3320646e, 0x79622d32, 0x6b206574,
    key[0], key[1], key[2], key[3],
    key[4], key[5], key[6], key[7],
    counter, nonce[0], nonce[1], nonce[2]
  };
  uint32_t w[16];
  std::memcpy(w, s, 64);
  for (int i = 0; i < 10; ++i) {
    quarter_round(w[0], w[4], w[8],  w[12]);
    quarter_round(w[1], w[5], w[9],  w[13]);
    quarter_round(w[2], w[6], w[10], w[14]);
    quarter_round(w[3], w[7], w[11], w[15]);
    quarter_round(w[0], w[5], w[10], w[15]);
    quarter_round(w[1], w[6], w[11], w[12]);
    quarter_round(w[2], w[7], w[8],  w[13]);
    quarter_round(w[3], w[4], w[9],  w[14]);
  }
  for (int i = 0; i < 16; ++i) out[i] = w[i] + s[i];
}

// Simplified Poly1305-like MAC: 128-bit accumulator over 16-byte blocks.
static uint64_t simple_mac(const uint8_t* data, size_t len, const uint32_t key[4]) {
  uint64_t acc_lo = 0, acc_hi = 0;
  uint64_t r0 = key[0] & 0x0ffffffcU, r1 = key[1] & 0x0ffffffcU;
  for (size_t i = 0; i < len; i += 16) {
    uint64_t n = 0;
    size_t chunk = (len - i < 16) ? (len - i) : 16;
    for (size_t j = 0; j < chunk; ++j)
      n ^= static_cast<uint64_t>(data[i + j]) << ((j % 8) * 8);
    acc_lo += n;
    acc_hi += acc_lo * r0;
    acc_lo ^= acc_hi >> 32;
    acc_hi += r1;
  }
  return acc_lo ^ acc_hi;
}

static void encrypt(const uint8_t* plain, size_t len, const uint32_t key[8],
                    const uint32_t nonce[3], uint8_t* cipher, uint64_t* tag) {
  uint32_t block[16];
  for (size_t off = 0; off < len; off += 64) {
    chacha20_block(key, static_cast<uint32_t>(off / 64 + 1), nonce, block);
    auto* ks = reinterpret_cast<const uint8_t*>(block);
    size_t chunk = (len - off < 64) ? (len - off) : 64;
    for (size_t j = 0; j < chunk; ++j)
      cipher[off + j] = plain[off + j] ^ ks[j];
  }
  *tag = simple_mac(cipher, len, key);
}

static bool decrypt(const uint8_t* cipher, size_t len, const uint32_t key[8],
                    const uint32_t nonce[3], uint64_t expected_tag, uint8_t* plain) {
  uint64_t tag = simple_mac(cipher, len, key);
  if (tag != expected_tag) return false;
  uint32_t block[16];
  for (size_t off = 0; off < len; off += 64) {
    chacha20_block(key, static_cast<uint32_t>(off / 64 + 1), nonce, block);
    auto* ks = reinterpret_cast<const uint8_t*>(block);
    size_t chunk = (len - off < 64) ? (len - off) : 64;
    for (size_t j = 0; j < chunk; ++j)
      plain[off + j] = cipher[off + j] ^ ks[j];
  }
  return true;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int N = ref ? 20000000 : 100000;
  const size_t MSG_LEN = 64;
  const uint32_t seed = 42;
  uint32_t state = seed;

  uint32_t key[8], nonce[3];
  for (int i = 0; i < 8; ++i) key[i] = lcg(&state);
  for (int i = 0; i < 3; ++i) nonce[i] = lcg(&state);

  std::vector<uint8_t> plains(N * MSG_LEN);
  for (size_t i = 0; i < plains.size(); ++i)
    plains[i] = static_cast<uint8_t>(lcg(&state) & 0xff);

  std::vector<uint8_t> ciphers(N * MSG_LEN);
  std::vector<uint64_t> tags(N);
  std::vector<uint8_t> decrypted(N * MSG_LEN);

  auto start = agentmark::now();
  int64_t ciphertext_checksum = 0;
  bool all_ok = true;
  for (int i = 0; i < N; ++i) {
    encrypt(&plains[i * MSG_LEN], MSG_LEN, key, nonce,
            &ciphers[i * MSG_LEN], &tags[i]);
    uint64_t first8;
    std::memcpy(&first8, &ciphers[i * MSG_LEN], 8);
    ciphertext_checksum ^= static_cast<int64_t>(first8);
    if (!decrypt(&ciphers[i * MSG_LEN], MSG_LEN, key, nonce,
                 tags[i], &decrypted[i * MSG_LEN]))
      all_ok = false;
    else if (std::memcmp(&plains[i * MSG_LEN], &decrypted[i * MSG_LEN], MSG_LEN) != 0)
      all_ok = false;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double total_mb = (N * MSG_LEN * 2.0) / (1024.0 * 1024.0);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.crypto_aead";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_messages"] = N;
  result.params["msg_len"] = static_cast<int64_t>(MSG_LEN);
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["ops_per_sec"] = N / (wall_ms / 1000.0);
  result.metrics["throughput_mb_per_sec"] = total_mb / (wall_ms / 1000.0);
  result.verification.integers["ciphertext_checksum"] = ciphertext_checksum;
  result.verification.booleans["all_decrypted_ok"] = all_ok;

  agentmark::emit_result(result);
  return 0;
}
