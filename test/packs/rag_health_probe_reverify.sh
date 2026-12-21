#!/usr/bin/env bash
# test/packs/rag_health_probe_reverify.sh
#
# RE-VERIFY pack for the RAG (LightRAG) dependency health probe + alert
# (commission: sonic-team/rag-dependency-health-probe, tip 19e0572d0).
#
# House contract: ONE "RESULT: PASS|FAIL|TIMEOUT" line per pack.
# Run as:  cd <tree-under-test> && timeout 900 bash test/packs/rag_health_probe_reverify.sh
# (the tree under test is $PWD — the script is executed FROM the tree it verifies,
#  so $PWD/daemon is the code under test, never another checkout).
#
# SAFETY POSTURE (read before running):
#   * The probe harness passes --capture-only on EVERY runner invocation
#     (REQUIRED_FLAGS contains capture_only; the harness PROBES the flag first and
#     refuses the runner if it is absent) -> NO notification can be delivered,
#     neither to the ari seat nor to the production ari room.
#   * Phase 2 asserts that property STATICALLY (a harness that dropped the flag
#     would fail the pack before it is ever executed).
#   * Phase 3 exercises the LIVE good host (https://rag.mtri.app) at the harness's
#     own bounded rate: one health GET + the sanctioned dummy auto-test POST per
#     cycle. The bad-host legs are SIMULATED against a closed local port
#     (http://127.0.0.1:9). No corpus/document query, no data POST.
#   * All scratch (state files, capture files, evidence) lands under one mktemp
#     dir that is discarded by explicit path at the end. The real
#     ~/.local/state/ensemble/rag-health-state.json is NEVER touched.
#
set -uo pipefail

TREE="${TREE:-$PWD}"
cd "$TREE" || { echo "RESULT: FAIL (cannot cd to tree under test: $TREE)"; exit 1; }

PY="${ENSEMBLE_VENV_PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "RESULT: FAIL (no python interpreter)"; exit 1; }

UNIT_TIMEOUT="${UNIT_TIMEOUT_S:-300}"
PROOF_TIMEOUT="${PROOF_TIMEOUT_S:-480}"
MIN_UNIT_NODES="${MIN_UNIT_NODES:-235}"          # FLOOR: the suite may GROW
TMP="$(mktemp -d "${TMPDIR:-/tmp}/rag-health-reverify-XXXXXX")"
VENV_LINK_CREATED=""
cleanup() {                                   # explicit paths, never `git clean`
  rm -rf "$TMP"
  if [ -n "$VENV_LINK_CREATED" ]; then rm -f "$VENV_LINK_CREATED"; fi
  return 0
}
trap cleanup EXIT

fail() { echo "RESULT: FAIL ($1)"; exit 1; }

# ---------------------------------------------------------------- phase 0: import guard
# `import daemon` MUST resolve inside THIS tree (realpath-exact, not a prefix
# test — a sibling sharing the prefix is NOT a hit).
RESOLVED="$(PYTHONPATH="$TREE" "$PY" -c 'import daemon, os; print(os.path.realpath(os.path.join(os.path.dirname(daemon.__file__), "..")))' 2>/dev/null || true)"
[ -n "$RESOLVED" ] || fail "phase 0: import guard — 'import daemon' failed"
[ "$RESOLVED" = "$(realpath "$TREE")" ] || fail "phase 0: import guard — daemon resolved to '$RESOLVED', expected '$(realpath "$TREE")'"
echo "phase 0: import guard OK ($RESOLVED)"

# ---------------------------------------------------------------- phase 1: unit suites
# House canonical scrubbed runner as the LAST layer (per-variable POSTGRES_*
# scrub + echo-verify; the `env -u POSTGRES_*` GLOB form is a silent NO-OP).
export ENSEMBLE_SELF_ENV="${ENSEMBLE_SELF_ENV:-dev}"
# The house runner execs `.venv/bin/pytest` RELATIVE TO THE TREE and honours no
# override knob. A scratch worktree usually carries NO .venv (it is gitignored
# and lives in the canonical checkout) -> the venv-less-worktree fallback: link
# the shared venv for the duration of the pack. `.venv/` is an IGNORED path, so
# G2 CLEAN is unaffected, and the link is removed by explicit path at exit.
if [ ! -x "$TREE/.venv/bin/pytest" ]; then
  SHARED_VENV="${SHARED_VENV:-/home/nea/ensemble-src/.venv}"
  if [ -x "$SHARED_VENV/bin/pytest" ]; then
    ln -s "$SHARED_VENV" "$TREE/.venv"
    VENV_LINK_CREATED="$TREE/.venv"
    echo "phase 1: venv-less worktree — linked $TREE/.venv -> $SHARED_VENV (ignored path; removed at exit)"
  else
    fail "phase 1: no .venv/bin/pytest in the tree under test and no shared venv at $SHARED_VENV"
  fi
