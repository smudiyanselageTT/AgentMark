# F04-appendix — W1-algo-easy-01 first persona pilot

**Date:** 2026-04-17
**Scenario:** W1-algo-easy-01 (two-sum, easiest tier, 8/8 expected pass count)
**Model:** `ollama/gemma4:latest` (auto-fallback chain: ollama → openai)
**Transport:** `--local` (direct, not gateway)
**Workspace:** `/tmp/agentmark-w1-algo-easy-01/workspace/{README.md,solution.py,test_solution.py,expected_pass_count}`

This appendix covers the first persona-layer measurement. The headline finding
is **not the run's success rate** — it's the kernel breakdown.

## Rep-0 result (single rep at writeup time)

| Metric             | Value         | Notes                                      |
|---|---|---|
| `wall`             | 79.9 s        | total cold-start + agent reasoning + tool calls |
| `user_cpu`         | 38.1 s        | active CPU time across the openclaw process tree |
| `sys_cpu`          | 7.2 s         | system call overhead                       |
| `rss_max`          | 1 041 MB      | peak resident memory                       |
| `classification`   | `valid`       | sentinel `^W1-algo-easy-01-DONE$` matched  |
| **independent pytest verify** | **8/8 passed**  | the agent's solution.py is correct |
| Turns to converge  | 1             | model nailed canonical O(n) hashmap on first attempt |
| Tool calls observed| `read_file`, `edit_file`, `shell_exec` (failed) |

### What the model actually did

1. Read `workspace/README.md` and `workspace/solution.py` (the stub).
2. Wrote a correct O(n) hashmap implementation of `two_sum` to `workspace/solution.py`.
3. Tried to run `pytest workspace/test_solution.py -q` via the shell tool → **failed:**
   `zsh:1: command not found: pytest`. The agent shell does not inherit the
   verification venv where pytest lives.
4. Spent several reasoning turns trying to recover (considered `pip install`,
   considered `pty=true`, etc.). All shell attempts continued to fail because
   the underlying environment doesn't have pytest available.
5. **Declared `W1-algo-easy-01-DONE` anyway**, on the basis that the implemented
   code was functionally correct relative to the README, even though it could
   not validate via the prescribed test harness.

The **harness post-check** runs pytest under the verification venv (where it is
installed) and confirms 8/8 tests pass. So the per-design double-check resolves
this run as `valid + solved`.

### Two methodological findings (independent of the kernel breakdown)

1. **Tool-environment provisioning is a real concern for persona scenarios.** The
   agent shell tool runs in a clean environment that does not see the
   verification harness's Python venv. For W1-algo this is benign (the harness
   can post-validate). For W1-repo, W3, W5 it is critical — those scenarios
   *require* shell tools to execute domain commands (`git`, `rg`, `pytest`,
   `npm`, `find`, etc.) and a missing PATH entry will silently produce
   "valid + unsolved" runs that look like model failures but are actually
   environment failures.

   **Action:** add a `tools/agent_env.sh` that the harness sources before
   spawning openclaw, or pass a curated `PATH` via openclaw's agent config.

2. **The success signature alone is insufficient ground truth** — confirms what
   the prompts.md design already states. In this run, `^W1-algo-easy-01-DONE$`
   matched even though the agent never proved success. The harness's
   independent pytest run is what makes this a `valid + solved` rather than a
   `valid + unsolved` outcome. The verification design is correct; this run
   would have been silently mis-scored under a sentinel-only design.

## Headline finding: persona kernel breakdown

CPU breakdown of the **active 28.6 s** (excluding the 130 s of `(idle)` while
waiting for Ollama generation):

