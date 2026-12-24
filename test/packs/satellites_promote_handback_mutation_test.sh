#!/usr/bin/env bash
# test/packs/satellites_promote_handback_mutation_test.sh
#
# Pack:    satellites_promote_handback_mutation_test  (group: handback)
# Type:    unit / mutation-pack (pure-shell; NO daemon boot, NO DB, NO live acts)
# Limit:   Layer-2 `timeout 420 --kill-after=10` around the inner body; the
#          caller wraps `timeout 450`. rc map: 0 PASS · 1 FAIL · 124 TIMEOUT.
# Scope:   PIN COVERAGE for the promote hand-back check
#          (`satellite_handback_check`, scripts/upgrade/lib.sh) — the check
#          had NO mutation coverage. Plants three defects, ONE AT A TIME, in a
#          COPY of lib.sh under /tmp (never in-tree) and proves the hand-back
#          pack (`satellites_promote_handback_test.sh`, via its
#          SATELLITES_HANDBACK_LIB knob) turns RED for each:
#            M-A  the `satellite rolled: ok` journal emit removed
#                 ⇒ case1's journal-row assertion goes RED
#            M-B  the wrong port used for the livez URL (`port + 1`)
#                 ⇒ case1's `satellite rolled: ok` assertion goes RED
#                 (livez=000: nothing listens on port+1)
#            M-C  the listener-count check neutered (any count accepted as
#                 one) ⇒ case4's two-listener assertion goes RED (the two
#                 reuseport listeners then answer 200 and the check says ok)
#            M-D  the env-scope skip deleted (the W5 gate) ⇒ caseP3's
#                 "skipped (not armed for env=dev)" assertion goes RED (the
#                 check then polls and journals a FAILED row for a dev env)
#            M-E  the livez URL forced to loopback (127.0.0.1) ⇒ caseP1's
#                 `satellite rolled: ok` assertion goes RED (the derived
#                 SPECIFIC bind address is never honoured ⇒ livez=000)
#          Plus a CONTROL run on a pristine COPY: it must stay GREEN (proves
#          the copy mechanism itself does not cause the reds).
#
# ---------------------------------------------------------------- FENCE FACTS
# * NO live acts: the hand-back check is exercised only through the hand-back
#   pack, which stubs systemctl (absolute path + PATH shadow, TRIPWIRE on any
#   foreign verb/unit) and runs a scratch python listener on a 10000-19999 port.
#   The real systemctl is never reachable; the live unit is never named.
# * Mutation copies live under a `mktemp -d /tmp/satellites_handback_mut_*`
#   scratch root (never `$$`-templated); cleanup trap removes it guarded.
# * Fake HOME inherited from the inner packs; both sweep pins exported here so
#   every child carries them; the inner pack does its own POSTGRES scrub.
# * `set -e` is deliberately NOT used (a non-zero inner rc is the EXPECTED
#   outcome for a mutation leg and must be inspected, not fatal).
#
# ------------------------------------------------------------ DUAL-LAYER TIMEOUT
#   Layer 2 (this script): the outer shell re-invokes itself under
#     `timeout --kill-after=10 420` (SATHM_INNER=1) and maps 124/137 →
#     "RESULT: TIMEOUT" (exit 124).
#   Layer 1 (caller): wrap this script with `timeout 450`.
#   Each inner pack run is itself capped at SATHM_RUN_TIMEOUT (120 s); the
#   M-B leg is the slow one (every livez probe misses and waits out the curl
#   timeout ⇒ ~75 s at the final configuration). The three tiers are DERIVED
#   from the measured six-run wall (cycle 5, 2026-12-23, loaded host): wall
#   350 s ⇒ inner 120 s (≥ the slowest leg + margin) ≤ Layer-2 420 s (the
#   wall × 1.2) ≤ the documented outer `timeout 450` (.agents/tester/
#   PACKS.md). Earlier records: 234 s on 2026-12-22 (quieter host), 302 s at
#   cycle 3, 313 s at cycle 4 (before caseP7's honest 8 s budget, which adds
#   ~4 s to every inner run). A hang reports INCONCLUSIVE, never RED.
#
# Exactly ONE `RESULT: PASS|FAIL|TIMEOUT` line is always printed.
#
# Usage:
#   bash test/packs/satellites_promote_handback_mutation_test.sh [--help]
#   timeout 450 bash test/packs/satellites_promote_handback_mutation_test.sh

set -u

PACK_NAME="satellites_promote_handback_mutation_test"

