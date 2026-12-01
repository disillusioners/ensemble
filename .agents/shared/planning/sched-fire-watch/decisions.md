# Decisions — sched-fire-watch

**TREE: `origin/latest@471d1c078`.** Each decision names the code/history that settles it.
Nothing here is a silent pick.

---

## D1 — Watcher identity = the creator instance; NO creator ⇒ NOTHING is armed

**Ruling.** The watcher row is `(job_id = the fire's work handle, instance_id = the schedule's
`creator_instance_id`)`. A schedule with no `creator_instance_id` arms **nothing** — never a
dangling watch, never a placeholder watcher.

**Why it is already structurally consistent (no new capture work).**
- `scheduling_service.py:1128-1132` persists the key only for a real instance caller; REST's
  `REST_CALLER_ID` sentinel is suppressed (B1) ⇒ REST-created schedules have NO creator.
- `routers/schedules.py:501-510` (N6) makes the key IMMUTABLE via PUT.
- `schedule_fire_notify.py:198` already reads the creator from the SAME config key, and its
  identity gate (`:211-212`) already skips the no-creator case. **The watch lane reuses the
  same source of truth** — a schedule that cannot produce a notice cannot produce a watch.

**Explicit negative:** REST-created (and any creator-less) schedule ⇒ ZERO watch rows. Pinned
by test (c).

---

## D2 — The gate is the IDENTITY gate (`creator != recipient`), NOT the instance mode

**Ruling.** Arm the watch iff `creator_instance_id` is present AND
`creator_instance_id != recipient_instance_id` — the recipient being the instance the fire
actually dispatches into. This is the SAME identity rule the notice lane already applies
(`schedule_fire_notify.py:213-217`, DEC-8).

**Consequences (this is the D2 answer the brief asked for):**
- `new_instance` (the Emperor's case — the three armed schedules in the front-door
  observation are all `new_instance`): the recipient is a FRESH instance, so
  `creator != recipient` ⇒ **ARMED**.
- `reuse_instance` (self_alarm): the recipient IS the creator (the mapper returns the pinned
  caller) ⇒ **NOT ARMED**. The creator is the ACTOR; the fire's delivery IS the creator's own
  turn, and a terminal `[JOB_EVENT]` fired back into the acting turn is a self-echo with a
  double-wake risk. This is the same reasoning DEC-8 already recorded for the notice lane.
  **The outcome is NOT lost in this mode**: the fire's work runs in the creator's own turn, so
  its result lands in that turn's context.
- **The gate is dynamic, not mode-based.** A `reuse_instance` schedule whose mapping was
  re-armed onto a DIFFERENT instance has `creator != recipient` ⇒ **ARMED** — the creator
  learns the outcome of work that ran elsewhere. A mode-based rule would have missed this.

**No knob is built.** The Emperor's "same logic as a job" is honoured by the IDENTITY rule:
a watch is armed exactly when the fire's work does not run in the creator's own turn. A knob
would have produced two divergent identities for the same concept.

---

## D3 — Arm at FIRE time, per fire; delta-arm; terminal events only

**Ruling.** The watch is armed inside the fire's dispatch path, BEFORE the job becomes
dispatchable, using the fire's OWN work id. Because each fire mints a FRESH uuid4
(`instance_messaging.py:3605`), arming is naturally **delta-arm**: one row per fire, no replay,
no accumulation across fires of the same schedule.

**Watch event set = `ALL_TERMINAL_STATES`** (`watcher_models.py:13`:
`completed, settled, failed, cancelled, dead_letter`) — NOT the `job_create` default
(`ALL_WATCHABLE_EVENTS`, which also carries `in_progress` + the four mid-flight QA events).
Rationale: the Emperor asked for the terminal `[JOB_EVENT]`; `settled` is the message-kind
mirror's terminal token (`job_feedback_observer.py:2182-2193`), so terminal-only covers both
kinds. Excluding `in_progress` keeps the row's semantics to exactly ONE delivery and keeps
the agent-facing progress channel clean.

