#include "agentmark/simd_detect.h"
#include <cstring>

#if defined(__x86_64__) || defined(_M_X64)
#if defined(__GNUC__) || defined(__clang__)
#include <cpuid.h>
#endif
#elif defined(__aarch64__) || defined(_M_ARM64)
// ARM: assume NEON is always available on aarch64
#endif

namespace agentmark {

SimdLevel detect_simd() {
#if defined(__x86_64__) || defined(_M_X64)
#if defined(__GNUC__) || defined(__clang__)
  unsigned int eax, ebx, ecx, edx;
  if (__get_cpuid_count(7, 0, &eax, &ebx, &ecx, &edx)) {
    if (ebx & (1u << 16)) return SimdLevel::AVX512;  // AVX-512F
  }
  if (__get_cpuid_count(7, 0, &eax, &ebx, &ecx, &edx)) {
    (void)ecx;
    (void)edx;
  }
  if (__get_cpuid(1, &eax, &ebx, &ecx, &edx)) {
    if (ecx & (1u << 28)) return SimdLevel::AVX2;   // AVX
    if (ecx & (1u << 20)) return SimdLevel::SSE42;  // SSE4.2
  }
#endif
  return SimdLevel::SSE42;  // fallback
#elif defined(__aarch64__) || defined(_M_ARM64)
  return SimdLevel::NEON;
#else
  return SimdLevel::None;
#endif
}

std::string simd_descriptor() {
  SimdLevel level = detect_simd();
  std::string s = to_string(level);
#if defined(__x86_64__) || defined(_M_X64)
  return "x86_64-" + s;
#elif defined(__aarch64__) || defined(_M_ARM64)
  return "aarch64-" + s;
#else
  return "unknown-" + s;
#endif
}

}  // namespace agentmark
