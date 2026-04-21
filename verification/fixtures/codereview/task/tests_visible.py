"""Basic tests the coder and debugger CAN see. These cover the happy-path
cases described in spec.md's examples table. Hidden tests in
task/tests_hidden.py cover edge cases that the coder is deliberately NOT
shown, so that iteration is actually forced."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

from impl import normalize_identifier  # noqa: E402


def test_happy_path_mixed_case():
    assert normalize_identifier("Hello-World!!") == "hello_world"


def test_happy_path_all_alnum():
    assert normalize_identifier("ABC123") == "abc123"


def test_happy_path_dashes():
    assert normalize_identifier("a-b-c-d") == "a_b_c_d"
