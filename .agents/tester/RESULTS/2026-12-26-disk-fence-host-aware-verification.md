# Verification — host-aware protected set + fence-4 live-commission keep (`feature/disk-fence-host-aware`, closes anomaly 2e3a29c9)

- **Date:** 2026-12-26 · **Tester:** dispatch-only (6 workers, see §Workers) · **Mode:** read-only verification; all mutation work in `git archive` scratch copies
- **Worktree (WT):** `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-disk-fence-host-aware`
- **BASE:** `f521913e5` (v0.32.148 = origin/latest) · **TIP:** `4aa31175719cf3f327a26ee8116274759f02feeb` (WT HEAD verified at every worker's START/END)
- **Interpreter:** `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python` (no venv in WT)
- **Gate tier (ensure.md):** Tier 1 — no core-seam path in the diff (`daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `instance_messaging.py`, `task_processor.py`, `job_queue_service.py` all absent). Release Gate not warranted.

## Verdict (authoritative — tip `71dc8cc79` (polish `2555bce6c..258610b73` + tidier `258610b73..71dc8cc79`), FINAL re-verification — the tip that merges): **SHIP**

Every criterion of the final round is met. **TIP-ONLY-RED = 0** over the 142-file blast radius (TIP `86 failed, 5915 passed, 2 skipped` vs the reused round-3 BASE `100 failed, 5806 passed, 1 skipped`; TIP red set ⊂ BASE; the 6 BASE-only nodes beyond the 8 expected cures are run-location artifacts of git-spawning tests, proven both ways). **Pack `RESULT: PASS` rc 0**, 6/6 mutants discriminate, tolerance exact-match proven for the literal AND the glob form (rename ⇒ FAIL, second red ⇒ FAIL, glob-revert+rename ⇒ FAIL, control ⇒ PASS). **5-file run `1 failed (marker_integrity), 193 passed, 1 skipped`** in both orders, identical to the in-leg outcomes. **Negative controls 7/7 achievable mutants RED exactly their pins** (keep-disabled, lexical-only, `\r` idiom, py tokeniser, NUL rejection, plus the fixture-drop control); the sh-IFS revert is an **equivalent mutant** (default and scoped IFS differ only by NEWLINE, which no record can contain — NBSP is never a separator), so it cannot go red by construction; `--host-facts <dir>` pin green (exit 3 + receipt). Hermeticity preserved by the tidy (0 module-level env/`sys.path` mutation by AST, all 10 reloads inside restoring `try`s, k4a 9/9 under all four ambient envs). Apply-step verifier rc 0 / self-test rc 1; the tidier touched no pinned surface (`git diff 258610b73..71dc8cc79 -- agents/ <doc>` empty); all hunks byte-exact. Shell sanity clean; `_TAB` global assigned unconditionally (:213) and the live-commissions-file leg passes under sh and dash. No production-code defect found in any round survives at this tip. Residuals and follow-ups: §"Final re-verification at tip 71dc8cc79".

### Round-3 verdict (tip `2555bce6c`, superseded): **SHIP**

Every round-3 criterion is met. **TIP-ONLY-RED = 0** on the dual-side identity over a widened 142-file set (TIP-A `92 failed, 5879 passed, 2 skipped` ≡ TIP-B reversed; BASE `100 failed, 5806 passed, 1 skipped`; TIP red set ⊂ BASE; 8 cured; GREEN→SKIPPED 0). **H1 CLOSED** — `test_k4a_behavioral_pins.py` 9/9 PASSED under `DISK_SWEEP_FENCE_HOST=nea` / `some-other-host-xyz-999` / `HOST_FACTS=/nonexistent` / all unset; zero module-level env mutation; every reload inside a restoring fixture; a test-file mutant that drops `synthetic_host_facts` from one dispatch pin FAILS under the unresolved host (the fixture is what makes it hermetic). **H2 CLOSED** — pack `RESULT: PASS` rc 0, LEG1 `1 failed, 149 passed, 1 skipped` with the single red = the base-identical `test_lane_disk_sweep_marker_integrity`, 6/6 mutants discriminate, and the `KNOWN_BASE_RED_NODES` tolerance is proven EXACT-match (renaming the id → FAIL; a second red → FAIL; control → PASS). All 9 negative controls RED exactly their pins (incl. the new CR-idiom, glob/control, `splitlines()` and fixture-drop mutants); parity 28/28 with one-parser mutants RED (6/8/8/4/1); order-independence A ≡ B; apply-step verifier rc 0 / self-test rc 1 with all four hunks byte-exact (NEW hunk 3 exactly once at :360, the quoted OLD sentence kept at :283); shell sanity clean; `set -f` restore proven end-to-end. No production-code defect found in any round that survives at this tip. Residuals are base-identical, environmental, or skipped-with-reason — listed in §"Re-verification at tip 2555bce6c". WT HEAD `2555bce6c8d0bbffa10a8a2805e00c7c2a39f1df` verified at every worker's START/END; porcelain = this doc only.

### Round-2 verdict (tip `1e6689067`, superseded): **NO-SHIP (narrow)**

Two blocking items, both test/pack-side, **no production-code defect found**: **H1** — five `tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py` dispatch tests are ambient-host-dependent (the file-level Task-2 criterion is unmet under an unresolved ambient host: base-GREEN → tip-RED on any host whose hostname is not a facts record); **H2** — the sonic pack's P1-M2 mutant no longer discriminates at tip (fix round 1b re-anchored the pin on the synthetic archive path; the developer's "6/6 mutants discriminate" claim is falsified). Everything else is SHIP-ready: **TIP-ONLY-RED = 0** on the dual-side identity (TIP 68F ⊂ BASE 76F), all 7 round-1 tip-only reds GREEN, the 6 M2 nodes GREEN, 6/6 negative controls kill exactly their pins, the parity test is proven to compare the real parsers, apply-step hunks byte-exact, verifier self-test rc=1 / normal rc=0, shell sanity clean. Details: §"Re-verification at tip 1e6689067" at the end of this document. Round-1 TIP was `4aa31175719cf3f327a26ee8116274759f02feeb`; round-2 TIP (code tip `5740cc855`, last commit docs-only) is `1e6689067033a2753020de23b75b8e657c4ca8c0` — WT HEAD verified at every worker's START/END in both rounds.

#### Round-2 open questions (as posed; both resolved at `2555bce6c` — H1 fixed by putting every k4a dispatch pin on `synthetic_host_facts`; two of the three `@_nea_only` skips made host-independent, `test_m9b_default_roots_are_actually_used` remains the single justified nea-only skip. Note: the three node names in item 2 below were an off-by-one error on my side — see "Corrections to the record (round 3)")
1. **Scope of H1.** I rule the five k4a dispatch pins in scope of Task 2's file-level criterion (they are the F-11/B8 class in a lane-touched file, and the same file already carries the hermetic pattern for B2). Under "dispatch pins may legitimately require a resolvable host" the verdict flips to SHIP with H1 as an important residual — I do not recommend that reading: the fix is five fixture attachments. Decide which.
2. **3 GREEN→SKIPPED nodes** (`test_m1_out_of_root_refused`, `test_m9a_non_descendant_candidate_is_still_refused`, `test_req2_protected_is_documented_in_help_including_defaults`, `@_nea_only`, "nea-host protected paths absent on this host (Mac)"): accept the Mac coverage loss, require a nea-host leg (I have no nea access from here), or require the three to be made host-aware (synthetic facts) rather than skipped?

### Round-1 open questions — resolution at the new tip
1. K4a static invariant → **code fix landed** (`subprocess` removed from `fences.py`; host resolved via `os.uname()`/socket) — B1 GREEN.
2. Fence heading rename → **pin updated** to "Live-commission hard-keep" — B4 GREEN.
3. Facts-file contract → the new parity test proves the sh reader and `_parse_host_facts` agree on the real data format (aliases, CRLF, comments, multi-token keys, …); the sh/Python-polyglot premise is closed as N/A unless the orchestrator declares a polyglot contract.

### Round-1 verdict (tip `4aa311757`, superseded): **NO-SHIP**

One line: **7 tip-only reds** (6 deterministic lane-caused + 1 order-dependent lane-owned test), **1 lane-caused regression hidden on this Mac by an environmental mask** (6 lane-untouched tests GREEN→RED on any M1-free host — proven by controlled A/B), **apply-step hunk 2 not byte-exact**, **blast-radius pack FAIL**. Negative controls behaved exactly as required (both mutants killed their targets); both hosts, the fail-closed matrix (4/5 cases tested + 1 probe-verified), resolution precedence, the R6 fixture and trigger isolation (a)/(c) are GREEN.

#### Round-1 open questions (as originally posed; resolution above)
1. **K4a static invariant vs the new code path.** `test_static_no_subprocess_or_detector_or_dsn_under_package` is RED because `daemon/services/disk_watchdog/fences.py` now references `subprocess`. Under "code fix" I would require the daemon-side host resolution to avoid spawning (e.g. `socket.gethostname()` / pure-Python facts read); under "sanctioned exception" the pin owner must amend the K4a pin explicitly. Default assumed: **code fix** — K4a is a declared watchdog invariant.
2. **Fence heading rename.** "Worktree disposition — REPORT ONLY" → "Live-commission hard-keep …" broke `test_disk_lane_body_carries_the_four_fences`. Under "pin tracks renames" → update the acceptance-map pin; under "heading is the stable contract" → keep the heading and move the new semantics into the body. Either is small; it is a lane-owner call.
3. **Facts-file contract.** The commission assumed `scripts/maintenance/disk_sweep_host_facts` parses under both sh and Python; it is a *data* file (`host nea` / `protected nea /path`) with dedicated readers (sh fence + `fences.py::_parse_host_facts`) and **no test pins any dual-parse contract**. If a polyglot was intended → unmet + untested; if the premise was wrong → close as N/A (both readers agreeing is covered by the R6/host-facts tests).

## Scope Decision
Full suite not run. ensure.md Tier-1 derivation (recipe `.agents/tester/skills/blast-radius-leg/` §a: import/reference scan for `disk_sweep_fence|disk_sweep_host_facts|NEVER_RECLAIMABLE|FENCE_TEXT|disk_watchdog.fences|disk_watchdog.actuation|executor_family|test_every_maintenance_file_declared|lane-disk-sweep|skill-set.yaml` + directory mapping `disk_watchdog` + the 5 always-included files) yielded **116 files** — far wider than the 5 named, because `executor_family`, `skill-set.yaml` and `lane-disk-sweep` hit repo-wide pin tests. All 116 ran on both legs (266 s / 257 s — inside the Tier-1 budget). Skipped: Release Gate (full non-integration suite + live-daemon E2E) — not warranted (feature lane, no core seam, no architecture change). `concurrency_atomic_unit_test` scoped out (no concurrency/async/DB seam in the diff).

Change set (`git diff --name-only f521913e5...4aa311757`, 13 files, 11 commits `06561cbd8…4aa311757`): `.agents/shared/planning/disk-fence-host-aware/{activation-apply-step,red-set-identity}.md`, `agents/maintenancer/skill-set.yaml`, `agents/maintenancer/skills-template/lane-disk-sweep.md`, `daemon/services/disk_watchdog/{actuation,fences}.py`, `daemon/tools/upgrade_journal.py`, `scripts/maintenance/{disk_sweep_fence.sh,disk_sweep_host_facts}`, `scripts/upgrade/executor_family.sh`, `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py`, `tests/unit/test_disk_sweep_fence.py`, `tests/unit/test_disk_watchdog_fences_host_facts.py`. Note: the pack script `test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` is **not** in the diff (unchanged by the lane); it is in the blast radius because its LEG 1 runs the lane's test files. Note: the lane **did edit** `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py` (ARCHIVE_PATH derivation → see blocker B6).

## Workers
| Node | Instance | Skill | Covers |
|---|---|---|---|
| gate-legs | `1a7eec6b-003c-4a04-86ca-c9e291fbb8d2` | unit-test (7/10) | Tasks 1+2 |
| hosts-r6 | `828b9f89-137d-4454-99d9-18d59f563136` | unit-test (6/10) | Tasks 3+4+6 |
| pack | `4c036109-265d-4447-bfc0-155978b8109e` | test-pack-execution (8/10) | Task 9 |
| negctl | `726b728f-fa5b-42f1-8c98-46d154923cca` | — | Task 5 |
| awk | `876b0c13-d7f3-4d52-96bc-8c270ae22871` | — | Task 7 |
| static-apply | `64acbefa-d103-43f3-b19a-6e37a12b1975` | — | Tasks 8+10 |

Standard pytest shape used by every worker (per-variable env scrubs, `--basetemp` under mktemp, no cache, bytecode off):
```
cd <LEG_ROOT> && TMPM="$(mktemp -d)" && ENSEMBLE_PYTEST_SCRATCH_ROOT="$TMPM" PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  timeout 900 env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
  $PY -m pytest -p no:cacheprovider -q --basetemp="$TMPM/pytest" <targets> -rfEs
```
(`-rfEs` = the commission's `-rfE` plus skips.) Ambient env on this host: `ENSEMBLE_SELF_ENV=live` (scrubbed per-variable everywhere); `POSTGRES_DB`/`POSTGRES_HOST` unset in every worker env (not prod-poisoned).

---

## Tasks 1+2 — Affected-test sweep + red-set identity (base vs tip, by node id)

**Slicing proof (executed == declared):**

| Leg | Files collected | Nodes collected | Executed (P+F+S) | Match |
|---|---|---|---|---|
| TIP (D1+D2) | 114 (2 collect 0: `measure_injected_context.py` benchmark; `test_fresh_install_disk_watchdog_acceptance.py` integration-deselected) | 5154 | 5070 + 79 + 5 | ✓ |
| BASE (D2) | 113 | 5128 | 5051 + 76 + 1 | ✓ |

No `ERROR` (collection) lines on either leg. Runtimes: TIP 266 s (exit 1), BASE 257 s (exit 1). Leg logs (mktemp, may not survive reboot): `/var/folders/3m/p68dltbj1xv7hjkdxr_gqnc00000gn/T/tmp.EOaqwaBwHJ/tip_leg.log`, `…/tmp.XGIFDBwzPu/base_leg.log`.

**Two-class declaration:** D1 (HEAD-only pins) = `tests/unit/test_disk_watchdog_fences_host_facts.py` (6 nodes) — must be 0F/0E at tip → **violated in the full leg** (1 order-dependent failure, see B7); in isolation 6/6 PASS. D2 = 115 files, both legs.

**Digests (BARE-ID, sorted node ids, FAILED+ERROR):** TIP `0b064ceb002c1b2f5a1061d4d145927193f8f3b334766c83d450d3533ce278d4` (79) · BASE `27946a00c60949fb0ae7e4c612f7da0d070fc9a5be13db71c0de1f5f15114d70` (76). SKIPPED: TIP `f348566027231e32323f9dafd19ec9de5b10103f47bb2385cf3d4bd2da3d3365` (5) · BASE `0e2a33ee63cf143060c0ad361ee67b5358b7dce55dd46a08b0f247e677613c5f` (1).

### Identity table (every node red/skipped on either leg)

| Class | Count | Nodes |
|---|---|---|
| **TIP-ONLY-RED** | **7** | see detail below (6 deterministic FFF in 3× isolation; 1 order-dependent PPP) |
| BASE-IDENTICAL-RED | 72 | intersection of both FAILED lists — includes the 6 awk-sandbox nodes, `test_lane_disk_sweep_marker_integrity`, and pre-existing repo pins (`test_prompt_section_reference_integrity`, `test_stage_disk_headroom_gate`, `test_stage_provenance_receipt`, `test_scheduling_registration`, `test_maintenance_acceptance_map::TestBr14RunIdAuthority`, `test_settings_resolution`, `test_fences`, `test_trigger_matrix`, `test_timer_path`, `test_executor_family_retention_elements`, `test_upgrade_tools::TestArmPreflightDbPreflight`, …) |
| EXPECTED-TRANSITION | 2 | `test_disk_sweep_fence.py::test_m9b_default_roots_are_actually_used` RED→SKIPPED (`SKIPPED [1] …:1405: nea-host protected paths absent on this host (Mac)`; base `assert 3 == 0`, rc 3) · `test_maintenancer_skill_versions_consistent.py::test_manifest_skill_version_matches_frontmatter[lane-disk-sweep]` RED→GREEN (base `manifest=1.3.0` vs `frontmatter=1.12.0`; tip `14 passed`) |
| GREEN→SKIPPED (nea-only) | 3 | `test_m2_protected_archive_root` (:668), `test_req2_credential_tree_is_default_protected` (:1556), `test_req2_stdout_receipt_summary_matches_rows` (:1575) — reason "nea-host protected paths absent on this host (Mac)"; Mac-record coverage moved to the R6 host tests |
| BASE-ONLY-RED (green at tip, unexplained) | 2 | `tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`, `tests/unit/tools/test_pointer_alias_remedy_path.py::test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver` — no lane reach; likely order-dependent at base; not blocking (improvements) |
| SKIP-IDENTICAL | 1 | `tests/unit/test_maintenance_acceptance_map.py:821` ("bare interpreter CAN import sqlalchemy") |

### TIP-ONLY-RED detail (3× isolation probe, no code change)

| # | Node | Probe | Mechanism |
|---|---|---|---|
| B1 | `tests/unit/services/disk_watchdog/test_k4a_static_pins.py::test_static_no_subprocess_or_detector_or_dsn_under_package` | FFF | lane's `fences.py` references `subprocess` — K4a "no subprocess/detector/DSN under the package" invariant broken |
| B2 | `tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py::test_commission_ends_with_bare_kind_token` | FFF | FENCE_TEXT shape changed by the lane; pin expectation no longer met |
| B3 | `tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_repo_file_export_pin` | FFF | pin expects `1.12.0`, repo file is `1.13.0` (version bump without updating the head-guard pin) |
| B6 | `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_mutant_restoring_retired_line_goes_red` | FFF | lane edited the test: `ARCHIVE_PATH = _fences_mod.NEVER_RECLAIMABLE[0]` (:27-29) is now host-resolved → on this Mac `/Users/nguyenminhkha/agents-ensemble`; `RETIRED_LINE` still hardcodes `/home/nea/reclaim-archive` (:43-46) → matcher `archived\s+to\b.*<ARCHIVE_PATH>` can never match → the same-fs-retired pin is **vacuous on non-nea hosts** |
| B4 | `tests/unit/test_maintenance_acceptance_map.py::TestP3DiskLaneFenceRecipe::test_disk_lane_body_carries_the_four_fences` | FFF | fence heading "Worktree disposition" renamed to "Live-commission hard-keep …" in lane-disk-sweep.md; acceptance-map pin not updated |
| B5 | `tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[lane-disk-sweep.md]` | FFF | new Protected-set prose at lane-disk-sweep.md:204 contains the forbidden `daemon/` token (`daemon/services/disk_watchdog/fences.py`) — agent-prompt convention (`docs/agent-prompt-writing-guide.md`) |
| B7 | `tests/unit/test_disk_watchdog_fences_host_facts.py::test_actuation_guard_fail_closed_on_import_error` | **PPP** (fails in the full leg) | order-dependent: passes in isolation on every worker (W1 3×, W2, W3), fails in the 5154-node leg → sys.modules/import-machinery state leak; D1 rule (0F/0E at tip) violated |

Assertion excerpts and causal source lines for B1–B7: see Addendum (W1 follow-up).

### Cross-check vs developer's `red-set-identity.md` (written at older tip `14b9b7dd3`)
- ✓ 6 awk nodes base-identical; ✓ `test_lane_disk_sweep_marker_integrity` RED both; ✓ `test_m9b` RED→SKIPPED; ✓ `test_manifest_skill_version[lane-disk-sweep]` RED→GREEN; ✓ 3 GREEN→SKIPPED nea-only; ✓ "7 failed + 4 skipped" for `test_disk_sweep_fence.py` alone.
- ✗ Claim "test_disk_watchdog_fences_host_facts.py = 5 passed" — full leg shows 5 passed + **1 failed** (B7).
- ✗ Scope: the doc never looked at `test_k4a_*`, `test_skill_head_guard`, `test_maintenance_acceptance_map::TestP3…`, `test_maintenancer_agent::…[lane-disk-sweep.md]`, `test_reclaim_same_fs_retired` — where the 6 deterministic regressions live.
- ✗ Mechanism: "awk SIGKILL sandbox … resource limits, not code regressions" — refuted (Task 7).

### TIP leg — FAILED (79) and SKIPPED (5), verbatim
```
tests/test_settings_resolution.py::TestManagedKeysConsistency::test_every_entry_is_consistent
tests/unit/services/disk_watchdog/test_deleted_open.py::test_do9b_the_real_proc_readlink_and_stat_path_works
tests/unit/services/disk_watchdog/test_fences.py::test_auto_critical_skips_rule6_only
tests/unit/services/disk_watchdog/test_fences.py::test_manual_skips_spacing_and_post_void_backoff
tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py::test_commission_ends_with_bare_kind_token
tests/unit/services/disk_watchdog/test_k4a_static_pins.py::test_static_no_subprocess_or_detector_or_dsn_under_package
tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_mutant_restoring_retired_line_goes_red
tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_repo_file_export_pin
tests/unit/services/disk_watchdog/test_timer_path.py::test_timer_path_live_backoff_is_refused
tests/unit/services/disk_watchdog/test_trigger_matrix.py::test_m3_manual_ignores_post_void_backoff
tests/unit/services/disk_watchdog/test_trigger_matrix.py::test_t5_service_timer_post_void_backoff_refused
tests/unit/services/disk_watchdog/test_trigger_matrix.py::test_t5_timer_post_void_backoff_refused
tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes
tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale
tests/unit/test_disk_class_ephemeral.py::TestCensusAndPolicy::test_drift_tripwire_skip_predicate_does_not_silently_disable_guarding
tests/unit/test_disk_sweep_fence.py::test_f5_missing_timeout_binary_fails_closed
tests/unit/test_disk_sweep_fence.py::test_git_missing_all_refused
tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity
tests/unit/test_disk_sweep_fence.py::test_m4_discovery_timeout_refused
tests/unit/test_disk_sweep_fence.py::test_m5_slow_repo_listing_times_out_fail_closed
tests/unit/test_disk_sweep_fence.py::test_malformed_porcelain_refused
tests/unit/test_disk_sweep_fence.py::test_minor3_stderr_repo_failure_uses_the_documented_verdict_token
tests/unit/test_disk_watchdog_fences_host_facts.py::test_actuation_guard_fail_closed_on_import_error
tests/unit/test_executor_family_retention_elements.py::test_assertion_names_have_no_duplicates_or_losses
tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles
tests/unit/test_guideline_fail_closed_census_gate_pins.py::TestGuidelinePinRegister::test_every_register_pin_resolves_against_the_tree
tests/unit/test_guideline_fail_closed_census_gate_pins.py::TestRegisterMutationLegs::test_M4_unperturbed_register_is_green_control
tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_br14_run_token_reuse_survives_a_re_mint
tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_br14_the_run_id_mint_uses_the_named_interpreter
tests/unit/test_maintenance_acceptance_map.py::TestP3DiskLaneFenceRecipe::test_disk_lane_body_carries_the_four_fences
tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_all_prompt_files_exist
tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[lane-disk-sweep.md]
tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[memory.md]
tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[one-time-task-ledger.md]
tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_prompt_file_non_empty[memory.md]
tests/unit/test_packs_row_citations.py::test_packs_fence_row_cites_only_existing_nodes
tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools[task_schedule]
tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools[task_schedule_cancel]
tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools[task_schedule_list]
tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools[task_schedule_update]
tests/unit/test_stage_disk_headroom_gate.py::test_bypass_only_row_shape_without_measurement
tests/unit/test_stage_disk_headroom_gate.py::test_extra_fields_refusals_core_field_and_non_object
tests/unit/test_stage_disk_headroom_gate.py::test_extra_fields_refuse_reserved_version_evidence_keys[release]
tests/unit/test_stage_disk_headroom_gate.py::test_extra_fields_refuse_reserved_version_evidence_keys[tag]
tests/unit/test_stage_disk_headroom_gate.py::test_extra_fields_refuse_reserved_version_evidence_keys[version]
tests/unit/test_stage_disk_headroom_gate.py::test_retention_sweep_grep_still_matches_the_staged_row
tests/unit/test_stage_disk_headroom_gate.py::test_staged_row_bypass_shape_is_additive
tests/unit/test_stage_disk_headroom_gate.py::test_staged_row_carries_root_avail_bytes_additively
tests/unit/test_stage_disk_headroom_gate.py::test_two_arg_append_stays_field_free
tests/unit/test_stage_provenance_receipt.py::test_bypassed_stage_records_headroom_bypassed
tests/unit/test_stage_provenance_receipt.py::test_malformed_sidecar_refuses
tests/unit/test_stage_provenance_receipt.py::test_missing_sidecar_refuses
tests/unit/test_stage_provenance_receipt.py::test_receipt_content_byte_for_byte
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[install-mermaid-cli.md]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[lane-disk-sweep.md]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[rule.md14]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[rule.md18]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[rule.md23]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[rule.md53]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[soul.md19]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[tools_note.md22]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[tools_note.md28]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[tools_note.md33]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[tools_note.md51]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[tools_note.md5]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md12]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md14]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md18]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md19]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md1]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md23]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md31]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md34]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md53]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[workflow.md54]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[worktree-reclaim.md]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_odd_fence_count_fails[rule.md42]
tests/unit/tools/test_prompt_section_reference_integrity.py::test_odd_fence_count_fails[workflow.md42]
tests/unit/tools/test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks
SKIPPED [1] tests/unit/test_disk_sweep_fence.py:668: nea-host protected paths absent on this host (Mac)
SKIPPED [1] tests/unit/test_disk_sweep_fence.py:1405: nea-host protected paths absent on this host (Mac)
SKIPPED [1] tests/unit/test_disk_sweep_fence.py:1556: nea-host protected paths absent on this host (Mac)
SKIPPED [1] tests/unit/test_disk_sweep_fence.py:1575: nea-host protected paths absent on this host (Mac)
SKIPPED [1] tests/unit/test_maintenance_acceptance_map.py:821: the bare interpreter CAN import sqlalchemy — the documented bare-python3 failure does not reproduce here
```
BASE leg FAILED (76) = the TIP list minus the 7 TIP-ONLY-RED nodes, plus `tests/unit/test_disk_sweep_fence.py::test_m9b_default_roots_are_actually_used`, `tests/unit/test_maintenancer_skill_versions_consistent.py::test_manifest_skill_version_matches_frontmatter[lane-disk-sweep]`, `tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`, `tests/unit/tools/test_pointer_alias_remedy_path.py::test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver`; BASE SKIPPED (1) = the maintenance_acceptance_map:821 line.

---

## Task 3 — Both hosts + fail-closed matrix + resolution precedence (W2, 24/24 node runs GREEN)

| Group | Nodes | Result |
|---|---|---|
| sh BOTH records | `test_r6_host_nea_record_protected` (:2096, 4 `/home/nea/*` literals), `test_r6_host_mac_record_protected` (:2107, `Nguyens-MacBook-Air`), `test_r6_host_mac_alias_protected` (:2118, `mac`), `test_r6_host_nea_roots` (:2129) | `4 passed in 1.40s` |
| daemon fences + actuation | `test_resolved_host_never_reclaimable_from_facts` (resolves the running host → Mac here), `test_actuation_skips_dispatch_when_unresolved`, `test_actuation_guard_fail_closed_on_import_error` | `3 passed, 1 warning in 0.32s` |
| sh fail-closed | unresolved (:2137), empty protected list (:2150), malformed facts (:2165), missing facts file (:2180), hostname-leg failure (:2221) | `5 passed in 2.03s` |
| daemon fail-closed | `test_unresolved_host_fence_text_unresolved`, `test_empty_protected_list_fence_text_unresolved`, `test_malformed_facts_fence_text_unresolved` | `3 passed in 0.20s` |
| precedence | `test_r6_host_resolution_chain_host_beats_env` (:2193), `…_env_beats_hostname` (:2207) | `2 passed in 0.91s` — anchor `disk_sweep_fence.sh:845-851` (`--host > DISK_SWEEP_FENCE_HOST > hostname -s > UNRESOLVED`) |

**Matrix case 5 — `--host-facts` → empty file: NO TEST exists** (sh or daemon). W2's probe of the exact fixture shape shows the behavior is correct but unpinned:
```
FENCE_EXIT: 3
ROW: REFUSED_HOST_UNRESOLVED	host_facts_unresolved	…/root/scratch
```
Other matrix coverage gaps: daemon-side missing-facts-file untested; `test_r6_host_nea_roots` asserts `X or True` (:2134, tautological); `env_beats_hostname` is degenerate on this Mac (`hostname -s` also resolves to the Mac record — discriminates only on nea).

## Task 4 — R6 2026-12-05 regression fixture (W2; probe outside the WT, 3× deterministic)

`test_r6_regression_fixture` (:2337) builds `cs-live-qa` (held open) + `cs-live-build` + `cs-live-mine` + `control-scratch`; `test_r6_malformed_live_commission_input` (:2372, exit 2). Pinned runs ×2: `2 passed in 1.09s` / `2 passed in 1.07s`. Verdict rows (identical across 3 probe runs):
```
FENCE_EXIT: 4
ROW: REFUSED_LIVE_COMMISSION	live_commission_family	…/root/cs-live-build
ROW: REFUSED_LIVE_COMMISSION	live_commission_family	…/root/cs-live-mine
ROW: FENCE_OK	ok	…/root/control-scratch
```
`cs-live-build` / `cs-live-mine` KEPT, control FENCE_OK. Note: the deciding factor is **(a) `*-live-*` family**, which fires before (b) and masks the held-open `cs-live-qa` sibling.

## Task 6 — Trigger isolation (W2)

| Factor | Positive | Control | Single differing factor | Isolated? |
|---|---|---|---|---|
| (a) `*-live-*` family | `test_r6_fence4_a_only` (:2242) → `REFUSED_LIVE_COMMISSION/live_commission_family`, exit 4 | `control-scratch` in `test_r6_regression_fixture` (:2353-2366) → `FENCE_OK` | name only (`foo-live-bar` vs `control-scratch`) | ✅ |
| (b) name-mate sibling held open | `test_r6_fence4_b_only` (:2256) → `…/live_commission_open_handle`, exit 4 | **none** — no test with a sibling present-but-unheld | — | ❌ no matched negative control |
| (b-fc) lsof unavailable ⇒ held | `test_r6_fence4_b_lsof_unavailable_fails_closed` (:2280, lsof stub `exit 2`) → refused, exit 4 | — | lsof present vs failing | ✅ |
| (c) entry inside window | `test_r6_fence4_c_hit` (:2386), `test_r6_fence4_c_only` (:2303) → `…/live_commission_recent_write`, exit 4 | `test_r6_fence4_c_miss` (:2411) → `FENCE_OK` | mtime **and** window placement (two knobs) | ⚠️ partial |
| (c) true single-factor | `test_r6_fence4_c_now` case B (:2461-2472) → refused | case A (:2448-2460) → `FENCE_OK` | mtime only (`utime(1000,1000)` vs fresh write), fixed window | ✅ |

Isolation run: `7 passed in 2.52s`.

## Task 5 — Negative controls (W3; scratch = `git archive 4aa311757 | tar -x -C "$(mktemp -d)"`, WT never touched)

Control (unmutated): 26 passed (20 R6 + 6 python fail-closed) in 6.75 s.

**P1-M1 — live-commission keep disabled** (`scripts/maintenance/disk_sweep_fence.sh`):
```
@@ -1558,6 +1558,7 @@
 _LC_REASON=""
 _is_live_commission() {
     _LC_REASON=""
+    return 1
     _lc_cand="$1"
```
R6 nodes → **7 failed** (`test_r6_fence4_a_only`, `test_r6_fence4_b_only`, `test_r6_fence4_b_lsof_unavailable_fails_closed`, `test_r6_fence4_c_hit`, `test_r6_fence4_c_now`, `test_r6_fence4_c_only`, `test_r6_regression_fixture`); manual run: `cs-live-build` / `cs-live-mine` → `FENCE_OK` (were `REFUSED_LIVE_COMMISSION`). Restore → 20 passed. **Required RED observed.**

**P1-M2 — unresolved host falls through to an empty protected list** (`disk_sweep_fence.sh` + `fences.py`):
```
@@ -947,8 +947,10 @@
 fi
-if [ -z "$HOST_CANONICAL" ]; then
-    HOST_FACTS_STATUS="unresolved"
+if [ -z "$HOST_CANONICAL" ] && [ "$HOST_FACTS_STATUS" = "ok" ]; then
+    HOST_FACTS_STATUS="ok"
+    HOST_PROTECTED=""
+    HOST_UNRESOLVED_MUTATED=1
 fi
@@ -1029,7 +1031,7 @@
-if [ "$HOST_FACTS_STATUS" = "ok" ]; then
+if [ "$HOST_FACTS_STATUS" = "ok" ] && [ "${HOST_UNRESOLVED_MUTATED:-0}" != "1" ]; then
--- fences.py
@@ -240,7 +240,7 @@
         if not any(host_key in hr for hr in host_records):
-            return (), "unresolved"
+            return (), "ok"
```
Fail-closed group → **2 failed** (`test_r6_fail_closed_unresolved_host`, `test_unresolved_host_fence_text_unresolved`; returncode 0 / `HOST_FACTS_UNRESOLVED False`). Restore → 26 passed. **Required RED observed.** (Partial neutralization: the `hostname -s`-failure path sets status elsewhere, so `test_r6_host_resolution_chain_hostname_failure_unresolved` stayed GREEN under this mutant.)

## Task 7 — The 6 "awk-sandbox" reds: TWO stacked mechanisms (W4)

**M1 — environmental, macOS-only (base-identical).** Tests byte-copy host binaries into a fixture bindir (`test_disk_sweep_fence.py:336-340`); Apple platform-signed binaries (`awk`, `tr`, `sed`, `find`, `sort`, `cut`, `grep`, …) are **SIGKILLed at exec from a non-canonical path** (minimal repro `cp /usr/bin/awk $TD/awk; … | $TD/awk` → `Killed: 9`, rc 137; `codesign -dv` → Platform identifier=15; ad-hoc re-sign does not help; Homebrew `timeout`/`git` survive). `tr` dying empties the candidate set (`CANDIDATES=$(tr -d '\r' …)`, fence:1672) → `candidates file is EMPTY - nothing was checked (refusing)`, exit 3, zero rows → `rows(r.stdout)[0]` IndexError / `assert 0 == 1`. `awk` dying empties the repo table (fence:1505-1508). Not a resource limit; does not exist on Linux.

**M2 — lane-introduced, platform-independent.** New host-facts gate: `--host > DISK_SWEEP_FENCE_HOST > hostname -s > UNRESOLVED` (fence:845-858) → fixture bindirs have no `hostname` → `HOST_FACTS_STATUS=unresolved` (:938-951) → `REFUSED_HOST_UNRESOLVED` applied at :1714-1717 **before** the enumeration-error checks (:1719+) → masks the `REFUSED_ENUMERATION_ERROR` verdicts the 6 **lane-untouched** tests assert. `_base_env` (test:38) does not set `DISK_SWEEP_FENCE_HOST` (env-only lever; `--root` replaces host roots at fence:1050-1051, so no real-host scan).

Controlled matrix (same 6 nodes):
| tree | real awk reachable | `DISK_SWEEP_FENCE_HOST` | result |
|---|---|---|---|
| base f521913e5 | no | unset | 6 failed (8.10 s) |
| base | yes (wrapper PATH) | unset | **6 passed** (14.49 s) |
| tip 4aa311757 | no | unset | 6 failed (9.57 s) |
| tip | yes | unset | **5 failed** (`['REFUSED_HOST_UNRESOLVED', 'host_facts_unresolved', …]` at test:350) + 1 passed (15 s) |
| tip | yes | `nea` | **6 passed** (15.27 s) |

⇒ base-red == tip-red on this Mac (environmental), but **base-green → tip-red on any M1-free host (Linux/nea/CI)**. Developer's claim ("awk SIGKILL sandbox … resource limits … not code regressions") refuted on mechanism, on "bindir lacking a real awk" (it has a byte-exact copy), and on "discovery timeouts" (m4/m5 timing assertions pass; only row extraction fails). Host facts: `/usr/bin/awk` = BWK/Apple awk 20200816 (no gawk); `timeout` = GNU coreutils 9.10 (Homebrew). Not awk-related: `test_m9b…` (host-availability skip), `test_lane_disk_sweep_marker_integrity` (fails with and without the real-awk lever: `ADDED block missing: b'<!-- BEGIN ADDED 2026-12-25'`).

## Task 8 — Shell sanity + dual-parse (W5)
```
sh -n   scripts/maintenance/disk_sweep_fence.sh      rc=0 (no output)
command -v dash                                       /bin/dash
dash -n scripts/maintenance/disk_sweep_fence.sh      rc=0
sh -n   scripts/maintenance/disk_sweep_host_facts    rc=0
dash -n scripts/maintenance/disk_sweep_host_facts    rc=0
bash -n both                                          rc_fence=0 rc_facts=0
$PY -W error -c "… ast.parse … compile …" disk_sweep_host_facts
  rc=1  SyntaxError: invalid syntax  (line 7: `host nea`)
grep -rnE 'disk_sweep_host_facts' tests | grep -iE 'parse|warn|compile|sh -n|polyglot|ast'   → no matches
grep -n -- '--timeout-graceful-shutdown 10' dev.sh → :156 (comment), :159 (uvicorn invocation)   PASS (ensure.md Core static)
```
The `ResourceWarning` in W5's probe was emitted by the probe's own one-liner (unclosed handle under `-W error`), not by the file. **Finding:** the facts file is a data format read by dedicated parsers (sh fence; `fences.py::_parse_host_facts` :236), not a sh/Python polyglot; `sh -n` passes trivially (any `word word` text is valid shell syntax). No test pins any dual-parse contract (coverage gap / open question 3).

## Task 9 — Pack `test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` (W6)
Pre-flight: exists (15365 B, executable); registered `.agents/tester/PACKS.md:67`; writes only to `mktemp` scratch + a detached scratch worktree (`$SCRATCH/wt-mut`); honors `PYTHON_BIN` override; sets no `DISK_SWEEP_FENCE_HOST` (host facts resolve via `hostname -s` → `mac` record).
```
cd <wt> && timeout 300 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh; echo "rc=$?"   → rc=1, 92 s
LEG 1 — SHIPPED ACCEPTANCE PINS (in-tree, unmutated)
8 failed, 127 passed, 4 skipped in 32.50s
  [FAIL] LEG 1 — a shipped acceptance pin is RED at the unmutated tip
LEG 2 — COUNTER-MUTATION MATRIX (detached worktree in the scratch dir)
  [PASS] LEG 3 — the pack-owned archived-only pin is GREEN unmutated (not vacuous)
  [PASS] P1-M1 … P1-M6 (each: the mutant REDS the targeted node (discriminates))
RESULT: FAIL (1 failing leg(s))
```
LEG 1 = `tests/unit/services/disk_watchdog/{test_owner_tap_floor,test_reclaim_same_fs_retired,test_lane_state}.py` + `tests/unit/test_disk_sweep_fence.py` (pytest `-rf` only, output `tail -20`). Its 8 reds = the 6 awk nodes (M1, base-identical) + `test_lane_disk_sweep_marker_integrity` (base-identical) + **`test_mutant_restoring_retired_line_goes_red` (tip-only, B6)**. The 4 SKIPPED ids are unrecoverable from the pack log (`-rf` only, `tail -20`). Pack verdict FAIL is therefore base-identical in kind (7 reds at base too) but the lane adds one. Mutation legs P1-M1…M6 (owner-tap floor, FENCE_TEXT archive line, archived-only credit, bytes_reclaimed credit, marker strip chain, same-fs move) all discriminate.

## Task 10 — Apply-step fidelity (W5): **MISMATCH**
`git diff f521913e5..4aa311757 -- agents/maintenancer/skills-template/lane-disk-sweep.md` = version bump (1.12.0→1.13.0) + 4 changed regions (Protected-set bullet :204; PROTECTED SET header+body :216/:218; Fence recipe item 4 ×2 (:281 quoted, :358 list); VOID note :283).
| Hunk | Doc §4 block vs tip file | Result |
|---|---|---|
| 1 Protected-set section | after.md:204 (also before.md:204 for OLD) | FOUND-BYTE-EXACT |
| 2 PROTECTED SET header | header :216, **blank :217**, body :218 | **NOT FOUND** — doc block omits the blank line (line-wise `grep -Fxf` matches; block-exact apply would collapse it); OLD block likewise |
| 3 Fence recipe item 4 | :281 and :358 | FOUND-BYTE-EXACT (×2) |
| 4 VOID note | :283 | FOUND-BYTE-EXACT |
Completeness: all changed regions represented in §4 except the frontmatter version bump (documented in §2). Observation (corroborates council finding M4): after the item-4 replacement, the VOID note's "That sentence's worktree-qualification claim is hereby marked VOID" now points at the NEW live-commission text, which makes no such claim — prose antecedent is ambiguous.

---

## Blocking items (fix before SHIP)
| # | Severity | Item | Evidence | Suggested fix |
|---|---|---|---|---|
| B1 | 🔴 product invariant | `fences.py` references `subprocess` (K4a static pin RED) | `test_static_no_subprocess_or_detector_or_dsn_under_package` FFF; base GREEN | resolve the host key without spawning (socket / pure-Python), or an explicitly sanctioned pin exception (open question 1) |
| B2 | 🔴 | K4a behavioral pin RED after FENCE_TEXT change | `test_commission_ends_with_bare_kind_token` FFF | see Addendum for the exact token; restore the contract or amend the pin with the pin owner |
| B3 | 🟠 pin not bumped | `test_repo_file_export_pin` expects `1.12.0` | FFF | update the head-guard pin to 1.13.0 |
| B4 | 🟠 pin not updated | acceptance-map "four fences" marker `Worktree disposition` renamed away | FFF | update the pin or keep the heading (open question 2) |
| B5 | 🟠 convention | `daemon/` token at lane-disk-sweep.md:204 | `test_no_forbidden_system_tokens[lane-disk-sweep.md]` FFF | drop the `daemon/services/...` path from the skill prose (name the component, not the path); re-check §4 hunk 1 after the edit |
| B6 | 🟠 pin vacuity | `test_reclaim_same_fs_retired.py`: `ARCHIVE_PATH` host-resolved, `RETIRED_LINE` hardcoded nea | FFF; also RED inside the sonic pack LEG 1 | derive `RETIRED_LINE` from `ARCHIVE_PATH` (or match every protected root); optionally pin `DISK_SWEEP_FENCE_HOST` |
| B7 | 🟠 test isolation | `test_actuation_guard_fail_closed_on_import_error` order-dependent | PPP isolated, F in full leg | restore `sys.modules`/import state in a fixture; re-run the full leg |
| B8 | 🔴 host-masked regression (M2) | `REFUSED_HOST_UNRESOLVED` outranks enumeration-error verdicts; 6 lane-untouched tests GREEN→RED on M1-free hosts | base 6P → tip 5F/1P with real awk; tip 6P with `DISK_SWEEP_FENCE_HOST=nea` | set the host key in the 6 fixtures (`--host nea` / `DISK_SWEEP_FENCE_HOST` in `_base_env`), or decide the precedence consciously; **correct `red-set-identity.md`** (mechanism + scope + the omitted failure) |
| B9 | 🟠 doc | apply-step §4 hunk 2 missing the blank line between header and body | W5 difflib | add the blank line to the NEW block |
| B10 | 🟠 gate | blast-radius pack FAIL at tip (LEG 1 8 reds, 1 tip-only) | W6 | falls with B6/B8; pack hygiene: add `-rs`, keep full LEG 1 output, consider exporting `DISK_SWEEP_FENCE_HOST` for LEG 1/3 |

## Residuals — base-identical or environmental (non-blocking)
- 72 BASE-IDENTICAL-RED nodes in the 115-file D2 set on this Mac (pre-existing repo pins unrelated to the lane; full list in the leg logs).
- 6 awk-sandbox nodes: M1 environmental (macOS platform-binary SIGKILL) — but carrying B8 underneath.
- `test_lane_disk_sweep_marker_integrity`: RED both legs (`ADDED block missing: b'<!-- BEGIN ADDED 2026-12-25'`) — pre-existing in the lane's own skill file; not awk-related.
- 3 GREEN→SKIPPED nea-only nodes (coverage moved to the R6 Mac-record tests).
- 2 BASE-ONLY-RED → GREEN (unexplained, likely order-dependent at base; improvements).
- Coverage gaps (W2): (b) has no matched negative control; `--host-facts` empty file untested (sh + daemon; probe = fail-closed); daemon missing-facts untested; `test_actuation_skips_dispatch_when_unresolved` is a tautology (sets `HOST_FACTS_UNRESOLVED=True`, asserts the same attribute; never calls `dispatch_reclaim_lane`) → "actuation refuses dispatch when unresolved" is NOT behaviorally pinned; daemon-side nea record never resolved (test binds `socket.gethostname()`); `test_r6_host_nea_roots` `X or True`.
- Facts-file dual-parse: no contract, no test (open question 3).
- VOID-note antecedent ambiguity in the skill prose (council M4).
- Developer's `red-set-identity.md` written at an older tip (`14b9b7dd3`); scope too narrow; mechanism claim wrong; one failure omitted.

## ensure.md status (scoped)
- Critical "No regressions in changed packs — every pack in the blast-radius change set PASS": **FAIL** (sonic pack FAIL; 7 tip-only reds in the scoped set).
- Critical "dev.sh includes `--timeout-graceful-shutdown 10`": **PASS**.
- Critical concurrency/async-DB items: scoped out (no concurrency/async/DB seam in the diff).
- Release Gate: not run (Tier 1; not big/critical/architecture).
- Gate Tiers compliance: recipe loaded; two-class declaration; slicing proof ✓; BARE-ID digests recorded; legs 266 s + 257 s (≤ 30-min budget); env scrubs + sibling-env assertion per invocation; `--basetemp` on every invocation (`/tmp/pytest-of-$USER` delta 0); 3× flaky probes on diff nodes; no `-x`.

## Hygiene disclosures
- WT `git status --porcelain` empty at the START and END of every worker (sha256 of the empty porcelain `e3b0c442…`); main checkout porcelain sha unchanged across W1's legs (`0f17e731…`, dirty tree, untouched).
- No deletions anywhere; no `~/agents-ensemble*`, daemon, port, make/deploy/stop/upgrade script touched.
- W6 ran `git worktree prune` (no `-v`) after the pack left a `prunable` entry for its own `sonic-dwr-mut-*/wt-mut` (dir already removed by the pack's EXIT trap); `git worktree list` afterwards shows all 24 registrations intact (main `2076699d6 [latest]`, disk-fence WT `4aa311757`).
- W2 left a probe directory outside the WT (`…/agents-ensemble-wt-disk-fence-host-aware-wt-probe-r6/`) rather than delete it under the no-delete constraint — safe to remove.
- W4 wrote two additive POK entries (`disk-fence-01-macos-copy-sigkill`, `disk-fence-02-host-facts-masks-enum-error`).
- Ambient `ENSEMBLE_SELF_ENV=live` on this host (scrubbed per-variable in every run).
- Pack log: `/tmp/sonic-dwr-pack-1798317698.log`. W1 leg logs: mktemp paths above.
- Gitignored test-run residue left in the WT (40 `__pycache__` dirs, `.pytest-scratch/`, `data/`) — see Final proof; porcelain unaffected; not removed.

## Final worktree porcelain proof (worker `1e26e9b9-0eed-4967-9e18-4dc84564f21b`, read-only, after this document was written)
```
git -C WT rev-parse HEAD               → 4aa31175719cf3f327a26ee8116274759f02feeb            rc=0
git -C WT status --porcelain           → ?? .agents/tester/RESULTS/2026-12-26-disk-fence-host-aware-verification.md   rc=0
git -C WT status --porcelain | wc -l   → 1                                                           rc=0
git -C WT diff --stat                  → (empty — zero tracked modifications)                       rc=0
ls -la .agents/tester/RESULTS/2026-12-26-disk-fence-host-aware-verification.md → -rw-r--r-- 40125 bytes
```
**PORCELAIN PROOF: CLEAN-EXCEPT-RESULTS-DOC** — exactly the one permitted file; the commission's byte-clean requirement (defined via `git status --porcelain`) is met.

**Gitignored residue (invisible to porcelain; NOT removed under the no-delete mandate).** 40 `__pycache__/` directories under `daemon/**` and `scripts/upgrade/` — 36 stamped 02:47:49–02:47:51 local (one burst = the sonic pack run; the pack's own `run_pytest` does not set `PYTHONDONTWRITEBYTECODE`), `daemon/services/disk_watchdog/__pycache__` 03:39:27, `scripts/upgrade/__pycache__` 03:45:41 — plus `.pytest-scratch/` (03:35:08: `.sweep.lock` + two `session-*` dirs) and `data/` (03:40:41). 0 stray `.pyc`, 0 `.pytest_cache`, 0 `.orig`. Pre-existing ignored `.env` (02:11:51, giter setup — not ours). **Cleanup caveat for the owning lane:** do NOT run a blanket `git clean -fdX` in this worktree (it would also delete the giter-created `.env`); remove only the `__pycache__` dirs / `.pytest-scratch/` / `data/` if a pristine tree is wanted.

## Re-verification at tip 1e6689067 (fix rounds 1 + 1b; code tip 5740cc855)

- **Commission:** re-run Tasks 1–9 at `1e6689067`; same constraints (no host deletions; mutation work only in `git archive` scratch copies; WT clean apart from this doc; no live install / release / restart).
- **Fix rounds:** 16 commits `7971bdb98 … 1e6689067` (`git log --oneline 4aa311757..1e6689067`); `git diff --name-only 5740cc855..1e6689067` = `red-set-identity.md` only (docs-only tip). 21 changed files vs base (adds vs round 1: `ensemble.spec`, `.env.prod.example`, `verify-apply-step.sh`, `tests/unit/test_disk_sweep_host_facts_parity.py`, `tests/unit/test_maintenance_acceptance_map.py`, `tests/unit/services/disk_watchdog/{test_k4a_behavioral_pins,test_skill_head_guard}.py`, the sonic pack). Tier-2 check: no core seam.
- **Method:** both legs from `git archive` snapshots (TIP `1e6689067`, BASE `f521913e5`); no test ran in the WT; every worker verified WT HEAD `1e6689067` at START/END and porcelain = this doc only. Env fence: ambient `ENSEMBLE_SELF_ENV=live` (scrubbed per-variable); `POSTGRES_*` and `DISK_SWEEP_FENCE_*` unset; `--basetemp` under mktemp; `PYTHONDONTWRITEBYTECODE=1`; `/tmp/pytest-of-$USER` delta 0.
- **Workers:** r2-identity `14b898aa-ed9b-4b05-bf75-a05e42eb93ed` (unit-test, context-only) · r2-hermeticity `28247944-cc53-48e9-9683-778842ec22db` · r2-negctl `df4081ad-8e16-41be-934b-f3a9341c31f5` · r2-parity-symlink `94b751aa-1131-41bc-9302-223533d475d3` · r2-pack `1b74e197-4fb3-4115-a662-796e0746d549` (test-pack-execution) · r2-apply-shell `c913bc8e-ce63-4ea4-a26d-b6e4ba443a28`.

### Blocking items (round 2)
| # | Sev | Item | Evidence | Fix |
|---|---|---|---|---|
| H1 | 🟠 blocking (Task-2 file-level criterion) | 5 k4a dispatch tests depend on the ambient host key | r2-hermeticity env matrix on the 4 files: E1 `DISK_SWEEP_FENCE_HOST=nea` → `1 failed, 130 passed, 3 skipped`; E2 `DISK_SWEEP_FENCE_HOST=some-other-host-xyz-999` → `6 failed, 125 passed, 3 skipped`; E3 `DISK_SWEEP_FENCE_HOST_FACTS=/nonexistent` → `6 failed, 125 passed, 3 skipped`; E4 all unset → `1 failed, 130 passed, 3 skipped`. The 5 extra reds under E2/E3 are `tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py::{test_dispatch_refuses_absent_verdict, test_dispatch_refuses_forged_verdict, test_dispatch_refuses_when_fences_refuse, test_valid_verdict_dispatches_and_anchors, test_worktree_reclaim_targets_giter}` (e.g. `assert 'ONLY AUTHORISER' in result.refused_reason` → actual `'refused: host facts unresolved - protected set unknown (fail-closed; no destructive reclaim)'`). Green under E1/E4 only because the ambient host resolves (`hostname -s` → `mac` record). At base there is no host gate → base-GREEN → tip-RED on any host whose hostname is not a facts record (CI; nea unless `DISK_SWEEP_FENCE_HOST` is exported) — the round-1 B8 class. | attach the file's existing `synthetic_host_facts` fixture (the B2 pattern) to the 5 tests |
| H2 | 🟠 blocking (pack guarantee regression; developer "6/6" falsified) | sonic pack P1-M2 does not discriminate at tip | `cd <wt> && PYTHONDONTWRITEBYTECODE=1 PYTHON_BIN=<venv>/bin/python timeout 300 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` → rc=1, 132 s: LEG1 `1 failed, 144 passed, 3 skipped` (expected base-identical red) + `[FAIL] P1-M2 FENCE_TEXT carries no same-fs archive instruction — the mutant did NOT discriminate (the targeted node stayed GREEN)`; P1-M1/M3/M4/M5/M6 PASS. Round 1 measured P1-M2 PASS at `4aa311757`. Cause: fix 1b (F-11) re-anchored the targeted pin `test_fence_text_has_no_same_fs_archive_instruction` (test:129-144) on the SYNTHETIC archive path (`_exact_shapes(synthetic_archive)` + `_retired_line(synthetic_archive)`), while the pack's `m2.py` restores the retired line with the hardcoded `/home/nea/reclaim-archive`; `GENERIC_SHAPES` (:62, dir-name anchored — would catch it) are applied only in `test_ari_skill…` (:160), `test_lane_skill…` (:173) and `test_mutant_restoring_retired_line_goes_red` (:219), none of which the leg targets. | (a) point the P1-M2 leg at `test_mutant_restoring_retired_line_goes_red`, (b) parameterize `m2.py` to restore the line with the synthetic archive path, or (c) apply `GENERIC_SHAPES` in the fence-text pin |

### Task results (round 2)
**T1 — Identity, both legs (r2-identity): PASS on the rule — TIP-ONLY-RED = 0.**
Declared set 119 `.py` files (D1 = 2: `test_disk_sweep_host_facts_parity.py` 14 nodes, `test_disk_watchdog_fences_host_facts.py` 6 nodes; D2 = 117 — round 1's D2 115 + the 2 formerly-excluded non-test modules; the recipe's `tests//` double-slash was normalised). Slicing proof ✓ (TIP 5177 executed = 5177 collected, 13 deselected by the repo-wide `addopts` marker filter; BASE 5128 = 5128, same 13 deselected; BASE node count byte-identical to round 1).
```
TIP  (1e6689067): 68 failed, 5105 passed, 4 skipped, 13 deselected, 2 warnings in 454.66s (0:07:34)   exit 1
BASE (f521913e5): 76 failed, 5051 passed, 1 skipped, 13 deselected, 2 warnings in 301.41s (0:05:01)   exit 1
Digests (BARE-ID): TIP FAILED 59646a65c44df65525bf20d84c529b328871a4cec911441b13e151a7d3be53f8 (68)
                   BASE FAILED 27946a00c60949fb0ae7e4c612f7da0d070fc9a5be13db71c0de1f5f15114d70 (76, = round 1)
                   TIP SKIPPED 7e588a67ec754d703251b24e062cdedcef64f5fa0e9cce0ed6ebe8b042e3b808 (4)
                   BASE SKIPPED 0e2a33ee63cf143060c0ad361ee67b5358b7dce55dd46a08b0f247e677613c5f (1, = round 1)
```
| Class | n | Nodes |
|---|---|---|
| TIP-ONLY-RED | **0** | — |
| BASE-IDENTICAL-RED | 68 | TIP red set is a strict subset of BASE's |
| BASE-ONLY-RED (cured) | 8 | the 6 M2 nodes (`test_git_missing_all_refused`, `test_m4_discovery_timeout_refused`, `test_malformed_porcelain_refused`, `test_f5_missing_timeout_binary_fails_closed`, `test_m5_slow_repo_listing_times_out_fail_closed`, `test_minor3_stderr_repo_failure_uses_the_documented_verdict_token`) + `test_m9b_default_roots_are_actually_used` + `test_manifest_skill_version_matches_frontmatter[lane-disk-sweep]` |
| GREEN→SKIPPED | 3 | `test_m1_out_of_root_refused` (:672), `test_m9a_non_descendant_candidate_is_still_refused` (:1443), `test_req2_protected_is_documented_in_help_including_defaults` (:1596) — `nea-host protected paths absent on this host (Mac)` |
| SKIP-IDENTICAL | 1 | `test_maintenance_acceptance_map.py::test_bare_python3_cannot_import_the_daemon_dependencies` |
Round-1 tip-only reds at the new tip: B1–B6 GREEN; B7 GREEN inside the full 5177-node leg and 3/3 in isolation (order dependence closed). Base-identical residuals confirmed: `test_lane_disk_sweep_marker_integrity` (the only red in `test_disk_sweep_fence.py` at tip), Br14 ×2 (`test_br14_run_token_reuse_survives_a_re_mint`, `test_br14_the_run_id_mint_uses_the_named_interpreter`), `test_packs_row_citations`. 25-node explicit-id probe ×3 identical (`4 failed, 19 passed, 3 skipped`). Logs: `/tmp/dfc2-TIP-run-s44Hk2/TIP_run.log`, `/tmp/dfc2-BASE-run-x0XKZO/BASE_run.log`.

**T2 — Hermeticity / order-independence (r2-hermeticity): 4 named nodes PASS; file-level criterion FAIL (H1).**
No ordering plugin installed (`pytest-randomly`/`-order`/`-xdist`/`-reverse` absent); order B = reversed file list. Full leg A (119 files, 258.53 s) and B (274.37 s): both `68 failed, 5105 passed, 4 skipped, 13 deselected`; FAILED-set diff A↔B **empty**. Isolated 4 files: `1 failed, 130 passed, 3 skipped` (marker_integrity); `test_actuation_guard_fail_closed_on_import_error`, `test_mutant_restoring_retired_line_goes_red`, `test_fence_text_has_no_same_fs_archive_instruction`, `test_commission_ends_with_bare_kind_token` **PASSED in A, B, isolated and E1–E4** (non-vacuous). Static grep over the 5 files: **0 module-level env mutation** (14 hits, all monkeypatch/fixture-scoped or teardown-restored reloads; `sys.path.insert` at `test_disk_watchdog_fences_host_facts.py:7` is bootstrap, not env). Env matrix → H1.

**T3 — Negative controls at the new tip (r2-negctl): PASS 6/6.** Control `25 passed`. All mutants in a `git archive 1e6689067` scratch, each restored `cmp`-identical:
| Mutant | Mutation (file:line) | RED (exactly) |
|---|---|---|
| P2-M1 keep disabled | `_is_live_commission` → `return 1` (:1677) | 6 (`test_r6_regression_fixture`, `c_hit`, `c_now`, `c_find_failure_is_hit`, both symlink/`..` pins); manual probe `cs-live-build`/`cs-live-mine` → `FENCE_OK rc=0` (original `REFUSED_LIVE_COMMISSION rc=4`); full-file +12 live-commission pins; 868-node extended leg: zero collateral |
| P2-M2 fail-closed broken | sh :1147 `HAS_ENUM_ERROR=1` → `:`; :1883/:2127 refusal removed; `fences.py:317 HOST_FACTS_UNRESOLVED = False` | 7 (4 sh fail-closed + 3 py `HOST_FACTS_UNRESOLVED`); extended leg: zero collateral |
| P2-M3 lexical-only scan | (c) `find` targets `$_lc_cand` only (:1694-1706) | 2 (`test_r6_fence4_c_symlink_dotdot_scans_the_resolved_subtree`, `…_actions_lines_…`) |
| P2-M4 find-failure ignored | non-124 `find` rc treated as no-hit (:1823) | 1 (`test_r6_fence4_c_find_failure_is_hit`) |
| P2-M5 token-2-as-keys | sh parser only (:935-1088); py byte-identical | 2 (`test_dual_parse_parity[multi_token_keys…]` sh `ok`/py `malformed`; `[aliases…]` sh `empty`/py `ok`) |
| P2-M6 (b) inverted | `:1776` sibling exists ⇒ held | 1 (`test_negative_control_sibling_not_held_is_fence_ok`, parity.py:120) — **the (b) negative control exists and discriminates** (round-1 gap #1 closed) |
Mutation-point map (pristine tip): `_is_live_commission` :1677 (`$3` consumed :1680; (c) scans the RESOLVED subtree first :1697); call sites :2012 (classify) / :2239 (actions-lines); `_lc_window_hit` :1790-1834; positional save/restore :907/:1111; `_parse_host_facts` fences.py:201-305; `HOST_FACTS_UNRESOLVED` :317.

**T4 — Parity test (r2-parity-symlink): PASS.** `tests/unit/test_disk_sweep_host_facts_parity.py` → `14 passed in 2.14s`. Invocation: sh via `bash disk_sweep_fence.sh --print-host-facts <host> --host-facts <facts>`; py via `monkeypatch.setenv` + `importlib.reload(fences)` + `_parse_host_facts`. Coverage (all drive BOTH parsers): aliases :58 · blanks :59 · comments :60 · CRLF :61 · duplicates :62 · spaces-in-paths :63 · missing fields :64 · multi-token keys :65 · undeclared keys :66 · inline `#` :67; plus empty-file-refuses (both) :83, daemon missing-facts (py) :98, daemon resolves nea (py) :109, (b) negative control (sh) :120. Not compared: `roots` parity, canonical-host resolution. One-parser mutant (py comment-skip removed, fences.py:217-222) → `2 failed` (`test_dual_parse_parity[comments…]`: sh `ok` vs py `malformed`; `test_daemon_resolves_nea_record`) → restored → `14 passed`. Precision note: `multi_token_keys` is a malformed-agreement case; multi-key *resolution* is pinned by `aliases`.

**T5 — Pack (r2-pack): LEG1 criterion PASS; P1-M2 FAIL (H2).** Pre-flight: exists (15392 B), registered `.agents/tester/PACKS.md:67`, `INNER_TIMEOUT=240` per leg, `PYTHON_BIN` honoured, `timeout` = coreutils 9.10. Pack diff `4aa311757..1e6689067`: `scrub()` += `DISK_SWEEP_FENCE_HOST=nea`; `run_pytest` += `-rs`; LEG1 prints full output (round-1 hygiene asks). Output: LEG1 `1 failed, 144 passed, 3 skipped in 43.82s` (`[FAIL] LEG 1 — a shipped acceptance pin is RED at the unmutated tip`; sole red `test_lane_disk_sweep_marker_integrity`: `ADDED block missing: b'<!-- BEGIN ADDED 2026-12-25'`); `[PASS] LEG 3`; P1-M1 PASS · **P1-M2 FAIL** · P1-M3/M4/M5/M6 PASS; `RESULT: FAIL (2 failing leg(s))`. Base-side LEG1 (archive f521913e5, same 4 files + pack args): `8 failed, 111 passed in 27.77s` = 6 awk nodes + `test_m9b` + `marker_integrity` → marker_integrity base-identical in kind ✓; `test_mutant_restoring_retired_line_goes_red` GREEN at base and tip ✓. Hygiene: porcelain unchanged; ignored `__pycache__` census 46→46; 9 `prunable` sonic scratch-worktree entries left (not pruned, per instruction). Log `/tmp/sonicdwr_r2_packlog.HdDUuQ`.

**T6 — Apply-step verifier + independent hunks (r2-apply-shell): PASS.** `VERIFY_APPLY_STEP_SELFTEST=1 bash …/verify-apply-step.sh` → rc=1, `MISSING NEW hunk: bogus new line…` / `SELFTEST: correctly failed on bogus NEW block`, tmp-dir count 259→259. `bash …/verify-apply-step.sh` → rc=0, `parsed OLD hunks: 4 NEW hunks: 4` / `verify-apply-step: OK (all 4 OLD hunks in v0.32.57 body, all 4 NEW hunks in current body)`. Independent: OLD 1-4 ⊂ `v0.32.57` body (lines 60; 72-74; 111; 113); NEW 1-4 ⊂ `1e6689067` body and the WT file (204; **218-220 incl. the blank line**; 360; 285); WT file `cmp`-identical to the tip body; NEW blocks contain no `daemon/` token; body `version: 1.13.0`. Round-1 B5 and B9 closed.

**T7 — macOS SIGKILL root cause (r2-parity-symlink): PASS.** Fixture builders (e.g. test_disk_sweep_fence.py:334-343, same shape at 8 sites): `src = shutil.which(c); if src: (bindir / c).symlink_to(src)` — canonical-path symlinks, no byte-copy of any platform binary (`write_bytes` only at :452 fence copy and :1269 candidate file); absent-binary handling is the `if src:` guard (conditional omit, not a `pytest.skip`). The 6 former awk nodes in the stock sandbox: **TIP `6 passed in 4.62s`; BASE `6 failed in 8.91s`** (base stderr: `Killed: 9` on the byte-copied awk → `candidates file is EMPTY`).

**T8 — Shell (r2-apply-shell): PASS.** `sh -n` / `dash -n` / `bash -n` rc=0 on fence (2271 lines, `#!/bin/sh`) and facts. `grep -n "\$'" disk_sweep_fence.sh` → **1 hit, false positive**: `1297: … grep -v ': Permission denied$' …` is a regex end-anchor immediately before the closing quote, not an ANSI-C `$'…'` string; no other `$'` occurrence. Nice-to-have: tighten the pin to `grep -nE "(^|[^[:alnum:]_])\\$'"`.

**T9 — Hygiene / porcelain (r2-porcelain-proof `8bdfd0ae-0746-4098-a84b-791ba23cb2f7`, read-only, after the round-2 section was written): PASS.**
```
git -C WT rev-parse HEAD                 → 1e6689067033a2753020de23b75b8e657c4ca8c0                         rc=0
git -C WT status --porcelain             → ?? .agents/tester/RESULTS/2026-12-26-disk-fence-host-aware-verification.md   rc=0
git -C WT status --porcelain | wc -l     → 1                                                               rc=0
git -C WT diff --stat                    → (empty; `diff --name-only HEAD` and `--cached` also empty)            rc=0
git -C WT status --porcelain --ignored | grep -E '__pycache__|\.pyc$|\.pytest_cache|\.orig$|\.pytest-scratch' | wc -l → 47
                                           (46 __pycache__ dirs + .pytest-scratch/ — identical to the pre-run census; 0 stray .pyc/.pytest_cache/.orig)
grep -n '^## Re-verification at tip 1e6689067' RESULTS doc → 382   ·  grep -n '^## Verdict' RESULTS doc → 9 (authoritative round-2 verdict)
ls -la RESULTS doc                       → -rw-r--r-- 61805 bytes
git merge-base --is-ancestor 5740cc855 HEAD → rc=0 (the "code tip" sha in the heading is HEAD~1)
```
**PORCELAIN PROOF (round 2): CLEAN-EXCEPT-RESULTS-DOC.** Ignored test-run residue deliberately left in place (no-delete mandate; do NOT `git clean -fdX` — it would remove the giter `.env`).

### Corrections to the record (round 2)
- **Skip trio:** the commission's names (`test_m2_protected_archive_root`, `test_req2_credential_tree_is_default_protected`, `test_req2_stdout_receipt_summary_matches_rows`) are GREEN at tip; the `@_nea_only` skippers at `:672/:1443/:1596` are `test_m1_out_of_root_refused`, `test_m9a_non_descendant_candidate_is_still_refused`, `test_req2_protected_is_documented_in_help_including_defaults`. Net: 1 of 4 former skips cured (`test_req2_credential_tree_is_default_protected`), 3 still skip. The developer doc's line numbers were accurate; the commission's names were inherited from the older tip.
- **Developer doc false claim:** "2 base-only reds turned green at tip" (`test_worker_untouched`, `test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver`) — both are base-identical RED at this tip. Doc correction needed (non-blocking).
- **Commission path error:** `tests/unit/test_reclaim_same_fs_retired.py` does not exist at either rev; canonical path `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py` (covered).

### Round-1 blockers B1–B10 at `1e6689067`
B1 GREEN (subprocess removed) · B2 GREEN (synthetic-host pin) · B3 GREEN (pin 1.13.0) · B4 GREEN (marker updated) · B5 GREEN (no `daemon/` token) · B6 GREEN (synthetic retired line; resolver called) · B7 GREEN in the full leg · B8 GREEN (6 M2 nodes; `_base_env` pins `DISK_SWEEP_FENCE_HOST=mac` + facts; symlink fixtures) · B9 CLOSED (hunk 2 byte-exact) · B10 partial: LEG1 red reduced to `marker_integrity`, but P1-M2 regressed (H2).

### Residuals (round 2 — non-blocking, base-identical / environmental / coverage)
- 68 BASE-IDENTICAL-RED nodes on this Mac (repo-wide pins unrelated to the lane; full list in the leg logs).
- `test_lane_disk_sweep_marker_integrity` base-identical (`<!-- BEGIN ADDED 2026-12-25 -->` block absent at both revs; per adjudication not fabricated).
- 3 GREEN→SKIPPED `@_nea_only` nodes — Mac coverage of out-of-root refusal / non-descendant refusal / help documentation lost (open question 2).
- Parity test does not compare `roots` or canonical-host resolution; `multi_token_keys` is a malformed-agreement case.
- `env_beats_hostname` precedence test degenerate on this Mac (hostname also resolves to the Mac record).
- Developer `red-set-identity.md`: false "2 base-only reds turned green" claim.
- Gitignored residue in the WT (`__pycache__` dirs, `.pytest-scratch/`, `data/`, giter `.env`) — round-1 leftovers; a new `.pytest-scratch/session-20261227T065203-…` dir appeared during round 2 and is **not** from my workers (all ran with `ENSEMBLE_PYTEST_SCRATCH_ROOT` in mktemp) — attributed to the concurrent council lane. Do NOT `git clean -fdX` (it would remove the giter `.env`).
- 9 `prunable` `sonic-dwr-mut-*/wt-mut` worktree registrations from the pack's scratch runs (left in place per instruction).
- Worker scratch dirs left under `/tmp` (`dfc2-*`, `diskfence-*`, `sonicdwr_r2_*`, `/var/folders/…/tmp.*`) per the no-delete mandate.
- W9 created a project skill `disk-fence-negative-control-protocol` + a KB entry; W7 recorded POK `disk-fence-03-nea-only-skip-trio-at-tip`.

## Round-1 addendum (superseded)
The round-1 W1 follow-up (assertion excerpts for B1–B7) was not delivered before round 2 opened; it is superseded — every B-item was re-measured GREEN at `1e6689067` in §"Re-verification at tip 1e6689067".
---

## Re-verification at tip 2555bce6c (round 3 — FINAL; code tip 36fbb7cd8)

- **Commission:** re-run the nine tasks at `2555bce6c`; same constraints (no host deletions; mutation work only in `git archive` scratch copies; WT clean apart from this doc; no live install / release / restart).
- **Fix round 2:** 8 commits `5f6130a13 … 2555bce6c` (`git log --oneline 1e6689067..2555bce6c`): `\r` idiom, parser literal, header comma, host-facts dump + nea skips, apply-step, dispatch pins on synthetic host + reload restore, P1-M2 leg + LEG1 base-identical reds, re-measured red set. `36fbb7cd8..2555bce6c` = docs (`red-set-identity.md`, `.agents/tester/PACKS.md`). 22 files changed vs base. Tier-2 check: no core seam (`daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `instance_messaging.py`, `task_processor.py`, `job_queue_service.py` absent).
- **Method:** both legs from `git archive` snapshots (TIP `2555bce6c`, BASE `f521913e5`; plus `1e6689067` for the off-by-one cross-check); no test ran in the WT except the pack (its own contract). Env fence: ambient `ENSEMBLE_SELF_ENV=live` scrubbed per-variable; `POSTGRES_*` and `DISK_SWEEP_FENCE_*` unset; `--basetemp` under mktemp; `PYTHONDONTWRITEBYTECODE=1`; `/tmp/pytest-of-$USER` delta 0.
- **Workers:** r3-identity-order `e871f004-e2e8-4539-92a4-5ebfdff50a5d` (unit-test, 8/10) · r3-hermeticity `9c685182-d4be-4527-bcca-84c422bc6cd6` · r3-negctl-a `13ae1712-c359-444f-aa29-80ce81a24752` · r3-negctl-b `515cc4ff-006b-47bc-b04a-c0239ad53361` · r3-pack `569e451c-5794-45d4-82c2-7b6b8ddf2223` (test-pack-execution, 8/10) · r3-apply-shell `f4aa7114-c82c-44b1-bbca-894aacdd5bf7`.

