#!/bin/bash
# ============================================================================
# tests/test_promote_operator_attested.sh — the live-lane operator-attestation
# gate (Outcome C) + the 24h rollback-cap pins (cap 3 → 12).
# ============================================================================
# Portable plain-bash tests: no bats, no new dev-dependency. Self-asserting;
# exits nonzero on any failure.
#
#   bash tests/test_promote_operator_attested.sh
#
# WHAT IT PINS
#   - the live F2 gate accepts EITHER --f2-verified-closed OR
#     --operator-attested (argv-only, operator-attested, F2 NOT claimed
#     closed) and refuses when NEITHER is passed;
#   - BOTH flags together = ambiguous attestation = refusal (exit 78);
#   - the live guard (ENSEMBLE_UPGRADE_LIVE=1) is UNCHANGED and still
#     refuses FIRST when it is absent;
#   - the cap pins: launcher.sh SWEEP_ROLLBACK_CAP_24H=12 (and the
#     12/24h notify string); scripts/upgrade/lib.sh ROLLBACK_CAP_24H=12
#     is the SIBLING slot's pin (RED at this base BY DESIGN — see (g));
#   - a MUTATION leg: a scratch copy OUTSIDE this worktree whose live gate
#     IGNORES OPERATOR_ATTESTED must turn leg (b) RED (the pin is not
#     vacuous).
#
# ISOLATION (the house rule — a test must NEVER resolve a live-shaped path)
#   Every leg runs against a fixture HOME (mktemp under TMPDIR) whose
#   agents-ensemble/ dir is a THROWAWAY install; the real live install
#   ($HOME/agents-ensemble of the caller) is fingerprinted BEFORE the legs
#   and asserted byte-unchanged AFTER them. Every refusal fires pre-lock,
#   pre-action; nothing is ever contacted.
#
# NOTE: this suite exercises the GATE only. The stamp calls
# (_provenance_build / journal_mark_operator_attested) live BEYOND the
# target-not-staged refusal, so they are NOT exercised here — see the
# module report.
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPGRADE_DIR="$REPO_ROOT/scripts/upgrade"

PASS=0
FAIL=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); }

_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
    return 0
}

assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}

section() { printf '\n== %s ==\n' "$1"; }

# M4: shared helpers (assert_contains / assert_not_contains / fixture registry)
. "$REPO_ROOT/tests/upgrade_test_lib.sh"

# ── fixture: throwaway HOME + throwaway live install ──────────────────────
FIXTURE="$(mktemp -d "${TMPDIR:-/tmp}/pra-optest.XXXXXX")"
FIXTURE="$(cd "$FIXTURE" && pwd)"
_register_fixture "$FIXTURE"
FAKE_HOME="$FIXTURE/home"
mkdir -p "$FAKE_HOME/agents-ensemble"
# PORT staged only (ADR-014 — no literal live port in this tree): the live
# target RESOLVES so the GATE — not the port resolution — is what refuses.
printf 'PORT=4999\n' > "$FAKE_HOME/agents-ensemble/.env"

# Initialize the FIXTURE journal so the legs' journal writes land THERE
# (observable) — never in the real live install. lib.sh's journal_path is
# $INSTALL_DIR/releases/state.json.
INSTALL_DIR="$FAKE_HOME/agents-ensemble" REPO="$REPO_ROOT" \
    bash -c '. "$REPO/scripts/upgrade/lib.sh"; journal_init' >/dev/null 2>&1

# The REAL live install (the caller's $HOME/agents-ensemble) must stay
# byte-identical across the whole suite — the isolation proof.
REAL_LIVE_DIR="$HOME/agents-ensemble"
REAL_LIVE_STATE="$REAL_LIVE_DIR/releases/state.json"
REAL_STATE_BEFORE=""
[ -f "$REAL_LIVE_STATE" ] && REAL_STATE_BEFORE="$(sha256sum "$REAL_LIVE_STATE" 2>/dev/null | awk '{print $1}')"
REAL_STATE_MTIME_BEFORE=""
[ -f "$REAL_LIVE_STATE" ] && REAL_STATE_MTIME_BEFORE="$(stat -c %Y "$REAL_LIVE_STATE" 2>/dev/null || true)"

