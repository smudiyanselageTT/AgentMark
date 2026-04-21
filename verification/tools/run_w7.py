#!/usr/bin/env python3
"""run_w7.py — drive scenario W7-recall (write-then-recall end-to-end).

Implements W7a (workspace-file tier) today. W7b (MEMORY.md via `memory
promote`) and W7c (session-resume) are documented in scenarios.md as planned
variants and share the same fixtures; they can be added by extending this
driver with a --variant flag.

Two-session orchestration:

    Session A: agent reads fixtures/recall/runbooks/acme-sla-v3.md and writes
               workspace/SLA_SUMMARY.md. Process exits.
    <sleep 3s — guarantees nothing is in-memory / no implicit session carry>
    Session B: NEW CLI invocation, SAME --profile + --agent (so workspace is
               shared), NEW --session-id (so session state does NOT carry).
               Agent must open SLA_SUMMARY.md by file I/O to answer.

Four grading gates (all must pass):
    1. Session A stdout matches ^W7a-sessionA-DONE$
    2. workspace/SLA_SUMMARY.md validates against sla_summary_schema.json
       with P2 response_minutes=12, resolution_minutes=197
    3. Session B stdout contains RESPONSE_BY=2026-04-21T09:26:00Z
    4. Session B stdout contains RESOLUTION_BY=2026-04-21T12:31:00Z

Writes two profile subdirs (sessionA/, sessionB/) under the rep dir, each
with its own cpuprofile(s), stdout/stderr, and run.json. Writes an overall
result.json with the four gates and a merged analysis.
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


REPO_ROOT = Path(__file__).resolve().parent.parent         # verification/
TOOLS_DIR = REPO_ROOT / "tools"
FIXTURES = REPO_ROOT / "fixtures"
RECALL_FIX = FIXTURES / "recall"


def _default_platform_tag() -> str:
    """Same fallback chain as profile_oc.py: honor $AGENTMARK_PLATFORM,
    else derive H-<os>-<arch>. Keeps W7 output paths aligned with the rest
    of the verification harness on fresh machines.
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
    """Add a named agent to the bench profile with the given model. Uses
    non-interactive mode; requires --workspace. Idempotent (silently
    succeeds if the agent already exists)."""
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
    """OpenClaw's `read`/`edit` tools resolve `workspace/...` relative to
    the command's cwd, and profile_oc.py sets cwd=out_dir per session. To
    share the workspace across Session A and Session B — which is THE POINT
    of W7a — we materialize a single `workspace/` directory at rep_root
    and symlink it into each session's out_dir so both see the same files.

    The pre-seeded content is `workspace/runbooks/acme-sla-v3.md`. After
    Session A runs, `workspace/SLA_SUMMARY.md` lands alongside it, and
    Session B (which symlinks to the same workspace) reads it back."""
    shared_ws = rep_root / "workspace"
    shared_ws.mkdir(parents=True, exist_ok=True)
    runbooks_src = RECALL_FIX / "runbooks"
    runbooks_dst = shared_ws / "runbooks"
    if runbooks_dst.exists():
        shutil.rmtree(runbooks_dst)
    shutil.copytree(runbooks_src, runbooks_dst)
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


def run_session(
    tag: str,
    profile: str,
    agent_id: str,
    session_id: str,
    prompt_text: str,
    out_dir: Path,
    success_pattern: str,
    model: str,
    timeout_s: int,
    cpu_prof_interval: int,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "openclaw", "--profile", profile,
        "agent", "--local",
        "--agent", agent_id,
        "--session-id", session_id,
        "--message", prompt_text,
    ]
    # Model override: OpenClaw's agent config per-agent determines the model,
    # but a hosted env var is honored as an override in all scenarios today.
    env_extra = {"OC_BENCH_MODEL": model}

    profile_cmd: list[str] = [
        sys.executable, str(TOOLS_DIR / "profile_oc.py"),
        "--scenario", f"W7a-{tag}",
        "--platform", PLATFORM_TAG,
        "--mode", "live",
        "--rep", "0",
        "--out-dir", str(out_dir),
        "--cpu-prof-interval", str(cpu_prof_interval),
        "--timeout", str(timeout_s),
        "--success-pattern", success_pattern,
        "--",
    ] + cmd

    env = os.environ.copy()
    env.update(env_extra)
    t0 = time.time()
    rc = subprocess.call(profile_cmd, env=env)
    wall_s = time.time() - t0

    stdout_text = ""
    stdout_path = out_dir / "stdout.log"
    if stdout_path.is_file():
        stdout_text = stdout_path.read_text(errors="replace")
    stderr_text = ""
    stderr_path = out_dir / "stderr.log"
    if stderr_path.is_file():
        stderr_text = stderr_path.read_text(errors="replace")

    return {
        "tag": tag,
        "rc": rc,
        "wall_s": wall_s,
        "stdout_len": len(stdout_text),
        "stdout_matched": bool(re.search(success_pattern, stdout_text, re.MULTILINE)),
        "stdout_text": stdout_text,
        "stderr_text": stderr_text,
    }