### Scope Decision (round 3)
Widened per the commission ("widen if the round-2 files pull new pins"): recipe §a union + `test_packs_row_citations|verify-apply-step|host_facts_parity|PACKS\.md` gave 145 raw `.py` files; 3 recorded drops (collect-0: `tests/benchmarks/measure_injected_context.py`, `tests/helpers/preflight_mutation_apply.py`; slow unmarked whole-tree census hitting the per-test timeout: `tests/integration/test_lcancheck_family_separation.py` — not lane-related) → **142 files (D1 = 2: `test_disk_sweep_host_facts_parity.py`, `test_disk_watchdog_fences_host_facts.py`; D2 = 140)**. Slicing proof ✓ (TIP 5994 collected / 5973 executed, 21 marker-deselected; BASE 5928 / 5907, same 21). Release Gate not warranted (feature lane, no core seam).

### Task results (round 3)
**T1 — Identity, both legs + T3 — order-independence (r3-identity-order): PASS — TIP-ONLY-RED = 0.**
```
TIP-A (sorted)   : 92 failed, 5879 passed, 2 skipped, 21 deselected   exit 1   426.09 s
TIP-B (reversed) : 92 failed, 5879 passed, 2 skipped, 21 deselected   exit 1   442.17 s   (FAILED set ≡ TIP-A by node id; no ordering plugin installed)
BASE  (D2 sorted): 100 failed, 5806 passed, 1 skipped, 21 deselected  exit 1   353.85 s
Digests (BARE-ID): TIP FAILED 85bac485ae885485b63d2a8c0b8b0709b2eb030c34f2ee0fbb1113129df70902 (92; A = B)
                   BASE FAILED 8886aa7ffb0608549cbe97a6474b37c51dc42a883cc88e6a37fc980c60eabd0c (100)
                   TIP SKIPPED 7a2b2897b99acd43b4e7b0b12e78a5fa8bc07736a36ec4ab794e997da7ae25bb (2)
                   BASE SKIPPED 698eb0a73e1f3fd80a0c7055e18117d7468877cd88c4bf8464e598f095910ae9 (1)
```
| Class | n | Nodes |
|---|---|---|
| TIP-ONLY-RED | **0** | — |
| BASE-IDENTICAL-RED | 92 | incl. `test_lane_disk_sweep_marker_integrity`, Br14 ×2 (`test_br14_run_token_reuse_survives_a_re_mint`, `test_br14_the_run_id_mint_uses_the_named_interpreter`), `test_packs_row_citations`, and pre-existing repo pins |
| BASE-ONLY-RED (cured) | 8 | the 6 M2 nodes + `test_m9b_default_roots_are_actually_used` (RED→SKIPPED, expected) + `test_manifest_skill_version_matches_frontmatter[lane-disk-sweep]` (RED→GREEN, expected) |
| GREEN→SKIPPED | 0 | — |
| SKIP-IDENTICAL | 1 | `test_maintenance_acceptance_map.py::test_bare_python3_cannot_import_the_daemon_dependencies` |
SKIPPED at tip **by node id** (`-v`): exactly 2 — `test_disk_sweep_fence.py::test_m9b_default_roots_are_actually_used` (`:1521`, the sole remaining `@_nea_only`, "nea-host protected paths absent on this host (Mac)") and the SKIP-IDENTICAL node above. The 5 H1 k4a dispatch nodes GREEN; the four former F-11/B7 nodes (`test_actuation_guard_fail_closed_on_import_error`, `test_mutant_restoring_retired_line_goes_red`, `test_fence_text_has_no_same_fs_archive_instruction`, `test_commission_ends_with_bare_kind_token`) GREEN in TIP-A, TIP-B and the isolated 4-file run (`1 failed, 135 passed, 1 skipped in 30.95s` — marker_integrity only). Developer-claim discrepancies: none material. Logs: `/var/folders/…/tmp.DMZNTJOkeb/tipA.log`, `…/tmp.5E49XnDDps/tipB.log`, `…/tmp.3FnuwiBzHO/base.log`.

