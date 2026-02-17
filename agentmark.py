#!/usr/bin/env python3
"""AgentMark harness: compile, run, verify, and report CPU benchmark results."""
import argparse
import sys
from pathlib import Path

from harness.config import ROOT, BUILD_DIR, BENCHMARKS, DATA_DIR, golden_path
from harness.compiler import build, get_executable_path
from harness.runner import run_benchmark
from harness.verifier import verify_output, parse_result_line, get_wall_ms
from harness.reporter import report_all, _median, _p95
from harness.integrity import verify as verify_integrity, seal as seal_manifest, compute_manifest
from harness.machine_info import collect as collect_machine_info


def cmd_build(args):
    ok = build(
        build_dir=Path(args.build_dir) if args.build_dir else BUILD_DIR,
        config=args.config,
    )
    return 0 if ok else 1


def cmd_seal(args):
    seal_manifest()
    print("Source manifest written to manifests/source_sha256.json")
    return 0


def cmd_verify_integrity(args):
    ok, errors = verify_integrity()
    if ok:
        print("Source integrity OK.")
        return 0
    for e in errors:
        print(e)
    return 1


def cmd_run(args):
    build_dir = Path(args.build_dir) if args.build_dir else BUILD_DIR
    skip_integrity = getattr(args, "skip_integrity", False)
    if not skip_integrity:
        ok, errs = verify_integrity()
        if not ok:
            print("Source integrity check failed. Run 'seal' or use --skip-integrity.")
            for e in errs:
                print("  ", e)
            return 1
    warmup = getattr(args, "warmup", 0)
    runs = getattr(args, "runs", 1)
    results = []
    for tier, names in BENCHMARKS.items():
        for name in names:
            exe = get_executable_path(build_dir, tier, name)
            if not exe.exists():
                print(f"Skip (not built): {name}")
                continue
            # Warmup runs (discard output)
            for _ in range(warmup):
                run_benchmark(exe, timeout_seconds=args.timeout, cwd=ROOT)
            # Timed runs
            wall_times_ms = []
            last_stdout = ""
            last_result = None
            last_stderr = ""
            for _ in range(runs):
                success, stdout, stderr, _ = run_benchmark(
                    exe, timeout_seconds=args.timeout, cwd=ROOT
                )
                last_stdout = stdout
                last_stderr = stderr or ""
                last_result = parse_result_line(stdout)
                if not last_result:
                    break
                w = get_wall_ms(last_result)
                if w is not None:
                    wall_times_ms.append(float(w))
            if not last_result:
                results.append(({"benchmark": name, "timing": {}, "metrics": {}}, False, ["No valid JSON output"]))
                if last_stderr:
                    print(last_stderr, file=sys.stderr)
                continue
            # Build timing with median/p95 when multiple runs
            timing = dict(last_result.get("timing") or {})
            if len(wall_times_ms) >= 1:
                timing["median_wall_ms"] = _median(wall_times_ms)
                timing["wall_clock_ms"] = timing["median_wall_ms"]  # backward compat
                timing["runs"] = len(wall_times_ms)
                if len(wall_times_ms) > 1:
                    timing["p95_wall_ms"] = _p95(wall_times_ms)
                    timing["wall_times_ms"] = wall_times_ms
            last_result["timing"] = timing
            bench_id = name.replace("bench_", "")
            gold = golden_path(tier, bench_id)
            verified, verr = verify_output(last_stdout, gold)
            if not verified and gold.exists():
                results.append((last_result, False, verr))
            elif not gold.exists():
                results.append((last_result, True, []))
            else:
                results.append((last_result, verified, verr))
    report = report_all(results, output_json_path=Path(args.report) if args.report else None)
    print(report)
    return 0 if all(r[1] for r in results) else 1


def cmd_verify(args):
    """Verify only: run and check against golden (no build)."""
    build_dir = Path(args.build_dir) if args.build_dir else BUILD_DIR
    ok, errs = verify_integrity()
    if not ok and not getattr(args, "skip_integrity", False):
        print("Source integrity check failed.")
        for e in errs:
            print("  ", e)
        return 1
    results = []
    for tier, names in BENCHMARKS.items():
        for name in names:
            exe = get_executable_path(build_dir, tier, name)
            if not exe.exists():
                continue
            success, stdout, stderr, _ = run_benchmark(
                exe, timeout_seconds=args.timeout, cwd=ROOT
            )
            result = parse_result_line(stdout)
            if not result:
                results.append(({"benchmark": name}, False, ["No valid JSON"]))
                continue
            bench_id = name.replace("bench_", "")
            gold = golden_path(tier, bench_id)
            verified, verr = verify_output(stdout, gold)
            results.append((result, verified, verr))
    report = report_all(results)
    print(report)
    return 0 if all(r[1] for r in results) else 1