**Cap (soft, fail-open).** `MAX_WATCHES_PER_INSTANCE = 50` (`daemon/tools/job_queue.py:116`)
is enforced as a SKIP + WARNING + counter, never as a fire failure: the fence says the firing
path must not change WHEN a wake is delivered, so a full watch list may never block the fire.
The steady-state count for a creator is 1–3 (rows are claimed+deleted when the work
terminalises), so the cap is reached only in a stuck-job storm — where refusing to arm is
correct and must be LOUD.

**New module constant** `SYSTEM_WATCH_CAP` mirrors the tools' value; a pin asserts the two
are equal (the house "cap-equality pin" pattern) so the two cannot drift.

---

## D4 — The fire notice ALREADY carries the work handle ⇒ (1) is PARTLY satisfied; do not rebuild it

**Ruling.** `schedule_fire_notify` already delivers a notice to a LIVE creator whose body
embeds `job_id={job_id} message_id={message_id}` (`schedule_fire_notify.py:65-75`). **(1) is
therefore PARTLY satisfied today and the notice lane is NOT rebuilt.**

**What is still missing, and is exactly what this commission adds:**
- the notice is DROPPED for a terminal/absent creator (DEC-1, `:109-129`) — so (1) fails for
  the one-shot-whose-creator-died case;
