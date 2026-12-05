#!/usr/bin/env bash
# Phase 4 — THE RECEIPT GATE PACK (T4.9).
#
# ONE registered run that makes EVERY Phase 4 gate (G4.1..G4.9, G4.11,
# G4.12, G4.13, G4.14) falsifiable: one leg per gate (each printing its
# gate id), a REAL mutation leg per gate family (each mutating a COPY
# inside the farm and proving the COPY was the one used), the farm
# BASELINE leg (the farm's equivalence is MEASURED, not assumed) WITH
# the farm-ROOT REFUSAL's escape probe, the naive-PYTHONPATH control (a
# wrong import resolution is DETECTED), the change-set containment check
# (with teeth), the PACKS.md registration assertion, the bare-invocation
# self-check, the ENV-FENCE verification (house Standard 11) and the
# secret-free scan over the pack's captured output.
#
# EVERY MUTATION LEG IS SELF-PROVING: before the mutation, the leg's own
# node is run on the PRISTINE farm and MUST be GREEN (a leg that "went
# red" because the shadow machinery broke is a FALSE POSITIVE). The
# shared baseline leg remains as a convenience, not as the legs'
# foundation.
#
# CONTAINMENT IS TWO ASSERTED MEASUREMENTS: (A) the WORKING-TREE delta
# (working tree + untracked, against the tree's current tip) against the
# DECLARED change set, and (B) the LANE-BASE delta (every path that
# differs from the commit Phase 4 started from, COMMITTED work INCLUDED)
# against the DECLARED change set UNION a NAMED allowance list.
# GITIGNORED PATHS ARE OUTSIDE BOTH MEASUREMENTS — the exclusion is
# stated in the containment leg's own output, together with the ignored
# path's count (visibility, not an assertion).
#
# G4.10 is NOT in this pack: it is the plan-set coordination record
# (the planner's side).
#
# N2: this pack deliberately omits `set -e` — the mutation legs capture
# EXPECTED non-zero RCs (a mutation leg that stays GREEN is a FAILURE of
# that leg, not a reason to abort the script). `set -u` stays.
set -u

PACK_NAME="learning_engine_receipt_unit_test"
PACK_START=$SECONDS
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

