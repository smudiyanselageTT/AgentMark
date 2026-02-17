#pragma once

#include <string>

namespace agentmark {

enum class SimdLevel {
  None,
  SSE42,
  AVX2,
  AVX512,
  NEON,
};

inline const char* to_string(SimdLevel level) {
  switch (level) {
    case SimdLevel::None: return "none";
    case SimdLevel::SSE42: return "sse42";
    case SimdLevel::AVX2: return "avx2";
    case SimdLevel::AVX512: return "avx512";
    case SimdLevel::NEON: return "neon";
    default: return "unknown";
  }
}

// Runtime detection: returns best SIMD level for current CPU
SimdLevel detect_simd();

// Human-readable string for reporting
std::string simd_descriptor();

}  // namespace agentmark
