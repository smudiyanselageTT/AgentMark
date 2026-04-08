#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <re2/re2.h>
#include <cstdint>
#include <string>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static std::string random_word(uint32_t* state, int max_len) {
  int len = 3 + static_cast<int>(lcg(state) % (max_len - 2));
  std::string w;
  w.reserve(len);
  for (int i = 0; i < len; ++i)
    w += static_cast<char>('a' + lcg(state) % 26);
  return w;
}

static std::string inject_ssn(uint32_t* state) {
  return std::to_string(100 + lcg(state) % 900) + "-" +
         std::to_string(10 + lcg(state) % 90) + "-" +
         std::to_string(1000 + lcg(state) % 9000);
}

static std::string inject_email(uint32_t* state) {
  return random_word(state, 8) + "@" + random_word(state, 6) + ".com";
}

static std::string inject_cc(uint32_t* state) {
  std::string cc;
  for (int g = 0; g < 4; ++g) {
    if (g > 0) cc += '-';
    cc += std::to_string(1000 + lcg(state) % 9000);
  }
  return cc;
}

static std::string inject_phone(uint32_t* state) {
  return "(" + std::to_string(200 + lcg(state) % 800) + ") " +
         std::to_string(200 + lcg(state) % 800) + "-" +
         std::to_string(1000 + lcg(state) % 9000);
}

static std::string inject_api_key(uint32_t* state) {
  std::string key = "sk_";
  for (int i = 0; i < 32; ++i)
    key += static_cast<char>('A' + lcg(state) % 26);
  return key;
}

int main() {
  agentmark::init_thread_config();
  const int N = agentmark::is_ref_size() ? 1000000 : 10000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::vector<std::string> outputs(N);
  for (int i = 0; i < N; ++i) {
    std::string text;
    int words = 20 + static_cast<int>(lcg(&state) % 80);
    for (int w = 0; w < words; ++w) {
      if (w > 0) text += ' ';
      text += random_word(&state, 10);
    }
    int inject = lcg(&state) % 10;
    if (inject < 2) text += " " + inject_ssn(&state);
    if (inject < 3) text += " " + inject_email(&state);
    if (inject < 2) text += " " + inject_cc(&state);
    if (inject == 0) text += " " + inject_phone(&state);
    if (inject == 1) text += " " + inject_api_key(&state);
    outputs[i] = text;
  }

  RE2 pat_ssn(R"(\b\d{3}-\d{2}-\d{4}\b)");
  RE2 pat_email(R"(\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b)");
  RE2 pat_cc(R"(\b\d{4}-\d{4}-\d{4}-\d{4}\b)");
  RE2 pat_phone(R"(\(\d{3}\)\s*\d{3}-\d{4})");
  RE2 pat_api_key(R"(\b(?:sk|pk|api)[_-][A-Za-z0-9]{20,}\b)");

  int64_t ssn_count = 0, email_count = 0, cc_count = 0;
  int64_t phone_count = 0, api_key_count = 0, clean_count = 0;

  auto start = agentmark::now();
  for (int i = 0; i < N; ++i) {
    const std::string& text = outputs[i];
    bool found_any = false;

    re2::StringPiece input(text);
    re2::StringPiece tmp;

    tmp = input;
    while (RE2::FindAndConsume(&tmp, pat_ssn)) { ssn_count++; found_any = true; }
    tmp = input;
    while (RE2::FindAndConsume(&tmp, pat_email)) { email_count++; found_any = true; }
    tmp = input;
    while (RE2::FindAndConsume(&tmp, pat_cc)) { cc_count++; found_any = true; }
    tmp = input;
    while (RE2::FindAndConsume(&tmp, pat_phone)) { phone_count++; found_any = true; }
    tmp = input;
    while (RE2::FindAndConsume(&tmp, pat_api_key)) { api_key_count++; found_any = true; }

    if (!found_any) clean_count++;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  int64_t total_bytes = 0;
  for (const auto& o : outputs) total_bytes += static_cast<int64_t>(o.size());

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.guardrail_pii_scan";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_outputs"] = N;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["scans_per_sec"] = N / (wall_ms / 1000.0);
  result.metrics["throughput_mb_per_sec"] =
      (total_bytes / (1024.0 * 1024.0)) / (wall_ms / 1000.0);
  result.verification.integers["ssn_count"] = ssn_count;
  result.verification.integers["email_count"] = email_count;
  result.verification.integers["cc_count"] = cc_count;
  result.verification.integers["phone_count"] = phone_count;
  result.verification.integers["api_key_count"] = api_key_count;
  result.verification.integers["clean_count"] = clean_count;
  result.verification.integers["total_pii_found"] =
      ssn_count + email_count + cc_count + phone_count + api_key_count;

  agentmark::emit_result(result);
  return 0;
}
