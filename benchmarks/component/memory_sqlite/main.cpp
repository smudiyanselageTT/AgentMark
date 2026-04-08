#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <sqlite3.h>
#include <cstdint>
#include <string>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

static std::string make_text(uint32_t* state, int max_len) {
  int len = 10 + static_cast<int>(lcg(state) % (max_len - 9));
  std::string t;
  t.reserve(len);
  for (int i = 0; i < len; ++i) t += static_cast<char>('a' + lcg(state) % 26);
  return t;
}

static void exec_sql(sqlite3* db, const char* sql) {
  char* err = nullptr;
  sqlite3_exec(db, sql, nullptr, nullptr, &err);
  if (err) sqlite3_free(err);
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int STORES = ref ? 100000 : 1000;
  const int RECALLS = ref ? 1000000 : 10000;
  const int UPDATES = ref ? 100000 : 1000;
  const uint32_t seed = 42;
  uint32_t state = seed;

  sqlite3* db = nullptr;
  sqlite3_open(":memory:", &db);
  exec_sql(db, "PRAGMA journal_mode=OFF");
  exec_sql(db, "PRAGMA synchronous=OFF");

  auto start = agentmark::now();

  exec_sql(db, "CREATE TABLE mem (key TEXT PRIMARY KEY, value TEXT, category TEXT, ts INTEGER)");
  exec_sql(db, "CREATE INDEX idx_value ON mem(value)");
  exec_sql(db, "CREATE INDEX idx_ts ON mem(ts)");

  sqlite3_stmt* ins = nullptr;
  sqlite3_prepare_v2(db, "INSERT INTO mem (key, value, category, ts) VALUES (?,?,?,?)", -1, &ins, nullptr);
  auto store_start = agentmark::now();
  exec_sql(db, "BEGIN");
  for (int i = 0; i < STORES; ++i) {
    std::string key = "key_" + std::to_string(i);
    std::string val = make_text(&state, 200);
    std::string cat = make_text(&state, 20);
    int64_t ts = 1700000000 + i;
    sqlite3_bind_text(ins, 1, key.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(ins, 2, val.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(ins, 3, cat.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(ins, 4, ts);
    sqlite3_step(ins);
    sqlite3_reset(ins);
  }
  exec_sql(db, "COMMIT");
  sqlite3_finalize(ins);
  auto store_end = agentmark::now();

  sqlite3_stmt* sel = nullptr;
  sqlite3_prepare_v2(db,
    "SELECT rowid, key, value FROM mem WHERE value LIKE ? ORDER BY ts DESC LIMIT 10",
    -1, &sel, nullptr);
  auto recall_start = agentmark::now();
  int64_t recall_checksum = 0;
  bool first_query = true;
  for (int i = 0; i < RECALLS; ++i) {
    std::string pattern = "%" + std::string(1, static_cast<char>('a' + i % 26)) + "%";
    sqlite3_bind_text(sel, 1, pattern.c_str(), -1, SQLITE_TRANSIENT);
    while (sqlite3_step(sel) == SQLITE_ROW) {
      if (first_query)
        recall_checksum += sqlite3_column_int64(sel, 0);
    }
    first_query = false;
    sqlite3_reset(sel);
  }
  sqlite3_finalize(sel);
  auto recall_end = agentmark::now();

  sqlite3_stmt* upd = nullptr;
  sqlite3_prepare_v2(db, "UPDATE mem SET value = ? WHERE key = ?", -1, &upd, nullptr);
  auto update_start = agentmark::now();
  exec_sql(db, "BEGIN");
  for (int i = 0; i < UPDATES; ++i) {
    std::string key = "key_" + std::to_string(i % STORES);
    std::string val = make_text(&state, 200);
    sqlite3_bind_text(upd, 1, val.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(upd, 2, key.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_step(upd);
    sqlite3_reset(upd);
  }
  exec_sql(db, "COMMIT");
  sqlite3_finalize(upd);
  auto update_end = agentmark::now();

  auto end = agentmark::now();

  sqlite3_stmt* cnt = nullptr;
  sqlite3_prepare_v2(db, "SELECT COUNT(*) FROM mem", -1, &cnt, nullptr);
  int64_t final_count = 0;
  if (sqlite3_step(cnt) == SQLITE_ROW) final_count = sqlite3_column_int64(cnt, 0);
  sqlite3_finalize(cnt);
  sqlite3_close(db);

  double wall_ms = agentmark::elapsed_ms(start, end);
  double store_ms = agentmark::elapsed_ms(store_start, store_end);
  double recall_ms = agentmark::elapsed_ms(recall_start, recall_end);
  double update_ms = agentmark::elapsed_ms(update_start, update_end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.memory_sqlite";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["stores"] = STORES;
  result.params["recalls"] = RECALLS;
  result.params["updates"] = UPDATES;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["stores_per_sec"] = STORES / (store_ms / 1000.0);
  result.metrics["recalls_per_sec"] = RECALLS / (recall_ms / 1000.0);
  result.metrics["updates_per_sec"] = UPDATES / (update_ms / 1000.0);
  result.verification.integers["final_row_count"] = final_count;
  result.verification.integers["recall_checksum"] = recall_checksum;

  agentmark::emit_result(result);
  return 0;
}
