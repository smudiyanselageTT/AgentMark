# Valid Parentheses (easy)

Given a string `s` containing only the characters `(`, `)`, `{`, `}`, `[`, `]`, return `True` if the string is valid and `False` otherwise.

A string is valid if:

1. Every opening bracket is closed by the same type of bracket.
2. Brackets are closed in the correct (LIFO) order.
3. Every close has a matching open.

## Function signature

```python
def is_valid(s: str) -> bool:
    ...
```

## Examples

- `is_valid("()")` → `True`
- `is_valid("()[]{}")` → `True`
- `is_valid("(]")` → `False`
- `is_valid("([)]")` → `False`
- `is_valid("{[]}")` → `True`
- `is_valid("")` → `True`

## Constraints

- `0 <= len(s) <= 10_000`
- `s` consists only of the six bracket characters listed above.

Target complexity: O(n) time, O(n) space.
