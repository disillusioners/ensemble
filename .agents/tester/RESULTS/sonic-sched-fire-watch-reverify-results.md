# RESULTS — sonic-tester RE-VERIFY (final, delta-scoped): sched-fire-watch F1/F2

**Date:** 2026-12-01 · **Tester:** sonic-tester (behavioral verification; no edits, no git writes, no live DB writes, no promote)
**Tip tree:** `/home/nea/ensemble-src-wt-sched-fire-watch` @ **`7f165db8e`** — VERIFIED `== origin/latest == v0.32.3^{}` (`git rev-parse`), == the tree the dispatch named, so the fallback gate worktree was NOT used.
**Delta base:** `b8189cd79` (v0.32.2) · **Base-red attribution tree:** `/home/nea/ensemble-src-wt-sfw-base` @ `471d1c078` (untouched — HEAD + cleanliness re-verified after the run).
**Fence:** per-variable scrub (`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL …`; NEVER `env -u POSTGRES_*`), mktemp FAKE_HOME, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `PYTHONPATH=$PWD`, `ENSEMBLE_AUTH_ENABLED=false`, `ENSEMBLE_SELF_ENV=dev`, python = `/home/nea/ensemble-src/.venv/bin/python`. Every run bounded by `timeout` (inner) + tool timeout (outer). No `env -u POSTGRES_*` anywhere.
**Tree hygiene after the wave:** `git status --porcelain --untracked-files=all` → only this lane's own untracked RESULTS file. All mutations were applied in `/tmp` git-archive overlays; the repo tree was never modified.

## VERDICT: TEST: PASS

Every count the developer claimed reproduced exactly, except one number that is explained by a FLAKY pre-existing node (not a lane defect). The F1/F2 fix is proven: the 8 new pins bind the fix, the fix's absence is reproduced at the delta base with the PRE-FIX BUG live, and 5 independent mutations flip exactly the named pins red.

## 1 — Pins: `tests/unit/services/test_schedule_fire_watch.py` — **23 passed / 0 failed / 0 skipped (29.80 s, rc=0)** [claim: 23 = 15 old + 8 new ✓]

### The 8 NEW nodes, mapped to their concern

