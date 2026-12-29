#!/usr/bin/env bash
# ============================================================================
# test/packs/skill_load_head_guard_base_tip_parity.sh  (sonic, 2026-12-29)
#
#   sonic — base-vs-tip PARITY GATE for the skill-load-head-guard integration
#   commission (fix round). The pack MEASURES two pinned trees: the merged TIP
#   worktree and its BASE worktree, and turns the integration's six legs into
#   one gate-verifiable command.
#
# WHAT THIS PACK PROVES (and what it refuses to claim):
#   L1  CONTROL — the feature's own 11 suites on the TIP, serial: 230 passed,
#       1 skipped, 0 failed (231 collected).
#   L2  PARITY — the house 61-suite comparison set on BOTH legs (-n 4): the
#       11 feature suites are absent at BASE (checked file-by-file), so BASE
#       runs 61-11=50; collection delta must be exactly 231; the red node-id
#       sets must be IDENTICAL across the legs (net-new reds = 0, base-only
#       reds = 0) and EQUAL to the 11 base-proven pre-existing reds.
#   L3  DISPUTED ADJUDICATION — the disputed node list run SERIALLY (-n 0) on
#       BOTH legs, one leg AFTER the other (never concurrent: the 30 s
#       per-test pytest-timeout + tiktoken BPE under CPU contention produced
#       a FALSE tip-side red on 2026-12-29). THE GATE IS DETERMINISTIC, NOT
#       A COIN FLIP ON A LOAD-DEPENDENT RED: (a) BOTH legs EXECUTED every
#       disputed node (each leg's passed+failed equals the disputed node
#       count — a leg cannot pass by running nothing), (b) the two legs'
#       serial RED SETS are IDENTICAL (the property every measurement agrees
#       on), (c) neither leg produced ZERO counts (a leg that ran nothing
#       FAILS loudly; empty sets are never compared silently). The
#       work_router family's red count is REPORTED INFORMATION, NOT a gate:
#       that family is ORDER-DEPENDENT and ENVIRONMENT-DEPENDENT (recorded:
#       6/6 of its nodes red in the developer + tester runs, 4/6 in an early
#       pack run, 0/6 in the runner lane — where the reds moved to the
#       slash_commands_router nodes instead), so an anchor on it made the
#       gate RED for reasons that had nothing to do with the integration.
#       The anti-vacuity guarantee is carried by (a)+(c): a leg that runs
#       nothing cannot pass.
#   L4  SENSITIVITY — the R8-cure mutant of daemon/services/skill_head_selection.py
#       (the predicate `if direction in (DIRECTION_BACKWARD, DIRECTION_IDENTICAL):`
#       weakened to `if direction in (DIRECTION_IDENTICAL,):`) is planted on a
#       SCRATCH COPY (git archive of the TIP into mktemp) and the 11-suite set
#       MUST go RED. A green mutant leg is a FAIL, never a skip.
#   L5  POSITIVE CONTROL — the IDENTICAL command with NO mutation MUST be
#       GREEN (run BEFORE the mutant is applied). Without it an L4 red could
#       be a broken harness, not a caught mutant.
#   L6  CENSUS — `scripts/upgrade/executor_family.sh --working-tree-census`
#       on the TIP must be rc=0 with EMPTY stdout and EMPTY stderr, and
#       `tests/test_executor_family_payload.sh` must be rc=0 / ALL PASS.
#
# FENCES (hard):
#   * the trees under test are NEVER written: every output (logs, red-id
#     lists, suite lists) lives in a mktemp scratch OUTSIDE both trees; the
#     mutant lives on a git-archive scratch copy; no .pytest_cache, no
#     __pycache__ (PYTHONDONTWRITEBYTECODE=1 + -p no:cacheprovider +
#     ENSEMBLE_PYTEST_SCRATCH_ROOT outside the trees) — EVERY leg carries
#     that fence, the L6 legs INCLUDED (they run inside the tree under
#     test, and the payload script imports the daemon package from it);
#   * the TIP tree's full-tree sha256 is taken BEFORE and AFTER all legs and
#     must be byte-identical;
#   * per-variable env scrub (never `env -u POSTGRES_*`: bash does not glob
#     env names, so that idiom unsets NOTHING); the environment is never
#     printed (no bare `env` — only a POSTGRES_* residual COUNT);
#   * boot-sweep pins: ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 (a daemon-child shell otherwise kills live units);
#   * the IMPORT GATE on every leg: `import daemon` must resolve INTO the leg's
#     own tree (the shared venv's editable install must never leak tip code
#     into the base leg);
#   * every pytest invocation is timeout-wrapped; bounded parallelism (-n 4
#     for L2, -n 0 serial everywhere else);
#   * no daemon, no live DB, no network, no stage/promote, no git writes in
#     the trees under test (all git calls are --no-optional-locks reads),
#     no `git clean`, no `--force`, no rm -rf outside the pack's own scratch;
#   * the pack's scratch lives OUTSIDE both trees (mktemp under /tmp): it is
#     REMOVED on a PASS and PRESERVED on a FAIL (or with KEEP_SCRATCH=1), so
#     a failing run keeps its per-leg logs/.err/diffs for adjudication — the
#     absolute path is printed in the SUMMARY either way.
#
# PROVENANCE / HONESTY NOTE (L3's list):
#   The integration's disputed16.txt was EPHEMERAL (/tmp scratch, gone). 12 of
#   its 16 nodes are recovered BY NODE ID from the surviving measurement
#   artifacts (/tmp/sonic-slhg): the 6 work_router serial reds (identical in
#   the tester's tip and base solo logs), the 5 slash_commands_router nodes
#   present in both solo runs' warnings summaries, and the compaction
#   test_apply_ceiling_rule_matches_reference[12] node (the documented
#   truncation victim of the concurrent leg). The remaining 4 passers are not
#   nameable from any surviving artifact and are NOT fabricated here; the leg
#   additionally adjudicates ANY tip-only/base-only node the L2 parity leg
#   itself produces, so a future asymmetry is caught by construction.
#
# USAGE:
#   bash test/packs/skill_load_head_guard_base_tip_parity.sh
#   The TIP defaults to THE TREE THAT CARRIES THIS PACK (derived from the
#   script's own location: <tree>/test/packs/<name>.sh -> <tree>), so the
#   pack measures the tree it travels with.  The BASE keeps its pinned
#   default path.
#   With env overrides (each on its own line, no backslash continuations):
#     WT=/path/to/tip-tree BASE=/path/to/base-tree PYTHON_BIN=/path/to/python
#     TIP_SHA=/sha BASE_SHA=/sha DELTA_PIN=231 XDIST=4 LEG_TIMEOUT=3000
#     PERTEST_TIMEOUT=300 KEEP_SCRATCH=1
#     bash test/packs/skill_load_head_guard_base_tip_parity.sh
#   The TIP pin is an ANCESTOR pin: the tip is accepted when its HEAD is
#   the pinned sha OR A DESCENDANT of it; anything else is REFUSED (rc 97).
#   The BASE pin stays an EQUALITY pin (the base never moves).
#   Prints a per-leg verdict + `RESULT: PASS|FAIL (N check(s) failed)`; exits
#   0 on PASS, 1 on FAIL, 97 on a preflight refusal.
# ============================================================================
set -uo pipefail