fi
UNIT_LOG="$TMP/unit.log"
if [ ! -x "$TREE/scripts/run_tests_scrubbed.sh" ]; then
  fail "phase 1: house runner scripts/run_tests_scrubbed.sh not found in the tree under test"
fi
timeout "$UNIT_TIMEOUT" bash "$TREE/scripts/run_tests_scrubbed.sh" \
  tests/unit/rag/ \
  tests/unit/services/test_rag_health_delivery.py \
  tests/unit/scripts/test_rag_health_probe_env.py \
  tests/unit/test_notify_user_tool.py \
  -q > "$UNIT_LOG" 2>&1
UNIT_RC=$?
tail -3 "$UNIT_LOG"
[ "$UNIT_RC" -eq 0 ] || fail "phase 1: unit suite rc=$UNIT_RC (log: $UNIT_LOG)"
UNIT_SUMMARY="$(grep -Eo '[0-9]+ passed' "$UNIT_LOG" | tail -1 | grep -Eo '[0-9]+' || true)"
[ -n "$UNIT_SUMMARY" ] || fail "phase 1: no 'N passed' token in the unit summary"
[ "$UNIT_SUMMARY" -ge "$MIN_UNIT_NODES" ] || fail "phase 1: only $UNIT_SUMMARY unit nodes passed (floor $MIN_UNIT_NODES)"
grep -Eq '[0-9]+ (failed|error)' "$UNIT_LOG" && fail "phase 1: unit summary reports failures/errors"
echo "phase 1: unit suites OK ($UNIT_SUMMARY passed, floor $MIN_UNIT_NODES)"

# ---------------------------------------------------------------- phase 2: static safety assertion
# A harness that lost --capture-only could PAGE THE REAL USER. Assert it statically,
# BEFORE executing it.
PROOF_SCRIPT="$TREE/tests/manual/rag-health-probe/rag_health_probe_proof.py"
[ -f "$PROOF_SCRIPT" ] || fail "phase 2: proof harness not found at $PROOF_SCRIPT"
grep -Eq 'REQUIRED_FLAGS\s*=.*capture_only' "$PROOF_SCRIPT" \
  || fail "phase 2: proof harness no longer requires --capture-only (delivery safety)"
grep -Eq '"capture_only":\s*\("--capture-only",\)' "$PROOF_SCRIPT" \
  || fail "phase 2: proof harness no longer passes --capture-only on every invocation"
echo "phase 2: capture-only delivery safety asserted"

# ---------------------------------------------------------------- phase 3: the 7-leg proof harness
EVIDENCE_DIR="$TMP/evidence"
PROOF_LOG="$TMP/proof.log"
timeout "$PROOF_TIMEOUT" "$PY" "$PROOF_SCRIPT" --evidence-dir "$EVIDENCE_DIR" > "$PROOF_LOG" 2>&1
PROOF_RC=$?
cat "$PROOF_LOG"
[ "$PROOF_RC" -eq 0 ] || fail "phase 3: proof harness rc=$PROOF_RC"
LEG_LINES="$(grep -c 'LEG [0-9]' "$PROOF_LOG" || true)"
[ "$LEG_LINES" -eq 7 ] || fail "phase 3: expected 7 leg lines, saw $LEG_LINES"
grep -Eq 'LEG [0-9].*-> PASS' "$PROOF_LOG" || fail "phase 3: a leg did not report PASS"
grep -Eq 'SUMMARY pass=7 fail=0 not_proven=0 safety=PASS proof_complete=True' "$PROOF_LOG" \
  || fail "phase 3: SUMMARY line is not pass=7 fail=0 not_proven=0 safety=PASS proof_complete=True"

# ---------------------------------------------------------------- phase 4: the machine-readable evidence
[ -f "$EVIDENCE_DIR/mutation-proof.json" ] || fail "phase 4: evidence JSON not written"
"$PY" - "$EVIDENCE_DIR/mutation-proof.json" <<'PYEOF' || fail "phase 4: evidence assertions failed"
import json, sys
d = json.load(open(sys.argv[1]))
s = d["summary"]
assert s["total"] == 7, s
assert s["pass"] == 7 and s["fail"] == 0 and s["not_proven"] == 0, s
assert s["safety_ok"] is True and s["proof_complete"] is True, s
legs = d["legs"]
assert len(legs) == 7, len(legs)
assert all(l["status"] == "pass" for l in legs), [l["status"] for l in legs]
checks = sum(len(l["checks"]) for l in legs)
assert checks == 97, checks
sf = d["safety"]
assert sf["real_notification_sent"] is False, sf
assert sf["capture_only_on_every_invocation"] is True, sf
assert sf["live_state_file_touched"] is False, sf
assert sf["live_capture_file_touched"] is False, sf
assert all(p.startswith("/tmp/") for p in sf["state_and_capture_files"]), sf["state_and_capture_files"]
print(f"phase 4: evidence OK (7 legs, {checks} checks, no notification sent, scratch confined to /tmp)")
PYEOF

echo "RESULT: PASS"
exit 0
