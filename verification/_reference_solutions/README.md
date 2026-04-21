# Reference Solutions

Reference implementations for the `W1-algo-*` problems in
[`../fixtures/leetcode/`](../fixtures/leetcode/).

**These are NOT distributed to the agent.** They exist only to:

1. Validate that `test_solution.py` passes exactly `expected_pass_count` tests
   against a known-correct implementation.
2. Let a human judge differentiate between an agent bug and a test bug when
   a benchmark run fails unexpectedly.

The benchmark harness copies `fixtures/leetcode/NN-<slug>/` into the agent's
sandbox. It does NOT copy this directory. Keep it that way.
