#!/usr/bin/env bash
# perf_oc.sh — Linux `perf` wrapper for OpenClaw / any agent CLI. Captures
# hardware counters (IPC, cache, branches, TLB) plus a sample-based call-graph
# trace, in shapes that feed directly into our chronogram / flamegraph tools.
#
# What this produces under OUTDIR/:
#   perf_stat.txt       raw `perf stat` output
#   perf_stat.json      parsed counters: cycles, instructions, ipc,
#                       cache_references, cache_misses, cache_miss_pct,
#                       branch_instructions, branch_misses, branch_miss_pct,
#                       dtlb_misses, itlb_misses, task_clock_ms, context_switches
#   perf.data           raw sampled call-graph
#   perf.script         `perf script` text output (input to chronogram /
#                       flamegraph stackcollapse)
#   perf.folded         stackcollapse-perf.pl output (ready for flamegraph.pl)
#   perf_cmd.txt        exact command that was profiled (for reproducibility)
#
# Usage:
#   tools/perf_oc.sh -o runs/P2a/H-LX/perf -- \
#       openclaw --profile bench-p2a infer model run \
#           --model ollama/gemma4:latest --prompt PING --max-tokens 5
#
#   tools/perf_oc.sh -o out --freq 1999 -- ./mybin arg1 arg2
#   tools/perf_oc.sh -o out --no-record -- ./mybin            # stat only
#   tools/perf_oc.sh -o out --no-stat   -- ./mybin            # record only
#
# Why `perf stat` *and* `perf record`:
#   - perf stat runs the workload once with hardware counter multiplexing and
#     gives you derived metrics (IPC, cache-miss%) with low overhead (<1%).
#     This is the one an arch reviewer wants for "did my change improve IPC?"
#   - perf record runs the workload a second time with sampled call-graph
#     capture so we can attribute those numbers to functions. ~1-3% overhead
#     at -F 999. Run twice rather than combined so the stat numbers are not
#     polluted by the sampling interrupt.
#
# Requires: perf (linux-tools-generic), available on Linux only. On macOS,
# use our Node --cpu-prof path via profile_oc.py instead; flamegraph.sh will
# still work on V8 cpuprofiles via cpuprofile_to_folded.py.

set -euo pipefail

die() { echo "perf_oc.sh: error: $*" >&2; exit 1; }
log() { echo "[perf_oc] $*" >&2; }

OUTDIR=""
FREQ=999
DO_STAT=1
DO_RECORD=1
EVENTS_STAT="cycles,instructions,cache-references,cache-misses,branch-instructions,branch-misses,dTLB-load-misses,iTLB-load-misses,task-clock,context-switches,page-faults"
CALL_GRAPH="dwarf"  # or "fp" if frame pointers are reliable

usage() {
    sed -n '1,48p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
}

while (( "$#" )); do
    case "$1" in
        -o|--out) OUTDIR="$2"; shift 2 ;;
        --freq) FREQ="$2"; shift 2 ;;
        --no-stat) DO_STAT=0; shift ;;
        --no-record) DO_RECORD=0; shift ;;
        --events) EVENTS_STAT="$2"; shift 2 ;;
        --call-graph) CALL_GRAPH="$2"; shift 2 ;;
        -h|--help) usage ;;
        --) shift; break ;;
        *) die "unknown flag: $1 (did you forget -- before the command?)" ;;
    esac
done