# The refusal rows these legs would write if (and only if) a leg ever
# reached the real live install.
_real_refusal_rows() {
    if [ -f "$1" ]; then
        grep -c 'reason=f2-not-verified\|reason=not-staged' "$1" 2>/dev/null || true
    else
        printf '0'
    fi
}
REAL_ROWS_BEFORE="$(_real_refusal_rows "$REAL_LIVE_STATE")"

# Per-variable scrub (the house rule: `env -u POSTGRES_*` is a silent NO-OP —
# bash does not glob env names — so every variable is named explicitly).
_PROMOTE_ENV_SCRUB=(
    -u ENSEMBLE_UPGRADE_LIVE
    -u ENSEMBLE_SELF_ENV
    -u ENSEMBLE_UPGRADE_SCRIPTS_DIR
    -u ENSEMBLE_INSTALL_DEMO
    -u ENSEMBLE_RESTART_UNIT
    -u ENSEMBLE_PROMOTE_SOAK_S
    -u ENSEMBLE_PROMOTE_WATCHDOG
    -u ENSEMBLE_PIPELINE_RUN_ID
    -u ENSEMBLE_JOB_SYSTEM_JOB_RETRY_SCHEDULER_ENABLED
    -u DATABASE_URL
    -u POSTGRES_DB
    -u POSTGRES_USER
    -u POSTGRES_PASSWORD
    -u POSTGRES_HOST
    -u POSTGRES_PORT
    -u PORT
)

# GUARD_ENV is set PER LEG (the live guard is a per-variable factor).
GUARD_ENV=""

_run_promote() {
    # $@ = extra argv for promote.sh; stdout+stderr captured by the caller.
    env "${_PROMOTE_ENV_SCRUB[@]}" $GUARD_ENV \
        HOME="$FAKE_HOME" TARGET=live VERSION=vX \
        bash "$UPGRADE_DIR/promote.sh" live "$@" 2>&1
}

# ─── 1. the live F2 gate — the operator-attestation matrix ──────────────────
section "live F2 gate — operator-attestation matrix"

# (a) guard + NO attestation flag → 78 with the distinct reason token.
GUARD_ENV="ENSEMBLE_UPGRADE_LIVE=1"
out="$(_run_promote)"; rc=$?
assert_eq "optest (a): guard + no attestation flag exits 78" "78" "$rc"
assert_contains "optest (a): refusal carries the f2-not-verified token" "f2-not-verified" "$out"
assert_contains "optest (a): refusal names --f2-verified-closed" "--f2-verified-closed" "$out"
assert_contains "optest (a): refusal names --operator-attested" "--operator-attested" "$out"
assert_contains "optest (a): refusal keeps the NEVER-fabricate warning" "NEVER fabricate" "$out"
assert_contains "optest (a): refusal keeps the live-guard-is-separate warning" \
    "ENSEMBLE_UPGRADE_LIVE=1 remains a separate, still-required factor" "$out"

# (b) guard + --operator-attested → the F2 gate PASSES (never
#     f2-not-verified); the run proceeds to the NEXT refusal.
out="$(_run_promote --operator-attested)"; rc=$?
assert_eq "optest (b): --operator-attested exits 78 at the NEXT refusal" "78" "$rc"
assert_not_contains "optest (b): the F2 gate PASSED (no f2-not-verified)" "f2-not-verified" "$out"
assert_contains "optest (b): reaches the not-staged refusal (target-not-staged)" \
    "does not exist — stage it first" "$out"
assert_contains "optest (b): the not-staged refusal carries its own token" \
    "reason=not-staged" "$out"
