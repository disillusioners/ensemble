# Sonic Tester Results — op-instruments-cut (FINAL RE-TEST, fresh instance)

## Verdict
TEST: PASS

## Environment
- Isolated worktree: /tmp/sonic-isolated/wt (detached at 4517feb663589b4df893cc47e170d07083140178), removed when done.
- Base: 178c901334f35d23dd7ca74cabb993da927e30f5 (v0.33.8).
- Env: ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0, ENSEMBLE_RAM_GUARD=0, PYTHONDONTWRITEBYTECODE=1, PYTHONPATH=$PWD, scratch /tmp/tmp.azIDvWDcr3 (outside tree).
- Interpreter: /home/nea/ensemble-src-wt-op-instruments-int/.venv/bin/python (symlinked into worktree; not mutated).

## Packs / legs run
1. test/packs/schedule_condition_edit_unit_test.sh — 150 nodes (LEG1 67 + LEG2 83) — RESULT: PASS.
2. test/packs/metrics_read_unit_test.sh — 6 legs (31+51+15+23+28+7) — RESULT: PASS.
3. tests/unit/agents/test_ari_metrics_read_resolved_surface.py — 7 passed.
4. tests/test_api.py::test_health_check — 1 passed (version 0.33.11).
5. tests/unit/tools/test_tool_full_doc_scheduling.py — 3 passed.
6. scripts/protection/generate_prompt_artifact_baseline.py --check — OK (253).
7. sha256sum -c agents/.prompt-artifacts.sha256 — 253 OK / 0 FAILED.
8. Blast-radius list (18 files) — 5 failures (4 parametrized scheduling category + seal map) + 456 passed; plus test_api.py 11 failed, maintenancer_spawn 1 failed, metrics/ 13 failed — all pre-existing at base (verified on 178c90133).

## Mutation / sensitivity evidence
- Mutant M1 (_condition_present gate in scheduling_service.py: `if not _condition_present:` -> `if False:`): 2 legs RED (test_a_no_condition_update_reports_not_applicable, test_the_two_surfaces_agree_for_a_no_condition_write). Restored byte-identically.
- Mutant M2 (tool-side condition_tier gate in scheduling.py: `if clear_condition or condition is not None:` -> `if True:`): tool-side leg RED (condition_tier not None); REST-side leg stayed GREEN (1 passed). Restored.
- Mutant M3 (REST-side condition_tier gate in schedules.py): REST half RED; tool-side leg stayed GREEN. Restored.
- Mutant M4 (METRICS_AUTHORIZED_AGENTS remove "ari"): 3 legs RED in resolved-surface test. Restored.
- Byte-identical restore verified: git status --porcelain empty, git diff --stat empty on isolated worktree.

## Positive control
- Freshly spawned ari resolves metrics_families and gets real fixture data (resolved-surface test, 7/7). Authorization token "not-authorized" (TOKEN_NOT_AUTHORIZED) distinct from substrate refusal "metrics-unavailable" (TOKEN_UNAVAILABLE). Outside agent (coder) refused at category layer AND in-body layer when tool handed.

## Pre-fix RED (ee6ec5ab3)
- Ran final rev-3 test file against pre-revision code: 3 failed / 64 passed (no_condition_update_reports_not_applicable, two_surfaces_agree, four_rearm_states_are_distinguishable). Handoff claimed 2 failed / 65 passed. Discrepancy: the renamed four-states test (D3) also fails on pre-revision code because rev-2 never emits not_applicable. Reported as finding, not silently. Pre worktree restored clean.

## Pre-existing reds at base
- Verified on 178c90133: scheduling category 4, seal map 1, metrics/ 13, test_api.py 11, maintenancer_spawn 1 — all pre-existing. NET-NEW REDS 0.

## PACKS.md registration
- Both new packs registered (schedule_condition_edit_unit_test, metrics_read_unit_test) with sonic tag.

## Fences held
- No promote/arming, no env/DB write, no restart files changed; daemon/services/futurer_sweep/* untouched; daemon/services/system_schedules/{registry,seeder}.py not edited.

## not-verifiables
- Full tests/unit/tools/ directory run not attempted (hangs on test_git_commit_guard_bypass_matrix.py, pre-existing). Ran 3 named hanging files: critical_notes_lifecycle passed (44), dbpool_census 2 failed/3 passed, git_commit_guard timed out (rc=124).
- Live-daemon / live-DB end-to-end fire not exercised (hermetic only).
- MT-VQ01 inert leg confirmed inert (target node absent).
- RAM budget constrained some runs; core packs completed.
