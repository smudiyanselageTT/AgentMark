#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <algorithm>
#include <cstdint>
#include <string>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

struct Message {
  std::string role;      // "system", "user", "assistant", "tool"
  std::string content;
  int64_t token_count;
  int64_t timestamp;
  bool is_tool_call;
  int priority;          // higher = more important to keep
};

static std::string random_text(uint32_t* state, int max_words) {
  int words = 5 + static_cast<int>(lcg(state) % max_words);
  std::string text;
  for (int w = 0; w < words; ++w) {
    if (w > 0) text += ' ';
    int wlen = 2 + static_cast<int>(lcg(state) % 10);
    for (int c = 0; c < wlen; ++c)
      text += static_cast<char>('a' + lcg(state) % 26);
  }
  return text;
}

static std::vector<Message> generate_conversation(uint32_t* state, int turns) {
  std::vector<Message> msgs;
  const char* roles[] = {"user", "assistant", "tool"};

  Message sys;
  sys.role = "system";
  sys.content = random_text(state, 200);
  sys.token_count = static_cast<int64_t>(sys.content.size()) / 4;
  sys.timestamp = 0;
  sys.is_tool_call = false;
  sys.priority = 100;
  msgs.push_back(sys);

  for (int t = 0; t < turns; ++t) {
    Message m;
    m.role = roles[lcg(state) % 3];
    m.content = random_text(state, 100);
    m.token_count = static_cast<int64_t>(m.content.size()) / 4;
    m.timestamp = t + 1;
    m.is_tool_call = (m.role == "tool") || (m.role == "assistant" && lcg(state) % 5 == 0);
    m.priority = (m.role == "system") ? 100 :
                 m.is_tool_call ? 60 + static_cast<int>(lcg(state) % 20) :
                 10 + static_cast<int>(lcg(state) % 40);
    msgs.push_back(m);
  }
  return msgs;
}

struct CompactionResult {
  int64_t messages_before;
  int64_t messages_after;
  int64_t tokens_before;
  int64_t tokens_after;
  int64_t preserved_tool_calls;
  int64_t compaction_checksum;
};

static CompactionResult compact(const std::vector<Message>& conversation,
                                 int64_t token_budget) {
  CompactionResult cr{};
  cr.messages_before = static_cast<int64_t>(conversation.size());
  for (const auto& m : conversation) cr.tokens_before += m.token_count;

  struct Scored { int idx; int priority; int64_t tokens; };
  std::vector<Scored> scored;
  scored.reserve(conversation.size());
  for (int i = 0; i < static_cast<int>(conversation.size()); ++i)
    scored.push_back({i, conversation[i].priority, conversation[i].token_count});

  std::stable_sort(scored.begin(), scored.end(),
                   [](const Scored& a, const Scored& b) {
                     return a.priority > b.priority;
                   });

  std::vector<bool> keep(conversation.size(), false);
  int64_t used_tokens = 0;
  for (const auto& s : scored) {
    if (used_tokens + s.tokens <= token_budget) {
      keep[s.idx] = true;
      used_tokens += s.tokens;
    }
  }

  uint64_t checksum = 0xcbf29ce484222325ULL;
  for (int i = 0; i < static_cast<int>(conversation.size()); ++i) {
    if (keep[i]) {
      cr.messages_after++;
      cr.tokens_after += conversation[i].token_count;
      if (conversation[i].is_tool_call) cr.preserved_tool_calls++;
      checksum ^= static_cast<uint64_t>(conversation[i].timestamp);
      checksum *= 0x100000001b3ULL;
    }
  }
  cr.compaction_checksum = static_cast<int64_t>(checksum);
  return cr;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int NUM_CONVERSATIONS = ref ? 10000 : 100;
  const int MAX_TURNS = ref ? 2000 : 500;
  const int64_t TOKEN_BUDGET = 4096;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::vector<std::vector<Message>> conversations(NUM_CONVERSATIONS);
  for (int i = 0; i < NUM_CONVERSATIONS; ++i) {
    int turns = ref ? (50 + static_cast<int>(lcg(&state) % (MAX_TURNS - 49))) : MAX_TURNS;
    conversations[i] = generate_conversation(&state, turns);
  }

  int64_t total_messages_before = 0, total_messages_after = 0;
  int64_t total_tokens_before = 0, total_tokens_after = 0;
  int64_t total_preserved_tool_calls = 0;
  int64_t final_checksum = 0;

  auto start = agentmark::now();
  for (int i = 0; i < NUM_CONVERSATIONS; ++i) {
    auto cr = compact(conversations[i], TOKEN_BUDGET);
    total_messages_before += cr.messages_before;
    total_messages_after += cr.messages_after;
    total_tokens_before += cr.tokens_before;
    total_tokens_after += cr.tokens_after;
    total_preserved_tool_calls += cr.preserved_tool_calls;
    final_checksum ^= cr.compaction_checksum;
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.context_compaction";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_conversations"] = NUM_CONVERSATIONS;
  result.params["max_turns"] = MAX_TURNS;
  result.params["token_budget"] = TOKEN_BUDGET;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["compactions_per_sec"] = NUM_CONVERSATIONS / (wall_ms / 1000.0);
  result.metrics["tokens_processed_per_sec"] =
      total_tokens_before / (wall_ms / 1000.0);
  result.verification.integers["total_messages_before"] = total_messages_before;
  result.verification.integers["total_messages_after"] = total_messages_after;
  result.verification.integers["total_tokens_before"] = total_tokens_before;
  result.verification.integers["total_tokens_after"] = total_tokens_after;
  result.verification.integers["preserved_tool_calls"] = total_preserved_tool_calls;
  result.verification.integers["compaction_checksum"] = final_checksum;

  agentmark::emit_result(result);
  return 0;
}
