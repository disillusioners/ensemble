#!/usr/bin/env bash
# test/packs/ram_guard_execstart_brace_escape_unit_test.sh
#
# Pack: ram_guard_execstart_brace_escape_unit_test
# Layer 2 (inner) watchdog: PURE 120s + LIVE 300s (overridable via
# PURE_TIMEOUT / LIVE_TIMEOUT).  Layer 1 (outer) is the dispatcher's wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# THE DEFECT this pack guards (proven 2026-12-22, cross-lane): systemd 255
# applies ExecStart-style variable expansion to the argv items AFTER `--`
# in `systemd-run … -- /bin/sh -c <agent command>` BEFORE /bin/sh runs.
#   Rule 1: ${NAME} is replaced from the UNIT env — EMPTY when absent.
#   Rule 2: when present it renders the UNIT's value (silently different
#           from the shell's).
#   `$$` -> `$`; a bare `$NAME` is never touched; `${#X}` is eaten too.
# The FALSE-PASS shape is the dangerous direction: `n=${#X}; [ -n "$n" ]`
# renders n="" => the guard takes the FALSE path with rc=0 and NO ERROR.
# A shell CANNOT test this from the inside — it is already downstream of
# systemd's expansion — so a test that only asserts the shell's output
# PASSES with the bug still present.
#
# TWO LEGS, TWO FILES, BOTH REQUIRED:
#   LEG 1 (always runs, needs no systemd) — tests/unit/services/
#     test_ram_guard_execstart_escape.py — the PURE tests of the escape
#     helper (module brace-m1-escape).  A MISSING target is a LOUD FAIL,
#     never a silent pass: on the pre-fix base this file does not exist,
#     and that absence must be visible (the file appears at integration).
#   LEG 2 (the LIVE proof) — tests/unit/services/
#     test_ram_guard_execstart_escape_live.py — mints ONE real transient
#     unit and asserts BOTH the STORED form (the unit's ExecStart, read
#     while the payload is alive, plus the systemd-run CLIENT's own
#     /proc cmdline: the ESCAPED `$${X}` / `$${#X}` present, no bare
#     `${X}`) and the SHELL's view (a=[abc], len=[3], dd=[digits],
#     h=[/tmp/brx-home], guard=TRUE, plus the `$X` POSITIVE CONTROL and
#     the payload's own /proc/self/cgroup).  The proof is the PAIR.
#
# NO DEGRADED GREEN.  The live leg is the proof: exit 0 ONLY when it RAN
# and PASSED.  A skip prints
#   RESULT: NOT-VERIFIABLE (live leg skipped: <reason>)
# and exits 1.
#
# ⛔ TRAP — "SKIP THE LIVE LEG" CANNOT BE EXPRESSED AS AN ENV OVERRIDE.
# This pack sets `ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1` INLINE on its own
# pytest invocation (LEG 2), deliberately overriding the ambient value.  An
# external `env -u ENSEMBLE_RAM_GUARD_EXECSTART_LIVE` — or `…=0` — therefore
# CANNOT skip the live leg: the inline assignment wins and the transient
# unit (MemoryMax=64M, a bounded `sleep` payload, one tracking id) still
# runs.  The only way to honour a "skip the live leg" instruction is to NOT
# INVOKE THIS PACK.
#
# ⛔ HEREDOC TRAP (why this pack cannot be pasted through a `cat <<EOF`):
# on a PRE-FIX exec lane any `${…}` inside the pasted text is expanded
# against the UNIT env (eaten) before bash ever sees it — the very defect
# this pack guards.  Author the file with a WRITE TOOL, never a heredoc.
#
# FENCES: per-VARIABLE env scrub (`env -u POSTGRES_*` is a SILENT NO-OP —
# bash does not glob env names), both boot-sweep guards pinned (a
# daemon-child shell would otherwise let the RamGuard boot sweep kill live
# exec units), `PYTHONPATH` pinned to this repo root so the worktree
# `daemon` wins, no daemon boot, no live DB, no network.  The only side
# effect is ONE transient user-bus unit named from a module-local tracking
# id (`t-brx-execstart-proof`), which the live leg releases itself.
#
# PRE-FIX CONTROL: on a base WITHOUT the fix the live leg is RED BY DESIGN
# (leg (a): the stored ExecStart carries the raw ${X} / ${#X}; leg (b):
# a=[] , len=[] , dd=[$] , h=[the UNIT's HOME] , guard=FALSE with rc=0 —
# while the `$X` control, the cgroup attribution and the capability probe
# stay GREEN).  That RED-at-base run IS the sensitivity control; a GREEN
# scratch-patched copy proves the test DISCRIMINATES.

