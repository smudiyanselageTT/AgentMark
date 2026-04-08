#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <cstdint>
#include <string>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static uint64_t str_hash(const std::string& s) {
  uint64_t h = 14695981039346656037ULL;
  for (unsigned char c : s) h = (h ^ c) * 1099511628211ULL;
  return h;
}

static std::string make_tool_call_json(uint32_t* state, int idx) {
  static const char* names[] = {
    "search", "read_file", "list_dir", "write_file", "execute",
    "browser_open", "canvas_push", "cron_set", "memory_store", "sessions_list"
  };
  const char* name = names[lcg(state) % 10];
  int arg_val = static_cast<int>(lcg(state) % 10000);
  return std::string("{\"name\": \"") + name +
         "\", \"arguments\": {\"id\": " + std::to_string(idx) +
         ", \"value\": " + std::to_string(arg_val) + "}}";
}

static std::string make_response(uint32_t* state, int idx) {
  int num_calls = (lcg(state) % 3 == 0) ? 3 : 1;
  std::string resp = "Here is my analysis of the request.\n";
  for (int i = 0; i < num_calls; ++i) {
    resp += "<tool_call>\n";
    resp += make_tool_call_json(state, idx * 10 + i);
    resp += "\n</tool_call>\n";
  }
  resp += "Let me know if you need anything else.";
  return resp;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int N = ref ? 2000000 : 10000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::vector<std::string> responses(N);
  for (int i = 0; i < N; ++i)
    responses[i] = make_response(&state, i);

  auto start = agentmark::now();
  int64_t total_calls = 0;
  int64_t name_checksum = 0;
  for (int i = 0; i < N; ++i) {
    const std::string& resp = responses[i];
    size_t pos = 0;
    while (true) {
      size_t tag_start = resp.find("<tool_call>", pos);
      if (tag_start == std::string::npos) break;
      size_t content_start = tag_start + 11;
      size_t tag_end = resp.find("</tool_call>", content_start);
      if (tag_end == std::string::npos) break;
      std::string json_str = resp.substr(content_start, tag_end - content_start);
      auto j = nlohmann::json::parse(json_str, nullptr, false);
      if (!j.is_discarded() && j.contains("name")) {
        std::string name = j["name"].get<std::string>();
        name_checksum ^= static_cast<int64_t>(str_hash(name));
        total_calls++;
      }
      pos = tag_end + 12;
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.toolcall_xml_parse";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_responses"] = N;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["parses_per_sec"] = N / (wall_ms / 1000.0);
  result.verification.integers["total_tool_calls_found"] = total_calls;
  result.verification.integers["name_checksum"] = name_checksum;

  agentmark::emit_result(result);
  return 0;
}
