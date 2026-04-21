#!/usr/bin/env bash
# Run the entire N-track. Each subscenario writes under verification/runs/N/.
# Total runtime: ~10-15 minutes with the default reps.

set -eo pipefail
# N-track bootstrap: _bootstrap.sh lives at <verif>/tools/_bootstrap.sh.
# This script lives at <verif>/scenarios/N/run_all.sh, hence the extra ../ .
. "$(cd "$(dirname "$0")/../../tools" && pwd)/_bootstrap.sh"
PROFILE_OC="$AGENTMARK_VERIF_ROOT/tools/profile_oc.py"

N_DIR="$AGENTMARK_VERIF_ROOT/scenarios/N"
OUT_ROOT="$AGENTMARK_VERIF_ROOT/runs/N"
mkdir -p "$OUT_ROOT"

REPS="${REPS:-5}"

run_single() {
  local name="$1"; shift
  local extra_env="$1"; shift
  echo "=== $name (reps=$REPS) ==="
  for rep in $(seq 0 $((REPS - 1))); do
    local out="$OUT_ROOT/$name/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $rep)"
    mkdir -p "$out"
    env $extra_env \
      "$AGENTMARK_PY" "$PROFILE_OC" \
        --scenario "$name" \
        --platform "$AGENTMARK_PLATFORM" \
        --mode live \
        --rep "$rep" \
        --out-dir "$out" \
        --cpu-prof-interval 100 \
        --timeout 120 \
        -- "$@" 2>&1 | tail -2
  done
}

echo ""
echo "============================================================"
echo "  N1 — spawn-storm"
echo "============================================================"
REPS="$REPS" bash "$N_DIR/N1_spawn_storm.sh"

echo ""
echo "============================================================"
echo "  N2 — event-loop-lag (handled by its own driver)"
echo "============================================================"
REPS="$REPS" bash "$N_DIR/N2_event_loop_lag.sh"

echo ""
echo "============================================================"
echo "  N3 — fs-module-load-storm"
echo "============================================================"
run_single "N3-fs-module-load" "N3_LIMIT=2000" \
  node "$N_DIR/_N3_fs_storm.mjs"

echo ""
echo "============================================================"
echo "  N4 — v8-gc-pressure"
echo "============================================================"
# p50 size (~10MB): SIZE_MB=10, OBJS=2000
run_single "N4-gc-pressure-p50" "N4_SIZE_MB=10 N4_OBJS=2000" \
  node --expose-gc "$N_DIR/_N4_gc_pressure.mjs"
# p99 size (~100MB): SIZE_MB=100, OBJS=20000
run_single "N4-gc-pressure-p99" "N4_SIZE_MB=100 N4_OBJS=20000" \
  node --expose-gc "$N_DIR/_N4_gc_pressure.mjs"

echo ""
echo "============================================================"
echo "  N5 — child-process-storm"
echo "============================================================"
run_single "N5-cp-storm-echo" "N5_COUNT=100 N5_CMD=echo N5_ARG=ok" \
  node "$N_DIR/_N5_cp_storm.mjs"
run_single "N5-cp-storm-sh" "N5_COUNT=50 N5_CMD=sh" \
  node "$N_DIR/_N5_cp_storm.mjs"

echo ""
echo "============================================================"
echo "  N6 — async-fanout"
echo "============================================================"
run_single "N6-async-fanout-5" "N6_COUNT=5 N6_BYTES=32768" \
  node "$N_DIR/_N6_async_fanout.mjs"
run_single "N6-async-fanout-50" "N6_COUNT=50 N6_BYTES=32768" \
  node "$N_DIR/_N6_async_fanout.mjs"

echo ""
echo "=== N-track complete ==="
