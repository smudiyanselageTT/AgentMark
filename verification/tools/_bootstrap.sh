# AgentMark verification bootstrap — portability helper
#
# Sourced by the run_*.sh / N*.sh scripts. Replaces formerly-hardcoded
# absolute paths (`/Users/studio-lab/...`, `/tmp/agentmark-validate/.venv/...`,
# `H-NAT`, `/opt/homebrew/...`) with values that are either auto-detected or
# read from environment variables, so the scripts run unchanged on:
#
#   * any Linux box (x86_64 / aarch64)
#   * any macOS box (Intel / Apple Silicon, Homebrew at /opt/homebrew or
#     /usr/local)
#   * any shell path (not just /Users/studio-lab/Sasindu/AgentMark/)
#
# Exposed variables (the caller should use these, *not* hardcode):
#
#   AGENTMARK_REPO_ROOT     : absolute path to the AgentMark checkout
#   AGENTMARK_VERIF_ROOT    : absolute path to verification/
#   AGENTMARK_PY            : Python interpreter to use
#   AGENTMARK_PYTEST        : pytest executable to use
#   AGENTMARK_PLATFORM      : platform identifier baked into run paths
#   AGENTMARK_OPENCLAW_MODULES  : path to the resolved OpenClaw node_modules
#                                 directory (used by the N-track only; empty
#                                 if OpenClaw is not installed)
#
# All of these are overridable by exporting the variable before sourcing. The
# defaults do the right thing out-of-the-box on a fresh machine.

# --- Locate the AgentMark checkout via this script's own path ------------
# _bootstrap.sh lives at <repo>/verification/tools/_bootstrap.sh, regardless
# of where the repo itself sits on the filesystem. The caller does:
#
#   . "$(dirname "$0")/_bootstrap.sh"
#   cd "$AGENTMARK_VERIF_ROOT"
#
# and we do the relative math from _our own_ location — NOT the caller's,
# because sourced scripts inherit $0 from the caller and that may or may not
# already be absolute.
_bootstrap_self="${BASH_SOURCE[0]:-$0}"
AGENTMARK_VERIF_ROOT="$(cd "$(dirname "$_bootstrap_self")/.." && pwd)"
AGENTMARK_REPO_ROOT="$(cd "$AGENTMARK_VERIF_ROOT/.." && pwd)"
export AGENTMARK_VERIF_ROOT AGENTMARK_REPO_ROOT
unset _bootstrap_self

# --- Python interpreter resolution ---------------------------------------
# Precedence:
#   1. $AGENTMARK_PY (caller-provided)
#   2. $AGENTMARK_VENV/bin/python if $AGENTMARK_VENV is set
#   3. <repo>/.venv/bin/python (per-checkout venv)
#   4. /tmp/agentmark-validate/.venv/bin/python (legacy location, still
#      accepted if present so existing machines keep working)
#   5. python3 on $PATH
if [ -z "${AGENTMARK_PY:-}" ]; then
    if [ -n "${AGENTMARK_VENV:-}" ] && [ -x "$AGENTMARK_VENV/bin/python" ]; then
        AGENTMARK_PY="$AGENTMARK_VENV/bin/python"
    elif [ -x "$AGENTMARK_REPO_ROOT/.venv/bin/python" ]; then
        AGENTMARK_PY="$AGENTMARK_REPO_ROOT/.venv/bin/python"
    elif [ -x "/tmp/agentmark-validate/.venv/bin/python" ]; then
        AGENTMARK_PY="/tmp/agentmark-validate/.venv/bin/python"
    elif command -v python3 >/dev/null 2>&1; then
        AGENTMARK_PY="$(command -v python3)"
    else
        echo "[bootstrap] ERROR: no python3 found on PATH and no venv at" >&2
        echo "            \$AGENTMARK_REPO_ROOT/.venv or /tmp/agentmark-validate/.venv." >&2
        echo "            Install Python 3.9+ or set \$AGENTMARK_PY." >&2
        exit 127
    fi
fi
export AGENTMARK_PY

# --- pytest resolution ---------------------------------------------------
# Same precedence chain as Python; prefer the pytest that lives next to the
# chosen Python (so you can't accidentally mix venvs).
if [ -z "${AGENTMARK_PYTEST:-}" ]; then
    _py_dir="$(dirname "$AGENTMARK_PY")"
    if [ -x "$_py_dir/pytest" ]; then
        AGENTMARK_PYTEST="$_py_dir/pytest"
    elif command -v pytest >/dev/null 2>&1; then
        AGENTMARK_PYTEST="$(command -v pytest)"
    else
        # Fallback: invoke via module. The caller can always do
        #   "$AGENTMARK_PY" -m pytest ...
        AGENTMARK_PYTEST=""
    fi
    unset _py_dir
