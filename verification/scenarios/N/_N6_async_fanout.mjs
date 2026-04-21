// N6 — async-fanout
//
// Issue N parallel HTTP fetches to a local Node HTTP server and measure the
// per-request overhead. Mimics W2's pattern of fetching multiple URLs in
// parallel, the webresearch agent's dominant I/O phase.
import { performance } from "node:perf_hooks";
import http from "node:http";

const PORT = Number(process.env.N6_PORT || 18890);
const N = Number(process.env.N6_COUNT || 50);
const BYTES = Number(process.env.N6_BYTES || 32 * 1024);

// spin up a local server that serves a fixed payload
const payload = Buffer.alloc(BYTES, "a");
const server = http.createServer((_req, res) => {
  res.writeHead(200, { "Content-Type": "text/plain", "Content-Length": BYTES });
  res.end(payload);
});
await new Promise((r) => server.listen(PORT, "127.0.0.1", r));

function fetch1(i) {
  const t0 = performance.now();
  return new Promise((resolve, reject) => {
    http.get(`http://127.0.0.1:${PORT}/${i}`, (res) => {
      let n = 0;
      res.on("data", (c) => { n += c.length; });
      res.on("end", () => {
        resolve({ ms: performance.now() - t0, bytes: n, status: res.statusCode });
      });
    }).on("error", reject);
  });
}

// cold-measure: first N fetches
const tStart = performance.now();
const samples = await Promise.all(Array.from({ length: N }, (_, i) => fetch1(i)));
const tEnd = performance.now();

samples.sort((a, b) => a.ms - b.ms);
const pct = (p) => samples[Math.min(samples.length - 1, Math.floor(samples.length * p))].ms;
const mean = samples.reduce((a, s) => a + s.ms, 0) / samples.length;
const totalBytes = samples.reduce((a, s) => a + s.bytes, 0);

const out = {
  requests: N,
  bytes_per: BYTES,
  wall_ms: tEnd - tStart,
  total_bytes: totalBytes,
  throughput_req_s: Math.round((N / (tEnd - tStart)) * 1000),
  throughput_MiB_s: (totalBytes / ((tEnd - tStart) / 1000)) / 1048576,
  per_req_ms: {
    min: samples[0].ms,
    p50: pct(0.5),
    p95: pct(0.95),
    p99: pct(0.99),
    max: samples[samples.length - 1].ms,
    mean,
  },
};
console.log(JSON.stringify(out, null, 2));
server.close();
