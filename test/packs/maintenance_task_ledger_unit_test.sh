#!/usr/bin/env bash
# =============================================================================
# Test Pack: maintenance_task_ledger_unit_test
#
# WHAT IT PINS (the one-time / config-check task ledger — the DELIVERY half):
#
#   L0 FENCE          — the per-variable env scrub is PROVED by a
#                       discriminating pair (the same child WITH and WITHOUT
#                       the scrub).  A scrub leg that passes identically with
#                       and without the scrub proves nothing.
#   L1 UNIT           — the unit tests of the four modules: the catalog
#                       module, the engine module, the ledger module (the
#                       three siblings) and the operator CLI (this
#                       delivery), plus the skill's own pins.
#   L2 PLAN MODE      — the CLI's plan-mode no-mutation proof: the ledger
#                       row COUNT and the row CONTENT HASH are unchanged,
#                       every file in the scratch tree is byte-identical, and
#                       the apply path is structurally never reached from
#                       the plan handler.
#   L3 NEGATIVE CTRL  — the two negative controls, re-proved END TO END
#                       through the CLI/engine on an isolated SQLite DB:
#                       (c1) a DONE task is NEVER re-selected;
#                       (c2) a FAILED task is NEVER recorded as done.
#
# THE PRE-MERGE POSTURE (read this before stamping a verdict)
# ------------------------------------------------------------
# The catalog / engine / ledger modules land in their OWN branches and merge
# AFTER this delivery module.  So on the delivery branch the sibling-
# dependent legs CANNOT run.  The pack detects that by PATH EXISTENCE and
# reports a VISIBLE SKIP with an explicit reason — NEVER a PASS:
#
#   * a sibling module FILE that is ABSENT  ⇒ the dependent legs SKIP with
#     the missing path named;
#   * a sibling module FILE that EXISTS but whose IMPORT fails ⇒ FAIL.
#     A broken sibling is a defect, never a skip.
#
# The verdict line therefore has a third state: ``RESULT: SKIP``.  The pack
# never prints ``RESULT: PASS`` while a required leg was skipped.
#
# House discipline:
#   - ``set -u``; the repo root comes from THIS SCRIPT's own location
#     (never from the cwd);
#   - ``PYTHON_BIN`` overrides the interpreter;
#   - the env scrub is PER-VARIABLE.  NEVER ``env -u POSTGRES_*`` — bash does
#     not glob env names, so that idiom is a SILENT NO-OP and an ambient
#     POSTGRES_DB=ensemble_prod would reach a "fenced" test;
#   - dual-layer timeout: an outer 300 s watchdog around the whole pack plus
#     a 240 s inner guard per leg;
#   - every leg prints PASS / FAIL / SKIP-with-reason;
#   - a missing prerequisite is a LOUD FAIL or a VISIBLE SKIP — never a
#     silent green;
#   - the pack writes ONLY into a mktemp scratch tree under /tmp.  It never
#     touches the live install, the user's home or another lane's worktree.
#
# Invocation:
#   timeout 300 bash test/packs/maintenance_task_ledger_unit_test.sh
# =============================================================================
set -u

PACK="maintenance_task_ledger_unit_test"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
SELF="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"

# ── outer watchdog: the pack always has a 300 s ceiling ─────────────────────
if [ -z "${OTL_PACK_WATCHDOG:-}" ]; then
    OTL_PACK_WATCHDOG=1
    export OTL_PACK_WATCHDOG
    timeout 300 "$SELF" "$@"
    rc=$?
    if [ "$rc" -eq 124 ]; then
        echo "RESULT: FAIL (the pack exceeded its 300 s watchdog)"
        exit 1
    fi
    exit "$rc"
fi

cd "$PROJECT_DIR" || {
    echo "RESULT: FAIL (the repo root could not be entered)"
    exit 1
}

echo "=== Test Pack: ${PACK} ==="
echo "repo root : ${PROJECT_DIR}"

FAILED=0
SKIPPED=0

fail() { echo "FAIL ${PACK}: $*"; FAILED=1; }
pass() { echo "PASS ${PACK}: $*"; }
skip() { echo "SKIP ${PACK}: $*"; SKIPPED=$((SKIPPED + 1)); }

WORK="$(mktemp -d /tmp/otl-pack.XXXXXX)" || {
    echo "RESULT: FAIL (a scratch directory could not be created)"
    exit 1
}
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

