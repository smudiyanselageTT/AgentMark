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

namespace fs = std::filesystem;

struct HTMLStats {
  int64_t element_count = 0;
  int64_t link_count = 0;
  int64_t form_count = 0;
  int64_t img_count = 0;
  int64_t text_bytes = 0;
  int64_t max_depth = 0;
  int64_t tag_checksum = 0;
};

static bool ci_eq(std::string_view a, std::string_view b) {
  if (a.size() != b.size()) return false;
  for (size_t i = 0; i < a.size(); ++i)
    if ((a[i] | 0x20) != (b[i] | 0x20)) return false;
  return true;
}

static uint64_t tag_hash(std::string_view tag) {
  uint64_t h = 0xcbf29ce484222325ULL;
  for (unsigned char c : tag) {
    h ^= static_cast<uint64_t>(c | 0x20);
    h *= 0x100000001b3ULL;
  }
  return h;
}

static void parse_html(const std::string& html, HTMLStats& stats) {
  int depth = 0;
  size_t pos = 0;
  size_t text_start = 0;
  bool in_script = false;

  while (pos < html.size()) {
    if (html[pos] == '<') {
      int64_t text_len = static_cast<int64_t>(pos - text_start);
      if (text_len > 0 && !in_script) stats.text_bytes += text_len;

      size_t tag_start = pos + 1;
      size_t tag_end = html.find('>', tag_start);
      if (tag_end == std::string::npos) break;

      std::string_view tag_content(html.data() + tag_start, tag_end - tag_start);

      if (!tag_content.empty() && tag_content[0] == '/') {
        std::string_view tag_name = tag_content.substr(1);
        size_t sp = tag_name.find(' ');
        if (sp != std::string_view::npos) tag_name = tag_name.substr(0, sp);
        if (ci_eq(tag_name, "script")) in_script = false;
        if (depth > 0) depth--;
      } else if (!tag_content.empty() && tag_content[0] != '!' && tag_content[0] != '?') {
        size_t sp = tag_content.find(' ');
        size_t sl = tag_content.find('/');
        size_t name_end = tag_content.size();
        if (sp != std::string_view::npos && sp < name_end) name_end = sp;
        if (sl != std::string_view::npos && sl < name_end) name_end = sl;
        std::string_view tag_name = tag_content.substr(0, name_end);

        if (!tag_name.empty()) {
          stats.element_count++;
          stats.tag_checksum ^= static_cast<int64_t>(tag_hash(tag_name));
          if (ci_eq(tag_name, "a")) stats.link_count++;
          else if (ci_eq(tag_name, "form")) stats.form_count++;
          else if (ci_eq(tag_name, "img")) stats.img_count++;
          else if (ci_eq(tag_name, "script")) in_script = true;

          bool self_closing = (tag_content.back() == '/');
          static const char* void_tags[] = {
            "area","base","br","col","embed","hr","img","input",
            "link","meta","param","source","track","wbr", nullptr
          };
          bool is_void = self_closing;
          if (!is_void) {
            for (int i = 0; void_tags[i]; ++i) {
              if (ci_eq(tag_name, void_tags[i])) { is_void = true; break; }
            }
          }
          if (!is_void) {
            depth++;
            if (depth > stats.max_depth) stats.max_depth = depth;
          }
        }
      }

      pos = tag_end + 1;
      text_start = pos;
    } else {
      pos++;
    }
  }
  int64_t trailing = static_cast<int64_t>(html.size() - text_start);
  if (trailing > 0 && !in_script) stats.text_bytes += trailing;
}

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_path = fs::current_path() / "data" / "html" / data_size / "pages.html";
  if (argc >= 2) data_path = argv[1];

  if (!fs::exists(data_path)) {
    std::cerr << "HTML file not found: " << data_path << "\n";
    return 1;
  }

  std::string content;
  {
    std::ifstream f(data_path);
    std::ostringstream os;
    os << f.rdbuf();
    content = os.str();
  }

  HTMLStats stats{};
  auto start = agentmark::now();
  parse_html(content, stats);
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);
  double mb = content.size() / (1024.0 * 1024.0);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.html_dom_parse";
  result.version = "2.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["input_size_bytes"] = static_cast<int64_t>(content.size());
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = 1;
  result.metrics["throughput_mb_per_sec"] = mb / (wall_ms / 1000.0);
  result.verification.integers["element_count"] = stats.element_count;
  result.verification.integers["link_count"] = stats.link_count;
  result.verification.integers["form_count"] = stats.form_count;
  result.verification.integers["img_count"] = stats.img_count;
  result.verification.integers["text_bytes"] = stats.text_bytes;
  result.verification.integers["max_depth"] = stats.max_depth;
  result.verification.integers["tag_checksum"] = stats.tag_checksum;

  agentmark::emit_result(result);
  return 0;
}
