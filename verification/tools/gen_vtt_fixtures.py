#!/usr/bin/env python3
"""gen_vtt_fixtures.py — synthesize 10 WebVTT caption files for W4-captions.

Each file simulates a 5-20 minute talk transcript in WebVTT format, with
proper cue blocks (HH:MM:SS.mmm --> HH:MM:SS.mmm). Topics are seeded so
runs are reproducible.
"""
from __future__ import annotations
import argparse
import json
import random
from pathlib import Path


TOPIC_BANK = [
    "microservices tradeoffs",
    "RISC-V vector extension",
    "observability at scale",
    "privacy-preserving analytics",
    "WebAssembly future",
    "distributed consensus",
    "edge inference",
    "database internals",
    "post-quantum cryptography",
    "platform engineering",
]

SENTENCE_POOL = [
    "So the key point here is that when you scale out horizontally, your latency tail grows.",
    "We measured it across three different workloads and the pattern was consistent.",
    "The tradeoff between consistency and availability becomes more concrete when you operate.",
    "One of the surprising findings was that caching actually hurt in this particular case.",
    "If you look at the flame graph, most of the CPU is spent in serialization.",
    "The design philosophy came out of about a year of running this in production.",
    "We took feedback from twenty teams before shipping the first version.",
    "You probably want to instrument the boundaries more aggressively than you think.",
    "Async doesn't make your code faster; it makes your code latency-tolerant.",
    "In our testing we saw about a ten-x difference between these two approaches.",
    "The main takeaway is that your choice of abstraction constrains what you can change later.",
    "Remember that every line you add today is a line someone else maintains next year.",
    "This is where Go's runtime behavior diverges from most other languages.",
    "The cost of a context switch is much higher than people assume until they measure.",
    "You can see the distribution is bimodal if you look at p99 versus p99.9.",
]


def fmt_ts(secs: float) -> str:
    h = int(secs // 3600)
    m = int((secs % 3600) // 60)
    s = secs % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def gen_vtt(rng: random.Random, talk_id: int, minutes: int) -> tuple[str, int]:
    lines = ["WEBVTT", ""]
    topic = rng.choice(TOPIC_BANK)
    lines.append(f"NOTE talk_id={talk_id} topic={topic} minutes={minutes}")
    lines.append("")
    t = 0.0
    cue_id = 0
    end = minutes * 60
    while t < end:
        cue_id += 1
        dur = rng.uniform(2.0, 6.0)
        t_end = min(t + dur, end)
        lines.append(f"{cue_id}")
        lines.append(f"{fmt_ts(t)} --> {fmt_ts(t_end)}")
        lines.append(rng.choice(SENTENCE_POOL))
        lines.append("")
        t = t_end
    return "\n".join(lines), cue_id


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    manifest = []
    for i in range(args.n):
        minutes = rng.randint(5, 20)
        vtt, cues = gen_vtt(rng, i, minutes)
        fp = out / f"talk-{i:02d}.vtt"
        fp.write_text(vtt)
        metap = out / f"talk-{i:02d}.json"
        meta = {"id": i, "minutes": minutes, "cues": cues, "bytes": len(vtt)}
        metap.write_text(json.dumps(meta, indent=2))
        manifest.append({"file": fp.name, **meta})

    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2))
    print(f"[gen_vtt] wrote {args.n} talks → {out}")


if __name__ == "__main__":
    main()