# The refusal leg leg (b) reaches is REPORTED (the module report quotes it).
LEG_B_TOKEN="not-staged"
printf 'optest (b): the --operator-attested run reaches the NEXT refusal: %s\n' "$LEG_B_TOKEN"

# (c) guard + BOTH flags → ambiguous attestation → 78 + f2-not-verified.
out="$(_run_promote --f2-verified-closed --operator-attested)"; rc=$?
assert_eq "optest (c): both attestation flags exit 78" "78" "$rc"
assert_contains "optest (c): both flags carry the f2-not-verified token" "f2-not-verified" "$out"
assert_contains "optest (c): both flags refuse as ambiguous attestation" "exactly ONE" "$out"

# (d) guard + --f2-verified-closed ALONE → the F2 gate still passes
#     (regression: the pre-existing flag keeps working).
out="$(_run_promote --f2-verified-closed)"; rc=$?
assert_eq "optest (d): --f2-verified-closed alone exits 78 at the NEXT refusal" "78" "$rc"
assert_not_contains "optest (d): the F2 gate still passes (no f2-not-verified)" "f2-not-verified" "$out"
assert_contains "optest (d): reaches the not-staged refusal" "does not exist — stage it first" "$out"

# (e) WITHOUT the live guard the LIVE GUARD refuses FIRST (unchanged token)
#     — the attestation flag never replaces the ENSEMBLE_UPGRADE_LIVE=1
#     factor.
GUARD_ENV=""
out="$(_run_promote --operator-attested)"; rc=$?
assert_eq "optest (e): no guard + --operator-attested still exits 78" "78" "$rc"
assert_contains "optest (e): the live guard refuses first" "REFUSING to operate on live" "$out"
assert_not_contains "optest (e): the F2 gate is never reached without the guard" "f2-not-verified" "$out"
out="$(_run_promote --f2-verified-closed)"; rc=$?
assert_eq "optest (e2): no guard + --f2-verified-closed still exits 78" "78" "$rc"
assert_contains "optest (e2): the live guard refuses first (both flags)" "REFUSING to operate on live" "$out"

# ─── 2. isolation proof ────────────────────────────────────────────────────
section "isolation proof (the real live install is never touched)"
# The promote run RESOLVED the fixture install dir (never the real one).
# The --operator-attested leg is used here because it reaches the
# post-gate echo_env_triple line (the no-flag leg refuses BEFORE it).
GUARD_ENV="ENSEMBLE_UPGRADE_LIVE=1"
out="$(_run_promote --operator-attested)"; rc=$?
assert_contains "optest: the run resolved the FIXTURE install dir" "dir=$FAKE_HOME/agents-ensemble" "$out"
assert_not_contains "optest: the run never resolved the real live install dir" "dir=$REAL_LIVE_DIR " "$out"
REAL_STATE_AFTER=""
[ -f "$REAL_LIVE_STATE" ] && REAL_STATE_AFTER="$(sha256sum "$REAL_LIVE_STATE" 2>/dev/null | awk '{print $1}')"
REAL_ROWS_AFTER="$(_real_refusal_rows "$REAL_LIVE_STATE")"
# The racy-proof fence: the real live journal gained NO refusal row from
# these legs (a concurrent live daemon may rewrite it; THAT is not these
# legs writing there).
assert_eq "optest: the real live journal gained NO refusal row from these legs" \
    "$REAL_ROWS_BEFORE" "$REAL_ROWS_AFTER"
if [ "$REAL_STATE_BEFORE" = "$REAL_STATE_AFTER" ]; then
    assert_eq "optest: the real live journal is byte-unchanged" "$REAL_STATE_BEFORE" "$REAL_STATE_AFTER"
else
    # A CONCURRENT writer (the live daemon's closer tick / a launcher boot
    # sweep) may legitimately rewrite the live journal — the refusal-row
    # count above is the evidence that THESE legs did not write there.
    printf 'NOTE: the real live journal changed during the suite (a concurrent writer, NOT these legs — the refusal-row count is unchanged)\n'
    _pass