**T2 — H1 hermeticity (r3-hermeticity): PASS.** `test_k4a_behavioral_pins.py` (9 nodes) under E1 `DISK_SWEEP_FENCE_HOST=nea` · E2 `=some-other-host-xyz-999` · E3 `DISK_SWEEP_FENCE_HOST_FACTS=/nonexistent` · E4 all unset → **`9 passed` in every cell, 0 skipped**. The other three files under E2/E3/default: `1 failed, 126 passed, 1 skipped` each (marker_integrity; skip count identical to default). Static grep over the 5 touched files: **0** `os.environ[…]`/`setdefault`/`pop`/`putenv` hits; every `importlib.reload`/`sys.modules` touch inside a `try/finally` + `monkeypatch.undo()` fixture or `monkeypatch.setitem` (k4a :181/:186, fence :778/:785, host_facts :26/:31/:145, reclaim :109/:114, parity :77/:82). Non-vacuity: `synthetic_host_facts` (:161) writes `host testhost` + a tmp protected path, sets env via monkeypatch, reloads; `test_valid_verdict_dispatches_and_anchors` asserts `dispatched is True`, `agent_id == "maintenancer"`, `source == "disk_watchdog"`, one-shot burn.

**T4 — Negative controls (r3-negctl-a + r3-negctl-b): PASS 9/9 + 1 extra.** Controls 55 passed (set A) / 30 passed (parity + 2 e2e pins). All in `git archive 2555bce6c` scratch, restored `cmp`-clean.
| Mutant | Mutation (file:line) | RED (exactly) |
|---|---|---|
| (i) P3-M1 keep disabled | `_is_live_commission` → `return 1` (:1764) | 8 (`test_r6_regression_fixture`, `a_only`, `b_only`, `c_hit`, `c_now`, `c_find_failure_is_hit`, both symlink/`..` pins); probe `cs-live-build`/`cs-live-mine` → `FENCE_OK` under mutant; collateral confined to live-commission pins |
| (ii) P3-M2 fail-closed broken | sh :1229 `HAS_ENUM_ERROR=1` → `:`; :1971/:2214 refusal removed; py :374 `HOST_FACTS_UNRESOLVED = False` | 7 (4 sh + 3 py) |
| (iii) P3-M3 lexical-only scan | :1783 find target → `$_lc_cand` | 2 (the symlink/`..` pins) |
| (iv) P3-M4 find-failure ignored | :1909 `-ne 0` → `-eq 124` | 1 (`test_r6_fence4_c_find_failure_is_hit`) |
| (v) P3-M5 token-2-as-keys | sh parser only (:1043/:1102/:1143) | 2 (parity `[aliases…]`, `[multi_token_keys…]`) |
| (vi) P3-M6 CR idiom revert | :969 `${_hf_line%"$_CR"}` → `%\r` | 6 (parity `crlf`, `r_terminated_protected_path`, `r_terminated_host_key`, `bare_cr_line` + e2e `test_r_terminated_protected_path_is_refused`, `test_r_terminated_host_key_resolves`) |
| (vii) P3-M7 glob/control rejection removed | sh (control-char + `*?[` blocks) and py (`_FACTS_CTRL_RE` + glob block), separately | 8 each (`glob_star/question/bracket`, `control_vtab/formfeed/line_separator/cr_inside/double_cr`) |
| (viii) P3-M8 drop `synthetic_host_facts` from one dispatch pin (TEST-file mutant) | `test_valid_verdict_dispatches_and_anchors(engine, synthetic_host_facts)` → `(engine)` | under `DISK_SWEEP_FENCE_HOST=some-other-host-xyz-999` → **FAILS** (`assert False is True`, "refused: host facts unresolved"); under unset env on this Mac → passes (hostname → `mac` record); unmutated control passes under the unresolved host |
| (ix) P3-M9 py `_facts_lines` → bare `splitlines()` | fences.py :215-223 | 4 (`control_vtab`, `control_formfeed`, `control_line_separator`, `control_double_cr`) |
| extra (Task 5) sh inline-`#` rejection dropped | — | 1 (`inline_hash`) |
Every added branch defaults KEEP/REFUSE — no fail-open observed.

