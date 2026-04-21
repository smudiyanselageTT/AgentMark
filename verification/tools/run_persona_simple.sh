#!/bin/bash
# Common runner for W1-repo, W2, W3, W4-captions — single-rep persona scenarios
# that share the pattern:
#   - dedicated profile + agent with a workspace pointing at the fixture
#   - one agent-turn message that asks for a concrete artifact + success mark
#   - post-hoc verification (existence of expected output file or sentinel echo)
#
# Usage:
#   run_persona_simple.sh <scenario> <workspace_dir> <prompt_file> <done_mark>
# e.g.
#   run_persona_simple.sh W1-repo "$TMPDIR/agentmark-w1-repo" \
#                         "$TMPDIR/w1-repo-prompt.txt" W1-repo-DONE

set -eo pipefail
. "$(dirname "$0")/_bootstrap.sh"
cd "$AGENTMARK_VERIF_ROOT"

SCENARIO="$1"
WORKDIR="$2"
PROMPT_FILE="$3"
DONE_MARK="$4"
REP="${REP:-0}"
TIMEOUT="${TIMEOUT:-1800}"

if [ -z "$SCENARIO" ] || [ -z "$WORKDIR" ] || [ -z "$PROMPT_FILE" ] || [ -z "$DONE_MARK" ]; then
  echo "Usage: $0 <scenario> <workspace_dir> <prompt_file> <done_mark>"
  exit 1
fi
if [ ! -f "$PROMPT_FILE" ]; then
  echo "Prompt file not found: $PROMPT_FILE"
  exit 1
fi

PROFILE="bench-${SCENARIO}"
AGENT="agnt-${SCENARIO//[^a-zA-Z0-9]/}"
# cap agent name at 30 chars (OpenClaw requirement)
AGENT="${AGENT:0:30}"
PROFILE_DIR="$HOME/.openclaw-${PROFILE}"

# onboard profile if needed
if [ ! -d "$PROFILE_DIR" ]; then
  echo "[setup] creating profile $PROFILE"
  openclaw --profile "$PROFILE" onboard \
    --non-interactive --accept-risk --skip-health \
    --flow quickstart --mode local --auth-choice ollama 2>&1 | tail -2

  mkdir -p "$PROFILE_DIR/agents/$AGENT/agent"
  cp "$HOME/.openclaw/agents/main/agent/auth-profiles.json" \
     "$PROFILE_DIR/agents/$AGENT/agent/auth-profiles.json" 2>/dev/null || true

  openclaw --profile "$PROFILE" agents delete "$AGENT" --json 2>/dev/null || true
  openclaw --profile "$PROFILE" agents add \
    --model ollama/gemma4:latest \
    --workspace "$WORKDIR" \
    "$AGENT" 2>&1 | tail -2

  cp "$HOME/.openclaw/agents/main/agent/auth-profiles.json" \
     "$PROFILE_DIR/agents/$AGENT/agent/auth-profiles.json" 2>/dev/null || true
fi

SENTINEL=$(grep -oE '\[\[BENCH-[^]]+\]\]' "$PROMPT_FILE" | head -1 | tr -d '[]')
SENTINEL="${SENTINEL:-BENCH-$SCENARIO}"

OUT_DIR="runs/$SCENARIO/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $REP)"
mkdir -p "$OUT_DIR"

pkill -9 -f "openclaw --profile $PROFILE" 2>/dev/null || true
sleep 0.5

SESSION_ID="$SCENARIO-rep$REP-$(date +%s)"
echo "=== $SCENARIO rep $REP ==="
PROMPT=$(cat "$PROMPT_FILE")

"$AGENTMARK_PY" -u tools/profile_oc.py \
  --scenario "$SCENARIO" \
  --platform "$AGENTMARK_PLATFORM" --mode live --rep $REP \
  --out-dir "$OUT_DIR" \
  --cpu-prof-interval 1000 \
  --timeout $TIMEOUT \
  --success-pattern "^${DONE_MARK}$" \
  --sentinel "$SENTINEL" \
  -- \
  openclaw --profile "$PROFILE" agent --local \
    --agent "$AGENT" \
    --session-id "$SESSION_ID" \
    --message "$PROMPT" 2>&1 | tail -3 || true

echo "[$SCENARIO] done → $OUT_DIR"