# ── the interpreter (PYTHON_BIN overrides) ─────────────────────────────────
PYTHON_BIN="${PYTHON_BIN:-}"
if [ -z "$PYTHON_BIN" ]; then
    for candidate in \
        "$PROJECT_DIR/.venv/bin/python" \
        "/home/nea/ensemble-src/.venv/bin/python" \
        "$(command -v python3 2>/dev/null || true)"
    do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            PYTHON_BIN="$candidate"
            break
        fi
    done
fi
if [ -z "$PYTHON_BIN" ] || [ ! -x "$PYTHON_BIN" ]; then
    echo "FATAL: no usable python interpreter (set PYTHON_BIN)" >&2
    echo "RESULT: FAIL (missing interpreter)"
    exit 1
fi
echo "python    : ${PYTHON_BIN}"

# ── the per-variable env scrub ──────────────────────────────────────────────
# NEVER `env -u POSTGRES_*` — bash does not glob env names, so that is a
# SILENT NO-OP (the house rule).  Every name is listed one by one.
SCRUB=(
    -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
    -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u DATABASE_URL_POSTGRES
    -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGPASSFILE
    -u PGSSLMODE -u PGSERVICE -u PGSERVICEFILE
    -u ENSEMBLE_DB_DSN -u ENSEMBLE_SELF_ENV
    -u OPENAI_API_KEY -u PORT
)

# ── L0 FENCE: the scrub is PROVED by a discriminating pair ─────────────────
echo
echo "=== L0 fence — the env scrub is not vacuous ==="
SCRUB_PROBE='import os,sys; sys.stdout.write("VISIBLE" if os.environ.get("POSTGRES_DB") else "ABSENT")'
# CONTROL: the child WITHOUT the scrub MUST see the sentinel.
CONTROL_OUT="$(POSTGRES_DB=otl_scrub_probe "$PYTHON_BIN" -c "$SCRUB_PROBE" 2>/dev/null || true)"
# SCRUBBED: the SAME child WITH the scrub MUST NOT see it.
SCRUBBED_OUT="$(POSTGRES_DB=otl_scrub_probe env "${SCRUB[@]}" "$PYTHON_BIN" -c "$SCRUB_PROBE" 2>/dev/null || true)"
if [ "$CONTROL_OUT" != "VISIBLE" ]; then
    fail "L0 the control leg did not see the sentinel — the discriminating pair proves nothing"
elif [ "$SCRUBBED_OUT" != "ABSENT" ]; then
    fail "L0 the scrubbed child still saw POSTGRES_DB — the scrub is a no-op"
else
    pass "L0 the scrub hides POSTGRES_DB from the child while the control sees it"
fi

# ── the sibling modules: PATH-EXISTENCE decides skip-vs-fail ───────────────
CATALOG_MODULE="$PROJECT_DIR/daemon/services/maintenance_task_catalog.py"
ENGINE_MODULE="$PROJECT_DIR/daemon/services/maintenance_task_engine.py"
LEDGER_MODULE="$PROJECT_DIR/daemon/repositories/maintenance_task_ledger/__init__.py"
LEDGER_MODULE_FLAT="$PROJECT_DIR/daemon/repositories/maintenance_task_ledger.py"

MISSING=""
[ -f "$CATALOG_MODULE" ] || MISSING="${MISSING} ${CATALOG_MODULE}"
[ -f "$ENGINE_MODULE" ]  || MISSING="${MISSING} ${ENGINE_MODULE}"
if [ ! -f "$LEDGER_MODULE" ] && [ ! -f "$LEDGER_MODULE_FLAT" ]; then
    MISSING="${MISSING} ${LEDGER_MODULE}(or ${LEDGER_MODULE_FLAT})"
fi

SIBLINGS_OK=1
if [ -n "$MISSING" ]; then
    SIBLINGS_OK=0
    skip "the sibling modules are not in this tree yet (${MISSING}) — they merge AFTER this delivery module"
else
    if env "${SCRUB[@]}" "$PYTHON_BIN" -c "
import daemon.services.maintenance_task_catalog
import daemon.services.maintenance_task_engine
import daemon.repositories.maintenance_task_ledger
" >"$WORK/import.out" 2>"$WORK/import.err"; then
        pass "the sibling modules exist AND import cleanly"
    else
        SIBLINGS_OK=0
        fail "the sibling modules EXIST but the import failed (a broken sibling is a FAIL, never a skip): $(head -c 400 "$WORK/import.err")"
    fi
fi

