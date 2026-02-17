#pragma once

#include <chrono>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

namespace agentmark {

// Verification block: only integers, booleans, strings, arrays of integers
struct VerificationData {
  std::map<std::string, int64_t> integers;
  std::map<std::string, bool> booleans;
  std::map<std::string, std::string> strings;
  std::map<std::string, std::vector<int64_t>> int_arrays;
};

struct BenchmarkResult {
  std::string benchmark;
  std::string version = "1.0.0";
  std::string timestamp_utc;
  std::map<std::string, int64_t> params;
  double wall_clock_ms = 0;
  double cpu_time_ms = 0;
  int64_t iterations = 0;
  std::map<std::string, double> metrics;
  VerificationData verification;
};

// Emit result as JSON to stdout (single line for harness parsing)
void emit_result(const BenchmarkResult& result);

}  // namespace agentmark
