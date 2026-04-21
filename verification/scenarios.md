# AgentMark Verification — Scenario Catalogue

**Purpose.** Define the reproducible workloads we will profile to verify that AgentMark's 53 benchmarks actually represent what OpenClaw (and related agentic runtimes) do. Each scenario's **predicted bottleneck kernels** serve as a hypothesis sheet — Phase D measurements are compared against them to validate (or refute) AgentMark's benchmark map and scoring weights.

**Related files**

- [`prompts.md`](./prompts.md) — pinned prompt text for every scenario
- [`benchmark-map.json`](./benchmark-map.json) — machine-readable mapping from each AgentMark benchmark → scenarios that exercise it + coverage status
- [`benchmark-map.md`](./benchmark-map.md) — human-readable summary of the same map
- [`findings/`](./findings/) — empirical measurement reports:
  - [F01](./findings/F01-primitives-cpu-constant.md) — primitive cost structure
  - [F02](./findings/F02-bootstrap-does-not-amortize.md) — profile reuse does not amortize bootstrap
  - [F03](./findings/F03-gateway-daemon-amortization.md) — daemon mode partially amortizes
  - [F04](./findings/F04-phase2-consolidated.md) — amortization plateau + response-length scaling + variance bars + W1-algo pilot
  - **[F05](./findings/F05-node-stress.md) — N-track (N1–N6): isolated Node.js runtime costs, attribution of `plugin_bootstrap`**
  - **[F06](./findings/F06-persona-coverage.md) — persona coverage sweep: 55 runs across W1-algo (9×3), W1-repo, W2, W3, W4-captions, W5, W6, P3**
- [`tools/README.md`](./tools/README.md) — harness documentation (profile_oc.py + analyze_oc.py + run_scenario.py)

> **Measurement status (2026-04-17).** Primitives (P1–P3), the W1 amortization
> pilots (W1-lite, W1-gateway), all W1-algo problems (9 × 3 reps), and every
> persona scenario (W1-repo, W2, W3, W4-captions, W5 index+query, W6 gateway
> throughput sweep) have been measured on H-NAT. The full N-track (N1–N6,
> 5 reps each) has also been measured. **Core empirical finding: `plugin_bootstrap`
> owns 60–65 % of active CPU in every persona workload (σ < 1 pp across 41
> persona runs)**, matching the primitives-layer result. AgentMark's current
> 53 kernels cover < 10 % of active CPU in any persona. See F05 §8 + F06 §9 for
> the two-kernel proposal (`cold-module-graph`, `gc-pressure`) that would raise
> coverage to ~75 %. Predicted kernel shares per scenario below remain as the
> Phase-A hypothesis; measured values supersede them where shown.

## Host install (H-NAT) — verified

OpenClaw installs cleanly on macOS arm64 via npm:

```bash
brew install node                        # provides Node 25 + npm 11
npm install -g openclaw@latest           # currently v2026.4.15
openclaw --profile bench-smoke onboard \
  --non-interactive --accept-risk \
  --flow quickstart --mode local --auth-choice ollama
```

Baseline timings (`gemma4`, trivial prompt, H-NAT):

| Command | Wall | User CPU | Note |
|---|---|---|---|
| `infer model run` | 49 s | 36.5 s | Full 17.8K-token agent prompt |
| `agent --local` | 38.5 s | 29 s | Lighter system prompt than infer |

H-NAT vs H-QEMU ratio for same call ≈ **10×** — host is the fast-iteration platform.

> **Inference backend on H-NAT — this is a GPU run, not a CPU run.** Ollama on
> macOS arm64 uses Metal acceleration by default and all F01–F06 numbers were
> collected with the model running on the M-series GPU. This is **regime A**
> in the inference-regime taxonomy: integrated / unified-memory GPU with
> ~50–100 ms per-token latency on a 3B-Q4 model. It is *one* production
> Ollama deployment class — the desktop / laptop class — but **not** the
> discrete-GPU (regime B: NVIDIA 4090 / AMD 7900XT, ~10–30 ms/tok) or
> datacenter-GPU (regime C: H100 / A100, ~1–5 ms/tok) classes. Most
> quantitative conclusions below are regime-A only. The regime-sensitivity
> of each kernel is tracked in `benchmark-map.json` under
> `inference_regimes`, and the closing §9 of F05-node-stress.md lays out
> which findings hold across regimes and which flip.

## Terminology

- **T-client** — OpenClaw Node.js client profile (`--cpu-prof` + trace events + `strace`). Covers ~39 of AgentMark's 53 benchmarks (the non-backend, non-RL ones).
- **T-backend** — Direct profile of `llama-server` (llama.cpp). Covers 8 backend kernels (`q4_gemv`, `q4_gemm_prefill`, `rmsnorm_rope`, `moe_routing`, `vocab_sampling`, `causal_attention`, `kv_cache_ops`, `quantized_gemm`) that T-client cannot see.
- **Primitive scenario** — Isolates one subsystem; low variance, fast.
- **Persona scenario** — Multi-turn, realistic workflow a user actually runs.
- **Platforms**: `H-NAT` (macOS arm64 native OpenClaw) and `H-QEMU` (QEMU riscv64 tt-ascalon guest).

## Determinism modes

Every persona runs in two modes so we can separate client-side CPU cost from LLM-backend variance:

| Mode | LLM endpoint | Use for |
|---|---|---|
| **live** | Real Ollama / real in-guest `llama-server` | Realism; end-to-end wall time; Phase H correlation |
| **mock** | Local Python aiohttp server replaying a recorded SSE stream | Reproducible client-only profiling; noise-free Phase D/E numbers |

The mock server is a ~50 LoC aiohttp app that, for a given request, streams back the pre-recorded bytes for that scenario at a fixed rate. Live-mode responses for each persona are recorded once into `verification/fixtures/sse/<scenario>.sse` and replayed by the mock.

## Fixture inventory

| Fixture | Path | Source | Size | Determinism |
|---|---|---|---|---|
| Agent-coder repo | `fixtures/repo-lodash@<sha>/` | `lodash` pinned to a specific commit | ~30 MB | Yes (git SHA) |
| Web page cache | `fixtures/web/` | `wget --mirror` of 50 Wikipedia articles | ~100 MB | Yes (snapshot date) |
| Email corpus | `fixtures/enron-100/` | Enron public corpus, first 100 messages by date | ~10 MB | Yes (fixed subset manifest) |
| Video captions | `fixtures/videos/` | 10 public-domain talks (VTT + metadata JSON) | ~5 MB | Yes |
| Sessions p50 | `fixtures/sessions/p50.json` | Synthetic generator | 10 MB | Yes (seed) |
| Sessions p99 | `fixtures/sessions/p99.json` | Synthetic generator | 100 MB | Yes (seed) |
| JSONL transcript | `fixtures/sessions/transcript-long.jsonl` | Synthetic | ~30 MB | Yes (seed) |
| Mock Ollama server | `tools/mock_ollama.py` | Built in Phase C | — | — |
| Recorded SSE streams | `fixtures/sse/<scenario>.sse` | One-time record from live runs | <100 KB each | Yes (once captured) |

---

## Catalogue

### P1 — `cold-start`

Isolated cold init cost (fresh `~/.openclaw-bench-P1-r<N>/`, no warm process).

| | |
|---|---|
| **Canonical command** | `openclaw --profile bench-P1-r<N> infer model run --local --model ollama/gemma4:latest --prompt "Reply with the single word ok and nothing else."` (harness wipes `~/.openclaw-bench-P1-r<N>/` and seeds auth from the default profile before each rep) |
| **Fixture** | None (dynamic init) |
| **Determinism** | Relies on provider Modelfile (OpenClaw CLI exposes no temperature/seed/max-tokens flags — see finding below) |
| **Success signature** | `\bok\b` |

**Predicted bottleneck kernels (Phase-A hypothesis, rank-ordered, estimated self-time share of OpenClaw CPU):**

| Rank | Kernel | Share | AgentMark benchmark |
|---|---|---|---|
| 1 | Schema create + prepared stmts | 25–35% | `memory_sqlite` |
| 2 | SOUL.md / MEMORY.md parse | 15–25% | `markdown_parse` |
| 3 | Config + tools manifest deserialization | 10–15% | `json_parse` |
| 4 | Initial system prompt assembly | 10–15% | `orchestration_prompt` |
| 5 | V8 + module resolution | 20–30% | *(infra — excluded from coverage %)* |

