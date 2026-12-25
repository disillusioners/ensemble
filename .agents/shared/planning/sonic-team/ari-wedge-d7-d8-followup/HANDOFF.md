# HANDOFF — sonic-team `ari-wedge-d7-d8-followup` — v0.32.144 (stage-only, NO promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/ari-wedge-d7-d8-followup/HANDOFF.md
BASE         = 3e626ed7a3e5fc6197bf07be057583188e2370e0  (= origin/latest at dispatch; tag v0.32.143 + 1 HANDOFF doc commit)
BRANCH       = fix/ari-wedge-d7-d8-followup
TIP          = 2c77618842ebe6c1ec98ae0cbfba8cbacb343525
DIFF RANGE   = 3e626ed7a..2c7761884  — 33 files changed, +5028 / -376
VERSION      = 0.32.144 (daemon/__init__.py, pyproject.toml, uv.lock, tests/test_api.py pin — all four agree)

## Recovery provenance

- The predecessor (sonic-developer 76dd508a) planned the commission, ran the ONE explore, dispatched the coders and got every module committed and clean — then was TERMINATED at 07:32:54Z after a question-pause cleared deliberately at 07:31:36Z and never answered. NOTHING was merged.
- This handoff's author (sonic-developer ac344b87) took over from DISK/GIT TRUTH at 10:32Z. The predecessor's in-context knowledge and its module reports are GONE; every claim below is reconstructed from `git log`/`git diff` on the committed branches and from measured test runs — never from memory.
- The question that was never answered is UNKNOWN and is NOT reconstructed here. It did not block the merge: every module branch was committed, clean and ahead of base, so the integration needed no answer to proceed.
- Slots 1-6 were the predecessor's modules (already committed). Slots 7, 8, 9 and 10 were dispatched by THIS author after the operator's 2026-12-25 scope amendment (the D8 notice-status guard, the system-wide `enqueue_message_job` audit and the D7 seeded-scenario pack coverage).
- Scope amendment absorbed mid-lane: the release HOLD was in force while the amendment was integrated; nothing was pushed, tagged or staged before the amendment's scope was in the tree.

## Files touched across modules

Per-slot file lists, read from git (`git diff --name-only <slot-base>..<slot-tip>`):

- slot 1 `sonic/ari-d7-head-of-line` — daemon/repositories/job_queue/repository.py, daemon/services/job_processor.py, tests/job_queue/test_d7_head_of_line.py (new), tests/job_queue/test_d7_paused_slot_accounting.py (new), tests/job_queue/test_job_processor.py
- slot 2 `sonic/ari-d8-undispatchable` — daemon/services/child_reports.py, tests/unit/services/test_child_reports_undispatchable_pending.py (new)
- slot 3 `sonic/ari-d8-reeval-lane` — daemon/services/report_delivery_recovery.py, tests/unit/services/test_report_delivery_recovery_idle_undispatchable_lane.py (new), tests/unit/test_mission_reconciliation_sweep.py, tests/unit/test_report_delivery_recovery_service.py
- slot 4 `sonic/ari-d8-owner-tap-gate` — daemon/services/disk_watchdog/owner_tap.py, tests/unit/services/disk_watchdog/test_owner_tap_golden.py, tests/unit/services/disk_watchdog/test_owner_tap_mid_cycle.py (new)
- slot 5 `sonic/ari-d7d8-pack` — .agents/tester/PACKS.md, test/packs/ari_wedge_d7_d8_regression_unit_test.sh (new)
- slot 6 `sonic/ari-d7d8-release-bump` — CHANGELOG.md, daemon/__init__.py, pyproject.toml, tests/test_api.py, uv.lock
- slot 7 `sonic/ari-d8-notice-status-guard` — daemon/services/disk_watchdog/owner_tap.py, tests/unit/services/disk_watchdog/test_owner_tap_instance_busy.py (new), tests/unit/services/disk_watchdog/test_owner_tap_mid_cycle.py
- slot 8 `sonic/ari-d8-notice-guard-others` — daemon/services/disk_watchdog/alerts.py, daemon/services/schedule_fire_notify.py, tests/unit/services/disk_watchdog/test_alerts_watcher_instance_busy.py (new), tests/unit/services/test_schedule_fire_notify.py, tests/unit/services/test_schedule_fire_notify_instance_busy.py (new), tests/unit/test_scheduler_deferred_delivery_pin.py
- slot 9 `sonic/ari-d7d8-pack-v2` — .agents/tester/PACKS.md, CHANGELOG.md, test/packs/ari_wedge_d7_d8_regression_unit_test.sh, tests/job_queue/test_d7_stale_owner_tap_head.py (new)
- slot 10 `sonic/ari-d8-owner-tap-repin` — tests/unit/services/disk_watchdog/test_owner_tap.py, test_owner_tap_golden.py, test_owner_tap_nonblocking.py, test_owner_tap_attribution_legs.py, test_deleted_open.py

