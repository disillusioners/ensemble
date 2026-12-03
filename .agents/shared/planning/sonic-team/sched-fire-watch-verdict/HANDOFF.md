# HANDOFF — sched-fire-watch-verdict (agents-ensemble, v0.32.4, STAGED, NOT promoted)

**Commission:** v0.32.3's schedule-fire creator watch "arms but the terminal report is never delivered".
**Verdict: the report WAS delivered — the ALARM was false. This release makes the verdict truthful. Staged as v0.32.4; NO promote (the Emperor's ceremony).**
Base `0e71e66a4` (`origin/latest` at open) · Integration branch `feature/sched-fire-watch-settle-fix` · Version slot **v0.32.4** (verified free locally, on origin, and absent from `releases/` before cutting).

## Files touched across modules

**M1 — `sfw-zero-watcher-verdict`** (branch `feature/sfw-zero-watcher-verdict`; v1 `a74a907ac` + revision `9db857235`):
- `daemon/services/work_notifier.py`
- `daemon/services/job_feedback_observer.py`
- `tests/unit/services/test_zero_watcher_verdict_truthfulness.py` (NEW — 20 pins)

**M2 — `sfw-pg-out-of-tree-test`** (branch `feature/sfw-pg-out-of-tree-test` @ `3b82a39f8`):
- `tests/e2e/test_sched_fire_watch_pg_out_of_tree.py` (NEW — 4 nodes)
- `tests/packs/sched_fire_watch_pg_acceptance.sh` (NEW)
- `.agents/tester/PACKS.md` (+18, append-only)

**M3 — `sfw-verdict-observation`** (branch `feature/sfw-verdict-observation` @ `5c11f4cac`):
- `tests/packs/sched_fire_watch_verdict_observation.sh` (NEW — the real-daemon certification pack)
- `.agents/tester/PACKS.md` (+18, append-only)

**Release bump** (mechanical): `CHANGELOG.md`, `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (the `ensemble` entry only).

Merge order (`--no-ff`, first-parent): M1 v1 → M2 → `origin/latest` sync (docs-only (`4bf02c122`, 0 code paths)) → M1 revision → bump → M3 → this handoff. Full lane diff vs base: 16 files, +3864/−57.

## What changed

**The defect was a FALSE VERDICT, not a lost report.** On the live v0.32.3 daemon, three schedule fires armed the creator watch and **all three delivered** their terminal `[JOB_EVENT]`, while **both** carrier sites logged `PP1 zero-watcher terminal fire … the terminal report is NOT being delivered` for the same work (n=3 warned, n=3 delivered — *a liar, not a hole*):

| fire | armed | warned (both carriers) | report delivered |
|---|---|---|---|
| `6642780f` | 01:07:01Z | 01:14:28Z (`status=settled`) | YES — events row 93016 (`message c05a46f8`); the creator's task 54385 consumed it (completed 01:23:51Z) |
| `3cbccaeb` | 02:07:07Z | 02:36:43Z (`status=settled`) | YES — events row 93238 (`[JOB_EVENT] Job 3cbccaeb... completed ✓`) + `job_completed` row 93239 |
| `9f37a5a9` | 03:07:08Z | 03:56:48Z (`status=settled`) | YES — received by the creator and answered |

**Root cause (file:line).** A work settles through **two** terminal carriers: the `child_reports` root-completed fan-out (`daemon/services/child_reports.py:7093`, token `completed`) and the observer's JobItem finalize (`daemon/services/job_feedback_observer.py:2257` `per_kind_status_for` → mirror token `settled` for `job_type=message` + `admission_state=done` + `terminal_reason=completed`). The **first** carrier finds the armed row, CAS-claims it (`daemon/services/work_notifier.py:955` → `claim_watchers_for_job_for_instances`, `DELETE … RETURNING`) and delivers — exactly once, by design. The **second** carrier then finds **zero** watchers and raised the PP1 WARN at `daemon/services/work_notifier.py:559-576`, with its twin at `daemon/services/job_feedback_observer.py:2307`. The WARN asserts what it cannot know: the row was consumed *because the report was delivered*.

**The fix (observability only).**
1. **The rail — a partial delivery is NOT a delivery.** `_WorkDeliveryLedger` records the watcher rows the CAS claim returned (**CLAIMED**) vs the watchers whose `enqueue_message` actually succeeded (**DELIVERED**); "delivered" means `claimed ⊆ delivered`. Any claimed-but-undelivered watcher keeps the work NOT delivered: the genuine WARN fires at the next terminal carrier naming `undelivered_watchers=N`. A compensated/failed enqueue never marks a watcher delivered; a non-terminal fan-out marks nothing; bounded twice (1024 work ids oldest-evicted, 256 watcher ids per work) and an **overflowed ledger is treated as NOT delivered** (conservative).
2. **Single witness — one verdict, two agreeing sites.** The notifier owns the verdict and records it per work (`"warned"` / `"duplicate"`); the observer twin consults it and emits **nothing** when the notifier already spoke ⇒ a genuinely undelivered work warns **exactly once** across both sites. The twin's WARN survives only as the **fallback** for a `notify_watchers` that returned 0 **without** a verdict (e.g. the missing-dependency early return), sharing the same once-per-work_id dedupe slot.
3. **A delivered work logs a distinct record** — `duplicate terminal carrier after delivery: work_id=… status=…`.

**Unchanged by design:** the claim CAS, the notify loop, the enqueue, the arm/settle path, the fail-open; the deferral/coalescing lane (v0.27.3); the wake timing (wi-e7947658); the wake-the-caller binding (v0.26.2); the fire path; and the schedule-fire arm itself.

## What is UNTESTED

- **No live-daemon run of the new build.** v0.32.4 is **not promoted**; the live daemon is still v0.32.3 and will keep emitting the false verdict until the Emperor's ceremony. The observation below was made on a **real daemon built from the merged tree** (mock LLM, dev/scratch PG, boot sweep pinned 0), never on the live daemon.
- **The observer twin is pinned through the extracted helper**, not through a full `_finalize_job` stack.
- **The partial-delivery rail is unit-pinned, not daemon-observed** — no daemon scenario produced a compensated enqueue; its proof is pin (f).
- **`status=failed` on the daemon** is not producible (the jobs API 404s an unknown agent); Leg C of the developer's ad-hoc run drives the **real** `notify_work_watchers(status="failed")` + the real twin helper directly (shared path, real code, no watcher rows) — exactly one WARN naming `status=failed`.
- **No `uv sync`** (network-fenced; `uv.lock` edited for the `ensemble` entry only, one line).
- **No concurrent/racing-arm case** over PG (single-writer upsert).
- **The sibling `PP1 zero-claimed terminal fire` branch** can still call a CAS loss a gap when a concurrent winner delivered — same false-verdict class, narrower race; **out of scope, unfixed**.
- **`tests/job_queue/` carries 19 pre-existing base reds** (node-for-node identical on base and tip). Two of them are the `add_watch` tests whose assertions hard-code the **pre-`settled`** default event list — stale expectation fixtures, not a defect in `add_watch`; M2's PG pins assert the current contract on real PG.
- **The `tests/e2e/` collection aborts** on the pre-existing `test_context_injection_hybrid.py` node (not lane-caused).
- **The certification pack has not run against the frozen production binary** (source-tree uvicorn only), and it boots its own scratch-DB daemon (flock; refuses rather than sharing `ensemble_dev`).

## Known risks

- **BLAST RADIUS — the fixed verdict is house-wide, not the fire path.** The fix is in the shared settle path (`notify_work_watchers` + the observer twin), fed by **every** terminal carrier of **every** work. Live-measured 00:00–04:00Z: **152 PP1 lines across 73 distinct work_ids** (86 from the observer twin). Only **~3** were armed schedule-fire watches; the rest are works with **no watch row**, where a loud warning is correct behaviour. **The fix does not silence them**: the verdict is suppressed only when the ledger proves an actual delivery. Verified read-only: the three `status=failed` work_ids (`709a1e0b`, `c931dac9`, `e28200c4`) had **no** delivered `[JOB_EVENT]` and **no** watcher rows → their WARNs were genuine and **stay loud**. **Failure visibility is not reduced.**
- **The outstanding-gap WARN fires at the START of the next terminal carrier**; it names the count and the dedupe caps it at one per work_id.
- **The verdict ledger is work_id-scoped**: a stale verdict silences the twin for that work (single-witness by design; the notifier's own path is unaffected).
- **Process-local**: a daemon restart forgets the ledger and the honest "no evidence of a delivery" posture resumes (conservative).
- **The promote ceremony runs ZERO test suites** (measured: no pytest references across `promote.sh`/`stage.sh`/`lib.sh`/`restart.sh`/`rollback.sh`/`status.sh`/`adopt-unit.sh`/`launcher.sh`/`deploy.sh`; the three "test" hits are comments). **This lane's gates are the only pre-ship verification that will see this fix.**
- **One order-dependent flake observed** in `tests/job_queue/` (`test_job_feedback_observer.py::TestDispatchTwoTierBashCleanupDurableRows::test_tier1_sibling_owned_row_skipped`): full-dir run #1 = 20 reds (base 19 + this node), run #2 = 19 reds, node-for-node identical to base; the node **passes solo on both trees** and **fails on the BASE** in a per-file run ⇒ pre-existing, ambient-state dependent, not lane-caused.
- **ADJACENT, NOT FIXED (scope call).** `job_recovery_service.reconcile_drift_states` only **logs** the P1 drift (live 02:13:36Z: `task 54475 PENDING > 300s, JobItem 3cbccaeb… active, instance running`; that fire's instance turn ran 02:07:07→02:36:42Z, 29 min for a two-sample protocol under fleet load). Repairing it would change *when/how* a drift state is repaired — the frozen class (v0.27.3, wi-e7947658, v0.26.2). Needs its own commission.
- **Pre-existing red gate at base:** `test_engine_diff_audit` Leg E (the diff already carries 134 daemon paths vs the ownership map).
- **CORRECTION (additive, 2026-12-02) — read-only (`matching_readonly`) rows ARE recorded in the ledger; they are only never CLAIMED.** The ledger description above can be read as "read-only rows are not recorded at all" — that is WRONG: on a successful **TERMINAL** enqueue, `work_notifier.py:1510-1511` records **every** row of the notify list — CAS winners AND `matching_readonly` — in the ledger's `delivered` set (`work_notifier.py:1368` builds that list; the notify loop is `:1422`). What a read-only row is never in is **`claimed`**: only the CAS winners are (the read-only bucket bypasses the CAS entirely — `work_notifier.py:1248-1254`), and `was_work_delivered` (`work_notifier.py:390`) returns False when `claimed` is empty ⇒ **a read-only-ONLY delivery is never recognised as "delivered"**, so the verdict sites keep their honest "no evidence of a delivery" posture. **That is NOT a lost report**: the read-only row **SURVIVES by design** (it is not consumed by the CAS — its still-pending `mission_terminal` subscription keeps the row alive for the mission-finalize carrier, `work_notifier.py:1250-1252`), so the residual is a **narrow multi-kind/mission** case (a multi-kind row whose read-only bucket delivered while the claimable bucket did not), not a dropped delivery. Tracked by the NEW lane that owns the PP1 rail (branch `feature/sfw-pp1-rail-fix`, release slot **v0.32.9**) — see that lane's handoff under `.agents/shared/planning/sonic-team/`.

## How to verify

Hermetic fence (per-variable scrub — `env -u POSTGRES_*` is a SILENT NO-OP; `mktemp` FAKE_HOME; boot sweep pinned). Worktree has no `.venv`: use the canonical venv and assert `daemon.__file__` is under the tree under test.

```bash
V=/home/nea/ensemble-src/.venv/bin/python
FENCE="env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev ENSEMBLE_AUTH_ENABLED=false ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 HOME=$(mktemp -d) PYTHONPATH=$PWD"
$FENCE timeout 600 $V -m pytest tests/unit/services/test_zero_watcher_verdict_truthfulness.py -q    # 20 passed
$FENCE timeout 600 $V -m pytest tests/unit/services/test_log_noise_demotions.py tests/job_queue/test_report_delivery_bug_family_pins.py -q   # 34 passed
$FENCE timeout 600 $V -m pytest tests/unit/services/test_schedule_fire_watch.py -q                 # 23 passed
$FENCE PYTHON_BIN=$V timeout 400 bash tests/packs/sched_fire_watch_acceptance.sh                    # RESULT: PASS
$FENCE PYTHON_BIN=$V timeout 500 bash tests/packs/sched_fire_watch_pg_acceptance.sh                # RESULT: PASS (real PG, 4 nodes)
$FENCE PYTHON_BIN=$V timeout 560 bash tests/packs/sched_fire_watch_verdict_observation.sh          # RESULT: PASS (real daemon, 14 checks) <-- THE OBSERVATION
$FENCE timeout 900 $V -m pytest tests/unit/services/test_schedule_fire_notify.py tests/test_scheduler_adapter.py tests/test_scheduler_instance_mode.py tests/unit/sources/test_scheduler_stamp_key.py tests/test_message_job_bridge.py -q   # 168 passed
$FENCE timeout 600 $V -m pytest tests/integration/test_scheduled_tasks_e2e.py -q -m "integration or not integration"   # 8 passed
$FENCE timeout 600 $V -m pytest tests/unit/test_scheduler_deferred_delivery_pin.py -q              # 31 passed (SINGLE FILE ONLY)
$FENCE timeout 1800 $V -m pytest tests/job_queue/ -q --tb=line -rf                                # 19 pre-existing reds == base (run under proc)
```
**Declared gate evidence (this lane, merged tree `55ca84073`/bump `9066bcc56`):** pins 20/20 · PP1 contract 34/34 · v0.32.3 pins 23/23 · v0.32.3 pack PASS · PG pack PASS (4/4) · **certification pack PASS=14 FAIL=0 rc=0** · neighbourhood 168 · scheduled-tasks e2e 8 · `tests/test_api.py` 11F/36P **identical to base** · `tests/job_queue/` run #2 19F/2288P **identical to base** (run #1 20F = base+1 order-dependent flake).

**The end-to-end observation (M3 pack, revised tree, daemon log as witness):**
- **LEG A — delivered work (watch row for an out-of-tree creator):** ZERO `PP1 zero-watcher` lines; the strict `[watch-deliver]` record shows `[JOB_EVENT] Job 0260bab2... completed ✓` delivered to creator `ad1403c0`; enqueue succeeded (no S15 compensation).
- **LEG B — genuinely unwatched work:** **EXACTLY ONE** `PP1 zero-watcher` line (the observer-outbox twin silent — the two sites AGREE), carrying the new `undelivered_watchers=0` field.
- The SAME pack is **RED-by-design on the pre-revision tree** (LEG B = two lines, 3/3 runs) and **GREEN after the revision** — the assertion has teeth.
- **LATENCY, quoted beside the verdict:** on the dev daemon the verdict lands ~1 s after the settle (Leg A event→settle +2.7 s, settle→verdict +1.0 s; Leg B event→settle +2.5 s, verdict +2.5 s). On the **live** daemon the ~50-minute figure is the **EVENT's** latency, not the verdict's: the 03:07 fire's instance took **49m37s** to take two samples 65 s apart (first reading 03:55:30Z), so "the verdict is true whenever it arrives" and "it arrives about as late as the event" are two separate claims.

**Live re-verification recipe (read-only, NO live DB writes).** Next hourly fire at **:07** (`disk-threshold-maintenance-90`). After the Emperor promotes v0.32.4, the fire must show **NO** `PP1 zero-watcher` line for its work id, and the second carrier must read `duplicate terminal carrier after delivery`. A genuinely unwatched work must still show **exactly one** PP1 line.
```bash
J=$(journalctl -u ensemble-main.service --since "-70 min" --no-pager | grep -oP "armed watch job=\K[0-9a-f]{8}" | tail -1)
journalctl -u ensemble-main.service --since "-70 min" --no-pager | grep "$J" | grep -E "PP1 zero-watcher|duplicate terminal carrier|JOB_EVENT"
```
**Recovery of a delivered result (read-only).** YES — the payload is durable in the `events` table: `kind='job_completed'` on the **job's** instance (`data->>'result_summary'`) and `kind='message_received'` on the **creator's** instance (`data->>'content'` beginning `[JOB_EVENT] Job …`). Verified read-only: rows 93016/93017 (`6642780f`) and 93238/93239 (`3cbccaeb`). A re-fire from those rows is possible but is **not** auto-compensated by this release (duplicate-delivery risk) — an operator decision.

## Bash-raises used

none — every foreground command stayed inside the default 600 s budget; the long `tests/job_queue/` tip-vs-base sweeps (~11–13 min each) ran as `proc` background processes, never as blocking bash calls.

## Complexity self-assessment

**medium.** Assessed medium at plan-open and proceeded (no handover). The expensive part was the investigation (live journal + read-only PG forensics, which refuted all four briefed hypotheses); the code change is observability-only across two files; the test work is three new files plus a real-daemon pack; there is no schema change, no new service wiring, and no delivery-semantics change. The mid-lane correction (per-watcher criterion + single-witness) was a **brief-level** defect owned by the front door, applied via one revision bounce (plus one fresh re-dispatch of a revive-wedged coder). The one genuinely heavy element was the **real-daemon certification** — booting a dev daemon from the merged tree and driving the delivered/unwatched/failed legs against it, with the daemon's own log as the witness.
