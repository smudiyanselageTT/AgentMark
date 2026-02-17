# Changelog

All notable changes to the AgentMark benchmark suite are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

### Added

- CI workflow (GitHub Actions): data generation, build, CTest, benchmark run, harness and E2E tests.
- Harness prefers WAMR executable (`bench_tool_wasm_sandbox_wamr`) when present for the tool sandbox benchmark.
- `update-golden` subcommand to refresh golden verification files after intentional benchmark or data changes.
- Baseline comparison: `compare` subcommand to compare current results to a baseline and optionally fail on regression.
- CONTRIBUTING.md (build, add benchmark, update goldens, run tests, CI).
- RELEASE.md with release checklist.

### Changed

- README: Development/Testing section, CI mention, WAMR harness behavior.

## [1.0.0] - 2026-02-13

### Added

- Micro-benchmarks: noop, JSON parse, tokenizer, regex extract, quantized GEMM, composite pipeline.
- Component workloads: RAG vector search (HNSW), RAG embedding (mock), tool sandbox (process worker and optional WAMR), tool Python sim, MCTS, prompt templating, edge voice (FFT + keyword).
- E2E personas: Research Assistant, Autonomous Coder, Edge Voice Agent.
- Python harness: build, run, verify (golden), report (terminal + JSON + HTML), seal/verify-integrity, publish.
- Multiple runs and warmup: `--runs` and `--warmup`; median and P95 wall time in report.
- Source integrity (SHA-256 manifest).
- Optional real embedding model download script and WAMR-based WASM sandbox (default on).
- Harness unit tests and E2E tests.
