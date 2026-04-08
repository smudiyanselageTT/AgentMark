#!/usr/bin/env python3
"""Generate deterministic text for tokenizer benchmark."""
import argparse
import sys
from pathlib import Path

SEED = 42
SIZES = {
    "test": 1 * 1024 * 1024,    # 1 MB
    "ref":  10 * 1024 * 1024,   # 10 MB
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    TARGET_BYTES = SIZES[args.size]
    out_dir = Path(__file__).resolve().parent.parent / "vocab" / args.size
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "tokenizer_input.txt"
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
