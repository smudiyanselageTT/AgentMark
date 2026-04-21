// N3 — fs-module-load-storm
//
// Touches a large, diverse set of files in node_modules via dynamic import
// and `require()`, without using jiti. This exercises the raw `fs.readSync`
// + module resolution + path.resolve stack that F01 found contributes ~14 %
// of active CPU (the `runtime__fs_io` bucket in P2a).
//
// Also measures an independent comparison: a second pass over the same files,
// hitting the Node module cache, to confirm that the cost is cold-load and not
// steady-state per-touch.
import { createRequire } from "node:module";
import { performance } from "node:perf_hooks";
import fs from "node:fs";
import path from "node:path";

const MODULE_ROOT = "/opt/homebrew/lib/node_modules/openclaw/node_modules";
const SCAN_LIMIT = Number(process.env.N3_LIMIT || 2000);

const require = createRequire(import.meta.url);

function listJsFiles(root) {
  const out = [];
  function walk(dir) {
    if (out.length >= SCAN_LIMIT) return;
    let entries;
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); }
    catch { return; }
    for (const e of entries) {
      if (out.length >= SCAN_LIMIT) return;
      const p = path.join(dir, e.name);
      if (e.isDirectory()) {
        if (e.name === "test_solution" || e.name === "tests") continue;
        walk(p);
      } else if (e.isFile() && (e.name.endsWith(".js") || e.name.endsWith(".cjs"))) {
        out.push(p);
      }
    }
  }
  walk(root);
  return out;
}

const files = listJsFiles(MODULE_ROOT);
console.log(`[N3] scanned ${files.length} js/cjs files under ${MODULE_ROOT}`);

// pass 1: cold require
let ok = 0, err = 0;
const t0 = performance.now();
for (const f of files) {
  try { require(f); ok++; } catch { err++; }
}
const t1 = performance.now();

// pass 2: re-require (hot cache)
let ok2 = 0;
const t2 = performance.now();
for (const f of files) {
  try { require(f); ok2++; } catch {}
}
const t3 = performance.now();

const out = {
  files_scanned: files.length,
  cold_require: {
    ok, err,
    wall_ms: t1 - t0,
    ms_per_file: (t1 - t0) / Math.max(files.length, 1),
  },
  hot_require: {
    ok: ok2,
    wall_ms: t3 - t2,
    ms_per_file: (t3 - t2) / Math.max(files.length, 1),
  },
};
console.log(JSON.stringify(out, null, 2));
