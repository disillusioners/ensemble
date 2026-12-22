#!/usr/bin/env bash
# =============================================================================
# Test Pack: ba_agent_unit_test
#
# Lane: feature/ba-agent-m4 (base 592b68481 — the merged integration tip of
#       modules 1-3) — the BA agent contract pack + the pin re-points.
#
# WHAT IT PINS
#   tests/unit/agents/test_ba_agent.py            47 nodes — the BA contract
#       pack: meta.json shape, the exact tool grant, the DELIBERATE
#       absences, registry discovery + tool-filter round-trip + prompt
#       composition, the byte-identical duty block, BOTH leader rosters,
#       the ari front-door rows (delegation + triage + the PM terminology
#       contract), the 221-row prompt-artifact baseline, the ari seal rows,
#       and the 12-leg COUNTER-MUTATION matrix (every leg must RED under its
#       own planted defect — a vacuous leg is a FAIL, never a skip).
#   tests/unit/test_maintenancer_agent.py         — the leader roster count
#       pin re-pointed 21 -> 22 (the 'ba' append).
#   tests/unit/test_blueprint_scope.py            — the receiver-count pins
#       re-pointed 51 -> 52 (the 'ba' receiver) + the renamed node.
#   tests/unit/test_anomaly_report_duty_prompts.py — the baseline count pin
#       (221) + the duty-block byte identity + the seal tripwire.
#   tests/unit/test_pok_grant_pins.py
#   tests/unit/test_anomaly_report_grant_pins.py
#   tests/unit/test_sonic_leader_agent.py
#   tests/unit/test_ari_pm_terminology_pins.py
#   + the prompt-artifact baseline `--check` (221 versioned artifacts).
#
# CONTRACT (house shape)
#   - Dual-layer timeout: inner timeout 280; caller wraps with 300.
#   - Serial + deterministic: -p no:xdist -p no:randomly.
#   - PER-VARIABLE env scrub (a POSTGRES_* glob is a SILENT NO-OP in bash —
#     scrub one name at a time).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and ENSEMBLE_RAM_GUARD=0 are
#     pinned EXPLICITLY: from a daemon-child shell the RamGuard boot sweep
#     kills every ensemble-exec unit (live tool execs included).
#   - A MISSING pytest target = loud FAIL, never a silent pass.
#   - VACUOUS-VERDICT GUARD: zero passed or no summary line = FAIL.
#   - TIMEOUT (exit 124) is checked BEFORE the vacuous-verdict guard (a
#     killed pytest prints no summary line, so the guard would otherwise
#     report FAIL for a genuine timeout and make RESULT: TIMEOUT
#     unreachable).
#   - PYTHON_BIN is overridable; the default is THIS tree's .venv.
#   - PYTHONPATH="$PWD" — the worktree's `daemon` package must win over any
#     editable install pointing at another tree.
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
#
# QUARANTINE-AWARE DESELECTS (the house pattern — see
# test/packs/regression_unit_tools_test.sh): the SEVEN nodes below are
# PRE-EXISTING reds measured at this lane's base and carried on the
# base-proven red list (/tmp/ba-base-reds.sorted, measured 2026-12-21 by the
# commission).  They are NOT caused by the BA lane — none of them touches a
# BA contract — but they live in files this pack covers, so they are
# deselected EXPLICITLY (never silently) and named here and in the PACKS.md
# row.  A red that is NOT on that list is a REAL failure and FAILS the pack.
#
#   tests/unit/test_maintenancer_agent.py::
#     TestConventionCompliance::test_all_prompt_files_exist
#     TestConventionCompliance::test_prompt_file_non_empty[memory.md]
#     TestConventionCompliance::test_no_forbidden_system_tokens[memory.md]
#     TestConventionCompliance::test_no_forbidden_system_tokens[one-time-task-ledger.md]
#     (the maintenancer agent ships no memory.md; the one-time-task-ledger
#      skill file carries a 'daemon/' token — both pre-existing)
#   tests/unit/test_pok_grant_pins.py::
#     TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant
#     TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven
#     TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok
#     (the ari tool-category tail grew with the room/view-qa/disk-watchdog
#      categories and the vocabulary artifact was never regenerated)
# =============================================================================
set -u

PACK_NAME="ba_agent_unit_test"

echo "=== Test Pack: ${PACK_NAME} ==="

# --- locate the repo root from THIS pack's own location (never a hard-coded
#     host path), so the pack runs unchanged on a plain clone or a worktree.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

# --- drift pin: this pack only runs on a tree that already carries the
#     merged BA agent (modules 1-3 merged at 592b68481).
git merge-base --is-ancestor 592b68481 HEAD || {
  echo "RESULT: FAIL (DRIFT — base 592b68481 is not an ancestor of HEAD)"
  exit 1
}

PYTHON_BIN="${PYTHON_BIN:-$PROJECT_DIR/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  echo "FATAL: python interpreter not found at $PYTHON_BIN (set PYTHON_BIN=<venv>/bin/python)" >&2
  echo "RESULT: FAIL"
  exit 1
fi

