#!/usr/bin/env python3
"""Generate deterministic 100K vectors for RAG vector search benchmark."""
import sys
from pathlib import Path

SEED = 42
NUM_VECTORS = 100_000
DIM = 768

def main():
    import numpy as np
    np.random.seed(SEED)
    out_dir = Path(__file__).resolve().parent.parent / "vectors"
    out_dir.mkdir(parents=True, exist_ok=True)
    vectors = np.random.randn(NUM_VECTORS, DIM).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    out_path = out_dir / "vectors_100k_768d.npy"
    np.save(out_path, vectors)
    print(f"Wrote {out_path} ({NUM_VECTORS} x {DIM})", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
