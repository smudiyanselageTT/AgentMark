#!/usr/bin/env python3
"""Generate deterministic BPE merge table + text corpus for bpe_tokenize benchmark.

--size test  → 10K merges + 1MB text corpus
--size ref   → 10K merges + 100MB text corpus
"""
import argparse
import sys
from pathlib import Path

SEED = 42

PROSE_WORDS = "the be to of and a in that have I it for not on with he as you do at this but his by from they we say her she or an will my one all would there their what so up out if about who get which go me when make can like time no just him know take people into year your good some could them see other than then now look only come its over think also back after use two how our work first well way even new want because any these give day most us".split()
CODE_TOKENS = ["def ", "class ", "import ", "return ", "if ", "for ", "while ", "async ", "await ", "self.", "print(", "len(", "range(", "True", "False", "None", "  ", "    ", "\n", "(", ")", "[", "]", "{", "}", ":", ",", "=", "==", "!=", "+=", " = ", "->"]
MD_TOKENS = ["# ", "## ", "### ", "- ", "* ", "```", "`", "**", "[", "](", ")", "\n\n", "\n"]
JSON_TOKENS = ["{", "}", "[", "]", '"', ":", ",", "true", "false", "null", "\\n", "\\\""]


def _gen_merges(rng, num_merges):
    """Generate a deterministic BPE merge table.

    Each merge is a pair of byte-strings that get combined. We simulate
    cl100k_base's structure: start with single bytes, then progressively
    merge common pairs.
    """
    # Start with all single bytes as base vocab
    vocab = [bytes([b]) for b in range(256)]
    merges = []
    for _ in range(num_merges):
        if len(vocab) < 2:
            break
        # Pick two random vocab entries to merge (simulating frequency-based merging)
        i = rng.randint(0, min(len(vocab) - 1, 500))
        j = rng.randint(0, min(len(vocab) - 1, 500))
        if i == j:
            j = (j + 1) % len(vocab)
        left = vocab[i]
        right = vocab[j]
        merged = left + right
        vocab.append(merged)
        # Store as hex-encoded pair for the C++ loader
        merges.append(f"{left.hex()} {right.hex()}")
    return merges


def _gen_corpus(rng, target_bytes):
    """Generate a varied text corpus: mix of prose, code, markdown, and JSON."""
    parts = []
    total = 0
    doc_id = 0
    while total < target_bytes:
        doc_type = rng.choice(["prose", "code", "markdown", "json"])
        if doc_type == "prose":
            n = rng.randint(50, 500)
            doc = " ".join(rng.choice(PROSE_WORDS) for _ in range(n))
        elif doc_type == "code":
            lines = rng.randint(10, 100)
            doc = "\n".join(
                "  " * rng.randint(0, 4) + rng.choice(CODE_TOKENS) + "".join(rng.choice("abcdefghijklmnop_0123456789") for _ in range(rng.randint(5, 40)))
                for _ in range(lines)
            )
        elif doc_type == "markdown":
            sections = rng.randint(3, 15)
            md_parts = []
            for s in range(sections):
                md_parts.append(rng.choice(MD_TOKENS[:3]) + " ".join(rng.choice(PROSE_WORDS) for _ in range(rng.randint(3, 8))))
                for _ in range(rng.randint(2, 6)):
                    md_parts.append(" ".join(rng.choice(PROSE_WORDS) for _ in range(rng.randint(20, 80))))
                if rng.random() < 0.3:
                    md_parts.append("```python\n" + "\n".join(rng.choice(CODE_TOKENS) + "x" * rng.randint(3, 20) for _ in range(rng.randint(3, 15))) + "\n```")
            doc = "\n\n".join(md_parts)
        else:
            entries = rng.randint(5, 50)
            obj = {f"key_{i}": " ".join(rng.choice(PROSE_WORDS) for _ in range(rng.randint(1, 10))) for i in range(entries)}
            doc = __import__("json").dumps(obj, indent=2)

        parts.append(f"<<<DOC_{doc_id}>>>\n{doc}\n")
        total += len(parts[-1])
        doc_id += 1
    return "".join(parts), doc_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "bpe" / args.size
    base.mkdir(parents=True, exist_ok=True)

    # Generate merge table (same for both sizes)
    merges = _gen_merges(rng, 10000)
    merge_path = base / "merges.txt"
    merge_path.write_text("\n".join(merges) + "\n", encoding="utf-8")
    print(f"Wrote {merge_path} ({len(merges)} merges)", file=sys.stderr)

    # Generate text corpus
    target = 1 * 1024 * 1024 if args.size == "test" else 100 * 1024 * 1024
    corpus, num_docs = _gen_corpus(rng, target)
    corpus_path = base / "corpus.txt"
    corpus_path.write_text(corpus, encoding="utf-8")
    print(f"Wrote {corpus_path} ({len(corpus) / (1024*1024):.1f} MB, {num_docs} documents)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
