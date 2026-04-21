# F02 — Profile reuse does not amortize plugin/jiti bootstrap

**Date.** 2026-04-17 (H-NAT, OpenClaw 2026.4.15, ollama/gemma4:latest, patterns v0.2).

**Hypothesis tested (from todo h12).** "jiti bootstrap amortizes under session reuse." Motivation: F01 showed OpenClaw's per-turn active CPU is ~65% jiti/plugin-manifest loading. If that cost is truly *one-time-per-profile*, multi-turn agent workloads (W1-repo, W-personas) would pay it once and benefit from a large per-turn dividend. If it's *per-process-spawn*, the cost multiplies by turn count and the F01 finding is even more severe at the persona level.

**Experiment.** Scenario `W1-lite` (implemented in `tools/run_scenario.py`): 5 sequential `openclaw infer model run --local` invocations on a shared, fixed profile (`bench-W1-lite`). Wipe the profile only at rep-0. Between reps the profile directory persists on disk, so jiti/npm/OpenClaw filesystem caches and the OS page cache for every `node_modules` file survive. Each rep uses a different 4-char marker in the prompt to guarantee no response-content cache hit.

**Command.**

```bash
# rep-0 (cold): wipes ~/.openclaw-bench-W1-lite first, then
# rep-N (warm, N>=1): keeps the profile intact
openclaw --profile bench-W1-lite infer model run --local \
  --model ollama/gemma4:latest \
  --prompt "Reply with exactly the four-character token <MARKER> and nothing else. [[<SENTINEL>]]"
```

All 5 reps ended `classification: valid`.

## Measurements

| Rep | Wall | User | Sys  | Active CPU | Idle    | plugin_bootstrap | fs_io    | json_parse | module_res | path_ops | classified |
|----:|-----:|-----:|-----:|-----------:|--------:|-----------------:|---------:|-----------:|-----------:|---------:|-----------:|
| 0   | 375.7 s | 70.5 s  | 125.2 s | 337 307 ms | 411 435 ms | 51 001 ms | 244 333 ms | 8 001 ms | 15 043 ms | 6 754 ms | 99.24 % |
| 1   | 292.9 s | 164.0 s | 132.8 s | 292 183 ms | 291 709 ms | **187 614 ms** | 6 662 ms | 202 ms | 5 658 ms | 317 ms | 87.11 % |
| 2   | **27.7 s** | 30.9 s | 4.1 s | 24 387 ms | 30 571 ms | **16 533 ms** | 3 321 ms | 1 012 ms | 1 185 ms | 630 ms | 98.86 % |
| 3   | 26.2 s | 30.7 s | 3.5 s | 23 919 ms | 28 093 ms | 16 538 ms | 3 091 ms | 1 060 ms | 1 007 ms | 666 ms | 98.93 % |
| 4   | 27.0 s | 30.5 s | 3.6 s | 23 778 ms | 29 964 ms | 16 471 ms | 3 084 ms | 1 007 ms | 969 ms | 678 ms | 98.94 % |

(`plugin_bootstrap` = `oc_gap__plugin_bootstrap`; all times summed across 2 cpuprofiles per rep — parent orchestrator + helper process — same as F01.)

**Comparison to F01 P2a baseline** (fresh profile every rep, same prompt shape, same model):

|                 | F01 P2a rep-0 (fresh profile) | F02 W1-lite rep-4 (warm shared profile) | Δ |
|-----------------|------------------------------:|----------------------------------------:|---:|
| wall            | 54.0 s                         | 27.0 s                                 | −50 % (Ollama warm) |
| active CPU      | 27 706 ms                      | 23 778 ms                              | −14 % |
| plugin_bootstrap | 17 844 ms                     | **16 471 ms**                          | **−8 %** |
| fs_io           | 4 139 ms                       | 3 084 ms                               | −26 % |
| json_parse      | 1 626 ms                       | 1 007 ms                               | −38 % |

## Interpretation

**Hypothesis H12 is refuted.** The plugin/jiti bootstrap cost is paid in full on **every process spawn** regardless of whether the profile was just wiped or has been warmed by 4 prior invocations. Under a maximally favourable "warm profile + warm OS page cache + warm Ollama" condition (rep-4), OpenClaw still burns ~16.5 s in `oc_gap__plugin_bootstrap`, within 8 % of the cold-profile F01 baseline.

