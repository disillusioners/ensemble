#!/usr/bin/env bash
# Test Pack: ens_db_pre_image_mutation_sonic
# Sonic tester verification for commission dec5-closeout-fixes (fix1 —
# daemon/tools/ens_db_tools.py pre-image capture: RETURNING strip, SAVEPOINT
# tx-safety, dry-run/commit parity).
#
# WHAT IT PROVES (mutation discrimination — a pin that cannot fail is a
# finding): the pins in tests/unit/tools/test_ens_db_pre_image_parity.py are
# NOT VACUOUS. Three plantable mutations are applied to a SCRATCH COPY of
# daemon/tools/ens_db_tools.py; each MUST turn its pin(s) RED; the scratch
# copy is then restored BYTE-IDENTICALLY (sha256 before/after) and the suite
# MUST go GREEN again.
#
#   M-A  pre-fix RETURNING-swallowing WHERE regex -> parse + parity pins RED
#   M-B  SAVEPOINT guard dropped (bare execute)     -> tx-safety pins RED
#   M-C  dry-run pre-image helper call removed      -> parity pin RED
#
# fix1-r2 MECHANICAL UPDATES (the three mutations, the hermetic scratch-copy
# method, the byte-identical restore assertion and the required-RED node ids
# are UNCHANGED):
#   * EXPECT_COLLECTED 13 -> 17 — fix1-r2 added 4 pins (the LIMIT-immunity
#     class: same-line ``--``, same-line ``/* ... */``, unterminated ``/*``,
#     comment-text-can-not-smuggle-SQL).
#   * M-A's ANCHOR re-targeted only (the code shape moved): the mutated line
#     now reads ``where_clause = _strip_trailing_returning(tail).strip() or
#     None`` (fix1-r2 routes the tail through the comment stripper first).
#     M-A's MUTATION MEANING IS IDENTICAL — MUT_A_NEW is still the pre-fix
#     raw-tail line (``where_clause = m.group(1).strip()``), i.e. the
#     RETURNING-swallowing WHERE regex — and it still turns the same
#     required-RED pins RED.
#
# v0.33.6 (fix2) MECHANICAL UPDATES (the three mutations, the hermetic
# scratch-copy method, the byte-identical restore assertion and the
# required-RED node ids are UNCHANGED):
#   * EXPECT_COLLECTED 17 -> 22 — fix2 (v0.33.6) added 5 pins (the
#     dollar-quote-immunity class: a ``--`` inside a dollar literal is NOT
#     a comment, a ``;`` inside a dollar literal does NOT terminate the
#     statement, a ``;`` inside a single-quoted literal runs to the FINAL
#     ``;``, an unterminated dollar literal truncates the tail at the
#     literal's start, and the ``$$`` empty-tag form is recognised). The
#     census is re-stamped in the SAME commit that adds the pins — a node
#     must not be able to vanish silently.
#   * M-A's ANCHOR is UNCHANGED and its MUTATION MEANING is preserved: the
#     fixed module keeps the mutated line ``where_clause =
#     _strip_trailing_returning(tail).strip() or None`` byte-identical, and
#     the WHERE-locating regex still exposes the raw post-WHERE text as
#     ``m.group(1)`` (fix2 moved only the tail END to the scan), so
#     MUT_A_NEW (``where_clause = m.group(1).strip()``) still plants the
#     pre-fix raw-tail line and still turns the same required-RED pins RED.

# HERMETIC: SQLite only (the suite never contacts a DB server), no daemon, no
# live install, no network, no writes outside the mktemp scratch dir. The
# WORKTREE module file is never opened for writing — its sha256 is captured
# before the run and asserted UNCHANGED after it.
#
# Dual-layer timeout: 300 s per pytest leg (caller convention: timeout 600).
# Usage: cd $WT && timeout 600 bash test/packs/ens_db_pre_image_mutation_sonic_test.sh
#        (PYTHON_BIN overrides the interpreter; default = canonical venv)
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR"

# Per-variable env scrub (`env -u POSTGRES_*` is a silent NO-OP) — the suite
# is SQLite-only and must never be able to reach a DB server.
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_TEST_PG_URL=

PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then echo "RESULT: FAIL (no python interpreter)"; exit 1; fi

MODULE_REL="daemon/tools/ens_db_tools.py"
TEST_REL="tests/unit/tools/test_ens_db_pre_image_parity.py"
EXPECT_COLLECTED=22

