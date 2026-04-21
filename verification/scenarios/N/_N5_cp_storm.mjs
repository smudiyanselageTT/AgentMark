// N5 — child-process-storm
//
// Mimic an agent's tool-call phase: spawn N short-lived shell subprocesses in
// rapid succession and record per-spawn overhead. This is the expected
// workload of OpenClaw's `shell` tool when the agent runs pytest, ls, cat,
// grep, etc. during a single turn.
import { spawn } from "node:child_process";
import { performance } from "node:perf_hooks";

const N = Number(process.env.N5_COUNT || 100);
const CMD = process.env.N5_CMD || "echo";
const ARG = process.env.N5_ARG || "ok";

async function oneSpawn() {
  const t0 = performance.now();
  return new Promise((resolve, reject) => {
    const p = spawn(CMD, [ARG], { stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    p.stdout.on("data", (d) => { out += d.toString(); });
    p.on("close", (code) => {
      const t1 = performance.now();
      resolve({ ms: t1 - t0, code, out_len: out.length });
    });
    p.on("error", reject);
  });
}

const samples = [];
const tStart = performance.now();
for (let i = 0; i < N; i++) {
  samples.push(await oneSpawn());
}
const tEnd = performance.now();

samples.sort((a, b) => a.ms - b.ms);
const pct = (p) => samples[Math.min(samples.length - 1, Math.floor(samples.length * p))].ms;
const mean = samples.reduce((a, s) => a + s.ms, 0) / samples.length;

const out = {
  command: `${CMD} ${ARG}`,
  spawns: N,
  wall_ms: tEnd - tStart,
  per_spawn_ms: {
    min: samples[0].ms,
    p50: pct(0.5),
    p95: pct(0.95),
    p99: pct(0.99),
    max: samples[samples.length - 1].ms,
    mean,
  },
  spawns_per_s: Math.round((N / (tEnd - tStart)) * 1000),
};
console.log(JSON.stringify(out, null, 2));