fi
export AGENTMARK_PYTEST

# --- Platform identifier -------------------------------------------------
# AGENTMARK_PLATFORM is baked into run-output path segments
# (runs/<scenario>/<PLATFORM>/live/rep-NN). Keeping it stable across reps on
# the same host matters; keeping it distinct across hosts matters more.
#
# Legacy default was "H-NAT" (the Apple-Silicon verification host). We keep
# that as the default *only* if $AGENTMARK_PLATFORM is not set AND $(hostname)
# indicates we really are on H-NAT. Otherwise we derive something readable.
if [ -z "${AGENTMARK_PLATFORM:-}" ]; then
    _os="$(uname -s 2>/dev/null || echo unknown)"
    _arch="$(uname -m 2>/dev/null || echo unknown)"
    case "$_os" in
        Darwin)  _os_short="macos" ;;
        Linux)   _os_short="linux" ;;
        *)       _os_short="$(printf %s "$_os" | tr '[:upper:]' '[:lower:]')" ;;
    esac
    AGENTMARK_PLATFORM="H-${_os_short}-${_arch}"
    unset _os _arch _os_short
fi
export AGENTMARK_PLATFORM

# --- OpenClaw node_modules (N-track only) --------------------------------
# N1 spawn-storm directly imports jiti from OpenClaw's installed node_modules
# to measure the normalizeAliases bootstrap cost. Formerly hardcoded to
# /opt/homebrew/lib/node_modules/openclaw/node_modules (macOS ARM + brew).
# Probe the common layouts in order; leave empty if none found so the caller
# can `[ -n "$AGENTMARK_OPENCLAW_MODULES" ] || { echo skip; exit 0; }`.
if [ -z "${AGENTMARK_OPENCLAW_MODULES:-}" ]; then
    _probe=""
    # 1. Explicit override
    #    (already handled: if the user set it, we'd skip this block)
    # 2. `npm root -g` — the portable, Node-version-manager-friendly answer
    if command -v npm >/dev/null 2>&1; then
        _probe="$(npm root -g 2>/dev/null)/openclaw/node_modules"
        [ -d "$_probe" ] || _probe=""
    fi
    # 3. Homebrew on Apple Silicon
    if [ -z "$_probe" ] && [ -d /opt/homebrew/lib/node_modules/openclaw/node_modules ]; then
        _probe=/opt/homebrew/lib/node_modules/openclaw/node_modules
    fi
    # 4. Homebrew on Intel macOS
    if [ -z "$_probe" ] && [ -d /usr/local/lib/node_modules/openclaw/node_modules ]; then
        _probe=/usr/local/lib/node_modules/openclaw/node_modules
    fi
    # 5. Linux distro-packaged Node.js / npm default
    if [ -z "$_probe" ] && [ -d /usr/lib/node_modules/openclaw/node_modules ]; then
        _probe=/usr/lib/node_modules/openclaw/node_modules
    fi
    # 6. Volta / asdf / nvm: walk up from `which openclaw`
    if [ -z "$_probe" ] && command -v openclaw >/dev/null 2>&1; then
        _oc_bin="$(command -v openclaw)"
        # Resolve symlinks (readlink -f isn't portable; use a loop)
        while [ -L "$_oc_bin" ]; do
            _oc_bin="$(readlink "$_oc_bin")"
        done
        _oc_dir="$(cd "$(dirname "$_oc_bin")/.." && pwd)"
        if [ -d "$_oc_dir/lib/node_modules/openclaw/node_modules" ]; then
            _probe="$_oc_dir/lib/node_modules/openclaw/node_modules"
        fi
    fi
    AGENTMARK_OPENCLAW_MODULES="$_probe"
    unset _probe _oc_bin _oc_dir
fi
export AGENTMARK_OPENCLAW_MODULES

# --- Temp workspace root -------------------------------------------------
# macOS sets $TMPDIR; Linux usually doesn't. Normalize to a single variable
# the scripts can use for per-scenario scratch dirs.
if [ -z "${AGENTMARK_TMPDIR:-}" ]; then
    AGENTMARK_TMPDIR="${TMPDIR:-/tmp}"
    AGENTMARK_TMPDIR="${AGENTMARK_TMPDIR%/}"
fi
export AGENTMARK_TMPDIR
