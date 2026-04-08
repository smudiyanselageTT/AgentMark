#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;

struct PDFStats {
  int64_t page_count = 0;
  int64_t total_text_bytes = 0;
  int64_t text_object_count = 0;
  int64_t text_checksum = 0;
};

static std::string extract_parenthesized(const std::string& s, size_t pos) {
  if (pos >= s.size() || s[pos] != '(') return "";
  std::string result;
  int depth = 1;
  pos++;
  while (pos < s.size() && depth > 0) {
    if (s[pos] == '\\' && pos + 1 < s.size()) {
      result += s[pos + 1];
      pos += 2;
      continue;
    }
    if (s[pos] == '(') depth++;
    else if (s[pos] == ')') { depth--; if (depth == 0) break; }
    result += s[pos];
    pos++;
  }
  return result;
}

static void extract_text_from_stream(const std::string& stream, PDFStats& stats,
                                      uint64_t& hash) {
  bool in_text = false;
  size_t pos = 0;
  while (pos < stream.size()) {
    if (pos + 1 < stream.size() && stream[pos] == 'B' && stream[pos + 1] == 'T') {
      if (pos == 0 || stream[pos - 1] == '\n' || stream[pos - 1] == ' ') {
        in_text = true;
        stats.text_object_count++;
        pos += 2;
        continue;
      }
    }
    if (in_text && pos + 1 < stream.size() &&
        stream[pos] == 'E' && stream[pos + 1] == 'T') {
      if (pos + 2 >= stream.size() || stream[pos + 2] == '\n' || stream[pos + 2] == ' ') {
        in_text = false;
        pos += 2;
        continue;
      }
    }
    if (in_text) {
      if (stream[pos] == '(') {
        std::string text = extract_parenthesized(stream, pos);
        stats.total_text_bytes += static_cast<int64_t>(text.size());
        for (unsigned char c : text) {
          hash ^= static_cast<uint64_t>(c);
          hash *= 0x100000001b3ULL;
        }
        size_t skip = text.size() + 2;
        pos += skip;
        continue;
      }
      if (stream[pos] == '[') {
        size_t bracket_end = stream.find(']', pos);
        if (bracket_end != std::string::npos) {
          size_t inner = pos + 1;
          while (inner < bracket_end) {
            if (stream[inner] == '(') {
              std::string text = extract_parenthesized(stream, inner);
              stats.total_text_bytes += static_cast<int64_t>(text.size());
              for (unsigned char c : text) {
                hash ^= static_cast<uint64_t>(c);
                hash *= 0x100000001b3ULL;
              }
              inner += text.size() + 2;
            } else {
              inner++;
            }
          }
          pos = bracket_end + 1;
          continue;
        }
      }
    }
    pos++;
  }
}

static void parse_pdf(const std::string& content, PDFStats& stats) {
  uint64_t hash = 0xcbf29ce484222325ULL;
  size_t search_pos = 0;
  while (true) {
    size_t found = content.find("/Type /Page", search_pos);
    if (found == std::string::npos) break;
    size_t after = found + 11;
    if (after < content.size() && content[after] != 's')
      stats.page_count++;
    search_pos = after;
  }
  search_pos = 0;
  while (true) {
    size_t stream_start = content.find("\nstream\n", search_pos);
    if (stream_start == std::string::npos) {
      stream_start = content.find("\nstream\r\n", search_pos);
      if (stream_start == std::string::npos) break;
      stream_start += 9;
    } else {
      stream_start += 8;
    }
    size_t stream_end = content.find("\nendstream", stream_start);
    if (stream_end == std::string::npos) break;
    std::string stream = content.substr(stream_start, stream_end - stream_start);
    extract_text_from_stream(stream, stats, hash);
    search_pos = stream_end + 10;
  }
  stats.text_checksum = static_cast<int64_t>(hash);
}

static std::string read_file(const fs::path& p) {
  std::ifstream f(p, std::ios::binary);
  std::ostringstream os;
  os << f.rdbuf();
  return os.str();
}

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_dir = fs::current_path() / "data" / "pdf" / data_size;
  if (argc >= 2) data_dir = argv[1];

  if (!fs::exists(data_dir)) {
    std::cerr << "PDF data not found: " << data_dir << "\n";
    return 1;
  }

  std::vector<std::string> pdf_contents;
  int64_t total_input_bytes = 0;
  if (fs::is_regular_file(data_dir)) {
    pdf_contents.push_back(read_file(data_dir));
    total_input_bytes = static_cast<int64_t>(pdf_contents.back().size());
  } else {
    std::vector<fs::path> paths;
    for (const auto& entry : fs::directory_iterator(data_dir)) {
      if (entry.is_regular_file() && entry.path().extension() == ".pdf")
        paths.push_back(entry.path());
    }
    std::sort(paths.begin(), paths.end());
    for (const auto& p : paths) {
      pdf_contents.push_back(read_file(p));
      total_input_bytes += static_cast<int64_t>(pdf_contents.back().size());
    }
  }

  PDFStats stats{};
  auto start = agentmark::now();
  for (const auto& content : pdf_contents) {
    PDFStats doc_stats{};
    parse_pdf(content, doc_stats);
    stats.page_count += doc_stats.page_count;
    stats.total_text_bytes += doc_stats.total_text_bytes;
    stats.text_object_count += doc_stats.text_object_count;
    stats.text_checksum ^= doc_stats.text_checksum;
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.pdf_text_extract";
  result.version = "2.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_size_bytes"] = total_input_bytes;
  result.params["num_documents"] = static_cast<int64_t>(pdf_contents.size());
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = static_cast<int64_t>(pdf_contents.size());
  result.metrics["pages_per_sec"] = (stats.page_count * 1000.0) / wall_ms;
  result.metrics["throughput_mb_per_sec"] =
      (total_input_bytes / (1024.0 * 1024.0)) / (wall_ms / 1000.0);
  result.verification.integers["page_count"] = stats.page_count;
  result.verification.integers["total_text_bytes"] = stats.total_text_bytes;
  result.verification.integers["text_object_count"] = stats.text_object_count;
  result.verification.integers["text_checksum"] = stats.text_checksum;

  agentmark::emit_result(result);
  return 0;
}
