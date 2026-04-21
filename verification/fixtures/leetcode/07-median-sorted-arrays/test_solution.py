"""Tests for Median of Two Sorted Arrays. Do not edit."""

from solution import find_median


def test_odd_basic():
    assert find_median([1, 3], [2]) == 2.0


def test_even_basic():
    assert find_median([1, 2], [3, 4]) == 2.5


def test_first_empty():
    assert find_median([], [1]) == 1.0


def test_second_empty():
    assert find_median([1], []) == 1.0


def test_all_zeros():
    assert find_median([0, 0], [0, 0]) == 0.0


def test_interleaved_even():
    assert find_median([1, 3, 5, 7], [2, 4, 6, 8]) == 4.5


def test_interleaved_odd():
    assert find_median([1, 3, 5], [2, 4, 6, 7]) == 4.0


def test_one_element_each():
    assert find_median([1], [2]) == 1.5


def test_duplicates_across():
    assert find_median([1, 2, 3], [1, 2, 3]) == 2.0


def test_negatives():
    assert find_median([-5, -3, -1], [-4, -2]) == -3.0


def test_skewed():
    assert find_median([1, 2, 3, 4, 5, 6, 7], [8]) == 4.5


def test_all_first_smaller():
    assert find_median([1, 2, 3, 4], [5, 6, 7, 8]) == 4.5


def test_all_second_smaller():
    assert find_median([5, 6, 7, 8], [1, 2, 3, 4]) == 4.5


def test_large():
    a = list(range(0, 1000, 2))
    b = list(range(1, 1000, 2))
    assert find_median(a, b) == 499.5
