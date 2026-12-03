#!/usr/bin/env bash
# Test Pack: skill_corrective_generation_allocation_unit_test
#
# Purpose: pin the CORRECTIVE-FIX generation-allocation lane
# (fix/corrective-gen-max-plus-one, 2026-12-03). The corrected child of a
# FIX pair must be minted at the family's next FREE slot
# (`SkillRepository.next_generation` = max(generation)+1 over EVERY row of
# (project_id, name), inactive/superseded rows included) instead of the old
# `skill.generation + 1`, which landed on the sibling's slot of an adjacent
# FIX pair (arms sit at g, g+1) and violated
# `uq_skills_project_name_gen` = UNIQUE(project_id, name, generation).
#
# Covered surface (all in the one file):
#   - lower-arm corrective mints max+1 (the ONLY shape parent+1 breaks);
#   - monotonic repeat (second corrective mints max+2);
#   - max slot held by an INACTIVE/superseded row still succeeds;
#   - the collision predicate `_is_generation_slot_collision` (SQLite column
#     signature + PG constraint-name routes are positive; NOT-NULL / FK /
#     other-UNIQUE are negative);
#   - the non-generation IntegrityError is re-raised UNTOUCHED;
#   - the bounded race retry (one re-derivation, one retry) and the TYPED
#     `SkillGenerationAllocationExhausted` on sustained contention;
#   - fail-closed when the repo exposes no `next_generation`
#     (`SkillGenerationHelperMissing`, both typed refusal + RuntimeError);
#   - DERIVED and CAPTURED still write generation 0;
#   - ANTI-RIGGING: the non-corrective FIX path still derives parent+1
#     (a blanket max+1 there would rig the A/B experiment);
#   - out-of-scope pins: unresolved-pair lower arm still succeeds, zero
#     skill_ab_tests rows created, child auto_load stays False;
#   - the tool envelope surfaces both typed reasons as DATA.
#
# File set:
#   tests/unit/test_skill_corrective_generation_allocation.py
#
# Expected node count: 22 (RE-STAMPED 2026-12-03 at the FROZEN tip 282899291).
# History: 21 @ 93226c737 -> 22 after 6e4916006 added the parameter-echo probe
# `test_parameter_echo_carrying_constraint_literals_cannot_trip_the_predicate`.
# A FLOOR: a count BELOW 22 fails the pack (silent test removal must stay red);
# a count ABOVE 22 passes and prints a DRIFT line (re-measure + re-stamp the
# PACKS.md row).
#
# Timeout: unit pack — dual layer. Script-internal 110s (Layer 2) interrupts a
# hung run; the caller applies the command-level `timeout 300` (Layer 1).
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
EXPECTED_NODES=22
LOG="${SKILL_CORRECTIVE_ALLOC_LOG:-/tmp/skill-corrective-generation-allocation-pack.log}"

echo "=== Test Pack: skill_corrective_generation_allocation_unit_test ==="
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (no project dir)"; exit 1; }

if [ ! -x "$PROJECT_DIR/.venv/bin/python" ]; then
  echo "RESULT: FAIL (MISSING-INTERPRETER — no worktree .venv/bin/python)"
  exit 1
fi

# Per-variable scrub ONLY: `env -u POSTGRES_*` is a silent NO-OP (bash does
# not glob env names), so a "fenced" run could still reach the ambient prod
# DB. This suite is SQLite-only; the scrub keeps it that way on any host.
EXIT_CODE=0
timeout 110 env \
  -u ENSEMBLE_SELF_ENV \
  -u ENSEMBLE_SKILL_EVOLUTION_ENABLED \
  -u ENSEMBLE_SKILL_CAPTURE_ENABLED \
  -u POSTGRES_DB \
  -u POSTGRES_USER \
  -u POSTGRES_PASSWORD \
  -u POSTGRES_HOST \
  -u POSTGRES_PORT \
  -u DATABASE_URL \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  .venv/bin/python -m pytest \
  tests/unit/test_skill_corrective_generation_allocation.py \
  -q --tb=short -p no:cacheprovider \
  --override-ini="addopts=" > "$LOG" 2>&1 || EXIT_CODE=$?

tail -3 "$LOG" | sed 's/^/  /'
grep -E "^FAILED " "$LOG" | sed 's/^/  /' || true

if [ "$EXIT_CODE" -eq 124 ]; then
  echo "RESULT: TIMEOUT (internal 110s timer or outer caller timeout)"
  exit 124
fi

# Non-vacuous guard: ZERO passing nodes is never PASS (a file that collects
# nothing, or is renamed out from under the pack, must not look green).
PASSED="$(grep -oE '[0-9]+ passed' "$LOG" | tail -1 | grep -oE '[0-9]+' || echo 0)"
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  echo "RESULT: FAIL (vacuous — 0 passing nodes collected)"
  exit 1
fi
if [ "$PASSED" -lt "$EXPECTED_NODES" ]; then
  echo "RESULT: FAIL (node-count DROP: $PASSED < expected $EXPECTED_NODES)"
  exit 1
fi
if [ "$PASSED" -gt "$EXPECTED_NODES" ]; then
  echo "  DRIFT: $PASSED passed > expected $EXPECTED_NODES — re-measure and re-stamp the PACKS.md row"
fi
if [ "$EXIT_CODE" -ne 0 ]; then
  echo "RESULT: FAIL"
  exit 1
fi

echo "RESULT: PASS"
exit 0