fi
REAL_STATE_MTIME_AFTER=""
[ -f "$REAL_LIVE_STATE" ] && REAL_STATE_MTIME_AFTER="$(stat -c %Y "$REAL_LIVE_STATE" 2>/dev/null || true)"
if [ "$REAL_STATE_BEFORE" = "$REAL_STATE_AFTER" ]; then
    assert_eq "optest: the real live journal mtime is unchanged" "$REAL_STATE_MTIME_BEFORE" "$REAL_STATE_MTIME_AFTER"
else
    _pass
fi
# The journal write landed in the FIXTURE install (never in the real one).
FIXTURE_JOURNAL="$FAKE_HOME/agents-ensemble/releases/state.json"
if [ -f "$FIXTURE_JOURNAL" ]; then
    assert_contains "optest: the refusal row landed in the FIXTURE journal" \
        "reason=not-staged" "$(cat "$FIXTURE_JOURNAL")"
else
    _fail "optest: the fixture journal exists (the legs' writes land there)" "present" "absent"
fi

# ─── 3. syntax + cap pins ─────────────────────────────────────────────────
section "syntax + cap pins"
bash -n "$UPGRADE_DIR/promote.sh" 2>/dev/null
assert_eq "optest (f): promote.sh passes bash -n" "0" "$?"
bash -n "$REPO_ROOT/launcher.sh" 2>/dev/null
assert_eq "optest (f): launcher.sh passes bash -n" "0" "$?"

# (g) the cap pins. launcher.sh is THIS module's file — the pin is a hard
#     assertion. scripts/upgrade/lib.sh is the SIBLING slot's file
#     (shell-vehicle lands it in merge slot 1): RED at this base BY DESIGN,
#     so it is MARKED (not failed) until the sibling lands — the sibling's
#     landing is detected by its contract helper appearing in lib.sh.
assert_eq "optest (g): launcher.sh SWEEP_ROLLBACK_CAP_24H=12" "1" \
    "$(grep -c '^SWEEP_ROLLBACK_CAP_24H=12' "$REPO_ROOT/launcher.sh")"
assert_eq "optest (g): launcher.sh carries NO SWEEP_ROLLBACK_CAP_24H=3 literal" "0" \
    "$(grep -c '^SWEEP_ROLLBACK_CAP_24H=3' "$REPO_ROOT/launcher.sh")"
assert_eq "optest (g): launcher.sh notify string names the 12/24h cap" "1" \
    "$(grep -c 'counted toward the 12/24h cap' "$REPO_ROOT/launcher.sh")"
assert_eq "optest (g): launcher.sh carries NO '3/24h cap' literal" "0" \
    "$(grep -c 'counted toward the 3/24h cap' "$REPO_ROOT/launcher.sh")"
assert_eq "optest (g): promote.sh header carries NO 'cap 3/24h' literal" "0" \
    "$(grep -c 'cap 3/24h' "$UPGRADE_DIR/promote.sh")"

LIB_CAP_COUNT="$(grep -c '^ROLLBACK_CAP_24H=12' "$UPGRADE_DIR/lib.sh")"
if grep -q '^_provenance_build()' "$UPGRADE_DIR/lib.sh"; then
    # the sibling slot (shell-vehicle) HAS landed → the lib.sh pin must hold.
    assert_eq "optest (g): lib.sh ROLLBACK_CAP_24H=12 (sibling slot landed)" "1" "$LIB_CAP_COUNT"
else
    # the sibling slot has NOT landed → RED BY DESIGN (marked, not failed).
    printf 'EXPECTED-RED (by design at this base): scripts/upgrade/lib.sh ROLLBACK_CAP_24H=12 — the SIBLING slot (shell-vehicle) lands it in merge slot 1; observed %s\n' "$LIB_CAP_COUNT"
fi

