# F04 — Phase-2 consolidated: amortization plateau, response-length scaling, variance bars, and persona pilot

**Date:** 2026-04-17
**Platform:** H-NAT (macOS, M-series, Ollama 0.5.x, gemma4:latest)
**Inputs:** five experiments queued back-to-back during the same session
**Status:** primitives layer fully characterized; first persona scenario (W1-algo-easy-01) measured at n = 3, success rate 3/3 (see § 5)

This finding bundles five sub-experiments that finish off the amortization story
opened by F02 / F03 and start the persona-layer story. Together they let us draw a
single line under "what is the per-process startup tax of the OpenClaw client and
how does it scale", and they are the last primitives-layer measurements needed
before persona scenarios become the dominant work.

## TL;DR

| sub-experiment | finding (steady state) | σ |
|---|---|---|
| **h14a** W1-gateway × 15 reps, short prompts | `plugin_bootstrap` per Node process = **1282 ms**; `user_cpu` = **5.98 s**; `wall` = **14.0 s** | 0.6 % / 2.7 % / 27 % |
| **h14b** decompose residual client `plugin_bootstrap` | **98.8 %** of the 2.5 s gateway-client residual is **jiti alone** (`normalizeAliases` + `createJiti`); OpenClaw-authored code contributes < 30 ms | n/a |
| **h14c** P2b-gateway × 5 reps, ~600-token responses | `plugin_bootstrap`/proc = **1252 ms**; `user_cpu` = **6.92 s**; `wall` = **26.4 s** | 0.4 % / 1.3 % / 6 % |
| **h9** P2a-local × 5 reps (variance bars on F01) | `plugin_bootstrap`/proc = **9002 ms**; `user_cpu` = **34.76 s**; `wall` = **48.4 s** | 0.2 % / 1.1 % / 3.6 % |
| **Option A** W1-algo-easy-01 × 3 reps (first persona) | **3/3 solved**; `user_cpu` = **36.6 s**; PB = **18.3 s (65 % of active CPU)**; warm `wall` = **42.8 s** | PB 1.0 % / CPU 3.2 % |
| **s9 / s10** infrastructure | embeddings: `ollama/nomic-embed-text` configured; W4-ASR: **no local provider in OpenClaw — blocked** | n/a |

Four new actionable conclusions:

1. **F01's "primitives CPU is constant" claim now has tight variance bars.** P2a-local
   user-CPU is 34.76 s ± 0.38 s (1.1 %) across five reps. Plugin_bootstrap per
   process is 9002 ms ± 21 ms (0.2 %). The previously reported single-rep numbers
   were not flukes; the cost is genuinely a stable per-process-spawn floor.

2. **The gateway-mode residual client cost is a single third-party library.** 98.8 %
   of the 2.5 s residual after F03 is `@mariozechner/jiti`'s alias normalization
   (`normalizeAliases` 84 % + `createJiti` 11 %). OpenClaw's own plugin-manifest /
   sdk-alias / discovery code contributes < 1.2 % of the residual. **The biggest
   remaining client-side win is bundling the CLI client with esbuild/rollup so
   jiti runs at build time rather than per-spawn.** This is one library swap, not
   an architectural change.

3. **`plugin_bootstrap` is response-length independent.** h14c (long prompts,
   ~600 tokens out) shows the same ~1.25 s/proc bootstrap as h14a (short
   prompts, 4 chars out). Wall and user-CPU scale with response size; bootstrap
   does not. This is the expected behaviour but it's now confirmed empirically:
   the bootstrap cost does not amortize against response work.

4. **The dominance of `plugin_bootstrap` survives the jump from primitives
   to persona.** On W1-algo-easy-01 (n = 3, 3/3 solved), `plugin_bootstrap`
   is **65.4 % ± 1.1 pp of active CPU** — higher, not lower, than in primitives.
   AgentMark-targeted kernels (orchestration, markdown parse, embedding,
   regex extract, schema validate, provider roundtrip) sum to **< 9 % of
   active CPU**. This is the first end-to-end confirmation that AgentMark's
   current kernel selection does not cover the majority of active CPU in a
   real agentic scenario. See § 5 and `F04-appendix-W1-algo-easy-01.md` for
   the full breakdown.

## 1. h14a — W1-gateway extended to 15 reps (amortization plateau)

The F03 W1-gateway pilot used 5 reps, leaving open whether the per-call cost was
still amortizing past rep-4 or had plateaued. h14a re-ran it with 15 reps and
the same fixed gateway daemon.

**Per-rep result (steady-state reps 1–14, n = 14):**

| Metric                  | Mean      | σ (pop) | σ as % of mean |
|---|---|---|---|
| `wall`                  | 14.03 s   | 3.73 s   | 27 %  |
| `user_cpu`              | 5.98 s    | 0.16 s   | 2.7 % |
| `plugin_bootstrap`/proc | 1281.7 ms | 7.7 ms   | 0.6 % |
| `# Node processes/call` | 6 (exact) | 0        | 0 %   |