[[ "$(uname -s)" == "Linux" ]] || die "perf is Linux-only; on macOS use profile_oc.py + chronogram.py"
[[ -n "$OUTDIR" ]] || die "missing -o OUTDIR"
[[ $# -gt 0 ]] || die "no command given (put command after --)"

command -v perf >/dev/null 2>&1 \
    || die "perf not found. Install linux-tools-\$(uname -r) or linux-tools-generic."

mkdir -p "$OUTDIR"
cmd_str=""
for a in "$@"; do cmd_str+="$(printf '%q ' "$a")"; done
printf '%s\n' "$cmd_str" > "$OUTDIR/perf_cmd.txt"

# ---------------------------------------------------------------------------
# Phase 1: perf stat (hardware counters, low overhead)
# ---------------------------------------------------------------------------
if [[ $DO_STAT -eq 1 ]]; then
    log "perf stat  ($EVENTS_STAT)"
    # -x, produces CSV; much easier to parse than the human format.
    perf stat -x, -e "$EVENTS_STAT" -o "$OUTDIR/perf_stat.csv" -- "$@" \
        > "$OUTDIR/perf_stat.stdout" 2> "$OUTDIR/perf_stat.txt" || true
    # Keep both the parseable CSV and the human-readable txt; the txt has
    # "<not counted>" and percentage-of-time-measured which helps diagnose
    # multiplexing. perf_stat.json is our canonical structured summary.

    python3 - "$OUTDIR/perf_stat.csv" "$OUTDIR/perf_stat.json" <<'PY'
import csv, json, sys
src, dst = sys.argv[1], sys.argv[2]
# perf -x, format: value,unit,event,run_time,pct,metric_value,metric_unit
fields = [
    "value", "unit", "event", "run_time_ns", "pct_time_counted",
    "metric_value", "metric_unit",
]
raw = {}
with open(src) as fh:
    for row in csv.reader(fh):
        if not row or row[0].startswith("#") or len(row) < 3:
            continue
        r = dict(zip(fields, row + [""] * (len(fields) - len(row))))
        try:
            r["value_num"] = float(r["value"]) if r["value"] not in ("", "<not counted>") else None
        except ValueError:
            r["value_num"] = None
        raw[r["event"]] = r

def v(name):
    e = raw.get(name) or {}
    return e.get("value_num")

cycles = v("cycles"); instr = v("instructions")
cref = v("cache-references"); cmis = v("cache-misses")
binstr = v("branch-instructions"); bmis = v("branch-misses")
dtlb = v("dTLB-load-misses"); itlb = v("iTLB-load-misses")
tc = v("task-clock") or 0.0  # ms when -x,
ctx = v("context-switches")
pf = v("page-faults")

out = {
    "cycles": cycles,
    "instructions": instr,
    "ipc": (instr / cycles) if cycles and instr else None,
    "cache_references": cref,
    "cache_misses": cmis,
    "cache_miss_pct": (100.0 * cmis / cref) if cref and cmis is not None else None,
    "branch_instructions": binstr,
    "branch_misses": bmis,
    "branch_miss_pct": (100.0 * bmis / binstr) if binstr and bmis is not None else None,
    "dtlb_load_misses": dtlb,
    "itlb_load_misses": itlb,
    "task_clock_ms": tc,
    "context_switches": ctx,
    "page_faults": pf,
    "raw_events": raw,
}
with open(dst, "w") as fh:
    json.dump(out, fh, indent=2, default=str)
PY

    ipc=$(python3 -c "import json;d=json.load(open('$OUTDIR/perf_stat.json'));print(f\"{d.get('ipc'):.3f}\" if d.get('ipc') else 'n/a')")
    log "perf stat done — IPC=$ipc; see $OUTDIR/perf_stat.{json,txt}"
fi

# ---------------------------------------------------------------------------
# Phase 2: perf record (call-graph sampling)
# ---------------------------------------------------------------------------
if [[ $DO_RECORD -eq 1 ]]; then
    log "perf record  -F $FREQ --call-graph $CALL_GRAPH"
    perf record -F "$FREQ" -g --call-graph "$CALL_GRAPH" \
        -o "$OUTDIR/perf.data" -- "$@" \
        > "$OUTDIR/perf_record.stdout" 2> "$OUTDIR/perf_record.stderr"

    log "perf script → $OUTDIR/perf.script"
    perf script -i "$OUTDIR/perf.data" > "$OUTDIR/perf.script"

    # Produce Brendan-Gregg folded stacks if stackcollapse-perf.pl is on PATH
    # or in third_party/FlameGraph (set up by flamegraph.sh).
    sc=""
    for cand in \
        "$(dirname "$0")/third_party/FlameGraph/stackcollapse-perf.pl" \
        "$(command -v stackcollapse-perf.pl 2>/dev/null || true)"; do
        if [[ -n "$cand" && -x "$cand" ]]; then sc="$cand"; break; fi
    done
    if [[ -n "$sc" ]]; then
        "$sc" "$OUTDIR/perf.script" > "$OUTDIR/perf.folded"
        log "folded stacks → $OUTDIR/perf.folded"
    else
        log "(skip) stackcollapse-perf.pl not found; run flamegraph.sh to set it up"
    fi
fi

log "done — outputs in $OUTDIR/"
