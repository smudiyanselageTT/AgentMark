#!/usr/bin/env python3
"""profile_oc.py — run a command under Node's V8 CPU profiler, capture
wall / user-CPU / sys-CPU / max-RSS, classify success against a regex and
optionally a pytest target, and emit a structured run.json.

Usage (standalone):
    tools/profile_oc.py \
        --scenario P2a --mode live --rep 0 \
        --out-dir runs/P2a/$AGENTMARK_PLATFORM/live/rep-00 \
        --success-pattern '^PONG\\b' \
        --sentinel 'BENCH-P2a-7f9c1b3d' \
        -- openclaw --profile bench-smoke infer model run \
            --model ollama/gemma4:latest --prompt "PING" --max-tokens 5

    # --platform is optional; defaults to $AGENTMARK_PLATFORM (set by
    # verification/tools/_bootstrap.sh) or H-<os>-<arch> if unset.

The harness does not parse scenario semantics — see run_scenario.py for the
dispatcher that assembles canonical commands from scenarios.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import resource
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


SCHEMA_VERSION = "1"


def _default_platform_tag() -> str:
    """Derive a stable, machine-distinguishing platform tag when neither
    $AGENTMARK_PLATFORM nor --platform is set. Format: H-<os>-<arch>.

    Example: `H-linux-x86_64`, `H-macos-arm64`. Kept deliberately ASCII and
    path-safe because it is baked into run-output path segments.
    """
    os_map = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}
    os_short = os_map.get(platform.system(), platform.system().lower() or "unknown")
    arch = platform.machine() or "unknown"
    return f"H-{os_short}-{arch}"


def _default_pytest_bin() -> Path:
    """Resolve a pytest binary, preferring an explicit override, then a
    repo-local venv, then $PATH. Returns the first candidate whose file
    exists, or `Path('pytest')` as a last resort so argparse at least
    produces a Path (the actual existence check happens later).
    """
    env_override = os.environ.get("AGENTMARK_PYTEST")
    if env_override:
        return Path(env_override)
    # <repo>/.venv/bin/pytest — profile_oc.py is at verification/tools/
    here = Path(__file__).resolve()
    repo_root = here.parents[2]
    repo_venv = repo_root / ".venv" / "bin" / "pytest"
    if repo_venv.exists():
        return repo_venv
    # Legacy location — still honored if the machine has one
    legacy = Path("/tmp/agentmark-validate/.venv/bin/pytest")
    if legacy.exists():
        return legacy
    on_path = shutil.which("pytest")
    if on_path:
        return Path(on_path)
    return Path("pytest")


@dataclass
class SuccessSignature:
    pattern: Optional[str] = None
    matched: Optional[bool] = None


@dataclass
class SentinelCheck:
    token: Optional[str] = None
    echoed: Optional[bool] = None


@dataclass
class PytestResult:
    executed: bool = False
    passed: Optional[int] = None
    failed: Optional[int] = None
    errors: Optional[int] = None
    expected: Optional[int] = None
    exit_code: Optional[int] = None
    command: Optional[list[str]] = None


@dataclass
class Artifacts:
    stdout: str = "stdout.log"
    stderr: str = "stderr.log"
    cpuprofiles: list[str] = field(default_factory=list)
    pytest_log: Optional[str] = None
    trace_events: Optional[str] = None


@dataclass
class Environment:
    openclaw_version: str
    node_version: str
    python_version: str
    os: str
    arch: str
    hostname: str
    cpu_count: int


@dataclass
class RunRecord:
    schema_version: str
    scenario: str
    platform: str
    mode: str
    repetition: int
    command: list[str]
    started_at: str
    finished_at: str
    wall_s: float
    user_cpu_s: float
    sys_cpu_s: float
    max_rss_bytes: int
    exit_code: int
    success_signature: SuccessSignature
    sentinel: SentinelCheck
    pytest: PytestResult
    classification: str
    artifacts: Artifacts
    environment: Environment

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


def _detect_openclaw_version() -> str:
    try:
        out = subprocess.check_output(
            ["openclaw", "--version"], text=True, stderr=subprocess.STDOUT, timeout=10
        )
        return out.strip().splitlines()[0]
    except Exception:
        return "unknown"


def _detect_node_version() -> str:
    try:
        out = subprocess.check_output(["node", "--version"], text=True, timeout=5)
        return out.strip()
    except Exception:
        return "unknown"


def _max_rss_to_bytes(rss: int) -> int:
    """resource.getrusage.ru_maxrss is bytes on macOS, kbytes on Linux."""
    if platform.system() == "Darwin":
        return rss
    return rss * 1024


def _parse_pytest_counts(log_text: str) -> tuple[int, int, int]:
    """Return (passed, failed, errors) parsed from the last pytest summary line.

    pytest's terse summary looks like: '8 passed in 0.01s' or
    '2 failed, 6 passed in 0.03s' or '1 error in 0.02s'.
    """
    # scan last few lines for tokens
    passed = failed = errors = 0
    tail = "\n".join(log_text.strip().splitlines()[-10:])
    m = re.search(r"(\d+)\s+passed", tail)
    if m:
        passed = int(m.group(1))
    m = re.search(r"(\d+)\s+failed", tail)
    if m:
        failed = int(m.group(1))
    m = re.search(r"(\d+)\s+error", tail)
    if m:
        errors = int(m.group(1))
    return passed, failed, errors


def _classify(
    exit_code: int,
    success_pattern: Optional[str],
    sig_matched: Optional[bool],
    expected_pass: Optional[int],
    pytest_result: PytestResult,
) -> str:
    """Map a completed run to a classification label:

    error          — process exited non-zero
    drift          — exit 0 but success signature did not match
    valid+solved   — success + pytest matches expected_pass_count
    valid+unsolved — success signature matched but pytest did not solve it
    valid          — success signature matched (no pytest target)
    """
    if exit_code != 0:
        return "error"
    if success_pattern is not None and sig_matched is False:
        return "drift"
    if expected_pass is not None:
        if (
            pytest_result.executed
            and pytest_result.passed is not None
            and pytest_result.passed == expected_pass
            and (pytest_result.failed or 0) == 0
            and (pytest_result.errors or 0) == 0
        ):
            return "valid+solved"
        return "valid+unsolved"
    return "valid"


def run_pytest_if_requested(
    workspace_dir: Optional[Path],
    expected_pass: Optional[int],
    pytest_bin: Path,
    log_path: Path,
) -> PytestResult:
    """If a workspace + expected count is provided, run pytest on the workspace
    and return a structured result. Otherwise return PytestResult(executed=False)."""
    result = PytestResult()
    if not (workspace_dir and expected_pass is not None):
        return result
    test_file = workspace_dir / "test_solution.py"
    if not test_file.is_file():
        return result
    if not pytest_bin.is_file():
        return result

    cmd = [str(pytest_bin), "test_solution.py", "-q", "--tb=no"]
    result.command = cmd
    result.executed = True
    result.expected = expected_pass

    completed = subprocess.run(
        cmd,
        cwd=workspace_dir,
        capture_output=True,
        text=True,
        timeout=600,
    )
    log_path.write_text((completed.stdout or "") + (completed.stderr or ""))
    result.exit_code = completed.returncode
    passed, failed, errors = _parse_pytest_counts(log_path.read_text())
    result.passed = passed
    result.failed = failed
    result.errors = errors
    return result


def profile_command(
    cmd: list[str],
    out_dir: Path,
    scenario: str,
    platform_name: str,
    mode: str,
    repetition: int,
    success_pattern: Optional[str],
    sentinel: Optional[str],
    workspace_dir: Optional[Path],
    expected_pass: Optional[int],
    pytest_bin: Path,
    cpu_prof_interval_us: int,
    extra_env: Optional[dict[str, str]] = None,
    timeout_s: Optional[float] = None,
    enable_trace_events: bool = False,
) -> RunRecord:
    """Run `cmd` with V8 CPU profiling, capture everything, emit RunRecord."""
    out_dir.mkdir(parents=True, exist_ok=True)
    profiles_dir = out_dir / "profiles"
    profiles_dir.mkdir(exist_ok=True)

    stdout_path = out_dir / "stdout.log"
    stderr_path = out_dir / "stderr.log"
    trace_path = out_dir / "trace.json" if enable_trace_events else None
    pytest_log_path = out_dir / "pytest.log"

    # Build NODE_OPTIONS: prepend our flags to any user-provided ones.
    node_opts = [
        "--cpu-prof",
        f"--cpu-prof-dir={profiles_dir.resolve()}",
        f"--cpu-prof-interval={cpu_prof_interval_us}",
    ]
    if enable_trace_events:
        node_opts += [
            "--trace-events-enabled",
            "--trace-event-categories=v8,node,node.async_hooks,node.perf",
        ]
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    existing = env.get("NODE_OPTIONS", "")
    env["NODE_OPTIONS"] = " ".join(node_opts + ([existing] if existing else []))

    # If trace events are enabled, they land in the CWD by default as
    # `node_trace.<pid>.<seq>.log` (V8 native). We run with cwd=out_dir so
    # they stay with the run artifacts.
    run_cwd = out_dir

    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    wall_start = time.perf_counter()

    with stdout_path.open("w") as so, stderr_path.open("w") as se:
        try:
            completed = subprocess.run(
                cmd,
                stdout=so,
                stderr=se,
                cwd=run_cwd,
                env=env,
                timeout=timeout_s,
                check=False,
            )
            exit_code = completed.returncode
        except subprocess.TimeoutExpired:
            se.write(f"\n[profile_oc] TIMEOUT after {timeout_s}s\n")
            exit_code = 124

    wall_s = time.perf_counter() - wall_start
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    user_cpu_s = r1.ru_utime - r0.ru_utime
    sys_cpu_s = r1.ru_stime - r0.ru_stime
    max_rss_bytes = _max_rss_to_bytes(r1.ru_maxrss)

    # Success-signature check (regex, multiline).
    sig = SuccessSignature(pattern=success_pattern)
    if success_pattern is not None:
        stdout_text = stdout_path.read_text(errors="replace")
        sig.matched = bool(re.search(success_pattern, stdout_text, re.MULTILINE))

    # Sentinel echo check (substring).
    sen = SentinelCheck(token=sentinel)
    if sentinel is not None:
        stdout_text = stdout_path.read_text(errors="replace")
        sen.echoed = sentinel in stdout_text

    # Optional pytest gate.
    pyt = run_pytest_if_requested(
        workspace_dir=workspace_dir,
        expected_pass=expected_pass,
        pytest_bin=pytest_bin,
        log_path=pytest_log_path,
    )

    # Enumerate the profile files produced.
    cpuprofiles = sorted(p.name for p in profiles_dir.glob("*.cpuprofile"))
    trace_rel = None
    if enable_trace_events:
        traces = sorted(p.name for p in out_dir.glob("node_trace.*.log"))
        if traces:
            trace_rel = traces[0]

    artifacts = Artifacts(
        stdout="stdout.log",
        stderr="stderr.log",
        cpuprofiles=cpuprofiles,
        pytest_log="pytest.log" if pyt.executed else None,
        trace_events=trace_rel,
    )

    env_info = Environment(
        openclaw_version=_detect_openclaw_version(),
        node_version=_detect_node_version(),
        python_version=platform.python_version(),
        os=f"{platform.system()} {platform.release()}",
        arch=platform.machine(),
        hostname=socket.gethostname(),
        cpu_count=os.cpu_count() or -1,
    )

    classification = _classify(
        exit_code=exit_code,
        success_pattern=success_pattern,
        sig_matched=sig.matched,
        expected_pass=expected_pass,
        pytest_result=pyt,
    )

    record = RunRecord(
        schema_version=SCHEMA_VERSION,
        scenario=scenario,
        platform=platform_name,
        mode=mode,
        repetition=repetition,
        command=cmd,
        started_at=started_at,
        finished_at=finished_at,
        wall_s=round(wall_s, 4),
        user_cpu_s=round(user_cpu_s, 4),
        sys_cpu_s=round(sys_cpu_s, 4),
        max_rss_bytes=max_rss_bytes,
        exit_code=exit_code,
        success_signature=sig,
        sentinel=sen,
        pytest=pyt,
        classification=classification,
        artifacts=artifacts,
        environment=env_info,
    )

    (out_dir / "run.json").write_text(
        json.dumps(record.to_dict(), indent=2, sort_keys=False)
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a command under Node cpu-prof and emit run.json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--scenario", required=True)
    # --platform is a free-form identifier baked into run-output paths. The
    # original campaign used "H-NAT" / "H-QEMU", but that locks the tool to
    # one environment; any other box reproducing the harness gets a
    # meaningless label. Default to $AGENTMARK_PLATFORM (set by _bootstrap.sh)
    # falling back to a derived host tag so new machines work out of the box.
    parser.add_argument(
        "--platform",
        default=os.environ.get("AGENTMARK_PLATFORM") or _default_platform_tag(),
        help="Platform identifier for run output paths "
             "(default: $AGENTMARK_PLATFORM or H-<os>-<arch>)",
    )
    parser.add_argument("--mode", required=True, choices=["live", "mock", "none"])
    parser.add_argument("--rep", type=int, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--success-pattern", default=None)
    parser.add_argument("--sentinel", default=None)
    parser.add_argument("--workspace-dir", type=Path, default=None)
    parser.add_argument("--expected-pass-count", type=int, default=None)
    parser.add_argument(
        "--pytest-bin",
        type=Path,
        default=_default_pytest_bin(),
        help="pytest binary to use (default: $AGENTMARK_PYTEST, "
             "then <repo>/.venv/bin/pytest, then `pytest` on PATH)",
    )
    parser.add_argument("--cpu-prof-interval", type=int, default=500,
                        help="V8 CPU profile sampling interval in µs (default 500)")
    parser.add_argument("--timeout", type=float, default=None,
                        help="kill the child after this many seconds (default: none)")
    parser.add_argument("--enable-trace-events", action="store_true",
                        help="also collect Node trace events (large, on-demand)")
    parser.add_argument("--env", action="append", default=[],
                        metavar="K=V",
                        help="extra environment variable; may be repeated")
    parser.add_argument("cmd", nargs=argparse.REMAINDER,
                        help="-- then the command to run")
    args = parser.parse_args()

    if not args.cmd or args.cmd[0] != "--":
        print("error: expected `-- <command> [args...]` after options", file=sys.stderr)
        return 2
    cmd = args.cmd[1:]
    if not cmd:
        print("error: empty command after --", file=sys.stderr)
        return 2

    extra_env: dict[str, str] = {}
    for kv in args.env:
        if "=" not in kv:
            print(f"error: bad --env {kv!r} (expected K=V)", file=sys.stderr)
            return 2
        k, v = kv.split("=", 1)
        extra_env[k] = v

    record = profile_command(
        cmd=cmd,
        out_dir=args.out_dir.resolve(),
        scenario=args.scenario,
        platform_name=args.platform,
        mode=args.mode,
        repetition=args.rep,
        success_pattern=args.success_pattern,
        sentinel=args.sentinel,
        workspace_dir=args.workspace_dir.resolve() if args.workspace_dir else None,
        expected_pass=args.expected_pass_count,
        pytest_bin=args.pytest_bin,
        cpu_prof_interval_us=args.cpu_prof_interval,
        extra_env=extra_env,
        timeout_s=args.timeout,
        enable_trace_events=args.enable_trace_events,
    )

    print(
        f"[profile_oc] scenario={record.scenario} rep={record.repetition} "
        f"wall={record.wall_s}s user={record.user_cpu_s}s "
        f"rss={record.max_rss_bytes // (1024*1024)}MB "
        f"class={record.classification} profiles={len(record.artifacts.cpuprofiles)}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