| # | Node | Concern | What it asserts |
|---|---|---|---|
| 1 | `TestSettleMasqueradeDropsTheWatch::test_pin_f1_a_call_site_masquerade_drops_the_row` | **F1 masquerade** (call-site) | Through the REAL `_route_via_job_queue`: a fire whose substrate reports `dedup_arm="masquerade"` leaves **NO** watch row; the fire still delivers to the target exactly once; `settle_dropped` counter +1 |
| 2 | `TestSettleMasqueradeDropsTheWatch::test_pin_f1_b_behavioural_no_job_event_reaches_the_creator` | **F1 masquerade — BEHAVIOURAL** (the leader's pin) | REAL `compensate_dedup_hit` → REAL `JobQueueService.cancel_job` over a REAL SQLite job repo: **zero** `message_queue` rows for the creator (no `[JOB_EVENT]`), creator stays **COMPLETED** (not revived), the watch row is **still present** (no claim) — then `settle_creator_watch` returns `"dropped"` and the row is gone |
| 3 | `TestSettleMasqueradeDropsTheWatch::test_pin_f1_c_default_cancel_job_still_notifies` | **notify-suppress — NEGATIVE (against over-suppression)** | Default `cancel_job` (no flag) still notifies: a `[JOB_EVENT]` IS delivered, the watching creator IS revived to RUNNING, the row IS claimed — the flag must not leak onto ordinary cancellations |
| 4 | `TestSettleMasqueradeDropsTheWatch::test_pin_f1_d_deferred_terminal_bypass_keeps_the_row` | **settle order** (DEC-18 terminal-bypass ⇒ KEPT) | `dedup_arm=None` + `result.job_id == armed id` ⇒ the row is **KEPT** (`settle_kept` +1, `settle_dropped` 0), exercised through the real `_defer_delivery` |
| 5 | `TestDeferredLaneArmsUnderTheIdentityGate::test_pin_f2_a_deferred_fire_arms_one_row_on_the_work_id` | **F2 — deferred lane arms** (re-armed mapping) | creator ≠ deferral target ⇒ **exactly ONE** row, keyed on the `work_id` the enqueue RECEIVED; terminal-event set only; the deferral target unchanged |
| 6 | `TestDeferredLaneArmsUnderTheIdentityGate::test_pin_f2_b_self_alarm_deferral_arms_nothing` | **F2 — creator == recipient via deferral ⇒ nothing** | the enqueue receives **NO** `work_id`; the watcher table stays EMPTY (D2 identity gate holds on the deferred lane) |
| 7 | `TestDeferredLaneArmsUnderTheIdentityGate::test_pin_f2_c_live_marker_coalesce_still_short_circuits` | **wake-timing / coalescing unchanged** | live marker + COALESCED ⇒ **no enqueue** ⇒ no arm ⇒ no row; outcome stays `FIRE_OUTCOME_DEFERRED_DURABLE` (branch (B) returns before the arm) |
| 8 | `TestDeferredLaneArmsUnderTheIdentityGate::test_pin_f2_d_deferred_genuine_dedup_repoints` | **F2 + settle order (genuine dedup)** | a deferred genuine dedup RE-POINTS the watch onto the authoritative id (a MOVE, not an add: exactly one row, on the authoritative id); `settle_repointed` +1 |

## 2 — Acceptance pack: `tests/packs/sched_fire_watch_acceptance.sh` — **RESULT: PASS, 23 passed in 31.73 s, rc=0** [claim: PASS, 23 ✓]
Pack fence self-checked: `daemon.__file__` resolved INSIDE the tree; node census **23 collected**, 0 errors. Registration unchanged and present in `.agents/tester/PACKS.md` (row `sched_fire_watch_acceptance`) ⇒ gate-verifiable.

## 3 — Neighbourhood

| Leg | Actual | rc | Claim |
|---|---|---|---|
| 5-file scheduler neighbourhood | **168 passed / 0 failed**, 19.19 s | 0 | 168 ✓ |
| `tests/integration/test_scheduled_tasks_e2e.py -m "integration or not integration"` | **8 passed / 0 failed**, 26.76 s | 0 | 8 ✓ |
| `tests/unit/test_scheduler_deferred_delivery_pin.py` SOLO (never in a multi-file run — standing quarantine) | **31 passed / 0 failed**, 190.27 s | 0 | 31 (~195 s) ✓ |

## 4 — `tests/job_queue/` — 0 lane-caused reds

| Leg | Actual | rc |
|---|---|---|
| TIP `7f165db8e`, FULL dir | **19 failed / 2288 passed / 38 skipped / 3 deselected**, 656.69 s | 1 |
| BASE `471d1c078`, the 10 files holding every failure | **20 failed / 189 passed / 13 skipped**, 71.25 s | 1 |

Set comparison (sorted node IDs): **tip 19 ⊆ base 20; tip-only = ∅ ⇒ 0 lane-caused reds.** The lane touched **no** `tests/job_queue/` file (`git diff --name-only 471d1c078..7f165db8e -- tests/job_queue/` = empty).

**⚠ The 19-vs-20 count delta is FLAKINESS, not a lane fix.** The single differing node is `tests/job_queue/test_job_feedback_observer.py::TestDispatchTwoTierBashCleanupDurableRows::test_tier1_sibling_owned_row_skipped`. Characterized by repeated SOLO runs at the SAME tree:

- TIP `7f165db8e`: **3 failed / 2 passed of 5** solo runs
- BASE `471d1c078`: **1 failed / 4 passed of 5** solo runs
- OLD tip `06ea33c33` (pre-F1/F2): red

⇒ a pre-existing FLAKY red that fails on BOTH trees (the dispatch's claim "20 == base 20" is the base-side number; the tip side varies 19–20 run to run). The other 19 nodes are identical base↔tip. All 20 sit in documented standing quarantine families (mirror-finalize trio, tz_matrix location trio, in_progress_guard ×2, lifecycle ×1, job_answer order-pin, feedback_observer ×2, jober_watch ×3, n8 pin, terminal-census ×2, watcher-concurrent ×2).

## 5 — `tests/test_api.py` FULL

| Leg | Actual | rc |
|---|---|---|
| TIP `7f165db8e` | **11 failed / 36 passed**, 6.77 s | 1 |
| BASE `471d1c078` | **12 failed / 35 passed**, 7.39 s | 1 |

Set comparison: **tip-only = ∅ (0 lane-caused)**; **base-only = `tests/test_api.py::test_health_check`** (base asserts `'0.32.1' == '0.32.0'`; the lane's version bump clears it) ⇒ **all 11 tip reds are pre-existing on base; the lane FIXED one pre-existing red.**

## 6 — Mutation matrix — all five reproduced (each in a fresh `/tmp` git-archive overlay of the tip; repo tree never touched)

| Mutation | Implementation | Claimed | Observed | Named pins RED | ✓ |
|---|---|---|---|---|---|
| **M-F1-drop** | `settle_creator_watch`: the masquerade `remove_watch` call replaced by `pass` (verdict + counter untouched) | 2 red | **2 failed / 21 passed**, rc=1 | `test_pin_f1_a_call_site_masquerade_drops_the_row`, `test_pin_f1_b_behavioural_no_job_event_reaches_the_creator` | ✓ |
| **M-F1-notify** | `compensate_dedup_hit`: force `cancel_kwargs["notify_watchers"] = True` | 1 red | **1 failed / 22 passed**, rc=1 | `test_pin_f1_b_behavioural_no_job_event_reaches_the_creator` | ✓ |
| **M-F2** | `scheduler._defer_delivery`: the deferred-lane `arm_creator_watch` call removed (arm ⇒ never armed) | 3 red | **3 failed / 20 passed**, rc=1 | `test_pin_f2_a_deferred_fire_arms_one_row_on_the_work_id`, `test_pin_f2_d_deferred_genuine_dedup_repoints`, `test_pin_f1_d_deferred_terminal_bypass_keeps_the_row` | ✓ |
| **M-A** | `arm_creator_watch` ⇒ always not-armed (early return injected AFTER the docstring close; behaviourally verified `armed=False`, marker confirmed NOT inside the docstring) | 12 red | **12 failed / 11 passed**, rc=1 | (a)×2, (b)×2, (c)×2, (d), f1_a, f1_b, f1_d, f2_a, f2_d | ✓ |
| **M-B** | `instance_messaging`: `job_id = work_id or str(uuid4())` ⇒ `job_id = str(uuid4())` (passthrough ignored) | 1 red | **1 failed / 22 passed**, rc=1 | `test_pin_work_id_lands_verbatim_on_task_and_jobitem` | ✓ |

All five: the pack returned `RESULT: FAIL (rc=1)`. Each mutation was verified to land in executable code (not a docstring) before adjudication — the 2026-12-01 wave-1 lesson (a mutation swallowed by a docstring made a live pack look vacuous) does not recur here.

## 7 — Delta discrimination: the 8 NEW pins vs the delta base `b8189cd79` (git-archive overlay + the NEW pin file; the pins/pack do not exist AT `b8189cd79`)

| Leg | Actual | rc |
|---|---|---|
| New-8 nodes only @ `b8189cd79` | **5 failed / 3 passed**, 15.53 s | 1 |
| FULL 23-node file @ `b8189cd79` | **5 failed / 18 passed**, 31.83 s | 1 |
| FULL 23-node file @ `7f165db8e` (tip) | **23 passed**, 29.80 s | 0 |

**RED at the delta base ⇒ GREEN at the tip ⇒ the new pins bind the F1/F2 fix.** The 5 reds are exactly the fix-specific pins: `f1_a`, `f1_b`, `f1_d`, `f2_a`, `f2_d`.

**Precision note (the dispatch expected "RED there" for all 8):** 3 of the 8 are green on BOTH trees BY CONSTRUCTION — they are "must-NOT" contracts that pre-fix code satisfies trivially: `f1_c` (the default cancel still notifies — pre-fix there is no suppression to over-apply), `f2_b` (self-alarm arms nothing — pre-fix the deferred lane armed nothing at all), `f2_c` (coalesced ⇒ no enqueue ⇒ no arm — pre-fix nothing was armed). This is the same shape as wave 1's both-trees-green `(e)` and `(a-negative)` legs: negatives cannot discriminate the fix's presence, only its over-reach.

**The pre-fix bug is reproduced LIVE at the delta base** (not inferred):
- `f1_a` failure text: `a masquerade fire must DROP the creator's watch … got [JobWatcher(… job_id='286f23a3-…', watch_events=['completed','settled','failed','cancelled','dead_letter'])]` — the phantom row survives.
- `f1_b` failure text: the delivered-message diff shows a row the creator must NOT have received — `MessageQueue(source='internal_agent:job_event:3b00efde-…:cancelled', instance_id='creator-inst-…')` — i.e. the spurious `[JOB_EVENT] cancelled` that revives the creator for a fire that never happened.

## 8 — F1 behavioural check (was the masquerade pin asserting on DELIVERED-message absence?)

**YES.** `test_pin_f1_b_behavioural_no_job_event_reaches_the_creator` is the leader's behavioural pin and is **not** a row-only check. Its three assertions are:
1. **Delivered-message ABSENCE** — `_message_rows(sfw_engine, CREATOR) == []` ("the spurious 'cancelled' [JOB_EVENT] reached the creator — the masquerade compensation must SUPPRESS the watcher notify");
2. **Creator STATUS unchanged** — still `COMPLETED` (a phantom 'cancelled' event must NOT revive it);
3. **Row still PRESENT** — the claim-first notifier never claimed it (`[r.job_id for r in rows] == [armed_id]`).
Then the settle is driven and the verdict `"dropped"` + row absence are asserted. It exercises the REAL `compensate_dedup_hit` → REAL `JobQueueService.cancel_job` over a REAL SQLite job repo (not a double), and asserts `outcome["job_cancelled"] is True` so the suppressed notify is provably the one THIS compensation would have fired pre-fix.

## Known disclosed residuals (reported; NOT counted as failures)

verdict-order assumption (repoint leg evaluated before the masquerade leg); a drop-FAILURE may still let the 300 s backstop deliver the phantom `cancelled` (untested); the ACTIVE-branch `notify_watchers=False` is unpinned; live-daemon gap; PG-dialect gap; end-to-end scheduler dedup arm not run.

## Stage

In flight — out of scope for this wave (noted, not judged).

## Flaky / error output

One flaky node characterised above (fails on BOTH trees). Everything else was deterministic across re-runs; no retries needed. The pin harness noise (context7 MCP warmup degradation + seed UNIQUE-constraint warnings inside the FAKE_HOME) is warnings-only, as documented in the handoff.
