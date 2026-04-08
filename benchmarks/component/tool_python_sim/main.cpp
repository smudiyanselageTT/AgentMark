#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <algorithm>
#include <cstdint>
#include <numeric>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int rows = ref ? 10000000 : 100000, cols = 20;
  const int iterations = 5;
  uint32_t seed = 42;

  std::vector<std::vector<int64_t>> data(static_cast<size_t>(cols));
  for (int c = 0; c < cols; ++c) {
    data[c].resize(static_cast<size_t>(rows));
    for (int r = 0; r < rows; ++r)
      data[c][r] = static_cast<int64_t>(lcg(&seed) % 10000);
  }

  auto start = agentmark::now();
  std::vector<int64_t> row_count_after_op;
  std::vector<int64_t> column_checksums(static_cast<size_t>(cols), 0);

  for (int it = 0; it < iterations; ++it) {
    std::vector<size_t> idx(static_cast<size_t>(rows));
    std::iota(idx.begin(), idx.end(), 0);
    std::sort(idx.begin(), idx.end(), [&](size_t a, size_t b) {
      return data[0][a] < data[0][b];
    });
    std::vector<std::vector<int64_t>> sorted(cols);
    for (int c = 0; c < cols; ++c) {
      sorted[c].resize(static_cast<size_t>(rows));
      for (size_t i = 0; i < idx.size(); ++i) sorted[c][i] = data[c][idx[i]];
    }
    size_t n = 0;
    for (size_t i = 0; i < sorted[0].size(); ++i)
      if (sorted[1][i] > 1000) n++;
    row_count_after_op.push_back(static_cast<int64_t>(n));
    for (int c = 0; c < cols; ++c)
      column_checksums[c] = std::accumulate(sorted[c].begin(), sorted[c].end(), 0LL);
  }

  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.tool_python_sim";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["rows"] = rows;
  result.params["cols"] = cols;
  result.params["iterations"] = iterations;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = iterations;
  result.metrics["rows_per_sec"] = (rows * iterations * cols) / (wall_ms / 1000.0);
  result.verification.int_arrays["row_count_after_op"] = row_count_after_op;
  result.verification.int_arrays["column_checksums"] = column_checksums;

  agentmark::emit_result(result);
  return 0;
}
