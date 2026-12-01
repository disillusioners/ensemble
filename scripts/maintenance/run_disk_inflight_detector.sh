#!/bin/sh
# ============================================================================
# run_disk_inflight_detector.sh — ENVELOPE for the in-flight disk-cleanup
# detector (INVOCATION-AGNOSTIC: file form AND envelope form).
#
# Interface:
#   $1 = repo root (REQUIRED)
#   $2 = db name   (REQUIRED)
#   $@ = extra detector args (passed through)
#
# Environment overrides (all optional; the pinned values below are the defaults):
#   ENSEMBLE_REPO_ROOT, ENSEMBLE_PINNED_COMMIT_SHA, ENSEMBLE_PINNED_BLOB_SHA256,
#   ENSEMBLE_PINNED_PATH, ENSEMBLE_PYTHON
#
# File form:      <repo>/scripts/maintenance/run_disk_inflight_detector.sh <repo> <db> [args...]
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
: "${ENSEMBLE_PINNED_COMMIT_SHA:=d08bf992d6c1f6f98f8460d397d52876deedef5a}"
: "${ENSEMBLE_PINNED_BLOB_SHA256:=ce644fad1dfe945d979f3fe1b0251345e2ba6b068be6908e4fac5a3164054aaf}"
: "${ENSEMBLE_PINNED_PATH:=scripts/maintenance/disk_inflight_detector.py}"

# --- arguments --------------------------------------------------------------
REPO_ROOT="${1:-${ENSEMBLE_REPO_ROOT:-}}"
DB_NAME="${2:-}"
if [ -z "$REPO_ROOT" ] || [ -z "$DB_NAME" ]; then
    echo "usage: $0 <repo_root> <db_name> [extra detector args...]" >&2
    exit 2
fi
shift 2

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

"$PYTHON" "$OUT_FILE.script" --allow-db "$DB_NAME" "$@" >"$OUT_FILE"
PY_RC=$?
rm -f "$OUT_FILE.script"
if [ "$PY_RC" -ne 0 ]; then
    echo "wrapper: detector exited non-zero (rc=$PY_RC)" >&2
    # SURFACE the refusal JSON (minor 2): the detector already emitted its
    # machine-readable refusal ({"db_target": ..., "error": ...} — e.g. the
    # --allow-db fence refusing before connecting) on ITS stdout, which this
    # envelope captured.  Discarding it hid WHY the run refused.  Re-emit it
    # on stderr so the operator sees the reason, not just the rc.
    if [ -s "$OUT_FILE" ]; then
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
