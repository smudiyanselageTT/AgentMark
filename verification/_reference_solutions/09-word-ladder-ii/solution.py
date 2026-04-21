from collections import defaultdict
from typing import List


def find_ladders(begin_word: str, end_word: str, word_list: List[str]) -> List[List[str]]:
    word_set = set(word_list)
    if end_word not in word_set:
        return []
    if begin_word == end_word:
        return [[begin_word]]

    parents = defaultdict(set)
    visited = {begin_word}
    current = {begin_word}
    found = False
    alphabet = "abcdefghijklmnopqrstuvwxyz"

    while current and not found:
        next_level = set()
        for word in current:
            for i in range(len(word)):
                for c in alphabet:
                    nw = word[:i] + c + word[i + 1:]
                    if nw == word or nw not in word_set or nw in visited:
                        continue
                    next_level.add(nw)
                    parents[nw].add(word)
                    if nw == end_word:
                        found = True
        visited |= next_level
        current = next_level

    if not found:
        return []

    results: List[List[str]] = []

    def backtrack(word: str, path: List[str]) -> None:
        if word == begin_word:
            results.append([begin_word] + list(reversed(path)))
            return
        for p in parents[word]:
            backtrack(p, path + [word])

    backtrack(end_word, [])
    return results
