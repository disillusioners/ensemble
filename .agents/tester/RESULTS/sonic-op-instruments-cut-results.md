# Sonic tester results — op-instruments-cut

## Verdict
TEST: PASS

No NEW reds inside the declared blast radius. Mandatory acceptance packs green; five documented pre-existing reds attributed (not counted); one documented inert mutation leg (MT-VQ01) attributed.

## Environment
- worktree: /home/nea/ensemble-src-wt-op-instruments-int
- branch: feature/op-instruments-cut
- TIP: 101088d98ed996a85e7a87628f145c213355ed51
- BASE: c55cf0ef0a839e23413cc431a32ebbbf2d677398
- env: ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD; scratch root outside tree; per-variable env scrub (POSTGRES_DB/USER/PASSWORD/HOST/PORT).

## Packs run
1. test/packs/schedule_condition_edit_unit_test.sh → RESULT: PASS
   - LEG 1 (acceptance): 65 passed
   - LEG 2 (regression): 83 passed
   - slicing proof: 148 nodes collected, expected 148, OK
   - exit 0
2. test/packs/metrics_read_unit_test.sh → RESULT: PASS (6 legs)
   - metrics_read_registration: 31 passed
   - metrics_read_tools: 51 passed
   - metrics_read_personas: 15 passed
   - metrics_read_docs_surface: 23 passed
   - metrics_query_protocol_consumer: 28 passed
   - metrics_read_ari_resolved_surface: 7 passed
   - exit 0
3. tests/unit/agents/test_ari_metrics_read_resolved_surface.py (direct) → 7 passed
4. tests/test_api.py::test_health_check → 1 passed (version 0.33.11)
5. generate_prompt_artifact_baseline.py --check → OK (253 artifacts); sha256sum -c → OK
6. Version sites: daemon/__init__.py, pyproject.toml, uv.lock, tests/test_api.py all 0.33.11; daemon.__version__ = 0.33.11
7. Blast-radius file list (18 files) → 5 failed / 454 passed (the 5 are the documented pre-existing reds)
8. tests/unit/metrics/ (base + tip) → 13 failed / 710+ passed both (pre-existing, attributed)
9. test/packs/metrics_read_mutation_legs.sh → RESULT: FAIL (1 leg) — solely the documented inert MT-VQ01 (target node test_the_count_is_twenty_four does not exist; live node is test_view_qa_count_pin). All other 28+ legs RED/GREEN OK and restored byte-identically; post-run manifest clean.

## Pre-existing reds verified at BASE
- tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools (4 cases): RED at base (CATEGORY_MODULES maps 'scheduling' to a list, test expects a string) and at tip. Not lane-caused.
- tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale: RED at base and tip; stale row daemon/constants.py (baseline 83c480df66f3, actual 1f702ba6f025), file identical hash at base and tip. Not lane-caused.
- tests/unit/metrics/: 13 failures at base and at tip (identical set). Not lane-caused.
- MT-VQ01-view-qa-count-pin: inert at base and tip (target node absent).

## Pre-fix RED verification
- test_schedule_condition_edit.py copied to base worktree (c55cf0ef0): 53 failed / 12 passed (matches handoff rev-2 claim).
- On rev-1 tip (3a806ee23d): tip test file ran → 10 failed / 55 passed (matches handoff rev-2 pre-fix claim).
- Rev-2 legs are RED on rev-1 tip and GREEN on tip.

## Sensitivity (mutations planted, shown RED, restored byte-identically)
1. _update_verb fence (daemon/services/scheduling_service.py): removed condition check → 7 tests RED. Restored (git diff clean).
2. System-row refusal code (daemon/services/schedule_row_class.py): CODE_CONDITION_EDIT → "MUTANT_CODE_XYZ" → 8 tests RED. Restored.
3. Two-layer metrics grant (daemon/tools/metrics_read.py): removed "ari" from METRICS_AUTHORIZED_AGENTS → 3 tests RED. Restored.
4. Re-arm (daemon/services/scheduling_service.py): forced started=False → 6 tests RED. Restored.
All restores verified byte-identical (diff -q + git diff --stat empty).

## Positive control (Item 2)
- Freshly spawned ari resolves the three metrics-read tools via real create_instance_tools + _apply_tool_filter over real agents/ari/meta.json, and the tool CALL returns real metric data from a FIXTURE provider (read_status.registry_read_ok True, fixture family present).
- Outside agent (coder): refused at CATEGORY LAYER (tools absent, "## Metrics" absent from rendered doc) and, when the tool is HANDED to it (literal-name bypass), still refused at IN-BODY LAYER with token "not-authorized" (TOKEN_NOT_AUTHORIZED), distinct from "metrics-unavailable" (TOKEN_UNAVAILABLE); provider never read.
Verified by tests/unit/agents/test_ari_metrics_read_resolved_surface.py (7 passed).

## Fences verified
- No promote/arming, no env/DB write, no restart.
- daemon/services/futurer_sweep/* untouched.
- daemon/services/system_schedules/{registry,seeder}.py not edited (none touched in diff).
- git diff --name-only vs base shows no fenced paths.

## PACKS.md registration
- schedule_condition_edit_unit_test: registered (1 row), pack + registry changed in same commits (0c1ec4c3e, 3a806ee23d, ee6ec5ab3).
- metrics_read_unit_test / metrics_read_mutation_legs: registered (re-pointed rows present).
- All new packs gate-verifiable.

## not-verifiables
- Live-daemon / live-DB end-to-end fire not exercised (hermetic only), per handoff.
- Live ari does not see Item 2 docs (DB-versioned artifact, human-session approval lane not done) — per handoff, not claimed.
- Rev-1 tip pre-fix RED for rev-2 legs verified (10 failed/55 passed) by checking out 3a806ee23d; rev-0/rev-1 intermediate tips not separately checked.
- Hanging files in tests/unit/tools/: verified test_git_commit_guard_bypass_matrix.py hangs (exit 124); the other two named files (test_critical_notes_lifecycle.py, test_dbpool_census_families.py) did not hang in this run (exit 0/1) — the handoff's list is a lower bound; whole-directory run not attempted.
- Mutation matrix reports FAIL due to the documented inert MT-VQ01 leg only; not a new defect.
