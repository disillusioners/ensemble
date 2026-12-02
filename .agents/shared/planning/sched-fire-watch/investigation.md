# Investigation — sched-fire-watch

**Commission:** scheduled-task fires must be WATCHED by the creator instance — the same
lifecycle as `job_create(agent_id, message, watch=True)`, only deferred in time.
**TREE FOR EVERY CITATION BELOW: `origin/latest@471d1c078` (fetched 2026-12-01T18:0xZ).**
Branch `feature/sched-fire-watch`, worktree `/home/nea/ensemble-src-wt-sched-fire-watch`.

> ⚠ **THE LEADER'S INTAKE RECEIPTS ARE STALE.** They were quoted against the DETACHED tree
> `bf4bfde6e`. Every line number below is RE-DERIVED at `471d1c078`. The drift is real:
> `_run_schedule` 703→**863**, `_emit_scheduled_message` 2785→**3524**, `_execute_run` 2469→**2939**,
> `_route_via_job_queue` 2622→**3307**, `_execute_immediate` 2823→**3495**, direct
> `enqueue_message_job` →**3447**, deferred enqueue 2726→**2564**, notify sites :2392→**3465**
> and :2695→**2695** (unchanged).

---

## 1. The fire path (what actually happens when a schedule fires)

```
_run_schedule                       scheduler.py:863
  └─ _emit_scheduled_message        scheduler.py:3524
       ├─ age-cap breach check      scheduler.py:3565   (C1 — single evaluation site)
       ├─ _acquire_execution_slot    scheduler.py:3576
       ├─ BUSY check (REUSE_INSTANCE ONLY)  scheduler.py:3587-3601
       │    └─ _defer_delivery       scheduler.py:2406 → enqueue scheduler.py:2564
       │         (PENDING Task + READY MQ row + schedule_executions='deferred')
       └─ _execute_run(execution_id, "scheduled", semaphore_held=True)   scheduler.py:2939
            ├─ metadata build        scheduler.py:3050
            │    scheduler.execution_id / trigger_type / trigger_time / instance_mode / run_number
            ├─ route decision        scheduler.py:3094
            │    "scheduled" AND manager is not None → _route_via_job_queue
            │    ELSE → _execute_immediate (manual triggers; manager-less harnesses)
            └─ _route_via_job_queue  scheduler.py:3307
                 ├─ InstanceMapper.get_or_create_instance  scheduler.py:3352
                 │    force_new = (instance_mode == NEW_INSTANCE)   scheduler.py:3351
                 ├─ enqueue_message_job(...)               scheduler.py:3447
                 ├─ _notify_fire_notice(...)               scheduler.py:3465  ← notify site (direct)
                 └─ _write_receipt_dispatched(...)         scheduler.py:3477
```

