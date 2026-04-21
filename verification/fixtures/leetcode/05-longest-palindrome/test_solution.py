"""Tests for Longest Palindromic Substring. Do not edit."""

from solution import longest_palindrome


def test_babad():
    r = longest_palindrome("babad")
    assert r in ("bab", "aba")


def test_cbbd():
    assert longest_palindrome("cbbd") == "bb"


def test_single():
    assert longest_palindrome("a") == "a"


def test_empty():
    assert longest_palindrome("") == ""


def test_two_different():
    r = longest_palindrome("ac")
    assert r in ("a", "c")


def test_embedded():
    assert longest_palindrome("forgeeksskeegfor") == "geeksskeeg"


def test_all_same():
    assert longest_palindrome("aaaa") == "aaaa"


def test_no_repeat():
    r = longest_palindrome("abcdefg")
    assert len(r) == 1
    assert r in "abcdefg"


def test_full_palindrome():
    assert longest_palindrome("racecar") == "racecar"


def test_even_length():
    assert longest_palindrome("abba") == "abba"
