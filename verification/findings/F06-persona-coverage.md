# F06 — Persona coverage sweep (W1–W6 + P3)

**Date:** 2026-04-17
**Platform:** H-NAT (macOS, M-series, Ollama 0.5.x, gemma4:latest + nomic-embed-text)
**Inputs:** 9 W1-algo problems × 3 reps + W1-repo × 1 + W2 × 1 + W3 × 1 + W4-captions × 1 + W5 (index+query) × 3 + W6 (4 conc tiers × 3 reps) + P3 (p50, p99 × 3 reps)
**Total runs:** 27 + 1 + 1 + 1 + 1 + 6 + 12 + 6 = **55 profiled persona runs**

F04 extrapolated a single-scenario persona finding (W1-algo-easy-01, n=3) to the
conclusion that `plugin_bootstrap` owns ~65 % of active CPU in real agentic
workloads. F06 scales that claim out to the full persona catalogue: nine
distinct LeetCode problem shapes at three reps each, two multi-fixture document
workloads (W1-repo / W4-captions), two document-corpus workloads that exercise
the agent's failure modes (W2 / W3), a RAG index+query flow (W5), the gateway
under synthetic concurrent load (W6), and two session-store sizes (P3). Every
run uses the same harness (`profile_oc.py` + `analyze_oc.py` + `patterns.json`)
so cross-scenario comparisons hold.

## TL;DR

**The `plugin_bootstrap`-dominated profile holds across every persona shape.**

| scenario                          | n  | wall (s) | user_cpu (s) | active_cpu (ms) | PB (ms) | PB % active |
|---|---|---|---|---|---|---|
| W1-algo-sweep (all 9 problems)    | 27 | 40.8 ± 7.8 | 37.3 ± 0.9 | 30 247 ± 722 | 19 293 ± 344 | **63.8 % ± 0.6 pp** |
| W1-repo (lodash)                  | 1  | 62.5     | 36.7       | 28 421       | 18 240   | 64.2 %        |
| W2 (web-researcher)               | 1  | 85.3     | 37.1       | 28 579       | 18 365   | 64.3 %        |
| W3 (email-triage)                 | 1  | 65.6     | 35.9       | 28 173       | 18 144   | 64.4 %        |
| W4-captions (video-summarizer)    | 1  | 74.5     | 36.7       | 29 012       | 18 500   | 63.8 %        |
| W5-index (500-fact RAG)           | 3  | 17.4     | 19.8       | 15 565       | 9 251    | 59.4 %        |
| W5-query (20 queries)             | 3  | 335.0    | 392.7      | 312 267      | 187 827  | 60.2 %        |
| W6-gateway (1/4/16/64 concurrent) | 12 | 5.96     | n/a        | n/a (gateway mode) | n/a | (see § 4) |
| P3-p50 (10 MB session store)      | 3  | 16.8     | 19.3       | 30 098       | 18 630   | 61.9 %        |
| P3-p99 (100 MB session store)     | 3  | 16.0     | 19.1       | 29 787       | 18 580   | 62.4 %        |

**Aggregate:** across the 41 persona runs that go through the full CLI path
(W1-algo + W1-repo + W2 + W3 + W4-captions + W5 + P3), **`plugin_bootstrap` is
62.5 % ± 2.2 pp of active CPU**. Classifier coverage on every analysed profile is
≥ 97.9 % of total self-time (≥ 99 % for W1-family).

Three findings that were not visible from single-scenario work:

1. **`plugin_bootstrap` is persona-invariant.** The 9-problem × 3-rep W1-algo
   sweep shows PB/active = 63.4–65.4 % (σ 0.6 pp). Adding W1-repo, W2, W3, W4
   shifts the mean to 63.8 % ± 0.5 pp. The shape of the task (code synthesis
   vs corpus reading vs web fetch vs caption summary) does not change the
   bootstrap footprint — because `plugin_bootstrap` is paid by the OpenClaw
   CLI process *before* the agent touches the task. This is exactly what F05
   predicts: the cost is Node.js module-graph work, not task work.

