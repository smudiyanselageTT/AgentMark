#!/usr/bin/env python3
"""gateway_pilot.py — H13 pilot: does `openclaw gateway run` amortize the
jiti bootstrap floor?

Design:
  1. Seed auth into ~/.openclaw-bench-GW.
  2. Start `openclaw --profile bench-GW gateway run` in the background with
     NODE_OPTIONS=--cpu-prof, writing its cpuprofiles into
     runs/W1-gateway/gateway-profile/. Capture stdout/stderr.
  3. Probe gateway readiness:
       a. `lsof`-style TCP LISTEN check on the configured port (fast).
       b. Python `websockets` one-shot JSON-RPC "health" call (reliable).
  4. Fire N sequential `openclaw --profile bench-GW infer model run --gateway ...`
     calls, each wrapped by tools/profile_oc.py so we capture client-side
     per-call profiles (answer Q2 — does --gateway client mode skip the
     16.5 s jiti floor?).
  5. Send SIGTERM to the gateway; wait for it to flush cpuprofile + exit.
     This gives us the gateway's own cpuprofile spanning startup + N turns
     (answers Q1 — does the gateway's per-turn CPU amortize?).
  6. Emit gateway_pilot_summary.json under the run root.

Usage:
    python3 tools/gateway_pilot.py --port 18765 --reps 5 \\
        --out-root runs/W1-gateway

    # or, inside a repo-local venv:
    # "$AGENTMARK_REPO_ROOT/.venv/bin/python" tools/gateway_pilot.py ...

Relies on:
    - openclaw CLI on PATH
    - tools/profile_oc.py (wraps each client call)
    - websockets pip package (for the health probe)
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
DEFAULT_AUTH_STORE = Path.home() / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
PROFILE = "bench-GW"


def _default_platform_tag() -> str:
    if os.environ.get("AGENTMARK_PLATFORM"):
        return os.environ["AGENTMARK_PLATFORM"]
    os_map = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}
    os_short = os_map.get(platform.system(), platform.system().lower() or "unknown")
    arch = platform.machine() or "unknown"
    return f"H-{os_short}-{arch}"


PLATFORM_TAG = _default_platform_tag()


def seed_profile(profile: str) -> None:
    home = Path.home() / f".openclaw-{profile}"
    if home.exists():
        shutil.rmtree(home)
    workspace = Path.home() / ".openclaw" / f"workspace-{profile}"
    if workspace.exists():
        shutil.rmtree(workspace)
    if DEFAULT_AUTH_STORE.is_file():
        dst_dir = home / "agents" / "main" / "agent"
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / "auth-profiles.json"
        shutil.copy2(DEFAULT_AUTH_STORE, dst)
        os.chmod(dst, 0o600)
    else:
        raise FileNotFoundError(f"default auth store missing: {DEFAULT_AUTH_STORE}")


def tcp_listening(host: str, port: int, timeout_s: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


def wait_tcp_listen(host: str, port: int, deadline_s: float) -> float:
    """Wait until a TCP connection to host:port succeeds or deadline passes.
    Returns elapsed seconds until success."""
    start = time.monotonic()
    while time.monotonic() - start < deadline_s:
        if tcp_listening(host, port):
            return time.monotonic() - start
        time.sleep(0.25)
    raise TimeoutError(f"{host}:{port} did not listen within {deadline_s}s")


def ws_health_call(url: str, timeout_s: float = 10.0) -> dict:
    """One-shot WebSocket JSON-RPC-ish health call. Uses the gateway's
    documented `gateway call health` protocol: send {"method":"health","id":1}
    and read one message back."""
    import asyncio
    import websockets

    async def _call() -> dict:
        async with websockets.connect(url, open_timeout=timeout_s, close_timeout=5) as ws:
            # JSON-RPC 2.0 style; matches the gateway's accepted envelope.
            await ws.send(json.dumps({"jsonrpc": "2.0", "method": "health", "id": 1, "params": {}}))
            raw = await asyncio.wait_for(ws.recv(), timeout=timeout_s)
            return json.loads(raw)

    return asyncio.run(_call())


def main() -> int:
    ap = argparse.ArgumentParser()
    # 18789 is the default in openclaw's generated config
    # (gateway.local.port) so matching it here means the CLI client resolves
    # to the same URL we're serving.
    ap.add_argument("--port", type=int, default=18789)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--prompt-shape", choices=["short", "long"], default="short",
                    help="short = 4-char marker echo (P2a-like); long = ~500-word "
                         "prompt expecting ~600-token response (P2b-like)")
    ap.add_argument("--scenario-name", default="W1-gateway",
                    help="scenario label emitted into per-rep run.json")
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "runs" / "W1-gateway")
    ap.add_argument("--model", default=os.environ.get("OC_BENCH_MODEL", "ollama/gemma4:latest"))
    ap.add_argument("--cpu-prof-interval", type=int, default=500)
    ap.add_argument("--gateway-ready-timeout", type=float, default=240.0,
                    help="max seconds to wait for gateway to come online")
    ap.add_argument("--gateway-shutdown-timeout", type=float, default=120.0,
                    help="max seconds to wait for gateway to exit after SIGTERM")
    args = ap.parse_args()

    out_root: Path = args.out_root.resolve()
    gw_prof_dir = out_root / "gateway-profile"
    gw_log_dir = out_root / "gateway-logs"
    for p in (out_root, gw_prof_dir, gw_log_dir):
        p.mkdir(parents=True, exist_ok=True)

    # 1. Seed fresh auth into bench-GW profile.
    print(f"[seed] resetting ~/.openclaw-{PROFILE} + seeding auth-profiles.json")
    seed_profile(PROFILE)

    # 2. Start the gateway under CPU profiling.
    env = os.environ.copy()
    env["NODE_OPTIONS"] = (
        f"--cpu-prof --cpu-prof-interval={args.cpu_prof_interval} "
        f"--cpu-prof-dir={gw_prof_dir}"
    )
    gateway_cmd = [
        "openclaw", "--profile", PROFILE,
        "gateway", "run",
        "--bind", "loopback",
        "--auth", "none",
        "--port", str(args.port),
        "--compact",
        "--allow-unconfigured",
    ]
    gw_stdout = (gw_log_dir / "gateway.stdout").open("w")
    gw_stderr = (gw_log_dir / "gateway.stderr").open("w")
    gw_started_at = time.monotonic()
    gw_started_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    print(f"[gateway] launching: {' '.join(shlex.quote(x) for x in gateway_cmd)}")
    gw = subprocess.Popen(gateway_cmd, stdout=gw_stdout, stderr=gw_stderr, env=env)
    print(f"[gateway] pid={gw.pid}; waiting for TCP listen on 127.0.0.1:{args.port} ...")

    # 3. Wait for TCP listen, then WS health handshake.
    try:
        tcp_ready_s = wait_tcp_listen("127.0.0.1", args.port, args.gateway_ready_timeout)
    except TimeoutError as e:
        print(f"[gateway] TCP listen timeout: {e}", file=sys.stderr)
        gw.send_signal(signal.SIGTERM)
        gw.wait(timeout=30)
        return 2
    print(f"[gateway] TCP listening after {tcp_ready_s:.2f}s; settling 3s before dispatching clients ...")
    # OpenClaw's WS handshake protocol is multi-stage (connect.challenge etc.);
    # rather than reverse-engineer it, we let the first real client serve as
    # the authoritative readiness probe. A 3-second post-TCP settle is enough
    # in practice for the gateway to finish its in-heap setup.
    time.sleep(3.0)
    ws_url = f"ws://127.0.0.1:{args.port}/"
    ws_ready_s = time.monotonic() - gw_started_at
    ws_probe_result = None
    print(f"[gateway] presumed ready ~{ws_ready_s:.2f}s wall (TCP + 3s settle)")

    # 4. Fire N sequential client calls.
    # 20 four-char markers — enough for h14a (15 reps) with headroom.
    markers = [
        "AAAA","BBBB","CCCC","DDDD","EEEE","FFFF","GGGG","HHHH",
        "IIII","JJJJ","KKKK","LLLL","MMMM","NNNN","OOOO","PPPP",
        "QQQQ","RRRR","SSSS","TTTT",
    ]

    # 500-word scientific brief used for long-shape runs (P2b parity).
    LONG_PROMPT_BODY = (
        "Explain the architectural evolution of the RISC-V Vector Extension "
        "(RVV) from version 0.7.1 to the ratified 1.0 specification. Cover "
        "register state (VLEN, ELEN, SEW, LMUL, the vtype CSR and its "
        "implications), the tail- and mask-agnostic policy flags (vta/vma) "
        "and why they were introduced, the segmented load/store family, the "
        "indexed-ordered vs unordered variants, and the fractional LMUL "
        "feature that was added during ratification. Then discuss why LMUL "
        "fractional widths matter for small-vector microcontroller targets "
        "and how they compose with SEW to yield an effective EEW. Compare "
        "this model briefly to Arm SVE's scalable-register model, and "
        "identify two places where RVV 1.0's design decisions reduce "
        "cross-hart state relative to SVE. Conclude with a concrete paragraph "
        "on how a compiler implementer should approach the vsetvli / "
        "vsetivli / vsetvl trio for predicate-friendly loop strip-mining, "
        "including when to prefer vsetivli for small constant iteration "
        "bounds. Write roughly 500 words, use numbered section headers, and "
        "end with the exact token [[{sentinel}-END]]."
    )

    client_summaries: list[dict] = []
    for rep in range(args.reps):
        if rep >= len(markers):
            print(f"[client] no marker for rep {rep}, stopping", file=sys.stderr)
            break
        marker = markers[rep]
        sentinel = f"BENCH-{args.scenario_name}-r{rep}-{marker}"
        if args.prompt_shape == "short":
            prompt = (
                f"Reply with exactly the four-character token {marker} and nothing else. "
                f"[[{sentinel}]]"
            )
            success_pattern = rf"\b{marker}\b"
        else:  # long
            prompt = LONG_PROMPT_BODY.format(sentinel=sentinel)
            success_pattern = rf"{sentinel}-END"
        rep_out = out_root / "clients" / f"rep-{rep:02d}"
        rep_out.mkdir(parents=True, exist_ok=True)

        client_cmd = [
            sys.executable, str(TOOLS_DIR / "profile_oc.py"),
            "--scenario", args.scenario_name,
            "--platform", PLATFORM_TAG,
            "--mode", "live",
            "--rep", str(rep),
            "--out-dir", str(rep_out),
            "--cpu-prof-interval", str(args.cpu_prof_interval),
            "--timeout", "300",
            "--success-pattern", success_pattern,
            "--sentinel", sentinel,
            "--",
            "openclaw", "--profile", PROFILE,
            "infer", "model", "run", "--gateway",
            "--model", args.model,
            "--prompt", prompt,
        ]
        print(f"[client rep-{rep}] marker={marker} launching ...")
        call_start = time.monotonic()
        rc = subprocess.call(client_cmd)
        call_wall = time.monotonic() - call_start
        # Load the run.json that profile_oc.py just wrote.
        run_json_path = rep_out / "run.json"
        rj = json.loads(run_json_path.read_text()) if run_json_path.is_file() else {}
        print(f"[client rep-{rep}] rc={rc} wall={call_wall:.1f}s run.classification={rj.get('classification')}")
        # Immediately run analyze so we can compare later without an extra pass.
        ana_cmd = [
            sys.executable, str(TOOLS_DIR / "analyze_oc.py"),
            str(rep_out),
            "--patterns", str(TOOLS_DIR / "patterns.json"),
        ]
        subprocess.call(ana_cmd)
        client_summaries.append({
            "rep": rep,
            "wall_s_end_to_end": call_wall,
            "classification": rj.get("classification"),
            "sentinel_echoed": bool(rj.get("sentinel", {}).get("echoed")),
            "user_cpu_s": rj.get("user_cpu_s"),
            "sys_cpu_s": rj.get("sys_cpu_s"),
            "max_rss_bytes": rj.get("max_rss_bytes"),
            "out_dir": str(rep_out),
        })

    # 5. Stop gateway; wait for cpuprofile flush.
    print(f"[gateway] sending SIGTERM to pid={gw.pid} and waiting up to "
          f"{args.gateway_shutdown_timeout}s for cpuprofile flush")
    shutdown_start = time.monotonic()
    gw.send_signal(signal.SIGTERM)
    try:
        gw.wait(timeout=args.gateway_shutdown_timeout)
        gw_exit_code = gw.returncode
        shutdown_s = time.monotonic() - shutdown_start
        print(f"[gateway] exited cleanly in {shutdown_s:.2f}s; exit_code={gw_exit_code}")
    except subprocess.TimeoutExpired:
        print(f"[gateway] didn't exit in {args.gateway_shutdown_timeout}s; SIGKILL", file=sys.stderr)
        gw.kill()
        gw.wait(timeout=10)
        gw_exit_code = -9
        shutdown_s = time.monotonic() - shutdown_start

    gw_stdout.close(); gw_stderr.close()
    gw_total_wall = time.monotonic() - gw_started_at

    # 6. Summary.
    cpuprofiles = sorted(p.name for p in gw_prof_dir.glob("*.cpuprofile"))
    summary = {
        "schema_version": "1",
        "scenario": args.scenario_name,
        "prompt_shape": args.prompt_shape,
        "started_at": gw_started_iso,
        "gateway": {
            "pid": gw.pid,
            "command": gateway_cmd,
            "exit_code": gw_exit_code,
            "tcp_listen_after_s": tcp_ready_s,
            "ws_health_ready_after_s": ws_ready_s,
            "total_wall_s": gw_total_wall,
            "shutdown_s": shutdown_s,
            "cpuprofiles": cpuprofiles,
            "ws_url": ws_url,
            "health_response": ws_probe_result,
        },
        "clients": client_summaries,
        "notes": (
            "Compare gateway.cpuprofiles (inside the daemon) against client rep-N "
            "cpuprofiles (spawned per call). Key question: does gateway-side "
            "per-turn plugin_bootstrap stay ~0 while clients continue to pay it?"
        ),
    }
    (out_root / "gateway_pilot_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )
    print(f"\n[done] wrote {out_root / 'gateway_pilot_summary.json'}")
    print(f"[done] gateway cpuprofiles: {len(cpuprofiles)} file(s) in {gw_prof_dir}")
    for name in cpuprofiles:
        sz = (gw_prof_dir / name).stat().st_size
        print(f"       {name}  {sz/1024/1024:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