- the notice is not a watch — the creator never receives the terminal `[JOB_EVENT]`, so it
  never learns the OUTCOME (the Emperor's "an unwatched job can fail silently").

**D6 below** is the consequence: the notice lane and the watch lane are SEPARATE, with
different creator-status policies.

---

## D5 — The creator may be COMPLETED/IDLE at fire time; the watch revives it

**Ruling.** The watch is armed REGARDLESS of the creator's status. The registry accepts it
(`add_watch` has no status gate; `job_watchers.instance_id` keeps only an FK to the
`instances` row, which a terminal instance still has). The REVIVE happens at DELIVERY time,
by the existing, unmodified path: `enqueue_message` → `_prepare_enqueued_message` →
`instance_messaging.py:2943-2961` flips COMPLETED/TERMINATED/ERROR/FAILED → RUNNING in the
same transaction. PAUSED is excluded by that path (`:2924-2928`) — a PAUSED creator's
`[JOB_EVENT]` queues PENDING and is delivered on resume, which is the existing, correct
semantics.

**Verified:** this is byte-for-byte the same revival `job_create(watch=True)` produces. No
new revival machinery is introduced.

---

## D6 — The Emperor's directive supersedes DEC-1 FOR THE WATCH LANE ONLY

**Ruling.** DEC-1 (schedule-fire-notify, architect-ratified 2026-11-21) ADOPTED
"drop+log+count for a terminal/absent creator" and REFUTED revive-on-send as policy
("structural churn: dead creator resurrected + watchers re-armed on every fire").

**DEC-1 STANDS for the NOTICE lane** — that ruling is not reopened here.

**But DEC-1's churn objection DOES NOT APPLY to the watch lane**, and the Emperor's directive
(2026-12-02) explicitly requires the watch. The distinction is structural:
- *revive-on-send* = resurrect the creator on EVERY fire to deliver a ping it will ignore.
  DEC-1 refuted exactly that.
- *arm a watch* = write ONE subscription row. **It revives nothing.** The creator is revived
  only if and when the watched work actually TERMINALISES — i.e. only when there is a real
  outcome to report, exactly once per fire.

So the watch lane does NOT churn: a creator whose fired job never terminalises is never
revived. This is the distinction the history (DEC-1 vs the Emperor's 2026-12-02 words)
requires, and it is recorded here rather than silently applied.

---

## D7 — The arming point: BEFORE the job becomes dispatchable

**Ruling.** The watch is armed BEFORE `job_queue_service.enqueue` is entered, because the
dispatch-bus notification fires INSIDE `enqueue` (`job_queue_service.py:1679-1680`) — so a
watch armed after that point can miss a fast-failing job.

**Mechanism.** `job_create(watch=True)` closes the same window by pre-generating the job id
and arming BEFORE the enqueue (`job_queue.py:1608,1618`) — and the FK on `job_watchers.job_id`
was deliberately REMOVED (`watcher_models.py:83-93`) so that pre-arming is legal. This
commission reuses that precedent verbatim: the caller pre-generates the uuid4, arms the
watch, and passes the id down so the SAME id lands on the Task and the JobItem
(`instance_messaging.py:3605` → `:3655` → `:3778`).

**Residual race (honest).** Even with pre-arming, a failure BETWEEN the arm and the enqueue
leaves a watch row whose work never existed. The 300s reconcile sweep retires it as a zombie
(`job_queue_service.py:900-960`) — bounded, self-healing, and loud.

**Dedup arm.** On a dedup hit the authoritative job id ≠ the pre-generated id
(`instance_messaging.py:3803-3871`). The watch is RE-POINTED to the authoritative id and the
stale row removed — the same repair `job_create` performs (`job_queue.py:1648-1654`).

---

## D8 — No new service, no new loop ⇒ the central-core directive does not bite

**Ruling.** The central polling/event core is DORMANT by design at this tree
(`daemon/config.py:3431-3445`: "registered, observing, executing nothing"). The operative
clause of the Emperor's 2026-11-28 directive is about SERVICES (things with an execution
model: loop / interval / thread / `start()`), per the architect's scope note
(`.agents/shared/planning/liveness-instrument-truth/plan-overview.md:110-127`).

This commission:
- creates **NO periodic service** — the new module is a call-site helper with no loop, no
  interval, no thread, no `start()`, nothing scheduled;
- creates **NO new poller and NO new event bus** — the terminal delivery is produced by the
  EXISTING `JobFeedbackObserver` → `work_notifier` → `enqueue_message` chain, unmodified;
- adds **ONE new row type write** (`job_watchers`) at an existing event site.

**Single-call-site property (the re-point property Q1(a) demands):** the arming is ONE
named call in ONE file (`daemon/sources/adapters/scheduler.py::_route_via_job_queue`), so the
later central-core migration is a re-point, not a rewrite.

**Reported upward (the Emperor's "report any related root cause by name" clause):**
the central core has no instance-liveness concept and no watch-arming primitive; a future
core-resident scheduler would need one. Named in the handoff.

---

## D9 — Scope of the modes covered by the watch

| Mode | Recipient | Creator == recipient? | Watch armed? | Reason |
|---|---|---|---|---|
| `new_instance` | fresh instance | NO | **YES** | the Emperor's case; the creator is a third party |
| `reuse_instance` (self_alarm) | the pinned caller | YES | NO | the creator IS the actor — self-echo (D2) |
| `reuse_instance`, mapping re-armed elsewhere | another instance | NO | **YES** | the work ran elsewhere; the creator must learn |
| REST-created (no creator) | — | — | **NO** | D1 |
| deferred (busy caller) | the deferral target | self-alarm: YES; re-armed mapping: NO | **same D2 gate as the direct lane** — self-alarm ⇒ NO; re-armed mapping ⇒ **YES** | F2 (sfw-fix-f1-f2, leader adjudication 2026-12-01 @ tree 06ea33c33): `_defer_delivery` now arms under the SAME D2 identity gate — a reuse_instance mapping re-armed onto a DIFFERENT instance keeps its creator watch exactly when the creator is busy. Timing and coalescing are byte-UNCHANGED: branch (B) still returns before the arm (a live marker ⇒ no enqueue ⇒ no arm, no row — one watch per minted deferred JobItem). The arm sits after the audit row and the scrub gate, immediately before the enqueue, with `work_id=arming.job_id`; the post-enqueue settle runs the SHARED `settle_creator_watch` (genuine dedup ⇒ re-point; masquerade ⇒ drop; the deferred lane's deliberate terminal-bypass reports `dedup_arm=None` ⇒ kept) |
| manual trigger | — | — | **NO** | `_execute_immediate` — no job-queue work handle exists |