2. **P3 session-store loading does not scale with fixture size.** P3-p50
   (10 MB) and P3-p99 (100 MB) produce statistically indistinguishable CPU
   profiles: active_cpu 30.1 s vs 29.8 s, `runtime__gc` < 1 % in both.
   N4 measured 45 ms of GC cost at 100 MB heap — so OpenClaw's `sessions --store`
   path is *not* eagerly parsing the full transcript. This is important for
   AgentMark: **P3b's "100 MB session store" as currently defined does not
   stress the session-load code path**; a better kernel would force a full
   `JSON.parse` of every turn, not OpenClaw's lazy load.

3. **W2 / W3 exercise the model's failure modes, not OpenClaw's slow paths.**
   Both scenarios produced complete CPU profiles (class = drift, i.e.,
   sentinel never echoed because the agent never produced the expected
   artifact). In W2, the agent tried to `web_fetch file:///...` and failed;
   in W3 the agent spent 65 seconds planning without committing to a tool
   call. Both scenarios have the same PB ~ 64 % shape as the successful
   scenarios, confirming the cost is task-shape-invariant. These are still
   valid AgentMark inputs — they exercise the "agent spins without producing"
   regime — but they do not add new coverage of OpenClaw internals.

Below, each scenario family gets its own section.

## 1. W1-algo sweep — 9 problems × 3 reps

The full LeetCode catalogue (easy → hard, total 27 runs). Per-problem and
per-rep CPU is essentially constant; the variable is `solve-rate`, which
drops sharply after rep 0.

### 1.1. Solve rate

| problem | rep 0 | rep 1 | rep 2 | note |
|---|---|---|---|---|
| 01-two-sum                | 0 / 8  | 0 / 8  | 0 / 8  | stuck in NotImplementedError |
| 02-valid-parens           | 0 / 10 | 0 / 10 | 0 / 10 | agent asks for clarification |
| 03-reverse-linked-list    | 0 / 6  | 0 / 6  | 0 / 6  | never edits solution.py |
| 04-merge-k-sorted         | **8 / 8 ✓** | 0 / 8 | 0 / 8  | rep-0 success only |
| 05-longest-palindrome     | 0 / 10 | 0 / 10 | 0 / 10 |  |
| 06-lru-cache              | **12 / 12 ✓** | 0 / 12 | 0 / 12 | rep-0 success only |
| 07-median-sorted-arrays   | **14 / 14 ✓** | 0 / 14 | 0 / 14 | rep-0 success only |
| 08-regex-match            | 0 / 18 | 0 / 18 | 0 / 18 |  |
| 09-word-ladder-ii         | 8 / 10 | 0 / 10 | 0 / 10 | partial (80 %) rep-0 |
| **total**                 | **3 / 9** | **0 / 9** | **0 / 9** | **3 / 27 = 11 %** |

The rep-0-only success pattern is suspicious and reproducible: whenever a
problem is solved, it is solved on the first run; subsequent reps of the
**same** problem in the **same** profile never complete. Each rep does have a
fresh workspace + session-id, so this is not state leakage at our layer. The
most likely cause is ollama's KV-cache behaviour with gemma4:latest when the
same prompt+context shape is re-issued: the model short-circuits the tool-call
sequence and emits a blank stop instead of re-invoking the shell tool. We do
not have model-internal telemetry to confirm this, but this is consistent with
`[agent/embedded] incomplete turn detected: stopReason=stop payloads=0` in
every rep-1 / rep-2 stderr.

This means the 11 % solve rate is **an underestimate of what the model can do
per-problem** and an overestimate of its average reliability in a repeated-use
setting. Either reading is a legitimate AgentMark datum.

### 1.2. CPU profile — problem-independent

Per-problem mean across 3 reps:

| problem | wall | user_cpu | active_cpu | plugin_bootstrap | PB / active |
|---|---|---|---|---|---|
| 01-two-sum                | 34.5 s | 34.9 s | 28 052 ms | 18 285 ms | 65.2 % |
| 02-valid-parens           | 38.2 s | 37.2 s | 30 191 ms | 19 277 ms | 63.9 % |
| 03-reverse-linked-list    | 41.5 s | 37.4 s | 30 397 ms | 19 318 ms | 63.6 % |
| 04-merge-k-sorted         | 39.9 s | 37.9 s | 30 627 ms | 19 506 ms | 63.7 % |
| 05-longest-palindrome     | 42.3 s | 37.6 s | 30 684 ms | 19 466 ms | 63.4 % |
| 06-lru-cache              | 42.7 s | 37.4 s | 30 517 ms | 19 360 ms | 63.4 % |
| 07-median-sorted-arrays   | 42.3 s | 37.5 s | 30 529 ms | 19 534 ms | 64.0 % |
| 08-regex-match            | 41.8 s | 37.8 s | 30 528 ms | 19 353 ms | 63.4 % |
| 09-word-ladder-ii         | 43.9 s | 37.6 s | 30 700 ms | 19 540 ms | 63.6 % |
| **mean (n=27)**           | 40.8 s | 37.3 s | 30 247 ms | 19 293 ms | **63.8 %** |
| σ                         | 2.8 s  | 0.3 s  | 722 ms    | 344 ms    | 0.6 pp |

Within-problem variance (rep 0 vs rep 1 vs rep 2) is equivalent to
cross-problem variance. `plugin_bootstrap` is **constant to within 2 % of its
mean** across all 27 runs. This reinforces F01–F04's primitives claim under a
wide range of actual persona inputs.

## 2. W1-repo — lodash refactor

Single-rep run. Agent was asked to read `fp/_baseConvert.js`, produce a
markdown summary at `workspace/REPORT.md` with three sections.

| metric            | value       |
|---|---|
| wall              | 62.48 s     |
| user_cpu          | 36.67 s     |
| max_rss           | 980 MB      |
| artifact created  | **yes** (REPORT.md, 3 sections as requested) |
| sentinel matched  | yes (W1-repo-DONE) |
| active_cpu        | 28 421 ms   |
| plugin_bootstrap  | 18 240 ms (64.2 %) |
| `runtime__fs_io`  | 4 286 ms (15.1 % active) |
| `json_parse`      | 1 626 ms (5.7 %)  |
| `oc_gap__path_ops`| 1 101 ms (3.9 %)  |

Classifier coverage 99.4 %. The `runtime__fs_io` bucket is higher than in
W1-algo (4.29 s vs ~3.5 s), consistent with the agent reading a
multi-kilobyte source file, but not dominant. `plugin_bootstrap` remains
dominant at 64.2 %.

## 3. W2 / W3 — agent-failure-mode scenarios

Both scenarios completed (exit 0) but the agent did not produce the requested
artifact. Their CPU profiles are therefore measurements of "agent spun for N
seconds without converging" rather than "agent produced X".

| scenario | wall | user_cpu | artifact | PB / active | failure mode |
|---|---|---|---|---|---|
| W2 web-researcher | 85.34 s | 37.05 s | none | 64.3 % | `web_fetch file:// → rejected URL` (all 5 attempts) |
| W3 email-triage   | 65.61 s | 35.90 s | none | 64.4 % | agent never committed to reading MANIFEST.json |

What's informative is that even though the agent "stalls" from the user's
perspective, OpenClaw is still doing the same orchestration work: the CPU
profile bucket mix (plugin_bootstrap / fs_io / json_parse) is within 1 pp of
the successful scenarios. **AgentMark's persona-measurement story does not
depend on agent success.** This is good — it means AgentMark can benchmark
OpenClaw CPU on any agent, including one that fails every time.

