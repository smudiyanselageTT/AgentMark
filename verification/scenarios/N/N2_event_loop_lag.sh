#!/usr/bin/env bash
# N2 — event-loop-lag
#
# Drive a single-threaded Node.js WebSocket server at 1, 2, 4, 8, 16 concurrent
# clients and record the server's event-loop delay histogram via perf_hooks.
#
# For each concurrency C:
#   - start one server process on an ephemeral port (NODE_OPTIONS=--cpu-prof)
#   - spawn C client processes in parallel, each sending N2_MSGS messages at
#     N2_INTERVAL_MS interval
#   - wait for all clients to close
#   - SIGTERM the server so it dumps its event-loop-delay histogram

set -eo pipefail

. "$(cd "$(dirname "$0")/../../tools" && pwd)/_bootstrap.sh"
SERVER="$AGENTMARK_VERIF_ROOT/scenarios/N/_N2_el_server.mjs"
CLIENT="$AGENTMARK_VERIF_ROOT/scenarios/N/_N2_el_client.mjs"

REPS="${REPS:-3}"
MSGS="${N2_MSGS:-500}"
INTERVAL="${N2_INTERVAL_MS:-10}"
OUT_ROOT="$AGENTMARK_VERIF_ROOT/runs/N/N2-event-loop-lag"
mkdir -p "$OUT_ROOT"

one_run() {
  local conc="$1"
  local rep="$2"
  local port=$((18800 + (RANDOM % 900)))
  local run_out="$OUT_ROOT/conc-$(printf %02d $conc)/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $rep)"
  mkdir -p "$run_out"
  local server_json="$run_out/server.json"
  local server_log="$run_out/server.log"

  # server with its own cpuprofile
  NODE_OPTIONS="--cpu-prof --cpu-prof-dir=$run_out --cpu-prof-interval=100" \
  N2_PORT="$port" N2_OUT="$server_json" \
    node "$SERVER" > "$server_log" 2>&1 &
  local server_pid=$!

  # wait for bind
  for i in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.2
    grep -q "up" "$server_log" 2>/dev/null && break
  done

  local t_start=$(python3 -c 'import time;print(time.time())')

  # spawn C clients in parallel
  local pids=()
  for c in $(seq 0 $((conc - 1))); do
    N2_URL="ws://127.0.0.1:$port" \
      N2_MSGS="$MSGS" \
      N2_INTERVAL_MS="$INTERVAL" \
      N2_CLIENT_ID="c$c" \
      node "$CLIENT" > "$run_out/client-$(printf %02d $c).json" 2>&1 &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait "$p" || true; done

  local t_end=$(python3 -c 'import time;print(time.time())')

  # give server a beat to drain, then SIGTERM so it dumps histogram
  sleep 0.2
  kill -TERM "$server_pid" 2>/dev/null || true
  wait "$server_pid" || true

  # summarize
  python3 - <<PYEOF
import json, os
run = "$run_out"
try:
    d = json.load(open("$server_json"))
    el = d["event_loop_delay_ms"]
    summary = {
        "scenario": "N2",
        "concurrency": $conc,
        "rep": $rep,
        "port": $port,
        "wall_s_outer": $t_end - $t_start,
        "msgs_per_client": $MSGS,
        "inter_ms": $INTERVAL,
        "server": d,
    }
    json.dump(summary, open(os.path.join(run, "run.json"), "w"), indent=2)
    print(f"  [conc=$conc rep=$rep] el_mean={el['mean']:.2f}ms p99={el['p99']:.2f}ms p99.9={el['p99_9']:.2f}ms tput={d.get('throughput_msg_s')}msg/s wall={summary['wall_s_outer']:.2f}s")
except Exception as e:
    print(f"  [conc=$conc rep=$rep] FAILED: {e}")
PYEOF
}

for conc in 1 2 4 8 16; do
  echo "=== N2 conc=$conc (reps=$REPS, inter=${INTERVAL}ms) ==="
  for rep in $(seq 0 $((REPS - 1))); do
    one_run "$conc" "$rep"
  done
done

# Burst tier: same concurrency levels but inter-msg interval=0 (each client
# sends as fast as it can). Now the server's event loop has to keep up at
# N * ~100k msgs/s. This is where we expect lag to become visible.
echo ""
echo "=== N2 burst tier (INTERVAL=0, MSGS=2000) ==="
INTERVAL=0
MSGS="${N2_BURST_MSGS:-2000}"
OUT_ROOT="$AGENTMARK_VERIF_ROOT/runs/N/N2-event-loop-lag-burst"
mkdir -p "$OUT_ROOT"
for conc in 1 4 16; do
  echo "=== N2 burst conc=$conc (reps=$REPS, inter=0) ==="
  for rep in $(seq 0 $((REPS - 1))); do
    one_run "$conc" "$rep"
  done
done

echo "[N2] done → $OUT_ROOT"
