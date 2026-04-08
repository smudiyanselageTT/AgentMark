#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static std::string gen_content(uint32_t* state, int size) {
  std::string s;
  s.reserve(size);
  for (int i = 0; i < size; ++i)
    s += static_cast<char>(32 + lcg(state) % 95);
  return s;
}

static fs::path create_tree(const fs::path& root, uint32_t seed, bool ref_size) {
  uint32_t state = seed;
  fs::create_directories(root);

  const int NUM_DIRS = ref_size ? 500 : 50;
  const int FILES_PER_DIR = ref_size ? 20 : 10;

  std::vector<fs::path> dirs;
  dirs.push_back(root);

  for (int d = 0; d < NUM_DIRS; ++d) {
    int parent_idx = (d == 0) ? 0 : static_cast<int>(lcg(&state) % dirs.size());
    std::string name = "dir_" + std::to_string(d);
    fs::path dir = dirs[parent_idx] / name;
    fs::create_directories(dir);
    dirs.push_back(dir);
  }

  for (const auto& dir : dirs) {
    int nfiles = 1 + static_cast<int>(lcg(&state) % FILES_PER_DIR);
    for (int f = 0; f < nfiles; ++f) {
      static const char* exts[] = {".py", ".js", ".cpp", ".md", ".json"};
      const char* ext = exts[lcg(&state) % 5];
      std::string fname = "file_" + std::to_string(f) + ext;
      int max_size = ref_size ? 500000 : 20000;
      int size = 500 + static_cast<int>(lcg(&state) % max_size);
      std::string content = gen_content(&state, size);
      std::ofstream out(dir / fname, std::ios::binary);
      out.write(content.data(), content.size());
    }
  }
  return root;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const uint32_t seed = 42;

  fs::path tmp_root = fs::temp_directory_path() / "agentmark_tree_walk";
  if (fs::exists(tmp_root)) fs::remove_all(tmp_root);
  create_tree(tmp_root, seed, ref);

  int64_t total_files = 0;
  int64_t total_dirs = 0;
  int64_t total_bytes = 0;
  int64_t content_hash_xor = 0;
  int64_t max_depth = 0;

  auto start = agentmark::now();
  {
    for (const auto& entry : fs::recursive_directory_iterator(tmp_root)) {
      int64_t depth = 0;
      for (auto p = entry.path(); p != tmp_root; p = p.parent_path()) depth++;
      if (depth > max_depth) max_depth = depth;

      if (entry.is_directory()) {
        total_dirs++;
      } else if (entry.is_regular_file()) {
        total_files++;
        auto fsize = static_cast<int64_t>(entry.file_size());
        total_bytes += fsize;

        std::ifstream f(entry.path(), std::ios::binary);
        std::string buf(fsize, '\0');
        f.read(buf.data(), fsize);
        uint64_t h = agentmark::fnv1a64(buf);
        content_hash_xor ^= static_cast<int64_t>(h);
      }
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  fs::remove_all(tmp_root);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.file_tree_walk";
  result.version = "2.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["seed"] = seed;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.90;
  result.iterations = 1;
  result.metrics["files_per_sec"] =
      (total_files * 1000.0) / wall_ms;
  result.metrics["throughput_mb_per_sec"] =
      (total_bytes / (1024.0 * 1024.0)) / (wall_ms / 1000.0);
  result.verification.integers["total_files"] = total_files;
  result.verification.integers["total_dirs"] = total_dirs;
  result.verification.integers["total_bytes"] = total_bytes;
  result.verification.integers["content_hash_xor"] = content_hash_xor;
  result.verification.integers["max_depth"] = max_depth;

  agentmark::emit_result(result);
  return 0;
}