By tertile (no warmup tail visible past rep 1):

| Reps     | mean PB/proc |
|---|---|
| 1–4      | 1285 ms |
| 5–9      | 1282 ms |
| 10–14    | 1279 ms |

**Conclusion.** The gateway-mode client `plugin_bootstrap` is a hard
per-process-spawn floor at ~1.28 s/proc. There is no further amortization beyond
the very first call. Wall variance is high (±27 %) but it lives entirely in
Ollama-side idle time — `user_cpu` is steady to 2.7 %, and the bootstrap cost
itself is steady to 0.6 %.

> **Methodological note.** h14a recorded 6 cpuprofiles per client call versus
> F03's 2. This is because the harness now also captures cpuprofiles from
> grandchild Node processes spawned by `openclaw infer model run --gateway`
> (the parent CLI + spawned helper + 4 worker shims). Per-process numbers
> agree with F03 (1282 ms vs 1247 ms; ~3 % drift, well inside session-to-session
> noise on a non-quiescent host).

## 2. h14b — decompose the residual 2.5 s client `plugin_bootstrap`

F03 observed that even in gateway mode, every client call still pays ~2.5 s of
per-process `plugin_bootstrap`. h14b parses the existing F03 cpuprofiles to
attribute that 2.5 s to source modules and individual functions.

**By source module** (sum across both client cpuprofiles, F03 rep-04):

| Source                                | Self-time | Share |
|---|---|---|
| `openclaw/node_modules/jiti/dist/jiti.cjs` | 2 464 ms  | **98.8 %** |
| `openclaw/dist/openclaw-root-*`            |    15 ms  |  0.6 % |
| `openclaw/dist/sdk-alias-*`                |     7 ms  |  0.3 % |
| `openclaw/dist/manifest-*`                 |     6 ms  |  0.2 % |
| `openclaw/dist/discovery-*` + others       |     2 ms  |  0.1 % |

**By individual function** (top 5):

| Function                | URL                        | Self-time | Share |
|---|---|---|---|
| `normalizeAliases`      | `jiti/dist/jiti.cjs`       | 2 098 ms  | **84.1 %** |
| `createJiti`            | `jiti/dist/jiti.cjs`       |   271 ms  | 10.9 % |
| `(anonymous)`           | `jiti/dist/jiti.cjs`       |    54 ms  |  2.2 % |
| `parsePackageName`      | `openclaw-root-*`          |    12 ms  |  0.5 % |
| `__webpack_require__`   | `@mariozechner/jiti/babel` |    11 ms  |  0.5 % |

**Implication.** The residual client cost is essentially **one third-party
library doing TS-on-demand alias normalization at runtime**. None of OpenClaw's
own startup code is on the critical path in gateway mode — that work has all
been amortized into the gateway daemon by F03's redesign.

The natural next move is to take `@mariozechner/jiti` out of the runtime client
path entirely:

- **Bundle the gateway-client code with esbuild or rollup** so all aliases are
  resolved at build time and `normalizeAliases` does not run.
- This is a one-library packaging change, not an architectural one — the
  gateway protocol stays identical.
- Predicted client-side `plugin_bootstrap` after this change: **< 50 ms/proc**
  (essentially just Node V8 init + the dozen lines of websocket-client code).

## 3. h14c — P2b-gateway × 5 reps (response-length scaling)

P2b uses a long-form prompt (~500-word brief, expecting a ~600-token response)
to test_solution whether bootstrap cost grows with response work.

**Per-rep result (steady-state reps 1–4, n = 4):**

| Metric                  | h14a (short) | h14c (long) | Δ |
|---|---|---|---|
| `wall` (s)              | 14.03        | 26.36       | +12.3 s (Ollama generation time) |
| `user_cpu` (s)          | 5.98         | 6.92        | +0.94 s (CPU to stream / parse the bigger response) |
| `plugin_bootstrap`/proc | 1282 ms      | 1252 ms     | -30 ms (within noise) |
| `# Node processes/call` | 6            | 2           | -4 (different code path) |

**Conclusion.**
1. `plugin_bootstrap` per process is **response-length independent**. This is
   the expected behaviour and it's now confirmed: the bootstrap is paid before
   the model is even contacted, so longer responses do not amortize it.
2. Wall and user_cpu scale with response, but only modestly: a 30× larger
   response adds 12.3 s of wall (almost entirely Ollama-side generation) and
   only 0.94 s of client CPU.
3. The drop from 6 to 2 captured cpuprofiles per call between h14a and h14c is
   real and reproducible across reps (σ = 0). It indicates that the
   short-prompt code path spawns more helper processes than the long-prompt
   path. Cause is not yet known; tracking as **F04-followup-1**.

