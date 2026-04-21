# AgentMark Verification — Coder Problem Set

Nine curated algorithmic problems across three difficulty tiers, used by the `W1-algo-*` scenarios in [`../../scenarios.md`](../../scenarios.md). Problem statements are original prose; the underlying algorithmic ideas are classic (identifiable on major competitive-coding sites) but no proprietary text is copied.

## Problem index

| # | Dir | Title | Tier | Tests | Canonical algorithmic shape |
|---|---|---|---|---|---|
| 1 | `01-two-sum/` | Two Sum | easy | 8 | array + hash map |
| 2 | `02-valid-parens/` | Valid Parentheses | easy | 10 | stack |
| 3 | `03-reverse-linked-list/` | Reverse Singly-Linked List | easy | 6 | iterative pointer rewiring |
| 4 | `04-merge-k-sorted/` | Merge k Sorted Lists | medium | 8 | heap / divide-conquer |
| 5 | `05-longest-palindrome/` | Longest Palindromic Substring | medium | 10 | expand-around-center / DP |
| 6 | `06-lru-cache/` | LRU Cache | medium | 12 | doubly-linked list + hash |
| 7 | `07-median-sorted-arrays/` | Median of Two Sorted Arrays | hard | 14 | binary search on partition |
| 8 | `08-regex-match/` | Regex Match (`.` and `*`) | hard | 18 | recursion + memoization |
| 9 | `09-word-ladder-ii/` | Word Ladder II | hard | 10 | BFS + path reconstruction |

## Per-problem layout

Each problem directory will contain:

```
NN-<slug>/
  README.md              # problem statement (committed now)
  solution.py            # stub with function signature(s) — agent implements (TBD fixture build)
  test_solution.py       # pinned pytest cases (TBD fixture build)
  expected_pass_count    # integer; number of pytest cases (committed now)
```

The agent is told to edit only `solution.py`. The harness runs `pytest test_solution.py -q` after the agent declares DONE and checks that `expected_pass_count` tests pass.

## Difficulty intent

| Tier | Expected solve rate (strong model) | Expected turn count | Why |
|---|---|---|---|
| easy | >95% | 2–4 | direct implementations, short code, one-shot viable |
| medium | 60–90% | 5–10 | requires multi-step reasoning, may need test-driven iteration |
| hard | 30–70% | 10–20 | long context, deep reasoning, frequent debug cycles; triggers `context_compaction` |

The goal is *measurement*, not benchmarking model intelligence — we expect all models to do well on easy and degrade on hard, which is exactly the difficulty gradient we want for observing how client-side CPU kernels scale with task complexity.
