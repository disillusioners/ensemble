#!/bin/sh
# ============================================================================
# run_disk_inflight_detector.sh — ENVELOPE for the in-flight disk-cleanup
# detector (INVOCATION-AGNOSTIC: file form AND envelope form).
#
# Interface:
#   $1 = repo root (REQUIRED)
#   $2 = db name   (REQUIRED for the DB form; an OPTION-SHAPED $2 — a token
#        beginning with "-", e.g. "--path" — is the DOCUMENTED no-DB
#        fallback: the detector runs WITHOUT --allow-db, the fence refuses
#        before any connection, and the DEGRADED payload is surfaced)
#   $@ = extra detector args (passed through)
#
# Environment overrides (all optional; the pinned values below are the defaults):
#   ENSEMBLE_REPO_ROOT, ENSEMBLE_PINNED_COMMIT_SHA, ENSEMBLE_PINNED_BLOB_SHA256,
#   ENSEMBLE_PINNED_PATH, ENSEMBLE_PYTHON
#
# File form:      <repo>/scripts/maintenance/run_disk_inflight_detector.sh <repo> <db> [args...]
# No-DB form:     <repo>/scripts/maintenance/run_disk_inflight_detector.sh <repo> --path /some/dir --threshold 90 ...
# Envelope form:  git -C <repo> show <MERGE_SHA>:scripts/maintenance/run_disk_inflight_detector.sh | sh -s -- <repo> <db> [args...]
#
# All git calls use `git -C "$REPO_ROOT"` so the wrapper works from any cwd
# and does NOT depend on $0 or its own directory (it must not: in the
# envelope form, stdin is the script itself and $0 is "sh").
#
# TOPOLOGY REQUIREMENT (stated, not discovered — 2026-12-01 close-out): the
# pinned-commit guard needs the commit OBJECT, so this wrapper runs only in a
# FULL-HISTORY clone of the repo.  A `--depth 1` clone has no pinned commit
# ("pinned commit … is not a commit object" refusal) and a `git archive`
# export has no .git at all.  "runs in a plain clone" = FULL-HISTORY plain
# clone.  This is a venue requirement, not a defect.
#
# Credentials come from the AMBIENT environment only (POSTGRES_* / DATABASE_URL
# sourced by the caller).  Never printed, never in argv.  The detector opens a
# read-only session by construction (PGOPTIONS='-c default_transaction_read_only=on').
#
# pipefail is NOT POSIX — /bin/sh on this host is dash, which REJECTS
# `set -o pipefail` and would die before failing closed.  The use is
# therefore CONDITIONAL.
# ============================================================================

# --- pinned values (re-pin whenever the detector changes) -------------------
# WHAT THIS PIN COVERS (round-6 final re-cut, 2026-12-16): the detector blob
# at commit 652bf1c75 — the CLEANUP-CHILD-PRECEDENCE build: the message_queue
# second-ledger carrier (``_mq_sql_psycopg`` / ``MQ_LIVE_STATUSES``) AND the
# derived status literals (``_MQ_STATUS_LITERALS_SQL``), the cleanup-child
# precedence rules (``CLEANUP_KIND_TOKENS``), AND the control-plane TRAILER
# GRAMMAR (``_TRAILING_META_RE`` / ``extract_kind_token``).
# Both values MUST move together: the pinned commit MUST CARRY the blob
# (guard (a): ``cat-file -e <sha>:<path>``) and the sha256 MUST be the blob AT
# that commit (guard (b)) — a pin naming a commit that does NOT carry the blob
# makes the whole envelope NON-FUNCTIONAL (its own blob guard refuses before
# anything runs).
: "${ENSEMBLE_PINNED_COMMIT_SHA:=652bf1c756a96bd8048fcda5ad6825a292dd44ab}"
: "${ENSEMBLE_PINNED_BLOB_SHA256:=0cbc5762d236fce593df2ff64dfbc5a484ef33b55894237fca00edf8335ad38c}"
: "${ENSEMBLE_PINNED_PATH:=scripts/maintenance/disk_inflight_detector.py}"

# --- arguments --------------------------------------------------------------
REPO_ROOT="${1:-${ENSEMBLE_REPO_ROOT:-}}"
DB_NAME="${2:-}"
if [ -z "$REPO_ROOT" ]; then
    echo "usage: $0 <repo_root> <db_name> [extra detector args...]" >&2
    exit 2
