"""Tests for Regex Match. Do not edit."""

from solution import is_match


def test_literal_mismatch():
    assert is_match("aa", "a") is False


def test_star_expands():
    assert is_match("aa", "a*") is True


def test_dot_star_anything():
    assert is_match("ab", ".*") is True


def test_c_star_zero_then_match():
    assert is_match("aab", "c*a*b") is True


def test_complex_false():
    assert is_match("mississippi", "mis*is*p*.") is False


def test_a_star_plus_literal():
    assert is_match("aaa", "a*a") is True


def test_empty_empty():
    assert is_match("", "") is True


def test_empty_dot_star():
    assert is_match("", ".*") is True


def test_unmatched_trailing():
    assert is_match("ab", ".*c") is False


def test_mixed_stars_full():
    assert is_match("aaa", "ab*a*c*a") is True


def test_empty_a_star():
    assert is_match("", "a*") is True


def test_dot_single():
    assert is_match("a", ".") is True


def test_dot_star_suffix():
    assert is_match("abc", "a.*") is True


def test_b_star_negative():
    assert is_match("aaa", "ab*a") is False


def test_mixed_stars_aaca():
    assert is_match("aaca", "ab*a*c*a") is True


def test_b_star_expand():
    assert is_match("abbbbc", "ab*c") is True


def test_literal_match():
    assert is_match("abc", "abc") is True


def test_all_stars_match_empty():
    assert is_match("", "a*b*c*") is True
