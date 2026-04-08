#!/usr/bin/env python3
"""AgentMark harness: compile, run, verify, and report CPU benchmark results."""
import argparse
import sys
import time
from pathlib import Path
from typing import Optional

from harness.config import ROOT, BUILD_DIR, BENCHMARKS, DATA_DIR, golden_path
from harness.compiler import build, get_executable_path
from harness.runner import run_benchmark
from harness.verifier import verify_output, parse_result_line, get_wall_ms
from harness.reporter import report_all, _median, _p95
from harness.integrity import verify as verify_integrity, seal as seal_manifest, compute_manifest
from harness.machine_info import collect as collect_machine_info


def _resolve_profile(args) -> Optional[dict]:
    """Build a resolved profile dict from config file + CLI overrides."""
    profile_name = getattr(args, "profile", None)
    cli_threads = getattr(args, "threads", None)
    cli_bind = getattr(args, "bind", None)
    cli_cxx_flags = getattr(args, "cxx_flags", None)
    cfg_path = getattr(args, "config_file", None)

    if not any([profile_name, cli_threads is not None, cli_bind, cli_cxx_flags, cfg_path]):
        return None

    from harness.config_file import load_config, resolve_profile
    cfg = load_config(Path(cfg_path) if cfg_path else None)
    return resolve_profile(
        cfg,
        profile_name=profile_name,
        cli_threads=cli_threads,
        cli_bind=cli_bind,
        cli_cxx_flags=cli_cxx_flags,
    )


def _run_threads(args) -> Optional[int]:
    profile = _resolve_profile(args)
    if profile:
        return profile.get("threads") or None
    return getattr(args, "threads", None)


def _run_bind(args) -> Optional[str]:
    profile = _resolve_profile(args)
    if profile:
        b = profile.get("bind", "none")
        return b if b != "none" else None
    b = getattr(args, "bind", None)
    return b if b and b != "none" else None


def _add_runtime_args(parser: argparse.ArgumentParser) -> None:
    """Add --size, --threads, --bind, --profile, --cxx-flags, --config-file, --min-duration to a parser."""
    parser.add_argument("--size", default=None, choices=("test", "ref"),
                        help="Workload size: test (seconds, CI) or ref (minutes, production)")
    parser.add_argument("--min-duration", type=int, default=None, dest="min_duration",
                        help="Minimum seconds each benchmark must run (0=use default iterations)")
    parser.add_argument("--threads", type=int, default=None,
                        help="Max threads for benchmarks (0=auto, 1=single-thread)")
    parser.add_argument("--bind", default=None,
                        choices=("none", "sequential", "numa"),
                        help="CPU affinity policy (none|sequential|numa)")
    parser.add_argument("--profile", default=None,
                        help="Config profile to use (base|peak|hardware.single_thread|...)")
    parser.add_argument("--cxx-flags", default=None, dest="cxx_flags",
                        help="Override C++ compiler flags (e.g. \"-O3 -march=znver4\")")
    parser.add_argument("--config-file", default=None, dest="config_file",
                        help="Path to agentmark.cfg config file")