fi
# (b) "no DB operand" recognition (2026-12-05):
#   - $2 genuinely ABSENT or EMPTY -> the caller named no db at all: refuse
#     at the usage guard above (same usage message, rc 2).
#   - $2 OPTION-SHAPED (begins with "-", e.g. "--path") -> the DOCUMENTED
#     no-DB fallback invocation and LEGITIMATE: the caller put detector args
#     in $2's position.  Run WITHOUT --allow-db (so the detector's fence
#     produces the correctly-labelled DEGRADED measurement — never a
#     connection), and shift ONLY the repo root so the caller's args
#     ("--path ... --threshold ...") still reach the detector — the old
#     unconditional `shift 2` ATE the first detector arg and left
#     `--allow-db` with no operand.
#   - otherwise -> the envelope form: $2 is the allow-listed db name.
NO_DB_MODE=0
if [ -z "$DB_NAME" ]; then
    echo "usage: $0 <repo_root> <db_name> [extra detector args...]" >&2
    exit 2
fi
case "$DB_NAME" in
    -*)
        NO_DB_MODE=1
        shift 1
        # NO COVERAGE LINE HERE (2026-12-06, D1): at this point NOTHING has
        # run — the interpreter is not resolved, the pinned object and blob
        # sha256 are not verified, `git show` has not produced the script and
        # the detector has not executed.  A coverage line printed HERE would
        # claim a detector run that never happened.  The line is emitted
        # INSIDE the detector-failure branch instead, where every claim it
        # makes is true BY CONSTRUCTION.
        ;;
    *)
        shift 2
        ;;
esac

# --- conditional pipefail (POSIX-safe) -------------------------------------
if (set -o pipefail) 2>/dev/null; then
    set -o pipefail
fi
set -u

# --- python interpreter ------------------------------------------------------
if [ -n "${ENSEMBLE_PYTHON:-}" ]; then
    PYTHON="$ENSEMBLE_PYTHON"
elif [ -x "$REPO_ROOT/.venv/bin/python" ]; then
    PYTHON="$REPO_ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON="$(command -v python3)"
else
    echo "wrapper: no python interpreter found" >&2
    exit 2
fi

# --- (a) verify the OBJECT --------------------------------------------------
OBJ_TYPE="$(git -C "$REPO_ROOT" cat-file -t "$ENSEMBLE_PINNED_COMMIT_SHA" 2>/dev/null || true)"
if [ "$OBJ_TYPE" != "commit" ]; then
    echo "wrapper: pinned commit $ENSEMBLE_PINNED_COMMIT_SHA is not a commit object (got: ${OBJ_TYPE:-<none>})" >&2
    exit 2
fi
if ! git -C "$REPO_ROOT" cat-file -e "$ENSEMBLE_PINNED_COMMIT_SHA:$ENSEMBLE_PINNED_PATH" 2>/dev/null; then
    echo "wrapper: pinned path $ENSEMBLE_PINNED_COMMIT_SHA:$ENSEMBLE_PINNED_PATH does not exist" >&2
    exit 2
fi

# --- (b) verify the BLOB's sha256 BEFORE executing --------------------------
BLOB_SHA="$(git -C "$REPO_ROOT" show "$ENSEMBLE_PINNED_COMMIT_SHA:$ENSEMBLE_PINNED_PATH" 2>/dev/null | sha256sum | cut -d' ' -f1)"
if [ "$BLOB_SHA" != "$ENSEMBLE_PINNED_BLOB_SHA256" ]; then
    echo "wrapper: blob sha256 mismatch (got $BLOB_SHA, pinned $ENSEMBLE_PINNED_BLOB_SHA256)" >&2
    exit 2
fi

# --- (c)+(d) pipe the script from the object; fail closed --------------------
OUT_FILE="$(mktemp)"
trap 'rm -f "$OUT_FILE" "$OUT_FILE.script"' EXIT HUP INT TERM

# Run the pipeline; capture its status without relying on pipefail (which may
# be unavailable under dash).  We write the python's stdout to OUT_FILE and
# check both halves.
git -C "$REPO_ROOT" show "$ENSEMBLE_PINNED_COMMIT_SHA:$ENSEMBLE_PINNED_PATH" >"$OUT_FILE.script" 2>/dev/null
if [ ! -s "$OUT_FILE.script" ]; then
    echo "wrapper: git show produced no script bytes" >&2
    rm -f "$OUT_FILE.script"
    exit 2
fi
# verify the staged script's hash matches the pinned blob (defense in depth)
STAGED_SHA="$(sha256sum "$OUT_FILE.script" | cut -d' ' -f1)"
if [ "$STAGED_SHA" != "$ENSEMBLE_PINNED_BLOB_SHA256" ]; then
    echo "wrapper: staged script sha256 mismatch" >&2
    rm -f "$OUT_FILE.script"
    exit 2
fi