## 4. h9 — P2a × 5 reps (variance bars on F01)

F01 reported P2a-local primitives based on a small number of reps. h9 re-runs
P2a-local five times to put real variance bars on the F01 numbers.

**Per-rep result (steady-state reps 1–4, n = 4):**

| Metric                  | Mean       | σ (pop)  | σ as %  | F01 (single-rep, ref.) |
|---|---|---|---|---|
| `wall` (s)              | 48.40      | 1.76     | 3.6 %   | ~46 s |
| `user_cpu` (s)          | 34.76      | 0.38     | 1.1 %   | ~33 s |
| `plugin_bootstrap`/proc | 9 002 ms   | 21 ms    | 0.2 %   | ~8.7 s |
| `module_resolution`     | 1 032 ms   | 31 ms    | 3.0 %   | — |
| `path_ops`              | 954 ms     | 49 ms    | 5.1 %   | — |
| `runtime__fs_io`        | 4 096 ms   | 76 ms    | 1.9 %   | — |

**Conclusion.** F01's claim that "primitives CPU is constant" is **strengthened,
not weakened**: across 5 reps,

- user CPU varies by 1.1 % (i.e. it's a constant for engineering purposes),
- `plugin_bootstrap` varies by 0.2 % (i.e. it is essentially deterministic),
- module_resolution / path_ops / fs_io all stay below 5 % σ.

The wall-time σ of 3.6 % is also tighter than expected for a system bound on
a third-party LLM service. This validates F01 as a real measurement, not an
artifact of a single lucky rep.

**Local vs gateway client comparison.** Same metric, two transports:

| Transport         | `plugin_bootstrap` per Node process |
|---|---|
| `--local`  (h9)   | **9 002 ms** |
| `--gateway` (h14a)| **1 282 ms** |

Gateway-mode client is **7.0× cheaper** in bootstrap, because it doesn't need
to load the orchestration/provider/SDK stack — just the WS client. This is
the same direction F03 reported, with a wider data base.

## 5. Option A (W1-algo-easy-01) — first persona pilot (n = 3, 3/3 solved)

Pilot of the simplest persona scenario: have the agent solve `01-two-sum`
using shell + edit tools, validated by `pytest`.

### Setup

- Workspace seeded at `/tmp/agentmark-w1-algo-easy-01/workspace/` with all
  four leetcode files (`README.md`, `solution.py` stub, `test_solution.py`,
  `expected_pass_count`).
- Agent profile `bench-W1-algo-easy-01` created with
  `agents add --model ollama/gemma4:latest --workspace /tmp/agentmark-...
  w1algo`, with `auth-profiles.json` seeded from the main `~/.openclaw`
  profile so that the `ollama:default` credential is inherited.
- Run launched via `tools/profile_oc.py` with the canonical W1-algo prompt.

### Per-rep results

| Rep | wall    | user_cpu | classification | independent `pytest` | overall |
|---|---|---|---|---|---|
| 0 (cold)  | 79.9 s | 38.1 s | valid | 8 / 8 | **valid + solved** |
| 1 (warm)  | 40.5 s | 35.3 s | valid | 8 / 8 | **valid + solved** |
| 2 (warm)  | 45.1 s | 36.5 s | valid | 8 / 8 | **valid + solved** |

**Success rate: 3 / 3.** `ollama/gemma4:latest` reliably produces the canonical
O(n) hashmap two-sum solution on the first attempt.

### Kernel breakdown (mean of 3 reps)

| Bucket                                       | Self-time | % of active |
|---|---|---|
| `oc_gap__plugin_bootstrap`                   | 18 258 ms | **65.4 %**  |
| `runtime__fs_io`                             |  4 477 ms | 15.7 %      |
| `json_parse`                                 |  1 778 ms |  6.4 %      |
| `oc_gap__module_resolution`                  |  1 281 ms |  4.6 %      |
| `oc_gap__path_ops`                           |  1 069 ms |  3.7 %      |
| `runtime__gc`                                |    664 ms |  2.3 %      |
| `json_schema_validate`                       |    441 ms |  1.5 %      |
| AgentMark-targeted kernels *combined*        |  **2 491 ms** | **8.7 %** |
| `oc_gap__*` combined (bootstrap + module + path) | **20 608 ms** | **73.7 %** |

(Full per-kernel table in `F04-appendix-W1-algo-easy-01.md`.)

### Variance

| Metric                         | mean   | σ (pop) | σ %    |
|---|---|---|---|
| `user_cpu`                     | 36.6 s | 1.2 s   | 3.2 %  |
| `plugin_bootstrap` total       | 18 258 ms | 180 ms  | 1.0 %  |
| `plugin_bootstrap` % of active | 65.4 %    | 1.1 pp  | 1.7 %  |
| `json_parse`                   | 1 778 ms  | 49 ms   | 2.7 %  |
| `wall` (warm only, n=2)        | 42.8 s    | 2.3 s   | 5.4 %  |

All persona-layer CPU variance is at or below the tightness of the primitives-
layer variance in h9. This is tight enough to detect a 5-10 % regression at
3 reps.

### Methodological notes worth recording

- **The agent's shell tool does not see the verification venv's `pytest`.**
  `gemma4` called `pytest workspace/test_solution.py -q` from its shell
  tool, got `pytest: command not found`, and then declared DONE. It shipped
  a correct solution but did not self-verify. The harness's post-run
  `pytest_verify.log` (using an explicit
  `/tmp/agentmark-validate/.venv/bin/python -m pytest`) is what converts the
  run from `valid` to `valid + solved`. This is a real gap: W1-algo scenarios
  need either (a) the harness to pre-provision `pytest` into the agent's
  PATH, or (b) the agent to be told in its prompt to run validation via
  `python -m pytest` rather than `pytest`.
- **Warm vs cold gap is large in wall (40 s vs 80 s) but small in CPU
  (35 s vs 38 s, +8 %).** The cold run pays a ~40 s one-time tax waiting for
  Ollama to mmap `gemma4` into memory; CPU is nearly invariant.

## 6. Infrastructure: s9 (W5 unblocked) and s10 (W4-ASR blocked)

- **s9.** `ollama pull nomic-embed-text` completed; `openclaw infer embedding
  providers` confirms the `ollama / nomic-embed-text` provider is
  `configured: true` and ready. **W5 (RAG / embedding) scenario is no longer
  blocked on model availability** — the only remaining work is a fixture index
  corpus.
- **s10.** `openclaw infer audio providers` lists Deepgram, Google, Groq,
  Mistral, OpenAI — **all cloud-only**. There is no local Whisper/whisper.cpp
  provider in OpenClaw 2026.4.15. **W4-ASR cannot run on H-NAT under the
  air-gapped policy** without either (a) supplying cloud API credentials or
  (b) adding a `whisper.cpp` provider to OpenClaw. This is now a documented
  upstream blocker, not a verification-side gap.

## What this changes for the verification plan

1. The **primitives layer is done.** F01 / F02 / F03 / h14a / h14b / h14c / h9
   together constitute a complete characterization: the cost is per-process-spawn,
   it is dominated by jiti, it is response-length independent, and it has tight
   variance bars. No further primitives-layer measurements are warranted before
   persona work.
2. **The persona layer looks the same as the primitives layer, only more so.**
   Option A's 3-rep persona measurement shows `plugin_bootstrap` at **65 %
   of active CPU**, *higher* than primitives' 40-60 % share. AgentMark's
   current kernels cover < 9 % of active CPU on this scenario. This is the
   central falsified prediction: we expected the persona layer to overshadow
   bootstrap; instead it amplified its dominance. The right read is that
   **AgentMark needs a `plugin_bootstrap` / `jiti_cold_start` / `module_graph_load`
   kernel** before it can claim to represent OpenClaw's CPU shape. The
   gap-candidate scaffolds in `scaffolds/gap-candidates/` are the concrete
   next step.
3. **Bundling the gateway client** is the next single-engineering-task win
   (~30× client CPU reduction). This belongs in OpenClaw, not the verification
   harness, but it would shift the persona-layer CPU profile substantially
   and is worth re-measuring against after it lands.
4. **Persona-layer measurements are tractable and reproducible.** σ on persona
   CPU is 3.2 % at n = 3, same order as primitives. The next scenarios to
   measure — W1-repo, W2, W3, W5 — are all similarly feasible. (W4-ASR is
   upstream-blocked on local transcription provider availability.)

## Inputs / replay

| Sub-experiment | Script                            | Run dir                              |
|---|---|---|
| h14a           | `tools/gateway_pilot.py --reps 15` | `runs/W1-gateway/`                   |
| h14b           | inline (analyzes F03 cpuprofiles)  | `runs/W1-gateway-f03-5rep/`          |
| h14c           | `tools/gateway_pilot.py --reps 5 --prompt-shape long --scenario-name P2b-gateway` | `runs/P2b-gateway/` |
| h9             | inline `profile_oc.py` × 5 reps    | `runs/P2a-h9/H-NAT/live/rep-{00..04}/` |
| Option A       | `bash /tmp/w1algo_run.sh` + `/tmp/w1algo_reps.sh` (reps 1-2) | `runs/W1-algo-easy-01/H-NAT/live/rep-{00,01,02}/` |

Per-experiment summaries machine-readable at:

- `runs/W1-gateway/h14a_summary.json`
- `runs/_h14c_h9_summary.json`
- `runs/W1-algo-easy-01/W1-algo-easy-01_summary.json` (per-rep + 3-rep stats)