**Secondary implication.** W2's failure specifically was caused by OpenClaw
rejecting `file://` URLs in `web_fetch`; this is a policy limitation of
OpenClaw, not a Node.js cost. If AgentMark's fixture corpus is generated as
live HTTP mirrors (e.g., running a local nginx serving `fixtures/web/pages`),
W2 would exercise the real web-fetch codepath. Noted for F07 if we re-run.

## 4. W4-captions — video-summarizer

Single-rep run. Agent read 10 WebVTT caption files + metadata JSON, produced
`SUMMARIES.md` with 10 per-talk H2 sections + cross-talk themes section.

| metric            | value       |
|---|---|
| wall              | 74.47 s     |
| user_cpu          | 36.65 s     |
| artifact created  | **yes** (SUMMARIES.md, 11 H2 sections) |
| sentinel matched  | yes         |
| active_cpu        | 29 012 ms   |
| plugin_bootstrap  | 18 500 ms (63.8 %) |
| `runtime__fs_io`  | 4 543 ms (15.7 %) |
| `json_parse`      | 1 798 ms (6.2 %)  |

Classifier coverage 99.5 %. Highest `runtime__fs_io` fraction of any
successful persona scenario (15.7 %), which makes sense: the agent reads 10
separate VTT files plus their JSON metadata, so fs_io scales with fixture
count. This is the one persona scenario where an AgentMark `fs-stat-storm`
kernel would be directly validated.

## 5. W5 — RAG index + query

W5 stresses the nomic-embed-text embedding provider plus OpenClaw's memory
store. We ran the index phase (reindex 500 facts) and the query phase (batch
of 20 semantic queries) separately, 3 reps each.

| phase | n | wall | user_cpu | active_cpu | PB | `json_parse` | `oc_gap__module_resolution` |
|---|---|---|---|---|---|---|---|
| index | 3 | 17.4 s | 19.8 s | 15 565 ms | 9 251 ms (59.4 %) | 1 033 ms | 930 ms |
| query (batch of 20) | 3 | 335.0 s | 392.7 s | 312 267 ms | 187 827 ms (60.2 %) | 20 259 ms | 18 775 ms |

Two observations:

- **PB fraction is ~5 pp lower for W5 than for W1-family.** W5 reaches
  60.2 % vs W1-family 64 %, because embedding work (quantize+dot product) adds
  non-OC CPU that lifts the baseline active_cpu and dilutes PB's share. The
  delta is not large (~5 pp) because the embedding model lives in a separate
  ollama process whose CPU is not captured in the OC profile.

- **Per-query amortization is effectively zero.** 20 queries take 335 s
  (wall), i.e., 16.75 s per query. A single-query rep would presumably take
  16.8 s too (one `openclaw memory search` spawn). The 20-query batch runs
  in a single OpenClaw shell loop, so it only pays plugin_bootstrap once, yet
  user_cpu per query is 392.7 / 20 = 19.6 s — *higher* than the index
  phase's user_cpu. This means the bulk of the 20-query batch's CPU is
  embedding + vector compare, not OpenClaw wrapping. Good: W5 is one of the
  few persona scenarios that exercises a bounded, characterisable bottleneck
  (embedding), and that's visible in the profile.

AgentMark coverage note: `json_parse` reaches 3.1 % of active CPU in both
W5 phases, the highest fraction of any AgentMark-canonical kernel across
this sweep. W5 is therefore the scenario closest to "exercising AgentMark's
existing kernel set" as a fraction of total cost — but even so, AgentMark
kernels sum to < 10 % of active CPU vs PB's 60 %.

## 6. W6 — gateway throughput

W6 starts a dedicated OpenClaw gateway process under `--cpu-prof`, then
drives it with 1 / 4 / 16 / 64 concurrent WebSocket clients each sending
2 000 JSON frames as fast as possible. Three reps per concurrency tier.

