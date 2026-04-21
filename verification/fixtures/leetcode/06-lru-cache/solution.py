"""Solve LRU Cache.

See README.md for the problem statement. Do not edit any other file.
Both get and put must be O(1) amortised.
"""


class LRUCache:
    def __init__(self, capacity: int):
        raise NotImplementedError

    def get(self, key: int) -> int:
        """Return the value for key, or -1 if missing. Must mark key as
        most-recently-used on hit."""
        raise NotImplementedError

    def put(self, key: int, value: int) -> None:
        """Insert or update key->value. If the cache exceeds capacity,
        evict the least-recently-used entry."""
        raise NotImplementedError
