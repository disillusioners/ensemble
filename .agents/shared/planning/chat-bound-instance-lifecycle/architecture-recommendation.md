# Architecture Recommendation — chat-bound instance lifecycle

**Date:** 2026-12-13T06:05Z
**Worktree:** `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` @ `8990fffde3db0cda96302e9b3ea10e87de84b6c3` (branch `feature/chat-bound-instance-lifecycle`)
**Under review:** `plan.md` (2198 lines — AMENDMENT 2 + CLARIFICATIONS 1–3 landed mid-review), `decisions.md`, docs 01–04. `plan.md` is normative; every citation below was re-verified in the worktree by an analyst or by me.
**Analyst instances (one skill each, read-only):** W1 `008414d7-52eb-45ee-a2f1-c0d1bc651419` (`structural-design`) · W2 `ebb4864a-4a59-49b3-af16-1f3d911dfa89` (`resilience-design`) · W3 `7a766641-0ea0-4860-8b5e-b564e2ac39d0` (`data-flow-design`).
**Status:** Complete. Council assessed and **not convened** — the record-home contest was settled by capacity measurement (1 of 4 trigger conditions remains: cross-system).

> **⚠ SUPERSEDED IN PART — approver iteration 003 (2026-12-13): §2.2 and §2.4 below are SUPERSEDED by `plan.md` §7.6, which is CANONICAL for the read-error contract and the gates' read-error posture. The decided default is `fail_open` when the lever key is ABSENT (NEUTRAL = today's behaviour), with `fail_closed` ONLY as an audited operator OPT-IN — NOT the FAIL-CLOSED default stated in those two sections (decisions.md D-52).**

---

## 0. Verdict — the one-page judgement

The invariant — *for an instance I superseded at T by successor S on chat binding B: after T NO code path may start a new LLM turn on I; any attempt is refused with a typed, audited reason; at T everything that could wake I is proactively released; zero behaviour change for every non-superseded instance* — is **achievable with the converged design, but not as currently written**. The plan's architecture (orthogonal record, three gates, two-phase choreography, P4 reconcile, drop-not-transfer) is sound, and the amendments closed the two biggest questions (record home = clean split; chat messages never swallowed = source-classed refusal + mapper auto-heal). What remains is a set of load-bearing, code-verified corrections:

**R1 — The fence is three gates PLUS a registered enumeration, and the enumeration is short by ~22 sites.** There are **52 real `enqueue_message*` call sites** in `daemon/` (+1 indirect +1 parameter-passed); plan §3.3 B22 lists ~30. Beyond the gates: the claim-gate `heartbeat_emit_stuck` disjunct bypasses the status exclusion (fence at `daemon/services/task_processor.py:1855`); the creator-watch arming site re-arms on TERMINATED creators (`daemon/services/schedule_fire_watch.py:277-280` — an unbounded refuse/compensate loop); the scheduler's reuse-mode resolution treats a TERMINATED row as REUSABLE (`daemon/sources/adapters/scheduler.py:1528-1532`); and the RAM-FIFO live-injection lane (`set_injection`) is a turn-feeding path absent from the table. The refusal also has **no typed transport**: `instance_messaging.py` raises only generic `RuntimeError`/`ValueError` (`:3019`, `:3141`) and `work_notifier.py:1597` catches bare `except Exception` — a new typed `SupersededTargetRefused` must be raised at G1.

**R2 — The two-phase ordering contradicts itself, and the reconcile cannot heal the crash window as written.** §2.2, §2.3 and §2.10 disagree on whether the successor exists when the tombstone is written. **Shape A** (mint S unbound BEFORE the tombstone) is required — it makes the auto-heal the normal path and satisfies D-05. §9.1's three-step reconcile (FIND → release → SETTLE) omits the teardown re-run §9.3 promises: a crash between tombstone and teardown leaves P **RUNNING-but-fenced forever**, and the zombie reaper CAN then select it (`job_queue_service.py:2394` → `terminate_instance` → child cascade → D8 violated; B25's "never selected" is false in the crash window).

**R3 — The classifier's `is_armed` is not "will fire again", and three plan facts are wrong.** Errored / wedged / already-fired one-shot rows read as standing-duty (false positives that would skip a legitimate `/new`); §5.6's "hourly" chain row is **weekly** (`maintenance_seed.py:147`, `scheduling_service.py:584`); R15's `wake_target_instance_id` config key **does not exist** — it is a tool-response key (`self_alarm.py:1286`, `:1437`); the persisted binding is the B1 `instance_mappings` row.

### Direction verdicts

| # | Leader direction | Verdict | The change / evidence |
|---|---|---|---|
| 1 | Dedicated durable record in the `instance_ops_audit` family, Tier-2, **zero migrations**; row stays TERMINATED; fence reads the RECORD | **ENDORSE-WITH-CHANGE** | Record home = the **CLEAN SPLIT** (ledger keeps ACT rows; a dedicated `instance_supersessions` table keeps the state machine + handle list). Capacity decides: the ledger has **no first-class home for the successor id or the binding key** (18 columns, 3 indexes, **no CHECKs** — `daemon/repositories/instance_ops/models.py:50-182`; DDL `20261021_120000_create_instance_ops_audit.sql:94-129`). Row-stays-TERMINATED + fence-reads-the-RECORD: **ENDORSED** — terminal membership AUTHORISES a flip (`instance_messaging.py:3365-3375`; `manager.py:13205-13235`), so a status would revive, not fence. |
| 2 | Three gates G1 / G2 / G3 | **ENDORSE-WITH-CHANGE** | Necessary, not sufficient: G1/G2/G3 **plus** the registered enumeration of every other entry (R1). G2 is the universal backstop — every turn passes the funnel at `instance_messaging.py:6430`, including `cascade_resume` (`manager.py:17285` calls `_process_message_with_tracking` directly, bypassing enqueue) — and must be **FAIL-CLOSED**. |
| 3 | Two-phase choreography (tombstone at the registry site, re-point at the mapper upsert) | **ENDORSE-WITH-CHANGE** | **Shape A**: mint S before the tombstone; strike §2.10's "D4 ordering (normative, unchanged)". The re-point is an in-place CAS UPDATE (`repoint_instance_mapping`), **never** the wholesale upsert (`source/repository.py:1262-1270` replaces `mapping_metadata`). |
| 4 | Kill switch = managed-settings row, read only in the supersession branch, absent ⇒ ON | **ENDORSE** | Plus the read-error lever (O-1): the fence's read-error default is FAIL-CLOSED; the lever lets an operator consciously trade invariant for availability, audited. |
| 5 | Periodic reconcile on the P4 engine, boot half after the stale-pause pass | **ENDORSE-WITH-CHANGE** | The reconcile's job is **FOUR** steps: FIND → **complete the P-scoped teardown** → releases (corrected order R5 → R13 → R2/R14) → SETTLE. §9.1's three steps omit the teardown re-run §9.3 promises (body-vs-ledger disagreement). |
| 6 | Released arms are DISARMED, not merely dequeued | **ENDORSE** | With the corrected order: disarm (R5) **first**, then the carrier clear (R13), then the durable-row deletes (R2/R14). §4.2's order is backwards — it leaves a window where a fire re-dirties the carrier after the clear. |
| 7 | Released watches and schedules are DROPPED, never auto-transferred | **ENDORSE** | Plus the arming-site fence (E13) and the machine-sourced **TERMINAL** disposition (drop the watch row, no compensation) — otherwise the refuse/compensate loop is unbounded. |

### The three things the plan gets wrong (headline)

1. **The fence-site census is materially incomplete and the refusal has no typed transport** (R1).
2. **The two-phase ordering contradicts itself and the reconcile cannot heal the crash window** (R2).
3. **The standing-duty classifier is unstable on the real row, and three plan facts are wrong** (R3).

---

## 1. A — The record home: capacity, the split, the exact shape

### 1.1 The measured schema

`instance_ops_audit` — model `daemon/repositories/instance_ops/models.py:50-182`; DDL `daemon/migrations/versions/20261021_120000_create_instance_ops_audit.sql:94-129`. **18 columns:** `id` (TEXT PK, UUID4), `created_at`, `created_by_instance_id`, `created_by_agent_id`, `action` (TEXT, free), `target` (TEXT, NOT NULL), `reason`, `dry_run`, `before_snapshot` (JSONB), `after_snapshot` (JSONB), `outcome` (TEXT, free), `confirmed_target_id`, `provenance_class`, `provenance_depth`, `root_source`, `root_message_id`, `error_message` (TEXT, 512-char cap `repository.py:228`), `preview_run_id`. **3 indexes:** `(action, created_at)`, `(target)`, `(outcome, created_at)`. **No CHECK constraints in model or DDL** — `action` and `outcome` are free text; the five outcomes are a *writer convention* (`repository.py:59-64`).

### 1.2 The seven-field capacity verdict

| field the design needs | ledger home | verdict |
|---|---|---|
| (a) typed act kind | `action` TEXT | **CLEAN** (free text; "typed" only by convention) |
| (b-pred) predecessor id | `target` TEXT NOT NULL, indexed | **CLEAN** |
| (b-succ) successor id | — | **MISSING — JSONB-only** (`confirmed_target_id` is named-target confirmation, a different concept) |
| (c) binding key (`source_id`, `external_user_id`) | — | **MISSING — JSONB-only** |
| (d) released handles LIST | `after_snapshot` JSONB | JSONB-only (legitimate for a receipt) |
| (e) in-flight vs done | `outcome` | **CLEAN** (`pending`/`committed`/`refused`/`error`/`previewed`) |
| (f) user-origin provenance | `provenance_class`/`_depth`/`root_source`/`root_message_id`/`confirmed_target_id` | **CLEAN** |
| (g) typed refusal reason | `error_message` TEXT | free-text only — no typed column |