# ---------------------------------------------------------------------------
# THE TREES THE PACK MEASURES
#
# WT (the TIP) defaults to THE TREE THAT CARRIES THIS PACK: the script
# lives at <tree>/test/packs/<name>.sh, so the tree is TWO levels up from
# the script's own directory.  An explicit WT=... still wins.  (The pack
# used to carry a hard-coded path to ONE worktree, so it could only ever
# run against that tree — the tree it was WRITTEN for, not the tree it
# travels with.)
#
# BASE keeps its pinned default path (the base never moves).
# ---------------------------------------------------------------------------
PACK_SCRIPT="${BASH_SOURCE[0]}"
if command -v readlink >/dev/null 2>&1; then
  PACK_SCRIPT="$(readlink -f "$PACK_SCRIPT" 2>/dev/null || printf '%s' "$PACK_SCRIPT")"
fi
PACK_DIR="$(cd "$(dirname "$PACK_SCRIPT")" && pwd -P)"
DEFAULT_TIP_TREE="$(cd "$PACK_DIR/../.." && pwd -P)"
WT="${WT:-$DEFAULT_TIP_TREE}"
BASE="${BASE:-/home/nea/ensemble-src-wt-int-skill-load-head-guard-base-20261229}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
# TIP_SHA pins an ANCESTOR of the tip, NOT the tip itself.  An EQUALITY
# pin on the tip would be self-referential: the commit that ADDS this pack
# changes the tip's sha, so the pin would be stale the moment it lands
# (shipping the same defect with a new number).  Instead the tip is
# ACCEPTED when its HEAD is the pinned sha OR A DESCENDANT OF IT
# (`git merge-base --is-ancestor`), and REFUSED otherwise — a wrong or
# moved tree still cannot pass.  The env override (TIP_SHA=...) still
# works.  BASE_SHA stays an EQUALITY pin: the base never moves.
TIP_SHA="${TIP_SHA:-548e57ce2de166b1cfa936622b7613f15d9a8619}"
BASE_SHA="${BASE_SHA:-1c43437ef595267db6518e6ebeef3eea31b93c86}"
XDIST="${XDIST:-4}"
# The PER-TEST pytest-timeout for every leg. The repo's pyproject pins
# `timeout = 30` (pytest-timeout, thread method), and a lane under load can
# push a legitimate unit test past 30 s — pytest-timeout then dumps stacks
# and KILLS the whole pytest process, which emits NO summary line, so the
# leg reads as ZERO counts. That is the recorded L3 hazard (the false
# tip-side red of 2026-12-29) and it is what made the runner lane's L3 leg
# red. The pack therefore runs every leg with a 300 s per-test timeout: a
# true hang still fails the leg (300 s per node, and LEG_TIMEOUT bounds the
# whole leg), but a loaded lane no longer kills it.
PERTEST_TIMEOUT="${PERTEST_TIMEOUT:-300}"
# The measured collection delta (tip minus base) at the final tree: the
# integration's added test nodes.  PINNED, not merely reported.
DELTA_PIN="${DELTA_PIN:-231}"
LEG_TIMEOUT="${LEG_TIMEOUT:-3000}"
TIMEOUT_BIN="${TIMEOUT_BIN:-timeout}"
SCRATCH="${SCRATCH:-}"
MUT_FILE="daemon/services/skill_head_selection.py"
MUT_OLD='if direction in (DIRECTION_BACKWARD, DIRECTION_IDENTICAL):'
MUT_NEW='if direction in (DIRECTION_IDENTICAL,):'

PACK_CREATED_SCRATCH=0
if [ -z "$SCRATCH" ]; then
  SCRATCH="$(mktemp -d /tmp/sonic-slgh-parity-XXXXXXXX)"
  PACK_CREATED_SCRATCH=1
fi
mkdir -p "$SCRATCH/out" "$SCRATCH/pytest-scratch" "$SCRATCH/data"
OUT="$SCRATCH/out"
SCRATCH_ABS="$(realpath "$SCRATCH" 2>/dev/null || echo "$SCRATCH")"

FAILS=0
leg_fail() { echo "LEG FAIL: $1"; FAILS=$((FAILS + 1)); }
leg_ok()   { echo "LEG OK  : $1"; }
die()      { echo "PREFLIGHT REFUSAL: $1" >&2; exit 97; }

