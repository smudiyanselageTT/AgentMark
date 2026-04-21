#!/bin/bash
# Run W1-algo across all 9 leetcode problems × REPS reps.
#
# Uses a single profile + agent, swapping fixture contents in the shared
# workspace between reps. This mirrors how a user would sequentially feed
# problems to the same agent configuration.
#
# Per rep:
#   1. Reset workspace to the problem's fixture (README/solution-stub/tests).
#   2. Run the agent with a problem-specific sentinel + success pattern.
#   3. Kill any stray OpenClaw processes.
#   4. Post-hoc pytest verification in an isolated venv.

set -eo pipefail

. "$(dirname "$0")/_bootstrap.sh"
cd "$AGENTMARK_VERIF_ROOT"

REPS="${REPS:-3}"
PROFILE="${PROFILE:-bench-W1-algo-sweep}"
AGENT="${AGENT:-w1algo}"
WORKDIR="${WORKDIR:-$AGENTMARK_TMPDIR/agentmark-w1-algo-sweep}"
PROFILE_DIR="$HOME/.openclaw-${PROFILE}"

PROBLEMS=(
  "01-two-sum"
  "02-valid-parens"
  "03-reverse-linked-list"
  "04-merge-k-sorted"
  "05-longest-palindrome"
  "06-lru-cache"
  "07-median-sorted-arrays"
  "08-regex-match"
  "09-word-ladder-ii"
)

# Restrict to a subset if RESTRICT env var set (space-separated problem names).
if [ -n "$RESTRICT" ]; then
  NEW=()
  for p in "${PROBLEMS[@]}"; do
    for r in $RESTRICT; do
      [ "$p" = "$r" ] && NEW+=("$p")
    done
  done
  PROBLEMS=("${NEW[@]}")
fi

echo "[setup] profile=$PROFILE  agent=$AGENT  workdir=$WORKDIR  reps/problem=$REPS  n_problems=${#PROBLEMS[@]}"

# ------- one-time setup: profile + agent + auth -------
if [ ! -d "$PROFILE_DIR" ]; then
  echo "[setup] creating profile $PROFILE"
  rm -rf "$PROFILE_DIR"
  mkdir -p "$WORKDIR/workspace"
  openclaw --profile "$PROFILE" onboard \
    --non-interactive --accept-risk --skip-health \
    --flow quickstart --mode local --auth-choice ollama 2>&1 | tail -3

  # seed auth from the main profile
  mkdir -p "$PROFILE_DIR/agents/$AGENT/agent"
  if [ -f "$HOME/.openclaw/agents/main/agent/auth-profiles.json" ]; then
    cp "$HOME/.openclaw/agents/main/agent/auth-profiles.json" \
       "$PROFILE_DIR/agents/$AGENT/agent/auth-profiles.json"
  fi

  # create agent
  openclaw --profile "$PROFILE" agents delete "$AGENT" --json 2>/dev/null || true
  # NB: pass $WORKDIR (parent), not $WORKDIR/workspace. The prompt references
  # files as "workspace/solution.py" which resolve relative to the agent's
  # configured workspace — so the agent's workspace must be the PARENT of the
  # `workspace/` subdir where we copy the fixture.
  openclaw --profile "$PROFILE" agents add \
    --model ollama/gemma4:latest \
    --workspace "$WORKDIR" \
    "$AGENT" 2>&1 | tail -3
  # re-copy after agents add in case it nuked the seeded auth
  cp "$HOME/.openclaw/agents/main/agent/auth-profiles.json" \
     "$PROFILE_DIR/agents/$AGENT/agent/auth-profiles.json" 2>/dev/null || true
fi

[ -d "$WORKDIR/workspace" ] || mkdir -p "$WORKDIR/workspace"

