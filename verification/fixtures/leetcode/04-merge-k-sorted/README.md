# Merge k Sorted Lists (medium)

You are given a list of `k` singly-linked lists, each sorted in non-decreasing order by `val`. Merge them into one sorted list and return its head.

## Provided type

```python
class ListNode:
    def __init__(self, val: int = 0, nxt: "ListNode | None" = None):
        self.val = val
        self.next = nxt
```

## Function signature

```python
def merge_k_lists(lists: list[ListNode | None]) -> ListNode | None:
    ...
```

## Examples

- Input `[1->4->5, 1->3->4, 2->6]` → output `1->1->2->3->4->4->5->6`.
- Input `[]` → output `None`.
- Input `[None]` → output `None`.
- Input `[None, 1->2]` → output `1->2`.

## Constraints

- `0 <= k <= 10_000`.
- `0 <= total nodes <= 100_000`.
- `-10**4 <= val <= 10**4`.

Target: O(N log k) time via min-heap, or O(N log k) via divide-and-conquer pairwise merges.