# DEFECT-2 FIX: a FAILING run must PRESERVE its evidence. The EXIT trap
# removes the pack-created scratch ONLY when the run ended rc 0 AND the
# caller did not ask for KEEP_SCRATCH=1; on ANY non-zero exit (a leg FAIL,
# or a mid-run preflight refusal AFTER legs have already run) — or with
# KEEP_SCRATCH=1 — every per-leg log/.err/diff stays on disk for
# adjudication, and the scratch's absolute path is printed in the SUMMARY
# either way.
KEEP_SCRATCH="${KEEP_SCRATCH:-0}"
cleanup() {
  local rc=$?
  if [ "$PACK_CREATED_SCRATCH" = "1" ]; then
    if [ "$rc" -eq 0 ] && [ "$KEEP_SCRATCH" != "1" ]; then
      rm -rf "$SCRATCH"
    else
      echo "scratch PRESERVED for adjudication: $SCRATCH_ABS"
    fi
  fi
}
trap cleanup EXIT

# ---------------------------------------------------------------------------
# embedded data — the house 61-suite comparison set (published membership,
# 11 + 3 + 19 + 28 = 61), the feature's own 11 suites, the 11 base-proven
# pre-existing reds, and the recovered disputed nodes.
# ---------------------------------------------------------------------------
cat > "$SCRATCH/suites61.txt" <<'SUITES61'
tests/services/test_skill_evolution_service.py
tests/test_chart_image_delivery_e2e.py
tests/tools/test_skill_id_verbatim_contract.py
tests/unit/agents/test_aegis_security_family.py
tests/unit/agents/test_ba_agent.py
tests/unit/agents/test_futurer_agent.py
tests/unit/routers/test_skill_patch_dual_column.py
tests/unit/routers/test_skills.py
tests/unit/services/disk_watchdog/test_alert_no_measurement.py
tests/unit/services/disk_watchdog/test_measurement_age.py
tests/unit/services/disk_watchdog/test_measurement_age_chain.py
tests/unit/services/disk_watchdog/test_owner_tap_golden.py
tests/unit/services/disk_watchdog/test_reason_age.py
tests/unit/services/disk_watchdog/test_sampler_dead_branch_gone.py
tests/unit/services/disk_watchdog/test_service_no_fake_zero.py
tests/unit/services/disk_watchdog/test_skill_head_guard.py
tests/unit/services/disk_watchdog/test_stage_tree_leg.py
tests/unit/services/disk_watchdog/test_verdict_none_consumers.py
tests/unit/services/disk_watchdog/test_verdict_reading_age.py
tests/unit/services/disk_watchdog/test_verdict_view_age.py
tests/unit/services/test_context_messages_all_agreement.py
tests/unit/services/test_context_messages_refusal_observability.py
tests/unit/services/test_context_messages_stable_id.py
tests/unit/services/test_context_module_split.py
tests/unit/services/test_d1_seam_langgraph_2013_mimic.py
tests/unit/services/test_destructive_marker_spec.py
tests/unit/services/test_guard_log_arity.py
tests/unit/services/test_skill_class_registry.py
tests/unit/services/test_skill_guard_composed.py
tests/unit/services/test_skill_head_belt_at_call_sites.py
tests/unit/services/test_skill_head_guard_soundness.py
tests/unit/services/test_skill_head_selection.py
tests/unit/services/test_skill_injection_capability_gate.py
tests/unit/services/test_skill_injection_metrics.py
tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py
tests/unit/services/test_skill_injection_prefix_probe.py
tests/unit/services/test_skill_injection_servable_predicate.py
tests/unit/services/test_skill_lineage_head.py
tests/unit/services/test_skill_load_head_guard.py
tests/unit/services/test_w5_claim_order_wc_wake.py
tests/unit/test_anomaly_report_duty_prompts.py
tests/unit/test_ari_tools_note_budget.py
tests/unit/test_baseline_prop_registration_agreement.py
tests/unit/test_blueprint_scope.py
tests/unit/test_context_messages.py
tests/unit/test_disk_class_budget.py
tests/unit/test_project_skill_source_phase4_wiring.py
tests/unit/test_question_deferred_pause_callback.py
tests/unit/test_question_deferred_pause_edge_cases.py
tests/unit/test_skill_ab_stall_traffic_predicate.py
tests/unit/test_skill_capture_killswitch.py
tests/unit/test_skill_clone_service.py
tests/unit/test_skill_corrective_generation_allocation.py
tests/unit/test_skill_dual_column_live_writer.py
tests/unit/test_skill_evolution_lane_gate.py
tests/unit/test_skill_evolution_non_servable_guard.py
tests/unit/test_skill_fix_burst_guard.py
tests/unit/test_skill_metrics_capture_lane_off_seam.py
tests/unit/test_skill_stale_deactivation.py
tests/unit/test_skill_write_pair_unchecked_single_caller.py
tests/unit/test_stage_tree_lifecycle_docs.py
SUITES61

cat > "$SCRATCH/new11.txt" <<'NEW11'
tests/unit/services/test_context_messages_all_agreement.py
tests/unit/services/test_context_messages_refusal_observability.py
tests/unit/services/test_destructive_marker_spec.py
tests/unit/services/test_guard_log_arity.py
tests/unit/services/test_skill_class_registry.py
tests/unit/services/test_skill_guard_composed.py
tests/unit/services/test_skill_head_belt_at_call_sites.py
tests/unit/services/test_skill_head_guard_soundness.py
tests/unit/services/test_skill_head_selection.py
tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py
tests/unit/services/test_skill_load_head_guard.py
NEW11

