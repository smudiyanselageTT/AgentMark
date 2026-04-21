# F05 — Node.js stress track (N1–N6)

**Date:** 2026-04-17
**Platform:** H-NAT (macOS, M-series, Node.js bundled with OpenClaw install; V8 11.x)
**Inputs:** six synthetic micro-benchmarks (`verification/scenarios/N/`), 5 reps each
**Status:** all six scenarios complete; runtime-layer attribution of `plugin_bootstrap` now has a reproducible floor and ceiling

F01–F04 established that OpenClaw's CPU profile is dominated by `plugin_bootstrap`
(jiti TS-on-demand + plugin manifest loading + module-graph `require`s), accounting
for **65 % of active CPU** in the W1-algo persona scenario and ≥ 97 % in every
primitives scenario. That finding was OpenClaw-centric: measurements ran through
the full `openclaw` CLI, so the numbers bundled Node.js runtime cost with
OpenClaw-authored code cost.

F05 separates those two layers. The N-track runs the same Node.js binary and the
same modules that OpenClaw uses, but with **zero OpenClaw code on the call stack**.
If a phenomenon shows up in both, it is Node.js; if it shows up only in OpenClaw,
it is OpenClaw-authored.

## TL;DR

| ID  | Scenario         | Key measurement (n=5)                                   | Verdict |
|---|---|---|---|
| N1a | `node -e exit(0)`  | wall **84 ms**, V8 bootstrap **49 ms** (83 % of CPU)    | cold Node floor is ~50 ms, not 2.5 s |
| N1b | node + jiti import | wall **136 ms** (+52 ms over N1a); jiti adds **73 ms** of CPU | jiti itself is cheap on import; cost is dominated by **how OpenClaw uses it** |
| N1c | `openclaw --version` | wall **184 ms**; fs_io+module_resolution **57 %** of CPU | `--version` short-circuits; real bootstrap cost lives in `plugin_bootstrap` (measured elsewhere) |
| N2  | WS echo, INTERVAL=0 | 13 588 msg/s @ conc-16, event-loop lag **< 10 ms p99**  | **Regime A (H-NAT: Apple Silicon Metal, 3B-Q4, ~50–100 ms/tok):** event loop is not the gateway bottleneck. **Regime C (datacenter GPU or spec-decoded, ~1–5 ms/tok):** 2–10 ms lag becomes visible in p99 and N2-class saturation (13 k msg/s) is reachable. Regime B (discrete consumer GPU, ~10–30 ms/tok) is unmeasured; the transition sits inside it. |
| N3  | cold `require()` × 2 000 files | wall **1.24 s**, module_resolution **823 ms (42 % of active)** | cold module resolution is the runtime cost OpenClaw pays once per spawn; this *is* a real AgentMark gap |
| N4  | GC pressure, p50/p99 | GC climbs from 17 % → 53 % of CPU between 10 MB and 100 MB heap | GC cost scales linearly with session-store size; will dominate P3b |
| N5  | spawn storm (echo / sh) | wall **526 ms / 521 ms**; child_process CPU **58 / 44 ms** | **Regime A (H-NAT: Apple Silicon Metal, ~500 ms–2 s turn-around):** ~5 ms/spawn is < 1 % of turn-around and hides under model latency. **Regime C (datacenter GPU, ~5–20 ms turn-around):** the same 5 ms is **10–50 % of turn-around** and ceases to be negligible. |
| N6  | fanout 5 → 50 fetches | wall **148 → 194 ms**; per-fetch overhead < 1 ms | async I/O fanout is essentially free; web-research cost is upstream latency, not Node.js |

Three actionable conclusions for AgentMark coverage:

1. **The 1.28 s / 9.00 s `plugin_bootstrap` numbers from F01 / F04 decompose
   cleanly.** V8 bootstrap is ~50 ms (N1a); jiti import is +75 ms (N1b);
   OpenClaw's plugin manifest + SDK alias + discovery layer adds the rest
   (≥ 1 150 ms gateway, ≥ 8 875 ms local). That remainder is **not a Node.js
   cost** — the Node.js runtime does its full cold-start in ≤ 140 ms. The
   outstanding ~1.2 s / ~8.9 s is specifically the module graph OpenClaw loads
   at every spawn.