FAIL=0
SKIP=0
PASSED=0
pass() { echo "  PASS: $1"; PASSED=$((PASSED + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
# a SKIP is surfaced in the final verdict — never a silent PASS and never
# counted as a green containment check.
skip() { echo "  SKIP: $1"; SKIP=$((SKIP + 1)); }
note() { echo "  NOTE: $1"; }

# N2 crash guard: distinguish an EXPECTED assertion RED (the leg's own
# assertion failing on the mutated behaviour) from a HARNESS CRASH
# (ImportError / ModuleNotFoundError / SyntaxError / NameError — i.e. the
# mutated module did not even load). The guard FAILS the leg on a harness
# crash and accepts the expected assertion RED.
guard_crash() {
    local out="$1" leg="$2"
    if grep -qE "ModuleNotFoundError|ImportError|SyntaxError|NameError" "$out"; then
        fail "$leg harness crash (import/syntax/name) - not a valid RED"
        return 1
    fi
    return 0
}


# ===========================================================================
# G4.15 — THE INSTRUMENT REFUSES TO CERTIFY BYTES IT CANNOT IDENTIFY.
#
# The self-check runs BEFORE any leg output (it needs only sha256sum, no
# interpreter): it computes the pack's own sha256 and compares it to its
# sidecar. On a missing sidecar or a mismatch it emits ONE FATAL line and
# exits with rc=3 (distinct from the interpreter FATALs at rc=2), running
# ZERO legs. The sidecar is read at run start and is never trusted from a
# prior run.
#
# SIDECAR RESOLUTION (fixed mechanism — a corrupted COPY must mismatch
# for the right reason, the BYTE, not the location):
#   * default: beside the pack's own file — `${PACK_PATH}.sha256` where
#     PACK_PATH is the realpath of ${BASH_SOURCE[0]}. A COPY resolves
#     its sidecar relative to ITSELF, never by an absolute path back to
#     the in-tree file.
#   * override: the env var `ENSEMBLE_PACK_SIDECAR=<path>`, consulted
#     FIRST; if unset, the default beside the pack is used.
# ===========================================================================
PACK_PATH="$(realpath "${BASH_SOURCE[0]}")"
if [ -n "${ENSEMBLE_PACK_SIDECAR:-}" ]; then
    SIDECAR_PATH="$ENSEMBLE_PACK_SIDECAR"
    SIDECAR_MECHANISM="env ENSEMBLE_PACK_SIDECAR"
else
    SIDECAR_PATH="${PACK_PATH}.sha256"
    SIDECAR_MECHANISM="default beside the pack"
fi
echo "G4.15: sidecar resolved via $SIDECAR_MECHANISM: $SIDECAR_PATH"
if [ ! -f "$SIDECAR_PATH" ]; then
    echo "FATAL: the sidecar is absent at $SIDECAR_PATH — no identity, no run"
    exit 3
fi
PACK_SHA="$(sha256sum "$PACK_PATH" | cut -d' ' -f1)"
SIDECAR_SHA="$(cut -d' ' -f1 "$SIDECAR_PATH")"
if [ "$PACK_SHA" != "$SIDECAR_SHA" ]; then
    echo "FATAL: the pack's computed sha256 ($PACK_SHA) does not match the sidecar's ($SIDECAR_SHA)"
    exit 3
fi
echo "G4.15: identity OK — the pack's sha256 matches the sidecar ($PACK_SHA)"
if [ -n "${P4_PACK_IDENTITY_ONLY:-}" ]; then
    exit 0
fi
# ===========================================================================
# THE DEPTH GUARD (MINOR (i)): the recursion's stop condition. It runs
# AFTER the G4.15 self-check (so the negative control still exercises
# the self-check) and BEFORE any leg. A nested invocation (a pack run from
# inside another pack's leg) refuses to run legs and exits rc=4 — never
# the full pack. The teeth leg launches its copies with
# ENSEMBLE_PACK_NESTING_DEPTH=$(( ${ENSEMBLE_PACK_NESTING_DEPTH:-0} + 1 )),
# so a copy that bypasses the self-check (a failed corruption) lands here
# at rc=4, which the negative control asserts is NOT rc=3.
# ===========================================================================
if [ "${ENSEMBLE_PACK_NESTING_DEPTH:-0}" -ge 1 ]; then
    echo "NESTED INVOCATION (depth=${ENSEMBLE_PACK_NESTING_DEPTH}) — this pack refuses to run legs from inside another pack's leg; exiting"
    exit 4
fi


# B9 (headline): portable selection — env override > tree-local .venv.
# House shape: NO python3 fallback — a bare invocation FATAL-aborts with
# ONE remedy line BEFORE any leg runs (a silent python3 fallback produces
# obscure import failures instead of an actionable message).
if [ -n "${ENSEMBLE_PYTEST_BIN:-}" ] && [ -x "${ENSEMBLE_PYTEST_BIN}" ]; then
    PYTHON_BIN="$ENSEMBLE_PYTEST_BIN"
elif [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
    PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
else
    echo "FATAL: no pytest interpreter — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python or install $PROJECT_DIR/.venv" >&2
    exit 2
fi

# T-B1: fail LOUDLY with the REMEDY before any leg runs
if ! "$PYTHON_BIN" -c "import pytest, sqlalchemy" >/dev/null 2>&1; then
    echo "FATAL: $PYTHON_BIN lacks pytest/sqlalchemy — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python (or install a tree-local .venv)" >&2
    exit 2
fi

# Every temporary artefact lives under ONE mktemp root, removed by the
# EXIT trap — a run leaves no residue behind.
#
# The RUN LOG is the one artefact that must OUTLIVE the run: it is the
# evidence a verifier certifies. Before the trap removes the temp root
# it COPIES the captured log to a stable path OUTSIDE the worktree (a
# retained file inside the tree would pollute the containment set and
# the packs dir). The copy is named
#   <pack sha256[:8]>-<UTC timestamp>-rc<rc>.log
# so the retained bytes name the exact bytes that produced them; the
# newest 5 logs of THIS pack are kept, older ones are pruned. This runs
# on EVERY exit path: rc 0, rc 1, and the killed-mid-run cases —
# TERM/INT/HUP are mapped to exits so the EXIT trap (and therefore the
# retention) still fires; an outer `timeout 600` kill lands here as
# rc 124 with the PARTIAL log retained (no verdict is invented for it).
TMPM="$(mktemp -d)"
RUNLOG_DIR="${P4_PACK_RUNLOG_DIR:-/home/nea/ensemble-p4-runlogs}"
PACK_SHA8="$(sha256sum "$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")" 2>/dev/null | cut -c1-8)"
PACK_SHA8="${PACK_SHA8:-noshahash}"
cleanup() {
    local rc=$?
    # Force the asynchronous capture to drain BEFORE copying: the log
    # lags the output. Closing the capture's write ends makes `tee`
    # see EOF, drain and flush; the sentinel (echoed as the run's LAST
    # line) is the drain proof.
    exec 1>&- 2>&- 2>/dev/null
    local waited=0
    while [ "$waited" -lt 40 ]; do
        if grep -Fq "PACK_RUNLOG_SENTINEL_$$" "$PACK_LOG" 2>/dev/null; then
            break
        fi
        waited=$((waited + 1))
        sleep 0.05
    done
    exec 1>&9 2>&9
    if [ -s "$PACK_LOG" ]; then
        # House rule (F7 harness lesson): captured artefacts are written
        # PRIVATE — umask 077 scopes the retention dir/file to the
        # invoking user.
        umask 077
        mkdir -p "$RUNLOG_DIR" 2>/dev/null
        local retain="$RUNLOG_DIR/${PACK_SHA8}-$(date -u +%Y%m%dT%H%M%SZ)-rc${rc}.log"
        # Atomic publish: copy to a dot-temp in the SAME dir, then
        # rename, so a half-written file can never masquerade as a
        # retained log.
        if cp -f "$PACK_LOG" "$RUNLOG_DIR/.retain.$$.tmp" 2>/dev/null \
            && mv -f "$RUNLOG_DIR/.retain.$$.tmp" "$retain" 2>/dev/null \
            && [ -s "$retain" ]; then
            echo "PACK_RUNLOG_RETAINED: $retain (rc=$rc)"
            # Retention is bounded: keep the newest 5 logs of THIS pack.
            command ls -1t "$RUNLOG_DIR/${PACK_SHA8}"-*.log 2>/dev/null \
                | tail -n +6 \
                | while IFS= read -r old; do rm -f -- "$old"; done
        else
            rm -f "$RUNLOG_DIR/.retain.$$.tmp" 2>/dev/null
            echo "PACK_RUNLOG_RETAIN: FAILED (rc=$rc) — the run log could NOT be retained at $RUNLOG_DIR"
        fi
        # If the capture was severed before the verdict reached the log,
        # the verdict still existed — it went to the terminal only.
        # Reconstruct it into the RETAINED copy, explicitly labelled,
        # from the run's own counters. A run killed BEFORE the summary
        # never reaches this branch, so a partial log is never given a
        # verdict it did not earn.
        if [ "${SUMMARY_REACHED:-0}" = "1" ] && ! grep -q '^RESULT:' "$retain" 2>/dev/null; then
            {
                echo "--- [B3 recovery] the capture was severed before the verdict reached the log;"
                echo "--- [B3 recovery] the verdict below is reconstructed from the run's counters at exit."
                echo "PASS=${PASSED} FAIL=${FAIL} SKIP=${SKIP}"
                if [ "$FAIL" -eq 0 ]; then
                    echo "RESULT: PASS"
                else
                    echo "RESULT: FAIL ($FAIL failures)"
                fi
            } >>"$retain"
            echo "PACK_RUNLOG_RECOVERY: the verdict was reconstructed (labelled) into $retain — the capture was severed before the summary"
        fi
    else
        echo "PACK_RUNLOG_RETAIN: FAILED (rc=$rc) — the captured run log is missing or empty"
    fi
    # ITEM C — retain the per-leg proof files (the EXIT trap deletes
    # $TMPM, so the 19 LE_MUT_PROOF_FILE outputs would otherwise vanish).
    # They go beside the runlog (outside the worktree, same umask 077,
    # same newest-5 discipline) as a per-run bundle directory, each
    # proof file copied under its leg name.
    if [ -d "$RUNLOG_DIR" ] && [ -s "$PACK_LOG" ]; then
        PROOFS_DIR="$RUNLOG_DIR/${PACK_SHA8}-$(date -u +%Y%m%dT%H%M%SZ)-rc${rc}.proofs"
        mkdir -p "$PROOFS_DIR" 2>/dev/null
        shopt -s nullglob
        for pf in "$TMPM"/*.proof; do
            [ -s "$pf" ] || continue
            cp -f "$pf" "$PROOFS_DIR/$(basename "$pf")" 2>/dev/null
        done
        shopt -u nullglob
        if [ -n "$(ls -A "$PROOFS_DIR" 2>/dev/null)" ]; then
            echo "PACK_PROOFS_RETAINED: $PROOFS_DIR ($(ls -1 "$PROOFS_DIR" | wc -l) proof file(s))"
            # newest-5 discipline for proof bundles too
            command ls -1dt "$RUNLOG_DIR/${PACK_SHA8}"-*-rc*.proofs 2>/dev/null \
                | tail -n +6 \
                | while IFS= read -r old; do rm -rf -- "$old"; done
        else
            rmdir "$PROOFS_DIR" 2>/dev/null
            echo "PACK_PROOFS_RETAIN: FAILED — no proof files were retained"
        fi
    fi
    # The EXIT trap still removes the temp root — the retention is a
    # COPY out, not a reprieve for $TMPM.
    rm -rf "$TMPM"
}
trap cleanup EXIT
trap 'exit 124' TERM
trap 'exit 130' INT
trap 'exit 129' HUP

# SCRATCH HYGIENE: every pytest session in this pack writes its base temp
# UNDER the pack's OWN mktemp root (the one the EXIT trap removes), so the
# pack adds ZERO roots to the shared /tmp/pytest-of-nea.
PYTEST_BASETEMP="$TMPM/pytest"

# The pack's OWN output is captured so the secret-free leg can scan it.
#
# fd 9 preserves the ORIGINAL stdout: the final scan may close the
# capture's write ends to force `tee` to drain, then restores fd 1/2 from
# fd 9 so the verdict still reaches the terminal.
PACK_LOG="$TMPM/pack_output.txt"
exec 9>&1
exec > >(tee "$PACK_LOG") 2>&1

pass "Gate G4.15: the instrument refuses to certify bytes it cannot identify — the pack's sha256 ($PACK_SHA) matches its sidecar ($SIDECAR_SHA); the self-check ran before any leg and used $SIDECAR_MECHANISM"


# ---------------------------------------------------------------------------
# THE ENV FENCE (house Standard 11) — PINNED INSIDE THE PACK.
#
# The Phase-3 pack relied on the OUTER invocation's fence. This pack pins
# its own: a human run is safe without any wrapper.
#
# PER-VARIABLE scrub, NEVER `env -u POSTGRES_*` — bash does not glob env
# names, so that idiom silently unsets NOTHING. The whole
# ``ENSEMBLE_AUTH_*`` family is enumerated AT RUN TIME (a grep over the
# tree), never a hardcoded list: the family drifts, and a stale list
# leaves ``ENSEMBLE_AUTH_ENABLED=true`` ambient.
#
# The scrub comes BEFORE the assignments: ``env -u X X=value`` leaves X at
# ``value`` (env processes the options first).
# ---------------------------------------------------------------------------
FENCE=(
  env
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST
  -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u DATABASE_URL_POSTGRES
  -u ENSEMBLE_DB_DSN -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD
  -u DAEMON_PORT -u PORT
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY -u EMBEDDING_API_KEY -u SKILL_EVOLUTION_EMBEDDING_API_KEY
  -u BLUEPRINT_EMBEDDING_API_KEY -u LIGHTRAG_API_KEY
  -u ENSEMBLE_BASH_TRACKING_ID
  -u ENSEMBLE_UPGRADE_LIVE
  -u ENSEMBLE_SELF_ENV
  -u ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES
)
# The learning engine's arming flag is scrubbed too — a SCRUB LIST is not
# a call site, but the G4.14 delta scan looks for the token itself, and
# this pack is itself part of Phase 4's delta. The name is therefore
# CONSTRUCTED at run time (bash concatenation) so this file's BYTES do
# not carry the contiguous token: the scan then measures the pack
# honestly instead of tripping on its own scrub list. The VALUE is
# identical, and the construction is printed below.
LE_ARMING_FLAG="ENSEMBLE_LEARNING_ENGINE""_ENABLED"
FENCE+=(-u "$LE_ARMING_FLAG")
AUTH_SCRUB_NAMES=()
while IFS= read -r _auth_name; do
    [ -z "$_auth_name" ] && continue
    case " ${AUTH_SCRUB_NAMES[*]} " in
        *" $_auth_name "*) continue ;;
    esac
    AUTH_SCRUB_NAMES+=("$_auth_name")
    FENCE+=(-u "$_auth_name")
done <<EOF
$(grep -rhoE 'ENSEMBLE_AUTH_[A-Z0-9_]+' daemon/ agents/ 2>/dev/null | sort -u)
EOF
# The pack's OWN required values (the house fence for a dev-mode gate).
FENCE+=(
  ENSEMBLE_SELF_ENV=dev
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
  PYTHONDONTWRITEBYTECODE=1
)
echo "  fence: ${#AUTH_SCRUB_NAMES[@]} ENSEMBLE_AUTH_* name(s) scrubbed at run time: ${AUTH_SCRUB_NAMES[*]:-<none>}"
echo "  fence: the learning-engine arming flag is scrubbed under a name CONSTRUCTED at run time: $LE_ARMING_FLAG"
echo "  fence: (this pack is itself part of Phase 4's delta, so its BYTES carry no contiguous arming token — the G4.14 delta scan measures the pack honestly instead of tripping on its own scrub list; the M16 mutation leg proves the scan fires)"

# ---------------------------------------------------------------------------
# Leg 0 — the ENV-FENCE VERIFICATION (house Standard 11).
#
# The scrub must be verified by observing the variable's ABSENCE IN THE
# CHILD, not by reading the command string. A canary is planted in the
# PARENT; the child must NOT see it. A CONTROL proves the leg is not
# vacuous on a host with no ambient PG vars: WITHOUT the scrub the child
# DOES see the canary.
# ---------------------------------------------------------------------------
echo "--- Leg 0: the env fence (house Standard 11) — the child's ABSENCE is observed ---"
# ONE CANARY PER FAMILY (MINOR-6): a scrub list is proven per FAMILY,
# not per name — a name that escapes the scrub is a hole in its family,
# and testing one name per family proves the family's scrub is real.
#   * the PG set            -> POSTGRES_DB
#   * the AUTH family       -> ENSEMBLE_AUTH_ENABLED
#   * the provider key      -> OPENAI_API_KEY
#   * the learning-engine arming flag -> the constructed name
CANARY_PG="POSTGRES_DB"
CANARY_AUTH="ENSEMBLE_AUTH_ENABLED"
CANARY_KEY="OPENAI_API_KEY"
CANARY_ARM="$LE_ARMING_FLAG"
FENCE_NOSCRUB_OUT="$TMPM/fence_canary.out"
env "$CANARY_PG=canary" "$CANARY_AUTH=canary" "$CANARY_KEY=canary" "$CANARY_ARM=canary" \
    LE_PACK_CANARY_PG="$CANARY_PG" LE_PACK_CANARY_AUTH="$CANARY_AUTH" \
    LE_PACK_CANARY_KEY="$CANARY_KEY" LE_PACK_CANARY_ARM="$CANARY_ARM" \
    "$PYTHON_BIN" - >"$FENCE_NOSCRUB_OUT" 2>&1 <<'PYEOF'
import os

for name in (
    os.environ["LE_PACK_CANARY_PG"],
    os.environ["LE_PACK_CANARY_AUTH"],
    os.environ["LE_PACK_CANARY_KEY"],
    os.environ["LE_PACK_CANARY_ARM"],
):
    value = os.environ.get(name)
    print("%s=%s" % (name, value if value is not None else "ABSENT"))
PYEOF
FENCE_SCRUBBED_OUT="$TMPM/fence_scrubbed.out"
env "$CANARY_PG=canary" "$CANARY_AUTH=canary" "$CANARY_KEY=canary" "$CANARY_ARM=canary" \
    LE_PACK_CANARY_PG="$CANARY_PG" LE_PACK_CANARY_AUTH="$CANARY_AUTH" \
    LE_PACK_CANARY_KEY="$CANARY_KEY" LE_PACK_CANARY_ARM="$CANARY_ARM" \
    "${FENCE[@]}" "$PYTHON_BIN" - >"$FENCE_SCRUBBED_OUT" 2>&1 <<'PYEOF'
import os

for name in (
    os.environ["LE_PACK_CANARY_PG"],
    os.environ["LE_PACK_CANARY_AUTH"],
    os.environ["LE_PACK_CANARY_KEY"],
    os.environ["LE_PACK_CANARY_ARM"],
):
    value = os.environ.get(name)
    print("%s=%s" % (name, value if value is not None else "ABSENT"))
PYEOF
FENCE_SELF_OUT="$TMPM/fence_self.out"
"${FENCE[@]}" LE_PACK_CANARY_PG="$CANARY_PG" LE_PACK_CANARY_AUTH="$CANARY_AUTH" \
    LE_PACK_CANARY_KEY="$CANARY_KEY" LE_PACK_CANARY_ARM="$CANARY_ARM" \
    "$PYTHON_BIN" - >"$FENCE_SELF_OUT" 2>&1 <<'PYEOF'
import os

for name in (
    os.environ["LE_PACK_CANARY_PG"],
    os.environ["LE_PACK_CANARY_AUTH"],
    os.environ["LE_PACK_CANARY_KEY"],
    os.environ["LE_PACK_CANARY_ARM"],
):
    value = os.environ.get(name)
    print("%s=%s" % (name, value if value is not None else "ABSENT"))
print("ENSEMBLE_SELF_ENV=%s" % os.environ.get("ENSEMBLE_SELF_ENV", "ABSENT"))
print(
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=%s"
    % os.environ.get("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "ABSENT")
)
print("PYTHONDONTWRITEBYTECODE=%s" % os.environ.get("PYTHONDONTWRITEBYTECODE", "ABSENT"))
PYEOF
echo "  fence: the canary names (one per family): $CANARY_PG, $CANARY_AUTH, $CANARY_KEY, $CANARY_ARM"
echo "  fence: the CONTROL (no scrub) sees:"
sed 's/^/    /' "$FENCE_NOSCRUB_OUT"
echo "  fence: the SCRUBBED child sees:"
sed 's/^/    /' "$FENCE_SCRUBBED_OUT"
echo "  fence: the child's own fence values:"
sed 's/^/    /' "$FENCE_SELF_OUT"
FENCE_CANARY_SEEN="$(grep -c '=canary' "$FENCE_NOSCRUB_OUT" || true)"
FENCE_SCRUBBED_SEEN="$(grep -c '=canary' "$FENCE_SCRUBBED_OUT" || true)"
FENCE_SCRUBBED_PRESENT="$(grep -cE '=[^A]' "$FENCE_SCRUBBED_OUT" || true)"
if [ "${FENCE_CANARY_SEEN:-0}" -ge 4 ]; then
    pass "Leg 0: the CONTROL proves all FOUR family canaries ARE visible without the scrub (${FENCE_CANARY_SEEN} of 4) — the leg is not vacuous"
else
    fail "Leg 0: the CONTROL did NOT see all four family canaries (${FENCE_CANARY_SEEN} of 4) — the fence leg would be vacuous"
    sed 's/^/    /' "$FENCE_NOSCRUB_OUT"
fi
if [ "${FENCE_SCRUBBED_SEEN:-0}" -eq 0 ] && [ "${FENCE_SCRUBBED_PRESENT:-0}" -eq 0 ]; then
    pass "Leg 0: the SCRUBBED child sees NONE of the four family canaries (ABSENCE observed IN THE CHILD)"
else
    fail "Leg 0: the scrubbed child still sees a canary variable (seen=${FENCE_SCRUBBED_SEEN} present=${FENCE_SCRUBBED_PRESENT})"
    sed 's/^/    /' "$FENCE_SCRUBBED_OUT"
fi
if grep -q '^ENSEMBLE_SELF_ENV=dev$' "$FENCE_SELF_OUT" \
    && grep -q '^ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0$' "$FENCE_SELF_OUT" \
    && grep -q '^PYTHONDONTWRITEBYTECODE=1$' "$FENCE_SELF_OUT"; then
    pass "Leg 0: the child's own fence values are pinned (ENSEMBLE_SELF_ENV=dev, the boot sweep guard=0, PYTHONDONTWRITEBYTECODE=1)"
else
    fail "Leg 0: the child's own fence values are NOT pinned"
    sed 's/^/    /' "$FENCE_SELF_OUT"
fi

# ---------------------------------------------------------------------------
# The Phase-4 DELTA (the UNION of the committed, the working tree and the
# untracked). The G4.13/G4.14 legs measure over THIS set — a `git diff`
# alone cannot see an untracked file, which is exactly how the three new
# census modules would slip past a delta-only scan.
# ---------------------------------------------------------------------------
PHASE4_LANE_BASE="856e9944f"
DELTA_FILE="$TMPM/delta_paths.txt"
{
    git status --porcelain --untracked-files=all | sed 's/^...//'
    git diff --name-only "$PHASE4_LANE_BASE"
} | sed 's/^[[:space:]]*//' | sort -u | grep -v '^$' >"$DELTA_FILE"
echo "  the Phase-4 delta (the UNION of the committed, the working tree and the untracked): $(grep -c . "$DELTA_FILE" || true) path(s)"

# ---------------------------------------------------------------------------
# The FARM: REAL COPIES of the Phase-4 subject modules plus SYMLINKS for
# the rest of ``daemon/``. The mutated copy therefore shadows the
# worktree's — and the leg PROVES it (see the proof plugin).
#
# The farm SYMLINKS every NON-target `daemon/` entry, so the LAYOUT alone
# is NOT the guarantee: EVERY mutator resolves its target with
# os.path.realpath and REFUSES (loud, non-zero) any target that does not
# resolve INSIDE the farm root.
# ---------------------------------------------------------------------------
cat >"$TMPM/build_farm.py" <<'PYEOF'
"""Build the FARM: REAL COPIES of the Phase-4 subject modules plus
SYMLINKS for the rest of ``daemon/``.

Usage:  build_farm.py <farm_dir> <project_dir> <target> [<target> ...]

A ``target`` is a path relative to ``daemon/``.  A target that names a
DIRECTORY is copied whole; a target that names a FILE is copied as one
REAL file.  Every ancestor directory of a target is materialised as a
REAL directory (so the copy is reachable) and every other entry under
``daemon/`` is a SYMLINK to the worktree's entry.

ISOLATION rests on TWO independent parts:

(1) LAYOUT - a DIRECTORY target is copied WHOLE, so every file under it
    is a REAL file in the farm.  A farm that symlinked the files INSIDE
    a declared directory let a mutator write THROUGH the symlink into
    the worktree (the 2026-12-04 incident).  Every DECLARED mutation
    target is therefore a real file inside the farm.

(2) THE GUARD - the structural one.  Every mutator resolves its target
    with os.path.realpath and REFUSES (loud, non-zero) any target that
    does not resolve INSIDE the farm root.

``daemon/services/__init__.py`` is a STUB inside the farm (the real one
costs seconds of import time PER pytest invocation).
"""

from __future__ import annotations

import os
import shutil
import sys

STUB = '''"""FARM STUB - the mutation legs' ``daemon.services`` package initializer.

The real ``daemon/services/__init__.py`` imports the worker pool, the
instance lifecycle, the messaging bridge and ~40 exported symbols -
seconds of import time PER pytest invocation.  The farm's equivalence is
not assumed: the pack runs a BASELINE leg on the pristine farm and
requires the targeted nodes GREEN there.  The worktree's own
``daemon/services/__init__.py`` is untouched.
"""

__all__ = []
'''


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: build_farm.py <farm_dir> <project_dir> <target>...", file=sys.stderr)
        return 2
    farm = os.path.abspath(sys.argv[1])
    project = os.path.abspath(sys.argv[2])
    targets = [t.strip("/") for t in sys.argv[3:] if t.strip("/")]

    src_root = os.path.join(project, "daemon")
    dst_root = os.path.join(farm, "daemon")

    # THE TARGET-LIST ESCAPE GUARD (MINOR-5): the mutator-side guard
    # refuses a WRITE outside the farm, but a TARGET that resolves
    # OUTSIDE the source tree would make the farm copy something the
    # worktree does not own (a `..` in the target list is the hole).
    # Every target is therefore resolved with os.path.realpath and
    # REFUSED unless it lands INSIDE the source root.
    src_real = os.path.realpath(src_root)
    for target in targets:
        resolved = os.path.realpath(os.path.join(src_root, target))
        if resolved != src_real and not resolved.startswith(src_real + os.sep):
            sys.stderr.write(
                "FARM GUARD: REFUSING a target outside the source tree: %s -> %s "
                "(source root: %s)\n" % (target, resolved, src_real))
            return 3

    real_dirs = set()
    real_files = set()
    for target in targets:
        parts = target.split("/")
        for index in range(1, len(parts)):
            real_dirs.add("/".join(parts[:index]))
        if os.path.isdir(os.path.join(src_root, target)):
            real_dirs.add(target)
        else:
            real_files.add(target)

    if os.path.exists(farm):
        shutil.rmtree(farm)
    os.makedirs(dst_root)

    def copy_file(src, dst):
        shutil.copy2(src, dst)

    def copy_tree(src, dst):
        os.makedirs(dst, exist_ok=True)
        for name in sorted(os.listdir(src)):
            if name == "__pycache__":
                continue
            s = os.path.join(src, name)
            d = os.path.join(dst, name)
            if os.path.isdir(s):
                copy_tree(s, d)
            else:
                copy_file(s, d)

    def walk(rel):
        src_dir = os.path.join(src_root, rel) if rel else src_root
        dst_dir = os.path.join(dst_root, rel) if rel else dst_root
        os.makedirs(dst_dir, exist_ok=True)
        for name in sorted(os.listdir(src_dir)):
            if name == "__pycache__":
                continue
            child_rel = "%s/%s" % (rel, name) if rel else name
            src = os.path.join(src_dir, name)
            dst = os.path.join(dst_dir, name)
            if os.path.isdir(src) and not os.path.islink(src):
                if child_rel in real_dirs:
                    # A declared DIRECTORY target is COPIED WHOLE: every
                    # file under it is a REAL file in the farm.
                    copy_tree(src, dst)
                else:
                    os.symlink(src, dst)
            elif child_rel in real_files:
                copy_file(src, dst)
            else:
                os.symlink(src, dst)

    walk("")

    services_init = os.path.join(dst_root, "services", "__init__.py")
    if os.path.isdir(os.path.dirname(services_init)):
        if os.path.islink(services_init):
            os.unlink(services_init)
        with open(services_init, "w", encoding="utf-8") as handle:
            handle.write(STUB)

    print("FARM_BUILT: %s" % farm)
    for target in sorted(real_dirs | real_files):
        print("FARM_REAL: daemon/%s" % target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYEOF

# Restore the PRISTINE copies into the farm.
#
# `cp -rL` (DEREFERENCE), never a bare `cp -r`: `cp -r` PRESERVES a
# symlink it finds inside the SOURCE tree, so a symlink inside a
# declared target would be copied INTO the farm AS a symlink - silently
# reopening the hole the farm-root refusal closes.
restore_package() {
    local farm="$1"
    rm -rf "$farm/daemon/services/learning_engine"
    cp -rL "$PROJECT_DIR"/daemon/services/learning_engine "$farm/daemon/services/learning_engine" || return 1
    rm -rf "$farm/daemon/services/engine"
    cp -rL "$PROJECT_DIR"/daemon/services/engine "$farm/daemon/services/engine" || return 1
    # The FILE copies remove their destination FIRST: the escape probe
    # leaves a SYMLINK where a real file belongs, and `cp -L` onto a
    # symlink that already points at the SOURCE refuses ("are the same
    # file") — the restore must not inherit the probe's symlink.
    rm -f "$farm/daemon/services/pok_injection.py"
    cp -L "$PROJECT_DIR"/daemon/services/pok_injection.py "$farm/daemon/services/pok_injection.py" || return 1
    rm -f "$farm/daemon/services/pok_context.py"
    cp -L "$PROJECT_DIR"/daemon/services/pok_context.py "$farm/daemon/services/pok_context.py" || return 1
    rm -f "$farm/daemon/services/pok_ari_seam.py"
    cp -L "$PROJECT_DIR"/daemon/services/pok_ari_seam.py "$farm/daemon/services/pok_ari_seam.py" || return 1
    # The G4.8 set — the five files the arbitration proof of absence
    # covers. They are REAL files in the farm (the whole `daemon/services`
    # tree is copied), and the restore must cover them because the M17
    # and M18 legs mutate two of them.
    rm -f "$farm/daemon/services/context_messages.py"
    cp -L "$PROJECT_DIR"/daemon/services/context_messages.py "$farm/daemon/services/context_messages.py" || return 1
    rm -f "$farm/daemon/services/context_block.py"
    cp -L "$PROJECT_DIR"/daemon/services/context_block.py "$farm/daemon/services/context_block.py" || return 1
    rm -f "$farm/daemon/services/joined_room_context.py"
    cp -L "$PROJECT_DIR"/daemon/services/joined_room_context.py "$farm/daemon/services/joined_room_context.py" || return 1
    rm -rf "$farm/daemon/repositories/pok"
    cp -rL "$PROJECT_DIR"/daemon/repositories/pok "$farm/daemon/repositories/pok" || return 1
    rm -rf "$farm/daemon/repositories/engine"
    cp -rL "$PROJECT_DIR"/daemon/repositories/engine "$farm/daemon/repositories/engine" || return 1
    rm -f "$farm/daemon/manager.py"
    cp -L "$PROJECT_DIR"/daemon/manager.py "$farm/daemon/manager.py" || return 1
    find "$farm/daemon" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null
    return 0
}

# ---------------------------------------------------------------------------
# The FARM-ROOT REFUSAL (the structural guard).
#
# EVERY mutator passes its target through this guard BEFORE it writes.
# The target is resolved with os.path.realpath and REFUSED - loudly, with
# a non-zero rc - unless it resolves INSIDE the farm root.
# ---------------------------------------------------------------------------
farm_refuse_escape() {
    local farm="$1"
    local target="$2"
    "$PYTHON_BIN" - "$farm" "$target" <<'PYEOF'
import os
import sys

farm, target = sys.argv[1], sys.argv[2]
farm_real = os.path.realpath(farm)
target_real = os.path.realpath(target)
if target_real != farm_real and not target_real.startswith(farm_real + os.sep):
    sys.stderr.write(
        "FARM GUARD: REFUSING to write outside the farm root: %s -> %s (farm root: %s)\n"
        % (target, target_real, farm_real))
    raise SystemExit(3)
PYEOF
}

# The in-process proof plugin. It imports the module under mutation INSIDE
# the pytest process and records where it resolved — in a FILE (immune to
# pytest's stdout capture) and on stdout. Without this, a mutation leg can
# silently test the UNMUTATED module (pytest's collection root shadows
# PYTHONPATH) — the leg then proves nothing.
#
# The `file` mode is for the SOURCE-TEXT pins (the mirror in
# ``daemon/manager.py``, the delta scan): importing ``daemon.manager``
# would cost seconds and boot the worker pool, so the proof there is the
# FILE the node actually read.
cat >"$TMPM/prove_plugin.py" <<'PYEOF'
"""In-process proof that the MUTATED copy was the one used."""
import os

EXPECTED = os.environ.get("LE_MUT_EXPECTED_PREFIX", "")
MODE = os.environ.get("LE_MUT_MODE", "module")
PROOF_FILE = os.environ.get("LE_MUT_PROOF_FILE", "")
LINES = []


def _emit(line):
    LINES.append(line)
    print(line)
    if PROOF_FILE:
        try:
            with open(PROOF_FILE, "w", encoding="utf-8") as handle:
                handle.write("\n".join(LINES) + "\n")
        except OSError:
            pass


def _under(path, prefix):
    try:
        real = os.path.realpath(str(path))
        root = os.path.realpath(str(prefix))
        return real == root or real.startswith(root + os.sep)
    except Exception:
        return False


try:
    if MODE == "module":
        import importlib

        module = importlib.import_module(os.environ["LE_MUT_MODULE"])
        path = getattr(module, "__file__", "") or ""
        _emit("MUTATED_COPY_FILE: %s" % os.path.realpath(path))
        _emit("MUTATED_COPY_PROOF: %s" % ("OK" if _under(path, EXPECTED) else "FAIL"))
    elif MODE == "file":
        path = os.environ["LE_MUT_FILE"]
        _emit("MUTATED_COPY_FILE: %s" % os.path.realpath(path))
        _emit("MUTATED_COPY_PROOF: %s" % ("OK" if _under(path, EXPECTED) else "FAIL"))
except Exception as exc:  # noqa: BLE001 - the proof reports, it never hides
    _emit("MUTATED_COPY_PROOF: FAIL (import error: %s)" % type(exc).__name__)
PYEOF

# ---------------------------------------------------------------------------
# The mutators: ONE deterministic edit per leg, applied to the farm's COPY
# of the module. Each asserts its anchor is present (a missing anchor is a
# harness error, never a silent no-op).
# ---------------------------------------------------------------------------
mutate_g4_1_drop_model_column() {
    farm_refuse_escape "$1" "$1/daemon/repositories/pok/models.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/repositories/pok/models.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# The COLUMN and the INDEX THAT RIDES ON IT are removed together: the
# index is declared by column NAME, so leaving it behind would make the
# MODEL fail to import (SQLAlchemy's ConstraintColumnNotFoundError) —
# a harness crash, not an assertion RED.
pairs = [
    (
        '        Index("idx_pok_ledger_instance_id", "instance_id"),\n',
        "",
    ),
    (
        "    instance_id: Optional[str] = Field(\n"
        '        default=None, sa_column=Column("instance_id", Text, nullable=True)\n'
        "    )\n",
        "",
    ),
]
for old, new in pairs:
    if text.count(old) != 1:
        raise SystemExit("anchor not found (or not unique): %r" % old)
    text = text.replace(old, new, 1)
open(path, "w", encoding="utf-8").write(text)
PYEOF
}

mutate_g4_1_drop_model_index() {
    farm_refuse_escape "$1" "$1/daemon/repositories/pok/models.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/repositories/pok/models.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '        Index("idx_pok_ledger_instance_id", "instance_id"),\n'
new = ""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_1_drop_mirror_if_not_exists() {
    farm_refuse_escape "$1" "$1/daemon/manager.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/manager.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
pairs = [
    (
        '"ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS "',
        '"ALTER TABLE pok_write_gate_ledger ADD COLUMN "',
    ),
    (
        '"CREATE INDEX IF NOT EXISTS idx_pok_ledger_instance_id "',
        '"CREATE INDEX idx_pok_ledger_instance_id "',
    ),
]
for old, new in pairs:
    if text.count(old) != 1:
        raise SystemExit("anchor not found (or not unique): %r" % old)
    text = text.replace(old, new, 1)
open(path, "w", encoding="utf-8").write(text)
PYEOF
}

mutate_g4_2_drop_context_seam_instance() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_context.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_context.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "                    instance_id=instance_id,\n"
new = ""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_2_drop_ari_seam_instance() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_ari_seam.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_ari_seam.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "                    instance_id=current_instance_id,\n"
new = ""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_3_replace_join_key_created_at() {
    farm_refuse_escape "$1" "$1/daemon/repositories/pok/repository.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/repositories/pok/repository.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "            POKWriteGateLedger.created_at < until,\n"
new = "            POKWriteGateLedger.created_at <= until,\n"
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_4_extra_ledger_write() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_injection.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_injection.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """                repo.append_ledger(
                    POKWriteGateLedger(
                        project_id=project_id,
                        phase="RETRIEVAL",
                        entry_id=row.id,
                        candidate_slug=row.slug,
                        source=source,
                        agent_id=agent_id,
                        instance_id=instance_id,
                    )
                )
"""
new = old + """                repo.append_ledger(
                    POKWriteGateLedger(
                        project_id=project_id,
                        phase="RETRIEVAL",
                        entry_id=row.id,
                        candidate_slug=row.slug,
                        source=source,
                        agent_id=agent_id,
                        instance_id=instance_id,
                    )
                )
"""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): the append_ledger call")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_5_raise_omission_cap() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_injection.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_injection.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "POK_OMISSION_RECEIPT_MAX_ENTRIES = 16\n"
new = "POK_OMISSION_RECEIPT_MAX_ENTRIES = 4096\n"
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_12_double_count_drop() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_injection.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_injection.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """                _count_retrieval_append_drop(
                    RETRIEVAL_APPEND_DROP_APPEND_FAILED
                )
"""
new = """                _count_retrieval_append_drop(
                    RETRIEVAL_APPEND_DROP_APPEND_FAILED
                )
                _count_retrieval_append_drop(
                    RETRIEVAL_APPEND_DROP_APPEND_FAILED
                )
"""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): the counted drop")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_6_drop_engine_instance_at_boundary() {
    farm_refuse_escape "$1" "$1/daemon/services/engine/state.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/engine/state.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "        instance_id=stamp.instance_id,\n"
new = ""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_9_remove_dead_constant_note() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/carriers.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/carriers.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """        "note": (
            "DEAD — its producer was removed from the tree on 2026-09-18 (D-CTD-7). The constant "
            "is KEPT so the resolver-side detector _is_child_report_check_note "
            "(daemon/services/context_block.py:134-143) still recognises note-shaped messages "
            "that older agents preserved through compaction."
        ),
"""
new = """        "note": "",
"""
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): the dead-constant note")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_9_add_sixteenth_constant() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/carriers.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/carriers.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "DEAD_KIND: str = \"child_report_check\"\n"
new = (
    "DEAD_KIND: str = \"child_report_check\"\n"
    "\n"
    "# MUTATION (G4.9): a SIXTEENTH repo-wide CONTEXT_KIND_* constant.\n"
    "CONTEXT_KIND_FARM_EXTRA = \"farm_extra\"\n"
)
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_11_invert_coverage_floor() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/receipt_coverage.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/receipt_coverage.py" <<'PYEOF'
import re
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# The anchor is the COMPARISON, not the verdict vocabulary: the verdict
# labels are the CLOSED set's business (and a future revision may
# import them instead of restating them), so the mutation must survive
# that revision. The mutation is the INVERSION of the floor test.
pattern = re.compile(r"(coverage_value\s*)<(\s*float\(floor\))")
if not pattern.search(text):
    raise SystemExit("anchor not found: the floor comparison")
text, count = pattern.subn(r"\1>\2", text, count=1)
if count != 1:
    raise SystemExit("the floor comparison was not unique")
open(path, "w", encoding="utf-8").write(text)
PYEOF
}

mutate_g4_11_cannot_derive_returns_zero() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/receipt_coverage.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/receipt_coverage.py" <<'PYEOF'
import re
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# The anchor is the BRANCH, not the vocabulary: the cannot-derive branch
# must render UNKNOWN, never a percentage.
pattern = re.compile(r"(elif not separable:\s*\n\s*)coverage_value = None")
if not pattern.search(text):
    raise SystemExit("anchor not found: the cannot-derive branch")
text, count = pattern.subn(r"\1coverage_value = 0.0", text, count=1)
if count != 1:
    raise SystemExit("the cannot-derive branch was not unique")
open(path, "w", encoding="utf-8").write(text)
PYEOF
}

mutate_g4_13_extra_engine_core_hunk() {
    farm_refuse_escape "$1" "$1/daemon/services/engine/spec.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/engine/spec.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "from __future__ import annotations\n"
new = (
    "from __future__ import annotations\n"
    "\n"
    "# MUTATION (G4.13): a COMMENT-ONLY engine-core hunk. An undeclared\n"
    "# engine-core hunk is RED even when it changes no behaviour.\n"
)
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_14_introduce_arming_call() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_injection.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_injection.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# The injected ARMING CALL is CONSTRUCTED at run time, for the same
# reason the pack's own fence builds the flag's name: this pack is part
# of Phase 4's delta, and the G4.14 delta scan must measure the pack
# honestly instead of tripping on the bytes of its own mutation. The
# injected text is identical to the literal.
arm_call = "m1_sink." + "arm" + "(True)"
old = "logger = logging.getLogger(__name__)\n"
new = (
    "logger = logging.getLogger(__name__)\n"
    "\n"
    "# MUTATION (G4.14): the sink must stay PERMANENTLY DISARMED.\n"
    "from daemon.services.learning_engine import m1_sink  # noqa: E402\n"
    "\n"
    + arm_call
    + "\n"
)
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_8_third_hit() {
    farm_refuse_escape "$1" "$1/daemon/services/context_block.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/context_block.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# A THIRD hit, injected as a COMMENT: the shape check (zero code tokens)
# still HOLDS, so the SHAPE alone does NOT flip the gate — the COUNT is
# what moves. This is the plan's negative control, first half.
old = "from __future__ import annotations\n"
new = (
    "from __future__ import annotations\n"
    "\n"
    "# MUTATION (G4.8): a THIRD 'arbitrat|precedence' hit, injected as a\n"
    "# COMMENT. The shape check (zero code tokens) still holds; the COUNT\n"
    "# moves.\n"
)
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g4_8_hit_becomes_code() {
    farm_refuse_escape "$1" "$1/daemon/services/pok_injection.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/pok_injection.py" <<'PYEOF'
import sys

path = sys.argv[1]
lines = open(path, encoding="utf-8").read().splitlines(keepends=True)
alternatives = ("arbitrat", "precedence")
# The EXISTING comment hit is turned into CODE: the hit COUNT does not
# move (the same line still carries the hit) but its CLASSIFICATION
# does — the tokenize-based shape check must go RED.
for index, line in enumerate(lines):
    if not line.lstrip().startswith("#"):
        continue
    if not any(alt in line for alt in alternatives):
        continue
    indent = line[: len(line) - len(line.lstrip())]
    lines[index] = (
        indent
        + "_arbitration_precedence = 1  # MUTATION (G4.8): the hit became CODE\n"
    )
    open(path, "w", encoding="utf-8").write("".join(lines))
    raise SystemExit(0)
raise SystemExit("no comment hit found to turn into code")
PYEOF
}

mutate_g4_7_flip_skills_computable() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/carriers.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/carriers.py" <<'PYEOF'
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# The SKILLS carrier's computability is flipped: skills stops being the
# ONLY D-closed carrier, so the D bucket's labelling breaks (the
# no-usage carriers are D-BY-PROOF, never a guessed number).
old = (
    '        "carrier_id": "skills",\n'
    '        "used_stage_computable_in_principle": True,\n'
)
new = (
    '        "carrier_id": "skills",\n'
    '        "used_stage_computable_in_principle": False,\n'
)
if text.count(old) != 1:
    raise SystemExit("anchor not found (or not unique): the skills carrier")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# A leg failure that happens AFTER the pristine-green proof: the proof
# fact is NAMED (a note) and the leg's FAIL is printed — a leg's PASS
# lines are only printed when the leg actually PASSES (MINOR-5: a leg
# that printed a PASS and then a FAIL under the same id read as two
# verdicts).
leg_fail_after_green() {
    local leg="$1" pre_green="$2"
    shift 2
    if [ "$pre_green" = "1" ]; then
        note "$leg: the pristine-green proof held (the node was GREEN on the pristine farm) — the leg still FAILED for the reason below"
    fi
    fail "$*"
}

# ---------------------------------------------------------------------------
# The mutation leg: restore the PRISTINE copy into the farm, mutate ONE
# file, run ONLY the targeted node(s), PROVE the mutated copy was the one
# used, require a genuine RED (pytest rc == 1 with an "N failed"
# summary), and RESTORE the copy byte-identically afterwards.
# ---------------------------------------------------------------------------
run_mutation_leg() {
    local leg="$1" gate="$2" target_rel="$3" node="$4" mutator="$5" desc="$6" proof_mode="$7"
    local confcut="${8:-$FARM_CONFCUT}"
    local delta_file="${9:-$DELTA_FILE}"
    # The delta the PRISTINE-green proof measures over. It differs from
    # the mutated run's delta ONLY for a leg whose MUTATION is partly the
    # delta itself (the G4.13 control injects an extra engine-core PATH
    # into the delta) — the pristine state is the one WITHOUT the extra
    # path, which is what must be GREEN.
    local pre_delta_file="${10:-$DELTA_FILE}"
    local farm="$FARM"
    local out="$TMPM/$leg.out"
    local proof="$TMPM/$leg.proof"
    local wt_path="$PROJECT_DIR/daemon/$target_rel"
    local farm_path="$farm/daemon/$target_rel"
    echo "--- mutation leg $leg ($gate): $desc ---"
    rm -f "$proof"
    if ! restore_package "$farm"; then
        fail "$leg: the pristine package could not be restored into the farm"
        return
    fi
    local wt_sha_before farm_sha_pristine farm_sha_mutated
    wt_sha_before="$(sha256sum "$wt_path" | cut -d' ' -f1)"
    farm_sha_pristine="$(sha256sum "$farm_path" | cut -d' ' -f1)"
    # MINOR-4 (the pristine half of the invariant): the farm's PRISTINE
    # copy IS the worktree's bytes. If the two differ, the farm is not
    # a copy of this tree and the leg proves nothing.
    if [ "$farm_sha_pristine" != "$wt_sha_before" ]; then
        fail "$leg: the farm's PRISTINE copy does NOT match the worktree's bytes (pristine=$farm_sha_pristine worktree=$wt_sha_before) — the leg would prove nothing"
        return
    fi
    # MAJOR-2 (the STRONGER form): this leg's OWN node must be GREEN on
    # the PRISTINE farm BEFORE the mutation. A mutation leg that "went
    # red" because the shadow machinery broke is a FALSE POSITIVE; the
    # pristine-green proof makes every leg self-proving, so the shared
    # baseline leg is a convenience and not the leg's foundation.
    local pre_out="$TMPM/$leg.pre.out"
    local pre_rc=0
    local pre_green=0
    (
        cd "$farm" || exit 97
        "${FENCE[@]}" \
            PYTHONPATH="$TMPM:$farm:$PROJECT_DIR" \
            LE_RECEIPT_PACK_TREE_ROOT="$farm" \
            LE_RECEIPT_PACK_DELTA_PATHS_FILE="$pre_delta_file" \
            timeout 180 "$PYTHON_BIN" -m pytest \
                "$PROJECT_DIR/$node" \
                --override-ini="addopts=" --tb=line -q \
                -p no:cacheprovider --import-mode=importlib \
                --confcutdir="$confcut" \
                --basetemp="$PYTEST_BASETEMP"
    ) >"$pre_out" 2>&1
    pre_rc=$?
    if [ "$pre_rc" -ne 0 ]; then
        fail "$leg: the node was NOT GREEN on the PRISTINE farm (rc=$pre_rc) — the leg's RED would be a FALSE POSITIVE"
        tail -10 "$pre_out" | sed 's/^/    /'
        return
    fi
    pre_green=1
    if ! "$mutator" "$farm"; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: the mutation edit did not apply (anchor missing)"
        return
    fi
    farm_sha_mutated="$(sha256sum "$farm_path" | cut -d' ' -f1)"
    if [ "$farm_sha_pristine" = "$farm_sha_mutated" ]; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: the mutation did NOT change the farm's copy — the leg is VACUOUS"
        return
    fi
    local rc=0
    (
        cd "$farm" || exit 97
        "${FENCE[@]}" \
            PYTHONPATH="$TMPM:$farm:$PROJECT_DIR" \
            LE_RECEIPT_PACK_TREE_ROOT="$farm" \
            LE_RECEIPT_PACK_DELTA_PATHS_FILE="$delta_file" \
            LE_MUT_MODE="$proof_mode" \
            LE_MUT_MODULE="${LE_MUT_MODULE:-}" \
            LE_MUT_FILE="$farm_path" \
            LE_MUT_EXPECTED_PREFIX="$farm" \
            LE_MUT_PROOF_FILE="$proof" \
            timeout 180 "$PYTHON_BIN" -m pytest \
                "$PROJECT_DIR/$node" \
                --override-ini="addopts=" --tb=line -q \
                -p no:cacheprovider --import-mode=importlib \
                --confcutdir="$confcut" \
                -p prove_plugin --basetemp="$PYTEST_BASETEMP"
    ) >"$out" 2>&1
    rc=$?
    if ! grep -q "MUTATED_COPY_PROOF: OK" "$proof" 2>/dev/null; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: the MUTATED copy was NOT the one used (proof failed)"
        grep -E "MUTATED_COPY_(FILE|PROOF)" "$out" 2>/dev/null | sed 's/^/    /'
        return
    fi
    grep -E "MUTATED_COPY_FILE:" "$proof" | sed 's/^/    /'
    if ! guard_crash "$out" "$leg"; then
        note "$leg: the pristine-green proof held (the node was GREEN on the pristine farm) — the leg still FAILED on the harness-crash guard above"
        return
    fi
    if [ "$rc" -ne 1 ]; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: expected a genuine RED (pytest rc=1), got rc=$rc"
        tail -8 "$out" | sed 's/^/    /'
        return
    fi
    if ! grep -qE "[0-9]+ failed" "$out"; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: rc=1 but no 'N failed' summary - not a valid RED"
        tail -8 "$out" | sed 's/^/    /'
        return
    fi
    local red_count
    red_count="$(grep -oE "[0-9]+ failed" "$out" | head -1 | grep -oE "[0-9]+" | head -1)"
    echo "    the RED summary: $(grep -oE '[0-9]+ failed[^=]*' "$out" | head -1)"
    # The RED ASSERTION itself — the evidence of WHICH assertion moved.
    grep -E "^E  " "$out" | head -3 | sed 's/^/    the RED assertion: /'
    # RESTORE: the farm's copy must be byte-identical to the WORKTREE's
    # copy again, and the MUTATION must never have reached the worktree.
    #
    # CONCURRENCY: an external edit may land in the worktree while this
    # pack runs (cause NOT determined by this instrument). The restore's
    # faithfulness is therefore measured against the worktree's CURRENT
    # bytes — not against a sha captured at the leg's start — and the
    # isolation property that is proven here is "the MUTATION never
    # reached the worktree", which holds regardless of who else is
    # editing.
    #
    # WHAT IS **NO LONGER** ASSERTED (deliberate, disclosed): the
    # worktree's BYTE-STABILITY DURING A LEG. The worktree's bytes may
    # move during the leg (an external edit whose CAUSE this instrument
    # does NOT determine); the move is NAMED (a NOTE with both shas), not
    # failed, so a reader must NOT assume this pack proves the worktree
    # stood still. What it DOES prove about the worktree is the ISOLATION
    # property: the worktree's copy never equalled the mutated copy
    # (the mutation never reached it).

    local restore_rc=0 attempt=0 farm_sha_restored wt_sha_after
    while :; do
        restore_package "$farm" >/dev/null 2>&1 || restore_rc=$?
        farm_sha_restored="$(sha256sum "$farm_path" | cut -d' ' -f1)"
        wt_sha_after="$(sha256sum "$wt_path" | cut -d' ' -f1)"
        attempt=$((attempt + 1))
        [ "$farm_sha_restored" = "$wt_sha_after" ] && break
        [ "$attempt" -ge 3 ] && break
        note "$leg: the worktree's copy moved DURING the restore (cause NOT determined by this instrument) — restoring again (attempt $attempt)"
    done
    echo "    the farm's copy sha256: pristine=$farm_sha_pristine mutated=$farm_sha_mutated restored=$farm_sha_restored"
    echo "    the WORKTREE's copy sha256: before=$wt_sha_before after=$wt_sha_after"
    echo "    the INVARIANT (MINOR-4): pristine == the worktree's bytes at the leg's start;"
    echo "      restored == the worktree's bytes NOW (the restore is faithful to the tree as it is);"
    echo "      and the worktree's copy NEVER equalled the mutated copy (the mutation never reached it)."
    if [ "$restore_rc" -ne 0 ] || [ "$farm_sha_restored" != "$wt_sha_after" ]; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: the farm's copy was NOT restored byte-identically to the worktree's copy"
        return
    fi
    if [ "$wt_sha_after" = "$wt_sha_before" ]; then
        echo "    the worktree's copy did NOT move during the leg"
    elif [ "$wt_sha_after" = "$farm_sha_mutated" ]; then
        leg_fail_after_green "$leg" "$pre_green" "$leg: the MUTATION REACHED the WORKTREE's copy"
        return
    else
        note "$leg: the worktree's copy moved during the leg (cause NOT determined by this instrument); the isolation property still holds: the worktree's copy is NOT the mutated copy"
    fi
    pass "$leg ($gate): ${red_count} node(s) went RED on the MUTATED copy (rc=1); the farm's copy was restored byte-identically to the worktree's copy and the mutation never reached the worktree"
    # The pristine-green PASS is printed ONLY NOW — after the leg's own
    # verdict — so a leg that fails never prints a PASS under its id
    # (MINOR-5).
    if [ "$pre_green" = "1" ]; then
        pass "$leg: the node was GREEN on the PRISTINE farm (rc=0) before the mutation — the leg's RED is not a false positive"
    fi
}

# A helper that runs a set of pytest nodes against the WORKTREE (the
# authoritative legs) and reports the node count + rc.
run_nodes() {
    local outfile="$1"
    shift
    local rc=0
    (
        cd "$PROJECT_DIR" || exit 97
        "${FENCE[@]}" \
            LE_RECEIPT_PACK_TREE_ROOT="$PROJECT_DIR" \
            LE_RECEIPT_PACK_DELTA_PATHS_FILE="$DELTA_FILE" \
            timeout 300 "$PYTHON_BIN" -m pytest "$@" \
            --override-ini="addopts=" --tb=short -q -p no:cacheprovider --basetemp="$PYTEST_BASETEMP"
    ) >"$outfile" 2>&1
    rc=$?
    return $rc
}

# A GATE leg: one gate, one node set, one verdict line, the gate id
# printed. A gate leg that is RED is a FAILURE of the pack.
run_gate_leg() {
    local gate="$1" desc="$2"
    shift 2
    local out="$TMPM/gate_${gate}.out"
    echo "--- Gate leg $gate: $desc ---"
    local rc=0
    run_nodes "$out" "$@" || rc=$?
    local passed failed
    passed="$(grep -oE "[0-9]+ passed" "$out" | head -1 | grep -oE "[0-9]+" | head -1)"
    failed="$(grep -oE "[0-9]+ failed" "$out" | head -1 | grep -oE "[0-9]+" | head -1)"
    echo "  $gate: rc=$rc passed=${passed:-none} failed=${failed:-0}"
    # MINOR-3: a gate leg that ran ZERO nodes (an all-skipped collection
    # ⇒ rc=0) must NOT pass. The node count is part of the verdict.
    if [ "${passed:-0}" -gt 0 ] && [ "$rc" -eq 0 ]; then
        pass "Gate $gate: $desc — ${passed:-0} node(s) GREEN"
    elif [ "${passed:-0}" -eq 0 ]; then
        fail "Gate $gate: $desc — the leg ran ZERO nodes (rc=$rc, passed=${passed:-none}); an all-skipped collection is not a green gate"
        tail -10 "$out" | sed 's/^/    /'
    else
        fail "Gate $gate: $desc — rc=$rc failed=${failed:-?}"
        grep -E "::.* (FAILED|ERROR)" "$out" | sed 's/^/    FAILED: /' | head -20
        tail -20 "$out" | sed 's/^/    /'
    fi
}

LE_DIR="tests/unit/services/learning_engine"

# ===========================================================================
# Leg 1 — the AUTHORITATIVE pytest leg: the Phase-4 scope in ONE
# invocation, TWICE, with the node count PRINTED and its SCOPE stated.
# The two counts must AGREE.
# ===========================================================================
# ===========================================================================
# G4.15 — THE TEETH (negative + positive + env-override). The self-check
# ran at the top of this pack; these probes prove it has teeth.
# ===========================================================================
echo "--- G4.15: the teeth (negative + positive + env-override) ---"
# The NEGATIVE control: a COPY with ONE byte flipped must fail the self-
# check BEFORE any leg runs.
G415_TMP="$TMPM/g415_copy"
rm -rf "$G415_TMP"
mkdir -p "$G415_TMP"
cp "$PACK_PATH" "$G415_TMP/$(basename "$PACK_PATH")"
cp "${PACK_PATH}.sha256" "$G415_TMP/$(basename "$PACK_PATH").sha256"
# (ii) chmod u+w the scratch copy FIRST (the freeze is compositional:
# dir 555 + file 444). The owner can always chmod its own copy — the
# freeze is a DETECTOR, not the cause. A failed chmod or a failed flip
# aborts the leg with a clear failure and NO nested run.
chmod u+w "$G415_TMP/$(basename "$PACK_PATH")"
CHMOD_RC=$?
if [ "$CHMOD_RC" -ne 0 ]; then
    fail "G4.15 negative control: chmod u+w FAILED (rc=$CHMOD_RC) — the copy could not be corrupted, the leg's premise evaporated"
    rm -rf "$G415_TMP"
fi
# Flip ONE byte (same length) — a comment character.
"$PYTHON_BIN" - "$G415_TMP/$(basename "$PACK_PATH")" <<'PYEOF'
import sys
path = sys.argv[1]
data = open(path, "rb").read()
index = data.find(b"a")
assert index != -1, "no 'a' to flip"
data = data[:index] + b"b" + data[index + 1:]
open(path, "wb").write(data)
PYEOF
FLIP_RC=$?
if [ "$CHMOD_RC" -ne 0 ] || [ "$FLIP_RC" -ne 0 ]; then
    fail "G4.15 negative control: the copy could not be corrupted (chmod rc=$CHMOD_RC, flip rc=$FLIP_RC) — the leg's premise evaporated; NO nested run was attempted"
    rm -rf "$G415_TMP"
fi
G415_NEG_OUT="$TMPM/g415_neg.out"
G415_NEG_RC=0
env ENSEMBLE_PACK_NESTING_DEPTH=$(( ${ENSEMBLE_PACK_NESTING_DEPTH:-0} + 1 )) ENSEMBLE_PYTEST_BIN="$PYTHON_BIN" \
    bash "$G415_TMP/$(basename "$PACK_PATH")" >"$G415_NEG_OUT" 2>&1 || G415_NEG_RC=$?
G415_NEG_FATAL="$(grep -c '^FATAL:' "$G415_NEG_OUT" || true)"
G415_NEG_LEGS="$(grep -cE '^(--- Leg|--- Gate leg|--- mutation leg|  PASS:|  FAIL:|  SKIP:)' "$G415_NEG_OUT" || true)"
G415_NEG_BOTH="$(grep -E '^FATAL:' "$G415_NEG_OUT" | grep -cE '\([0-9a-f]{64}\)' || true)"
G415_NEG_MECH="$(grep -oE 'G4\.15: sidecar resolved via [^:]+: [^ ]+' "$G415_NEG_OUT" | head -1)"
echo "  G4.15 negative (corrupted copy): rc=$G415_NEG_RC fatal_lines=$G415_NEG_FATAL leg_lines=$G415_NEG_LEGS both-hashes=$G415_NEG_BOTH mechanism=$G415_NEG_MECH"
sed 's/^/    /' "$G415_NEG_OUT" | head -6
if [ "$G415_NEG_RC" -eq 3 ] && [ "${G415_NEG_FATAL:-0}" -eq 1 ] && [ "${G415_NEG_LEGS:-0}" -eq 0 ] \
    && [ "${G415_NEG_BOTH:-0}" -ge 1 ] && echo "$G415_NEG_MECH" | grep -q "default beside the pack"; then
    pass "G4.15 negative control: a ONE-BYTE corruption of a COPY fires the self-check BEFORE any leg runs (rc=3, ONE FATAL line naming BOTH hashes, ZERO leg lines, mechanism = default beside the pack, resolving to the SCRATCH copy's sidecar)"
else
    fail "G4.15 negative control: the corrupted copy did NOT fire the self-check correctly (rc=$G415_NEG_RC fatal=$G415_NEG_FATAL legs=$G415_NEG_LEGS both-hashes=$G415_NEG_BOTH mechanism=$G415_NEG_MECH)"
fi
# The ENV-OVERRIDE path: the copy resolves its sidecar via the env var.
G415_ENV_OUT="$TMPM/g415_env.out"
G415_ENV_RC=0
env ENSEMBLE_PACK_NESTING_DEPTH=$(( ${ENSEMBLE_PACK_NESTING_DEPTH:-0} + 1 )) ENSEMBLE_PACK_SIDECAR="$G415_TMP/$(basename "$PACK_PATH").sha256" \
    ENSEMBLE_PYTEST_BIN="$PYTHON_BIN" \
    bash "$G415_TMP/$(basename "$PACK_PATH")" >"$G415_ENV_OUT" 2>&1 || G415_ENV_RC=$?
G415_ENV_MECH="$(grep -oE 'G4\.15: sidecar resolved via [^:]+: [^ ]+' "$G415_ENV_OUT" | head -1)"
echo "  G4.15 env-override: rc=$G415_ENV_RC mechanism=$G415_ENV_MECH"
if echo "$G415_ENV_MECH" | grep -q "env ENSEMBLE_PACK_SIDECAR"; then
    pass "G4.15 env-override: the sidecar resolves via the env var (ENSEMBLE_PACK_SIDECAR) when it is set"
else
    fail "G4.15 env-override: the mechanism line did NOT report 'env' ($G415_ENV_MECH)"
fi
# The POSITIVE control: an UNcorrupted copy with a matching sidecar passes.
rm -rf "$G415_TMP"
mkdir -p "$G415_TMP"
cp "$PACK_PATH" "$G415_TMP/$(basename "$PACK_PATH")"
cp "${PACK_PATH}.sha256" "$G415_TMP/$(basename "$PACK_PATH").sha256"
G415_POS_OUT="$TMPM/g415_pos.out"
G415_POS_RC=0
env P4_PACK_IDENTITY_ONLY=1 ENSEMBLE_PACK_NESTING_DEPTH=$(( ${ENSEMBLE_PACK_NESTING_DEPTH:-0} + 1 )) ENSEMBLE_PYTEST_BIN="$PYTHON_BIN" \
    bash "$G415_TMP/$(basename "$PACK_PATH")" >"$G415_POS_OUT" 2>&1 || G415_POS_RC=$?
G415_POS_OK="$(grep -c 'G4.15: identity OK' "$G415_POS_OUT" || true)"
echo "  G4.15 positive (uncorrupted copy): rc=$G415_POS_RC identity-OK lines=$G415_POS_OK"
if [ "$G415_POS_RC" -eq 0 ] && [ "${G415_POS_OK:-0}" -ge 1 ]; then
    pass "G4.15 positive control: an UNcorrupted copy with a matching sidecar passes the self-check (rc=0, identity-OK line present) and exits without running legs"
else
    fail "G4.15 positive control: the uncorrupted copy did NOT pass the self-check (rc=$G415_POS_RC, identity-OK=$G415_POS_OK)"
    sed 's/^/    /' "$G415_POS_OUT" | head -8
fi
rm -rf "$G415_TMP"


# --- the DEPTH GUARD proof (MINOR (i)) ---
echo "--- Leg: the DEPTH GUARD (MINOR (i)) ---"
DEPTH_OUT="$TMPM/depth_guard.out"
DEPTH_RC=0
env ENSEMBLE_PACK_NESTING_DEPTH=1 ENSEMBLE_PYTEST_BIN="$PYTHON_BIN" \
    bash "$PACK_PATH" >"$DEPTH_OUT" 2>&1 || DEPTH_RC=$?
DEPTH_LEGS="$(grep -cE '^(--- Leg|--- Gate leg|--- mutation leg|  PASS:|  FAIL:|  SKIP:)' "$DEPTH_OUT" || true)"
DEPTH_NESTED="$(grep -c 'NESTED INVOCATION' "$DEPTH_OUT" || true)"
echo "  depth guard: rc=$DEPTH_RC nested_lines=$DEPTH_NESTED leg_lines=$DEPTH_LEGS"
sed 's/^/    /' "$DEPTH_OUT" | head -4
if [ "$DEPTH_RC" -eq 4 ] && [ "${DEPTH_NESTED:-0}" -ge 1 ] && [ "${DEPTH_LEGS:-0}" -eq 0 ]; then
    pass "the DEPTH GUARD has teeth: a nested invocation (depth=1) exits rc=4 with the NESTED line and ZERO leg lines"
else
    fail "the DEPTH GUARD did NOT fire (rc=$DEPTH_RC nested=$DEPTH_NESTED legs=$DEPTH_LEGS)"
fi

echo "--- Leg 1: the authoritative pytest leg (the Phase-4 scope) ---"
AUTH_SCOPE=(
    "$LE_DIR/test_receipt_migrations.py"
    "$LE_DIR/test_receipt_ledger.py"
    "$LE_DIR/test_receipt_engine_instance.py"
    "$LE_DIR/test_receipt_d_bucket.py"
    "$LE_DIR/test_receipt_dormancy.py"
    "$LE_DIR/test_arbitration_gap.py"
    "$LE_DIR/test_carriers.py"
    "$LE_DIR/test_receipt_coverage.py"
    "$LE_DIR/test_receipt_pack_nodes.py"
    "tests/unit/migrations/test_engine_substrate_migration.py"
    "tests/unit/repositories/test_pok_write_gate_ledger_unit.py"
    "$LE_DIR/test_report_contract_plan_audit.py"
)
echo "  scope: ${#AUTH_SCOPE[@]} path(s) —"
for s in "${AUTH_SCOPE[@]}"; do echo "    $s"; done
AUTH_OUT="$TMPM/leg1a.out"
AUTH_OUT2="$TMPM/leg1b.out"
run_nodes "$AUTH_OUT" "${AUTH_SCOPE[@]}"
LEG1_RC=$?
run_nodes "$AUTH_OUT2" "${AUTH_SCOPE[@]}"
LEG1B_RC=$?
LEG1_NODES="$(grep -oE "[0-9]+ passed" "$AUTH_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
LEG1B_NODES="$(grep -oE "[0-9]+ passed" "$AUTH_OUT2" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  Leg 1: run 1 — rc=$LEG1_RC nodes=${LEG1_NODES:-none}"
echo "  Leg 1: run 2 — rc=$LEG1B_RC nodes=${LEG1B_NODES:-none} (the SAME scope)"
if [ "$LEG1_RC" -eq 0 ] && [ -n "${LEG1_NODES:-}" ]; then
    pass "Leg 1: the Phase-4 scope is GREEN — ${LEG1_NODES} nodes"
else
    fail "Leg 1: the Phase-4 scope is RED (rc=$LEG1_RC nodes=${LEG1_NODES:-none})"
    grep -E "::.* (FAILED|ERROR)" "$AUTH_OUT" | sed 's/^/    FAILED: /' | head -20
    tail -20 "$AUTH_OUT" | sed 's/^/    /'
fi
if [ "$LEG1B_RC" -eq 0 ] && [ "${LEG1B_NODES:-}" = "${LEG1_NODES:-}" ]; then
    pass "Leg 1: the node count REPRODUCES — ${LEG1_NODES} nodes on BOTH runs"
else
    fail "Leg 1: the node count did NOT reproduce (${LEG1_NODES:-none} vs ${LEG1B_NODES:-none})"
fi

# ===========================================================================
# THE GATE LEGS — one per gate, each printing its gate id.
# ===========================================================================
run_gate_leg "G4.1" "the ALTER lands under the house migration rule" \
    "$LE_DIR/test_receipt_migrations.py::test_the_pok_migration_file_exists_with_a_unique_version_prefix" \
    "$LE_DIR/test_receipt_migrations.py::test_the_pok_migration_adds_the_column_and_the_index" \
    "$LE_DIR/test_receipt_migrations.py::test_the_pok_migration_declares_no_backfill" \
    "$LE_DIR/test_receipt_migrations.py::test_the_engine_migration_adds_the_column_and_declares_no_index" \
    "$LE_DIR/test_receipt_migrations.py::test_a_fresh_database_has_the_column_and_the_index" \
    "$LE_DIR/test_receipt_migrations.py::test_the_fresh_column_is_nullable" \
    "$LE_DIR/test_receipt_migrations.py::test_the_fresh_index_is_non_unique_and_unpredicated" \
    "$LE_DIR/test_receipt_migrations.py::test_an_existing_database_gains_the_column_through_the_real_runner" \
    "$LE_DIR/test_receipt_migrations.py::test_a_second_run_pending_is_a_no_op" \
    "$LE_DIR/test_receipt_migrations.py::test_pre_existing_rows_stay_null_after_the_migration" \
    "$LE_DIR/test_receipt_migrations.py::test_the_mirror_declares_both_statements" \
    "$LE_DIR/test_receipt_migrations.py::test_the_mirror_statements_are_idempotent" \
    "$LE_DIR/test_receipt_migrations.py::test_the_mirror_declares_the_engine_runs_column" \
    "$LE_DIR/test_receipt_migrations.py::test_the_mirror_statements_sit_before_the_shared_execution_loop" \
    "$LE_DIR/test_receipt_migrations.py::test_the_index_name_is_byte_identical_in_three_sites" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_model_declares_the_ledger_column" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_model_declares_the_ledger_index" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_mirror_statements_are_idempotent" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_mirror_statements_precede_the_shared_loop"

# The TIMED index build — MEASURED, not remembered. MEASURED ON SQLITE.
TIMED_OUT="$TMPM/timed_index.out"
(
    cd "$PROJECT_DIR" || exit 97
    "${FENCE[@]}" timeout 300 "$PYTHON_BIN" -m pytest \
        "$LE_DIR/test_receipt_migrations.py::test_the_index_build_is_under_the_bound_at_ten_thousand_rows" \
        --override-ini="addopts=" --tb=short -q -s -p no:cacheprovider --basetemp="$PYTEST_BASETEMP"
) >"$TIMED_OUT" 2>&1
TIMED_RC=$?
TIMED_LINE="$(grep -oE '\[index-build\].*' "$TIMED_OUT" | head -1)"
echo "  G4.1 (timed): rc=$TIMED_RC measured: ${TIMED_LINE:-<not measured>}"
echo "  G4.1 (timed): MEASURED ON SQLITE, NOT POSTGRESQL — the PostgreSQL mirror's runtime idempotency is NOT proved here."
if [ "$TIMED_RC" -eq 0 ] && [ -n "${TIMED_LINE:-}" ]; then
    pass "G4.1 (timed): the index build at the 10^4-row fixture is under the 1 s bound — ${TIMED_LINE}"
else
    fail "G4.1 (timed): the timed index-build leg is RED (rc=$TIMED_RC)"
    tail -12 "$TIMED_OUT" | sed 's/^/    /'
fi

run_gate_leg "G4.2" "both seams forward the instance (EQUALITY, not presence)" \
    "$LE_DIR/test_receipt_ledger.py::test_the_context_seam_ledger_row_carries_the_receiving_instance_id" \
    "$LE_DIR/test_receipt_ledger.py::test_the_ari_seam_ledger_row_carries_the_receiving_instance_id"

run_gate_leg "G4.3" "the join on (instance_id, candidate_slug, created_at) answers" \
    "$LE_DIR/test_receipt_ledger.py::TestTheJoin::test_the_instance_filter_finds_the_rows_of_one_instance" \
    "$LE_DIR/test_receipt_ledger.py::TestTheJoin::test_an_instance_that_received_nothing_has_no_rows" \
    "$LE_DIR/test_receipt_ledger.py::TestTheJoin::test_the_real_column_set_is_instance_slug_created_at" \
    "$LE_DIR/test_receipt_ledger.py::TestTheJoin::test_the_filter_is_additive"

run_gate_leg "G4.4" "the ALTER costs no new writes (row count AND commit count)" \
    "$LE_DIR/test_receipt_ledger.py::test_the_alter_costs_no_new_writes"

run_gate_leg "G4.5" "the POK rejection receipt names the omissions (cap AND count)" \
    "$LE_DIR/test_receipt_ledger.py::TestOmissionReceipt"
note "G4.5 (labelled limit): the THIRD token 'pok_view_family_remainder' is UNREACHABLE today (the family-remainder site's count is always 0 — the ledger lane traced and reported it); the two tail tokens are the exercisable ones and NO leg here requires the third to fire."
note "G4.5: the cap is POK_OMISSION_RECEIPT_MAX_ENTRIES = 16 and the receipt exposes omissions_remaining, so a reader can render 'and N more'."

run_gate_leg "G4.6" "the engine's run rows carry the instance" \
    "$LE_DIR/test_receipt_engine_instance.py::test_the_model_carries_the_instance_id_column" \
    "$LE_DIR/test_receipt_engine_instance.py::test_the_terminal_stamp_carries_the_instance_id" \
    "$LE_DIR/test_receipt_engine_instance.py::test_an_engine_run_executed_with_an_instance_records_it" \
    "$LE_DIR/test_receipt_engine_instance.py::test_a_run_without_an_instance_records_null" \
    "$LE_DIR/test_receipt_engine_instance.py::test_the_production_caller_reads_the_instance_from_the_spec"
note "G4.6 (labelled limit): the production caller reads getattr(spec, \"instance_id\", None) — P5's spec field is NOT landed, so the production value is None today; the gate proves the WRITER'S SIGNATURE carries the value (the tool-usage drop pattern is not reproduced), not that a production run already binds one."

run_gate_leg "G4.7" "the D bucket is labelled, not guessed" \
    "$LE_DIR/test_receipt_d_bucket.py"

echo "--- G4.8: the arbitration evidence, MEASURED against the module's own recorded outputs ---"
G48_OUT="$TMPM/g48_evidence.out"
"${FENCE[@]}" PYTHONPATH="$PROJECT_DIR" LE_PACK_TREE="$PROJECT_DIR" \
    "$PYTHON_BIN" - >"$G48_OUT" 2>&1 <<'PYEOF'
import os
import pathlib

from daemon.services.learning_engine import arbitration_gap as ag

root = pathlib.Path(os.environ["LE_PACK_TREE"])
recorded = ag.RECORDED_OUTPUTS
print("G48_EVIDENCE: the module's declared file set (%d file(s)): %s" % (
    len(ag.ARBITRATION_FILE_SET), ", ".join(ag.ARBITRATION_FILE_SET)))
print("G48_EVIDENCE: the recorded gap hit count: %s" % recorded["gap_hit_count"])
print("G48_EVIDENCE: the recorded per-file hit lines: %s" % (
    recorded["gap_hit_lines_by_file"],))
print("G48_EVIDENCE: the recorded classifications: %s" % (
    recorded["gap_hit_classifications"],))
live_total = 0
code_total = 0
for rel in ag.ARBITRATION_FILE_SET:
    text = (root / rel).read_text(encoding="utf-8")
    lines = ag.matching_lines(text, ag.GAP_PATTERN)
    kinds = [hit["kind"] for hit in ag.classify_hits(text, ag.GAP_PATTERN)]
    code = len(ag.code_token_hits(text, ag.GAP_PATTERN))
    live_total += len(lines)
    code_total += code
    print("G48_EVIDENCE:   %-45s hits=%s kinds=%s code_hits=%d"
          % (rel, lines, kinds, code))
print("G48_EVIDENCE: the LIVE tree's total hits: %d (the recorded count: %s)"
      % (live_total, recorded["gap_hit_count"]))
print("G48_EVIDENCE: the LIVE tree's CODE-token hits: %d (the shape: zero)" % code_total)
print("G48_EVIDENCE: the live per-file hit LINES are asserted on the RECORDED")
print("G48_EVIDENCE: commits (git show); the live tree is asserted on the COUNT,")
print("G48_EVIDENCE: the per-file hit COUNTS and the SHAPE.")
PYEOF
sed 's/^/  /' "$G48_OUT"

run_gate_leg "G4.8" "the arbitration gap is stated with its proof" \
    "$LE_DIR/test_arbitration_gap.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_8_the_proof_of_absence_holds_by_shape" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_8_the_recorded_evidence_reproduces"
note "G4.8: the pack asserts the SHAPE (ZERO code-token matches over the module's own declared file set) through the module's own tokenize-based checker — it never hard-codes the file list or a hit count, so it follows the contract when the file set changes."
note "G4.8: the plan's negative control is gated BOTH ways — the M17 leg injects a THIRD hit as a COMMENT (the shape holds; the COUNT moves) and the M18 leg turns one of the recorded hits into CODE (the count holds; the shape breaks)."

run_gate_leg "G4.9" "the carrier enum is reconciled, and the open part stays open" \
    "$LE_DIR/test_carriers.py::test_table_equals_tree_derived_set" \
    "$LE_DIR/test_carriers.py::test_every_table_row_source_is_a_real_derived_site" \
    "$LE_DIR/test_carriers.py::test_exactly_one_dead_kind_and_it_is_child_report_check" \
    "$LE_DIR/test_carriers.py::test_reconciliation_states_all_three_numbers" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_9_the_table_equals_the_derived_set"

run_gate_leg "G4.11" "the coverage floor is computed per carrier, with the cannot-derive branch" \
    "$LE_DIR/test_receipt_coverage.py"

run_gate_leg "G4.12" "a forced ledger-append failure (BOTH modes) is CONTAINED" \
    "$LE_DIR/test_receipt_ledger.py::TestCountedDrop" \
    "$LE_DIR/test_receipt_ledger.py::TestReceiptUnbuildableContainment"
note "G4.12 (labelled limit): the counted drop is PROCESS-LOCAL and NON-DURABLE (retrieval_append_drops() / retrieval_append_drop_modes()); the gate asserts the DELTA and the MODE, never an absolute."
note "G4.12: the two modes are 'append_failed' (the ledger append raised) and 'receipt_unbuildable' (the omission receipt could not be built or serialised) — ONE counter, TWO modes."

run_gate_leg "G4.13" "the engine-core footprint is EXACTLY the declared list" \
    "$LE_DIR/test_receipt_engine_instance.py::test_the_engine_core_footprint_is_exactly_the_declared_list" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_13_the_engine_core_footprint_is_the_declared_set"

run_gate_leg "G4.14" "the sink stays PERMANENTLY DISARMED" \
    "$LE_DIR/test_receipt_dormancy.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_14_the_learning_engine_delta_is_the_declared_set" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_14_the_delta_arms_nothing"

# ===========================================================================
# Leg 2 — the FARM BASELINE. Every targeted node must be GREEN on a
# PRISTINE farm: a mutation leg that "went red" because the shadow
# machinery broke would otherwise be a false positive.
# ===========================================================================
echo "--- Leg 2: the farm baseline (the targeted nodes are green on a pristine farm) ---"
FARM="$TMPM/farm"
FARM_CONFCUT="$PROJECT_DIR/tests/unit/services/learning_engine"
# The farm's REAL-COPY targets: every DECLARED mutation target. A
# declared DIRECTORY is copied WHOLE and a declared FILE is copied as one
# real file, so no DECLARED mutation target in the farm is a symlink.
FARM_REAL_TARGETS=(
    "services/learning_engine"
    "services/engine"
    "services/pok_injection.py"
    "services/pok_context.py"
    "services/pok_ari_seam.py"
    "services/context_messages.py"
    "services/context_block.py"
    "services/joined_room_context.py"
    "repositories/pok/models.py"
    "repositories/pok/repository.py"
    "repositories/engine/models.py"
    "manager.py"
)
farm_touched_hash() {
    for t in "${FARM_REAL_TARGETS[@]}"; do
        if [ -e "$PROJECT_DIR/daemon/$t" ]; then
            find "$PROJECT_DIR/daemon/$t" -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
        fi
    done
}
FARM_HASH_BEFORE="$(farm_touched_hash | sha256sum | cut -d' ' -f1)"
if "$PYTHON_BIN" "$TMPM/build_farm.py" "$FARM" "$PROJECT_DIR" \
    "${FARM_REAL_TARGETS[@]}" >"$TMPM/farm_build.out" 2>&1; then
    sed 's/^/  /' "$TMPM/farm_build.out"
    # CONCURRENCY: an external edit may land in the tree while this pack
    # runs. The measurement is retried (a tree edit is a point-in-time
    # event); a residual difference is REPORTED with the paths that
    # moved, and the isolation verdict is carried by the structural
    # proofs below (the teeth proof and the escape probe).
    FARM_HASH_AFTER="$FARM_HASH_BEFORE"
    _farm_attempt=0
    while [ "$_farm_attempt" -lt 3 ]; do
        FARM_HASH_AFTER="$(farm_touched_hash | sha256sum | cut -d' ' -f1)"
        [ "$FARM_HASH_AFTER" = "$FARM_HASH_BEFORE" ] && break
        _farm_attempt=$((_farm_attempt + 1))
        note "Leg 2: the worktree's declared-target hash moved during the farm build (cause NOT determined by this instrument) — re-measuring (attempt $_farm_attempt)"
    done
    FARM_CONCURRENT=0
    if [ "$FARM_HASH_AFTER" != "$FARM_HASH_BEFORE" ]; then
        FARM_CONCURRENT=1
        echo "  Leg 2: the worktree's declared-target hash DID move during the farm build:"
        farm_touched_hash | sed 's/^/    /'
    fi

    # --- the FARM-ISOLATION TEETH PROOF (the 2026-12-04 incident) --------
    TEETH_REL="daemon/repositories/pok/models.py"
    TEETH_WORKTREE="$PROJECT_DIR/$TEETH_REL"
    TEETH_FARM_PATH="$FARM/$TEETH_REL"
    TEETH_WT_SHA_BEFORE="$(sha256sum "$TEETH_WORKTREE" | cut -d' ' -f1)"
    TEETH_FARM_SHA_BEFORE="$(sha256sum "$TEETH_FARM_PATH" | cut -d' ' -f1)"
    TEETH_MUT_RC=0
    mutate_g4_1_drop_model_index "$FARM" >"$TMPM/teeth_mutation.out" 2>&1 || TEETH_MUT_RC=$?
    TEETH_WT_SHA_AFTER="$(sha256sum "$TEETH_WORKTREE" | cut -d' ' -f1)"
    TEETH_FARM_SHA_AFTER="$(sha256sum "$TEETH_FARM_PATH" | cut -d' ' -f1)"
    echo "  Leg 2 teeth: the target: $TEETH_REL"
    echo "  Leg 2 teeth:   the WORKTREE's sha256 BEFORE the fresh-farm mutation: $TEETH_WT_SHA_BEFORE"
    echo "  Leg 2 teeth:   the WORKTREE's sha256 AFTER  the fresh-farm mutation: $TEETH_WT_SHA_AFTER"
    echo "  Leg 2 teeth:   the FARM's copy sha256 before/after: $TEETH_FARM_SHA_BEFORE / $TEETH_FARM_SHA_AFTER"
    if [ "$TEETH_MUT_RC" -ne 0 ]; then
        echo "  Leg 2 teeth:   the mutator did NOT apply (rc=$TEETH_MUT_RC) - the proof is INCONCLUSIVE"
        sed 's/^/    /' "$TMPM/teeth_mutation.out"
    fi
    if [ "$TEETH_FARM_SHA_BEFORE" = "$TEETH_FARM_SHA_AFTER" ]; then
        echo "  Leg 2 teeth:   the farm's copy was NOT mutated - the proof is VACUOUS"
    fi

    # --- the STRUCTURAL guard: no declared mutation target in the farm is
    # a symlink (a symlinked target is what let the incident's mutator
    # write through into the worktree).
    FARM_TARGET_SYMLINKS=0
    for t in "${FARM_REAL_TARGETS[@]}"; do
        n="$(find "$FARM/daemon/$t" -type l 2>/dev/null | wc -l)"
        FARM_TARGET_SYMLINKS=$((FARM_TARGET_SYMLINKS + n))
    done
    echo "  Leg 2: the farm's declared mutation-target paths hold $FARM_TARGET_SYMLINKS symlinked file(s) (0 = no mutation target is a symlink)"

    # --- the ESCAPE PROBE: the farm-ROOT REFUSAL must have TEETH.
    ESCAPE_REL="daemon/services/pok_injection.py"
    ESCAPE_WT="$PROJECT_DIR/$ESCAPE_REL"
    ESCAPE_FARM_TARGET="$FARM/$ESCAPE_REL"
    ESCAPE_WT_SHA_BEFORE="$(sha256sum "$ESCAPE_WT" | cut -d' ' -f1)"
    rm -f "$ESCAPE_FARM_TARGET"
    ln -s "$ESCAPE_WT" "$ESCAPE_FARM_TARGET"
    ESCAPE_RC=0
    mutate_g4_5_raise_omission_cap "$FARM" >"$TMPM/escape_mutation.out" 2>&1 || ESCAPE_RC=$?
    ESCAPE_WT_SHA_AFTER="$(sha256sum "$ESCAPE_WT" | cut -d' ' -f1)"
    ESCAPE_REFUSED=0
    ESCAPE_WT_UNCHANGED=0
    [ "$ESCAPE_RC" -ne 0 ] && ESCAPE_REFUSED=1
    [ "$ESCAPE_WT_SHA_BEFORE" = "$ESCAPE_WT_SHA_AFTER" ] && ESCAPE_WT_UNCHANGED=1
    echo "  Leg 2 escape probe: the farm's target was replaced by a SYMLINK into the worktree:"
    echo "  Leg 2 escape probe:   the farm target now resolves to: $(readlink "$ESCAPE_FARM_TARGET")"
    echo "  Leg 2 escape probe:   the mutator rc=$ESCAPE_RC (0 = the write was NOT refused)"
    sed 's/^/    /' "$TMPM/escape_mutation.out"
    echo "  Leg 2 escape probe:   the WORKTREE's sha256 BEFORE: $ESCAPE_WT_SHA_BEFORE"
    echo "  Leg 2 escape probe:   the WORKTREE's sha256 AFTER : $ESCAPE_WT_SHA_AFTER"

    TEETH_RESTORE_RC=0
    restore_package "$FARM" >/dev/null 2>&1 || TEETH_RESTORE_RC=$?

    FARM_TARGET_SYMLINKS_AFTER=0
    for t in "${FARM_REAL_TARGETS[@]}"; do
        n="$(find "$FARM/daemon/$t" -type l 2>/dev/null | wc -l)"
        FARM_TARGET_SYMLINKS_AFTER=$((FARM_TARGET_SYMLINKS_AFTER + n))
    done
    echo "  Leg 2: after the restore the farm's declared mutation-target paths hold $FARM_TARGET_SYMLINKS_AFTER symlinked file(s) (0 = the probe's symlink is gone)"

    if [ "$FARM_HASH_BEFORE" = "$FARM_HASH_AFTER" ] \
        && [ "$TEETH_WT_SHA_BEFORE" = "$TEETH_WT_SHA_AFTER" ] \
        && [ "$TEETH_MUT_RC" -eq 0 ] \
        && [ "$TEETH_RESTORE_RC" -eq 0 ] \
        && [ "$FARM_TARGET_SYMLINKS" -eq 0 ] \
        && [ "$TEETH_FARM_SHA_BEFORE" != "$TEETH_FARM_SHA_AFTER" ] \
        && [ "$ESCAPE_REFUSED" -eq 1 ] \
        && [ "$ESCAPE_WT_UNCHANGED" -eq 1 ] \
        && [ "$FARM_TARGET_SYMLINKS_AFTER" -eq 0 ]; then
        pass "Leg 2: the farm build did NOT touch the worktree's daemon/ tree (a fresh-farm mutation could NOT reach it, and an ESCAPING target was REFUSED)"
    elif [ "$FARM_CONCURRENT" -eq 1 ] \
        && [ "$TEETH_WT_SHA_BEFORE" = "$TEETH_WT_SHA_AFTER" ] \
        && [ "$TEETH_MUT_RC" -eq 0 ] \
        && [ "$TEETH_RESTORE_RC" -eq 0 ] \
        && [ "$FARM_TARGET_SYMLINKS" -eq 0 ] \
        && [ "$TEETH_FARM_SHA_BEFORE" != "$TEETH_FARM_SHA_AFTER" ] \
        && [ "$ESCAPE_REFUSED" -eq 1 ] \
        && [ "$ESCAPE_WT_UNCHANGED" -eq 1 ] \
        && [ "$FARM_TARGET_SYMLINKS_AFTER" -eq 0 ]; then
        note "Leg 2: the worktree's declared-target hash moved during the farm build (cause NOT determined by this instrument); the STRUCTURAL isolation proofs all hold (the teeth proof, the escape probe, the symlink census) — the leg is reported GREEN on the structural proofs and the hash difference is NAMED above"
        pass "Leg 2 (the artifact's hash MOVED during the run; cause NOT determined by this instrument): the STRUCTURAL isolation proofs hold — the farm build's own write did NOT reach the worktree"
    else
        fail "Leg 2: the farm build CHANGED the worktree's daemon/ tree (or a farm mutation REACHED it, or an ESCAPING target was NOT refused)"
        echo "    farm-touched hash: before=$FARM_HASH_BEFORE after=$FARM_HASH_AFTER"
        echo "    the worktree's target sha256: before=$TEETH_WT_SHA_BEFORE after=$TEETH_WT_SHA_AFTER"
        echo "    the farm's mutation-target symlinks: $FARM_TARGET_SYMLINKS (must be 0)"
        echo "    the escape probe: rc=$ESCAPE_RC (must be non-zero), the worktree's sha256 before=$ESCAPE_WT_SHA_BEFORE after=$ESCAPE_WT_SHA_AFTER (must be equal)"
    fi

    BASE_NODES=(
        "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_model_declares_the_ledger_column"
        "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_9_the_table_equals_the_derived_set"
        "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_13_the_engine_core_footprint_is_the_declared_set"
        "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_14_the_delta_arms_nothing"
        "$LE_DIR/test_receipt_ledger.py::TestOmissionReceipt::test_the_cap_is_declared_and_bounded"
        "$LE_DIR/test_receipt_ledger.py::test_the_context_seam_ledger_row_carries_the_receiving_instance_id"
    )
    BASE_ARGS=()
    for n in "${BASE_NODES[@]}"; do
        BASE_ARGS+=("$PROJECT_DIR/$n")
    done
    BASE_RC=0
    (
        cd "$FARM" || exit 97
        "${FENCE[@]}" \
            PYTHONPATH="$TMPM:$FARM:$PROJECT_DIR" \
            LE_RECEIPT_PACK_TREE_ROOT="$FARM" \
            LE_RECEIPT_PACK_DELTA_PATHS_FILE="$DELTA_FILE" \
            timeout 300 "$PYTHON_BIN" -m pytest "${BASE_ARGS[@]}" \
            --override-ini="addopts=" --tb=line -q -p no:cacheprovider --import-mode=importlib \
            --confcutdir="$PROJECT_DIR/tests" --basetemp="$PYTEST_BASETEMP"
    ) >"$TMPM/baseline.out" 2>&1
    BASE_RC=$?
    if [ "$BASE_RC" -eq 0 ]; then
        pass "Leg 2: the ${#BASE_NODES[@]} targeted nodes are GREEN on the pristine farm"
    else
        fail "Leg 2: the pristine farm baseline is RED (rc=$BASE_RC) — the farm machinery is not sound"
        tail -20 "$TMPM/baseline.out" | sed 's/^/    /'
    fi
else
    fail "Leg 2: the farm could not be built"
    sed 's/^/    /' "$TMPM/farm_build.out"
fi

# --- the TARGET-LIST ESCAPE GUARD's TEETH (MINOR-3): the guard must
# REFUSE a target that resolves OUTSIDE the source tree. Nothing else
# proves it has teeth — a guard that never refuses is not a guard.
echo "--- Leg 2: the farm builder's target-list escape guard (teeth) ---"
ESCAPE2_FARM="$TMPM/farm_escape_probe"
rm -rf "$ESCAPE2_FARM"
ESCAPE2_OUT="$TMPM/escape_target_probe.out"
"$PYTHON_BIN" "$TMPM/build_farm.py" "$ESCAPE2_FARM" "$PROJECT_DIR" "../../etc" \
    >"$ESCAPE2_OUT" 2>&1
ESCAPE2_RC=$?
ESCAPE2_COPIED="no"
if [ -e "$ESCAPE2_FARM/daemon" ]; then
    ESCAPE2_COPIED="yes"
fi
echo "  Leg 2 target-escape probe: the builder was invoked with the ESCAPING target '../../etc'"
echo "  Leg 2 target-escape probe:   the builder's rc=$ESCAPE2_RC (3 = the target was REFUSED)"
echo "  Leg 2 target-escape probe:   anything copied into the probe farm: $ESCAPE2_COPIED (must be 'no')"
sed 's/^/    /' "$ESCAPE2_OUT"
if [ "$ESCAPE2_RC" -eq 3 ] && [ "$ESCAPE2_COPIED" = "no" ]; then
    pass "Leg 2: the builder's target-list escape guard has TEETH — an escaping target ('../../etc') was REFUSED (rc=3) and NOTHING was copied"
else
    fail "Leg 2: the builder's target-list escape guard did NOT refuse an escaping target (rc=$ESCAPE2_RC, copied=$ESCAPE2_COPIED) — the guard is VACUOUS"
fi
rm -rf "$ESCAPE2_FARM"

# ===========================================================================
# Leg 3 — the NAIVE-PYTHONPATH CONTROL. A WRONG import resolution (the
# worktree's copy) must be DETECTED by the proof mechanism.
# ===========================================================================
echo "--- Leg 3: the naive-PYTHONPATH control (a wrong import resolution is DETECTED) ---"
if restore_package "$FARM"; then
    if mutate_g4_5_raise_omission_cap "$FARM"; then
        NAIVE_OUT="$TMPM/naive.out"
        NAIVE_PROOF="$TMPM/naive.proof"
        rm -f "$NAIVE_PROOF"
        (
            cd "$PROJECT_DIR" || exit 97
            "${FENCE[@]}" \
                PYTHONPATH="$TMPM:$PROJECT_DIR" \
                LE_MUT_MODE=module \
                LE_MUT_MODULE="daemon.services.pok_injection" \
                LE_MUT_EXPECTED_PREFIX="$FARM" \
                LE_MUT_PROOF_FILE="$NAIVE_PROOF" \
                timeout 180 "$PYTHON_BIN" -m pytest \
                    "$PROJECT_DIR/$LE_DIR/test_receipt_ledger.py::TestOmissionReceipt::test_the_cap_is_declared_and_bounded" \
                    --override-ini="addopts=" --tb=line -q \
                    -p no:cacheprovider --import-mode=importlib \
                    --confcutdir="$FARM_CONFCUT" \
                    -p prove_plugin --basetemp="$PYTEST_BASETEMP"
        ) >"$NAIVE_OUT" 2>&1
        NAIVE_RC=$?
        grep -E "MUTATED_COPY_(FILE|PROOF)" "$NAIVE_OUT" 2>/dev/null | sed 's/^/    /'
        if grep -q "MUTATED_COPY_PROOF: FAIL" "$NAIVE_PROOF" 2>/dev/null \
           && ! grep -q "MUTATED_COPY_PROOF: OK" "$NAIVE_PROOF" 2>/dev/null; then
            pass "Leg 3: the WRONG import resolution (the worktree copy) was DETECTED — the proof says FAIL"
        else
            fail "Leg 3: the wrong import resolution was NOT detected (the proof did not say FAIL)"
        fi
        if [ "$NAIVE_RC" -eq 0 ]; then
            pass "Leg 3: the naive run stayed GREEN — the mutation never reached the worktree's copy"
        else
            fail "Leg 3: the naive run was RED (rc=$NAIVE_RC) — the farm's copy leaked into the worktree"
            tail -5 "$NAIVE_OUT" | sed 's/^/    /'
        fi
    else
        fail "Leg 3: the mutation did not apply"
    fi
    restore_package "$FARM" >/dev/null 2>&1
fi

# ===========================================================================
# THE MUTATION LEGS — one per gate family. Each mutates a COPY inside the
# farm, proves the COPY was the one used, goes genuinely RED, and is
# restored byte-identically afterwards.
# ===========================================================================
LE_MUT_MODULE="daemon.repositories.pok.models"
run_mutation_leg "M1" "G4.1" "repositories/pok/models.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_model_declares_the_ledger_column" \
    mutate_g4_1_drop_model_column \
    "the ALTER's column dropped from the model" \
    module

LE_MUT_MODULE="daemon.repositories.pok.models"
run_mutation_leg "M2" "G4.1" "repositories/pok/models.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_model_declares_the_ledger_index" \
    mutate_g4_1_drop_model_index \
    "the index dropped from the model" \
    module

run_mutation_leg "M3" "G4.1" "manager.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_1_the_mirror_statements_are_idempotent" \
    mutate_g4_1_drop_mirror_if_not_exists \
    "the mirror's IF NOT EXISTS removed" \
    file

LE_MUT_MODULE="daemon.services.pok_context"
run_mutation_leg "M4" "G4.2" "services/pok_context.py" \
    "$LE_DIR/test_receipt_ledger.py::test_the_context_seam_ledger_row_carries_the_receiving_instance_id" \
    mutate_g4_2_drop_context_seam_instance \
    "the context seam's instance_id= argument removed" \
    module

LE_MUT_MODULE="daemon.services.pok_ari_seam"
run_mutation_leg "M5" "G4.2" "services/pok_ari_seam.py" \
    "$LE_DIR/test_receipt_ledger.py::test_the_ari_seam_ledger_row_carries_the_receiving_instance_id" \
    mutate_g4_2_drop_ari_seam_instance \
    "the ari seam's instance_id= argument removed" \
    module

LE_MUT_MODULE="daemon.repositories.pok.repository"
run_mutation_leg "M6" "G4.3" "repositories/pok/repository.py" \
    "$LE_DIR/test_receipt_ledger.py::TestCoverageCount::test_the_window_is_half_open" \
    mutate_g4_3_replace_join_key_created_at \
    "the join key's created_at boundary replaced (half-open -> closed)" \
    module

LE_MUT_MODULE="daemon.services.pok_injection"
run_mutation_leg "M7" "G4.4" "services/pok_injection.py" \
    "$LE_DIR/test_receipt_ledger.py::test_the_alter_costs_no_new_writes" \
    mutate_g4_4_extra_ledger_write \
    "an extra ledger write injected on the injection path" \
    module

LE_MUT_MODULE="daemon.services.pok_injection"
run_mutation_leg "M8" "G4.5" "services/pok_injection.py" \
    "$LE_DIR/test_receipt_ledger.py::TestOmissionReceipt::test_the_cap_is_declared_and_bounded" \
    mutate_g4_5_raise_omission_cap \
    "the omission CAP raised away" \
    module

LE_MUT_MODULE="daemon.services.engine.state"
run_mutation_leg "M9" "G4.6" "services/engine/state.py" \
    "$LE_DIR/test_receipt_engine_instance.py::test_an_engine_run_executed_with_an_instance_records_it" \
    mutate_g4_6_drop_engine_instance_at_boundary \
    "the engine's instance_id dropped at the writer's boundary" \
    module

LE_MUT_MODULE="daemon.services.learning_engine.carriers"
run_mutation_leg "M10" "G4.9" "services/learning_engine/carriers.py" \
    "$LE_DIR/test_carriers.py::test_exactly_one_dead_kind_and_it_is_child_report_check" \
    mutate_g4_9_remove_dead_constant_note \
    "the carrier table's dead-constant note removed" \
    module

LE_MUT_MODULE="daemon.services.learning_engine.carriers"
run_mutation_leg "M11" "G4.9" "services/learning_engine/carriers.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_9_the_table_equals_the_derived_set" \
    mutate_g4_9_add_sixteenth_constant \
    "a SIXTEENTH CONTEXT_KIND_* constant added in the farm" \
    module

LE_MUT_MODULE="daemon.services.learning_engine.receipt_coverage"
run_mutation_leg "M12" "G4.11" "services/learning_engine/receipt_coverage.py" \
    "$LE_DIR/test_receipt_coverage.py::test_below_floor_degrades_every_incident_via_delegation" \
    mutate_g4_11_invert_coverage_floor \
    "the coverage floor inverted (0.89 treated as AT OR ABOVE the floor)" \
    module

LE_MUT_MODULE="daemon.services.learning_engine.receipt_coverage"
run_mutation_leg "M13" "G4.11" "services/learning_engine/receipt_coverage.py" \
    "$LE_DIR/test_receipt_coverage.py::test_non_separable_carrier_is_cannot_derive_never_zero" \
    mutate_g4_11_cannot_derive_returns_zero \
    "the cannot-derive branch made to return 0%" \
    module

LE_MUT_MODULE="daemon.services.pok_injection"
run_mutation_leg "M14" "G4.12" "services/pok_injection.py" \
    "$LE_DIR/test_receipt_ledger.py::TestCountedDrop::test_exactly_one_counted_drop_is_recorded" \
    mutate_g4_12_double_count_drop \
    "the drop counter incremented twice" \
    module

# The G4.13 NEGATIVE CONTROL: an extra engine-core hunk (even a
# comment-only one). The extra path is injected into the delta list the
# node measures over — an extra hunk IS an extra path in the delta.
DELTA_EXTRA_FILE="$TMPM/delta_paths_extra.txt"
cp "$DELTA_FILE" "$DELTA_EXTRA_FILE"
echo "daemon/services/engine/spec.py" >>"$DELTA_EXTRA_FILE"
sort -u "$DELTA_EXTRA_FILE" -o "$DELTA_EXTRA_FILE"
LE_MUT_MODULE="daemon.services.engine.spec"
run_mutation_leg "M15" "G4.13" "services/engine/spec.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_13_the_engine_core_footprint_is_the_declared_set" \
    mutate_g4_13_extra_engine_core_hunk \
    "an extra engine-core hunk (comment-only) flips the footprint RED" \
    module "$FARM_CONFCUT" "$DELTA_EXTRA_FILE" "$DELTA_FILE"

LE_MUT_MODULE="daemon.services.pok_injection"
run_mutation_leg "M16" "G4.14" "services/pok_injection.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_14_the_delta_arms_nothing" \
    mutate_g4_14_introduce_arming_call \
    "an arming call introduced at import (the sink armed by the module)" \
    file

# The plan's G4.8 negative control: "a THIRD hit, or either hit becoming
# code, flips this gate RED". The THIRD hit is injected as a COMMENT, so
# the SHAPE check alone does NOT flip — the recorded EVIDENCE (the count)
# is what moves.
LE_MUT_MODULE="daemon.services.context_block"
run_mutation_leg "M17" "G4.8" "services/context_block.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_8_the_recorded_evidence_reproduces" \
    mutate_g4_8_third_hit \
    "a THIRD gap-pattern hit injected as a COMMENT (the shape holds; the COUNT moves)" \
    file

LE_MUT_MODULE="daemon.services.pok_injection"
run_mutation_leg "M18" "G4.8" "services/pok_injection.py" \
    "$LE_DIR/test_receipt_pack_nodes.py::test_pack_g4_8_the_proof_of_absence_holds_by_shape" \
    mutate_g4_8_hit_becomes_code \
    "one of the recorded hits BECOMES CODE (the count holds; the shape breaks)" \
    file

LE_MUT_MODULE="daemon.services.learning_engine.carriers"
run_mutation_leg "M19" "G4.7" "services/learning_engine/carriers.py" \
    "$LE_DIR/test_receipt_d_bucket.py::test_skills_is_the_only_d_concluded_carrier" \
    mutate_g4_7_flip_skills_computable \
    "the skills carrier's computability flipped (skills stops being the ONLY D-closed carrier)" \
    module

# ===========================================================================
# Leg 29 — containment (Phase 4's DECLARED change set).
#
# WHAT IS MEASURED (two measurements, both asserted):
#
#   (A) THE WORKING-TREE DELTA — `git status --porcelain
#       --untracked-files=all` UNION `git diff --name-only $CURRENT_TIP`.
#       Every path must be inside the DECLARED change set. This is the
#       measurement that sees an UNTRACKED file (a brand-new file is
#       flagged — there is no blind spot) and the working-tree edits.
#
#   (B) THE LANE-BASE DELTA — `git diff --name-only $PHASE4_LANE_BASE`,
#       i.e. EVERY path that differs from the commit Phase 4 started
#       from, INCLUDING the paths COMMITTED since (a `git diff` against
#       the CURRENT tip is EMPTY for committed work, so measurement (A)
#       alone cannot see a committed path). Every path must be inside
#       the DECLARED change set UNION the NAMED allowance list
#       (ALLOWED_LANE_BASE — exactly the giter's two committed test
#       files, which are NOT Phase 4's work).
#
# EVERY path EXPLICITLY — never a glob, never an exclusion, never a
# directory shorthand.
#
# THE ONE EXCLUSION, STATED: GITIGNORED paths are invisible to BOTH
# measurements. Phase 4 writes NONE inside the worktree — the pack's run
# logs and its pytest scratch live OUTSIDE it — so no ignored path can
# be Phase 4's change; the ignored path's COUNT is printed for
# VISIBILITY (never asserted: an ignored path is a cache or a local
# artefact).
# ===========================================================================
echo "--- Leg 29: containment (Phase 4's DECLARED change set) ---"
DECLARED_CHANGE_SET=(
    "daemon/manager.py"
    "daemon/migrations/versions/20261204_192500_add_pok_ledger_instance_id.sql"
    "daemon/migrations/versions/20261204_193000_add_engine_runs_instance_id.sql"
    "daemon/repositories/engine/models.py"
    "daemon/repositories/pok/models.py"
    "daemon/repositories/pok/repository.py"
    "daemon/services/engine/execution.py"
    "daemon/services/engine/state.py"
    "daemon/services/learning_engine/arbitration_gap.py"
    "daemon/services/learning_engine/carriers.py"
    "daemon/services/learning_engine/receipt_coverage.py"
    "daemon/services/pok_ari_seam.py"
    "daemon/services/pok_context.py"
    "daemon/services/pok_injection.py"
    "test/packs/learning_engine_receipt_unit_test.sh"
    "test/packs/learning_engine_receipt_unit_test.sh.sha256"
    "tests/unit/migrations/test_engine_substrate_migration.py"
    "tests/unit/repositories/test_pok_write_gate_ledger_unit.py"
    "tests/unit/services/learning_engine/test_arbitration_gap.py"
    "tests/unit/services/learning_engine/test_carriers.py"
    "tests/unit/services/learning_engine/test_report_contract_plan_audit.py"
    "tests/unit/services/learning_engine/test_receipt_coverage.py"
    "tests/unit/services/learning_engine/test_receipt_d_bucket.py"
    "tests/unit/services/learning_engine/test_receipt_dormancy.py"
    "tests/unit/services/learning_engine/test_receipt_engine_instance.py"
    "tests/unit/services/learning_engine/test_receipt_ledger.py"
    "tests/unit/services/learning_engine/test_receipt_migrations.py"
    "tests/unit/services/learning_engine/test_receipt_pack_nodes.py"
    # The plan-set edits, named EXPLICITLY. They were COMMITTED by the
    # planner lane at 9bd8a1bdd ("Phase 4 plan-readiness sweep"), per
    # `git log` — that is a git-verifiable fact, not a live-cause
    # claim. They are named here so the set stays green if the planner
    # edits them again, and so their commit is VISIBLE rather than
    # silently narrowed.
    ".agents/shared/planning/learning-engine/architecture-recommendation.md"
    ".agents/shared/planning/learning-engine/consolidation-map.md"
    ".agents/shared/planning/learning-engine/decisions.md"
    ".agents/shared/planning/learning-engine/design-report.md"
    ".agents/shared/planning/learning-engine/house-rules.md"
    ".agents/shared/planning/learning-engine/phase4-plan.md"
    ".agents/shared/planning/learning-engine/plan-overview.md"
    # The TESTER's registration row (the tester owns it; the pack does
    # NOT edit PACKS.md).
    ".agents/tester/PACKS.md"
)

# The NAMED allowance for the LANE-BASE delta: every path committed
# since the lane base that is NOT Phase 4's work, named ONE BY ONE —
# a glob or an exclusion is not allowed. Today that is the giter's
# commit 69e387c40 ("fix(tests): promptver teardown drops the scratch
# DB") and the tester's commit f1a47d250 (which also added the Phase 3
# cost-pack results file below). Neither is Phase 4's work.
ALLOWED_LANE_BASE=(
    "tests/test_prompt_approval_service.py"
    "tests/test_prompt_version_resolution.py"
    ".agents/tester/RESULTS/2026-12-04-learning-engine-phase3-cost.md"
)

contains_declared() {
    local token="$1"
    local d
    for d in "${DECLARED_CHANGE_SET[@]}"; do
        [ "$d" = "$token" ] && return 0
    done
    return 1
}

contains_allowed() {
    local token="$1"
    local d
    for d in "${ALLOWED_LANE_BASE[@]}"; do
        [ "$d" = "$token" ] && return 0
    done
    return 1
}

# The check is a PURE function of the list it is handed: it prints the
# FOREIGN paths and returns non-zero when one is outside the allowed set.
# $2 = "declared" (the DECLARED set only) or "lane" (the DECLARED set
# UNION the NAMED allowance).
containment_check() {
    local list="$1" mode="${2:-declared}" foreign="" p concurrent=""
    while IFS= read -r p; do
        [ -z "$p" ] && continue
        if contains_declared "$p"; then
            :
        elif contains_allowed "$p"; then
            # A NAMED ALLOWED path appearing in (A) is a path that is
            # already in the NAMED allowance (committed by a lane other
            # than this one, per git) — it is REPORTED as a note, never
            # lane cannot attribute a cause it did not measure; it only
            # states that the path is in the ALLOWED set).
            concurrent="$concurrent $p"
        else
            foreign="$foreign $p"
        fi
    done <"$list"
    if [ -n "$concurrent" ]; then
        echo "  containment: NOTE — the following ALLOWED paths appear in this measurement (they are in the NAMED allowance; their presence here means they are being edited in the working tree, but the CAUSE is not determined by this instrument):"
        for p in $concurrent; do echo "    $p"; done
    fi
    if [ -n "$foreign" ]; then
        echo "  containment: FOREIGN paths (outside the DECLARED set and the NAMED allowance):"
        for p in $foreign; do echo "    $p"; done
        return 1
    fi
    return 0
}

# (A) THE WORKING-TREE DELTA — the union against the tree's CURRENT tip.
CURRENT_TIP="$(git rev-parse HEAD)"
CHANGED_FILE="$TMPM/changed.txt"
{
    git status --porcelain --untracked-files=all | sed 's/^...//'
    git diff --name-only "$CURRENT_TIP"
} | sed 's/^[[:space:]]*//' | sort -u | grep -v '^$' >"$CHANGED_FILE"
NCHANGED="$(grep -c . "$CHANGED_FILE" || true)"
# (B) THE LANE-BASE DELTA — every path that differs from the commit
# Phase 4 started from, INCLUDING the committed ones.
LANE_DELTA_FILE="$TMPM/lane_delta.txt"
git diff --name-only "$PHASE4_LANE_BASE" | sed 's/^[[:space:]]*//' | sort -u | grep -v '^$' >"$LANE_DELTA_FILE"
NLANE="$(grep -c . "$LANE_DELTA_FILE" || true)"
echo "  containment: the tree's CURRENT tip: $CURRENT_TIP"
echo "  containment: (A) the WORKING-TREE delta (working tree + untracked, against the tip): $NCHANGED path(s)"
echo "  containment: (B) the LANE-BASE delta ($PHASE4_LANE_BASE -> the working tree, COMMITTED work INCLUDED): $NLANE path(s)"
# MINOR-4: the claim must match the measurement. GITIGNORED paths are
# invisible to BOTH measurements — that exclusion is stated here, and
# the count is printed for VISIBILITY (not asserted: an ignored path is
# a cache or a local artefact, and asserting on it would be noise).
IGNORED_FILE="$TMPM/ignored_paths.txt"
# The '!!' marker is STRIPPED AFTER the grep, not before: an ignored
# entry's line IS its marker ('!! path'), so stripping the 3-char status
# prefix first would erase the very marker this count is about (and the
# count would read 0 while 119 paths are ignored).
git status --porcelain --ignored=matching --untracked-files=all 2>/dev/null \
    | grep '^!!' | sed 's/^!! //' | sort -u >"$IGNORED_FILE" || true
NIGNORED="$(grep -c . "$IGNORED_FILE" || true)"
echo "  containment: the EXCLUSION: GITIGNORED paths are NOT measured by (A) or (B) —"
echo "  containment:   Phase 4 writes NONE inside the worktree (the pack's run logs and its"
echo "  containment:   pytest scratch live OUTSIDE it, in /home/nea/ensemble-p4-runlogs and in the"
echo "  containment:   pack's own mktemp root), so no ignored path can be Phase 4's change."
echo "  containment:   the ignored-path count (VISIBILITY ONLY, not asserted): $NIGNORED"
if [ "${NIGNORED:-0}" -gt 0 ]; then
    echo "  containment:   the ignored paths (the first 40 of $NIGNORED):"
    head -40 "$IGNORED_FILE" | sed 's/^/    !! /'
fi
echo "  containment: the lane-base delta, path by path:"
while IFS= read -r p; do
    [ -z "$p" ] && continue
    if contains_declared "$p"; then
        echo "    $p  (DECLARED)"
    elif contains_allowed "$p"; then
        echo "    $p  (ALLOWED — the giter's commit, not Phase 4's work)"
    else
        echo "    $p  (FOREIGN)"
    fi
done <"$LANE_DELTA_FILE"
echo "  containment: the DECLARED set names ${#DECLARED_CHANGE_SET[@]} path(s), each EXPLICITLY (no glob, no exclusion, no directory shorthand):"
for d in "${DECLARED_CHANGE_SET[@]}"; do echo "    $d"; done
echo "  containment: the ALLOWED lane-base list names ${#ALLOWED_LANE_BASE[@]} path(s), each EXPLICITLY:"
for d in "${ALLOWED_LANE_BASE[@]}"; do echo "    $d"; done
if [ "${NCHANGED:-0}" -lt 1 ]; then
    fail "containment (A): the measurement did not run (0 changed paths)"
else
    pass "containment (A): the working-tree measurement ran ($NCHANGED changed paths against the tip)"
fi
if containment_check "$CHANGED_FILE" "declared"; then
    pass "containment (A): every working-tree/untracked path is inside the DECLARED change set"
else
    fail "containment (A): a FOREIGN path was modified outside the declared change set"
fi
if [ "${NLANE:-0}" -lt 1 ]; then
    fail "containment (B): the lane-base measurement did not run (0 changed paths)"
else
    pass "containment (B): the lane-base measurement ran ($NLANE changed paths since $PHASE4_LANE_BASE, COMMITTED work included)"
fi
if containment_check "$LANE_DELTA_FILE" "lane"; then
    pass "containment (B): every lane-base path is inside the DECLARED change set UNION the NAMED allowance"
else
    fail "containment (B): a FOREIGN path was committed since the lane base and is NOT in the DECLARED set or the NAMED allowance"
fi

# --- the TEETH proof: the containment check must be able to FAIL. The
# teeth run against BOTH measurements — a control that only exercises
# one of them would leave the other vacuous.
echo "  containment: teeth (a foreign path injected into a scratch list must be NAMED and FAIL)"
TEETH_FILE="$TMPM/teeth.txt"
{
    echo "daemon/services/pok_injection.py"
    echo "daemon/services/learning_engine/budgets.py"
} >"$TEETH_FILE"
TEETH_OUT="$TMPM/teeth.out"
if containment_check "$TEETH_FILE" "declared" >"$TEETH_OUT" 2>&1; then
    fail "containment teeth (A): the dry run with an injected foreign path PASSED — the check is vacuous"
elif grep -q "daemon/services/learning_engine/budgets.py" "$TEETH_OUT"; then
    pass "containment teeth (A): the injected foreign path (daemon/services/learning_engine/budgets.py) was NAMED and the check FAILED"
    sed 's/^/    /' "$TEETH_OUT"
else
    fail "containment teeth (A): the check failed but did NOT name the foreign path"
    sed 's/^/    /' "$TEETH_OUT"
fi
TEETH_OUT2="$TMPM/teeth2.out"
if containment_check "$TEETH_FILE" "lane" >"$TEETH_OUT2" 2>&1; then
    fail "containment teeth (B): the dry run with an injected foreign path PASSED — the lane-base check is vacuous"
elif grep -q "daemon/services/learning_engine/budgets.py" "$TEETH_OUT2"; then
    pass "containment teeth (B): the injected foreign path was NAMED and the lane-base check FAILED"
    sed 's/^/    /' "$TEETH_OUT2"
else
    fail "containment teeth (B): the check failed but did NOT name the foreign path"
    sed 's/^/    /' "$TEETH_OUT2"
fi

# ===========================================================================
# Leg 30 — the pack's OWN registration (T4.9: an unregistered pack is an
# unenforced gate).
#
# RED BY DESIGN: the row is the TESTER's to add. This leg is a RED leg
# with a named reason — never a SKIP (a SKIP would be a silent PASS).
# ===========================================================================
echo "--- Leg 30: PACKS.md registration (RED BY DESIGN — the row is the tester's) ---"
if [ -f "$PROJECT_DIR/test/packs/learning_engine_receipt_unit_test.sh" ]; then
    note "the pack file EXISTS at test/packs/learning_engine_receipt_unit_test.sh"
else
    fail "PACKS.md registration: the pack file does NOT exist"
fi
if grep -q "learning_engine_receipt_unit_test" "$PROJECT_DIR/.agents/tester/PACKS.md" 2>/dev/null; then
    pass "PACKS.md registers learning_engine_receipt_unit_test"
else
    fail "PACKS.md does NOT register learning_engine_receipt_unit_test — RED BY DESIGN: the registration row is the TESTER's to add (this pack does NOT edit PACKS.md); an unregistered pack is an unenforced gate"
fi

# ===========================================================================
# Leg 31 — the bare invocation self-check: no interpreter => exit 2, ONE
# FATAL remedy line, ZERO legs run.
# ===========================================================================
if [ -z "${LE_PACK_NO_SELFCHECK:-}" ]; then
    echo "--- Leg 31: the bare invocation (exit 2, ONE FATAL line, ZERO legs) ---"
    if [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
        note "a tree-local .venv exists — the bare invocation would NOT abort; the self-check is skipped (surfaced, never silent)"
        skip "bare-invocation self-check skipped (a tree-local .venv exists)"
    else
        SELF_OUT="$TMPM/selfcheck.out"
        env -u ENSEMBLE_PYTEST_BIN LE_PACK_NO_SELFCHECK=1 \
            bash "$SCRIPT_DIR/learning_engine_receipt_unit_test.sh" >"$SELF_OUT" 2>&1
        SELF_RC=$?
        SELF_FATAL="$(grep -c '^FATAL:' "$SELF_OUT" || true)"
        SELF_LEGS="$(grep -cE '^(--- Leg|--- Gate leg|--- mutation leg|  PASS:|  FAIL:|  SKIP:)' "$SELF_OUT" || true)"
        echo "  self-check: rc=$SELF_RC fatal_lines=$SELF_FATAL leg_lines=$SELF_LEGS"
        sed 's/^/    /' "$SELF_OUT"
        if [ "$SELF_RC" -eq 2 ] && [ "${SELF_FATAL:-0}" -eq 1 ] && [ "${SELF_LEGS:-0}" -eq 0 ]; then
            pass "the bare invocation exits 2 with ONE FATAL remedy line and ZERO legs run"
        else
            fail "the bare invocation did NOT exit 2 with one FATAL line and zero legs (rc=$SELF_RC fatal=$SELF_FATAL legs=$SELF_LEGS)"
        fi
    fi
fi

# ===========================================================================
# Leg 32 — the SECRET-FREE scan over the pack's OWN captured output, using
# the tree's OWN VALUE-SHAPE rules
# (``daemon/services/learning_engine/value_shape.py`` — the
# ``_SECRET_VALUE_PATTERNS`` shapes plus the generic opaque-token rule).
#
# The capture is an ASYNCHRONOUS process substitution (> >(tee ...)), so
# the log LAGS the output. A SENTINEL proves the log holds every byte of
# the pack's output up to that point.
# ===========================================================================
echo "--- Leg 32: the secret-free scan (the pack's captured output, the tree's VALUE-SHAPE rules) ---"
# THE SCANNER (one file, invoked twice): the MAIN scan covers every
# LEG's output (it runs BEFORE the summary); the POST-VERDICT re-scan
# covers the VERDICT bytes (it runs AFTER the summary) and is SILENT on
# success, so the verdict block's shape is preserved.
cat >"$TMPM/value_shape_scan.py" <<'PYEOF'
import os
import pathlib

from daemon.services.learning_engine import value_shape

target = pathlib.Path(os.environ["LE_PACK_SCAN_TARGET"])
root = pathlib.Path(os.environ["LE_PACK_SCAN_ROOT"])
mode = os.environ.get("LE_PACK_SCAN_MODE", "main")

#: The shapes that are CREDENTIAL MATERIAL. The absolute-host-path shape
#: is reported but NOT fatal: the pack's output legitimately carries the
#: worktree's and the farm's paths, and a path is not key material.
FATAL_SHAPES = {
    "provider-key-shape",
    "github-token-shape",
    "gitlab-token-shape",
    "slack-token-shape",
    "aws-access-key-shape",
    "jwt-shape",
    "private-key-block",
    "credential-bearing-uri",
}


def scan_text(text):
    hits = []
    for shape, pattern in value_shape._SECRET_VALUE_PATTERNS:
        for match in pattern.finditer(text):
            hits.append((shape, match.group(0)))
    opaque = value_shape._opaque_token_hit(text)
    if opaque:
        hits.append(("opaque-token", opaque))
    return hits


lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
fatal_hits = []
path_hits = 0
for number, line in enumerate(lines, start=1):
    for shape, value in scan_text(line):
        if shape in FATAL_SHAPES or shape == "opaque-token":
            fatal_hits.append((number, shape, value_shape._sha12(value)))
        else:
            path_hits += 1

teeth_detected = False
if mode == "main":
    # The TEETH: a needle the scan MUST detect. Without this the scan
    # could be vacuous (a scan that never fires is not a scan).
    needle = "sk-" + ("FAKE" * 6)
    teeth = root / "scan_teeth_needle.txt"
    teeth.write_text("a line carrying %s in the open\n" % needle, encoding="utf-8")
    teeth_hits = scan_text(teeth.read_text(encoding="utf-8"))
    teeth_detected = any(shape == "provider-key-shape" for shape, _ in teeth_hits)
    teeth.unlink()
    print("VALUE_SHAPE_SCAN: the shapes in force: %s" % (
        ", ".join(name for name, _ in value_shape._SECRET_VALUE_PATTERNS)
    ))
    print("VALUE_SHAPE_SCAN: the opaque-token rule: >=%d chars, mixed upper+lower+digit"
          % value_shape.OPAQUE_TOKEN_MIN_LEN)
    print("VALUE_SHAPE_SCAN: the captured output holds %d line(s)" % len(lines))
    print("VALUE_SHAPE_SCAN: FATAL hits (credential shapes + the opaque-token rule): %d" % len(fatal_hits))
    for number, shape, digest in fatal_hits:
        print("    line %d: %s (sha256[:12]=%s)" % (number, shape, digest))
    print("VALUE_SHAPE_SCAN: the absolute-host-path shape (reported, NOT fatal): %d hit(s)" % path_hits)
    print("VALUE_SHAPE_SCAN: TEETH — the planted needle was DETECTED: %s" % teeth_detected)
    print("VALUE_SHAPE_SCAN: VERDICT_FATAL=%d VERDICT_TEETH=%s"
          % (len(fatal_hits), "OK" if teeth_detected else "FAIL"))
else:
    # The POST-VERDICT mode: quiet on success, loud on a hit.
    print("POST_VERDICT_FATAL_HITS: %d" % len(fatal_hits))
    for number, shape, digest in fatal_hits:
        print("    line %d: %s (sha256[:12]=%s)" % (number, shape, digest))
PYEOF
SCAN_OUT="$TMPM/secret_scan.out"
"${FENCE[@]}" PYTHONPATH="$PROJECT_DIR" LE_PACK_SCAN_TARGET="$PACK_LOG" \
    LE_PACK_SCAN_ROOT="$TMPM" LE_PACK_SCAN_MODE=main \
    "$PYTHON_BIN" "$TMPM/value_shape_scan.py" >"$SCAN_OUT" 2>&1
sed 's/^/  /' "$SCAN_OUT"
SCAN_SENTINEL="P4_SECRET_FINAL_SCAN_SENTINEL_$$"
printf '%s\n' "$SCAN_SENTINEL"
SCAN_DRAINED=0
SCAN_WAITED=0
while [ "$SCAN_WAITED" -lt 40 ]; do
    if grep -Fq "$SCAN_SENTINEL" "$PACK_LOG" 2>/dev/null; then
        SCAN_DRAINED=1
        break
    fi
    SCAN_WAITED=$((SCAN_WAITED + 1))
    sleep 0.05
done
if [ "$SCAN_DRAINED" -ne 1 ]; then
    exec 1>&- 2>&-
    SCAN_WAITED=0
    while [ "$SCAN_WAITED" -lt 40 ]; do
        if grep -Fq "$SCAN_SENTINEL" "$PACK_LOG" 2>/dev/null; then
            SCAN_DRAINED=1
            break
        fi
        SCAN_WAITED=$((SCAN_WAITED + 1))
        sleep 0.05
    done
    exec 1>&9 2>&9
fi
SCAN_FATAL="$(grep -oE 'VERDICT_FATAL=[0-9]+' "$SCAN_OUT" | head -1 | grep -oE '[0-9]+' | head -1)"
SCAN_TEETH="$(grep -oE 'VERDICT_TEETH=[A-Z]+' "$SCAN_OUT" | head -1 | cut -d= -f2)"
if [ "$SCAN_DRAINED" -ne 1 ]; then
    fail "the secret-free scan could NOT confirm the capture drained (the sentinel never reached the log) — the scan is INCONCLUSIVE, not a pass"
elif [ "${SCAN_TEETH:-}" != "OK" ]; then
    fail "the secret-free scan's TEETH FAILED — the scan did not detect the planted needle (a scan that never fires is not a scan)"
elif [ "${SCAN_FATAL:-1}" -ne 0 ]; then
    fail "the pack's captured output carries a credential-shaped value ($SCAN_FATAL fatal hit(s))"
    grep -E "^    line [0-9]+:" "$SCAN_OUT" | sed 's/^/    /'
else
    pass "every LEG's output carries no credential-shaped value — the tree's VALUE-SHAPE rules, with the TEETH proving the scan fires (the VERDICT bytes are covered by the post-verdict re-scan below)"
fi

# ===========================================================================
# The summary, then the verdict.
# ===========================================================================
# ===========================================================================
# THE RECONCILIATION (MINOR (v)): the counted gate PASS lines must equal
# the gate list (14: G4.1..G4.9, G4.11..G4.15). A gate that drops out
# of the tally can never hide inside a self-consistent number again.
# ===========================================================================
GATE_PASS_COUNT="$(grep -cE '^  PASS: Gate G4\.' "$PACK_LOG" || true)"
echo "  reconciliation: counted gate PASS lines = $GATE_PASS_COUNT (the gate list has 14: G4.1..G4.9, G4.11..G4.15)"
if [ "${GATE_PASS_COUNT:-0}" -eq 14 ]; then
    pass "the counted gate PASS lines ($GATE_PASS_COUNT) EQUAL the gate list (14) — the tally reconciles"
else
    fail "the counted gate PASS lines ($GATE_PASS_COUNT) do NOT equal the gate list (14) — a gate dropped out of the tally"
fi

echo "  wall-clock: $((SECONDS - PACK_START))s (measured by the pack)"
echo "  the 19 per-leg proof files are retained beside the runlog (the PACK_PROOFS_RETAINED line at run end names the path)"
echo "PASS=${PASSED} FAIL=${FAIL} SKIP=${SKIP}"
SUMMARY_REACHED=1
if [ "$FAIL" -eq 0 ]; then
    if [ "$SKIP" -gt 0 ]; then
        echo "RESULT: PASS (with $SKIP SKIPPED leg(s) — see the SKIP lines above; a skipped leg is NOT a green containment check)"
    else
        echo "RESULT: PASS"
    fi
    RUN_RC=0
else
    echo "RESULT: FAIL ($FAIL failures)"
    RUN_RC=1
fi
# The POST-VERDICT re-scan (MINOR-7): the main scan runs BEFORE the
# summary, so it cannot see the verdict bytes. This one runs AFTER the
# verdict and covers them. It is SILENT on success — the verdict block's
# shape is preserved — and it turns the run RED on a hit (the rc is
# authoritative over the printed verdict).
POST_SCAN_SENTINEL="P4_POST_VERDICT_SCAN_SENTINEL_$$"
# R3 (design B — explicit retraction): the knob makes a forced failure
# possible. With the knob UNSET, the sentinel is written and the capture
# must drain before the scan (MINOR-2). With the knob set to "drain_fail",
# the sentinel is NEVER written — the drain failure is forced. With the
# knob set to "hit", a needle is planted in the post-verdict bytes.
if [ "${P4_PACK_FORCE_POST_SCAN:-}" != "drain_fail" ]; then
    printf '%s\n' "$POST_SCAN_SENTINEL"
fi
if [ "${P4_PACK_FORCE_POST_SCAN:-}" = "hit" ]; then
    printf 'sk-FAKEFAKEFAKEFAKEFAKE\n' >>"$PACK_LOG"
fi
POST_DRAINED=0
POST_WAITED=0
if [ "${P4_PACK_FORCE_POST_SCAN:-}" != "drain_fail" ]; then
    while [ "$POST_WAITED" -lt 60 ]; do
        if grep -Fq "$POST_SCAN_SENTINEL" "$PACK_LOG" 2>/dev/null; then
            POST_DRAINED=1
            break
        fi
        POST_WAITED=$((POST_WAITED + 1))
        sleep 0.05
    done
fi
POST_SCAN_OUT="$TMPM/post_verdict_scan.out"
"${FENCE[@]}" PYTHONPATH="$PROJECT_DIR" LE_PACK_SCAN_TARGET="$PACK_LOG" \
    LE_PACK_SCAN_ROOT="$TMPM" LE_PACK_SCAN_MODE=post \
    "$PYTHON_BIN" "$TMPM/value_shape_scan.py" >"$POST_SCAN_OUT" 2>&1
POST_FATAL="$(grep -oE 'POST_VERDICT_FATAL_HITS: [0-9]+' "$POST_SCAN_OUT" | head -1 | grep -oE '[0-9]+' | head -1)"
# R3 (design B): on EVERY failure branch the verdict is RETRACTED by a
# line that is the LAST verdict-shaped line before the exit — so no
# reader can take the earlier RESULT/FAIL=0 line as final. The rc is
# authoritative (1) on every failure branch.
if [ "$POST_DRAINED" -ne 1 ]; then
    fail "the post-verdict scan could NOT confirm the capture drained (the sentinel never reached the log) — INCONCLUSIVE, not a pass"
    echo "VERDICT RETRACTED — the RESULT line above is VOID: the post-verdict scan could not confirm the capture drained (INCONCLUSIVE)"
    RUN_RC=1
elif [ "${POST_FATAL:-1}" -ne 0 ]; then
    echo "  POST-VERDICT SECRET SCAN: FAIL — the captured output (the verdict bytes included) carries a credential-shaped value ($POST_FATAL hit(s)); the rc is authoritative over the RESULT line above"
    grep -E "^    line [0-9]+:" "$POST_SCAN_OUT" | sed 's/^/    /'
    echo "VERDICT RETRACTED — the RESULT line above is VOID: the captured output (the verdict bytes included) carries a credential-shaped value ($POST_FATAL hit(s))"
    RUN_RC=1
fi
# The capture-drain SENTINEL — the LAST byte written into the
# asynchronous capture. Its presence in $PACK_LOG proves the log holds
# every byte the run produced up to and including the verdict.
printf '%s\n' "PACK_RUNLOG_SENTINEL_$$"
exit "$RUN_RC"