cat > "$SCRATCH/known11.txt" <<'KNOWN11'
tests/test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts
tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_actuator_hook_no_spend
tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_dispatch_seam_pin_raising_lister
tests/unit/services/test_context_module_split.py::test_context_messages_is_under_three_thousand_lines
tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes
tests/unit/test_blueprint_scope.py::test_ac15_progressive_off_scope_on_all_receivers
tests/unit/test_blueprint_scope.py::test_ac3_scope_off_all_receivers_byte_identical_and_count_56
tests/unit/test_disk_class_budget.py::test_drift_tripwire
tests/unit/test_disk_class_budget.py::test_drift_tripwire_executability
tests/unit/test_disk_class_budget.py::test_live_policy_version_matches_expected_when_present
tests/unit/test_skill_evolution_lane_gate.py::TestJobProcessorExecutionGate::test_refused_row_is_terminally_written_and_head_advances
KNOWN11

cat > "$SCRATCH/disputed-embedded.txt" <<'DISPUTED12'
tests/unit/routers/test_work_router.py::TestInstanceFilter::test_instance_id_filter
tests/unit/routers/test_work_router.py::TestProjectFilter::test_project_id_filter_on_jobs
tests/unit/routers/test_work_router.py::TestSerialization::test_created_at_serialized_as_iso8601
tests/unit/routers/test_work_router.py::TestSerialization::test_response_field_shape
tests/unit/routers/test_work_router.py::TestStatusFilter::test_status_filter_comma_separated_handles_whitespace_and_dupes
tests/unit/routers/test_work_router.py::TestStatusFilter::test_status_filter_comma_separated_returns_union
tests/unit/routers/test_slash_commands_router.py::TestEscapePathSingleWrite::test_completed_state_one_enqueue_zero_other_writes
tests/unit/routers/test_slash_commands_router.py::TestEscapePathSingleWrite::test_idle_state_one_enqueue_zero_other_writes
tests/unit/routers/test_slash_commands_router.py::TestEscapePathSingleWrite::test_running_state_one_injection_zero_enqueue
tests/unit/routers/test_slash_commands_router.py::TestNonCommandTrafficByteIdentity::test_idle_passthrough_with_dispatcher_disabled
tests/unit/routers/test_slash_commands_router.py::TestNonCommandTrafficByteIdentity::test_idle_passthrough_with_dispatcher_enabled
tests/unit/test_compaction.py::TestTierAByteIdentity::test_apply_ceiling_rule_matches_reference[12]
DISPUTED12

cat > "$SCRATCH/workrouter6.txt" <<'WORKROUTER6'
tests/unit/routers/test_work_router.py::TestInstanceFilter::test_instance_id_filter
tests/unit/routers/test_work_router.py::TestProjectFilter::test_project_id_filter_on_jobs
tests/unit/routers/test_work_router.py::TestSerialization::test_created_at_serialized_as_iso8601
tests/unit/routers/test_work_router.py::TestSerialization::test_response_field_shape
tests/unit/routers/test_work_router.py::TestStatusFilter::test_status_filter_comma_separated_handles_whitespace_and_dupes
tests/unit/routers/test_work_router.py::TestStatusFilter::test_status_filter_comma_separated_returns_union
WORKROUTER6

# the BASE leg's 50-suite list = the 61 minus the feature's own 11.
sort "$SCRATCH/suites61.txt" > "$SCRATCH/suites61.sorted"
sort "$SCRATCH/new11.txt" > "$SCRATCH/new11.sorted"
sort "$SCRATCH/known11.txt" > "$SCRATCH/known11.sorted"
sort "$SCRATCH/workrouter6.txt" > "$SCRATCH/workrouter6.sorted"
comm -23 "$SCRATCH/suites61.sorted" "$SCRATCH/new11.sorted" > "$SCRATCH/suites50-base.txt"

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
git_ro() { git --no-optional-locks "$@"; }

tree_hash() {
  find "$1" -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | awk '{print $1}'
}

import_gate() {
  local tree="$1" got want
  want="$(realpath "$tree")/daemon/__init__.py"
  got="$(cd "$tree" && PYTHONPATH="$tree" PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 "$PYTHON_BIN" -c 'import daemon, os; print(os.path.realpath(daemon.__file__))' 2>/dev/null)"
  if [ "$got" = "$want" ]; then
    echo "import-gate OK: $got"
    return 0
  fi
  echo "import-gate FAILED: import daemon resolved to '$got', expected '$want'" >&2
  return 1
}

counts_of() {
  local log="$1" line p f s e
  line="$(grep -E '[0-9]+ (passed|failed)' "$log" | tail -n 1)"
  p="$(grep -oE '[0-9]+ passed' <<<"$line" | grep -oE '[0-9]+')"
  f="$(grep -oE '[0-9]+ failed' <<<"$line" | grep -oE '[0-9]+')"
  s="$(grep -oE '[0-9]+ skipped' <<<"$line" | grep -oE '[0-9]+')"
  e="$(grep -oE '[0-9]+ errors' <<<"$line" | grep -oE '[0-9]+')"
  echo "passed=${p:-0} failed=${f:-0} skipped=${s:-0} errors=${e:-0}"
}

# executed_of <counts-string>  ->  the number of nodes the leg RAN
# (passed + failed, the brief's definition: a node that was SKIPPED or that
# ERRORED was not cleanly executed, so it does not count as executed — a leg
# that skipped or errored nodes therefore FAILS the execution gate loudly).
# NOTE: the argument is a counts_of() OUTPUT ("passed=8 failed=4 ...",
# key=value), so the patterns are key-anchored — a "[0-9]+ passed" pattern
# would silently read the FAILED count as the passed count and under-count.
executed_of() {
  local p f
  p="$(grep -oE 'passed=[0-9]+' <<<"$1" | grep -oE '[0-9]+')"; p="${p:-0}"
  f="$(grep -oE 'failed=[0-9]+' <<<"$1" | grep -oE '[0-9]+')"; f="${f:-0}"
  echo "$((p + f))"
}