set -euo pipefail

PACK_NAME="ram_guard_execstart_brace_escape_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

PURE_TARGET="tests/unit/services/test_ram_guard_execstart_escape.py"
LIVE_TARGET="tests/unit/services/test_ram_guard_execstart_escape_live.py"

PURE_TIMEOUT="${PURE_TIMEOUT:-120}"
LIVE_TIMEOUT="${LIVE_TIMEOUT:-300}"

PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3)"
fi

# ── fences ────────────────────────────────────────────────────────────────
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE DATABASE_URL
unset DATABASE_URL_POSTGRES ENSEMBLE_CONFIG ENSEMBLE_DATA_DIR
export ENSEMBLE_SELF_ENV=dev
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="${REPO_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Leg 1 (pure) : ${PURE_TARGET}"
echo "Leg 2 (live) : ${LIVE_TARGET}   [inline ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1]"
echo "Python       : ${PYTHON_BIN}"
echo "Repo root    : ${REPO_ROOT}"
echo

# ── LEG 1 — the PURE escape-helper tests (no systemd needed) ──────────────
echo "--- LEG 1: pure escape-helper tests ---"
if [ ! -f "${PURE_TARGET}" ]; then
    echo "RESULT: FAIL (the registered target ${PURE_TARGET} is missing)"
    echo "        (expected on the PRE-FIX base — it lands with module brace-m1-escape)"
    exit 1
fi

set +e
timeout "${PURE_TIMEOUT}" "${PYTHON_BIN}" -m pytest "${PURE_TARGET}" \
    -p no:cacheprovider -q -rs --timeout=90
pure_rc=$?
set -e

if [ "${pure_rc}" -eq 124 ]; then
    echo
    echo "RESULT: TIMEOUT (pure leg exceeded its ${PURE_TIMEOUT}s cap)"
    exit 124
fi
if [ "${pure_rc}" -ne 0 ]; then
    echo
    echo "RESULT: FAIL (pure leg pytest exit=${pure_rc})"
    exit 1
fi
echo "LEG 1: PASS"
echo

# ── LEG 2 — the LIVE two-leg proof (the inline opt-in wins) ───────────────
echo "--- LEG 2: LIVE two-leg ExecStart proof ---"
if [ ! -f "${LIVE_TARGET}" ]; then
    echo "RESULT: FAIL (the registered target ${LIVE_TARGET} is missing)"
    exit 1
fi

live_log="$(mktemp "${TMPDIR:-/tmp}/ram-guard-brx-live.XXXXXX")"
set +e
ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1 timeout "${LIVE_TIMEOUT}" "${PYTHON_BIN}" -m pytest "${LIVE_TARGET}" \
    -p no:cacheprovider -q -rs -v --timeout=240 > "${live_log}" 2>&1
live_rc=$?
set -e
cat "${live_log}"

if [ "${live_rc}" -eq 124 ]; then
    echo
    echo "RESULT: TIMEOUT (live leg exceeded its ${LIVE_TIMEOUT}s cap)"
    exit 124
fi

if [ "${live_rc}" -eq 0 ]; then
    if grep -qE '[0-9]+ skipped' "${live_log}"; then
        skip_reason="$(grep -m1 -E 'SKIPPED \[' "${live_log}" | sed -E 's/^SKIPPED \[[0-9]+\] [^ ]+:[0-9]+: //')"
        echo
        echo "RESULT: NOT-VERIFIABLE (live leg skipped: ${skip_reason:-reason not captured})"
        exit 1
    fi
    if ! grep -qE '[0-9]+ passed' "${live_log}"; then
        echo
        echo "RESULT: FAIL (VACUOUS — the live leg produced NO pytest summary: the suite did not run)"
        exit 1
    fi
    echo
    echo "RESULT: PASS"
    exit 0
fi

echo
echo "RESULT: FAIL (live leg pytest exit=${live_rc})"
echo "        (RED at a PRE-FIX base is the EXPECTED control — see the header)"
exit 1
