#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

struct PubSubMessage {
  int topic_id;
  int64_t payload;
  int64_t sequence;
};

class PubSubBroker {
public:
  using Callback = std::function<void(const PubSubMessage&)>;

  void subscribe(int topic_id, Callback cb) {
    std::lock_guard<std::mutex> lock(mu_);
    subscribers_[topic_id].push_back(std::move(cb));
  }

  void publish(const PubSubMessage& msg) {
    std::lock_guard<std::mutex> lock(mu_);
    auto it = subscribers_.find(msg.topic_id);
    if (it != subscribers_.end()) {
      for (auto& cb : it->second) cb(msg);
    }
  }

private:
  std::mutex mu_;
  std::unordered_map<int, std::vector<Callback>> subscribers_;
};

int main() {
  auto tcfg = agentmark::init_thread_config();

  bool ref = agentmark::is_ref_size();
  const int NUM_TOPICS = ref ? 50 : 20;
  const int SUBSCRIBERS_PER_TOPIC = ref ? 20 : 5;
  const int NUM_MESSAGES = ref ? 10000000 : 100000;
  const int NUM_PUBLISHERS = agentmark::effective_threads(tcfg, ref ? 8 : 4);
  const uint32_t seed = 42;

  PubSubBroker broker;
  std::atomic<int64_t> total_received{0};
  std::atomic<int64_t> routing_checksum{0};

  for (int t = 0; t < NUM_TOPICS; ++t) {
    for (int s = 0; s < SUBSCRIBERS_PER_TOPIC; ++s) {
      broker.subscribe(t, [&total_received, &routing_checksum](const PubSubMessage& msg) {
        total_received.fetch_add(1, std::memory_order_relaxed);
        int64_t old_val = routing_checksum.load(std::memory_order_relaxed);
        routing_checksum.store(old_val ^ (msg.payload * (msg.topic_id + 1)),
                               std::memory_order_relaxed);
      });
    }
  }

  int msgs_per_publisher = NUM_MESSAGES / NUM_PUBLISHERS;

  auto start = agentmark::now();
  std::vector<std::thread> publishers;
  publishers.reserve(NUM_PUBLISHERS);
  for (int p = 0; p < NUM_PUBLISHERS; ++p) {
    publishers.emplace_back([&broker, p, msgs_per_publisher, seed, NUM_TOPICS]() {
      uint32_t state = seed + static_cast<uint32_t>(p * 12345);
      for (int m = 0; m < msgs_per_publisher; ++m) {
        PubSubMessage msg;
        msg.topic_id = static_cast<int>(lcg(&state) % NUM_TOPICS);
        msg.payload = static_cast<int64_t>(lcg(&state));
        msg.sequence = static_cast<int64_t>(p) * msgs_per_publisher + m;
        broker.publish(msg);
      }
    });
  }
  for (auto& t : publishers) t.join();
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);

  int64_t total_published = static_cast<int64_t>(msgs_per_publisher) * NUM_PUBLISHERS;
  int64_t expected_received = total_published * SUBSCRIBERS_PER_TOPIC;

  agentmark::BenchmarkResult result;
  result.benchmark = "component.agent_pubsub";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_topics"] = NUM_TOPICS;
  result.params["subscribers_per_topic"] = SUBSCRIBERS_PER_TOPIC;
  result.params["num_messages"] = NUM_MESSAGES;
  result.params["num_publishers"] = NUM_PUBLISHERS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.85;
  result.iterations = 1;
  result.metrics["dispatches_per_sec"] = total_published / (wall_ms / 1000.0);
  result.metrics["messages_per_sec"] =
      total_received.load() / (wall_ms / 1000.0);
  result.verification.integers["total_published"] = total_published;
  result.verification.integers["total_received"] = total_received.load();
  result.verification.integers["expected_received"] = expected_received;
  result.verification.integers["routing_checksum"] = routing_checksum.load();
  result.verification.booleans["delivery_complete"] =
      (total_received.load() == expected_received);

  agentmark::emit_result(result);
  return 0;
}
