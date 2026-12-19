#!/usr/bin/env bash
# The entry point for the fenced real-boot GREEN harness (the sidecar /notify
# door against a REAL daemon-created creator).
#
# WHAT THIS WRAPPER DOES
#   * the INTERNAL watchdog: the run self-terminates at 290 s and answers
#     "RESULT: TIMEOUT" (exit 124) — the outer pack cap (300 s) is the
#     backstop, never the primary guard;
#   * it runs the harness with the worktree's OWN venv python (the mock
#     LLM, MAIN and the sidecar all boot from it);
#   * it maps the harness rc: 0 -> RESULT: PASS, 1 -> RESULT: FAIL,
#     124 -> RESULT: TIMEOUT (the park phase's own expiry exit 2 surfaces
#     as RESULT: FAIL with the park's EXPIRED line on the transcript);
#   * the phase flags (--phase up|red|down|park, --expect, --creator-kind,
#     --extra-terminal-leg, the ports, --evidence-dir, --keep) pass
#     straight through to the harness (one physical line, "$@").
#
# THE FENCES (each one is a past incident)
#   * ONE physical line per command — a "#" comment inside a
#     backslash-continued command SPLITS it (and a bare "env" then prints
#     the WHOLE environment, live keys included);
#   * the fake HOME is a mktemp dir under /tmp (never a live-shaped
#     $HOME-derived path);
#   * nothing is killed by port or by name — the harness kills only the
#     PIDs it recorded, after a /proc/<pid>/cmdline check;
#   * the live sidecar on 192.168.1.151:9850 is NEVER touched (we bind
#     127.0.0.1:9850 only).

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PYTHON="$REPO_ROOT/.venv/bin/python"
HARNESS="$REPO_ROOT/tests/e2e/live_view_notify_real_creator.py"
WATCHDOG_S=290

FAKE_HOME="$(mktemp -d /tmp/notifyrc-home-XXXXXXXX)"
export HOME=$FAKE_HOME
LOG_FILE="$(mktemp /tmp/notifyrc-run-XXXXXXXX.log)"

cleanup() {
    rm -f "$LOG_FILE"
    rm -rf "$FAKE_HOME"
}
trap cleanup EXIT

if [ ! -x "$PYTHON" ]; then
    echo "RESULT: FAIL"
    echo "the worktree venv python is missing: $PYTHON" >&2
    exit 1
fi

if [ ! -f "$HARNESS" ]; then
    echo "RESULT: FAIL"
    echo "the harness is missing: $HARNESS" >&2
    exit 1
fi

echo "[run] the real-boot GREEN harness (watchdog ${WATCHDOG_S}s) — $*"

timeout --kill-after=10 "$WATCHDOG_S" "$PYTHON" "$HARNESS" "$@" 2>&1 | tee "$LOG_FILE"
RC=${PIPESTATUS[0]}

if [ "$RC" -eq 124 ]; then
    echo "RESULT: TIMEOUT"
    exit 124
fi

if [ "$RC" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
fi

echo "RESULT: FAIL"
exit 1
