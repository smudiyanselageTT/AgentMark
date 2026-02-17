#pragma once

#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace agentmark {

// FNV-1a 64-bit for deterministic integer checksums
inline uint64_t fnv1a64(std::span<const uint8_t> data) {
  constexpr uint64_t prime = 0x100000001b3ULL;
  constexpr uint64_t offset = 0xcbf29ce484222325ULL;
  uint64_t h = offset;
  for (uint8_t b : data) {
    h ^= static_cast<uint64_t>(b);
    h *= prime;
  }
  return h;
}

inline uint64_t fnv1a64(const std::string& s) {
  return fnv1a64(std::span<const uint8_t>(
      reinterpret_cast<const uint8_t*>(s.data()), s.size()));
}

inline uint32_t fnv1a64_fold32(uint64_t h) {
  return static_cast<uint32_t>(h ^ (h >> 32));
}

// XOR-fold checksum for integer arrays (deterministic)
inline uint32_t xor_fold(std::span<const int32_t> arr) {
  uint32_t acc = 0;
  for (int32_t v : arr) acc ^= static_cast<uint32_t>(v);
  return acc;
}

inline uint32_t xor_fold(std::span<const int64_t> arr) {
  uint32_t acc = 0;
  for (int64_t v : arr) {
    acc ^= static_cast<uint32_t>(v);
    acc ^= static_cast<uint32_t>(v >> 32);
  }
  return acc;
}

// Sum of elements (for verification when order-independent)
inline int64_t sum_int32(std::span<const int32_t> arr) {
  int64_t s = 0;
  for (int32_t v : arr) s += v;
  return s;
}

}  // namespace agentmark
