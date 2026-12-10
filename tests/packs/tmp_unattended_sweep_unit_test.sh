#!/usr/bin/env bash
# ============================================================================
# tests/packs/tmp_unattended_sweep_unit_test.sh — tmp-first-level-unattended
# class sweep certification pack (module tmpcls-pack, slot 4).
# ============================================================================
# Wrapper pack that runs the unit suite for the tmp-first-level-unattended
# class and CERTIFIES COLLECTION. Pre-merge posture: the unit instrument
# (tests/unit/test_disk_class_tmp_unattended.py) is owned by module slot 2;
# in a tree where it has not landed this pack prints a LOUD SKIP and exits 0.
# The behavioural verdict belongs to the integration tip.
#
# FENCES (house rules):
#   - cd is LOAD-BEARING: resolved from the script's own location.
#   - POSTGRES_* / DATABASE_URL* scrubbed PER-VARIABLE (never the glob form
#     `env -u POSTGRES_*`, which is a silent no-op).
#   - ENSEMBLE_SELF_ENV=dev and ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
#     pinned explicitly.
#   - ENSEMBLE_PYTEST_SCRATCH_ROOT under a fresh mktemp dir.
#   - Certified interpreter: /home/nea/ensemble-src/.venv/bin/python.
# ============================================================================
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

# PRE-MERGE POSTURE: instrument owned by module slot 2.
if [ ! -f "$REPO_ROOT/tests/unit/test_disk_class_tmp_unattended.py" ]; then
    echo "SKIP: instrument absent in this tree (module slot 2 owns it)"
    exit 0
fi

SCRATCH_ROOT="$(mktemp -d)"
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH_ROOT"

OUT_FILE="$(mktemp)"
trap 'rm -f "$OUT_FILE"; rm -rf "$SCRATCH_ROOT"' EXIT

set +e
env -u POSTGRES_DB \
    -u POSTGRES_USER \
    -u POSTGRES_PASSWORD \
    -u POSTGRES_HOST \
    -u POSTGRES_PORT \
    -u DATABASE_URL \
    -u DATABASE_URL_POSTGRES \
    -u ENSEMBLE_CONFIG \
    ENSEMBLE_SELF_ENV=dev \
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH_ROOT" \
    /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_disk_class_tmp_unattended.py \
        --tb=short -q -rfE -p no:cacheprovider --timeout=300 \
        >"$OUT_FILE" 2>&1
RC=$?
set -e

cat "$OUT_FILE"

# FAIL-CLOSED: non-zero pytest exit.
if [ "$RC" -ne 0 ]; then
    echo "FATAL: pytest exited non-zero (rc=$RC)" >&2
    tail -10 "$OUT_FILE" >&2
    exit 1
fi

# FAIL-CLOSED: errors segment in the summary.
if grep -qE '[1-9][0-9]* error' "$OUT_FILE"; then
    echo "FATAL: collection/run reported an errors segment" >&2
    grep -E '[1-9][0-9]* error' "$OUT_FILE" | tail -3 >&2
    exit 1
fi

# FAIL-CLOSED: zero-collected run.
if grep -q 'no tests ran' "$OUT_FILE"; then
    echo "FATAL: zero tests collected (no tests ran)" >&2
    exit 1
fi

echo "PACK OK: tmp_unattended_sweep_unit_test"
exit 0