**T5 — Parity (r3-negctl-b): PASS.** `tests/unit/test_disk_sweep_host_facts_parity.py` = 24 parametrized cases + 4 nodes = **28 passed** (+ 2 e2e pins → 30 passed). One-parser mutants RED with the counts above (6/8/8/4/1); restores → 28 passed. `--print-host-facts` exit codes (direct, read-only): ok → **0**; unresolved host → **3**; missing facts → **3** (`status=malformed`); malformed facts → **3**. `set -f` saved at :946-950 / restored at :1182-1188.

**T6 — Pack (r3-pack): PASS — H2 CLOSED.** `cd <wt> && PYTHONDONTWRITEBYTECODE=1 PYTHON_BIN=<venv>/bin/python timeout 300 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` → **`RESULT: PASS`, rc 0**, 108.8 s. LEG1 `1 failed, 149 passed, 1 skipped in 37.45s` (sole red `tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity`, tolerated; skip `:1521` nea-only); `[PASS] LEG 3`; **P1-M1…P1-M6 all discriminate** (P1-M2 now catches the restored nea-path line). Pack diff vs `1e6689067` (+70/−10): `KNOWN_BASE_RED_NODES` (single literal id, L147) + exact-match tolerance loop (L188-197, `case " $KNOWN_BASE_RED_NODES " in *" $red_node "*`), `-rfs`, `sync_tree_under_test()`, LEG3 pin, `--force` cleanup. **Tolerance is EXACT-match:** scratch copy T1 (tolerated id renamed `…_X`) → `RESULT: FAIL` rc 1; T2 (second LEG1 target `tests/unit/test_packs_row_citations.py` → second red) → `RESULT: FAIL` rc 1; unmodified control → `RESULT: PASS` rc 0. `.agents/tester/PACKS.md:67` matches the script (command/flags, LEG structure, node counts); wording nit: the row says "149 passed, 1 skipped" and omits the tolerated failure. Hygiene: porcelain unchanged; ignored `__pycache__` census 48→48; 10 `prunable` sonic scratch-worktree entries left (not pruned).