**Measured (F01, H-NAT, 2026-04-17, live × rep-0 cold):**

| Rank | Bucket | Self-time | Share of active CPU | AgentMark benchmark |
|---|---|---:|---:|---|
| 1 | `oc_gap__plugin_bootstrap` | 17 948 ms | **65.2 %** | **gap** (new id 29) |
| 2 | `runtime__fs_io` | 4 068 ms | **14.8 %** | **gap** (new id 32; module-load-triggered) |
| 3 | `json_parse` | 1 672 ms | 6.1 % | `json_parse` ✓ |
| 4 | `oc_gap__module_resolution` | 1 020 ms | 3.7 % | **gap** (new id 30) |
| 5 | `oc_gap__path_ops` | 942 ms | 3.4 % | **gap** (new id 31) |
| 6 | `runtime__gc` | 450 ms | 1.6 % | *(infra)* |
| 7 | `json_schema_validate` | 363 ms | 1.3 % | `json_schema_validate` ✓ |
| 8 | `runtime__v8_bootstrap` | 152 ms | 0.6 % | *(infra)* |
| — | `memory_sqlite` | 0.8 ms | **<0.01 %** | `memory_sqlite` ✗ (predicted 25–35%) |
| — | `markdown_parse` | 8.3 ms | 0.03 % | `markdown_parse` ✗ (predicted 15–25%) |
| — | `orchestration_prompt` | 3.0 ms | 0.01 % | `orchestration_prompt` ✗ (predicted 10–15%) |

Wall 49.57 s • user CPU 35.40 s • max RSS 929 MB • active CPU 27.54 s • classified 99.33%.

**Prediction vs. measurement: WRONG.** Cold-start is dominated by jiti/plugin-manifest loading (≈18 s), *not* by SQLite schema creation or markdown parsing. The prediction's "V8 + module resolution 20–30%" line item captured the right idea but understated by 2–3×. `memory_sqlite`, `markdown_parse`, `orchestration_prompt` are all <0.05 % of active CPU.

**Gaps (new):** `node_plugin_bootstrap`, `node_module_resolution`, `node_path_ops`, `node_fs_module_load` (see `benchmark-map.json` gap_candidates 29–32).

---

### P2a — `turn-short`

Single-turn LLM call, trivial prompt, short response (1 token).

| | |
|---|---|
| **Canonical command** | `openclaw --profile bench-P2a-r<N> infer model run --local --model ollama/gemma4:latest --prompt "Reply with exactly the word PONG and nothing else. [[BENCH-P2a-7f9c1b3d]]"` |
| **Fixture** | None (pure runtime) |
| **Determinism** | Relies on provider Modelfile. The tight prompt ("exactly the word PONG") shortens response to 1 token in practice. |
| **Success signature** | `\bPONG\b` |

**Predicted bottleneck kernels (Phase-A hypothesis):**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | System prompt assembly (17.8K tokens) | 35–50% | `orchestration_prompt` |
| 2 | BPE token counting over prompt | 10–15% | `bpe_tokenize` |
| 3 | Session serialize (read + write sessions.json) | 5–10% | `session_serialize` |
| 4 | Provider HTTP request build + parse | 5–10% | `provider_roundtrip` |
| 5 | SSE response parse | 3–7% | `sse_stream_parse` |
| 6 | Response markdown parse | 2–5% | `markdown_parse` |

**Measured (F01, H-NAT, 2026-04-17, live × rep-0 cold):**

| Rank | Bucket | Self-time | Share of active CPU | AgentMark benchmark |
|---|---|---:|---:|---|
| 1 | `oc_gap__plugin_bootstrap` | 17 844 ms | **64.4 %** | **gap** (new id 29) |
| 2 | `runtime__fs_io` | 4 139 ms | 14.9 % | **gap** (new id 32) |
| 3 | `json_parse` | 1 626 ms | 5.9 % | `json_parse` ✓ |
| 4 | `oc_gap__path_ops` | 1 012 ms | 3.7 % | **gap** (new id 31) |
| 5 | `oc_gap__module_resolution` | 996 ms | 3.6 % | **gap** (new id 30) |
| 6 | `runtime__gc` | 518 ms | 1.9 % | *(infra)* |
| 7 | `json_schema_validate` | 350 ms | 1.3 % | `json_schema_validate` ✓ |
| 8 | `runtime__v8_bootstrap` | 153 ms | 0.6 % | *(infra)* |
| — | `provider_roundtrip` | 35 ms | 0.1 % | `provider_roundtrip` (predicted 5–10%) |
| — | `orchestration_prompt` | 3.8 ms | **0.014 %** | `orchestration_prompt` ✗ (predicted 35–50%) |
| — | `session_serialize` | 1.5 ms | 0.005 % | `session_serialize` ✗ (predicted 5–10%) |
| — | `bpe_tokenize` | 0 ms | — | ✗ not detected |
| — | `sse_stream_parse` | 0 ms | — | ✗ not detected |

Wall 54.00 s • user CPU 36.19 s • max RSS 924 MB • active CPU 27.71 s • classified 99.24%.

**Prediction vs. measurement: WRONG.** The predicted top-six kernels combined at ~65–100% of CPU; the measured sum is <2.5 %. `orchestration_prompt` ("dominant client-side bottleneck" per `benchmark-map.md`) was 3.8 ms out of 27 706 ms active — 4.3 orders of magnitude off the prediction. `bpe_tokenize` and `sse_stream_parse` were below the pattern-matcher's detection floor.

**Why?** jiti alias normalization + plugin-manifest loading + fs/module-resolution crowd out everything else on a single cold invocation. AgentMark kernels touched by the inference path (prompt assembly, SSE, markdown) are real but measured in ones of milliseconds per call — not meaningful against a ~18-second bootstrap floor.

**Gaps:** same four Node-runtime gaps as P1 (gap_candidates 29–32).

---

### P2b — `turn-long`

Single-turn LLM call, longer prompt (~60 tokens in), long response (~600 tokens out, 500-word target).

| | |
|---|---|
| **Canonical command** | `openclaw --profile bench-P2b-r<N> infer model run --local --model ollama/gemma4:latest --prompt "<500-word RISC-V brief … ending with [[BENCH-P2b-e4d7a2f1-END]]>"` |
| **Fixture** | None (pure runtime) |
| **Determinism** | Relies on provider Modelfile. Sentinel-ended prompt verifies response reached completion. |
| **Success signature** | `\[\[BENCH-P2b-e4d7a2f1-END\]\]\s*$` |

**Predicted bottleneck kernels (Phase-A hypothesis):**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | Per-turn prompt assembly | 25–35% | `orchestration_prompt` |
| 2 | SSE stream parse (600 tokens) | 15–20% | `sse_stream_parse` |
| 3 | BPE token count (prompt + response) | 10–15% | `bpe_tokenize` |
| 4 | Response markdown parse | 8–12% | `markdown_parse` |

**Measured (F01, H-NAT, 2026-04-17, live × rep-0 cold):**

| Rank | Bucket | Self-time | Share of active CPU | AgentMark benchmark |
|---|---|---:|---:|---|
| 1 | `oc_gap__plugin_bootstrap` | 17 562 ms | **63.1 %** | **gap** (new id 29) |
| 2 | `runtime__fs_io` | 4 054 ms | 14.6 % | **gap** (new id 32) |
| 3 | `json_parse` | 1 615 ms | 5.8 % | `json_parse` ✓ |
| 4 | `oc_gap__path_ops` | 997 ms | 3.6 % | **gap** (new id 31) |
| 5 | `oc_gap__module_resolution` | 995 ms | 3.6 % | **gap** (new id 30) |
| 6 | `runtime__gc` | 503 ms | 1.8 % | *(infra)* |
| 7 | `json_schema_validate` | 381 ms | 1.4 % | `json_schema_validate` ✓ |
| 8 | `runtime__v8_bootstrap` | 150 ms | 0.5 % | *(infra)* |
| 9 | `regex_extract` | 137 ms | 0.5 % | `regex_extract` (weakly scales with response length) |
| 10 | `rag_embedding` | 124 ms | 0.4 % | `rag_embedding` (weakly scales) |
| — | `markdown_parse` | 7.6 ms | 0.03 % | `markdown_parse` ✗ (predicted 8–12%) |
| — | `sse_stream_parse` | 0 ms | — | ✗ not detected |
| — | `bpe_tokenize` | 0 ms | — | ✗ not detected |