**The two most important routing facts — who replaced whom, on which binding — have no first-class home.** Forcing them into JSONB makes them un-indexable and un-queryable: exactly the blind spot the feature exists to close. Index support: the fence's point query is covered by `(target)` alone (O(1) rows per target — cheap), but the reconcile's scan (`action=… AND outcome='pending'`) has **no `(action, outcome)` index** — it filters over all pending rows of all actions.

### 1.3 The recommended shape — the CLEAN SPLIT

- **`instance_ops_audit` (the LEDGER) keeps the ACT rows** — who / when / provenance / verdict / refusal text. It answers "was an act performed, by whom, with what verdict" and keeps the existing readers (`count_pending`, `oldest_pending_age_seconds`, `repository.py:374-407`) that the reconciliation surface (`instance_read.py:2581-2594`) already consumes.
- **`instance_supersessions` (the STATE MACHINE + HANDLE LIST)** keeps the two ids, the binding key, the released-handle list, in-flight-vs-done. It answers "which instance replaced which, on which binding, with which handles released, and is it still in flight".

### 1.4 The exact shape

```sql
CREATE TABLE IF NOT EXISTS instance_supersessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    settled_at TEXT,
    predecessor_instance_id TEXT NOT NULL,
    successor_instance_id TEXT NOT NULL,     -- Shape A: S is minted BEFORE the tombstone
    binding_source_id TEXT NOT NULL,
    binding_external_user_id TEXT NOT NULL,
    released_handles TEXT,                    -- JSON list on SQLite / JSONB on PG (JSONBType)
    status TEXT NOT NULL,                     -- pending | committed | error
    CHECK (status IN ('pending','committed','error'))
);
CREATE INDEX IF NOT EXISTS idx_instance_supersessions_pred
    ON instance_supersessions (predecessor_instance_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_instance_supersessions_pred_pending
    ON instance_supersessions (predecessor_instance_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS idx_instance_supersessions_pending
    ON instance_supersessions (status, created_at) WHERE status='pending';
```

**Three refinements over the plan's §8.2 sketch (each is a correction, not a preference):**

1. **The status vocabulary is THREE values, not four.** The plan lists `pending`/`committed`/`refused`/`error`. A **refused act writes no tombstone** — the refusal (kill switch OFF, protected target, no provenance) is decided *before* the tombstone write, and the standing-duty skip writes no row in this table at all (it is a ledger-only act). Keeping an unwritable member inside a CHECK-enforced vocabulary is a bug magnet. `refused` belongs to the **ledger's** act row (`outcome="refused"`), never to the state machine.
2. **`error` MUST fence.** If the reconcile settles a supersession to `error` (a permanently-failing handle), the tombstone is still durable — the predecessor is still superseded. The fence predicate is therefore **row-existence**, not `status ∈ {pending, committed}`: unfencing on a release failure would re-open the leak exactly when the operator is least able to see it.
3. **The partial unique index `(predecessor, status='pending')` is the idempotency + concurrency guard** (§2.4, D-28): two in-flight tombstones for one predecessor are impossible; a concurrent second `/new` hits the violation and must re-read (join the in-flight supersede or refuse loudly).

The **status CHECK is mirrored model-side** (`CheckConstraint`, byte-identical to the DDL — the husk-ledger precedent `daemon/repositories/husk_recovery/models.py:115-118` + its `.sql:52`, with the model↔DDL equivalence pin). SQLModel mirrors `daemon/repositories/instance_ops/models.py` + `JSONBType` (`daemon/repositories/infra/types.py`); register in the manager's late-import block (precedent `manager.py:1276-1281`) before `SQLModel.metadata.create_all` at `:1291`.

### 1.5 The migration (additive + reversible, PG at boot)

**ONE** new `daemon/migrations/versions/*.sql`: UP = `CREATE TABLE IF NOT EXISTS` + the three indexes; DOWN = `DROP INDEX` × 3 then `DROP TABLE` (the `20261021_120000_…sql:124-129` precedent). PG applies it at boot via `SQLModel.metadata.create_all` (`manager.py:1291`) + `MigrationRunner.run_pending_migrations` (`:1296`; the runner is SQLite-only — the `.sql` file is the persistent record). **No edits to `instances` or `instance_ops_audit`.** The version prefix must be unique at stage time (`daemon/migrations/runner.py:29-46`). Cost: one `.sql` + one model + one repository + readers + pins — against which the JSONB-stuffed audit row saves the migration but loses queryability, per-handle state, and an indexable in-flight scan. **The "zero migrations" claim is superseded; record completeness is the constraint.**

### 1.6 The read path — "is a supersede in flight, or has it happened?"

```sql
SELECT status, successor_instance_id, binding_source_id, binding_external_user_id,
       released_handles, created_at, settled_at
FROM instance_supersessions
WHERE predecessor_instance_id = :iid
ORDER BY created_at DESC LIMIT 1;
```

- **row exists** → the predecessor IS fenced (any status).
- `pending` → **in flight** (tombstone committed; teardown/releases may be partial — the reconcile owns it).
- `committed` → **happened** (receipt complete).
- `error` → **happened, with a permanently-failing handle named in the ledger's `error_message`** — still fenced.
- The ledger's act row (joined on `target` = predecessor) supplies who/when/provenance/verdict; a second actor reads **both** rows for the full picture.

### 1.7 The write order (Shape A — binding)

1. **S4** mint S unbound (the mapper's spawn path, split so S's id exists before any tombstone).
2. **S5a** INSERT the `instance_supersessions` row (`pending`, `successor_instance_id=S`, binding key) + the ledger `write_audit_ahead` row — one transaction where feasible.
3. **S5b** the P-scoped teardown → TERMINATED (§4 below).
4. **S5c** the in-place re-point (CAS on the expected predecessor).
5. **S6** the releases (idempotent; corrected order R5 → R13 → R2/R14).
6. **S7** settle both rows (`committed` / `error`).

A crash between (2) and (5) leaves P fenced with handles live → the reconcile's four-step job heals it (§4.3).

### 1.8 Why not the alternatives

- **Single audit row (JSONB-stuffed):** fails capacity — successor id and binding key have no first-class home; per-handle state is unqueryable; the reconcile scan is unindexed; the fence's hot path queries a shared append-only ledger every other instance-op writes to.
- **Dedicated table alone:** loses the act/provenance/verdict machinery and the existing readers the reconciliation surface already consumes.
- **Board note / mission-job row:** neither is an indexed, per-instance, in-flight-capable record; the mission row is job-scoped, not instance-scoped.

---

## 2. B — The fence: one predicate, three gates, the enumeration

### 2.1 The predicate

```python
# daemon/services/supersession_guard.py  (proposed; does not exist yet)
async def is_superseded(instance_id: str) -> bool
async def refuse_if_superseded(instance_id: str, *, site: str, actor: str = ...,
                               source_class: str) -> SupersededRefusal | None
```

`SupersededRefusal` (a typed dataclass in the same module) carries: `token`, `superseded_by` (the successor id), `act_id`, `source_class ∈ {chat, machine}`, `speak_up: bool`, and the `read_error` variant (§2.2). The token constant lives beside the house family at `daemon/tools/instance_ops.py:211-213` and is returned **structurally, never regex-recovered** (`:221-228`).

**Hot-path cost.** G1 (`instance_messaging.py:3362-3377`) already loads the instance row (`session.get(Instance, …, populate_existing=True)` at `:3359-3361`) — the marginal cost is **one indexed SELECT** on `instance_supersessions` by predecessor. G2 (`:4706-4719`) loads no instance row today — the marginal cost is the same single indexed SELECT. Both are per-message; an indexed PG point read is ~1ms.

**Cache strategy: NO cache by default.** A stale "not superseded" cache lets a superseded instance run a turn — a correctness violation, not a latency trade. If profiling ever demands it: a process-local **TTL negative cache** (1–5 s) keyed by predecessor id, invalidated on the local supersede write and on the reconcile, **never caching positive**. The house's invalidation-explicit patterns (`checkpoint_read_cache.py`; `plane_workspace.py:529-577` with `reset_resolution_cache`) are the precedent; defer until measured.

### 2.2 The read-error contract + fail-closed (ruling O-1)

