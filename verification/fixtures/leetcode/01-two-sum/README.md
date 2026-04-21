# Two Sum (easy)

Given an array of integers `nums` and an integer `target`, return the indices of the two numbers such that they add up to `target`.

You may assume that each input has **exactly one solution**, and you may not use the same element twice. Return the answer in any order.

## Function signature

```python
def two_sum(nums: list[int], target: int) -> list[int]:
    ...
```

## Examples

- `two_sum([2, 7, 11, 15], 9)` → `[0, 1]`
- `two_sum([3, 2, 4], 6)` → `[1, 2]`
- `two_sum([3, 3], 6)` → `[0, 1]`

## Constraints

- `2 <= len(nums) <= 10_000`
- `-10**9 <= nums[i] <= 10**9`
- `-10**9 <= target <= 10**9`
- Exactly one valid answer exists.

Target complexity: O(n) time, O(n) space.
