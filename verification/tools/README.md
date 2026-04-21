# AgentMark Verification Harness

Phase C tooling: take the scenario catalogue in `../scenarios.md` / `../prompts.md`
and turn it into measurable runs that populate `../runs/<scenario>/<platform>/<mode>/rep-<NN>/`.

## Files

| File | Role |
|---|---|
| `profile_oc.py` | Wraps a single command under Node `--cpu-prof`, captures wall / user-CPU / sys-CPU / max-RSS, checks success pattern + sentinel + optional pytest gate, emits `run.json`. |
| `analyze_oc.py` | Parses the `.cpuprofile` files in a run directory, aggregates self-time by (function, module), classifies each hot function against AgentMark benchmark IDs via `patterns.json`, emits `analysis.json`. |
| `run_scenario.py` | Scenario dispatcher. Given a scenario ID (e.g. `P2a`, `W1-algo-easy-01`, `B2`), assembles the canonical command and calls `profile_oc.py` + `analyze_oc.py`. |
| `patterns.json` | Regex patterns mapping V8 call-frame function / module names to AgentMark benchmark IDs. Seed set; grows empirically. |
| `perf_oc.sh` | **Linux `perf` wrapper**. Runs the command twice: once under `perf stat` (IPC, cache-miss %, branch-miss %, TLB, task-clock, ctx-switches), once under `perf record -g --call-graph dwarf -F 999`. Emits `perf_stat.{txt,csv,json}`, `perf.data`, `perf.script`, and (if FlameGraph is installed) `perf.folded`. |
| `flamegraph.sh` | **Cross-platform flamegraph driver**. Accepts `.cpuprofile` (V8 / Node — macOS, Linux, Windows), `.data` / `.script` (Linux perf), or `.folded` (pre-collapsed). Auto-fetches Brendan Gregg's `FlameGraph` scripts on first run. Output is a single self-contained interactive SVG. |
| `cpuprofile_to_folded.py` | Helper: V8 `.cpuprofile` → Brendan Gregg folded stacks. Used by `flamegraph.sh`; also handy when feeding speedscope / inferno. |
| `chronogram.py` | **Custom time-axis flame *chart*** — our own implementation, not an aggregated flamegraph. X-axis is wall-clock time, each call gets its own rectangle, stack depth runs down the Y-axis. Accepts V8 `.cpuprofile` or Linux `perf script` text. Produces a self-contained SVG with hover tooltips. |

## Run a scenario

```bash
tools/run_scenario.py P2a --rep 0 --platform H-NAT --mode live
# writes runs/P2a/H-NAT/live/rep-00/{plan,run,analysis}.json + profiles/*.cpuprofile
```

Dry-run (just prints the plan, does not spawn):

```bash
tools/run_scenario.py W1-algo-easy-01 --rep 0 --dry-run
```

Skip analysis (useful while iterating on patterns):

```bash
tools/run_scenario.py P2a --rep 0 --no-analyze
```

## Profile an arbitrary command

`profile_oc.py` is standalone and does not depend on the dispatcher. Useful
for investigating one-off invocations:

```bash
tools/profile_oc.py \
  --scenario smoke --platform H-NAT --mode none --rep 0 \
  --out-dir /tmp/smoke \
  -- openclaw --version
```

## Scenarios implemented today

- **P1** — cold-start (`rm -rf ~/.openclaw-bench-P1-rN` → `infer model run --max-tokens 1`)
- **P2a** — turn-short (PING → PONG, max_tokens=5)
- **P2b** — turn-long (500-word RISC-V brief, max_tokens=600)
- **W1-algo-{easy,med,hard}-{01..09}** — nine LeetCode-style coder problems; copies `fixtures/leetcode/NN-slug/` into an ephemeral `workspace/`, runs the agent, then runs `pytest test_solution.py -q` to gate `valid+solved` vs `valid+unsolved`
- **B1 / B2 / B3** — backend via `curl $LLAMA_SERVER_URL/v1/completions` (requires `llama-server` running; set `LLAMA_SERVER_URL`)

Scenarios **not yet implemented**:

- P3a/P3b — need pre-seeded session fixtures (s3)
- W1-repo — needs pinned lodash workspace (s3)
- W2a/W2b — needs `fixtures/web/` (s3)
- W3a/W3b — needs `fixtures/enron-100/` (s3)
- W4a/W4b — needs `fixtures/videos/` + `openclaw infer audio` (s3 + s10)
- W5a — needs `nomic-embed-text` pulled in Ollama (s9)
- W6 — needs WS load generator tool

## `run.json` schema v1

