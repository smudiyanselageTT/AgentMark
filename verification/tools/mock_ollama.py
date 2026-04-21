#!/usr/bin/env python3
"""mock_ollama.py — minimal Ollama API stand-in that replays pre-recorded SSE streams.

Goal: reproducible measurement runs that don't depend on a live LLM. Two modes:

  record  — proxy mode. Forwards client requests to a real Ollama upstream and saves
            the SSE/NDJSON response stream to fixtures/sse/<scenario>/<request-hash>.sse.

  replay  — replay mode. Looks up the recorded response by request hash and serves it
            back over the wire with realistic chunk boundaries. If no recording is
            found, returns 404 so the test fails loudly rather than silently faking.

This is a SKELETON — the replay codepath is built and works for the /api/generate
endpoint. Recording is wired but expects you to set OLLAMA_UPSTREAM=http://127.0.0.1:11434
when you want to capture. The chat/embeddings endpoints are stubbed and return 501
until the recording set covers them.

Usage:
  # Replay mode (default), serving on :11500
  python tools/mock_ollama.py replay --port 11500

  # Recording mode (requires real Ollama on :11434)
  OLLAMA_UPSTREAM=http://127.0.0.1:11434 python tools/mock_ollama.py record \
      --port 11500 --scenario P2a

  # Tell openclaw to use it (in another shell):
  OPENCLAW_OLLAMA_BASE_URL=http://127.0.0.1:11500 openclaw infer model run --local ...

Determinism notes:
  - Request hash spans (model, prompt, options) — temperature etc. are part of the key.
  - SSE playback preserves recorded inter-chunk timing by default. Set --speed 0 to
    flush all chunks immediately (useful for cpu-only measurement runs where the
    Ollama-side wall-time is irrelevant).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import socketserver
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib import request as urlrequest


class FastHTTPServer(HTTPServer):
    """HTTPServer subclass that skips reverse-DNS on bind.

    The stock HTTPServer.server_bind() calls socket.getfqdn(host) which can
    take 30+ seconds on machines with slow reverse-DNS (e.g. corp networks,
    captive portals). We don't need a fully-qualified name for a loopback
    test_solution server, so just stash a placeholder.
    """
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host or "localhost"
        self.server_port = port

    allow_reuse_address = True

VERIFICATION_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURE_ROOT = VERIFICATION_DIR / "fixtures" / "sse"


def request_hash(endpoint: str, body: dict) -> str:
    """Stable hash of (endpoint, normalized body) for replay lookup."""
    normalized = {
        "endpoint": endpoint,
        "model": body.get("model"),
        "prompt": body.get("prompt"),
        "messages": body.get("messages"),
        "options": body.get("options", {}),
        "stream": bool(body.get("stream", True)),
        "format": body.get("format"),
    }
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()[:16]


def fixture_path(scenario: str, h: str, fixture_root: Path) -> Path:
    return fixture_root / scenario / f"{h}.sse"


class MockHandler(BaseHTTPRequestHandler):
    server_version = "MockOllama/0.1"

    # Filled in via subclass closure in main()
    mode: str = "replay"
    scenario: str = "default"
    upstream: str | None = None
    fixture_root: Path = DEFAULT_FIXTURE_ROOT
    speed: float = 1.0      # 0 = flush instantly, 1.0 = honor recorded timings

    def log_message(self, fmt, *args):
        sys.stderr.write(f"[mock_ollama] {fmt % args}\n")

    def _read_body(self) -> dict:
        n = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw.decode())
        except Exception:
            return {}

    def _serve_replay(self, endpoint: str, body: dict) -> None:
        h = request_hash(endpoint, body)
        path = fixture_path(self.scenario, h, self.fixture_root)
        if not path.exists():
            self.send_error(404, f"No recording for {endpoint} hash={h} scenario={self.scenario}")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        last_t = 0.0
        with path.open("r") as f:
            for line in f:
                if not line.strip():
                    continue
                # File format: "<delay_ms>\t<json-line>\n"
                parts = line.rstrip("\n").split("\t", 1)
                if len(parts) == 2 and parts[0].isdigit():
                    delay_ms = int(parts[0])
                    payload = parts[1]
                else:
                    delay_ms = 0
                    payload = line.rstrip("\n")
                if self.speed > 0 and delay_ms > 0:
                    time.sleep((delay_ms / 1000.0) * self.speed)
                self.wfile.write((payload + "\n").encode())
                self.wfile.flush()

    def _serve_record(self, endpoint: str, body: dict) -> None:
        if not self.upstream:
            self.send_error(500, "record mode requires OLLAMA_UPSTREAM env var")
            return
        h = request_hash(endpoint, body)
        path = fixture_path(self.scenario, h, self.fixture_root)
        path.parent.mkdir(parents=True, exist_ok=True)

        # Forward to upstream; capture response stream with timing.
        req = urlrequest.Request(
            self.upstream.rstrip("/") + endpoint,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlrequest.urlopen(req) as up_resp, path.open("w") as fout:
            self.send_response(up_resp.status)
            for k, v in up_resp.headers.items():
                if k.lower() in ("content-length",):
                    continue
                self.send_header(k, v)
            self.end_headers()
            t0 = time.time()
            for chunk in up_resp:
                now = time.time()
                delay_ms = int((now - t0) * 1000)
                t0 = now
                line = chunk.decode("utf-8", errors="replace").rstrip("\n")
                fout.write(f"{delay_ms}\t{line}\n")
                self.wfile.write(chunk)
                self.wfile.flush()
        self.log_message("recorded %s -> %s", endpoint, path.name)

    def do_POST(self):
        body = self._read_body()
        endpoint = self.path

        if endpoint not in ("/api/generate", "/api/chat", "/api/embeddings"):
            self.send_error(404, f"Unknown endpoint: {endpoint}")
            return
        if endpoint in ("/api/chat", "/api/embeddings") and self.mode == "replay":
            # Skeleton: chat + embeddings replay needs a slightly different framing.
            self.send_error(501, f"{endpoint} replay not yet implemented")
            return

        if self.mode == "replay":
            self._serve_replay(endpoint, body)
        else:
            self._serve_record(endpoint, body)

    def do_GET(self):
        if self.path == "/api/tags":
            # Minimal model-list response so openclaw doesn't 404 during startup.
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "models": [
                    {"name": "gemma4:latest", "modified_at": "2026-04-01T00:00:00Z", "size": 0},
                    {"name": "nomic-embed-text:latest", "modified_at": "2026-04-01T00:00:00Z", "size": 0},
                ]
            }).encode())
            return
        self.send_error(404, f"GET {self.path} not implemented")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["replay", "record"])
    ap.add_argument("--port", type=int, default=11500)
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--scenario", default="default",
                    help="namespace under fixtures/sse/<scenario>/")
    ap.add_argument("--fixture-root", default=str(DEFAULT_FIXTURE_ROOT))
    ap.add_argument("--speed", type=float, default=1.0,
                    help="0 = no delay between chunks; 1.0 = honor recorded timing")
    args = ap.parse_args()

    upstream = os.environ.get("OLLAMA_UPSTREAM")
    if args.mode == "record" and not upstream:
        print("error: record mode requires OLLAMA_UPSTREAM env var", file=sys.stderr)
        sys.exit(2)

    # Stamp class with run-time settings via subclass.
    handler = type("Handler", (MockHandler,), {
        "mode": args.mode, "scenario": args.scenario, "upstream": upstream,
        "fixture_root": Path(args.fixture_root), "speed": args.speed,
    })

    server = FastHTTPServer((args.bind, args.port), handler)
    print(f"[mock_ollama] {args.mode} mode on http://{args.bind}:{args.port} "
          f"(scenario={args.scenario}, speed={args.speed}, "
          f"upstream={upstream or '(none)'})", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[mock_ollama] shutdown", file=sys.stderr)


if __name__ == "__main__":
    main()