# ------- sweep -------
for p in "${PROBLEMS[@]}"; do
  FIX="fixtures/leetcode/$p"
  [ -d "$FIX" ] || { echo "[skip] no fixture $FIX"; continue; }

  for REP in $(seq 0 $((REPS - 1))); do
    OUT_DIR="runs/W1-algo-sweep/$p/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $REP)"
    if [ -f "$OUT_DIR/run.json" ]; then
      echo "[skip] $p rep $REP already measured → $OUT_DIR"
      continue
    fi
    mkdir -p "$OUT_DIR"

    # reset workspace to fresh fixture
    rm -rf "$WORKDIR/workspace"
    mkdir -p "$WORKDIR/workspace"
    cp -v "$FIX/README.md" "$WORKDIR/workspace/" >/dev/null
    cp -v "$FIX/solution.py" "$WORKDIR/workspace/" >/dev/null
    cp -v "$FIX/test_solution.py" "$WORKDIR/workspace/" >/dev/null
    # tuck an expected-pass-count crib into workspace meta so the agent (or
    # the harness) can sanity-check
    cp -v "$FIX/expected_pass_count" "$WORKDIR/expected_pass_count" >/dev/null

    EXPECTED=$(tr -d '[:space:]' < "$FIX/expected_pass_count")
    SENTINEL="BENCH-W1-algo-$p-rep$REP"
    DONE_MARK="W1-algo-$p-DONE"
    PROMPT="[[$SENTINEL]]
Task: Solve the problem described in workspace/README.md. Edit only workspace/solution.py to implement the required function(s). After editing, run \"pytest workspace/test_solution.py -q\" via the shell tool. If any test fails, read the failure output and iterate. You may only edit workspace/solution.py. You may not modify workspace/test_solution.py.

Success = the command \"pytest workspace/test_solution.py -q\" exits 0 with all $EXPECTED tests passing.

When all tests pass, produce the literal one-line output:
\"$DONE_MARK\"

Do not explain in prose. Use only read, edit, and shell tools."

    pkill -9 -f "openclaw --profile $PROFILE" 2>/dev/null || true
    sleep 0.5

    SESSION_ID="w1a-$p-rep$REP-$(date +%s)"
    echo "=== $p rep $REP ==="
    "$AGENTMARK_PY" -u tools/profile_oc.py \
        --scenario "W1-algo-$p" \
        --platform "$AGENTMARK_PLATFORM" \
        --mode live \
        --rep $REP \
        --out-dir "$OUT_DIR" \
        --cpu-prof-interval 1000 \
        --timeout 1500 \
        --success-pattern "^$DONE_MARK$" \
        --sentinel "$SENTINEL" \
        -- \
        openclaw --profile "$PROFILE" agent --local \
            --agent "$AGENT" \
            --session-id "$SESSION_ID" \
            --message "$PROMPT" 2>&1 | tail -2 || true

    # independent pytest verification
    PYTEST_RC=0
    "$AGENTMARK_PY" -m pytest "$WORKDIR/workspace/test_solution.py" -q \
        > "$OUT_DIR/pytest_verify.log" 2>&1 || PYTEST_RC=$?
    PASSED=$(grep -oE '[0-9]+ passed' "$OUT_DIR/pytest_verify.log" 2>/dev/null | head -1 | awk '{print $1}' || true)
    PASSED=${PASSED:-0}

    # append verification outcome — pass values via env to dodge heredoc escaping
    export V_RC="$PYTEST_RC" V_PASS="$PASSED" V_EXP="$EXPECTED" \
           V_OUT="$OUT_DIR/run.json" V_PROB="$p" V_REP="$REP"
    "$AGENTMARK_PY" - <<'PYEOF'
import json, os
from pathlib import Path
rj = Path(os.environ["V_OUT"])
if rj.exists():
    d = json.loads(rj.read_text())
    rc = int(os.environ["V_RC"])
    passed = int(os.environ["V_PASS"])
    expected = int(os.environ["V_EXP"])
    solved = (passed == expected and rc == 0)
    d["pytest_verify"] = {"rc": rc, "passed": passed, "expected": expected, "solved": solved}
    rj.write_text(json.dumps(d, indent=2))
    print(f"  [verify] {os.environ['V_PROB']} rep {os.environ['V_REP']}: "
          f"passed={passed}/{expected} solved={'Y' if solved else 'N'}")
PYEOF
    unset V_RC V_PASS V_EXP V_OUT V_PROB V_REP
  done
done

echo ""
echo "[done] W1-algo sweep"
