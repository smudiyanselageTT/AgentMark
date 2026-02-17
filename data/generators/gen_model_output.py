#!/usr/bin/env python3
"""Generate deterministic 2MB synthetic model output for regex benchmark."""
import re
import sys
from pathlib import Path

SEED = 42
TARGET_BYTES = 2 * 1024 * 1024  # 2 MB

def main():
    out_dir = Path(__file__).resolve().parent.parent / "vocab"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "model_output_2mb.txt"
    rng = __import__("random").Random(SEED)
    templates = [
        "Thought: I need to {{action}}.\nAction: {{tool}}\nAction Input: {{json}}\n",
        "```python\nprint({{val}}\n)\n```\n",
        "See https://example.com/page/{{id}} for more.\n",
        '"key": "{{value}}",\n',
        "Observation: {{text}}\n",
    ]
    one = "Thought: I need to step_0.\nAction: search\nAction Input: {\"q\": \"42\"}\n```python\nprint(1)\n```\nhttps://example.com/page/1\n"
    n = (TARGET_BYTES // len(one)) + 1
    text = (one * n)[:TARGET_BYTES]
    out_path.write_text(text, encoding="utf-8")
    print(f"Wrote {out_path} ({len(text)} bytes)", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
