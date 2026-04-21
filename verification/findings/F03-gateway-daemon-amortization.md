# F03 — Gateway daemon mode partially amortizes the plugin/jiti bootstrap floor

**Date.** 2026-04-17 (H-NAT, OpenClaw 2026.4.15, ollama/gemma4:latest, patterns v0.2).

**Hypothesis tested (from todo h13).** F02 showed that `openclaw infer model run --local` pays ~16.5 s of `oc_gap__plugin_bootstrap` on every process spawn even with a fully warm profile, because jiti + the plugin manifest run in-heap per Node-process and the on-disk profile does not carry that state. The *only* plausible architectural mitigation is to move OpenClaw's stateful core into a long-running daemon. OpenClaw ships one (`openclaw gateway run`) that speaks a WebSocket RPC protocol, and `openclaw infer model run --gateway` routes a turn through it instead of executing in-process. Does this amortize the ~16.5 s floor over multi-turn workloads?

**Experiment.** Scenario `W1-gateway` (implemented in `tools/gateway_pilot.py`). On a fresh `bench-GW` profile seeded with the same Ollama auth as prior scenarios:

1. Start `openclaw --profile bench-GW gateway run --bind loopback --auth none --compact --allow-unconfigured` in the background, under `NODE_OPTIONS="--cpu-prof --cpu-prof-interval=500 --cpu-prof-dir=<gateway-profile>"`. The gateway (a parent orchestrator + a child `openclaw-gateway` server process) runs for the entire experiment — its cpuprofile spans startup, all 5 turns, and graceful SIGTERM shutdown.
2. Wait for TCP LISTEN on `127.0.0.1:18789` (the gateway's default loopback port); add a 3 s post-TCP settle.
3. Fire 5 sequential `openclaw --profile bench-GW infer model run --gateway --model ollama/gemma4:latest --prompt "…"` calls, each wrapped in `tools/profile_oc.py`. Each rep uses a distinct 4-char marker (`AAAA`..`EEEE`) to defeat any response cache. Because each client is still a fresh `openclaw` CLI process, it emits its own 2-file cpuprofile per rep (parent orchestrator + helper child), giving us an apples-to-apples client-side comparison with F01/F02.
4. SIGTERM the gateway and wait up to 120 s for the V8 cpuprofile flush; it flushed in 0.3 s (exit_code = 0), producing 4 gateway-side cpuprofiles dominated by the 11.2 MB `openclaw-gateway` child profile.

All 5 client reps ended `classification: valid` (marker echoed).

## Client-side measurements (per-rep, both parent + child profiles summed)

| Rep | Wall | User CPU | Sys CPU | Total self_ms | Idle | Active | plugin_bootstrap | fs_io | module_res | path_ops | classified |
|----:|-----:|---------:|--------:|--------------:|-----:|-------:|-----------------:|------:|-----------:|---------:|-----------:|
| 0   | 45.4 s | 6.8 s | — | 90 560 ms | 86 640 ms | 3 920 ms | 2 506 ms | 185 ms | 386 ms | 45 ms | 99.77 % |
| 1   | 10.9 s | 5.6 s | — | 21 554 ms | 17 713 ms | 3 841 ms | 2 530 ms | 163 ms | 384 ms | 45 ms | 99.16 % |
| 2   | 10.8 s | 5.5 s | — | 21 379 ms | 17 575 ms | 3 804 ms | 2 493 ms | 188 ms | 381 ms | 46 ms | 99.07 % |
| 3   |  9.8 s | 5.6 s | — | 19 408 ms | 15 553 ms | 3 855 ms | 2 530 ms | 172 ms | 385 ms | 47 ms | 98.98 % |
| 4   |  8.7 s | 5.5 s | — | 17 032 ms | 13 222 ms | 3 810 ms | 2 494 ms | 192 ms | 384 ms | 46 ms | 98.81 % |

(Sums span both cpuprofiles per rep, same methodology as F01/F02.)

Client-side steady state (reps 1–4 mean): `plugin_bootstrap` = **2 512 ms**, `fs_io` = **179 ms**, active CPU = **3 828 ms**, wall = **10.05 s**.

## Gateway-side measurements (4 cpuprofiles, spanning startup → 5 turns → SIGTERM)

Total wall = **96.5 s**; total self_ms = 192 882 ms; classified = 99.21 %.

| Bucket | self_ms | Notes |
|-------:|--------:|-------|
| `runtime__idle`            | 151 610 | Gateway blocked on I/O (listen + waiting for WS client work) |
| **Active CPU**             | **41 272** | Everything below sums to this |
| `oc_gap__plugin_bootstrap` | 22 898 | One-time jiti / plugin-manifest loading at startup |
| `runtime__fs_io`           |  8 120 | Node `fs.*` — mostly startup; per-call portion small |
| `json_parse`               |  3 505 | Message envelopes + config |
| `oc_gap__path_ops`         |  2 079 | `path.*` resolution |
| `oc_gap__module_resolution`|  1 233 | `require`/ESM resolution |
| `runtime__gc`              |    676 | |
| `json_schema_validate`     |    505 | Config + RPC envelope validation |
| `runtime__v8_bootstrap`    |    229 | |
| `runtime__program`         |    215 | |
| `runtime__child_process`   |    105 | Gateway spawning its inference helper |
| `provider_roundtrip`       |     60 | Ollama HTTP client |
| `regex_extract`            |     59 | |
| `rag_embedding`            |     36 | |
| `markdown_parse`           |      9 | |
| `ws_message_routing`       |      2 | Small — WebSocket frame handling is trivial |
| `session_serialize`        |      5 | |
| *(others: jsonl_transcript, memory_sqlite, orchestration_prompt)* | < 5 each | |

**Startup-vs-per-call decomposition (gateway).** `plugin_bootstrap` (22 898 ms) is paid exactly once at gateway boot; the remaining **18 374 ms of active CPU** spans 5 calls plus a small startup tail. Per-call gateway CPU ≈ **3.7 s/call**, dominated by `fs_io`, `json_parse`, `path_ops`, and `module_resolution` — notably *all four* buckets we called out as `oc_gap__*` primitives in F01/F02, which indicates OpenClaw is still lazy-loading code on demand inside the gateway heap.

## Head-to-head: W1-lite rep-4 (local, warm) vs W1-gateway rep-4 (gateway, warm)

Both reps are the fifth turn on a shared warm profile on the same host with the same prompt shape and same model, differing only in `--local` vs `--gateway`.

| Bucket (client-side self_ms) | W1-lite rep-4 (local) | W1-gateway rep-4 | Ratio |
|---|---:|---:|---:|
| `oc_gap__plugin_bootstrap`   | 16 471 | **2 494** | **0.15×** |
| `runtime__fs_io`             |  3 084 |   192 | 0.06× |
| `json_parse`                 |  1 007 |    29 | 0.03× |
| `oc_gap__module_resolution`  |    970 |   384 | 0.40× |
| `oc_gap__path_ops`           |    678 |    46 | 0.07× |
| `runtime__v8_bootstrap`      |    151 |   116 | 0.77× |
| `runtime__gc`                |    285 |   115 | 0.41× |
| `runtime__idle`              | 29 964 | 13 222 | 0.44× |
| `provider_roundtrip`         |     22 |     2 | 0.07× |

**Wall (rep-4):** 27.0 s → **8.7 s** (**3.1× faster per turn** end-to-end).

## Interpretation

**Hypothesis H13 is partially confirmed.** Daemon mode materially amortizes the plugin/jiti bootstrap floor, but does not eliminate it.

Three findings:

1. **The gateway heap amortizes the heavy work.** `plugin_bootstrap` on the gateway is a one-time 22.9 s at startup and contributes ~0 ms per subsequent call. The remaining gateway-side per-call cost (~3.7 s) is small and appears to reflect *additional* lazy loading inside the gateway heap on the first few calls — it is likely itself amortizable past turn 5 (not measured here).

2. **The client is still a fresh Node process.** Each `openclaw infer model run --gateway` still spawns a fresh `openclaw` CLI plus a child, which still load their own jiti pipeline to parse the CLI commander + locate the gateway URL + run the WebSocket client. This costs **~2.5 s of `plugin_bootstrap` per invocation**, flat across reps 1-4 (σ < 0.02 s). The *content* of this slimmed-down bootstrap is a subset of what `--local` mode loads — no model orchestration, no tool registry, no SDK adapters — which is why it is 6.6× smaller than the F02 steady state (16.5 s), but not zero.

3. **Rep-0 in gateway mode is a special case.** The client's own active CPU is already at steady state (3.9 s, within 2 % of reps 1-4), but its *idle* time is 86.6 s. That wait is entirely inside the gateway: the first inference call triggers Ollama cold model load *plus* the gateway lazy-loading its inference/provider stack (child spawn at PID 65549 appeared only on rep-0). This matches the client-side-is-blocked-on-server pattern expected from an RPC architecture.

**What DOES amortize (W1-lite local → W1-gateway):**

- `fs_io`: 3.1 s → 0.19 s per client (16×) — the client no longer pulls the full OpenClaw module graph off disk.
- `path_ops`: 0.68 s → 0.05 s per client (15×) — same reason.
- `json_parse`: 1.0 s → 0.03 s per client (30×) — schema loading moved into the gateway.
- Wall: 27 s → 8.7 s per turn (3.1×) — user-visible latency drops by ~18 s.

**What does NOT fully amortize:**

- `plugin_bootstrap`: 16.5 s → 2.5 s per client. Still the single largest client-side bucket, still larger than the ~2 s Ollama inference time for this prompt. The client CLI entrypoint is itself a jiti-heavy TypeScript program.
- `module_resolution`: 0.97 s → 0.38 s. Halved but not eliminated; the CLI client still does module resolution for its own code paths.

**Implications for the AgentMark benchmark-map.**

- F01/F02 established `oc_gap__plugin_bootstrap` as the #1 unmodeled kernel at ~16.5 s/turn. F03 shows that a concrete, shipped OpenClaw architecture (daemon mode) **can reduce this to ~2.5 s/turn (client) + ~3.7 s/turn (server), with a one-time ~23 s gateway-startup cost**. For a 10-turn session: local mode = 165 s of plugin_bootstrap; gateway mode = 23 s + 10×(2.5 + 3.7) = 85 s. Break-even vs. local happens around turn 2.
- This refines the gap-candidate ranking. An AgentMark benchmark for "CLI-entrypoint TypeScript bootstrap" (the ~2.5 s residual) would still be valuable because it is paid per-invocation under every configuration we have measured. The ~17 s floor is *configuration-dependent*, not inherent to OpenClaw's workload.
- A hypothetical "no-bootstrap client" (e.g. a prebuilt JS bundle shipped to `node`, or a Rust CLI speaking the WS protocol) would likely drop client-side `plugin_bootstrap` to < 0.1 s. That is unmeasured but architecturally plausible and should be recorded as a future scenario (call it `W1-gateway-native-client`).

**Residual unknowns (not answered by F03):**

- Does the per-call gateway CPU (3.7 s) itself amortize past 5 turns, i.e. is it warm-up tail or a steady per-turn cost? Running 10-20 turns through one gateway would answer this.
- How does gateway mode scale with response length (the F01 P2b question)? F03 used short responses only.
- Does `gateway install` (launchd/systemd background service) change anything, or is it functionally identical to `gateway run` once both are warm?

## Raw artifacts

- `runs/W1-gateway/gateway_pilot_summary.json` — top-level summary (wall, readiness, exit codes, per-rep).
- `runs/W1-gateway/gateway-profile/*.cpuprofile` — 4 cpuprofiles (gateway parent + child + 2 ephemerals).
- `runs/W1-gateway/gateway-analysis/analysis.json` — aggregated gateway-side classification.
- `runs/W1-gateway/clients/rep-0{0..4}/` — per-rep run.json, stdout.log, stderr.log, profiles/, analysis.json.
- `tools/gateway_pilot.py` — reproducer.
