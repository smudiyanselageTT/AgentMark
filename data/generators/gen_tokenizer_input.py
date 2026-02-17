#!/usr/bin/env python3
"""Generate deterministic 1MB text for tokenizer benchmark."""
import sys
from pathlib import Path

SEED = 42
TARGET_BYTES = 1024 * 1024  # 1 MB

def main():
    out_dir = Path(__file__).resolve().parent.parent / "vocab"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "tokenizer_input_1mb.txt"
    rng = __import__("random").Random(SEED)
    words = [f"word_{i}" for i in range(5000)]
    chunk = " ".join(rng.choices(words, k=10000))
    n = (TARGET_BYTES // len(chunk)) + 1
    text = (chunk + " ") * n
    text = text[:TARGET_BYTES]
    out_path.write_text(text, encoding="utf-8")
    print(f"Wrote {out_path} ({len(text)} bytes)", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
