# History check — sched-fire-watch

**TREE: `origin/latest@471d1c078`.** Question: was the missing watch DELIBERATE (self-echo
avoidance? no instance identity in the scheduler?) or NEVER BUILT?

**VERDICT: NEVER BUILT — but not by accident. The scheduler lane deliberately REPLACED the
watch/spawn machinery with direct delivery (v0.26.2), and the fire-notify lane (v0.31.24)
was scoped to a NOTICE, never to a subscription. The watch primitive (`job_watchers`) has
always been intact and reachable; the fire path simply never called it.**

---

## H1 — v0.26.2 "wake-the-caller" (user ruling 2026-10-21)

**What it settled.** A fired alarm must wake THAT agent's instance with session context
intact. The mechanism chosen was `reuse_instance` + an `instance_mappings` binding
(`_bind_schedule_to_caller`, `daemon/tools/self_alarm.py:900-1002`), NOT a watch.

**Why that is not "deliberate anti-watch".** The ruling's SUBJECT was the ALARM (the intent
"run this task now") — not the OUTCOME of the work the alarm creates. The mapping binding
answers "who runs the fired task"; nothing in the ruling answers "who learns how it went".
The Emperor's 2026-12-02 words name exactly that gap: *"you should received event for task
scheduled **and watched for job event** too (logic should same as run a job it just at a
point in future)"*.

**Residue that proves the lane never had an outcome channel:** the scheduler lane builds a
`Task` + `JobItem` + `MessageQueue` per fire (`instance_messaging.py:3605-3787`) — i.e. it
already mints a full work handle — and nothing downstream of that handle ever subscribed to
it. The substrate was there; the subscription was absent.

---

## H2 — v0.27.3 "deferred-alarm" (the deferral lane)

**What it settled.** A fire at a BUSY caller is NOT dropped: it becomes a durable PENDING
delivery (PENDING Task + READY `message_queue` row + `schedule_executions.status='deferred'`),
coalesced by generation. PAUSED is OUTSIDE the busy predicate ⇒ direct.

**Relevance.** The deferred lane is `reuse_instance`-ONLY (`scheduler.py:3587`), so on that
path the recipient is the creator ⇒ the identity gate skips ⇒ no watch. **The deferral and
coalescing semantics are untouched by this commission** (binding fence).

---

## H3 — schedule-fire-notify (v0.31.24, board wi-aac95252) — the lane this commission EXTENDS

The plan set lives at `.agents/shared/planning/schedule-fire-notify/`
(`architecture-recommendation.md`, `decisions.md`, `plan-overview.md`). All nine decisions
are SETTLED (architect commit `30ca10c8e`); DEC-9 was AMENDED.

| DEC | Verdict | Bearing on this commission |
|---|---|---|
| **DEC-1** creator-gone | ADOPT (c) drop+log+count for terminal/absent; PAUSED queues. **Revive-on-send REFUTED as policy** ("structural churn: dead creator resurrected + watchers re-armed on every fire"); durable-enqueue REFUTED as feasible. | **BOUNDED by D6.** DEC-1 governs the NOTICE. Its churn objection does not apply to arming a subscription row (arming revives nothing). The Emperor's directive requires the watch. DEC-1 is NOT reopened for the notice lane. |
| DEC-2 recurrence noise | ADOPT per-fire minimal notice; digest rejected; no opt-out knob in v1 | the notice lane stays as-is; the watch lane is per-fire by construction (D3) |
| DEC-3 message shape | ADOPT verbatim 5 fields, `system:schedule_fire_notify`, no-spawn | the notice body is unchanged by this commission |
| DEC-4 creator capture | ADOPT config-JSON key `creator_instance_id` | **reused verbatim** — the watch lane reads the SAME key (D1) |
| DEC-5 async seam | ADOPT `create_task` + exception guard + strong-ref set | the notice lane is off-path; **the watch arming is deliberately NOT off-path** — it must complete before the job becomes dispatchable (D7) |
| DEC-6 loop safety | ADOPT by construction + ONE regression test | the watch is a row write, not a dispatch — no loop |
| DEC-7 counters | ADOPT new sibling module strings; do NOT touch `constants.py` | the watch lane's counters follow the same rule |
| DEC-8 skip rule | ADOPT identity rule (creator == recipient → skip) at BOTH sites | **the watch lane adopts the SAME identity rule** (D2) |
| DEC-9 deferred site | AMENDED: identity gate at BOTH enqueue sites; blanket SKIP UNSAFE | the watch lane skips the deferred site on the identity gate, not a blanket rule |
| A9 notice dedup | recorded, NOT adopted | the watch lane needs no dedup key: the watch key is the fire's own uuid4 |