Wall 60.05 s • user CPU 36.30 s • max RSS 919 MB • active CPU 27.83 s • classified 99.09%.

**Active CPU delta vs P2a: +0.4 %** (27.71 s → 27.83 s) for a ~600× longer response. Only `regex_extract` (25 → 31 → 137 ms across P1/P2a/P2b) and `rag_embedding` (23 → 22 → 124 ms) show length-scaling, and both are small absolutes. Response-side wall time growth (54 s → 60 s) is entirely captured in `runtime__idle` (Ollama inference wait), not in any OpenClaw kernel.

**Prediction vs. measurement: WRONG — and specifically wrong about scaling.** AgentMark weights that assume "longer responses ⇒ proportionally more client-kernel work" are miscalibrated for OpenClaw in the 1–600-token range. `sse_stream_parse` (predicted 15–20 %) was below the detector floor at 600 tokens. `markdown_parse` (predicted 8–12 %) measured at 0.03 %. See [F01](./findings/F01-primitives-cpu-constant.md) for the full analysis.

**Gaps:** same four Node-runtime gaps as P1/P2a.

---

### W1-lite — `profile-reuse amortization pilot` (primitive variant)

Measures whether OpenClaw's per-process bootstrap cost amortizes when the same profile is reused across multiple CLI invocations. Structurally a variant of P2a that (a) wipes only at rep-0 and (b) keeps a single fixed profile and a single fixed session-id across all reps, so jiti on-disk caches, the OpenClaw manifest cache, and the OS page cache all survive between reps.

| | |
|---|---|
| **Canonical command** | `openclaw --profile bench-W1-lite infer model run --local --model ollama/gemma4:latest --prompt "Reply with exactly the four-character token <MARKER> and nothing else. [[<SENTINEL>]]"` — fixed profile, per-rep MARKER ∈ {AAAA, BBBB, CCCC, DDDD, EEEE, …}. |
| **Wipe policy** | Only at rep-0. Reps 1..N preserve all profile state. |
| **Hypothesis (H12)** | Bootstrap amortizes under profile reuse ⇒ rep-N plugin_bootstrap ≪ rep-0 plugin_bootstrap for N≥1. |

**Measured (F02, H-NAT, 2026-04-17):**

| Rep | Wall | Active CPU | plugin_bootstrap | fs_io | Note |
|----:|-----:|-----------:|-----------------:|------:|------|
| 0   | 375.7 s | 337 307 ms | 51 001 ms | 244 333 ms | Cold: OS page cache cold + Ollama model cold |
| 1   | 292.9 s | 292 183 ms | 187 614 ms | 6 662 ms | jiti TS-cache write path (speculative); classification 87.1 % |
| 2   | **27.7 s** | 24 387 ms | **16 533 ms** | 3 321 ms | Steady state begins |
| 3   | 26.2 s | 23 919 ms | 16 538 ms | 3 091 ms | Steady state |
| 4   | 27.0 s | 23 778 ms | 16 471 ms | 3 084 ms | Steady state |

Compare to F01 P2a rep-0 (fresh profile every rep): active CPU 27 706 ms, plugin_bootstrap 17 844 ms. **W1-lite rep-4 is within 8 % of P2a rep-0 for plugin_bootstrap** despite running on a fully warm profile.

**Verdict: H12 refuted.** Bootstrap does not amortize across process spawns. The ~16.5 s plugin_bootstrap floor is paid in full on every `openclaw infer model run` invocation regardless of profile warmth. OS page cache + Ollama warm-up complete by rep-2 and explain all the rep-0→rep-2 savings; after that, there is no further amortization.

See [F02](./findings/F02-bootstrap-does-not-amortize.md) for the full analysis, the rep-1 anomaly discussion, and implications for multi-turn workloads (a 5-turn agent pays ~82 s of jiti CPU; 15 turns pays ~4 minutes).

---

### W1-gateway — `daemon-mode amortization pilot` (primitive variant)

Measures whether routing turns through a long-lived gateway process (`openclaw gateway run`) amortizes the ~16.5 s/turn `plugin_bootstrap` floor that W1-lite/F02 established for `--local` mode. Structurally: a persistent gateway is started once (under CPU profiling) and the same 5-rep marker loop from W1-lite is re-run with `openclaw infer model run --gateway` as the client. Both sides are profiled — the gateway's cpuprofile spans startup → 5 turns → SIGTERM shutdown; each client emits its own per-call profile as usual.

| | |
|---|---|
| **Canonical commands (server)** | `openclaw --profile bench-GW gateway run --bind loopback --auth none --compact --allow-unconfigured` (launched with `NODE_OPTIONS=--cpu-prof --cpu-prof-dir=<out>` into the background) |
| **Canonical commands (client)** | `openclaw --profile bench-GW infer model run --gateway --model ollama/gemma4:latest --prompt "Reply with exactly the four-character token <MARKER> and nothing else. [[<SENTINEL>]]"` — fixed profile, 5 sequential invocations, MARKER ∈ {AAAA..EEEE} |
| **Wipe policy** | Wipe bench-GW once before starting the gateway; no wipes between client reps |
| **Hypothesis (H13)** | Persistent gateway amortizes the per-process bootstrap ⇒ rep-N wall and plugin_bootstrap are dramatically lower than W1-lite |

**Measured (F03, H-NAT, 2026-04-17) — client side per rep:**

| Rep | Wall | Active CPU | plugin_bootstrap | fs_io | Note |
|----:|-----:|-----------:|-----------------:|------:|------|
| 0   | 45.4 s | 3 920 ms | 2 506 ms | 185 ms | First turn: client fast, but blocks ~40 s waiting for gateway to cold-load providers + Ollama |
| 1   | 10.9 s | 3 841 ms | 2 530 ms | 163 ms | Steady state begins |
| 2   | 10.8 s | 3 804 ms | 2 493 ms | 188 ms | Steady state |
| 3   |  9.8 s | 3 855 ms | 2 530 ms | 172 ms | Steady state |
| 4   |  **8.7 s** | 3 810 ms | **2 494 ms** | 192 ms | Steady state |

**Gateway-side (one cpuprofile spanning startup + 5 calls + shutdown):** total wall 96 s, active CPU 41 272 ms, of which `plugin_bootstrap` = 22 898 ms (one-time at startup). Per-call gateway CPU ≈ 3.7 s (mostly fs_io, json_parse, path_ops — early-call lazy loading).

**W1-gateway rep-4 vs W1-lite rep-4 (both warm):**

| Bucket (client) | W1-lite local | W1-gateway | Ratio |
|---|---:|---:|---:|
| plugin_bootstrap | 16 471 ms | 2 494 ms | **0.15×** |
| fs_io            |  3 084 ms |   192 ms | 0.06× |
| module_resolution |   970 ms |   384 ms | 0.40× |
| path_ops         |    678 ms |    46 ms | 0.07× |
| wall             |   27.0 s |   8.7 s | 0.32× (**3.1× faster**) |

**Verdict: H13 partially confirmed.** Gateway mode converts "~17 s per turn" (local) into "~23 s once at startup + ~2.5 s per client turn + ~3.7 s per gateway turn." For a 10-turn session: local = 165 s of plugin_bootstrap; gateway = 23 + 10×(2.5+3.7) = 85 s. Break-even at turn 2. The ~2.5 s residual client-side bootstrap is the next gap candidate — a prebuilt or native WS client would likely drive it below 0.1 s.

See [F03](./findings/F03-gateway-daemon-amortization.md) for the full analysis, gateway-side bucket decomposition, and implications.

---

### P3a — `session-load-p50`, P3b — `session-load-p99`

Cold process loading a pre-existing session.

| | P3a | P3b |
|---|---|---|
| **sessions.json** | 10 MB | 100 MB |
| **transcript** | 5 MB `.jsonl` | 30 MB `.jsonl` |
| **Command** | `openclaw session resume <id>` (verify exact command in Phase B-prep) |

**Predicted bottleneck kernels (both, with P3b showing ~10× absolute cost):**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | sessions.json deserialize / dashboard re-serialize | 40–55% | `session_serialize` |
| 2 | .jsonl full parse | 20–30% | `jsonl_transcript` |
| 3 | conversation tree build (parentId traversal) | 10–15% | `conversation_tree` |
| 4 | Lifecycle (index build, integrity check) | 5–10% | `session_lifecycle` |

