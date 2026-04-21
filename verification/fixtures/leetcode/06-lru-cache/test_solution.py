"""Tests for LRU Cache. Do not edit."""

from solution import LRUCache


def test_basic_put_get():
    c = LRUCache(2)
    c.put(1, 1)
    assert c.get(1) == 1


def test_miss_returns_neg1():
    c = LRUCache(2)
    assert c.get(99) == -1


def test_eviction():
    c = LRUCache(2)
    c.put(1, 1)
    c.put(2, 2)
    c.put(3, 3)
    assert c.get(1) == -1
    assert c.get(2) == 2
    assert c.get(3) == 3


def test_get_updates_recency():
    c = LRUCache(2)
    c.put(1, 1)
    c.put(2, 2)
    c.get(1)
    c.put(3, 3)
    assert c.get(1) == 1
    assert c.get(2) == -1
    assert c.get(3) == 3


def test_put_update_existing():
    c = LRUCache(2)
    c.put(1, 1)
    c.put(1, 10)
    assert c.get(1) == 10


def test_put_updates_recency():
    c = LRUCache(2)
    c.put(1, 1)
    c.put(2, 2)
    c.put(1, 10)
    c.put(3, 3)
    assert c.get(1) == 10
    assert c.get(2) == -1
    assert c.get(3) == 3


def test_capacity_1():
    c = LRUCache(1)
    c.put(1, 1)
    c.put(2, 2)
    assert c.get(1) == -1
    assert c.get(2) == 2


def test_repeated_get():
    c = LRUCache(2)
    c.put(1, 1)
    assert c.get(1) == 1
    assert c.get(1) == 1


def test_leet_example():
    c = LRUCache(2)
    c.put(1, 1)
    c.put(2, 2)
    assert c.get(1) == 1
    c.put(3, 3)
    assert c.get(2) == -1
    c.put(4, 4)
    assert c.get(1) == -1
    assert c.get(3) == 3
    assert c.get(4) == 4


def test_zero_value():
    c = LRUCache(2)
    c.put(1, 0)
    assert c.get(1) == 0


def test_large_sequence():
    c = LRUCache(100)
    for i in range(100):
        c.put(i, i * 2)
    for i in range(100):
        assert c.get(i) == i * 2
    c.put(100, 200)
    assert c.get(0) == -1
    assert c.get(100) == 200


def test_put_same_key_no_evict():
    c = LRUCache(2)
    c.put(1, 1)
    c.put(2, 2)
    c.put(1, 10)
    c.put(1, 100)
    assert c.get(1) == 100
    assert c.get(2) == 2
