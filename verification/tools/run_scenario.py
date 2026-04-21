#!/usr/bin/env python3
"""run_scenario.py — dispatch a named scenario to profile_oc.py.

Knows the canonical command, success signature, sentinel, and (for W1-algo)
the workspace fixture. Implements a subset of the full scenario catalogue
today — more scenarios are added as the fixtures they depend on land.

Usage:
    tools/run_scenario.py <scenario-id> \
        --platform H-NAT --mode live --rep 0 \
        --out-root runs/

Scenarios implemented:
    P1, P2a, P2b
    W1-lite    (profile-reuse amortization pilot; wipes only at rep-0; all
                reps share one profile so reps 1..N measure the cost of a
                warm profile — jiti file caches, package-json caches, OS
                page cache all survive across reps. Uses `infer model run`
                rather than `agent` to isolate bootstrap cost from agent
                model-routing / failover path.)
    W1-algo-easy-01 … W1-algo-hard-09 (require fixtures/leetcode/)
    B1, B2, B3  (backend track — require llama-server + model path via env)

Unimplemented scenarios print a helpful error with the blocking dependency.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


REPO_ROOT = Path(__file__).resolve().parent.parent   # verification/
FIXTURES = REPO_ROOT / "fixtures"
LEETCODE_DIR = FIXTURES / "leetcode"
TOOLS_DIR = REPO_ROOT / "tools"


@dataclass
class ScenarioPlan:
    scenario_id: str
    command: list[str]
    success_pattern: Optional[str] = None
    sentinel: Optional[str] = None
    workspace_dir: Optional[Path] = None         # for W1-algo pytest gate
    expected_pass_count: Optional[int] = None
    cpu_prof_interval: int = 500
    timeout_s: Optional[float] = None
    notes: str = ""
    pre_hook: Optional[Callable[[Path], None]] = None


# ---------- primitives ---------------------------------------------------

DEFAULT_AUTH_STORE = Path.home() / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"


def _wipe_bench_profile(profile: str) -> None:
    """Nuke both the bench-* openclaw-home dir and its workspace sibling, then
    seed the fresh agentDir with auth-profiles.json copied from the default
    profile.

    OpenClaw's built-in cross-profile auth inheritance only fires *within*
    one openclaw-home (across its nested agents), so when `--profile <name>`
    relocates the whole home, we have to replicate auth ourselves. Copying
    from ~/.openclaw/agents/main/agent/auth-profiles.json is the path the
    error message itself recommends.
    """
    oc_home = Path.home() / f".openclaw-{profile}"
    if oc_home.exists():
        shutil.rmtree(oc_home)
    workspace = Path.home() / ".openclaw" / f"workspace-{profile}"
    if workspace.exists():
        shutil.rmtree(workspace)

    if DEFAULT_AUTH_STORE.is_file():
        bench_agent_dir = oc_home / "agents" / "main" / "agent"
        bench_agent_dir.mkdir(parents=True, exist_ok=True)
        target = bench_agent_dir / "auth-profiles.json"
        shutil.copy2(DEFAULT_AUTH_STORE, target)
        os.chmod(target, 0o600)


def plan_p1(rep: int) -> ScenarioPlan:
    profile = f"bench-P1-r{rep}"
    def pre(_):
        _wipe_bench_profile(profile)
    cmd = [
        "openclaw", "--profile", profile,
        "infer", "model", "run", "--local",
        "--model", os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest"),
        "--prompt", "Reply with the single word ok and nothing else.",
    ]
    return ScenarioPlan(
        scenario_id="P1",
        command=cmd,
        success_pattern=r"\bok\b",
        timeout_s=300,
        notes="cold-start: fresh profile; measures init path. NB: openclaw CLI exposes no max-tokens/temperature/seed — determinism relies on prompt + provider Modelfile.",
        pre_hook=pre,
    )


def plan_p2a(rep: int) -> ScenarioPlan:
    sentinel = "BENCH-P2a-7f9c1b3d"
    profile = f"bench-P2a-r{rep}"
    cmd = [
        "openclaw", "--profile", profile,
        "infer", "model", "run", "--local",
        "--model", os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest"),
        "--prompt",
        f"Reply with exactly the word PONG and nothing else. [[{sentinel}]]",
    ]
    return ScenarioPlan(
        scenario_id="P2a",
        command=cmd,
        success_pattern=r"\bPONG\b",
        sentinel=sentinel,
        timeout_s=300,
        notes="turn-short: isolates prompt-assembly dominated cost",
        pre_hook=lambda _: _wipe_bench_profile(profile),
    )


def plan_p2b(rep: int) -> ScenarioPlan:
    sentinel = "BENCH-P2b-e4d7a2f1"
    profile = f"bench-P2b-r{rep}"
    prompt = (
        "Write exactly 500 words about the history of RISC-V, organized into "
        "5 short sections: (1) Origins at UC Berkeley, (2) Transition to open "
        "standard, (3) Early commercial adopters, (4) The role of RISC-V "
        "International, (5) Current state in 2025. Use markdown h3 headings for "
        "each section. Do not include any preamble or closing remarks. "
        f"End the response with the literal line: [[{sentinel}-END]]"
    )
    cmd = [
        "openclaw", "--profile", profile,
        "infer", "model", "run", "--local",
        "--model", os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest"),
        "--prompt", prompt,
    ]
    return ScenarioPlan(
        scenario_id="P2b",
        command=cmd,
        success_pattern=rf"\[\[{sentinel}-END\]\]\s*$",
        sentinel=sentinel,
        timeout_s=600,
        notes="turn-long: exercises response-side kernels at realistic length",
        pre_hook=lambda _: _wipe_bench_profile(profile),
    )


# ---------- W1-lite (profile-reuse amortization pilot) ------------------

# Fixed profile so reps share filesystem state. A per-rep marker goes in the
# prompt so the reply is unambiguously attributable to the right rep and so
# nothing accidentally hits a response-content cache.
# DOES NOT wipe at rep > 0 — that is the whole point of this scenario.

W1_LITE_PROFILE = "bench-W1-lite"
W1_LITE_MARKERS = ["AAAA", "BBBB", "CCCC", "DDDD", "EEEE", "FFFF", "GGGG", "HHHH"]


def plan_w1_lite(rep: int) -> ScenarioPlan:
    if rep >= len(W1_LITE_MARKERS):
        raise ValueError(
            f"W1-lite currently defines {len(W1_LITE_MARKERS)} per-rep markers; "
            f"rep={rep} is out of range. Extend W1_LITE_MARKERS if you need more."
        )
    marker = W1_LITE_MARKERS[rep]
    sentinel = f"BENCH-W1-lite-r{rep}-{marker}"
    prompt = (
        f"Reply with exactly the four-character token {marker} and nothing else. "
        f"[[{sentinel}]]"
    )

    def pre(_: Path) -> None:
        if rep == 0:
            _wipe_bench_profile(W1_LITE_PROFILE)
        # reps>=1: deliberately preserve profile state.

    # Deliberately NOT `agent` mode — agent routing defaults to openai/gpt-5.4
    # regardless of seeded auth, which throws an auth error before any real
    # work runs. infer model run respects --model and lets us measure the
    # pure per-invocation bootstrap cost under profile reuse.
    cmd = [
        "openclaw", "--profile", W1_LITE_PROFILE,
        "infer", "model", "run", "--local",
        "--model", os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest"),
        "--prompt", prompt,
    ]
    return ScenarioPlan(
        scenario_id="W1-lite",
        command=cmd,
        success_pattern=rf"\b{marker}\b",
        sentinel=sentinel,
        timeout_s=600,
        notes=(
            "profile-reuse amortization pilot: rep-0 wipes + runs cold, "
            "reps>=1 keep the SAME profile so on-disk caches (jiti, manifest, "
            "node module resolution, OS page cache) persist across reps. "
            "If per-rep oc_gap__plugin_bootstrap trends flat across reps, "
            "bootstrap does NOT amortize across process spawns. If it drops "
            "off a cliff after rep-0, it DOES amortize via filesystem/jiti "
            "cache. Compared against P2a (which wipes every rep) to isolate "
            "the effect of the profile wipe."
        ),
        pre_hook=pre,
    )


# ---------- W1-algo ------------------------------------------------------

W1_ALGO_CATALOG = [
    ("easy", "01", "two-sum",               "7a2b4c10"),
    ("easy", "02", "valid-parens",          "c8f31e55"),
    ("easy", "03", "reverse-linked-list",   "5d09a317"),
    ("med",  "04", "merge-k-sorted",        "b46fe28a"),
    ("med",  "05", "longest-palindrome",    "91c7d4b6"),
    ("med",  "06", "lru-cache",             "2e8f0a3c"),
    ("hard", "07", "median-sorted-arrays",  "a5d17f90"),
    ("hard", "08", "regex-match",           "630ec4b1"),
    ("hard", "09", "word-ladder-ii",        "f82a95c7"),
]


def plan_w1_algo(tier: str, nn: str, slug: str, sentinel_uuid: str, rep: int) -> ScenarioPlan:
    scenario_id = f"W1-algo-{tier}-{nn}"
    problem_dir = LEETCODE_DIR / f"{nn}-{slug}"
    if not problem_dir.is_dir():
        raise FileNotFoundError(f"fixture missing: {problem_dir}")
    expected = int((problem_dir / "expected_pass_count").read_text().strip())

    sentinel = f"BENCH-{scenario_id}-{sentinel_uuid}"
    done_line = f"{scenario_id}-DONE"
    profile = f"bench-{scenario_id}-r{rep}"
    session_id = f"{scenario_id}-{int(time.time())}-r{rep}"

    prompt = (
        f"[[{sentinel}]]\n"
        "Task: Solve the problem described in workspace/README.md. Edit only "
        "workspace/solution.py to implement the required function(s). After "
        "editing, run `pytest workspace/test_solution.py -q` via the shell tool. "
        "If any test fails, read the failure output and iterate. You may only "
        "edit workspace/solution.py. You may not modify workspace/test_solution.py.\n\n"
        f"Success = the command `pytest workspace/test_solution.py -q` exits 0 "
        f"with all {expected} tests passing.\n\n"
        f"When all tests pass, produce the literal one-line output:\n"
        f"\"{done_line}\"\n\n"
        "Do not explain in prose. Use only read, edit, and shell tools."
    )

    # Pre-hook: nuke the bench-* openclaw profile + workspace so the agent
    # starts from a clean slate and auto-inherits auth; then copy the
    # leetcode fixture into out_dir/workspace/. run_scenario() re-resolves
    # workspace_dir after calling this.
    def pre(out_dir: Path) -> None:
        _wipe_bench_profile(profile)
        ws = out_dir / "workspace"
        ws.mkdir(parents=True, exist_ok=True)
        for f in ("README.md", "solution.py", "test_solution.py", "expected_pass_count"):
            shutil.copy2(problem_dir / f, ws / f)

    cmd = [
        "openclaw", "--profile", profile,
        "agent", "--local",
        "--session-id", session_id,
        "--message", prompt,
    ]
    return ScenarioPlan(
        scenario_id=scenario_id,
        command=cmd,
        success_pattern=rf"^{done_line}$",
        sentinel=sentinel,
        workspace_dir=None,                # re-resolved post-pre_hook in run_scenario()
        expected_pass_count=expected,
        timeout_s=1800,
        notes=f"algorithmic coder task: tier={tier}, slug={slug}, expected_pass={expected}",
        pre_hook=pre,
    )


# ---------- backend track (B1 / B2 / B3) --------------------------------

def plan_backend(tag: str, prefill_tokens: int, max_tokens: int, rep: int) -> ScenarioPlan:
    """Backend track invokes llama-server via a curl one-liner.
    Requires LLAMA_SERVER_URL to be set (default: http://127.0.0.1:8080)."""
    url = os.environ.get("LLAMA_SERVER_URL", "http://127.0.0.1:8080")
    sentinel = f"BENCH-{tag}-{rep}"
    # Use OpenAI-compatible /v1/completions endpoint.
    payload = {
        "prompt": f"[[{sentinel}]] " + ("lorem " * max(1, prefill_tokens - 5)),
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "seed": 42,
    }
    cmd = [
        "curl", "-sS", "-X", "POST", f"{url}/v1/completions",
        "-H", "Content-Type: application/json",
        "-d", json.dumps(payload),
    ]
    return ScenarioPlan(
        scenario_id=tag,
        command=cmd,
        success_pattern=None,
        sentinel=None,
        timeout_s=900,
        notes=f"backend via llama-server at {url}: prefill≈{prefill_tokens}tok, decode={max_tokens}tok",
    )


# ---------- dispatch -----------------------------------------------------

def build_plan(scenario_id: str, rep: int) -> ScenarioPlan:
    if scenario_id == "P1":
        return plan_p1(rep)
    if scenario_id == "P2a":
        return plan_p2a(rep)
    if scenario_id == "P2b":
        return plan_p2b(rep)
    if scenario_id == "W1-lite":
        return plan_w1_lite(rep)
    if scenario_id.startswith("W1-algo-"):
        # Accept both "W1-algo-easy-01" and legacy "W1-algo-01" by fuzzy match.
        for tier, nn, slug, uuid in W1_ALGO_CATALOG:
            if scenario_id == f"W1-algo-{tier}-{nn}":
                return plan_w1_algo(tier, nn, slug, uuid, rep)
        raise ValueError(f"unknown W1-algo scenario: {scenario_id}")
    if scenario_id == "B1":
        return plan_backend("B1", prefill_tokens=4096, max_tokens=8, rep=rep)
    if scenario_id == "B2":
        return plan_backend("B2", prefill_tokens=64, max_tokens=512, rep=rep)
    if scenario_id == "B3":
        return plan_backend("B3", prefill_tokens=1024, max_tokens=256, rep=rep)

    raise NotImplementedError(
        f"scenario {scenario_id!r} not yet implemented.\n"
        f"Implemented today: P1, P2a, P2b, W1-lite, W1-algo-{{easy,med,hard}}-{{01..09}}, B1, B2, B3.\n"
        f"Blocking dependencies for others: fixtures (s3), mock SSE replayer (s4)."
    )


def run_scenario(
    scenario_id: str,
    platform_name: str,
    mode: str,
    rep: int,
    out_root: Path,
    analyze: bool,
    cpu_prof_interval: int,
    dry_run: bool,
) -> int:
    plan = build_plan(scenario_id, rep)

    out_dir = out_root / plan.scenario_id / platform_name / mode / f"rep-{rep:02d}"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Write the plan into the run dir for provenance.
    (out_dir / "plan.json").write_text(json.dumps({
        "scenario_id": plan.scenario_id,
        "command": plan.command,
        "success_pattern": plan.success_pattern,
        "sentinel": plan.sentinel,
        "expected_pass_count": plan.expected_pass_count,
        "cpu_prof_interval": plan.cpu_prof_interval or cpu_prof_interval,
        "timeout_s": plan.timeout_s,
        "notes": plan.notes,
        "platform": platform_name,
        "mode": mode,
        "repetition": rep,
    }, indent=2))

    if plan.pre_hook:
        plan.pre_hook(out_dir)

    # Re-resolve workspace_dir post-pre_hook: ad-hoc convention for W1-algo.
    workspace_dir = None
    if plan.scenario_id.startswith("W1-algo-"):
        candidate = out_dir / "workspace"
        if candidate.is_dir():
            workspace_dir = candidate

    if dry_run:
        print("[dry-run] plan:")
        print("  command:", " ".join(shlex.quote(x) for x in plan.command))
        print("  success_pattern:", plan.success_pattern)
        print("  sentinel:", plan.sentinel)
        print("  workspace:", workspace_dir)
        print("  expected_pass:", plan.expected_pass_count)
        print("  out_dir:", out_dir)
        return 0

    profile_cmd: list[str] = [
        sys.executable, str(TOOLS_DIR / "profile_oc.py"),
        "--scenario", plan.scenario_id,
        "--platform", platform_name,
        "--mode", mode,
        "--rep", str(rep),
        "--out-dir", str(out_dir),
        "--cpu-prof-interval", str(plan.cpu_prof_interval or cpu_prof_interval),
    ]
    if plan.timeout_s:
        profile_cmd += ["--timeout", str(plan.timeout_s)]
    if plan.success_pattern:
        profile_cmd += ["--success-pattern", plan.success_pattern]
    if plan.sentinel:
        profile_cmd += ["--sentinel", plan.sentinel]
    if workspace_dir:
        profile_cmd += ["--workspace-dir", str(workspace_dir)]
    if plan.expected_pass_count is not None:
        profile_cmd += ["--expected-pass-count", str(plan.expected_pass_count)]
    profile_cmd += ["--"] + plan.command

    rc = subprocess.call(profile_cmd)
    if rc != 0:
        print(f"[run_scenario] profile_oc exited {rc}", file=sys.stderr)

    if analyze:
        analyze_cmd = [
            sys.executable, str(TOOLS_DIR / "analyze_oc.py"),
            str(out_dir),
            "--patterns", str(TOOLS_DIR / "patterns.json"),
        ]
        analyze_rc = subprocess.call(analyze_cmd)
        if analyze_rc != 0:
            print(f"[run_scenario] analyze_oc exited {analyze_rc}", file=sys.stderr)
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    ap.add_argument("--platform", default="H-NAT", choices=["H-NAT", "H-QEMU", "other"])
    ap.add_argument("--mode", default="live", choices=["live", "mock", "none"])
    ap.add_argument("--rep", type=int, default=0)
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "runs")
    ap.add_argument("--no-analyze", action="store_true")
    ap.add_argument("--cpu-prof-interval", type=int, default=500)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    try:
        return run_scenario(
            scenario_id=args.scenario,
            platform_name=args.platform,
            mode=args.mode,
            rep=args.rep,
            out_root=args.out_root.resolve(),
            analyze=not args.no_analyze,
            cpu_prof_interval=args.cpu_prof_interval,
            dry_run=args.dry_run,
        )
    except (NotImplementedError, FileNotFoundError, ValueError) as e:
        print(f"run_scenario: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
