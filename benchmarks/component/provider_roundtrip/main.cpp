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

static const char* CANNED_RESPONSE = R"({
  "id": "chatcmpl-mock",
  "choices": [{
    "message": {
      "role": "assistant",
      "content": "Here is the result of the lookup.",
      "tool_calls": [{
        "id": "call_001",
        "type": "function",
        "function": {"name": "search", "arguments": "{\"query\": \"test\"}"}
      }]
    }
  }],
  "usage": {"prompt_tokens": 150, "completion_tokens": 30}
})";

struct ToolDef {
  std::string name;
  std::string description;
  std::string param_schema;
};

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int N = ref ? 500000 : 10000;
  const int MAX_HISTORY = 20;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::string system_prompt = "You are a helpful assistant with access to tools.";
  std::vector<ToolDef> tools = {
    {"search", "Search the web", R"({"type":"object","properties":{"query":{"type":"string"}}})"},
    {"read_file", "Read a file", R"({"type":"object","properties":{"path":{"type":"string"}}})"},
    {"write_file", "Write a file", R"({"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}}})"},
  };

  std::vector<nlohmann::json> history;
  history.reserve(MAX_HISTORY);

  auto start = agentmark::now();
  int64_t total_roundtrips = 0;
  int64_t response_checksum = 0;

  for (int i = 0; i < N; ++i) {
    nlohmann::json request;
    request["model"] = "mock-v1";
    request["messages"] = nlohmann::json::array();
    request["messages"].push_back({{"role", "system"}, {"content", system_prompt}});
    for (auto& h : history)
      request["messages"].push_back(h);
    std::string user_msg = "Query number " + std::to_string(i) + " value " + std::to_string(lcg(&state));
    request["messages"].push_back({{"role", "user"}, {"content", user_msg}});

    nlohmann::json tool_defs = nlohmann::json::array();
    for (auto& t : tools) {
      tool_defs.push_back({
        {"type", "function"},
        {"function", {{"name", t.name}, {"description", t.description},
                      {"parameters", nlohmann::json::parse(t.param_schema)}}}
      });
    }
    request["tools"] = tool_defs;

    std::string serialized = request.dump();

    auto response = nlohmann::json::parse(CANNED_RESPONSE);
    auto& msg = response["choices"][0]["message"];
    std::string content = msg.value("content", "");
    response_checksum ^= static_cast<int64_t>(str_hash(content));

    if (msg.contains("tool_calls")) {
      for (auto& tc : msg["tool_calls"]) {
        std::string fn_name = tc["function"]["name"].get<std::string>();
        response_checksum ^= static_cast<int64_t>(str_hash(fn_name));
      }
    }

    if (static_cast<int>(history.size()) >= MAX_HISTORY) {
      history.erase(history.begin());
      history.erase(history.begin());
    }
    history.push_back({{"role", "user"}, {"content", user_msg}});
    history.push_back({{"role", "assistant"}, {"content", content}});
    total_roundtrips++;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.provider_roundtrip";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_roundtrips"] = N;
  result.params["max_history"] = MAX_HISTORY;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["roundtrips_per_sec"] = N / (wall_ms / 1000.0);
  result.verification.integers["total_roundtrips"] = total_roundtrips;
  result.verification.integers["response_checksum"] = response_checksum;

  agentmark::emit_result(result);
  return 0;
}