All TEN module branches were merged with `git merge --no-ff` into `fix/ari-wedge-d7-d8-followup` in slot order 1,2,3,4,5,6,7,8,9,10 (the repin slot 10 merges immediately after slot 7, its base). ZERO CONFLICTS in all ten merges — no conflict resolution was needed or performed.

## What changed

**D7 — per-queue head-of-line blocking (slot 1).** `JobProcessor._process_next_job` no longer re-picks the same blocked head every tick: the per-queue candidate scan ADVANCES past a job whose target instance is PAUSED (or whose `start_job` cannot start it) and examines the next candidate, bounded at 32 scanned heads per tick with per-tick instance-status caching. The blocked head stays PENDING and is never terminal-written; FIFO is preserved (the paused instance's job still runs first when it resumes). A paused-TASK job no longer consumes its queue's `concurrency_limit` slot. This is the fix for the operator's incident: queue `bd075f0b` was shared, its head was stale `system:disk_watchdog_owner_tap` jobs targeting PAUSED instances, and a job behind them starved ~2h45m. D7-A/D7-B are pinned by `tests/job_queue/test_d7_head_of_line.py`, `test_d7_paused_slot_accounting.py` and the seeded-scenario `test_d7_stale_owner_tap_head.py`.

**D8-A — the completion guard must not count an UNDISPATCHABLE pending task (slot 2).** `child_reports._count_actionable_pending_tasks` gained one more conjunct (P-C-UNDISPATCHABLE, unconditional at BOTH the ROOT and NON-ROOT call sites): a PENDING task whose linked non-deleted JobItem is still `queued` AND whose age exceeds the named grace bound `P_C_DISPATCH_GRACE_SECONDS` (bound to the repo's own `DEFAULT_MIN_PENDING_AGE_SECONDS`) is not pending work. The claim-side gate is DELIBERATELY NOT relaxed — `daemon/repositories/task/repository.py` is BYTE-IDENTICAL between base and tip (verified by `git diff --name-only 3e626ed7a..2c7761884 -- daemon/repositories/task/repository.py` → empty), so the D3 no-double-drive belt stays load-bearing.

**D8-A trigger — the idle-undispatchable re-evaluation lane (slot 3).** `ReportDeliveryRecoveryService` gained lane 8 (`idle_undispatchable`): it scans (read-only, batch-capped) for instances that are RUNNING with a parent, own NO running task, and own an AGED PENDING task whose linked JobItem is still queued, then re-enters `manager._process_child_completion_and_notify_parent` on the manager's own event loop. It NEVER writes a terminal state. Every guard degrades to ZERO candidates, logged once.

**D8-B — the owner-tap mid-cycle gate (slot 4).** `_owner_is_mid_cycle` detects an owner with a running task or an admission-active JobItem backed by a running/paused task; mid-cycle ⇒ the notice is DEFERRED, never dropped, and never written to the 6 h notice ledger.

**D8-C — the instance-status guard, the operator's amended root cause (slots 7, 8).** A system-originated notice must NOT mint a durable Task on a busy target instance. Four sites are now guarded: the owner-tap notice and the deleted-but-open holder notice (`daemon/services/disk_watchdog/owner_tap.py`), the disk-watchdog watcher fan-out (`daemon/services/disk_watchdog/alerts.py`), and the schedule-fire notice (`daemon/services/schedule_fire_notify.py`). The guard is keyed on the TARGET INSTANCE'S STATUS (`running`, `waiting_children`), INDEPENDENT of task rows — it fires in the trap state the task-based predicate cannot see (instance RUNNING, its real turn already COMPLETED, an own-queue task PENDING with its JobItem `queued`). A guarded site DEFERS, never drops: the notice is not enqueued, the notice ledger is not consumed, and the finding is re-derived on the next tick. The operator's exact key `skipped_reason="instance-busy"` is recorded. Every status read is FAIL-OPEN (a read error delivers the notice — an operator-safety signal is never silenced).

**Regression pack (slots 5, 9).** New registered pack `test/packs/ari_wedge_d7_d8_regression_unit_test.sh` with its PACKS.md row; extended to NINE registered targets (the five original D7/D8 suites plus the three notice-status suites and the D7 seeded-scenario suite). The pack carries its own fences (per-variable env scrub — never `env -u POSTGRES_*`, which is a silent no-op; the import guard; `ENSEMBLE_SELF_ENV=dev`; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; `ENSEMBLE_RAM_GUARD=0`; the pytest scratch root OUTSIDE the worktree; `-p no:cacheprovider`; `--ignore=tests/packs`; the vacuous-verdict guard; the timeout guard).

**Release bump (slot 6).** v0.32.143 → v0.32.144 at the four version sites, with the CHANGELOG entry amended by slot 9.

## What is UNTESTED

- LIVE / POSTGRES: unexercised. No live DB write, no daemon boot, no network, no systemctl, no live daemon restart was performed by this lane — by design (stage-only, no promote). The postgres-marked tests are deselected by the repo's own addopts, so no run in this handoff reached a database.
- The re-delivery of a DEFERRED notice on a later tick is asserted via in-memory re-emission and a real-repository read shape — NOT against the live scheduler recurrence.
- The real-daemon end-to-end notice minting on a running instance is covered by UNIT fakes only.
- The deleted-open path's `deferred_instance_busy` counter is not exposed on a scan result (there is no scan result for that path) — the deferral itself is asserted.
- `daemon/services/schedule_fire_notify.py` reads the creator row twice (guard read, then the DEC-1 pre-check): one extra read per schedule fire (a rare path). Not measured under load.
- The messaging-layer default-deny invariant (see Known risks / Named follow-ups) is NOT implemented and therefore NOT tested.
- The reclaim move-within-same-FS amplifier defect is NOT fixed and NOT tested — it is OUT OF SCOPE by explicit operator instruction.
- `tests/unit/test_supersession_fence.py::TestP8iiShadowTerminalSetCensus::test_no_unregistered_shadow_copy_exists` remains RED — inherited, see Known risks.
- `tests/unit/test_mission_reconciliation_sweep.py::TestTheLaneWiring::test_the_stop_event_is_honored_mid_batch` remains RED — inherited, see Known risks.

## Known risks

1. **The reclaim move-within-same-FS amplifier (TOP-PRIORITY FOLLOW-UP — DO NOT FIX IN THIS ROUND).** The watchdog's reclaim lanes MOVE files into `/home/nea/reclaim-archive` on the SAME filesystem; a move within one filesystem frees ZERO bytes, so the cap leg's sustained-breach verdict never cleared, the owner-tap notices never stopped, the backstop kept spawning ari, and the D8 trap kept re-arming. THAT is the amplifier. It is OUT OF SCOPE for this round (the operator is disabling the watchdog pending a restart) and was NOT touched here. **If the watchdog is re-enabled without that fix, the notice storm returns and re-arms D8.**
2. **Two inherited REDs, proven inherited, not introduced here.** `test_supersession_fence.py::…::test_no_unregistered_shadow_copy_exists` — MEASURED identical at base and tip: 70 discovered sites, exactly 2 unclaimed (`daemon/repositories/room/models.py:258`, `daemon/services/disk_watchdog/owner_tap.py:93`), both files byte-identical base→tip ⇒ this release added ZERO new shadow copies. `test_mission_reconciliation_sweep.py::…::test_the_stop_event_is_honored_mid_batch` — fails at base too. The prior release's LEG-2 expectation ("277 passed, 1 failed — the pre-existing census debt") is REPRODUCED EXACTLY at this tip.
3. **The chat arm and the FE router share one predicate; the shared gap is NOT closed here.** `daemon/sources/registry.py:1781` (chat intake arm) and `daemon/routers/messages.py:795` (FE router) BOTH gate the Task-free RAM-injection lane on `current_status in INJECTION_ELIGIBLE_STATUSES AND manager.has_live_graph_task(instance_id)` — a TURN-IN-FLIGHT predicate, not an instance-status predicate. In the trap state (RUNNING + the turn already completed) both fall through to the durable enqueue and DO mint a Task. The chat arm is CONFORMANT with the FE router, which is the operator's own designated reference, so no divergent per-site patch was applied; the shared predicate is the NAMED FOLLOW-UP below. The D8 completion-guard fix (slot 2) already stops the PIN (an undispatchable pending task no longer defers completion); the residual harm is a DELAYED message, not a wedged tree.
4. **The busy status set is DUPLICATED in three files** (`owner_tap.py`, `alerts.py`, `schedule_fire_notify.py`). `daemon/constants.py` is SHA256-sealed, so it could not be hoisted into the shared constants in this release. A future single-home hoist is a follow-up. The set carries no terminal members, so it does not trip the supersession census.
5. **Slot 7 added 11 "compatibility aliases"** (`BUSY_STATUSES`, `BUSY_INSTANCE_STATUSES`, `OWNER_BUSY_STATUSES`, `_owner_is_busy`, `_instance_is_busy`, `_owner_busy`, `_is_instance_busy`, `_owner_status`, `_get_instance_status`, `_instance_status`, `_read_instance_status`) that no caller uses. MEASURED: each appears exactly once in the module and none collides with an existing symbol anywhere in `daemon/` ⇒ dead but harmless. Cosmetic follow-up.
6. **Semantic shift on the owner-tap delivery path.** Under the new guard a notice is delivered only to a NON-BUSY, non-terminal owner. FIVE pre-existing test files encoded the OLD contract (their delivery fixtures modelled the owner as `running`) and were re-pinned to `idle` by slot 10 — FIXTURES ONLY, with zero assertions deleted, skipped, xfailed or loosened (MEASURED: `git diff` of slot 10 contains 0 removed `assert`/`def test_` lines; `daemon/` byte-identical). A mutation proof (forcing every owner busy at runtime) turned all 16 re-pinned tests RED, so the delivery coverage is live, not vacuous. The golden snapshot was re-derived with `PYTHONPATH` pinned to the repin worktree after printing `daemon.__file__` to prove the canonical venv's editable `.pth` (which points at a FOREIGN worktree) was bypassed; the golden payload delta is exactly one new key, `result.deferred_instance_busy = 0`.
7. **Slot 8 adjusted two pre-existing test files outside its declared FILES** (`tests/unit/services/test_schedule_fire_notify.py`, `tests/unit/test_scheduler_deferred_delivery_pin.py`) because the operator's directive reverses their encoded contract. Disjoint from every other module's files ⇒ no merge conflict; the changes were reviewed and are minimal.
8. **D7's scan bound is 32 blocked heads per tick.** A queue whose head is blocked by MORE than 32 consecutive unstartable jobs will not reach a startable job in that tick. The operator's incident had 3 blocked heads (well inside the bound).
9. **No `--f2-verified-closed` attestation was produced and none is implied.** F2 is open by design.
10. **Stage-only.** The release was NOT promoted; the live daemon still carries D6/D7/D8 (it is v0.32.142). Nothing in this release is live until the operator runs the promote ceremony.

## How to verify

Run from the integration worktree `/home/nea/ensemble-src-wt-ari-wedge-d7d8` (or any checkout at `2c7761884`). ALWAYS use the WORKTREE's own `.venv` and pin the env; NEVER a bare full-suite pytest.

    cd /home/nea/ensemble-src-wt-ari-wedge-d7d8
    PYTHONPATH=$PWD .venv/bin/python -c "import daemon; print(daemon.__file__)"   # import guard: must print THIS tree
    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_d7_d8_regression_unit_test.sh
    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_hotfix_regression_unit_test.sh

MEASURED AT THIS TIP (`2c7761884`):

| Leg | Command | Measured |
|---|---|---|
| New pack (9 targets) | `ari_wedge_d7_d8_regression_unit_test.sh` | **`RESULT: PASS` — 62 passed** (17.61 s) |
| Hotfix pack (no-double-drive belt) | `ari_wedge_hotfix_regression_unit_test.sh` | **`RESULT: PASS` — 78 passed** (33.93 s) |
| Blast radius (37 files) | explicit paths, `--ignore=tests/packs` | **2 failed, 679 passed, 457 warnings** (580.88 s) — the 2 are the inherited pair below |
| LEG-2 subset (14 files, the prior release's gate) | explicit paths | **1 failed, 277 passed** (194.98 s) — EXACTLY the prior release's expectation ("277 passed, 1 failed — the pre-existing census debt") |
| `tests/test_api.py` by-ID | explicit path | **11 failed** at tip and **11 failed** at base — IDENTICAL failure-ID SETS (zero delta; the only diff in that file is the one version-pin line) |
| Mutation evidence | the 5 new D7/D8 suites + the 4 new guard suites run against a scratch checkout of base `3e626ed7a` | **23 RED at base** (every new D7-A/D7-B/D8-A/D8-A-trigger/D8-B/guard assertion fails without the fix) and GREEN at tip |
| Re-pin control | base's `tests/job_queue/test_job_processor.py` against tip code | **33 passed** — the D7 re-pin is a SEMANTIC CLARIFICATION of the advance behaviour, not a repair of a broken pin; no inherited pin was broken |
| D3 belt | `git diff --name-only 3e626ed7a..2c7761884 -- daemon/repositories/task/repository.py` | **EMPTY — byte-identical** |
| Census delta | the shadow-copy sweep, at base and at tip | **70 sites / 2 unclaimed at BOTH** — zero new shadow copies |
| Version agreement | `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py` | all four read **0.32.144** |

The 2 inherited reds (identical at base and tip): `tests/unit/test_supersession_fence.py::TestP8iiShadowTerminalSetCensus::test_no_unregistered_shadow_copy_exists` and `tests/unit/test_mission_reconciliation_sweep.py::TestTheLaneWiring::test_the_stop_event_is_honored_mid_batch`.

## Bash-raises used

NONE. The frozen `[sonic-bash-rule-v1]` default (<=600 s per command) was never exceeded: every long measurement (the 581 s blast, the 580 s final blast, the 143 s base comparison, the 194 s LEG-2 subset, the FE build and the PyInstaller stage) was dispatched to `proc_run` as a background process with an explicit timeout, never as a blocking bash call. The one long `git worktree add` (three ~19k-file checkouts) was a single foreground command well inside the cap. The stage's FE-build and PyInstaller raises are recorded in the release report, not here.

## Complexity self-assessment

**Verdict: `medium`** — and it was NOT softened.

Re-assessment after the scope amendment: the commission decomposes into TEN modules with DISJOINT file sets (the only shared files are the two the same owner re-pinned), each a single-file or two-file change that fits one sonic-coder one-shot turn, and each verified by a named, independently-scoped suite. The high-risk item the operator flagged — the shared messaging-layer default-deny invariant — was explicitly scoped OUT by the operator's own text ("If you judge it unsafe for this release, implement the per-site fixes and RECORD the invariant as a NAMED follow-up"), and the per-site fixes are the four genuinely defective sites. That is a MEDIUM decomposition, not a high one.

The release was NOT paused for a handover suggestion: the escalation had already been resolved by the leader and the operator (the amendment gave the fix shapes, the named reference implementations, the reference sites and the exact acceptance assertion), so a further pause would have re-litigated a decision already made.

Original phase-2 verdict at dispatch (pre-amendment): `medium` — the six committed modules merged with zero conflicts and no resolution needed.

## Per-site audit — every `enqueue_message_job` call site at base 3e626ed7a

All line numbers are the ones VERIFIED AT BASE `3e626ed7a` (the operator's numbers are from the live v0.32.142 tree and drift: the operator's owner_tap `:1096`/`:1237` are base `:1150`/`:1306`, and the operator's `tools/job_queue.py:2404` is base `:2742`). Sites were pinned by FUNCTION, not by a bare line number.

| # | Site (verified at base) | Source | Predicate found | Verdict | Fix |
|---|---|---|---|---|---|
| 1 | `daemon/services/disk_watchdog/owner_tap.py:1150` — owner-tap notice | `system:disk_watchdog_owner_tap` | owner-dead + 6 h rate-limit only; NO instance-status check | **DEFECTIVE** | slot 7 |
| 2 | `daemon/services/disk_watchdog/owner_tap.py:1306` — deleted-but-open holder notice | `system:disk_watchdog_owner_tap` | same | **DEFECTIVE** | slot 7 |
| 3 | `daemon/services/disk_watchdog/alerts.py:471` — watcher fan-out (`_notify_watchers` → `_enqueue_message`) | `disk_watchdog` | NONE — "active watcher" is the REGISTRATION, not the instance status | **DEFECTIVE** | slot 8 |
| 4 | `daemon/services/schedule_fire_notify.py:154` — schedule-fire notice | `system:schedule_fire_notify` | DEC-1 creator pre-check: drops on `TERMINAL_INSTANCE_STATUSES` + creator-absent only; NO running/waiting_children leg | **DEFECTIVE** | slot 8 |
| 5 | `daemon/routers/messages.py:795` — FE router | `api` | routing table at :615-617: RUNNING → RAM injection (Task-free) ONLY when `current_status in INJECTION_ELIGIBLE_STATUSES AND manager.has_live_graph_task(...)`; a graphless RUNNING target falls through to :795 and DOES mint a Task (the documented DEFECT-A fallback) | **GUARDED for the live-graph case; DEFECTIVE-SHAPE for the graphless-RUNNING case** | not fixed — shared predicate, named follow-up |
| 6 | `daemon/sources/registry.py:1781` — CHAT intake arm (highest volume) | chat (user content) | :1608-1611 — the SAME predicate as #5 (`INJECTION_ELIGIBLE_STATUSES AND has_live_graph_task`): a TURN-IN-FLIGHT test, NOT an instance-status test. It does NOT cover the trap state, so a chat message there DOES mint a durable Task | **CONFORMANT with the operator's designated reference (#5)**; residual gap is SHARED with that reference | not fixed — named follow-up |
| 7 | `daemon/sources/adapters/scheduler.py:2710` | `scheduler` | `_is_instance_active()` (:1498) — running/waiting ⇒ skip. CAVEAT: it returns False unless the mode is `REUSE_INSTANCE`, so the other modes carry no status guard | **GUARDED (reuse_instance mode)** — caveat recorded | not fixed |
| 8 | `daemon/sources/adapters/scheduler.py:3666` | `scheduler` | the same guard + the creator/recipient identity gate | **GUARDED (same caveat)** | not fixed |
| 9 | `daemon/services/husk_recovery.py:1732` | `internal_agent:husk-recovery` | deep lane candidate gating (class 2/3/4) + the `act` switch; the `nudge` act targets `parent_id`, which is NOT status-checked at the enqueue. The lane targets instances whose own delivery FAILED (their latest task terminal) | **CLASS-D (the notice requires a turn); the `parent_id` leg is a residual gap** | not fixed — named follow-up |
| 10 | `daemon/services/job_queue_service.py:2828` — `resend_deferred_foreground` | `api` | cancels the defer job, then re-enqueues the USER's own deferred message — a durable re-send is the POINT | **CLASS-D (user content)** | not fixed |
| 11 | `daemon/services/sidecar_message_lane.py:462` | live-view creator signal | the shared message lane; user content | **CLASS-D** | not fixed |
| 12 | `daemon/routers/live_view_interactive.py:1172` | `live-view-interactive` | the `/notify` path; user content | **CLASS-D** | not fixed |
| 13 | `daemon/tools/live_view_qa.py:1186` | `live-view-interactive` | the QA notify path; user content | **CLASS-D** | not fixed |
| 14 | `daemon/tools/job_queue.py:2742` — `job_continue` | `agent:{caller}` | an in-flight Task gate + the revive-once guard; deliberately gives a completed/failed child MORE work | **CLASS-D (deliberate durable)** | not fixed |
| 15 | `daemon/standalone_public_lifespan.py:119` | — | the operator's cited line is a DOCSTRING reference; the actual shim method is at :198 and DELEGATES to the message lane (the DOOR) ⇒ resolves to #11 | **n/a (facade)** | — |
| 16 | `daemon/manager.py:13188`, `daemon/services/instance_messaging.py:3819` | — | the Manager facade and the messaging-service DEFINITION | **n/a (facade / definition)** | — |

The classification rule used: **CLASS-N** = a system-originated NOTICE that does not require a turn to execute (watchdog + schedule notices) — these must never mint a Task on a busy target, and they are the four sites FIXED here. **CLASS-D** = a DELIVERY that requires a turn (user messages, agent work, re-sends) — minting a durable Task there is the designed behaviour and is NOT the defect class the directive targets.

## Named follow-ups

1. **TOP PRIORITY — the reclaim move-within-same-FS amplifier** (Known risks 1). The reclaim machinery moves files into `/home/nea/reclaim-archive` on the SAME filesystem; a same-filesystem move frees ZERO bytes, so the cap leg's sustained-breach verdict never cleared, the notices never stopped and D8 kept re-arming. NOT fixed in this round by explicit operator instruction. **If the watchdog is re-enabled without this fix, the notice storm returns and re-arms D8.**
2. **The messaging-layer invariant (the missing invariant, named).** The Task-minting path should REFUSE a RUNNING target unless the caller explicitly opts in, so a future caller cannot repeat the mistake by omission. **ASSESSED AS UNSAFE FOR THIS RELEASE and deliberately NOT implemented**: `enqueue_message_job` is shared by the FE router, the scheduler, the revive/wake paths, report injection and the sidecar lane; a default-deny there breaks legitimate durable flows (the FE router's WAITING_CHILDREN durable WAKE needs a Task on a busy target — a durable wake is the point). The correct landing is an EXPLICIT OPT-IN for the callers that genuinely need a durable task on a RUNNING instance, applied to the SHARED predicate of #5 and #6 together (they are the same predicate, so a per-site patch would only create a divergence in the reference itself). Deferred with this rationale, not silently omitted.
3. **Hoist the busy status set into one home.** `daemon/constants.py` is SHA256-sealed; the set is currently duplicated in three modules (Known risks 4).
4. **Trim slot 7's 11 dead compatibility aliases** (Known risks 5) — cosmetic, no functional impact.
5. **Close the `husk_recovery.py:1732` `parent_id` leg** (audit row 9) — the nudge can target a RUNNING parent.
6. **D7's 32-head scan bound** (Known risks 8) — a queue with more than 32 consecutive unstartable heads will not reach a startable job in one tick.