if [ "$NO_DB_MODE" -eq 1 ]; then
    # no-DB fallback: NEVER emit --allow-db (with or without an operand) and
    # NEVER invent a db name the caller did not supply.  The detector's own
    # fence resolves the ambient target (or none) and refuses BEFORE any
    # connection — the refusal is the degraded payload, not a failure to run.
    "$PYTHON" "$OUT_FILE.script" "$@" >"$OUT_FILE"
else
    "$PYTHON" "$OUT_FILE.script" --allow-db "$DB_NAME" "$@" >"$OUT_FILE"
fi
PY_RC=$?
rm -f "$OUT_FILE.script"
if [ "$PY_RC" -ne 0 ]; then
    echo "wrapper: detector exited non-zero (rc=$PY_RC)" >&2
    # (J) THE DEGRADED PAYLOAD MUST REACH STDOUT.  The detector's rc-2 paths
    # (fence refusal, no db target, ledger read failure, ...) still emit
    # their machine-readable DEGRADED payload ({"measurement": "degraded",
    # "in_flight": null, ...}) on THEIR stdout, which this envelope captured
    # in OUT_FILE.  A blind measurement must be machine-readable on stdout
    # (json.loads(stdout) must succeed and 'measurement' must be readable)
    # on BOTH paths — success AND degraded.  Conditions: stdout gets the
    # payload ONLY when OUT_FILE is non-empty AND parses as JSON; otherwise
    # stdout stays clean and the content is surfaced on stderr alone.
    # KEEP the stderr surfacing too (additive, not a replacement) and KEEP
    # rc 2: a degraded reading is NOT a successful measurement.
    if [ -s "$OUT_FILE" ] && "$PYTHON" -c "import json,sys; json.load(open(sys.argv[1]))" "$OUT_FILE" >/dev/null 2>&1; then
        cat "$OUT_FILE" >&2
        cat "$OUT_FILE"
        # (D1) THE NO-DB COVERAGE LINE LIVES HERE AND NOWHERE ELSE.  At this
        # point the detector HAS run, HAS produced a machine-readable payload,
        # and the payload IS the degraded contract (measurement "degraded",
        # every census field NULL) — so every claim below is true BY
        # CONSTRUCTION.  Nothing is claimed when the run never happened (no
        # interpreter, a bad pin, an empty `git show`) or when there is no
        # valid JSON payload to describe.
        #
        # WHY EACH CLAIM CANNOT BE FALSE:
        #   * "the wrapper added no --allow-db" — the NO-DB branch passes ONLY
        #     "$@" to the detector; the wrapper itself never adds the flag.
        #     (The CALLER may still pass --allow-db through "$@" — that is why
        #     the claim is about the WRAPPER and not about the invocation.)
        #   * "the dispatch ledger (never read)" — true for EVERY degraded
        #     payload: the argument/env-file refusals, the target resolution
        #     and the fence all precede the row scan, the post-connect name
        #     mismatch precedes it too (zero rows scanned), and a raised
        #     ledger read means it was not read.
        #   * "in-flight state is UNKNOWN" — the census fields are NULL, so
        #     the population is unknown, not empty.
        #   * "the disk usage measurement is NOT a census reading" — on a
        #     degraded payload `disk_pct` is NULL; any real statvfs number
        #     rides ONLY under the explicitly-named `disk_pct_measured`, which
        #     is NOT a census field and never rehabilitates the payload.
        if [ "$NO_DB_MODE" -eq 1 ] && "$PYTHON" -c "import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get('measurement') == 'degraded' else 1)" "$OUT_FILE" >/dev/null 2>&1; then
            echo 'wrapper: NO-DB MODE — the wrapper added no --allow-db; NOT covered: the dispatch ledger (never read, so in-flight state is UNKNOWN); the disk usage measurement is NOT a census reading (any real number rides only under disk_pct_measured); The degraded branch CANNOT prove in-flight (no ledger, no `token_coverage`) ⇒ degraded = UNKNOWN-in-flight, NOT nothing-in-flight ⇒ IT CAN ONLY SUPPRESS, NEVER AUTHORISE. A named DB is still required to authorise anything.' >&2
        fi
    elif [ -s "$OUT_FILE" ]; then
        cat "$OUT_FILE" >&2
    fi
    exit 2
fi
if [ ! -s "$OUT_FILE" ]; then
    echo "wrapper: detector produced no output on stdout" >&2
    exit 2
fi
# Validate that stdout is JSON (the machine-readable contract).
if ! "$PYTHON" -c "import json,sys; json.load(open(sys.argv[1]))" "$OUT_FILE" >/dev/null 2>&1; then
    echo "wrapper: detector stdout is not valid JSON" >&2
    exit 2
fi

cat "$OUT_FILE"
