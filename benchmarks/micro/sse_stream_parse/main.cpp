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
#include <string_view>

namespace fs = std::filesystem;
using json = nlohmann::json;

struct SSEStats {
  int64_t total_events = 0;
  int64_t total_content_bytes = 0;
  int64_t tool_call_count = 0;
  int64_t malformed_count = 0;
  int64_t content_checksum = 0;
};

static void parse_sse_stream(const std::string& content, SSEStats& stats) {
  size_t pos = 0;
  uint64_t running_hash = 0xcbf29ce484222325ULL;

  while (pos < content.size()) {
    size_t line_end = content.find('\n', pos);
    if (line_end == std::string::npos) line_end = content.size();

    std::string_view line(content.data() + pos, line_end - pos);
    pos = line_end + 1;

    if (line.empty() || line[0] == ':') continue;

    if (line.size() > 6 && line.substr(0, 6) == "data: ") {
      std::string_view payload = line.substr(6);
      if (payload == "[DONE]") {
        stats.total_events++;
        continue;
      }

      auto j = json::parse(payload, nullptr, false);
      if (j.is_discarded()) {
        stats.malformed_count++;
        stats.total_events++;
        continue;
      }

      stats.total_events++;

      if (j.contains("choices") && j["choices"].is_array()) {
        for (const auto& choice : j["choices"]) {
          if (!choice.contains("delta")) continue;
          const auto& delta = choice["delta"];
          if (delta.contains("content") && delta["content"].is_string()) {
            std::string tok = delta["content"].get<std::string>();
            stats.total_content_bytes += static_cast<int64_t>(tok.size());
            for (unsigned char c : tok) {
              running_hash ^= static_cast<uint64_t>(c);
              running_hash *= 0x100000001b3ULL;
            }
          }
          if (delta.contains("tool_calls")) stats.tool_call_count++;
        }
      }
    }
  }
  stats.content_checksum = static_cast<int64_t>(running_hash);
}

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_path = fs::current_path() / "data" / "sse" / data_size / "stream.txt";
  if (argc >= 2) data_path = argv[1];

  if (!fs::exists(data_path)) {
    std::cerr << "SSE stream file not found: " << data_path << "\n";
    return 1;
  }

  std::string content;
  {
    std::ifstream f(data_path);
    std::ostringstream os;
    os << f.rdbuf();
    content = os.str();
  }

  SSEStats stats{};
  auto start = agentmark::now();
  parse_sse_stream(content, stats);
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);
  double mb = content.size() / (1024.0 * 1024.0);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.sse_stream_parse";
  result.version = "2.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_size_bytes"] = static_cast<int64_t>(content.size());
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = 1;
  result.metrics["throughput_mb_per_sec"] = mb / (wall_ms / 1000.0);
  result.metrics["events_per_sec"] = (stats.total_events * 1000.0) / wall_ms;
  result.verification.integers["total_events"] = stats.total_events;
  result.verification.integers["total_content_bytes"] = stats.total_content_bytes;
  result.verification.integers["tool_call_count"] = stats.tool_call_count;
  result.verification.integers["malformed_count"] = stats.malformed_count;
  result.verification.integers["content_checksum"] = stats.content_checksum;

  agentmark::emit_result(result);
  return 0;
}
