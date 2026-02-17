# Release checklist

Use this checklist when cutting a new release of AgentMark.

1. **Version and changelog**
   - Update version in [CMakeLists.txt](CMakeLists.txt) if applicable (`project(AgentMark VERSION x.y.z)`).
   - In [CHANGELOG.md](CHANGELOG.md), move entries from "Unreleased" to a new `[x.y.z] - YYYY-MM-DD` section and add the release date.

2. **Build and test**
   - From a clean tree: `mkdir build && cd build && cmake .. -DCMAKE_BUILD_TYPE=Release && cmake --build .`
   - Generate data (all scripts under `data/generators/`).
   - Run: `python3 agentmark.py run-all --skip-integrity --report build/results.json`
   - Confirm all benchmarks pass and results look reasonable.
   - Run tests: `python3 -m unittest tests.test_harness tests.test_e2e.TestE2ERunOnly -v` and `ctest` in build dir.

3. **Tag**
   - Create an annotated tag: `git tag -a vx.y.z -m "Release vx.y.z"`
   - Push the tag: `git push origin vx.y.z`

4. **Publish artifacts (optional)**
   - Run: `python3 agentmark.py publish --result build/results.json --output agentmark_vx.y.z`
   - Create a GitHub Release from the tag and attach the publish directory (or a zip of it) as release assets.
   - Optionally add a short release note summarizing changes from CHANGELOG.

5. **Post-release**
   - In CHANGELOG, ensure an "Unreleased" section exists for the next cycle.
