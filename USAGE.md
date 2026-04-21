# AgentMark — Usage & Profiling Guide

A hands-on walkthrough for (a) running the 59-benchmark AgentMark CPU suite, and (b) capturing hardware-counter / flamegraph / chronogram traces of real agent workloads with the same tooling the verification campaign (F01–F06) used.

If you want the *why* — which CPU operations AgentMark measures and why the Node.js runtime layer was added — read [README.md](README.md) first. This document covers *how*.

---

## Table of contents

1. [Prerequisites](#prerequisites)
2. [Build and run the benchmark suite](#build-and-run-the-benchmark-suite)
3. [Interpret the report](#interpret-the-report)
4. [Regression-diff two runs](#regression-diff-two-runs)
5. [Profile a real workload](#profile-a-real-workload)
   - [On Linux: `perf` hardware counters](#1-linux-hardware-counters--perf_ocsh)
   - [Anywhere: flame *graphs* (aggregated)](#2-flame-graphs-aggregated--flamegraphsh)
   - [Anywhere: flame *charts* (time-axis)](#3-flame-charts-time-axis--chronogrampy)
   - [End-to-end: all three views of one scenario](#4-end-to-end-all-three-views-of-one-scenario)
6. [Run a canonical verification scenario](#run-a-canonical-verification-scenario)
7. [Add your own benchmark](#add-your-own-benchmark)
8. [Troubleshooting](#troubleshooting)

---

## Prerequisites

| Component | Version | Purpose |
|---|---|---|
| CMake | ≥ 3.20 | Build system for the C++ benchmark binaries |
| C++ compiler | C++23 capable — GCC ≥ 13, Clang ≥ 16, Apple Clang ≥ 15 | Builds the 54 native kernels |
| Python | ≥ 3.9 | Harness (`agentmark.py`, data generators, `verification/tools/*.py`) |
| Perl | any modern | Required by `flamegraph.pl` (auto-fetched on first run) |
| `perf` | Linux only, `linux-tools-$(uname -r)` or `linux-tools-generic` | Hardware counters + call-graph capture |
| Node.js | ≥ v20 | Required only when profiling a Node-based workload (OpenClaw, LangChain-JS, Cursor CLI, …) |
| Ollama (optional) | any recent | Only needed when reproducing verification persona scenarios that make real LLM calls |

**Platforms that work end-to-end today**: Linux x86_64, Linux aarch64, macOS arm64 (Apple Silicon), macOS x86_64 (Intel). Windows has not been tested; the benchmark binaries should build but the profiling tools assume POSIX shells.

Clone and cd into the repo:

```bash
git clone <repo-url> AgentMark
cd AgentMark
```

### Portability: environment variables (the verification harness only)

The `verification/` harness does not hardcode any machine-specific paths. A small shared helper (`verification/tools/_bootstrap.sh`, auto-sourced by every `run_*.sh`) resolves Python, pytest, platform tag, and the OpenClaw install location at runtime. You usually do **not** need to set anything; defaults work on a fresh clone. Override only when you want non-default behavior.

| Variable | Default | Purpose |
|---|---|---|
| `AGENTMARK_PY` | `<repo>/.venv/bin/python` → `/tmp/agentmark-validate/.venv/bin/python` (legacy) → `python3` on PATH | Python interpreter used by every harness script |
| `AGENTMARK_PYTEST` | same chain, ending at `pytest` on PATH | pytest binary used by W1-algo verification and `_reference_solutions/validate.sh` |
| `AGENTMARK_PLATFORM` | `H-<os>-<arch>` — e.g. `H-linux-x86_64`, `H-macos-arm64` | Platform tag baked into `runs/<scenario>/<PLATFORM>/live/rep-NN/`. Set this to `H-NAT` if you want to reproduce the exact path layout from the F01–F08 findings on your own hardware |
| `AGENTMARK_VENV` | *(unset)* | If set, `$AGENTMARK_VENV/bin/python` / `.../bin/pytest` are used as the first choice in the resolution chain |
| `AGENTMARK_TMPDIR` | `$TMPDIR` (macOS) → `/tmp` (Linux) | Root for scenario scratch directories (e.g. `$AGENTMARK_TMPDIR/agentmark-w1-algo-sweep`) |
| `AGENTMARK_OPENCLAW_MODULES` | probed in this order: `npm root -g` → `/opt/homebrew/lib/node_modules/openclaw/node_modules` (brew ARM) → `/usr/local/lib/node_modules/openclaw/node_modules` (brew Intel) → `/usr/lib/node_modules/openclaw/node_modules` (Linux) → resolved from `$(which openclaw)` (nvm/volta/asdf) | Path to OpenClaw's installed `node_modules/`. Needed by the N-track `N1_spawn_storm.sh` only; other scripts just need `openclaw` on PATH |

To see everything resolve live on your box:

```bash
bash -c '. verification/tools/_bootstrap.sh && env | grep ^AGENTMARK_'
```

**Historical continuity.** If you want your runs to land under `runs/*/H-NAT/` (matching the F01–F08 findings written on the original verification host), export `AGENTMARK_PLATFORM=H-NAT` once in your shell profile. Otherwise every host gets its own distinct subtree automatically.

---

## Build and run the benchmark suite

### 1. Build the C++ benchmarks

```bash
python3 agentmark.py build
```

This drives CMake, fetches external dependencies (nlohmann/json, RE2, simdjson, hnswlib, SQLite, cmark, dtl, valijson, stb, tree-sitter, WAMR), and produces one executable per benchmark under `build/benchmarks/<tier>/<name>`. First build takes ~3-5 minutes; incremental builds take seconds.

Optional: choose the compiler profile ([README.md § SPEC-Inspired Configuration](README.md#spec-inspired-configuration) has the full reference):

```bash
python3 agentmark.py build --profile peak     # -O3 -ffast-math -flto
python3 agentmark.py build --profile base     # -O2, portable (default)
```

### 2. Generate input data

Benchmarks read from `data/<format>/<size>/`. Generators are deterministic — same seed, same output bytes, cross-platform.

```bash
python3 agentmark.py gen-data --size test     # ~30 s, KB–MB inputs, for development
python3 agentmark.py gen-data --size ref      # ~5-10 min, MB–GB inputs, for publishable runs
```

Only run `gen-data` once per size class; the data is stable across harness invocations.

### 3. Run the benchmarks

The harness runs each binary, captures wall/user/sys time and stdout, validates the `verification` JSON line against `golden/`, and aggregates into a report.

```bash
# Fast iteration — test size, all 59 benchmarks, ~2-3 min on a recent laptop
python3 agentmark.py run --skip-integrity --report build/results.json

# One-shot build + run
python3 agentmark.py run-all --skip-integrity --report build/results.json

# Publishable — ref size, larger datasets, longer timeouts
python3 agentmark.py run --size ref --skip-integrity \
    --timeout 600 --report build/results_ref.json
```

Key flags:

| Flag | Effect |
|---|---|
| `--size test \| ref` | Input size class (default `test`) |
| `--threads N` | Cap per-benchmark thread count (default: all cores) |
| `--bind sequential \| numa \| none` | Pin threads (SPEC-style) |
| `--profile base \| peak` | Recompile with that profile before running |
| `--timeout S` | Per-benchmark wall timeout in seconds |
| `--skip-integrity` | Skip SHA-256 source manifest check (faster iteration) |
| `--only NAME,…` | Run only a comma-separated subset |
| `--report PATH` | Write aggregated JSON report |

### 4. Produce a report

```bash
# Machine-readable (default — written by --report during run)
cat build/results.json | python3 -m json.tool | less

# HTML dashboard
python3 agentmark.py report build/results.json --html build/report.html
open build/report.html            # macOS
xdg-open build/report.html        # Linux

# Share-ready ZIP (includes machine info + golden diffs)
python3 agentmark.py publish --result build/results.json --output results.zip
```

---

## Interpret the report

The top-level number is the `agentmark_score` — a weighted geometric mean of per-benchmark normalized scores (0–100). Higher is better. Weights reflect measured share of real agent CPU (see [README.md § Scoring](README.md#scoring)).

Per-benchmark row shape in `results.json`:

```jsonc
{
  "name": "q4_gemv",
  "tier": "micro",
  "wall_s": 3.812,
  "user_cpu_s": 3.790,
  "max_rss_kb": 48792,
  "threads": 1,
  "verification": { "passed": true, "golden_sha": "..." },
  "metric": { "ops_per_s": 1_420_000, "score_norm": 62.4, "weight": 0.10 }
}
```

What each tier tells you:

- **Micro-tier score** (25 benchmarks). Raw kernel throughput. Moves with CPU microarchitecture: IPC, SIMD width, L2/L3 bandwidth, branch predictor quality. A patch that changes only this tier likely landed inside a tight loop.
- **Component-tier score** (29 benchmarks). Multi-stage subsystems. Moves with memory hierarchy, allocator quality, syscall latency, Node runtime (for the six Node-layer benchmarks). A patch that changes only this tier likely changed allocation patterns, lock contention, or syscall behavior.
- **E2E-tier score** (5 benchmarks). Full pipelines. Moves when either of the above do, plus pipeline scheduling and inter-stage buffering. The most "real-world" signal but also the noisiest.

Look at tier scores *separately* before looking at the composite — a regression that shows up only at E2E without changing micro / component almost always means a scheduling or blocking issue, not a kernel regression.

---

## Regression-diff two runs

```bash
# Fail CI if any benchmark is >10 % slower than baseline
python3 agentmark.py compare \
    --baseline baseline_results.json \
    --current  build/results.json \
    --threshold 0.10
```

Exit code 0 = within threshold, 1 = regression, 2 = improvement beyond threshold (flagged for review). Prints a table grouped by tier with per-benchmark delta %.

For sharper regression hunts, pair `compare` with `--only` to re-run a narrow subset at `ref` size.

---

## Profile a real workload

This is the "hardware-behavior under actual use" half of the docs. Three tools, three questions:

| Question | Tool | Platform |
|---|---|---|
| IPC / cache-miss / branch-miss / TLB numbers? | `perf_oc.sh` | Linux |
| Where did CPU go, aggregated? (flame *graph*) | `flamegraph.sh` | macOS, Linux, any browser |
| When did each call happen? (flame *chart*, X-axis = wall time) | `chronogram.py` | macOS, Linux (any `.cpuprofile` or `perf script`) |

All three tools are self-contained Python / Bash under [`verification/tools/`](verification/tools/) and do not require AgentMark itself to be built.

### 1. Linux hardware counters — `perf_oc.sh`

Captures the numbers a microarchitect wants to see. Wraps `perf stat` (low-overhead counter multiplexing) *and* `perf record -g` (sampled call-graph), run as two separate invocations so the stat numbers are not perturbed by the sampling interrupt.

```bash
verification/tools/perf_oc.sh -o out/perf -- \
    openclaw --profile bench-p2a infer model run \
        --model ollama/gemma4:latest --prompt PING --max-tokens 5
```

Artifacts under `out/perf/`:

```
perf_stat.json     parsed counters — ipc, cache_miss_pct, branch_miss_pct,
                   dtlb_load_misses, itlb_load_misses, task_clock_ms, ctx
perf_stat.csv      raw `perf stat -x,` (one event per row)
perf_stat.txt      human-readable perf stat
perf.data          sampled call-graph binary
perf.script        perf.data → text (input to chronogram.py)
perf.folded        stackcollapse-perf.pl output (input to flamegraph.pl)
perf_cmd.txt       exact command that was profiled
```

Useful flags:

```bash
--freq 1999           # sample 1999 Hz instead of 999
--call-graph fp       # frame pointers instead of DWARF (faster, less accurate)
--no-record           # skip phase 2 (stat only)
--no-stat             # skip phase 1 (record only)
--events "<list>"     # override default event set
```

The default event set covers `cycles,instructions,cache-{references,misses},branch-{instructions,misses},dTLB-load-misses,iTLB-load-misses,task-clock,context-switches,page-faults`. Override via `--events` if your CPU exposes architecture-specific PMUs (e.g. Apple-silicon Linux, Ampere, AMD Zen-specific counters).

**Required kernel setting**: call-graph capture needs `kernel.perf_event_paranoid ≤ 1`:

```bash
sudo sysctl -w kernel.perf_event_paranoid=1      # this session
echo 'kernel.perf_event_paranoid = 1' | sudo tee /etc/sysctl.d/90-perf.conf
```

### 2. Flame graphs (aggregated) — `flamegraph.sh`

A flame graph answers "where did total CPU go" — aggregated across the whole run, frames sorted alphabetically, one box per unique stack. Classic Brendan Gregg SVG.

```bash
# From a Node .cpuprofile (macOS, Linux, Windows — any device that ran Node)
verification/tools/flamegraph.sh \
    runs/W1-repo/H-NAT/live/rep-00/profiles/*.cpuprofile \
    -o runs/W1-repo/H-NAT/live/rep-00/flamegraph.svg \
    --title "W1-repo rep-0"

# From a Linux perf capture
verification/tools/flamegraph.sh out/perf/perf.data \
    -o out/perf/flamegraph.svg

# Merge many profiles into one aggregated view
verification/tools/flamegraph.sh --merge \
    runs/W1-algo-*/rep-*/profiles/*.cpuprofile \
    -o runs/W1-algo/merged-flamegraph.svg
```

First invocation auto-fetches `github.com/brendangregg/FlameGraph` into `verification/tools/third_party/FlameGraph/`. Subsequent runs use the cached copy and are offline-safe. Output SVGs have embedded JS for search / zoom / click-to-drill — open them in any browser.

### 3. Flame charts (time-axis) — `chronogram.py`

Our own implementation, since flame *graphs* drop time. A flame *chart* keeps wall-clock order: X-axis = absolute time, Y-axis = stack depth, every call is its own rectangle. You can see bootstrap at the left, GC spikes in the middle, an SSE parse at the right.

```bash
# From V8 .cpuprofile(s) — macOS / Linux / anywhere
verification/tools/chronogram.py \
    runs/W1-repo/H-NAT/live/rep-00/profiles/*.cpuprofile \
    -o runs/W1-repo/H-NAT/live/rep-00/chronogram.svg

# Crop to a specific window + drop sub-millisecond noise
verification/tools/chronogram.py profile.cpuprofile \
    --from-ms 5000 --to-ms 8000 --min-span-us 1000 \
    -o zoom.svg

# From a Linux perf capture (needs perf.script produced by perf_oc.sh)
verification/tools/chronogram.py \
    --perf-script out/perf/perf.script --perf-pid 12345 \
    -o out/perf/chronogram.svg

# Keep every frame (default drops depth ≥ 64)
verification/tools/chronogram.py profile.cpuprofile --max-depth 0 -o full.svg
```

Reading the output:

- **Color** is a deterministic hash of `functionName@module`. Same function keeps the same color across runs, so before / after is a visual diff.
- **Span width** is wall-clock duration. A box that spans the whole chart is work active through the whole run; a thin box is a one-off call.
- **Stack depth** grows downward from the root. Frame at row 0 is what was on top of the stack at the root level; frame at row N means "was called from the chain above it and ran for this span of time".
- **Hover** any span for the full frame identity + duration. The `<title>` child is what the browser shows; no JS is used.

Span construction uses a longest-common-prefix walk over consecutive samples (same technique chrome://tracing applies to thread-merge). See the docstring at the top of `chronogram.py` for the exact algorithm and time math.

### 4. End-to-end: all three views of one scenario

This is the common recipe — profile, then look at it from every angle:

```bash
SCENARIO=W1-algo-easy-01
REP_DIR=verification/runs/$SCENARIO/H-NAT/live/rep-00

# 1. Run under the canonical verification harness (wraps node --cpu-prof +
#    sentinel + classification). Emits profiles/*.cpuprofile and run.json.
verification/tools/run_scenario.py $SCENARIO --rep 0

# 2. Aggregated flame graph — "where does CPU go"
verification/tools/flamegraph.sh $REP_DIR/profiles/*.cpuprofile \
    -o $REP_DIR/flamegraph.svg --title "$SCENARIO rep-0"

# 3. Time-axis flame chart — "when does each call happen"
verification/tools/chronogram.py $REP_DIR/profiles/*.cpuprofile \
    -o $REP_DIR/chronogram.svg

# 4. Linux only: hardware counters + perf-based flame{graph,chart}
verification/tools/perf_oc.sh -o $REP_DIR/perf -- \
    openclaw --profile bench-$SCENARIO infer model run \
        --prompt "..." --max-tokens 16
verification/tools/flamegraph.sh  $REP_DIR/perf/perf.data \
    -o $REP_DIR/perf/flamegraph.svg
verification/tools/chronogram.py  --perf-script $REP_DIR/perf/perf.script \
    -o $REP_DIR/perf/chronogram.svg

# Open everything in a browser
open $REP_DIR/flamegraph.svg $REP_DIR/chronogram.svg $REP_DIR/perf/*.svg
```

All SVGs are self-contained: no external JS, no CDN, no network fetch on open. Tested on macOS Safari, Linux Firefox, mobile Chrome.

---

## Run a canonical verification scenario

The harness under `verification/tools/` can reproduce any of the F01–F06 measurement scenarios on your own hardware. Useful for "do the published numbers hold on my CPU?".

```bash
# Single scenario, single repetition
verification/tools/run_scenario.py P2a --rep 0 --platform MY-HOST --mode live

# Dry-run (just print the plan)
verification/tools/run_scenario.py W1-algo-easy-01 --rep 0 --dry-run

# Skip the analysis pass (iterate on patterns.json)
verification/tools/run_scenario.py P2a --rep 0 --no-analyze
```

Outputs land under `verification/runs/<scenario>/<platform>/<mode>/rep-<NN>/`:

```
plan.json          what the dispatcher decided to run
run.json           wall/user/sys/RSS + success classification
analysis.json      per-function self-time bucketed against AgentMark kernels
profiles/*.cpuprofile   raw V8 CPU profiles (one per `node --cpu-prof` file)
stdout.log         stdout captured from the subject process
stderr.log         stderr captured from the subject process
```

Once captured, feed them to the profiling tools above for flame graph / chronogram views. To reproduce an entire finding (e.g. F06's 55-run persona coverage sweep), the batch scripts under `verification/tools/run_*.sh` wire several scenarios together — they are one-liners around `run_scenario.py`.

**Prereqs for the live mode**: OpenClaw installed, Ollama running on `localhost:11434` with the models named in `scenarios.md` pulled (default: `gemma4:latest`, `nomic-embed-text`).

---

## Add your own benchmark

End-to-end outline — full reference is [CONTRIBUTING.md](CONTRIBUTING.md).

1. **Prove the gap exists** (required). Add a verification scenario under `verification/scenarios.md` that exercises the CPU pattern you want to cover. Run it through the measurement harness; confirm the hot functions are not classified by `verification/tools/patterns.json`.
2. **Write the benchmark**. Drop a C++ source file in `benchmarks/<tier>/<name>.cpp`. Use `benchmarks/common/` for timer / output / verification plumbing. Emit one JSON line on stdout with a `verification` object of integer / bool / string values.
3. **Register it**. Add the benchmark name to `harness/config.py`, update `data/generators/gen_<name>.py` if it needs external data, and add the expected `verification` block to `golden/<tier>/<name>.json`.
4. **Weight it**. Edit the scoring table in `harness/reporter.py`. Weights are in [0.02, 0.12]; base your choice on the measured share of active CPU from step 1.
5. **Document it**. Add a row to the appropriate tier table in [README.md](README.md) with a one-sentence architectural framing (memory-bound? branch-heavy? SIMD-loaded?). Add the verification row to `verification/benchmark-map.json`.
6. **Validate**. Run `python3 agentmark.py run-all --skip-integrity` locally, then `python3 agentmark.py compare` against a previous baseline to make sure your benchmark is not accidentally affecting others.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `perf: Permission denied` on Linux | `sudo sysctl -w kernel.perf_event_paranoid=1` (or run `perf_oc.sh` under sudo) |
| `perf` missing | `sudo apt install linux-tools-$(uname -r) linux-tools-generic` on Debian/Ubuntu; `sudo dnf install perf` on Fedora |
| `flamegraph.sh` hangs on first run | It is cloning `FlameGraph` from GitHub. Pre-populate `verification/tools/third_party/FlameGraph/` from a local checkout if you are offline |
| Chronogram SVG is 20 MB and won't open | Lower depth (`--max-depth 32`), drop noise (`--min-span-us 2000`), or crop a window (`--from-ms X --to-ms Y`). A 60-second capture at depth 150 is the worst case |
| `chronogram.py: parsed 0 samples` from perf.script | Re-record with `--call-graph dwarf` or `--call-graph fp`; default "no call graph" samples don't contain stacks |
| Benchmark binary missing after `run` | Re-run `python3 agentmark.py build`; some CI caches drop `build/` |
| Scoring changes drastically after adding `gen-data --size ref` | Expected — `ref` exercises cold caches and larger working sets; the `test`-size score is for CI only and is not comparable to `ref`-size numbers |
| `Invalid golden` after an intentional verification change | Re-generate goldens via `python3 agentmark.py update-golden --only <name>` (see [CONTRIBUTING.md](CONTRIBUTING.md)) |
| macOS: `cppcompiler error: 'c++23' is not valid` | Update Xcode command-line tools (`xcode-select --install`); Apple Clang needs ≥ 15 |
| `[bootstrap] ERROR: no python3 found on PATH` from a `run_*.sh` | No Python interpreter resolvable. Install Python 3.9+, create a venv at `<repo>/.venv`, or `export AGENTMARK_PY=/path/to/python3` |
| `[N1] OpenClaw node_modules not found` | OpenClaw not installed globally on this machine, or installed via an unusual prefix. Install (`npm install -g ...` or `brew install openclaw`), or `export AGENTMARK_OPENCLAW_MODULES=/path/to/openclaw/node_modules` |
| Runs landing under `runs/*/H-macos-arm64/...` but the findings reference `runs/*/H-NAT/...` | Intentional: `AGENTMARK_PLATFORM` now defaults to `H-<os>-<arch>` so different hosts don't collide. `export AGENTMARK_PLATFORM=H-NAT` to restore the original layout |
| `run_persona_simple.sh` / `run_w5.sh` write to `/var/folders/.../T/...` (macOS) instead of `/tmp/...` | macOS sets `$TMPDIR` to a per-user sandbox; the harness honors it. `export AGENTMARK_TMPDIR=/tmp` to force the Linux-style path |

Anything unexplained — open an issue with the output of `python3 agentmark.py run --skip-integrity --report results.json` and the relevant `profile_oc.py` / `perf_oc.sh` artifacts attached; the verification tools are the canonical repro format.
