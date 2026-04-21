# Word Ladder II (hard)

Given two words `begin_word` and `end_word`, and a word list `word_list`, return **all** the shortest transformation sequences from `begin_word` to `end_word`, such that:

1. Only one letter changes per step.
2. Every intermediate word must exist in `word_list`.
3. `begin_word` does **not** need to be in `word_list`, but `end_word` must be.

If no transformation sequence exists, return an empty list.

## Function signature

```python
def find_ladders(begin_word: str, end_word: str, word_list: list[str]) -> list[list[str]]:
    ...
```

## Examples

```
begin_word = "hit"
end_word   = "cog"
word_list  = ["hot","dot","dog","lot","log","cog"]
# Returns (order of paths not specified):
# [
#   ["hit","hot","dot","dog","cog"],
#   ["hit","hot","lot","log","cog"],
# ]

begin_word = "hit"
end_word   = "cog"
word_list  = ["hot","dot","dog","lot","log"]
# Returns [] because "cog" is not in word_list.

begin_word = "a"
end_word   = "c"
word_list  = ["a","b","c"]
# Returns [["a","c"]].
```

## Constraints

- `1 <= len(begin_word) == len(end_word) <= 10`.
- `1 <= len(word_list) <= 500`.
- All words consist of lowercase ASCII letters.
- All words in `word_list` are unique.

Target: **BFS from `begin_word`** to compute the shortest-path depth graph (parents/predecessors), then **backtrack** to reconstruct *all* shortest paths. A plain DFS from source will TLE on the largest cases. You may need to handle the symmetric ordering of output paths (tests check set-equality, not list-equality).
