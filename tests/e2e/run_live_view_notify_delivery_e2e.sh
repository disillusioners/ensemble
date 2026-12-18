#!/usr/bin/env bash
# === Real-boot E2E: the sidecar /notify message-lane delivery ===
#
# Thin wrapper around tests/e2e/live_view_notify_delivery_e2e.py.
# Usage:
#   tests/e2e/run_live_view_notify_delivery_e2e.sh smoke
#   tests/e2e/run_live_view_notify_delivery_e2e.sh --code-sha "$(git rev-parse HEAD)" scale-midturn
#
# THE BUDGET (the real numbers; MA-10)
# -----------------------------------
# * The outer timeout is SCENARIO-AWARE (gate-owner authorization
#   2026-12-18): 600 s for scale-* ONLY, 300 s for every other scenario.
#   It is NON-NEGOTIABLE — it is NEVER raised beyond that.  The outer
#   timeout is IRRELEVANT to the verdict: the harness's INTERNAL budget
#   always produces an explicit verdict BEFORE it.  The applied cap is
#   printed ("cap_s=600 source=scale-override" / "cap_s=300") and
#   exported as NOTIFY_E2E_PACK_CAP_S so the harness derives its budget
#   from the SAME number.
# * The wave's internal budget: NOTIFY_E2E_PACK_BUDGET_S when set; else
#   the applied cap minus the 40 s reserve (560 s for scale, 280 s
#   otherwise).  The poll window is DERIVED from it: deadline - now -
#   reserve.
# * The reserve is >= 40 s: the probe + the children-first teardown (the
#   SIGTERM -> SIGKILL escalation, by exact pid) + the evidence write +
#   the wave-dir removal.
# * The boot is measured against the 120 s boot SLO (the harness reports
#   livez/readyz seconds + the SLO verdict).
# * A wave that cannot finalize inside the budget ends with a loud
#   "budget exhausted: finalized k/N within <budget>s" FAIL — never with
#   a SIGTERM from the cap.  The post-teardown DB truth is recorded
#   separately as an OBSERVATION (it never becomes the PASS basis).
# * The scale legs default to N=10 (the contract), measured cadence
#   ~30 s per notify, and print the MEASURED per-notify finalization
#   latency + the predicted N_max.
#
set -uo pipefail

WT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$WT/.venv/bin/python"

if [ ! -x "$PY" ]; then
  echo "run_live_view_notify_delivery_e2e: no venv python at $PY" >&2
  exit 99
fi

cd "$WT" || exit 97

# The scenario is the first POSITIONAL argument (the harness's argparse);
# flags may come before it, so the values of value-taking flags are
# skipped.  A scale-* scenario gets the authorized 600 s cap, everything
# else keeps 300 s.
VALUE_TAKING_FLAGS=" --code-sha --code-root --main-port --sidecar-port --creator-model --creator-style --scale-n --sweep-evidence-older-than "
SCENARIO=""
expect_value=0
for arg in "$@"; do
  if [ "$expect_value" = 1 ]; then
    expect_value=0
    continue
  fi
  case "$arg" in
    --*=*) continue ;;
    -*)
      case "$VALUE_TAKING_FLAGS" in
        *" $arg "*) expect_value=1 ;;
      esac
      continue
      ;;
    *)
      SCENARIO="$arg"
      break
      ;;
  esac
done

CAP_S=300
CAP_SOURCE="default"
case "$SCENARIO" in
  scale*)
    CAP_S=600
    CAP_SOURCE="scale-override"
    ;;
esac

echo "run_live_view_notify_delivery_e2e: cap_s=$CAP_S source=$CAP_SOURCE scenario=${SCENARIO:-<none>}"

# The env fence is carried by the harness itself (it builds the child
# env from WT/.env + the dev checkout's LLM keys). Only the import-path
# fence is set here.
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$WT"
# The harness derives its internal budget from the SAME cap this wrapper
# applies (an explicit NOTIFY_E2E_PACK_BUDGET_S still wins in the harness).
export NOTIFY_E2E_PACK_CAP_S="$CAP_S"

exec timeout "$CAP_S" "$PY" tests/e2e/live_view_notify_delivery_e2e.py "$@"
