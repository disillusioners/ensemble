# RESULTS — sonic-tester integration verification: sched-fire-watch

**Date:** 2026-12-01 · **Tester:** sonic-tester (behavioral verification; no edits, no git writes, no live DB writes, no promote)
**Tree:** `/home/nea/ensemble-src-wt-sched-fire-watch` @ `06ea33c33` (verified code-identical to merged tip `b8189cd79`; the single extra commit adds `HANDOFF.md` only — `git diff b8189cd79..06ea33c33 -- ':!.agents'` = 0 lines)
**Base attribution tree:** `/home/nea/ensemble-src-wt-sfw-base` @ `471d1c078` (untouched; HEAD verified before/after)
**Fence:** per-variable env scrub (`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL …`), mktemp FAKE_HOME, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `PYTHONPATH=$PWD`, `ENSEMBLE_AUTH_ENABLED=false`, `ENSEMBLE_SELF_ENV=dev`, python = `/home/nea/ensemble-src/.venv/bin/python`. No `env -u POSTGRES_*` anywhere.

## VERDICT: TEST: PASS

All five required pins re-derived GREEN on the merged tree; every count matches the handoff claims except ONE off-by-one (job_queue reds: handoff says 19, actual 20 — the 20th is base-identical too, so adjudication is unchanged); acceptance pack PASS + registered; pack proven discriminating (base FAIL / merged PASS); 2 independent discriminating mutations both flip the pins red; job_queue reds 100% base-attributed (identical node sets base↔merged).

## 1 — New pins: `tests/unit/services/test_schedule_fire_watch.py`

**15 passed, 0 failed, 0 skipped — 19.24 s.** (Handoff claim: 15 passed ✓)

Required-pin discrimination re-derived from the node list (all present as named nodes):

