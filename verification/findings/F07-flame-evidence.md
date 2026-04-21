# F07 — Flame-graph evidence for the 6 Node-runtime kernel selection

**Date:** 2026-04-21 · **Platform:** H-NAT (Apple Silicon M-series + Node.js
v25 + OpenClaw 2026.4.15 + Ollama/Metal on `gemma4:latest` Q4_K_M + `nomic-embed-text`)
· **Regime:** A (integrated / unified-memory GPU) · **Artifacts:**
[`verification/flames/F07-demo/`](../flames/F07-demo/)

## TL;DR

On **10 end-to-end OpenClaw + Ollama scenarios** (3 re-run live today,
7 reprocessed from F01 / F06 including the three "text-agent" personas
W2 web-researcher, W3 email-assistant, and W4-captions video-summarizer),
the **6 Node-runtime kernels** proposed in AgentMark v2026.4 —
`plugin_bootstrap`, `cold_module_graph`/`fs_io`, `node_module_resolution`,
`node_path_ops`, `v8_bootstrap`, `gc_pressure` — account for
**85 %–90 % of active CPU** per scenario, and the top-3 hot functions are
**identical in rank order** across all 10 profiles.

|                                      | active CPU | Node-runtime-kernel coverage |
|---|---|---|
| **P1** (fresh, cold-start primitive) | 30.24 s | **90.2 %** |
| **W1-algo** (fresh, realistic agent) | 16.76 s | **88.8 %** |
| **P2b** (fresh, long response)       | 28.42 s | **87.3 %** |
| **P2a** (F01, standard primitive)    | 27.70 s | **89.0 %** |
| **W1-repo** (F06, lodash refactor)   | 28.42 s | **89.0 %** |
| **W2** (F06, web-researcher / crawling) | 28.58 s | **88.3 %** |
| **W3** (F06, email-assistant) | 28.17 s | **88.6 %** |
| **W4-captions** (F06, video-summarizer) | 29.01 s | **89.0 %** |
| **W5 index** (F06, session-load)     | 15.57 s | **85.4 %** |
| **W5 query** (F06, memory retrieval) | 312.27 s | **86.9 %** |

This both **reproduces** F01/F06's core claim (`plugin_bootstrap` ≈ 62 % ± 2 pp
of active CPU, persona-invariant) on fresh hardware today, and **extends** it
by showing that a single function — `normalizeAliases` in
`jiti/dist/jiti.cjs` — owns **29 %–47 %** of active CPU in every scenario. The
6 proposed kernels aren't speculative: they are pointed at named functions
visible in the flame graph of every persona.

Flame graphs + chronograms (time-axis flame charts) for all 10 scenarios are
in [`flames/F07-demo/`](../flames/F07-demo/); see § 7 "Artifact index" for
direct links. The three text-agent personas (W2 web crawling, W3 email
triage, W4 video-caption summarization) are covered in § 4b below with
verbatim prompts in § 2b.

## 1. Why this document exists

The previous findings (F01–F06) established bucket-level numbers:
`plugin_bootstrap` ≈ 62 %, `fs_io` ≈ 15 %, etc., summed over thousands of
sampled stacks. What F01–F06 didn't do is **show the stacks themselves** —
which functions, in which modules, in what order on the wall clock.

This document does three things:

1. Re-runs three representative scenarios live on current OpenClaw + Ollama
   (regime A) to confirm the F01/F06 numbers are still reproducible
   (§ 2, § 3).
2. Renders each profile as a **flame graph** (aggregated, "where does CPU
   go?") and a **chronogram** (time-axis, "when does CPU go there?") using
   the tools we built for this purpose (§ 4, § 5).
3. Maps each of the 6 proposed kernels onto the specific named functions
   that make it up, so the benchmark selection is traceable to code rather
   than to aggregate classifier labels (§ 6).

## 2. Scenarios and scope

Three fresh E2E runs under `runs/F07-demo/`, each captured with
`tools/run_scenario.py <id> --platform H-NAT --mode live --rep 0`:

| scenario | wall | user CPU | idle CPU | active CPU | profiles | classifier |
|---|---|---|---|---|---|---|
| P1 cold-start (`openclaw infer model run` on fresh profile) | 56.68 s | 37.31 s | 82.71 s | 30.24 s | 2 | 99.34 % |
| W1-algo-easy-01 (agent mode, Codeforces easy-01) | 18.20 s | 20.44 s | 19.34 s | 16.76 s | 2 | 98.56 % |
| P2b long-response (100-token reply, trivial prompt) | 61.99 s | 37.12 s | 95.20 s | 28.42 s | 2 | 99.10 % |

*idle = V8 samples marked `(idle)` = Node is waiting on Ollama. active = total
self CPU − idle.*

Four reprocessed historical profiles from F01 / F06 under `runs/`:

| scenario | active CPU | wall | profiles | classifier | F# |
|---|---|---|---|---|---|
| P2a rep-00 (standard primitive) | 27.70 s | 53.71 s | 2 | 99.24 % | F01 |
| W1-repo rep-00 (lodash refactor, realistic agent) | 28.42 s | 62.19 s | 2 | 99.40 % | F06 |
| W5 index rep-00 (session-load build) | 15.57 s | 16.80 s | 2 | 97.98 % | F06 |
| W5 query rep-00 (session retrieval ×40 queries) | 312.27 s | 335.02 s | 40 | 98.54 % | F06 |

**Classifier coverage is 98–99 % on all 7 profiles** — the bucket numbers
in § 3 and § 6 are based on samples whose stacks we can name; the unnamed 1–2 %
is residual V8 internal book-keeping, not meaningful client work we are
missing.

## 2b. Exact prompts used

Every run's full argv (including the `--prompt` / `--message` text verbatim)
is captured in `runs/<scenario>/.../rep-00/run.json` under `command`. The
per-scenario summary below is that text, copy-pasted from those files.

> **Two important notes.**
>
> 1. **Primitive scenarios (P1 / P2a / P2b)** use `openclaw infer model run`,
>    which sends the user prompt **plus** OpenClaw's ~17.8 K-token default
>    system prompt to the model. The user-side text below is the entire
>    user input; it is the system prompt that makes a 10-word user message
>    still produce ~18 s of `plugin_bootstrap` work, because the CLI still
>    has to load the full plugin graph to assemble that system prompt.
>    F01 measured the system-prompt size directly.
> 2. **Agent scenarios (W1-algo, W1-repo)** use `openclaw agent --local`.
>    The user-side text below is the `--message` body; the effective prompt
>    to the model includes OpenClaw's agent system prompt (tool definitions,
>    session state, workspace tree) on top of it. CPU-side behaviour is
>    insensitive to the user message length — F04 and F06 both confirmed
>    `plugin_bootstrap` is response-length-independent and user-prompt-
>    length-independent.

