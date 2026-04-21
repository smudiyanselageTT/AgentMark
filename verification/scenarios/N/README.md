# N-track — Node.js runtime stress benchmarks

**Purpose.** F04 established that `plugin_bootstrap` (jiti TS-on-demand + plugin
manifest loading + module-graph `require`s) is **65 % ± 1 pp of active CPU** in
real OpenClaw persona scenarios. That cost is not OpenClaw-authored code; it is
Node.js runtime work triggered by the way OpenClaw structures its startup. To
prove that claim isolatable, and to give AgentMark concrete kernels it can add
to cover this region, the N-track measures Node.js runtime characteristics in
isolation — no OpenClaw involvement at all.

## Design principle

Every N-scenario runs a **single synthetic Node.js workload** that exercises a
single runtime subsystem at a time. Results are directly comparable to the
`oc_gap__*` buckets measured in F01/F04. If the N-track gives us numbers that
sum to the OpenClaw budgets, we have a tight explanation for where OpenClaw's
CPU goes. If it doesn't, we've found a second gap.

## Scenario index

| ID | Name | Subsystem | Maps to OC bucket |
|---|---|---|---|
| N1 | spawn-storm | Per-process startup floor | `oc_gap__plugin_bootstrap`, `runtime__v8_bootstrap` |
| N2 | event-loop-lag | libuv poll saturation under concurrency | gateway-mode throughput ceiling |
| N3 | fs-module-load-storm | Cold `require()` over a large graph | `oc_gap__module_resolution`, `runtime__fs_io` |
| N4 | v8-gc-pressure | Major/minor GC with large-heap allocations | `runtime__gc`, future P3a/b workload |
| N5 | child-process-storm | Burst `child_process.spawn` | `runtime__child_process` (agent tool calls) |
| N6 | async-fanout | `Promise.all(N fetches)` through a local HTTP server | async_hooks + HTTP client cost |

## Profiling

Every N-scenario is wrapped by `tools/profile_oc.py` (or `tools/run_node_bench.py`
where we need finer instrumentation) to produce the same cpuprofile + run.json
outputs that OC scenarios emit. This lets `analyze_oc.py` + `patterns.json`
classify them against the same bucket list.

For N2 / N4 specifically, we additionally use Node's
`perf_hooks.monitorEventLoopDelay()` and `v8.getHeapStatistics()` to record
subsystem-level detail that cpuprofiles don't surface.

## How to run

```
verification/scenarios/N/run_all.sh        # sequential, ~30 minutes
verification/scenarios/N/N1_spawn_storm.sh # one subscenario only
```

Output: `verification/runs/N/<scenario>/H-NAT/live/rep-<NN>/`.
