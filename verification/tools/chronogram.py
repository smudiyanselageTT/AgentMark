#!/usr/bin/env python3
"""chronogram.py — time-on-X-axis flame *chart* (not flame *graph*).

A flame *graph* is aggregated: X-axis is "fraction of samples", ordering is
alphabetic, and two calls of the same function merge into one box. Great for
"where does CPU go", useless for "when does it go there".

A flame *chart* (this tool) preserves wall-clock order: X-axis is absolute
time, ordering is temporal, every call is its own box. You can see bootstrap
at the left, GC spikes in the middle, a long SSE-parse run on the right.
This is what Chrome DevTools and speedscope's "time-order" view produce; we
render a self-contained SVG so it works on any device with a browser (no JS,
no external assets).

Inputs supported:
    1. V8 `.cpuprofile` JSON (Node `--cpu-prof`, Chrome DevTools, clinic.js).
    2. Linux `perf script` text output from a prior `perf record` run,
       provided it was captured with stack traces (`--call-graph dwarf` or
       fp). One sample per stack, blank-line separated, timestamps in the
       header line. This is what our perf_oc.sh wrapper emits under
       `<rundir>/perf.script`.

Output:
    An SVG file. Each rectangle is a *span* — one or more consecutive samples
    that had an identical stack frame at that depth. Width = duration, Y =
    stack depth (root at top, leaf at bottom, matching DevTools convention).
    Hover tooltips show full frame + duration. Colors are deterministic
    hashes of the function name, so the same function keeps the same color
    across runs — useful when diffing before/after.

Usage:
    tools/chronogram.py runs/W1-repo/H-NAT/live/rep-00/profiles/*.cpuprofile \\
        -o runs/W1-repo/H-NAT/live/rep-00/chronogram.svg

    tools/chronogram.py --perf-script runs/P2a/perf.script \\
        -o runs/P2a/perf.chronogram.svg

    # Focus on a time window (milliseconds)
    tools/chronogram.py profile.cpuprofile --from-ms 5000 --to-ms 8000 \\
        -o slice.svg

Design notes:
    Span merging. V8 emits a sample every ~1ms. Two consecutive samples with
    the same frame at depth d produce *one* span at depth d. Formally: walk
    samples in order, keep one open span per depth; when sample_i's stack
    diverges from sample_{i-1}'s at depth k, close every open span at depth
    >= k (end = t_i), then open new spans for the incoming frames. This is
    the same longest-common-prefix trick used by chrome://tracing's
    thread-merge pass.

    Time math. V8 reports timeDeltas in microseconds. timeDeltas[0] is the
    gap from profile start to sample 0; timeDeltas[i>0] is the gap from
    sample i-1 to sample i. t_i = startTime + sum(timeDeltas[0..i]). Span
    at depth d ending at sample i has duration t_i - span_start. The last
    open spans close at endTime.

    No runtime profiler can sample faster than the OS scheduler can preempt
    the thread; expect ~1ms granularity for Node --cpu-prof and ~1/freq
    for perf. Spans narrower than 1 px at the chosen SVG width are still
    drawn (1 px minimum) so you can see them, but they aggregate visually.
"""

from __future__ import annotations

import argparse
import dataclasses
import html
import json
import math
import re
import sys
from pathlib import Path
from typing import Iterator


# ---------------------------------------------------------------------------
# Core data model
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class Frame:
    """One stack frame. function_name is what shows on the SVG label; module
    is used only for tooltips and color disambiguation (same function name in
    different files gets slightly different hues)."""

    function_name: str
    module: str = ""
    line: int = -1

    @property
    def display(self) -> str:
        if self.function_name and self.function_name != "(anonymous)":
            return self.function_name
        if self.module:
            return f"<anon> ({Path(self.module).name})"
        return "<anon>"

    @property
    def color_key(self) -> str:
        return f"{self.function_name}@{self.module}"


@dataclasses.dataclass
class Span:
    depth: int
    start_us: int
    end_us: int
    frame: Frame

    @property
    def duration_us(self) -> int:
        return self.end_us - self.start_us