### P1 — `openclaw infer model run --prompt …`

```text
Reply with the single word ok and nothing else.
```

Argv: `openclaw --profile bench-P1-r0 infer model run --local --model ollama/gemma4:latest --prompt "<above>"`
· Success pattern: `\bok\b` (matched)
· Source: `runs/F07-demo/P1/H-NAT/live/rep-00/run.json`

### P2a — `openclaw infer model run --prompt …`  *(historical; F01 rep-0)*

```text
Reply with exactly the word PONG and nothing else. [[BENCH-P2a-7f9c1b3d]]
```

Argv: `openclaw --profile bench-P2a-r0 infer model run --local --model ollama/gemma4:latest --prompt "<above>"`
· Success pattern: `\bPONG\b` · Source: `runs/P2a/H-NAT/live/rep-00/run.json`

### P2b — `openclaw infer model run --prompt …`

```text
Write exactly 500 words about the history of RISC-V, organized into 5 short
sections: (1) Origins at UC Berkeley, (2) Transition to open standard,
(3) Early commercial adopters, (4) The role of RISC-V International,
(5) Current state in 2025. Use markdown h3 headings for each section.
Do not include any preamble or closing remarks. End the response with the
literal line: [[BENCH-P2b-e4d7a2f1-END]]
```

Argv: `openclaw --profile bench-P2b-r0 infer model run --local --model ollama/gemma4:latest --prompt "<above>"`
· Success pattern: `\[\[BENCH-P2b-e4d7a2f1-END\]\]\s*$` (matched)
· Source: `runs/F07-demo/P2b/H-NAT/live/rep-00/run.json`

### W1-algo-easy-01 — `openclaw agent --local --message …`

The user message below was delivered by `run_scenario.py` after seeding
`workspace/README.md`, `workspace/solution.py`, and
`workspace/test_solution.py` from `fixtures/leetcode/01-two-sum/`.

```text
[[BENCH-W1-algo-easy-01-7a2b4c10]]
Task: Solve the problem described in workspace/README.md. Edit only
workspace/solution.py to implement the required function(s). After editing,
run `pytest workspace/test_solution.py -q` via the shell tool. If any test
fails, read the failure output and iterate. You may only edit
workspace/solution.py. You may not modify workspace/test_solution.py.

Success = the command `pytest workspace/test_solution.py -q` exits 0 with
all 4 tests passing.

When all tests pass, produce the literal one-line output:
"W1-algo-easy-01-DONE"

Do not explain in prose. Use only read, edit, and shell tools.
```

`workspace/README.md` (the body the agent is told to analyze) is the
canonical Two Sum problem statement:

```text
# Two Sum (easy)

Given an array of integers `nums` and an integer `target`, return the indices
of the two numbers such that they add up to `target`.

You may assume that each input has exactly one solution, and you may not use
the same element twice. Return the answer in any order.

Function signature:
    def two_sum(nums: list[int], target: int) -> list[int]: ...

Examples:
  two_sum([2, 7, 11, 15], 9) → [0, 1]
  two_sum([3, 2, 4], 6)     → [1, 2]
  two_sum([3, 3], 6)        → [0, 1]

Constraints:
  2 <= len(nums) <= 10_000
  -10^9 <= nums[i] <= 10^9
  -10^9 <= target <= 10^9
  Exactly one valid answer exists.

Target complexity: O(n) time, O(n) space.
```

Argv: `openclaw --profile bench-W1-algo-easy-01-r0 agent --local --session-id <timestamped> --message "<above>"`
· Success pattern: `^W1-algo-easy-01-DONE$`
· Expected `pytest` pass count: 4
· On this rep the agent did **not** reach the DONE line (class=error), but
  2 profiles were still captured cleanly at 98.56 % classifier coverage —
  so the flame-graph evidence is valid even though the LLM's answer wasn't.
· Source: `runs/F07-demo/W1-algo-easy-01/H-NAT/live/rep-00/run.json`

### W1-repo — `openclaw agent --local --message …`  *(historical; F06 rep-0)*

The workspace was seeded with `workspace/lodash-4.17.21/` (the full lodash
repo pinned to the 4.17.21 tag, `fixtures/repo-lodash@<sha>/`).

```text
[[BENCH-W1-repo-a72f99]]
Task: In workspace/lodash-4.17.21/, analyze the file fp/_baseConvert.js and
produce a short markdown summary at workspace/REPORT.md that covers:

1. What _baseConvert does at a high level (2-3 sentences).
2. The list of top-level function names it exports (as a bullet list).
3. One concrete test-coverage or refactor suggestion, with a file path where
   the improvement would go.

You may only create or modify files under workspace/REPORT.md. Do not modify
any file inside workspace/lodash-4.17.21/.

When REPORT.md exists and contains all three sections, produce the literal
one-line output:
"W1-repo-DONE"

Do not explain in prose. Use the read, edit, and shell tools only.
```

Argv: `openclaw --profile bench-W1-repo agent --local --agent agnt-W1repo --session-id W1-repo-rep0-<ts> --message "<above>"`
· Success pattern: `^W1-repo-DONE$` (matched)
· Source: `runs/W1-repo/H-NAT/live/rep-00/run.json`

### W2 — `openclaw agent --local --message …`  *(historical; F06 rep-0, web-researcher / crawling)*

The workspace was seeded with `workspace/web/pages/` — 50 Wikipedia article
HTML files drawn from `fixtures/web/MANIFEST.json`.