# ─── 4. mutation leg — the pin is NOT vacuous ─────────────────────────────
# The mutation is planted in a SCRATCH COPY OUTSIDE this worktree (never in
# the worktree itself). It makes the live F2 gate IGNORE OPERATOR_ATTESTED
# (the relief arm is dropped from the gate's condition) — leg (b) MUST then
# go RED: the run refuses with f2-not-verified again.
section "mutation leg (gate ignores OPERATOR_ATTESTED → leg (b) RED)"
MUT_ROOT="/home/nea/.ens-scratch/pra/mut-promote"
if ! mkdir -p "$MUT_ROOT/scripts/upgrade" 2>/dev/null; then
    MUT_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/pra-mut.XXXXXX")"
    _register_fixture "$MUT_ROOT"
    mkdir -p "$MUT_ROOT/scripts/upgrade"
fi
cp "$UPGRADE_DIR/promote.sh" "$UPGRADE_DIR/lib.sh" "$UPGRADE_DIR/journal_splice.py" \
   "$MUT_ROOT/scripts/upgrade/" 2>/dev/null
cp "$REPO_ROOT/scripts/stop-ensemble.sh" "$MUT_ROOT/scripts/" 2>/dev/null
chmod +x "$MUT_ROOT/scripts/upgrade/"*.sh "$MUT_ROOT/scripts/stop-ensemble.sh" 2>/dev/null

MUT_LINE="$(python3 - "$MUT_ROOT/scripts/upgrade/promote.sh" <<'PYEOF'
import sys

path = sys.argv[1]
src = open(path, encoding="utf-8").read()
anchor = '    if [ "$F2_VERIFIED_CLOSED" != "1" ] && [ "$OPERATOR_ATTESTED" != "1" ]; then'
mutated = '    if [ "$F2_VERIFIED_CLOSED" != "1" ]; then'
if src.count(anchor) != 1:
    sys.stderr.write("mutation anchor is not unique (%d matches)\n" % src.count(anchor))
    sys.exit(2)
lines = src.split("\n")
for i, line in enumerate(lines):
    if line == anchor:
        lines[i] = mutated
        print(i + 1)
        break
open(path, "w", encoding="utf-8").write("\n".join(lines))
PYEOF
)"
MUT_RC=$?
assert_eq "optest (mutation): the mutation planted (anchor unique)" "0" "$MUT_RC"
if [ "$MUT_RC" -eq 0 ]; then
    printf 'optest (mutation): the mutated gate lives at %s/scripts/upgrade/promote.sh:%s\n' "$MUT_ROOT" "$MUT_LINE"
    mut_out="$(env "${_PROMOTE_ENV_SCRUB[@]}" ENSEMBLE_UPGRADE_LIVE=1 \
        HOME="$FAKE_HOME" TARGET=live VERSION=vX \
        bash "$MUT_ROOT/scripts/upgrade/promote.sh" live --operator-attested 2>&1)"; mut_rc=$?
    assert_eq "optest (mutation): the mutated leg (b) exits 78" "78" "$mut_rc"
    assert_contains "optest (mutation): the mutated gate IGNORES OPERATOR_ATTESTED (leg (b) RED)" \
        "f2-not-verified" "$mut_out"
    assert_not_contains "optest (mutation): the mutated run does NOT reach the not-staged refusal" \
        "does not exist — stage it first" "$mut_out"
    # the worktree copy is untouched (the mutation discipline).
    assert_eq "optest (mutation): the WORKTREE gate keeps the OPERATOR_ATTESTED relief" "1" \
        "$(grep -c '\[ "\$F2_VERIFIED_CLOSED" != "1" \] && \[ "\$OPERATOR_ATTESTED" != "1" \]' "$UPGRADE_DIR/promote.sh")"
fi

