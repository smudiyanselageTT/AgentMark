// N2 server: single-process WebSocket echo server that records its event loop
// delay histogram via perf_hooks.monitorEventLoopDelay(). When it receives a
// SIGTERM it writes the histogram (percentiles) to $N2_OUT and exits.
import { monitorEventLoopDelay, performance } from "node:perf_hooks";
import { WebSocketServer } from "/opt/homebrew/lib/node_modules/openclaw/node_modules/ws/wrapper.mjs";
import fs from "node:fs";

const PORT = Number(process.env.N2_PORT || 18799);
const OUT = process.env.N2_OUT || "/tmp/n2-server.json";

const h = monitorEventLoopDelay({ resolution: 10 });
h.enable();

const wss = new WebSocketServer({ port: PORT });
let msgs = 0;
let firstMsgAt = null;
let lastMsgAt = null;
let peers = 0;

wss.on("connection", (ws) => {
  peers++;
  ws.on("message", (data) => {
    msgs++;
    lastMsgAt = performance.now();
    if (firstMsgAt === null) firstMsgAt = lastMsgAt;
    // Do a small amount of work per message so the event loop has something
    // to chew. Matches a hypothetical router that JSON-parses + looks up a
    // session id.
    const obj = JSON.parse(data.toString());
    ws.send(JSON.stringify({ ack: obj.i, from: obj.from }));
  });
  ws.on("close", () => peers--);
});

wss.on("listening", () => {
  console.log(`[N2 server] ws://127.0.0.1:${PORT} up`);
});

function dump() {
  h.disable();
  const out = {
    port: PORT,
    messages: msgs,
    wall_ms: lastMsgAt && firstMsgAt ? lastMsgAt - firstMsgAt : null,
    throughput_msg_s: msgs && lastMsgAt && firstMsgAt
      ? Math.round((msgs / (lastMsgAt - firstMsgAt)) * 1000)
      : null,
    event_loop_delay_ms: {
      min: h.min / 1e6,
      mean: h.mean / 1e6,
      stddev: h.stddev / 1e6,
      max: h.max / 1e6,
      p50: h.percentile(50) / 1e6,
      p95: h.percentile(95) / 1e6,
      p99: h.percentile(99) / 1e6,
      p99_9: h.percentile(99.9) / 1e6,
    },
  };
  fs.writeFileSync(OUT, JSON.stringify(out, null, 2));
  console.log("[N2 server] wrote", OUT);
  wss.close(() => process.exit(0));
}
process.on("SIGTERM", dump);
process.on("SIGINT", dump);