if [ ! -f "$MODULE_REL" ]; then echo "RESULT: FAIL (missing $MODULE_REL)"; exit 1; fi
if [ ! -f "$TEST_REL" ]; then echo "RESULT: FAIL (missing $TEST_REL)"; exit 1; fi

SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/ens-db-preimg-mutation.XXXXXX")"
cleanup() { rm -rf "$SCRATCH"; }
trap cleanup EXIT

WORKTREE_SHA_BEFORE="$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$MODULE_REL")"
cp -f "$MODULE_REL" "$SCRATCH/pristine_ens_db_tools.py"
cp -f "$SCRATCH/pristine_ens_db_tools.py" "$SCRATCH/ens_db_tools.py"

FAILED=0
STEP=""

note() { echo "  $1"; }
fail() { echo "  FAIL: $1"; FAILED=1; }

# ── the shadow loader ─────────────────────────────────────────────────────
cat > "$SCRATCH/sonic_shadow_plugin.py" <<'PYEOF'
"""Shadow `daemon.tools.ens_db_tools` with a SCRATCH COPY (never the worktree).

Loaded under the REAL module name so relative imports (`from ._schema_registry
import tool`) resolve against the real `daemon.tools` package and the test
module's own imports resolve to the SHADOW.
"""
import importlib.util
import os
import sys
from pathlib import Path

REAL_NAME = "daemon.tools.ens_db_tools"


def _install() -> None:
    path = os.environ.get("SONIC_SHADOW_MODULE", "")
    if not path:
        return
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"SONIC_SHADOW_MODULE missing: {p}")
    import daemon.tools  # noqa: F401
    spec = importlib.util.spec_from_file_location(REAL_NAME, str(p))
    if spec is None or spec.loader is None:
        raise SystemExit("SONIC_SHADOW_MODULE: cannot build an import spec")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[REAL_NAME] = mod
    spec.loader.exec_module(mod)
    setattr(sys.modules["daemon.tools"], "ens_db_tools", mod)


_install()
PYEOF

# ── the mutation helper (anchor-unique, refuses a fuzzy edit) ─────────────
cat > "$SCRATCH/mutate.py" <<'PYEOF'
"""Plant ONE mutation in the scratch copy. Refuses a non-unique anchor."""
import hashlib
import sys
from pathlib import Path

target = Path(sys.argv[1])
mode = sys.argv[2]

MUT_A_OLD = "        where_clause = _strip_trailing_returning(tail).strip() or None\n"
MUT_A_NEW = "        where_clause = m.group(1).strip()\n"

MUT_B_OLD = '''    # TX safety (fix1): run the shadow SELECT inside a SAVEPOINT so a
    # failed capture cannot abort the caller's transaction.
    try:
        nested = session.begin_nested()
    except Exception as exc:
        logger.warning(
            "ens_db_repair_execute: pre-image capture skipped — "
            "savepoint (begin_nested) unavailable: %s", exc,
        )
        return None
    try:
        result = session.execute(text(preview_sql))
        rows = _rows_to_dicts(result)
    except Exception as exc:
        try:
            nested.rollback()  # ROLLBACK TO SAVEPOINT — outer tx intact
        except Exception as rb_exc:
            logger.warning(
                "ens_db_repair_execute: pre-image savepoint rollback "
                "itself failed: %s", rb_exc,
            )
        logger.warning(
            "ens_db_repair_execute: pre-image shadow SELECT failed "
            "(rolled back to savepoint; outer transaction left usable): %s",
            exc,
        )
        return None
    try:
        nested.commit()  # RELEASE SAVEPOINT — shadow SELECT leaves no trace
    except Exception as exc:
        logger.warning(
            "ens_db_repair_execute: pre-image savepoint release failed "
            "(capture kept; caller's error path owns the tx from here): %s",
            exc,
        )
    return rows
'''
MUT_B_NEW = '''    try:
        result = session.execute(text(preview_sql))
        rows = _rows_to_dicts(result)
    except Exception as exc:
        logger.warning(
            "ens_db_repair_execute: pre-image capture failed: %s", exc,
        )
        return None
    return rows
'''

