// N4 — v8-gc-pressure
//
// Allocate a P3-shaped workload: arrays of JSON-looking objects that mimic a
// large session store. Records GC major/minor counts + pause-time histogram
// via the PerformanceObserver gc entry type.
import { performance, PerformanceObserver } from "node:perf_hooks";
import v8 from "node:v8";

const SIZE_MB = Number(process.env.N4_SIZE_MB || 100);
const OBJS = Number(process.env.N4_OBJS || 20_000);

const gcEvents = [];
const obs = new PerformanceObserver((list) => {
  for (const e of list.getEntries()) {
    gcEvents.push({
      kind: e.detail && e.detail.kind,
      flags: e.detail && e.detail.flags,
      duration_ms: e.duration,
    });
  }
});
obs.observe({ type: "gc", buffered: true });

const heapBefore = v8.getHeapStatistics();
const t0 = performance.now();

// Build a session-shaped tree: SIZE_MB of random strings + OBJS objects.
const blobs = [];
const bytesPerBlob = Math.max(1, Math.floor((SIZE_MB * 1024 * 1024) / OBJS));
for (let i = 0; i < OBJS; i++) {
  blobs.push({
    id: i,
    role: i % 2 ? "user" : "assistant",
    timestamp: Date.now(),
    content: "x".repeat(bytesPerBlob),
    meta: { children: [], parentId: i > 0 ? i - 1 : null },
  });
}

// Do a serialization pass to pressure old-space.
const serialized = JSON.stringify(blobs);
const t1 = performance.now();

// Force the orchestrator to throw away the first copy while holding the
// string, so v8 has a reason to major-GC.
for (let i = 0; i < blobs.length; i++) blobs[i] = null;
if (global.gc) { try { global.gc(); } catch {} }
const t2 = performance.now();

// Deserialize back (mimics session resume).
const parsed = JSON.parse(serialized);
const t3 = performance.now();

const heapAfter = v8.getHeapStatistics();

function summarize(evs) {
  evs.sort((a, b) => a.duration_ms - b.duration_ms);
  if (!evs.length) return null;
  const pct = (p) => evs[Math.min(evs.length - 1, Math.floor(evs.length * p))].duration_ms;
  return {
    count: evs.length,
    total_ms: evs.reduce((a, e) => a + e.duration_ms, 0),
    mean_ms: evs.reduce((a, e) => a + e.duration_ms, 0) / evs.length,
    p50_ms: pct(0.5),
    p95_ms: pct(0.95),
    p99_ms: pct(0.99),
    max_ms: evs[evs.length - 1].duration_ms,
  };
}

const KIND = {1:"minor", 2:"major", 4:"incremental", 8:"weak_callbacks", 15:"all"};
const byKind = {};
for (const e of gcEvents) {
  const name = KIND[e.kind] || `kind${e.kind}`;
  if (!byKind[name]) byKind[name] = [];
  byKind[name].push(e);
}
const kinds = {};
for (const [k, v] of Object.entries(byKind)) kinds[k] = summarize(v);

const out = {
  config: { SIZE_MB, OBJS, bytesPerBlob },
  wall_ms: {
    allocate: t1 - t0,
    free_gc: t2 - t1,
    parse: t3 - t2,
    total: t3 - t0,
  },
  heap: {
    before_MB: heapBefore.total_heap_size / 1048576,
    after_MB: heapAfter.total_heap_size / 1048576,
    peak_MB: heapAfter.peak_malloced_memory ? heapAfter.peak_malloced_memory / 1048576 : null,
  },
  gc: {
    total_events: gcEvents.length,
    by_kind: kinds,
    all: summarize(gcEvents),
  },
};
console.log(JSON.stringify(out, null, 2));
// sanity check so v8 doesn't elide the whole thing
if (!parsed.length) process.exit(2);
