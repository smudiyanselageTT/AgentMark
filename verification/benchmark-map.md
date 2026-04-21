# AgentMark Benchmark Map — Human Summary

Machine-readable canonical version: [`benchmark-map.json`](./benchmark-map.json).

This file summarizes what the JSON map says, in tables. Regenerate with `python3 tools/render-benchmark-map.py` (TBD — Phase C). For now it's maintained manually.

## At a glance

| Quantity | Count |
|---|---|
| AgentMark benchmarks (total) | 53 |
| — Micro | 22 |
| — Component | 26 |
| — E2E | 5 |
| Verification scenarios (run-matrix slots) | 27 |
| Verification scenarios (prompt variants) | 29 |
| Gap candidates proposed | 32 (28 Phase-A + 4 from F01 empirical) |
| Primitives with measured data | 3 (P1, P2a, P2b — rep-0 cold on H-NAT) + W1-lite (F02, 5-rep profile-reuse) + W1-gateway (F03, 5-rep daemon-mode) |

> ⚠ **Phase-A predictions vs Phase-C measurements.** The "Primary scenarios" columns below reflect Phase-A hypotheses. For the three primitives (P1, P2a, P2b), measurement has overturned most predictions — see [Measured coverage — primitives](#measured-coverage--primitives), [`findings/F01-primitives-cpu-constant.md`](./findings/F01-primitives-cpu-constant.md), [`findings/F02-bootstrap-does-not-amortize.md`](./findings/F02-bootstrap-does-not-amortize.md), and [`findings/F03-gateway-daemon-amortization.md`](./findings/F03-gateway-daemon-amortization.md). Persona rows (W1–W6) remain unverified.

## Coverage by status

| Status | Count | Meaning |
|---|---:|---|
| `covered` | 24 | ≥1 scenario drives this kernel as a **primary** (≥10% predicted share) bottleneck |
| `backend_only` | 7 | Runs in llama-server; covered via B1/B2/B3 |
| `supporting` | 6 | Real in OC but never primary — AgentMark's weight may overstate for OC |
| `partial` | 2 | AgentMark's model differs from OC's (see notes) |
| `oc_gap` | 6 | Real OC operation, but no current scenario exercises it primarily |
| `irrelevant` | 7 | Not in OC at all (RL, voice, MCTS); exclude from OC-weighted scoring |
| `baseline` | 1 | Harness meta-benchmark (`noop`) |
| **Total** | **53** | |

**Client-side coverage**: 24 covered + 6 supporting + 2 partial = 32 / 53 OC-client-relevant kernels exercised (~60%).
**With backend**: 32 + 7 backend_only = 39 / 53 exercised overall (~74%).
**Remaining 14**: 6 oc_gap (fixable by adding scenarios) + 7 irrelevant (excludable) + 1 baseline.

## Micro tier (22)

| Benchmark | Status | Primary scenarios | Note |
|---|---|---|---|
| `json_parse` | covered | P1, W6 | |
| `tokenizer` | supporting | — | Overlaps `bpe_tokenize`; compare in Phase F |
| `regex_extract` | covered | W2a, W2b, W3a | |
| `quantized_gemm` | backend_only | B1, B3 | Surrogate for Q4_K GEMM |
| `composite` | covered | P2b | |
| `toolcall_xml_parse` | oc_gap | — | Needs an XML-tool-call model scenario |
| `message_chunking` | covered | W4a | |
| `crypto_aead` | oc_gap | — | OC doesn't AEAD-encrypt; potential weight waste |
| `markdown_parse` | covered | P1, W5a | |
| `sse_stream_parse` | covered | P2b | |
| `json_schema_validate` | supporting | — | <5% in every scenario; weight appropriate |
| `guardrail_pii_scan` | covered | W3a | |
| `html_dom_parse` | covered | W2a, W2b | |
| `image_decode` | supporting | — | Add P4-image scenario for primary coverage |
| `bpe_tokenize` | covered | P2b, W2a, W3a, W4a, W1-algo-hard-* | |
| `markdown_tool_extract` | covered | W1-repo, W1-algo-* | |
| `q4_gemv` | backend_only | B2 | |
| `q4_gemm_prefill` | backend_only | B1 | |
| `rmsnorm_rope` | backend_only | — (supporting only) | Per-layer; never dominant alone |
| `moe_routing` | oc_gap | — | Backend model is dense (not MoE); add Qwen3-MoE B-run |
| `vocab_sampling` | backend_only | B2 | |
| `noop` | baseline | — | |

## Component tier (26)

| Benchmark | Status | Primary scenarios | Note |
|---|---|---|---|
| `rag_vector_search` | covered | W5a | |
| `rag_embedding` | partial | W5a | Mock vs real Ollama HTTP — proportionality audit |
| `tool_wasm_sandbox` | oc_gap | — | OC uses Docker, not WASM — substrate mismatch |
| `tool_python_sim` | oc_gap | — | OC has no tabular tool |
| `orchestration_mcts` | irrelevant | — | OC is greedy, not MCTS |
| `orchestration_prompt` | covered | P1, P2a, P2b, W1-*, W2a/b, W3a, W4a/b, W5a | **Dominant client-side bottleneck** |
| `edge_voice` | irrelevant | — | Not voice-first; NOT a Whisper substitute |
| `env_simulation` | irrelevant | — | N-body gravity; RL workload |
| `replay_sum_tree` | irrelevant | — | RL replay |
| `rollout_ipc` | irrelevant | — | RL IPC |
| `advantage_gae` | irrelevant | — | RL advantage estimator |
| `memory_sqlite` | covered | P1, W5a | |
| `provider_roundtrip` | supporting | — | Fake server vs real Ollama — compare |
| `ws_message_routing` | covered | W6 | Only via W6; without W6 = 0 coverage |
| `session_lifecycle` | supporting | — | Add session-churn scenario for primary |
| `diff_patch` | covered | W1-repo, W1-algo-* | |
| `file_tree_walk` | covered | W1-repo | |
| `context_compaction` | covered | W1-algo-hard-* | |
| `pdf_text_extract` | oc_gap | — | Add W7 document-analyst to cover |
| `ast_treesitter` | covered | W1-repo | JSON grammar in bench vs JS/TS in OC |
| `agent_pubsub` | supporting | — | Only via W6 |
| `jsonl_transcript` | covered | P3a, P3b | |
| `session_serialize` | covered | P3a, P3b | P3b@100MB exceeds ref@28MB |
| `conversation_tree` | covered | P3a, P3b | |
| `causal_attention` | backend_only | B1, B2 | |
| `kv_cache_ops` | backend_only | B1, B2 | |

## E2E tier (5)

| Benchmark | Status | Primary scenarios | Note |
|---|---|---|---|
| `research_assistant` | covered | W5a | |
| `autonomous_coder` | partial | — (supporting only) | MCTS component overstates OC's greedy loop |
| `edge_voice_agent` | irrelevant | — | |
| `agent_turn` | covered | P2a, P2b | |
| `cold_start` | covered | P1 | |

## Measured coverage — primitives

Empirical data from [F01](./findings/F01-primitives-cpu-constant.md), H-NAT, 2026-04-17, live × rep-0 cold.

| Bucket | P1 self-time | P2a self-time | P2b self-time | Coverage status |
|---|---:|---:|---:|---|
| `oc_gap__plugin_bootstrap` (→ `node_plugin_bootstrap`, new gap id 29) | 17 948 ms (65%) | 17 844 ms (64%) | 17 562 ms (63%) | **gap** |
| `runtime__fs_io` (→ `node_fs_module_load`, new gap id 32) | 4 068 ms (15%) | 4 139 ms (15%) | 4 054 ms (15%) | **gap** |
| `json_parse` | 1 672 ms (6%) | 1 626 ms (6%) | 1 615 ms (6%) | covered ✓ |
| `oc_gap__module_resolution` (→ `node_module_resolution`, new gap id 30) | 1 020 ms (4%) | 996 ms (4%) | 995 ms (4%) | **gap** |
| `oc_gap__path_ops` (→ `node_path_ops`, new gap id 31) | 942 ms (3%) | 1 012 ms (4%) | 997 ms (4%) | **gap** |
| `runtime__gc` | 450 ms (2%) | 518 ms (2%) | 503 ms (2%) | *(infra)* |
| `json_schema_validate` | 363 ms (1%) | 350 ms (1%) | 381 ms (1%) | covered ✓ |
| `runtime__v8_bootstrap` | 152 ms (1%) | 153 ms (1%) | 150 ms (1%) | *(infra)* |
| `memory_sqlite` | 0.8 ms (<0.01%) | — | — | predicted primary (25–35% in P1) — **WRONG** |
| `markdown_parse` | 8 ms (0.03%) | — | 8 ms (0.03%) | predicted 15–25%/8–12% — **WRONG** |
| `orchestration_prompt` | 3 ms (0.01%) | 4 ms (0.01%) | — | predicted 10–50% across P1/P2a/P2b — **WRONG** |
| `bpe_tokenize`, `sse_stream_parse`, `session_serialize` | — | below floor | below floor | predicted 5–20% — **WRONG** |

**Headline numbers:**
- Active CPU is essentially constant across a ~600× response-length range (27.54 → 27.83 s = +1.0%).
- 4 new Node-runtime gaps account for **~85–88% of per-turn active CPU** in primitives. AgentMark's full covered set sums to **~7–9% of measured active CPU** in the same primitives.
- This does not invalidate AgentMark for longer persona scenarios; it *does* show the "cold-invocation primitive" path is mismodeled.

**F02 follow-on (2026-04-17):** The amortization pilot `W1-lite` (5 sequential invocations on a shared warm profile) shows `oc_gap__plugin_bootstrap` stabilises at **16.5 s per invocation** from rep-2 onward — within 8 % of the cold-profile F01 baseline of 17.8 s. Bootstrap is **per-process-spawn, not per-profile**, so multi-turn agent workloads pay the full cost on every turn. A 5-turn agent task pays ~82 s of jiti CPU; a 15-turn hard-algo task pays ~4 minutes. See [F02](./findings/F02-bootstrap-does-not-amortize.md) for the full analysis.

**F03 follow-on (2026-04-17):** The daemon-mode amortization pilot `W1-gateway` (1 persistent gateway + 5 sequential `openclaw infer model run --gateway` clients) shows that a long-lived gateway process *does* amortize `plugin_bootstrap`: the gateway heap pays **~22.9 s once** at startup and **~0 ms per subsequent call**. However each client CLI invocation is still a fresh Node process and pays a thinner but nonzero **~2.5 s plugin_bootstrap per call**. Per-turn wall drops from 27 s (local) to **8.7 s (gateway)**, client plugin_bootstrap from 16.5 s to 2.5 s (**6.6× smaller**). Break-even vs local happens at turn 2: a 10-turn session costs ~165 s of plugin_bootstrap in local mode, ~85 s in gateway mode. See [F03](./findings/F03-gateway-daemon-amortization.md) for the full gateway-side decomposition. This refines the gap ranking: the ~2.5 s residual client-side bootstrap is now the top remaining optimization target (a native/prebuilt WS client would likely eliminate it).

## Gap candidates (32)

Grouped by scenario that drives the proposal:

### Primitives P1 / P2a / P2b — 4 gaps (added in Phase C after F01)
- `node_plugin_bootstrap` — jiti alias normalization + openclaw/dist/plugin-manifest / sdk-alias / openclaw-root / discovery. **~17.5–17.9 s per cold turn, ~64% of active CPU.**
- `node_module_resolution` — `node:internal/modules/package_json_reader` + esm/cjs resolver. ~1.0 s per turn.
- `node_path_ops` — `node:path` normalize/relative/resolve + openclaw/dist/file-identity. ~1.0 s per turn.
- `node_fs_module_load` — sync fs calls driven by the module loader (readFileSync, realpathSync, etc.). ~4.1 s per turn. Distinct from `file_tree_walk` (user I/O); this one is library-load I/O.

See [F01](./findings/F01-primitives-cpu-constant.md) for full analysis. These four together replace the "V8 + module resolution 20–30% *(infra — excluded)*" line in the original P1 prediction, which was both understated (actual 83%) and miscategorized (not infra — OpenClaw-specific plugin/manifest topology drives most of it).

### W1-repo / W1-algo (4 gaps)
- `git_pack_read` — Git object read for blame/log
- `ripgrep_stream_scan` — streaming regex scan before AST
- `line_range_slice` — line-range extraction
- `shell_tool_roundtrip` — pytest/shell roundtrip cost (added in scenarios.md when W1-algo was designed)
- `tool_docker_sandbox` — OC's actual sandbox substrate (shared with W3)

### W2 — web-researcher (5 gaps)
- `url_normalize`, `robots_sitemap_parse`, `readability_extract`, `charset_detect`, `simhash_dedup`

### W3 — email-assistant (7 gaps, **biggest coverage hole**)
- `mime_parse` (20-30% of W3 CPU)
- `qp_decode`, `base64_decode_bulk`, `rfc2047_header_parse`, `address_list_parse`
- `thread_by_message_id`, `quoted_reply_strip`

### W4 — video-summarizer (8 gaps, **single biggest blind spot in ASR mode**)
- `webvtt_srt_parse` (low-cost micro; captions mode)
- `whisper_encoder` (40-60% of ASR mode)
- `whisper_decoder` (15-25%)
- `opus_decode`, `aac_decode`, `media_demux`, `scene_change_detect`, `speaker_diarize`

### W5 — rag-query (2 gaps)
- `embedding_cache_hit`, `memory_promote_rank`

### W6 — gateway (2 gaps)
- `jwt_hmac_verify`, `ws_backpressure`

## Phase F — proportionality priorities

Shape / weight audits where AgentMark's benchmark likely diverges from OC reality:

1. `orchestration_prompt` — AgentMark 32 KB × N assemblies vs OC per-call 17.8K-token assembly
2. `rag_embedding` — AgentMark mock vs OC HTTP-to-Ollama path
3. `autonomous_coder` — AgentMark MCTS vs OC greedy loop
4. `tool_wasm_sandbox` — AgentMark WASM vs OC Docker
5. `session_serialize` at 100 MB (P3b) — exceeds AgentMark `ref` size of 28 MB

## Phase G — gap-candidate priorities

Highest-value gaps (by measured/predicted CPU share × frequency). Numbers marked **measured** come from F01; the rest remain Phase-A predictions:

1. **`node_plugin_bootstrap`** — measured **~65% of per-turn active CPU** in every primitive (P1/P2a/P2b). F02 confirmed the ~16.5 s per-invocation floor does NOT amortize under profile reuse. F03 showed daemon mode *partially* amortizes: gateway-side is one-time (~22.9 s), but client-side is still **~2.5 s per CLI invocation**. Highest-impact missing benchmark by 10× any other candidate; and the remaining client-side residual is the most actionable new optimization target ("CLI-entrypoint bootstrap").
2. **`node_fs_module_load`** — measured **~15%** per primitive turn in local mode (~3 s steady state). F03: drops to ~0.18 s/turn in gateway mode (client-side); gateway pays ~8 s once at startup. Tightly coupled to (1) but separable.
3. **`mime_parse` + `qp_decode` + `base64_decode_bulk`** — W3 triad (predicted 40%+ of email CPU; not yet measured)
4. **`webvtt_srt_parse`** — low-cost micro, fills W4a primary gap
5. **`whisper_encoder` / `whisper_decoder`** — W4b is unusable without these
6. **`tool_docker_sandbox`** — fixes substrate mismatch
7. **`shell_tool_roundtrip`** — every W1-algo iteration
8. **`node_module_resolution`** + **`node_path_ops`** — measured ~3–4% each per turn in local mode. F03: both amortize in gateway mode (client-side 0.4 s / 0.05 s respectively, 2–15× smaller than local).

## Excluded from OC-weighted scoring

When computing an AgentMark → OpenClaw-weighted hardware score, these 7 benchmarks should be down-weighted or excluded entirely because OpenClaw does not execute the operation:

`orchestration_mcts`, `edge_voice`, `edge_voice_agent`, `env_simulation`, `replay_sum_tree`, `rollout_ipc`, `advantage_gae`

Total excluded weight from AgentMark's scoring: 7 benchmarks × ≈0.03-0.05 weight each ≈ 0.21-0.35 of the score mass. **The AgentMark Score as-defined rewards hardware for compute OpenClaw never performs**, by roughly 20-35%. This is the single biggest reporting issue for Phase H.