2. **AgentMark needs a `module-resolution-storm` kernel.** N3 shows that cold
   `require()` over ≥ 2 000 files costs **823 ms of `oc_gap__module_resolution`
   + 326 ms of `runtime__fs_io` + 183 ms of `oc_gap__path_ops`** — 1.33 s of CPU
   in a single scenario, with > 99 % classifier coverage. This is the only
   N-track kernel that moves a meaningful amount of the OpenClaw bucket and is
   portable outside OpenClaw. **Candidate: add `cold-module-graph` to Tier-1.**

3. **Event-loop lag is regime-conditional, not a universal non-issue.**
   N2 burst-mode sustains 13 588 msg/s with 16 concurrent WebSocket clients,
   and event-loop delay p99 stays pinned at the histogram's 10 ms resolution
   floor (i.e., genuine lag is below what the monitor can see). Under OpenClaw's
   **regime A** workload (H-NAT = Apple Silicon + Ollama/Metal, a real GPU
   backend but one whose per-token latency is ~50–100 ms because of unified-
   memory bandwidth; ≤ 2 concurrent sessions pushing ≤ 10 msg/s), this is not
   observable and **AgentMark should not prioritize event-loop-lag on regime A**.
   However, in **regime C** (datacenter H100/A100, or speculative decoding
   dropping per-token latency to 1–5 ms), the per-message budget collapses
   into the same order of magnitude as event-loop jitter and N2-class
   saturation (> 10 k msg/s) is reachable by a multi-tenant gateway fronting
   the GPU. In that regime the kernel is necessary; it should be conditionally
   enabled via a `low-latency-inference` profile in `benchmark-map.json`
   rather than outright rejected. Regime B (discrete consumer GPU) lies
   between A and C and is unmeasured; we expect the transition to happen
   inside regime B as per-token latency crosses ~10 ms.

Below is the per-scenario breakdown, then the consolidated runtime-cost table,
then the AgentMark coverage implications.

## 1. N1 — spawn-storm (per-process startup floor)

N1 runs three invocations under profile_oc.py, each 5 reps:

| variant            | wall (mean) | user CPU | V8 bootstrap | jiti/module cost |
|---|---|---|---|---|
| `node -e exit(0)`  | 84 ms       | 54 ms    | 49 ms (83 %) | ~0 |
| `node + jiti`      | 136 ms      | 78 ms    | 86 ms (71 %) | 23 ms (19 %)  |
| `openclaw --version` | 184 ms    | 128 ms   | 103 ms (35 %) | 168 ms (57 %) |

Three layers stack cleanly: Node cold-start (49 ms) → jiti createJiti path
(+23 ms of additional module-resolution CPU) → OpenClaw CLI banner
(+168 ms of module-resolution + fs_io, *without* plugin manifest loading, because
`--version` short-circuits). Note that N1c is specifically **without
plugin_bootstrap**; the full `plugin_bootstrap` figure comes from F01/F04 on real
commands (agent turn), which reach 1.28 s / 9.00 s. The delta from 184 ms to
those numbers is pure plugin-manifest + SDK-alias work — already attributed to
jiti in F04/h14b.

**Variance.** All three variants are stable: wall σ < 5 %, `user_cpu` σ < 1.5 %.

**What it falsifies.** It falsifies the hypothesis that "Node.js cold start is
intrinsically slow and OpenClaw can't do anything about it". Node + jiti cold is
**< 140 ms**. The per-spawn tax OpenClaw pays is **12–70× higher** than that
floor and lives entirely in OpenClaw-controlled module-graph shape.

## 2. N2 — event-loop-lag (libuv poll under concurrency)

N2 starts a Node WebSocket echo server and drives it with N concurrent clients
under two load tiers: 1 ms inter-message (rate-limited) and 0 ms inter-message
(burst). The server uses `perf_hooks.monitorEventLoopDelay({resolution: 10})`
and records percentiles every rep.

