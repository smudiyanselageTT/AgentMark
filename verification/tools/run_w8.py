#!/usr/bin/env python3
"""run_w8.py — drive scenario W8-codereview-triad (iterative coder ->
debugger -> reviewer loop until reviewer says APPROVED or MAX_ITERS hit).

Implements W8a (CLI-per-turn) today. W8b (gateway-amortized) shares all
fixtures and prompts and can be added by toggling the outer-loop transport;
its absence is documented in scenarios.md.

Each iteration = 3 turns (coder, debugger, reviewer), each a fresh
`openclaw agent` CLI invocation wrapped by profile_oc.py. Per-turn
cpuprofiles land in
    <rep>/iter-<NN>/{coder,debugger,reviewer}/profiles/*.cpuprofile

The triad shares one workspace directory symlinked into every turn's cwd.

Grading gates (all must pass for overall PASS):
    G1. Final reviewer turn stdout contains VERDICT=APPROVED.
    G2. fixtures/codereview/expected/grade.py reports ok=True
        (8/8 hidden tests + 200/200 fuzz + <=15 LoC + no eval/exec/compile).
    G3. iters_to_pass <= MAX_ITERS.

Tiered-model config (production) vs single-model (pilot):
    By default uses OC_BENCH_MODEL (fallback gemma4:latest) for all three
    roles. --coder-model / --debugger-model / --reviewer-model override
    individually for the tiered-model run.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
FIXTURES = REPO_ROOT / "fixtures"
CODEREVIEW_FIX = FIXTURES / "codereview"
PROMPTS_DIR = FIXTURES / "prompts"


def _default_platform_tag() -> str:
    """Same fallback chain as profile_oc.py / run_w7.py — honor
    $AGENTMARK_PLATFORM, else derive H-<os>-<arch>.
    """
    if os.environ.get("AGENTMARK_PLATFORM"):
        return os.environ["AGENTMARK_PLATFORM"]
    os_map = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}
    os_short = os_map.get(platform.system(), platform.system().lower() or "unknown")
    arch = platform.machine() or "unknown"
    return f"H-{os_short}-{arch}"


PLATFORM_TAG = _default_platform_tag()

DEFAULT_AUTH_STORE = (
    Path.home() / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
)


def wipe_bench_profile(profile: str) -> None:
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


def provision_bench_agent(profile: str, agent_id: str, model: str,
                          workspace_dir: Path) -> None:
    cmd = [
        "openclaw", "--profile", profile,
        "agents", "add", agent_id,
        "--non-interactive",
        "--workspace", str(workspace_dir),
        "--model", model,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0 and "already" not in (r.stderr + r.stdout).lower():
        print(f"[provision] agents add rc={r.returncode}\n"
              f"stderr:{r.stderr}\nstdout:{r.stdout}", file=sys.stderr)


def seed_shared_workspace(rep_root: Path) -> Path:
    shared_ws = rep_root / "workspace"
    shared_ws.mkdir(parents=True, exist_ok=True)
    # Copy fixtures/codereview/task/ -> workspace/task/
    task_dst = shared_ws / "task"
    if task_dst.exists():
        shutil.rmtree(task_dst)
    shutil.copytree(CODEREVIEW_FIX / "task", task_dst)
    # Seed workspace/impl.py from task/stub.py so the coder has a starting
    # point (it will replace the raise-NotImplementedError body).
    shutil.copy2(task_dst / "stub.py", shared_ws / "impl.py")
    return shared_ws


def link_session_workspace(session_out_dir: Path, shared_ws: Path) -> None:
    session_out_dir.mkdir(parents=True, exist_ok=True)
    link = session_out_dir / "workspace"
    if link.is_symlink() or link.exists():
        if link.is_symlink():
            link.unlink()
        else:
            shutil.rmtree(link)
    link.symlink_to(shared_ws.resolve())


def run_turn(
    role: str,
    iter_idx: int,
    profile: str,
    agent_id: str,
    session_id: str,
    prompt_text: str,
    out_dir: Path,
    success_pattern: str,
    model: str,
    timeout_s: int,
    cpu_prof_interval: int,
    shared_ws: Path,
) -> dict:
    link_session_workspace(out_dir, shared_ws)
    cmd = [
        "openclaw", "--profile", profile,
        "agent", "--local",
        "--agent", agent_id,
        "--session-id", session_id,
        "--message", prompt_text,
    ]
    env = os.environ.copy()
    env["OC_BENCH_MODEL"] = model

    profile_cmd = [
        sys.executable, str(TOOLS_DIR / "profile_oc.py"),
        "--scenario", f"W8a-{role}-iter{iter_idx:02d}",
        "--platform", PLATFORM_TAG,
        "--mode", "live",
        "--rep", str(iter_idx),
        "--out-dir", str(out_dir),
        "--cpu-prof-interval", str(cpu_prof_interval),
        "--timeout", str(timeout_s),
        "--success-pattern", success_pattern,
        "--",
    ] + cmd
    t0 = time.time()
    rc = subprocess.call(profile_cmd, env=env)
    wall_s = time.time() - t0
    stdout_path = out_dir / "stdout.log"
    stdout_text = stdout_path.read_text(errors="replace") if stdout_path.is_file() else ""
    return {
        "role": role,
        "iter": iter_idx,
        "rc": rc,
        "wall_s": wall_s,
        "model": model,
        "stdout_matched": bool(re.search(success_pattern, stdout_text, re.MULTILINE)),
        "stdout_text": stdout_text,
    }


def grade_impl(shared_ws: Path) -> dict:
    impl = shared_ws / "impl.py"
    grader = CODEREVIEW_FIX / "expected" / "grade.py"
    r = subprocess.run(
        [sys.executable, str(grader), str(impl), "--json"],
        capture_output=True, text=True, timeout=60,
    )
    try:
        return json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        return {"ok": False, "stdout": r.stdout, "stderr": r.stderr}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="a", choices=["a"],
                    help="W8a only today; b (gateway-amortized) planned.")
    ap.add_argument("--rep", type=int, default=0)
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "runs")
    ap.add_argument("--max-iters", type=int, default=6)
    ap.add_argument("--coder-model",
                    default=os.environ.get("OC_W8_CODER_MODEL",
                                           os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest")))
    ap.add_argument("--debugger-model",
                    default=os.environ.get("OC_W8_DEBUGGER_MODEL",
                                           os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest")))
    ap.add_argument("--reviewer-model",
                    default=os.environ.get("OC_W8_REVIEWER_MODEL",
                                           os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest")))
    ap.add_argument("--turn-timeout-s", type=int, default=600)
    ap.add_argument("--cpu-prof-interval", type=int, default=500)
    ap.add_argument("--inter-turn-sleep-s", type=float, default=1.0)
    ap.add_argument("--early-exit-on-approve", action="store_true", default=True)
    args = ap.parse_args()

    scenario_id = f"W8{args.variant}-codereview"
    profile = f"bench-{scenario_id}-r{args.rep}"
    rep_root = args.out_root / scenario_id / PLATFORM_TAG / "live" / f"rep-{args.rep:02d}"
    rep_root.mkdir(parents=True, exist_ok=True)

    wipe_bench_profile(profile)
    shared_ws = seed_shared_workspace(rep_root)

    # Provision one named bench agent per role, each with its own model. This
    # matches the tiered-model production config; for pilot (single-model)
    # runs, the three agents still exist but point at the same model so the
    # code path is identical.
    agent_ids = {
        "coder":    f"agnt-{scenario_id}-coder",
        "debugger": f"agnt-{scenario_id}-debug",
        "reviewer": f"agnt-{scenario_id}-review",
    }
    for role, aid in agent_ids.items():
        provision_bench_agent(profile, aid,
                              {"coder": args.coder_model,
                               "debugger": args.debugger_model,
                               "reviewer": args.reviewer_model}[role],
                              shared_ws)

    prompts = {
        "coder":    (PROMPTS_DIR / "w8_coder.txt").read_text(),
        "debugger": (PROMPTS_DIR / "w8_debugger.txt").read_text(),
        "reviewer": (PROMPTS_DIR / "w8_reviewer.txt").read_text(),
    }
    success = {
        "coder":    r"^W8-coder-TURN-DONE$",
        "debugger": r"^W8-debugger-TURN-DONE-PASS=\d+-FAIL=\d+$",
        "reviewer": r"^W8-reviewer-TURN-DONE-VERDICT=(APPROVED|CHANGES_REQUESTED)$",
    }
    models = {
        "coder":    args.coder_model,
        "debugger": args.debugger_model,
        "reviewer": args.reviewer_model,
    }

    print(f"[W8a] scenario={scenario_id}  rep={args.rep}  max_iters={args.max_iters}")
    print(f"[W8a] workspace={shared_ws}")
    print(f"[W8a] models: coder={models['coder']}  debugger={models['debugger']}  reviewer={models['reviewer']}")

    turns_log: list[dict] = []
    iters_to_pass: int | None = None
    final_verdict: str | None = None

    for i in range(1, args.max_iters + 1):
        iter_dir = rep_root / f"iter-{i:02d}"
        for role in ("coder", "debugger", "reviewer"):
            out_dir = iter_dir / role
            ts = int(time.time())
            sid = f"{scenario_id}-r{args.rep}-i{i:02d}-{role}-{ts}"
            print(f"[W8a] iter {i}  {role:<8}  model={models[role]}")
            t = run_turn(
                role=role, iter_idx=i, profile=profile,
                agent_id=agent_ids[role],
                session_id=sid, prompt_text=prompts[role],
                out_dir=out_dir,
                success_pattern=success[role],
                model=models[role],
                timeout_s=args.turn_timeout_s,
                cpu_prof_interval=args.cpu_prof_interval,
                shared_ws=shared_ws,
            )
            print(f"        rc={t['rc']}  wall={t['wall_s']:.1f}s  match={t['stdout_matched']}")
            turns_log.append(t)
            time.sleep(args.inter_turn_sleep_s)

            # Early exit: if reviewer APPROVED on a full-line sentinel (not
            # just a prose reference to VERDICT=... in the model's reasoning),
            # break the outer loop. The anchored success_pattern regex is the
            # source of truth; mirror it here.
            if role == "reviewer":
                m = re.search(
                    r"^W8-reviewer-TURN-DONE-VERDICT=(APPROVED|CHANGES_REQUESTED)$",
                    t["stdout_text"], re.MULTILINE,
                )
                if m:
                    final_verdict = m.group(1)
                    if final_verdict == "APPROVED" and args.early_exit_on_approve:
                        iters_to_pass = i
                        break
        if iters_to_pass is not None:
            break
    else:
        iters_to_pass = args.max_iters  # exhausted without approval

    print(f"\n[W8a] loop done: iters_to_pass={iters_to_pass}  final_verdict={final_verdict}")

    grade = grade_impl(shared_ws)
    print(f"[W8a] grader: ok={grade.get('ok')}")
    if grade.get("hidden"):
        print(f"         hidden={grade['hidden']['passed']}/{grade['hidden']['total']}  "
              f"fuzz={grade['fuzz']['agree']}/{grade['fuzz']['total']}")
    if grade.get("constraints"):
        print(f"         constraints: code_lines={grade['constraints']['code_lines']}  "
              f"forbidden={grade['constraints']['forbidden_calls_found']}")

    gates = [
        {"name": "reviewer_approved",
         "passed": final_verdict == "APPROVED",
         "detail": f"final_verdict={final_verdict}"},
        {"name": "grader_ok",
         "passed": bool(grade.get("ok")),
         "detail": f"hidden={grade.get('hidden', {}).get('passed','?')}/"
                   f"{grade.get('hidden', {}).get('total','?')}  "
                   f"fuzz={grade.get('fuzz', {}).get('agree','?')}/"
                   f"{grade.get('fuzz', {}).get('total','?')}  "
                   f"code_lines={grade.get('constraints', {}).get('code_lines','?')}"},
        {"name": "converged_within_max_iters",
         "passed": iters_to_pass is not None and iters_to_pass <= args.max_iters,
         "detail": f"iters_to_pass={iters_to_pass} / max={args.max_iters}"},
    ]

    result = {
        "scenario": scenario_id,
        "variant": "W8a-cli-per-turn",
        "models": models,
        "iters_to_pass": iters_to_pass,
        "final_verdict": final_verdict,
        "turns": turns_log,
        "grade": grade,
        "gates": gates,
        "all_gates_passed": all(g["passed"] for g in gates),
        "ws_path": str(shared_ws),
    }
    (rep_root / "result.json").write_text(json.dumps(result, indent=2, default=str))

    print("\n[W8a] Gates:")
    for g in gates:
        mark = "PASS" if g["passed"] else "FAIL"
        print(f"  [{mark}] {g['name']}: {g['detail']}")
    print(f"\n[W8a] overall: {'PASS' if result['all_gates_passed'] else 'FAIL'}")
    print(f"[W8a] artifacts: {rep_root}")
    return 0 if result["all_gates_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