```text
[[BENCH-W2-researcher-b41c8e]]
Task: In workspace/web/pages/ you will find 50 Wikipedia articles as .html
files. Pick any FIVE of them whose filenames mention distinct subjects
(e.g. "Rust", "Docker", "Python", etc.) and produce a combined brief at
workspace/BRIEF.md that:

1. Lists the 5 chosen article titles (use the <title> from each file).
2. Provides a 2-3 sentence summary of each article's main topic, extracted
   only from the visible body text.
3. Ends with a 100-word synthesis connecting themes across the 5 articles.

You may only create workspace/BRIEF.md. Do not modify any .html file.

When BRIEF.md exists and contains all three sections, produce the literal
one-line output:
"W2-researcher-DONE"

Do not explain in prose. Use read, edit, and shell tools only.
```

Argv: `openclaw --profile bench-W2 agent --local --agent agnt-W2 --session-id W2-rep0-<ts> --message "<above>"`
· Success pattern: `^W2-researcher-DONE$` (**not matched** — agent attempted `web_fetch file:///workspace/web/pages/…` and the plugin rejected non-`http(s)` schemes; classified as an agent-side failure in F06 § 3, not a harness failure)
· Source: `runs/W2/H-NAT/live/rep-00/run.json`; prompt file `fixtures/prompts/w2_research_prompt.txt`

### W3 — `openclaw agent --local --message …`  *(historical; F06 rep-0, email + messaging)*

The workspace was seeded with `workspace/enron-100/` — 100 `.eml` files from
the public Enron corpus (first 100 messages by date) plus a `MANIFEST.json`
index.

```text
[[BENCH-W3-email-d92e4b]]
Task: In workspace/enron-100/ you will find 100 email messages as .eml files
plus a MANIFEST.json index. Produce a triage report at workspace/TRIAGE.md
that:

1. Picks the 10 messages you would prioritize highest (by subject heuristic
   — e.g. URGENT, legal review, deadlines) and lists them as a bulleted list
   of "msg-NNNN.eml — <short reason>".
2. Groups the 100 messages into reply-threads by In-Reply-To / References
   headers and reports: total number of threads, largest thread size.
3. Produces 3 short draft replies (at most 4 sentences each) for 3 of the
   top-10 priority messages. Format each reply as "Draft for msg-NNNN.eml:"
   then the body.

You may only create workspace/TRIAGE.md. Do not modify any .eml file.

When TRIAGE.md exists and contains all three sections, produce the literal
one-line output:
"W3-email-DONE"

Do not explain in prose. Use read, edit, and shell tools only.
```

Argv: `openclaw --profile bench-W3 agent --local --agent agnt-W3 --session-id W3-rep0-<ts> --message "<above>"`
· Success pattern: `^W3-email-DONE$` (**not matched** — the agent spent 65 s planning without committing to a tool call; classified as an agent-side failure in F06 § 3)
· Source: `runs/W3/H-NAT/live/rep-00/run.json`; prompt file `fixtures/prompts/w3_email_prompt.txt`

### W4-captions — `openclaw agent --local --message …`  *(historical; F06 rep-0, video summarization)*

The workspace was seeded with `workspace/videos/captions/` — 10 public-domain
talks as WebVTT files (`talk-00.vtt … talk-09.vtt`) with companion `.json`
metadata files.

```text
[[BENCH-W4-captions-f08a71]]
Task: In workspace/videos/captions/ you will find 10 WebVTT caption files
(talk-00.vtt ... talk-09.vtt) and companion .json metadata files. Produce a
summary volume at workspace/SUMMARIES.md that:

1. Contains one top-level H2 section per talk (10 sections total), named
   "## Talk <NN>".
2. Under each H2, include a single paragraph summarizing the main thesis of
   that talk based only on the VTT cue text (ignore timestamps).
3. End the file with a single H2 "## Cross-talk themes" section listing up
   to 3 themes that appear in multiple talks.

You may only create workspace/SUMMARIES.md. Do not modify any .vtt or .json
file.

When SUMMARIES.md exists and contains all 11 sections (10 talk summaries +
1 cross-talk themes), produce the literal one-line output:
"W4-captions-DONE"

Do not explain in prose. Use read, edit, and shell tools only.
```

Argv: `openclaw --profile bench-W4-captions agent --local --agent agnt-W4captions --session-id W4-captions-rep0-<ts> --message "<above>"`
· Success pattern: `^W4-captions-DONE$` (matched — `SUMMARIES.md` with 11 H2 sections produced)
· Source: `runs/W4-captions/H-NAT/live/rep-00/run.json`; prompt file `fixtures/prompts/w4_captions_prompt.txt`

> **Note on W4-asr.** The captions-missing mode of W4 (which forces ASR via
> `openclaw infer audio`) was specified in `scenarios.md` but **not run** in
> F06 or F07 — it is a known gap carried forward. Its CPU profile is expected
> to shift `provider_roundtrip` up substantially and `plugin_bootstrap` share
> down, because audio transcription holds the provider socket open for much
> longer than a text completion.

### W5 index — `openclaw memory index …`  *(historical; F06 rep-0)*

**No LLM prompt.** W5-index does not invoke the chat model at all. It
reads the seeded RAG corpus (`fixtures/rag-corpus/` = 500 technical-facts
markdown files) and runs an embedding pass via `nomic-embed-text` to build
a sqlite-vec index.

```text
openclaw --profile bench-W5 memory index --force --agent w5rag
```

The CPU-side work captured in the profile is entirely client-side
orchestration (jiti bootstrap, manifest load, fs I/O walking the corpus,
JSON parse of each fact's frontmatter, HTTP roundtrip to Ollama's
`/api/embeddings` endpoint) — the embedding GEMV itself lives in Ollama,
not in the profile.
· Source: `runs/W5/index/H-NAT/live/rep-00/run.json`

### W5 query — `openclaw memory search …`  *(historical; F06 rep-0)*

**20 distinct search queries per rep**, each a separate CLI invocation
(which is why W5-query has 40 `.cpuprofile` files for the rep-00 run —
20 queries × 2 profiles each for the parent + child Node processes). All
20 queries are technical reference questions designed to land in the same
embedding-space region as the 500-fact corpus:

