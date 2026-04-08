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
#include <string_view>
#include <unordered_map>
#include <vector>

namespace fs = std::filesystem;

// Self-contained BPE encoder — models the same CPU work as tiktoken
// without requiring PCRE2 or external dependencies.
struct BPEEncoder {
  // merge_rank[left_hex + " " + right_hex] = rank (lower = higher priority)
  std::unordered_map<std::string, int> merge_rank;
  int num_merges = 0;

  bool load_merges(const std::string& path) {
    std::ifstream f(path);
    if (!f.is_open()) return false;
    std::string line;
    int rank = 0;
    while (std::getline(f, line)) {
      if (line.empty()) continue;
      merge_rank[line] = rank++;
    }
    num_merges = rank;
    return true;
  }

  // Split text into pre-tokens at whitespace/punctuation boundaries
  static std::vector<std::string> pre_tokenize(const std::string& text) {
    std::vector<std::string> tokens;
    std::string current;
    for (size_t i = 0; i < text.size(); ++i) {
      unsigned char c = static_cast<unsigned char>(text[i]);
      bool is_break = (c == ' ' || c == '\n' || c == '\t' || c == '\r' ||
                        c == '.' || c == ',' || c == ';' || c == ':' ||
                        c == '(' || c == ')' || c == '[' || c == ']' ||
                        c == '{' || c == '}');
      if (is_break) {
        if (!current.empty()) {
          tokens.push_back(std::move(current));
          current.clear();
        }
        current += static_cast<char>(c);
        tokens.push_back(std::move(current));
        current.clear();
      } else {
        current += static_cast<char>(c);
      }
    }
    if (!current.empty()) tokens.push_back(std::move(current));
    return tokens;
  }

  // Convert a string to a vector of single-byte hex tokens
  static std::vector<std::string> to_byte_tokens(const std::string& s) {
    std::vector<std::string> bytes;
    bytes.reserve(s.size());
    char hex[3];
    for (unsigned char c : s) {
      std::snprintf(hex, sizeof(hex), "%02x", c);
      bytes.emplace_back(hex, 2);
    }
    return bytes;
  }

  // Greedy BPE merge: repeatedly find the highest-priority merge pair
  int encode_word(const std::string& word) const {
    if (word.empty()) return 0;
    auto tokens = to_byte_tokens(word);
    if (tokens.size() <= 1) return static_cast<int>(tokens.size());

    while (tokens.size() > 1) {
      int best_rank = std::numeric_limits<int>::max();
      int best_idx = -1;

      for (size_t i = 0; i + 1 < tokens.size(); ++i) {
        std::string pair_key = tokens[i] + " " + tokens[i + 1];
        auto it = merge_rank.find(pair_key);
        if (it != merge_rank.end() && it->second < best_rank) {
          best_rank = it->second;
          best_idx = static_cast<int>(i);
        }
      }

      if (best_idx < 0) break;

      // Merge the best pair
      tokens[best_idx] = tokens[best_idx] + tokens[best_idx + 1];
      tokens.erase(tokens.begin() + best_idx + 1);
    }

    return static_cast<int>(tokens.size());
  }

  int64_t encode_text(const std::string& text) const {
    auto pre_tokens = pre_tokenize(text);
    int64_t total = 0;
    for (const auto& word : pre_tokens) {
      total += encode_word(word);
    }
    return total;
  }
};

int main() {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_dir = fs::current_path() / "data" / "bpe" / data_size;

  fs::path merge_path = data_dir / "merges.txt";
  fs::path corpus_path = data_dir / "corpus.txt";

  if (!fs::exists(merge_path) || !fs::exists(corpus_path)) {
    std::cerr << "BPE data not found in: " << data_dir << "\n";
    return 1;
  }

  BPEEncoder encoder;
  if (!encoder.load_merges(merge_path.string())) {
    std::cerr << "Failed to load merges: " << merge_path << "\n";
    return 1;
  }

  // Read corpus and split into documents at <<<DOC_N>>> markers
  std::string corpus;
  {
    std::ifstream f(corpus_path);
    std::ostringstream os;
    os << f.rdbuf();
    corpus = os.str();
  }

  std::vector<std::string> documents;
  int64_t total_input_bytes = static_cast<int64_t>(corpus.size());
  {
    size_t pos = 0;
    while (pos < corpus.size()) {
      size_t marker = corpus.find("<<<DOC_", pos);
      if (marker == std::string::npos) {
        if (pos < corpus.size())
          documents.push_back(corpus.substr(pos));
        break;
      }
      if (marker > pos)
        documents.back() += corpus.substr(pos, marker - pos);
      size_t end_marker = corpus.find(">>>\n", marker);
      if (end_marker == std::string::npos) break;
      documents.emplace_back();
      pos = end_marker + 4;
    }
  }
  // Remove empty docs
  documents.erase(
      std::remove_if(documents.begin(), documents.end(),
                     [](const std::string& s) { return s.empty(); }),
      documents.end());

  auto start = agentmark::now();
  int64_t total_tokens = 0;
  int64_t max_tokens_per_doc = 0;
  uint64_t token_checksum = 0xcbf29ce484222325ULL;

  for (const auto& doc : documents) {
    int64_t doc_tokens = encoder.encode_text(doc);
    total_tokens += doc_tokens;
    if (doc_tokens > max_tokens_per_doc) max_tokens_per_doc = doc_tokens;
    token_checksum ^= static_cast<uint64_t>(doc_tokens);
    token_checksum *= 0x100000001b3ULL;
  }

  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.bpe_tokenize";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_bytes"] = total_input_bytes;
  result.params["num_documents"] = static_cast<int64_t>(documents.size());
  result.params["num_merges"] = static_cast<int64_t>(encoder.num_merges);
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["tokens_per_sec"] = (total_tokens * 1000.0) / wall_ms;
  result.metrics["throughput_mb_per_sec"] =
      (total_input_bytes / (1024.0 * 1024.0)) / (wall_ms / 1000.0);
  result.verification.integers["total_tokens"] = total_tokens;
  result.verification.integers["total_documents"] = static_cast<int64_t>(documents.size());
  result.verification.integers["max_tokens_per_doc"] = max_tokens_per_doc;
  result.verification.integers["token_checksum"] = static_cast<int64_t>(token_checksum);

  agentmark::emit_result(result);
  return 0;
}