**F1 — the b3 PROJECT-HOLE FIX (scheduler.py:3078-3094) closed the unscoped fall-through.**
POK row `sched-new-instance-unscoped-fallthrough` ("empty project_id + NEW_INSTANCE falls
through to `_execute_immediate`") is **STALE at this tree**: the ONLY precondition is now a
live `_manager`. Every scheduled fire with a manager takes the durable job-queue route.
The POK row needs superseding (noted in the handoff).

**F2 — the fire's durable handles.** `enqueue_message_job` mints ONE uuid4 and binds it as
BOTH `Task.work_id` and `JobItem.job_id` (`instance_messaging.py:3605` mint → `:3645-3656`
`_prepare_enqueued_message(work_id=job_id, work_id_required=True)` → `:3762-3787`
`job_queue_service.enqueue(job_id=job_id, ...)`). `AsyncMessageResult.job_id == Task.work_id`
(docstring `instance_messaging.py:3461-3462`). **The watch key and the fire's work handle are
the same UUID space.**

**F3 — the dispatch-bus notification fires INSIDE `enqueue`.**
`job_queue_service.py:1679-1680` → `self._dispatch_bus.notify_new_job(project_id)` is inside
`JobQueueService.enqueue` (def at `:1377`). Therefore the job becomes DISPATCHABLE at the end
of `enqueue`. **Any watch must be armed BEFORE `job_queue_service.enqueue` is entered** to be
race-free — exactly what `job_create(watch=True)` does.

**F4 — the dedup arm.** `classify_dedup_outcome` (`instance_messaging.py:3803`) →
`compensate_dedup_hit` (`:3847`) → `job_id = _comp["job_id"]` (`:3871`). On a dedup hit the
AUTHORITATIVE job id ≠ the locally minted id, and the phantom Task/MQ rows are deleted
(DELETE-only is the sole correct strategy — the `:3737-3761` comment). A watch armed on the
local id is therefore a zombie on that arm and MUST be re-pointed.

**F5 — the deferred path is REUSE_INSTANCE-ONLY** (`scheduler.py:3587` gates the busy check on
`self._instance_mode == SchedulerInstanceMode.REUSE_INSTANCE`). The deferred enqueue
(`:2564`) targets the PINNED CALLER — i.e. the creator. So on the deferred path
`creator == recipient` always, and the identity gate (see §3) skips it.

---

## 2. `schedule_fire_notify` today (the v0.31.24 lane, board wi-aac95252)

`daemon/services/schedule_fire_notify.py` (249 lines), imported at `scheduler.py:160`.

| Site | Line | What |
|---|---|---|
| `notify_schedule_fire` (never-raise entrypoint) | `:181` | extracts creator + identity gate, `create_task` |
| creator resolution — `schedule_config["creator_instance_id"]` | `:198` | from the SOURCE CONFIG, not metadata |
| **identity gate** — no creator → silent skip | `:211-212` | |
| **identity gate** — `creator == recipient` → silent skip | `:213-217` | DEC-8 |
| `_worker` (off-path task) | `:78` | creator-status pre-check (DEC-1) |
| **DEC-1 terminal/absent creator → DROP + log + counter** | `:109-129` | |
| notice body — carries `job_id=` and `message_id=` | `:65-75` | |
| delivery — `enqueue_message_job(instance_id=creator, source="system:schedule_fire_notify")` | `:154-160` | |

**F6 — (1) IS PARTLY SATISFIED TODAY (D4).** The fire notice DOES reach the creator and DOES
carry the work handle: the body embeds `job_id={job_id} message_id={message_id}`
(`:70-73`). BUT it is a plain notice, not a watch, and:
  * **F6a** it is DROPPED for a terminal/absent creator (DEC-1, `:119-129`) — so a one-shot
    whose creator is COMPLETED never learns the fire happened;
  * **F6b** it carries no terminal `[JOB_EVENT]` — the creator never learns the OUTCOME;
  * **F6c** the identity gate skips `creator == recipient` (`:213-217`) — so the `reuse_instance`
    self-alarm lane never notifies its own creator (by design, DEC-8).

**F7 — the notice lane and the watch lane have DIFFERENT semantics.** The notice is an
informational ping with a churn-avoidance policy (DEC-1). The watch is a SUBSCRIPTION to a
job's terminal event. Arming a watch row does NOT revive anything; the revival happens only
when the watched work terminalises. Conflating them is the mistake the history warns about.

---

## 3. How `job_create(watch=True)` arms its watch (the reference semantics)

| Step | Site | Note |
|---|---|---|
| pre-generate the job id | `daemon/tools/job_queue.py:1608` | `pre_generated_job_id = str(uuid.uuid4())` |
| cap check → refuse the JOB if at cap | `:1612-1617` | `MAX_WATCHES_PER_INSTANCE = 50` (`:116`) |
| **ARM BEFORE enqueue** | `:1618` | `watcher_repo.add_watch(pre_generated_job_id, current_instance_id)` |
| enqueue with the pre-generated id | `:1620-1642` | `job_id=pre_generated_job_id` |
| dedup-hit repair | `:1648-1654` | re-add on the real id, remove the stale one |

- `JobWatcherRepository.add_watch` — `daemon/repositories/job_queue/watcher_repository.py:62`.
  Atomic UPSERT on `(job_id, instance_id)`; `watch_events` is a FULL replace (`:96-97`,
  default = `ALL_WATCHABLE_EVENTS`).
- `JobWatcher` — `daemon/repositories/job_queue/watcher_models.py:65`. UniqueConstraint
  `(job_id, instance_id)` (`:73`).
- **The FK on `job_id` was REMOVED** (`watcher_models.py:83-93`) so a watch row may be armed
  BEFORE the job row exists — this is what makes the "arm-before-enqueue" ordering legal.
- `instance_id` KEEPS its FK to `instances.instance_id` (`:97`) — the watcher instance must
  exist as a row (a terminal instance still does; deletion is soft).

---

## 4. The delivery path (does the terminal event actually reach + revive the creator?)

1. **Observer → notify.** `job_feedback_observer.py:2166-2178` collects the candidate work ids
   for the terminalizing instance: the JobItem's `ctx.job_id` + every `Task.work_id` of that
   instance. `:2218-2229` derives the PER-KIND token via `per_kind_status_for` — a
   **message-kind mirror row fires `settled`, not `completed`** (`:2182-2193`).
   `:2260`/`:2266` → `job_queue_service.notify_watchers(...)`.
2. **Partition + CAS claim.** `work_notifier.py:316` `notify_work_watchers` — resolve first
   (`:352-354`), three-bucket partition (`:376-396`), **CLAIM-FIRST** for terminal statuses
   (`:398-410`), then per-row delivery.
3. **Delivery.** `work_notifier.py:1163-1166` → `instance_manager.enqueue_message(instance_id=
   watcher.instance_id, message=envelope, source=_job_event_source(work_id, status))`.
   The envelope body is `[JOB_EVENT] Job {work_id[:8]}... {status_display}`
   (`work_notifier.py:300`).
4. **REVIVE (D5).** `enqueue_message` → `_prepare_enqueued_message` → `instance_messaging.py:2943-2961`:
   a terminal instance (COMPLETED/TERMINATED/ERROR/FAILED) is flipped to **RUNNING** in the
   same transaction ("Reactivating terminal instance ..."). PAUSED is deliberately EXCLUDED
   (`:2924-2928`) — a PAUSED instance's message queues PENDING and is claimed on resume.
   ⇒ **The watch registry accepts a non-RUNNING watcher, and the terminal delivery revives it
   exactly as `job_create(watch=True)` does.**

**F8 — the late-arm backstop.** `job_queue_service.reconcile_held_watches_for_instance`
(`:776`) is driven by the ALWAYS-ON 300s `WatchReconcileSweepService`
(`daemon/services/watch_reconcile_sweep.py:35-43`). It scans EVERY active watch row and calls
the canonical notify path for work that is already terminal (`:988` — `work_status` from
`resolve_work`; `_work_status_is_terminal`). `"settled"` IS terminal
(`daemon/services/work_status.py:312-323`). ⇒ A watch armed slightly LATE is still delivered
within ≤300s. This bounds the residual race but does not remove it.

**F9 — the known watch incidents this design must not repeat.** (a) `cde5017f`: a durable
watcher row was registered but the observer never consumed it — only the boot-time
`reconcile_terminal_watches` saved it. (b) The zero-watcher terminal gap of 2026-11-25.
(c) `job_watchers` are keyed PER-RECEIPT — there is no auto re-arm after the CAS DELETE.
(d) "set_injection does NOT wake" a parked instance.

---

## 5. Instance modes, creator capture, and the identity gate

- **Creator capture (D1).** `scheduling_service.py:1128-1132`: `creator_instance_id` is
  persisted into the schedule's config-JSON ONLY when the caller is a real instance.
  REST passes the audit-only sentinel `REST_CALLER_ID = "rest-api"` (`:109-112`) which is
  SUPPRESSED ⇒ **a REST-created schedule carries NO `creator_instance_id` key** (B1).
  `routers/schedules.py:501-510` (N6): the key is IMMUTABLE via PUT — a client can neither
  inject nor erase it.
- The tool path DOES capture: `daemon/tools/scheduling.py:163,197-199` passes
  `caller_instance_id=current_instance_id`; `daemon/tools/self_alarm.py:1235-1237` likewise.
- **Instance modes.** `new_instance` ⇒ `force_new=True` ⇒ the mapper mints a FRESH instance
  (`scheduler.py:3351-3352`) ⇒ `recipient != creator` ⇒ the creator is a genuine third party.
  `reuse_instance` ⇒ `force_new=False` ⇒ the mapper returns the PINNED caller
  (`daemon/sources/mapper.py:365-391`, binding written by `_bind_schedule_to_caller`,
  `self_alarm.py:900`) ⇒ `recipient == creator` ⇒ self-echo.

---

## 6. What is NOT in scope (verified)

- The NOTICE lane is NOT rebuilt (D4 — it already carries `job_id=`/`message_id=` for a
  live creator).
- The DEFERRED lane is NOT watched (F5 — `creator == recipient` there).
- Deferral/coalescing (v0.27.3), wake-the-caller (v0.26.2), the receipt READER (wi-e7947658)
  are untouched.
- **The supervisor false-terminalization WRITER defect (wi-e7947658) remains OPEN** — this
  commission does not claim it closed.
- No live DB writes, no `schedule_executions` writes, no promote.