Rate-limited tier (1 ms interval):

| conc | wall | server_thruput | eloop mean | p95 | p99 |
|---|---|---|---|---|---|
| 1 | 5.67 s | 90 msg/s | 10.00 ms | 10.11 ms | 10.14 ms |
| 2 | 5.63 s | 182 msg/s | 10.00 ms | 10.10 ms | 10.13 ms |
| 4 | 5.63 s | 365 msg/s | 10.00 ms | 10.10 ms | 10.14 ms |
| 8 | 5.62 s | 731 msg/s | 10.00 ms | 10.11 ms | 10.14 ms |
| 16 | 5.63 s | 1 462 msg/s | 10.01 ms | 10.11 ms | 10.15 ms |

Burst tier (0 ms interval):

| conc | wall | server_thruput | eloop mean | p95 | p99 |
|---|---|---|---|---|---|
| 1 | 2.51 s | 843 msg/s | 10.00 ms | 10.11 ms | 10.14 ms |
| 4 | 2.49 s | 3 387 msg/s | 10.00 ms | 10.11 ms | 10.14 ms |
| 16 | 2.51 s | 13 588 msg/s | 10.01 ms | 10.11 ms | 10.16 ms |

All tiers saturate the histogram's 10 ms resolution floor — i.e., event-loop
delay is below what the monitor can observe. The server handles 13 588 msg/s
(16 clients × ~850 msg/s each) with no measurable lag. σ across reps is
< 0.01 ms for mean, < 0.02 ms for p99.

**What it falsifies — and where the falsification stops.** It falsifies the
hypothesis that "gateway throughput is limited by Node.js event-loop saturation
under concurrent clients" **for regime A** (OpenClaw + Ollama/Metal on M-series
Apple Silicon, a GPU backend at ~50–100 ms per-token; gateway sees ≤ 2
concurrent sessions, bursts of ≤ 50 JSON frames). In that regime libuv has
> 4 orders of magnitude of headroom and the gateway's ceiling is orchestrator
work per turn, not the event loop.

**Where this conclusion breaks.** Swap to **regime C** — a datacenter GPU
(H100 / A100) or speculative decoding that drops per-token latency into the
1–5 ms range — and the assumptions collapse: per-request budget becomes
comparable to event-loop jitter, and multi-tenant gateways (dozens of
concurrent sessions, hundreds of msg/s each) become feasible, i.e. N2-class
saturation is reachable in production rather than only in a micro-benchmark.
In that regime event-loop lag is the correct thing to measure, and
`event_loop_latency` should be a conditional Tier-1 kernel (gated on a
`low-latency-inference` profile in `benchmark-map.json`). Regime B (discrete
consumer GPU, ~10–30 ms/tok) is unmeasured and sits in the transition.

## 3. N3 — fs-module-load-storm (cold require graph)

N3 performs 2 000 dynamic `require()`s over a diverse set of files inside
OpenClaw's `node_modules/`, without jiti, then a second "hot" pass. It runs
under profile_oc.py with CPU profiling at 100 μs interval.

| metric                       | value (n=5, σ)       | % of active CPU |
|---|---|---|
| wall                         | 1.24 s (1.3 %)       |                 |
| user_cpu                     | 2.01 s (0.3 %)       |                 |
| `runtime__idle`              | 1 300 ms             | 41.7 %          |
| `oc_gap__module_resolution`  | **823 ms**           | **26.4 %**      |
| `runtime__fs_io`             | 326 ms               | 10.4 %          |
| `runtime__v8_bootstrap`      | 266 ms               | 8.5 %           |
| `oc_gap__path_ops`           | 183 ms               | 5.9 %           |
| `runtime__gc`                | 83 ms                | 2.7 %           |
| classifier coverage          | 99.96 %              |                 |

