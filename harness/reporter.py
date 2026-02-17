"""Results dashboard, composite score, and HTML report."""
import json
from pathlib import Path
from datetime import datetime

from .config import ROOT
from .machine_info import collect as collect_machine_info


def _median(values: list[float]) -> float:
    """Return median of a list of floats. Returns 0 if empty."""
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    return (s[(n - 1) // 2] + s[n // 2]) / 2.0


def _p95(values: list[float]) -> float:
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
    "e2e.research_assistant": 0.02,
    "e2e.autonomous_coder": 0.02,
    "e2e.edge_voice_agent": 0.02,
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
    if "gflops" in metrics:
        return min(1.0, (metrics["gflops"] or 0) / 10.0)
    return max(0.0, 1.0 - wall_ms / 10000.0)


def compute_agentmark_score(results: list[tuple[dict, bool, list[str]]]) -> float:
    """Weighted geometric mean of normalized scores (verified only)."""
    scores = []
    for result, verified, _ in results:
        if not verified:
            continue
        w = BENCHMARK_WEIGHTS.get(result.get("benchmark", ""), 0.05)
        s = _normalized_score(result)
        scores.append((s + 1e-6) ** w)
    if not scores:
        return 0.0
    product = 1.0
    for x in scores:
        product *= x
    return round(product * 100.0, 2)


def report_single(result: dict, verified: bool, errors: list[str]) -> str:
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


def report_all(
    results: list[tuple[dict, bool, list[str]]],
    output_json_path: Path | None = None,
) -> str:
    """Aggregate results and optionally write JSON. Returns terminal summary."""
    lines = ["AgentMark Results", "=================="]
    report_data = {
        "timestamp_utc": datetime.utcnow().isoformat() + "Z",
        "machine": collect_machine_info(),
        "benchmarks": [],
        "summary": {"total": 0, "passed": 0, "failed": 0, "agentmark_score": 0.0},
    }
    for result, verified, errors in results:
        lines.append(report_single(result, verified, errors))
        report_data["benchmarks"].append({
            "benchmark": result.get("benchmark"),
            "verified": verified,
            "errors": errors,
            "timing": result.get("timing"),
            "metrics": result.get("metrics"),
        })
        report_data["summary"]["total"] += 1
        if verified:
            report_data["summary"]["passed"] += 1
        else:
            report_data["summary"]["failed"] += 1
    report_data["summary"]["agentmark_score"] = compute_agentmark_score(results)
    lines.append("")
    lines.append(f"Total: {report_data['summary']['passed']}/{report_data['summary']['total']} passed")
    lines.append(f"AgentMark Score: {report_data['summary']['agentmark_score']}")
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
