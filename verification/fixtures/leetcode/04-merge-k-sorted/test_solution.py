"""Tests for Merge k Sorted Lists. Do not edit."""

from solution import ListNode, merge_k_lists


def make_list(values):
    head = None
    for v in reversed(values):
        head = ListNode(v, head)
    return head


def to_list(head):
    out = []
    while head is not None:
        out.append(head.val)
        head = head.next
    return out


def test_basic():
    lists = [make_list([1, 4, 5]), make_list([1, 3, 4]), make_list([2, 6])]
    assert to_list(merge_k_lists(lists)) == [1, 1, 2, 3, 4, 4, 5, 6]


def test_empty_outer():
    assert merge_k_lists([]) is None


def test_all_none():
    assert merge_k_lists([None, None, None]) is None


def test_mixed_none():
    lists = [None, make_list([1, 2]), None]
    assert to_list(merge_k_lists(lists)) == [1, 2]


def test_singletons():
    lists = [make_list([1]), make_list([2]), make_list([3])]
    assert to_list(merge_k_lists(lists)) == [1, 2, 3]


def test_negatives():
    lists = [make_list([-1, 0, 1]), make_list([-2, 2])]
    assert to_list(merge_k_lists(lists)) == [-2, -1, 0, 1, 2]


def test_single_list():
    lists = [make_list([1, 2, 3, 4])]
    assert to_list(merge_k_lists(lists)) == [1, 2, 3, 4]


def test_many_singletons():
    k = 100
    lists = [make_list([i]) for i in range(k)]
    assert to_list(merge_k_lists(lists)) == list(range(k))
