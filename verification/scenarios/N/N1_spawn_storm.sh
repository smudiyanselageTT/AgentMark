#!/usr/bin/env bash
# N1 — spawn-storm
#
# Decomposes the per-process startup floor into three stacking layers, so we
# can attribute OpenClaw's 1.28 s/spawn (gateway-client) vs 9 s/spawn (local-
# client) bootstrap to specific Node.js layers.
#
#   N1a  node-bare        `node -e 'process.exit(0)'`
#                         V8 cold-start + libnode init only.
#
#   N1b  node-jiti        Fresh Node process that imports jiti, exercising
#                         createJiti + normalizeAliases (the 2.5 s share
#                         identified in F04/h14b).
#
#   N1c  openclaw-version `openclaw --version`
#                         Full OpenClaw CLI startup (triggers the full plugin
#                         manifest, SDK alias, jiti chain). Expected to match
#                         F01/F04 plugin_bootstrap totals.
#
# Each invocation is wrapped by profile_oc.py so we get wall/user/sys/RSS plus
# a cpuprofile classifier-ready against patterns.json.

set -eo pipefail

. "$(cd "$(dirname "$0")/../../tools" && pwd)/_bootstrap.sh"
PROFILE_OC="$AGENTMARK_VERIF_ROOT/tools/profile_oc.py"

if [ -z "$AGENTMARK_OPENCLAW_MODULES" ]; then
  echo "[N1] OpenClaw node_modules not found — install OpenClaw (e.g." >&2
  echo "     'npm install -g @anthropic/openclaw' or 'brew install openclaw')," >&2
  echo "     or set \$AGENTMARK_OPENCLAW_MODULES to the node_modules/ dir" >&2
  echo "     inside the installed OpenClaw package." >&2
  exit 2
fi
OPENCLAW_MODULES="$AGENTMARK_OPENCLAW_MODULES"
JITI_DIR="$OPENCLAW_MODULES/jiti"
if [ ! -d "$JITI_DIR" ]; then
  echo "[N1] Expected jiti at $JITI_DIR (probed OpenClaw at $OPENCLAW_MODULES)" >&2
  echo "     — not found. Install OpenClaw with its default deps, or point" >&2
  echo "     \$AGENTMARK_OPENCLAW_MODULES at a layout that contains jiti/." >&2
  exit 2
fi

# Bootstrap script that imports jiti (via openclaw's own installed copy) and
# exits. This is what N1b runs per spawn.
JITI_SCRIPT="$VERIF/scenarios/N/_N1b_jiti_import.mjs"
cat > "$JITI_SCRIPT" <<EOF
// N1b — fresh-process jiti import.
// Forces the jiti createJiti() + normalizeAliases() path that F04/h14b
// identified as 98.8% of the residual gateway-client bootstrap.
import { createJiti } from "file://$JITI_DIR/lib/jiti.mjs";
const jiti = createJiti(import.meta.url, {});
// Touch the jiti instance so the JIT doesn't dead-code it.
globalThis.__jiti_probe = jiti;
EOF

REPS="${REPS:-5}"
OUT_ROOT="$AGENTMARK_VERIF_ROOT/runs/N/N1-spawn-storm"
mkdir -p "$OUT_ROOT"

run_variant() {
  local variant="$1"; shift
  echo "=== N1-$variant (reps=$REPS) ==="
  for rep in $(seq 0 $((REPS - 1))); do
    local out="$OUT_ROOT/$variant/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $rep)"
    mkdir -p "$out"
    "$AGENTMARK_PY" "$PROFILE_OC" \
      --scenario "N1-$variant" \
      --platform "$AGENTMARK_PLATFORM" \
      --mode live \
      --rep "$rep" \
      --out-dir "$out" \
      --cpu-prof-interval 100 \
      --timeout 60 \
      -- "$@" 2>&1 | tail -2
  done
}

run_variant node-bare          node -e 'process.exit(0)'
run_variant node-jiti          node --input-type=module -e "
import { createJiti } from 'file://$JITI_DIR/lib/jiti.mjs';
const jiti = createJiti(import.meta.url, {});
globalThis.__jiti_probe = jiti;
"
run_variant openclaw-version   openclaw --version
# Note: the "full plugin manifest + SDK alias + jiti chain" floor (2.5 s / 9 s)
# is already measured elsewhere (F04/h14a, F01/P2a), so we do not re-measure
# it here. N1 focuses on the L1-L3 layers that only N-track can isolate.

echo "[N1] done → $OUT_ROOT"
