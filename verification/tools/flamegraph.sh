#!/usr/bin/env bash
# flamegraph.sh — cross-platform flame *graph* generator (aggregated, time-
# independent). For the time-preserving view, see chronogram.py in this dir.
#
# Accepted inputs (autodetected by extension):
#
#   *.cpuprofile        V8 CPU profile (Node --cpu-prof, Chrome DevTools,
#                       clinic.js). Works on macOS / Linux / Windows — any
#                       device that ran Node. Folded via cpuprofile_to_folded.py.
#
#   *.folded            Already-folded stacks (one "a;b;c N" line per stack).
#                       Passed straight to flamegraph.pl.
#
#   *.data (perf.data)  Linux `perf record` output. Piped through `perf script`
#                       then stackcollapse-perf.pl. Linux only.
#
#   *.script            `perf script` text (pre-exported). Linux but portable.
#
# Output: a single self-contained SVG at -o PATH. The SVG has embedded JS for
# search / zoom (inherited from flamegraph.pl), so opening it in any browser
# gives you an interactive flame graph with no other dependencies.
#
# Dependencies: Perl + the two scripts from github.com/brendangregg/FlameGraph.
# We auto-fetch them into tools/third_party/FlameGraph/ on first run; every
# subsequent call uses the cached copy. If you are offline and the cache is
# missing, set FLAMEGRAPH_DIR=/path/to/FlameGraph before invoking.
#
# Usage:
#   tools/flamegraph.sh runs/W1-repo/*/profiles/*.cpuprofile \
#       -o runs/W1-repo/flamegraph.svg
#
#   tools/flamegraph.sh runs/P2a/H-LX/perf/perf.data \
#       -o runs/P2a/H-LX/perf/flamegraph.svg
#
#   # Merge multiple inputs into one flamegraph
#   tools/flamegraph.sh --merge profiles/*.cpuprofile -o merged.svg
#
#   # Custom title / subtitle
#   tools/flamegraph.sh --title "W1-repo rep-00" profile.cpuprofile -o fg.svg

set -euo pipefail
die() { echo "flamegraph.sh: error: $*" >&2; exit 1; }
log() { echo "[flamegraph] $*" >&2; }

TOOLS_DIR="$(cd "$(dirname "$0")" && pwd)"
FG_DIR="${FLAMEGRAPH_DIR:-$TOOLS_DIR/third_party/FlameGraph}"
OUT=""
TITLE=""
MERGE=0
INPUTS=()

usage() { sed -n '1,33p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

while (( "$#" )); do
    case "$1" in
        -o|--out) OUT="$2"; shift 2 ;;
        --title) TITLE="$2"; shift 2 ;;
        --merge) MERGE=1; shift ;;
        -h|--help) usage ;;
        --) shift; INPUTS+=("$@"); break ;;
        -*) die "unknown flag: $1" ;;
        *) INPUTS+=("$1"); shift ;;
    esac
done

[[ -n "$OUT" ]] || die "missing -o OUTPUT.svg"
[[ ${#INPUTS[@]} -gt 0 ]] || die "need at least one input (.cpuprofile / .data / .script / .folded)"
command -v perl >/dev/null 2>&1 || die "perl not found; required for flamegraph.pl"

# ---- Ensure FlameGraph scripts are available ------------------------------
if [[ ! -x "$FG_DIR/flamegraph.pl" ]]; then
    log "fetching FlameGraph → $FG_DIR"
    mkdir -p "$(dirname "$FG_DIR")"
    if command -v git >/dev/null 2>&1; then
        git clone --depth 1 https://github.com/brendangregg/FlameGraph.git "$FG_DIR" 2>&1 \
            | sed 's/^/[flamegraph.clone] /' >&2
    else
        # curl fallback: grab just the two scripts we need
        mkdir -p "$FG_DIR"
        base="https://raw.githubusercontent.com/brendangregg/FlameGraph/master"
        curl -fsSL "$base/flamegraph.pl"              -o "$FG_DIR/flamegraph.pl"
        curl -fsSL "$base/stackcollapse-perf.pl"      -o "$FG_DIR/stackcollapse-perf.pl"
        chmod +x "$FG_DIR/flamegraph.pl" "$FG_DIR/stackcollapse-perf.pl"
    fi
fi
[[ -x "$FG_DIR/flamegraph.pl" ]] || die "flamegraph.pl missing under $FG_DIR"

# ---- Fold each input to a common "folded stacks" format -------------------
TMP="$(mktemp -d -t flamegraph-XXXXX)"
trap 'rm -rf "$TMP"' EXIT

folded_list=()
for in_path in "${INPUTS[@]}"; do
    [[ -f "$in_path" ]] || die "input not found: $in_path"
    name="$(basename "$in_path")"
    out_folded="$TMP/${name}.folded"

    case "$in_path" in
        *.cpuprofile)
            log "fold (V8 cpuprofile)  $in_path"
            "$TOOLS_DIR/cpuprofile_to_folded.py" "$in_path" -o "$out_folded"
            ;;
        *.folded|*.collapsed)
            cp "$in_path" "$out_folded"
            ;;
        *.data|perf.data)
            [[ "$(uname -s)" == "Linux" ]] || die "perf.data requires Linux"
            command -v perf >/dev/null 2>&1 || die "perf not on PATH"
            log "perf script → fold  $in_path"
            perf script -i "$in_path" \
                | "$FG_DIR/stackcollapse-perf.pl" > "$out_folded"
            ;;
        *.script)
            log "stackcollapse-perf.pl  $in_path"
            "$FG_DIR/stackcollapse-perf.pl" "$in_path" > "$out_folded"
            ;;
        *)
            die "unrecognized extension: $in_path (expected .cpuprofile / .data / .script / .folded)"
            ;;
    esac

    folded_list+=("$out_folded")
done

# ---- Combine (merge) or emit one flamegraph per input ---------------------
if (( MERGE == 1 )) || (( ${#folded_list[@]} == 1 )); then
    combined="$TMP/all.folded"
    cat "${folded_list[@]}" > "$combined"
    title="${TITLE:-AgentMark profile}"
    log "flamegraph.pl → $OUT"
    "$FG_DIR/flamegraph.pl" \
        --title "$title" \
        --subtitle "inputs: ${#INPUTS[@]} | sampled stacks: $(wc -l < "$combined")" \
        --colors=js \
        --width=1600 \
        "$combined" > "$OUT"
    log "done — open $OUT in any browser"
else
    out_dir="$OUT"
    mkdir -p "$out_dir"
    [[ -d "$out_dir" ]] || die "with multiple inputs, -o must be a directory"
    for f in "${folded_list[@]}"; do
        name="$(basename "$f" .folded)"
        svg="$out_dir/${name%.cpuprofile}.svg"
        title="${TITLE:-$name}"
        "$FG_DIR/flamegraph.pl" \
            --title "$title" \
            --colors=js \
            --width=1600 \
            "$f" > "$svg"
        log "  → $svg"
    done
    log "done — ${#folded_list[@]} flamegraphs under $out_dir/"
fi