**Expected gaps:** None within AgentMark's current set; verify that `session_serialize`'s `test→ref` scaling (2.8 MB → 28 MB) brackets our P3a=10 MB and P3b=100 MB — **P3b exceeds ref size, so this is also a shape-audit data point for Phase F.**

---

### W1 — `agent-coder` (two archetypes)

Code-generation is covered by two distinct archetypes because they exercise different kernel mixes:

- **W1-repo** — multi-file task over a real repo (lodash): heavy `file_tree_walk`, `ast_treesitter`, cross-file `diff_patch`.
- **W1-algo-{easy,med,hard}-{01..09}** — single-file algorithmic problems at three difficulty tiers: heavy `context_compaction`, `orchestration_prompt × N turns`, iterative `diff_patch`. Nine curated problems (3 per tier). See [`prompts.md`](./prompts.md) and [`fixtures/leetcode/README.md`](./fixtures/leetcode/README.md).

Each `W1-algo-*` problem runs in an isolated OpenClaw profile so per-problem measurements don't contaminate each other. The full W1 sweep is 1 (W1-repo) + 9 (W1-algo-*) = 10 sub-scenarios.

#### W1-repo predicted bottleneck kernels

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | Tree-sitter incremental parse | 18–25% | `ast_treesitter` |
| 2 | Per-turn prompt assembly × 5 turns | 15–20% | `orchestration_prompt` |
| 3 | File tree walk + hash | 10–15% | `file_tree_walk` |
| 4 | Myers diff + apply | 8–12% | `diff_patch` |
| 5 | Markdown/tool-call extraction | 5–8% | `markdown_tool_extract` |
| 6 | JSON schema validate | 3–5% | `json_schema_validate` |
| 7 | Context compaction (if compacting) | 3–8% | `context_compaction` |
| 8 | JSONL append + re-parse | 3–5% | `jsonl_transcript` |

#### W1-algo predicted kernel scaling by difficulty

| Kernel | easy | med | hard |
|---|---|---|---|
| `orchestration_prompt` (× turns) | 3× | 7× | 15× |
| `context_compaction` | ~0% | 5–10% | **20–30%** |
| `diff_patch` | few small hunks | iterative | many attempts |
| `markdown_tool_extract` | every turn | every turn | every turn |
| `json_schema_validate` | every tool call | every tool call | every tool call |
| `bpe_tokenize` | low | med | high |
| `jsonl_transcript` | 3 appends | 7 appends | 15+ appends |

**Coverage:** ~80% of non-infra CPU across both archetypes.

**Expected gaps (candidates for Phase G):**

| Gap | Why real in OpenClaw | Proposed benchmark |
|---|---|---|
| Git object read | W1-repo inspects blame / log | `git_pack_read` |
| Ripgrep-style streaming scan | W1-repo greps before AST parse | `ripgrep_stream_scan` |
| Line-range extraction / minification | Avoid full-file re-parse each turn | `line_range_slice` |
| Shell tool roundtrip (`pytest`) cost | W1-algo runs pytest every iteration | `shell_tool_roundtrip` |

---

### W2 — `web-researcher`

**Intent.** Agent fetches 5 URLs, extracts main text, summarizes each, then produces a combined brief.

**Workflow:**

1. Model proposes 5 URLs (turn)
2. Fetch each via local HTTP server backed by `fixtures/web/`
3. HTML → DOM → main-text extraction per page
4. Tokenize + window each article
5. Model summarizes each page (5 turns)
6. Model produces combined brief (turn)

**Predicted bottleneck kernels:**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | HTML tokenize + DOM walk | 25–35% | `html_dom_parse` |
| 2 | BPE tokenize on article bodies | 10–15% | `bpe_tokenize` |
| 3 | Prompt assembly × 6 turns | 10–15% | `orchestration_prompt` |
| 4 | Regex extraction (URLs, entities, links) | 8–12% | `regex_extract` |
| 5 | Chunking | 5–8% | `message_chunking` |
| 6 | SSE stream parse | 3–5% | `sse_stream_parse` |
| 7 | Markdown render output | 2–4% | `markdown_parse` |

**Covered:** ~60%.

**Expected gaps:**

| Gap | Why | Proposed |
|---|---|---|
| URL normalize (RFC 3986) | Every link | `url_normalize` |
| Robots.txt / sitemap.xml parse | Polite crawlers | `robots_sitemap_parse` |
| Readability-style main-content extraction | Distinct from raw DOM | `readability_extract` |
| Charset detection | Non-English pages | `charset_detect` |
| Content-hash dedup (simhash/minhash) | Cross-page dedup | `simhash_dedup` |

---

### W3 — `email-assistant`

**Intent.** Triage inbox of 100 Enron emails; identify top-10 by heuristic priority; draft 3 replies.

**Workflow:**

1. Iterate `fixtures/enron-100/*.eml`
2. MIME parse + body decode each
3. PII scan each body
4. Thread by `In-Reply-To` / `References`
5. Heuristic prioritize (no LLM)
6. Model classifies top 10 (turn)
7. Model drafts 3 replies (3 turns)

**Predicted bottleneck kernels:**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | **MIME parse (multipart, nested)** | 20–30% | **GAP** |
| 2 | **Quoted-printable + base64 decode** | 10–18% | **GAP** |
| 3 | PII regex scan | 12–18% | `guardrail_pii_scan` |
| 4 | HTML email DOM parse (subset) | 8–12% | `html_dom_parse` |
| 5 | Header regex (From/To/Subject/Date) | 5–8% | `regex_extract` |
| 6 | Prompt assembly × 4 turns | 5–8% | `orchestration_prompt` |
| 7 | BPE on bodies | 3–5% | `bpe_tokenize` |
| 8 | **Threading by Message-ID** | 3–6% | **GAP** (not `conversation_tree`) |
| 9 | Inline image decode | 2–4% | `image_decode` |

**Covered:** ~40%. **30–50% of CPU time is in operations AgentMark has no benchmark for** — this persona will be the strongest evidence for Phase G proposals.

**Expected gaps:**

| Gap | Proposed benchmark |
|---|---|
| MIME parsing (multipart, nested parts) | `mime_parse` |
| Quoted-printable decode | `qp_decode` |
| Base64 body decode | `base64_decode_bulk` |
| RFC 2047 encoded-word headers | `rfc2047_header_parse` |
| RFC 5322 address list parse | `address_list_parse` |
| Message-ID threading | `thread_by_message_id` |
| Reply-chain quote stripping | `quoted_reply_strip` |

---

### W4 — `video-summarizer`

**Intent.** Summarize 10 YouTube-style talks. Captions-available mode (primary) and captions-missing mode (forces ASR in gap list).

**Workflow (captions mode):**

1. Load metadata JSON per video
2. Parse VTT captions
3. Chunk transcript by time window (e.g., 90 s)
4. Model summarizes each chunk (N turns, typically 8–15 per video)
5. Model produces final summary (turn)

**Predicted bottleneck kernels (captions mode):**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | Prompt assembly (many turns) | 20–30% | `orchestration_prompt` |
| 2 | BPE tokenize transcripts | 15–20% | `bpe_tokenize` |
| 3 | Message chunking (90 s windows) | 8–12% | `message_chunking` |
| 4 | **WebVTT / SRT parse** | 8–12% | **GAP** |
| 5 | SSE stream parse | 5–10% | `sse_stream_parse` |
| 6 | JSONL append (many turns) | 5–8% | `jsonl_transcript` |
| 7 | Markdown output | 3–5% | `markdown_parse` |
| 8 | Regex (timestamp handling) | 3–5% | `regex_extract` |

**Covered (captions mode):** ~80%.

**Captions-missing mode (forces ASR) — predicted picture is radically different:**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | **Whisper ASR encoder (attention + conv)** | 40–60% | **GAP (huge)** |
| 2 | **Whisper decoder (autoregressive)** | 15–25% | **GAP** |
| 3 | **Audio decode (Opus/AAC)** | 8–15% | **GAP** |
| 4 | **FFmpeg demux / frame extract** | 5–10% | **GAP** |
| 5 | Everything from captions mode | 5–15% combined | various |