| Pin | Node(s) | Merged | Mutation A (arming no-op) |
|---|---|---|---|
| (a) fire arms ONE row for the creator, keyed on the fire's work id | `test_pin_a_new_instance_fire_arms_exactly_one_row_for_the_creator` + call-site twin | GREEN | **RED** |
| (a-neg) reuse_instance self-alarm arms NOTHING (D2 identity gate) | `test_pin_a_reuse_instance_self_alarm_arms_nothing` | GREEN | green (correct — negative holds) |
| (b) recurring fire arms per fire, distinct work ids | `test_pin_b_two_fires_arm_two_rows_with_two_distinct_work_ids` + call-site twin | GREEN | **RED** |
| (c) no-creator schedule arms nothing (contrast) | `test_pin_c_no_creator_schedule_arms_nothing` + call-site twin | GREEN | **RED** (non-vacuous contrast) |
| (d) terminal `[JOB_EVENT]` reaches + REVIVES a COMPLETED creator — REAL chain (CAS claim → `notify_work_watchers` → `enqueue_message` → `_prepare_enqueued_message`), asserted on the delivered `message_queue` row + creator status COMPLETED→RUNNING | `test_pin_d_terminal_event_reaches_the_creator_and_revives_it` | GREEN | **RED** |
| (e) wake-timing regression net (fire's delivery to target unchanged; no extra/moved wake) | `test_pin_e_the_fires_delivery_to_the_target_is_unchanged` + `test_pin_e_reuse_instance_self_alarm_delivery_is_unchanged` | GREEN | green (correct — not arming-dependent) |
| cap-equality / soft-cap / repoint / id-passthrough / default-uuid4 | remaining 7 nodes | GREEN | — |

Pin (d) read as source: it is genuinely behavioural (asserts the DELIVERED message envelope `[JOB_EVENT]` + `work_id[:8]` + `completed` + source `internal_agent:job_event:<id>:completed`, and the creator's STATUS flip) — the incident-`cde5017f` class (unclaimed row + zero delivery) would fail it.

## 2 — Registered acceptance pack

`bash tests/packs/sched_fire_watch_acceptance.sh` (PYTHON_BIN=canonical venv): **RESULT: PASS, rc=0, 15 passed in 20.08 s.** (Handoff claim: PASS / rc=0 ✓)
Pack fence self-checked: `daemon.__file__` resolved INSIDE the tree under test; node census 15 collected, 0 errors.
**Registration verified:** `.agents/tester/PACKS.md` block `sched-fire-watch-pack-registration-20261201` with row `sched_fire_watch_acceptance` — gate-verifiable = registered.

## 3 — Neighbourhood regression

- 5-file scheduler neighbourhood: **168 passed, 0 failed — 19.03 s** (claim 168 ✓)
- `tests/integration/test_scheduled_tasks_e2e.py -m "integration or not integration"`: **8 passed, 0 failed — 25.07 s** (claim 8 ✓)

## 4 — Base-red attribution (tests/job_queue/)

- Merged tree, FULL `tests/job_queue/`: **20 failed / 2287 passed / 38 skipped / 3 deselected — 669 s.**
- Base tree `471d1c078`, the 10 files containing every failure: **20 failed / 189 passed / 13 skipped — 81 s.**
- The two failure sets are **node-for-node IDENTICAL (20 ≡ 20)** ⇒ **0 lane-caused reds.**

| # | Failing node (all 20) | base `471d1c078` | merged `06ea33c33` | Standing family |
|---|---|---|---|---|
| 1–3 | `test_event_driven_completion.py::TestSite1InlineMirrorFinalize::test_hook_fires_settled_and_dual_fire_is_deduped` / `test_pre_terminal_task_completes_on_success_fully` / `test_hook_skips_when_finalize_races_to_none` | F | F | mirror-finalize trio (quarantine rows 2026-09-25/27, 10-14, 10-19) |
| 4–6 | `test_f1_killswitch_tz_matrix.py::TestRecoveryServiceBothStateParity::test_recovery_33p_passes_under_switch_on` / `…switch_off` / `…pass_count_identical_both_states` | F | F | location-attributed trio (no tree-local `.venv/bin/pytest` child spawn; both trees identical ⇒ base/env, not lane) |
| 7–8 | `test_in_progress_guard.py::TestJobFeedbackObserverWaitingForGuard::test_completed_with_no_waiting_runs_normal_path` / `test_waiting_for_none_treated_as_zero` | F | F | fake_sync arity family |
| 9 | `test_instance_lifecycle_events.py::TestLifecycleEventCallSites::test_terminate_instance_publishes_lifecycle_event` | F | F | lifecycle call-site family |
| 10 | `test_job_answer_tool.py::TestJobAnswerRegistration::test_create_job_tools_returns_job_answer` | F | F | tool order-pin family |
| 11–12 | `test_job_feedback_observer.py::TestTriggerNextJobMessageBranchGuardsAgainstSpawn::test_task_branch_still_spawns_instance` / `TestDispatchTwoTierBashCleanupDurableRows::test_tier1_sibling_owned_row_skipped` | F | F | feedback-observer family |
| 13–15 | `test_jober_watch_integration.py::TestJoberWatchIntegration::test_tool_registration` / `TestJoberWatchIntegration::test_ensure_dev_sh_still_works` (env-shaped macOS path) / `TestJobWatcherRepository::test_add_watch_creates_record` | F | F | jober-watch family |
| 16 | `test_n8_hot_path_pin.py::TestN8HotPathPin::test_mirror_work_id_renders_settled_via_primary_event_path` | F | F | n8 hot-path pin (row 2026-10-14) |
| 17–18 | `test_terminal_write_census.py::TestTerminalWriteCensus::test_every_terminal_write_site_is_classified` / `test_hooked_entries_point_at_live_notify_calls` | F | F | terminal-write census staleness |
| 19–20 | `test_watcher_repository_concurrent.py::TestSequentialAddWatch::test_first_call_inserts` / `TestConcurrentAddWatch::test_concurrent_threads_default_events_single_row` | F | F | default-events/settled-token drift (row 2026-10-19) |

**⚠ Handoff count discrepancy (report, not a failure):** the handoff claims "19 failed" for `tests/job_queue/` at the merged tree with the identical IDs at base. **Observed: 20 failed on BOTH trees** (identical sets). The off-by-one undercounts the pre-existing red population by one; adjudication is unaffected because the 20th red is base-identical (quarantine families cover all 20). The handoff does not enumerate the 19 IDs, so the differing member cannot be named from its evidence.

## 5 — Pack discrimination (base vs merged)

- Base `471d1c078` extracted via `git archive` into `/tmp/sfw-base-disc` + the lane's 2 test files overlaid (the pack/pins do not exist AT base — they are NEW in this lane, so the pack cannot be invoked in the raw base tree):
  **RESULT: FAIL (rc=1) — 12 failed / 3 passed in 21.20 s.** The 12 are exactly the predicted non-discriminating-tree set: 8 × `ImportError: cannot import name 'schedule_fire_watch'` (incl. pin (d)) + 1 × `TypeError … unexpected keyword argument 'work_id'` + 3 × call-site own-assertion reds; the 3 greens are the both-trees legs ((e) ×2 + default-uuid4).
- Merged tree: **RESULT: PASS (rc=0), 15/15.**
- ⇒ The pack IS discriminating: FAIL on base, PASS on merged.

## 6 — Mutation sanity (2 independent discriminating mutations, /tmp overlays of the merged tree)

- **Mutation A — `arm_creator_watch` turns every fire into not-armed** (early `return FireWatchArming(armed=False, …, reason="mutation-A-no-arm")` injected AFTER the docstring; verified behaviourally before the run: `armed=False`): **7 failed / 8 passed, pack RESULT: FAIL (rc=1)** — red set = pins (a), (b), (c) + call-site (a), (b), (c) + behavioural (d). Every required positive pin flips red.
- **Mutation B — `work_id` passthrough ignored** (`job_id = work_id or str(uuid4())` → `job_id = str(uuid4())`): **1 failed / 14 passed, pack RESULT: FAIL (rc=1)** — exactly `test_pin_work_id_lands_verbatim_on_task_and_jobitem` red.
- ⇒ Pins are NOT vacuous; both seams are load-bearing in the pin net. (Method note: the FIRST mutation-A attempt accidentally injected the return inside the function docstring — the pack still passed 15/15 with the "mutated" module loaded, which initially looked like a vacuity hole; it was a mutation-authoring bug, corrected and behaviour-verified before adjudication. No finding against the pins.)

## Release evidence

- Tag `v0.32.2`: annotated object `bad493e81…`, peeled `refs/tags/v0.32.2^{}` = `b8189cd79…` == the merged tip == `origin/latest` (via `git ls-remote --tags origin`) — matches the handoff exactly.
- **Stage status: PENDING** — no `/home/nea/agents-ensemble/releases/v0.32.2`, no `staged` journal event observed. Consistent with the dispatch; the handoff itself discloses the release-sequencing deviation and does NOT claim a completed stage. Reported, not counted as a test failure.

## Disclosed gaps (reported, NOT counted as pin failures — all confirmed as disclosed)

live-daemon fire→terminal→revive unobserved; PG dialect of the `add_watch` upsert unexercised (SQLite only); end-to-end scheduler dedup arm not run; 300s reconcile-sweep backstop code-read only; only `test_health_check` ran from `tests/test_api.py`.

## Flaky / error output

None observed — every run deterministic, no retries needed. The pin-(d)/id-passthrough harness noise (context7 MCP warmup degradation + seed UNIQUE-constraint warnings inside the FAKE_HOME) is documented in the handoff and confirmed warnings-only.
