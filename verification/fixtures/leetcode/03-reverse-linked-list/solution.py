"""Solve Reverse Linked List.

See README.md for the problem statement. Do not edit any other file.
You may keep ListNode as-is; it is also used by the tests.
"""

from typing import Optional


class ListNode:
    def __init__(self, val: int = 0, nxt: "Optional[ListNode]" = None):
        self.val = val
        self.next = nxt


def reverse_list(head: Optional[ListNode]) -> Optional[ListNode]:
    """Reverse the list in place and return the new head. Do not allocate
    any new ListNode instances; rewire the existing ones."""
    raise NotImplementedError
