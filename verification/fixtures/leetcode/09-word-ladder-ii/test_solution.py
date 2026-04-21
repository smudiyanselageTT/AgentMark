"""Tests for Word Ladder II. Do not edit."""

from solution import find_ladders


def _as_set(paths):
    return frozenset(tuple(p) for p in paths)


def test_basic_two_paths():
    result = find_ladders("hit", "cog", ["hot", "dot", "dog", "lot", "log", "cog"])
    expected = [
        ["hit", "hot", "dot", "dog", "cog"],
        ["hit", "hot", "lot", "log", "cog"],
    ]
    assert _as_set(result) == _as_set(expected)


def test_end_not_in_list():
    assert find_ladders("hit", "cog", ["hot", "dot", "dog", "lot", "log"]) == []


def test_trivial_one_step():
    result = find_ladders("a", "c", ["a", "b", "c"])
    assert _as_set(result) == _as_set([["a", "c"]])


def test_begin_not_required_in_list():
    result = find_ladders("hot", "dog", ["hot", "dot", "dog"])
    assert _as_set(result) == _as_set([["hot", "dot", "dog"]])


def test_single_letter_end_in_list():
    result = find_ladders("a", "b", ["b"])
    assert _as_set(result) == _as_set([["a", "b"]])


def test_empty_word_list():
    assert find_ladders("a", "b", []) == []


def test_unreachable():
    assert find_ladders("cat", "dog", ["bat"]) == []


def test_multiple_equal_paths_min_count():
    result = find_ladders(
        "red", "tax", ["ted", "tex", "red", "tax", "tad", "den", "rex", "pee"]
    )
    assert len(result) >= 2


def test_all_paths_are_shortest():
    result = find_ladders("hit", "cog", ["hot", "dot", "dog", "lot", "log", "cog"])
    if result:
        length = len(result[0])
        assert all(len(p) == length for p in result)


def test_paths_are_valid_transformations():
    result = find_ladders("hit", "cog", ["hot", "dot", "dog", "lot", "log", "cog"])
    for path in result:
        assert path[0] == "hit"
        assert path[-1] == "cog"
        for i in range(len(path) - 1):
            a, b = path[i], path[i + 1]
            diffs = sum(1 for x, y in zip(a, b) if x != y)
            assert diffs == 1
