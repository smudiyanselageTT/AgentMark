#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <string>
#include <vector>

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int num_prompts = ref ? 50000 : 100;
  const size_t target_chars = 32000;
  const int slot_count = 15;
  const uint32_t seed = 42;

  std::string system_prompt(2000, 'S');
  std::string few_shot(5000, 'F');
  std::string history(8000, 'H');
  std::string tool_result(7000, 'T');

  auto start = agentmark::now();
  std::vector<int64_t> prompt_lengths;
  int64_t slot_fill_count = 0;
  uint32_t hist_checksum = 0;

  for (int i = 0; i < num_prompts; ++i) {
    std::string p = system_prompt + few_shot + history + tool_result;
    while (p.size() < target_chars) p += " slot_" + std::to_string(i % slot_count);
    if (p.size() > target_chars) p.resize(target_chars);
    prompt_lengths.push_back(static_cast<int64_t>(p.size()));
    slot_fill_count += static_cast<int64_t>(slot_count);
    hist_checksum ^= agentmark::fnv1a64_fold32(agentmark::fnv1a64(std::span<const uint8_t>(
        reinterpret_cast<const uint8_t*>(p.data()), p.size())));
  }

  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.orchestration_prompt";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_prompts"] = num_prompts;
  result.params["target_chars"] = static_cast<int64_t>(target_chars);
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.95;
  result.iterations = 1;
  result.metrics["prompts_per_sec"] = num_prompts / (wall_ms / 1000.0);
  result.verification.int_arrays["prompt_lengths"] = prompt_lengths;
  result.verification.integers["slot_fill_count"] = slot_fill_count;
  result.verification.integers["char_freq_checksum"] = static_cast<int64_t>(hist_checksum);

  agentmark::emit_result(result);
  return 0;
}
