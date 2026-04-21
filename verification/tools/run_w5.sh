#!/bin/bash
# W5 — RAG index + query
#
# Seeds a profile's memory dir with the 500-fact markdown corpus, forces a full
# reindex (embedding pass), then runs 20 search queries. Each phase is
# profiled independently so we can attribute CPU to indexing vs query.
#
# Reps: 3 × (index + 20-query batch).

set -eo pipefail
. "$(dirname "$0")/_bootstrap.sh"
cd "$AGENTMARK_VERIF_ROOT"

REPS="${REPS:-3}"
PROFILE="${PROFILE:-bench-W5}"
AGENT="${AGENT:-w5rag}"
PROFILE_DIR="$HOME/.openclaw-${PROFILE}"
W5_WORKSPACE="${W5_WORKSPACE:-$AGENTMARK_TMPDIR/agentmark-w5-workspace}"
CORPUS="fixtures/rag-corpus"

QUERIES=(
  "What is a branch predictor and how does it affect pipeline stalls?"
  "Explain quorum reads in a distributed KV store."
  "Why does BBR congestion control differ from CUBIC?"
  "How do HNSW graphs answer nearest-neighbor queries?"
  "Describe MESI coherence state transitions."
  "What causes TLB shootdowns on a multi-core system?"
  "How does Rust's borrow checker prevent data races?"
  "What is the role of the predicate register in Arm SVE?"
  "Which LLVM IR pass performs strength reduction?"
  "How does Kafka ensure exactly-once semantics?"
  "Why do G-Counters need a vector of per-replica counts?"
  "Explain nonce reuse risk in AES-GCM."
  "What is the V8 generational GC write barrier doing?"
  "How does Node.js libuv's event loop schedule I/O callbacks?"
  "What is loop tiling used for in compilers?"
  "Describe PostgreSQL's HOT update optimization."
  "How does WebAssembly's component model differ from wasm modules?"
  "Explain Kubernetes pod priority and preemption interaction."
  "What is causal history in CRDTs?"
  "How does 0-RTT work in TLS 1.3 handshakes?"
)

# ------- one-time setup -------
if [ ! -d "$PROFILE_DIR" ]; then
  echo "[setup] creating profile $PROFILE"
  openclaw --profile "$PROFILE" onboard \
    --non-interactive --accept-risk --skip-health \
    --flow quickstart --mode local --auth-choice ollama 2>&1 | tail -2

  # seed auth
  mkdir -p "$PROFILE_DIR/agents/$AGENT/agent"
  cp "$HOME/.openclaw/agents/main/agent/auth-profiles.json" \
     "$PROFILE_DIR/agents/$AGENT/agent/auth-profiles.json" 2>/dev/null || true

  mkdir -p "$W5_WORKSPACE"
  openclaw --profile "$PROFILE" agents delete "$AGENT" --json 2>/dev/null || true
  openclaw --profile "$PROFILE" agents add \
    --model ollama/gemma4:latest \
    --workspace "$W5_WORKSPACE" \
    "$AGENT" 2>&1 | tail -2

  cp "$HOME/.openclaw/agents/main/agent/auth-profiles.json" \
     "$PROFILE_DIR/agents/$AGENT/agent/auth-profiles.json" 2>/dev/null || true

  # configure embedding provider for memorySearch via config set
  openclaw --profile "$PROFILE" config set agents.defaults.memorySearch.provider ollama --json 2>&1 | tail -2 || true
  openclaw --profile "$PROFILE" config set agents.defaults.memorySearch.model "nomic-embed-text" --json 2>&1 | tail -2 || true
fi

# seed corpus into agent's memory dir each time (for determinism)
MEM_DIR="$PROFILE_DIR/agents/$AGENT/agent/memory"
rm -rf "$MEM_DIR"
mkdir -p "$MEM_DIR/facts"
cp "$CORPUS"/*.md "$MEM_DIR/facts/"
echo "[setup] seeded $(ls "$MEM_DIR/facts" | wc -l | tr -d ' ') facts → $MEM_DIR/facts"

# ------- runs -------
for REP in $(seq 0 $((REPS - 1))); do
  echo ""
  echo "=== W5 rep $REP (index phase) ==="
  OUT_IDX="runs/W5/index/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $REP)"
  mkdir -p "$OUT_IDX"
  pkill -9 -f "openclaw --profile $PROFILE" 2>/dev/null || true
  sleep 0.5
  "$AGENTMARK_PY" -u tools/profile_oc.py \
    --scenario "W5-index" \
    --platform "$AGENTMARK_PLATFORM" --mode live --rep $REP \
    --out-dir "$OUT_IDX" \
    --cpu-prof-interval 100 --timeout 1200 \
    -- openclaw --profile "$PROFILE" memory index --force --agent "$AGENT" 2>&1 | tail -2 || true

  echo "=== W5 rep $REP (query phase, ${#QUERIES[@]} queries) ==="
  OUT_Q="runs/W5/query/${AGENTMARK_PLATFORM}/live/rep-$(printf %02d $REP)"
  mkdir -p "$OUT_Q"

  # Run all queries as a single profiled wrapper shell script, so we get one
  # cpuprofile for the whole 20-query batch.
  WRAP="$AGENTMARK_TMPDIR/w5-queries-$REP.sh"
  {
    echo "#!/bin/bash"
    echo "set -e"
    for q in "${QUERIES[@]}"; do
      printf 'openclaw --profile %s memory search --agent %s --json --max-results 5 --query %q > /dev/null\n' \
        "$PROFILE" "$AGENT" "$q"
    done
  } > "$WRAP"
  chmod +x "$WRAP"

  "$AGENTMARK_PY" -u tools/profile_oc.py \
    --scenario "W5-query-batch" \
    --platform "$AGENTMARK_PLATFORM" --mode live --rep $REP \
    --out-dir "$OUT_Q" \
    --cpu-prof-interval 100 --timeout 1800 \
    -- "$WRAP" 2>&1 | tail -2 || true
done

echo ""
echo "[done] W5"
