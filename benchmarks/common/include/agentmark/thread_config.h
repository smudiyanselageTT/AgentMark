#pragma once

#include "agentmark/timer.h"
#include <cstdlib>
#include <cstring>
#include <string>

#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#elif defined(__APPLE__)
#include <mach/mach.h>
#include <mach/thread_policy.h>
#include <pthread.h>
#elif defined(_WIN32)
#include <windows.h>
#endif

namespace agentmark {

enum class BindPolicy { None = 0, Sequential = 1, Numa = 2 };

struct ThreadConfig {
  int max_threads = 0;             // 0 = auto (use all available)
  BindPolicy bind = BindPolicy::None;
};

inline ThreadConfig get_thread_config() {
  ThreadConfig cfg;
  const char* t = std::getenv("AGENTMARK_THREADS");
  if (t) cfg.max_threads = std::atoi(t);

  const char* b = std::getenv("AGENTMARK_BIND_CPU");
  if (b) {
    if (std::strcmp(b, "sequential") == 0) cfg.bind = BindPolicy::Sequential;
    else if (std::strcmp(b, "numa") == 0) cfg.bind = BindPolicy::Numa;
  }
  return cfg;
}

inline int effective_threads(const ThreadConfig& cfg, int default_count) {
  if (cfg.max_threads > 0) return cfg.max_threads;
  return default_count;
}

// Pin the calling thread to a specific logical core.
// Returns true on success (or if binding is not requested / not supported).
inline bool apply_cpu_affinity(int thread_id, const ThreadConfig& cfg) {
  if (cfg.bind == BindPolicy::None) return true;

  int core = thread_id;  // sequential policy: thread N -> core N

#if defined(__linux__)
  cpu_set_t cpuset;
  CPU_ZERO(&cpuset);
  CPU_SET(core, &cpuset);
  return pthread_setaffinity_np(pthread_self(), sizeof(cpu_set_t), &cpuset) == 0;
#elif defined(__APPLE__)
  thread_affinity_policy_data_t policy;
  policy.affinity_tag = core + 1;  // 0 means no affinity; tags are 1-based
  kern_return_t kr = thread_policy_set(
      mach_thread_self(), THREAD_AFFINITY_POLICY,
      reinterpret_cast<thread_policy_t>(&policy),
      THREAD_AFFINITY_POLICY_COUNT);
  return kr == KERN_SUCCESS;
#elif defined(_WIN32)
  DWORD_PTR mask = static_cast<DWORD_PTR>(1) << core;
  return SetThreadAffinityMask(GetCurrentThread(), mask) != 0;
#else
  (void)core;
  return true;
#endif
}

// Convenience: read config and pin the main thread (thread 0).
inline ThreadConfig init_thread_config() {
  ThreadConfig cfg = get_thread_config();
  apply_cpu_affinity(0, cfg);
  return cfg;
}

// ---------------------------------------------------------------------------
// Data-size selection (SPEC-inspired test/ref workload sizes)
// ---------------------------------------------------------------------------

// Returns "test" or "ref" based on AGENTMARK_SIZE env var (default: "test").
inline std::string get_data_size() {
  const char* s = std::getenv("AGENTMARK_SIZE");
  return s ? std::string(s) : "test";
}

inline bool is_ref_size() { return get_data_size() == "ref"; }

}  // namespace agentmark