**T7 — Apply-step verifier (r3-apply-shell): PASS.** `VERIFY_APPLY_STEP_SELFTEST=1 bash …/verify-apply-step.sh` → rc=1 (`MISSING NEW hunk: bogus new line…` / `SELFTEST: correctly failed on bogus NEW block`; tmp dirs 397→397). Normal → rc=0, `parsed OLD hunks: 4 NEW hunks: 4` / `verify-apply-step: OK`. Independent: OLD 1-4 ⊂ `v0.32.57` body (60; 72; **111 quoted `>` + 165 active**; 113); NEW 1-4 ⊂ tip body (204; 218; **360 exactly once**; 285) and the WT file; WT ≡ tip (sha256 `057cd99aa8a0b4717ce59d233c7a38033eb11cd90da29ceef9dfaf2295a64053`); the quoted OLD item-4 sentence survives at **tip:283** with the VOID note at **:285** (the round-1 antecedent concern is closed); no `daemon/` path token in any NEW block; `version: 1.13.0`. Doc §4 wording confirmed: "REPLACE THE ACTIVE ITEM ONLY (1 site); KEEP the quoted sentence".

**T8 — Shell (r3-apply-shell): PASS (one pin-precision nit).** `sh -n` / `dash -n` / `bash -n` rc=0 on fence + facts. `grep -n '%\\r'` and `grep -nF '%\r'` → no output (rc 1); the idiom is `${_hf_line%"$_CR"}` at :969 and `${_ln%"$_CR"}` at :1289. `grep -n "\$'"` → **1 hit, false positive** (`:1383 grep -v ': Permission denied$'` — regex end-anchor before the closing quote; moved from :1297); the strict form `grep -nE "(^|[^[:alnum:]_])\$'"` → no output (rc 1): no ANSI-C `$'…'` string in the file. `set -f` restore end-to-end: `test_m2_protected_qcow2_name` (:695) + 3 siblings + the 28 parity cases → **32 passed**; direct e2e on a mktemp fixture: `foo.qcow2 → REFUSED_PROTECTED`, `plain-dir → FENCE_OK`, rc 4, byte-identical under `sh` and `dash`. Mechanism note: `case` patterns never pathname-expand, so the :1182 restore is load-bearing for the `eval "set -- $_hf_saved_args"` round-trip at :1191, not for the `*.qcow2` match.