**Covered (ASR mode):** <5%. **This is AgentMark's single biggest blind spot.**

**Expected gaps:**

| Gap | Tier | Proposed |
|---|---|---|
| WebVTT / SRT parse | Micro | `webvtt_srt_parse` |
| Whisper ASR encoder | Component / Backend | `whisper_encoder` |
| Whisper ASR decoder | Component / Backend | `whisper_decoder` |
| Opus audio decode | Micro / Backend | `opus_decode` |
| AAC audio decode | Micro / Backend | `aac_decode` |
| FFmpeg-style demux | Component | `media_demux` |
| Keyframe / scene-change detect | Component | `scene_change_detect` |
| (Optional) speaker diarization | Component | `speaker_diarize` |

*Note:* AgentMark's existing `edge_voice` benchmark (FFT + keyword detection) is **not** a substitute for ASR — it's 2-3 orders of magnitude less compute and doesn't exercise transformer-style attention.

---

### W5 — `rag-query`

**Intent.** Drive the memory / embedding path to exercise RAG kernels.

**Workflow:**

1. Seed profile with 500 markdown facts in `memory/` directory
2. `openclaw --profile bench-W5 memory index` (force full reindex)
3. `openclaw --profile bench-W5 infer embedding` run × 20 queries
4. `openclaw --profile bench-W5 memory search "<query>"` × 20
5. Optional: final agent turn that issues a recall-backed response

**Predicted bottleneck kernels:**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | Embedding provider inference (Ollama `nomic-embed-text`) | 40–55% | `rag_embedding` (client-visible) |
| 2 | HNSW / vector-index build + query | 15–25% | `rag_vector_search` |
| 3 | Memory SQLite: insert + LIKE recall | 10–15% | `memory_sqlite` |
| 4 | Markdown parse of fact files | 5–8% | `markdown_parse` |
| 5 | JSON serialize of embedding cache | 3–5% | `session_serialize` (approx) |

**Covered:** ~85% of expected client-side CPU.

**Prerequisite:** `ollama pull nomic-embed-text` (or similar) and configure `agents.defaults.memorySearch.provider` — covered in Open item #5.

**Expected gaps:**

| Gap | Why | Proposed |
|---|---|---|
| Embedding cache hit/miss accounting | Dedup / staleness logic | `embedding_cache_hit` |
| Promote-scoring (memory ranking) | OpenClaw's `memory promote` algorithm | `memory_promote_rank` |

---

### W6 — `gateway-throughput`

**Intent.** Drive the WebSocket gateway under N simultaneous ws clients to exercise message routing and frame handling.

**Workflow:**

1. `openclaw --profile bench-W6 gateway run --bind loopback --auth token` (backgrounded)
2. Spawn 8 mock ws clients, each sending 10 k trivial JSON frames at controlled rate
3. Collect gateway-side profile
4. Kill gateway

**Predicted bottleneck kernels:**

| Rank | Kernel | Share | AgentMark |
|---|---|---|---|
| 1 | ws frame parse + route | 30–45% | `ws_message_routing` |
| 2 | JSON parse of frame payloads | 15–25% | `json_parse` |
| 3 | Session map lookup (auth / routing) | 10–15% | `session_lifecycle` (approx) |
| 4 | Token-auth validation | 5–10% | `crypto_aead` (approx; depends on impl) |
| 5 | Publish/subscribe dispatch (if used) | 5–10% | `agent_pubsub` |

**Covered:** ~80% — this is the only scenario that exercises `ws_message_routing` and `agent_pubsub`, which were gaps in the original catalogue.

**Expected gaps:**

| Gap | Why | Proposed |
|---|---|---|
| HMAC/JWT token verification path | OpenClaw gateway auth | `jwt_hmac_verify` |
| Backpressure / flow-control accounting | ws send queue depth | `ws_backpressure` |

---

### W7 — `recall` (write-then-recall across storage tiers)

**Intent.** Exercise the full end-to-end "write durable state in session A → fresh OpenClaw process → read and reason over that state in session B" round-trip. Every agent framework claims to support recall; AgentMark needs a scenario that *measures the CPU cost of recall* and *falsifies correctness* with a deterministic expected answer the model cannot produce from its weights alone.

**Why it's distinct.** W1/W2/W3/W4 are single-session scenarios. W5 (RAG) is read-only. Nothing in the catalogue before W7 exercises `openclaw memory {promote,search}`, session-resume via `--session-id`, or the workspace-file durability surface. These are three different storage tiers that every agent framework must pay the CPU cost of — and those costs differ.

**Three variants (share the same fixture):**

| Variant | Storage tier | Write mechanism | Read mechanism | Amortizes? |
|---|---|---|---|---|
| **W7a-workspace** | T1 — workspace files | `edit` tool writes `SLA_SUMMARY.md` | `read` tool opens `SLA_SUMMARY.md` | No — plain file I/O |
| **W7b-memory** | T2 — long-term memory | `openclaw memory promote --apply` writes `MEMORY.md` | `openclaw memory search` (sqlite-vec) returns chunk | Yes — embedding cache |
| **W7c-session** | T3 — session state | Session A ends; state auto-persisted to `~/.openclaw-<profile>/agents/<id>/sessions/<sid>.json` | Session B resumes via `--session-id <same>` | Partial — JSONL replay |

**Fixture.** `fixtures/recall/` contains a fabricated ACME internal incident SLA (`runbooks/acme-sla-v3.md`) whose per-tier response/resolution minute values (`P0: 2/30`, `P1: 4/105`, `P2: 12/197`, `P3: 45/1440`) are NOT in any public corpus. This means the Session-B expected outputs (`RESPONSE_BY=2026-04-21T09:26:00Z`, `RESOLUTION_BY=2026-04-21T12:31:00Z` for a P2 incident triaged at `09:14Z`) are falsifiable: a model answering from priors, not from state, cannot produce them with a meaningful probability.

**Workflow (W7a):**

1. **Seed:** wipe `~/.openclaw-bench-W7a-r<N>/` and `~/.openclaw/workspace-bench-W7a-r<N>/`; seed auth from default profile; provision named agent `agnt-W7a-recall` with `--model ollama/gemma4:latest` and `--workspace <shared_ws>`. Copy `runbooks/acme-sla-v3.md` into `<shared_ws>/runbooks/`.
2. **Session A:** `openclaw --profile bench-W7a agent --local --agent agnt-W7a-recall --session-id <A-id> --message "<w7a_session_a.txt>"`. Agent reads the runbook and writes `SLA_SUMMARY.md`. Process exits.
3. **Hard barrier:** `sleep 3`; nothing is left in memory; caches are OS-level only.
4. **Session B:** SAME `--profile` and `--agent` (so workspace is shared), NEW `--session-id` (so session state does NOT carry). Agent must open `SLA_SUMMARY.md` via the `read` tool to answer. `openclaw --profile bench-W7a agent --local --agent agnt-W7a-recall --session-id <B-id> --message "<w7a_session_b.txt>"`.

| | |
|---|---|
| **Canonical command** | `tools/run_w7.py --rep <N> --variant a` |
| **Model (pilot)** | `ollama/gemma4:latest` (H-NAT) |
| **Fixture** | `fixtures/recall/` + `fixtures/prompts/w7a_session_{a,b}.txt` |
| **Determinism** | Full (fixed runbook numbers, fixed incident timestamp, fixed expected output strings) |
| **Wall-time target (pilot)** | ~90–120 s (Session A ~45–55 s plugin_bootstrap + LLM; Session B ~30–40 s on warm OS cache) |

**Grading gates (all must pass for PASS):**

1. Session A stdout matches `^W7a-sessionA-DONE$`.
2. `SLA_SUMMARY.md` validates against `sla_summary_schema.json` — specifically P2 `response_minutes=12, resolution_minutes=197`.
3. Session B stdout contains `^RESPONSE_BY=2026-04-21T09:26:00Z$`.
4. Session B stdout contains `^RESOLUTION_BY=2026-04-21T12:31:00Z$`.

**Predicted CPU split — Session A (H-NAT, gemma4, Regime A):**

| Bucket | Share | Basis |
|---|---|---|
| `oc_gap__plugin_bootstrap` | 60–65 % | F07 invariant across 10 scenarios |
| `runtime__fs_io` | 14–17 % | F07 invariant |
| `node_module_resolution` | 4–6 % | F07 invariant |
| `v8_bootstrap` / GC / path_ops | 8–12 % | F07 invariant |
| tool-call loop + ollama IPC | 3–5 % | ~2 tool calls (read + edit) |