reds_of() {
  grep -hE '^(FAILED|ERROR) ' "$1" | sed -E 's/^(FAILED|ERROR) //; s/ - .*//' | sort -u
}

# run_pytest <tree> <listfile> <outprefix> <xdist-n>
# SEQUENTIAL by construction: the caller never backgrounds two legs (the
# 2026-12-29 concurrent-leg hazard). Env scrub is per-variable.
run_pytest() {
  local tree="$1" list="$2" out="$3" n="$4"
  (
    unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
    unset POSTGRES_DBNAME POSTGRES_DSN PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE
    unset OPENAI_API_KEY OPENAI_BASE_URL OPENAI_MODEL OPENAI_MODEL_VISION
    export PYTHONPATH="$tree"
    export PYTHONDONTWRITEBYTECODE=1
    export ENSEMBLE_SELF_ENV=dev
    export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
    export ENSEMBLE_RAM_GUARD=0
    export ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH/pytest-scratch"
    export ENSEMBLE_DATA_DIR="$SCRATCH/data"
    export DATA_DIR="$SCRATCH/data"
    cd "$tree" || exit 97
    echo "scrub-check: POSTGRES_* remaining = $(env | grep -c '^POSTGRES_' || true)"
    "$TIMEOUT_BIN" "$LEG_TIMEOUT" "$PYTHON_BIN" -m pytest -p no:cacheprovider --timeout "$PERTEST_TIMEOUT" -q -rfE --tb=line -n "$n" @"$list" > "$out.log" 2> "$out.err"
  )
  local rc=$?
  echo "$rc" > "$out.rc"
  echo "---- $out rc=$rc $(counts_of "$out.log") ----"
  return "$rc"
}

# ---------------------------------------------------------------------------
# preflight
# ---------------------------------------------------------------------------
echo "===================== PREFLIGHT ====================="
[ -d "$WT" ] || die "TIP tree not found: $WT"
[ -d "$BASE" ] || die "BASE tree not found: $BASE"
[ -x "$PYTHON_BIN" ] || die "PYTHON_BIN not executable: $PYTHON_BIN"

TIP_HEAD="$(git_ro -C "$WT" rev-parse HEAD)" || die "cannot rev-parse TIP HEAD"
BASE_HEAD="$(git_ro -C "$BASE" rev-parse HEAD)" || die "cannot rev-parse BASE HEAD"
# THE TIP PIN IS AN ANCESTOR PIN, NOT AN EQUALITY PIN: the tip is accepted
# when its HEAD is the pinned sha OR A DESCENDANT OF IT.  A wrong or moved
# tree (not a descendant) is REFUSED, and the refusal names BOTH shas.
if ! git_ro -C "$WT" merge-base --is-ancestor "$TIP_SHA" "$TIP_HEAD"; then
  die "TIP tree HEAD $TIP_HEAD is NOT a descendant of the pinned $TIP_SHA (wrong or moved tree)"
fi
[ "$BASE_HEAD" = "$BASE_SHA" ] || die "BASE tree HEAD $BASE_HEAD != pinned $BASE_SHA (wrong or moved tree)"
echo "tip  HEAD $TIP_HEAD  ($WT)  [descendant of pinned $TIP_SHA]"
echo "base HEAD $BASE_HEAD ($BASE)"

while read -r p; do
  [ -f "$WT/$p" ] || die "61-suite member missing at TIP: $p"
done < "$SCRATCH/suites61.sorted"
while read -r p; do
  [ -f "$BASE/$p" ] || die "base-side suite missing at BASE: $p"
done < "$SCRATCH/suites50-base.txt"
NEW_AT_BASE=0
while read -r p; do
  [ -f "$BASE/$p" ] && NEW_AT_BASE=$((NEW_AT_BASE + 1))
done < "$SCRATCH/new11.sorted"
[ "$NEW_AT_BASE" -eq 0 ] || die "$NEW_AT_BASE feature suites unexpectedly PRESENT at BASE"
echo "suite lists: 61 present at tip, 50 present at base, 11 feature suites ABSENT at base"

import_gate "$WT" || die "TIP import gate failed"
import_gate "$BASE" || die "BASE import gate failed"

MUT_COUNT="$(grep -cF "$MUT_OLD" "$WT/$MUT_FILE")" || die "cannot read mutant target at TIP"
[ "$MUT_COUNT" = "1" ] || die "mutant predicate occurs $MUT_COUNT times at TIP (expected exactly 1)"
grep -qF "$MUT_NEW" "$WT/$MUT_FILE" && die "mutant replacement string already present at TIP"
echo "mutant target: $MUT_FILE (1 occurrence of the OLD predicate, 0 of the NEW)"

BEFORE_HASH="$(tree_hash "$WT")"
BEFORE_PORCELAIN="$(git_ro -C "$WT" status --porcelain)"
echo "tip tree hash BEFORE : $BEFORE_HASH"

# ---------------------------------------------------------------------------
echo "===================== L1  CONTROL (feature 11 suites, TIP, serial) ====================="
run_pytest "$WT" "$SCRATCH/new11.txt" "$OUT/L1-tip" 0
L1_RC=$?
L1_COUNTS="$(counts_of "$OUT/L1-tip.log")"
if [ "$L1_RC" -eq 0 ] && [ "$L1_COUNTS" = "passed=230 failed=0 skipped=1 errors=0" ]; then
  leg_ok "L1 control: $L1_COUNTS (231 collected, serial)"
else
  leg_fail "L1 control expected passed=230 failed=0 skipped=1 errors=0, got rc=$L1_RC $L1_COUNTS"
