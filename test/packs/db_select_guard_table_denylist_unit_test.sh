#!/usr/bin/env bash
# =============================================================================
# Test Pack: db_select_guard_table_denylist_unit_test
#
# Lane: feature/ba-db-m3-pins (base f21d6c835 — modules 1+2 of commission
#       wi-25d0d3c5 merged: the table denylist in the shared SELECT guard +
#       the BA read-only db grant).
#
# WHAT IT PINS
#   tests/unit/tools/test_db_select_guard_table_denylist.py  71 nodes — the
#       TABLE-DENYLIST contract of the shared SELECT guard
#       (daemon/tools/db_tools.py):
#         1. the NORMALIZATION MATRIX — plain / mixed-case / upper-case /
#            schema-qualified / double-quoted / bracket-quoted /
#            comment-suffixed / JOIN / CTE references to `infra_assets` are
#            refused with the TYPED DenylistedTableError (a ValueError
#            subclass) whose message names the table, while the near-miss
#            names (infra_assets_x / x_infra_assets / infraassets), the
#            string-literal mention, the comment-only mentions and the
#            benign tables stay ALLOWED; the 5 LITERAL-AWARE legs pin the
#            F1 bypass family (`--` or `/*` INSIDE a literal, a
#            newline-terminated `--`, an apostrophe inside a comment, a
#            literal before a real reference);
#         2. the INDIRECT PATHS — the string-argument read families
#            (query_to_xml* / table_to_xml* / dblink*) are refused BY
#            FUNCTION NAME, including an unknown future member
#            (word-boundary stem + \w*, fail closed) and the documented
#            dblink_url column false-refusal, while near-miss names that do
#            NOT begin with a stem stay allowed;
#         3. the EXEMPTION LIST — TABLE_DENYLIST_EXEMPT_AGENTS is PINNED
#            EMPTY (fail closed) in both tool modules, the default call
#            refuses, and enforce_table_denylist=False allows (the mechanism
#            is live);
#         4. the TWO CALL SITES — db_postgres_dml_select and
#            ens_db_postgres_select both refuse `infra_assets` BEFORE any
#            executor is reached (spy pool / spy engine record-and-raise),
#            with a benign-SELECT positive control proving the tools still
#            execute; both seams NAME the refused table (F6, the documented
#            N9 exception) while every other guard refusal stays
#            class-name-only;
#         5. the FIXTURE-TABLE PROOF — an in-memory SQLite database with a
#            table literally named `infra_assets` holding DUMMY rows: the
#            guard refuses pre-execution, and the same query executes once
#            the denylist is disarmed (the refusal is the denylist, not a
#            missing table);
#         6. the FAIL-CLOSED + F4 class — SQLScanError (a ValueError) on an
#            unterminated literal / block comment, the cause named at BOTH
#            seams, and `SELECT '--' ; DROP TABLE x` refused by the
#            multi-statement check;
#         7. the 6-leg COUNTER-MUTATION matrix (M1 denylist emptied / M2
#            indirect family emptied / M3 a `ba` exemption planted / M4 the
#            guard no-oped / M5 the denylist normalizer replaced by the
#            identity / M6 _scan_sql replaced by the LEGACY literal-blind
#            pipeline) — every leg must RED under its own planted defect (a
#            leg that stays GREEN is a FAIL, never a skip) and the
#            benign-SELECT positive control stays green under EVERY mutation.
#   tests/test_db_select_guard.py                            40 nodes — the
#       pre-existing SELECT-only guard contract (no regression).
#   tests/unit/tools/test_ens_db_tools_select_only.py        17 nodes — the
#       ens-db select-only guard + per-tx statement_timeout (no regression).
#   tests/unit/agents/test_ba_agent.py                       52 nodes — the BA
#       agent contract pack, incl. the db-grant legs M14/M15.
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
#   - NO daemon boot, NO live DB, NO PG credential, NO live-shaped path: the
#     denylist pack is pure-function + in-memory sqlite3 + stubs only.
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
#
# NO DESELECTS: every node in the four target files is expected GREEN at this
# lane's base (the seven base-proven pre-existing reds of the BA pack live in
# OTHER files — test_maintenancer_agent.py / test_pok_grant_pins.py — which
# this pack does NOT cover).
# =============================================================================
set -u

PACK_NAME="db_select_guard_table_denylist_unit_test"

echo "=== Test Pack: ${PACK_NAME} ==="

# --- locate the repo root from THIS pack's own location (never a hard-coded
#     host path), so the pack runs unchanged on a plain clone or a worktree.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

# --- drift pin: this pack only runs on a tree that already carries the
#     merged table denylist (commission wi-25d0d3c5 modules 1+2 merged at
#     f21d6c835).
git merge-base --is-ancestor f21d6c835 HEAD || {
  echo "RESULT: FAIL (DRIFT — base f21d6c835 is not an ancestor of HEAD)"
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
  tests/unit/tools/test_db_select_guard_table_denylist.py
  tests/test_db_select_guard.py
  tests/unit/tools/test_ens_db_tools_select_only.py
  tests/unit/agents/test_ba_agent.py
)

for f in "${UNIT_FILES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: required test file missing: $f" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

# --- PER-VARIABLE scrub (a POSTGRES_* glob is a SILENT NO-OP in bash).
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u ENSEMBLE_TEST_PG_URL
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
# LEG 2 — the denylist pin pack + the guard/BA contract files it rides with.
# ---------------------------------------------------------------------------
echo
echo "--- LEG 2: denylist pin pack + guard + BA contract files ---"
OUT="$(mktemp)"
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
