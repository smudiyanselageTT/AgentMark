#!/usr/bin/env python3
"""Generate deterministic Markdown corpus simulating OpenClaw SOUL.md + MEMORY.md + daily logs.

--size test  → single 271KB file  (CI, seconds)
--size ref   → 185 varied documents totalling ~50MB  (production, minutes)
"""
import argparse
import sys
from pathlib import Path

SEED = 42

VOCAB = "implementation configuration deployment optimization monitoring debugging profiling scaling caching indexing authentication authorization validation serialization deserialization compression encryption orchestration replication sharding".split()
LANGS = ["python", "javascript", "rust", "bash", "yaml", "json", "go", "typescript", "sql", "toml"]
TOPICS = ["Python", "JavaScript", "Rust", "Docker", "Kubernetes", "PostgreSQL",
          "Redis", "GraphQL", "REST APIs", "WebSockets", "CI/CD", "Testing",
          "Security", "Performance", "Architecture", "Design Patterns",
          "Machine Learning", "Data Engineering", "Cloud Infrastructure", "DevOps"]


def _sentence(rng, min_w=8, max_w=30):
    return " ".join(rng.choice(VOCAB) for _ in range(rng.randint(min_w, max_w)))


def _code_block(rng, lines=None):
    lang = rng.choice(LANGS)
    n = lines or rng.randint(5, 40)
    out = [f"```{lang}"]
    for _ in range(n):
        indent = "  " * rng.randint(0, 4)
        code = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz_0123456789 =().,:{};[]\"'#") for _ in range(rng.randint(20, 80)))
        out.append(f"{indent}{code}")
    out.append("```")
    return "\n".join(out)


def gen_soul_md(rng):
    """Short identity file (2-5KB), like a real SOUL.md."""
    parts = ["# Agent Identity\n"]
    parts.append("## Core Personality\n")
    for _ in range(rng.randint(3, 8)):
        parts.append(f"- {_sentence(rng, 6, 20)}\n")
    parts.append("\n## Communication Style\n")
    for _ in range(rng.randint(5, 15)):
        parts.append(f"- {_sentence(rng, 8, 25)}\n")
    parts.append("\n## Boundaries\n")
    for _ in range(rng.randint(3, 6)):
        parts.append(f"- {_sentence(rng, 10, 30)}\n")
    return "".join(parts)


def gen_memory_md(rng, size_kb=None):
    """Growing knowledge base (50-500KB), like a real MEMORY.md."""
    target = (size_kb or rng.randint(50, 500)) * 1024
    parts = ["# Agent Memory\n\n"]
    topic_idx = 0
    while sum(len(p) for p in parts) < target:
        topic = TOPICS[topic_idx % len(TOPICS)]
        topic_idx += 1
        parts.append(f"# {topic} Knowledge\n\n")
        for _ in range(rng.randint(3, 10)):
            sub = _sentence(rng, 2, 5).title()
            parts.append(f"## {sub}\n\n")
            for _ in range(rng.randint(2, 6)):
                parts.append(f"{_sentence(rng, 20, 80)}\n\n")
            if rng.random() < 0.5:
                parts.append(_code_block(rng) + "\n\n")
            if rng.random() < 0.3:
                for _ in range(rng.randint(1, 5)):
                    parts.append(f"- [{_sentence(rng, 2, 5)}](https://docs.example.com/{rng.randint(1000,9999)})\n")
                parts.append("\n")
            if rng.random() < 0.4:
                for _ in range(rng.randint(3, 12)):
                    parts.append(f"- {_sentence(rng, 5, 20)}\n")
                parts.append("\n")
    return "".join(parts)


def gen_daily_log(rng, day):
    """Daily session log (5-30KB)."""
    parts = [f"# Session Notes 2026-03-{day:02d}\n\n"]
    entries = rng.randint(10, 60)
    for _ in range(entries):
        parts.append(f"- {_sentence(rng, 8, 30)}\n")
        if rng.random() < 0.2:
            parts.append(f"\n{_code_block(rng, lines=rng.randint(3, 15))}\n\n")
    return "".join(parts)


def generate_test(out_dir, rng):
    """Single concatenated file ~271KB (backwards-compatible)."""
    parts = [gen_soul_md(rng)]
    parts.append(gen_memory_md(rng, size_kb=200))
    for day in range(1, 11):
        parts.append(gen_daily_log(rng, day))
    content = "\n".join(parts)
    out_path = out_dir / "agent_memory.md"
    out_path.write_text(content, encoding="utf-8")
    return out_path


def generate_ref(out_dir, rng):
    """185 varied documents totalling ~50MB."""
    total = 0
    idx = 0

    for i in range(15):
        doc = gen_soul_md(rng)
        p = out_dir / f"soul_{i:03d}.md"
        p.write_text(doc, encoding="utf-8")
        total += len(doc); idx += 1

    for i in range(20):
        size_kb = rng.randint(100, 500)
        doc = gen_memory_md(rng, size_kb=size_kb)
        p = out_dir / f"memory_{i:03d}.md"
        p.write_text(doc, encoding="utf-8")
        total += len(doc); idx += 1

    for day in range(1, 151):
        doc = gen_daily_log(rng, (day % 28) + 1)
        p = out_dir / f"log_{day:03d}.md"
        p.write_text(doc, encoding="utf-8")
        total += len(doc); idx += 1

    return idx, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "markdown"
    out_dir = base / args.size
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.size == "test":
        p = generate_test(out_dir, rng)
        print(f"Wrote {p} ({p.stat().st_size} bytes)", file=sys.stderr)
    else:
        count, total = generate_ref(out_dir, rng)
        print(f"Wrote {count} files to {out_dir} ({total / (1024*1024):.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
