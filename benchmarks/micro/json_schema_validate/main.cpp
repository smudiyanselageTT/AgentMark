#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <valijson/adapters/nlohmann_json_adapter.hpp>
#include <valijson/schema.hpp>
#include <valijson/schema_parser.hpp>
#include <valijson/validator.hpp>
#include <cstdint>
#include <string>
#include <vector>

using json = nlohmann::json;

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static json make_tool_schema() {
  return json::parse(R"({
    "type": "object",
    "properties": {
      "name": {"type": "string", "minLength": 1},
      "arguments": {
        "type": "object",
        "properties": {
          "path": {"type": "string"},
          "content": {"type": "string"},
          "line": {"type": "integer", "minimum": 0},
          "query": {"type": "string"},
          "timeout": {"type": "integer", "minimum": 0, "maximum": 300}
        },
        "required": ["path"]
      }
    },
    "required": ["name", "arguments"]
  })");
}

static const char* TOOL_NAMES[] = {
  "read_file", "write_file", "edit_file", "execute",
  "search", "browser_open", "memory_store", "cron_set",
  "sessions_list", "canvas_push"
};

static json make_valid_payload(uint32_t* state) {
  json j;
  j["name"] = TOOL_NAMES[lcg(state) % 10];
  j["arguments"]["path"] = "/workspace/src/file_" + std::to_string(lcg(state) % 1000) + ".py";
  if (lcg(state) % 3 == 0)
    j["arguments"]["content"] = "line_content_" + std::to_string(lcg(state) % 10000);
  if (lcg(state) % 4 == 0)
    j["arguments"]["line"] = static_cast<int>(lcg(state) % 500);
  if (lcg(state) % 5 == 0)
    j["arguments"]["timeout"] = static_cast<int>(lcg(state) % 301);
  return j;
}

static json make_invalid_payload(uint32_t* state) {
  int kind = lcg(state) % 5;
  json j;
  switch (kind) {
    case 0: // missing "name"
      j["arguments"]["path"] = "/some/path";
      break;
    case 1: // missing "arguments"
      j["name"] = "read_file";
      break;
    case 2: // name is not string
      j["name"] = 42;
      j["arguments"]["path"] = "/some/path";
      break;
    case 3: // missing required "path" in arguments
      j["name"] = "write_file";
      j["arguments"]["content"] = "hello";
      break;
    case 4: // timeout out of range
      j["name"] = "execute";
      j["arguments"]["path"] = "/bin/ls";
      j["arguments"]["timeout"] = 999;
      break;
  }
  return j;
}

int main() {
  agentmark::init_thread_config();
  const int TOTAL = agentmark::is_ref_size() ? 1000000 : 10000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  json schema_json = make_tool_schema();
  valijson::Schema schema;
  valijson::SchemaParser schema_parser;
  valijson::adapters::NlohmannJsonAdapter schema_adapter(schema_json);
  schema_parser.populateSchema(schema_adapter, schema);

  std::vector<json> payloads(TOTAL);
  int64_t expected_valid = 0;
  for (int i = 0; i < TOTAL; ++i) {
    if (lcg(&state) % 4 == 0) {
      payloads[i] = make_invalid_payload(&state);
    } else {
      payloads[i] = make_valid_payload(&state);
      expected_valid++;
    }
  }

  int64_t valid_count = 0;
  int64_t invalid_count = 0;
  int64_t error_checksum = 0;
  valijson::Validator validator;

  auto start = agentmark::now();
  for (int i = 0; i < TOTAL; ++i) {
    valijson::adapters::NlohmannJsonAdapter adapter(payloads[i]);
    valijson::ValidationResults results;
    bool ok = validator.validate(schema, adapter, &results);
    if (ok) {
      valid_count++;
    } else {
      invalid_count++;
      error_checksum ^= static_cast<int64_t>(i);
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.json_schema_validate";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["total_payloads"] = TOTAL;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["validations_per_sec"] = TOTAL / (wall_ms / 1000.0);
  result.verification.integers["valid_count"] = valid_count;
  result.verification.integers["invalid_count"] = invalid_count;
  result.verification.integers["error_checksum"] = error_checksum;

  agentmark::emit_result(result);
  return 0;
}
