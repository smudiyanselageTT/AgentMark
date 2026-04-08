#!/usr/bin/env python3
"""Generate deterministic JSONL session transcripts matching OpenClaw's format.

--size test  → 5,000 lines (~2MB)   — moderate session
--size ref   → 500,000 lines (~200MB) — 13-hour degradation scenario
"""
import argparse
import json
import sys
from pathlib import Path

SEED = 42

WORDS = "the be to of and a in that have I it for not on with he as you do at this but his by from they we say her she or an will my one all would there their what so up out if about who get which go me when make can like time no just him know take".split()
TOOL_NAMES = ["read_file", "write_file", "edit_file", "execute", "search",
              "browser_open", "memory_store", "cron_set", "sessions_list", "canvas_push"]
CODE_FRAGS = ["def ", "class ", "import ", "return ", "if __name__", "async def ", "await ", "for i in range(", "print(", "self."]


def _text_content(rng, min_words=5, max_words=200):
    n = rng.randint(min_words, max_words)
    return " ".join(rng.choice(WORDS) for _ in range(n))


def _code_content(rng, lines=None):
    n = lines or rng.randint(3, 40)
    return "\n".join(
        "  " * rng.randint(0, 3) + rng.choice(CODE_FRAGS) + "".join(rng.choice("abcdefghijklmnop_0123456789") for _ in range(rng.randint(5, 30)))
        for _ in range(n)
    )


def _make_line(rng, line_id, parent_id, ts_base):
    role_r = rng.random()
    if role_r < 0.35:
        role = "user"
        content = [{"type": "text", "text": _text_content(rng, 10, 150)}]
    elif role_r < 0.75:
        role = "assistant"
        parts = [{"type": "text", "text": _text_content(rng, 30, 300)}]
        if rng.random() < 0.3:
            parts.insert(0, {"type": "thinking", "text": _text_content(rng, 20, 100)})
        if rng.random() < 0.25:
            tool = rng.choice(TOOL_NAMES)
            parts.append({"type": "tool_use", "name": tool, "input": {"path": f"/workspace/src/f{rng.randint(0,9999)}.py"}})
        if rng.random() < 0.15:
            parts.append({"type": "text", "text": "```python\n" + _code_content(rng) + "\n```"})
        content = parts
    else:
        role = "toolResult"
        content = [{"type": "text", "text": _text_content(rng, 5, 100)}]
        if rng.random() < 0.2:
            content = [{"type": "text", "text": _code_content(rng, rng.randint(5, 60))}]

    ts = ts_base + line_id * rng.randint(500, 5000)
    usage_in = rng.randint(100, 5000)
    usage_out = rng.randint(50, 2000)

    return json.dumps({
        "id": f"msg_{line_id:08d}",
        "parentId": f"msg_{parent_id:08d}" if parent_id >= 0 else None,
        "timestamp": f"2026-03-{(line_id % 28) + 1:02d}T{(line_id % 24):02d}:{(line_id % 60):02d}:00.000Z",
        "message": {"role": role, "content": content},
        "usage": {"inputTokens": usage_in, "outputTokens": usage_out,
                  "cost": {"total": round((usage_in * 3 + usage_out * 15) / 1e6, 6)}}
    }, separators=(",", ":"))


def generate(out_path, rng, num_lines):
    ts_base = 1709251200000
    with open(out_path, "w", encoding="utf-8") as f:
        for i in range(num_lines):
            parent = max(0, i - 1)
            line = _make_line(rng, i, parent, ts_base)
            f.write(line + "\n")
    return out_path.stat().st_size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "jsonl" / args.size
    base.mkdir(parents=True, exist_ok=True)

    num_lines = 5000 if args.size == "test" else 500000
    out_path = base / "transcript.jsonl"
    nbytes = generate(out_path, rng, num_lines)
    print(f"Wrote {out_path} ({nbytes / (1024*1024):.1f} MB, {num_lines} lines)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
