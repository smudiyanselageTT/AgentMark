# AgentMark

A CPU benchmark suite for AI agent and LLM inference workloads. AgentMark measures how well a processor handles the full spectrum of agentic AI operations -- from orchestration and structured data parsing to quantized matrix algebra and memory-bandwidth-limited inference kernels.

**53 benchmarks** across 3 tiers, with data-scaled workloads that run for seconds (test) or minutes (ref) per benchmark.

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

## Benchmark Suite

### Micro Tier (22 benchmarks)

Kernel-level workloads that isolate specific CPU operations. Each measures a single computational pattern.

| Benchmark | What It Measures | test → ref scaling |
|-----------|-----------------|-------------------|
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

### Component Tier (26 benchmarks)

Multi-operation subsystem workloads combining CPU patterns.

| Benchmark | What It Measures | test → ref scaling |
|-----------|-----------------|-------------------|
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

## Requirements

- CMake 3.20+
- C++23-capable compiler (GCC 13+, Clang 16+, Apple Clang 15+)
- Python 3.9+
- Linux (x86_64 / ARM64) or macOS (ARM64)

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

The **AgentMark Score** is a weighted geometric mean of per-benchmark normalized scores (0-100). Weights reflect each operation's share of real-world CPU time:

| Weight | Benchmarks | Why this weight |
|--------|------------|----------------|
| 0.10 | `q4_gemv`, `json_parse`, `tokenizer`, `regex_extract`, `quantized_gemm`, `composite` | Highest-frequency operations: GEMV runs for every generated token, JSON/tokenizer/regex run on every turn |
| 0.06-0.08 | `q4_gemm_prefill`, `causal_attention`, `markdown_parse`, `sse_stream_parse`, `bpe_tokenize`, `rag_vector_search`, `rag_embedding`, `tool_wasm_sandbox` | Major subsystems: prefill GEMM, attention, and primary I/O parsing |
| 0.03-0.05 | Most component benchmarks | Supporting operations: diff, file walk, context management, session persistence |
| 0.02 | `noop`, `cold_start`, `edge_voice_agent`, lightweight benchmarks | Infrequent or low-CPU-impact operations |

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
    "total": 53,
    "passed": 53,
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
    micro/               # 22 micro-benchmarks
    component/           # 26 component-benchmarks
    e2e/                 # 5 end-to-end benchmarks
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
