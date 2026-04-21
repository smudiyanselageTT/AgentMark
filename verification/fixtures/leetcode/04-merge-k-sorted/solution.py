"""Solve Merge k Sorted Lists.

See README.md for the problem statement. Do not edit any other file.
"""

from typing import List, Optional


class ListNode:
    def __init__(self, val: int = 0, nxt: "Optional[ListNode]" = None):
        self.val = val
        self.next = nxt


def merge_k_lists(lists: List[Optional[ListNode]]) -> Optional[ListNode]:
    """Merge k sorted singly-linked lists into one sorted singly-linked list.
    Return the head (or None for empty input). Target: O(N log k)."""
    raise NotImplementedError
