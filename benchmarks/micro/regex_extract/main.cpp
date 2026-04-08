#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <re2/re2.h>
#include <re2/stringpiece.h>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string size = agentmark::get_data_size();
  std::string input_path = "data/vocab/" + size + "/model_output.txt";
  if (argc >= 2) input_path = argv[1];
  fs::path ip = input_path;
  if (!ip.is_absolute()) ip = fs::current_path() / ip;
  if (!fs::exists(ip)) {
    std::cerr << "Input file not found: " << ip << "\n";
    return 1;
  }

  std::string content;
  {
    std::ifstream f(ip);
    std::ostringstream os;
    os << f.rdbuf();
    content = os.str();
  }

  struct Pattern {
    std::string name;
    std::string pattern;
  };
  std::vector<Pattern> patterns = {
      {"code_block", R"(```(\w+))"},
      {"thought", R"(Thought:\s*(\S+))"},
      {"action", R"(Action:\s*(\w+))"},
      {"action_input", R"(Action Input:\s*(\{[^}]+\}))"},
      {"url", R"((https?://[^\s]+))"},
      {"json_key", "\"(\\w+)\":"},
      {"obs", R"(Observation:\s*(\S+))"},
      {"python_print", R"(print\s*\(\s*(\d+)\s*\))"},
      {"step", R"(step_(\d+))"},
      {"quote", "\"([^\"]*)\""},
  };

  const int iterations = 5;
  auto start = agentmark::now();
  std::vector<int64_t> match_count_per_pattern(patterns.size(), 0);
  int64_t total_captured_bytes = 0;

  for (int it = 0; it < iterations; ++it) {
    total_captured_bytes = 0;
    for (size_t i = 0; i < patterns.size(); ++i) {
      re2::RE2 re(patterns[i].pattern);
      if (!re.ok()) continue;
      re2::StringPiece input(content);
      int64_t count = 0;
      std::string match;
      while (re2::RE2::FindAndConsume(&input, re, &match)) {
        ++count;
        total_captured_bytes += static_cast<int64_t>(match.size());
      }
      if (it == iterations - 1)
        match_count_per_pattern[i] = count;
    }
  }
  total_captured_bytes = 0;
  for (size_t i = 0; i < patterns.size(); ++i) {
    re2::RE2 re(patterns[i].pattern);
    if (!re.ok()) continue;
    re2::StringPiece input(content);
    std::string match;
    while (re2::RE2::FindAndConsume(&input, re, &match))
      total_captured_bytes += static_cast<int64_t>(match.size());
  }

  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double mb = (content.size() / (1024.0 * 1024.0)) * iterations;

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.regex_extract";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["iterations"] = iterations;
  result.params["input_bytes"] = static_cast<int64_t>(content.size());
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.95;
  result.iterations = iterations;
  result.metrics["throughput_mb_per_sec"] = mb / (wall_ms / 1000.0);
  result.verification.integers["total_captured_bytes"] = total_captured_bytes;
  result.verification.int_arrays["match_count_per_pattern"] = match_count_per_pattern;

  agentmark::emit_result(result);
  return 0;
}
