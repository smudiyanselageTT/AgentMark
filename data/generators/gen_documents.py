#!/usr/bin/env python3
"""Generate 50 documents and 500 chunks for RAG embedding benchmark."""
import sys
from pathlib import Path

SEED = 42
NUM_DOCS = 50
CHUNKS_PER_DOC = 10
CHARS_PER_CHUNK = 256


def main():
    out_dir = Path(__file__).resolve().parent.parent / "documents"
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = out_dir / "chunks_500.txt"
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
