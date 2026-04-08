#!/usr/bin/env python3
"""Generate deterministic vectors for RAG vector search benchmark."""
import argparse
import sys
from pathlib import Path

SEED = 42
SIZES = {
    "test": (100_000, 768),
    "ref":  (500_000, 768),
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    NUM_VECTORS, DIM = SIZES[args.size]
    import numpy as np
    np.random.seed(SEED)
    out_dir = Path(__file__).resolve().parent.parent / "vectors" / args.size
    out_dir.mkdir(parents=True, exist_ok=True)
    vectors = np.random.randn(NUM_VECTORS, DIM).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    out_path = out_dir / f"vectors_{NUM_VECTORS // 1000}k_{DIM}d.npy"
    np.save(out_path, vectors)
    print(f"Wrote {out_path} ({NUM_VECTORS} x {DIM})", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
