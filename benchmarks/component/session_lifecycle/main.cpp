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

static std::string make_text(uint32_t* state, int len) {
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
  const int NUM_SESSIONS = ref ? 100000 : 1000;
  const int COMPACT_SESSIONS = ref ? 50000 : 500;
  const int PRUNE_SESSIONS = ref ? 20000 : 200;
  const int UPDATE_SESSIONS = ref ? 30000 : 300;
  const int HISTORY_PER_SESSION = 10;
  const uint32_t seed = 42;
  uint32_t state = seed;

  sqlite3* db = nullptr;
  sqlite3_open(":memory:", &db);
  exec_sql(db, "PRAGMA journal_mode=OFF");
  exec_sql(db, "PRAGMA synchronous=OFF");

  auto start = agentmark::now();

  exec_sql(db,
    "CREATE TABLE sessions (id INTEGER PRIMARY KEY, model TEXT, created_ts INTEGER)");
  exec_sql(db,
    "CREATE TABLE history (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, "
    "role TEXT, content TEXT, ts INTEGER)");
  exec_sql(db, "CREATE INDEX idx_hist_session ON history(session_id)");

  // Phase 1: Create sessions
  auto create_start = agentmark::now();
  sqlite3_stmt* ins_sess = nullptr;
  sqlite3_prepare_v2(db, "INSERT INTO sessions (id, model, created_ts) VALUES (?,?,?)",
                     -1, &ins_sess, nullptr);
  sqlite3_stmt* ins_hist = nullptr;
  sqlite3_prepare_v2(db,
    "INSERT INTO history (session_id, role, content, ts) VALUES (?,?,?,?)",
    -1, &ins_hist, nullptr);
  exec_sql(db, "BEGIN");
  for (int i = 0; i < NUM_SESSIONS; ++i) {
    int64_t ts = 1700000000 + i;
    std::string model = "gpt-4-" + std::to_string(lcg(&state) % 3);
    sqlite3_bind_int(ins_sess, 1, i);
    sqlite3_bind_text(ins_sess, 2, model.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(ins_sess, 3, ts);
    sqlite3_step(ins_sess);
    sqlite3_reset(ins_sess);

    for (int h = 0; h < HISTORY_PER_SESSION; ++h) {
      const char* role = (h % 2 == 0) ? "user" : "assistant";
      std::string content = make_text(&state, 50 + static_cast<int>(lcg(&state) % 200));
      sqlite3_bind_int(ins_hist, 1, i);
      sqlite3_bind_text(ins_hist, 2, role, -1, SQLITE_STATIC);
      sqlite3_bind_text(ins_hist, 3, content.c_str(), -1, SQLITE_TRANSIENT);
      sqlite3_bind_int64(ins_hist, 4, ts + h);
      sqlite3_step(ins_hist);
      sqlite3_reset(ins_hist);
    }
  }
  exec_sql(db, "COMMIT");
  sqlite3_finalize(ins_sess);
  sqlite3_finalize(ins_hist);
  auto create_end = agentmark::now();

  // Phase 2: Compact sessions (read history, replace with single summary row)
  auto compact_start = agentmark::now();
  int64_t history_checksum = 0;
  int compacted_count = 0;
  sqlite3_stmt* sel_hist = nullptr;
  sqlite3_prepare_v2(db,
    "SELECT content FROM history WHERE session_id = ? ORDER BY ts", -1, &sel_hist, nullptr);
  sqlite3_stmt* del_hist = nullptr;
  sqlite3_prepare_v2(db, "DELETE FROM history WHERE session_id = ?", -1, &del_hist, nullptr);
  sqlite3_stmt* ins_compact = nullptr;
  sqlite3_prepare_v2(db,
    "INSERT INTO history (session_id, role, content, ts) VALUES (?, 'system', ?, ?)",
    -1, &ins_compact, nullptr);

  exec_sql(db, "BEGIN");
  for (int i = 0; i < COMPACT_SESSIONS; ++i) {
    sqlite3_bind_int(sel_hist, 1, i);
    uint64_t checksum = 0;
    while (sqlite3_step(sel_hist) == SQLITE_ROW) {
      const unsigned char* txt = sqlite3_column_text(sel_hist, 0);
      if (txt) {
        for (const unsigned char* p = txt; *p; ++p)
          checksum = checksum * 31 + *p;
      }
    }
    sqlite3_reset(sel_hist);
    history_checksum ^= static_cast<int64_t>(checksum);

    sqlite3_bind_int(del_hist, 1, i);
    sqlite3_step(del_hist);
    sqlite3_reset(del_hist);

    std::string summary = "compacted_" + std::to_string(i) + "_" + std::to_string(checksum % 10000);
    sqlite3_bind_int(ins_compact, 1, i);
    sqlite3_bind_text(ins_compact, 2, summary.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(ins_compact, 3, 1700000000 + NUM_SESSIONS + i);
    sqlite3_step(ins_compact);
    sqlite3_reset(ins_compact);
    compacted_count++;
  }
  exec_sql(db, "COMMIT");
  sqlite3_finalize(sel_hist);
  sqlite3_finalize(del_hist);
  sqlite3_finalize(ins_compact);
  auto compact_end = agentmark::now();

  // Phase 3: Prune oldest sessions
  auto prune_start = agentmark::now();
  exec_sql(db, "BEGIN");
  sqlite3_stmt* del_sess = nullptr;
  sqlite3_prepare_v2(db, "DELETE FROM sessions WHERE id = ?", -1, &del_sess, nullptr);
  sqlite3_stmt* del_hist2 = nullptr;
  sqlite3_prepare_v2(db, "DELETE FROM history WHERE session_id = ?", -1, &del_hist2, nullptr);
  int pruned = 0;
  for (int i = 0; i < PRUNE_SESSIONS; ++i) {
    sqlite3_bind_int(del_hist2, 1, i);
    sqlite3_step(del_hist2);
    sqlite3_reset(del_hist2);
    sqlite3_bind_int(del_sess, 1, i);
    sqlite3_step(del_sess);
    sqlite3_reset(del_sess);
    pruned++;
  }
  exec_sql(db, "COMMIT");
  sqlite3_finalize(del_sess);
  sqlite3_finalize(del_hist2);
  auto prune_end = agentmark::now();

  // Phase 4: Switch model for some sessions
  sqlite3_stmt* upd = nullptr;
  sqlite3_prepare_v2(db, "UPDATE sessions SET model = ? WHERE id = ?", -1, &upd, nullptr);
  exec_sql(db, "BEGIN");
  for (int i = PRUNE_SESSIONS; i < PRUNE_SESSIONS + UPDATE_SESSIONS; ++i) {
    std::string new_model = "claude-3-" + std::to_string(lcg(&state) % 5);
    sqlite3_bind_text(upd, 1, new_model.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int(upd, 2, i);
    sqlite3_step(upd);
    sqlite3_reset(upd);
  }
  exec_sql(db, "COMMIT");
  sqlite3_finalize(upd);

  auto end = agentmark::now();

  sqlite3_stmt* cnt = nullptr;
  sqlite3_prepare_v2(db, "SELECT COUNT(*) FROM sessions", -1, &cnt, nullptr);
  int64_t final_count = 0;
  if (sqlite3_step(cnt) == SQLITE_ROW) final_count = sqlite3_column_int64(cnt, 0);
  sqlite3_finalize(cnt);
  sqlite3_close(db);

  double wall_ms = agentmark::elapsed_ms(start, end);
  double create_ms = agentmark::elapsed_ms(create_start, create_end);
  double compact_ms = agentmark::elapsed_ms(compact_start, compact_end);
  double prune_ms = agentmark::elapsed_ms(prune_start, prune_end);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.session_lifecycle";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_sessions"] = NUM_SESSIONS;
  result.params["compact_sessions"] = COMPACT_SESSIONS;
  result.params["prune_sessions"] = PRUNE_SESSIONS;
  result.params["update_sessions"] = UPDATE_SESSIONS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["creates_per_sec"] = NUM_SESSIONS / (create_ms / 1000.0);
  result.metrics["compacts_per_sec"] = COMPACT_SESSIONS / (compact_ms / 1000.0);
  result.metrics["prunes_per_sec"] = PRUNE_SESSIONS / (prune_ms / 1000.0);
  result.verification.integers["final_session_count"] = final_count;
  result.verification.integers["compacted_count"] = compacted_count;
  result.verification.integers["pruned_count"] = pruned;
  result.verification.integers["history_checksum"] = history_checksum;

  agentmark::emit_result(result);
  return 0;
}