# ── pytest helper (inner 240 s guard per leg) ──────────────────────────────
run_pytest() {
    local label="$1"
    shift
    echo "--- ${label} ---"
    timeout 240 env "${SCRUB[@]}" "$PYTHON_BIN" -m pytest "$@" \
        -q --override-ini="addopts=" -p no:cacheprovider -p no:randomly
    local rc=$?
    if [ "$rc" -eq 0 ]; then
        pass "${label}"
    elif [ "$rc" -eq 124 ]; then
        fail "${label} (the 240 s inner timeout fired)"
    else
        fail "${label} (pytest exit ${rc})"
    fi
}

# ── L1 UNIT: the unit tests of the four modules ───────────────────────────
echo
echo "=== L1 unit — the four modules + the skill pins ==="

run_pytest "L1a the operator CLI unit tests" \
    tests/unit/test_maintenance_task_ledger_cli.py
run_pytest "L1b the skill artifact pins" \
    tests/unit/test_maintenance_task_ledger_skill_pin.py
run_pytest "L1b2 the CLI runnable pin" \
    tests/unit/test_one_time_tasks_cli_runnable.py

if [ "$SIBLINGS_OK" -eq 1 ]; then
    SIBLING_TESTS="$(find "$PROJECT_DIR/tests/unit" -type f \
        -name 'test_*maintenance_task*.py' 2>/dev/null | sort \
        | grep -v '/test_maintenance_task_ledger_cli\.py$' \
        | grep -v '/test_maintenance_task_ledger_skill_pin\.py$' || true)"
    if [ -z "$SIBLING_TESTS" ]; then
        skip "L1c the sibling unit tests — no test file matching test_*maintenance_task*.py was found under tests/unit (the sibling modules land their own suites)"
    else
        for suite in $SIBLING_TESTS; do
            relative="${suite#"$PROJECT_DIR"/}"
            run_pytest "L1c ${relative}" "$relative"
        done
    fi
else
    skip "L1c the sibling unit tests — a sibling module is absent from this tree"
fi

# ── L2 + L3: the plan-mode proof and the two negative controls ────────────
echo
echo "=== L2/L3 — plan-mode no-mutation + the two negative controls ==="
if [ "$SIBLINGS_OK" -ne 1 ]; then
    if [ -n "$MISSING" ]; then
        skip "L2/L3 the plan-mode proof and the negative controls — a sibling module is absent from this tree (${MISSING})"
    else
        fail "L2/L3 the plan-mode proof and the negative controls — a sibling module is present but BROKEN (the import failed above)"
    fi
else
    cat >"$WORK/driver.py" <<'PY_DRIVER'
