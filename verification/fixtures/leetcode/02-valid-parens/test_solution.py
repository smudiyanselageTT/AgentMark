"""Tests for Valid Parentheses. Do not edit."""

from solution import is_valid


def test_simple_paren():
    assert is_valid("()") is True


def test_all_types():
    assert is_valid("()[]{}") is True


def test_wrong_close():
    assert is_valid("(]") is False


def test_interleaved():
    assert is_valid("([)]") is False


def test_nested():
    assert is_valid("{[]}") is True


def test_empty():
    assert is_valid("") is True


def test_open_only():
    assert is_valid("(") is False


def test_close_only():
    assert is_valid(")") is False


def test_deep_nested():
    assert is_valid("(((())))") is True


def test_mixed_wrong():
    assert is_valid("[(])") is False
