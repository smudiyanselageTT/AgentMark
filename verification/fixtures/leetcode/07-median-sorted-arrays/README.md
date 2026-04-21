# Median of Two Sorted Arrays (hard)

Given two sorted arrays `nums1` and `nums2` of lengths `m` and `n` respectively, return the median of the combined sorted array.

## Function signature

```python
def find_median(nums1: list[int], nums2: list[int]) -> float:
    ...
```

## Semantics

- If `m + n` is odd, the median is the single middle element.
- If `m + n` is even, the median is the average of the two middle elements.

## Examples

- `find_median([1, 3], [2])` → `2.0`.
- `find_median([1, 2], [3, 4])` → `2.5`.
- `find_median([], [1])` → `1.0`.
- `find_median([0, 0], [0, 0])` → `0.0`.
- `find_median([1, 3, 5, 7], [2, 4, 6, 8])` → `4.5`.

## Constraints

- `0 <= m, n <= 1_000`, `m + n >= 1`.
- `-10**6 <= nums[i] <= 10**6`.
- Both inputs are sorted in non-decreasing order.

Target: **O(log(min(m, n)))** time via binary search on the partition. Naive O((m+n) log(m+n)) via merge-sort is rejected by the largest test cases.