```jsonc
{
  "schema_version": "1",
  "scenario": "P2a",
  "platform": "H-NAT",
  "mode": "live",
  "repetition": 0,
  "command": ["openclaw", "--profile", "bench-P2a-r0", "...", "..."],
  "started_at": "2026-04-17T10:00:00Z",
  "finished_at": "2026-04-17T10:00:49Z",
  "wall_s": 49.02,
  "user_cpu_s": 36.51,
  "sys_cpu_s": 2.31,
  "max_rss_bytes": 412340000,
  "exit_code": 0,
  "success_signature": {"pattern": "\\bPONG\\b", "matched": true},
  "sentinel":          {"token": "BENCH-P2a-7f9c1b3d", "echoed": true},
  "pytest":            {"executed": false, "passed": null, "failed": null, "expected": null},
  "classification": "valid",          // one of: error | drift | valid | valid+solved | valid+unsolved
  "artifacts": {
    "stdout": "stdout.log",
    "stderr": "stderr.log",
    "cpuprofiles": ["CPU.20260417.100000.12345.0.001.cpuprofile"],
    "pytest_log": null,
    "trace_events": null
  },
  "environment": {
    "openclaw_version": "2026.4.15",
    "node_version":     "v25.1.0",
    "python_version":   "3.12.1",
    "os":               "Darwin 25.4.0",
    "arch":             "arm64",
    "hostname":         "...",
    "cpu_count":        14
  }
}
```

## `analysis.json` schema v1

```jsonc
{
  "schema_version":       "1",
  "run_dir":              "runs/P2a/H-NAT/live/rep-00",
  "cpuprofile_files":     [{"file": "...", "nodes": 1234, "samples": 5678, "duration_us": 49000000}],
  "total_self_us":        123456789,
  "classified_self_us":   98765432,
  "unclassified_self_us": 24691357,
  "classified_pct":       80.02,
  "hot_functions": [
    {"key": "parseSSE@@openclaw/sse/...", "function": "parseSSE", "module": "...", "self_us": 123456, "sample_count": 2345, "benchmark": "sse_stream_parse"},
    ...
  ],
  "by_benchmark": [
    {"benchmark": "orchestration_prompt", "self_us": 18_500_000, "self_ms": 18500, "fn_count": 12, "top_fns": ["..."]},
    ...
  ],
  "patterns_file": "tools/patterns.json"
}
```

## Run-matrix iteration

Full 24-slot sweep × 2 platforms × 1-2 modes × 5 reps ≈ 280 cells. With the
H-NAT baseline of 49 s for `infer model run`, a single H-NAT sweep is in the
order of one CPU-hour for primitives and tens of CPU-hours including personas.
Scripts that produce sweep matrices will live alongside this README once the
single-scenario runner is hardened.

---

## Profiling suite

Three complementary tools, one for each question an architecture reviewer
typically asks. None of them require special privileges on macOS; on Linux
`perf` needs `kernel.perf_event_paranoid <= 1` (or root) for call-graph capture.

| Question | Tool | Platforms |
|---|---|---|
| "Is my IPC / cache-miss / branch-miss rate actually improving?" | `perf_oc.sh` (phase 1) | Linux |
| "Where does total CPU go, aggregated?" (classic flamegraph) | `flamegraph.sh` | macOS + Linux + Windows (any device that ran Node) |
| "When, in wall-clock order, does each call happen?" (flame chart) | `chronogram.py` | macOS + Linux (any V8 cpuprofile or perf script) |

### 1. Linux hardware counters — `perf_oc.sh`

Captures the numbers a microarchitect cares about. Runs the target twice:
once under `perf stat` for low-overhead counter collection, once under
`perf record -g` for call-graph attribution. Splitting the two phases keeps
the stat numbers clean (sampling interrupts are known to perturb them).

```bash
tools/perf_oc.sh -o runs/P2a/H-LX/perf -- \
    openclaw --profile bench-p2a infer model run \
        --model ollama/gemma4:latest --prompt PING --max-tokens 5
```

Outputs under `runs/P2a/H-LX/perf/`:

```
perf_stat.json      {"ipc": 1.42, "cache_miss_pct": 4.1, "branch_miss_pct": 1.3, ...}
perf_stat.csv       raw `perf stat -x,` output (one event per row)
perf_stat.txt       human-readable perf stat output
perf.data           `perf record` binary trace (consumed by perf report / flamegraph.sh)
perf.script         `perf script` text export (consumed by chronogram.py)
perf.folded         stackcollapse-perf.pl output (ready for flamegraph.pl)
perf_cmd.txt        exact command that was profiled
```

Default sampling frequency is 999 Hz (`--freq`), default call-graph method is
DWARF (`--call-graph fp` is faster but needs reliable frame pointers). Passing
`--no-record` keeps only the stat phase; `--no-stat` keeps only the trace.

