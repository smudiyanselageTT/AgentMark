# Regular Expression Match with `.` and `*` (hard)

Given a string `s` and a pattern `p`, return `True` iff `p` matches the entire string `s` (not just a prefix).

The pattern supports the following meta-characters:

- `.` matches exactly one character of any kind.
- `*` matches zero or more of the immediately preceding element.

All other characters in `p` are literal.

## Function signature

```python
def is_match(s: str, p: str) -> bool:
    ...
```

## Examples

- `is_match("aa", "a")` → `False`.
- `is_match("aa", "a*")` → `True`.
- `is_match("ab", ".*")` → `True`.
- `is_match("aab", "c*a*b")` → `True`.
- `is_match("mississippi", "mis*is*p*.")` → `False`.
- `is_match("aaa", "a*a")` → `True`.
- `is_match("", "")` → `True`.
- `is_match("", ".*")` → `True`.
- `is_match("ab", ".*c")` → `False`.

## Constraints

- `0 <= len(s) <= 30`.
- `1 <= len(p) <= 30` (except `p == ""` which tests against `s == ""`).
- `s` consists of lowercase ASCII letters.
- `p` consists of lowercase ASCII letters plus `.` and `*`.
- `*` is never the first character of `p` and never follows another `*`.

Target: recursion with memoization or bottom-up DP. The `*` quantifier requires two branches (match zero, match one-or-more).