**T9 — Hygiene:** every worker START/END HEAD `2555bce6c`, porcelain = this doc only; scratch under mktemp; `…-wt-probe-r6/` left alone; no deletions, no daemon/ports/install scripts.

### Final worktree porcelain proof (round 3 — r3-porcelain-proof `d20dd41a-c7a8-40c4-93fd-c04a04fc6737`, read-only, after the round-3 section was written)
```
git -C WT rev-parse HEAD                    → 2555bce6c8d0bbffa10a8a2805e00c7c2a39f1df                                  rc=0
git -C WT status --porcelain                → ?? .agents/tester/RESULTS/2026-12-26-disk-fence-host-aware-verification.md   rc=0
git -C WT status --porcelain | wc -l        → 1                                                                            rc=0
git -C WT diff --stat / --cached --name-only → (both empty; `diff HEAD --name-only` 0 lines; `--untracked-files=all` 1 line)   rc=0
git -C WT status --porcelain --ignored | grep -E '__pycache__|\.pyc$|\.pytest_cache|\.orig$|\.pytest-scratch' | wc -l → 49
                                              = 48 __pycache__ dirs + 1 .pytest-scratch/ ; 0 stray .pyc (all 278 .pyc live inside __pycache__/), 0 .pytest_cache, 0 .orig
                                              (two tests/unit/services/**/__pycache__ dirs born 07:43:46 local during the round-3 window — gitignored, not removed)
grep -n '^## Re-verification at tip 2555bce6c' RESULTS doc → 481   ·  sed -n '9p' → "## Verdict (authoritative — tip `2555bce6c` … round 3 — FINAL): **SHIP**"
ls -la RESULTS doc                          → -rw-r--r-- 80747 bytes (sha256 2da9327791aad5671cedfb64965e454d16b4ab3fbe76871d7db41a782fd93640 at proof time)
ls -d …/agents-ensemble-wt-disk-fence-host-aware* → the WT + the known …-wt-probe-r6/ (mtime 03:45:32, predates round 3) — NO new sibling scratch dir
git worktree list | grep -c sonic           → 10 prunable sonic-dwr-mut-*/wt-mut entries, NOT pruned (per instruction)
```
**PORCELAIN PROOF (round 3): CLEAN-EXCEPT-RESULTS-DOC.** Other ignored entries (`.env` giter-created, `.ruff_cache/`, `data/`) untouched; do NOT `git clean -fdX` (it would remove the giter `.env`).