fi

# ---------------------------------------------------------------------------
echo "===================== L2  PARITY (house 61-suite set, TIP vs BASE, -n $XDIST) ====================="
run_pytest "$WT"   "$SCRATCH/suites61.sorted"       "$OUT/L2-tip"  "$XDIST"
L2_TIP_RC=$?
run_pytest "$BASE" "$SCRATCH/suites50-base.txt"     "$OUT/L2-base" "$XDIST"
L2_BASE_RC=$?
reds_of "$OUT/L2-tip.log"  > "$OUT/reds-tip.txt"
reds_of "$OUT/L2-base.log" > "$OUT/reds-base.txt"
comm -23 "$OUT/reds-tip.txt" "$OUT/reds-base.txt" > "$OUT/netnew-reds.txt"
comm -13 "$OUT/reds-tip.txt" "$OUT/reds-base.txt" > "$OUT/baseonly-reds.txt"
TIP_COUNTS="$(counts_of "$OUT/L2-tip.log")"
BASE_COUNTS="$(counts_of "$OUT/L2-base.log")"
NETNEW_N="$(wc -l < "$OUT/netnew-reds.txt")"
BASEONLY_N="$(wc -l < "$OUT/baseonly-reds.txt")"
DELTA_N="$(( $(sed -E 's/[^0-9]+/ /g' <<<"$TIP_COUNTS" | awk '{print $1+$2+$3+$4}') - $(sed -E 's/[^0-9]+/ /g' <<<"$BASE_COUNTS" | awk '{print $1+$2+$3+$4}') ))"
echo "net-new reds (tip minus base): $NETNEW_N"
cat "$OUT/netnew-reds.txt"
echo "base-only reds: $BASEONLY_N"
cat "$OUT/baseonly-reds.txt"
if diff -u "$OUT/reds-tip.txt" "$SCRATCH/known11.sorted" > "$OUT/known11-tip.diff" && diff -u "$OUT/reds-base.txt" "$SCRATCH/known11.sorted" > "$OUT/known11-base.diff"; then
  leg_ok "L2 parity: red sets IDENTICAL both legs and EQUAL to the 11 base-proven reds; collection delta=$DELTA_N (tip $TIP_COUNTS / base $BASE_COUNTS)"
else
  leg_fail "L2 parity: tip rc=$L2_TIP_RC base rc=$L2_BASE_RC net-new=$NETNEW_N base-only=$BASEONLY_N delta=$DELTA_N — red-set drift (see $OUT/known11-*.diff)"
fi
# The collection delta is a PIN, not a report: it is the number of test
# nodes the integration added over the base, so a drift in either leg's
# collection must turn this leg RED.
if [ "$DELTA_N" -eq "$DELTA_PIN" ]; then
  leg_ok "L2 collection delta: $DELTA_N (pinned $DELTA_PIN)"
else
  leg_fail "L2 collection delta: $DELTA_N != pinned $DELTA_PIN (tip $TIP_COUNTS / base $BASE_COUNTS)"
fi

# ---------------------------------------------------------------------------
echo "===================== L3  DISPUTED ADJUDICATION (serial -n 0, BOTH legs, sequential) ====================="
sort -u "$SCRATCH/disputed-embedded.txt" "$OUT/netnew-reds.txt" "$OUT/baseonly-reds.txt" > "$SCRATCH/disputed.txt"
DISPUTED_N="$(wc -l < "$SCRATCH/disputed.txt")"
echo "disputed list: $DISPUTED_N nodes (12 recovered from the integration's surviving artifacts + any L2 asymmetric node)"
run_pytest "$WT"   "$SCRATCH/disputed.txt" "$OUT/L3-tip-serial"  0
L3_TIP_RC=$?
run_pytest "$BASE" "$SCRATCH/disputed.txt" "$OUT/L3-base-serial" 0
L3_BASE_RC=$?
reds_of "$OUT/L3-tip-serial.log"  > "$OUT/reds-tip-serial.txt"
reds_of "$OUT/L3-base-serial.log" > "$OUT/reds-base-serial.txt"
echo "tip serial reds:";  cat "$OUT/reds-tip-serial.txt"
echo "base serial reds:"; cat "$OUT/reds-base-serial.txt"
comm -12 "$OUT/reds-tip-serial.txt" "$OUT/reds-base-serial.txt" > "$OUT/reds-serial-common.txt"
grep -F -f "$SCRATCH/workrouter6.sorted" "$OUT/reds-serial-common.txt" > "$OUT/reds-serial-workrouter.txt" || true
WR_COMMON_N="$(wc -l < "$OUT/reds-serial-workrouter.txt")"
echo "work_router nodes red on BOTH serial legs: $WR_COMMON_N of 6 (REPORTED INFORMATION, not a gate — the family is ORDER- and ENVIRONMENT-dependent)"
TIP_SERIAL_COUNTS="$(counts_of "$OUT/L3-tip-serial.log")"
BASE_SERIAL_COUNTS="$(counts_of "$OUT/L3-base-serial.log")"
TIP_EXECUTED="$(executed_of "$TIP_SERIAL_COUNTS")"
BASE_EXECUTED="$(executed_of "$BASE_SERIAL_COUNTS")"
echo "serial execution check: disputed=$DISPUTED_N; tip executed=$TIP_EXECUTED ($TIP_SERIAL_COUNTS); base executed=$BASE_EXECUTED ($BASE_SERIAL_COUNTS)"
# THE DETERMINISTIC L3 GATE (not a coin flip on a load-dependent red):
#   (c) neither leg produced ZERO counts — a leg that ran nothing FAILS
#       loudly, empty sets are never compared silently;
#   (a) BOTH legs EXECUTED every disputed node (each leg's passed+failed
#       equals the disputed node count — a leg cannot pass by running
#       nothing);
#   (b) the two legs' serial RED SETS are IDENTICAL (the property every
#       measurement agrees on).
# The work_router family's red count is REPORTED, NOT gated: it is
# ORDER-DEPENDENT and ENVIRONMENT-DEPENDENT (recorded: 6/6 red in the
# developer + tester runs, 4/6 in an early pack run, 0/6 in the runner lane
# — where the reds moved to the slash_commands_router nodes), so anchoring
# on it makes the gate RED for reasons that have nothing to do with the
# integration. The anti-vacuity guarantee is carried by (a)+(c): a leg that
# runs nothing cannot pass.
L3_GATES_OK=1
if [ "$TIP_EXECUTED" -le 0 ] || [ "$BASE_EXECUTED" -le 0 ]; then
  leg_fail "L3 disputed adjudication: a serial leg produced ZERO counts (disputed=$DISPUTED_N; tip executed=$TIP_EXECUTED $TIP_SERIAL_COUNTS; base executed=$BASE_EXECUTED $BASE_SERIAL_COUNTS) — refusing to compare empty sets"
  L3_GATES_OK=0