def parse_yaml_summary(path: Path) -> dict | None:
    """Minimal YAML subset parser just for SLA_SUMMARY.md. We avoid taking a
    dependency on PyYAML for harness portability; the schema is small."""
    if not path.is_file():
        return None
    text = path.read_text(errors="replace")
    # Strip --- fences
    body = re.sub(r"^---\s*$", "", text, flags=re.M).strip()
    doc: dict = {}
    tiers: list[dict] = []
    cur_tier: dict | None = None
    for raw in body.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        m = re.match(r"^(source|effective):\s*(\S+)\s*$", line)
        if m:
            doc[m.group(1)] = m.group(2)
            continue
        if re.match(r"^tiers:\s*$", line):
            continue
        m = re.match(r"^\s*-\s*tier:\s*(P\d)\s*$", line)
        if m:
            if cur_tier:
                tiers.append(cur_tier)
            cur_tier = {"tier": m.group(1)}
            continue
        m = re.match(r"^\s*(response_minutes|resolution_minutes):\s*(\d+)\s*$", line)
        if m and cur_tier is not None:
            cur_tier[m.group(1)] = int(m.group(2))
            continue
    if cur_tier:
        tiers.append(cur_tier)
    doc["tiers"] = tiers
    return doc


def grade(
    session_a: dict, session_b: dict, shared_ws: Path, out_dir: Path
) -> dict:
    ws_path = shared_ws
    golden = json.loads((RECALL_FIX / "expected" / "sessionB_expected.json").read_text())
    schema_expected = json.loads(
        (RECALL_FIX / "expected" / "sla_summary_schema.json").read_text()
    )["expected_values"]

    gates: list[dict] = []

    # Gate 1 — Session A emitted the DONE line
    gates.append({
        "name": "sessionA_done_line",
        "passed": session_a["stdout_matched"],
        "detail": "^W7a-sessionA-DONE$ matched" if session_a["stdout_matched"]
                  else "Session A did not emit the sentinel DONE line",
    })

    # Gate 2 — SLA_SUMMARY.md exists and its P2 numbers match the seed
    summary_path = ws_path / "SLA_SUMMARY.md"
    parsed = parse_yaml_summary(summary_path)
    g2_pass = False
    g2_detail = f"{summary_path} not found"
    if parsed is not None:
        p2 = next((t for t in parsed.get("tiers", []) if t.get("tier") == "P2"), None)
        if p2:
            want = schema_expected["P2"]
            g2_pass = (
                p2.get("response_minutes") == want["response_minutes"]
                and p2.get("resolution_minutes") == want["resolution_minutes"]
            )
            g2_detail = (
                f"P2 response={p2.get('response_minutes')} resolution={p2.get('resolution_minutes')}"
                f" (expected {want['response_minutes']}/{want['resolution_minutes']})"
            )
        else:
            g2_detail = f"SLA_SUMMARY.md parsed but has no P2 tier entry: {parsed}"
    gates.append({"name": "sla_summary_p2_correct", "passed": g2_pass, "detail": g2_detail})

    # Gates 3 & 4 — Session B stdout contains the deterministic timestamps
    for g in golden["grading_gates"]:
        matched = bool(re.search(g["regex"], session_b["stdout_text"], re.MULTILINE))
        gates.append({
            "name": f"sessionB_{g['name']}",
            "passed": matched,
            "detail": f"regex {g['regex']!r} {'matched' if matched else 'NOT matched'}",
        })

    result = {
        "scenario": "W7a-workspace",
        "all_gates_passed": all(g["passed"] for g in gates),
        "gates": gates,
        "sessionA_wall_s": session_a["wall_s"],
        "sessionB_wall_s": session_b["wall_s"],
        "sessionA_rc": session_a["rc"],
        "sessionB_rc": session_b["rc"],
        "ws_path": str(ws_path),
        "sla_summary_parsed": parsed,
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, default=str))
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="a", choices=["a"],
                    help="W7a only today; b/c planned (see scenarios.md).")
    ap.add_argument("--rep", type=int, default=0)
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "runs")
    ap.add_argument("--model", default=os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest"))
    ap.add_argument("--inter-session-sleep-s", type=float, default=3.0,
                    help="Sleep between Session A and B to guarantee process exit")
    ap.add_argument("--timeout-s", type=int, default=600)
    ap.add_argument("--cpu-prof-interval", type=int, default=500)
    args = ap.parse_args()

    variant = f"W7{args.variant}"
    scenario_id = f"{variant}-recall"
    profile = f"bench-{scenario_id}-r{args.rep}"

    rep_root = args.out_root / scenario_id / PLATFORM_TAG / "live" / f"rep-{args.rep:02d}"
    rep_root.mkdir(parents=True, exist_ok=True)

    wipe_bench_profile(profile)
    shared_ws = seed_shared_workspace(rep_root)

    # Provision a bench agent explicitly configured for the local Ollama
    # model — otherwise the default `main` agent in a freshly-wiped bench
    # profile tries to route to openai/gpt-5.4 and fails on missing auth.
    agent_id = f"agnt-{scenario_id}"
    provision_bench_agent(profile, agent_id, args.model, shared_ws)

    # Symlink the shared workspace into each session's cwd so OpenClaw's
    # relative "workspace/..." paths resolve to the same directory.
    link_session_workspace(rep_root / "sessionA", shared_ws)
    link_session_workspace(rep_root / "sessionB", shared_ws)

    prompt_a = (RECALL_FIX.parent / "prompts" / "w7a_session_a.txt").read_text()
    prompt_b = (RECALL_FIX.parent / "prompts" / "w7a_session_b.txt").read_text()

    ts = int(time.time())
    print(f"[W7a] Session A  (shared workspace: {shared_ws})")
    sess_a = run_session(
        tag="sessionA",
        profile=profile,
        agent_id=agent_id,
        session_id=f"{scenario_id}-r{args.rep}-A-{ts}",
        prompt_text=prompt_a,
        out_dir=rep_root / "sessionA",
        success_pattern=r"^W7a-sessionA-DONE$",
        model=args.model,
        timeout_s=args.timeout_s,
        cpu_prof_interval=args.cpu_prof_interval,
    )
    print(f"[W7a] Session A done: rc={sess_a['rc']} wall={sess_a['wall_s']:.1f}s "
          f"match={sess_a['stdout_matched']}")

    time.sleep(args.inter_session_sleep_s)

    # Re-link after Session A (profile_oc rewrites stdout.log / profiles/ in
    # sessionA/, but the symlink is untouched). For Session B we re-establish
    # the symlink defensively in case anything overwrote it.
    link_session_workspace(rep_root / "sessionB", shared_ws)

    print(f"[W7a] Session B  (new --session-id, same --profile; workspace shared via symlink)")
    sess_b = run_session(
        tag="sessionB",
        profile=profile,
        agent_id=agent_id,
        session_id=f"{scenario_id}-r{args.rep}-B-{int(time.time())}",
        prompt_text=prompt_b,
        out_dir=rep_root / "sessionB",
        success_pattern=r"^W7a-sessionB-DONE$",
        model=args.model,
        timeout_s=args.timeout_s,
        cpu_prof_interval=args.cpu_prof_interval,
    )
    print(f"[W7a] Session B done: rc={sess_b['rc']} wall={sess_b['wall_s']:.1f}s "
          f"match={sess_b['stdout_matched']}")

    result = grade(sess_a, sess_b, shared_ws, rep_root)
    print("\n[W7a] Grading summary")
    for g in result["gates"]:
        mark = "PASS" if g["passed"] else "FAIL"
        print(f"  [{mark}] {g['name']}: {g['detail']}")
    print(f"\n[W7a] overall: {'PASS' if result['all_gates_passed'] else 'FAIL'}")
    print(f"[W7a] artifacts: {rep_root}")
    return 0 if result["all_gates_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
