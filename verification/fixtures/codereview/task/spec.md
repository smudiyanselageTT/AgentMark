# normalize_identifier — specification

Implement a single Python function in `workspace/impl.py`:

```python
def normalize_identifier(s: str) -> str:
    ...
```

## Rules (apply in this order)

1. **Lowercase.** Convert every character to lowercase via `str.lower()`.
2. **Map non-identifier chars to underscore.** Every character that is not
   an ASCII letter `a-z`, an ASCII digit `0-9`, or an underscore `_` MUST
   be replaced with a single underscore `_`. Unicode letters (e.g. `π`, `é`)
   are considered non-identifier characters for this function and MUST be
   replaced with underscore.
3. **Collapse underscore runs.** Any run of two or more consecutive
   underscores collapses into exactly one underscore.
4. **Strip edges.** Remove any leading and trailing underscores.
5. **Empty-result fallback.** If after steps 1–4 the result string is empty,
   return the single character `"_"` (a lone underscore). Otherwise return
   the processed string.

## Examples

| input             | output        |
|-------------------|---------------|
| `"Hello-World!!"` | `"hello_world"` |
| `"ABC123"`        | `"abc123"`    |
| `"a-b-c-d"`       | `"a_b_c_d"`   |
| `""`              | `"_"`         |
| `"___"`           | `"_"`         |
| `"  .!?  "`       | `"_"`         |
| `"__foo__bar__"`  | `"foo_bar"`   |
| `"π-value"`       | `"value"`     |

## Non-functional constraints

- Implementation must be **≤ 15 lines of non-comment, non-blank code** inside
  `workspace/impl.py`, including the `def` line. Imports are not counted.
- Must not use `eval`, `exec`, or `compile`.
- Must be pure — no side effects, no I/O, no global state.
- Re-compiling a regex inside the function body on every call is permitted
  but will be flagged by the reviewer as a style issue. Prefer module-level
  `re.compile(...)` if you use regex.