@dataclasses.dataclass
class Trace:
    """Normalized, source-independent view of a profile."""

    start_us: int
    end_us: int
    # List of samples, each is (abs_time_us, [Frame root..leaf])
    samples: list[tuple[int, list[Frame]]]
    source: str  # "v8-cpuprofile" or "linux-perf-script"
    meta: dict

    @property
    def duration_us(self) -> int:
        return self.end_us - self.start_us


# ---------------------------------------------------------------------------
# V8 .cpuprofile loader
# ---------------------------------------------------------------------------


def load_v8_cpuprofile(path: Path) -> Trace:
    doc = json.loads(path.read_text())

    # Build parent map (V8 stores children[] only, not parents).
    nodes_by_id: dict[int, dict] = {n["id"]: n for n in doc["nodes"]}
    parent_of: dict[int, int | None] = {n["id"]: None for n in doc["nodes"]}
    for n in doc["nodes"]:
        for child_id in n.get("children", []):
            parent_of[child_id] = n["id"]

    def frame_of(node_id: int) -> Frame:
        cf = nodes_by_id[node_id]["callFrame"]
        return Frame(
            function_name=cf.get("functionName") or "(anonymous)",
            module=cf.get("url", ""),
            line=cf.get("lineNumber", -1),
        )

    def stack_of(leaf_id: int) -> list[Frame]:
        # Walk up to root, then reverse. Skip the synthetic (root) node.
        chain: list[int] = []
        cur: int | None = leaf_id
        while cur is not None:
            chain.append(cur)
            cur = parent_of[cur]
        chain.reverse()
        frames = [frame_of(nid) for nid in chain]
        if frames and frames[0].function_name == "(root)":
            frames = frames[1:]
        return frames

    start = int(doc["startTime"])
    end = int(doc["endTime"])
    deltas: list[int] = doc["timeDeltas"]
    sample_ids: list[int] = doc["samples"]

    samples: list[tuple[int, list[Frame]]] = []
    t = start
    for i, sid in enumerate(sample_ids):
        t += int(deltas[i])
        samples.append((t, stack_of(sid)))

    return Trace(
        start_us=start,
        end_us=end,
        samples=samples,
        source="v8-cpuprofile",
        meta={
            "file": str(path),
            "node_count": len(doc["nodes"]),
            "sample_count": len(sample_ids),
        },
    )


# ---------------------------------------------------------------------------
# Linux `perf script` loader
# ---------------------------------------------------------------------------


# A record looks like:
#   openclaw 12345 [001] 1234.567890:     99 cycles:
#           ffffffffabcd 0xffffffffabcd ([kernel.kallsyms])
#           7f1234567890 some_fn+0x42 (/path/to/lib.so)
#           ...
#   <blank line>
_PERF_HEADER_RE = re.compile(
    r"^\s*(?P<comm>\S.*?)\s+(?P<pid>\d+)(?:/(?P<tid>\d+))?\s+"
    r"(?:\[(?P<cpu>\d+)\]\s+)?"
    r"(?P<time>\d+\.\d+):\s+.*$"
)
_PERF_FRAME_RE = re.compile(
    r"^\s*[0-9a-fA-F]+\s+(?P<sym>\S.*?)\s*(?:\((?P<mod>[^)]+)\))?\s*$"
)


def load_perf_script(path: Path, pid_filter: int | None = None) -> Trace:
    """Parse `perf script` text output into the normalized Trace shape."""
    samples: list[tuple[int, list[Frame]]] = []
    cur_time_us: int | None = None
    cur_frames: list[Frame] = []
    cur_match_pid: int | None = None

    def flush():
        nonlocal cur_time_us, cur_frames, cur_match_pid
        if cur_time_us is not None and cur_frames and (
            pid_filter is None or cur_match_pid == pid_filter
        ):
            # perf prints leaf-first; we want root..leaf.
            samples.append((cur_time_us, list(reversed(cur_frames))))
        cur_time_us = None
        cur_frames = []
        cur_match_pid = None

    with path.open() as fh:
        for line in fh:
            if not line.strip():
                flush()
                continue
            if cur_time_us is None:
                m = _PERF_HEADER_RE.match(line)
                if not m:
                    continue
                cur_match_pid = int(m.group("pid"))
                # perf time is "sec.usec" floats — convert to integer us.
                sec, frac = m.group("time").split(".")
                cur_time_us = int(sec) * 1_000_000 + int(frac.ljust(6, "0")[:6])
                cur_frames = []
            else:
                m = _PERF_FRAME_RE.match(line)
                if not m:
                    continue
                sym = m.group("sym") or "[unknown]"
                mod = m.group("mod") or ""
                cur_frames.append(Frame(function_name=sym, module=mod))
        flush()

    if not samples:
        raise SystemExit(
            f"chronogram.py: parsed 0 samples from {path}; run perf with "
            "`--call-graph dwarf` or `--call-graph fp` and re-export via "
            "`perf script > <file>`."
        )

    samples.sort(key=lambda s: s[0])
    return Trace(
        start_us=samples[0][0],
        end_us=samples[-1][0],
        samples=samples,
        source="linux-perf-script",
        meta={"file": str(path), "sample_count": len(samples)},
    )