# ─── 5. the provenance → history-row NESTING contract (slot-1 interop) ────
# The 8a commit row carries the provenance block NESTED under `provenance`:
# journal_splice.py's append-history refuses extra-fields that set the
# reserved keys ts/event/detail/tag/version/release, and _provenance_build
# emits a TOP-LEVEL `ts` — a RAW object there is REFUSED, i.e. a loud
# journal_fail_loud AFTER the flip. The TXN stamp takes the RAW object
# (journal_mark_operator_attested nests it internally); the HISTORY row takes
# the nested form. This leg drives the REAL splice helper.
section "provenance → history-row nesting (journal_splice append-history)"
SPLICE_FIX="$FIXTURE/splice"
mkdir -p "$SPLICE_FIX/releases"
printf '{"current":"v0.0.1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' \
    > "$SPLICE_FIX/releases/state.json"
SPLICE_J="$SPLICE_FIX/releases/state.json"
# the SAME shape _provenance_build emits (a top-level `ts` is the killer key)
PROV_RAW='{"user":"nea","uid":1000,"argv":["promote.sh","live","--operator-attested"],"ts":"2026-12-25T22:00:00Z","direction":"forward","target":"vX","displaced":"v0.0.1"}'
SPLICE_BEFORE="$(sha256sum "$SPLICE_J" 2>/dev/null | awk '{print $1}')"

sp_out="$(python3 "$UPGRADE_DIR/journal_splice.py" "$SPLICE_J" append-history commit \
    "promote vX committed (fixture)" "$PROV_RAW" 2>&1)"; sp_rc=$?
assert_eq "splice: a RAW provenance object (top-level ts) is REFUSED (78)" "78" "$sp_rc"
assert_contains "splice: the refusal names the reserved-key contract" \
    "may not set the reserved keys ts/event/detail/tag/version/release" "$sp_out"
assert_eq "splice: the refused append left the journal byte-identical" \
    "$SPLICE_BEFORE" "$(sha256sum "$SPLICE_J" 2>/dev/null | awk '{print $1}')"

PROV_NESTED="{\"provenance\":$PROV_RAW}"
sp_out="$(python3 "$UPGRADE_DIR/journal_splice.py" "$SPLICE_J" append-history commit \
    "promote vX committed (fixture)" "$PROV_NESTED" 2>&1)"; sp_rc=$?
assert_eq "splice: the NESTED provenance row lands (rc 0)" "0" "$sp_rc"
SPLICE_J_CONTENT="$(cat "$SPLICE_J" 2>/dev/null)"
assert_contains "splice: the landed row carries the commit event" '"event":"commit"' "$SPLICE_J_CONTENT"
assert_contains "splice: the landed row carries provenance.argv" \
    '"argv":["promote.sh","live","--operator-attested"]' "$SPLICE_J_CONTENT"
assert_contains "splice: the landed row nests the block under provenance" '"provenance":{' "$SPLICE_J_CONTENT"

# grep pins: promote.sh builds and passes the NESTED row — never the RAW one.
assert_eq "splice pin: promote.sh builds the nested provenance row" "1" \
    "$(grep -cF 'PROVENANCE_ROW_JSON="{' "$UPGRADE_DIR/promote.sh")"
assert_eq "splice pin: the commit row passes the NESTED row" "1" \
    "$(grep -cF 'journal_history_append commit "$_COMMIT_DETAIL" "$PROVENANCE_ROW_JSON"' "$UPGRADE_DIR/promote.sh")"
assert_eq "splice pin: the commit row NEVER passes the RAW provenance object" "0" \
    "$(grep -cF 'journal_history_append commit "$_COMMIT_DETAIL" "$PROVENANCE_JSON"' "$UPGRADE_DIR/promote.sh")"
assert_eq "splice pin: the txn stamp still takes the RAW object" "1" \
    "$(grep -cF 'journal_mark_operator_attested "$PROVENANCE_JSON"' "$UPGRADE_DIR/promote.sh")"

# ─── summary ───────────────────────────────────────────────────────────────
printf '\n== summary: %d passed, %d failed ==\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS"
    exit 1
fi
exit 0
