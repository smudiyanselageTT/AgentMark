# AgentMark Verification — Benchmark Prompt Catalogue

**Purpose.** Pin every LLM input used by the verification runs so each scenario is reproducible across platforms (H-NAT, H-QEMU), modes (live, mock), and repetitions. Prompts are also designed to reliably exercise the predicted bottleneck kernels in `scenarios.md`.

## Design principles

1. **Deterministic decoding.** Temperature=0, fixed seed, pinned model digest. For LLMs that respect `seed`, this eliminates most output variance. For those that don't (or for cases where we want fidelity), we capture one live run and replay via mock.
2. **Bounded output.** Every prompt declares an explicit `max_tokens` so wall time is predictable and response-side kernels are exercised consistently.
3. **Imperative, terse instructions.** Prompts minimize model preamble ("Sure! Let me...") which inflates response-side cost without representing real work. Each prompt ends with a command like "Do not explain. Just produce the output in the format specified."
4. **Success signature.** Every prompt has a regex/substring the output must contain. Runs whose output doesn't match are tagged `invalid` and excluded from analysis (prevents the case where a model goes off-script and produces a 5× longer response than expected).
5. **Unique sentinel.** Each prompt includes a UUID-like token that should appear in the response, letting us detect cache/replay contamination and verify the mock served the right recording.
6. **Kernel-aware design.** If a scenario predicts `markdown_tool_extract` as a hot kernel, the prompt explicitly directs the model to emit fenced tool calls. If `guardrail_pii_scan` is predicted, the fixture contains real PII patterns.

## Determinism controls (applied to all LLM-driven scenarios)

| Control | Value | Set via |
|---|---|---|
| Temperature | 0 | OpenClaw agent/infer option (TBD exact flag) |
| Seed | 42 | Ollama `options.seed` |
| Top-k | 1 | Ollama option |
| Top-p | 1.0 | Ollama option |
| Model version | Pinned digest (e.g. `gemma4@sha256:...`) | `openclaw models set` + recorded in run metadata |
| Stop sequences | Scenario-specific (see each prompt) | Via API |
| `max_tokens` | Per-prompt explicit value | Via API |

Notes:
- OpenClaw's embedded agent **injects a system prompt we don't control** (the ~17.8K-token agent prompt). That's part of what we're measuring — it's the same across platforms, so it doesn't confound comparisons.
- For backend-track (B1–B3) prompts, we bypass OpenClaw entirely and hit `llama-server` directly with fully controlled headers.

## Recording / replay protocol (live → mock)

For every scenario we want a mock copy of:

1. Run once on H-NAT in **live** mode wrapped by `openclaw proxy run <cmd>`.
2. Export captured SSE stream to `fixtures/sse/<scenario>.sse` (one file per user-turn).
3. Compute SHA-256 of each recording; pin in `fixtures/sse/manifest.json`.
4. `mock_ollama.py` reads manifest, serves the exact recorded bytes at the same pacing for every subsequent `mock` run.
5. Re-record only when prompt or model digest changes.

---

## Prompt catalogue

### Sentinel convention

Each prompt embeds `[[BENCH-<ID>-<UUID>]]` so we can verify the right prompt was served end-to-end (appears in the request log and in the response echo).

---

### P1 — `cold-start`

| | |
|---|---|
| **Command** | `openclaw --profile bench-P1 infer model run --model ollama/gemma4 --prompt "$PROMPT" --max-tokens 1` |
| **max_tokens** | 1 |
| **Purpose** | Measure init cost, **not** response cost |

**Prompt:**
```
.
```
(Single period. One token.)

**Success signature:** Any response, even empty. We only care that init completed.

**Exercised kernels (predicted):** `memory_sqlite`, `markdown_parse` (SOUL/MEMORY), `json_parse` (config), `orchestration_prompt`.

---

### P2a — `turn-short`

| | |
|---|---|
| **Command** | `openclaw --profile bench-P2 infer model run --model ollama/gemma4 --prompt "$PROMPT" --max-tokens 5` |
| **max_tokens** | 5 |
| **Purpose** | Isolate prompt-side cost; minimize response-side noise |

**Prompt:**
```
Reply with exactly the word PONG and nothing else. [[BENCH-P2a-7f9c1b3d]]
```

