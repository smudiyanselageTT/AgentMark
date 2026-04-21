"""Tests for Reverse Linked List. Do not edit."""

from solution import ListNode, reverse_list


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


def test_normal():
    assert to_list(reverse_list(make_list([1, 2, 3, 4, 5]))) == [5, 4, 3, 2, 1]


def test_two():
    assert to_list(reverse_list(make_list([1, 2]))) == [2, 1]


def test_empty():
    assert reverse_list(None) is None


def test_single():
    r = reverse_list(make_list([42]))
    assert r is not None
    assert r.val == 42
    assert r.next is None


def test_no_new_nodes():
    original = make_list([1, 2, 3])
    original_ids = set()
    n = original
    while n is not None:
        original_ids.add(id(n))
        n = n.next
    reversed_head = reverse_list(original)
    reversed_ids = set()
    n = reversed_head
    while n is not None:
        reversed_ids.add(id(n))
        n = n.next
    assert original_ids == reversed_ids


def test_large():
    n = 2000
    head = reverse_list(make_list(list(range(n))))
    assert to_list(head) == list(range(n - 1, -1, -1))