# ---------------------------------------------------------------------------
# Sample stream → span list (longest-common-prefix merge)
# ---------------------------------------------------------------------------


def build_spans(trace: Trace, min_span_us: int = 0) -> list[Span]:
    spans: list[Span] = []
    open_spans: list[Span] = []  # indexed by depth

    for t, stack in trace.samples:
        # Longest common prefix between the currently open stack and this one.
        k = 0
        while (
            k < len(open_spans)
            and k < len(stack)
            and open_spans[k].frame.color_key == stack[k].color_key
        ):
            k += 1

        # Close spans that diverge (depths >= k).
        for depth in range(len(open_spans) - 1, k - 1, -1):
            sp = open_spans[depth]
            sp.end_us = t
            if sp.duration_us > min_span_us:
                spans.append(sp)
        del open_spans[k:]

        # Open new spans for the incoming frames at depths [k, len(stack)).
        for depth in range(k, len(stack)):
            open_spans.append(
                Span(depth=depth, start_us=t, end_us=t, frame=stack[depth])
            )

    # Close anything still open at end_us.
    for sp in open_spans:
        sp.end_us = trace.end_us
        if sp.duration_us > min_span_us:
            spans.append(sp)

    spans.sort(key=lambda s: (s.depth, s.start_us))
    return spans


# ---------------------------------------------------------------------------
# SVG rendering
# ---------------------------------------------------------------------------


_PALETTE_BUCKETS = 360


def color_for(frame: Frame, depth: int) -> str:
    """Deterministic HSL color per (function, module). Same function → same
    color across runs, independent of process PID or start time."""
    h = 0
    for ch in frame.color_key:
        h = (h * 131 + ord(ch)) & 0xFFFFFFFF
    hue = h % _PALETTE_BUCKETS
    # Depth-modulated lightness so nested calls are visually differentiable
    # even when hues are similar.
    light = 52 + (depth % 4) * 3
    return f"hsl({hue},58%,{light}%)"


