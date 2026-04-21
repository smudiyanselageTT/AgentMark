#!/usr/bin/env python3
"""cpuprofile_to_folded.py — convert a V8 `.cpuprofile` to Brendan Gregg's
folded-stacks format so it can feed directly into `flamegraph.pl`.

Folded format (one line per unique stack):

    root;main;foo;bar 42

where the trailing integer is the number of samples that hit that stack.
`flamegraph.pl` consumes this exactly; so does speedscope's "folded" mode.

Usage:
    tools/cpuprofile_to_folded.py run/profile.cpuprofile > out.folded
    tools/cpuprofile_to_folded.py run/profile.cpuprofile -o out.folded
    tools/cpuprofile_to_folded.py profiles/*.cpuprofile --merge > out.folded

Normalization:
    - The synthetic `(root)` V8 node is dropped so stacks start at user code.
    - Anonymous frames are labeled `<anon>` (not `(anonymous function)`) to
      match flamegraph.pl conventions.
    - Semicolons in function names are replaced with U+FF1B (fullwidth
      semicolon) so the folded format stays unambiguous.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def _frame_label(call_frame: dict) -> str:
    name = call_frame.get("functionName") or ""
    if not name:
        name = "<anon>"
    # Folded format uses ';' as separator, so escape any in-name semicolons.
    return name.replace(";", "\uff1b")


def fold(paths: list[Path], merge: bool) -> list[tuple[str, Counter]]:
    """Return [(label, Counter{stack_string: sample_count}), ...].

    One entry per input profile unless --merge, in which case all profiles
    collapse into a single Counter. `label` is the filename (for --merge it's
    "merged")."""
    per_file: list[tuple[str, Counter]] = []
    merged: Counter = Counter()

    for p in paths:
        doc = json.loads(p.read_text())
        nodes_by_id = {n["id"]: n for n in doc["nodes"]}
        parent_of: dict[int, int | None] = {n["id"]: None for n in doc["nodes"]}
        for n in doc["nodes"]:
            for child_id in n.get("children", []):
                parent_of[child_id] = n["id"]

        counter: Counter = Counter()
        for sid in doc["samples"]:
            chain: list[str] = []
            cur: int | None = sid
            while cur is not None:
                cf = nodes_by_id[cur]["callFrame"]
                label = _frame_label(cf)
                if label != "(root)":
                    chain.append(label)
                cur = parent_of[cur]
            chain.reverse()
            if chain:
                counter[";".join(chain)] += 1

        if merge:
            merged.update(counter)
        else:
            per_file.append((p.name, counter))

    if merge:
        return [("merged", merged)]
    return per_file


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Convert V8 .cpuprofile → Brendan Gregg folded stacks."
    )
    ap.add_argument("inputs", nargs="+", type=Path, help=".cpuprofile file(s)")
    ap.add_argument(
        "-o",
        "--out",
        type=Path,
        default=None,
        help="Output file (default: stdout).",
    )
    ap.add_argument(
        "--merge",
        action="store_true",
        help="Sum all inputs into a single folded stream.",
    )
    args = ap.parse_args(argv)

    bundles = fold(args.inputs, args.merge)

    lines: list[str] = []
    for _, counter in bundles:
        for stack, count in counter.items():
            lines.append(f"{stack} {count}")

    payload = "\n".join(lines) + "\n"
    if args.out:
        args.out.write_text(payload)
        print(f"[fold] {args.out}  ({len(lines)} unique stacks)", file=sys.stderr)
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