usage() {
    cat <<'EOF'
Usage: satellites_promote_handback_mutation_test.sh [--help]

PIN COVERAGE for the promote hand-back check (G7/DD10): plants five defects
one at a time in a /tmp COPY of scripts/upgrade/lib.sh and asserts the hand-back
pack goes RED for each (M-A journal emit removed, M-B wrong livez port,
M-C listener-count neutered, M-D env-scope skip deleted, M-E livez URL forced
to loopback), plus a pristine-copy CONTROL that must stay GREEN.

Environment:
  SATHM_KEEP          keep the scratch dir (default: removed by the trap).
  SATHM_EVIDENCE_DIR  evidence output dir (default:
                      ${TMPDIR:-/tmp}/ensemble-satellites-evidence/satellites_promote_handback_mutation_test
                      — OUTSIDE the repo; `.agents/tester/RESULTS/` is NOT
                      gitignored, so an in-repo default dirties a stage
                      checkout).
  SATHM_RUN_TIMEOUT   per inner-pack-run cap in seconds (default 120; the M-B
                      leg needs ~45 s because every livez probe misses).

Timeouts: Layer-2 420s (kill-after 10s); caller should wrap `timeout 450`.
Exit codes: 0 PASS, 1 FAIL, 124 TIMEOUT.
EOF
}

case "${1:-}" in
    --help|-h)
        usage
        exit 0
        ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || {
    echo "RESULT: FAIL"
    echo "reason: cannot resolve repo root from script location"
    exit 1
}

# Fence pins — exported BEFORE the re-exec so every child carries them.
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0

# ── Layer 2: run the body under `timeout 420` ────────────────────────────────
if [ "${SATHM_INNER:-}" != "1" ]; then
    OUT_RC=0
    SATHM_INNER=1 timeout --kill-after=10 420 bash "$0" "$@" || OUT_RC=$?
    if [ "$OUT_RC" -eq 124 ] || [ "$OUT_RC" -eq 137 ]; then
        echo "RESULT: TIMEOUT"
        exit 124
    fi
    exit "$OUT_RC"
fi

# ═══════════════════════════ INNER BODY ══════════════════════════════════════

FAIL=0
PASS_COUNT=0
SCRATCH="$(mktemp -d /tmp/satellites_handback_mut_XXXXXX)" || SCRATCH=""
if [ -z "$SCRATCH" ]; then
    echo "RESULT: FAIL"
    echo "reason: cannot create the scratch root"
    exit 1
fi

cleanup() {
    if [ -n "$SCRATCH" ] && [ "${SATHM_KEEP:-0}" != "1" ]; then
        case "$SCRATCH" in
            /tmp/satellites_handback_mut_*) rm -rf "$SCRATCH" && echo "[cleanup] scratch removed: $SCRATCH" ;;
            *) echo "[cleanup] SCRATCH ESCAPE-GUARD: '$SCRATCH' not a pack scratch dir — NOT removed" ;;
        esac
    fi
}
trap cleanup EXIT

HANDBACK_PACK="$ROOT/test/packs/satellites_promote_handback_test.sh"
SRC_LIB="$ROOT/scripts/upgrade/lib.sh"
EVIDENCE_DIR="${SATHM_EVIDENCE_DIR:-${TMPDIR:-/tmp}/ensemble-satellites-evidence/satellites_promote_handback_mutation_test}"
RUN_TIMEOUT="${SATHM_RUN_TIMEOUT:-120}"
SUMMARY="$EVIDENCE_DIR/summary.txt"

echo "[$PACK_NAME] scratch=$SCRATCH root=$ROOT"
echo "[$PACK_NAME] evidence=$EVIDENCE_DIR"

if [ ! -f "$HANDBACK_PACK" ]; then
    echo "RESULT: FAIL"
    echo "reason: hand-back pack not found: $HANDBACK_PACK"
    exit 1
fi
if [ ! -f "$SRC_LIB" ]; then
    echo "RESULT: FAIL"
    echo "reason: lib.sh not found: $SRC_LIB"
    exit 1
fi
mkdir -p "$EVIDENCE_DIR" || {
    echo "RESULT: FAIL"
    echo "reason: cannot create the evidence dir: $EVIDENCE_DIR"
    exit 1
}
{
    echo "satellites promote hand-back mutation pack"
    echo "date: $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    echo "root: $ROOT"
    echo "src lib: $SRC_LIB"
    echo "hand-back pack: $HANDBACK_PACK"
    echo "per-run cap: ${RUN_TIMEOUT}s"
    echo "----------------------------------------"
} > "$SUMMARY"

# run_pack <lib-path> <output-file> → the inner pack's rc (TIMEOUT ⇒ 124)
run_pack() {
    local lib="$1" outf="$2" rc=0
    SATELLITES_HANDBACK_LIB="$lib" timeout "$RUN_TIMEOUT" bash "$HANDBACK_PACK" > "$outf" 2>&1 || rc=$?
    printf '%s' "$rc"
}

record() {   # <id> <verdict> <rc> <detail>
    printf 'MUTATION %s: %s (rc=%s)\n' "$1" "$2" "$3" | tee -a "$SUMMARY"
    if [ -n "${4:-}" ]; then
        printf '  %s\n' "$4" | tee -a "$SUMMARY"
    fi
}

# ── CONTROL: a pristine COPY of lib.sh must stay GREEN ──────────────────────
cp "$SRC_LIB" "$SCRATCH/lib-control.sh"
CTL_RC="$(run_pack "$SCRATCH/lib-control.sh" "$EVIDENCE_DIR/control.green.txt")"
if [ "$CTL_RC" = "0" ] && grep -q '^RESULT: PASS' "$EVIDENCE_DIR/control.green.txt"; then
    PASS_COUNT=$((PASS_COUNT+1))
    record "BASE (control)" "GREEN" "$CTL_RC" "pristine copy ⇒ hand-back pack PASS (the copy mechanism itself is not the red)"
