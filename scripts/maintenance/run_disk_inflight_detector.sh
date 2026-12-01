#!/bin/bash
# ============================================================================
# run_disk_inflight_detector.sh — ENVELOPE for the in-flight disk-cleanup
# detector.
#
# The detector is a Python script that must be read from a PINNED git object
# (a tagged commit's blob) rather than from the working tree, so that a
# mis-pasted schedule message or a half-edited file can never silently run
# stale code.  This wrapper verifies the object, verifies the blob's sha256,
# and ONLY THEN executes it.  It also refuses to exit 0 unless the detector
# produced JSON on stdout.
#
# The hourly schedule message is ONE line:
#
#     /home/nea/ensemble-src/scripts/maintenance/run_disk_inflight_detector.sh \
#         ensemble_prod
#
# Credentials come from the AMBIENT environment only (POSTGRES_* / DATABASE_URL
# sourced by the caller, e.g. via the daemon's own .env through `env`).  The
# wrapper never prints the environment and never puts a DSN or a password in
# argv.  It never writes to the database (the detector opens a read-only
# session by construction: PGOPTIONS='-c default_transaction_read_only=on').
#
# Pinned values — RE-PIN THESE whenever the detector changes.  They are the
# commit SHA and the blob sha256 of scripts/maintenance/disk_inflight_detector.py
# at the commit that landed the detector.  A mismatch is FAIL CLOSED.
# ----------------------------------------------------------------------------
PINNED_COMMIT_SHA="43d4a57a5ad2d9b8bd09cd4805fbc2075befecdc"
PINNED_BLOB_SHA256="7b7951c03592992f3e2a49202a8f97a373e361e91033b3615b97b9c4b3200f73"
PINNED_PATH="scripts/maintenance/disk_inflight_detector.py"
# ----------------------------------------------------------------------------

set -euo pipefail

# Resolve the repository root from the wrapper's own location.
REPO_ROOT="${ENSEMBLE_REPO_ROOT:-$(cd "$(dirname "$0")/../.." && pwd)}"
cd "$REPO_ROOT"

DB_NAME="${1:-}"
if [ -z "$DB_NAME" ]; then
    echo "usage: $0 <DB_NAME> [extra detector args...]" >&2
    exit 2
fi
shift

# (a) verify the OBJECT.
OBJ_TYPE="$(git cat-file -t "$PINNED_COMMIT_SHA" 2>/dev/null || true)"
if [ "$OBJ_TYPE" != "commit" ]; then
    echo "wrapper: pinned commit $PINNED_COMMIT_SHA is not a commit object (got: ${OBJ_TYPE:-<none>})" >&2
    exit 2
fi
if ! git cat-file -e "$PINNED_COMMIT_SHA:$PINNED_PATH" 2>/dev/null; then
    echo "wrapper: pinned path $PINNED_COMMIT_SHA:$PINNED_PATH does not exist" >&2
    exit 2
fi

# (b) verify the BLOB's sha256 BEFORE executing.
BLOB_SHA="$(git show "$PINNED_COMMIT_SHA:$PINNED_PATH" | sha256sum | cut -d' ' -f1)"
if [ "$BLOB_SHA" != "$PINNED_BLOB_SHA256" ]; then
    echo "wrapper: blob sha256 mismatch (got $BLOB_SHA, pinned $PINNED_BLOB_SHA256)" >&2
    exit 2
fi

# Resolve the python interpreter (prefer the worktree's venv, fall back to PATH).
if [ -x "${ENSEMBLE_PYTHON:-}" ]; then
    PYTHON="$ENSEMBLE_PYTHON"
elif [ -x "$(dirname "$0")/../../.venv/bin/python" ]; then
    PYTHON="$(dirname "$0")/../../.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON="$(command -v python3)"
else
    echo "wrapper: no python interpreter found" >&2
    exit 2
fi

# (c) pipe the script from the object; (e) pipefail is set above.
# (d) "no JSON on stdout" is a FAILURE.
OUT_FILE="$(mktemp)"
trap 'rm -f "$OUT_FILE"' EXIT
set +e
git show "$PINNED_COMMIT_SHA:$PINNED_PATH" | "$PYTHON" - --allow-db "$DB_NAME" "$@" >"$OUT_FILE"
PIPE_RC=$?
set -e
if [ "$PIPE_RC" -ne 0 ]; then
    echo "wrapper: pipeline exited non-zero (rc=$PIPE_RC)" >&2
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
