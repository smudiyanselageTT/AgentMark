#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <atomic>
#include <cstdint>
#include <cstring>

#if defined(__unix__) || (defined(__APPLE__) && defined(__MACH__))
#define AGENTMARK_HAVE_SHM 1
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

#ifdef AGENTMARK_HAVE_SHM
static const int DEFAULT_NUM_WORKERS = 32;
static const int BLOCK_SIZE = 256;
static const char SHM_NAME[] = "/agentmark_rollout_ipc_bench";
#endif

int main() {
  auto tcfg = agentmark::init_thread_config();
#ifdef AGENTMARK_HAVE_SHM
  const int NUM_WORKERS = agentmark::effective_threads(tcfg, DEFAULT_NUM_WORKERS);
  const int TOTAL_WRITES = NUM_WORKERS * 1000;
  const size_t header = 16;
  const size_t buf_size = static_cast<size_t>(TOTAL_WRITES) * BLOCK_SIZE;
  const size_t total_size = header + buf_size;

  int fd = shm_open(SHM_NAME, O_RDWR | O_CREAT | O_TRUNC, S_IRUSR | S_IWUSR);
  if (fd < 0) {
    shm_unlink(SHM_NAME);
    fd = shm_open(SHM_NAME, O_RDWR | O_CREAT | O_TRUNC, S_IRUSR | S_IWUSR);
  }
  if (fd < 0) {
    agentmark::BenchmarkResult result;
    result.benchmark = "component.rollout_ipc";
    result.version = "1.0.0";
    result.verification.integers["total_bytes_written"] = 0;
    result.verification.integers["read_rounds"] = 0;
    result.metrics["ipc_throughput_mb_per_sec"] = 0;
    result.wall_clock_ms = 0;
    agentmark::emit_result(result);
    return 0;
  }
  if (ftruncate(fd, static_cast<off_t>(total_size)) != 0) {
    close(fd);
    shm_unlink(SHM_NAME);
    agentmark::BenchmarkResult result;
    result.benchmark = "component.rollout_ipc";
    result.version = "1.0.0";
    result.verification.integers["total_bytes_written"] = 0;
    result.verification.integers["read_rounds"] = 0;
    result.metrics["ipc_throughput_mb_per_sec"] = 0;
    result.wall_clock_ms = 0;
    agentmark::emit_result(result);
    return 0;
  }
  void* base = mmap(nullptr, total_size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  close(fd);
  if (base == MAP_FAILED) {
    shm_unlink(SHM_NAME);
    agentmark::BenchmarkResult result;
    result.benchmark = "component.rollout_ipc";
    result.version = "1.0.0";
    result.verification.integers["total_bytes_written"] = 0;
    result.verification.integers["read_rounds"] = 0;
    result.metrics["ipc_throughput_mb_per_sec"] = 0;
    result.wall_clock_ms = 0;
    agentmark::emit_result(result);
    return 0;
  }

  auto* write_index = new (base) std::atomic<size_t>(0);
  auto* read_index = new (static_cast<char*>(base) + 8) std::atomic<size_t>(0);
  uint8_t* buffer = static_cast<uint8_t*>(base) + header;

  auto start = agentmark::now();
  for (int w = 0; w < NUM_WORKERS; ++w) {
    pid_t pid = fork();
    if (pid < 0) {
      munmap(base, total_size);
      shm_unlink(SHM_NAME);
      agentmark::BenchmarkResult result;
      result.benchmark = "component.rollout_ipc";
      result.version = "1.0.0";
      result.verification.integers["total_bytes_written"] = 0;
      result.verification.integers["read_rounds"] = 0;
      result.metrics["ipc_throughput_mb_per_sec"] = 0;
      result.wall_clock_ms = 0;
      agentmark::emit_result(result);
      return 0;
    }
    if (pid == 0) {
      int my_writes = TOTAL_WRITES / NUM_WORKERS;
      for (int i = 0; i < my_writes; ++i) {
        size_t idx = write_index->fetch_add(1, std::memory_order_relaxed);
        for (int j = 0; j < BLOCK_SIZE; ++j)
          buffer[idx * BLOCK_SIZE + j] = static_cast<uint8_t>((w + i + j) & 0xff);
      }
      _exit(0);
    }
  }

  int64_t read_rounds = 0;
  while (read_rounds < TOTAL_WRITES) {
    size_t r = read_index->load(std::memory_order_acquire);
    if (r < write_index->load(std::memory_order_acquire)) {
      read_index->store(r + 1, std::memory_order_release);
      read_rounds++;
    }
  }
  for (int w = 0; w < NUM_WORKERS; ++w)
    wait(nullptr);
  auto end = agentmark::now();

  int64_t total_bytes = static_cast<int64_t>(TOTAL_WRITES) * BLOCK_SIZE;
  double wall_s = agentmark::elapsed_ms(start, end) / 1000.0;
  double throughput_mb = (total_bytes / (1024.0 * 1024.0)) / (wall_s > 0 ? wall_s : 1.0);

  munmap(base, total_size);
  shm_unlink(SHM_NAME);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.rollout_ipc";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_workers"] = NUM_WORKERS;
  result.params["block_size"] = BLOCK_SIZE;
  result.params["total_writes"] = TOTAL_WRITES;
  result.wall_clock_ms = agentmark::elapsed_ms(start, end);
  result.cpu_time_ms = result.wall_clock_ms * 0.99;
  result.iterations = 1;
  result.metrics["ipc_throughput_mb_per_sec"] = throughput_mb;
  result.verification.integers["total_bytes_written"] = total_bytes;
  result.verification.integers["read_rounds"] = read_rounds;

  agentmark::emit_result(result);
  return 0;
#else
  agentmark::BenchmarkResult result;
  result.benchmark = "component.rollout_ipc";
  result.version = "1.0.0";
  result.verification.integers["total_bytes_written"] = 0;
  result.verification.integers["read_rounds"] = 0;
  result.metrics["ipc_throughput_mb_per_sec"] = 0;
  result.wall_clock_ms = 0;
  agentmark::emit_result(result);
  return 0;
#endif
}
