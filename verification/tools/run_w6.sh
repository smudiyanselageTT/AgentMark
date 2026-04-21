#!/bin/bash
# W6 — gateway-throughput
#
# Starts the OpenClaw gateway under cpu-prof, then drives it with a ramp of
# synthetic ws clients (1, 4, 16, 64) each sending JSON frames at a fixed
# rate. Records gateway event-loop delay, throughput, and CPU time.
#
# Reps: 3 per concurrency level × 4 levels = 12 runs.

set -eo pipefail
. "$(dirname "$0")/_bootstrap.sh"
cd "$AGENTMARK_VERIF_ROOT"

REPS="${REPS:-3}"
PROFILE="${PROFILE:-bench-W6}"
PROFILE_DIR="$HOME/.openclaw-${PROFILE}"

MSGS="${W6_MSGS:-2000}"
INTERVAL="${W6_INTERVAL_MS:-0}"
OUT_ROOT="runs/W6"
mkdir -p "$OUT_ROOT"

# ------- one-time setup -------
if [ ! -d "$PROFILE_DIR" ]; then
  openclaw --profile "$PROFILE" onboard \
    --non-interactive --accept-risk --skip-health \
    --flow quickstart --mode local --auth-choice ollama 2>&1 | tail -2
fi

one_run() {
  local conc="$1"
  local rep="$2"
  local run_out="$OUT_ROOT/conc-$(printf %02d $conc)/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $rep)"
  mkdir -p "$run_out"
  local port=$((19000 + RANDOM % 900))
  local gw_prof_dir="$run_out/gateway-profile"
  mkdir -p "$gw_prof_dir"

  # start gateway with cpuprofile
  pkill -9 -f "openclaw --profile $PROFILE" 2>/dev/null || true
  sleep 0.3
  NODE_OPTIONS="--cpu-prof --cpu-prof-dir=$gw_prof_dir --cpu-prof-interval=100" \
    openclaw --profile "$PROFILE" gateway run \
      --bind loopback --port "$port" --auth none --compact --allow-unconfigured \
      > "$run_out/gateway.log" 2>&1 &
  local gw_pid=$!

  # wait for bind — match on "[gateway] ready" message specifically, not
  # on loose port-like regex which accidentally matches the ISO8601 timestamp.
  local bound=0
  for i in $(seq 1 80); do
    sleep 0.3
    if grep -qE '\[gateway\] ready' "$run_out/gateway.log" 2>/dev/null; then
      bound=1; break
    fi
  done
  if [ "$bound" = "0" ]; then
    echo "  [conc=$conc rep=$rep] gateway FAILED to bind"
    kill -9 "$gw_pid" 2>/dev/null || true
    return
  fi

  # run N2-style ws clients pointed at the gateway — we reuse _N2_el_client.mjs
  local t_start=$(python3 -c 'import time;print(time.time())')
  local pids=()
  for c in $(seq 0 $((conc - 1))); do
    N2_URL="ws://127.0.0.1:$port" \
      N2_MSGS="$MSGS" \
      N2_INTERVAL_MS="$INTERVAL" \
      N2_CLIENT_ID="c$c" \
      node scenarios/N/_N2_el_client.mjs \
        > "$run_out/client-$(printf %02d $c).json" 2>&1 &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait "$p" || true; done
  local t_end=$(python3 -c 'import time;print(time.time())')

  # SIGTERM gateway to flush cpuprofile, wait briefly
  kill -TERM "$gw_pid" 2>/dev/null || true
  for i in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.3
    ps -p "$gw_pid" >/dev/null 2>&1 || break
  done
  kill -9 "$gw_pid" 2>/dev/null || true

  # summarize
  python3 - <<PYEOF
import json, os
from pathlib import Path
rout = Path("$run_out")
clients = sorted(rout.glob("client-*.json"))
tot_msgs = 0
client_results = []
for cf in clients:
    try:
        d = json.loads(cf.read_text())
        client_results.append(d)
        tot_msgs += d.get("sent", 0)
    except Exception as e:
        pass
wall = $t_end - $t_start
summary = {
    "scenario": "W6",
    "concurrency": $conc,
    "rep": $rep,
    "port": $port,
    "msgs_per_client": $MSGS,
    "inter_ms": $INTERVAL,
    "n_clients_done": len(client_results),
    "total_msgs_sent": tot_msgs,
    "wall_s": wall,
    "throughput_msg_s": int(tot_msgs / wall) if wall > 0 else 0,
    "clients": client_results,
}
(rout / "run.json").write_text(json.dumps(summary, indent=2))
print(f"  [conc=$conc rep=$rep] msgs={tot_msgs}  tput={summary['throughput_msg_s']}msg/s  wall={wall:.2f}s  clients_done={len(client_results)}/{$conc}")
PYEOF
}

for conc in 1 4 16 64; do
  echo "=== W6 conc=$conc (reps=$REPS, msgs=$MSGS) ==="
  for rep in $(seq 0 $((REPS - 1))); do
    one_run "$conc" "$rep"
  done
done

pkill -9 -f "openclaw --profile $PROFILE" 2>/dev/null || true
echo "[done] W6"
