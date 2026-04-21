#!/usr/bin/env python3
"""analyze_oc.py — parse V8 `.cpuprofile` files in a run directory, aggregate
self-time by function / module, classify each hot function against AgentMark
benchmarks, and emit `analysis.json`.

V8 CPU profile format (Node.js --cpu-prof):

    {
      "nodes": [
        {
          "id": N,
          "callFrame": {
            "functionName": "...",
            "url": "file:///...",
            "scriptId": "...",
            "lineNumber": L,
            "columnNumber": C
          },
          "hitCount": H,
          "children": [childId, ...]
        },
        ...
      ],
      "startTime": µs,
      "endTime": µs,
      "samples": [nodeId, nodeId, ...],
      "timeDeltas": [µs, µs, ...]   # same length as samples
    }

Self-time for a node == sum of timeDeltas[i] for every i where samples[i] == node.id.

The aggregation collapses anonymous frames and strips query strings from URLs.

Usage:
    tools/analyze_oc.py <run-dir> [--patterns tools/patterns.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


ANALYSIS_SCHEMA_VERSION = "1"


@dataclass
class HotFunction:
    """One aggregated call-frame with its cumulative self-time."""
    key: str            # canonical "<fn>@<module>"
    function: str
    module: str
    self_us: float
    sample_count: int
    benchmark: Optional[str] = None          # classify.py mapping, if any

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "function": self.function,
            "module": self.module,
            "self_us": round(self.self_us, 2),
            "self_ms": round(self.self_us / 1000, 3),
            "sample_count": self.sample_count,
            "benchmark": self.benchmark,
        }


def _clean_url(url: str) -> str:
    """Convert 'file:///Users/x/node_modules/foo/bar.js:123' into 'foo/bar.js'
    when possible. Falls back to the raw url string.
    """
    if not url:
        return "<native>"
    u = url
    if u.startswith("file://"):
        u = u[len("file://"):]
    # strip trailing line/col markers (":123:45")
    u = re.sub(r":\d+(?::\d+)?$", "", u)
    # Prefer a node_modules-relative path for readability.
    m = re.search(r"/node_modules/(.+)$", u)
    if m:
        return m.group(1)
    # Internal Node modules.
    if u.startswith("node:"):
        return u
    # Fallback: just the basename chain after the last project-ish root.
    return u


def _clean_fn(name: str) -> str:
    if not name:
        return "(anonymous)"
    return name


def _aggregate_profile(profile: dict[str, Any]) -> dict[str, HotFunction]:
    """Aggregate self-time per (function, module) for a single .cpuprofile."""
    nodes_by_id: dict[int, dict[str, Any]] = {n["id"]: n for n in profile.get("nodes", [])}
    samples = profile.get("samples", [])
    deltas = profile.get("timeDeltas", [])
    if len(samples) != len(deltas):
        # V8 guarantees same length; but be defensive.
        n = min(len(samples), len(deltas))
        samples = samples[:n]
        deltas = deltas[:n]

    # self_us[node_id] = cumulative self time in µs
    self_us: dict[int, float] = defaultdict(float)
    sample_count: dict[int, int] = defaultdict(int)
    for nid, d in zip(samples, deltas):
        if d > 0:
            self_us[nid] += d
            sample_count[nid] += 1

    agg: dict[str, HotFunction] = {}
    for nid, total in self_us.items():
        node = nodes_by_id.get(nid)
        if not node:
            continue
        cf = node.get("callFrame", {})
        fn = _clean_fn(cf.get("functionName", ""))
        mod = _clean_url(cf.get("url", ""))
        key = f"{fn}@{mod}"
        rec = agg.get(key)
        if rec is None:
            rec = HotFunction(key=key, function=fn, module=mod, self_us=0.0, sample_count=0)
            agg[key] = rec
        rec.self_us += total
        rec.sample_count += sample_count[nid]
    return agg


def _merge_aggregates(
    parts: list[dict[str, HotFunction]]
) -> dict[str, HotFunction]:
    """Sum HotFunction records across multiple cpuprofile files (child procs)."""
    out: dict[str, HotFunction] = {}
    for part in parts:
        for key, hf in part.items():
            cur = out.get(key)
            if cur is None:
                out[key] = HotFunction(
                    key=key, function=hf.function, module=hf.module,
                    self_us=hf.self_us, sample_count=hf.sample_count,
                )
            else:
                cur.self_us += hf.self_us
                cur.sample_count += hf.sample_count
    return out


def _load_patterns(path: Optional[Path]) -> list[tuple[re.Pattern[str], str]]:
    """Load function-name / module patterns that map to AgentMark benchmark IDs."""
    if path is None or not path.is_file():
        return []
    raw = json.loads(path.read_text())
    out: list[tuple[re.Pattern[str], str]] = []
    for entry in raw.get("patterns", []):
        pat = re.compile(entry["match"])
        out.append((pat, entry["benchmark"]))
    return out


def _classify(
    hf: HotFunction,
    patterns: list[tuple[re.Pattern[str], str]],
) -> Optional[str]:
    haystack = f"{hf.function} {hf.module}"
    for pat, bench in patterns:
        if pat.search(haystack):
            return bench
    return None


def _bucket_by_benchmark(
    hot: list[HotFunction],
) -> dict[str, dict[str, Any]]:
    """Group classified HotFunctions into per-benchmark totals."""
    by_bench: dict[str, dict[str, Any]] = {}
    total_classified = 0.0
    total_unclassified = 0.0
    for hf in hot:
        if hf.benchmark is None:
            total_unclassified += hf.self_us
            continue
        total_classified += hf.self_us
        b = by_bench.setdefault(hf.benchmark, {
            "benchmark": hf.benchmark,
            "self_us": 0.0,
            "fn_count": 0,
            "top_fns": [],
        })
        b["self_us"] += hf.self_us
        b["fn_count"] += 1
        b["top_fns"].append(hf.key)
    # trim top_fns to 5 for readability
    for b in by_bench.values():
        b["top_fns"] = b["top_fns"][:5]
        b["self_ms"] = round(b["self_us"] / 1000, 3)
        b["self_us"] = round(b["self_us"], 2)
    return by_bench


def analyze_run_dir(
    run_dir: Path,
    patterns_path: Optional[Path],
    top_n: int = 50,
) -> dict[str, Any]:
    profiles_dir = run_dir / "profiles"
    cpuprofiles = sorted(profiles_dir.glob("*.cpuprofile")) if profiles_dir.is_dir() else []
    if not cpuprofiles:
        raise FileNotFoundError(f"no *.cpuprofile in {profiles_dir}")

    per_file_aggs = []
    per_file_meta = []
    for p in cpuprofiles:
        prof = json.loads(p.read_text())
        agg = _aggregate_profile(prof)
        per_file_aggs.append(agg)
        per_file_meta.append({
            "file": p.name,
            "nodes": len(prof.get("nodes", [])),
            "samples": len(prof.get("samples", [])),
            "duration_us": max(0, prof.get("endTime", 0) - prof.get("startTime", 0)),
        })

    merged = _merge_aggregates(per_file_aggs)
    patterns = _load_patterns(patterns_path)

    hot = sorted(merged.values(), key=lambda h: h.self_us, reverse=True)
    for hf in hot:
        hf.benchmark = _classify(hf, patterns)

    total_us = sum(h.self_us for h in hot)
    classified_us = sum(h.self_us for h in hot if h.benchmark)
    unclassified_us = total_us - classified_us

    by_bench_dict = _bucket_by_benchmark(hot)
    by_bench = sorted(by_bench_dict.values(), key=lambda b: b["self_us"], reverse=True)

    analysis = {
        "schema_version": ANALYSIS_SCHEMA_VERSION,
        "run_dir": str(run_dir),
        "cpuprofile_files": per_file_meta,
        "total_self_us": round(total_us, 2),
        "total_self_ms": round(total_us / 1000, 3),
        "classified_self_us": round(classified_us, 2),
        "unclassified_self_us": round(unclassified_us, 2),
        "classified_pct": round(100 * classified_us / total_us, 2) if total_us else 0.0,
        "hot_functions": [hf.to_dict() for hf in hot[:top_n]],
        "by_benchmark": by_bench,
        "patterns_file": str(patterns_path) if patterns_path else None,
    }
    return analysis


def main() -> int:
    ap = argparse.ArgumentParser(description="analyze a run directory's cpuprofile")
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--patterns", type=Path, default=None,
                    help="JSON file with function-name regex → benchmark mapping")
    ap.add_argument("--top-n", type=int, default=50)
    ap.add_argument("--stdout", action="store_true",
                    help="also print analysis to stdout")
    args = ap.parse_args()

    analysis = analyze_run_dir(
        run_dir=args.run_dir.resolve(),
        patterns_path=args.patterns.resolve() if args.patterns else None,
        top_n=args.top_n,
    )
    out_path = args.run_dir / "analysis.json"
    out_path.write_text(json.dumps(analysis, indent=2))
    print(
        f"[analyze_oc] {args.run_dir}: "
        f"hot_functions={len(analysis['hot_functions'])} "
        f"classified={analysis['classified_pct']}% "
        f"→ {out_path}",
        file=sys.stderr,
    )
    if args.stdout:
        print(json.dumps(analysis, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
