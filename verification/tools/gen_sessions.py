#!/usr/bin/env python3
"""gen_sessions.py — deterministic synthetic OpenClaw session + transcript
generator for P3a / P3b fixtures.

Outputs JSON that loosely mirrors an OpenClaw session-store record (the
on-disk shape observed at ~/.openclaw/sessions/*.json):

    {"id": "...", "title": "...", "createdAt": ..., "updatedAt": ...,
     "turns": [...], "metadata": {...}}

A separate transcript-long.jsonl emits one event per line, which is what
OpenClaw's transcript loader streams.

Usage:
    tools/gen_sessions.py --size 10MB --seed 42 --out fixtures/sessions/p50.json
    tools/gen_sessions.py --size 100MB --seed 42 --out fixtures/sessions/p99.json
    tools/gen_sessions.py --size 30MB --seed 42 --format jsonl \\
         --out fixtures/sessions/transcript-long.jsonl
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path


WORD_POOL = (
    "apple banana carrot delta elephant fountain galaxy horizon island "
    "jewel kangaroo lemon meadow nebula onion paradox quilt ribbon "
    "sapphire thunder unicorn vortex whisper xylophone yellow zephyr "
    "anchor bridge cloud desert echo forest grove hill indigo juniper "
    "kindle lantern mirror notebook orchard plateau quartz riddle "
    "stormy tundra universe violet wagon xenon yacht zodiac"
).split()


def _paragraph(rng: random.Random, words: int) -> str:
    out = []
    for _ in range(words):
        out.append(rng.choice(WORD_POOL))
    return " ".join(out)


def gen_turn(rng: random.Random, idx: int, parent_id: int | None) -> dict:
    role = "user" if idx % 2 == 0 else "assistant"
    words = rng.randint(30, 400)
    return {
        "id": f"t_{idx:06d}",
        "parentId": f"t_{parent_id:06d}" if parent_id is not None else None,
        "role": role,
        "createdAt": int(time.time() * 1000) - (1000 * idx),
        "model": "ollama/gemma4:latest" if role == "assistant" else None,
        "content": [
            {"type": "text", "text": _paragraph(rng, words)},
        ],
        "metadata": {
            "tokens_in": None if role == "user" else rng.randint(100, 2000),
            "tokens_out": None if role == "user" else rng.randint(50, 1500),
            "ms": None if role == "user" else rng.randint(200, 8000),
        },
    }


def parse_size(s: str) -> int:
    s = s.strip().upper()
    if s.endswith("MB"):
        return int(float(s[:-2]) * 1_048_576)
    if s.endswith("KB"):
        return int(float(s[:-2]) * 1024)
    if s.endswith("B"):
        return int(s[:-1])
    return int(s)


def gen_session(seed: int, target_bytes: int) -> dict:
    rng = random.Random(seed)
    created = int(time.time() * 1000)
    session = {
        "id": f"sess_p{seed}_{created}",
        "title": f"Synthetic session seed={seed}",
        "createdAt": created - 86_400_000,
        "updatedAt": created,
        "workspace": "/tmp/agentmark-p3/workspace",
        "turns": [],
        "metadata": {
            "model_default": "ollama/gemma4:latest",
            "platform": "H-NAT",
            "tool_calls": 0,
        },
    }
    est = 0
    idx = 0
    while est < target_bytes:
        parent = idx - 1 if idx > 0 else None
        turn = gen_turn(rng, idx, parent)
        session["turns"].append(turn)
        # incremental size estimate: cost of one turn serialized, no full
        # session re-dump. Drifts <1% from the real file size.
        est += len(json.dumps(turn)) + 2  # comma + newline overhead
        idx += 1
        if idx > 500_000:
            break
    return session


def gen_jsonl(seed: int, target_bytes: int, out: Path) -> int:
    rng = random.Random(seed)
    written = 0
    idx = 0
    with out.open("w") as f:
        while written < target_bytes:
            evt = {
                "ts": int(time.time() * 1000) - (1000 * idx),
                "event": "turn",
                "turn": gen_turn(rng, idx, idx - 1 if idx > 0 else None),
            }
            line = json.dumps(evt) + "\n"
            f.write(line)
            written += len(line)
            idx += 1
            if idx > 500_000:
                break
    return idx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", required=True, help="target size, e.g. 10MB / 100MB / 30MB")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--format", choices=["json", "jsonl"], default="json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    target = parse_size(args.size)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.format == "jsonl":
        n = gen_jsonl(args.seed, target, out)
        sz = out.stat().st_size
        print(f"[gen_sessions] wrote {out}  {sz/1048576:.1f} MiB  {n} events  seed={args.seed}")
    else:
        session = gen_session(args.seed, target)
        with out.open("w") as f:
            json.dump(session, f)
        sz = out.stat().st_size
        print(f"[gen_sessions] wrote {out}  {sz/1048576:.1f} MiB  {len(session['turns'])} turns  seed={args.seed}")


if __name__ == "__main__":
    main()
