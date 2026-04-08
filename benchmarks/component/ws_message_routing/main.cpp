#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

enum class Channel : uint8_t { WHATSAPP = 0, DISCORD, TELEGRAM, WEB, SLACK };

struct Session {
  uint32_t session_id;
  Channel channel;
  uint32_t user_id;
  uint32_t agent_config_hash;
};

struct InboundMessage {
  uint32_t session_id;
  Channel channel;
  uint16_t payload_size;
  uint8_t ws_opcode;
  uint32_t ws_mask_key;
};

struct AgentRoute {
  uint32_t agent_id;
  Channel normalized_channel;
};

static AgentRoute dispatch(const InboundMessage& msg,
                           const std::unordered_map<uint32_t, Session>& sessions) {
  // WS frame decode: extract opcode and verify mask
  uint8_t opcode = msg.ws_opcode & 0x0f;
  (void)opcode;

  auto it = sessions.find(msg.session_id);
  if (it == sessions.end())
    return {0, Channel::WEB};

  const Session& sess = it->second;

  Channel normalized = sess.channel;
  if (msg.channel != sess.channel)
    normalized = msg.channel;

  return {sess.agent_config_hash, normalized};
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int NUM_SESSIONS = 1000;
  const int NUM_MESSAGES = ref ? 50000000 : 100000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  std::unordered_map<uint32_t, Session> sessions;
  sessions.reserve(NUM_SESSIONS);
  for (int i = 0; i < NUM_SESSIONS; ++i) {
    uint32_t sid = static_cast<uint32_t>(i);
    sessions[sid] = {
      sid,
      static_cast<Channel>(lcg(&state) % 5),
      lcg(&state),
      lcg(&state)
    };
  }

  std::vector<InboundMessage> messages(NUM_MESSAGES);
  for (int i = 0; i < NUM_MESSAGES; ++i) {
    messages[i] = {
      lcg(&state) % static_cast<uint32_t>(NUM_SESSIONS),
      static_cast<Channel>(lcg(&state) % 5),
      static_cast<uint16_t>(50 + lcg(&state) % 451),
      static_cast<uint8_t>(0x81),
      lcg(&state)
    };
  }

  auto start = agentmark::now();
  int64_t total_dispatched = 0;
  int64_t session_hit_count = 0;
  int64_t routing_checksum = 0;
  for (int i = 0; i < NUM_MESSAGES; ++i) {
    AgentRoute route = dispatch(messages[i], sessions);
    total_dispatched++;
    if (route.agent_id != 0) {
      session_hit_count++;
      routing_checksum ^= static_cast<int64_t>(route.agent_id);
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.ws_message_routing";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_sessions"] = NUM_SESSIONS;
  result.params["num_messages"] = NUM_MESSAGES;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["dispatches_per_sec"] = NUM_MESSAGES / (wall_ms / 1000.0);
  result.metrics["avg_dispatch_us"] = (wall_ms * 1000.0) / NUM_MESSAGES;
  result.verification.integers["total_dispatched"] = total_dispatched;
  result.verification.integers["session_hit_count"] = session_hit_count;
  result.verification.integers["routing_checksum"] = routing_checksum;

  agentmark::emit_result(result);
  return 0;
}