fi
if [ "$L3_GATES_OK" -eq 1 ] && { [ "$TIP_EXECUTED" -ne "$DISPUTED_N" ] || [ "$BASE_EXECUTED" -ne "$DISPUTED_N" ]; }; then
  leg_fail "L3 disputed adjudication: a serial leg did NOT execute every disputed node (disputed=$DISPUTED_N; tip executed=$TIP_EXECUTED $TIP_SERIAL_COUNTS; base executed=$BASE_EXECUTED $BASE_SERIAL_COUNTS)"
  L3_GATES_OK=0
fi
if [ "$L3_GATES_OK" -eq 1 ]; then
  if ! diff -u "$OUT/reds-tip-serial.txt" "$OUT/reds-base-serial.txt" > "$OUT/L3-serial.diff"; then
    leg_fail "L3 disputed adjudication: serial red sets DIVERGE (tip reds=$(wc -l < "$OUT/reds-tip-serial.txt") base reds=$(wc -l < "$OUT/reds-base-serial.txt")) — see $OUT/L3-serial.diff"
    L3_GATES_OK=0
  fi
fi
if [ "$L3_GATES_OK" -eq 1 ]; then
  leg_ok "L3 disputed adjudication: $DISPUTED_N disputed nodes EXECUTED on BOTH serial legs (tip executed=$TIP_EXECUTED $TIP_SERIAL_COUNTS / base executed=$BASE_EXECUTED $BASE_SERIAL_COUNTS), serial red sets IDENTICAL ($(wc -l < "$OUT/reds-tip-serial.txt") reds each); work_router reds on both legs = $WR_COMMON_N/6 (REPORTED, not gated: order/environment-dependent)"
fi

# ---------------------------------------------------------------------------
echo "===================== L5  POSITIVE CONTROL (scratch copy, NO mutation, MUST be green) ====================="
MUTTREE="$SCRATCH/mutant-tree"
mkdir -p "$MUTTREE"
git_ro -C "$WT" archive HEAD | tar -x -C "$MUTTREE" || die "git archive of the TIP failed"
import_gate "$MUTTREE" || die "scratch-copy import gate failed"
run_pytest "$MUTTREE" "$SCRATCH/new11.txt" "$OUT/L5-pristine" 0
L5_RC=$?
L5_COUNTS="$(counts_of "$OUT/L5-pristine.log")"
if [ "$L5_RC" -eq 0 ] && [ "$L5_COUNTS" = "passed=230 failed=0 skipped=1 errors=0" ]; then
  leg_ok "L5 positive control: $L5_COUNTS on the pristine scratch copy"
else
  leg_fail "L5 positive control expected passed=230 failed=0 skipped=1 errors=0, got rc=$L5_RC $L5_COUNTS (harness inert/broken?)"
fi

# ---------------------------------------------------------------------------
echo "===================== L4  SENSITIVITY (R8-cure mutant on the scratch copy, MUST go red) ====================="
MUT_ABS="$MUTTREE/$MUT_FILE"
[ -f "$MUT_ABS" ] || die "mutant target missing in the scratch copy: $MUT_ABS"
MUT_SHA_BEFORE="$(sha256sum "$MUT_ABS" | awk '{print $1}')"
python3 - "$MUT_ABS" "$MUT_OLD" "$MUT_NEW" <<'MUTAPPLY'
import sys, pathlib
p, old, new = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
src = p.read_text()
n = src.count(old)
assert n == 1, f"expected exactly 1 occurrence of the predicate, got {n}"
p.write_text(src.replace(old, new))
print(f"mutant applied to {p}")
MUTAPPLY
MUT_SHA_AFTER="$(sha256sum "$MUT_ABS" | awk '{print $1}')"
echo "mutant file sha256: $MUT_SHA_BEFORE -> $MUT_SHA_AFTER"
[ "$MUT_SHA_BEFORE" != "$MUT_SHA_AFTER" ] || die "mutant application changed NOTHING (sha256 identical)"
run_pytest "$MUTTREE" "$SCRATCH/new11.txt" "$OUT/L4-mutant" 0
L4_RC=$?
L4_COUNTS="$(counts_of "$OUT/L4-mutant.log")"
L4_FAILED="$(grep -oE '[0-9]+ failed' <<<"$L4_COUNTS" | grep -oE '[0-9]+')"
L4_FAILED="${L4_FAILED:-0}"
reds_of "$OUT/L4-mutant.log" > "$OUT/reds-mutant.txt"
echo "mutant reds ($(wc -l < "$OUT/reds-mutant.txt")):"; cat "$OUT/reds-mutant.txt"
L4_RED_IN_SELECTION=0
grep -q '^tests/unit/services/test_skill_head_selection.py::' "$OUT/reds-mutant.txt" && L4_RED_IN_SELECTION=1
if [ "$L4_RC" -ne 0 ] && [ "$L4_FAILED" -ge 1 ] && [ "$L4_RED_IN_SELECTION" -eq 1 ]; then
  leg_ok "L4 sensitivity: suite WENT RED on the mutant ($L4_COUNTS); reds include test_skill_head_selection nodes"