`perf_stat.json` is designed to be diffed across runs (e.g. "did this patch
lift IPC from 1.42 to 1.58?") — see the schema at the top of the script.

### 2. Cross-platform aggregated flamegraph — `flamegraph.sh`

Wraps Brendan Gregg's FlameGraph toolchain with autodetected input handling,
so the same command works whether you have a V8 cpuprofile from macOS or a
`perf.data` from a Linux server. FlameGraph itself is auto-fetched into
`tools/third_party/FlameGraph/` on first run.

```bash
# From a Node / Chrome / clinic cpuprofile (any OS)
tools/flamegraph.sh runs/W1-repo/H-NAT/live/rep-00/profiles/*.cpuprofile \
    -o runs/W1-repo/H-NAT/live/rep-00/flamegraph.svg

# From a Linux perf capture
tools/flamegraph.sh runs/P2a/H-LX/perf/perf.data \
    -o runs/P2a/H-LX/perf/flamegraph.svg

# Merge many cpuprofiles into a single aggregated view
tools/flamegraph.sh --merge runs/W1-algo-*/rep-*/profiles/*.cpuprofile \
    -o runs/W1-algo/merged-flamegraph.svg
```

Output SVG is interactive in any browser (search, zoom, click-to-drill).
Colors are the stock JS palette (`--colors=js`), which separates user code
from runtime / GC frames visually.

### 3. Custom time-axis flame *chart* — `chronogram.py`

This is the one we had to build ourselves. A flame *graph* aggregates all
samples and ignores time — it answers "where did CPU go" but not "when". A
flame *chart* (this tool, matching Chrome DevTools + speedscope's time-order
view) preserves wall-clock order: X-axis is absolute time, Y-axis is stack
depth, every call is its own box. You can literally see bootstrap on the
left, GC spikes in the middle, and an SSE parse run on the right.

```bash
# From a V8 cpuprofile
tools/chronogram.py runs/W1-repo/H-NAT/live/rep-00/profiles/*.cpuprofile \
    -o runs/W1-repo/H-NAT/live/rep-00/chronogram.svg

# From a Linux perf capture
tools/chronogram.py --perf-script runs/P2a/H-LX/perf/perf.script \
    --perf-pid 12345 \
    -o runs/P2a/H-LX/perf/chronogram.svg

# Zoom into a specific time window, drop sub-500µs spans to keep the SVG small
tools/chronogram.py profile.cpuprofile \
    --from-ms 15000 --to-ms 20000 --min-span-us 500 \
    -o zoom.svg
```

Design choices worth knowing before reading the output:

- **Span construction**: two consecutive samples with the same frame at depth
  *d* merge into a single span at depth *d*. The merge uses a longest-common-
  prefix walk, which is the same technique chrome://tracing applies. Formally:
  a span at depth *d* starts at the first sample whose stack has frame *f* at
  depth *d* (with matching parents) and ends at the first sample whose stack
  does not.
- **Time math**: V8 emits `timeDeltas[]` in microseconds; `t_i = startTime + Σ
  timeDeltas[0..i]`. Sample *i*'s stack is assumed active on `[t_i, t_{i+1})`.
  perf script timestamps are `sec.usec` floats and preserve the native sample
  time.
- **Granularity**: Node `--cpu-prof` defaults to ~1 ms sampling. Spans
  narrower than 1 px at the chosen width are drawn at minimum width (1 px) so
  you can still see them; use `--min-span-us` to drop noise.
- **Colors**: deterministic hash of `functionName@module`. The same function
  keeps the same color across runs, which makes before/after visual diffs
  obvious.
- **Max depth**: default `--max-depth 64` drops the deepest Promise-microtask
  frames (V8 can reach depth 150+ in heavy async code) so browsers can open
  the file smoothly. Pass `--max-depth 0` to keep everything.

The output is a single self-contained SVG with embedded `<title>` tooltips —
no external JS, no CDN, works offline on any device with a browser.

### Worked example — profile + flamegraph + chronogram in one go

```bash
SCENARIO=W1-algo-easy-01
REP_DIR=runs/$SCENARIO/H-NAT/live/rep-00

# 1. Profile via the canonical harness (wraps node --cpu-prof)
tools/run_scenario.py $SCENARIO --rep 0

# 2. Aggregated flamegraph — "where did CPU go"
tools/flamegraph.sh $REP_DIR/profiles/*.cpuprofile \
    --title "$SCENARIO rep-0" \
    -o $REP_DIR/flamegraph.svg

# 3. Time-axis flame chart — "when did each call happen"
tools/chronogram.py $REP_DIR/profiles/*.cpuprofile \
    -o $REP_DIR/chronogram.svg

# 4. On Linux, also grab hardware counters for IPC / cache / branch
tools/perf_oc.sh -o $REP_DIR/perf -- \
    openclaw --profile bench-$SCENARIO infer model run --prompt ... --max-tokens 16
tools/flamegraph.sh $REP_DIR/perf/perf.data -o $REP_DIR/perf/flamegraph.svg
tools/chronogram.py --perf-script $REP_DIR/perf/perf.script \
    -o $REP_DIR/perf/chronogram.svg
```

Both SVGs render on any device with a browser (tested on macOS Safari, Linux
Firefox, mobile Chrome). No external assets, no JS dependencies beyond what
flamegraph.pl embeds.
