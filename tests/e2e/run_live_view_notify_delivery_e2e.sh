#!/usr/bin/env bash
# === Real-boot E2E: the sidecar /notify message-lane delivery ===
#
# Thin wrapper around tests/e2e/live_view_notify_delivery_e2e.py.
# Usage:
#   tests/e2e/run_live_view_notify_delivery_e2e.sh smoke
#   tests/e2e/run_live_view_notify_delivery_e2e.sh --code-sha "$(git rev-parse HEAD)" delivery
#
# The 5-minute cap is the pack contract: every group MUST fit under it.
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
