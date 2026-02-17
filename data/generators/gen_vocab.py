#!/usr/bin/env python3
"""Generate a deterministic BPE-style vocab file for tokenizer benchmark."""
import sys
from pathlib import Path

SEED = 42
VOCAB_SIZE = 8192

def main():
    out_dir = Path(__file__).resolve().parent.parent / "vocab"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "bpe_vocab.txt"
    rng = __import__("random").Random(SEED)
    tokens = ["<pad>", "<unk>", "<s>", "</s>"]
    for i in range(4, 5004):
        tokens.append(f"word_{i - 4}")
    for i in range(len(tokens), VOCAB_SIZE):
        if i % 3 == 0:
            tokens.append(f"word_{rng.randint(5000, 100000)}")
        elif i % 3 == 1:
            tokens.append(chr(ord("a") + (i % 26)) * (1 + (i % 4)))
        else:
            tokens.append(f"##{rng.randint(100, 999)}")
    with open(out_path, "w", encoding="utf-8") as f:
        for idx, t in enumerate(tokens):
            f.write(f"{t}\t{idx}\n")
    print(f"Wrote {out_path} ({len(tokens)} tokens)", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
