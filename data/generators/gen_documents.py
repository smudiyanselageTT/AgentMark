#!/usr/bin/env python3
"""Generate document chunks for RAG embedding benchmark."""
import argparse
import sys
from pathlib import Path

SEED = 42
SIZES = {
    "test": (50, 10),    # 50 docs x 10 chunks = 500 chunks
    "ref":  (500, 20),   # 500 docs x 20 chunks = 10K chunks
}
CHARS_PER_CHUNK = 256


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    NUM_DOCS, CHUNKS_PER_DOC = SIZES[args.size]
    out_dir = Path(__file__).resolve().parent.parent / "documents" / args.size
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = out_dir / "chunks.txt"
    rng = __import__("random").Random(SEED)
    words = [f"word_{i}" for i in range(1000)]
    chunks = []
    for d in range(NUM_DOCS):
        for c in range(CHUNKS_PER_DOC):
            part = " ".join(rng.choices(words, k=CHARS_PER_CHUNK // 6))
            chunks.append(part[:CHARS_PER_CHUNK])
    chunks_path.write_text("\n".join(chunks), encoding="utf-8")
    print(f"Wrote {chunks_path} ({len(chunks)} chunks)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