| Bucket                              | Self-time | % of active | AgentMark? |
|---|---|---|---|
| **`oc_gap__plugin_bootstrap`**      | 18 220 ms | **63.8 %**  | **gap**    |
| `runtime__fs_io`                    |  4 477 ms | 15.7 %      | runtime    |
| `json_parse`                        |  1 837 ms |  6.4 %      | yes        |
| `oc_gap__module_resolution`         |  1 281 ms |  4.5 %      | gap        |
| `oc_gap__path_ops`                  |  1 069 ms |  3.7 %      | gap        |
| `runtime__gc`                       |    664 ms |  2.3 %      | runtime    |
| `json_schema_validate`              |    441 ms |  1.5 %      | yes        |
| `runtime__v8_bootstrap`             |    135 ms |  0.5 %      | runtime    |
| `runtime__program`                  |    124 ms |  0.4 %      | runtime    |
| `rag_embedding`                     |    110 ms |  0.4 %      | yes        |
| `runtime__child_process`            |     76 ms |  0.3 %      | runtime    |
| `regex_extract`                     |     49 ms |  0.2 %      | yes        |
| `provider_roundtrip`                |     42 ms |  0.1 %      | (close)    |
| `markdown_parse`                    |      9 ms |  < 0.1 %    | yes        |
| `memory_sqlite`                     |      2 ms |  < 0.1 %    | yes        |
| `orchestration_prompt`              |      2 ms |  < 0.1 %    | (close)    |
| `markdown_tool_extract`             |      1 ms |  < 0.1 %    | yes        |

**Roll-up:**

| Family                          | Active CPU | % of active |
|---|---|---|
| oc_gap__* (the four jiti-related kernels) | 20 649 ms | **72.2 %** |
| runtime (idle, gc, v8, child_process)     |  5 476 ms | 19.2 %     |
| AgentMark-relevant kernels (combined)     |  2 491 ms |  8.7 %     |
| Other / unclassified                      |    < 1 %  |            |

### What this means

This is the **first persona measurement** that confirms a hypothesis F01-F03
implied but couldn't fully establish: **AgentMark's current benchmark
catalogue does not address the kernels that actually consume CPU when
OpenClaw runs a real persona scenario on H-NAT.**

- 72 % of active CPU is the four `oc_gap__*` kernels we already characterized
  in F01-F03 as missing from AgentMark.
- 19 % is generic Node runtime (gc, v8 bootstrap, child_process).
- The combined AgentMark-relevant work (`json_parse`, `json_schema_validate`,
  `rag_embedding`, `regex_extract`, `markdown_*`, `memory_sqlite`,
  `orchestration_prompt`, `markdown_tool_extract`) is **8.7 %** of active CPU,
  with `json_parse` doing 75 % of that all by itself.
- **Persona-specific work** (`orchestration_prompt`, `markdown_tool_extract`,
  `rag_embedding`, `memory_sqlite`) — the kernels you'd expect to dominate an
  agentic-AI persona — accounts for **0.4 % of active CPU combined**.

The 64 %/63.8 % share for `plugin_bootstrap` is essentially identical to what
F01 reported for the trivial primitives scenarios (~65 %). This means the
bootstrap floor is not amortized away by the persona-layer agent work; it's
just as dominant on a 79-second multi-turn agent run as it is on a 47-second
"reply with ok" run.

### Why this is the most important Phase D finding so far

Until this run, the working hypothesis was:
> Primitives have outsized bootstrap cost because there's so little real work
> to compete with. Persona scenarios should look different — the model
> reasoning + tool calls + transcript management should dominate.

This run **falsifies** that hypothesis for at least one persona scenario
(W1-algo-easy-01). The bootstrap floor stays dominant in absolute terms even
when actual persona work is happening, because the persona work itself is
mostly inside the LLM (which we measure as `(idle)` while waiting on Ollama)
rather than in OpenClaw's CPU.

**Implication for AgentMark.** A benchmark suite that is positioned as
representative of "agentic AI workloads" but whose kernels collectively cover
< 9 % of active CPU on the most-popular open-source agentic AI tool is not
representative in the empirical sense. AgentMark's value as a benchmark suite
depends on either:
(a) extending the catalogue to include the four `oc_gap__*` kernels — most
    importantly `node_plugin_bootstrap` (jiti TS-on-demand normalization) — so
    that they are measured proportionally to their real share, or