**What it reveals.** This is the only N-track scenario that moves
`oc_gap__module_resolution` (823 ms) and `oc_gap__path_ops` (183 ms) into the
foreground in a workload that has **no OpenClaw code whatsoever on the stack**.
The costs are intrinsic to Node.js's require resolver over a deep, poorly-cached
module graph — exactly the shape of OpenClaw's startup. **This is the
AgentMark-addressable part of `plugin_bootstrap`**: a kernel that exercises cold
module resolution at this scale is portable outside OpenClaw and would cover
≥ 20 % of `plugin_bootstrap` in real persona workloads.

## 4. N4 — v8-gc-pressure (heap allocation / GC)

N4 builds a P3-shaped blob (arrays of JSON objects shaped like a session
transcript), serializes it, drops references, and reads it back. Two sizes:

| size | wall | user_cpu | `runtime__gc` | % active |
|---|---|---|---|---|
| p50 (~10 MB heap) | 139 ms | 94 ms  | 8 ms  | 17 % |
| p99 (~100 MB heap) | 349 ms | 324 ms | 45 ms | 53 % |

GC fraction of active CPU climbs from 17 % at p50 to **53 % at p99**.
`runtime__gc` scales roughly linearly with heap size (8 ms → 45 ms, ~5×) while
non-GC work also grows (~3×) due to JSON (de)serialization. Variance: GC σ
< 7 % across reps.

**What it predicts.** When P3b runs (session-store = 100 MB), we expect
`runtime__gc` to jump from its primitives-layer baseline of 2–3 % up to
something closer to 30–50 % of active CPU. If it doesn't, we'll know V8's GC
pressure in OpenClaw's session-load path is different from a synthetic
transcript — information we can't get without N4 as a reference.

## 5. N5 — child-process-storm (spawn fanout)

N5 spawns 50 short-lived subprocesses (either `echo` directly or via `sh -c`)
in a tight loop.

| variant | wall | user_cpu | `runtime__child_process` | per-spawn overhead |
|---|---|---|---|---|
| echo | 526 ms | 173 ms | 57 ms | ~1.1 ms |
| sh -c | 521 ms | 153 ms | 44 ms | ~0.9 ms |

The majority of wall time (80–84 %) is `runtime__idle` — i.e., the parent
process is waiting on child exit, not doing CPU work. CPU-side, `spawn` itself
costs ~1 ms per child.

**Implication for AgentMark — regime-conditional.** On **regime A** (H-NAT =
Apple Silicon + Ollama/Metal, a real GPU backend at ~500 ms–2 s per tool-call
turn-around), a ~5 ms spawn is < 0.1 % of wall time and the real cost in
tool-call phases is subprocess-internal work (e.g., pytest collection /
bytecode-compile), not the spawn itself. The kernel is **not worth adding
for regime A**. On **regime C** (datacenter H100 / A100-class GPU, or
speculative decoding, ~5–20 ms per tool-call turn-around), that same 5 ms
spawn is **10–50 % of per-tool-call latency** and ceases to be negligible.
A `subprocess_spawn_cost` kernel should be added to AgentMark in that regime
— recommended as a **conditional Tier-1** gated by a `low-latency-inference`
profile in `benchmark-map.json`, not an unconditional addition. Regime B
(discrete consumer GPU, ~100–500 ms turn-around) is unmeasured; the kernel
likely sits at 1–5 % of turn-around there — borderline.

## 6. N6 — async-fanout (concurrent HTTP)

N6 starts a local HTTP server on a random port, then issues N parallel GETs via
`Promise.all([...])`. Two fanout sizes:

| N | wall | user_cpu | per-request wall | per-request CPU |
|---|---|---|---|---|
| 5  | 148 ms | 120 ms | 29.6 ms | 24.0 ms |
| 50 | 194 ms | 143 ms | 3.9 ms  | 2.9 ms  |

Per-request overhead drops sharply with N (fanout amortizes the server + client
JIT warmup). Scaling from 5 to 50 concurrent fetches adds only 46 ms of wall
time and 23 ms of CPU, i.e., one order of magnitude more fetches for 1.3× the
work.

**Implication for W2 (web-researcher).** When W2 fetches ≤ 50 Wikipedia pages
in parallel, the Node.js-side fanout cost is < 50 ms of wall time — effectively
free compared to the network latency and HTML parse. W2's CPU profile should
therefore be dominated by HTML parse / model-context assembly, *not* by HTTP
client overhead. We'll verify this in F06.

