#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/simd_detect.h"
#include "agentmark/timer.h"
#include <gtest/gtest.h>
#include <cstring>
#include <vector>

TEST(Checksum, Fnv1a64) {
  std::string s = "hello";
  uint64_t h = agentmark::fnv1a64(s);
  EXPECT_NE(h, 0ULL);
  EXPECT_EQ(agentmark::fnv1a64(s), h);
}

TEST(Checksum, XorFold) {
  std::vector<int32_t> v = {1, 2, 3, 4, 5};
  uint32_t x = agentmark::xor_fold(v);
  EXPECT_EQ(agentmark::xor_fold(std::span<const int32_t>(v)), x);
}

TEST(Checksum, SumInt32) {
  std::vector<int32_t> v = {1, 2, 3, 4, 5};
  EXPECT_EQ(agentmark::sum_int32(v), 15);
}

TEST(Timer, Elapsed) {
  auto a = agentmark::now();
  auto b = agentmark::now();
  double ms = agentmark::elapsed_ms(a, b);
  EXPECT_GE(ms, 0.0);
}

TEST(SimdDetect, Descriptor) {
  std::string d = agentmark::simd_descriptor();
  EXPECT_FALSE(d.empty());
}

TEST(Output, VerificationShape) {
  agentmark::BenchmarkResult r;
  r.benchmark = "test";
  r.verification.integers["n"] = 10;
  r.verification.int_arrays["shape"] = {10, 5};
  r.verification.booleans["ok"] = true;
  EXPECT_EQ(r.verification.integers["n"], 10);
  EXPECT_EQ(r.verification.int_arrays["shape"].size(), 2u);
}
