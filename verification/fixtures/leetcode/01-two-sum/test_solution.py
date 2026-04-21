"""Tests for Two Sum. Do not edit."""

from solution import two_sum


def _matches(result, expected):
    return sorted(result) == sorted(expected)


def test_basic():
    assert _matches(two_sum([2, 7, 11, 15], 9), [0, 1])


def test_different_order():
    assert _matches(two_sum([3, 2, 4], 6), [1, 2])


def test_duplicates():
    assert _matches(two_sum([3, 3], 6), [0, 1])


def test_negatives():
    assert _matches(two_sum([-1, -2, -3, -4, -5], -8), [2, 4])


def test_zero_sum():
    nums = [0, 4, 3, 0]
    r = two_sum(nums, 0)
    assert r[0] != r[1]
    assert nums[r[0]] + nums[r[1]] == 0


def test_large_values():
    assert _matches(two_sum([10**9, -(10**9), 5], 0), [0, 1])


def test_first_and_last():
    # [1,2,4,5,7] with target 8 has exactly one pair: indices (0, 4) -> 1+7.
    assert _matches(two_sum([1, 2, 4, 5, 7], 8), [0, 4])


def test_long_array():
    nums = list(range(10_000))
    nums[-1] = -1
    r = two_sum(nums, -1 + 7)
    assert r[0] != r[1]
    assert nums[r[0]] + nums[r[1]] == -1 + 7