def cmd_build(args):
    profile = _resolve_profile(args)
    ok = build(
        build_dir=Path(args.build_dir) if args.build_dir else BUILD_DIR,
        config=args.config,
        profile=profile,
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

    profile = _resolve_profile(args)
    warmup = getattr(args, "warmup", 0)
    runs = getattr(args, "runs", 1)
    if profile:
        warmup = warmup or profile.get("warmup", 0)
        runs = runs if runs > 1 else profile.get("runs", 1)

    run_threads = None
    run_bind = None
    if profile:
        t = profile.get("threads", 0)
        if t > 0:
            run_threads = t
        b = profile.get("bind", "none")
        if b != "none":
            run_bind = b
    if getattr(args, "threads", None) is not None:
        run_threads = args.threads if args.threads > 0 else None
    if getattr(args, "bind", None) and args.bind != "none":
        run_bind = args.bind

    run_min_duration = getattr(args, "min_duration", None)
    run_size = getattr(args, "size", None) or "test"

    pname = profile.get("profile", "default") if profile else "default"
    thread_str = str(run_threads) if run_threads else "auto"
    bind_str = run_bind or "none"
    dur_str = f"{run_min_duration}s" if run_min_duration else "default"
    print(f"Profile: {pname} | size: {run_size} | threads: {thread_str} | bind: {bind_str} | min-duration: {dur_str}")

    results = []
    harness_start = time.perf_counter()
    for tier, names in BENCHMARKS.items():
        for name in names:
            exe = get_executable_path(build_dir, tier, name)
            if not exe.exists():
                print(f"Skip (not built): {name}")
                continue
            for _ in range(warmup):
                run_benchmark(exe, timeout_seconds=args.timeout, cwd=ROOT,
                              threads=run_threads, bind=run_bind,
                              min_duration=run_min_duration, size=run_size)
            wall_times_ms = []
            last_stdout = ""
            last_result = None
            last_stderr = ""
            for _ in range(runs):
                success, stdout, stderr, _ = run_benchmark(
                    exe, timeout_seconds=args.timeout, cwd=ROOT,
                    threads=run_threads, bind=run_bind,
                    min_duration=run_min_duration, size=run_size,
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
            timing = dict(last_result.get("timing") or {})
            if len(wall_times_ms) >= 1:
                timing["median_wall_ms"] = _median(wall_times_ms)
                timing["wall_clock_ms"] = timing["median_wall_ms"]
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
    harness_wall_sec = time.perf_counter() - harness_start
    report = report_all(
        results,
        output_json_path=Path(args.report) if args.report else None,
        harness_wall_sec=harness_wall_sec,
        profile=profile,
    )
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


def cmd_gen_data(args):
    """Generate benchmark input data for the specified size."""
    import subprocess as sp
    size = getattr(args, "size", "test") or "test"
    gen_dir = ROOT / "data" / "generators"
    generators = sorted(gen_dir.glob("gen_*.py"))
    if not generators:
        print("No generators found.")
        return 1
    failed = 0
    for gen in generators:
        print(f"Running {gen.name} --size {size} ...")
        rc = sp.run([sys.executable, str(gen), "--size", size], cwd=str(ROOT)).returncode
        if rc != 0:
            print(f"  FAILED (exit {rc})")
            failed += 1
    print(f"Done. {len(generators) - failed}/{len(generators)} generators succeeded.")
    return 1 if failed else 0


def cmd_run_all(args):
    """Build, then run, verify, and report (with optional integrity check)."""
    args.skip_integrity = getattr(args, "skip_integrity", False)
    if cmd_build(args) != 0:
        return 1
    return cmd_run(args)


def _compare_results(baseline_path: Path, current_path: Path, threshold: float) -> tuple:
    """Compare current results to baseline. Returns (ok, messages)."""
    import json
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    current = json.loads(current_path.read_text(encoding="utf-8"))
    by_name = {}
    for b in baseline.get("benchmarks", []):
        name = b.get("benchmark")
        if name:
            timing = b.get("timing") or {}
            wall = timing.get("median_wall_ms") or timing.get("wall_clock_ms")
            if wall is not None:
                by_name[name] = {"baseline_ms": float(wall)}
    messages = []
    regressed = False
    for b in current.get("benchmarks", []):
        name = b.get("benchmark")
        if not name:
            continue
        timing = b.get("timing") or {}
        wall = timing.get("median_wall_ms") or timing.get("wall_clock_ms")
        if wall is None:
            continue
        current_ms = float(wall)
        if name not in by_name:
            messages.append(f"  {name}: no baseline (current {current_ms:.2f} ms)")
            continue
        base_ms = by_name[name]["baseline_ms"]
        if base_ms <= 0:
            continue
        ratio = current_ms / base_ms
        pct = (ratio - 1.0) * 100.0
        if ratio > 1.0 + threshold:
            regressed = True
            messages.append(f"  {name}: REGRESSION {current_ms:.2f} ms vs {base_ms:.2f} ms ({pct:+.1f}%)")
        else:
            messages.append(f"  {name}: {current_ms:.2f} ms vs {base_ms:.2f} ms ({pct:+.1f}%)")
    return not regressed, messages


def cmd_compare(args):
    """Compare current result JSON to a baseline; exit non-zero if regression exceeds threshold."""
    baseline_path = Path(args.baseline)
    current_path = Path(args.current)
    threshold = float(args.threshold)
    if not baseline_path.exists():
        print(f"Baseline file not found: {baseline_path}")
        return 1
    if not current_path.exists():
        print(f"Current result file not found: {current_path}")
        return 1
    ok, messages = _compare_results(baseline_path, current_path, threshold)
    print("Comparison (current vs baseline):")
    for m in messages:
        print(m)
    if not ok:
        print(f"\nRegression(s) exceed threshold {threshold * 100:.0f}%.")
        return 1
    print("\nNo regression.")
    return 0


def cmd_update_golden(args):
    """Run each benchmark once and write current verification output to golden files."""
    build_dir = Path(args.build_dir) if args.build_dir else BUILD_DIR
    skip_integrity = getattr(args, "skip_integrity", False)
    if not skip_integrity:
        ok, errs = verify_integrity()
        if not ok:
            print("Source integrity check failed. Run 'seal' or use --skip-integrity.")
            for e in errs:
                print("  ", e)
            return 1
    import json
    updated = 0
    for tier, names in BENCHMARKS.items():
        for name in names:
            exe = get_executable_path(build_dir, tier, name)
            if not exe.exists():
                print(f"Skip (not built): {name}")
                continue
            success, stdout, stderr, _ = run_benchmark(
                exe, timeout_seconds=args.timeout, cwd=ROOT
            )
            result = parse_result_line(stdout)
            if not result:
                print(f"Skip (no JSON): {name}")
                if stderr:
                    print(stderr, file=sys.stderr)
                continue
            bench_id = name.replace("bench_", "")
            gold_path = golden_path(tier, bench_id)
            verification = result.get("verification")
            if not verification:
                print(f"Skip (no verification): {name}")
                continue
            gold_path.parent.mkdir(parents=True, exist_ok=True)
            gold_data = {
                "benchmark": result.get("benchmark", f"{tier}.{bench_id}"),
                "version": result.get("version", "1.0.0"),
                "verification": verification,
            }
            gold_path.write_text(json.dumps(gold_data, indent=2), encoding="utf-8")
            print(f"Updated: {gold_path}")
            updated += 1
    print(f"Updated {updated} golden file(s). Commit the changes if intentional.")
    return 0


def main():
    parser = argparse.ArgumentParser(prog="agentmark", description="AgentMark benchmark harness")
    sub = parser.add_subparsers(dest="command", required=True)

    # build
    p_build = sub.add_parser("build", help="Configure and build benchmarks")
    p_build.add_argument("--build-dir", default="", help="Build directory")
    p_build.add_argument("--config", default="Release", choices=("Debug", "Release", "RelWithDebInfo"))
    _add_runtime_args(p_build)
    p_build.set_defaults(func=cmd_build)

    # seal
    p_seal = sub.add_parser("seal", help="Write source SHA-256 manifest")
    p_seal.set_defaults(func=cmd_seal)

    # gen-data
    p_gen = sub.add_parser("gen-data", help="Generate benchmark input data")
    p_gen.add_argument("--size", default="test", choices=("test", "ref"),
                       help="Data size: test (small, CI) or ref (large, production)")
    p_gen.set_defaults(func=cmd_gen_data)

    # verify-integrity
    p_int = sub.add_parser("verify-integrity", help="Verify source tree against manifest")
    p_int.set_defaults(func=cmd_verify_integrity)

    # run
    p_run = sub.add_parser("run", help="Run benchmarks and verify against golden")
    p_run.add_argument("--build-dir", default="")
    p_run.add_argument("--timeout", type=int, default=300)
    p_run.add_argument("--report", default="", help="Write results JSON to path")
    p_run.add_argument("--skip-integrity", action="store_true", help="Skip source integrity check")
    p_run.add_argument("--runs", type=int, default=1, help="Number of timed runs per benchmark")
    p_run.add_argument("--warmup", type=int, default=0, help="Number of warmup runs before timed runs")
    _add_runtime_args(p_run)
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
    _add_runtime_args(p_all)
    p_all.set_defaults(func=cmd_run_all)

    # compare
    p_compare = sub.add_parser("compare", help="Compare current results to baseline")
    p_compare.add_argument("--baseline", required=True)
    p_compare.add_argument("--current", required=True)
    p_compare.add_argument("--threshold", type=float, default=0.10)
    p_compare.set_defaults(func=cmd_compare)

    # update-golden
    p_golden = sub.add_parser("update-golden", help="Run benchmarks and write verification to golden files")
    p_golden.add_argument("--build-dir", default="")
    p_golden.add_argument("--timeout", type=int, default=300)
    p_golden.add_argument("--skip-integrity", action="store_true")
    p_golden.set_defaults(func=cmd_update_golden)

    # publish
    p_pub = sub.add_parser("publish", help="Package results + machine info + source SHA")
    p_pub.add_argument("--result", default="")
    p_pub.add_argument("--output", default="")
    p_pub.set_defaults(func=cmd_publish)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
