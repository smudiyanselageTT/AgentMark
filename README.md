# AgentMark

A CPU benchmark suite for AI agent and LLM inference workloads. AgentMark measures how well a processor handles the full spectrum of agentic AI operations -- from orchestration and structured data parsing to quantized matrix algebra and memory-bandwidth-limited inference kernels.

**59 benchmarks** across 3 tiers, with data-scaled workloads that run for seconds (test) or minutes (ref) per benchmark. The suite grew from 53 to 59 after an empirical verification campaign (see [verification/findings/](verification/findings/)) measured OpenClaw end-to-end on H-NAT (Apple Silicon, Node.js v25 + Ollama) and revealed that **60–65 % of agent-turn CPU lives in the Node.js runtime startup layer** -- a region the original 53 kernels did not cover. Six new Node-runtime benchmarks now close that gap.

> **Just want to run it?** → [USAGE.md](USAGE.md) is the hands-on guide: prerequisites, build + run, interpret the report, regression-diff two runs, and the full profiling workflow (Linux `perf`, cross-platform flame graphs, time-axis flame charts).

## Why AgentMark?

Modern AI agent frameworks like OpenClaw and local LLM inference runtimes like Ollama place heavy and *varied* demands on the CPU. Unlike traditional server workloads, an agent interaction involves dozens of distinct computational phases in a single turn: JSON parsing, regex extraction, markdown rendering, token counting, matrix multiplication, attention computation, and more -- all in sequence.

Existing CPU benchmarks (SPEC, Geekbench, CoreMark) don't capture these workloads because they were designed for general-purpose or HPC scenarios. AgentMark fills this gap by benchmarking the exact operations that dominate CPU time during:

1. **Agent framework overhead** -- the CPU work OpenClaw and similar frameworks do *around* each LLM call
2. **Local LLM inference** -- the CPU kernels Ollama executes when running quantized Qwen, Gemma, or Llama models
3. **Tool execution pipelines** -- the CPU cost of code editing, file traversal, web parsing, and document extraction that agents perform between LLM calls

## The OpenClaw CPU Story

OpenClaw is a file-first agentic AI framework. Every user interaction triggers a cascade of CPU operations. Here is what happens during a single agent turn, and which AgentMark benchmarks measure each step:

### Session Startup (cold path)

When a session starts, OpenClaw reads configuration files, loads memory, and assembles the system prompt:

| What happens | CPU work | Benchmark |
|---|---|---|
| Parse `SOUL.md`, `MEMORY.md` (markdown files that define agent identity and memory) | CommonMark AST parsing, heading extraction, section splitting | `markdown_parse` |
| Load `sessions.json` (master index of all conversations, with `skillsSnapshot` and `systemPromptReport`) | JSON deserialization of multi-MB file, field extraction, re-serialization for dashboard polling | `session_serialize` |
| Load `.jsonl` transcript (append-only session log with `id`, `parentId`, `role`, `content`) | Line-by-line JSON parse, filter by conversation branch, assemble context | `jsonl_transcript` |
| Build conversation tree (messages form a tree via `parentId` references, not a flat list) | Tree construction from parent pointers, branch traversal, depth-first context assembly | `conversation_tree` |
| Assemble system prompt from slots (tools list, rules, memory excerpts, task context) | String concatenation, template expansion, ~32KB prompt construction | `orchestration_prompt` |
| Initialize SQLite memory store (structured memory for facts, preferences, tool results) | Schema creation, index build, prepared statement compilation | `memory_sqlite` |
| Startup overhead measurement (config parse + schema + tool list + prompt assembly) | Full cold-start pipeline | `cold_start` (e2e) |

### LLM Request Phase

Once context is assembled, OpenClaw sends it to the LLM. When using Ollama for local inference, this triggers CPU-intensive quantized model computation:

| What happens | CPU work | Benchmark |
|---|---|---|
| **Prefill phase**: process all input tokens through the model in one batch | Block-quantized Q4_K matrix-matrix multiply (batch×hidden→intermediate) across all layers. This is compute-bound: O(batch × hidden² × layers). For Qwen3-30B-A3B: 4096×22016×48 layers. | `q4_gemm_prefill` |
| **Decode phase**: generate each output token one at a time | Block-quantized Q4_K matrix-vector product per layer. Memory-bandwidth-bound: must read entire weight matrix for each token. This is 70-80% of total inference CPU time. | `q4_gemv` |
| **Attention computation**: compute attention over the full KV cache at each layer | Grouped Query Attention with 32 query heads, 8 KV heads (GQA 4:1 ratio). QK^T matmul, causal masking, softmax, value projection. Memory-bound for long contexts. | `causal_attention` |
| **KV cache operations**: store and retrieve key/value pairs for each layer | Sequential write during prefill, random read during decode, periodic rotation (shifting positions when cache fills). 32 layers × head_dim=128 × max_seq entries. | `kv_cache_ops` |
| **Layer normalization + positional encoding**: RMSNorm before every attention and FFN block, RoPE applied to Q and K | RMSNorm: compute root-mean-square, scale. RoPE: sin/cos rotation of pairs. Both run 2× per layer (pre-attention, pre-FFN) across all 36+ layers. | `rmsnorm_rope` |
| **Mixture-of-Experts routing** (Qwen3-MoE): select top-8 of 128 experts per token | Gating linear layer, top-k selection, sparse expert gather. Each token only uses 8 of 128 experts, but the routing decision itself runs on CPU. | `moe_routing` |
| **Token sampling**: select the next token from vocabulary logits | Top-k filtering, top-p (nucleus) sampling, temperature scaling over 151K (Qwen) or 262K (Gemma) vocabulary entries. | `vocab_sampling` |

### LLM Response Phase

As the LLM streams its response, OpenClaw must parse and process the output in real-time:

