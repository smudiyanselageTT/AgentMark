# LRU Cache (medium)

Design a data structure that implements a Least-Recently-Used (LRU) cache with fixed capacity.

## Class signature

```python
class LRUCache:
    def __init__(self, capacity: int) -> None:
        ...

    def get(self, key: int) -> int:
        """Return the value if present; return -1 otherwise. Counts as a 'use'."""

    def put(self, key: int, value: int) -> None:
        """Insert or update the key. If the cache exceeds capacity, evict the
        least-recently-used key. Counts as a 'use' of the key."""
```

## Semantics

- A "use" = any successful `get` or any `put` (insert or overwrite).
- On eviction, the least-recently used key is removed. Ties are impossible because each operation updates recency.
- `put` with an existing key overwrites the value and marks it most-recently-used.
- `get` on a missing key returns `-1` and does not modify recency.

## Examples

```
cache = LRUCache(2)
cache.put(1, 1)          # cache = {1: 1}
cache.put(2, 2)          # cache = {1: 1, 2: 2}
cache.get(1)             # returns 1; 1 is now MRU
cache.put(3, 3)          # evicts 2; cache = {1: 1, 3: 3}
cache.get(2)             # returns -1
cache.put(4, 4)          # evicts 1; cache = {4: 4, 3: 3}
cache.get(1)             # returns -1
cache.get(3)             # returns 3
cache.get(4)             # returns 4
```

## Constraints

- `1 <= capacity <= 10_000`.
- `0 <= key, value <= 10**9`.
- At most `2 * 10**5` calls combined.

Target: O(1) average for both `get` and `put` — use a doubly-linked list + hash map.
