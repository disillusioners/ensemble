#!/usr/bin/env bash
# === Real-boot E2E: the sidecar /notify message-lane delivery ===
#
# Thin wrapper around tests/e2e/live_view_notify_delivery_e2e.py.
# Usage:
#   tests/e2e/run_live_view_notify_delivery_e2e.sh smoke
#   tests/e2e/run_live_view_notify_delivery_e2e.sh --code-sha "$(git rev-parse HEAD)" delivery
#
# THE BUDGET (the real numbers; MA-10)
# -----------------------------------
# * The pack's outer timeout is 300 s and is NON-NEGOTIABLE — it is NEVER
#   raised here.  The outer timeout is IRRELEVANT to the verdict: the
#   harness's INTERNAL budget always produces an explicit verdict BEFORE
#   it.
# * The wave's internal budget: NOTIFY_E2E_PACK_BUDGET_S (default 280 s).
#   The poll window is DERIVED from it: deadline - now - reserve.
# * The reserve is >= 40 s: the probe + the children-first teardown (the
#   SIGTERM -> SIGKILL escalation, by exact pid) + the evidence write +
#   the wave-dir removal.
# * The boot is measured against the 120 s boot SLO (the harness reports
#   livez/readyz seconds + the SLO verdict).
# * A wave that cannot finalize inside the budget ends with a loud
#   "budget exhausted: finalized k/N within <budget>s" FAIL — never with
#   a SIGTERM from the cap.  The post-teardown DB truth is recorded
#   separately as an OBSERVATION (it never becomes the PASS basis).
# * The scale legs default to N=10 (the contract) and print the MEASURED
#   per-notify finalization latency + the predicted N_max.
#
set -uo pipefail

WT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$WT/.venv/bin/python"

if [ ! -x "$PY" ]; then
  echo "run_live_view_notify_delivery_e2e: no venv python at $PY" >&2
  exit 99
fi

cd "$WT" || exit 97

# The env fence is carried by the harness itself (it builds the child
# env from WT/.env + the dev checkout's LLM keys). Only the import-path
# fence is set here.
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$WT"

exec timeout 300 "$PY" tests/e2e/live_view_notify_delivery_e2e.py "$@"