**Predicted CPU split — Session B:** same shape, possibly ~2–5 pp lower `fs_io` because runbooks aren't re-scanned; only `SLA_SUMMARY.md` is read.

**Amortization comparison (cross-variant, future):**

| Metric | W7a (T1) | W7b (T2) | W7c (T3) |
|---|---|---|---|
| Additional kernels exercised (vs. a no-recall run) | `fs_io` (2nd read) | `sqlite_vec_search`, `mini_embed` | `session_replay`, `jsonl_parse` |
| Expected recall CPU (Session B incremental) | <1 % | 3–8 % | 1–3 % |

**Falsification conditions:**

- If `SLA_SUMMARY.md` P2 numbers differ from the seeded runbook by any amount: **W7a-WRITE-FAILURE** (write-side broken).
- If Session A passes gate 1 but Session B outputs RESPONSE_BY/RESOLUTION_BY values matching the seed, but gate 1's DONE line is absent: **W7a-SENTINEL-DRIFT** (behavioral-noise-only; CPU profile still valid).
- If both sessions produce valid CPU profiles but neither emits the expected outputs: **W7a-MODEL-CAPABILITY-LIMIT** (pilot with stronger model required for behavioral validation; CPU numbers remain valid per F07 methodology).

**What this scenario falsifies for AgentMark:**

1. The claim "workspace file I/O is negligible compared to plugin_bootstrap" — if W7a-A and W7a-B have identical CPU splits within 2 pp, confirmed. If not, `fs_io` is understated.
2. The claim "session-resume is free" — W7c will either confirm (if replay is <1 %) or reveal `jsonl_parse` / `session_replay` as new kernels.
3. The claim "memory.search is a rare path" — W7b will either confirm it's negligible for small KBs or promote `sqlite_vec_search` from "future" to "measured".

---

### W8 — `codereview-triad` (multi-agent iterative code review)

**Intent.** Exercise the multi-agent orchestration path: a coder writes code, a debugger runs tests and reports failures, a reviewer either approves or requests changes, and the loop iterates until the reviewer says APPROVED or `MAX_ITERS` is hit. Each role runs as a separate OpenClaw agent with its own model, which lets us measure (a) plugin_bootstrap amortization across 3 × N_iters CLI invocations, (b) model-swap cost when each role uses a different-sized model, and (c) iteration-count as a model-quality proxy.

**Why it's distinct.** W1-algo is single-agent iterative (one agent, pytest as an oracle). W8 is **three-agent iterative** with a reviewer-as-oracle, which is the dominant pattern for production code-generation workflows and is NOT in the catalogue. It's also the first scenario where model-swap cost is on-path.

**Two variants (share all fixtures + prompts):**

| Variant | Transport | plugin_bootstrap cost | model-swap cost | Gateway amortization? |
|---|---|---|---|---|
| **W8a-cli-per-turn** | One `openclaw agent` CLI per role per iteration | paid `3 × N_iters` times | paid on every role switch | No |
| **W8b-gateway-amortized** | Single `openclaw gateway` serves all turns | paid **once** | paid on every role switch (gateway keeps models cached but swaps active model) | Yes — `gateway_amortization_ratio` metric |

**Operating modes (same variants, different models):**

| Mode | Coder | Debugger | Reviewer | Prereq | Measures |
|---|---|---|---|---|---|
| **Production (tiered)** | `ollama/qwen2.5-coder:1.5b` | `ollama/qwen2.5-coder:3b` | `ollama/qwen2.5-coder:7b` | `ollama pull qwen2.5-coder:{1.5b,3b,7b}` (~9 GB) | plugin_bootstrap amortization **+** model-swap cost |
| **Pilot (single-model)** | `ollama/gemma4:latest` | `ollama/gemma4:latest` | `ollama/gemma4:latest` | `gemma4:latest` already installed on H-NAT | plugin_bootstrap amortization **only** — all swaps are no-ops |

**Task.** Implement `normalize_identifier(s: str) -> str` per `fixtures/codereview/task/spec.md` — 5 deterministic rules, 8 hidden edge-case tests. The hidden suite includes an empty-string fallback (`""` → `"_"`), an all-underscore input (`"___"` → `"_"`), unicode-letter handling (`"π-value"` → `"value"`), and a "only-specials + whitespace" case (`"  .!?  "` → `"_"`) — all cases a 1.5B-class coder model routinely misses on first attempt, which is why iteration is forced.

**Convergence model.**

| Metric | Predicted |
|---|---|
| Tiered-production `iters_to_pass` (median) | 3 |
| Pilot single-gemma4 `iters_to_pass` (median) | unknown — pilot measures |
| `max_iters` (NONCONVERGED pathology bucket) | 6 |

**Orchestration (W8a driver pseudo-code):**

```
for iter in 1..max_iters:
  turn(coder,    prompts.coder,    model=coder_model)     # writes impl.py; runs visible tests
  turn(debugger, prompts.debugger, model=debugger_model)  # runs tests_hidden; writes BUG_REPORT.md
  turn(reviewer, prompts.reviewer, model=reviewer_model)  # reads impl.py + BUG_REPORT.md; emits VERDICT
  if reviewer.verdict == APPROVED: break
```

Each `turn()` is a fresh `openclaw agent --local --agent agnt-W8a-<role> --session-id <unique>` invocation (W8a) OR a message posted to the running gateway (W8b). All three roles share the same workspace via symlink so `impl.py`, `BUG_REPORT.md`, and `REVIEW.md` are visible across turns.

| | |
|---|---|
| **Canonical command (pilot)** | `tools/run_w8.py --rep <N> --variant a` |
| **Canonical command (tiered)** | `OC_W8_CODER_MODEL=ollama/qwen2.5-coder:1.5b OC_W8_DEBUGGER_MODEL=ollama/qwen2.5-coder:3b OC_W8_REVIEWER_MODEL=ollama/qwen2.5-coder:7b tools/run_w8.py --rep <N>` |
| **Fixture** | `fixtures/codereview/` + `fixtures/prompts/w8_{coder,debugger,reviewer}.txt` |
| **Determinism** | Partial — hidden tests + grader are fully deterministic; `iters_to_pass` is model-stochastic. Model temperature/seed not currently exposed by the CLI. |
| **Wall-time target (W8a pilot, 3 iters)** | 3 iters × 3 roles × (~45 s plugin_bootstrap + ~15 s LLM) ≈ **8–10 minutes** |

**Grading gates (all must pass for PASS):**

1. Final reviewer turn stdout contains `VERDICT=APPROVED`.
2. `fixtures/codereview/expected/grade.py impl.py` reports `ok=True` (8/8 hidden + 200/200 fuzz + ≤15 LoC + no eval/exec/compile).
3. `iters_to_pass ≤ max_iters` (6).

**Predicted CPU split — W8a, 3-iter run, pilot single-model (H-NAT, gemma4, Regime A):**

Per turn (identical shape to W1-algo from F07):

| Bucket | Share per turn | Comment |
|---|---|---|
| `oc_gap__plugin_bootstrap` | 60–64 % | paid every turn |
| `runtime__fs_io` | 14–17 % | reads impl.py + tests + BUG_REPORT.md |
| `node_module_resolution` + `v8_bootstrap` | 8–12 % | |
| tool-call loop + IPC | 3–6 % | |

**Aggregate across 9 turns:** plugin_bootstrap dominates at 60 %+ of the whole wall-clock CPU (this is the W8a thesis — it **shows** how much plugin_bootstrap costs when amortization is lost).

**Predicted CPU split — W8b, same 3 iters, tiered-production (future):**

| Bucket | Share | Comment |
|---|---|---|
| `oc_gap__plugin_bootstrap` | **3–8 %** (paid once) | amortization-ratio ≈ 8× |
| `model_swap_cost` (new kernel candidate) | 8–15 % | unload/load each swap |
| `runtime__fs_io` + `node_module_resolution` + `v8_bootstrap` | 10–15 % | warm-cache |
| tool-call loop + IPC | 8–15 % | |
| actual LLM wait / Ollama IPC | **balance: 50–60 %** | first scenario where LLM time dominates |

**New derived metrics:**

