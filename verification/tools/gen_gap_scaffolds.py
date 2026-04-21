#!/usr/bin/env python3
"""Generate gap-candidate benchmark scaffolds from benchmark-map.json gap_candidates.

Each scaffold lives at gap-benchmarks/<NN>-<slug>/ and contains:
  README.md      — rationale, kernel description, fixture requirements, success criteria
  bench.json     — machine-readable manifest (schema-aligned with AgentMark's bench.json)
  build.sh       — placeholder build script (echoes 'TODO: implement <name>')
  run.sh         — placeholder run script that times a no-op stub at ref / mini sizes

These are scaffolds — not implementations. The intent is to make every gap visible
in the same directory layout AgentMark uses, so that later C++/Rust/Python implementations
slot in naturally, and so that dashboards / coverage tools can inventory the gap surface.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

VERIFICATION_DIR = Path(__file__).resolve().parent.parent
GAP_DIR = VERIFICATION_DIR / "gap-benchmarks"

# Per-benchmark enrichment: known kernels, fixture hints, units, and weight bands.
# Anything not listed here gets sensible defaults from gap_candidates metadata.
ENRICH: dict[str, dict] = {
    "mime_parse": {
        "kernels": ["RFC 5322 / 2045 multipart MIME parse", "header folding"],
        "fixtures": ["fixtures/enron-100/*.eml"],
        "size_targets": {"mini": "100 messages", "ref": "5000 messages", "large": "100000 messages"},
        "weight_band": "b_high",
    },
    "qp_decode": {"kernels": ["quoted-printable decode (=XX → byte)"], "fixtures": ["fixtures/enron-100/*.eml"], "weight_band": "b_med"},
    "base64_decode_bulk": {"kernels": ["base64 stream decode"], "fixtures": ["fixtures/enron-100/*.eml + attachments"], "weight_band": "b_med"},
    "rfc2047_header_parse": {"kernels": ["=?UTF-8?B?...?= encoded-word decode"], "fixtures": ["fixtures/enron-100/headers.txt"], "weight_band": "b_low"},
    "address_list_parse": {"kernels": ["RFC 5322 address-list tokenizer"], "fixtures": ["fixtures/enron-100/headers.txt"], "weight_band": "b_low"},
    "thread_by_message_id": {"kernels": ["JWZ-style threading via Message-ID/References"], "fixtures": ["fixtures/enron-100/*.eml"], "weight_band": "b_high"},
    "quoted_reply_strip": {"kernels": ["heuristic quote-line stripping"], "fixtures": ["fixtures/enron-100/*.eml"], "weight_band": "b_low"},
    "url_normalize": {"kernels": ["RFC 3986 normalize + IDNA"], "fixtures": ["fixtures/web/url-list.txt"], "weight_band": "b_low"},
    "robots_sitemap_parse": {"kernels": ["robots.txt + sitemap.xml parse"], "fixtures": ["fixtures/web/robots.txt", "fixtures/web/sitemap.xml"], "weight_band": "b_low"},
    "readability_extract": {"kernels": ["Mozilla Readability main-content extractor"], "fixtures": ["fixtures/web/*.html"], "weight_band": "b_high"},
    "charset_detect": {"kernels": ["chardet / ICU charset + language detection"], "fixtures": ["fixtures/web/*.html"], "weight_band": "b_low"},
    "simhash_dedup": {"kernels": ["SimHash 64-bit + Hamming-distance dedup"], "fixtures": ["fixtures/web/*.html"], "weight_band": "b_med"},
    "webvtt_srt_parse": {"kernels": ["WebVTT + SRT parser"], "fixtures": ["fixtures/videos/captions/*.vtt"], "weight_band": "b_low"},
    "whisper_encoder": {
        "kernels": ["Whisper encoder forward (mel-spectrogram → 80×Tx hidden)"],
        "fixtures": ["fixtures/videos/audio/*.opus"],
        "weight_band": "b_high",
        "blocked_by": "no local audio provider in OpenClaw — see verification/findings/(s10)",
    },
    "whisper_decoder": {
        "kernels": ["Whisper decoder autoregressive token loop"],
        "fixtures": ["fixtures/videos/audio/*.opus"],
        "weight_band": "b_high",
        "blocked_by": "no local audio provider in OpenClaw — see verification/findings/(s10)",
    },
    "opus_decode": {"kernels": ["libopus decode"], "fixtures": ["fixtures/videos/audio/*.opus"], "weight_band": "b_med"},
    "aac_decode": {"kernels": ["AAC-LC decode (faad2 / fdk-aac)"], "fixtures": ["fixtures/videos/audio/*.aac"], "weight_band": "b_med"},
    "media_demux": {"kernels": ["FFmpeg demux + frame extract"], "fixtures": ["fixtures/videos/*.mp4"], "weight_band": "b_med"},
    "scene_change_detect": {"kernels": ["frame-diff scene-change detector"], "fixtures": ["fixtures/videos/*.mp4"], "weight_band": "b_med"},
    "speaker_diarize": {"kernels": ["pyannote-style speaker diarization"], "fixtures": ["fixtures/videos/audio/*.opus"], "weight_band": "b_low", "optional": True},
    "git_pack_read": {"kernels": ["libgit2 pack-object read + delta inflate"], "fixtures": ["fixtures/repo-lodash@<sha>/.git"], "weight_band": "b_med"},
    "ripgrep_stream_scan": {"kernels": ["ripgrep DFA streaming scan"], "fixtures": ["fixtures/repo-lodash@<sha>/"], "weight_band": "b_med"},
    "line_range_slice": {"kernels": ["byte-offset + line-count slice"], "fixtures": ["fixtures/repo-lodash@<sha>/"], "weight_band": "b_low"},
    "tool_docker_sandbox": {
        "kernels": ["docker run + cgroup setup + stdio piping"],
        "fixtures": ["any container image; reference busybox:latest"],
        "weight_band": "b_high",
        "platform_dependency": "requires docker daemon",
    },
    "jwt_hmac_verify": {"kernels": ["HMAC-SHA256 verify of JWT signature"], "fixtures": ["fixtures/auth/jwt-tokens.txt"], "weight_band": "b_low"},
    "ws_backpressure": {"kernels": ["bounded send-queue + flow-control accounting"], "fixtures": ["synthetic ws traffic generator"], "weight_band": "b_med"},
    "embedding_cache_hit": {"kernels": ["LRU cache key hash + lookup"], "fixtures": ["fixtures/embeddings/queries.txt"], "weight_band": "b_low"},
    "memory_promote_rank": {"kernels": ["score-based memory promotion + ranking"], "fixtures": ["fixtures/sessions/p50.json"], "weight_band": "b_med"},
    "node_plugin_bootstrap": {
        "kernels": ["jiti TS-on-demand alias normalization", "OpenClaw plugin manifest load"],
        "fixtures": ["openclaw install (~/.npm-global/lib/node_modules/openclaw)"],
        "weight_band": "b_critical",
        "measured_finding": "F02/F03 — 16.5s/call local, 1.28s/proc gateway-client (h14a 14-rep mean σ<1%)",
    },
    "node_module_resolution": {
        "kernels": ["node:internal/modules/package_json_reader", "esm/cjs resolve"],
        "fixtures": ["openclaw install"],
        "weight_band": "b_high",
        "measured_finding": "F02/F03 — couples to plugin_bootstrap; ~1.2s/proc steady (h14a)",
    },
    "node_path_ops": {
        "kernels": ["node:path normalize/resolve/relative", "node:internal/url"],
        "fixtures": ["openclaw install"],
        "weight_band": "b_med",
        "measured_finding": "F03 — ~160ms/proc gateway-client steady",
    },
    "node_fs_module_load": {
        "kernels": ["sync fs calls during cjs/esm load"],
        "fixtures": ["openclaw install"],
        "weight_band": "b_med",
        "measured_finding": "F03 — ~600ms/proc gateway-client steady",
    },
}


def slugify(name: str) -> str:
    return re.sub(r"_+", "-", name)


def render_readme(idx: int, gap: dict, enrich: dict) -> str:
    name = gap["name"]
    slug = slugify(name)
    weight = enrich.get("weight_band", "b_med")
    kernels = enrich.get("kernels", [f"TODO: identify primary kernel for {name}"])
    fixtures = enrich.get("fixtures", ["TODO: identify fixture"])
    measured = enrich.get("measured_finding")
    blocked = enrich.get("blocked_by")
    optional = enrich.get("optional", False)
    platform_dep = enrich.get("platform_dependency")

    lines = [
        f"# {name} (gap-candidate #{idx:02d})",
        "",
        f"**Tier:** {gap['tier']}  •  **Driving scenario:** `{gap.get('driven_by_scenario','?')}`  •  **Weight band:** `{weight}`",
        "",
        "## Why this is missing from AgentMark",
        "",
        gap.get("rationale", "TODO: rationale"),
        "",
    ]

    if measured:
        lines += [
            "## Status: MEASURED gap (not synthesized)",
            "",
            f"This is a *measured* gap — empirical CPU profiling of OpenClaw on H-NAT shows non-trivial",
            f"time spent in this kernel that AgentMark does not currently model.",
            "",
            f"- **Empirical evidence:** {measured}",
            "",
        ]
    else:
        lines += [
            "## Status: HYPOTHESIZED gap",
            "",
            "Based on Phase A static reading of OpenClaw + AgentMark scopes. Requires Phase C measurement",
            "of the driving scenario to confirm the kernel actually appears with material weight.",
            "",
        ]

    if blocked:
        lines += [
            "## ⚠ Currently blocked",
            "",
            f"{blocked}",
            "",
        ]
    if platform_dep:
        lines += [f"## Platform dependency", "", platform_dep, ""]
    if optional:
        lines += ["## Optional", "", "Listed for completeness; not required for first persona sweep.", ""]

    lines += [
        "## Kernels to implement",
        "",
    ]
    for k in kernels:
        lines.append(f"- {k}")
    lines += [
        "",
        "## Fixture requirements",
        "",
    ]
    for f in fixtures:
        lines.append(f"- `{f}`")
    lines += [
        "",
        "## Workload shape (proposed)",
        "",
        "| Size | Description | Time budget |",
        "|---|---|---|",
        "| `mini`  | smallest meaningful instance — for smoke / per-PR CI | ≤ 1 s |",
        "| `ref`   | canonical reproducible size — primary measurement | 5–60 s |",
        "| `large` | stress shape — exercises memory + tail behaviour    | up to several minutes |",
        "",
        "## Success criteria",
        "",
        "- Implementation produces deterministic output for a fixed input + seed.",
        "- `bench.json` declares `inputs/`, `outputs/`, `metric` (`wall_seconds` or `throughput_MBps` etc.).",
        "- Wall-time at `ref` is within ±10 % across 5 consecutive reps on a quiescent host.",
        "- Verification harness (`tools/profile_oc.py` or AgentMark equivalent) attributes ≥ 80 % of",
        "  the run's CPU to the named kernel(s) above.",
        "",
        "## Implementation notes (TODO)",
        "",
        "Language: TBD (likely C++ / Rust to match the rest of AgentMark, or a thin native wrapper",
        "around the canonical OSS implementation).",
        "",
        "*This file is a scaffold generated by `tools/gen_gap_scaffolds.py`. Edit by hand once the*",
        "*implementation begins — re-running the generator will not overwrite it.*",
    ]
    return "\n".join(lines) + "\n"


def render_bench_json(idx: int, gap: dict, enrich: dict) -> str:
    name = gap["name"]
    payload = {
        "$schema": "https://tenstorrent.github.io/agentmark/schemas/bench.schema.json",
        "id": name,
        "gap_candidate_index": idx,
        "tier": gap["tier"],
        "weight_band": enrich.get("weight_band", "b_med"),
        "status": "scaffold",
        "driving_scenario": gap.get("driven_by_scenario"),
        "rationale": gap.get("rationale", ""),
        "kernels": enrich.get("kernels", []),
        "fixtures": enrich.get("fixtures", []),
        "sizes": {
            "mini":  {"time_budget_s": 1,   "description": "smoke / per-PR CI"},
            "ref":   {"time_budget_s": 30,  "description": "canonical reproducible"},
            "large": {"time_budget_s": 300, "description": "stress shape"},
        },
        "metric": {"primary": "wall_seconds", "secondary": []},
        "determinism": {"seedable": True, "ulp_tolerance": None},
        "platform_dependencies": (
            [enrich["platform_dependency"]] if enrich.get("platform_dependency") else []
        ),
        "blocked_by": enrich.get("blocked_by"),
        "optional": enrich.get("optional", False),
        "measured_finding": enrich.get("measured_finding"),
    }
    return json.dumps(payload, indent=2) + "\n"


def render_build_sh(name: str) -> str:
    return f"""#!/bin/bash
