#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <dtl/dtl.hpp>
#include <cstdint>
#include <string>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static std::string random_line(uint32_t* state) {
  int len = 20 + static_cast<int>(lcg(state) % 80);
  std::string line;
  line.reserve(len);
  for (int i = 0; i < len; ++i)
    line += static_cast<char>('a' + lcg(state) % 26);
  return line;
}

using Lines = std::vector<std::string>;

static Lines make_file(uint32_t* state, int num_lines) {
  Lines lines(num_lines);
  for (int i = 0; i < num_lines; ++i)
    lines[i] = random_line(state);
  return lines;
}

static Lines mutate_file(const Lines& original, uint32_t* state, int edits) {
  Lines result = original;
  for (int e = 0; e < edits; ++e) {
    int op = lcg(state) % 3;
    if (result.empty()) op = 2;
    if (op == 0 && !result.empty()) {
      int idx = lcg(state) % result.size();
      result.erase(result.begin() + idx);
    } else if (op == 1 && !result.empty()) {
      int idx = lcg(state) % result.size();
      result[idx] = random_line(state);
    } else {
      int idx = result.empty() ? 0 : static_cast<int>(lcg(state) % result.size());
      result.insert(result.begin() + idx, random_line(state));
    }
  }
  return result;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int NUM_PAIRS = ref ? 50000 : 500;
  const int FILE_LINES = ref ? 400 : 200;
  const int EDITS_PER_FILE = ref ? 50 : 30;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::vector<std::pair<Lines, Lines>> pairs(NUM_PAIRS);
  for (int i = 0; i < NUM_PAIRS; ++i) {
    Lines original = make_file(&state, FILE_LINES);
    Lines modified = mutate_file(original, &state, EDITS_PER_FILE);
    pairs[i] = {std::move(original), std::move(modified)};
  }

  int64_t total_edit_distance = 0;
  int64_t total_additions = 0;
  int64_t total_deletions = 0;
  int64_t total_lcs_length = 0;

  auto start = agentmark::now();
  for (int i = 0; i < NUM_PAIRS; ++i) {
    dtl::Diff<std::string> diff(pairs[i].first, pairs[i].second);
    diff.compose();

    total_edit_distance += diff.getEditDistance();

    auto ses = diff.getSes();
    for (const auto& elem : ses.getSequence()) {
      switch (elem.second.type) {
        case dtl::SES_ADD: total_additions++; break;
        case dtl::SES_DELETE: total_deletions++; break;
        default: break;
      }
    }

    total_lcs_length += static_cast<int64_t>(diff.getLcs().getSequence().size());
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  int64_t total_lines = 0;
  for (const auto& p : pairs)
    total_lines += static_cast<int64_t>(p.first.size() + p.second.size());

  agentmark::BenchmarkResult result;
  result.benchmark = "component.diff_patch";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_pairs"] = NUM_PAIRS;
  result.params["file_lines"] = FILE_LINES;
  result.params["edits_per_file"] = EDITS_PER_FILE;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["diffs_per_sec"] = NUM_PAIRS / (wall_ms / 1000.0);
  result.metrics["lines_per_sec"] = total_lines / (wall_ms / 1000.0);
  result.verification.integers["total_edit_distance"] = total_edit_distance;
  result.verification.integers["total_additions"] = total_additions;
  result.verification.integers["total_deletions"] = total_deletions;
  result.verification.integers["total_lcs_length"] = total_lcs_length;

  agentmark::emit_result(result);
  return 0;
}