| What happens | CPU work | Benchmark |
|---|---|---|
| Parse Server-Sent Events stream (LLM output arrives as SSE `data:` lines with JSON delta chunks) | Line-by-line SSE parsing, JSON delta extraction, content concatenation. Must handle partial UTF-8, malformed chunks, `[DONE]` sentinel. | `sse_stream_parse` |
| Extract tool calls from markdown (Ollama/local models emit tool calls as fenced code blocks, not structured JSON) | Scan for ` ```json ` fences, extract JSON content, validate tool_name + arguments. Multiple tool calls per response. | `markdown_tool_extract` |
| Parse XML-style tool calls (some models use `<tool_call>` XML tags instead of markdown) | XML tag extraction, inner JSON parse, argument validation | `toolcall_xml_parse` |
| Validate tool call arguments against JSON Schema (each tool defines its parameter schema) | Full JSON Schema validation: type checking, required fields, enum constraints, nested objects | `json_schema_validate` |
| Count tokens for context window management (track how much budget remains) | BPE encoding with merge table lookup, byte-pair iteration, token count accumulation | `bpe_tokenize` |
| PII safety scan (production agents scan outputs before showing to users) | RE2 regex matching for SSN, email, credit card, phone, API key patterns across response text | `guardrail_pii_scan` |

### Tool Execution Phase

When the LLM requests tool use, OpenClaw's Pi framework executes tools on the CPU:

| What happens | CPU work | Benchmark |
|---|---|---|
| **`edit` tool**: Apply code changes (Myers diff to compute minimal edit, then patch) | Myers diff algorithm on file pairs: O(ND) where N=lines, D=edit distance. Used for every code edit in SWE-bench-style agents. | `diff_patch` |
| **`read`/`list_dir` tool**: Traverse file system (list directory trees, read file contents, compute hashes) | Recursive `std::filesystem` traversal, SHA-256 content hashing, stat calls. Working sets of 10K-100K files. | `file_tree_walk` |
| **Context compaction**: When conversation history exceeds token budget, compress it | Priority scoring of messages, sorted removal of low-priority turns while preserving system/tool results. Runs on every turn that approaches the context limit. | `context_compaction` |
| **Web scraping** (`web_fetch` tool): Parse HTML pages | State-machine HTML tokenizer, tag/attribute extraction, text content assembly, link collection | `html_dom_parse` |
| **PDF extraction** (`pdf_read` tool): Extract text from PDF documents | PDF stream parsing (Tj/TJ text operators), page-by-page extraction, text assembly | `pdf_text_extract` |
| **Code understanding** (AST-based navigation, symbol lookup) | tree-sitter incremental parse, full AST walk, node type classification. Processes multi-MB JSON/code files. | `ast_treesitter` |
| **Image processing** (multimodal agents process screenshots, diagrams) | PNG decode via stb_image: zlib inflate, unfilter, color conversion. Multiple resolutions. | `image_decode` |
| **Sandboxed tool execution** (tools run in isolated environments) | Process spawn or WASM instantiation overhead per tool call. Latency-sensitive in multi-tool chains. | `tool_wasm_sandbox` |
| **Multi-agent coordination** (agents publish/subscribe to shared topics) | Lock-free pub/sub dispatch: topic routing, subscriber notification, message serialization | `agent_pubsub` |
| **Message routing** (WebSocket gateway dispatches frames to sessions) | Session map lookup, frame parse, route to handler. High-throughput path in multi-user deployments. | `ws_message_routing` |

### Session Persistence

After each turn, OpenClaw persists state:

| What happens | CPU work | Benchmark |
|---|---|---|
| Append to `.jsonl` transcript | JSON serialization, file append, periodic full re-parse for branch queries | `jsonl_transcript` |
| Update `sessions.json` (re-serialize entire session index) | Full JSON round-trip: deserialize, modify, re-serialize. Becomes a bottleneck with 1000+ sessions. | `session_serialize` |
| SQLite memory updates (insert facts, recall by LIKE query, update scores) | INSERT, SELECT with LIKE, UPDATE operations. In-memory SQLite with WAL mode. | `memory_sqlite` |
| Session lifecycle management (create, compact history, prune old, update metadata) | SQLite transaction batches for session CRUD operations | `session_lifecycle` |

## The Local LLM Inference CPU Story

When you run `ollama run qwen3` or `ollama run gemma3` on a CPU (no GPU), the inference runtime (llama.cpp / ggml) spends its time on these operations, in order of CPU time:

### 1. Quantized Matrix Multiplication (70-80% of CPU time)

LLM weights are stored in Q4_K block-quantized format (4-bit with per-block scales and mins). Every layer requires multiplying the input by these quantized weight matrices.

- **Decode (autoregressive)**: Single-token generation is a **matrix-vector product** (GEMV). The CPU must read the entire weight matrix from memory for each token. This is **memory-bandwidth-bound** -- the limiting factor is how fast the CPU can stream data from DRAM. → `q4_gemv`
- **Prefill (prompt processing)**: Processing the full prompt is a **matrix-matrix product** (GEMM) with batch dimension = prompt length. This is **compute-bound** -- the CPU needs raw FLOPS. → `q4_gemm_prefill`

Dimensions for real models:
- Qwen3-30B-A3B: hidden=4096, intermediate=22016, 48 layers
- Gemma3-27B: hidden=4608, intermediate=36864, 46 layers

### 2. Attention (10-15% of CPU time)

Each layer computes Grouped Query Attention (GQA):
- Q projection: input × W_Q → 32 query heads × 128 dim
- K,V projection: input × W_K, W_V → 8 KV heads × 128 dim (4:1 GQA ratio)
- QK^T with causal mask, softmax, value projection
- KV cache read (all previous positions) and write (new position)

Attention cost grows linearly with sequence length during decode, quadratically during prefill. → `causal_attention`, `kv_cache_ops`

### 3. Normalization + Positional Encoding (3-5% of CPU time)

Every layer applies RMSNorm (root-mean-square normalization) before attention and before the FFN block. RoPE (Rotary Position Embeddings) encodes position information by rotating Q and K vectors.

These are element-wise operations that are memory-bandwidth-limited: they touch every element of the hidden state twice per layer. → `rmsnorm_rope`

### 4. Expert Routing (Qwen3-MoE, 2-3% of CPU time)

Qwen3's Mixture-of-Experts architecture has 128 experts per layer but only activates 8 per token. The gating network computes a linear projection, selects top-8 experts, and gathers their outputs.

The CPU cost is in the gating decision and the sparse gather/scatter pattern (poor cache locality when experts are large). → `moe_routing`

### 5. Vocabulary Sampling (<1% of CPU time, but latency-critical)

After the final layer, the logit vector (151K entries for Qwen, 262K for Gemma) must be processed: temperature scaling, top-k filtering, top-p nucleus selection, and random sampling.

This is the last step before each token is emitted, so its latency directly affects perceived generation speed. → `vocab_sampling`

## The Node.js Runtime Story

Both OpenClaw and a growing fraction of the modern agent stack (LangChain-JS, Mastra, Vercel AI SDK, Claude-Code, Cursor CLI) are *Node.js applications*. Before a single token of inference runs, the host CPU has to pay the cost of standing up a V8 isolate, walking a 2 000+ file module graph, parsing TypeScript on the fly, and keeping a garbage-collected heap alive across session and transcript data.

Verification on H-NAT (F01–F06, 90 controlled runs across P1–P3, W1–W6, and the N-track micro-suite) showed this layer is **not amortizable in the common case** (the CLI spawns a fresh Node process per invocation) and consistently consumes **60–65 % of active CPU** across *every* persona workload measured -- from a single `openclaw --version` to a 27-turn lodash refactor. It behaves architecturally very differently from the inference kernels above: lots of small, pointer-chasing work over a deep heap, dominated by branchy dispatch, indirect calls through V8's inline caches, and short bursts of GC.

These six benchmarks decompose that layer into the operations that an architect can reason about independently. They are intentionally framework-agnostic -- the hot paths are in Node/V8 core, not in OpenClaw-authored code -- so a microarchitecture that speeds them up will also speed up LangChain-JS, Cursor, and every other Node-based agent runtime.

### Process bring-up and module graph (cold path, per invocation)

Every `openclaw …` invocation in `--local` mode begins with the exact same work. Verification (F01, F02) measured ~17.8 s of cumulative active CPU on H-NAT per invocation, with the following decomposition:

| What happens | CPU work | Benchmark |
|---|---|---|
| Node.js process start (V8 isolate init, intrinsics, built-in modules registration) | Dense sequence of short C++ frames invoked from V8 bootstrap; hot in branch predictor and I-cache; ~50 ms floor even for `node -e "process.exit(0)"` | `cold_module_graph` (floor term) |
| Recursive `require()` / ESM resolver over 2 000+ `.js` / `.mjs` / `package.json` files | For each specifier: path normalize → directory walk → `package.json` read → extension probing. ~823 ms of `module_resolution` + ~326 ms of `fs_io` + ~183 ms of `path_ops` per cold spawn | `cold_module_graph`, `node_module_resolution`, `node_path_ops` |
| Synchronous `readFileSync` / `realpathSync` / `statSync` issued by the CommonJS + ESM loaders | Many thousands of short syscalls; memory-latency- and branch-bound; gated by kernel round-trip, not by compute | `node_fs_module_load` |
| `jiti` on-demand TypeScript compilation (OpenClaw ships its plugin manifest as `.ts` and compiles on import) | Parse TS → desugar → re-emit CJS → cache in-heap; dominated by string walking and AST allocation | `node_plugin_bootstrap` |
| OpenClaw plugin discovery (sdk-alias normalization, `openclaw-root` probing, provider manifest load) | String interning, map lookups, JSON parse of plugin manifests; runs once per spawn and cannot be cached on disk across processes | `node_plugin_bootstrap` |

The single largest bucket (`plugin_bootstrap` ≈ 18 s per invocation) is **measurement-driven**: F02 verified it does not amortize across consecutive CLI calls in `--local` mode, and F03 showed that only daemon/gateway mode moves it into one-time startup cost (break-even vs local mode at turn 2).

### Heap pressure from session and transcript state

As a conversation grows -- `sessions.json` indexes thousands of turns, `.jsonl` transcripts cross 10–100 MB, the active KV cache grows linearly with context -- V8's generational GC moves from a ~15 % share of CPU to more than 50 %:

| What happens | CPU work | Benchmark |
|---|---|---|
| Frequent allocation of short-lived JSON objects during transcript parse and re-serialize | High nursery churn; Scavenger runs often but cheaply | `gc_pressure` (p50 class, 10 MB heap) |
| Large old-gen arrays holding session index + KV cache metadata, with long survival and periodic mutation | Mark-Compact and incremental marking dominate; pause time grows superlinearly with old-gen size | `gc_pressure` (p99 class, 100 MB heap) |
| Write barriers fired for every object reference update (`parentId` links, tool-result backpointers) | Every slot write traps into the runtime; branch-heavy and poorly predictable | `gc_pressure` |

`gc_pressure` is parameterised by heap-size class (`p50=10 MB`, `p99=100 MB`). At p99 on H-NAT, GC consumed **53 % of active CPU** in the N4 micro-scenario -- the single largest bucket that emerges as production deployments accumulate context.

### Backend regime: which inference stack did we measure?

Ollama in production is almost always GPU-accelerated — Metal on macOS, CUDA on Linux with NVIDIA, ROCm on AMD. H-NAT is one of those regimes: Apple Silicon + Ollama/Metal + `gemma4:latest` (3B-Q4). **It is a GPU run, not a CPU run.** The ~50–100 ms/tok latency we observed is characteristic of *integrated / unified-memory GPU* inference; datacenter and discrete consumer GPUs are ~10× and ~3× faster respectively.

Three Ollama regimes that differ architecturally:

| Regime | Hardware | per-token (3B-Q4) | per-tool-call turn-around | Coverage |
|---|---|---|---|---|
| **A — integrated / unified memory** | M-series Metal (H-NAT), Adreno, Intel Arc iGPU | ~50–100 ms | ~500 ms – 2 s | **Measured (F01–F06)** |
| **B — discrete consumer GPU** | NVIDIA 4070 / 4090, AMD 7900XT | ~10–30 ms | ~100–500 ms | **Not yet measured** |
| **C — datacenter or spec-decoded** | H100 / A100, or 3B + speculative decoding | ~1–5 ms | ~5–20 ms | **Not yet measured** |

**What changes across regimes:**

- *Backend-insensitive* (findings hold as-is): `plugin_bootstrap`, `cold_module_graph`, `node_fs_module_load`, `node_module_resolution`, `node_path_ops`, `gc_pressure`. These measure Node.js startup and GC, which run in the client process regardless of where the model runs. Absolute costs (~18 s plugin-bootstrap, ~1.3 s cold module graph) are invariant.
- *Backend-sensitive* (per-turn share shifts): the **share** of per-turn CPU owned by the Node-runtime layer grows as model latency drops. At regime A it is ~65 %; at regime C it rises toward ~95 % because the Node cost stays flat while the model shrinks.
- *Regime-flipping* (finding actually reverses): **event-loop lag** and **`child_process.spawn` overhead**.
  - On regime A (measured): N2 event-loop delay p99 < 10 ms at 16-client saturation is > 4 orders of magnitude below per-request model latency; N5 ~5 ms per spawn is < 1 % of tool-call turn-around. Both are invisible.
  - On regime C (extrapolated): 2–10 ms event-loop jitter is *visible in p99* once the inter-message gap collapses into the same order of magnitude; the same 5 ms spawn becomes **10–50 % of per-tool-call latency**. Multi-tenant gateway saturation at 10k+ msg/s is reachable against an H100 but not against Metal.

For regimes B and C, `event_loop_latency` (id 35) and `subprocess_spawn_cost` (id 36) are conditional Tier-1 kernels in `verification/benchmark-map.json`, gated on a `low-latency-inference` scoring profile. The regime-A weights in this README should be re-derived once we measure regimes B and C; until then they are extrapolation.

### What re-measurement on regime B / C would take

The verification harness is already backend-agnostic — `profile_oc.py` and `run_scenario.py` wrap whatever `openclaw` is configured to talk to. Reproducing F01–F06 on another regime is operationally a matter of:

1. Pointing `openclaw.json` at a second Ollama host (or llama.cpp server) on Linux + NVIDIA (regime B) or on a datacenter-class node (regime C).
2. Re-running the primitives (P1 / P2a / P2b) with 5 reps each — gives a per-regime plugin-bootstrap ratio and fixes the share axis.
3. Re-running N2 and N5 against the same backend — settles whether the regime-flip predictions hold quantitatively.

Cost: a few CPU-hours of wall time per regime; no code changes required. Until this is done, every "X % of per-turn CPU" number in this README and in F05/F06 should be read as "on regime A".

## Benchmark Suite

### Micro Tier (25 benchmarks)

Kernel-level workloads that isolate specific CPU operations. Each measures a single computational pattern.

| Benchmark | What It Measures | test → ref scaling |
|-----------|-----------------|-------------------|
| `cold_module_graph` | **Cold `require()` storm over a realistic 2 000-file Node module tree**; measures per-call module resolution + extension probing + `package.json` read. Framework-agnostic; isolates the AgentMark-addressable portion of OpenClaw's ~18 s plugin bootstrap | 500 → 5 000 files per import graph |
| `node_module_resolution` | CommonJS + ESM specifier resolution only (path normalize → directory walk → extension probing), decoupled from fs_io by caching stat results in a pre-warmed map | 10K → 1M resolutions |
| `node_path_ops` | `node:path` `normalize` / `relative` / `resolve` + `node:internal/url` file-URL conversion. Hot because every require() step walks many paths | 100K → 10M path ops |
| `json_parse` | Large JSON ingest + structural traversal (nlohmann) | 5MB → 50MB payload |
| `tokenizer` | BPE-style vocabulary mapping + whitespace tokenization | 1MB → 10MB text, 8K → 64K vocab |
| `regex_extract` | RE2 pattern matching over model-output-like text | 2MB → 20MB text |
| `quantized_gemm` | Int8 matrix multiply (naive GEMM) | 512³×20 → 1024³×400 |
| `composite` | JSON + regex + tokenize multi-stage pipeline | scales with json/vocab data |
| `toolcall_xml_parse` | XML `<tool_call>` tag extraction + JSON inner parse | 10K → 2M parses |
| `message_chunking` | Word-boundary chunking across context window channels | 10K → 5M messages |
| `crypto_aead` | ChaCha20-like stream XOR + MAC on messages | 100K → 20M messages |
| `markdown_parse` | CommonMark AST parsing via cmark | 350KB → 10MB+ documents |
| `sse_stream_parse` | Server-Sent Events with JSON delta chunk extraction | 5MB → 50MB+ streams |
| `json_schema_validate` | JSON Schema validation of tool call payloads (valijson) | 10K → 1M validations |
| `guardrail_pii_scan` | PII regex scanning (SSN, email, CC, phone, API keys) | 10K → 1M strings |
| `html_dom_parse` | State-machine HTML tokenizer + tag/text extraction | 5MB → 50MB+ pages |
| `image_decode` | PNG decode via stb_image for multimodal agents | 20 → 200+ images |
| `bpe_tokenize` | Self-contained BPE encoder with merge table + token counting | 1MB → 10MB+ corpus |
| `markdown_tool_extract` | Code fence scanning + JSON tool call extraction | 5K → 500K responses |
| `q4_gemv` | **Block-quantized Q4_K matrix-vector product** at LLM dims | 20 → 2000 ops/config |
| `q4_gemm_prefill` | **Block-quantized Q4_K matrix-matrix multiply** (batch=256) | 10 → 500 passes |
| `rmsnorm_rope` | **Fused RMSNorm + RoPE** (36 layers) | 1K → 50K tokens |
| `moe_routing` | **Top-8-of-128 expert gating + sparse gather** | 500 → 50K tokens×60 layers |
| `vocab_sampling` | **Top-k/top-p sampling** on 151K-262K vocab | 10K → 500K samples |
| `noop` | Baseline harness sanity check (measurement overhead) | -- |

### Component Tier (29 benchmarks)

Multi-operation subsystem workloads combining CPU patterns.

| Benchmark | What It Measures | test → ref scaling |
|-----------|-----------------|-------------------|
| `node_plugin_bootstrap` | **End-to-end cold spawn of a Node-based agent CLI**: V8 bootstrap + jiti TS-on-demand compile + plugin manifest discovery + sdk-alias normalization. Reproduces the dominant (~18 s) bucket measured in F01 | 10 → 1K spawns |
| `node_fs_module_load` | Synchronous `readFileSync` + `realpathSync` + `statSync` storm as the CJS/ESM loaders drive them. Memory-latency and syscall-round-trip bound; not CPU-bound | 2K → 200K syscalls |
| `gc_pressure` | **V8 GC under P3-shaped session-store load**: allocate arrays of session-like JSON, serialize → drop → deserialize, collect Mark-Compact + Scavenger pause histogram. Parameterised by heap class (p50=10 MB, p99=100 MB) | 10MB heap, 10K ops → 100MB heap, 100K ops |
| `rag_vector_search` | HNSW index build + queries at k=10 (hnswlib) | 50K vecs/500 queries → 500K/5K |
| `rag_embedding` | Mock 384-d embedding generation for document chunks | 500 chunks×5 iter → 10K×50 |
| `tool_wasm_sandbox` | Tool execution roundtrips (WAMR or process worker) | 1K → 500K calls |
| `tool_python_sim` | Tabular sort + filter + column sums | 100K → 10M rows |
| `orchestration_mcts` | Tree search with rollouts (depth 8, width 4) | 10K → 2M rollouts |
| `orchestration_prompt` | System prompt assembly from slots (~32K chars each) | 100 → 50K assemblies |
| `edge_voice` | FFT per frame + magnitude threshold keyword detection | 500 → 500K frames |
| `env_simulation` | N-body gravity with collision detection | 100 bodies/10K steps → 2K/100K |
| `replay_sum_tree` | Prioritized replay: sample + priority update | 100K → 10M operations |
| `rollout_ipc` | POSIX shared memory with N child processes | (process-based) |
| `advantage_gae` | GAE computation over trajectories | T=10K×E=100 → T=500K×E=500 |
| `memory_sqlite` | In-memory SQLite: bulk insert + LIKE recall + updates | 1K/10K/1K → 100K/1M/100K ops |
| `provider_roundtrip` | Fake Chat Completions request/response JSON cycles | 10K → 500K roundtrips |
| `ws_message_routing` | WebSocket frames routed through session map | 100K → 50M frames |
| `session_lifecycle` | SQLite session create/compact/prune/update | 1K → 100K sessions |
| `diff_patch` | Myers diff on file pairs (dtl library) | 500 → 50K pairs |
| `file_tree_walk` | Recursive directory traversal + content hashing | 500 → 10K+ files |
| `context_compaction` | Priority-based conversation history compaction | 100 → 10K conversations |
| `pdf_text_extract` | PDF text stream extraction (Tj/TJ operators) | 50 → 500+ pages |
| `ast_treesitter` | tree-sitter JSON AST parse + full tree walk | 5MB → 50MB JSON |
| `agent_pubsub` | Multi-topic pub/sub with N publisher threads | 100K → 10M messages |
| `jsonl_transcript` | JSONL append + full parse + selective filter | 3.7MB → 37MB+ transcript |
| `session_serialize` | Bulk JSON deserialize/re-serialize + dashboard poll | 2.8MB → 28MB+ sessions |
| `conversation_tree` | Tree build from parentId + branch walk + context assembly | 100 → 10K trees |
| `causal_attention` | **GQA multi-head attention** (32Q/8KV heads) with KV cache | 100/2K-seq → 5K/8K-seq steps |
| `kv_cache_ops` | **KV cache write + read + rotation** (32 layers) | 2K → 8K seq, +rotation |

### E2E Tier (5 benchmarks)

Full pipeline workloads combining multiple operations.

| Benchmark | What It Measures | test → ref scaling |
|-----------|-----------------|-------------------|
| `research_assistant` | RAG pipeline: embed + index + multi-query | 500 → 10K chunks, 100 → 1K queries |
| `autonomous_coder` | MCTS planning + tool sandbox execution | 1K → 20K rollouts, 10 → 200 tools |
| `edge_voice_agent` | FFT + keyword detection as agent persona | 500 → 100K frames |
| `agent_turn` | Multi-step agent turn: request → tool parse → execute → respond | 1K → 50K turns |
| `cold_start` | Config parse + SQLite schema + tool list + prompt assembly | 100 → 20K startups |

## Quick Start

**Core benchmarks (no Ollama, no network):** the default mode. Builds and runs all 59 kernels against bundled data and mock providers.

```bash
# Build
python3 agentmark.py build

