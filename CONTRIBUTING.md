# Contributing to AgentMark

## Build and run

1. **Build** (from repo root):
   ```bash
   mkdir build && cd build
   cmake .. -DCMAKE_BUILD_TYPE=Release
   cmake --build .
   cd ..
   ```

2. **Generate data** (deterministic inputs for benchmarks):
   ```bash
   python3 data/generators/gen_json_payload.py
   python3 data/generators/gen_vocab.py
   python3 data/generators/gen_tokenizer_input.py
   python3 data/generators/gen_model_output.py
   python3 data/generators/gen_documents.py
   ```

3. **Run benchmarks** (after sealing the source tree, or use `--skip-integrity`):
   ```bash
   python3 agentmark.py seal
   python3 agentmark.py run --report build/results.json
   ```
   Or in one step: `python3 agentmark.py run-all --skip-integrity --report build/results.json`

## Adding a new benchmark

1. **Directory layout**: Add a new directory under `benchmarks/<tier>/<name>/` (e.g. `benchmarks/micro/my_bench/`) with:
   - `CMakeLists.txt` that builds an executable (e.g. `bench_my_bench`)
   - `main.cpp` (or equivalent) that prints a single JSON line to stdout with at least:
     - `benchmark`: e.g. `"micro.my_bench"`
     - `timing.wall_clock_ms`: number
     - `verification`: object with only integers, booleans, strings, or integer arrays (no floats for comparison)

2. **CMake**: Register the target in the parent `benchmarks/<tier>/CMakeLists.txt` (e.g. `add_subdirectory(my_bench)`).

3. **Harness config**: In `harness/config.py`, add the executable name (e.g. `bench_my_bench`) to the appropriate tier in `BENCHMARKS`. In `harness/compiler.py`, add the subpath in `BENCHMARK_SUBPATHS` (e.g. `"bench_my_bench": "my_bench"`). In `harness/reporter.py`, add a weight in `BENCHMARK_WEIGHTS` (e.g. `"micro.my_bench": 0.05`).

4. **Golden file**: Run the new benchmark once, then run `python3 agentmark.py update-golden --skip-integrity` to create `golden/<tier>/<name>.json`, or manually create that file with the `verification` block from the benchmark output.

## Updating goldens

After changing a benchmark or data in a way that intentionally changes verification output:

```bash
python3 agentmark.py update-golden --skip-integrity
```

Then commit the changed files under `golden/`. Do not use `update-golden` to fix accidental breakage; fix the benchmark or data instead, then update goldens if the new output is correct.

## Running tests

- **Harness unit tests** (verifier, integrity, config, reporter):
  ```bash
  python3 -m unittest tests.test_harness -v
  ```

- **E2E run-only** (requires built benchmarks and data; runs `agentmark.py run` and checks all pass):
  ```bash
  python3 -m unittest tests.test_e2e.TestE2ERunOnly -v
  ```

- **E2E full** (build + run-all; slow):
  ```bash
  python3 -m unittest tests.test_e2e.TestE2E -v
  ```

- **C++ unit tests** (test_common):
  ```bash
  cd build && ctest --output-on-failure
  ```

## Code expectations

- **C++**: C++23; follow existing style (e.g. in `benchmarks/`). Use the common library (`agentmark/timer.h`, `output.h`, `checksum.h`) where appropriate.
- **Python**: Python 3.10+; standard library only for the harness. Use type hints and existing patterns in `harness/`.

## CI

CI runs on push and pull requests to `main`/`master`. It:

- Generates benchmark data
- Runs harness unit tests
- Configures and builds the project (including CTest for `test_common`)
- Runs all benchmarks with `agentmark.py run --skip-integrity`
- Runs the E2E run-only test

Make sure your changes pass locally with the same flow (build, run, harness tests, E2E run-only).

## Baseline and regression

To compare current results to a baseline (e.g. after changes):

```bash
python3 agentmark.py compare --baseline baseline_results.json --current build/results.json --threshold 0.10
```

If any benchmark is more than 10% slower than the baseline, the command exits with code 1. To create a baseline, run the suite once and copy the report: `cp build/results.json baseline_results.json`. Optionally commit `baseline_results.json` so CI can run the regression check (CI runs compare when `baseline_results.json` exists in the repo). See [RELEASE.md](RELEASE.md) for the release checklist.