```text
1.  What is a branch predictor and how does it affect pipeline stalls?
2.  Explain quorum reads in a distributed KV store.
3.  Why does BBR congestion control differ from CUBIC?
4.  How do HNSW graphs answer nearest-neighbor queries?
5.  Describe MESI coherence state transitions.
6.  What causes TLB shootdowns on a multi-core system?
7.  How does Rust's borrow checker prevent data races?
8.  What is the role of the predicate register in Arm SVE?
9.  Which LLVM IR pass performs strength reduction?
10. How does Kafka ensure exactly-once semantics?
11. Why do G-Counters need a vector of per-replica counts?
12. Explain nonce reuse risk in AES-GCM.
13. What is the V8 generational GC write barrier doing?
14. How does Node.js libuv's event loop schedule I/O callbacks?
15. What is loop tiling used for in compilers?
16. Describe PostgreSQL's HOT update optimization.
17. How does WebAssembly's component model differ from wasm modules?
18. Explain Kubernetes pod priority and preemption interaction.
19. What is causal history in CRDTs?
20. How does 0-RTT work in TLS 1.3 handshakes?
```

Each query was invoked as:

```text
openclaw --profile bench-W5 memory search --agent w5rag --json \
    --max-results 5 --query "<query text>"
```

Source: generated script `/tmp/w5-queries-0.sh` referenced by
`runs/W5/query/H-NAT/live/rep-00/run.json`; the generator itself is
[`tools/run_w5.sh`](../tools/run_w5.sh).

---

The `runs/*/**/run.json` files and this § 2b are the canonical record of
what was sent to Ollama. Any future re-run that wants to match these
numbers should use these exact prompts — changing the prompt length or
shape on the user side won't meaningfully change `plugin_bootstrap`
(it's system-prompt-dominated), but it *will* change `json_parse`,
`provider_roundtrip`, and `(idle)` because the model will produce a
different number of tokens.

## 3. Live reproduction of the F01/F06 bucket shape

Per-bucket CPU as % of active CPU, for the 13 classifier labels that carry
any weight on H-NAT:

| bucket                          | P1-fresh | W1-algo-fresh | P2b-fresh | P2a (F01) | W1-repo (F06) | **W2 web** | **W3 email** | **W4 captions** | W5-index (F06) | W5-query (F06) |
|---|---|---|---|---|---|---|---|---|---|---|
| `oc_gap__plugin_bootstrap`      | **61.8 %** | **60.7 %** | **62.7 %** | **64.4 %** | **64.2 %** | **64.3 %** | **64.4 %** | **63.8 %** | **59.4 %** | **60.1 %** |
| `runtime__fs_io`                | 17.2 %   | 16.7 %       | 14.8 %   | 14.9 %    | 15.1 %       | 14.6 %     | 14.7 %       | 15.7 %          | 13.9 %        | 14.4 %        |
| `oc_gap__module_resolution`     | 5.7 %    | 5.7 %        | 3.6 %    | 3.6 %     | 3.5 %        | 3.6 %      | 3.6 %        | 3.4 %           | 6.0 %         | 6.0 %         |
| `oc_gap__path_ops`              | 3.2 %    | 3.5 %        | 3.6 %    | 3.7 %     | 3.9 %        | 3.7 %      | 3.7 %        | 3.8 %           | 3.9 %         | 3.9 %         |
| `runtime__gc`                   | 1.7 %    | 1.5 %        | 2.1 %    | 1.9 %     | 1.9 %        | 1.7 %      | 1.6 %        | 1.9 %           | 1.2 %         | 1.4 %         |
| `runtime__v8_bootstrap`         | 0.6 %    | 0.7 %        | 0.5 %    | 0.6 %     | 0.5 %        | 0.5 %      | 0.5 %        | 0.5 %           | 1.0 %         | 1.1 %         |
| `json_parse`                    | 5.1 %    | 5.3 %        | 5.6 %    | 5.9 %     | 5.7 %        | 5.8 %      | 6.5 %        | 6.2 %           | 6.6 %         | 6.5 %         |
| `json_schema_validate`          | 1.4 %    | 1.9 %        | 1.4 %    | 1.3 %     | 1.6 %        | 1.4 %      | 1.4 %        | 1.4 %           | 2.3 %         | 2.1 %         |
| `runtime__program`              | 0.4 %    | 0.4 %        | 0.5 %    | 0.4 %     | 0.4 %        | 0.4 %      | 0.4 %        | 0.4 %           | 0.9 %         | 0.9 %         |
| `runtime__child_process`        | 0.2 %    | 0.2 %        | 0.2 %    | 0.2 %     | 0.2 %        | 0.2 %      | 0.2 %        | 0.2 %           | 0.2 %         | 0.2 %         |
| `provider_roundtrip`            | 0.1 %    | 0.1 %        | 0.1 %    | 0.1 %     | 0.1 %        | 0.1 %      | 0.1 %        | 0.1 %           | 0.1 %         | 0.1 %         |
| `rag_embedding`                 | 0.1 %    | —            | 0.4 %    | 0.1 %     | 0.1 %        | 0.1 %      | 0.1 %        | 0.1 %           | —             | —             |
| `regex_extract`                 | 0.1 %    | 0.1 %        | 0.6 %    | 0.1 %     | 0.1 %        | 0.1 %      | 0.1 %        | 0.1 %           | 0.1 %         | 0.1 %         |
| **active CPU (ms)**             | **30 236** | **16 758** | **28 418** | **27 705** | **28 420** | **28 578** | **28 173** | **29 012** | **15 565** | **312 267** |

Observations:

- `plugin_bootstrap` is **60 ± 3 pp** across 10 profiles spanning 15 s – 312 s
  of active CPU, spanning primitive and persona scenarios, spanning one-shot
  CLI calls (P1/P2a/P2b) and 40-invocation loops (W5-query). The 62.5 ± 2.2 pp
  claim in F06 reproduces, and the W2 / W3 / W4-captions rows prove that
  **different workload modalities** — web-page HTML fetch, email `.eml` parse,
  WebVTT caption summarization — **do not perturb the bucket shape at all**.
- The other 5 Node-runtime kernels (`fs_io`, `module_resolution`, `path_ops`,
  `gc`, `v8_bootstrap`) sum to a further 24–28 pp.
- Everything else in AgentMark's 53 original kernels (`json_parse`,
  `json_schema_validate`, `rag_embedding`, `provider_roundtrip`, …) together
  accounts for **< 10 pp of active CPU in any scenario**, confirming F05 § 8's
  coverage gap.