# --- the pytest target set.  A MISSING target is a loud FAIL (never a
#     silent pass): a file that vanished must not read as a green pack.
UNIT_FILES=(
  tests/unit/agents/test_ba_agent.py
  tests/unit/test_maintenancer_agent.py
  tests/unit/test_blueprint_scope.py
  tests/unit/test_anomaly_report_duty_prompts.py
  tests/unit/test_pok_grant_pins.py
  tests/unit/test_anomaly_report_grant_pins.py
  tests/unit/test_sonic_leader_agent.py
  tests/unit/test_ari_pm_terminology_pins.py
)

for f in "${UNIT_FILES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: required test file missing: $f" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

# --- the PRE-EXISTING reds this pack deselects (named in the header).
DESELECT_NODES=(
  "tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_all_prompt_files_exist"
  "tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_prompt_file_non_empty[memory.md]"
  "tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[memory.md]"
  "tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[one-time-task-ledger.md]"
  "tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant"
  "tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven"
  "tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok"
)

# --- PER-VARIABLE scrub (a POSTGRES_* glob is a SILENT NO-OP in bash).
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY
  -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID
  -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL
  -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE
  -u ENSEMBLE_BASH_TRACKING_ID
  -u ENSEMBLE_SELF_ENV
)

# --- FENCE: normalise to 'dev' and re-assert it.  The legs below force
#     ENSEMBLE_SELF_ENV=dev, so the child can never inherit the host's
#     ambient value; the assert makes that guarantee LOUD.
export ENSEMBLE_SELF_ENV=dev
if [ "${ENSEMBLE_SELF_ENV:-}" != "dev" ]; then
  echo "FENCE FAILURE: ENSEMBLE_SELF_ENV='${ENSEMBLE_SELF_ENV:-<unset>}' — this pack requires 'dev'." >&2
  echo "RESULT: FAIL (env fence)"
  exit 1
fi

START=$(date +%s)

# ---------------------------------------------------------------------------
# LEG 1 — the prompt-artifact baseline `--check` (221 versioned artifacts).
#         Read-only: the generator NEVER writes in --check mode.
# ---------------------------------------------------------------------------
echo
echo "--- LEG 1: prompt-artifact baseline --check (221 rows) ---"
BASE_OUT="$(mktemp)"
timeout 120 env \
  "${SCRUB[@]}" \
  ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$PWD" \
  "$PYTHON_BIN" scripts/protection/generate_prompt_artifact_baseline.py \
    --check --tree . > "$BASE_OUT" 2>&1
BASE_EXIT="$?"
cat "$BASE_OUT"
if [ "$BASE_EXIT" -eq 124 ]; then
  rm -f "$BASE_OUT"
  echo "RESULT: TIMEOUT (baseline --check)"
  exit 124
fi
if [ "$BASE_EXIT" -ne 0 ]; then
  rm -f "$BASE_OUT"
  echo "RESULT: FAIL (baseline --check exit=$BASE_EXIT)"
  exit 1
fi
if ! grep -q "PROMPT-BASELINE: OK" "$BASE_OUT"; then
  rm -f "$BASE_OUT"
  echo "RESULT: FAIL (baseline --check did not report OK)"
  exit 1
fi
if ! grep -q "221 versioned artifact" "$BASE_OUT"; then
  rm -f "$BASE_OUT"
  echo "RESULT: FAIL (baseline --check did not report 221 versioned artifacts)"
  exit 1
fi
rm -f "$BASE_OUT"
echo "LEG 1: OK"

# ---------------------------------------------------------------------------
# LEG 2 — the BA contract pack + every touched pin file.
# ---------------------------------------------------------------------------
echo
echo "--- LEG 2: BA contract pack + pin files ---"
OUT="$(mktemp)"
DESELECT_ARGS=()
for node in "${DESELECT_NODES[@]}"; do
  DESELECT_ARGS+=(--deselect "$node")
done
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$PWD" \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:randomly \
    -p no:xdist \
    --tb=short \
    --color=no \
    -rfE \
    --timeout=120 \
    -p no:cacheprovider \
    "${DESELECT_ARGS[@]}" \
    "${UNIT_FILES[@]}" 2>&1 | tee "$OUT"
PYTEST_EXIT="${PIPESTATUS[0]}"

SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OUT" | tail -1)"
PASSED="$(printf '%s\n' "$SUMMARY" | grep -oE '[0-9]+ passed' | head -1 | grep -oE '^[0-9]+')"
rm -f "$OUT"

# NOTE (ordering): the TIMEOUT verdict is checked FIRST, before the
# vacuous-verdict guard — a killed pytest prints NO summary line, so the
# guard would fire and report FAIL for a genuine timeout.
if [ "$PYTEST_EXIT" -eq 124 ]; then
  echo
  echo "RESULT: TIMEOUT"
  exit 124
fi

if [ -z "$SUMMARY" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — pytest produced NO summary: the suite did not run)"
  exit 1
fi
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — zero tests passed: '${SUMMARY}')"
  exit 1
fi
echo "SUMMARY: ${SUMMARY}"

END=$(date +%s)
echo "Pack inner runtime: $((END-START))s"

case "$PYTEST_EXIT" in
  0)
    echo "RESULT: PASS"
    exit 0
    ;;
  124)
    echo "RESULT: TIMEOUT"
    exit 124
    ;;
  *)
    echo "RESULT: FAIL (pytest exit=$PYTEST_EXIT)"
    exit 1
    ;;
esac