(b) making explicit that AgentMark models the *peak inference work* of an
    agent (which is genuinely model-internal and platform-relevant), not the
    *aggregate CPU* of a real-world deployment, and that the host-CPU profile
    of a deployment is dominated by the launcher's per-process startup tax.

Both framings are defensible — but they cannot be left implicit.

## Per-rep summary (n = 3, success rate 3/3)

| Rep | wall    | user_cpu | sys_cpu | classification | pytest | PB total | PB % of active CPU | json_parse |
|---|---|---|---|---|---|---|---|---|
| 0 (cold)  | 79.9 s | 38.1 s | 7.2 s | valid | 8/8 | 18 220 ms | 63.8 % | 1 837 ms |
| 1 (warm)  | 40.5 s | 35.3 s | 4.5 s | valid | 8/8 | 18 060 ms | 66.1 % | 1 718 ms |
| 2 (warm)  | 45.1 s | 36.5 s | 4.9 s | valid | 8/8 | 18 495 ms | 66.3 % | 1 780 ms |

### 3-rep stats

| Metric             | Mean    | σ      | σ as %  |
|---|---|---|---|
| `wall` (3-rep)     | 55.2 s  | 17.6 s | 32 %    |
| `wall` (warm only) | 42.8 s  | 2.3 s  | 5.4 %   |
| `user_cpu`         | 36.6 s  | 1.2 s  | 3.2 %   |
| `plugin_bootstrap` total | 18 258 ms | 180 ms | 1.0 %   |
| `plugin_bootstrap` % of active | **65.4 %** | **1.1 pp** | **1.7 %** |
| `json_parse`       | 1 778 ms | 49 ms | 2.7 %   |

**Conclusions:**

1. **Success rate on the easiest persona scenario is 100 % (3/3).** `gemma4`
   reliably writes the canonical O(n) hashmap solution on the first attempt.
   The agent does *not* successfully validate via the shell tool (pytest is
   missing from its PATH) but the solution it commits to disk is correct, and
   the harness's independent post-check resolves the run as `valid + solved`
   in all three reps.
2. **Cold-vs-warm gap is large in wall (40 s → 80 s) but small in CPU
   (35.3 s → 38.1 s, +8 %).** The cold run pays an extra 40 s of `(idle)`
   waiting for Ollama to load `gemma4` into memory; the CPU work itself is
   nearly invariant.
3. **`plugin_bootstrap`'s share of active CPU is 65.4 % ± 1.1 pp across all
   three reps.** This share is *higher* than F01's 63.8 % because the persona
   work is itself ~7 % of active CPU and so the bootstrap takes a slightly
   larger relative share. The absolute bootstrap CPU is steady at
   18 258 ms ± 180 ms (σ = 1.0 %).
4. **The variance bars on persona-layer CPU are as tight as the primitives
   variance bars** (1-3 %). This means the persona-layer measurement is
   stable enough to detect a 5-10 % regression with a 3-rep sample size.

## Replay

```bash
bash /tmp/w1algo_run2.sh   # rep 0 (full setup + measurement)
bash /tmp/w1algo_reps.sh   # reps 1 + 2 (re-uses w1algo agent + auth)
```

Per-rep artefacts at:

- `runs/W1-algo-easy-01/H-NAT/live/rep-{00,01,02}/run.json`        — wall / cpu / classification
- `runs/W1-algo-easy-01/H-NAT/live/rep-{00,01,02}/analysis.json`   — kernel breakdown
- `runs/W1-algo-easy-01/H-NAT/live/rep-{00,01,02}/stdout.log`      — full agent transcript
- `runs/W1-algo-easy-01/H-NAT/live/rep-{00,01,02}/pytest_verify.log` — independent test_solution result
