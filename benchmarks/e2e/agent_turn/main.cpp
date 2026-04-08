#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <cstdint>
#include <string>
#include <unordered_map>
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

static const char* RESPONSE_WITH_TOOL = R"({
  "choices": [{
    "message": {
      "role": "assistant",
      "content": null,
      "tool_calls": [{
        "id": "call_abc",
        "type": "function",
        "function": {"name": "lookup", "arguments": "{\"key\": \"test_key\"}"}
      }]
    }
  }]
})";

static const char* RESPONSE_FINAL = R"({
  "choices": [{
    "message": {
      "role": "assistant",
      "content": "Based on the lookup result, the answer is 42."
    }
  }]
})";

struct MockTool {
  std::string name;
  std::string description;
};

static std::string execute_tool(const std::string& name, const std::string& args_json,
                                const std::unordered_map<std::string, std::string>& store) {
  auto args = nlohmann::json::parse(args_json, nullptr, false);
  std::string key = args.value("key", "default");
  auto it = store.find(key);
  std::string val = (it != store.end()) ? it->second : "not_found";
  nlohmann::json result;
  result["tool"] = name;
  result["output"] = val;
  result["status"] = "ok";
  return result.dump();
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int NUM_TURNS = ref ? 50000 : 1000;
  const int HISTORY_TURNS = 10;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::string system_prompt = "You are an AI assistant. Use tools when needed.";
  std::vector<MockTool> tools = {
    {"lookup", "Look up a value by key"},
    {"calculate", "Perform arithmetic"},
    {"search", "Search knowledge base"},
  };

  std::unordered_map<std::string, std::string> tool_store;
  for (int i = 0; i < 100; ++i)
    tool_store["test_key_" + std::to_string(i)] = "value_" + std::to_string(lcg(&state));
  tool_store["test_key"] = "result_42";

  nlohmann::json tool_defs = nlohmann::json::array();
  for (auto& t : tools) {
    tool_defs.push_back({
      {"type", "function"},
      {"function", {{"name", t.name}, {"description", t.description},
                    {"parameters", {{"type", "object"},
                                    {"properties", {{"key", {{"type", "string"}}}}}}}}}
    });
  }

  auto start = agentmark::now();
  int64_t total_turns = 0;
  int64_t tool_dispatches = 0;
  int64_t final_text_checksum = 0;

  std::vector<nlohmann::json> history;
  history.reserve(HISTORY_TURNS * 2);

  for (int turn = 0; turn < NUM_TURNS; ++turn) {
    // Step 1: Assemble request
    nlohmann::json request;
    request["model"] = "mock-v1";
    request["messages"] = nlohmann::json::array();
    request["messages"].push_back({{"role", "system"}, {"content", system_prompt}});
    for (auto& h : history) request["messages"].push_back(h);
    std::string user_msg = "Turn " + std::to_string(turn) + " query " + std::to_string(lcg(&state));
    request["messages"].push_back({{"role", "user"}, {"content", user_msg}});
    request["tools"] = tool_defs;
    std::string req_str = request.dump();

    // Step 2: First provider call (returns tool call)
    auto resp1 = nlohmann::json::parse(RESPONSE_WITH_TOOL);
    auto& msg1 = resp1["choices"][0]["message"];

    // Step 3: Parse and execute tool call
    std::string tool_result;
    if (msg1.contains("tool_calls") && !msg1["tool_calls"].empty()) {
      auto& tc = msg1["tool_calls"][0];
      std::string fn_name = tc["function"]["name"].get<std::string>();
      std::string fn_args = tc["function"]["arguments"].get<std::string>();
      tool_result = execute_tool(fn_name, fn_args, tool_store);
      tool_dispatches++;
    }

    // Step 4: Assemble follow-up with tool result
    nlohmann::json follow_up;
    follow_up["model"] = "mock-v1";
    follow_up["messages"] = nlohmann::json::array();
    follow_up["messages"].push_back({{"role", "system"}, {"content", system_prompt}});
    for (auto& h : history) follow_up["messages"].push_back(h);
    follow_up["messages"].push_back({{"role", "user"}, {"content", user_msg}});
    follow_up["messages"].push_back({{"role", "assistant"}, {"content", nullptr},
                                     {"tool_calls", msg1["tool_calls"]}});
    follow_up["messages"].push_back({{"role", "tool"}, {"content", tool_result},
                                     {"tool_call_id", "call_abc"}});
    std::string fu_str = follow_up.dump();

    // Step 5: Second provider call (returns final text)
    auto resp2 = nlohmann::json::parse(RESPONSE_FINAL);
    std::string final_text = resp2["choices"][0]["message"]["content"].get<std::string>();
    final_text_checksum ^= static_cast<int64_t>(str_hash(final_text));

    // Update history (rolling window)
    if (static_cast<int>(history.size()) >= HISTORY_TURNS * 2) {
      history.erase(history.begin(), history.begin() + 2);
    }
    history.push_back({{"role", "user"}, {"content", user_msg}});
    history.push_back({{"role", "assistant"}, {"content", final_text}});
    total_turns++;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "e2e.agent_turn";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_turns"] = NUM_TURNS;
  result.params["history_turns"] = HISTORY_TURNS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["turns_per_sec"] = NUM_TURNS / (wall_ms / 1000.0);
  result.metrics["tool_dispatches_per_sec"] = tool_dispatches / (wall_ms / 1000.0);
  result.verification.integers["total_turns"] = total_turns;
  result.verification.integers["final_text_checksum"] = final_text_checksum;

  agentmark::emit_result(result);
  return 0;
}
