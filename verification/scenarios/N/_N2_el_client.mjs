// N2 client: hammer a local WebSocket endpoint at a fixed rate while the
// server (another Node process running the N2 loop driver) records its event
// loop lag histogram.
//
// We intentionally use `ws` only if present; otherwise fall back to a raw TCP
// ping loop. OpenClaw ships with `ws` in its node_modules, so we import from
// there to keep the N-track free of new deps.
import { performance } from "node:perf_hooks";
import WebSocket from "/opt/homebrew/lib/node_modules/openclaw/node_modules/ws/wrapper.mjs";

const URL = process.env.N2_URL || "ws://127.0.0.1:18799";
const MSG_COUNT = Number(process.env.N2_MSGS || 500);
const INTER_MS = Number(process.env.N2_INTERVAL_MS || 10);
const CLIENT_ID = process.env.N2_CLIENT_ID || "c0";

const ws = new WebSocket(URL);
ws.on("open", async () => {
  const t0 = performance.now();
  for (let i = 0; i < MSG_COUNT; i++) {
    ws.send(JSON.stringify({ from: CLIENT_ID, i, t: performance.now() }));
    await new Promise((r) => setTimeout(r, INTER_MS));
  }
  const t1 = performance.now();
  console.log(JSON.stringify({
    client_id: CLIENT_ID,
    sent: MSG_COUNT,
    wall_ms: t1 - t0,
    throughput_msg_s: Math.round((MSG_COUNT / (t1 - t0)) * 1000),
  }));
  ws.close();
});
ws.on("error", (e) => {
  console.error("[N2 client]", CLIENT_ID, "error:", e.message);
  process.exit(1);
});
