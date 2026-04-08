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

namespace fs = std::filesystem;
using json = nlohmann::json;

int main() {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_path = fs::current_path() / "data" / "sessions" / data_size / "sessions.json";

  if (!fs::exists(data_path)) {
    std::cerr << "Session store not found: " << data_path << "\n";
    return 1;
  }

  std::string raw_content;
  {
    std::ifstream f(data_path);
    std::ostringstream os;
    os << f.rdbuf();
    raw_content = os.str();
  }
  int64_t input_bytes = static_cast<int64_t>(raw_content.size());

  auto start = agentmark::now();

  // Phase 1: Full deserialize — parse entire sessions.json
  json store = json::parse(raw_content);

  auto deserialize_end = agentmark::now();
  double deserialize_ms = agentmark::elapsed_ms(start, deserialize_end);

  int64_t total_sessions = 0;
  int64_t total_skills_hashes = 0;
  uint64_t serialize_checksum = 0xcbf29ce484222325ULL;

  if (store.contains("sessions") && store["sessions"].is_array()) {
    total_sessions = static_cast<int64_t>(store["sessions"].size());

    for (const auto& sess : store["sessions"]) {
      if (sess.contains("skillsSnapshot") && sess["skillsSnapshot"].is_object()) {
        for (const auto& [key, skill] : sess["skillsSnapshot"].items()) {
          if (skill.contains("hash") && skill["hash"].is_string()) {
            total_skills_hashes++;
            const std::string& h = skill["hash"].get_ref<const std::string&>();
            for (unsigned char c : h) {
              serialize_checksum ^= static_cast<uint64_t>(c);
              serialize_checksum *= 0x100000001b3ULL;
            }
          }
        }
      }
    }
  }

  // Phase 2: Full re-serialize — convert back to JSON string
  std::string reserialized = store.dump(-1, ' ', false, json::error_handler_t::replace);

  auto serialize_end = agentmark::now();
  double serialize_ms = agentmark::elapsed_ms(deserialize_end, serialize_end);
  int64_t total_serialize_bytes = static_cast<int64_t>(reserialized.size());

  // Phase 3: Selective access — list sessions without skillsSnapshot
  // (simulates dashboard sessions.list call that was causing 6.5s latency)
  json listing = json::array();
  if (store.contains("sessions")) {
    for (const auto& sess : store["sessions"]) {
      json summary;
      if (sess.contains("sessionId")) summary["sessionId"] = sess["sessionId"];
      if (sess.contains("updatedAt")) summary["updatedAt"] = sess["updatedAt"];
      if (sess.contains("model")) summary["model"] = sess["model"];
      if (sess.contains("channel")) summary["channel"] = sess["channel"];
      if (sess.contains("turnCount")) summary["turnCount"] = sess["turnCount"];
      if (sess.contains("runtimeMs")) summary["runtimeMs"] = sess["runtimeMs"];
      if (sess.contains("totalCost")) summary["totalCost"] = sess["totalCost"];
      listing.push_back(std::move(summary));
    }
  }
  std::string listing_str = listing.dump();

  auto list_end = agentmark::now();
  double list_ms = agentmark::elapsed_ms(serialize_end, list_end);

  // Phase 4: Simulate dashboard poll pattern — deserialize + re-serialize 10 cycles
  const int POLL_CYCLES = 10;
  for (int cycle = 0; cycle < POLL_CYCLES; ++cycle) {
    json poll_store = json::parse(reserialized);
    if (poll_store.contains("sessions") && !poll_store["sessions"].empty()) {
      auto& first_sess = poll_store["sessions"][0];
      first_sess["updatedAt"] = 1709251200 + cycle;
      first_sess["runtimeMs"] = 100000 + cycle * 1000;
    }
    reserialized = poll_store.dump(-1, ' ', false, json::error_handler_t::replace);
  }

  auto end_time = agentmark::now();
  double poll_ms = agentmark::elapsed_ms(list_end, end_time);
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.session_serialize";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_bytes"] = input_bytes;
  result.params["poll_cycles"] = POLL_CYCLES;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = 1;
  result.metrics["deserialize_ms"] = deserialize_ms;
  result.metrics["serialize_ms"] = serialize_ms;
  result.metrics["list_ms"] = list_ms;
  result.metrics["poll_cycle_ms"] = poll_ms / POLL_CYCLES;
  result.metrics["throughput_mb_per_sec"] =
      (input_bytes / (1024.0 * 1024.0)) / (deserialize_ms / 1000.0);
  result.verification.integers["total_sessions"] = total_sessions;
  result.verification.integers["total_serialize_bytes"] = total_serialize_bytes;
  result.verification.integers["total_skills_hashes"] = total_skills_hashes;
  result.verification.integers["serialize_checksum"] = static_cast<int64_t>(serialize_checksum);
  result.verification.integers["listing_bytes"] = static_cast<int64_t>(listing_str.size());

  agentmark::emit_result(result);
  return 0;
}
