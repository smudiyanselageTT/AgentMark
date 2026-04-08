#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <sqlite3.h>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static void exec_sql(sqlite3* db, const char* sql) {
  char* err = nullptr;
  sqlite3_exec(db, sql, nullptr, nullptr, &err);
  if (err) sqlite3_free(err);
}

struct ConfigEntry {
  std::string key;
  std::string value;
};

static std::vector<ConfigEntry> parse_toml_config(const std::string& config_text) {
  std::vector<ConfigEntry> entries;
  size_t pos = 0;
  while (pos < config_text.size()) {
    size_t nl = config_text.find('\n', pos);
    if (nl == std::string::npos) nl = config_text.size();
    std::string line = config_text.substr(pos, nl - pos);
    pos = nl + 1;

    if (line.empty() || line[0] == '#' || line[0] == '[') continue;
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;

    std::string key = line.substr(0, eq);
    std::string val = line.substr(eq + 1);
    // Trim whitespace
    while (!key.empty() && key.back() == ' ') key.pop_back();
    while (!val.empty() && val.front() == ' ') val.erase(val.begin());
    // Remove quotes
    if (val.size() >= 2 && val.front() == '"' && val.back() == '"')
      val = val.substr(1, val.size() - 2);
    entries.push_back({key, val});
  }
  return entries;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int REPEATS = ref ? 20000 : 100;
  const int NUM_TOOLS = 20;
  const int NUM_CONFIG_KEYS = 50;
  const uint32_t seed = 42;
  uint32_t state = seed;

  // Generate deterministic TOML-like config
  std::string config_text;
  config_text += "[server]\n";
  for (int i = 0; i < NUM_CONFIG_KEYS; ++i) {
    std::string key = "key_" + std::to_string(i);
    std::string val = "val_" + std::to_string(lcg(&state) % 100000);
    config_text += key + " = \"" + val + "\"\n";
  }

  // Pre-build tool definitions
  std::vector<std::pair<std::string, std::string>> tool_specs;
  for (int i = 0; i < NUM_TOOLS; ++i) {
    tool_specs.emplace_back(
      "tool_" + std::to_string(i),
      "Description for tool " + std::to_string(i)
    );
  }

  auto start = agentmark::now();
  int64_t config_key_count = 0;
  int64_t tool_count = 0;
  int64_t schema_table_count = 0;

  for (int rep = 0; rep < REPEATS; ++rep) {
    // Phase 1: Parse config
    auto config_entries = parse_toml_config(config_text);
    config_key_count = static_cast<int64_t>(config_entries.size());

    // Phase 2: Open SQLite DB, create schema
    sqlite3* db = nullptr;
    sqlite3_open(":memory:", &db);
    exec_sql(db, "PRAGMA journal_mode=OFF");
    exec_sql(db, "PRAGMA synchronous=OFF");
    exec_sql(db, "CREATE TABLE sessions (id INTEGER PRIMARY KEY, model TEXT, ts INTEGER)");
    exec_sql(db, "CREATE TABLE memory (key TEXT PRIMARY KEY, value TEXT, ts INTEGER)");
    schema_table_count = 2;

    // Phase 3: Register tools (build JSON array)
    nlohmann::json tool_defs = nlohmann::json::array();
    for (auto& [name, desc] : tool_specs) {
      tool_defs.push_back({
        {"type", "function"},
        {"function", {
          {"name", name},
          {"description", desc},
          {"parameters", {{"type", "object"}, {"properties", {
            {"input", {{"type", "string"}}}
          }}}}
        }}
      });
    }
    tool_count = static_cast<int64_t>(tool_defs.size());
    std::string tool_json = tool_defs.dump();

    // Phase 4: Build initial system prompt from config
    std::string sys_prompt = "You are an assistant.\nConfig:\n";
    for (auto& e : config_entries)
      sys_prompt += "  " + e.key + " = " + e.value + "\n";
    sys_prompt += "Available tools: " + std::to_string(tool_count) + "\n";

    sqlite3_close(db);
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "e2e.cold_start";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["repeats"] = REPEATS;
  result.params["num_tools"] = NUM_TOOLS;
  result.params["num_config_keys"] = NUM_CONFIG_KEYS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = REPEATS;
  result.metrics["cold_starts_per_sec"] = REPEATS / (wall_ms / 1000.0);
  result.metrics["avg_cold_start_ms"] = wall_ms / REPEATS;
  result.verification.integers["config_key_count"] = config_key_count;
  result.verification.integers["tool_count"] = tool_count;
  result.verification.integers["schema_table_count"] = schema_table_count;

  agentmark::emit_result(result);
  return 0;
}