else
    FAIL=1
    record "BASE (control)" "RED-INCONCLUSIVE" "$CTL_RC" "a pristine copy must stay GREEN — see $EVIDENCE_DIR/control.green.txt"
fi

# ── Mutation legs: <id> <sed-expr> <expected RED marker>
mutate_and_check() {
    local id="$1" sedexpr="$2" marker="$3"
    local mut="$SCRATCH/lib-$id.sh"
    local outf="$EVIDENCE_DIR/$id.red.txt"
    local rc
    cp "$SRC_LIB" "$mut"
    sed -i "$sedexpr" "$mut"
    if cmp -s "$SRC_LIB" "$mut"; then
        FAIL=1
        record "$id" "INCONCLUSIVE" "n/a" "the mutation did not apply (sed matched nothing) — pack coverage NOT proven"
        return
    fi
    if ! bash -n "$mut"; then
        FAIL=1
        record "$id" "INCONCLUSIVE" "n/a" "the mutated copy fails bash -n"
        return
    fi
    rc="$(run_pack "$mut" "$outf")"
    if [ "$rc" = "0" ]; then
        FAIL=1
        record "$id" "GREEN" "$rc" "the hand-back pack stayed GREEN under the mutation — the pin does NOT cover it"
        return
    fi
    if [ "$rc" = "124" ]; then
        FAIL=1
        record "$id" "INCONCLUSIVE" "$rc" "inner pack hit the ${RUN_TIMEOUT}s cap — no red proven"
        return
    fi
    # (cycle 4) ONLY the pack's own FAIL verdict (rc 1) can prove a RED. Any
    # other exit — a signal kill (137 SIGKILL after the cap's kill-after, 143
    # SIGTERM) or an abnormal exit — proves NOTHING about the marker, however
    # suggestive the output: INCONCLUSIVE, never RED.
    if [ "$rc" != "1" ]; then
        FAIL=1
        record "$id" "INCONCLUSIVE" "$rc" "inner pack exited rc=$rc (signal-killed / abnormal) — no red proven"
        return
    fi
    if grep -qF -- "$marker" "$outf"; then
        PASS_COUNT=$((PASS_COUNT+1))
        record "$id" "RED" "$rc" "expected red observed: '$marker'"
    else
        FAIL=1
        record "$id" "RED-WRONG-ASSERTION" "$rc" "pack failed but NOT on '$marker' — see $outf"
    fi
}

# M-A: the `satellite rolled: ok` verdict line removed ⇒ case1 journal RED.
# The anchor MUST exist in the shipped lib.sh: the emit now interpolates
# "$detail", so the anchor is the DETAIL ASSIGNMENT (the pack's
# mutate_and_check proves the anchor applied — a byte-identical mutant is
# recorded INCONCLUSIVE and fails the pack; it is never silently GREEN).
mutate_and_check "M-A" \
    '/detail="satellite rolled: ok/d' \
    '[case1] FAIL journal [satellite_rolled]'

# M-B: the livez URL built with the WRONG port (port + 1) ⇒ case1 ok RED
# (nothing listens on port+1: the probe reads livez=000).
mutate_and_check "M-B" \
    's|url="http://${host}:${port}${livez}"|url="http://${host}:$(( port + 1 ))${livez}"|' \
    "[case1] FAIL: missing 'satellite rolled: ok"

# M-C: the listener-count check neutered (any count accepted as one) ⇒ the
# two-listener case4 RED (two reuseport listeners answer 200 ⇒ false ok).
mutate_and_check "M-C" \
    's|if \[ "$nlisten" = "1" \]; then|if [ -n "$nlisten" ]; then|' \
    "[case4] FAIL: missing 'satellite rolled: FAILED listener-count=2"

# M-D: the W5 env-scope skip DELETED ⇒ caseP3 RED (the check then runs for a
# dev env and journals a FAILED row instead of the named skip row).
mutate_and_check "M-D" \
    's|if \[ "$self_env" != "live" \]; then|if false; then|' \
    "[caseP3] FAIL: missing 'satellite handback: skipped (not armed for env=dev)"

# M-E: the livez URL forced to LOOPBACK (127.0.0.1) instead of the derived
# host ⇒ caseP1 RED (the derived SPECIFIC bind address is never honoured ⇒
# livez=000 against a listener bound to 127.0.0.2 only).
mutate_and_check "M-E" \
    's|url="http://${host}:${port}${livez}"|url="http://127.0.0.1:${port}${livez}"|' \
    "[caseP1] FAIL: missing 'satellite rolled: ok"

echo "[pack] mutation legs passed: $PASS_COUNT"
{
    echo "----------------------------------------"
    echo "legs passed: $PASS_COUNT of 6 (control + M-A + M-B + M-C + M-D + M-E)"
} >> "$SUMMARY"
if [ "$FAIL" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
fi
echo "RESULT: FAIL"
exit 1