MUT_C_OLD = '''                try:
                    pre_rows = _capture_pre_image_sqlite_safe(
                        session, sql, repair_engine
                    )
                    if pre_rows is None:
                        preview_lines.append(
                            "PRE-IMAGE: unavailable (shadow SELECT returned "
                            "None — parse found no UPDATE/DELETE table, or the "
                            "savepoint-guarded shadow SELECT failed; details in "
                            "the daemon log)"
                        )
                    else:
                        preview_lines.append(
                            f"PRE-IMAGE: {len(pre_rows)} row(s) captured via the "
                            f"commit path's shadow SELECT (LIMIT "
                            f"{DRY_RUN_PREVIEW_ROWS})"
                        )
                except Exception as exc:
                    preview_lines.append(
                        f"PRE-IMAGE: capture could not run "
                        f"({type(exc).__name__}: {str(exc)[:160]})"
                    )
'''
MUT_C_NEW = '''                preview_lines.append(
                    "PRE-IMAGE: 0 row(s) captured via the "
                    f"commit path's shadow SELECT (LIMIT "
                    f"{DRY_RUN_PREVIEW_ROWS})"
                )
'''

MUTS = {"A": (MUT_A_OLD, MUT_A_NEW), "B": (MUT_B_OLD, MUT_B_NEW), "C": (MUT_C_OLD, MUT_C_NEW)}

old, new = MUTS[mode]
src = target.read_text()
n = src.count(old)
if n != 1:
    print(f"REFUSED: mutation {mode} anchor matched {n} times (need exactly 1)")
    sys.exit(2)
before = hashlib.sha256(src.encode()).hexdigest()
target.write_text(src.replace(old, new))
after = hashlib.sha256(target.read_bytes()).hexdigest()
print(f"mutation {mode} applied: {before} -> {after}")
PYEOF

# ── the runner ────────────────────────────────────────────────────────────
run_suite() {  # $1 = log label ; echoes the pytest rc
  local label="$1"
  SONIC_SHADOW_MODULE="$SCRATCH/ens_db_tools.py" \
  PYTHONPATH="$SCRATCH:$PROJECT_DIR" \
  PYTEST_PLUGINS=sonic_shadow_plugin \
  timeout 300 "$PY" -m pytest "$TEST_REL" -q --no-header --tb=line \
    -p no:cacheprovider > "$SCRATCH/$label.log" 2>&1
  echo $?
}

summary_line() { tail -n 3 "$SCRATCH/$1.log" | grep -E '[0-9]+ (passed|failed)' | tail -n 1; }
passed_count() { grep -oE '[0-9]+ passed' "$SCRATCH/$1.log" | tail -n 1 | cut -d' ' -f1; }
failed_count() { grep -oE '[0-9]+ failed' "$SCRATCH/$1.log" | tail -n 1 | cut -d' ' -f1; }
red_nodes() { grep -oE '^FAILED [^ ]+' "$SCRATCH/$1.log" | sed 's/^FAILED //' | sort -u; }

expect_green() {  # $1 = label ; $2 = pytest rc
  local label="$1" rc="$2" p f
  p="$(passed_count "$label")"; f="$(failed_count "$label")"
  if [ "$rc" -ne 0 ]; then fail "$label: pytest rc=$rc (expected 0)"; fi
  if [ "${f:-0}" != "0" ]; then fail "$label: $f node(s) FAILED (expected 0)"; fi
  if [ "${p:-0}" != "$EXPECT_COLLECTED" ]; then
    fail "$label: collected/passed=${p:-?} (census pin $EXPECT_COLLECTED) — silent test removal cannot stay green"
  fi
}

expect_red() {  # $1 = label ; $2 = pytest rc ; $3.. = REQUIRED RED node ids
  local label="$1"; shift
  local rc="$1"; shift
  local nodes node
  nodes="$(red_nodes "$label")"
  if [ "$rc" -eq 0 ]; then fail "$label: pytest rc=0 (expected non-zero — the mutation must RED a pin)"; fi
  if [ -z "$nodes" ]; then fail "$label: no FAILED node ids in the log"; fi
  for node in "$@"; do
    if ! printf '%s\n' "$nodes" | grep -qF -- "$node"; then
      fail "$label: required RED node missing: $node"
    fi
  done
  note "$label: RED nodes ="
  printf '%s\n' "$nodes" | sed 's/^/    /'
}

