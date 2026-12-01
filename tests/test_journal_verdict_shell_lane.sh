#!/usr/bin/env bash
# Self-contained smoke for journal_verdict (shell lane). No live paths.
set -u
REPO_ROOT="${REPO_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
# escape guard: refuse live-shaped install paths
case "$REPO_ROOT" in
  /home/nea/agents-ensemble*) echo "REFUSE: live install path"; exit 2 ;;
esac
. "$REPO_ROOT/scripts/upgrade/lib.sh" >/dev/null 2>&1

pass=0; fail=0; skip=0
check() { # check <expected_token> <actual>
  if [ "$1" = "$2" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "MISMATCH: expected=$1 actual=$2"; fi
}

# ---------------------------------------------------------------------------
# Part 1 — fake helper (pins the pass-through contract independently)
# ---------------------------------------------------------------------------
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
cat > "$d/fake_helper.py" <<'PY'
import sys
def main(argv):
    if argv[0] == "--probe":
        print("fake 3.11"); return 0
    if argv[0] == "verdict":
        p = argv[1]
        data = open(p, "rb").read()
        if data.strip() == b'{"a":1}':
            print("ok"); return 0
        if b"trailing" in data:
            print("ok-with-trailing-bytes"); return 0
        if b"unbalanced" in data:
            print("unbalanced"); return 1
        print("truncated"); return 1
    return 2
sys.exit(main(sys.argv[1:]))
PY
export JOURNAL_READ_HELPER="$d/fake_helper.py"

# case 1: ok
j="$d/j1.json"; printf '%s\n' '{"a":1}' > "$j"
tok=$(journal_verdict "$j"); rc=$?
check "ok" "$tok"
[ "$rc" = "0" ] || { echo "rc wrong: $rc"; fail=$((fail+1)); }

# case 2: trailing
j="$d/j2.json"; printf '%s' '{"a":1} trailing' > "$j"
tok=$(journal_verdict "$j"); rc=$?
check "ok-with-trailing-bytes" "$tok"

# case 3: helper absent -> unavailable
export JOURNAL_READ_HELPER="$d/nope.py"
j="$d/j3.json"; printf '%s\n' '{"a":1}' > "$j"
tok=$(journal_verdict "$j"); rc=$?
check "unavailable" "$tok"
[ "$rc" = "0" ] || { echo "rc wrong: $rc"; fail=$((fail+1)); }

# ---------------------------------------------------------------------------
# Part 2 — real helper integration (JOURNAL_READ_HELPER unset)
# ---------------------------------------------------------------------------
unset JOURNAL_READ_HELPER
if [ ! -f "$REPO_ROOT/scripts/upgrade/journal_read.py" ]; then
  echo "SKIPPED (Part 2): real helper missing"
  skip=$((skip+1))
else
  # case 4: complete document -> ok
  j="$d/r1.json"; printf '%s\n' '{"a":1}' > "$j"
  tok=$(journal_verdict "$j"); rc=$?
  check "ok" "$tok"
  [ "$rc" = "0" ] || { echo "rc wrong: $rc"; fail=$((fail+1)); }

  # case 5: trailing bytes -> ok-with-trailing-bytes + non-empty stderr
  j="$d/r2.json"; printf '%s' '{"a":1} trailing' > "$j"
  errf="$d/r2.err"
  tok=$(journal_verdict "$j" 2>"$errf"); rc=$?
  check "ok-with-trailing-bytes" "$tok"
  [ "$rc" = "0" ] || { echo "rc wrong: $rc"; fail=$((fail+1)); }
  if [ -s "$errf" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "MISSING loud trailing report on stderr"; fi

  # case 6: unterminated string -> truncated
  j="$d/r3.json"; printf '%s' '{"a":"unterminated' > "$j"
  tok=$(journal_verdict "$j" 2>/dev/null); rc=$?
  check "truncated" "$tok"

  # case 7: unmatched closer, no parseable prefix -> unbalanced
  j="$d/r4.json"; printf '%s' '}' > "$j"
  tok=$(journal_verdict "$j" 2>/dev/null); rc=$?
  check "unbalanced" "$tok"
fi

echo "PASS=$pass FAIL=$fail SKIP=$skip"
[ "$fail" = "0" ]
SH
bash /home/nea/ensemble-src-wt-journal-tearproof/tests/test_journal_verdict_shell_lane.sh