else
  leg_fail "L4 sensitivity: rc=$L4_RC $L4_COUNTS red_in_selection=$L4_RED_IN_SELECTION — the mutant did NOT turn the suite red"
fi

# ---------------------------------------------------------------------------
echo "===================== L6  EXECUTOR-FAMILY CENSUS (the release-slot gate) ====================="
# The L6 legs run INSIDE the tree under test, so they carry the SAME
# fences as the pytest legs.  The payload script imports the daemon
# package FROM THE TREE (cwd = the tree), and an unwritten bytecode
# cache litters the tree under test with __pycache__ — the
# byte-identity leg then reads the tree as "written" and the pack goes
# RED for a reason that has nothing to do with the integration.  The
# fences below (no bytecode, no live DB, sweep guards pinned) keep the
# tree under test byte-identical.  Per-variable env scrub: NEVER the
# `env -u POSTGRES_*` glob idiom (bash does not glob env names, so it
# unsets NOTHING).
l6_env() {
  unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
  unset POSTGRES_DBNAME POSTGRES_DSN PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE
  unset OPENAI_API_KEY OPENAI_BASE_URL OPENAI_MODEL OPENAI_MODEL_VISION
  export PYTHONDONTWRITEBYTECODE=1
  export ENSEMBLE_SELF_ENV=dev
  export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
  export ENSEMBLE_RAM_GUARD=0
  export ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH/pytest-scratch"
  export ENSEMBLE_DATA_DIR="$SCRATCH/data"
  export DATA_DIR="$SCRATCH/data"
}
( l6_env; cd "$WT" && "$TIMEOUT_BIN" 600 bash scripts/upgrade/executor_family.sh --working-tree-census "$WT" > "$OUT/census.out" 2> "$OUT/census.err" )
L6_CENSUS_RC=$?
CENSUS_OUT_BYTES="$(wc -c < "$OUT/census.out")"
CENSUS_ERR_BYTES="$(wc -c < "$OUT/census.err")"
echo "census rc=$L6_CENSUS_RC stdout_bytes=$CENSUS_OUT_BYTES stderr_bytes=$CENSUS_ERR_BYTES"
( l6_env; cd "$WT" && "$TIMEOUT_BIN" 900 bash tests/test_executor_family_payload.sh > "$OUT/payload.out" 2> "$OUT/payload.err" )
L6_PAYLOAD_RC=$?
PAYLOAD_TAIL="$(tail -n 2 "$OUT/payload.out" | tr '\n' ' ')"
echo "payload rc=$L6_PAYLOAD_RC tail: $PAYLOAD_TAIL"
if [ "$L6_CENSUS_RC" -eq 0 ] && [ "$CENSUS_OUT_BYTES" -eq 0 ] && [ "$CENSUS_ERR_BYTES" -eq 0 ] && [ "$L6_PAYLOAD_RC" -eq 0 ] && grep -q 'ALL PASS' "$OUT/payload.out" && grep -qE 'payload tests: [0-9]+ passed, 0 failed' "$OUT/payload.out"; then
  leg_ok "L6 census: rc=0 with EMPTY stdout+stderr; payload rc=0 $(grep -E 'payload tests:' "$OUT/payload.out")"
else
  leg_fail "L6 census: census rc=$L6_CENSUS_RC out=${CENSUS_OUT_BYTES}B err=${CENSUS_ERR_BYTES}B; payload rc=$L6_PAYLOAD_RC"
  cat "$OUT/census.out" "$OUT/census.err" 2>/dev/null
fi

# ---------------------------------------------------------------------------
echo "===================== BYTE-IDENTITY PROOF (the tree under test was never written) ====================="
AFTER_HASH="$(tree_hash "$WT")"
AFTER_PORCELAIN="$(git_ro -C "$WT" status --porcelain)"
echo "tip tree hash AFTER  : $AFTER_HASH"
IDENTICAL=1
[ "$BEFORE_HASH" = "$AFTER_HASH" ] || { echo "TRACKED+UNTRACKED TREE HASH CHANGED"; IDENTICAL=0; }
[ "$BEFORE_PORCELAIN" = "$AFTER_PORCELAIN" ] || { echo "PORCELAIN CHANGED"; IDENTICAL=0; }
BASE_PORCELAIN_AFTER="$(git_ro -C "$BASE" status --porcelain)"
[ -z "$BASE_PORCELAIN_AFTER" ] || { echo "BASE TREE HAS TRACKED CHANGES"; IDENTICAL=0; }
if [ "$IDENTICAL" -eq 1 ]; then
  leg_ok "byte-identity: TIP full-tree sha256 unchanged before/after all legs; porcelain unchanged; BASE clean"
else
  leg_fail "byte-identity: the tree under test WAS written — inspect before trusting any other leg"
fi

# ---------------------------------------------------------------------------
echo "===================== SUMMARY ====================="
echo "scratch: $SCRATCH_ABS (PRESERVED on FAIL or KEEP_SCRATCH=1; removed on PASS otherwise)"
echo "per-leg outputs under: $OUT"
if [ "$FAILS" -eq 0 ]; then
  echo "RESULT: PASS (all legs)"
  exit 0
else
  echo "RESULT: FAIL ($FAILS check(s) failed)"
  exit 1
fi
