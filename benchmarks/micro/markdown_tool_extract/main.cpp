#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

using json = nlohmann::json;

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static std::string random_prose(uint32_t* state, int words) {
  static const char* vocab[] = {
    "the", "function", "returns", "a", "value", "based", "on", "input",
    "parameters", "and", "configuration", "settings", "for", "this",
    "module", "we", "need", "to", "consider", "performance", "implications",
    "when", "processing", "large", "datasets", "with", "multiple", "threads"
  };
  std::string out;
  for (int i = 0; i < words; ++i) {
    if (i > 0) out += ' ';
    out += vocab[lcg(state) % 28];
  }
  return out;
}

static const char* TOOL_NAMES[] = {
  "read_file", "write_file", "edit_file", "execute", "search",
  "browser_open", "memory_store", "list_dir", "git_diff", "run_tests"
};

static std::string make_tool_json(uint32_t* state, bool valid) {
  if (!valid) {
    int kind = lcg(state) % 3;
    if (kind == 0) return "{\"name\": \"read_file\", broken}";
    if (kind == 1) return "{malformed json content here";
    return "{\"name\": 42, \"arguments\": null}";
  }
  const char* name = TOOL_NAMES[lcg(state) % 10];
  int id = static_cast<int>(lcg(state) % 10000);
  std::string args;
  args += "{\"path\": \"/workspace/src/file_" + std::to_string(id) + ".py\"";
  if (lcg(state) % 3 == 0)
    args += ", \"content\": \"" + random_prose(state, lcg(state) % 20 + 5) + "\"";
  if (lcg(state) % 4 == 0)
    args += ", \"line\": " + std::to_string(lcg(state) % 500);
  args += "}";
  return "{\"name\": \"" + std::string(name) + "\", \"arguments\": " + args + "}";
}

static std::string generate_response(uint32_t* state) {
  std::string resp;
  int pattern = lcg(state) % 10;

  // Prose preamble
  resp += random_prose(state, 30 + lcg(state) % 100) + "\n\n";

  if (pattern < 3) {
    // Single tool call in json code fence
    resp += "```json\n" + make_tool_json(state, true) + "\n```\n\n";
    resp += random_prose(state, 10 + lcg(state) % 30) + "\n";
  } else if (pattern < 5) {
    // Multiple tool calls
    int n = 2 + lcg(state) % 4;
    for (int i = 0; i < n; ++i)
      resp += "```json\n" + make_tool_json(state, true) + "\n```\n\n";
    resp += random_prose(state, 10 + lcg(state) % 20) + "\n";
  } else if (pattern < 6) {
    // Unlabelled code fence with tool JSON
    resp += "```\n" + make_tool_json(state, true) + "\n```\n";
  } else if (pattern < 7) {
    // Malformed JSON in code fence
    resp += "```json\n" + make_tool_json(state, false) + "\n```\n";
    resp += random_prose(state, 5 + lcg(state) % 15) + "\n";
  } else if (pattern < 8) {
    // Code fence with actual code (not a tool call)
    resp += "```python\ndef hello():\n    print('world')\n```\n\n";
    resp += random_prose(state, 20 + lcg(state) % 40) + "\n";
  } else {
    // No tool calls at all -- just prose
    resp += random_prose(state, 50 + lcg(state) % 200) + "\n";
  }

  // Optional reasoning trace
  if (lcg(state) % 5 == 0)
    resp += "\n<thinking>" + random_prose(state, 20 + lcg(state) % 50) + "</thinking>\n";

  return resp;
}

struct ExtractionResult {
  int64_t tool_calls_found = 0;
  int64_t malformed_count = 0;
  int64_t clean_responses = 0;
  uint64_t content_hash = 0xcbf29ce484222325ULL;
};

static void extract_markdown_tool_calls(const std::string& response,
                                         ExtractionResult& result) {
  size_t pos = 0;
  bool found_any = false;

  while (pos < response.size()) {
    size_t fence_start = response.find("```", pos);
    if (fence_start == std::string::npos) break;

    size_t content_start = fence_start + 3;
    // Skip optional language tag
    size_t eol = response.find('\n', content_start);
    if (eol == std::string::npos) break;

    std::string_view lang_tag(response.data() + content_start, eol - content_start);
    bool is_json_fence = (lang_tag == "json" || lang_tag == "" || lang_tag == " ");

    content_start = eol + 1;
    size_t fence_end = response.find("```", content_start);
    if (fence_end == std::string::npos) break;

    std::string inner(response, content_start, fence_end - content_start);

    // Strip leading/trailing whitespace
    size_t first = inner.find_first_not_of(" \t\n\r");
    size_t last = inner.find_last_not_of(" \t\n\r");
    if (first != std::string::npos && last != std::string::npos)
      inner = inner.substr(first, last - first + 1);

    // Try to parse as JSON tool call
    if (!inner.empty() && (inner[0] == '{' || is_json_fence)) {
      auto j = json::parse(inner, nullptr, false);
      if (!j.is_discarded() && j.is_object() && j.contains("name")) {
        result.tool_calls_found++;
        found_any = true;
        // Hash the tool name for verification
        if (j["name"].is_string()) {
          for (unsigned char c : j["name"].get<std::string>()) {
            result.content_hash ^= static_cast<uint64_t>(c);
            result.content_hash *= 0x100000001b3ULL;
          }
        }
      } else if (j.is_discarded()) {
        result.malformed_count++;
        found_any = true;
      }
    }

    pos = fence_end + 3;
  }

  if (!found_any) result.clean_responses++;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int NUM_RESPONSES = ref ? 500000 : 5000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  // Generate all responses
  std::vector<std::string> responses(NUM_RESPONSES);
  for (int i = 0; i < NUM_RESPONSES; ++i)
    responses[i] = generate_response(&state);

  int64_t total_input_bytes = 0;
  for (const auto& r : responses)
    total_input_bytes += static_cast<int64_t>(r.size());

  ExtractionResult result{};
  auto start = agentmark::now();
  for (const auto& resp : responses)
    extract_markdown_tool_calls(resp, result);
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult br;
  br.benchmark = "micro.markdown_tool_extract";
  br.version = "1.0.0";
  br.timestamp_utc = "2026-04-07T12:00:00Z";
  br.params["num_responses"] = NUM_RESPONSES;
  br.params["input_bytes"] = total_input_bytes;
  br.wall_clock_ms = wall_ms;
  br.cpu_time_ms = wall_ms * 0.99;
  br.iterations = 1;
  br.metrics["extractions_per_sec"] = (NUM_RESPONSES * 1000.0) / wall_ms;
  br.metrics["throughput_mb_per_sec"] =
      (total_input_bytes / (1024.0 * 1024.0)) / (wall_ms / 1000.0);
  br.verification.integers["total_responses"] = NUM_RESPONSES;
  br.verification.integers["tool_calls_found"] = result.tool_calls_found;
  br.verification.integers["malformed_count"] = result.malformed_count;
  br.verification.integers["clean_responses"] = result.clean_responses;
  br.verification.integers["content_checksum"] = static_cast<int64_t>(result.content_hash);

  agentmark::emit_result(br);
  return 0;
}