def render_svg(
    trace: Trace,
    spans: list[Span],
    out_path: Path,
    width_px: int = 2400,
    row_px: int = 16,
    header_px: int = 90,
    window_us: tuple[int, int] | None = None,
) -> None:
    if window_us is None:
        t0, t1 = trace.start_us, trace.end_us
    else:
        t0, t1 = window_us
    span_window = [s for s in spans if s.end_us > t0 and s.start_us < t1]
    if not span_window:
        raise SystemExit("chronogram.py: no spans in selected window")

    max_depth = max(s.depth for s in span_window) + 1
    duration_us = max(1, t1 - t0)
    px_per_us = width_px / duration_us

    height_px = header_px + max_depth * row_px + 12

    def x_of(us: int) -> float:
        return max(0.0, (us - t0) * px_per_us)

    # Header with run metadata + axis ticks.
    total_ms = duration_us / 1000.0
    # Choose a tick interval that gives 8-12 labels.
    for step_ms in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000):
        if total_ms / step_ms <= 12:
            tick_step_ms = step_ms
            break
    else:
        tick_step_ms = int(total_ms / 10) or 1

    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px}" '
        f'height="{height_px}" viewBox="0 0 {width_px} {height_px}" '
        'font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" '
        'font-size="11">'
    )
    parts.append(
        '<style>'
        '.bg{fill:#0e1116}.row{fill:#161b22}'
        '.ax{stroke:#30363d;stroke-width:1}'
        '.ax-label{fill:#9da7b3;font-size:10px}'
        '.title{fill:#e6edf3;font-size:14px;font-weight:600}'
        '.meta{fill:#9da7b3;font-size:11px}'
        'rect.span{stroke:#0b0d10;stroke-width:0.5}'
        'rect.span:hover{stroke:#f0f6fc;stroke-width:1}'
        'text.label{fill:#0e1116;pointer-events:none;font-size:10px}'
        '</style>'
    )
    parts.append(f'<rect class="bg" width="{width_px}" height="{height_px}"/>')

    # ---- Header text -------------------------------------------------------
    src = trace.source
    run_meta = (
        f"source={src} | samples={len(trace.samples)} | "
        f"duration={total_ms:,.1f} ms | spans={len(span_window)} | "
        f"max_depth={max_depth}"
    )
    parts.append(
        f'<text class="title" x="12" y="22">Chronogram — time-axis flame chart</text>'
    )
    parts.append(f'<text class="meta" x="12" y="40">{html.escape(run_meta)}</text>')
    file_meta = trace.meta.get("file", "")
    if file_meta:
        parts.append(
            f'<text class="meta" x="12" y="56">{html.escape(file_meta)}</text>'
        )
    parts.append(
        '<text class="meta" x="12" y="72">'
        'X-axis: wall-clock time. Y-axis: stack depth (root on top). '
        'Hover a span for full frame + duration.</text>'
    )

    # ---- Axis + gridlines --------------------------------------------------
    axis_y = header_px - 4
    parts.append(
        f'<line class="ax" x1="0" y1="{axis_y}" x2="{width_px}" y2="{axis_y}"/>'
    )
    t_ms = 0
    while t_ms * 1000 <= duration_us + 1:
        x = x_of(t0 + t_ms * 1000)
        parts.append(
            f'<line class="ax" x1="{x:.1f}" y1="{axis_y}" '
            f'x2="{x:.1f}" y2="{height_px - 4}" '
            'stroke="#21262d" stroke-dasharray="2,3"/>'
        )
        parts.append(
            f'<text class="ax-label" x="{x + 3:.1f}" y="{axis_y - 3}">'
            f'{t_ms} ms</text>'
        )
        t_ms += tick_step_ms

    # ---- Row backgrounds ---------------------------------------------------
    for d in range(max_depth):
        y = header_px + d * row_px
        if d % 2 == 0:
            parts.append(
                f'<rect class="row" x="0" y="{y}" '
                f'width="{width_px}" height="{row_px}"/>'
            )

    # ---- Spans -------------------------------------------------------------
    for sp in span_window:
        x = x_of(sp.start_us)
        w = max(1.0, (min(sp.end_us, t1) - max(sp.start_us, t0)) * px_per_us)
        if w < 0.5:
            continue
        y = header_px + sp.depth * row_px
        fill = color_for(sp.frame, sp.depth)
        title = (
            f"{sp.frame.display}\n"
            f"module: {sp.frame.module or '<builtin>'}\n"
            f"depth:  {sp.depth}\n"
            f"start:  {(sp.start_us - trace.start_us) / 1000:.3f} ms\n"
            f"dur:    {sp.duration_us / 1000:.3f} ms"
        )
        parts.append(
            f'<g><rect class="span" x="{x:.2f}" y="{y}" '
            f'width="{w:.2f}" height="{row_px - 1}" fill="{fill}"/>'
            f'<title>{html.escape(title)}</title></g>'
        )
        # Label only if there's room for ~4 characters minimum.
        if w > 32:
            label = sp.frame.display
            # rough char-budget: 6px per char
            budget = int(w / 6) - 1
            if budget < len(label):
                label = label[: max(3, budget - 1)] + "…"
            parts.append(
                f'<text class="label" x="{x + 3:.2f}" y="{y + row_px - 4}">'
                f'{html.escape(label)}</text>'
            )

    parts.append("</svg>")
    out_path.write_text("\n".join(parts))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Render a time-axis flame chart (SVG) from a V8 "
        ".cpuprofile or a Linux `perf script` trace."
    )
    ap.add_argument(
        "inputs",
        nargs="*",
        help="One or more .cpuprofile files. Multiple files are rendered as "
        "separate SVGs by default, or merged end-to-end with --merge.",
    )
    ap.add_argument(
        "--perf-script",
        type=Path,
        help="Path to a `perf script` text file (Linux). Mutually exclusive "
        "with positional V8 .cpuprofile inputs.",
    )
    ap.add_argument(
        "--perf-pid",
        type=int,
        default=None,
        help="When reading perf.script, keep only samples from this PID.",
    )
    ap.add_argument(
        "-o",
        "--out",
        type=Path,
        required=True,
        help="Output .svg file (or directory when multiple inputs).",
    )
    ap.add_argument(
        "--width",
        type=int,
        default=2400,
        help="SVG width in pixels (default 2400).",
    )
    ap.add_argument(
        "--row-height",
        type=int,
        default=16,
        help="Pixel height per stack-depth row (default 16).",
    )
    ap.add_argument(
        "--from-ms",
        type=float,
        default=None,
        help="Crop to [from-ms, to-ms] window of wall time. Both are "
        "measured from the start of the profile.",
    )
    ap.add_argument(
        "--to-ms",
        type=float,
        default=None,
        help="See --from-ms.",
    )
    ap.add_argument(
        "--min-span-us",
        type=int,
        default=0,
        help="Drop spans shorter than this many microseconds (default 0 = "
        "keep all).",
    )
    ap.add_argument(
        "--max-depth",
        type=int,
        default=64,
        help="Drop spans at or below this stack depth (default 64). V8 "
        "profiles can reach depth 150+ in framework-heavy code, which "
        "produces SVGs too big for browsers to render smoothly. Pass 0 to "
        "disable the cap.",
    )
    ap.add_argument(
        "--merge",
        action="store_true",
        help="When multiple V8 profiles are given, concatenate them in "
        "timestamp order into a single SVG.",
    )

    args = ap.parse_args(argv)

    if args.perf_script and args.inputs:
        ap.error("--perf-script is mutually exclusive with positional inputs")
    if not args.perf_script and not args.inputs:
        ap.error("need either positional .cpuprofile inputs or --perf-script")

    if args.perf_script:
        traces = [load_perf_script(args.perf_script, pid_filter=args.perf_pid)]
    else:
        traces = [load_v8_cpuprofile(Path(p)) for p in args.inputs]

    if args.merge and len(traces) > 1:
        merged_samples: list[tuple[int, list[Frame]]] = []
        for t in traces:
            merged_samples.extend(t.samples)
        merged_samples.sort(key=lambda s: s[0])
        traces = [
            Trace(
                start_us=merged_samples[0][0],
                end_us=merged_samples[-1][0],
                samples=merged_samples,
                source=traces[0].source + "+merged",
                meta={
                    "file": ", ".join(t.meta.get("file", "") for t in traces),
                    "sample_count": len(merged_samples),
                    "input_count": len(traces),
                },
            )
        ]

    if len(traces) == 1:
        outs = [args.out]
    else:
        args.out.mkdir(parents=True, exist_ok=True)
        outs = [args.out / (Path(t.meta["file"]).stem + ".svg") for t in traces]

    for trace, out in zip(traces, outs):
        window = None
        if args.from_ms is not None or args.to_ms is not None:
            lo = trace.start_us + int((args.from_ms or 0) * 1000)
            hi = trace.start_us + int(
                (args.to_ms if args.to_ms is not None else trace.duration_us / 1000) * 1000
            )
            window = (lo, hi)
        spans = build_spans(trace, min_span_us=args.min_span_us)
        if args.max_depth > 0:
            spans = [s for s in spans if s.depth < args.max_depth]
        render_svg(
            trace,
            spans,
            out,
            width_px=args.width,
            row_px=args.row_height,
            window_us=window,
        )
        print(
            f"[chronogram] {out}  ({len(spans)} spans, "
            f"{trace.duration_us / 1000:.1f} ms wall, "
            f"{len(trace.samples)} samples, source={trace.source})",
            file=sys.stderr,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