| Metric | Definition | Expected |
|---|---|---|
| `gateway_amortization_ratio` | `W8a.plugin_bootstrap_s / W8b.plugin_bootstrap_s` | ≥ 6 (target: 8 for 3-iter) |
| `model_swap_cost_per_swap_s` | `(W8b.plugin_bootstrap + W8b.llm_wait − baseline_single_model) / (3 × N_iters − 1)` | 0.5–2 s on H-NAT Metal |
| `iters_to_pass` | loop count to first APPROVED | 2–4 for tiered; ? for pilot |

**What this scenario falsifies for AgentMark:**

1. The claim "plugin_bootstrap is the dominant bottleneck" is **only true in CLI-per-turn mode**. W8b will quantify the cap (how low can plugin_bootstrap go with a gateway?).
2. The claim "model-swap is free in Ollama" (implicit today) — W8b tiered will measure `model_swap_cost` as a first-class kernel, currently absent from the map.
3. The claim "iteration count is model-size-bounded" — tiered vs. pilot comparison quantifies it.

**Known risks / limitations:**

| Risk | Impact | Mitigation |
|---|---|---|
| gemma4 produces malformed tool calls for complex prompts | Pilot gates fail, but CPU profile still valid (per F07 methodology). | Document as MODEL-CAPABILITY-LIMIT; behavioral validation requires tiered production run. |
| qwen2.5-coder 1.5B never converges within 6 iters | `iters_to_pass=NONCONVERGED` | Classify as a pathology bucket; re-run with 3B as coder. |
| Model-swap behavior is Ollama-specific | `model_swap_cost` is not portable to vLLM/llama.cpp | Note in benchmark-map.json `conditional_on: ollama` |

---

### B1 / B2 / B3 — backend (`llama-server`) track

Profile `llama-server` directly (perf / QEMU TCG plugin / Linux perf in guest) under controlled prompts.

| # | Config | Targets |
|---|---|---|
| B1 | `prompt=4096 tok, max_tokens=8` (prefill-heavy) | `q4_gemm_prefill`, `causal_attention` (prefill branch), `rmsnorm_rope`, `kv_cache_ops` (write) |
| B2 | `prompt=64 tok, max_tokens=512` (decode-heavy) | `q4_gemv`, `causal_attention` (decode branch), `kv_cache_ops` (read), `vocab_sampling` |
| B3 | `prompt=1024 tok, max_tokens=256` (balanced) | Combined |

Model: the existing `qwen2.5-0.5b-q4.gguf`. If MoE coverage is needed later, add a Qwen3-MoE run for `moe_routing`.

**Predicted shares are model-dependent;** we simply want each kernel to be the dominant contributor in at least one B-run.

---

### E1 — `agentmark-run-all`

Phase H correlation check: run `python3 agentmark.py run-all --size test --skip-integrity --report ...` on H-NAT and H-QEMU. Use the AgentMark Score delta as the predictor to correlate against measured W1–W4 wall-time deltas.

---

## Run matrix

| Dimension | Values | Count |
|---|---|---|
| Scenarios | P1, P2a, P2b, **W1-lite**, **W1-gateway**, P3a, P3b, **W1-repo**, **W1-algo × 9**, W2, W3, W4(captions), W4(asr), W5, W6, **W7a**, **W7b** (planned), **W7c** (planned), **W8a** (CLI-per-turn), **W8b** (gateway; planned), B1, B2, B3, E1 | **32** |
| Platforms | H-NAT, H-QEMU | 2 |
| Modes | mock, live (personas only; P and B are single-mode) | 1–2 per scenario |
| Repetitions | 5 per cell (robust median) | 5 |

Estimated cells: ~280 runs. H-NAT ~seconds/minutes each; H-QEMU minutes–tens of minutes each (hard algo problems up to ~30 min on QEMU). **Full sweep on H-QEMU is a multi-day batch job; H-NAT sweep is ~1 day.**

## Canonical commands per scenario

Every OpenClaw scenario uses a clean isolated profile (`--profile bench-<name>`) so runs don't pollute the default user config.

| # | Canonical invocation (H-NAT) |
|---|---|
| P1 | `rm -rf ~/.openclaw-bench-P1-r<N> && <seed auth-profiles.json> && openclaw --profile bench-P1-r<N> infer model run --local --model ollama/gemma4:latest --prompt "Reply with the single word ok and nothing else."` — one fresh profile per rep; auth is copied from the default profile's `auth-profiles.json`. See `tools/run_scenario.py` (`_wipe_bench_profile`). |
| P2a | `openclaw --profile bench-P2a-r<N> infer model run --local --model ollama/gemma4:latest --prompt "<tight 1-token prompt with sentinel>"` — same per-rep-wipe + auth-seed regime. |
| P2b | `openclaw --profile bench-P2b-r<N> infer model run --local --model ollama/gemma4:latest --prompt "<500-word prompt ending in sentinel>"` — same per-rep-wipe + auth-seed regime. |
| W1-lite | `openclaw --profile bench-W1-lite infer model run --local --model ollama/gemma4:latest --prompt "<per-rep 4-char marker + sentinel>"` — fixed profile across reps; harness wipes ONLY at rep-0. Amortization-pilot variant of P2a. |
| W1-gateway | **Server (long-running, bg):** `NODE_OPTIONS="--cpu-prof --cpu-prof-dir=<out/gateway-profile>" openclaw --profile bench-GW gateway run --bind loopback --auth none --compact --allow-unconfigured`. **Client (×5 seq):** `openclaw --profile bench-GW infer model run --gateway --model ollama/gemma4:latest --prompt "<per-rep 4-char marker + sentinel>"`. Wipe bench-GW once before starting the gateway; no wipes between client reps. Gracefully SIGTERM the gateway after rep-4 to flush its cpuprofile. Reproducer: [`tools/gateway_pilot.py`](./tools/gateway_pilot.py). |
| P3a/b | `openclaw --profile bench-P3 sessions --store fixtures/sessions/p{50,99}.json --json > /dev/null` |
| W1-repo | `openclaw --profile bench-W1-repo agent --local --session-id w1-repo-$(date +%s) --message "<lodash-task>"` |
| W1-algo-* | For each `<tier>-<NN>`: copy `fixtures/leetcode/<NN>-<slug>/` to workspace; `openclaw --profile bench-W1-algo-<tier>-<NN> agent --local --session-id w1-algo-<tier>-<NN>-$(date +%s) --message "<prompt>"`; harness re-runs `pytest workspace/test_solution.py -q` to classify `solved/unsolved` |
| W2 | Same as W1 with web-research task + local HTTP server serving `fixtures/web/` |
| W3 | Same as W1 with email-triage task + `fixtures/enron-100/` mounted as workspace |
| W4 | Captions: agent task with `fixtures/videos/*.vtt`. ASR: `openclaw --profile bench-W4asr infer audio --model ollama/whisper-* <audio>` (or equivalent; TBD based on `openclaw infer audio --help`) |
| W5 | `openclaw --profile bench-W5 memory index` then `openclaw --profile bench-W5 memory search "<q>"` ×N; embedding via `openclaw --profile bench-W5 infer embedding` |
| W6 | `openclaw --profile bench-W6 gateway run` (bg) + N ws clients + capture gateway profile |
| B1–B3 | `llama-server -m <model> -c <ctx> --host 127.0.0.1 --port 8080` (in guest for H-QEMU; native for H-NAT) + direct curl load |
| E1 | `cd AgentMark && python3 agentmark.py run-all --size test --skip-integrity --report ...` |

All agent/infer runs are wrapped by [`tools/profile_oc.py`](./tools/profile_oc.py) (Phase C harness, complete) to inject `NODE_OPTIONS=--cpu-prof ...` and capture wall/user/sys CPU + max RSS. CPU profiles are parsed by [`tools/analyze_oc.py`](./tools/analyze_oc.py) and classified against [`tools/patterns.json`](./tools/patterns.json). Scenario orchestration (clean-profile wipe, auth-profile seeding, fixture copy, success-signature match) lives in [`tools/run_scenario.py`](./tools/run_scenario.py).

## Prompt catalogue

The exact user message, `max_tokens`, success signature, and sentinel for each scenario is in [`prompts.md`](./prompts.md). Prompts are pinned to a specific model digest and re-validated against a ≥95% success-signature rate before each benchmark sweep.

## Success criteria