**DEC-10 (post-implementation note, 2026-11-21)** — "TOCTOU revive window: the DEC-1
creator-status pre-check narrows but CANNOT eliminate the window between the status read and
the `enqueue_message_job` write". **This commission is the structural answer to that class
for the watch lane**: the watch is armed BEFORE the enqueue, so there is no status-read
window at all — the creator's status is never consulted when arming (D5).

---

## H4 — the supervisor receipt fix (wi-e7947658)

**MERGED at `3b71dd0c3` ∈ `origin/latest`.** The RECEIPT READER was fixed. **The WRITER's
false-terminalization remains OPEN** (`supervisor.py:73/:507/:572-591/:619-623`;
`repository.py:1517/:1557/:1598-1618/:1746-1763`): 48 queued/NULL rows, 15/15 over COMPLETED
deliveries, reconfirmed 2026-11-26.

**Bearing.** `schedule_executions.status` is NOT a truth surface — this commission does NOT
read it, does NOT write it, and does NOT claim the writer defect closed. The watch lane's
truth surface is the `job_watchers` row + the delivered `[JOB_EVENT]`.

---

## H5 — the watch machinery's own history (why "arm it like job_create" is the right shape)

- **`job_watchers` are keyed PER-RECEIPT.** The `job_id` column is semantically a `work_id`
  (`watcher_models.py:83-94`); there is no auto re-arm after the CAS DELETE. ⇒ a per-fire
  uuid4 key is exactly the right granularity; no re-arm mechanism is needed.
- **The FK on `job_id` was REMOVED** so a watch may exist before its job row
  (`watcher_models.py:83-93`; SQLite counterpart
  `daemon/migrations/versions/20260627_000002_drop_job_watchers_fk.sql`). ⇒ the pre-arm
  ordering used by `job_create` is legal by design.
- **`job_create(watch=True)` closes its own TOCTOU** by pre-generating the id and arming
  BEFORE the enqueue (`job_queue.py:1604-1618`). ⇒ this commission copies that shape (D7)
  rather than inventing one.
- **The delivery chain CAN revive a non-RUNNING watcher** — `enqueue_message` reactivates
  terminal instances (`instance_messaging.py:2943-2961`). ⇒ D5 needs no new machinery.
- **Incident `cde5017f`** (durable watcher row registered, observer never consumed it — only
  the boot-time reconcile saved it) and the **zero-watcher terminal gap of 2026-11-25** are
  the two shapes this commission must not reproduce. The pre-arm ordering (D7) is the
  structural answer to both; the 300s sweep (`watch_reconcile_sweep.py:35-43`) is the
  backstop.
- **"set_injection does NOT wake" a parked instance** — a PAUSED creator's `[JOB_EVENT]`
  queues PENDING and is delivered on resume. That is the EXISTING, correct semantics and is
  deliberately not changed (D5).

---

## H6 — POK rows consulted (and one that is STALE)

| Row | Status at `471d1c078` |
|---|---|
| `review-02-gate-vs-notify-coverage` (identity GATE at both enqueue sites; notify single-path direct XOR deferred) | **VALID** — adopted as the D2 gate. |
| `sched-new-instance-unscoped-fallthrough` ("empty project_id + NEW_INSTANCE falls through to `_execute_immediate`") | **STALE** — the b3 PROJECT-HOLE FIX (`scheduler.py:3078-3094`) closed it: the only precondition is a live `_manager`. **Needs superseding** (reported to the leader; POK curation is not mine). |
| `sched-executions-jobitem-join-path` (`schedule_executions` ↔ `JobItem` link ONLY via `job_queue_items.metadata->'scheduler'->>'execution_id'`) | VALID, and **not needed** — the watch lane joins on the fire's own `work_id`, not on `schedule_executions`. |
| `schedule-receipt-a1-dispatched-invariant` (`dispatched` never carries NULL `instance_id`) | VALID, untouched. |
| `git-verify-03-rederive-brief-metrics` (numbers are evidence, not fact — name the tree) | HONOURED — every citation in this plan names `471d1c078`. |

---

## H7 — Overlap with in-flight scheduler lanes

Per the leader's git-side scan, all recent scheduler lanes are MERGED: husk-recovery
`21a588714`/v0.31.67, schedule-fire-notify `b1b445754`+`ce35e9c06`+`5bfadc0f1`,
schedule-listing-truth-phase1, supervisor A.4 `91591820a`. The worktree
`/home/nea/ensemble-src-wt-sched-supervisor` is a leftover of a MERGED branch — **not
touched by this lane**.

The only file this commission edits inside a previously-landed scheduler lane is
`daemon/sources/adapters/scheduler.py` — and the edit is confined to
`_route_via_job_queue` (the dispatch site), adding an arming call and a `work_id` kwarg.
**The fenced regions are untouched**: the metadata contract at `scheduler.py:3050-3072`
(the `scheduler.execution_id` key path the supervisor's delivery-lineage legs read) is NOT
modified, and no `schedule_executions` write is added or changed.