### Corrections to the record (round 3)
- **Round-2 skip names — my error, retracted.** pytest's `-rs` `path:line` for a `skipif` marker points at the `def` line *after* the decorator. The round-2 skippers were `test_m2_protected_archive_root` (:672), `test_m9b_default_roots_are_actually_used` (:1443), `test_req2_credential_tree_is_default_protected` (:1596) — the developer's names were right; my round-2 "correction" (`test_m1_out_of_root_refused`, `test_m9a_…`, `test_req2_protected_is_documented…`) named the *preceding* functions. At this tip `test_m2_protected_archive_root` and `test_req2_credential_tree_is_default_protected` are host-independent (GREEN); only `test_m9b` keeps `@_nea_only`.
- **Round-2 H1 scope question is moot** — fixed at the root (every k4a dispatch pin on `synthetic_host_facts`; mutant (viii) proves it).

### Round-2 blockers at `2555bce6c`
H1 CLOSED · H2 CLOSED.

### Residuals (round 3 — base-identical / environmental / skipped-with-reason; non-blocking)
- 92 BASE-IDENTICAL-RED nodes on this Mac in the widened 142-file set (repo-wide pins unrelated to the lane): `test_lane_disk_sweep_marker_integrity` (`<!-- BEGIN ADDED 2026-12-25 -->` block absent at both revs), Br14 ×2 (interpreter path pin), `test_packs_row_citations`, prompt-section/stage/scheduling/upgrade pins, …
- One justified `@_nea_only` skip: `test_m9b_default_roots_is_actually_used` (`test_disk_sweep_fence.py:1521`) — "nea-host protected paths absent on this host (Mac)"; a nea-host leg would be needed to exercise it (no nea access from here).
- `--print-host-facts` is not listed in `--help` (contract documented only in a code comment) — nice-to-have.
- The `$'` pin grep needs tightening to `(^|[^[:alnum:]_])\$'` to drop the `:1383` false positive — nice-to-have.
- PACKS.md:67 wording ("149 passed, 1 skipped") omits the tolerated failure — nice-to-have.
- Parity does not compare `roots` or canonical-host resolution; `multi_token_keys` is a malformed-agreement case (resolution is pinned by `aliases`); `env_beats_hostname` precedence degenerate on this Mac.
- Declared-set drops: `tests/integration/test_lcancheck_family_separation.py` (slow unmarked census; per-test timeout), two collect-0 helpers — recorded, not lane-related.
- Gitignored residue in the WT (48 `__pycache__` dirs, `.pytest-scratch/`, `data/`, giter `.env`) — not removed; do NOT `git clean -fdX` (it would remove the giter `.env`). 10 `prunable` `sonic-dwr-mut-*/wt-mut` worktree registrations left in place. `…-wt-probe-r6/` left for the orchestrator's cleanup routing.
- Side effects by workers (durable, non-blocking): project skill `disk-fence-negative-control-protocol` (r2) and `apply-step-hunk-verification` (r3), POK `shell-fence-01-noglob-restore-load-bearing`, `disk-fence-03-nea-only-skip-trio-at-tip`, KB entry (probe-env trap).

### ensure.md status (round 3, scoped)
- Critical "No regressions in changed packs — every pack in the blast-radius change set PASS": **PASS** (the sonic pack — changed by the lane — `RESULT: PASS` rc 0; scoped set has 0 tip-only reds).
- Critical `dev.sh` static gate: PASS (round 1; dev.sh unchanged since).
- Critical concurrency/async-DB items: scoped out (no seam touched).
- Release Gate: not run (Tier 1; not big/critical/architecture).
- Gate Tiers compliance: recipe loaded; D1/D2 declared; slicing proof ✓; BARE-ID digests recorded; legs 426 + 442 + 354 s (within the Tier-1 budget across parallel workers); env scrubs + sibling-env assertion per invocation; `--basetemp` everywhere; no `-x`.
---

## Final re-verification at tip 71dc8cc79 (polish `2555bce6c..258610b73` + tidier `258610b73..71dc8cc79` — the tip that merges)

- **Commission:** identity (TIP leg only, BASE reused from round 3), pack + exact-match tolerance, 5-file run in two orders, negative controls (i)–(viii) at the new bytes, hermeticity after the tidy, apply-step verifier + pinned-surface diff, shell + `_TAB` global, hygiene. Same constraints (no host deletions; mutation work only in `git archive` scratch copies; WT clean apart from this doc; no live install / release / restart).
- **Commits `2555bce6c..71dc8cc79` (11):** polish `3f6e16fef, ab676fe87, 1154916d5, 455740438, aaf3ea2bc, e0287ad2f, 9d7dab6df, 258610b73` + tidier `0b026ca15, 9588afb88, 71dc8cc79`. Diff vs base: 23 files (+3170/−174). Tidier range: 8 code files (`actuation.py`, `fences.py`, `disk_sweep_fence.sh`, `test_k4a_behavioral_pins.py`, `test_reclaim_same_fs_retired.py`, `test_disk_sweep_fence.py`, `test_disk_sweep_host_facts_parity.py`, `test_disk_watchdog_fences_host_facts.py`) + `.agents/tidier/notes.md`. Tier-2 check: no core seam.
- **Workers:** f-identity `8896aa18-f36f-446b-8492-9a6977a07195` (unit-test, 7/10) · f-hermeticity `e4a4323f-91c5-42c0-af6b-68b5b52ef47a` · f-negctl-a `f782d877-d8dd-48c1-804c-11355a2f5db2` · f-negctl-b `f329ea53-6e4e-40ce-a121-9fe3b4e11be2` · f-pack `2d6acde7-1de1-46ba-8f44-b65a613248c5` (test-pack-execution) · f-apply-shell `9c4cd0e9-7de1-4725-a6dc-09a483605479`.
- **Method disclosure:** the identity worker ran the TIP leg **in the worktree** (`cd WT`, standard pattern, `PYTHONDONTWRITEBYTECODE=1`, `--basetemp` under mktemp) rather than in a `git archive` export as commissioned. The location effect is fully accounted: 6 tests shell out to `git -C REPO_ROOT` and are GREEN in the git worktree but RED in a non-git export (rc 128) — proven both ways on a tip export — so the WT location can only turn git-dependent nodes *greener*; TIP-ONLY-RED is unaffected. Consequence: the 59 `__pycache__` dirs / `.pytest_cache/` / `.pytest-scratch/` ×5 that appeared in the WT during this round are that run's (subprocess-spawning tests write bytecode into the tree), not a concurrent lane's; porcelain unaffected; not removed.

### Task results (final round)
**T1 — Identity (TIP leg vs reused round-3 BASE): PASS — TIP-ONLY-RED = 0.**
Declared set 142 (D1 = 2, D2 = 140; identical to round 3). Slicing: **6024 collected / 21 deselected / 6003 selected** (+30 vs round 3 = parity corpus 28→57 (+29) + `test_r6_fail_closed_host_facts_directory` (+1)). BASE reuse proof: round-3 `base.log` BARE-ID digest `8886aa7ffb0608549cbe97a6474b37c51dc42a883cc88e6a37fc980c60eabd0c` byte-identical to the recorded value (no re-run).
```
TIP (71dc8cc79, WT): 86 failed, 5915 passed, 2 skipped, 21 deselected, 10 warnings   exit 1   385.19 s   log /tmp/tip_leg_standard.log
TIP FAILED+ERROR BARE-ID 4ced8bc274d13673556cf2e616c00a2e5af82b8d513b74a30fe01f32069fcb13 (86; identical under -v re-run)
TIP SKIPPED     BARE-ID 294fd36d0cbd44e73229b2c6ee7efffd1f9682b05dc821ad92dd6024bd30d2e4 (2)
SKIPPED by node id: tests/unit/test_disk_sweep_fence.py::test_m9b_default_roots_are_actually_used (:1533, "nea-host protected paths absent on this host (Mac)")
                     tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_bare_python3_cannot_import_the_daemon_dependencies (:821, SKIP-IDENTICAL)
```
| Class | n | Nodes |
|---|---|---|
| TIP-ONLY-RED | **0** | — |
| BASE-IDENTICAL-RED | 86 | incl. `test_lane_disk_sweep_marker_integrity`, Br14 ×2, `test_packs_row_citations`, `test_disk_inflight_detector` ×18, prompt-section/stage/scheduling/upgrade pins |
| BASE-ONLY-RED | 14 | 8 expected cures (6 M2 nodes + `test_m9b…` RED→SKIPPED + `test_manifest_skill_version[lane-disk-sweep]` RED→GREEN) + **6 run-location artifacts** (`test_frontend_lane_agents_fence::…lane_diff_touches_no_agents_path`, `test_standalone_public_role` ×2, `test_disk_inflight_detector` ×3 git-spawning nodes — GREEN in the git WT, RED in a non-git export of the same tip) |
Round-3 tip (92, export) ⊃ this tip (86, WT): intersection 86, this-tip-only 0. The 8 round-3 BASE-only nodes still not red at tip ✓.

**T3 + order — 5-file run: PASS.** Files: `test_reclaim_same_fs_retired.py`, `test_k4a_behavioral_pins.py`, `test_disk_sweep_host_facts_parity.py`, `test_disk_watchdog_fences_host_facts.py`, `test_disk_sweep_fence.py` (195 nodes). A (sorted) `1 failed, 193 passed, 1 skipped in 54.86s`; B (reversed) `1 failed, 193 passed, 1 skipped in 53.74s`; per-node outcome lists identical A↔B and identical to the in-leg outcomes extracted from the full `-v` log. Parity file = **57 nodes = 26 named cases × (sh + dash) + 5 other** (empty-file-refuses, daemon missing-facts, daemon resolves nea, (b)-control ×2). Red = `marker_integrity`; skip = `test_m9b…`.

