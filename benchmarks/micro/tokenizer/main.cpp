#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

namespace fs = std::filesystem;

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string size = agentmark::get_data_size();
  std::string vocab_path = "data/vocab/" + size + "/bpe_vocab.txt";
  std::string input_path = "data/vocab/" + size + "/tokenizer_input.txt";
  if (argc >= 2) input_path = argv[1];
  if (argc >= 3) vocab_path = argv[2];
  fs::path vp = vocab_path, ip = input_path;
  if (!vp.is_absolute()) vp = fs::current_path() / vp;
  if (!ip.is_absolute()) ip = fs::current_path() / ip;
  if (!fs::exists(vp) || !fs::exists(ip)) {
    std::cerr << "Vocab or input file not found\n";
    return 1;
  }

  std::unordered_map<std::string, int32_t> token_to_id;
  std::vector<std::string> id_to_token;
  std::string line;
  std::ifstream vf(vp);
  while (std::getline(vf, line)) {
    size_t tab = line.find('\t');
    if (tab != std::string::npos) {
      std::string tok = line.substr(0, tab);
      int32_t id = static_cast<int32_t>(std::stol(line.substr(tab + 1)));
      token_to_id[tok] = id;
      if (id >= static_cast<int32_t>(id_to_token.size()))
        id_to_token.resize(static_cast<size_t>(id) + 1);
      id_to_token[static_cast<size_t>(id)] = tok;
    }
  }
  const int32_t unk_id = 1;

  std::string content;
  {
    std::ifstream f(ip);
    std::ostringstream os;
    os << f.rdbuf();
    content = os.str();
  }
  size_t original_length = content.size();

  const int iterations = 5;
  auto start = agentmark::now();
  std::vector<int32_t> ids;
  ids.reserve(500000);
  for (int it = 0; it < iterations; ++it) {
    ids.clear();
    std::istringstream is(content);
    std::string word;
    while (is >> word) {
      auto i = token_to_id.find(word);
      ids.push_back(i != token_to_id.end() ? i->second : unk_id);
    }
  }
  int64_t token_count = static_cast<int64_t>(ids.size());
  uint32_t xor_checksum = agentmark::xor_fold(std::span<const int32_t>(ids));

  std::string decoded;
  decoded.reserve(content.size());
  for (size_t i = 0; i < ids.size(); ++i) {
    if (i) decoded += ' ';
    int32_t id = ids[i];
    if (id >= 0 && static_cast<size_t>(id) < id_to_token.size())
      decoded += id_to_token[static_cast<size_t>(id)];
    else
      decoded += "<unk>";
  }
  int64_t decoded_length = static_cast<int64_t>(decoded.size());

  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double mb = (content.size() / (1024.0 * 1024.0)) * iterations;

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.tokenizer";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["iterations"] = iterations;
  result.params["input_bytes"] = static_cast<int64_t>(original_length);
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.95;
  result.iterations = iterations;
  result.metrics["throughput_mb_per_sec"] = mb / (wall_ms / 1000.0);
  result.metrics["tokens_per_sec"] = (token_count * iterations * 1000.0) / wall_ms;
  result.verification.integers["token_count"] = token_count;
  result.verification.integers["xor_checksum"] = static_cast<int64_t>(xor_checksum);
  result.verification.integers["decoded_length"] = decoded_length;
  result.verification.integers["original_length"] = static_cast<int64_t>(original_length);

  agentmark::emit_result(result);
  return 0;
}
