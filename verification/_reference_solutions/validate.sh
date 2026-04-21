#!/usr/bin/env bash
# Validate that test_solution.py in each fixture passes exactly expected_pass_count
# tests when run against the reference solution.
#
# Usage: ./validate.sh [path/to/pytest]
# pytest resolution: argv[1] > $AGENTMARK_PYTEST > <repo>/.venv/bin/pytest >
#                    /tmp/agentmark-validate/.venv/bin/pytest (legacy) > $PATH
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"

if [ "${1:-}" ]; then
  PYTEST="$1"
elif [ -n "${AGENTMARK_PYTEST:-}" ]; then
  PYTEST="$AGENTMARK_PYTEST"
elif [ -x "$REPO_ROOT/.venv/bin/pytest" ]; then
  PYTEST="$REPO_ROOT/.venv/bin/pytest"
elif [ -x "/tmp/agentmark-validate/.venv/bin/pytest" ]; then
  PYTEST="/tmp/agentmark-validate/.venv/bin/pytest"
elif command -v pytest >/dev/null 2>&1; then
  PYTEST="$(command -v pytest)"
else
  echo "validate.sh: no pytest found. Install pytest or set \$AGENTMARK_PYTEST." >&2
  exit 127
fi

FIXTURES="$HERE/../fixtures/leetcode"
SCRATCH="$(mktemp -d)"
trap 'rm -rf "$SCRATCH"' EXIT

problems=(
  01-two-sum
  02-valid-parens
  03-reverse-linked-list
  04-merge-k-sorted
  05-longest-palindrome
  06-lru-cache
  07-median-sorted-arrays
  08-regex-match
  09-word-ladder-ii
)

pass=0
fail=0
for p in "${problems[@]}"; do
  expected="$(cat "$FIXTURES/$p/expected_pass_count" | tr -d '[:space:]')"
  workdir="$SCRATCH/$p"
  mkdir -p "$workdir"
  cp "$HERE/$p/solution.py" "$workdir/solution.py"
  cp "$FIXTURES/$p/test_solution.py" "$workdir/test_solution.py"

  # Run pytest and capture the summary line.
  set +e
  out="$(cd "$workdir" && "$PYTEST" test_solution.py -q --tb=no 2>&1)"
  rc=$?
  set -e

  # Count passed tests from the summary line (e.g., "8 passed in 0.02s").
  actual="$(echo "$out" | grep -Eo '([0-9]+) passed' | head -1 | awk '{print $1}' || true)"
  actual="${actual:-0}"

  if [[ "$actual" == "$expected" && "$rc" == "0" ]]; then
    printf "  OK  %-28s  %s/%s\n" "$p" "$actual" "$expected"
    pass=$((pass + 1))
  else
    printf "FAIL  %-28s  %s/%s (rc=%s)\n" "$p" "$actual" "$expected" "$rc"
    echo "---- pytest output ----"
    echo "$out"
    echo "-----------------------"
    fail=$((fail + 1))
  fi
done

echo
echo "Validated: $pass passed, $fail failed."
exit $fail
