"""Results dashboard, composite score, and HTML report."""
import json
from pathlib import Path
from datetime import datetime

from .config import ROOT
from .machine_info import collect as collect_machine_info


def _median(values) -> float:
    """Return median of a list of floats. Returns 0 if empty."""
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    return (s[(n - 1) // 2] + s[n // 2]) / 2.0


def _p95(values) -> float:
    """Return 95th percentile. Returns 0 if empty or single value."""
    if len(values) < 2:
        return values[0] if values else 0.0
    s = sorted(values)
    idx = max(0, int(len(s) * 0.95) - 1)
    return s[idx]

# Weights for AgentMark composite score (higher metric = better; we use 1/time or throughput)
BENCHMARK_WEIGHTS = {
    "micro.noop": 0.02,
    "micro.json_parse": 0.10,
    "micro.tokenizer": 0.10,
    "micro.regex_extract": 0.10,
    "micro.quantized_gemm": 0.10,
    "micro.composite": 0.10,
    "component.rag_vector_search": 0.08,
    "component.rag_embedding": 0.06,
    "component.tool_wasm_sandbox": 0.06,
    "component.tool_python_sim": 0.05,
    "component.orchestration_mcts": 0.05,
    "component.orchestration_prompt": 0.05,
    "component.edge_voice": 0.05,
    "component.env_simulation": 0.04,
    "component.replay_sum_tree": 0.04,
    "component.rollout_ipc": 0.04,
    "component.advantage_gae": 0.04,
    "e2e.research_assistant": 0.02,
    "e2e.autonomous_coder": 0.02,
    "e2e.edge_voice_agent": 0.02,
    "micro.toolcall_xml_parse": 0.02,
    "micro.message_chunking": 0.02,
    "micro.crypto_aead": 0.02,
    "component.memory_sqlite": 0.02,
    "component.provider_roundtrip": 0.02,
    "component.ws_message_routing": 0.02,
    "component.session_lifecycle": 0.02,
    "e2e.agent_turn": 0.02,
    "e2e.cold_start": 0.02,
    # New benchmarks: LLM agent workloads (OpenClaw / modern agents)
    "micro.markdown_parse": 0.06,
    "micro.sse_stream_parse": 0.06,
    "micro.json_schema_validate": 0.04,
    "micro.guardrail_pii_scan": 0.03,
    "micro.html_dom_parse": 0.04,
    "micro.image_decode": 0.02,
    "component.diff_patch": 0.05,
    "component.file_tree_walk": 0.04,
    "component.context_compaction": 0.04,
    "component.pdf_text_extract": 0.03,
    "component.ast_treesitter": 0.04,
    "component.agent_pubsub": 0.03,
    # OpenClaw CPU bottleneck benchmarks
    "micro.bpe_tokenize": 0.06,
    "component.jsonl_transcript": 0.05,
    "component.session_serialize": 0.05,
    # Ollama / local model benchmarks
    "micro.markdown_tool_extract": 0.04,
    "component.conversation_tree": 0.04,
    # LLM inference kernel benchmarks (Qwen3/Gemma3 on CPU)
    "micro.q4_gemv": 0.10,
    "micro.q4_gemm_prefill": 0.08,
    "component.causal_attention": 0.06,
    "component.kv_cache_ops": 0.05,
    "micro.rmsnorm_rope": 0.04,
    "micro.moe_routing": 0.03,
    "micro.vocab_sampling": 0.02,
}


def _wall_ms_for_score(result: dict) -> float:
    """Get wall time for scoring: median_wall_ms if multiple runs, else wall_clock_ms."""
    timing = result.get("timing") or {}
    return timing.get("median_wall_ms") or timing.get("wall_clock_ms") or 1.0


def _normalized_score(result: dict) -> float:
    """Return 0..1 score for one benchmark (1 = good). Uses timing or metrics."""
    metrics = result.get("metrics") or {}
    timing = result.get("timing") or {}
    wall_ms = _wall_ms_for_score(result)
    if "qps" in metrics:
        return min(1.0, (metrics["qps"] or 0) / 20000.0)
    if "throughput_mb_per_sec" in metrics:
        return min(1.0, (metrics["throughput_mb_per_sec"] or 0) / 500.0)
    if "ipc_throughput_mb_per_sec" in metrics:
        return min(1.0, (metrics["ipc_throughput_mb_per_sec"] or 0) / 500.0)
    if "gflops" in metrics:
        return min(1.0, (metrics["gflops"] or 0) / 10.0)
    if "env_steps_per_sec" in metrics:
        return min(1.0, (metrics["env_steps_per_sec"] or 0) / 500000.0)
    if "samples_per_sec" in metrics:
        return min(1.0, (metrics["samples_per_sec"] or 0) / 200000.0)
    lat_us = metrics.get("sampling_latency_us")
    if lat_us is not None and lat_us > 0:
        return min(1.0, 100.0 / (lat_us or 1.0))
    if "gae_computation_ms" in metrics:
        return max(0.0, 1.0 - (metrics["gae_computation_ms"] or 0) / 10000.0)
    if "parses_per_sec" in metrics:
        return min(1.0, (metrics["parses_per_sec"] or 0) / 500000.0)
    if "splits_per_sec" in metrics:
        return min(1.0, (metrics["splits_per_sec"] or 0) / 1000000.0)
    if "ops_per_sec" in metrics:
        return min(1.0, (metrics["ops_per_sec"] or 0) / 1000000.0)
    if "recalls_per_sec" in metrics:
        return min(1.0, (metrics["recalls_per_sec"] or 0) / 100000.0)
    if "roundtrips_per_sec" in metrics:
        return min(1.0, (metrics["roundtrips_per_sec"] or 0) / 50000.0)
    if "dispatches_per_sec" in metrics:
        return min(1.0, (metrics["dispatches_per_sec"] or 0) / 2000000.0)
    if "creates_per_sec" in metrics:
        return min(1.0, (metrics["creates_per_sec"] or 0) / 50000.0)
    if "turns_per_sec" in metrics:
        return min(1.0, (metrics["turns_per_sec"] or 0) / 5000.0)
    if "events_per_sec" in metrics:
        return min(1.0, (metrics["events_per_sec"] or 0) / 500000.0)
    if "validations_per_sec" in metrics:
        return min(1.0, (metrics["validations_per_sec"] or 0) / 500000.0)
    if "scans_per_sec" in metrics:
        return min(1.0, (metrics["scans_per_sec"] or 0) / 200000.0)
    if "decodes_per_sec" in metrics:
        return min(1.0, (metrics["decodes_per_sec"] or 0) / 1000.0)
    if "megapixels_per_sec" in metrics:
        return min(1.0, (metrics["megapixels_per_sec"] or 0) / 500.0)
    if "diffs_per_sec" in metrics:
        return min(1.0, (metrics["diffs_per_sec"] or 0) / 10000.0)
    if "files_per_sec" in metrics:
        return min(1.0, (metrics["files_per_sec"] or 0) / 50000.0)
    if "compactions_per_sec" in metrics:
        return min(1.0, (metrics["compactions_per_sec"] or 0) / 10000.0)
    if "tokens_processed_per_sec" in metrics:
        return min(1.0, (metrics["tokens_processed_per_sec"] or 0) / 10000000.0)
    if "pages_per_sec" in metrics:
        return min(1.0, (metrics["pages_per_sec"] or 0) / 100000.0)
    if "nodes_per_sec" in metrics:
        return min(1.0, (metrics["nodes_per_sec"] or 0) / 50000000.0)
    if "messages_per_sec" in metrics:
        return min(1.0, (metrics["messages_per_sec"] or 0) / 5000000.0)
    if "tokens_per_sec" in metrics:
        return min(1.0, (metrics["tokens_per_sec"] or 0) / 5000000.0)
    if "lines_per_sec" in metrics:
        return min(1.0, (metrics["lines_per_sec"] or 0) / 500000.0)
    if "parse_throughput_mb_per_sec" in metrics:
        return min(1.0, (metrics["parse_throughput_mb_per_sec"] or 0) / 500.0)
    if "deserialize_ms" in metrics:
        return max(0.0, 1.0 - (metrics["deserialize_ms"] or 0) / 10000.0)
    if "extractions_per_sec" in metrics:
        return min(1.0, (metrics["extractions_per_sec"] or 0) / 500000.0)
    if "trees_per_sec" in metrics:
        return min(1.0, (metrics["trees_per_sec"] or 0) / 100000.0)
    if "walks_per_sec" in metrics:
        return min(1.0, (metrics["walks_per_sec"] or 0) / 200000.0)
    if "attention_ops_per_sec" in metrics:
        return min(1.0, (metrics["attention_ops_per_sec"] or 0) / 50000.0)
    if "write_bandwidth_gb_per_sec" in metrics:
        return min(1.0, (metrics["write_bandwidth_gb_per_sec"] or 0) / 50.0)
    if "routings_per_sec" in metrics:
        return min(1.0, (metrics["routings_per_sec"] or 0) / 1000000.0)
    return max(0.0, 1.0 - wall_ms / 10000.0)


def compute_agentmark_score(results) -> float:
    """Weighted geometric mean of normalized scores (verified only)."""
    log_sum = 0.0
    weight_sum = 0.0
    import math
    for result, verified, _ in results:
        if not verified:
            continue
        w = BENCHMARK_WEIGHTS.get(result.get("benchmark", ""), 0.05)
        s = _normalized_score(result)
        log_sum += w * math.log(s + 1e-6)
        weight_sum += w
    if weight_sum <= 0:
        return 0.0
    return round(math.exp(log_sum / weight_sum) * 100.0, 2)


def report_single(result: dict, verified: bool, errors) -> str:
    """Format a single benchmark result for terminal."""
    name = result.get("benchmark", "?")
    timing = result.get("timing") or {}
    wall = timing.get("median_wall_ms") or timing.get("wall_clock_ms", 0)
    p95 = timing.get("p95_wall_ms")
    status = "PASS" if verified else "FAIL"
    err_str = "; ".join(errors) if errors else ""
    if p95 is not None and timing.get("runs", 1) > 1:
        return f"  {name}: median {wall:.2f} ms, p95 {p95:.2f} ms  [{status}]  {err_str}"
    return f"  {name}: {wall:.2f} ms  [{status}]  {err_str}"


def _sum_benchmark_ms(results) -> float:
    """Sum of each benchmark's reported wall_clock_ms (or median_wall_ms)."""
    total_ms = 0.0
    for result, _verified, _errors in results:
        timing = result.get("timing") or {}
        wall = timing.get("median_wall_ms") or timing.get("wall_clock_ms")
        if wall is not None:
            total_ms += float(wall)
    return total_ms


def report_all(
    results,
    output_json_path=None,
    harness_wall_sec=None,
    profile=None,
):
    """Aggregate results and optionally write JSON. Returns terminal summary."""
    lines = ["AgentMark Results", "=================="]
    machine = collect_machine_info(profile=profile)
    report_data = {
        "timestamp_utc": datetime.utcnow().isoformat() + "Z",
        "machine": machine,
        "benchmarks": [],
        "summary": {"total": 0, "passed": 0, "failed": 0, "agentmark_score": 0.0},
    }
    if profile:
        report_data["config"] = {
            "profile": profile.get("profile", "default"),
            "threads": profile.get("threads", 0),
            "bind": profile.get("bind", "none"),
            "cxx_flags": profile.get("cxx_flags", ""),
            "cmake_build_type": "Release",
        }
    for result, verified, errors in results:
        lines.append(report_single(result, verified, errors))
        bench_name = result.get("benchmark", "")
        entry = {
            "benchmark": bench_name,
            "verified": verified,
            "errors": errors,
            "timing": result.get("timing"),
            "metrics": result.get("metrics"),
        }
        if verified:
            entry["normalized_score"] = round(_normalized_score(result), 6)
            entry["weight"] = BENCHMARK_WEIGHTS.get(bench_name, 0.05)
        report_data["benchmarks"].append(entry)
        report_data["summary"]["total"] += 1
        if verified:
            report_data["summary"]["passed"] += 1
        else:
            report_data["summary"]["failed"] += 1
    report_data["summary"]["agentmark_score"] = compute_agentmark_score(results)
    sum_benchmark_ms = _sum_benchmark_ms(results)
    if harness_wall_sec is not None:
        report_data["summary"]["sum_benchmark_ms"] = round(sum_benchmark_ms, 2)
        report_data["summary"]["harness_wall_sec"] = round(harness_wall_sec, 2)
    lines.append("")
    lines.append(f"Total: {report_data['summary']['passed']}/{report_data['summary']['total']} passed")
    if harness_wall_sec is not None and report_data["summary"]["total"] > 0:
        lines.append(
            f"Sum of benchmark times: {sum_benchmark_ms / 1000:.2f} s  |  "
            f"Harness wall time: {harness_wall_sec:.2f} s (includes process spawn and overhead)"
        )
    lines.append(
        f"AgentMark Score: {report_data['summary']['agentmark_score']}  "
        "(weighted geometric mean of per-benchmark normalized scores 0–100 from metrics or latency)"
    )
    if output_json_path:
        output_json_path.parent.mkdir(parents=True, exist_ok=True)
        output_json_path.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    return "\n".join(lines)


def generate_html_report(report_data: dict, output_path: Path) -> None:
    """Write an HTML dashboard from report_data (as from report_all JSON)."""
    benchmarks = report_data.get("benchmarks", [])
    summary = report_data.get("summary", {})
    machine = report_data.get("machine", {})
    score = summary.get("agentmark_score", 0)
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>AgentMark Results</title>
<style>
body {{ font-family: system-ui,sans-serif; margin: 1rem 2rem; }}
table {{ border-collapse: collapse; }}
th, td {{ border: 1px solid #ccc; padding: 0.4rem 0.8rem; text-align: left; }}
th {{ background: #eee; }}
.pass {{ color: green; }} .fail {{ color: red; }}
h1 {{ margin-top: 0; }}
</style></head><body>
<h1>AgentMark Results</h1>
<p><strong>AgentMark Score:</strong> {score}</p>
<p><strong>Timestamp:</strong> {report_data.get('timestamp_utc', '')}</p>
<p><strong>Machine:</strong> {machine.get('os', '')} {machine.get('machine', '')} | CPU count: {machine.get('cpu_count', '')}</p>
<h2>Benchmarks</h2>
<table>
<tr><th>Benchmark</th><th>Status</th><th>Wall (ms)</th><th>Metrics</th></tr>
"""
    for b in benchmarks:
        status_class = "pass" if b.get("verified") else "fail"
        status = "PASS" if b.get("verified") else "FAIL"
        timing = b.get("timing") or {}
        wall = timing.get("median_wall_ms") or timing.get("wall_clock_ms", 0)
        p95 = timing.get("p95_wall_ms")
        wall_str = f"{wall:.2f}" if p95 is None else f"{wall:.2f} (p95: {p95:.2f})"
        metrics = b.get("metrics") or {}
        metrics_str = ", ".join(f"{k}: {v}" for k, v in list(metrics.items())[:4])
        html += f"<tr><td>{b.get('benchmark', '')}</td><td class=\"{status_class}\">{status}</td><td>{wall_str}</td><td>{metrics_str}</td></tr>\n"
    html += "</table></body></html>\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