def cmd_report(args):
    """Load existing result JSON and print report; optionally generate HTML."""
    from harness.reporter import report_all, generate_html_report
    import json
    p = Path(args.input)
    if not p.exists():
        print("File not found:", p)
        return 1
    data = json.loads(p.read_text(encoding="utf-8"))
    results = []
    for b in data.get("benchmarks", []):
        r = {"benchmark": b.get("benchmark"), "timing": b.get("timing", {}), "metrics": b.get("metrics", {})}
        results.append((r, b.get("verified", False), b.get("errors", [])))
    print(report_all(results))
    if getattr(args, "html", None):
        out_html = Path(args.html)
        generate_html_report(data, out_html)
        print(f"HTML report written to {out_html}")
    return 0


def cmd_publish(args):
    """Package result JSON + machine info + source manifest into a directory/archive."""
    import zipfile
    result_path = Path(args.result) if args.result else BUILD_DIR / "results.json"
    out_path = Path(args.output) if args.output else ROOT / "agentmark_publish"
    if not result_path.exists():
        print(f"Result file not found: {result_path}")
        return 1
    out_path.mkdir(parents=True, exist_ok=True)
    import shutil
    import json
    shutil.copy(result_path, out_path / "results.json")
    machine = collect_machine_info()
    (out_path / "machine_info.json").write_text(json.dumps(machine, indent=2), encoding="utf-8")
    manifest = compute_manifest()
    (out_path / "source_sha256.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if args.output and args.output.endswith(".zip"):
        zip_path = Path(args.output)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in out_path.iterdir():
                zf.write(f, f.name)
        print(f"Published archive: {zip_path}")
    else:
        print(f"Published to directory: {out_path}")
    return 0


def cmd_run_all(args):
    """Build, then run, verify, and report (with optional integrity check)."""
    args.skip_integrity = getattr(args, "skip_integrity", False)
    if cmd_build(args) != 0:
        return 1
    return cmd_run(args)


def main():
    parser = argparse.ArgumentParser(prog="agentmark", description="AgentMark benchmark harness")
    sub = parser.add_subparsers(dest="command", required=True)
    # build
    p_build = sub.add_parser("build", help="Configure and build benchmarks")
    p_build.add_argument("--build-dir", default="", help="Build directory")
    p_build.add_argument("--config", default="Release", choices=("Debug", "Release", "RelWithDebInfo"))
    p_build.set_defaults(func=cmd_build)
    # seal
    p_seal = sub.add_parser("seal", help="Write source SHA-256 manifest")
    p_seal.set_defaults(func=cmd_seal)
    # verify-integrity
    p_int = sub.add_parser("verify-integrity", help="Verify source tree against manifest")
    p_int.set_defaults(func=cmd_verify_integrity)
    # run
    p_run = sub.add_parser("run", help="Run benchmarks and verify against golden")
    p_run.add_argument("--build-dir", default="")
    p_run.add_argument("--timeout", type=int, default=300)
    p_run.add_argument("--report", default="", help="Write results JSON to path")
    p_run.add_argument("--skip-integrity", action="store_true", help="Skip source integrity check")
    p_run.add_argument("--runs", type=int, default=1, help="Number of timed runs per benchmark (median/p95 reported)")
    p_run.add_argument("--warmup", type=int, default=0, help="Number of warmup runs per benchmark before timed runs")
    p_run.set_defaults(func=cmd_run)
    # verify
    p_verify = sub.add_parser("verify", help="Run benchmarks and verify (no build)")
    p_verify.add_argument("--build-dir", default="")
    p_verify.add_argument("--timeout", type=int, default=300)
    p_verify.add_argument("--skip-integrity", action="store_true")
    p_verify.set_defaults(func=cmd_verify)
    # report
    p_report = sub.add_parser("report", help="Print report from result JSON")
    p_report.add_argument("input", help="Path to result JSON")
    p_report.add_argument("--html", default="", help="Also write HTML report to path")
    p_report.set_defaults(func=cmd_report)
    # run-all
    p_all = sub.add_parser("run-all", help="Build, run, verify, and report")
    p_all.add_argument("--build-dir", default="")
    p_all.add_argument("--config", default="Release")
    p_all.add_argument("--timeout", type=int, default=300)
    p_all.add_argument("--report", default="")
    p_all.add_argument("--skip-integrity", action="store_true")
    p_all.add_argument("--runs", type=int, default=1)
    p_all.add_argument("--warmup", type=int, default=0)
    p_all.set_defaults(func=cmd_run_all)

    # publish
    p_pub = sub.add_parser("publish", help="Package results + machine info + source SHA for upload")
    p_pub.add_argument("--result", default="", help="Path to result JSON (from run --report)")
    p_pub.add_argument("--output", default="", help="Output archive path")
    p_pub.set_defaults(func=cmd_publish)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
