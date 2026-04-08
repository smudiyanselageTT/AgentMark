#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

int main() {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_path = fs::current_path() / "data" / "jsonl" / data_size / "transcript.jsonl";

  if (!fs::exists(data_path)) {
    std::cerr << "JSONL transcript not found: " << data_path << "\n";
    return 1;
  }

  // Read all lines into memory
  std::vector<std::string> lines;
  int64_t total_input_bytes = 0;
  {
    std::ifstream f(data_path);
    std::string line;
    while (std::getline(f, line)) {
      if (!line.empty()) {
        total_input_bytes += static_cast<int64_t>(line.size()) + 1;
        lines.push_back(std::move(line));
      }
    }
  }

  auto start = agentmark::now();

  // Phase 1: Full parse — parse every JSONL line
  int64_t total_lines_parsed = 0;
  int64_t user_msg_count = 0;
  int64_t assistant_msg_count = 0;
  int64_t tool_result_count = 0;
  uint64_t content_hash = 0xcbf29ce484222325ULL;

  for (const auto& line : lines) {
    auto j = json::parse(line, nullptr, false);
    if (j.is_discarded()) continue;
    total_lines_parsed++;

    if (j.contains("message") && j["message"].contains("role")) {
      const auto& role = j["message"]["role"];
      if (role == "user") user_msg_count++;
      else if (role == "assistant") assistant_msg_count++;
      else if (role == "toolResult") tool_result_count++;

      if (j["message"].contains("content") && j["message"]["content"].is_array()) {
        for (const auto& item : j["message"]["content"]) {
          if (item.contains("text") && item["text"].is_string()) {
            const std::string& text = item["text"].get_ref<const std::string&>();
            for (unsigned char c : text) {
              content_hash ^= static_cast<uint64_t>(c);
              content_hash *= 0x100000001b3ULL;
            }
          }
        }
      }
    }
  }

  auto parse_end = agentmark::now();
  double parse_ms = agentmark::elapsed_ms(start, parse_end);

  // Phase 2: Serialize + append — create 1,000 new lines
  const int APPEND_COUNT = 1000;
  uint32_t state = 42;
  std::string append_buf;
  append_buf.reserve(APPEND_COUNT * 512);

  for (int i = 0; i < APPEND_COUNT; ++i) {
    json msg;
    msg["id"] = "new_" + std::to_string(i);
    msg["parentId"] = "new_" + std::to_string(std::max(0, i - 1));
    msg["timestamp"] = "2026-04-07T12:00:00.000Z";
    int role_r = lcg(&state) % 3;
    if (role_r == 0) msg["message"]["role"] = "user";
    else if (role_r == 1) msg["message"]["role"] = "assistant";
    else msg["message"]["role"] = "toolResult";
    std::string text;
    int words = 10 + static_cast<int>(lcg(&state) % 100);
    for (int w = 0; w < words; ++w) {
      if (w > 0) text += ' ';
      int wlen = 2 + static_cast<int>(lcg(&state) % 8);
      for (int c = 0; c < wlen; ++c)
        text += static_cast<char>('a' + lcg(&state) % 26);
    }
    msg["message"]["content"] = json::array({json{{"type", "text"}, {"text", text}}});
    msg["usage"]["inputTokens"] = static_cast<int>(lcg(&state) % 5000);
    msg["usage"]["outputTokens"] = static_cast<int>(lcg(&state) % 2000);
    append_buf += msg.dump(-1, ' ', false, json::error_handler_t::replace);
    append_buf += '\n';
  }

  auto append_end = agentmark::now();
  double append_ms = agentmark::elapsed_ms(parse_end, append_end);

  // Phase 3: Selective filter — extract only assistant messages with tool_use
  int64_t tool_use_assistant_count = 0;
  for (const auto& line : lines) {
    auto j = json::parse(line, nullptr, false);
    if (j.is_discarded()) continue;
    if (!j.contains("message")) continue;
    const auto& m = j["message"];
    if (m.contains("role") && m["role"] == "assistant" && m.contains("content")) {
      for (const auto& item : m["content"]) {
        if (item.contains("type") && item["type"] == "tool_use") {
          tool_use_assistant_count++;
          break;
        }
      }
    }
  }

  auto end_time = agentmark::now();
  double filter_ms = agentmark::elapsed_ms(append_end, end_time);
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.jsonl_transcript";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_lines"] = static_cast<int64_t>(lines.size());
  result.params["input_bytes"] = total_input_bytes;
  result.params["append_count"] = APPEND_COUNT;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.95;
  result.iterations = 1;
  result.metrics["lines_per_sec"] = (total_lines_parsed * 1000.0) / parse_ms;
  result.metrics["parse_throughput_mb_per_sec"] =
      (total_input_bytes / (1024.0 * 1024.0)) / (parse_ms / 1000.0);
  result.metrics["append_lines_per_sec"] = (APPEND_COUNT * 1000.0) / append_ms;
  result.verification.integers["total_lines_parsed"] = total_lines_parsed;
  result.verification.integers["user_msg_count"] = user_msg_count;
  result.verification.integers["assistant_msg_count"] = assistant_msg_count;
  result.verification.integers["tool_result_count"] = tool_result_count;
  result.verification.integers["tool_use_assistant_count"] = tool_use_assistant_count;
  result.verification.integers["content_checksum"] = static_cast<int64_t>(content_hash);
  result.verification.integers["append_bytes"] = static_cast<int64_t>(append_buf.size());

  agentmark::emit_result(result);
  return 0;
}
