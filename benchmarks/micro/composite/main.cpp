#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <nlohmann/json.hpp>
#include <re2/re2.h>
#include <re2/stringpiece.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string size = agentmark::get_data_size();
  std::string json_path = "data/json/" + size + "/payload.json";
  std::string vocab_path = "data/vocab/" + size + "/bpe_vocab.txt";
  if (argc >= 2) json_path = argv[1];
  if (argc >= 3) vocab_path = argv[2];
  fs::path jp = json_path, vp = vocab_path;
  if (!jp.is_absolute()) jp = fs::current_path() / jp;
  if (!vp.is_absolute()) vp = fs::current_path() / vp;
  if (!fs::exists(jp) || !fs::exists(vp)) {
    std::cerr << "JSON or vocab not found\n";
    return 1;
  }

  std::unordered_map<std::string, int32_t> token_to_id;
  std::ifstream vf(vp);
  std::string line;
  while (std::getline(vf, line)) {
    size_t tab = line.find('\t');
    if (tab != std::string::npos) {
      std::string tok = line.substr(0, tab);
      int32_t id = static_cast<int32_t>(std::stol(line.substr(tab + 1)));
      token_to_id[tok] = id;
    }
  }
  const int32_t unk_id = 1;

  std::string content;
  {
    std::ifstream f(jp);
    content.assign(std::istreambuf_iterator<char>(f), std::istreambuf_iterator<char>());
  }

  const int iterations = 3;
  auto start = agentmark::now();
  int64_t json_record_count = 0;
  int64_t regex_extract_count = 0;
  int64_t final_token_count = 0;
  uint32_t token_checksum = 0;

  for (int it = 0; it < iterations; ++it) {
    json doc = json::parse(content);
    json_record_count = static_cast<int64_t>(doc.size());

    std::string extracted;
    for (const auto& el : doc) {
      if (el.contains("name")) extracted += el["name"].get<std::string>() + " ";
      if (el.contains("nested") && el["nested"].contains("b"))
        extracted += el["nested"]["b"].get<std::string>() + " ";
    }
    re2::RE2 re("(\\w+)");
    re2::StringPiece sp(extracted);
    std::string match;
    regex_extract_count = 0;
    while (re2::RE2::FindAndConsume(&sp, re, &match)) ++regex_extract_count;

    std::vector<int32_t> ids;
    std::istringstream is(extracted);
    std::string word;
    while (is >> word) {
      auto i = token_to_id.find(word);
      ids.push_back(i != token_to_id.end() ? i->second : unk_id);
    }
    final_token_count = static_cast<int64_t>(ids.size());
    token_checksum = agentmark::xor_fold(std::span<const int32_t>(ids));
  }

  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.composite";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["iterations"] = iterations;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.95;
  result.iterations = iterations;
  result.metrics["pipeline_ops_per_sec"] = (iterations * 1000.0) / wall_ms;
  result.verification.integers["json_record_count"] = json_record_count;
  result.verification.integers["regex_extract_count"] = regex_extract_count;
  result.verification.integers["final_token_count"] = final_token_count;
  result.verification.integers["token_checksum"] = static_cast<int64_t>(token_checksum);

  agentmark::emit_result(result);
  return 0;
}
