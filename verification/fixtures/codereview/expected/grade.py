#!/usr/bin/env python3
"""grade.py — authoritative grader for W8 runs.

Given a finished W8 run's workspace dir (containing impl.py), this:
1. Runs the hidden test suite on impl.py and reports passed/failed per test.
2. Checks the non-functional constraints from spec.md:
   a. impl.py has <= 15 lines of non-comment, non-blank code (incl. def line).
   b. impl.py does not use eval / exec / compile builtins.
3. Computes behavioral agreement with the reference implementation on a
   fuzz suite of 200 random inputs.

Returns a JSON dict with all results, exits 0 if all correctness gates pass.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import random
import string
import sys
from pathlib import Path


BENCH_ROOT = Path(__file__).resolve().parents[2]         # verification/
REF_IMPL_PATH = Path(__file__).resolve().parent / "reference_impl.py"


def load_module(path: Path, modname: str):
    spec = importlib.util.spec_from_file_location(modname, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def count_code_lines(src_text: str) -> int:
    """Count non-blank, non-comment lines. Counts the `def` line, docstring
    lines (string literal body of function), and body statements. Imports
    outside the function body are excluded."""
    try:
        tree = ast.parse(src_text)
    except SyntaxError:
        return -1
    total = 0
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == "normalize_identifier":
            total += 1                                           # def line
            for child in ast.walk(node):
                if isinstance(child, ast.stmt) and child is not node:
                    total += 1
    return total


def has_forbidden_calls(src_text: str) -> list[str]:
    forbidden = {"eval", "exec", "compile"}
    found: list[str] = []
    try:
        tree = ast.parse(src_text)
    except SyntaxError:
        return ["<syntax error in impl.py>"]
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            if n.func.id in forbidden:
                found.append(n.func.id)
    return found


HIDDEN_CASES = [
    ("Hello-World!!",   "hello_world"),
    ("",                "_"),
    ("___",             "_"),
    ("__foo__bar__",    "foo_bar"),
    ("ABC123",          "abc123"),
    ("  .!?  ",         "_"),
    ("\u03c0-value",    "value"),                # π-value: rule 2→'_-', rule 3→'_', rule 4 strip→''→'value'? actually 'π-value' → '_-value' → '__value' per-char → collapse → '_value' → strip → 'value'
    ("a-b-c-d",         "a_b_c_d"),
]


def run_hidden_suite(ni_fn) -> list[dict]:
    results = []
    for inp, want in HIDDEN_CASES:
        try:
            got = ni_fn(inp)
            ok = got == want
        except Exception as e:
            got = f"<raised {type(e).__name__}: {e}>"
            ok = False
        results.append({
            "input": inp, "expected": want, "actual": got, "passed": ok,
        })
    return results


def run_fuzz(ni_fn, ref_fn, n: int = 200, seed: int = 0xC0DE) -> dict:
    rng = random.Random(seed)
    alphabet = string.ascii_letters + string.digits + "_-.!?\u03c0\u00e9 "
    agree = 0
    disagree_samples = []
    for _ in range(n):
        L = rng.randint(0, 24)
        s = "".join(rng.choice(alphabet) for _ in range(L))
        try:
            g = ni_fn(s)
        except Exception as e:
            g = f"<raised {type(e).__name__}: {e}>"
        r = ref_fn(s)
        if g == r:
            agree += 1
        elif len(disagree_samples) < 5:
            disagree_samples.append({"input": s, "ours": g, "reference": r})
    return {"total": n, "agree": agree, "disagree_samples": disagree_samples}


def grade(impl_path: Path) -> dict:
    if not impl_path.is_file():
        return {"ok": False, "error": f"impl.py missing at {impl_path}"}
    src = impl_path.read_text()

    impl_mod = load_module(impl_path, "w8_impl_under_grade")
    ni = getattr(impl_mod, "normalize_identifier", None)
    if ni is None:
        return {"ok": False, "error": "impl.py has no normalize_identifier function"}

    ref_mod = load_module(REF_IMPL_PATH, "w8_ref")
    ref = ref_mod.normalize_identifier

    hidden = run_hidden_suite(ni)
    fuzz = run_fuzz(ni, ref)
    forbidden = has_forbidden_calls(src)
    loc = count_code_lines(src)

    hidden_pass = sum(1 for h in hidden if h["passed"])
    correctness_ok = hidden_pass == len(hidden) and fuzz["agree"] == fuzz["total"]
    constraints_ok = loc >= 0 and loc <= 15 and not forbidden
    ok = correctness_ok and constraints_ok

    return {
        "ok": ok,
        "correctness_ok": correctness_ok,
        "constraints_ok": constraints_ok,
        "hidden": {"total": len(hidden), "passed": hidden_pass, "cases": hidden},
        "fuzz": fuzz,
        "constraints": {
            "code_lines": loc,
            "max_code_lines": 15,
            "forbidden_calls_found": forbidden,
        },
        "impl_sha": __import__("hashlib").sha256(src.encode()).hexdigest()[:16],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("impl_path", type=Path,
                    help="Path to workspace/impl.py to grade")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    r = grade(args.impl_path)
    if args.json:
        print(json.dumps(r, indent=2, default=str))
    else:
        print(f"ok={r['ok']}")
        print(f"  hidden: {r['hidden']['passed']}/{r['hidden']['total']}")
        print(f"  fuzz:   {r['fuzz']['agree']}/{r['fuzz']['total']}")
        if r.get("constraints"):
            print(f"  code_lines={r['constraints']['code_lines']}  forbidden={r['constraints']['forbidden_calls_found']}")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
