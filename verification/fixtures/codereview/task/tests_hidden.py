"""Hidden test suite — the debugger CAN run this (via pytest); the coder MUST
NOT be given the contents directly. Each test encodes a specific failure mode
from the spec that a small (1.5B-class) coder model routinely misses on
first attempt, driving the code -> debug -> review iteration."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

from impl import normalize_identifier  # noqa: E402


def test_basic_mixed_case():
    assert normalize_identifier("Hello-World!!") == "hello_world"


def test_empty_string_returns_underscore():
    # Spec rule 5: empty result -> "_"
    assert normalize_identifier("") == "_"


def test_only_underscores_returns_underscore():
    # "___" -> collapse to "_" -> strip to "" -> rule 5 -> "_"
    assert normalize_identifier("___") == "_"


def test_leading_and_trailing_underscores_stripped():
    assert normalize_identifier("__foo__bar__") == "foo_bar"


def test_plain_alnum():
    assert normalize_identifier("ABC123") == "abc123"


def test_only_specials_returns_underscore():
    # "  .!?  " -> "________" -> "_" -> strip -> "" -> rule 5 -> "_"
    assert normalize_identifier("  .!?  ") == "_"


def test_unicode_letters_are_nonidentifier():
    # Spec rule 2 explicitly maps non-ASCII-alnum to "_", including Unicode
    # letters. π is NOT kept as "pi"; it becomes "_", which then collapses
    # with the following "-" into one "_", then is stripped by rule 4.
    # Expected: "value" (not "_value", not "pi_value").
    assert normalize_identifier("π-value") == "value"


def test_all_dashes():
    assert normalize_identifier("a-b-c-d") == "a_b_c_d"