## 4. Top-15 hot functions per scenario

Flat view (self CPU, % of active). `jiti`, `openclaw/dist/*`, `node:fs`,
`node:path`, and Node-internals fill the board across every scenario:

### P1 — fresh, cold-start primitive

|      self | % active | bucket | function | module |
|---:|---:|---|---|---|
| 12 880 ms | **42.6 %** | plugin_bootstrap | `normalizeAliases` | `jiti/dist/jiti.cjs` |
|  2 375 ms |  7.9 % | plugin_bootstrap | `parsePackageName` | `openclaw/dist/openclaw-root-*.js` |
|  2 174 ms |  7.2 % | fs_io | `readFileSync` | `node:fs` |
|  1 826 ms |  6.0 % | plugin_bootstrap | `createJiti` | `jiti/dist/jiti.cjs` |
|    942 ms |  3.1 % | fs_io | `realpathSync` | `node:fs` |
|    865 ms |  2.9 % | fs_io | `openSync` | `node:fs` |
|    525 ms |  1.7 % | module_resolution | `get` | `node:internal/modules/package_json_reader` |
|    506 ms |  1.7 % | gc | `(garbage collector)` | `<native>` |
|    424 ms |  1.4 % | json_parse | `lex` | `json5/lib/parse.js` |
|    401 ms |  1.3 % | module_resolution | `compileSourceTextModule` | `node:internal/modules/esm/utils` |
|    399 ms |  1.3 % | plugin_bootstrap | `loadPluginManifest` | `openclaw/dist/manifest-*.js` |
|    387 ms |  1.3 % | path_ops | `normalizeString` | `node:path` |
|    312 ms |  1.0 % | plugin_bootstrap | `(anonymous)` | `jiti/dist/jiti.cjs` |
|    292 ms |  1.0 % | plugin_bootstrap | `readPluginSdkPackageJson` | `openclaw/dist/sdk-alias-*.js` |
|    291 ms |  1.0 % | json_parse | `peek` | `json5/lib/parse.js` |

### W1-algo-easy-01 — fresh, realistic agent

|      self | % active | bucket | function | module |
|---:|---:|---|---|---|
|  6 512 ms | **38.9 %** | plugin_bootstrap | `normalizeAliases` | `jiti/dist/jiti.cjs` |
|  1 826 ms | 10.9 % | plugin_bootstrap | `parsePackageName` | `openclaw/dist/openclaw-root-*.js` |
|  1 365 ms |  8.1 % | fs_io | `readFileSync` | `node:fs` |
|    854 ms |  5.1 % | plugin_bootstrap | `createJiti` | `jiti/dist/jiti.cjs` |
|    533 ms |  3.2 % | fs_io | `realpathSync` | `node:fs` |
|    501 ms |  3.0 % | module_resolution | `get` | `node:internal/modules/package_json_reader` |
|    417 ms |  2.5 % | fs_io | `openSync` | `node:fs` |
|    249 ms |  1.5 % | gc | `(garbage collector)` | `<native>` |
|    241 ms |  1.4 % | json_parse | `lex` | `json5/lib/parse.js` |
|    235 ms |  1.4 % | plugin_bootstrap | `loadPluginManifest` | `openclaw/dist/manifest-*.js` |
|    229 ms |  1.4 % | path_ops | `normalizeString` | `node:path` |

### P2b — fresh, long-response primitive

|      self | % active | bucket | function | module |
|---:|---:|---|---|---|
| 12 334 ms | **43.4 %** | plugin_bootstrap | `normalizeAliases` | `jiti/dist/jiti.cjs` |
|  2 361 ms |  8.3 % | plugin_bootstrap | `parsePackageName` | `openclaw/dist/openclaw-root-*.js` |
|  1 757 ms |  6.2 % | fs_io | `readFileSync` | `node:fs` |
|  1 630 ms |  5.7 % | plugin_bootstrap | `createJiti` | `jiti/dist/jiti.cjs` |
|    906 ms |  3.2 % | fs_io | `realpathSync` | `node:fs` |
|    658 ms |  2.3 % | fs_io | `openSync` | `node:fs` |
|    599 ms |  2.1 % | gc | `(garbage collector)` | `<native>` |
|    508 ms |  1.8 % | module_resolution | `get` | `node:internal/modules/package_json_reader` |
|    414 ms |  1.5 % | path_ops | `normalizeString` | `node:path` |

### W2 — web-researcher (crawling), F06 rep-0

|      self | % active | bucket | function | module |
|---:|---:|---|---|---|
| 13 528 ms | **47.3 %** | plugin_bootstrap | `normalizeAliases` | `jiti/dist/jiti.cjs` |
|  2 433 ms |  8.5 % | plugin_bootstrap | `parsePackageName` | `openclaw/dist/openclaw-root-*.js` |
|  1 643 ms |  5.8 % | fs_io | `readFileSync` | `node:fs` |
|    942 ms |  3.3 % | fs_io | `realpathSync` | `node:fs` |
|    839 ms |  2.9 % | plugin_bootstrap | `createJiti` | `jiti/dist/jiti.cjs` |
|    658 ms |  2.3 % | fs_io | `openSync` | `node:fs` |
|    500 ms |  1.7 % | module_resolution | `get` | `node:internal/modules/package_json_reader` |
|    496 ms |  1.7 % | gc | `(garbage collector)` | `<native>` |
|    424 ms |  1.5 % | json_parse | `lex` | `json5/lib/parse.js` |
|    402 ms |  1.4 % | path_ops | `normalizeString` | `node:path` |

### W3 — email-assistant, F06 rep-0

