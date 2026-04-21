#!/bin/bash
# P3a / P3b — session-load
#
# Uses `openclaw sessions --store <path> --json` to force a cold session-store
# load on the p50 (10 MB) and p99 (100 MB) fixtures. Profiles the client so we
# get a decomposition of where session-load CPU goes.
#
# Reps: 3 per size, 2 sizes = 6 runs.

set -eo pipefail
. "$(dirname "$0")/_bootstrap.sh"
cd "$AGENTMARK_VERIF_ROOT"

REPS="${REPS:-3}"

run_size() {
  local tier="$1"  # p50 or p99
  local fixture="fixtures/sessions/${tier}.json"
  [ -f "$fixture" ] || { echo "[skip] no fixture $fixture"; return; }
  local size_mb=$(du -m "$fixture" | awk '{print $1}')
  echo "=== P3-$tier (${size_mb}MB, reps=$REPS) ==="
  for rep in $(seq 0 $((REPS - 1))); do
    local out="runs/P3/${tier}/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $rep)"
    mkdir -p "$out"
    "$AGENTMARK_PY" -u tools/profile_oc.py \
      --scenario "P3-$tier" \
      --platform "$AGENTMARK_PLATFORM" \
      --mode live \
      --rep "$rep" \
      --out-dir "$out" \
      --cpu-prof-interval 100 \
      --timeout 300 \
      -- openclaw sessions --store "$fixture" --json 2>&1 | tail -2
  done
}

run_size p50
run_size p99

echo ""
echo "[done] P3"
