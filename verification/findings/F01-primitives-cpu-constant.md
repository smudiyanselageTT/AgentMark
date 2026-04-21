# F01 — Primitive-scenario active CPU is essentially constant

**Date.** 2026-04-17 (H-NAT, OpenClaw 2026.4.15, ollama/gemma4:latest, live mode, single rep each, patterns v0.2).

**Headline.** Across three primitive scenarios spanning a 500× range in response length (1 token → ~600 tokens), OpenClaw's active client-side CPU varies by <2%. What scales with response length is **idle time waiting on Ollama**, not any OpenClaw kernel.

## Measurements

| Scenario | Prompt → Response | Wall | User CPU | Sys CPU | RSS |
|---|---|---:|---:|---:|---:|
| P1 cold-start | 8 tokens → 1 token | 49.57 s | **35.40 s** | 6.76 s | 929 MB |
| P2a short-turn | 12 tokens → 1 token | 54.00 s | **36.19 s** | 7.33 s | 924 MB |
| P2b long-turn | 60 tokens → ~600 tokens | 60.05 s | **36.30 s** | 8.21 s | 919 MB |

All three ended `classification: valid` (success signature matched).

## Kernel-bucket breakdown (self-time in ms)

| Bucket | P1 | P2a | P2b | Scales? |
|---|---:|---:|---:|---|
| `runtime__idle` | 71 177 | 79 949 | 91 879 | **yes** (LLM wait) |
| `oc_gap__plugin_bootstrap` | 17 948 | 17 844 | 17 562 | no |
| `runtime__fs_io` | 4 068 | 4 139 | 4 054 | no |
| `json_parse` | 1 672 | 1 626 | 1 615 | no |
| `oc_gap__module_resolution` | 1 020 | 996 | 995 | no |
| `oc_gap__path_ops` | 942 | 1 012 | 997 | no |
| `runtime__gc` | 450 | 518 | 503 | no |
| `json_schema_validate` | 363 | 350 | 381 | no |
| `regex_extract` | 25 | 31 | 137 | weakly |
| `rag_embedding` | 23 | 22 | 124 | weakly |

## Active CPU (total cpuprofile self-time − idle)

| Scenario | Active CPU | Delta from P1 |
|---|---:|---:|
| P1 | 27 540 ms | — |
| P2a | 27 706 ms | +0.6% |
| P2b | 27 829 ms | +1.0% |

**Interpretation.** Client-side work in OpenClaw's `infer model run --local` path is overwhelmingly one-time bootstrap. Plugin/jiti loading alone is ~17.8 s of the ~27.7 s active CPU — ~65% of non-idle work, across every primitive regardless of LLM response length.

## Three verification deltas against AgentMark

1. **AgentMark has no plugin-bootstrap / jiti / module-resolution benchmark.** These dominate OpenClaw's per-turn CPU in primitive scenarios (~23 s of 27.7 s active CPU = **83%**). They should be added as OC gaps in `benchmark-map.json`:
   - `oc_gap__plugin_bootstrap` — jiti alias normalization, `openclaw/dist/manifest`, `openclaw/dist/sdk-alias`, `openclaw/dist/openclaw-root`, `openclaw/dist/discovery` (~17.8 s / turn)
   - `oc_gap__module_resolution` — `node:internal/modules/package_json_reader`, `node:internal/modules/esm` (~1.0 s / turn)
   - `oc_gap__path_ops` — `node:path`, `node:internal/url`, `openclaw/dist/file-identity` (~1.0 s / turn)
   - `runtime__fs_io` — `readFileSync`, `realpathSync`, `openSync`, `statSync`, etc. (~4.1 s / turn; much is triggered by module loading, not user-level file ops)

2. **AgentMark kernels cover only ~2 % of active CPU in primitives.** `json_parse` + `json_schema_validate` + `provider_roundtrip` + `regex_extract` + `markdown_parse` + `orchestration_prompt` + `session_serialize` sum to **~2.0 s**; the remaining 25.7 s of active CPU is either `oc_gap__*` or `runtime__*`. AgentMark is measuring the right *categories* of work but in a workload mix that vastly under-represents OpenClaw's real cost structure.

3. **Per-turn CPU does not scale with response length for short-tail prompts.** `scenarios.md` predicted P2b would exercise "response-side kernels at realistic length"; the data shows P2b's response-side work is < 0.2 s of incremental CPU. This means any AgentMark benchmark weight that assumes "longer responses = proportionally more client kernel work" is miscalibrated for OpenClaw. The variable axis is Ollama inference latency (idle, reserved by the client), not client-side parsing/assembly. Only `regex_extract` and `rag_embedding` show any length-scaling at all, and both are <150 ms even at 600 tokens.

## Caveats

- **Single rep per scenario.** No variance data yet. Re-run with N=5 (todo `h9`) before drawing percentage-precise conclusions; big qualitative claims (buckets 10×-off each other) should survive.
- **Bootstrap dominates because each rep starts cold.** Every primitive here ran with `_wipe_bench_profile` and a fresh `--profile bench-<scenario>-r0`. A long-lived interactive session would amortize the ~18 s jiti cost once across many turns. Phase D should also measure warm-rep cost to separate "per-turn" from "per-session" work.
- **Does not cover tool-calling or agent loops.** W1-algo (agent + pytest + code edit) and W-personas will exercise markdown/diff/tool/session kernels that don't appear in these three primitives. Primitives are a floor, not a summary.
- **H-NAT only.** Ratios may shift dramatically on H-QEMU RISC-V, where `jiti` alias normalization is likely much more expensive relative to Ollama throughput.

## Suggested follow-ups

- **h8** — Register the four new `oc_gap__*` buckets (plus `runtime__fs_io`) as gap-candidate entries in `benchmark-map.json`. Update P1/P2a/P2b `predicted_bottleneck_kernels` in `scenarios.md` to reflect reality.
- **h9** — 5-rep sweep of P2a on H-NAT live; separate cold (rep-0) vs warm (rep-1..4) cost.
- **W1-repo** pilot — prove that session-state reuse (no `_wipe_bench_profile`) amortizes jiti and shifts the bucket mix toward AgentMark-covered kernels.
