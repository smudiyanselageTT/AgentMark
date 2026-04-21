# Longest Palindromic Substring (medium)

Given a string `s`, return the longest contiguous substring of `s` that is a palindrome. If multiple substrings of the maximum length exist, return any one of them.

## Function signature

```python
def longest_palindrome(s: str) -> str:
    ...
```

## Examples

- `longest_palindrome("babad")` → `"bab"` (or `"aba"`).
- `longest_palindrome("cbbd")` → `"bb"`.
- `longest_palindrome("a")` → `"a"`.
- `longest_palindrome("")` → `""`.
- `longest_palindrome("ac")` → `"a"` (or `"c"`).
- `longest_palindrome("forgeeksskeegfor")` → `"geeksskeeg"`.

## Constraints

- `0 <= len(s) <= 1_000`.
- `s` consists of printable ASCII.

Target: O(n²) time acceptable (expand-around-center or DP). O(n) Manacher is over-engineering.
