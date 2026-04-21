# Reverse Singly-Linked List (easy)

Given the head of a singly-linked list, reverse the list and return the new head.

## Provided type

```python
class ListNode:
    def __init__(self, val: int = 0, nxt: "ListNode | None" = None):
        self.val = val
        self.next = nxt
```

## Function signature

```python
def reverse_list(head: ListNode | None) -> ListNode | None:
    ...
```

## Examples

- Input `1 -> 2 -> 3 -> 4 -> 5`, output `5 -> 4 -> 3 -> 2 -> 1`.
- Input `1 -> 2`, output `2 -> 1`.
- Input `None`, output `None`.

## Constraints

- `0 <= length <= 5_000`.
- `-10**6 <= val <= 10**6`.

Target: O(n) time, O(1) extra space. Must not construct new nodes.