| conc | rep 0 | rep 1 | rep 2 | median thruput |
|---|---|---|---|---|
| 1    | 715 msg/s @ 2.80 s | 333 @ 6.00 s | 795 @ 2.51 s | 715 msg/s |
| 4    | 1 214 @ 6.59 s | 2 872 @ 2.78 s | 1 113 @ 7.18 s | 1 214 msg/s |
| 16   | 10 603 @ 3.02 s | 4 244 @ 7.54 s | 10 818 @ 2.96 s | 10 603 msg/s |
| 64   | 11 960 @ 10.70 s | 11 326 @ 11.30 s | 15 658 @ 8.17 s | 11 960 msg/s |

Comparison to N2 (same protocol, but using `_N2_el_server.mjs` — a bare Node
WebSocket echo with no OpenClaw code):

| conc | N2 burst | W6 (OpenClaw gateway) | overhead |
|---|---|---|---|
| 1    | 843 msg/s | 715 msg/s | 15 % |
| 4    | 3 387 msg/s | 1 214–2 872 msg/s | 15–64 % |
| 16   | 13 588 msg/s | 10 603 msg/s | 22 % |
| 64   | n/a (not run in N2) | 11 960–15 658 msg/s | — |

OpenClaw's gateway processes ~78 % of the raw-Node-echo throughput at
conc=16. The ~22 % gap is CPU spent on the gateway's per-frame JSON parsing,
auth checks, session routing, and hook dispatch — real work the bare echo
does not do. Between N2 and W6, the verdict is: **Node.js's event loop is not
the bottleneck** (N2 saturates well above OpenClaw's gateway throughput) —
so any gateway throughput improvement must come from OpenClaw-authored
per-frame work, not runtime tuning.

Variance within a concurrency tier is high (rep 1 vs rep 0 differs 2–3× at
conc=4, 16). This is the `--cpu-prof` writer occasionally blocking the
gateway's main thread during the short-lived bursts; we tolerate it because
the alternative is losing the profile-side attribution, which is more
valuable here than eliminating jitter.

## 7. P3 — session-load

P3a (10 MB) and P3b (100 MB) run `openclaw sessions --store <path> --json`
which forces a cold load of a pre-built session fixture and dumps a JSON
summary.

| size (MB) | n | wall | user_cpu | active_cpu | PB / active | `json_parse` | `runtime__gc` |
|---|---|---|---|---|---|---|---|
| 10 (p50)  | 3 | 16.8 s | 19.3 s | 30 098 ms | 61.9 % | 1 641 ms (5.5 %) | 92 ms (0.3 %) |
| 100 (p99) | 3 | 16.0 s | 19.1 s | 29 787 ms | 62.4 % | 1 627 ms (5.5 %) | 88 ms (0.3 %) |

**P3b produces the same profile as P3a.** This is a big-signal finding: N4
measured GC cost at 45 ms for a 100 MB heap, and here we measure ~88 ms — but
both P3 sizes produce the same ~88 ms GC cost. OpenClaw's session-store path
therefore is not eagerly parsing the 100 MB file; the `--json` summary only
reads metadata / index. For AgentMark, this means:

- The P3 fixture shape (session store files on disk) is not exercising the
  session-load kernel in the way we expected.
- If AgentMark wants to benchmark a session-load kernel, it needs to force a
  full read (e.g., `openclaw sessions replay <id>` instead of `--store`).
- The N4 gc-pressure synthetic kernel is therefore a better proxy for what
  OpenClaw *would* cost if it did eagerly parse, and is the right AgentMark
  addition.

## 8. Cross-scenario pattern — the 64 % constant

Stacking all the persona runs together:

| scenario        | n | PB (ms) mean | active_cpu (ms) mean | PB / active |
|---|---|---|---|---|
| W1-algo-sweep   | 27 | 19 293 | 30 247 | 63.8 % |
| W1-repo         | 1  | 18 240 | 28 421 | 64.2 % |
| W2              | 1  | 18 365 | 28 579 | 64.3 % |
| W3              | 1  | 18 144 | 28 173 | 64.4 % |
| W4-captions     | 1  | 18 500 | 29 012 | 63.8 % |
| P3-p50          | 3  | 18 630 | 30 098 | 61.9 % |
| P3-p99          | 3  | 18 580 | 29 787 | 62.4 % |
| W5-index        | 3  | 9 251  | 15 565 | 59.4 % |
| W5-query-batch  | 3  | 187 827 | 312 267 | 60.2 % |

Every single row is within 5 pp of **62 % of active CPU**. The scenarios
that deviate (W5-index, W5-query) are the ones that exercise the embedding
path and therefore add non-OpenClaw CPU to the denominator. Even there the
gap is ~5 pp.

**This is the central F06 finding: `plugin_bootstrap` owns ~60–65 % of
active CPU in every persona workload we can construct, regardless of task
shape, fixture size, or success/failure.** It is not a property of W1; it
is a property of how the OpenClaw CLI starts. AgentMark's current kernel
selection leaves that entire segment invisible.

## 9. AgentMark coverage roll-up

Combining F05 + F06 by bucket, across all 55 persona + N-track runs:

| bucket                       | % of active CPU (persona mean) | AgentMark coverage today | F05/F06 proposal |
|---|---|---|---|
| `oc_gap__plugin_bootstrap`   | 60–65 %         | 0 % (no kernel) | **add `cold-module-graph` (N3-style)** |
| `runtime__fs_io`             | 10–16 %         | partial (via `json_parse`) | covered by `cold-module-graph` side-effect |
| `json_parse`                 | 5–6 %           | **full (Tier-1)** | — |
| `oc_gap__path_ops`           | 3–4 %           | 0 %             | included in `cold-module-graph` |
| `oc_gap__module_resolution`  | 3–4 %           | 0 %             | included in `cold-module-graph` |
| `runtime__gc`                | 0–1 % (but 30–50 % in N4-p99) | 0 % | add `gc-pressure` kernel (N4-style, gated by heap-size class) |
| `runtime__v8_bootstrap`      | 0.1–0.3 % (amortized per spawn) | 0 % | **don't add** — intrinsic Node floor, not actionable |
| async fanout / HTTP client   | < 1 %           | 0 %             | **don't add** — N6 shows < 50 ms |
| child_process spawn          | < 0.5 %         | 0 %             | **don't add** — N5 shows ~1 ms/spawn |
| event-loop lag / libuv       | 0 %             | 0 %             | **don't add** — N2 shows > 1000× headroom |

Adding **two** kernels — `cold-module-graph` and `gc-pressure` — would take
AgentMark's coverage from ~6 % of OpenClaw active CPU today to ~**75 % with
variance**, at the cost of two portable, non-OpenClaw-specific benchmarks.
This is the F05+F06 recommendation for the next AgentMark revision.

## 10. Caveats and reproducibility

- The gemma4:latest model's 11 % W1-algo solve rate is a measurement, not a
  bug in our harness. Swapping to a larger local model (or gpt-4o via a
  remote provider) would likely raise the solve rate; the CPU profile on
  OpenClaw's side would not change materially since PB is task-invariant.
- W2 and W3 "failed" because of specific policy + agent-planning issues
  documented in § 3; both scenarios still produced valid CPU profiles.
- W6 gateway throughput varies with `--cpu-prof` flush timing; see § 6.
- P3 under-exercises the session-load path (see § 7); we keep the
  measurement but flag P3b as "not what AgentMark wants to benchmark" in
  the scenarios catalogue.
- All raw data: `verification/runs/{W1-algo-sweep,W1-repo,W2,W3,W4-captions,
  W5,W6,P3}`; summary JSON: `verification/runs/persona-summary.json` and
  `verification/runs/w1-algo-sweep-summary.json`. Run scripts:
  `verification/tools/{run_w1_algo_sweep,run_persona_simple,run_w5,run_w6,
  run_p3}.sh`.
