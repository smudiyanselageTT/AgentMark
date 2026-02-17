# AgentMark

A CPU benchmark suite for AI agent workloads. AgentMark measures the CPU's ability to handle orchestration, context switching, structured data parsing, and latency-sensitive tasks typical of agentic workflows.

## Tiers

- **Micro-benchmarks**: Tokenizer stress, JSON parse, regex extraction, quantized GEMM, composite pipeline.
- **Component workloads**: RAG vector search (HNSW), RAG embedding (mock), tool sandbox (WAMR in-process when built, else process worker), data-ops simulation, MCTS planner, prompt templating, edge voice (FFT + keyword).
- **E2E personas**: Research Assistant (chunk + embed + index + query), Autonomous Coder (MCTS + sandbox loop), Edge Voice Agent (FFT + keyword).

## Requirements

- CMake 3.20+, C++23-capable compiler (GCC/Clang)
- Python 3.10+ (for harness)
- Linux (x86_64/ARM64) or macOS (ARM64)

## Build

```bash
mkdir build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release
cmake --build .
```

WAMR-based WASM sandbox is built by default (runs a minimal WASM in-process). To disable it (use process worker only):

```bash
cmake .. -DCMAKE_BUILD_TYPE=Release -DAGENTMARK_USE_WAMR=OFF
```

## Data setup

Generate benchmark data (deterministic):

```bash
python3 data/generators/gen_json_payload.py
python3 data/generators/gen_vocab.py
python3 data/generators/gen_tokenizer_input.py
python3 data/generators/gen_model_output.py
python3 data/generators/gen_documents.py
```

### Optional: real embedding model

The RAG embedding benchmark uses deterministic mock embeddings by default. To use a real GGUF embedding model (e.g. with [llama.cpp](https://github.com/ggml-org/llama.cpp)):

```bash
./data/models/download_embedding_model.sh
# Then run llama-server in embedding mode and use the /v1/embeddings endpoint, or
# set AGENTMARK_EMBED_MODEL to the path of the downloaded .gguf (for use with compatible tools).
```

## Harness

- **Seal source tree** (required before run with integrity check):
  ```bash
  python3 agentmark.py seal
  ```
- **Build and run all benchmarks**:
  ```bash
  python3 agentmark.py run-all --report build/results.json
  ```
- **Run only** (no build, requires prior build):
  ```bash
  python3 agentmark.py run --report build/results.json
  ```
- **Verify source integrity**:
  ```bash
  python3 agentmark.py verify-integrity
  ```
- **Report from JSON**:
  ```bash
  python3 agentmark.py report build/results.json --html build/report.html
  ```
- **Publish** (package results + machine info + source SHA for upload):
  ```bash
  python3 agentmark.py publish --result build/results.json --output build/publish_dir
  ```
- **Update goldens** (after intentional benchmark or data changes):
  ```bash
  python3 agentmark.py update-golden --skip-integrity
  ```
- **Compare to baseline** (fail if current run regresses by more than threshold):
  ```bash
  python3 agentmark.py compare --baseline baseline_results.json --current build/results.json --threshold 0.10
  ```

When WAMR is built (default), the harness runs the in-process WAMR benchmark for the tool sandbox; otherwise it runs the process-based worker.

## CI

CI runs on push and pull requests to `main`/`master`: it generates data, builds the project, runs CTest, runs all benchmarks with verification, and runs the harness and E2E tests. See [.github/workflows/ci.yml](.github/workflows/ci.yml).

## Development and testing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to add a benchmark, update goldens, and run tests. Quick test commands:

```bash
python3 -m unittest tests.test_harness -v
python3 -m unittest tests.test_e2e.TestE2ERunOnly -v   # after build
cd build && ctest --output-on-failure
```

## Verification

Each benchmark prints a JSON line to stdout. The harness compares the `verification` block (integers, booleans, integer arrays only) against golden files in `golden/<tier>/<benchmark>.json`. No floating-point comparison is used.

## Metrics

- **AgentMark Score**: Composite weighted score from all benchmarks (reported in run/report).
- **Per-benchmark**: Wall time, CPU time, and tier-specific metrics (QPS, throughput, etc.).

## License

See repository license.