"""The plan-mode no-mutation proof + the two negative controls.

Runs END TO END through the operator CLI (a subprocess — the real entry
point, not an in-process shortcut) against an ISOLATED SQLite database in
a mktemp scratch tree.  Nothing outside that tree is written.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = "maintenance_task_ledger_unit_test"
REPO = Path(os.environ["OTL_REPO_ROOT"])
CLI = REPO / "scripts" / "maintenance" / "one_time_tasks.py"

FAILURES: list[str] = []
NOTES: list[str] = []


def ok(label: str) -> None:
    print(f"PASS {PACK}: {label}")


def bad(label: str) -> None:
    print(f"FAIL {PACK}: {label}")
    FAILURES.append(label)


def note(label: str) -> None:
    print(f"NOTE {PACK}: {label}")
    NOTES.append(label)


def snapshot(db_path: Path) -> tuple[int, str]:
    """(row count, content hash) over EVERY row of the scratch database."""
    if not db_path.exists():
        return (0, hashlib.sha256(b"").hexdigest())
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    try:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        rows: list[str] = []
        for table in sorted(tables):
            try:
                fetched = conn.execute(f'SELECT * FROM "{table}"').fetchall()
            except sqlite3.Error:
                continue
            rows.extend(repr(tuple(row)) for row in fetched)
        blob = "\n".join(sorted(rows)).encode("utf-8")
        return (len(rows), hashlib.sha256(blob).hexdigest())
    finally:
        conn.close()


def tree_digest(root: Path) -> dict[str, str]:
    """The sha256 of every file in the scratch tree."""
    digests: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digests[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return digests


def cli(*args: str, expect_rc: int = 0) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(REPO),
    )
    if proc.returncode != expect_rc:
        bad(
            f"the CLI {' '.join(args)} exited {proc.returncode} "
            f"(expected {expect_rc}): {(proc.stderr or proc.stdout).strip()[:400]}"
        )
    return proc


def catalog_yaml(task_id, target, *, check_path=None, apply_path=None, include_apply=True):
    check = check_path if check_path is not None else target
    if apply_path is None and include_apply:
        apply_path = check
    lines = [
        "version: 1",
        "tasks:",
        f"  - id: {task_id}",
        "    type: run-once",
        '    title: "pack probe task"',
        "    checks:",
        "      - kind: json_key",
        f"        path: {check}",
        "        key: idleTimeout",
        '        expected: "7200000"',
        "        expected_present: true",
    ]
    if include_apply:
        lines += [
            "    apply:",
            "      kind: json_key_write",
            f"      path: {apply_path}",
            "      key: idleTimeout",
            '      value: "7200000"',
        ]
    return "\n".join(lines) + "\n"


def plan_handler_never_applies() -> None:
    """STRUCTURAL proof: the plan handler never reaches run/seed/prune/apply."""
    tree = ast.parse(CLI.read_text(encoding="utf-8"))
    handler = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_cmd_plan":
            handler = node
            break
    if handler is None:
        bad("the CLI has no _cmd_plan handler to inspect")
        return
    referenced = {
        node.attr
        for node in ast.walk(handler)
        if isinstance(node, ast.Attribute)
    }
    forbidden = {"run", "seed", "prune", "apply"}
    hits = sorted(referenced & forbidden)
    if hits:
        bad(f"the plan handler references {hits} — the apply path must be unreachable from plan")
    else:
        ok("the plan handler references no run/seed/prune/apply attribute")


def main() -> int:
    if not CLI.exists():
        bad(f"the CLI is absent: {CLI}")
        return 1

    plan_handler_never_applies()

    scratch = Path(tempfile.mkdtemp(prefix="otl-", dir="/tmp"))
    try:
        # ── control 1: a DONE task is NEVER re-selected ────────────────────
        db1 = scratch / "ledger1.db"
        catalog1 = scratch / "c1.yaml"
        target1 = scratch / "a.json"
        target1.write_text('{"idleTimeout": "7200000"}', encoding="utf-8")
        catalog1.write_text(catalog_yaml("otl-pack-done", target1), encoding="utf-8")
        allow1 = str(db1)

        cli(
            "run",
            "--catalog", str(catalog1),
            "--db-url", f"sqlite:///{db1}",
            "--allow-db", allow1,
            "--confirm",
        )
        rows_before, hash_before = snapshot(db1)
        files_before = tree_digest(scratch)

        plan = cli(
            "plan",
            "--catalog", str(catalog1),
            "--db-url", f"sqlite:///{db1}",
            "--allow-db", allow1,
            "--json",
        )
        rows_after, hash_after = snapshot(db1)
        files_after = tree_digest(scratch)

        if rows_before != rows_after or hash_before != hash_after:
            bad(
                "the plan command changed the ledger "
                f"(rows {rows_before}->{rows_after}, hash {hash_before[:12]}->{hash_after[:12]})"
            )
        else:
            ok(
                f"the plan command changed NO ledger row (count {rows_after}, "
                f"content hash {hash_after[:12]})"
            )

        changed = [
            name
            for name in sorted(set(files_before) | set(files_after))
            if files_before.get(name) != files_after.get(name)
        ]
        if changed:
            bad(f"the plan command changed file(s): {changed}")
        else:
            ok("the plan command changed NO file in the scratch tree")

        payload: dict = {}
        try:
            payload = json.loads(plan.stdout or "{}")
        except json.JSONDecodeError:
            bad("the plan did not emit JSON")
        decisions = payload.get("decisions") or []
        selected = [d for d in decisions if d.get("selected")]
        if selected:
            bad(f"a DONE task was re-selected by the plan: {selected}")
        else:
            ok("a DONE task is never re-selected (control 1)")

        done_tokens = ("done", "verified", "success", "succeeded", "complete", "completed")
        # ── control 2: a FAILED task is NEVER recorded as done ──────────────
        # LEG A — an apply that CANNOT fix the check: the check reads a
        # MISSING file, the apply writes a DIFFERENT file.  The apply must
        # not be able to turn a failing check into a passing one, so the row
        # must be recorded with status 'failed' (never 'done'), with at least
        # one check reporting ok=false in the evidence.
        db2a = scratch / "ledger2a.db"
        catalog2a = scratch / "c2a.yaml"
        target2a = scratch / "b.json"          # never created => the check FAILS
        apply2a = scratch / "elsewhere.json"   # apply writes here, not to target2a
        catalog2a.write_text(
            catalog_yaml("otl-pack-fail-a", target2a, check_path=target2a, apply_path=apply2a),
            encoding="utf-8",
        )
        allow2a = str(db2a)

        cli(
            "run",
            "--catalog", str(catalog2a),
            "--db-url", f"sqlite:///{db2a}",
            "--allow-db", allow2a,
            "--confirm",
        )
        blob2a = ""
        if db2a.exists():
            import sqlite3

            conn = sqlite3.connect(str(db2a))
            try:
                tables = [
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                ]
                chunks = []
                for table in sorted(tables):
                    try:
                        fetched = conn.execute(f'SELECT * FROM "{table}"').fetchall()
                    except sqlite3.Error:
                        continue
                    chunks.extend(repr(tuple(row)) for row in fetched)
                blob2a = "\n".join(chunks).lower()
            finally:
                conn.close()
        if "otl-pack-fail-a" not in blob2a:
            bad("LEG A (unfixable apply) recorded no row for the failed task")
        elif any(tok in blob2a for tok in done_tokens):
            bad(f"LEG A (unfixable apply): a FAILED task was recorded as done: {blob2a[:400]}")
        elif "'failed'" not in blob2a and '"failed"' not in blob2a:
            bad(f"LEG A (unfixable apply): the row was not recorded as 'failed': {blob2a[:400]}")
        elif '"ok": false' not in blob2a and "'ok': false" not in blob2a and "'ok': False" not in blob2a:
            bad(f"LEG A (unfixable apply): evidence did not record a failing check: {blob2a[:400]}")
        else:
            ok("LEG A (unfixable apply): a failed task is recorded as 'failed' with ok=false evidence")

        # LEG B — NO apply block at all: a run-once whose check fails and
        # which declares no apply.  A pure failure must be recorded as 'failed'.
        db2b = scratch / "ledger2b.db"
        catalog2b = scratch / "c2b.yaml"
        target2b = scratch / "b2.json"  # never created => the check FAILS
        catalog2b.write_text(
            catalog_yaml("otl-pack-fail-b", target2b, include_apply=False),
            encoding="utf-8",
        )
        allow2b = str(db2b)

        cli(
            "run",
            "--catalog", str(catalog2b),
            "--db-url", f"sqlite:///{db2b}",
            "--allow-db", allow2b,
            "--confirm",
        )
        blob2b = ""
        if db2b.exists():
            import sqlite3

            conn = sqlite3.connect(str(db2b))
            try:
                tables = [
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                ]
                chunks = []
                for table in sorted(tables):
                    try:
                        fetched = conn.execute(f'SELECT * FROM "{table}"').fetchall()
                    except sqlite3.Error:
                        continue
                    chunks.extend(repr(tuple(row)) for row in fetched)
                blob2b = "\n".join(chunks).lower()
            finally:
                conn.close()
        if "otl-pack-fail-b" not in blob2b:
            bad("LEG B (no apply) recorded no row for the failed task")
        elif any(tok in blob2b for tok in done_tokens):
            bad(f"LEG B (no apply): a FAILED task was recorded as done: {blob2b[:400]}")
        elif "'failed'" not in blob2b and '"failed"' not in blob2b:
            bad(f"LEG B (no apply): the row was not recorded as 'failed': {blob2b[:400]}")
        elif '"ok": false' not in blob2b and "'ok': false" not in blob2b and "'ok': False" not in blob2b:
            bad(f"LEG B (no apply): evidence did not record a failing check: {blob2b[:400]}")
        else:
            ok("LEG B (no apply): a failed task is recorded as 'failed' with ok=false evidence")
        # (the plan-mode file check and the row-hash proof stand on their own;
        #  the apply path's behaviour is now pinned by LEG A / LEG B above)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    if FAILURES:
        print(f"FAIL {PACK}: {len(FAILURES)} leg(s) failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
PY_DRIVER

    if OTL_REPO_ROOT="$PROJECT_DIR" timeout 240 env "${SCRUB[@]}" \
        OTL_REPO_ROOT="$PROJECT_DIR" "$PYTHON_BIN" "$WORK/driver.py"; then
        pass "L2/L3 the plan-mode proof and the two negative controls"
    else
        fail "L2/L3 the plan-mode proof and the two negative controls"
    fi
fi

# ── the verdict ────────────────────────────────────────────────────────────
echo
if [ "$FAILED" -ne 0 ]; then
    echo "RESULT: FAIL (${FAILED} leg(s) failed)"
    exit 1
fi
if [ "$SKIPPED" -ne 0 ]; then
    echo "RESULT: SKIP (${SKIPPED} leg(s) skipped with an explicit reason — see the SKIP lines above; this pack never reports a PASS while a required leg was skipped)"
    exit 0
fi
echo "RESULT: PASS"
exit 0