**Success signature:** `^PONG\b` (case-sensitive word boundary).
**Expected prompt tokens:** ~20 (plus OpenClaw's 17.8K system prompt).
**Expected response tokens:** 1.

**Exercised kernels:** `orchestration_prompt` (dominant), `bpe_tokenize`, `session_serialize`, `provider_roundtrip`, minimal `sse_stream_parse`.

---

### P2b — `turn-long` (variant)

| | |
|---|---|
| **Command** | `openclaw --profile bench-P2b infer model run --model ollama/gemma4 --prompt "$PROMPT" --max-tokens 512` |
| **max_tokens** | 512 |
| **Purpose** | Exercise response-side kernels at a realistic length |

**Prompt:**
```
Write exactly 500 words about the history of RISC-V, organized into 5 short sections:
(1) Origins at UC Berkeley, (2) Transition to open standard, (3) Early commercial adopters,
(4) The role of RISC-V International, (5) Current state in 2025.
Use markdown h3 headings for each section. Do not include any preamble or closing remarks.
End the response with the literal line: [[BENCH-P2b-e4d7a2f1-END]]
```

**Success signature:** `\[\[BENCH-P2b-e4d7a2f1-END\]\]$` at the final line.
**Expected prompt tokens:** ~110.
**Expected response tokens:** ~500–600.

**Exercised kernels:** `orchestration_prompt`, `sse_stream_parse`, `bpe_tokenize` (response-side), `markdown_parse`.

---

### P3a / P3b — `session-load`

**Not prompt-driven.** The input is the fixture session file. See `fixtures/sessions/p{50,99}.json` generation protocol (Phase B fixture work).

For the *first turn after load*, we use the P2a prompt to generate a measurable post-load call.

---

### W1-repo — `agent-coder` (multi-file repo task)

Repository-scale archetype: navigating + editing a real codebase. Kept alongside the algorithmic variants so we capture both archetypes.

| | |
|---|---|
| **Command** | `openclaw --profile bench-W1-repo agent --local --session-id w1-repo-$(date +%s) --message "$PROMPT"` |
| **max_tokens (per turn)** | 1024 |
| **Expected turns** | 3–8 |
| **Workspace** | `fixtures/repo-lodash@<sha>/` |

**Prompt (canonical, "bug-fix" task):**
```
[[BENCH-W1-repo-3c8f9a22]]
Task: In the lodash workspace, the function `_.chunk(array, size)` at `src/array/chunk.js`
currently does not handle negative `size` values correctly. When `size < 0`, it should
slice the array from the end instead of the start. Use the read, edit, and list_dir tools.
Update the implementation, add two tests to the existing test file, and verify by reading
the updated file. Do not explain your reasoning in prose; only use tools, then produce a
final one-line confirmation: "W1-repo-DONE".
```

**Success signature:** `^W1-repo-DONE$` AND at least one `edit` tool call observed in trace.

**Exercised kernels:** `file_tree_walk`, `ast_treesitter`, `diff_patch`, `json_schema_validate`, `markdown_tool_extract`, `orchestration_prompt` × turns, `jsonl_transcript`.

---

### W1-algo-{easy,med,hard}-{01..09} — `agent-coder` (algorithmic problem set)

Nine curated problems across three tiers. See [`fixtures/leetcode/README.md`](./fixtures/leetcode/README.md) for the full index.

| Tier | Problems | Expected turns | Expected solve rate |
|---|---|---|---|
| easy | 01 two-sum, 02 valid-parens, 03 reverse-linked-list | 2–4 | >95% |
| med | 04 merge-k-sorted, 05 longest-palindrome, 06 lru-cache | 5–10 | 60–90% |
| hard | 07 median-sorted-arrays, 08 regex-match, 09 word-ladder-ii | 10–20 | 30–70% |

**Isolation:** each problem runs in its own fresh profile (`--profile bench-W1-algo-<tier>-<NN>`). No shared context between problems, so measurements are independent.

**Workspace setup (per problem `<tier>-<NN>`):** harness copies `fixtures/leetcode/<NN>-<slug>/` into an ephemeral workspace containing `README.md`, `solution.py` (stub), `test_solution.py`, `expected_pass_count`.

**Command (per problem):**
```
openclaw --profile bench-W1-algo-<tier>-<NN> agent --local \
  --session-id w1-algo-<tier>-<NN>-$(date +%s) \
  --message "$PROMPT"
```

**Canonical prompt template (one per problem, `{NN}` + `{slug}` + `{uuid}` substituted):**
```
[[BENCH-W1-algo-{tier}-{NN}-{uuid}]]
Task: Solve the problem described in workspace/README.md. Edit only workspace/solution.py
to implement the required function(s). After editing, run `pytest workspace/test_solution.py -q`
via the shell tool. If any test fails, read the failure output and iterate. You may only
edit workspace/solution.py. You may not modify workspace/test_solution.py.

Success = the command `pytest workspace/test_solution.py -q` exits 0 with all tests passing.

When all tests pass, produce the literal one-line output:
"W1-algo-{tier}-{NN}-DONE"

Do not explain in prose. Use only read, edit, and shell tools.
```

**Sentinel + success signatures (per problem):**

| ID | Sentinel UUID | Success signature |
|---|---|---|
| W1-algo-easy-01 (two-sum) | `7a2b4c10` | `^W1-algo-easy-01-DONE$` |
| W1-algo-easy-02 (valid-parens) | `c8f31e55` | `^W1-algo-easy-02-DONE$` |
| W1-algo-easy-03 (reverse-linked-list) | `5d09a317` | `^W1-algo-easy-03-DONE$` |
| W1-algo-med-04 (merge-k-sorted) | `b46fe28a` | `^W1-algo-med-04-DONE$` |
| W1-algo-med-05 (longest-palindrome) | `91c7d4b6` | `^W1-algo-med-05-DONE$` |
| W1-algo-med-06 (lru-cache) | `2e8f0a3c` | `^W1-algo-med-06-DONE$` |
| W1-algo-hard-07 (median-sorted-arrays) | `a5d17f90` | `^W1-algo-hard-07-DONE$` |
| W1-algo-hard-08 (regex-match) | `630ec4b1` | `^W1-algo-hard-08-DONE$` |
| W1-algo-hard-09 (word-ladder-ii) | `f82a95c7` | `^W1-algo-hard-09-DONE$` |

**Harness double-check:** the sentinel alone doesn't prove correctness. After the agent declares DONE, the harness independently runs `pytest workspace/test_solution.py -q` and counts `<N> passed`; a run is only recorded as `valid + solved` when the declared DONE matches AND pytest's pass count equals the `expected_pass_count` file. A run where the agent declares DONE but pytest fails is tagged `valid + unsolved` — still measured, since the client-side kernel work is real even if the model got the wrong answer.

**Exercised kernels (per tier — hypothesis):**

| Kernel | easy | med | hard |
|---|---|---|---|
| `orchestration_prompt` (per-turn × N turns) | 3× | 7× | 15× |
| `context_compaction` | ~0% | 5–10% | **20–30%** |
| `diff_patch` | few small hunks | iterative | many attempts |
| `markdown_tool_extract` | every turn | every turn | every turn |
| `json_schema_validate` | every tool call | every tool call | every tool call |
| `bpe_tokenize` | low | med | high (long transcripts) |
| `jsonl_transcript` | 3 appends | 7 appends | 15+ appends |

Phase D validates this table. If `context_compaction` fires even on easy (because OpenClaw's baseline system prompt is already near the budget), that's a finding worth noting against AgentMark's `context_compaction` benchmark assumptions.

---

### W2a — `web-researcher` (topic brief)

| | |
|---|---|
| **Command** | `openclaw --profile bench-W2 agent --local --session-id w2a-$(date +%s) --message "$PROMPT"` |
| **max_tokens (per turn)** | 1024 |
| **Expected turns** | 6–8 |
| **Backend HTTP** | Local server at `http://localhost:8001/` backed by `fixtures/web/` |

**Prompt:**
```
[[BENCH-W2a-9d2f8e41]]
Research the origins of the Bluetooth wireless standard. Use the web_fetch tool on these
5 URLs:
- http://localhost:8001/bluetooth/history.html
- http://localhost:8001/bluetooth/sig.html
- http://localhost:8001/bluetooth/haartsen.html
- http://localhost:8001/bluetooth/members.html
- http://localhost:8001/bluetooth/adopters.html
For each page: extract main content and identify 2 key facts with source quotes. Then
produce a final 300-word briefing in markdown with a References section listing all
5 URLs. End with: "W2a-DONE".
```

**Success signature:** `^W2a-DONE$` AND response contains all 5 URLs.

**Exercised kernels:** `html_dom_parse`, `regex_extract`, `bpe_tokenize`, `message_chunking`, `sse_stream_parse`, `markdown_parse`, `orchestration_prompt`.

---

### W2b — `web-researcher` (news analysis, variant)

**Prompt:**
```
[[BENCH-W2b-5c7a3e88]]
Using web_fetch on http://localhost:8001/news/{1..5}.html (5 URLs), identify all named
entities (people, organizations, locations) that appear in at least 3 of the 5 articles.
Produce a JSON report: {"entity": "...", "appearances": [...urls], "mention_count": N}.
Sort descending by mention_count. End with a line: "W2b-DONE".
```

---

### W3a — `email-assistant` (inbox triage)

| | |
|---|---|
| **Command** | `openclaw --profile bench-W3 agent --local --session-id w3a-$(date +%s) --message "$PROMPT"` |
| **max_tokens (per turn)** | 1536 |
| **Expected turns** | 4–6 |
| **Workspace** | `fixtures/enron-100/` mounted |

**Prompt:**
```
[[BENCH-W3a-b27f1c44]]
Triage the inbox in the workspace (100 .eml files). For each message, extract:
- subject, from, date
- urgency: high | med | low (heuristic: deadlines, "urgent", manager senders)
- contains_pii: true/false (look for SSN, credit card, phone, email addresses in body)
- thread_id: derived from In-Reply-To / References headers, else null
Then:
1. Output a single JSON array with one object per message, in the order files are read.
2. Draft plain-text replies (max 80 words each) for the 3 highest-urgency non-spam messages.
Use the read and list_dir tools. End with: "W3a-DONE".
```

**Success signature:** `^W3a-DONE$` AND response is valid JSON array of 100 objects.

**Exercised kernels:** MIME parse (GAP), base64/qp decode (GAP), `guardrail_pii_scan`, `html_dom_parse` (HTML emails), `regex_extract`, `orchestration_prompt` × turns, thread-by-message-id (GAP).

---

### W3b — `email-assistant` (thread reconstruction, variant)

**Prompt:**
```
[[BENCH-W3b-83a1c6e0]]
Using the 100 .eml files in the workspace, reconstruct conversation threads via
In-Reply-To and References headers. Output the top 5 longest threads (by message count)
as a JSON array: [{"thread_root_message_id": "...", "messages": ["msg-id-1", ...],
"participants": ["email1", ...], "length": N}]. Sort by length descending.
End with: "W3b-DONE".
```

---

### W4a — `video-summarizer` (captions mode)

| | |
|---|---|
| **Command** | `openclaw --profile bench-W4 agent --local --session-id w4a-$(date +%s) --message "$PROMPT"` |
| **max_tokens (per turn)** | 800 |
| **Expected turns** | 12–20 (one per video window) |
| **Workspace** | `fixtures/videos/` with 10 `.vtt` files + metadata |

**Prompt:**
```
[[BENCH-W4a-6e3d8b15]]
Summarize each of the 10 videos in the workspace. Each video has a WebVTT captions file
(*.vtt) and a metadata JSON (*.meta.json) with title/duration/channel. For each video,
produce:
- 150-word summary
- 5 bullet-point key takeaways
- 3 notable quotes with their VTT timestamps

Output as a JSON array, one object per video. After all 10, produce a combined cross-video
"common themes" section (200 words, markdown). Use read and list_dir tools.
End with: "W4a-DONE".
```

**Success signature:** `^W4a-DONE$` AND 10 video entries in output JSON.

**Exercised kernels:** WebVTT parse (GAP), `bpe_tokenize`, `message_chunking`, `sse_stream_parse` × turns, `orchestration_prompt` × turns, `jsonl_transcript`, `markdown_parse`, `regex_extract`.

---

### W4b — `video-summarizer` (ASR mode)

| | |
|---|---|
| **Command** | `openclaw --profile bench-W4 agent --local --session-id w4b-$(date +%s) --message "$PROMPT"` |
| **Precondition** | `ollama pull whisper-tiny` (or equivalent) and config `infer.audio.provider` |
| **max_tokens (per turn)** | 800 |
| **Expected turns** | 12–15 |
| **Workspace** | `fixtures/videos/` — use only the 3 audio files that lack captions |

**Prompt:**
```
[[BENCH-W4b-1f8a4c9e]]
For each audio file in the workspace (only 3 have no caption file), use the audio
transcription tool to produce a transcript, then produce a 150-word summary and 5 bullet
key takeaways per file. Output as JSON array with fields: file, transcript_length_chars,
summary, takeaways. End with: "W4b-DONE".
```

**Exercised kernels (ASR mode):** Whisper encoder (GAP, huge), Whisper decoder (GAP), audio decode (GAP), plus all W4a kernels at reduced scale.

---

### W5a — `rag-query` (recall + brief)

| | |
|---|---|
| **Command** | Pre-seed memory, then `openclaw --profile bench-W5 memory search "$QUERY"` ×N AND `openclaw --profile bench-W5 agent --local --message "$PROMPT"` |
| **Precondition** | `ollama pull nomic-embed-text` + `openclaw config set agents.defaults.memorySearch.provider ollama/nomic-embed-text` |
| **max_tokens** | 1024 |
| **Memory seed** | 500 markdown facts from `fixtures/memory/riscv-facts.md` |

**Queries (20 variations), example head:**
```
Q1: vector extensions in RISC-V
Q2: RVV 1.0 vs 0.7.1 compatibility
Q3: Ascalon D8 cpu pipeline depth
Q4: RVA23 supervisor profile requirements
Q5: Zvfh half-precision vector
...
```

**Follow-up agent prompt (after recall warmup):**
```
[[BENCH-W5a-70e1d2c8]]
Using memory search, locate everything related to RISC-V vector extensions (RVV 1.0),
ranking by relevance. Then draft a 400-word briefing with inline citations `[fact-id]`
referencing the top 10 recalled facts. End with: "W5a-DONE".
```

**Success signature:** `^W5a-DONE$` AND at least 10 `[fact-<N>]` citations.

**Exercised kernels:** Ollama embedding inference (→ `rag_embedding`), HNSW search (→ `rag_vector_search`), `memory_sqlite`, `markdown_parse`, plus full agent stack.

---

### W6 — `gateway-throughput`

**Not LLM-prompted.** Load is synthetic ws frames. See `tools/ws_loadgen.py` (Phase C): 8 clients, each sending 10 000 frames of 256-byte JSON payloads at 1 kHz, over 10 s. No prompts in this scenario.

---

### B1 — `llamacpp-prefill`

| | |
|---|---|
| **Command** | Direct curl to `llama-server` (bypass OpenClaw) |
| **max_tokens** | 8 |
| **Purpose** | Measure prefill-dominated inference |

**Prompt (≈4096 tokens):** Concatenation of AgentMark's own `README.md` padded to exactly 4096 tokens via `bpe_tokenize` + trim, with final instruction:
```
[[BENCH-B1-prefill-a82c4e19]]
...(4000+ tokens of README content)...

Based on the above, output only the digit 0.
```

**Success signature:** Response starts with `0`.

**Exercised kernels:** `q4_gemm_prefill`, `causal_attention` (prefill), `rmsnorm_rope`, `kv_cache_ops` (write).

---

### B2 — `llamacpp-decode`

| | |
|---|---|
| **max_tokens** | 512 |
| **Purpose** | Measure decode-dominated inference |

**Prompt (≈50 tokens):**
```
[[BENCH-B2-decode-fe5a91c7]]
Write exactly 500 tokens of lorem ipsum text in English. Continue until you emit exactly
500 tokens. End with the literal: "[[B2-END]]"
```

**Success signature:** Contains `[[B2-END]]`.

**Exercised kernels:** `q4_gemv`, `causal_attention` (decode), `kv_cache_ops` (read), `vocab_sampling`.

---

### B3 — `llamacpp-mixed`

| | |
|---|---|
| **max_tokens** | 256 |
| **Purpose** | Balanced prefill + decode |

**Prompt (≈1024 tokens):** First half of AgentMark README + instruction to summarize in 200 words.

**Success signature:** Response is coherent prose ≥150 words.

---

## Prompt-to-scenario traceability table

| Scenario | Prompt ID | System prompt source | max_tokens | Sentinel | Primary kernels exercised |
|---|---|---|---|---|---|
| P1 | (none / single `.`) | OC default | 1 | — | init kernels |
| P2a | `BENCH-P2a-7f9c1b3d` | OC default | 5 | `^PONG` | orchestration_prompt, bpe_tokenize |
| P2b | `BENCH-P2b-e4d7a2f1` | OC default | 512 | END marker | response-side + markdown_parse |
| P3a/b | reuses P2a | OC default | 5 | `^PONG` | session_serialize + P2a kernels |
| W1-repo | `BENCH-W1-repo-3c8f9a22` | OC agent | 1024×N | `W1-repo-DONE` | diff_patch, ast_treesitter, file_tree_walk |
| W1-algo-easy-01 | `BENCH-W1-algo-easy-01-7a2b4c10` | OC agent | 1024×N | `W1-algo-easy-01-DONE` | orchestration_prompt×N, diff_patch (small), jsonl_transcript |
| W1-algo-easy-02 | `BENCH-W1-algo-easy-02-c8f31e55` | OC agent | 1024×N | `W1-algo-easy-02-DONE` | same |
| W1-algo-easy-03 | `BENCH-W1-algo-easy-03-5d09a317` | OC agent | 1024×N | `W1-algo-easy-03-DONE` | same |
| W1-algo-med-04 | `BENCH-W1-algo-med-04-b46fe28a` | OC agent | 1024×N | `W1-algo-med-04-DONE` | + context_compaction (light), bpe_tokenize (med) |
| W1-algo-med-05 | `BENCH-W1-algo-med-05-91c7d4b6` | OC agent | 1024×N | `W1-algo-med-05-DONE` | same |
| W1-algo-med-06 | `BENCH-W1-algo-med-06-2e8f0a3c` | OC agent | 1024×N | `W1-algo-med-06-DONE` | same |
| W1-algo-hard-07 | `BENCH-W1-algo-hard-07-a5d17f90` | OC agent | 1024×N | `W1-algo-hard-07-DONE` | + context_compaction (heavy), bpe_tokenize (high) |
| W1-algo-hard-08 | `BENCH-W1-algo-hard-08-630ec4b1` | OC agent | 1024×N | `W1-algo-hard-08-DONE` | same |
| W1-algo-hard-09 | `BENCH-W1-algo-hard-09-f82a95c7` | OC agent | 1024×N | `W1-algo-hard-09-DONE` | same |
| W2a | `BENCH-W2a-9d2f8e41` | OC agent | 1024×N | `W2a-DONE` | html_dom_parse, regex, bpe |
| W2b | `BENCH-W2b-5c7a3e88` | OC agent | 1024×N | `W2b-DONE` | html_dom_parse, entity extraction |
| W3a | `BENCH-W3a-b27f1c44` | OC agent | 1536×N | `W3a-DONE` | MIME, PII scan, regex, html |
| W3b | `BENCH-W3b-83a1c6e0` | OC agent | 1536×N | `W3b-DONE` | message-id threading, MIME |
| W4a | `BENCH-W4a-6e3d8b15` | OC agent | 800×N | `W4a-DONE` | VTT parse, chunking, tokenize |
| W4b | `BENCH-W4b-1f8a4c9e` | OC agent | 800×N | `W4b-DONE` | Whisper ASR + W4a |
| W5a | `BENCH-W5a-70e1d2c8` | OC agent | 1024 | `W5a-DONE` | embedding, HNSW, memory_sqlite |
| W6 | n/a (synthetic ws load) | — | — | — | ws_message_routing |
| B1 | `BENCH-B1-prefill-a82c4e19` | none (raw API) | 8 | `^0` | q4_gemm_prefill, prefill attention |
| B2 | `BENCH-B2-decode-fe5a91c7` | none (raw API) | 512 | `[[B2-END]]` | q4_gemv, decode attention |
| B3 | variant of B1 | none (raw API) | 256 | prose | mixed |

## Validation procedure (before every benchmark run)

1. Load prompt from this catalogue (canonical only).
2. Dispatch to live Ollama with a **single** warm-up call; check `success signature` matches.
3. If match → proceed to record (mock-capture mode) or measure (live mode).
4. If no match → tag prompt as `drift`, do not run benchmark; re-tune wording until success rate ≥95% across 10 pilot calls.

This catches model-version drift (e.g., Ollama upgrades that change `gemma4`'s behavior) before it corrupts a benchmark sweep.

## Open items

1. Exact OpenClaw flags for deterministic decoding (`--temperature`, `--seed`) — to locate in `openclaw infer model run --help` and `openclaw agent --help`. Current `agent --help` does not show them; may need to be set via model config / request options.
2. Confirm `openclaw infer audio` accepts a file path and which provider drives it (Ollama Whisper? local?). Affects W4b.
3. Pin exact model digest (`gemma4@sha256:...`) in `fixtures/models.lock`. Regenerate prompts if digest changes.
4. Pilot-run each prompt × 10 on H-NAT pre-benchmark to measure `success signature` hit rate. Discard / rewrite prompts below 95%.