restore_scratch() {  # restore byte-identically from the pristine copy
  cp -f "$SCRATCH/pristine_ens_db_tools.py" "$SCRATCH/ens_db_tools.py"
  local a b
  a="$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$SCRATCH/pristine_ens_db_tools.py")"
  b="$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$SCRATCH/ens_db_tools.py")"
  if [ "$a" != "$b" ]; then fail "scratch restore NOT byte-identical ($a != $b)"; fi
  note "scratch restored byte-identically: $b"
}

echo "PACK: ens_db_pre_image_mutation_sonic"
echo "  project  : $PROJECT_DIR"
echo "  module   : $MODULE_REL"
echo "  test     : $TEST_REL"
echo "  scratch  : $SCRATCH"
echo "  worktree module sha256 (before): $WORKTREE_SHA_BEFORE"
echo

# ── leg 0 — baseline GREEN (the scratch copy is a faithful stand-in) ──────
echo "[leg 0] baseline (scratch copy == worktree bytes)"
RC="$(run_suite baseline)"
note "$(summary_line baseline)"
expect_green baseline "$RC"
echo

# ── leg 1 — M-A: pre-fix RETURNING-swallowing WHERE regex ────────────────
echo "[leg 1] M-A: plant the pre-fix RETURNING-swallowing WHERE regex"
if ! "$PY" "$SCRATCH/mutate.py" "$SCRATCH/ens_db_tools.py" A; then
  fail "M-A: mutation not applied (anchor drift)"
else
  RC="$(run_suite mut_a)"
  note "$(summary_line mut_a)"
  expect_red mut_a "$RC" \
    "TestParseTrailingReturning::test_update_returning_not_captured_into_where" \
    "TestParityHelperInvokedOnBothPaths::test_same_statement_invokes_helper_on_dry_run_and_commit"
  restore_scratch
  RC="$(run_suite mut_a_restored)"
  note "$(summary_line mut_a_restored)"
  expect_green mut_a_restored "$RC"
fi
echo

# ── leg 2 — M-B: drop the SAVEPOINT guard ────────────────────────────────
echo "[leg 2] M-B: drop the SAVEPOINT guard (bare execute, no rollback)"
if ! "$PY" "$SCRATCH/mutate.py" "$SCRATCH/ens_db_tools.py" B; then
  fail "M-B: mutation not applied (anchor drift)"
else
  RC="$(run_suite mut_b)"
  note "$(summary_line mut_b)"
  expect_red mut_b "$RC" \
    "TestTxSafetySavepoint::test_failed_shadow_select_uses_savepoint_and_leaves_tx_usable"
  restore_scratch
  RC="$(run_suite mut_b_restored)"
  note "$(summary_line mut_b_restored)"
  expect_green mut_b_restored "$RC"
fi
echo

# ── leg 3 — M-C: remove the dry-run pre-image helper call ────────────────
echo "[leg 3] M-C: remove the dry-run DML pre-image helper call (pre-fix1 shape)"
if ! "$PY" "$SCRATCH/mutate.py" "$SCRATCH/ens_db_tools.py" C; then
  fail "M-C: mutation not applied (anchor drift)"
else
  RC="$(run_suite mut_c)"
  note "$(summary_line mut_c)"
  expect_red mut_c "$RC" \
    "TestParityHelperInvokedOnBothPaths::test_same_statement_invokes_helper_on_dry_run_and_commit"
  restore_scratch
  RC="$(run_suite mut_c_restored)"
  note "$(summary_line mut_c_restored)"
  expect_green mut_c_restored "$RC"
fi
echo

# ── leg 4 — the worktree file was never touched ──────────────────────────
echo "[leg 4] the worktree module file is untouched"
WORKTREE_SHA_AFTER="$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$MODULE_REL")"
if [ "$WORKTREE_SHA_BEFORE" != "$WORKTREE_SHA_AFTER" ]; then
  fail "worktree module sha256 CHANGED ($WORKTREE_SHA_BEFORE -> $WORKTREE_SHA_AFTER)"
else
  note "worktree module sha256 unchanged: $WORKTREE_SHA_AFTER"
fi
if command -v git >/dev/null 2>&1; then
  if [ -n "$(git status --porcelain -- "$MODULE_REL")" ]; then
    fail "git reports the worktree module as MODIFIED"
  else
    note "git status for $MODULE_REL: clean"
  fi
fi

echo
if [ "$FAILED" -eq 0 ]; then echo "RESULT: PASS"; exit 0; fi
echo "RESULT: FAIL"; exit 1