| Phase | Pass if |
|---|---|
| D Coverage | ≥90% of non-infra CPU across primitives + agent-coder is covered by AgentMark |
| D Coverage (personas) | per-persona coverage reaches the predicted % above ±10 pp |
| E Weights | Declared vs observed weight agree within 2× for every covered benchmark |
| F Shape | Every covered benchmark's `ref` size ≥ observed P99 size in corresponding persona |
| H Prediction | Rank correlation (Spearman) between AgentMark Score delta and persona wall-time delta ≥ 0.8 |

## Open items

1. ✅ **Agent mode driver confirmed**: `openclaw --profile <name> agent --local --session-id <id> --message "..."`. H-NAT smoke test with `gemma4` completed in 38.5 s wall / 29 s user CPU.
2. **Session preload** — partial: `openclaw sessions --store <path>` accepts an explicit session store path; full preload semantics still to verify. Workaround: construct sessions by scripted turns into a profile, then snapshot that profile as the P3 fixture.
3. **PII scanning** — `guardrail_pii_scan` defaults in OpenClaw unknown; to verify via `openclaw config get security.guardrails.pii` once that path is mapped. If opt-in we enable it explicitly for W3.
4. **Traffic capture** — **`openclaw proxy run <cmd>` captures traffic directly**; use this to record per-scenario SSE streams. Mock replayer still needed for playback but its input is free.
5. **Embedding provider for W5** — memory search is enabled by default but no embedding provider is ready. Need to wire up an Ollama embedding model (e.g. `nomic-embed-text` via `ollama pull`) and configure `agents.defaults.memorySearch.provider` before W5 runs.
6. **Sandbox substrate mismatch** — OpenClaw sandbox is Docker/Podman; AgentMark's `tool_wasm_sandbox` targets WASM. Phase F should flag this; Phase G proposes `tool_docker_sandbox` (below).

---

## Measured: N-track (Node.js runtime stress) — see F05

New scenario family added post-F04 to isolate Node.js runtime costs from
OpenClaw-authored costs. Six scenarios, 5 reps each, all on H-NAT:

| ID  | Scenario          | Wall (n=5) | Key measurement | What it proves |
|-----|---|---|---|---|
| N1a | `node -e exit(0)`  | 84 ms   | V8 bootstrap = 49 ms (83 % of CPU) | Node cold-start floor ~ 50 ms |
| N1b | node + jiti import | 136 ms  | jiti adds +23 ms module resolution | jiti-on-import is cheap |
| N1c | `openclaw --version` | 184 ms | 57 % fs_io + module_resolution | CLI banner without plugin manifest |
| N2  | WS echo, burst, conc=16 | 2.5 s | **13 588 msg/s**; eloop lag p99 < 10 ms | event loop is not the gateway bottleneck **on regime A** (H-NAT = Apple Silicon + Ollama/Metal, ~50–100 ms/tok); becomes first-order on regime C (datacenter GPU or spec-decoded, ~1–5 ms/tok). See F05 §2 and §9 |
| N3  | cold require × 2 000 files | 1.24 s | module_resolution 823 ms (**42 % of active**) | this **is** the AgentMark-addressable PB |
| N4  | GC pressure p99 (100 MB) | 349 ms | GC = **53 % of active** | P3b GC cost well-characterised |
| N5  | spawn storm (50 procs) | 526 ms | ~1 ms/spawn | spawn is negligible on **regime A** (H-NAT tool-call turn-around ~500 ms–2 s); flips to 10–50 % of turn-around on regime C (~5–20 ms turn-around on H100/A100 or spec-decoded). See F05 §5 and §9 |
| N6  | async fanout, N=50 | 194 ms | < 1 ms per fetch | web-research HTTP overhead is negligible |

See [`F05-node-stress.md`](./findings/F05-node-stress.md) for per-scenario
analysis and the two-kernel proposal (`cold-module-graph` from N3,
`gc-pressure` from N4), plus the two **conditional** Tier-1 kernels
(`event_loop_latency` id 35, `subprocess_spawn_cost` id 36 in
`benchmark-map.json`) gated on a `gpu-backend` scoring profile.

Scenario sources: [`scenarios/N/`](./scenarios/N/).

## Measured: persona coverage — see F06

55 persona runs across:

| family          | runs | PB / active CPU | notes |
|---|---|---|---|
| W1-algo-sweep (9 problems × 3 reps) | 27 | 63.8 % ± 0.6 pp | solve rate 3/27 (rep-0 only; see F06 § 1.1) |
| W1-repo (lodash)      | 1 | 64.2 % | REPORT.md artifact produced |
| W2 web-researcher     | 1 | 64.3 % | agent failed: rejects `file://` URLs |
| W3 email-triage       | 1 | 64.4 % | agent failed: no tool call committed |
| W4-captions           | 1 | 63.8 % | SUMMARIES.md artifact produced |
| W5 index (500 facts)  | 3 | 59.4 % | embedding via nomic-embed-text |
| W5 query (20 batch)   | 3 | 60.2 % | 335 s/batch = 16.8 s/query |
| W6 gateway thruput    | 12 | n/a (gateway) | peak 15 658 msg/s @ conc=64 |
| P3-p50 / P3-p99       | 3+3 | 62.2 % avg | **P3b does NOT stress session-load** (lazy read, see F06 § 7) |

**Aggregate: `plugin_bootstrap` = 62 % ± 2.2 pp of active CPU across all 41
non-gateway persona runs**, confirming and tightening F04's single-scenario
finding.

## Summary: gap candidate list (all personas combined)

Pre-measurement predictions — final list **now measurement-informed** (F05/F06).

### New top-priority additions (measurement-driven)

| # | Proposed benchmark | Tier | Measured coverage | Source finding |
|---|---|---|---|---|
| 0a | **`cold-module-graph`** | Tier-1 | closes ≥ 20 pp of `plugin_bootstrap` bucket | F05 (N3) |
| 0b | **`gc-pressure` (heap-class)** | Tier-2 | closes 30–50 pp of GC bucket at p99 | F05 (N4) |

These two kernels are portable Node.js benchmarks (no OpenClaw dependency) and
together would take AgentMark coverage from ~6 % of OpenClaw active CPU today
to ~75 %.

### Original pre-measurement predictions (retained)

| # | Proposed benchmark | Tier | Source persona |
|---|---|---|---|
| 1 | `mime_parse` | Micro | W3 |
| 2 | `qp_decode` | Micro | W3 |
| 3 | `base64_decode_bulk` | Micro | W3 |
| 4 | `rfc2047_header_parse` | Micro | W3 |
| 5 | `address_list_parse` | Micro | W3 |
| 6 | `thread_by_message_id` | Component | W3 |
| 7 | `quoted_reply_strip` | Micro | W3 |
| 8 | `url_normalize` | Micro | W2 |
| 9 | `robots_sitemap_parse` | Micro | W2 |
| 10 | `readability_extract` | Component | W2 |
| 11 | `charset_detect` | Micro | W2 |
| 12 | `simhash_dedup` | Micro | W2 |
| 13 | `webvtt_srt_parse` | Micro | W4 |
| 14 | `whisper_encoder` | Component/Backend | W4 |
| 15 | `whisper_decoder` | Component/Backend | W4 |
| 16 | `opus_decode` | Micro/Backend | W4 |
| 17 | `aac_decode` | Micro/Backend | W4 |
| 18 | `media_demux` | Component | W4 |
| 19 | `scene_change_detect` | Component | W4 |
| 20 | `speaker_diarize` (optional) | Component | W4 |
| 21 | `git_pack_read` | Component | W1 |
| 22 | `ripgrep_stream_scan` | Micro | W1 |
| 23 | `line_range_slice` | Micro | W1 |
| 24 | `tool_docker_sandbox` | Component | W1/W3 — OpenClaw substrate is Docker not WASM |
| 25 | `jwt_hmac_verify` | Micro | W6 — gateway auth path |
| 26 | `ws_backpressure` | Component | W6 — send-queue flow control |
| 27 | `embedding_cache_hit` | Micro | W5 — recall dedup |
| 28 | `memory_promote_rank` | Component | W5 — memory scoring algorithm |

**28 gap candidates.** If Phase D–F validate even half of these with real measurements, AgentMark's scope grows from ~53 to ~65 benchmarks — a substantial expansion of its agentic workload coverage, especially into messaging and multimodal domains.