> **⚠ SUPERSEDED by plan §7.6 (approver iteration 003): the FAIL-CLOSED read-error default below is NOT the ruling — plan §7.6 is canonical: default `fail_open` (NEUTRAL = today's behaviour), `fail_closed` = the audited operator OPT-IN.**

The fence's reader **must distinguish "no record" from "read failed"** — it never uses the defensive safe-default convention (`repository.py:382-404` returns 0/None, which would silently treat a DB blip as "not superseded"). Contract: the reader returns a typed result or raises a dedicated `SupersessionReadError`; `refuse_if_superseded` maps a read error to a refusal with a **distinct typed token `supersession-read-failed`** (never `superseded-target-refused`), carrying `source_class` and `speak_up`.

**G2 stays FAIL-CLOSED** (the invariant is non-negotiable), with three bounds: (a) a **short read timeout** (house precedent to copy at implementation); (b) the **distinct token** so a fence-read outage is attributable and countable (M3 by token); (c) the **managed-settings kill switch (§7) gains documented lever semantics** — default = fail-closed; an operator may consciously trade invariant for availability, and flipping the lever is **audited**. Honest statement of the amplification: G1's path is already DB-dependent (the instance-row read at `:3359-3361` is fatal on a blip), so the marginal amplification is bounded; at G2 the fail-closed rule is the one deliberate inversion of a house default (`:4705` "Best-effort fail-open") and is bounded to the superseded check only.

### 2.3 The typed refusal — and the missing transport (a new finding)

The wire token is **`superseded-target-refused`** (one canonical token; §6.3's `instance-superseded` must be reconciled to it — AMENDMENT 2 ratified the former). The observer-channel kinds are the **underscore** forms (`supersede_intent`, `superseded`, `supersede_skip`, `supersede_release` — `_KIND_RE = ^[a-z][a-z0-9_]{0,63}$`, `observer_channel/writer.py:352`, enforced `:705`); the commission-message `kind=` token is **hyphen-only** (`disk_inflight_detector.py:748-770`). Three surfaces, three grammars — never conflated.

**🔴 The transport gap (W3, code-verified):** `instance_messaging.py` raises only generic `RuntimeError` (`:3019`, shutdown) and `ValueError` (`:3141`); `work_notifier.py:1597` catches **bare `except Exception`** and therefore **cannot discriminate a superseded refusal from a transient DB error today**. The fence must raise a **typed exception `SupersededTargetRefused`** (carrying `source_class`) at G1, and the machine callers must branch on its type:

- **E15** (`work_notifier.py:1571`, the CAS-claim lane): on a typed superseded+machine refusal → **drop the `job_watchers` row and DO NOT compensate** (skip the UPSERT at `:1643-1654`, which runs inside `if failed_claimed:` populated only by the except arm at `:1597-1602`). Every other error class (DB error, shutdown, transient) must still reach the compensation — at-least-once is preserved for every non-superseded target.
- **E16** (`work_notifier.py:1970`, the non-claiming mission-QA lane): its except arm at `:1976-1986` currently logs "row untouched" and performs no compensation — a superseded+machine refusal must **DELETE the row** or it is re-attempted on every sweep.
- **E13** (`schedule_fire_watch.py:277-280`, `arm_creator_watch`): consult the fence **between the cap check (`:256-274`) and the `add_watch` (`:276-280`)** — a superseded creator gets **no new watch row** (sets `armed=False`; the fire still proceeds — `scheduler.py:3611-3618` already swallows arming failures). Purely additive for non-superseded creators. The `_bump(reason)` counter at `:281` needs a `superseded_creator` reason.

### 2.4 The three gates

> **⚠ SUPERSEDED by plan §7.6 (approver iteration 003) for the gates' read-error posture: G2's default is `fail_open` (NEUTRAL = today's behaviour), `fail_closed` = the audited operator OPT-IN; plan §7.6 is canonical.**

| Gate | Site | Today | Change |
|---|---|---|---|
| **G1** | `instance_messaging.py:3362-3377` (in `_prepare_enqueued_message`, def `:2931`) | flips idle/waiting_children/terminal → running (`is_terminal_revival` `:3365-3370`, flip `:3375`); PAUSED excluded `:3346-3350` | **RESTRUCTURE** — the check goes **before** the MessageQueue/Task INSERT (`:3165-3193`) so a refused message produces **no durable row**; raises `SupersededTargetRefused` |
| **G2** | `instance_messaging.py:4706-4719` (in `_process_message_with_tracking`, def `:4620`) | top-of-turn re-flip via `_revive_terminal_instance`; **fail-open** | **RESTRUCTURE** — the check runs before the revive call and **aborts the turn**; **FAIL-CLOSED** (§2.2) |
| **G3** | `manager.py:13230-13250` (`_revive_terminal_instance`, def `:13149`) | terminal test `:13230-13236`; row write `:13237-13250` (row write only) | **RESTRUCTURE** — the check runs before the write; covers the two bypass families (RDRS `report_delivery_recovery.py:1818`; the deferred leg `manager.py:16206-16210`) |

**G2 is the universal backstop:** the only production `graph.astream` is `instance_messaging.py:6430`, owned by `_process_message_with_tracking` (`:4620`), and **every** turn passes it — including `cascade_resume`, which calls `_process_message_with_tracking` **directly** at `manager.py:17285` (bypassing enqueue, so G1 does not apply; G2 does).

### 2.5 The enumeration — what the plan's table misses

The verified census: **52 real enqueue call sites + 1 indirect (`schedule_fire_notify.py:154`, bound via `getattr` at `:142`) + 1 parameter-passed (`message_processing_pipeline.py:1221`)**. Plan §3.3 B22 lists ~30. The deltas that matter:

| Entry | file:line | Class | The decisive fact |
|---|---|---|---|
| **E9** | `api.py:717` | STATUS (via E8) | the schedule-fire supervisor's **instance-bearing redrive leg** → `resume_processing_job`; NOT in §3.3 (the plan cites only the inner leg) |
| **E10** | `scheduled_fire_supervisor.py:86`, `:779-797` | STATUS | `_DEAD_INSTANCE_STATUSES=("terminated","error","failed")` — **`completed` deliberately absent** (`:80-85`); the supervisor **REDRIVES, it does not refuse** ⇒ a still-RUNNING superseded row passes the veto |
| **E11** | `scheduler.py:1477-1534` | **OPEN → exclusion** | reuse-mode `is_active` = {RUNNING, WAITING, WAITING_CHILDREN} (`:1528-1532`) ⇒ a TERMINATED/superseded target is "REUSABLE" ⇒ the fire is dispatched INTO it |
| **E13** | `schedule_fire_watch.py:277-280` | **OPEN → FENCED-AT-SITE** | arms a fresh `job_watchers` row on the **creator** at every fire; **no status gate** — a TERMINATED creator keeps getting re-armed |
| **E16** | `work_notifier.py:1970` | G1 + terminal disposition | the non-claiming mission-QA lane — absent from B22; needs the row DELETE on a superseded+machine refusal |
| **E17** | `task/repository.py:4802-4824` | **OPEN → fence in the caller** | the `heartbeat_emit_stuck` disjunct **bypasses the PAUSED/TERMINATED exclusion entirely**; caller = `task_processor.py:1855` (`claim_task` → `claim_pending_task`) — the repo is NO-EDIT (C4) |
| **E18** | `task/repository.py:1927-1962` | SITE (additive exclusion) | the boot auto-continue **candidate set** (6-status exclusion `:1946-1959`) — the *claimability* half; the turn itself is G2-covered (E19) |
| **E19** | `api.py:4231` → `auto_continue_boot_pass.py:461` | **G2** | the pass schedules `_schedule_explicit_handle_resume` → `manager.py:16578`/`:17154` → `:17285` → G2. **Plan §10.2 P-10's claim that this surface "does NOT pass through G1/G2/G3" is WRONG** |
| **E33** | `instance_ops.py:1539` (`instance_reclaim`) | SITE | the terminal-only gate `:1470-1471` PASSES a superseded (TERMINATED) instance ⇒ needs its own check |
| **E34** | `instance_ops.py:1706` (`instance_nudge`) | SITE | advisory nudge → **bare new turn** on a graphless target (`would_revive` computed `:1653-1654` but unused) |
| **E35** | `instance_ops.py:2089` → `answer_helper.py` | SITE | the ERROR/FAILED carve-out is a **free revive** of a superseded asker |
| **E36** | `job_queue.py:2372` (`job_continue`) | SITE | **COMPLETED-continue granted freely** (`:2301-2304`) — a free revive |
| **E47** | `question_pause_set.py:1078-1094`, `:1122-1138` | STATUS (window-dependent) | unreachable **once TERMINATED**, but **reachable during the record-before-terminate window** — the release must consult the record |
| **E50** | `manager.py:16578` | G2 | the promote-hold release handler re-issues a deferred resume — absent from the plan |

**Absent from B22 entirely:** `work_notifier.py:1970`, `watchover_service.py:1416`, `chart_tools.py:544`, `compare_tools.py:517`, `instance.py:1074`, `:4589`, `:4803`, `job_queue.py:3678`, `:3735`, `utils.py:769` — plus the indirect and parameter-passed sites above.

**🔴 The live-injection lane (W2, code-verified):** `set_injection` is a **turn-feeding path** absent from the fence table — `registry.py:1496`, `messages.py:621`, `instance.py:5099`/`:5206`, `instance_ops.py:1701`, `job_queue.py:3748`, `room_delivery.py:546`/`:779`/`:851`/`:936`/`:1137`, `pok_ari_seam.py:209`. A chat message to a still-RUNNING superseded predecessor (the crash-before-cancel window) takes the **live-injection lane** (`registry.py:1445-1449` requires `current_status in {"running"}` AND a live graph task; `INJECTION_ELIGIBLE_STATUSES = {"running"}`, `constants.py:960`) ⇒ the message lands **inside P's live turn** ⇒ an LLM call **after T**. The mapper auto-heal closes it **iff** the auto-heal runs at the mapper's resolution return (`mapper.py:471-477`) — which precedes the injection decision (`registry.py:1321` before `:1445`). The enumeration test must collect `set_injection` or a regression ships un-fenced.

### 2.6 The enumerated-entries test

**Where the list lives:** a **registered map module** — `daemon/services/turn_start_surfaces.py` (sibling of `supersession_guard.py`), one row per entry: `surface_id, file, enclosing_symbol, method_name, family, fence_class, source_class, reason (non-empty), gate_ref`. `fence_class ∈ {G1, G2, G3, SITE, STATUS, RECORD}`. The registry is **code, not test data**, so the runtime can also read it (metrics labels, the refusal-shape map) — a test-only list drifts from the implementation.

**How it stays honest — a THREE-LAYER census in `tests/unit/test_supersession_enumeration.py`:**

- **L1 — AST call-site census.** Walk `daemon/` + `plugins/`; collect every `ast.Call` whose callee resolves to the WATCH SET = `{enqueue_message, enqueue_message_job, _revive_terminal_instance, resume_processing_job, _process_message_with_tracking, _schedule_explicit_handle_resume, _resume_processing_background, arm_creator_watch, notify_schedule_fire, redrive_execution, set_injection, transition_status_if, update_status, graph.astream}`. **Resolution rule = the LAST segment** of the attribute chain (catches `manager.enqueue_message`, `self._manager.enqueue_message_job`, etc.). **Key = (file, enclosing function/class NAME, method name) — never a line number** (POK `pin-01-cite-by-name-not-line`).
- **L2 — indirect-dispatch census.** Resolve (a) a local name bound to `getattr(<x>, "enqueue_message_job"|"enqueue_message")` (catches `schedule_fire_notify.py:142`→`:154`); (b) a **function parameter** named `enqueue_message`/`enqueue_message_job` (catches `message_processing_pipeline.py:1221`).
- **L3 — literal-string net.** A text scan for the watch names across `daemon/` + `plugins/`; every hit must be in a file the registry names, or the registry carries an explicit `EXEMPT` row with a reason. The safety net for `**kwargs` dispatch and dynamically built names.

**Assertions:** (1) every collected site is registered; (2) every registered row is still present (staleness ⇒ FAIL); (3) every row's `fence_class` is in the closed vocabulary and `reason` is non-empty — **a row that cannot cite the exclusion/release that makes it safe is OPEN by definition**; (4) `graph.astream` resolves to exactly ONE site (`instance_messaging.py:6430`); (5) `STATUS`/`RECORD` rows MUST cite a specific exclusion/release token in `reason`.

**Mutation evidence:** per-entry mutation is not achievable at 52 rows — the defensible contract is **one mutation per fence CLASS plus one presence mutation per registered row family** (`P-ENUM-ADD`, `P-ENUM-DEL`, `P-ENUM-FLIP`, `P-ENUM-INDIRECT`; plus `P-FENCE-G1/G2/G3`, `P-FENCE-BOOT` (E18), `P-FENCE-CLAIM` (E17), `P-FENCE-ARM` (E13), `P-REFUSAL-TYPE` (the typed exception)). The pack's Mutation→test table must **say so** rather than imply 52 mutations. **Known residual:** a call built by string concatenation across modules can evade the AST — state the scope ("`daemon/` + `plugins/`; `scripts/` never starts a daemon turn") rather than claim completeness.

### 2.7 Write amplification

Log + counter always (M1/M3, cheap). An audit row per refusal **only on tool/HTTP surfaces** (low volume; `write_refusal` at `repository.py:284-318`). Internal fan-out produces "no enqueue + dropped record + log line" — **coalesced by (instance, surface) window**. This bounds a message flood to O(1) audit rows per (instance, surface) per window plus O(n) log lines. **The bound must be pinned** in §10's test enumeration or a flood silently writes rows.

---

## 3. C — The crash matrix

### 3.1 The matrix (Shape A steps × events)

| # | Step | Crash BEFORE | Crash AFTER | Daemon restart | Concurrent chat msg | Concurrent 2nd `/new` |
|---|---|---|---|---|---|---|
| S1 | Read intent (`registry.py:1249`) | nothing to heal; user retries | — | — | — | — |
| S2 | Resolve P (`registry.py:1254` / `mapper.py:408`) | nothing to heal | — | — | — | — |
| S3 | Classify P (`scheduling_service.py:680-690`) | nothing to heal | — | — | — | — |
| S4 | Mint S unbound | **orphan S** (idle, v=1, no msg/task → husk candidate); /new did not happen; user retries | same orphan; no record | same | same | same |
| S5a | **Tombstone** (record commit) | no fence; P alive; /new did not happen | **P fenced; binding still names P; P possibly RUNNING** (if the terminate threw) — **window case (i)** | record survives (PG durable); P fenced | **auto-heal (preferred) or loud (fallback)** — §3.2 | resolves CURRENT binding = S and supersedes S; both CAS the row; the loser re-reads (§2.4) |
| S5b | P-scoped teardown → TERMINATED | **P RUNNING-but-fenced**; auto-continue selector sees RUNNING → E18 exclusion must fire; **the zombie reaper (`job_queue_service.py:2394`) may select it → terminate_instance → child cascade → D8 violated**; the reconcile must complete the teardown | P TERMINATED; tombstone pending | record + TERMINATED survive | G1 refuses (machine: drop+log+count) | same |
| S5c | Re-point binding → S (CAS) | binding still names P; P fenced → auto-heal on next message | binding → S; tombstone pending | record + binding→S survive | auto-heal is a no-op (row already at S) | 2nd `/new` reads S → supersedes S |
| S6 | Release handles R1–R16 | some handles live; reconcile re-runs idempotently | all released; tombstone pending | record + handles survive | G1 refuses | same |
| S7 | Settle (pending→committed) | tombstone pending → reconcile settles | done | done | G1 refuses | same |
| S8 | Confirm S + opening-context (`registry.py:1342-1347`, `context_messages.py:2608`) | the user never saw the confirmation; /new appears to have failed | done | done | — | — |

### 3.2 Case (i) — crash after the tombstone, before the re-point: the auto-heal

**WHERE the ingress detects it.** The chat ingress is `registry.py:1157` (`_handle_message`) → `mapper.get_or_create_instance` (`:1321`) → `get_mapping` (`mapper.py:296-323`) → `_mapping_instance_exists` (`:248-294`) → **returns `mapping["agent_instance_id"]` at `mapper.py:477`**. The plan's §3.7 anchor `:248-294` is the **existence check** (a bool helper) — the auto-heal must live at the **resolution return** (`mapper.py:471-477`), *after* the existence check. The existence check **fails open** (`:284-294`); the superseded read must be a **separate read that fails closed** for chat traffic.

**HOW the re-point is completed.** Read the supersessions row for P; if **fenced AND a successor exists AND the record's binding key == the `(source_id, external_user_id)` being resolved** → complete the re-point and route to S. The **binding-key match guard is mandatory** — without it a self-alarm row `(schedule_id, schedule_id)` would be re-pointed to a chat successor. The re-point MUST be the new in-place `repoint_instance_mapping` UPDATE — **never** `create_instance_mapping` (`repository.py:1221-1280`), whose wholesale `mapping_metadata` replacement (`:1262-1270`) would drop `bound_to_caller`/`caller_instance_id`/`source` (`self_alarm.py:968-982`) and re-open the E1 stranger-spawn door (`mapper.py:442-462`).

**CONCURRENCY with Phase 2's own re-point.** Both use a CAS on the expected predecessor: `UPDATE instance_mappings SET agent_instance_id=:S WHERE source_id=:sid AND external_user_id=:euid AND agent_instance_id=:expected_P`. If Phase 2 already re-pointed, the auto-heal's CAS matches 0 rows → **re-read** and route to the current target. If the auto-heal wins, Phase 2's CAS matches 0 rows → treat "already re-pointed to S" as success. **The loser re-reads, never overwrites.** (The row lock `SELECT … FOR UPDATE` does not exist today — `get_instance_mapping` at `repository.py:1282-1293` is a plain read; the CAS alone is sufficient for correctness.)

**LOUD fallback (no successor).** 🔴 **The loud path CANNOT be a bare exception from the mapper:** `registry._handle_message`'s generic except arm (`registry.py:1678-1683`) swallows non-inject/non-timeout exceptions — a mapper-raised refusal would be a **silent drop**, the exact violation of the pin. The design: the mapper raises a **typed `SupersededBindingRefusal`** (house precedent `BoundCallerRefusal` at `mapper.py:90-130`); the registry catches it **explicitly before the generic arm** and performs an explicit `adapter.send(OutgoingMessage(...))` — the same shape as the `/new` confirmation at `registry.py:1342-1347` — with the spool row marked `enqueued` afterwards so a redelivery is a dedup, not a repeated error. **User-visible text:** "session superseded by `<S-id>` — your message was not delivered, please resend" (or "session superseded; please retry" when no successor exists).

**THE PIN:** a chat message arriving inside the window **REACHES THE SUCCESSOR** or the user sees an **EXPLICIT ERROR**; silently dropped user messages = **exactly ZERO** (§10.2 P-17; mutation P-NO-SILENT-DROP).

### 3.3 Case (ii) — crash after the tombstone, before the releases

**What the reconcile sweeps.** Pending supersessions rows (record-keyed — §9.2's structural fact holds: no boot pass finds a TERMINATED instance by status; the boot reconciler and auto-continue select `status='running'` only, the husk lane needs `idle`, the stale-pause sweep needs PAUSED+age, the message-queue retry re-drive skips TERMINAL).

**The schedule fire landing in the window.** The fire is refused at G1 (machine-sourced → drop+log+count): the reuse-mode resolution (`scheduler.py:1477-1534`) resolves to P (a TERMINATED row is not active → treated as REUSABLE → the fire is re-dispatched INTO P) → `enqueue_message_job` → G1 refuses **before** the MessageQueue/Task insert. **No durable delivery row is created for a fenced target after the tombstone.** But the **failure leg** (`scheduler.py:2705-2721`) records the execution FAILED and re-arms, and `_open_episode()` (`:2713`) **dirties the carrier's `_defer_since`** even though nothing was delivered.

**The real hazard: the DEFERRED DELIVERY created BEFORE the tombstone** — a durable pending delivery already queued as P's next turn (a `message_queue` row + `task` row + carrier `_defer_message_id` + a `schedule_executions` row with `status='deferred'`). It is fenced at **claim-time** by the status exclusion (`task/repository.py:4822-4823` excludes PAUSED/TERMINATED — unless the `heartbeat_emit_stuck` disjunct bypasses it, E17) and at **turn-start** by G2 — but the rows still need sweeping.

**The exact sweep point — and the corrected release order.** The reconcile's release run for P must: **(R5) disarm FIRST** (so no new fire can create a new deferral) → **(R13)** clear the carrier (`_defer_gen`/`_defer_message_id`/`_defer_count`/`_defer_since` — `_defer_message_id` names a now-deleted message and the next fire would COALESCE into it, `scheduler.py:2576-2581`) + terminalize `schedule_executions` rows with `instance_id=P` and status ∈ {deferred, triggered, dispatched} (`schedule_executions.instance_id` IS populated for the deferred lane — `scheduler.py:2605` — so the sweep CAN key on it) → **(R2/R14)** delete the stale durable delivery rows (`message_queue` + `task`). **Plan §4.2's order (R2/R14 first, R5 last) is BACKWARDS** — it leaves a window where a fire lands after the rows are deleted but before the disarm, re-dirtying the carrier.

### 3.4 Shape A — the ruling

**S4 (mint S unbound) precedes S5a (the tombstone).** Rationale: D-05 (tombstone + re-point as one logical act) is impossible without S's id; §2.2's own "Phase 1 — INTENT + tombstone, BEFORE the terminate"; §2.10's "the fence must be visible at the same instant as the routing move"; and the auto-heal needs `successor_instance_id` in the record to be the **normal** path rather than a permanent loud-fallback. **Strike §2.10's "D4 ordering (normative, unchanged)" line** — it contradicts §2.3's S4 and §2.2. The orphan-S risk (a crash between S4 and S5a) is bounded: the orphan is a husk-class row (idle, v=1, no msg/task) that the husk lane already handles, and `/new` simply did not happen (the user retries).

---

## 4. D — The mid-turn stop (D5)

### 4.1 The primitive — NOT `pause_instance_cascade`

The stop reuses **only the three cancel primitives** inside `pause_instance_cascade`'s per-node loop: `cancel_by_instance(node_id, CancellationReason.USER_STOPPED)` (`instance_lifecycle.py:3868-3870`), the graph-task cancel (`:3875`/`:3888`), and `clear_injection(node_id)` (`:3907`). `CancellationReason.USER_STOPPED` (`cancellation.py:10-17`, at `:17`) is reused so **no new enum member** is added (the finer cause rides the audit row).

**It must NOT call `pause_instance_cascade` wholesale**, because that function: (a) writes `status=PAUSED` via the batched UPDATE (`:6142-6160`); (b) **cascades to ROOT by default** (`cascade_to_root=True` at `:3632`, `:3750` — which would PAUSE P's descendants, violating D8); (c) records `pre_pause_status` in an **in-memory dict only** (`:3809`, `:3923` — persisted only into the question-pause-set metadata when `suspension_reason == AWAITING_ANSWER`, `:4053-4065`). The plan's §1.3.1 citation "records `pre_pause_status` (`:3917-3923`)" is misleading — there is **no durable `pre_pause_status` column**. The mid-turn stop is therefore a **NEW P-scoped primitive** (the three cancel lines) followed by the **P-scoped teardown writing TERMINATED directly**.

### 4.2 The PAUSED trap — and its resolution

**Verified concretely:** if the row rests at PAUSED, `resume_instance` (`instance.py:6629`) → `resume_processing_job` → `_schedule_explicit_handle_resume` → `_resume_processing_background` → `_process_message_with_tracking` → `graph.astream` — **a NEW LLM TURN** on the superseded instance. `_resume_cascade_db_sync` (`instance_lifecycle.py:6690-6701`) flips PAUSED→RUNNING **before** the turn, so the row is RUNNING even if G2 later refuses. HTTP POST /messages (`messages.py:413-450`) auto-resumes a PAUSED target → the same path. The F2 liveness gate (`manager.py:16346`) refuses only TERMINATED/COMPLETED/ERROR/FAILED — **PAUSED passes through**. So plan §3.3 B9's reasoning ("a superseded instance is TERMINATED, not PAUSED, so the resume path is mostly inert") holds **only if the row never rests at PAUSED** — which the plan does not guarantee.

**Resolution (three parts):** (1) the P-scoped stop + teardown writes TERMINATED directly — the row never rests at PAUSED, so B9's premise holds mechanically; (2) **additionally fence the resume path** (B9 must consult the fence — belt-and-braces); (3) G2 stays **fail-closed** (§2.2). Note: `terminate_instance` DOES handle a PAUSED row (its guards at `:2819`/`:5539` use TERMINAL_STATUSES only — PAUSED proceeds and the DB band writes TERMINATED at `:5627-5642`), but the row's `paused_at` is not cleared by the terminate band's UPDATE (minor hygiene).

### 4.3 Ordering, crash-mid-cancel states, and the reconcile's FOUR-step job

**Record-before-cancel (Phase 1 S5a):** the tombstone is written BEFORE the cancel, so a crash mid-cancel cannot leave a RUNNING row with no tombstone.

**Crash AFTER the tombstone, BEFORE the cancel:** P is still RUNNING with a live graph task — the in-flight turn **keeps making LLM calls after T**, violating D5's "zero LLM calls after T" in that window. The reconcile must **cancel + teardown + release** — but **§9.1's three-step job (FIND → release → SETTLE) does NOT include the terminate/cancel re-run that §9.3 promises** ("completes the termination + the release"). P-4's property ("after the boot half, the released-handle receipt is complete") does not require the row to be TERMINATED — so **P-4 passes even with P left RUNNING**. That is a real hole. **The reconcile's job is FOUR steps: FIND pending → complete the P-scoped teardown (status→TERMINATED + cancel) → re-run the releases idempotently (corrected order) → SETTLE.** §9.1 must be amended to match §9.3 and P-13(c) (body-vs-ledger disagreement; the body wins — POK `plan-body-ledger-agreement`).

**Crash AFTER the cancel, BEFORE the teardown write:** P is still RUNNING (status write not done) but the graph task is dead. On restart, the auto-continue **candidate set** (`task/repository.py:1946-1959` — RUNNING is not excluded) would re-drive P's checkpoint → a NEW LLM turn. E18's additive exclusion covers it — but its **"where" is unresolved**: the selector lives in `task/repository.py` (NO EDIT per C4/§11.3), so the exclusion must land in the **caller** — `auto_continue_boot_pass.py` — which is **NOT in the §11.3 ownership map**. The `boot_consistency_reconciler` (`api.py:4301`, selects `status='running'` only) is a second boot-recovery candidate for a fenced RUNNING row — also absent from the map. **A file-ownership gap the plan must close.**

**The zombie reaper hole (B25):** B25 asserts "a superseded row is NEVER selected" because the scan's terminal CSV contains `terminated`. **In the crash window the row is RUNNING and IS selected** (`instance/repository.py:2664`, `status NOT IN terminal_csv`) → `job_queue_service.py:2394` calls `terminate_instance` → **child cascade → D8 violated**. Fix: the reconcile completes the teardown before the reaper can select (the four-step job), and/or the scan gains an additive superseded exclusion consulting the record.

### 4.4 The cost

The in-flight turn dies at the **cooperative cancellation boundary** — the request registry's `cancel` (`request_registry.py:79-105`) cancels the asyncio task and signals the cancellation token; LangGraph checkpoints at node boundaries, so **work up to the last checkpoint survives but is NOT carried to the successor**. Surfacing: the audit row's `before_snapshot` carries the cancelled turn's `work_id` + reason; a log line + a counter; the successor's opening-context line (§2.8, `context_messages.py:2608`) names that the predecessor's in-flight turn was stopped at T (`work_id=…`). **Plan Open item #6 ("cancel or allow to finish") is decided by the invariant: CANCEL is required** — close it in the plan.

---

## 5. E — The standing-duty classifier on the REAL row

### 5.1 The real schema (verified)

`source_configs` (`daemon/repositories/source/models.py:99-119`): `source_id, source_type, name, config(JSONB), credentials, enabled, autostart, status, error_message, created_at, updated_at`. **NO `armed`, NO `recurrence`, NO `chain`, NO `creator_instance_id` column** — all four are `config` JSONB keys. `instance_mappings` (`:138-176`): `UNIQUE(source_id, external_user_id)` (`:142-147`), `agent_instance_id` (`:152`), `mapping_metadata` JSONB (`:156-159`). `is_armed(enabled, status) = bool(enabled) and getattr(status,"value",status) not in {"cancelled","stopped"}` (`scheduling_service.py:680-690`). `SourceStatus` members: `stopped, starting, running, error, cancelled` (`models.py:20-33`). `instance_mode` has exactly **TWO** values: `new_instance` | `reuse_instance` (`scheduling_service.py:124`, `_VALID_INSTANCE_MODES`; `models/schedule.py:13-17`).

### 5.2 The predicate (ruling R-3)

```
STANDING_DUTY(I) ⇔ ∃ arm A (source_configs.source_type='scheduler') such that
    is_armed(A.enabled, A.status)                       # scheduling_service.py:680-690
AND LIVE(A)                                            # the liveness conjunct — NOT implied by is_armed
AND B1(A, I):  instance_mappings(source_id=A.source_id, external_user_id=A.source_id)
               → agent_instance_id == I                # scheduler.py:1503-1506, :1528-1534
```

```
LIVE(A) ⇔ A.status ∈ {'running','starting'}            # 'error' is NOT live (case g)
        AND ( A has a chain block                      # self-rescheduling ⇒ fires again
              OR A.config['schedule']                  # cron ⇒ fires again
              OR A.config['run_at'] > now              # a future one-shot
              OR A.config['interval_seconds'] )        # interval ⇒ fires again
        AND NOT past-the-lateness-cap                  # a wedged one-shot is dead
```

The lateness cap is computable with **no new column**: `run_at <= now` → `cap = SchedulingConfig().one_shot_max_lateness_seconds` (`daemon/sources/adapters/scheduler.py:1348-1380`, the cap read at `:1354`; the field `daemon/config.py:4032-4037`, env `ENSEMBLE_SCHEDULING_ONE_SHOT_MAX_LATENESS_SECONDS`). `cap is None` means UNLIMITED and the arm still fires (`:1350-1351`, `:1362-1380`) ⇒ `LIVE = cap is None OR (now - run_at) <= cap`. Label it **`liveness=proxy`** (matching the plan's `cadence=proxy` discipline). **Do not read `recurrence`** — it cannot express a self-re-arming one-shot.

### 5.3 The three carriers — and the ruling on B2

| Carrier | What it is | In the predicate? |
|---|---|---|
| **B1** — the reuse-mode mapping row | `instance_mappings(source_id=A.source_id, external_user_id=A.source_id) → agent_instance_id` (`scheduler.py:1503-1506`). The self-alarm row is **exactly this key shape** (`self_alarm.py:900` `_bind_schedule_to_caller` is the ONE writer; `source_id=source_id, external_user_id=source_id` at `:968-982`) — `bound_to_caller`/`caller_instance_id` are metadata **sub-flags**, not a separate carrier | **YES** — the only carrier |
| **B2** — the creator key | `config['creator_instance_id']` (`scheduling_service.py:1179-1180`) — a **notify** carrier (the creator is woken by the fire's terminal event, `schedule_fire_notify.py:142-160`), not a fire carrier | **NO** — a wake-carrier to RELEASE |
| **B3** — the per-fire armed watch | a `job_watchers` row minted on the creator at every fire (`schedule_fire_watch.py:277-280`) — **re-arms on a TERMINATED creator** (no status gate) | **NO** — a wake-carrier to RELEASE (and the E13 arming-site fence stops the re-arming) |

**Ruling: B2 OUT of STANDING_DUTY.** Keeping B2 in would make a chat instance that merely **created** a schedule non-supersedeable — contradicting the front door's "supersede AT MOST the binding's CURRENT instance". Under B1-only, a **creator-only** chat instance gets superseded and its creator watches (B3) are released. **No fourth carrier exists** (verified: the deferral carrier holds NO instance id — its four `_defer_*` keys pin a pending MessageQueue row to the same B1 target; `schedule_executions.instance_id` is a record, not a binding; the mapper returns the B1-mapped instance when present, `mapper.py:471-477`, and creates none, `:479-543`).

### 5.4 The stability table

| case | predicate says | correct? | why |
|---|---|---|---|
| (a) re-armed one-shot (`recurrence='once'` + `chain`) | NOT standing-duty (no B1: `instance_mode='new_instance'` ⇒ no binding) | ✅ | fires into a **fresh** instance each time. **But the plan's §5.6 example is factually wrong**: the chain row is **WEEKLY** (`maintenance_seed.py:147` `CHAIN_MODE="weekly-random"`; `DERIVED_CHAIN_RECURRENCE="weekly (windowed)"`, `scheduling_service.py:584`; `_rearm_chain_row` picks the next weekday-D, `scheduler.py:1143-1157`) — not hourly; and the cited anchor `scheduler.py:538-545` is a comment + `self._chain_config = None` (the real detection is `:801-806`) |
| (b) `daily`/`weekly`/`cron` | standing-duty **iff** B1 | ✅ | recurrence is irrelevant to the predicate — the plan is right that `recurrence` must never be read |
| (c) DISABLED (`enabled=False`) | NOT standing-duty | ✅ | cannot fire |
| (d) FIRED-BUT-UNCONSUMED | standing-duty | ⚠ **partly** | correct for a *recurring* row; a **one-shot** whose `run_at` has passed reads standing-duty but will never fire again — `is_armed` does not look at `run_at`. False positive **unless `LIVE(A)`** |
| (e) next run IN THE PAST | standing-duty | ⚠ **false positive** | the lateness cap may still fire it within the cap; beyond the cap the row is **SKIPPED** (`scheduler.py:949-993`) — a **wedged** row that reads armed forever. `is_armed` ≠ "will fire again" |
| (f) CANCELLED (`status='cancelled'`) | NOT standing-duty | ✅ | |
| (g) **ERRORED** (`status='error'`) | standing-duty | ❌ **false positive** | the adapter is dead; `error ∉ {cancelled, stopped}` ⇒ `is_armed` is True. `LIVE(A)`'s `status ∈ {running, starting}` excludes it |

### 5.5 The corrections this forces on the plan

1. **R15 names a non-existent key.** `wake_target_instance_id` is a **tool-response** key (`self_alarm.py:1286`, `:1437` — `"wake_target_instance_id": wake_target` inside `return {...}`), never a stored `source_configs.config` key. The persisted binding is the **B1 `instance_mappings` row**. R15 must be re-worded to B1; its "NEEDS-NEW list" is the B1 list (`get_instance_mapping_by_instance` at `source/repository.py:1295-1304` returns `.first()`, unfiltered — an instance can hold both a chat mapping and a self-alarm mapping under different unique keys).
2. **§5.6's worked example is wrong** (weekly, not hourly; the anchor is a comment block).
3. **§5.2 undercounts the carriers** — three (B1/B2/B3), and B3 re-arms on terminated creators (E13).
4. **`is_armed` is not "will fire again"** — cases (d)/(e)/(g) are false positives that would **skip a legitimate `/new`**. The `LIVE(A)` conjunct is required.

---

## 6. F — The read surface

**The five classes** (current · superseded · standing-duty · legacy-zombie · husk) are **derived at read time, never persisted** as a second source of truth (a denormalised marker in `instances.instance_metadata` is rejected; it may only ever be a stale-positive cache):

| Class | Predicate | Read |
|---|---|---|
| **current** | `instance_mappings.agent_instance_id` for `(source_id, external_user_id)` (`source/models.py:138-176`, `:152`) | `get_instance_mapping` (`source/repository.py:1282-1293`) — **status-blind** (`mapper.py:248-294`, `:477`) |
| **superseded** | a row exists in `instance_supersessions` with `predecessor_instance_id = I` | the §1.6 indexed read |
| **standing-duty** | §5.2's predicate (B1 + is_armed + LIVE) | derived from `source_configs` + `instance_mappings` |
| **legacy-zombie** | chat-origin ∧ ¬current ∧ ¬standing-duty ∧ ¬superseded | a composition of the three reads above |
| **husk** | `status == idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task` | `never_dispatched_state_expr()` (`instance/repository.py:184-204`) — **standing-duty wins on conflict** (§5.5) |

**The per-instance read shape:** `chat_binding`, `superseded_by`, `superseded_at`, `class`, `arms[]` (with cadence — a **proxy** from the fire history, `schedule_executions`, `source/models.py:234-246` — and next fire), `released_handles`. **Carrier correction (W1):** the plan's §6.5.1 cites `daemon/tools/instance_read.py:2609` ("beside audit_pending") — but `:2609` is inside `_build_capacity_summary` (the **global** summary). The per-instance fields belong in the **`instance_get` payload at `:1130-1167`**. The arms owner projection rides **Carrier A** (`instance_mappings` + `config["creator_instance_id"]`, `self_alarm.py:979`, `scheduling_service.py:1178-1180`) — never the agent-facing listing, which exposes no owner instance (`tools/scheduling.py:206`, `_full_doc_` `:353-379`). **Who reads it:** the front door's per-instance listing (the census tool, §12), a new tool, the board. **Read = a direct indexed read at read time — no cache.**

---

## 7. G — The trade-off matrix (house contract)

Axes: **Complexity** (cognitive + operational load) · **Scalability** (as load/data/teams grow) · **Maintainability** (evolve, debug, onboard) · **Risk** (what can go wrong; reversibility) · **Cost** (infra + dev effort + opportunity cost).

### (1) Record home

| Option | Complexity | Scalability | Maintainability | Risk | Cost | |
|---|---|---|---|---|---|---|
| Single `instance_ops_audit` row (JSONB-stuffed) | Low (no migration) | **Low** (unindexable; a shared append-only ledger) | **Low** (an opaque JSONB contract; no CHECKs; per-handle state unqueryable) | **High** (the two routing facts blind; the reconcile scan unindexed) | Low | |
| Dedicated table alone | Med | High | Med (loses the ledger's act/provenance machinery + existing readers) | Med | Med (one migration + model + repo) | |
| **CLEAN SPLIT (ledger ACT rows + dedicated table)** | Med | **High** (partial indexes; small table) | **High** (each table one job; CHECK-enforced vocabulary) | **Low** | Med (one migration + model + repo + readers) | **◀ RECOMMENDED** |
| Board note | Low | Low | Low | **Critical** (not durable/queryable per instance) | Low | |
| Mission/job row | Med | Low | Low | **High** (job-scoped, not instance-scoped; no in-flight per-instance read) | Med | |

**Reason:** capacity, not migration count — the ledger cannot carry the successor id or the binding key as first-class columns, and JSONB-only defeats the feature's whole point (queryable routing facts).

### (2) New `InstanceStatus` member vs an orthogonal durable record

| Option | Complexity | Scalability | Maintainability | Risk | Cost | |
|---|---|---|---|---|---|---|
| New `InstanceStatus` member | **High** (36 census sites × 3 set shapes) | n/a | **Low** (every future terminal-set copy must remember) | **Critical** — terminal membership AUTHORISES a flip (`instance_messaging.py:3365-3375`; `manager.py:13205-13235`): adding `superseded` **REVIVES** the fenced row | High | |
| **Orthogonal durable record** | Med | High | **High** (one predicate; the sets stay untouched) | **Low** | Med | **◀ RECOMMENDED** |

### (3) One shared predicate vs per-site guards

| Option | Complexity | Scalability | Maintainability | Risk | Cost | |
|---|---|---|---|---|---|---|
| Per-site guards (52 × bespoke) | **High** | Med | **Low** (drift) | **High** (a missed site = a leak) | High | |
| **One shared predicate + a registered enumeration** | Med | High | **High** (one home; the census test enforces registration) | **Low** | Med | **◀ RECOMMENDED** |

### (4) Drop-and-release vs transfer-on-successor

| Option | Complexity | Scalability | Maintainability | Risk | Cost | |
|---|---|---|---|---|---|---|
| Transfer-on-successor | **High** (re-bind every handle to S; S has no context) | Med | Low | **High** (the event flood on an instance with no context — the exact failure the leader named) | High | |
| **Drop-and-release** | Med | High | **High** | **Low** | Med | **◀ RECOMMENDED** |

### (5) Fence at the funnel only vs funnel + enqueue prelude + revive write

| Option | Complexity | Scalability | Maintainability | Risk | Cost | |
|---|---|---|---|---|---|---|
| Funnel only (G2) | Low | Med | Med | **High** (durable rows sit on a superseded instance; the enqueue prelude flips the row to RUNNING before the funnel; queued rows are counted live) | Low | |
| **All three (G1 + G2 + G3)** | Med | High | **High** | **Low** | Med | **◀ RECOMMENDED** |

---

## 8. H — Kill criteria and the leak-reopen map

### 8.1 What would mean the fence is NOT holding

**Signals (on the predecessor I, after T):** (1) a `message_queue` row with `instance_id=I` and `created_at > T` — G1 must produce **no durable row** (the refusal precedes the insert at `instance_messaging.py:3165-3193`); (2) a `task` row for I transitioning to `running` after T (the claim gate `task/repository.py:4822-4823` + the `heartbeat_emit_stuck` bypass); (3) a **checkpoint write** on I's thread after T (the only production `graph.astream` is `:6430`); (4) `instances.status` flipping back to `running` for I after T (G1 `:3375`, G3 `manager.py:13237`, or the resume cascade `instance_lifecycle.py:6690`).

**Demote `last_activity_at` to a noisy proxy:** besides `instance_messaging.py:3515` and `manager.py:13240`, it is bumped by `child_reports.py:1952`/`:6188`, `error_reporting.py:335`, `job_feedback_observer.py:3834`/`:4712` **without any turn** — the plan's §1.1 writer list is incomplete. `version` is likewise weak (every enqueue bumps it). **Use the message_queue/task/checkpoint/status-flip signals.**

**Property violated:** the invariant ("no new LLM turn after T") — and, granularly, G1's no-durable-row property and G2's turn-start property.

**Which test fails FIRST:** a NEW enqueue caller that bypasses G1 → the **enumeration census** (a static AST source-scan) fails at **CI time**, before any runtime test — the earliest detector. Then: a behavioural leak in a known surface → P-1; a swallowed message in the two-phase window → **P-17**; a crash-window leak → P-4/P-13; a non-superseded behaviour change → P-2 (a control, not a detector).

### 8.2 Where a future engineer re-opens the leak (and the guard)

1. **A new enqueue caller that bypasses G1** — the most likely. Guard: the enumeration census (§2.6) must collect **`set_injection`, `transition_status_if` (`manager.py:17650`), and `update_status` (`repository.py:2032`)** in addition to the enqueue/revive names — these three are the real bypass surface, and the live-injection lane is a turn-feeding path (§2.5).
2. **A new revive site.** G2 is the universal backstop — but it is **fail-open today** (`instance_messaging.py:4705`); the inversion to **fail-closed** is load-bearing. Guard: the census collects `_revive_terminal_instance`/`resume_processing_job` and the runtime tests assert G2 is fail-closed.
3. **The husk lane's redispatch (B23) and the scheduler's reuse-mode (B16/B24).** The reuse-mode resolution treats a TERMINATED row as REUSABLE (`scheduler.py:1528-1532`). Guard: P-16 + the reuse-resolution exclusion (E11).
4. **The reconcile itself — the most dangerous re-open.** If a releaser is **wake-shaped** and not suppressed (R8's `release_question_paused_set` **enqueues a wake**, `question_pause_set.py:859-889`), the reconcile would **START a turn on the fenced instance**. The plan carries **two contradictory instructions** — §4.4(b) "wake-suppressed mode" vs §9.4 "CLEAR, never RELEASE". **Ruling: clear-only everywhere** (§9.4) — `clear_question_pause_marker` (`question_pause_set.py:757`, wake-free) already exists; drop the wake-suppressed-mode parameter from R8 (it would also change a shared function's behaviour). Guard: P-15 + the wake-suppressed (now: clear-only) mode.

---

## 9. I — The carry-out costs (the tile)

1. **The migration.** ONE new `daemon/migrations/versions/*.sql` (UP: `CREATE TABLE IF NOT EXISTS` + 3 indexes incl. 2 partial; DOWN: `DROP INDEX` × 3 + `DROP TABLE`) — **additive + reversible**; PG at boot via `SQLModel.metadata.create_all` (`manager.py:1291`) + the SQLite-only runner (`:1296`); the version prefix unique at stage time (`runner.py:29-46`); the model registered in the manager's late-import block; the **status CHECK mirrored model-side, byte-identical to the DDL** (the husk precedent) with a **model↔DDL equivalence pin**.
2. **The metrics vocabulary.** The **F26 family route** (`register_family_metric` in a `w<N>.py` wiring module; the module's import IS the registration — `metrics_query/wiring/registry.py:74-150`, `wiring/__init__.py:26-33`); counters M1–M4; `SUPERSEDE_OUTCOMES` **imports** the five ledger outcomes from `repository.py:59-64` (never a hand-copied tuple). **NO `VOCABULARY_VERSION` bump** (12 stays, `checkpoint_metrics.py:301`) **unless** the census tool registers a new **privileged tool category** — then 12→13 **and** the regenerated `.agents/shared/metrics/tool-categories.json` land in the **same commit** (`tests/unit/metrics/test_metrics_family_adjudication.py:1013-1056`).
3. **The typed tokens — three surfaces, three grammars.** Observer channel: `_KIND_RE = ^[a-z][a-z0-9_]{0,63}$` (**no hyphen**, `observer_channel/writer.py:352`, enforced `:705`) → `supersede_intent`, `superseded`, `supersede_skip`, `supersede_release`. Wire refusal token (hyphen): **`superseded-target-refused`** (one canonical token — reconcile §6.3's `instance-superseded`) **+ `supersession-read-failed`** (the read-error variant). Commission-message `kind=` token: **hyphen-only** (`disk_inflight_detector.py:748-770`). The tokens are deliberately **NON-cleanup** (not in `CLEANUP_KIND_TOKENS`).
4. **The seal/pin lane.** **NO prompt-artifact edit** (D-44) — no Ari prompt change, **no seal re-pin**; the act's `_full_doc_` carries the rule and the opening-context line is a runtime context block. New pins: the enumeration census test + its pack row (`chat_bound_supersession_enumeration_unit_test`, append-only); `P-FENCE-ARM`, `P-REFUSAL-TYPE`, `P-FENCE-CLAIM`, `P-FENCE-BOOT`; the model↔DDL pin; the crash-matrix pins (P-17, P-NO-SILENT-DROP, P-4/P-13).
5. **D15 portability.** The reconcile runs on the **P4 polling/event core** (`api.py:4474-4516`, the husk-recovery model) — never hand-wired `asyncio.create_task` or `MaintenanceService.register`; **no new Linux/systemd//proc assumptions** in daemon logic; schema additive + reversible only; **Postgres is the durable tier** (RAM is never the source of truth).

---

## 10. The consolidated delta list — what the plan gets wrong or leaves fragile

Severity: 🔴 blocks the invariant as written · 🟡 significant, must land before ship · 🟢 improvement.

| # | Sev | The plan's claim | The evidence | The correction |
|---|---|---|---|---|
| 1 | 🔴 | §3.3's fence table (26 rows, ~30 enqueue callers in B22) is the census | **52 real enqueue sites** + 1 indirect + 1 parameter-passed; 10 named sites absent from B22; E9/E13/E16/E31/E32/E37/E38/E39/E50 absent | Adopt the registered enumeration (§2.6); add the missing rows |
| 2 | 🔴 | The refusal is a typed token returned structurally | **No typed refusal exception exists** — `instance_messaging.py` raises generic `RuntimeError`/`ValueError`; `work_notifier.py:1597` catches bare `except Exception` | Raise a typed `SupersededTargetRefused` at G1; machine callers branch on it (E15 drop-no-compensate, E16 delete-row, E13 don't arm) |
| 3 | 🔴 | §2.2/§2.3/§2.10 agree on the two-phase ordering | They **disagree** on whether the successor exists at the tombstone | **Shape A**: S4 before S5a; strike §2.10's "D4 ordering (normative, unchanged)" |
| 4 | 🔴 | §9.1's reconcile = FIND → release → SETTLE | Omits the **teardown re-run** §9.3 promises; P-4 passes with P left RUNNING; the zombie reaper can then select it (B25 false in the crash window) | The reconcile is **FOUR** steps: FIND → complete teardown → releases → SETTLE |
| 5 | 🔴 | §3.3 B17: "refused at G1 and dropped + logged" | Contradicts §2.10/§3.7 (already rewritten) | B17 → "auto-heal preferred, loud fallback, never silence" |
| 6 | 🔴 | §2.9: the stop uses "the pause-cancel semantics" | `pause_instance_cascade` writes **PAUSED**, **cascades to root** (violates D8), records `pre_pause_status` **in memory only**; a PAUSED row is revivable by `resume_instance`/POST /messages | A **new P-scoped primitive** (the three cancel lines) + the teardown writing TERMINATED; **additionally fence the resume path** |
| 7 | 🔴 | §3.7 anchors the auto-heal at `mapper.py:248-294` | That is the **existence check** (a bool); the resolution returns at `:471-477`; the **binding-key match guard** is missing | The auto-heal at `:471-477` + the binding-key guard + `repoint_instance_mapping` (CAS), never the wholesale upsert |
| 8 | 🔴 | The loud path can be a mapper-raised refusal | `registry.py:1678-1683` **swallows** non-inject/non-timeout exceptions → a silent drop | A typed `SupersededBindingRefusal` caught **explicitly** before the generic arm + an explicit `adapter.send` (the `/new`-confirmation shape) |
| 9 | 🟡 | R15: `wake_target_instance_id` is a `source_configs.config` JSONB key | It is a **tool-response** key (`self_alarm.py:1286`, `:1437`); the persisted binding is the **B1 row** | Re-word R15 to B1 |
| 10 | 🟡 | §5.6: the chain row is "the Emperor's **hourly** disk watch" | It is **weekly** (`maintenance_seed.py:147`; `scheduling_service.py:584`); the cited anchor is a comment block | Correct the cadence + the anchor (`scheduler.py:801-806`) |
| 11 | 🟡 | §5.2: TWO binding carriers | **THREE** (B1/B2/B3); B3 re-arms on TERMINATED creators | B1 in the predicate; B2/B3 = wake-carriers to release; E13 arming-site fence |
| 12 | 🟡 | §5.1: `is_armed` is the standing-duty test | `is_armed` ≠ "will fire again": (d) fired one-shot, (e) wedged past-due, (g) **errored** rows all read standing-duty | Add the `LIVE(A)` conjunct (`liveness=proxy`) |
| 13 | 🟡 | §4.2's release order: R2/R14 … R5 last | **Backwards** — a fire can re-dirty the carrier after the clear | **R5 → R13 → R2/R14** |
| 14 | 🟡 | §4.4(b) "wake-suppressed release" vs §9.4 "CLEAR, never RELEASE" | Two contradictory instructions for two actors | **Clear-only everywhere**; drop the wake-suppressed-mode parameter from R8 |
| 15 | 🟡 | §10.2 P-10: the boot auto-continue "does NOT pass through G1/G2/G3" | It **does** pass G2 (`api.py:4231` → `auto_continue_boot_pass.py:461` → `manager.py:16578`/`:17154` → `:17285` → G2) | P-10 corrected; E18's additive exclusion still needed for the **claimability** half |
| 16 | 🟡 | §3.6's enumeration collects the enqueue/revive names | Missing **`set_injection`** (the live-injection turn-feeding lane), `transition_status_if`, `update_status` | Add all three to the watch set |
| 17 | 🟡 | §1.1: `last_activity_at` has two writers | Five+ (child_reports, error_reporting, job_feedback_observer bump it **without a turn**) | Demote it to a noisy proxy; use message_queue/task/checkpoint/status-flip as kill signals |
| 18 | 🟡 | §11.3's ownership map covers the fence files | Omits `auto_continue_boot_pass.py` (B12/E18) and `boot_consistency_reconciler.py` (a fenced RUNNING row is a boot-recovery candidate) | Add both to the map |
| 19 | 🟡 | §3.1 `superseded-target-refused` vs §6.3 `instance-superseded` | Two hyphen tokens for the same envelope | **One canonical token** (`superseded-target-refused`, per AMENDMENT 2); reconcile §6.3 |
| 20 | 🟡 | §6.5.1: the per-instance fields ride `instance_read.py:2609` | `:2609` is the **global** capacity summary; the per-instance payload is `instance_get` `:1130-1167` | Correct the carrier |
| 21 | 🟡 | The fence's reader may use the defensive safe-default convention | A safe default silently treats a DB blip as "not superseded" | The **read-error contract** (O-1): a distinct `supersession-read-failed` token; fail-closed at G2; the kill-switch lever |
| 22 | 🟡 | Every refusal writes an audited row | A flood writes a row per message | **Bound it**: audit row per refusal only on tool/HTTP surfaces; internal fan-out coalesced per (instance, surface) window — and **pin the bound** |
| 23 | 🟡 | The supersessions `status` is `pending/committed/refused/error` | A **refused act writes no tombstone**; an **errored release must still fence** | **Three values** `{pending, committed, error}`; the fence = **row existence**; `refused` is ledger-only |
| 24 | 🟡 | The dedicated table's CHECK lives in the DDL | Model-side unconstrained | **Mirror the CHECK** in the SQLModel `CheckConstraint` (husk precedent) + a model↔DDL pin; add the partial indexes (§1.4) |
| 25 | 🟢 | §3.3 B25: "a superseded row is NEVER selected" by the reaper | True only when TERMINATED; false in the crash window | The reconcile's teardown completion + an optional additive scan exclusion |
| 26 | 🟢 | The enumerated-entries test implies per-entry mutations | Not achievable at 52 rows | One mutation per fence **class** + one presence mutation per row **family**; say so in the pack table |

---

## 11. Decisions pending (for the leader / Emperor)

1. **The census tool's tool-category route** (D-42): body-gate (recommended, zero ceremony) vs a new privileged ari-only category (drives the `VOCABULARY_VERSION` 12→13 bump + the regenerated `tool-categories.json` in the same commit). *I proceed on the body-gate route unless told otherwise.*
2. **The loud path's user-visible wording** (§3.2): "session superseded by `<S-id>` — your message was not delivered, please resend" — a product string; the shape is fixed, the wording is the designer's/Emperor's.
3. **U6 — project deletion liveness** (Emperor-facing, §5.5.1): a superseded (TERMINATED) row does not block project deletion today. Recommendation: keep it, but make it an explicit documented rule; if the Emperor wants pending supersessions to block deletion, gate on the absence of `pending` supersessions rows for the project's instances.
4. **The zombie-reaper crash-window hole** (§4.3): rely on the reconcile's teardown completion (recommended, plus a pin) or additionally give the scan an additive superseded exclusion consulting the record.

---

## 12. Gaps

**None.** All three analyst nodes reported with worktree-verified evidence; every citation in this document was read in the worktree by an analyst or by me (the two adjudications I ran myself: the `wake_target_instance_id` grep — it exists only as a tool-response key; and the amended §8.2 capacity table, which matches W1's independent per-field verdicts). W1's post-report confirmation of the O-1/O-2/O-3 implementation details (reader signature, join shape, CHECK-mirroring pin) was still in flight at write time; those details are stated here as requirements with their precedents cited, and do not change any verdict.

---

*End of recommendation. One file, markdown only; no code changes, no commits, no git state changes, no DB writes, no live instances touched.*