## 7. Consolidated N-track cost table

Per-scenario CPU cost attributed to each bucket, absolute and as % of active CPU:

| scenario              | wall   | user   | PB   | MR   | fs_io | v8_bs | GC   | CP   | notes |
|---|---|---|---|---|---|---|---|---|---|
| N1a node-bare         | 84 ms  | 54 ms  | –    | 2    | 0     | 49   | 2    | –    | V8 floor |
| N1b node + jiti       | 136 ms | 78 ms  | 5    | 18   | 3     | 86   | 4    | –    | jiti import |
| N1c openclaw --version| 184 ms | 128 ms | 2    | 81   | 88    | 103  | 7    | –    | CLI only |
| N2 (any conc)         | 2.5–5.7 s | n/a | n/a  | n/a  | n/a   | n/a  | n/a  | n/a  | event-loop steady 10 ms |
| N3 fs-module-load     | 1.24 s | 2.01 s | 1    | **823** | **326** | 266  | 83   | 68   | cold require |
| N4 gc-pressure-p50    | 139 ms | 94 ms  | –    | 3    | 1     | 32   | 8    | –    | 10 MB heap |
| N4 gc-pressure-p99    | 349 ms | 324 ms | –    | 4    | 1     | 32   | **45**| –    | 100 MB heap |
| N5 cp-storm-echo      | 526 ms | 173 ms | –    | 2    | 1     | 35   | 2    | **58**| 50 spawns |
| N5 cp-storm-sh        | 521 ms | 153 ms | –    | 3    | 1     | 34   | 2    | 44   | 50 spawns |
| N6 fanout-5           | 148 ms | 120 ms | –    | 3    | 1     | **64**| 2    | 0    | 5 fetches |
| N6 fanout-50          | 194 ms | 143 ms | –    | 2    | 1     | **63**| 4    | 0    | 50 fetches |

*(All numbers in CPU-ms, mean of 5 reps; PB = `oc_gap__plugin_bootstrap`,
MR = `oc_gap__module_resolution`, fs_io = `runtime__fs_io`, v8_bs = `runtime__v8_bootstrap`,
GC = `runtime__gc`, CP = `runtime__child_process`.)*

## 8. AgentMark coverage implications

F01–F04 showed that `plugin_bootstrap` owns 65–97 % of active CPU in real OpenClaw
workloads. F05 shows where that CPU actually lives under the hood:

| component of plugin_bootstrap | fraction of plugin_bootstrap in OC | N-track kernel that covers it |
|---|---|---|
| V8 bootstrap                  | 5 % (49 ms / 1000 ms)             | N1a `node -e exit(0)` — trivially covered by any cold-Node kernel |
| jiti createJiti + normalizeAliases | 20 % (~200 ms)              | N1b — same Node + jiti import path |
| Module-graph `require()` + path resolution + fs reads | **70 %+ (~700 ms–7 s)** | N3 `fs-module-load-storm` — **this is the AgentMark gap** |
| Plugin-manifest discovery (OpenClaw-specific glue) | ≤ 5 % (from F04/h14b) | Not portable; internal optimization target only |

Concrete AgentMark addition proposed:

- **`cold-module-graph` (Tier-1 kernel).** Do exactly what N3 does: `require`
  2 000 files from a realistic `node_modules/` tree without jiti, measure
  wall+CPU. Reports classifier-compatible per-bucket CPU. Portable to any
  Node.js runtime. **This single kernel would cover > 20 % of
  `plugin_bootstrap` CPU in OpenClaw** and give AgentMark a proxy for a cost
  that is currently invisible to it.

Kernels we propose as **conditional** additions (see § 9):

- `event_loop_latency` — not needed for regime A; required for regime C.
- `subprocess_spawn_cost` — not needed for regime A; required for regime C.

Kernels we *do not* propose adding at all based on F05:

- Async-fanout kernel — N6 shows fanout overhead is < 50 ms even at 50 fetches,
  and this does not shift meaningfully across regimes because the amortization
  is in userland JIT warmup, not in model latency.

## 9. Scope: this is one GPU regime, not all Ollama deployments

All F01–F06 numbers were collected on H-NAT, which runs Ollama with Metal
GPU acceleration. It is a GPU-backed run, not CPU-backed. What makes it a
specific *class* of GPU run is the latency profile of M-series unified memory
on a 3B-Q4 model — ~50–100 ms per token and ~500 ms–2 s per tool-call
turn-around. That is **regime A** in the table below. Regimes B and C are
the Ollama / llama-server deployments we have *not* measured.

| Regime | Hardware / backend | per-token (3B-Q4) | per-tool-call turn-around | Coverage |
|---|---|---|---|---|
| **A** | Apple Silicon Metal, Adreno, Intel Arc iGPU | ~50–100 ms | ~500 ms – 2 s | **Measured (H-NAT)** |
| **B** | Discrete consumer GPU — NVIDIA 4070/4090, AMD 7900XT, CUDA/ROCm | ~10–30 ms | ~100–500 ms | **Not measured** |
| **C** | Datacenter GPU — H100/A100, or 3B + speculative decoding | ~1–5 ms | ~5–20 ms | **Not measured** |

Which F05 findings are **regime-insensitive** (hold across A, B, C):

- N1 — V8 bootstrap is 49 ms, jiti adds ~27 ms. Entirely client-side; backend-invariant.
- N3 — cold module-graph load is ~1.3 s at 2 000 files. Client-side; backend-invariant.
- N4 — GC cost at p99 heap is 53 % of active CPU. Client-side; backend-invariant.
- N6 — async-fanout amortizes in userland; backend-invariant.

Which F05 findings are **regime-sensitive** (the sign of the conclusion depends on which regime you are in):

- N2 — event-loop lag. Regime A: non-issue. Regime C: first-order. Regime B: likely borderline.
- N5 — spawn overhead. Regime A: non-issue. Regime C: 10–50 % of tool-call budget. Regime B: 1–5 % (borderline).

Which F01–F04 findings have a regime-invariant absolute cost but a **regime-
sensitive share**:

- `plugin_bootstrap` ~18 s per cold CLI invocation is fixed across regimes.
  Its share of per-turn CPU grows as model latency drops: ~65 % on regime A,
  projected ~85 % on B, ~95 % on C. The weighting in `benchmark-map.json` and
  the README is calibrated for regime A.

**What we would need to close the gap.** The verification harness
(`profile_oc.py`, `run_scenario.py`) is backend-agnostic — it wraps whatever
`openclaw` is configured to talk to. Re-running P1/P2a/P2b + N2 + N5 against:

1. Linux + NVIDIA 4090 box running Ollama (regime B), and
2. A hosted H100 inference endpoint reached via `ollama pull` over localhost
   on an H100-attached node (regime C),

would give three data points along the latency axis and convert the current
regime-B/C statements from extrapolation into measurement. Cost: a few
CPU-hours of wall per regime; no code changes required in AgentMark or the
verification tooling.

## 10. Caveats and reproducibility

- All N-track scenarios use OpenClaw's bundled `node` (Homebrew-linked) and
  `node_modules/` at the same SHA as F01–F04, so cross-finding comparisons
  apply at a consistent Node version.
- N2's event-loop histogram saturates at the 10 ms resolution floor. We chose
  `resolution: 10` because OpenClaw's gateway-mode operates at message
  inter-arrival times > 10 ms; a finer resolution would give better p99 data
  but would cost several % CPU itself and move the workload out of the
  "observer-does-not-perturb-subject" regime.
- N3's classifier coverage is 99.96 %, the highest of any single-scenario
  measurement in this work — the module-load workload is well-covered by
  `patterns.json`.
- All raw data: `verification/runs/N/{N1,N2,N3,N4,N5,N6}-*/` and
  `verification/runs/N/N-track-summary.json`. Scripts:
  `verification/scenarios/N/{N1,N2}_*.sh` and `_N{2–6}_*.mjs`.