# Generate test data
python3 agentmark.py gen-data --size test

# Run all benchmarks (test size, ~2 minutes total)
python3 agentmark.py run --skip-integrity --report build/results.json

# Or build + run in one step
python3 agentmark.py run-all --skip-integrity --report build/results.json

# Production run (ref size, large datasets, minutes per benchmark)
python3 agentmark.py gen-data --size ref
python3 agentmark.py run --size ref --skip-integrity --timeout 600 --report build/results_ref.json
```

**Verification scenarios (Ollama + OpenClaw, end-to-end):** reproduces the measurements behind F01 through F08. Requires the Ollama setup from [Requirements → Ollama + local LLM models](#optional-ollama--local-llm-models).

```bash
# Pull the default verification models (~2.3 GB) — once
ollama pull gemma4:latest && ollama pull nomic-embed-text

# W7 — write-then-recall across storage tiers (single rep, H-NAT)
python3 verification/tools/run_w7.py --rep 0 --out-root verification/runs/F08-recall

# W8a — multi-agent coder→debugger→reviewer, pilot mode (gemma4 all three roles)
python3 verification/tools/run_w8.py --rep 0 --out-root verification/runs/F08-codereview --max-iters 6
```

See [USAGE.md](USAGE.md) for the full end-to-end profiling workflow.

## Requirements

### Core (always required)

- CMake 3.20+
- C++23-capable compiler (GCC 13+, Clang 16+, Apple Clang 15+)
- Python 3.9+
- Linux (x86_64 / ARM64) or macOS (ARM64)

The 59 core kernels (`agentmark.py run`, Tiers 0–2) are self-contained: they use bundled data (test/train/ref sets), ship mock providers where a real LLM call would be, and **do not** require Ollama or any network service. This is the SPEC-style mode — reproducible, deterministic, portable across hardware.

### Optional: Ollama + local LLM models

Ollama is only needed for the **verification-campaign scenarios** under [`verification/`](verification/) — the end-to-end OpenClaw runs that produced F01 through F08 and that `USAGE.md §Profiling workflow` shows how to reproduce. If you are running AgentMark against the bundled harness only, you can skip this entire subsection.

#### Install Ollama

| Platform | Command |
|---|---|
| macOS | `brew install ollama` *or* download from [ollama.com/download/mac](https://ollama.com/download/mac) |
| Linux (x86_64 / ARM64) | `curl -fsSL https://ollama.com/install.sh \| sh` |
| Windows | [ollama.com/download/windows](https://ollama.com/download/windows) (native installer) |
| Docker (any OS) | `docker run -d --gpus=all -v ollama:/root/.ollama -p 11434:11434 --name ollama ollama/ollama` (drop `--gpus=all` for CPU-only) |

Start the service and confirm it is listening:

```bash
ollama serve &               # or `brew services start ollama` on macOS, `systemctl --user start ollama` on Linux
curl -s http://localhost:11434/api/tags | jq .   # should return a JSON object with an (initially empty) `models` array
```

OpenClaw (and therefore AgentMark verification) talks to Ollama at `http://localhost:11434` by default; override via `OPENCLAW_OLLAMA_URL` or `openclaw.json` if Ollama runs elsewhere.

#### Required models

The verification harness reads model names from environment variables (`OC_BENCH_MODEL`, `OC_W8_{CODER,DEBUGGER,REVIEWER}_MODEL`) with sensible defaults. The table below lists every model referenced in `verification/scenarios.md`, which scenarios use it, and whether it is mandatory to reproduce a given finding.

| Model | Size (Q4) | Used by | Requirement level |
|---|---:|---|---|
| `gemma4:latest` | ~2.0 GB | P1, P2a, P2b, W1 (repo + algo), W2 (web-researcher), W3 (email-assistant), W4-captions, W6 (gateway), W7a-recall (pilot), W8a-codereview-triad (pilot, all three roles) | **Required** — default model for F01, F02, F04, F06, F07, F08-pilot |
| `nomic-embed-text` | ~275 MB | W5 (memory index + query), any scenario that touches `openclaw memory search` | **Required** for W5 and any `memorySearch` path; optional otherwise |
| `qwen2.5-coder:1.5b` | ~1.0 GB | W8a / W8b tiered-production — **coder** role | Optional (tiered W8 only) |
| `qwen2.5-coder:3b` | ~2.0 GB | W8a / W8b tiered-production — **debugger** role | Optional (tiered W8 only) |
| `qwen2.5-coder:7b` | ~4.7 GB | W8a / W8b tiered-production — **reviewer** role; also the documented minimum for passing the anchored-verdict contract in W8 (see F08 §7 note 7) | Optional (tiered W8 only) |
| `qwen2.5:14b` | ~9.0 GB | W7a stretch goal — needed to pass the `sessionB_resolution_by` arithmetic gate that gemma4 misses | Optional (stretch; see F08 §2 / §7 note 1) |

Pull the defaults (~2.3 GB total) — this is the minimum to reproduce F01/F02/F04/F06/F07 and the W7/W8 pilots:

```bash
ollama pull gemma4:latest
ollama pull nomic-embed-text
```

Pull the tiered-W8 triad (adds ~7.7 GB) — needed only for `verification/scenarios.md §W8` tiered-production mode:

```bash
ollama pull qwen2.5-coder:1.5b
ollama pull qwen2.5-coder:3b
ollama pull qwen2.5-coder:7b
```

Pull the stretch model (adds ~9 GB) — needed only for a full-gate W7a pass:

```bash
ollama pull qwen2.5:14b
```

Total disk cost depends on which modes you plan to run:

| Reproduction target | Models to pull | Total disk |
|---|---|---:|
| Core benchmarks only (no Ollama needed) | *(none)* | 0 GB |
| F01 / F04 / F06 / F07 / F08 pilots | `gemma4:latest` + `nomic-embed-text` | ~2.3 GB |
| + W8 tiered-production | + `qwen2.5-coder:{1.5b,3b,7b}` | ~10 GB |
| + full W7a gate pass | + `qwen2.5:14b` | ~19 GB |

#### Backend regime

Ollama automatically uses Metal on Apple Silicon, CUDA on NVIDIA, and ROCm on AMD, falling back to CPU if none is available. **This matters for interpreting the verification findings**: the H-NAT numbers are Regime A (integrated / unified-memory GPU). If you reproduce on a discrete-consumer GPU (Regime B) or a datacenter-class node (Regime C), you should expect `event_loop_latency` and `subprocess_spawn_cost` to promote from negligible to first-order — see [Backend regime: which inference stack did we measure?](#backend-regime-which-inference-stack-did-we-measure) earlier in this document and `verification/benchmark-map.json §inference_regimes`.

### Optional: profiling tools

Needed only if you use the Linux-`perf` wrapper or regenerate flame graphs / chronograms yourself; see [USAGE.md §Profiling workflow](USAGE.md) for the full guide.

- Linux `perf` (kernel ≥ 5.4) — for `verification/tools/perf_oc.sh`
- Brendan Gregg's [FlameGraph](https://github.com/brendangregg/FlameGraph) — auto-fetched on first use by `verification/tools/flamegraph.sh`
- Python 3.9+ (already required) is sufficient for `chronogram.py` and `cpuprofile_to_folded.py`

### Portability across machines

The core harness (`agentmark.py`, CMake, C++ kernels) uses no hardcoded paths at all. The verification harness (`verification/tools/*`) resolves every machine-specific value at runtime via `verification/tools/_bootstrap.sh`:

- **Python / pytest**: picked up from `$AGENTMARK_PY` / `$AGENTMARK_PYTEST`, a repo-local `.venv`, or `python3` on `$PATH` — whichever exists first.
- **Platform tag** (the `<host>` segment in `runs/<scenario>/<host>/live/rep-NN/`): defaults to `H-<os>-<arch>` (e.g. `H-linux-x86_64`, `H-macos-arm64`). Override with `AGENTMARK_PLATFORM=...` to pin an existing layout such as `H-NAT`.
- **OpenClaw install location**: auto-probed from `npm root -g`, Homebrew (ARM and Intel), Linux distro defaults, and the resolution of `$(which openclaw)` — in that order.
- **Scratch tmpdir**: `$TMPDIR` (honored on macOS) falling back to `/tmp` (Linux).

See [USAGE.md → Portability](USAGE.md#portability-environment-variables-the-verification-harness-only) for the complete table of environment variables and [USAGE.md → Troubleshooting](USAGE.md#troubleshooting) for the common friction points when moving to a new host.

## SPEC-Inspired Configuration

AgentMark supports SPEC CPU-style profiles for reproducible benchmarking across hardware.

### Thread Control

```bash
# Single-threaded, pinned to one core (like SPEC SPECrate copies=1)
python3 agentmark.py run --threads 1 --bind sequential --skip-integrity

# Limit to 4 threads
python3 agentmark.py run --threads 4 --skip-integrity

# Use all cores (default)
python3 agentmark.py run --skip-integrity
```

### Compiler Profiles

```bash
# Conservative "base" profile (-O2, portable)
python3 agentmark.py run-all --profile base --skip-integrity

# Aggressive "peak" profile (-O3 -ffast-math -flto)
python3 agentmark.py run-all --profile peak --skip-integrity

# Custom compiler flags
python3 agentmark.py run-all --cxx-flags="-O3 -march=znver4 -flto" --skip-integrity
```

### Config File (`agentmark.cfg`)

```ini
[default]
threads = 0          # 0 = auto (all cores)
bind = none          # none | sequential | numa
warmup = 1
runs = 3

[base]
cxx_flags = -O2
march = native
lto = off

[peak]
cxx_flags = -O3 -ffast-math
march = native
lto = on

[hardware.arm64]
cxx_flags = -O3 -mcpu=native

[hardware.x86_64]
cxx_flags = -O3 -march=native -mtune=native

[hardware.single_thread]
threads = 1
bind = sequential
```

## Data Sizing (test vs ref)

Benchmarks support two input sizes, inspired by SPEC CPU's test/train/ref approach:

| Size | Purpose | Runtime | Data | Use Case |
|------|---------|---------|------|----------|
| `test` | CI, development, quick validation | Seconds per benchmark | Small (KB-MB) | Development, regression testing |
| `ref` | Official benchmarking, production | Minutes per benchmark | Large (MB-GB) | Hardware evaluation, optimization |

```bash
# Generate data for chosen size
python3 agentmark.py gen-data --size test    # ~30 seconds
python3 agentmark.py gen-data --size ref     # ~5-10 minutes

# Run with chosen size
python3 agentmark.py run --size ref --skip-integrity --timeout 600
```

**Design principle**: with `--size ref`, each benchmark processes unique, varied data in a single pass. No repeat loops. This exercises cold caches, diverse data paths, and realistic working sets -- matching how these operations behave in production.

Benchmarks that read external data files (markdown, JSON, HTML, images, PDF, JSONL, SSE streams) use correspondingly larger generated datasets. Benchmarks with internal synthetic data (attention, GEMM, routing, etc.) increase their problem dimensions (more tokens, larger matrices, deeper trees).

## Scoring

The **AgentMark Score** is a weighted geometric mean of per-benchmark normalized scores (0-100). Weights reflect each operation's share of real-world CPU time, **calibrated against F01–F06 measurements on H-NAT** (see [Verification & Field Measurements](#verification--field-measurements) below):

| Weight | Benchmarks | Why this weight |
|--------|------------|----------------|
| 0.12 | `node_plugin_bootstrap` | Measured to own **60–65 % of active CPU** on every persona workload (F01, F06); architecturally the dominant single bucket in production agent deployments |
| 0.10 | `q4_gemv`, `cold_module_graph`, `gc_pressure`, `json_parse`, `tokenizer`, `regex_extract`, `quantized_gemm`, `composite` | Highest-frequency operations: GEMV runs for every generated token; JSON/tokenizer/regex run on every turn; cold module graph and GC pressure together account for the AgentMark-addressable portion of the Node.js runtime layer |
| 0.06-0.08 | `q4_gemm_prefill`, `causal_attention`, `markdown_parse`, `sse_stream_parse`, `bpe_tokenize`, `rag_vector_search`, `rag_embedding`, `tool_wasm_sandbox`, `node_module_resolution`, `node_fs_module_load` | Major subsystems: prefill GEMM, attention, primary I/O parsing, and the separable Node runtime components |
| 0.03-0.05 | Most component benchmarks, `node_path_ops` | Supporting operations: diff, file walk, context management, session persistence, path normalization |
| 0.02 | `noop`, `cold_start`, `edge_voice_agent`, lightweight benchmarks | Infrequent or low-CPU-impact operations |

## Verification & Field Measurements

AgentMark's kernel selection and weights are not a priori guesses. The six Node-runtime benchmarks (and the weight rebalancing above) are driven by a controlled measurement campaign documented under [`verification/`](verification/). Each finding pins a specific architectural claim to reproducible numbers on a named host ("H-NAT" = Apple M-series, Node.js v25, **Ollama running on Metal GPU** with `gemma4:latest` + `nomic-embed-text`):

> **Scope.** H-NAT is a *GPU-backed* Ollama run, not a CPU run — Metal on Apple Silicon is always on for model inference. What it is *not* is a discrete-GPU or datacenter-GPU run. The three inference regimes (A: integrated GPU, measured; B: discrete consumer GPU, not measured; C: datacenter / speculative-decoded, not measured) are tabulated above in [Backend regime](#backend-regime-which-inference-stack-did-we-measure), and each gap_candidate in [`benchmark-map.json`](verification/benchmark-map.json) that is sensitive to this axis is tagged with `measured_on_regime_a_only` + `conditional_on`.


| Finding | What it established | Runs |
|---|---|---|
| [F01](verification/findings/F01-primitives-cpu-constant.md) | `plugin_bootstrap` ≈ 17.8 s / turn, invariant across P1 cold-start, P2a standard, P2b long-response | 3 × 5 reps |
| [F02](verification/findings/F02-bootstrap-does-not-amortize.md) | Bootstrap does **not** amortize across CLI invocations on a shared warm profile (per-process-spawn, not per-profile) | 5 sequential invocations |
| [F03](verification/findings/F03-gateway-daemon-amortization.md) | Daemon/gateway mode amortizes most of the cost; break-even vs local at turn 2. Thin-client residual ≈ 2.5 s/turn | client + server profiles, 10-turn sweep |
| [F04](verification/findings/F04-phase2-consolidated.md) | Amortization plateau, response-length scaling, variance bars, W1-algo pilot | 15-rep amortization + 5-rep variance |
| [F05](verification/findings/F05-node-stress.md) | N-track (N1–N6) attributes `plugin_bootstrap` to its Node-runtime components; proposes `cold_module_graph` + `gc_pressure` as unconditional AgentMark kernels; classifies event-loop-lag (`event_loop_latency`) and spawn-overhead (`subprocess_spawn_cost`) as **regime-conditional** Tier-1 kernels (non-issue on regime A, first-order on regime C) | 35 runs |
| [F06](verification/findings/F06-persona-coverage.md) | `plugin_bootstrap` is persona-invariant at 62.5 % ± 2.2 pp across W1-repo, W1-algo (×9 problems), W2, W3, W4-captions, W5 index + query, W6 gateway, P3 p50 / p99 | 55 runs |
| [F07](verification/findings/F07-flame-evidence.md) | Flame-graph + chronogram evidence: the 6 Node-runtime kernels jointly cover **85 %–90 % of active CPU** on every scenario; `jiti.normalizeAliases` alone burns **29 %–47 %**; top-3 hot functions are identical in rank order across 10 profiles spanning 15 s – 312 s of active CPU | 3 fresh + 7 reprocessed |
| [F08](verification/findings/F08-recall-and-triad.md) | New scenarios: **W7-recall** (durable write-then-recall across storage tiers) and **W8-codereview-triad** (multi-agent iterative coder→debugger→reviewer). W7a validates the recall pipeline end-to-end (4/5 behavioral gates). W8a piloted across all three roles: **plugin_bootstrap = 65.1–65.9 % of active CPU across roles** (spread 0.8 pp), active CPU per turn = **28.7 s ± 0.3 %** — directly proves plugin_bootstrap is **per-turn, not per-workflow**, and quantifies the W8b gateway-amortization baseline (56 s of plugin_bootstrap per 3-turn iteration). Extends measured-scenario count from 10 to 12 + 3 roles. Two new gap candidates predicted: `session_replay` (W7c), `model_swap_cost` (W8b tiered). | 2 pilot scenarios |

**Aggregate result:** across 92+ controlled runs, AgentMark's original 53 kernels covered **< 10 %** of active CPU in any persona. Adding `cold_module_graph` + `gc_pressure` (the two measurement-driven proposals promoted into the suite) raises coverage to **~75 %**; the full six-kernel Node-runtime block raises it further and lets the score track the layer that actually dominates. F08 shows this envelope also **holds across roles** within a multi-agent workflow, not just across scenarios.

The measurement harness (`profile_oc.py` + `analyze_oc.py` + `classify.py` + `patterns.json`) is itself reproducible and documented in [`verification/tools/README.md`](verification/tools/README.md). Adding a new benchmark to AgentMark *requires* a verification entry of this shape -- no benchmarks are added on vibes alone.

### Profiling a workload

Three complementary views, one per question a microarchitecture reviewer usually asks. All three live under [`verification/tools/`](verification/tools/) and read the same `.cpuprofile` captures that the harness emits.

| Question | Tool | Where it runs |
|---|---|---|
| "What did my IPC, cache-miss %, branch-miss %, TLB cost look like on this workload?" | `perf_oc.sh` — wraps `perf stat` + `perf record -g`, emits `perf_stat.json` (parsed counters) and `perf.data` | Linux only (uses `perf`) |
| "Where does total CPU go, aggregated across the whole run?" (classic flame *graph*) | `flamegraph.sh` — autodetects V8 `.cpuprofile`, Linux `perf.data`, `perf script`, or pre-folded stacks; auto-fetches Brendan Gregg's FlameGraph; emits an interactive SVG | macOS, Linux, any device with a browser |
| "When, in wall-clock order, did each call happen?" (flame *chart* with time on the X-axis) | `chronogram.py` — our own implementation. Merges consecutive samples with the same stack into spans via longest-common-prefix, renders a self-contained SVG with hover tooltips | macOS + Linux (any V8 cpuprofile or Linux `perf script` text) |

The chronogram is the one we had to build ourselves: flame *graphs* aggregate and lose time, flame *charts* preserve it. Chrome DevTools and speedscope have a similar view but only for JS; this tool accepts Linux `perf script` text too, so native C/C++ code from e.g. the llama.cpp RVV backend gets the same treatment. See [`verification/tools/README.md`](verification/tools/README.md#profiling-suite) for the design notes (span construction, time math, color choice).

Typical end-to-end flow:

```bash
SCENARIO=W1-algo-easy-01
REP_DIR=verification/runs/$SCENARIO/H-NAT/live/rep-00

# 1. Capture under the canonical V8 profiler (same harness the findings above used)
verification/tools/run_scenario.py $SCENARIO --rep 0

# 2. Flamegraph (aggregated, "where") — works on any OS
verification/tools/flamegraph.sh $REP_DIR/profiles/*.cpuprofile \
    -o $REP_DIR/flamegraph.svg --title "$SCENARIO rep-0"

# 3. Chronogram (wall-time, "when") — works on any OS
verification/tools/chronogram.py $REP_DIR/profiles/*.cpuprofile \
    -o $REP_DIR/chronogram.svg

# 4. On Linux only: hardware counters + flame{graph,chart} from perf
verification/tools/perf_oc.sh -o $REP_DIR/perf -- \
    openclaw --profile bench-$SCENARIO infer model run --prompt "..." --max-tokens 16
verification/tools/flamegraph.sh  $REP_DIR/perf/perf.data   -o $REP_DIR/perf/flamegraph.svg
verification/tools/chronogram.py  --perf-script $REP_DIR/perf/perf.script \
    -o $REP_DIR/perf/chronogram.svg
```

All SVGs are self-contained (no external JS, no CDN) so they open on any device.

## Results and Reporting

```bash
# JSON report with machine info
python3 agentmark.py run --report build/results.json --skip-integrity

# HTML dashboard
python3 agentmark.py report build/results.json --html build/report.html

# Regression detection (fail if >10% slower)
python3 agentmark.py compare --baseline baseline.json --current build/results.json --threshold 0.10

# Package for sharing
python3 agentmark.py publish --result build/results.json --output results.zip
```

Results JSON includes full configuration for reproducibility:

```json
{
  "config": {
    "profile": "base",
    "threads": 1,
    "bind": "sequential",
    "cxx_flags": "-O2 -march=native"
  },
  "machine": {
    "os": "Darwin",
    "machine": "arm64",
    "cpu_count": 14,
    "cxx_compiler": "/usr/bin/c++"
  },
  "benchmarks": [...],
  "summary": {
    "total": 59,
    "passed": 59,
    "agentmark_score": 42.17
  }
}
```

## Verification

Each benchmark outputs a JSON line to stdout. The `verification` block contains only integers, booleans, strings, and integer arrays -- no floating-point comparison. The harness checks against golden files in `golden/<tier>/<benchmark>.json`.

All benchmarks are **deterministic**: same input and size produces identical verification values across runs, platforms, and compiler configurations.

## External Dependencies

All fetched automatically via CMake FetchContent:

| Library | Version | Used By |
|---------|---------|---------|
| nlohmann/json | 3.11.3 | JSON parse/validate benchmarks, session serialization |
| RE2 | 2024-06-01 | Regex extraction, PII scanning, guardrail patterns |
| simdjson | 3.6.2 | High-performance JSON parsing (SSE stream, JSONL) |
| hnswlib | 0.7.0 | RAG vector search (HNSW graph) |
| SQLite | 3.45.1 | Agent memory store, session lifecycle |
| cmark | 0.31.1 | CommonMark markdown parsing (SOUL.md, MEMORY.md) |
| dtl | 1.21 | Myers diff/patch computation (Pi `edit` tool) |
| valijson | 1.0.2 | JSON Schema validation (tool argument checking) |
| stb | latest | Image decode (multimodal agent screenshots) |
| tree-sitter | 0.22.6 | Incremental AST parsing (code understanding) |
| tree-sitter-json | 0.21.0 | JSON grammar for tree-sitter |
| WAMR | latest | WASM sandbox (optional, `AGENTMARK_USE_WAMR=ON`) |
| GoogleTest | 1.14.0 | Unit tests |

## Project Structure

```
AgentMark/
  agentmark.py           # CLI harness entry point
  agentmark.cfg          # SPEC-style configuration profiles
  CMakeLists.txt         # Root build configuration
  benchmarks/
    common/              # Shared C++ library (timer, output, checksum, thread_config)
    micro/               # 25 micro-benchmarks (incl. cold_module_graph, node_module_resolution, node_path_ops)
    component/           # 29 component-benchmarks (incl. node_plugin_bootstrap, node_fs_module_load, gc_pressure)
    e2e/                 # 5 end-to-end benchmarks
  verification/          # F01-F06 measurement campaign (profile_oc.py harness, findings/, runs/)
  harness/
    config.py            # Benchmark registry and paths
    compiler.py          # CMake build orchestration
    runner.py            # Benchmark execution with env injection
    verifier.py          # Golden file verification
    reporter.py          # Scoring, JSON/HTML reports
    config_file.py       # INI config parser (profiles)
    machine_info.py      # Hardware/compiler info collection
    integrity.py         # Source SHA-256 manifest
  data/
    generators/          # 14 deterministic data generators (gen_*.py)
    json/, markdown/, sse/, html/, pdf/, images/,
    bpe/, jsonl/, sessions/, vocab/, documents/,
    vectors/             # Generated benchmark inputs ({size}/ subdirs)
  golden/                # Verification golden files
  tests/                 # Python + C++ unit tests
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to add benchmarks, update golden files, and run tests.

## License

See repository license.