# build.sh — placeholder for {name}
# Real build will live here once an implementation is chosen (C++ / Rust / Python wrapper).
echo "[scaffold] {name}: no implementation yet — this is a scaffold."
exit 0
"""


def render_run_sh(name: str) -> str:
    return f"""#!/bin/bash
# run.sh — placeholder for {name}
# Real run will be: `./bin/{name} --size $SIZE --seed $SEED`
SIZE="${{1:-mini}}"
SEED="${{2:-0}}"
echo "[scaffold] {name}: would run size=$SIZE seed=$SEED but no implementation yet."
exit 0
"""


def main():
    bench_map = json.loads((VERIFICATION_DIR / "benchmark-map.json").read_text())
    gaps = bench_map["gap_candidates"]
    print(f"Generating scaffolds for {len(gaps)} gap candidates ...")

    GAP_DIR.mkdir(exist_ok=True)
    index = []
    written = 0
    skipped = 0

    for gap in gaps:
        name = gap["name"]
        idx = gap["id"]
        slug = f"{idx:02d}-{slugify(name)}"
        bench_dir = GAP_DIR / slug
        bench_dir.mkdir(exist_ok=True)
        enrich = ENRICH.get(name, {})

        readme_path = bench_dir / "README.md"
        bench_json_path = bench_dir / "bench.json"
        build_sh_path = bench_dir / "build.sh"
        run_sh_path = bench_dir / "run.sh"

        # Don't overwrite hand-edited READMEs (idempotent generation)
        if readme_path.exists() and "scaffold generated by" not in readme_path.read_text():
            print(f"  - {slug}: README hand-edited, skipping")
            skipped += 1
        else:
            readme_path.write_text(render_readme(idx, gap, enrich))
            written += 1

        bench_json_path.write_text(render_bench_json(idx, gap, enrich))
        build_sh_path.write_text(render_build_sh(name)); build_sh_path.chmod(0o755)
        run_sh_path.write_text(render_run_sh(name)); run_sh_path.chmod(0o755)

        index.append({
            "index": idx, "name": name, "slug": slug, "tier": gap["tier"],
            "driving_scenario": gap.get("driven_by_scenario"),
            "weight_band": enrich.get("weight_band", "b_med"),
            "status": "measured" if enrich.get("measured_finding") else "hypothesized",
            "blocked": bool(enrich.get("blocked_by")),
        })

    # Top-level index README
    (GAP_DIR / "README.md").write_text(_index_readme(index))
    (GAP_DIR / "INDEX.json").write_text(json.dumps({"version": 1, "count": len(index), "scaffolds": index}, indent=2))
    print(f"\nDone. Wrote {written} READMEs, {len(gaps)} bench.json + scripts. Skipped {skipped} hand-edited.")


def _index_readme(index: list[dict]) -> str:
    lines = [
        "# Gap-candidate benchmark scaffolds",
        "",
        f"Auto-generated from `verification/benchmark-map.json` `gap_candidates`. {len(index)} entries.",
        "",
        "These are **scaffolds** — directory + README + bench.json + placeholder build/run scripts.",
        "No implementations yet. Once a kernel is implemented, replace `build.sh` + `run.sh` and the",
        "scaffold becomes a full bench.",
        "",
        "## Status legend",
        "",
        "- `measured`     — Phase C profiling on H-NAT confirmed CPU spent here (see `findings/`)",
        "- `hypothesized` — Static reading of OpenClaw + AgentMark; awaits Phase C confirmation",
        "- `blocked`      — Cannot be exercised on H-NAT today (e.g., no local provider)",
        "",
        "## Index",
        "",
        "| # | Name | Tier | Driving scenario | Weight | Status |",
        "|---|---|---|---|---|---|",
    ]
    for e in index:
        st = e["status"]
        if e["blocked"]:
            st = f"{st} ⚠ blocked"
        lines.append(
            f"| {e['index']:>2} | [`{e['name']}`](./{e['slug']}/) | {e['tier']} | "
            f"{e['driving_scenario']} | `{e['weight_band']}` | {st} |"
        )
    lines += [
        "",
        "## Regenerating",
        "",
        "```bash",
        "python3 verification/tools/gen_gap_scaffolds.py",
        "```",
        "",
        "Re-running is idempotent for `bench.json` and the placeholder shell scripts. READMEs that",
        "have been hand-edited (no longer contain the scaffold marker) are preserved.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