**What DOES amortize** (reps 0-1 → reps 2-4):

- `runtime__fs_io`: 244 s → 3 s (**79× reduction**). The 244 s on rep-0 is OS page-cache misses on the first file reads of ~18 GB of `node_modules` + the gemma4 model weights. Once macOS caches these pages, subsequent reads are microseconds.
- `runtime__idle`: 411 s → 30 s (**14× reduction**). Almost all of this is Ollama's cold model-load latency (VRAM upload) on the first call. Subsequent calls hit a hot model.
- `runtime__v8_bootstrap`, `json_parse`, `json_schema_validate`, `runtime__gc`: all drop 6–8× from rep-0 to rep-4. These are mostly cache-miss penalties on first-touch, not jiti work.

**What does NOT amortize:**

- `oc_gap__plugin_bootstrap`: 51 s → 188 s → 16.5 s, then steady at 16.5 s for reps 2-4. The drop from rep-1 → rep-2 is the end of the page-cache warmup. **From rep-2 onward, every invocation re-pays ~16.5 s of jiti alias normalization + OpenClaw manifest loading in the process's own V8 heap.** This work is by construction not cacheable across processes — each fresh Node process has to rebuild the ESM alias table, load the plugin manifest, and instantiate the SDK graph.
- `oc_gap__module_resolution`, `oc_gap__path_ops`: warm reps run at the same rate as F01's P2a cold (within noise).

**The rep-1 anomaly** (188 s plugin_bootstrap) is worth flagging but secondary: it's ~3× larger than any other rep's plugin_bootstrap and simultaneously has the lowest classification rate (87.11 %, vs. 99 % for all others). Hypothesis: rep-1 is when jiti's on-disk TS transpilation cache is actually *written* — rep-0 was too I/O-bound for the write path to complete, so jiti lands the full bytecode+cache on rep-1, and subsequent reps read from it. This is speculative without tracing jiti's cache files directly; noting for follow-up.

## Implications for AgentMark verification

1. **F01's "65 % of per-turn CPU is jiti bootstrap" finding generalises to multi-turn workloads.** A 5-turn agent task pays 5 × ~16.5 s = **~82 s** of non-AgentMark-modelled jiti CPU before AgentMark's covered kernels do anything meaningful. For W1-algo-hard-* tasks that can run 15+ turns, the jiti bill is ~4 minutes of CPU per task.
2. **The only architectural mitigation is a daemon process.** OpenClaw's CLI architecture (`openclaw <subcommand>`, `openclaw agent --message`, `openclaw infer model run`) spawns a fresh Node process every invocation. There is no client-side daemon that agents talk to across turns. `openclaw gateway run` exists and may offer this, but it is a persistent server mode that would be scenario W6 (not yet piloted).
3. **`node_plugin_bootstrap` remains gap-candidate #1.** F01 called this a ~65 % gap in primitives; F02 confirms it's a **~16.5-second floor on every agent CLI turn** regardless of session/profile warmth. Its importance in the Phase G prioritisation should be promoted above all persona-only gaps.
4. **Benchmark-map predictions for W1-algo-* warrant a second look** before those scenarios are piloted. Any claim like "`orchestration_prompt` takes 15–20 % of W1-algo-hard CPU" is implicitly competing against a fixed ~82 s jiti floor per 5-turn run.

## Caveats

- **Single sweep (N=1 per rep).** No within-condition variance. Worth re-running, but the signal is >10× any plausible noise — the qualitative finding (reps 2-4 stable, rep-0/1 anomalous) is robust.
- **H-NAT (arm64 macOS) only.** RISC-V under H-QEMU is likely to make jiti's transpile cost relatively worse vs. Ollama latency, widening the gap further. Worth re-measuring there.
- **Page cache warmup is macOS-specific in absolute terms.** On a Linux box with different I/O behaviour, rep-0's 244 s of fs_io would look different, but the per-invocation plugin_bootstrap steady state would not change.
- **Did not test the `openclaw gateway run` daemon path.** That's a separate scenario (W6) and a separate experiment. If the gateway keeps a single process alive and per-turn agent calls proxy into it, plugin_bootstrap per turn would drop dramatically. That would be the first architectural path to amortization — to be tested in a follow-up.
