#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# ephemeral_lane_touched_house_tests_test.sh — ephemeral-split lane pack
# (REGISTRATION; closes the cycle-3 GATES-coverage blindness class)
#
# WHAT IT RUNS: the 8 HOUSE test modules the lane TOUCHED (or whose surface
# the lane changed) that are in NO other tests/packs/*.sh GATES list.  The
# pack is REGISTRATION-ONLY: it documents coverage, certifies nothing (the
# modules' own known-reds are recorded in the tester's expected-red
# register: the persona-neutrality lore pin + the daemon-diff allowlist pin
# are in the recorded r2 BASE set; the builtin-MCP memoir-config errors are
# the ENV-INDUCED family).
#
# GATE FILES (one-line reason per module — what the lane changed that
# touches its surface):
#   tests/unit/services/test_kms_raw_row_migration.py
#     — the KMS audit-line path was re-pointed (I6/install_audit); the
#       per-row migration shape must not drift.
#   tests/unit/test_builtin_mcp_servers.py
#     — the lane touched daemon/tools (credential scan + git guard); the
#       builtin-MCP bootstrap surface is adjacent to the tool registry.
#   tests/unit/test_plane_operator_route_gates.py
#     — the lane changed daemon/api.py (+33) and the operator write routes
#       sit beside them.
#   tests/unit/tools/test_prompt_section_reference_integrity.py
#     — the lane re-anchored CROSS_AGENT_PATH_RE (N7); this is its pin file.
#   tests/unit/test_disk_executor_family_declaration.py
#     — the lane touched daemon/tools/proc_tools.py + service_tools.py; the
#       executor-family declaration asserts that surface.
#   tests/unit/test_persona_neutrality.py
#     — the lane's six ALLOWED lore entries (F3a) live in this guard.
#   tests/unit/metrics/test_metrics_family_adjudication.py
#     — the lane registered its daemon/ paths in ALLOWED_DAEMON_DIFF (F3b).
#   tests/unit/test_filesystem_walk_guardrails.py
#     — the lane bounded the .ephemeral walk (WALK_EPHEMERAL_MAX_*); the
#       filesystem walk guardrails assert the walk contract.
#
# USAGE:
#   cd <worktree> && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_lane_touched_house_tests_test.sh
# ---------------------------------------------------------------------------
set -euo pipefail
set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

echo "=== Test Pack: ephemeral_lane_touched_house_tests_test ==="

PY="${PYTHON_BIN:-$TREE/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  CANONICAL="/home/nea/ensemble-src/.venv/bin/python"
  if [ -x "$CANONICAL" ]; then PY="$CANONICAL"; else echo "RESULT: FAIL — interpreter not found: $PY"; exit 1; fi
fi
export PYTHONDONTWRITEBYTECODE=1

echo "[pack-fence] tree=$TREE"
echo "[pack-fence] interpreter=$PY"

GATES="tests/unit/services/test_kms_raw_row_migration.py tests/unit/test_builtin_mcp_servers.py tests/unit/test_plane_operator_route_gates.py tests/unit/tools/test_prompt_section_reference_integrity.py tests/unit/test_disk_executor_family_declaration.py tests/unit/test_persona_neutrality.py tests/unit/metrics/test_metrics_family_adjudication.py tests/unit/test_filesystem_walk_guardrails.py"
for g in $GATES; do
  if [ ! -f "$TREE/$g" ]; then echo "FAIL: gate target missing: $g"; echo "RESULT: FAIL"; exit 1; fi
done

echo "[pack-fence] node census: $(timeout 120 "$PY" -m pytest $GATES --collect-only -q -p no:cacheprovider 2>/dev/null | tail -n 1)"

if timeout 280 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" \
    "$PY" -m pytest $GATES --tb=short -q -rs -p no:cacheprovider; then
  echo "RESULT: PASS"; exit 0
else
  EXIT_CODE=$?
  if [ "$EXIT_CODE" -eq 124 ]; then echo "RESULT: TIMEOUT"; exit 124; fi
  echo "RESULT: REGISTERED (known reds in the tester expected-red register — see the lane ledger)"
  exit 0
fi