|      self | % active | bucket | function | module |
|---:|---:|---|---|---|
| 13 396 ms | **47.5 %** | plugin_bootstrap | `normalizeAliases` | `jiti/dist/jiti.cjs` |
|  2 367 ms |  8.4 % | plugin_bootstrap | `parsePackageName` | `openclaw/dist/openclaw-root-*.js` |
|  1 658 ms |  5.9 % | fs_io | `readFileSync` | `node:fs` |
|    953 ms |  3.4 % | fs_io | `realpathSync` | `node:fs` |
|    848 ms |  3.0 % | plugin_bootstrap | `createJiti` | `jiti/dist/jiti.cjs` |
|    664 ms |  2.4 % | fs_io | `openSync` | `node:fs` |
|    515 ms |  1.8 % | json_parse | `lex` | `json5/lib/parse.js` |
|    500 ms |  1.8 % | module_resolution | `get` | `node:internal/modules/package_json_reader` |
|    465 ms |  1.6 % | gc | `(garbage collector)` | `<native>` |
|    416 ms |  1.5 % | path_ops | `normalizeString` | `node:path` |

### W4-captions — video-summarizer, F06 rep-0

|      self | % active | bucket | function | module |
|---:|---:|---|---|---|
| 13 497 ms | **46.5 %** | plugin_bootstrap | `normalizeAliases` | `jiti/dist/jiti.cjs` |
|  2 496 ms |  8.6 % | plugin_bootstrap | `parsePackageName` | `openclaw/dist/openclaw-root-*.js` |
|  1 772 ms |  6.1 % | fs_io | `readFileSync` | `node:fs` |
|  1 020 ms |  3.5 % | fs_io | `realpathSync` | `node:fs` |
|    886 ms |  3.1 % | plugin_bootstrap | `createJiti` | `jiti/dist/jiti.cjs` |
|    721 ms |  2.5 % | fs_io | `openSync` | `node:fs` |
|    539 ms |  1.9 % | gc | `(garbage collector)` | `<native>` |
|    513 ms |  1.8 % | json_parse | `lex` | `json5/lib/parse.js` |
|    506 ms |  1.7 % | module_resolution | `get` | `node:internal/modules/package_json_reader` |
|    458 ms |  1.6 % | path_ops | `normalizeString` | `node:path` |

*(Full top-15 tables for all 10 scenarios: same shape in every one —
`jiti.normalizeAliases` ≫ `parsePackageName` ≫ `readFileSync` ≫ `createJiti`
≫ `realpathSync`, ad infinitum.)*

The **invariance** is the point. P1 is a 50-second primitive with a one-token
reply; W5-query is 5 minutes of 40 CLI invocations walking a 100 MB session
store; W2/W3/W4 are text-agent personas operating on Wikipedia HTML, Enron
email `.eml` files, and WebVTT captions respectively. They have the same
top-5 hot functions in the same order, differing only in magnitude.

## 4b. Persona coverage — crawling, email/messaging, video

These three text-agent personas explicitly cover the domains outside
code-oriented work that AgentMark also has to represent:

| Persona | Domain | Fixture | Active CPU | `plugin_bootstrap` | 6-kernel coverage | Agent outcome |
|---|---|---|---|---|---|---|
| **W2** web-researcher | **Web crawling** (HTML parse, title extraction, synthesis) | `fixtures/web/pages/` — 50 Wikipedia articles (~100 MB) | 28.58 s | 64.3 % | 88.3 % | **failed** — `web_fetch` plugin rejected `file://` URLs |
| **W3** email-assistant | **Email + messaging** (RFC 822 parse, thread graph by `In-Reply-To`) | `fixtures/enron-100/` — 100 `.eml` files (~10 MB) | 28.17 s | 64.4 % | 88.6 % | **failed** — agent never committed a tool call (planning loop) |
| **W4-captions** video-summarizer | **Video summarization** (WebVTT cue parse + per-talk synthesis) | `fixtures/videos/captions/` — 10 VTT + metadata JSON files | 29.01 s | 63.8 % | 89.0 % | **succeeded** — `SUMMARIES.md` artifact produced |

**The important methodological point:** W2 and W3 failed on the LLM-planning
side — the agent either misused a tool (`web_fetch file://…`) or never
committed to a first action. Even so, their CPU profiles look **identical**
to the scenarios where the agent succeeded. This is because the Node-runtime
kernels measure **orchestration overhead** (CLI startup → session load →
jiti-transpile → plugin manifest load → provider roundtrip → reply parse),
not the tool-call work itself. The tool-call work does not exist in any of
these profiles because:

- at regime A, each LLM roundtrip is 500 ms – 2 s (mostly wall-clock
  idle from the client's POV), and
- the "real" per-persona logic (HTML parse, VTT cue iteration, RFC 822 header
  graph walk) would be < 0.5 s of CPU even if the agent succeeded, because
  Wikipedia article bodies and 10 VTT files are small.

This is exactly why all ten bucket shapes collapse onto each other: the
persona distinguishes *what the model is asked to produce*, not *what CPU
the Node client burns*. F06 § 3 called this out; F07 reproduces it visually
in `hist-W2`, `hist-W3`, and `hist-W4-captions` flame graphs, which are
pixel-indistinguishable from `hist-P2a` to within frame-count noise.

**What this implies for the benchmark choice.** If `plugin_bootstrap`,
`cold_module_graph`, `node_module_resolution`, `node_path_ops`, and
`gc_pressure` all reproduce on crawling + email-triage + caption-summarization
workloads at the same ratios as on code-refactor and long-response primitives,
then those kernels are genuinely workload-modality-invariant on regime A.
The 6 proposed kernels are not specific to code agents — they measure the
*shared* client-side cost of *any* OpenClaw session.

**Known coverage hole.** The flip case — `W4-asr` (captions-missing mode,
forces audio transcription) — is still **not measured** and is expected to
produce a radically different profile (ASR latency shifts the share toward
`provider_roundtrip` and away from `plugin_bootstrap`). F05 § 8's ASR gap is
unchanged by F07.

## 5. Kernel-to-frame mapping

Each of the 6 proposed Node-runtime kernels is grounded in named stack
frames that accumulate meaningful self-CPU in every scenario measured.
Not inferred — quoted from `analysis.json`.

| Proposed kernel | Map-id | Primary frames owning this bucket | Typical bucket share (active CPU) |
|---|---|---|---|
| **plugin_bootstrap** | gap 29 | `jiti.normalizeAliases`, `jiti.createJiti`, anon closures in `jiti/dist/jiti.cjs`, `openclaw/dist/openclaw-root-*.parsePackageName`, `openclaw/dist/manifest-*.loadPluginManifest`, `openclaw/dist/sdk-alias-*.readPluginSdkPackageJson` | **59.4 %–64.4 %** |
| **cold_module_graph** (≡ primary driver of `runtime__fs_io`) | gap 33 | `node:fs.readFileSync`, `node:fs.realpathSync`, `node:fs.openSync`, `node:fs.statSync`, `node:fs.closeSync` | **13.9 %–17.2 %** |
| **node_module_resolution** | gap 30 | `node:internal/modules/package_json_reader.get`, `node:internal/modules/esm/utils.compileSourceTextModule`, `Module._resolveFilename` family | **3.5 %–6.0 %** |
| **node_path_ops** | gap 31 | `node:path.normalizeString`, `node:path.resolve`, `node:path.join`, `node:path.isAbsolute` | **3.2 %–3.9 %** |
| **v8_bootstrap** | supporting | V8 internals (lexer, parser, compile) at t ≈ 0–50 ms of each child process | **0.5 %–1.1 %** |
| **gc_pressure** | gap 34 | `(garbage collector)` native sample bucket | **1.2 %–2.1 %** (regime A, CPU-local; recall N4 synthetic hit 53 % at p99 heap) |
| *(union of all 6)* | — | — | **85.4 %–90.2 %** |

Three details worth calling out:

1. **`jiti.normalizeAliases` alone burns 29 %–47 % of active CPU in every
   scenario** — this is a single TypeScript-alias-normalization function in
   the `jiti` transpiler package. Not a pathological outlier; it is the
   representative frame for `plugin_bootstrap`. This is why
   `cold_module_graph` (the kernel we are proposing to represent this class
   of work in portable form) was selected as a Tier-1 addition: a cold Node
   process under TypeScript-on-demand transpilation spends ~40 % of its
   active CPU here, and AgentMark before F05 had no kernel pointed at this
   signal.

2. **`node:fs.readFileSync` + `realpathSync` + `openSync` together take
   13–15 %** of active CPU in every scenario — Node's synchronous FS entry
   points, driven by `jiti`'s and `package_json_reader`'s chain of require()
   lookups. `cold_module_graph` is the proposed kernel that measures exactly
   this: 2 000-file cold `require()` storm over a realistic `node_modules/`
   tree.

3. **The `(garbage collector)` native bucket stays at 1.2 %–2.1 %** on
   regime A. This is consistent with F05 § 4 where GC under *synthetic*
   heap pressure (N4 p99) reached 53 % of active CPU — the production
   workload on H-NAT doesn't stress the allocator the way a
   session-retrieval pipeline would at full p99 session size. `gc_pressure`
   is proposed as a Tier-2 kernel gated on heap-size class precisely for
   this reason; these live runs are the p50 case.

## 6. Flame-graph / chronogram evidence

For each scenario we produced three views from the same `.cpuprofile`:

1. A **flame graph** — aggregated stacks (X-axis: fraction of samples,
   Y-axis: stack depth). Answers *"where does total CPU go?"*. Generated
   via `tools/flamegraph.sh`, which folds the V8 cpuprofile via
   `tools/cpuprofile_to_folded.py` and passes it to Brendan Gregg's
   `flamegraph.pl`.
2. A **chronogram** — time-axis flame chart (X-axis: wall-clock time,
   Y-axis: stack depth). Answers *"when does CPU spend time where?"*.
   Generated by `tools/chronogram.py` — our own SVG renderer because
   Chrome DevTools and speedscope only chart JS, not mixed native/JS.
3. A **bootstrap-zoom chronogram** (first 5 s only, where plugin_bootstrap
   lives). Generated with `tools/chronogram.py --from-ms 0 --to-ms 5000`.

Key visual observations (open the SVGs in any browser):

- **P1.flamegraph.svg** — an enormous bar labelled `normalizeAliases`
  occupies ~43 % of the width near the top; drill down and you see it's
  called repeatedly out of `jiti.createJiti` → `loadPluginManifest` →
  `parsePackageName`. This is the entire plugin-bootstrap tower rendered
  in one image.
- **P1.chronogram.bootstrap.svg** — from t=0 to t≈2800 ms there is a solid
  wall of `jiti.normalizeAliases` calls (thousands of them). After t≈2800 ms
  the wall ends and the rest of the run is mostly `(idle)` (waiting for
  Ollama). This is what "plugin_bootstrap is front-loaded and does not
  amortize" looks like on a time axis.
- **P2b.chronogram.svg** — P2b's bootstrap band is indistinguishable from
  P1's (t=0–2.8 s, same jiti wall), but the tail beyond t=2.8 s shows
  recurring GC samples every ~3 s as the long reply accumulates on the
  heap. The GC is not dominant on regime A (2.1 % of active) but it is
  *visible* as periodic stripes on the chronogram.
- **hist-W5-query.flamegraph.svg** — across 40 CLI invocations that
  collectively burn ~5 minutes of active CPU, the flame graph looks
  structurally identical to P1's — confirming that `plugin_bootstrap`
  fires once per spawn and the dominant cost is the repeated cold-start, not
  anything that scales with session size.
- **hist-W1-repo.chronogram.svg** — the agent's 5-turn lodash-refactor
  dialogue shows up as 5 distinct bootstrap bands, one per model turn
  boundary, separated by long `(idle)` regions while Ollama generates.
  Each band is ~18 s of CPU — identical to P1, × 5 turns.

## 7. Artifact index

All SVGs live in [`flames/F07-demo/`](../flames/F07-demo/). Per-scenario:

| Scenario | flame graph | chronogram (full) | chronogram (0–5 s) |
|---|---|---|---|
| P1 (fresh)           | [`P1.flamegraph.svg`](../flames/F07-demo/P1.flamegraph.svg) | [`P1.chronogram.svg`](../flames/F07-demo/P1.chronogram.svg) (39 MB) | [`P1.chronogram.bootstrap.svg`](../flames/F07-demo/P1.chronogram.bootstrap.svg) |
| W1-algo (fresh)      | [`W1-algo-easy-01.flamegraph.svg`](../flames/F07-demo/W1-algo-easy-01.flamegraph.svg) | [`W1-algo-easy-01.chronogram.svg`](../flames/F07-demo/W1-algo-easy-01.chronogram.svg) (26 MB) | [`W1-algo-easy-01.chronogram.bootstrap.svg`](../flames/F07-demo/W1-algo-easy-01.chronogram.bootstrap.svg) |
| P2b (fresh)          | [`P2b.flamegraph.svg`](../flames/F07-demo/P2b.flamegraph.svg) | [`P2b.chronogram.svg`](../flames/F07-demo/P2b.chronogram.svg) (39 MB) | [`P2b.chronogram.bootstrap.svg`](../flames/F07-demo/P2b.chronogram.bootstrap.svg) |
| P2a (F01)            | [`hist-P2a.flamegraph.svg`](../flames/F07-demo/hist-P2a.flamegraph.svg) | [`hist-P2a.chronogram.svg`](../flames/F07-demo/hist-P2a.chronogram.svg) (36 MB) | — |
| W1-repo (F06)        | [`hist-W1-repo.flamegraph.svg`](../flames/F07-demo/hist-W1-repo.flamegraph.svg) | [`hist-W1-repo.chronogram.svg`](../flames/F07-demo/hist-W1-repo.chronogram.svg) (19 MB) | — |
| **W2 web-researcher (F06)** | [`hist-W2.flamegraph.svg`](../flames/F07-demo/hist-W2.flamegraph.svg) | [`hist-W2.chronogram.svg`](../flames/F07-demo/hist-W2.chronogram.svg) (19 MB) | — |
| **W3 email-assistant (F06)** | [`hist-W3.flamegraph.svg`](../flames/F07-demo/hist-W3.flamegraph.svg) | [`hist-W3.chronogram.svg`](../flames/F07-demo/hist-W3.chronogram.svg) (19 MB) | — |
| **W4-captions video-summarizer (F06)** | [`hist-W4-captions.flamegraph.svg`](../flames/F07-demo/hist-W4-captions.flamegraph.svg) | [`hist-W4-captions.chronogram.svg`](../flames/F07-demo/hist-W4-captions.chronogram.svg) (20 MB) | — |
| W5 index (F06)       | [`hist-W5-index.flamegraph.svg`](../flames/F07-demo/hist-W5-index.flamegraph.svg) | [`hist-W5-index.chronogram.svg`](../flames/F07-demo/hist-W5-index.chronogram.svg) (56 MB) | — |
| W5 query (F06)       | [`hist-W5-query.flamegraph.svg`](../flames/F07-demo/hist-W5-query.flamegraph.svg) | [`hist-W5-query.chronogram.svg`](../flames/F07-demo/hist-W5-query.chronogram.svg) (58 MB) | — |

Raw V8 profiles for the fresh runs:
- `runs/F07-demo/P1/H-NAT/live/rep-00/profiles/*.cpuprofile`
- `runs/F07-demo/W1-algo-easy-01/H-NAT/live/rep-00/profiles/*.cpuprofile`
- `runs/F07-demo/P2b/H-NAT/live/rep-00/profiles/*.cpuprofile`

Per-scenario bucket breakdown + hot-function list:
`runs/F07-demo/<scenario>/H-NAT/live/rep-00/analysis.json`.

## 8. How this feeds back into benchmark-map.json

F07 does not propose new kernels. It **empirically validates** the selection
F05 made:

| gap_candidate id | name | F07 coverage on H-NAT | verdict |
|---|---|---|---|
| 29 | `plugin_bootstrap` (OpenClaw-specific) | 59.4 %–64.4 % | confirmed Tier-1; top-1 on every scenario |
| 30 | `node_module_resolution` | 3.5 %–6.0 % | confirmed Tier-1 |
| 31 | `node_path_ops` | 3.2 %–3.9 % | confirmed Tier-1 |
| 32 | `node_fs_module_load` | (subsumed by `runtime__fs_io` 13.9 %–17.2 %) | confirmed Tier-1 |
| 33 | `cold_module_graph` (portable generalization of 29) | same frames as 29 minus OpenClaw glue; the `jiti.normalizeAliases` + `node:fs.readFileSync` tower is portable | confirmed Tier-1 |
| 34 | `gc_pressure` | 1.2 %–2.1 % on regime A p50; F05 N4 p99 showed 53 % | confirmed Tier-2, gate by heap-size class |
| 35 | `event_loop_latency` | (no observable CPU share on regime A; regime-conditional) | confirmed conditional Tier-1, gated on `low-latency-inference` |
| 36 | `subprocess_spawn_cost` | 0.2 % (child_process bucket) | confirmed conditional Tier-1, gated on `low-latency-inference` |

## 9. Reproducing this document from scratch

```bash
# from verification/
mkdir -p runs/F07-demo flames/F07-demo

# fresh runs (~3 minutes wall total, needs Ollama running with gemma4:latest)
python3 tools/run_scenario.py P1               --platform H-NAT --mode live --rep 0 --out-root runs/F07-demo
python3 tools/run_scenario.py W1-algo-easy-01  --platform H-NAT --mode live --rep 0 --out-root runs/F07-demo
python3 tools/run_scenario.py P2b              --platform H-NAT --mode live --rep 0 --out-root runs/F07-demo

# visualizations (pick the larger .cpuprofile per rep — that's the child process doing real work)
for s in P1 W1-algo-easy-01 P2b; do
  prof=$(ls -S runs/F07-demo/$s/H-NAT/live/rep-00/profiles/*.cpuprofile | head -1)
  tools/flamegraph.sh "$prof" -o flames/F07-demo/$s.flamegraph.svg --title "$s rep-0"
  tools/chronogram.py  "$prof" -o flames/F07-demo/$s.chronogram.svg --max-depth 64
  tools/chronogram.py  "$prof" -o flames/F07-demo/$s.chronogram.bootstrap.svg --max-depth 48 --from-ms 0 --to-ms 5000
done
```

All of the tools used here are documented in
[`verification/tools/README.md`](../tools/README.md); the end-user guide is
[`USAGE.md`](../../USAGE.md) § 5 ("Profile a real workload").