**T2 + 4(vii) — Pack: PASS.** `cd <wt> && PYTHONDONTWRITEBYTECODE=1 PYTHON_BIN=<venv>/bin/python timeout 300 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` → **`RESULT: PASS`, rc 0**, 103 s. LEG1 `1 failed, 150 passed, 1 skipped in 35.62s` (sole red `…::test_lane_disk_sweep_marker_integrity`, tolerated; skip `:1533` = `test_m9b…`); `[PASS] LEG 3`; **P1-M1…P1-M6 all discriminate**. Tolerance code is the literal loop `for _kn in $KNOWN_BASE_RED_NODES; do if [ "$_kn" = "$red_node" ]; then _tol=1 …` (single literal id). Exact-match proofs in scratch copies: **T1** renamed id → `RESULT: FAIL` rc 1 · **T2** second red (`test_packs_row_citations.py` added to LEG1) → `RESULT: FAIL` rc 1 · **T3** round-3 `case` glob form restored AND id renamed → `RESULT: FAIL` rc 1 · control → `RESULT: PASS` rc 0. Pack diff vs `2555bce6c` (+38/−6): literal tolerance + a mutant-worktree import guard. LEG1 149→150 = one polish-added test. `.agents/tester/PACKS.md:67` matches the script (round-3 wording nit fixed); nits: "last run" tip pointer stale (`e0287ad2f`), per-node `--timeout=90` not stated. Hygiene: the pack left zero residue (census 0 right after the WT run); 10 prunable sonic scratch-worktree entries left.

**T4 — Negative controls at the new bytes: PASS on every achievable mutant (7/7) + 1 equivalent mutant.** Controls green (set A 171 passed / set B 57 parity + dir pin). All in `git archive 71dc8cc79` scratch, restored `cmp`-identical.
| Mutant | Mutation (file:line) | Result |
|---|---|---|
| (i) F-M1 keep disabled | `_is_live_commission` → `return 1` (:1838) | **RED** 8 (`test_r6_regression_fixture`, `a_only`, `b_only`, `c_hit`, `c_now`, `c_find_failure_is_hit`, both symlink pins); probe `cs-live-build`/`cs-live-mine` → `FENCE_OK`; collateral +12 live-commission pins only |
| (ii) F-M2 lexical-only scan | `_lc_window_hit "$_lc_cand_res" …` → `"$_lc_cand"` (:1857) | **RED** exactly the 2 symlink/`..` pins |
| (iii) F-M3 `\r` idiom revert | `${…%"$_CR"}` → `${…%\r}` at :1037 and :1364 | **RED** 2 e2e `r_terminated_*` pins + 8 parity cases (`crlf`, `r_terminated_protected_path`, `r_terminated_host_key`, `bare_cr_line` × sh/dash) |
| (iv) F-M4 py tokeniser → `str.split()` | fences.py:309 | **RED** `unicode_nbsp_in_path` sh + dash legs (py `('/tmp/a b',)` vs sh `('/tmp/a\xa0b',)`) |
| (v) F-M5 sh tokeniser → default IFS | fence :997 IFS scoping removed + :1072 `set -- $_hf_line` | **EQUIVALENT MUTANT — GREEN by construction.** Default IFS (` \t\n`) and scoped `IFS=" \t"` differ only by NEWLINE, which no record can contain (records split on `\n`); NBSP is never a separator under either IFS in any locale (probed `C` and `en_US.UTF-8`). The sh side remains pinned against *behaviour-changing* drift (any sh≠py divergence on the NBSP case trips F-M4's assertion). The "default IFS treats NBSP differently under some locales" premise is unfalsifiable → doc correction (follow-up) |
| (vi) F-M6 NUL rejection dropped | fence :1022-1024 | **RED** `nul_byte_in_record` sh + dash legs (sh `ok` vs py `malformed`) |
| (viii) `--host-facts <dir>` pin | `test_r6_fail_closed_host_facts_directory` (:2389) | **GREEN**; direct `--print-host-facts <dir>` → `status=malformed` rc 3 on bash/sh/dash; `--classify` → `REFUSED_HOST_UNRESOLVED host_facts_unresolved` rc 3 + receipt |
| (worker-added) F-M9 directory `-f` check dropped | fence :1003 | **GREEN — coverage gap**: the pin and the whole parity corpus stay green while the sh status flips `malformed → unresolved` (sh/py divergence undetected); `host_facts_is_a_directory` does NOT exist in the parity CASES → follow-up (🟠) |

**T5 — Hermeticity after the tidy: PASS.** k4a 9/9 under `DISK_SWEEP_FENCE_HOST=nea` / `some-other-host-xyz-999` / `HOST_FACTS=/nonexistent` / unset (node sets byte-identical); all 5 touched files × 4 envs → `1 failed (marker_integrity), 193 passed, 1 skipped` each. Grep A: zero code hits (one prose comment); **AST proof: 0 module-level `os.environ`/`sys.path` mutations** across the 5 files; `sys.path` via `pytest.MonkeyPatch().syspath_prepend()` + `mp.undo()` in `finally` (full slice restore, verified against pytest source; the module-level insert was removed at `455740438` / tidy `0b026ca15`). Grep B: all 10 `importlib.reload` sites inside `try`/`finally` with `monkeypatch.undo()` → restore-reload in the right order; `sys.modules` only via `monkeypatch.setitem`; `_facts_override` 0 hits, `_shipped_facts` 8. Non-vacuity runtime probe: under the fixture `NEVER_RECLAIMABLE[0]` = the synthetic path and `FENCE_TEXT` contains it (not the 6 ambient Mac paths); restored afterwards; `fences.py` snapshots at import time (:389-398), the destructive gate re-resolves live (`actuation.py:692-693`).

**T6 — Apply-step verifier + pinned surfaces: PASS.** Self-test rc=1 (`SELFTEST: correctly failed on bogus NEW block`; tmp dirs 495→495); normal rc=0 (`parsed OLD hunks: 4 NEW hunks: 4`). `git diff --stat 258610b73..71dc8cc79 -- agents/ .agents/shared/planning/disk-fence-host-aware/activation-apply-step.md` → **empty**. Polish range on those surfaces: only `activation-apply-step.md +67` (new §6–8: prose fence vs hard-deletion gate, prerequisites, verifier self-test). Independent hunks: OLD ×4 ⊂ `v0.32.57` (OLD#3 at both sites); NEW ×4 ⊂ `71dc8cc79` body with **NEW#3 exactly once**; WT ≡ tip (`cmp`); the quoted OLD sentence at tip:283; no `daemon/` path token; `version: 1.13.0`.

**T7 — Shell + `_TAB`: PASS.** `sh -n` / `dash -n` / `bash -n` rc 0 on fence + facts. `grep -n '%\\r'` and `grep -nF '%\r'` → none (`_CR=$(printf '\r')` at :209, 13 `${var%"$_CR"}` use sites). `grep -n "\$'"` → 1 hit, the same false positive (`:1457 grep -v ': Permission denied$'`); strict `(^|[^[:alnum:]_])\$'` → none. `_TAB`: assigned unconditionally at **:213** (no guard), used at :997 (`IFS=" $_TAB"`) and :1370 (`IFS="$_TAB" read -r _f _s _e`), no per-record recompute. The 8 `--live-commissions-file` tests → `8 passed`; e2e on a mktemp fixture under **sh and dash**: `cs-live-build → REFUSED_LIVE_COMMISSION / live_commission_family`, `plain-dir → FENCE_OK`, rc 4. Environmental note: macOS BSD `find` cannot parse a year-2099 `-newermt` bound (exit 2, fail-closed) — a 2030 bound was used; irrelevant on Linux/nea.

**T8 — Hygiene:** every worker START/END HEAD `71dc8cc797ca547e35fc90f278f05b7983396b57`; porcelain = this doc only; tracked tree byte-identical to HEAD; scratch under mktemp; `…-wt-probe-r6/` untouched; no deletions, no daemon/ports/install scripts, no git write ops.

### Final worktree porcelain proof (final round — f-porcelain-proof `dfa6d696-a52c-4076-a779-3815264ecb70`, read-only, after the final section was written)
```
git -C WT rev-parse HEAD                        → 71dc8cc797ca547e35fc90f278f05b7983396b57                                  rc=0
git -C WT status --porcelain                    → ?? .agents/tester/RESULTS/2026-12-26-disk-fence-host-aware-verification.md   rc=0
git -C WT status --porcelain | wc -l            → 1                                                                            rc=0
git -C WT diff --stat / --cached --name-only    → (both empty)                                                                 rc=0
git -C WT diff --quiet HEAD                     → rc=0  (worktree + index byte-identical to HEAD)
git -C WT status --porcelain --ignored | grep -E '__pycache__|\.pyc$|\.pytest_cache|\.orig$|\.pytest-scratch' | wc -l → 61
                                                  = 59 __pycache__ dirs + 1 .pytest_cache + 1 .pytest-scratch ; 0 stray .pyc, 0 .orig
                                                  (created by the tester's in-WT identity leg — see Method disclosure; NOT removed)
                                                  other ignored: !! .env (giter), !! data/ ; ignored total 64
grep -n '^## Final re-verification at tip 71dc8cc79' RESULTS doc → 584   ·  sed -n '9p' → "## Verdict (authoritative — tip `71dc8cc79` … the tip that merges): **SHIP**"
ls -la RESULTS doc                              → -rw-r--r-- 99949 bytes
ls -d …/agents-ensemble-wt-disk-fence-host-aware* → the WT + the known …-wt-probe-r6/ only (no stray siblings)
git -C WT worktree list | grep -ic sonic        → 10 prunable sonic-dwr-mut-*/wt-mut entries, NOT pruned
```
**PORCELAIN PROOF (final): CLEAN-EXCEPT-RESULTS-DOC.** Do NOT `git clean -fdX` in this worktree (it would also remove the giter-created `.env`).

### Follow-ups (non-blocking)
| Sev | Item | Suggested fix |
|---|---|---|
| 🟠 | `--host-facts <dir>` is pinned on outcome, not status: dropping the `-f` half of the sh check (F-M9) leaves the pin and the parity corpus green while sh reports `unresolved` vs py `malformed`; `host_facts_is_a_directory` is absent from the parity CASES (the commission's claim listed it) | add a `host_facts_is_a_directory` parity case asserting the status token (sh vs py), and make the sh check refuse a directory as `malformed` explicitly |
| 🟢 | Unfalsifiable claim: "the default IFS would treat NBSP/other Unicode whitespace differently under some locales" (F-M5 is an equivalent mutant) | reword the doc: the scoped `IFS=" $_TAB"` is explicitness/defence-in-depth; NBSP safety is pinned by the parity `unicode_nbsp_in_path` case (py-side drift detected; sh-side drift detected as sh≠py divergence) |
| 🟢 | Stale pointers: PACKS.md:67 "last run" tip (`e0287ad2f`); `red-set-identity.md` "this document is the only commit after e0287ad2f" (5 commits later now); its "2 base-only reds remain RED" is true only in a non-git export (GREEN in the WT) | refresh at merge; reword as environment-dependent |
| 🟢 | `$'` pin grep false positive (now :1457) | tighten to `grep -nE "(^|[^[:alnum:]_])\\$'"` |
| 🟢 | `--print-host-facts` not in `--help` | add a help line |
| 🟢 | Pack import guard probes the caller's CWD — a scratch copy launched outside `$WT` fails misleadingly | resolve `$WT` via `cd "$WT" && python -c` or document `cd $WT` as mandatory (already the documented usage) |
| 🟢 | macOS BSD `find -newermt` cannot parse far-future years (2099) → exit 2 (fail-closed) | document; no code change needed for the Linux target |

### Residuals (base-identical / environmental / skipped-with-reason)
- 86 BASE-IDENTICAL-RED nodes on this Mac in the 142-file set (92 when run from a non-git export): `test_lane_disk_sweep_marker_integrity` (`<!-- BEGIN ADDED 2026-12-25 -->` block absent at both revs), Br14 ×2 interpreter pins, `test_packs_row_citations`, `test_disk_inflight_detector` ×18, repo-wide prompt-section/stage/scheduling/upgrade/guideline pins.
- Skipped with reason (2): `test_m9b_default_roots_are_actually_used` (`@_nea_only`, :1533 — needs a nea-host leg; no nea access from here) and the SKIP-IDENTICAL `test_bare_python3_cannot_import_the_daemon_dependencies`.
- Gitignored residue in the WT from my identity worker's in-WT leg (59 `__pycache__` dirs / 492 `.pyc`, `.pytest_cache/`, `.pytest-scratch/` ×5) — not removed; do NOT `git clean -fdX` (it would remove the giter `.env`). 10 prunable `sonic-dwr-mut-*/wt-mut` worktree registrations left. `…-wt-probe-r6/` left for the orchestrator's routing. Probe export left under `/var/folders/…/tmp.A1as1fmweV`.
- Side writes by workers: POK `tidier-01-zero-net-new-red-at-tip`; two anomalies filed by f-negctl-b (`15c991bd…` vacuous IFS control, `47976589…` directory status unpinned).

### ensure.md status (final, scoped)
- Critical "No regressions in changed packs — every pack in the blast-radius change set PASS": **PASS** (the lane-changed sonic pack `RESULT: PASS` rc 0; 0 tip-only reds in the scoped set).
- Critical `dev.sh` static gate: PASS (unchanged since round 1). Critical concurrency/async-DB items: scoped out. Release Gate: not warranted.
- Gate Tiers compliance: Tier 1; recipe loaded; D1/D2 declared; slicing proof ✓; BARE-ID digests recorded (TIP + reused BASE); env scrubs per invocation; `--basetemp` everywhere; no `-x`.

### History of verdicts
| Tip | Verdict | Blocking items |
|---|---|---|
| `4aa311757` (round 1) | NO-SHIP | B1–B10 (7 tip-only reds; M2 host-masked regression; apply-step hunk 2; pack FAIL) |
| `1e6689067` (round 2) | NO-SHIP (narrow) | H1 (5 non-hermetic k4a dispatch pins), H2 (pack P1-M2 vacuous) |
| `2555bce6c` (round 3) | SHIP | none |
| **`71dc8cc79` (final)** | **SHIP** | none — follow-ups listed above |
