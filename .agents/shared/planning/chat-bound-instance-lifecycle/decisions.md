# Decisions — chat-bound instance lifecycle

> **Scope.** This is the decision record for the `chat-bound-instance-lifecycle` feature. §1–§11 of `plan.md` are owned by a sibling worker and are referenced here by section number only. Every code claim carries a `file:line` citation against the worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` @ `8990fffde3db0cda96302e9b3ea10e87de84b6c3` (read-only).
>
> **⚠ CITATIONS ARE BASE-RELATIVE — RE-VERIFY ON `fc11e0aec`.** The lane's base has advanced two commits (`fc11e0aec36600ede53621377682517c49363e68`). Every `file:line` below was verified against **`8990fffde`** and is **deliberately NOT mass-rewritten** — a line number is a re-verification hint, not a fact. `daemon/sources/adapters/scheduler.py` shifts **+21** in the reuse-mode region (`:1503-1506` → `:1524-1527`; `:1528-1532` → `:1549-1553`) and **+7** in the chain-detection region (`:801-806` → `:808-813`).
>
> **Sources.** The open questions adjudicated here are doc 02's 21 open questions (`02-investigation-chat-binding-and-wake-sources.md:927-956`). The leader's five directions and the `/new` choreography come from the leader's binding resolution. The front-door rulings are D6–D14, (a′), (b′), (d′) (see `plan.md` §16 for the coverage table and for the D-number disambiguation).
>
> **D-number collision (read first).** Two D-series exist in this feature's artefacts: the **front-door RULING series** (D6–D14) and **doc 01's DEFECT series** (`01-investigation-turn-start-surfaces.md:2151-2231`, D1–D16). Every `D-nn` below is a **decision in this record**; when a doc-01 defect is meant it is written "doc 01 defect D-n".

---

## D-01 — The binding unit: keep the channel-scoped key (Emperor's call)

**DECISION.** The binding unit stays the implemented channel-scoped key `(source_id, external_user_id)`, where a Discord guild message binds `{guild}:{channel}` with **no user component**. The choice of binding unit is **the Emperor's** (plan.md §14 E1).

**REASONING.** The code settles the *grammar*; only the *product decision* remains. A Discord guild message carries no user component, so the implemented key is per `(guild, channel)` — "one instance per Discord channel, shared by all its users". The Emperor's own words are *"bind the instance lifecycle to the chat channel"*, which is exactly this granularity. The earlier reading that "three sessions share one channel under three user ids" was **refuted by the grammar**: the three live binding strings are three DIFFERENT `(guild, channel)` pairs (the consumers split on the FIRST colon only), so they are three channels, not three users of one channel. The recommendation is therefore to keep the implemented key and to state its cost plainly: **one user's `/new` supersedes everyone else's session in that channel**.

**CODE EVIDENCE.** `daemon/sources/adapters/discord/adapter.py:1030` (DM `dm:{user_id}`), `:1038` (thread `{guild}:{parent}:{channel}`), `:1041-1042` (regular channel `{guild}:{channel}`); `daemon/sources/adapters/slack/adapter.py:1137`/`:1141`/`:1144`; `daemon/sources/adapters/telegram.py:812` (per-USER private) / `:814` (per-CHAT groups); the scheduler pseudo-source binds `(source_id, source_id)` (`daemon/sources/adapters/scheduler.py:3499`, `:3699`); the unique constraint `uq_instance_mappings_source_user` on `(source_id, external_user_id)` (`daemon/repositories/source/models.py:141-147`); `original_source` is a write-once copy of `"source_id:external_user_id"` (`daemon/sources/registry.py:1381`, `daemon/services/instance_messaging.py:4846-4855`).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules **per-user**, the key becomes `(guild, channel, user)`: a NEW unique constraint (⇒ a migration), a NEW dispatch resolution in the mapper, a NEW mapping write at the ingress, DIFFERENT test fixtures — and `/new` stops evicting other users' sessions. The two imply different data models, so this decision must be made **before** the schema work, not after.

**STATUS.** Emperor's call (recommendation stated).

---

## D-02 — Re-point the mapping row; do NOT clear it

**DECISION.** When instance `I` is superseded by `S`, the binding row is **re-pointed in place** — `instance_mappings.agent_instance_id` is updated from `I` to `S` — **not deleted and re-inserted**.

**REASONING.** The mapping resolution is **existence-only and status-blind**: `get_or_create_instance` returns the mapped id with **no status check**, so a superseded predecessor that KEEPS its mapping row is routed to by the next inbound message or the next schedule fire, and the free revive brings it back. Re-pointing means the next message wakes `S` (the chat keeps working). Clearing the row would mean the next message spawns a *third* fresh instance instead of continuing the conversation — a worse outcome for the Emperor's own use case. Re-pointing is also what **closes race window (ii)**: the delete-then-upsert sequence is what creates the guaranteed NEITHER-bound window (D-29).

**CODE EVIDENCE.** `daemon/sources/mapper.py:283` (`_mapping_instance_exists`), `:424`, `:471-477` (`get_or_create_instance` — status-blind); `daemon/repositories/source/repository.py:1295-1304` (`get_instance_mapping_by_instance` — the only reverse lookup, and it returns `.first()`); the `/new` delete site `daemon/sources/registry.py:1258` and the mapper's own dead `force_new` branch `daemon/sources/mapper.py:408-419` (which deletes again and, unlike the registry, **does not terminate** the old instance).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor wants `/new` to also RESET the binding (i.e. the next message mints a brand-new instance rather than continuing on `S`), clearing becomes correct — but then the chat's continuity is broken and a third-instance spawn path must be made explicit. **Trap to carry either way:** the mapping UPSERT **overwrites `mapping_metadata` wholesale** (`daemon/repositories/source/repository.py:1262-1270`) ⇒ the in-place update must **merge/preserve** `mapping_metadata`, or `bound_to_caller` is dropped and the stranger-spawn door re-opens (`daemon/sources/mapper.py:425-434`).

**STATUS.** Settled (leader-resolved).

---

## D-03 — Where supersession is recorded: `instance_ops_audit`, Tier-2 write-ahead

**DECISION.** The supersession record lands in a **CLEAN SPLIT**: `instance_ops_audit` keeps the ACT rows (who / when / provenance / verdict); a **DEDICATED supersession table** keeps the STATE MACHINE + HANDLE LIST. **One new `.sql` migration (additive + reversible).** One row per released releaser carries the D12 record. the migration COUNT is not a requirement (clarification 1); D1's constraint is ADDITIVE + REVERSIBLE + POSTGRES-DURABLE — additive + reversible, with the record shape chosen on capacity.

**REASONING.** The front door constrains the record to ONE of three surfaces (the instance-ops audit ledger / the board / the mission-job row) and requires the plan to NAME which one. `instance_ops_audit` is the only one of the three that already carries (i) an **in-flight state** (`outcome="pending"`), (ii) **user-origin provenance** (`provenance_class` / `provenance_depth` / `root_source` / `root_message_id` / `confirmed_target_id`), (iii) a typed free-string `action` + `reason` + JSONB `before_snapshot`/`after_snapshot`, and (iv) a per-target read surface. The **board** is a work board with no act vocabulary; the **mission/job row** is the shape whose ABSENCE created the original blind spot. `action` is free TEXT in the write path (no closed-set validator), so a new action value trips **no** vocabulary pin; the `outcome` vocabulary already contains everything needed (`previewed`/`pending`/`committed`/`refused`/`error`).

**CAPACITY FINDING (clarification 1 — the record shape is chosen on CAPACITY, not on migration count).** Field by field against the ledger's real columns (`daemon/repositories/instance_ops/models.py:50-182`): (a) the act kind — `action` (free TEXT) — **CLEAN**; (b) the instance ids — the PREDECESSOR rides `target` (Text, NOT NULL, indexed `idx_instance_ops_audit_target`) — **CLEAN** — but the **SUCCESSOR has NO COLUMN** (**only-in-JSONB**; `confirmed_target_id` means named-target confirmation, a different concept); (c) the **binding key** (`source_id`, `external_user_id`) — **NO COLUMN AT ALL** (**only-in-JSONB**); (d) the **LIST of released handles** — `after_snapshot` (JSONB) — **JSONB-only** (the right shape for a list); (e) in-flight-vs-done — `outcome` (free Text; the 5-value convention) — **CLEAN**; (f) user-origin provenance — `provenance_class`/`provenance_depth`/`root_source`/`root_message_id`/`confirmed_target_id` — **CLEAN**; (g) a typed refusal reason — `error_message` (free Text) — **free-text/JSONB-only, no typed-reason column**. ⇒ the ledger's capacity is **PARTIAL**: (b-successor) and (c) have no first-class home, and forcing the two most important routing facts into JSONB would make them un-indexable and un-queryable — exactly the blind spot this feature exists to close. ⇒ **the dedicated table is the right answer for the state machine + handle list; the ledger is the right answer for the act rows.**

**CODE EVIDENCE.** `daemon/repositories/instance_ops/models.py:50-92` (the model's columns; `outcome` is plain TEXT at `:152` with **no CHECK**, DDL `outcome TEXT NOT NULL` in `daemon/migrations/versions/20261021_120000_create_instance_ops_audit.sql:105`); `daemon/repositories/instance_ops/repository.py:59-64` (the five outcome values), `:186` (`write_audit_ahead` → `outcome="pending"`), `:205-239` (`settle_audit`), `:284`/`:308` (`write_refusal` → `outcome="refused"`), `:374` (`count_pending` — the second actor's in-flight read); the Tier-2 contract, verbatim: *"A destructive act that cannot be audited DOES NOT HAPPEN … Tier 2 — write-ahead … INSERT the audit row FIRST with `outcome="pending"`, run the act, then UPDATE the row. A crash mid-act leaves a durable `pending` row — the ledger always contains the intent, and the true outcome is read from INSTANCE STATE, not from the ledger."* (`daemon/tools/instance_ops.py:18-38`); the write-ahead precedent `daemon/tools/instance_ops.py:1527-1551` (the except arm deliberately leaves the row at `pending` as the honest unknown-outcome state).

**WHAT WOULD CHANGE THE ANSWER.** The capacity evaluation above is **not conditional** — the dedicated table IS the chosen shape (plan §8.5) and the ledger keeps the act rows. What would change it: the successor id and the binding key becoming first-class ledger columns, which would make the dedicated table unnecessary. The **husk-ledger shape is REJECTED, not deferred**: `daemon/repositories/husk_recovery/models.py:113-133` (typed `kind` + `classification` CHECK-constrained at `:115-122`, `actor`, `boot_id`, `idempotency_key`) carries a CLOSED 8-value kind vocabulary CHECK-enforced in TWO places (`daemon/repositories/husk_recovery/models.py:62-71` + `daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql:52`) ⇒ a supersede kind is a 3-edit vocabulary change to a table whose header says the vocabulary is "FAIL-CLOSED at the storage layer"; and it is EVENT-shaped with **no in-flight state machine** (deliberately no update/delete method, `daemon/repositories/husk_recovery/repository.py:19-20`) — an in-flight act would be a kind SEQUENCE (intent row with no terminal row), which is exactly what the dedicated table's `status` column expresses.

**STATUS.** Settled (leader direction 1 + doc 03 §U24b) **+ clarification 1** — the record shape is chosen on **CAPACITY**: the ledger for the ACT rows, the dedicated table for the state machine + handle list. **Additive + reversible, record shape chosen on capacity** (one new `.sql`; the husk-ledger shape is rejected).

---

## D-04 — Which choke point: the three gates G1 / G2 / G3

**DECISION.** The fence sits at **three** write sites, not at ~40: **G1** the enqueue prelude (`daemon/services/instance_messaging.py:3362-3377`), **G2** the turn funnel (`daemon/services/instance_messaging.py:4706-4719`), **G3** the turn-start revive + row write (`daemon/manager.py:13149-13262`, row write `:13237-13250`). The **only production `graph.astream`** is `daemon/services/instance_messaging.py:6430`; the only other model-call sites are `daemon/services/long_tool_nudge.py:798`/`:906`, which are a **ToolNode executed outside the graph — NOT an LLM turn**.

**REASONING.** Every LLM turn on an existing instance funnels through `_process_message_with_tracking` (`daemon/services/instance_messaging.py:4620`), which holds the only production graph call. Both existing layers are **unconditional free revives** whose condition is **terminal-set membership only** — no supersession check, no budget, no audit. The mapper's target resolution was considered and rejected as a choke point: it is one of many entry points, and a fence there would miss the enqueue-path revives.

**CODE EVIDENCE.** `daemon/services/instance_messaging.py:3362-3377` (G1: the enqueue prelude flips `idle|waiting_children|terminal → running`), `:3513-3516` (every enqueue bumps `version` + `last_activity_at`, so `version` is a weak discriminator), `:4706-4719` (G2, the funnel top), `:4620` (the single funnel), `:6430` (the only production `graph.astream`); `daemon/manager.py:13149` (`_revive_terminal_instance`), `:13230-13236` (the guard), `:13237-13250` (G3's row write — **a ROW WRITE ONLY**: no SSE, no Task row, no pool notify), `:1820` and `:16208` (the same write site reached by RDRS and by the resume deferred-leg); the terminal set `daemon/constants.py:1061` (with 5 shadow copies, 1 divergent, 1 hand-written — `daemon/repositories/project/repository.py:1431` omits `idle` + `waiting`).

**WHAT WOULD CHANGE THE ANSWER.** If the enumeration test (D-26) finds a **fourth** write site that can start a turn, the fence grows a site — that is the test's job. If a future refactor adds a second production `graph.astream`, the single-funnel claim breaks and the test must move.

**STATUS.** Settled (verified by the investigation; re-verified here).

---

## D-05 — [SUPERSEDED by D-22 — the two-phase Shape A] Atomicity: was "the tombstone and the re-point are ONE transaction"; the releases are idempotent and AFTER

**DECISION.** The `/new` sequence is: (1) mint `S` unbound; (2) resolve the binding's **current** instance `P` from the mapping and classify it; (3) if `P` is **not armed** — write the supersession record (in-flight, Tier-2) and LATER re-point the binding row from `P` to `S` as an **in-place CAS UPDATE** of `instance_mappings.agent_instance_id` — **SUPERSEDED TEXT: the tombstone + ledger act row are the ONE transaction; the re-point is a separate, later CAS (D-22's Shape A)**; (4) then release `P`'s handles (idempotent, cross-subsystem, retried by the reconcile, §9); (5) then confirm `S`.

**REASONING.** Today's `/new` is **four independent commits** with a guaranteed NEITHER-bound window: delete mapping (`daemon/repositories/source/repository.py:1330-1344`) → terminate (`daemon/services/instance_lifecycle.py:2701-2708`) → spawn (`:6024`) → mapping UPSERT (`:1244-1277`). The tombstone and the binding move are ONE logical act: if they can be separated, a fire or a message can see a predecessor that is neither bound nor tombstoned. The **releases cannot** be in that transaction — they span subsystems (arm rows, the deferred-delivery carrier + its config-JSON bookkeeping, the mapping row, the instance row) — so they are idempotent and run after, with the reconcile as the retry.

**CODE EVIDENCE.** The four commits: `daemon/repositories/source/repository.py:1330-1344`, `daemon/services/instance_lifecycle.py:2701-2708`, `:6024`, `daemon/repositories/source/repository.py:1244-1277`; the NEITHER-bound window: doc 02 `:139-152`; the Tier-2 write-ahead + "the true outcome is read from INSTANCE STATE, not from the ledger" (`daemon/tools/instance_ops.py:18-38`); the idempotence precedent for a wired releaser — `remove_all_watches_for_instance` (`daemon/repositories/job_queue/watcher_repository.py:259-272`) — and the counter-example that must NOT be copied: `cancel_schedule` **raises `ValueError("Schedule already cancelled")` on a second run** (`daemon/services/scheduling_service.py:1234-1282`, `:1256-1257`) ⇒ the release path must not reuse `cancel_schedule` as-is.

**WHAT WOULD CHANGE THE ANSWER.** If the successor's spawn and the re-point cannot share a transaction (different sessions, different services), then the re-point must be **idempotent and re-runnable** and the reconcile (plan.md §9) must be able to complete a half-done sequence — in which case D-30's verdict for race window (iv) weakens from CLOSED to "closed by the reconcile".

**STATUS. SUPERSEDED by D-22's two-phase Shape A (B4): tombstone + ledger act row = one txn; the re-point = a later CAS; the reconcile heals. Retained for lineage only — do NOT implement the "one transaction" text above.**

---

## D-06 — Keep minting the successor; do NOT reuse the predecessor

**DECISION.** `/new` keeps **minting a new instance** for the successor. **Reuse** (resetting the predecessor's checkpoint) is an **out-of-scope alternative**, recorded here so the choice is explicit.

**REASONING.** Reuse would remove the orphan-idle-row class (`af3dfb0b-396e-4a60-a409-0d81b0eab7dd`, `4ae353b5-6bc8-4aaa-8b13-cc8e881812ab`) entirely, and it would make the `/new` confirmation **true** — *"✨ Started new conversation! Your chat history has been reset."* (`daemon/sources/registry.py:1344`) — which today **lies**: no history is reset; the predecessor's row AND its checkpoint survive, and a NEW instance with a NEW uuid and a NEW checkpoint is minted (`daemon/sources/mapper.py:487-493`). But reuse changes the checkpoint/revive semantics and the `version` history, and it makes the whole supersession problem smaller only by making the fence's semantics harder: a reused predecessor is simultaneously the old session and the new one, and "after T no new turn on I" would have to exempt the same row. Minting keeps the invariant's blast radius honest.

**CODE EVIDENCE.** `daemon/sources/registry.py:1344` (the confirmation text), `daemon/sources/mapper.py:487-493` (the mint), `daemon/sources/mapper.py:408-419` (the `force_new` branch); the two orphan ids above are doc 02's named observations.

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules that the chat must keep its **history** across `/new`, reuse (or a history-copy) becomes necessary — and then the supersession record's target changes from "a different instance" to "the same instance, a new generation", which is a different schema.

**STATUS.** Settled.

---

## D-07 — The schedule lane's binding key and owner: TWO carriers — the `instance_mappings` row is the BINDING and RELEASE key; `creator_instance_id` is the NOTIFY key only, never a release key

**DECISION.** The schedule lane's binding is carried by **two** places: (i) the `instance_mappings` row keyed `(schedule_source_id, schedule_source_id)` → `agent_instance_id = caller_instance_id` (`daemon/tools/self_alarm.py:968-982`), and (ii) the schedule config's `creator_instance_id` (`daemon/services/scheduling_service.py:1178-1180`). **AMENDED (B1, CYCLE-4): the RELEASE key is the C1 BINDING carrier (i) ALONE** — the R5 LIST is keyed on the `instance_mappings` rows whose `mapping_metadata['bound_to_caller']` is truthy and whose `caller_instance_id == P` (plan.md §4.1 R5, §4.2), and each cancel carries the TOCTOU re-resolve (skip + `not_released_rebound_to_other` when the arm is now bound to a live Q). The creator key (ii) is a **NOTIFY carrier, advisory-only for release**: it is CLEARED as a notify key (§5.2 C2), and it is NEVER read as a release key — a creator≠bound arm is NOT cancelled.

**REASONING.** The **FIRE path reads `instance_mappings`** — it is the only carrier the fire path consults — while the config carrier is what REST-created rows carry and what the scheduler's own owner questions consult. The chat binding is a THIRD notion (`original_source`), and it is write-once, so it cannot be the fence's key (D-17). The two carriers have TWO DIFFERENT ROLES, not two release keys: the `instance_mappings` row is the **BINDING and RELEASE key**, while `creator_instance_id` is a **NOTIFY key only and is NEVER the release key** (AMENDED, B1, CYCLE-4) — a creator≠bound arm is NOT cancelled, and the release is idempotent on the single binding carrier (§4.1 R5, §4.2, §5.2 C1/C2).

**CODE EVIDENCE.** `daemon/tools/self_alarm.py:968-982` (the mapping write at arm time, with `bound_to_caller` at `:979`), `daemon/services/scheduling_service.py:1178-1180` (the config carrier), `daemon/sources/adapters/scheduler.py:3046-3055` (the reader of `bound_to_caller` / `caller_instance_id`), `daemon/repositories/source/repository.py:722` (the arm enumeration) and `:1295` (the reverse binding).

**WHAT WOULD CHANGE THE ANSWER.** ~~If the plan's §4 release list adopts a single canonical carrier and the other is proven to be advisory-only, the release collapses to one path — but until that is proven, both must be released.~~ **CONDITION MET (B1, CYCLE-4): the release has collapsed to ONE path** — the C1 binding carrier is the single canonical release key (plan.md §4.1 R5 / §4.2); the creator key is notify-clearing only (§5.2 C2, Open item 9 qualified). The release is idempotent on that one carrier (the wrapper tolerates the already-cancelled `ValueError`).

**STATUS.** Settled.

---

## D-08 — A fire at a terminal/superseded bound target: REFUSE with a typed reason and DROP the delivery

**DECISION.** When a schedule fire resolves to a **terminal or superseded** bound target, the fire **refuses with a typed reason and drops the delivery**. It does **NOT** revive.

**REASONING.** Today the fire path revives: `daemon/sources/adapters/scheduler.py:3620` → the enqueue prelude's free flip (`daemon/services/instance_messaging.py:3362-3377`). The closest precedent is `BoundCallerRefusal` (`daemon/sources/mapper.py:442-462`), consumed at `daemon/sources/adapters/scheduler.py:3253-3269` — but it is gated on **row-ABSENCE**, not on status, so it cannot be reused verbatim; the refusal must be re-gated on the fence predicate. Dropping (not redirecting) is the safe default for the release path because the delivery's carrier is being cleared anyway (D-20).

**CODE EVIDENCE.** `daemon/sources/adapters/scheduler.py:3620` (the revive path), `:3253-3269` (the `BoundCallerRefusal` consumption), `daemon/sources/mapper.py:442-462` (the refusal itself), `daemon/services/instance_messaging.py:3362-3377` (the free revive); the sibling lane's opposite policy — `daemon/services/schedule_fire_notify.py:119-129` — is a defect to reconcile, not a precedent.

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules that a fire destined for a superseded instance should be **redirected** to the successor, the deferred carrier's `message_id` must be preserved as the dedup handle (D-20) — which conflicts with clearing the carrier, so redirect and release are mutually exclusive without extra bookkeeping.

**STATUS.** Settled.

---

## D-09 — Symmetric release, not one-sided

**DECISION.** The release is **SYMMETRIC**: it covers the schedule arms, the watch rows, the mapping row, the room membership, the working tags, the message-queue rows and the deferred delivery — not the schedule alone.

**REASONING.** The Emperor's complaint is about **cost** and **invisibility** — a session that keeps firing and that he cannot see. A one-sided release (schedules only) would leave watches, room membership and queued messages behind: the instance would still be woken by a watch, and it would still appear in the roster the Emperor complains about. Terminate already removes the **watch rows** (`daemon/services/instance_lifecycle.py:2963-2970`) but **not** the mapping, the schedules, the room membership or the working tags — so the symmetric release is a strict superset of what terminate already does.

**CODE EVIDENCE.** `daemon/services/instance_lifecycle.py:2963-2970` (watch removal — note it **swallows the exception**, so a DB failure leaves the watch LIVE); the not-wired list — no schedule / chain / `source_config` hits anywhere in the terminate range `:2684-3370`; `daemon/repositories/room/repository.py:1155-1167` (`leave_room` sets `state=left` and **never deletes**; the owner path raises `RoomLeaveOwnerError`); `daemon/repositories/room/service.py:500` (`working_tags` is INSTANCE-scoped but the API is ROOM-scoped).

**WHAT WOULD CHANGE THE ANSWER.** D-10's room-membership primitive is the one place where symmetric release needs NEW code. If the Emperor rules "leave the roster untouched", the release shrinks — at the cost of leaving the superseded row visible in the roster, which is the visible half of his complaint.

**STATUS.** Settled.

---

## D-10 — Room-membership release: a NEW release primitive, plus fencing the delivery lane

**DECISION.** The canonical room-membership release is a **NEW per-instance release primitive** that sweeps **all** rooms the instance is a member of AND clears `working_tags` — **plus** fencing the room-delivery lane's target predicate. `leave_room` alone is NOT the release.

**REASONING.** There is **no per-instance release primitive today**. `RoomRepository.leave_room` is **NON-OWNER-rows-only** (`daemon/repositories/room/repository.py:1155`) — it sets `state=left`, never deletes, and the owner path raises — so it cannot clear the owner row, and `working_tags` is instance-global (`daemon/repositories/room/service.py:500`), so `leave_room` cannot clear it either. The smallest diff — fence the delivery lane only — leaves the superseded row **visible in the roster**, which is exactly the roster the Emperor complains about; that cost is stated rather than hidden.

**CODE EVIDENCE.** `daemon/repositories/room/repository.py:1155-1167`; `daemon/repositories/room/membership.py:536-544` (the owner row cannot be released by `leave_room`); `daemon/repositories/room/service.py:500` (`set_member_working_tags` writes the instance-wide `instances.metadata['working_tags']`); `daemon/services/room_delivery.py:17-21` (the delivery lane enqueues to non-terminal members); no agent-callable room-leave verb exists (doc 02 §Q-rows 15).

**WHAT WOULD CHANGE THE ANSWER.** If the roster visibility is ruled out of scope, the release primitive shrinks to "fence the delivery lane's target predicate" and the working-tags/owner-row cleanup is deferred. **Recommend against** — the roster is the Emperor's stated complaint.

**C1 consequence (R3 amendments):** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. Roster renders tags only for ACTIVE members and blanks terminal members.

---

## D-11 — A superseded asker still gets its answer: REDIRECT (Emperor's call)

**DECISION.** A superseded asker's outstanding question pack is **REDIRECTED to the successor `S`** — the pack is re-parented onto `S` and the human's answer is preserved. **REFUSE 410** and **DELIVER-WITHOUT-A-TURN** are the alternatives.

**REASONING.** Today a terminal asker gets a hard `410 ANSWER_TARGET_TERMINAL` (`daemon/routers/answer_helper.py:226-236`) — the answer is **lost** — while an error/failed asker is **revived** to deliver (`resume_route="revived_error_target"`, `:237-249`), i.e. today's behaviour is "revive to deliver". A superseded asker is closer to the *completed* case (the human's answer exists and must land) than to the *revive* case (the asker is gone and the answer is moot). Only a **redirect** preserves the human's answer: the pack's subject is re-pointed at `S` and `S` answers the human.

**CODE EVIDENCE.** `daemon/routers/answer_helper.py:222-246` (the terminal branch → 410; the error/failed branch → revive-to-deliver), `:509-529` (the 410 TOCTOU guard), `daemon/manager.py:16346-16357` (the F2 pending-redrive terminal refusal — the positive refusal template to copy for the refuse case); the pack carrier is `instances.metadata` JSONB on the **asker's** row (doc 02's release census).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules **REFUSE 410**: cheapest to build, but the human's answer is lost. If he rules **DELIVER-WITHOUT-A-TURN**: the answer lands as an SSE/HTTP response but no agent turn runs, so the successor's context does not advance and a third delivery path is needed.

**STATUS.** Emperor's call (recommendation stated; plan.md §14 E2).

---

## D-12 — The message queue: fence the revive AND purge the survivors

**DECISION.** The supersession **fences the revive** (primary — the G1/G2/G3 fence) **and** purges the predecessor's surviving `ready`/`pending` message-queue rows at release time, idempotently.

**REASONING.** Fencing alone is the smaller diff but leaves a stale backlog that a later, unrelated enqueue would deliver — and a COMPLETED instance's queue backlog has **no expiry**: `cleanup_old` only sweeps `COMPLETED`/`FAILED` message rows, so a `ready`/`pending` row against a completed instance survives indefinitely (doc 02 §Q-rows 14). The purge primitive exists (`delete_by_instance`) and is idempotent.

**CODE EVIDENCE.** `daemon/repositories/message_queue/repository.py:1342` (`delete_by_instance`), `:1309-1313` (`cleanup_old` sweeps only COMPLETED/FAILED rows); the terminate path already deletes by instance (`daemon/services/instance_lifecycle.py:5799-5805`).

**WHAT WOULD CHANGE THE ANSWER.** If the plan wants the predecessor's backlog **preserved** for audit (e.g. so the Emperor can read what the old session was doing), the purge becomes "mark delivered-to-superseded" rather than delete — that needs a status on the message row, i.e. a schema question.

**STATUS.** Settled.

---

## D-13 — The scheduler reuse lane is IN SCOPE

**DECISION.** **IN SCOPE.** The fence must cover the **schedule plane** as well as the chat plane, because a chat-created session may also be a `reuse_instance` schedule target.

**REASONING.** `reuse_instance` schedules target an instance through `instance_mappings` with **no chat-binding check** — so a schedule whose target is also a chat-created session is a second, independent wake path onto a superseded instance, separate from the chat ingress. If the fence does not reach it, the invariant ("no code path may start a new LLM turn on I") is violated by a path the plan never fenced. The reuse lane is also where the schedule's binding key differs from the chat binding's, so it is exactly where D-07's two-carrier release matters.

**CODE EVIDENCE.** `daemon/sources/adapters/scheduler.py:1477-1534` (the reuse lane), `:3046-3055` (the bound-target resolution), `:3040`/`:1490` (the non-reuse branch spawns a fresh instance per fire).

**WHAT WOULD CHANGE THE ANSWER.** If the plan's §4 release list proves the schedule plane's targets are always *operator-owned* and never chat-created, the fence's schedule-plane work collapses to the standing-duty release. **The code today does not prove that** — hence IN SCOPE.

**STATUS.** Settled.

---

## D-14 — [SUPERSEDED by the iteration-002 CANCEL ruling — plan.md §4.3] was: a `released` schedule state (disarmed, row preserved) — not `cancel`

**⚠ AMENDMENT (approver iteration 002 — the front-door ruling).** This decision is **SUPERSEDED**: the schedule-release disposition is **CANCEL** — `cancel_schedule` → `enabled=False` + `status='cancelled'` — and **NO `released` state is introduced** (neither on the schedule row nor on the execution receipt). The four consequences are stated ONCE, normatively, in **plan.md §4.3**: (1) `is_armed(cancelled) = false` (the exclusion set already covers it — zero new semantics, zero new pins); (2) **R5 is idempotent** (cancel twice = a no-op; the already-cancelled `ValueError` is tolerated); (3) the cancelled arm is **not re-armable** (a successor creates a NEW arm; nothing is inherited — D7); (4) the **`SourceStatus` / REST mirror is unchanged** (no new enum member, no mirror edit, no `is_valid()` change) ⇒ **Open 37 closes as "no new status"**. **The reason and the handle list live in the SUPERSESSION RECORD** (`instance_supersessions.released_handles` + the ledger act row's `after_snapshot`) — that is where "nothing is silently lost" is satisfied.

**THE SUPERSEDED DECISION (history — struck, kept for the audit trail; NOT live):**
~~**DECISION.** Introduce a **`released` schedule state**: DISARMED but the **ROW PRESERVED**, so a successor can re-arm it. **Do NOT reuse `cancel`**.~~

**REASONING.** `cancel` is terminal and destroys re-armability, and it hides the row from the default listings — the opposite of what a release wants. `cancel_source_config` also writes **no reason** (`daemon/repositories/source/repository.py:804-861`) and `task_schedule_cancel` has **no reason parameter** (`daemon/tools/scheduling.py:113-117`) ⇒ **the reason lands in the audit ledger**, not on the schedule row: the D12 record (one row per released releaser, with the reason and the arm's identity in the row's snapshot) is the durable home for "superseded by S at T".

**CODE EVIDENCE.** `daemon/repositories/source/models.py:20-37` (`SourceStatus` — its own comment requires a new member to be added to **both** the uppercase SQLModel enum and the lowercase Pydantic/REST enum at `daemon/models/source.py`, because `is_valid()` gates the write path at `daemon/repositories/source/repository.py:250`); `daemon/services/scheduling_service.py:1234-1282` (`:1256-1257` — `cancel_schedule` raises `ValueError("Schedule already cancelled")` on a second run ⇒ **not idempotent**, so the release path must not call it twice); `daemon/services/scheduling_service.py:680-690` (`is_armed` excludes only `{cancelled, stopped}` ⇒ **`released` MUST be added to the exclusion set or a released arm still reads ARMED** — flagged in plan.md §12.5). **[iteration-002 corrections: with the CANCEL disposition no `released` value ever exists, so NO exclusion-set change is needed (§12.5 is rewritten accordingly), and R5 is IDEMPOTENT because the wrapper treats the already-cancelled `ValueError` as SUCCESS — plan.md §4.3's consequences (1)/(2).]**

**WHAT WOULD CHANGE THE ANSWER.** ~~If the Emperor rules that a released arm must be **destroyed** rather than disarmed, `cancel` suffices — but then a successor cannot re-arm, and the row disappears from the default listings, which is how the "where did my schedule go" class of bug starts.~~ **THE RULING LANDED (iteration 002): CANCEL. The costs named here were accepted — the reason lives in the supersession record and D7 drops the arms anyway.**

**STATUS.** ~~Settled~~ — **SUPERSEDED (iteration 002): the disposition is CANCEL; the four consequences are stated ONCE in plan.md §4.3; Open 37 closes as "no new status".**

---

## D-15 — The husk class is OUT OF SCOPE for the fence

**DECISION.** The husk class is **OUT OF SCOPE for the fence** — there is nothing for a binding-keyed fence to bind to. The census covers husks; no sweeper targets an IDLE row with no Task today.

**REASONING.** `797c93b3-cab3-47c4-b251-6f9dc0395d87` carries `dispatch_intent.kind="schedule-fire"` (a schedule FIRED) yet has `status=idle`, `version=1`, `last_activity_at=NULL` — it is indistinguishable from a superseded chat session **except** by the `dispatch_intent` stamp and the `instance_mappings` deletion. A schedule-fired husk's arm binds to its **caller/creator**, not to the instance it spawns, so it can never be standing-duty; a chat-born never-dispatched row has a binding string but no live instance for the fence to speak for. Making the husk a third fence class would require a "reaped on sight" act with no binding key — a different feature.

**CODE EVIDENCE.** `daemon/tools/instance_read.py:1284-1298` (the husk detector) + `:1738-1771` (Gate 0, the intent) + `:1551-1623` (the six absence legs); `daemon/tools/self_alarm.py:969-982` (the arm binds to the caller/creator); `daemon/sources/adapters/scheduler.py:1490`, `:3040` (the non-reuse branch spawns a fresh instance per fire); doc 02 §Q-rows 10 (no sweeper targets an IDLE row with no Task).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules that never-dispatched rows must be reaped on sight, that is a **third fence class with its own ruling** — and it collides with the husk-vs-standing-duty precedence edge (a REUSE-mode bound instance with an armed arm and ZERO delivered fires satisfies BOTH predicates; doc 03 §U18 recommends **standing-duty wins** and that the husk detector gain an explicit standing-duty exclusion beside its by-design exclusion arm, `daemon/tools/instance_read.py:1834-1835`).

**STATUS.** Settled (out of scope, with the precedence edge flagged).

---

## D-16 — A late one-shot cap is OUT OF SCOPE

**DECISION.** **OUT OF SCOPE.** A default cap on late one-shots is not part of this change.

**REASONING.** `one_shot_max_lateness_seconds` defaults to `None` = unlimited, so a pre-supersession schedule can fire arbitrarily late into a superseded instance — a real shrink of the leak window that does NOT touch the fence. But **`daemon/config.py` is OWNED BY ANOTHER LANE** and must not be edited here. The gap is recorded, owned, and left visible.

**CODE EVIDENCE.** `daemon/config.py:4032-4038` (`one_shot_max_lateness_seconds: int | None = Field(default=None, … "None = unlimited (current behavior preserved)")`); the doc 03 `[OWNED]` list carries `daemon/config.py` as another lane's file.

**WHAT WOULD CHANGE THE ANSWER.** The owning lane adding the cap — that is a separate change with its own release; it would narrow, not close, the leak window.

**STATUS.** Settled (out of scope, gap owned elsewhere).

---

## D-17 — Where the binding key lives for the fence; `dispatch_intent` stays pure provenance

**DECISION.** The fence reads the **mapping row** (`instance_mappings`) **plus the supersession record**. `dispatch_intent` **stays pure provenance** — no new field, no new kind.

**REASONING.** `dispatch_intent`'s `key` is **null on `/new` rows** and is a **MESSAGE id** on ordinary inbound rows — it is not a binding key today, and it is a **write-once birth fact** ("one JSON key written by the spawn transaction … a second merge with a DIFFERENT `kind` raises `DispatchIntentConflict` INSIDE that transaction"), which describes a **birth**, never an act. Putting a binding key there would mix a birth fact with an act fact and would re-open the write-once merge guard. The fence's key is the binding row's `(source_id, external_user_id)` — which is unique — and the act's key is the supersession record.

**CODE EVIDENCE.** `daemon/services/dispatch_intent.py:136-138` (the `key` semantics), `:4-10` (the write-once merge guard), `:38`/`:42-44`/`:81-89` (the stamp), `:200-205` (the merge guard's raise); `daemon/repositories/source/models.py:141-147` (the unique binding key); `daemon/services/instance_messaging.py:4846-4855` (the write-once `original_source`).

**WHAT WOULD CHANGE THE ANSWER.** If the fence needs to answer *"which binding was this instance bound to?"* for an instance whose mapping row was **deleted** (today's `/new` deletes it), then a durable copy of the binding must exist on the instance — `original_source` is that copy but it is write-once and **stale** (doc 01 defect D14) and **ambiguous** when two rows carry one binding string (doc 02 `:152`).

**STATUS.** Settled.

---

## D-18 — The (a′) tension: the binding still moves; P is NOT terminated, NOT tombstoned, NOT released

**DECISION.** If the binding's current instance `P` is **armed** (standing-duty), `/new` writes **NO tombstone and releases NOTHING**; the **binding still moves to `S`**; `P` **stays ALIVE and ARMED** as a **detached standing duty**; and the **terminate is skipped too** (plan.md §14 E3/E4). The skip is **LOUD**: an audit row, the counter `ensemble_instance_supersede_skipped_total`, and a line in the successor's opening context naming `P` and its arms.

**REASONING.** The ruling's two clauses point in opposite directions for an armed predecessor: the ruling says *"keeps today's behaviour for that one instance"* — but today's `/new` behaviour is **not** a no-op on the predecessor: it **deletes** the chat mapping row and **best-effort terminates** the old instance, with the failure **swallowed**. Option (b) — skip the TERMINATE as well — is the only reading under which "keeps today's behaviour" does not kill a session whose arms are still live: terminating `P` while withholding only the supersession semantics leaves a **dead instance with live arms**, which is the cost problem the Emperor complained about, and those arms would then fire into a TERMINATED row and the free revive would bring it back. The leader's resolution adopts (b).

**CODE EVIDENCE.** `daemon/sources/registry.py:1252-1268` (the delete at `:1258`, the terminate at `:1265`, the swallowed failure at `:1267-1268`); the free revive a terminated row would get (`daemon/services/instance_messaging.py:3362-3377`); the armed predicate (`daemon/services/scheduling_service.py:680-690` + the two carriers, `daemon/tools/self_alarm.py:979`, `daemon/services/scheduling_service.py:1180`); the counter's registrable name (`ensemble_instance_supersede_skipped_total` — the metric-name regex is `^ensemble_[a-z0-9_]+$`, `daemon/checkpoint_metrics.py:110`, validator `:547`, `:552-554`; the house `_total` suffix precedent `:1322`, `:1452`, `:1464`; the bare `register_counter` route `:1179`; **no `VOCABULARY_VERSION` bump** for a counter name — the bump keys on a frozen LABEL set, `:280-300`).

**WHAT WOULD CHANGE THE ANSWER.** The Emperor's E3/E4 rulings. If he rules that standing duties die on `/new` too, this decision is void and the whole skip path — the counter, the audit row, the opening-context line — disappears, and the census (§12) becomes the only coverage for armed sessions.

**STATUS.** Settled (leader-resolved), subject to the Emperor's E3/E4.

---

## D-19 — The arms cadence: no persisted cadence exists; derive a PROXY from the fire history

**DECISION.** The arms line's cadence is **derived**, and it is labelled a **PROXY**: it is computed from the **fire history** (the `schedule_executions` rows for that `schedule_id`), paired with the derived next-fire (`row_next_run`) and the label namespace. **The cadence is never read off `recurrence`.**

**REASONING.** No field persists the cadence of a self-alarm one-shot that re-arms itself: the stored `recurrence` is `"once"` for **both** a one-off and a rolling row; the stored-vs-effective derivation exists **only** for CMS chain rows; and there is **no persisted self-re-arm counter or series id anywhere**. The (b′) ruling already removed `recurrence` from the **classification** predicate (*"ANY recurrence … 'Recurring' is never inferred"*) — what remains is **rendering** honesty: a label of `"once"` on the Emperor's **weekly** disk-watch is a false statement he will read. A history-derived cadence measures **past behaviour, not intent**, so it must be labelled as a proxy — the question of whether a proxy label is acceptable in the successor's opening context is the Emperor's (plan.md §14 E5).

**CODE EVIDENCE.** `daemon/repositories/source/models.py:234-248` (`ScheduleExecution` — the fire history, `schedule_id` indexed at `:238`), `daemon/services/scheduling_service.py:693-710` (`row_next_run` — the derived next-fire), `:977-982` (the stored-vs-effective derivation — CMS chain rows only), `:585` (`DERIVED_CHAIN_RECURRENCE` — the windowed-chain-only derivation), `:220-229` (`ScheduleDetail.label/recurrence/next_run_at_utc` — the arms-row fields); doc 02 §Q-rows 23–24 (NOT FOUND: a persisted armed/armed_at field; NOT FOUND: any persisted self-re-arm counter or series id).

**WHAT WOULD CHANGE THE ANSWER.** If a persisted self-re-arm counter is later added to the schedule row, the proxy becomes a fact and the label stops being a proxy — but that is a schema change this plan does not make.

**STATUS.** Settled (the derivation), with the labelling question at plan.md §14 E5.

---

## D-20 — The deferred-execution disposition: the receipt row PRESERVED, no hard delete — **AMENDED (iteration 002): closed with the EXISTING `ExecutionStatus.SKIPPED` member; NO new `released` receipt-state member**

**DECISION (AMENDED, iteration 002).** A released deferred delivery keeps its execution row **PRESERVED** (never hard-deleted) and is closed with the **EXISTING `ExecutionStatus.SKIPPED` member** (`daemon/repositories/source/models.py:40-62`; the member is written today for a skipped delivery, `daemon/sources/adapters/scheduler.py:4097`) — **NO new `released` receipt-state member is introduced** (the iteration-002 ruling: no new status anywhere). The row-preserving principle stands; ~~a **NEW `released` receipt state** on the execution row~~ is struck. The schedule's config-JSON carrier bookkeeping is **cleared** (plan.md §4.1 R13), not given a new state value.

**REASONING.** The release must close the pending delivery, and the delivery's authoritative carrier is the **schedule row's config JSONB generation marker** (`_defer_gen` / `_defer_message_id` / `_defer_count` / `_defer_since`) — **not** the execution row's `instance_id` (which is history-only for the delivery) and **not** `deferred_count` / `last_execution_status`. The marker-miss branch **enqueues under the CURRENT generation key**, so **clearing the deferred marker does NOT stop the next fire — only DISARM or RE-POINT does**. The execution row's `instance_id` IS indexed (`:245`), so the rows for `I` are findable; a `released` receipt keeps them as history (a hard delete destroys the evidence that a delivery was ever pending).

**CODE EVIDENCE.** `daemon/repositories/source/models.py:234-248` (`ScheduleExecution`; `instance_id` indexed at `:245`; `status` is a plain **TEXT** column at `:246` — *"PURE PYTHON over the existing TEXT column … the new member needs NO migration"*, `:52-54`); `daemon/repositories/source/models.py:40-62` (`ExecutionStatus` — a pure-Python enum over that column); the carrier keys `daemon/sources/adapters/scheduler.py:1572-1576`; the marker-miss branch `daemon/sources/adapters/scheduler.py:2574-2596`; the age-cap RETAIN branch `:2165-2169`, `:2238-2241` (a leaky carrier is persistent ⇒ the release must own carrier clearing); `daemon/repositories/source/repository.py:804-861` (`cancel_source_config` writes no reason).

**WHAT WOULD CHANGE THE ANSWER.** `ExecutionStatus` is **not** a database-closed enum — it is pure Python over a TEXT column, so the new member costs **no migration** (confirmed here, not assumed). What WOULD change the answer: a decision to hard-delete instead (destroys the pending-delivery evidence), or to archive instead of marking (adds a third state without changing the release semantics).

**STATUS.** Settled. **Migration consequence, stated honestly: NONE** for the execution receipt state; the `SourceStatus` member (D-14) is likewise Python-only but must be mirrored into `daemon/models/source.py`.

---

## D-21 — The chain-block row: NOT bound ⇒ NOT standing-duty ⇒ released like any other unbound arm

**DECISION.** A CMS chain row is **NOT bound** to an instance, therefore **NOT standing-duty**, therefore **released like any other unbound arm**. It gets **no special class**.

**REASONING.** The (b′) predicate is *armed ∧ bound*; a chain row carries **no `creator_instance_id`** and **no `bound_to_caller` mapping** ⇒ it fails the bound half of the predicate ⇒ it is not standing-duty ⇒ the (a′) skip does not apply to it and the release treats it as an ordinary unbound arm. The CMS seeder is an **operator-owned maintenance construct** whose chain block carries **no instance id** (its keys are `weekday`/`window_start`/`window_end`/`mode`).

**CODE EVIDENCE.** `daemon/repositories/source/maintenance_seed.py:400-445` (`build_chain_config` — the chain block's keys, no instance id); `daemon/services/scheduling_service.py:977-982` (the CMS chain is the ONLY place a stored-vs-effective recurrence derivation exists — the discriminator the other lane found); `daemon/tools/self_alarm.py:968-982` (the only self-alarm arm rows, which DO carry a bound mapping).

**WHAT WOULD CHANGE THE ANSWER.** If the operator's chain schedules must survive a chat `/new`, that is a **separate ruling** (and would need an explicit exemption from the (a′) skip plus a class in §5's five-class surface). Recommend against: the chain block has no instance to protect.

**STATUS.** Settled.

---

## D-22 — The tombstone→release ordering: TWO-PHASE Shape A (tombstone + ledger act row = one txn; the re-point = a later CAS); a fire landing in the window is DEAD-LETTERED

**DECISION.** **SHAPE A (amended by the architecture review):** the successor S is **minted BEFORE the tombstone**; the tombstone (the `instance_supersessions` row, `status="pending"`, carrying S's id and the binding key) **plus** the ledger act row commit **as ONE transaction — MANDATORY** (B4: the tombstone + the ledger act row ARE the atomicity boundary; "where feasible" is deleted), so **no fire can see an unbound-and-alive predecessor**. The **re-point is a separate, LATER step** — an **in-place CAS** on the expected predecessor (`repoint_instance_mapping(..., expected_predecessor_instance_id)`), never the wholesale upsert. The releases are **idempotent** and run **after**, in the corrected order **R5 → R13 → R2/R14**. A fire landing in the window is **DEAD-LETTERED with a typed reason** — **NOT redirected**. A post-release reconcile sweep keyed on the RECORD closes stragglers — and it is a **FOUR-step** job (FIND → complete the P-scoped teardown → releases → SETTLE).

**REASONING.** The wake target is resolved by **ROW EXISTENCE** at fire time (`_resolve_deferrable_target`), and no supersession field exists anywhere, so a fire landing between "tombstone written" and "schedules released" still targets `I`. Dead-lettering (not redirecting) is the right default because **a redirect needs the deferred carrier's `message_id` as the dedup handle** — and the carrier is being cleared by the release (D-20). A redirect and a release are therefore mutually exclusive without extra bookkeeping that the plan does not pay for.

**THE ATOMICITY BOUNDARY (stated ONCE — B4).** The tombstone (the `instance_supersessions` row) + the ledger act row are ONE transaction; the re-point is a SEPARATE, LATER CAS; a crash between them is healed by the reconcile (§9.1's four steps). D-05's single-transaction claim is SUPERSEDED by this boundary.

**CODE EVIDENCE.** `daemon/sources/adapters/scheduler.py:3045-3070` (`_resolve_deferrable_target` — existence-only target resolution), `:2165-2169` / `:2238-2241` (the age-cap RETAIN branch keeps a leaky carrier alive ⇒ the release must own carrier clearing); `daemon/services/instance_messaging.py:3365-3374` (the enqueue prelude a fire would revive through); the reconcile sweep's shape — `daemon/tools/upgrade_journal.py:613` (`reconcile_pending_op`) is the house's closest precedent, and the boot-reconcile registration seam is plan.md §9's.

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules that a fire landing in the window must **reach the human** (redirect to `S`), the carrier's `message_id` must be preserved through the release — which requires the release to NOT clear that key, and the age-cap's RETAIN branch to be taught about the supersession.

**STATUS.** Settled.

---

## D-23 — Leader direction 1: a dedicated durable record in the instance-ops audit family, NOT a new `InstanceStatus` member

**DECISION.** The supersession record is a **dedicated durable record in the instance-ops audit family**, Tier-2 write-ahead — **not** a new `InstanceStatus` member.

**REASONING.** A new status would widen `daemon/tools/instance.py:1741` into the enqueue-revive lane, redden the room-enum pin and the metrics cross-check, and — decisively — **status cannot carry the released-handles record** (one row per released releaser with its reason). Worse, `superseded` is **already a reserved token elsewhere**: a `mission_records.status` member and `daemon/repositories/instances.py:989`'s `source="api_gate_supersede"` for QUESTION-GATE supersession — a vocabulary collision to avoid. And terminal membership **authorises** a flip to running (`daemon/services/instance_messaging.py:3253`, `:3365`; `daemon/manager.py:13205`) ⇒ a new status in the terminal set would **revive** the fenced instance instead of fencing it.

**CODE EVIDENCE.** `daemon/tools/instance.py:1741` (the enqueue-revive lane's status set); `daemon/constants.py:756-764` (the reserved `superseded` token), `daemon/repositories/instances.py:989` (`source="api_gate_supersede"`); `daemon/repositories/instance/models.py:20-31` (the instance status enum), `:51-88` (its columns); the terminal-membership authoring fact: `daemon/services/instance_messaging.py:3253`, `:3365` and `daemon/manager.py:13205`.

**WHAT WOULD CHANGE THE ANSWER.** If the house later adds a genuine terminal status that does NOT authorise a revive (a three-set shape: SKIP / FLIP / COUNTED-AS-ALIVE), the balance shifts. **Today it does not** — terminal membership is a FLIP trigger, so a status-based fence is self-defeating.

**STATUS.** Settled (leader direction, code-confirmed).

---

## D-24 — Leader direction 2: the instance row stays TERMINATED; the fence reads the RECORD

**DECISION.** The superseded instance's **row stays TERMINATED**. Every existing liveness set is then unchanged, and behaviour for non-superseded instances is **byte-identical**. The fence reads the **record**, never the status.

**REASONING.** Because the row stays TERMINATED, the instance is in every liveness set exactly as before ⇒ the zero-behaviour-change baseline for non-superseded instances is mechanically provable, not argued. The fence's authority lives in the supersession record (D-03), which is what the record is FOR.

**CODE EVIDENCE.** The canonical terminal set `daemon/constants.py:1061`; the terminal-membership flip `daemon/services/instance_messaging.py:3362-3377`; the liveness sets' divergence (5 shadow copies, 1 divergent — `daemon/repositories/job_feedback_observer.py:111` adds `PAUSED` — and 1 hand-written copy omitting `idle` + `waiting` — `daemon/repositories/project/repository.py:1431`); the terminate path's own "step-7b" docstring claiming the instance row is gone while the code only UPDATEs the status (doc 03's defect).

**WHAT WOULD CHANGE THE ANSWER.** Nothing in the current code. If a liveness set were widened to include TERMINATED-as-alive, the row's terminal status would no longer be the fence's carrier — but the fence reads the record regardless.

**STATUS.** Settled (leader direction, code-confirmed).

---

## D-25 — Leader direction 3: the fence sits at BOTH gates plus the terminal revive write

**DECISION.** The fence is placed at **G1** (enqueue prelude), **G2** (turn funnel) and **G3** (the terminal revive row write) — all three.

**REASONING.** Both existing layers are **unconditional free revives** whose condition is **terminal-set membership only**. Fencing only the enqueue prelude leaves the turn-start revive (reached from the funnel, from RDRS at `daemon/manager.py:1820`, and from the resume deferred-leg at `:16208`) able to re-open a terminal row. Fencing only the turn-start revive leaves the enqueue prelude able to flip a superseded row to RUNNING before the funnel is reached. Three sites, one predicate (D-26).

**CODE EVIDENCE.** G1 `daemon/services/instance_messaging.py:3362-3377`; G2 `:4706-4719`; G3 `daemon/manager.py:13149-13262` (row write `:13237-13250` — **a row write only**: no SSE, no Task row, no pool notify), reached from `:1820` (RDRS) and `:16208` (the resume deferred-leg); the funnel's single production graph call `daemon/services/instance_messaging.py:6430`.

**WHAT WOULD CHANGE THE ANSWER.** The enumeration test (D-26) finding a fourth site — then the fence grows, and the plan's §3 fence table grows with it.

**STATUS.** Settled (leader direction, code-confirmed).

---

## D-26 — Leader direction 4: ONE predicate, many call sites, with an enumeration test

**DECISION.** There is **one** fence predicate, referenced by **every** entry that could start a turn on a superseded instance — and a test that **ENUMERATES the entries**, so a new one cannot be added un-fenced.

**REASONING.** The investigation found no single choke point that covers every entry: the wake surface has ~19 distinct tokens, and the three gates cover the turn-start path but not the per-surface refusals (nudge / reclaim / answer / job_continue / resume / HTTP POST /messages / agent `send_message` / boot auto-continue / retry re-drive / room delivery / dependency-bus fires). One predicate, many call sites, plus an enumeration test is the only shape that stays honest as the surface grows.

**CODE EVIDENCE.** The 19 surface tokens and their pin candidates (doc 01's Q7.3, and the part-1 surface census); the boot auto-continue path (`daemon/services/auto_continue_boot_pass.py:9`, `:27`, `:461`) as one of the entries that the enumeration must cover; the house's enumeration-test precedent — the guideline-enumeration test in doc 03 §Q10.

**WHAT WOULD CHANGE THE ANSWER.** If a future refactor introduces a **single** choke point that every entry passes through, the predicate can be hoisted to that point and the enumeration test shrinks — the test itself will say so if it is written as an enumeration.

**STATUS.** Settled (leader direction).

---

## D-27 — Leader direction 5: release the handles, do NOT inherit them

**DECISION.** Released watches and schedules are **DROPPED**, not auto-transferred to the successor. If the investigation finds a standing-duty class that would be **silently lost**, the plan **REPORTS** it (plan.md §12.4, §12.5) — it does **not** build inheritance.

**REASONING.** Inheritance would silently change the successor's arms — and the successor's arms are exactly what the Emperor's cost complaint is about. Dropping is visible (the audit row names what was dropped); inheriting is invisible and would multiply the armed surface with every `/new`. The standing-duty SKIP already exists precisely so that an armed session is **not** silently lost: it is skipped loudly, not released silently (D-18).

**CODE EVIDENCE.** The arms' two carriers (D-07); the release list's wired/not-wired split (doc 02 §Q-rows 30–32 and the shared-context release census: `job_watchers` wired via `remove_all_watches_for_instance`, `message_queue` DELETE wired, `dependency_watchers` DOWN side wired — but `source_configs` schedules, the `instance_mappings` row, `chatroom_members`, `report_injections`, question packs, mission epochs, `stored_watches` and the deferred carriers are **NOT** wired and each needs a new list+release).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules that an arm must survive the supersession (inheritance), the release becomes a **transfer** — and the standing-duty skip's whole rationale changes with it.

**STATUS.** Settled (leader direction).

---

## D-28 — Race window (i): two `/new` in quick succession — CLOSED for the re-point via the CAS; the concurrent-`/new` Phase-1 sub-case STAYS OPEN

**DECISION.** Race window (i)'s re-point half is **CLOSED**, on the condition that the in-place re-point is a **compare-and-swap on the expected predecessor id**. **The residual concurrent-`/new` sub-case — a second `/new` arriving before the first has written Phase 1 (no tombstone, no lock held) — STAYS OPEN** (plan.md §2.4's OPEN flag; a concurrent-`/new` test must settle it). **Approver iteration 003 reconciliation:** this decision now matches plan.md's OPEN flag instead of asserting a blanket CLOSED.

**REASONING.** Today the second `/new`'s mapping read may return **nothing** (the first already deleted the row) ⇒ the second never learns the first's successor id ⇒ **the first's freshly minted instance is never terminated** and is left alive and unbound; the mapping UPSERT then makes the **last writer** the bound instance ⇒ the loser's instance is orphaned-but-alive. There is **no lock, no compare-and-swap and no generation counter** anywhere in this path. The leader's choreography removes the delete (so the read always sees a row) but its text says only *"in-place UPDATE"* and **does not name a CAS** ⇒ without a CAS, two concurrent `/new`s can still both read the same predecessor and both write ⇒ **the plan must add the CAS**, and this decision records that addition.

**CODE EVIDENCE.** `daemon/sources/registry.py:1254` (the mapping read), `:1258` (the delete), `:1265` (the terminate), `daemon/repositories/source/repository.py:1244-1277` (the UPSERT — last writer wins); doc 02 `:146` (the window, VERIFIED).

**WHAT WOULD CHANGE THE ANSWER.** If the re-point is implemented as a plain UPDATE without a `WHERE agent_instance_id = :expected` clause, this window **re-opens** — the plan must specify the CAS form.

**STATUS.** Settled (with the CAS explicitly required).

---

## D-29 — Race window (ii): a message inside the delete→upsert window mints a THIRD unbound instance — CLOSED

**DECISION.** Race window (ii) is **CLOSED** by the in-place CAS re-point that runs AFTER the tombstone (two-phase Shape A — D-22), subject to the `mapping_metadata` merge trap.

**REASONING.** Today the window spans the delete (commit 1) → the spawn (commit 3) → the UPSERT (commit 4): **nothing is bound** for at least two DB round-trips plus a whole spawn, and a concurrent inbound finds no mapping → `get_or_create_instance` takes the **create** path → mints a SECOND instance and its own mapping; the `/new` then replaces that mapping ⇒ the message-minted instance is **unbound but live**, and it may be **mid-turn**. With an in-place re-point there is no NEITHER-bound interval ⇒ a concurrent message resolves the binding to the current instance (P before commit, S after) and never mints a third.

**CODE EVIDENCE.** `daemon/sources/mapper.py:479-543` (the create path), `daemon/sources/registry.py:1258`/`:1244-1277` (the window's two ends); the `mapping_metadata` trap — the UPSERT **overwrites the JSONB wholesale** (`daemon/repositories/source/repository.py:1262-1270`), and the mapper compensates for the binding keys only on its own path (`daemon/sources/mapper.py:502-526`) ⇒ the `/new` path's in-place update must **preserve** `mapping_metadata`, or `bound_to_caller` is dropped and the stranger-spawn door re-opens (`daemon/sources/mapper.py:425-434`).

**WHAT WOULD CHANGE THE ANSWER.** A re-point implemented as delete+insert (instead of an UPDATE) re-opens the window in full.

**STATUS.** Settled.

---

## D-30 — Race window (iii): `/new` mid-turn — the INVARIANT HOLDS; the late-reply wart REMAINS

**DECISION.** Race window (iii) is **NOT fully closed**, and the plan says so: the invariant ("after T no code path may start a **new** LLM turn on I") **holds**, but the **late-reply wart** — a message landing in the chat after `/new` — **remains**.

**REASONING.** `terminate_instance` cancels the in-flight graph work (`daemon/services/instance_lifecycle.py:2684-2698`; the DB write is one txn, `:2701-2708`). Two residual risks, both real in code: (a) if the terminate **raises**, the exception is swallowed at `daemon/sources/registry.py:1267` and the predecessor **keeps running** with its watches/schedules while its mapping is already gone — but the **tombstone** closes the "starts a NEW turn" half, because the fence refuses a new turn on a tombstoned row (D-25); (b) the predecessor's **late final response** still resolves its delivery target from its **own `original_source`** ⇒ a message can land in the chat AFTER `/new`. (b) is **not** a new turn — it is the tail of a turn that started before T — so the invariant is intact, but the Emperor will see it.

**CODE EVIDENCE.** `daemon/services/instance_lifecycle.py:2684-2698` (graph cancel), `:2701-2708` (the one txn), `daemon/sources/registry.py:1267-1268` (the swallow), `daemon/services/message_processing_pipeline.py:834-836` + `daemon/services/instance_messaging.py:4825` (the late reply resolving its own `original_source`); doc 02 `:148` (the window, VERIFIED).

**WHAT WOULD CHANGE THE ANSWER.** Suppressing the late reply (checking the supersession record before the reply is delivered) would close the wart — it is a **separate, small** decision this plan does NOT make, and it is recorded in plan.md §15 as out of the invariant's scope.

**STATUS.** Settled (partially — the residual is stated, not hidden).

---

## D-31 — Race window (iv): a restart mid-sequence leaving no binding or an orphan idle row — CLOSED

**DECISION.** Race window (iv) is **CLOSED** by the two-phase Shape A (tombstone + ledger act row = one txn; the re-point = a later idempotent CAS), subject to the reconcile healing the between-phases window.

**REASONING.** Today the four commits are not atomic: a crash between the delete and the UPSERT leaves **no binding at all** (the chat is unbound; the next inbound mints a fresh instance) and the predecessor terminated; a crash between the spawn and the UPSERT leaves an **orphan idle instance** — spawned, never dispatched, no mapping — exactly the observed `af3dfb0b-396e-4a60-a409-0d81b0eab7dd` shape. With the two-phase Shape A: a crash **before** the CAS re-point leaves the binding pointing at **P** (fenced — no NEITHER-bound state); a crash **after** the CAS re-point leaves it pointing at **S**. The orphan-idle-row class disappears because there is no delete-then-upsert.

**CODE EVIDENCE.** doc 02 `:149` (the window, VERIFIED) and `:151` (the NEITHER-bound proof); the four commits `daemon/repositories/source/repository.py:1330-1344`, `daemon/services/instance_lifecycle.py:2701-2708`, `:6024`, `daemon/repositories/source/repository.py:1244-1277`; the orphan shape `af3dfb0b-396e-4a60-a409-0d81b0eab7dd`.

**WHAT WOULD CHANGE THE ANSWER.** If `S`'s mint and the re-point cannot be one transaction, the re-point must be **idempotent and re-runnable**, and the reconcile (plan.md §9) must be able to finish a half-done sequence — then this window is closed **by the reconcile**, not by atomicity.

**STATUS.** Settled (with the condition stated).

---

## D-32 — Negative control 1: the job-event notifier's CAS-claim (the lost-parent-wake class)

**DECISION.** The **job-event notifier's CAS-claim** must NOT break. The board item `wi-c888fc93` (the lost-parent-wake datum) is the regression evidence: an enqueued nudge DID wake an idle root ~1 min later.

**REASONING.** The fence must refuse a **superseded** target only. The notifier's claim is a **compare-and-swap on a live row**, and the notifier is one of the surfaces that legitimately wakes an idle instance. If the fence is hoisted into a shared "wake this instance" helper without discriminating the superseded state, the notifier's claim — and with it the lost-parent-wake recovery — stops working.

**CODE EVIDENCE.** `daemon/services/work_notifier.py:658` → `:1571` (the free-revive enqueue on a JOB_EVENT surface); the notifier's claim gate excludes **only PAUSED/TERMINATED** instances (`daemon/repositories/task/repository.py:4822-4823`) — the claim gate and the fence's predicate must stay DIFFERENT (D-34); the board datum `wi-c888fc93` (the enqueued nudge DID wake an idle root ~1 min later).

**WHAT WOULD CHANGE THE ANSWER.** If the notifier's claim is ever widened to skip TERMINATED-as-alive, the discrimination between "terminal but wakeable" and "superseded (never wakeable)" becomes load-bearing in two places — which is exactly why the fence reads the **record** (D-24), not the status.

**STATUS.** Settled (must not break).

---

## D-33 — Negative control 2: the "no live graph task" discriminator — NOT "status is terminal"

**DECISION.** The `instance_ops.py:1698-1709` discriminator ("no live graph task" ⇒ inject, else enqueue) must NOT be rewritten as "status is terminal". It stays a **liveness** discriminator.

**REASONING.** The code asks *"does this instance have a live graph task?"* — a different question from *"is this instance terminal?"*. Collapsing the two would change behaviour for **every** instance, including non-superseded ones, and would break the zero-behaviour-change baseline. The fence is a **separate, additional** predicate at the same site.

**CODE EVIDENCE.** `daemon/tools/instance_ops.py:1698-1709` (`graph_task = getattr(manager, "_graph_tasks", {}).get(target_id) …` then `if graph_task is not None and not graph_task.done():` ⇒ `set_injection`, else `enqueue_message`); the sibling precedent at the chat ingress — the "graphless RUNNING target" stranding guard (`daemon/sources/registry.py:1390-1399`, `manager.has_live_graph_task` as the verifier) — which is the same discriminator in the same shape.

**WHAT WOULD CHANGE THE ANSWER.** Nothing in the current code; if the fence were folded into this branch, the negative control would fail.

**STATUS.** Settled (must not break).

---

## D-34 — Negative control 3: the claim gate excludes ONLY PAUSED/TERMINATED — and must stay DIFFERENT from the wider auto-continue selector

**DECISION.** The claim gate's exclusion set (`status IN (:status_paused, :status_terminated)`) must stay **exactly** as it is, and must stay **DIFFERENT** from the wider auto-continue selector at `:1946-1959`. The fence must not widen either.

**REASONING.** The claim gate is the mechanism that keeps a PAUSED/TERMINATED instance's Task un-claimable. If the fence widened it (e.g. excluding "superseded" rows), the gate's selection would change for every non-superseded instance too — and the two selectors' divergence (which is deliberate) would become a hidden coupling. The superseded instance is fenced by the **record** (D-24), not by a status the gate knows about.

**CODE EVIDENCE.** `daemon/repositories/task/repository.py:4822-4823` (the claim gate's exclusion — *"SELECT instance_id FROM instances WHERE status IN (:status_paused, :status_terminated)"*), `:1946-1959` (the wider auto-continue selector — a DIFFERENT set); the terminal set's canonical source `daemon/constants.py:1061`.

**WHAT WOULD CHANGE THE ANSWER.** If the house later unifies the two selectors, the negative control must be re-derived against the unified selector — the plan's §10 pins must be rewritten, not deleted.

**STATUS.** Settled (must not break).

---

## D-35 — The supersession record's kind tokens, and where the token rule must be stated

**DECISION.** The supersession act's typed reason is authored as **`kind=instance-supersede`**, **`kind=instance-supersede-skip-standing-duty`**, **`kind=instance-release`** — each as the **FINAL non-empty, UNINDENTED** line of whatever text a second actor reads. **The rule must be stated at the second actor's read site**, not only in a skill template.

**REASONING.** The grammar is fixed: the parser matches `^kind=([a-z][a-z-]*)$` against the final non-empty line, `rstrip()` with **no `lstrip`** ⇒ an indented token is invisible forever; a mid-string mention returns `None`; the colon form, uppercase, underscores and digits all return `None`. The rule's only reviewable home today is the worktree-reclaim skill template — and the supersession record's own read site must carry it, or a second actor cannot parse what the act wrote. **Two layers, one convention:** the commission-message token (a cross-project actor matching messages) and the durable-record kind vocabulary (the stored record's own `kind` values) must be declared **together** wherever the record's schema/skill is written.

**CODE EVIDENCE.** `scripts/maintenance/disk_inflight_detector.py:748-770` (the parser; `:767` the regex), `:732-733`/`:736` (the existing token vocabulary + `CLEANUP_KIND_TOKENS`); the rule's only reviewable home `agents/giter/skills-template/worktree-reclaim.md:40-46` (the rule sentence at `:40`, the counter-examples at `:46`); the parser's non-importability by the daemon — the only in-repo consumer reaches it through an explicit `sys.path.insert` (`tests/unit/test_skill_dispatch_grammar.py:179`); the pin test `tests/unit/test_skill_dispatch_grammar.py` (`GRAMMAR` at `:58`, `DISPATCHING_SKILLS` at `:65`).

**WHAT WOULD CHANGE THE ANSWER.** If the parser is re-homed into the daemon package, the "where the rule is stated" obligation moves with it. The **three supersede tokens must NOT be added to `CLEANUP_KIND_TOKENS`** — that frozenset is the disk detector's vocabulary, and widening it would make a disk census read a supersession act as a disk-cleanup writer (plan.md §12.3).

**STATUS.** Settled (with the daemon-parser gap carried as OPEN-1 in plan.md §12.3).

---

## D-36 — The read-only census carries NO `kind=` token; the explicit act does

**DECISION.** The **dry-run census carries no token**; the **explicit APPLY act carries one**.

**REASONING.** The house rule: a read-only measurement lane carries **no** `kind=` token — only `disk-cleanup` and `worktree-reclaim` exist — so stamping a read-only run with one makes **every token-consuming census read it as a writer**; the consumer discounts the token **by author**. A census that stamped itself would therefore make a cross-project reader believe a mutating act was in flight. The census is the read surface; the act is the writer.

**CODE EVIDENCE.** `scripts/maintenance/disk_inflight_detector.py:732-736` (the two-token vocabulary and its frozenset), `:748-770` (the parser that a consumer uses to discount by author); the house precedent — the husk detector's own posture, *"This NEVER repairs anything. It reports what looks sick so you can decide what to do; the acts are separate tools"* (`daemon/tools/instance_read.py:1278-1280`).

**WHAT WOULD CHANGE THE ANSWER.** If a future census consumer needs to distinguish a read-only census from a mutating act, it must use the **author**, not a token — the token stays the mutator's marker.

**STATUS.** Settled.

---

## D-37 — The D-number collision between the ruling series and doc 01's defect series

**DECISION.** The plan's D-numbers are the **front-door RULING series** (D6–D14, (a′), (b′), (d′)). Doc 01's own **defect** series (D1–D16) is cited as "doc 01 defect D-n". Plan.md §16's coverage table is the single disambiguation point.

**REASONING.** Two normative lists with the same names in the same feature's artefacts drift silently — the house lesson. Doc 01's "D6" is *"Nudge on a graphless idle husk"*; the ruling "D6" is *"release list at T"*. A reader who searches for "D6" and lands on the wrong list will mis-apply the ruling.

**CODE EVIDENCE.** `01-investigation-turn-start-surfaces.md:2151-2231` (the defect series D1–D16), `:2151` (defect D1 — the turn-start revive has no supersession check), `:2176` (defect D6 — the graphless idle husk); the ruling series' usage in `03-investigation-healers-conventions-ownership.md:2453`, `:2473`, `:2505` (*"the D6/D12 record of what was released"* — the two series meeting in one sentence, which is precisely where the collision bites).

**WHAT WOULD CHANGE THE ANSWER.** A front-door ruling that renumbers, or a doc-01 defect list that is renumbered — either would require the coverage table to be re-cut.

**STATUS.** Settled.

---

## D-38 — D1 evaluation: `instance_ops_audit` (act rows) + a DEDICATED supersession table (state machine + handle list)

**DECISION.** The supersession record uses a **CLEAN SPLIT**: `instance_ops_audit` keeps the ACT rows (who / when / provenance / verdict); a **DEDICATED supersession table — NAMED `instance_supersessions`** — keeps the STATE MACHINE + HANDLE LIST (two ids, binding key, released handles, in-flight-vs-done). One new `.sql` migration (additive + reversible). Capacity, not migration count, decided it. **The state machine's status vocabulary is THREE values: `pending` | `committed` | `error`** — **`refused` is LEDGER-ONLY** (a refused act writes no tombstone; the standing-duty skip writes no row in this table at all — it is a **ledger-only** act with the DISTINCT action `instance_supersede_skip` (B5), `outcome="committed"`). **THE FENCE IS ROW EXISTENCE** — any row for the predecessor fences it, **including `error`** (a permanently-failing release handle must not un-fence the predecessor). **A partial unique index on `predecessor_instance_id WHERE status='pending'` is the idempotency + concurrency guard.** The `status` CHECK is **mirrored model-side byte-identically**, with a model↔DDL equivalence pin.

**REASONING.** (a) NOT the park marker: `instances.metadata["question_paused"]` is a PAUSE tombstone whose release predicate ENQUEUES A WAKE (`unpause_instance_after_question_pause`, `daemon/services/question_pause_set.py:859` → `:879-889`), i.e. it would inherit exactly the wake we must SUPPRESS; it is JSONB metadata with no in-flight/done states, no released-handles record, and no per-target reader. (b) The ledger ALONE is insufficient: capacity evaluation shows `instance_ops_audit` carries (a) act kind, (b-predecessor), (e) in-flight-vs-done, (f) provenance CLEANLY, and (d) handles + (g) refusal reason as JSONB/free-text — but (b-successor) and (c) binding key have NO first-class home at all (single `target` column). Forcing them into JSONB would make the two most important routing facts un-indexable — the blind spot this feature exists to close. (c) THE CHOICE — the SPLIT: the ledger keeps the act rows (who/when/provenance/verdict); the dedicated table keeps the state machine + handle list (predecessor_id, successor_id, binding_source_id, binding_external_user_id, released_handles JSONB, status pending/committed/error). Who reads what: the fence reads the dedicated table by predecessor_instance_id (indexed) for the fenced predicate + successor id; the reconcile reads it by status='pending' for its work list; the per-instance read surface joins ledger + dedicated table. **the migration COUNT is not a requirement** (clarification 1): D1's actual constraint is ADDITIVE + REVERSIBLE + POSTGRES-DURABLE — additive + reversible, with the record shape chosen on capacity. The dedicated table's migration is additive + reversible (one new `.sql`, PG migrates at boot via `SQLModel.metadata.create_all`, maintenance-console precedent `manager.py:530-546`); no edits to `instances` or `instance_ops_audit`; version-prefix uniqueness per `runner.py:29-46`.

**CODE EVIDENCE.** `daemon/repositories/instance_ops/models.py:50-182` (single `target` column at `:129`; `before_snapshot`/`after_snapshot` JSONB at `:143-150`; `outcome` free Text at `:152`; provenance at `:154-173`; `error_message` at `:175-178`); the DDL `daemon/migrations/versions/20261021_120000_create_instance_ops_audit.sql:94-129` (18 columns, 3 indexes, **no CHECKs**); `daemon/services/question_pause_set.py:618-665`, `:697-699`, `:849`, `:859`, `:879-889`; `daemon/migrations/runner.py:29-46`; `manager.py:530-546`; the CHECK-mirroring precedent `daemon/repositories/husk_recovery/models.py:115-118` + its `.sql:52`.

**⚠ THE ORDERING CONSTRAINT (Shape A).** `successor_instance_id` is `TEXT NOT NULL` ⇒ **the successor MUST be minted BEFORE the tombstone is written** — the schema itself forces the ordering (architect §1.7, §3.4). This decision therefore binds D-22's ordering, which is amended below.

**WHAT WOULD CHANGE THE ANSWER.** If capacity re-evaluation favours the ledger-only shape (e.g. successor id + binding key accepted as JSONB-only with a queryable view), the dedicated table is dropped and the hazard does not materialise. **UN-SUPERSEDE: NONE exists in this design** — and if ever added it must be explicit + audited + human-origin only (D1's constraint).

---

## D-39 — D2 predicate: do NOT reuse the `instance_ops` protected predicate

**DECISION.** The eligibility predicate is the **binding mapping** (`instance_mappings` row for `(source_id, external_user_id)`), NOT the `instance_ops` protected-target predicate.

**REASONING.** `daemon/tools/instance_ops.py:357-394` → `daemon/tools/instance.py:3485-3516` reads `agent_id` / `parent_id` / `metadata.source_type` / `metadata['instance_ops.protect']` — NOT `original_source`, NOT the binding. It is **too broad** (orphan rows with `source_type=discord` but no `original_source` and no `dispatch_intent` PASS) and **too narrow** (`parent_id`-based ⇒ chat-created CHILDREN are unprotected; and it has NO binding dimension at all). The plan keys on the binding mapping, which is D3's requirement too. The legacy-zombie class for the census is a SEPARATE advisory classification: chat-origin via `original_source` + no armed schedule + no binding row.

**CODE EVIDENCE.** `daemon/tools/instance_ops.py:357-394`; `daemon/tools/instance.py:3485-3516`; `daemon/repositories/source/models.py:138-176`; `daemon/sources/registry.py:1254`.

**WHAT WOULD CHANGE THE ANSWER.** If the `instance_ops` protected predicate were extended to read `original_source` / the binding key and gained a binding dimension, it could be reused — but that is a separate change with its own pin cost.

**STATUS.** Settled (front-door amendment).

---

## D-40 — D5 mid-turn mechanism

**DECISION.** At T the predecessor's in-flight turn stops at the next safe CHECKPOINT BOUNDARY with ZERO LLM calls after T, via a **NEW P-SCOPED PRIMITIVE** that reuses **only the three cancel primitives** inside `pause_instance_cascade`'s per-node loop — `cancel_by_instance(node_id, CancellationReason.USER_STOPPED)` (`daemon/services/instance_lifecycle.py:3868-3870`), the **graph-task cancel** (`:3875`, `:3888`), and `clear_injection(node_id)` (`:3907`) — followed by the **P-scoped teardown writing `status=TERMINATED` directly** (§2.6). **⛔ `pause_instance_cascade` is EXPLICITLY REJECTED as the mechanism.** The record (the `instance_supersessions` row at `status="pending"`, plus the ledger act row) is written **BEFORE** the cancel. **⇒ The row NEVER rests at PAUSED.**

**REASONING.** `USER_STOPPED` is reused (the Emperor's action; `daemon/cancellation.py:10-17`) so NO new enum member is added and there is zero behaviour change; the finer reason is recorded in the audit row. Alternatives rejected: `CancellationReason.WATCHDOG_RETRY` is DEAD per doc 01 defect D15 (never wired in the daemon); a new `SUPERSEDED` member would be an ADD-A-MEMBER with its own pin cost (metrics vocabulary + tool category + ari meta.json tail + regenerated `.agents/shared/metrics/tool-categories.json`, all in one commit). Reuse wins because it needs no new enum member, no pin ceremony, and no behaviour change — the audit row carries the precise cause.

**⛔ WHY `pause_instance_cascade` IS REJECTED (four code-grounded reasons).** It (a) writes `status=PAUSED` via the batched UPDATE (`:6142-6160`); (b) **cascades to ROOT by default** (`cascade_to_root=True` at `:3632`, `:3750`) — which would PAUSE P's descendants and **violate D8**; (c) records `pre_pause_status` **in an in-memory dict only** (`:3809`, `:3923` — persisted only into the question-pause-set metadata when `suspension_reason == AWAITING_ANSWER`, `:4053-4065`) — so there is **no durable `pre_pause_status` column**; and (d) leaves the row **RESUMABLE** — a later `resume_instance` (`daemon/tools/instance.py:6629`) → `resume_processing_job` → `_schedule_explicit_handle_resume` → `_resume_processing_background` → `_process_message_with_tracking` → `graph.astream` would start **a NEW LLM TURN** on the superseded instance, and HTTP POST /messages (`daemon/routers/messages.py:413-450`) auto-resumes a PAUSED target the same way. **⇒ The row must reach TERMINATED with the record already written** — and the resume path is **additionally** fenced (belt-and-braces), with G2's read-error posture the LEVER's **DEFAULT `fail_open`** (NEUTRAL = today's behaviour), `fail_closed` ONLY as an audited operator OPT-IN (§7.6; D-52).

**CODE EVIDENCE.** `daemon/services/instance_lifecycle.py:3868-3870` (`cancel_by_instance`), `:3875` (`_graph_tasks.pop`), `:3888` (`graph_task.cancel()`), `:3907` (`clear_injection`); `daemon/cancellation.py:10-17`; `daemon/services/instance_lifecycle.py:2684-2708` (teardown band); `:3632`, `:3750` (the root cascade), `:6142-6160` (the PAUSED write), `:3809`, `:3923` (the in-memory `pre_pause_status`); `daemon/tools/instance.py:6629` (`resume_instance`); `daemon/routers/messages.py:413-450`; plan.md §2.6, §2.9.

**WHAT WOULD CHANGE THE ANSWER.** If a finer-grained cancellation reason were required for audit/telemetry and the pin ceremony cost were acceptable, a new `SUPERSEDED` member could be added — but that is a separate, deliberate change. **What would NOT change it:** the rejection of `pause_instance_cascade` is structural (the root cascade and the resumable row), not a preference.

**STATUS.** Settled (front-door amendment; **mechanism re-adjudicated by the architecture review**).

---

## D-41 — D12 read-surface fields

**DECISION.** The per-instance read surface (D12) exposes: **its chat binding**, **`superseded_by`**, **`superseded_at`**, and **`supersession_status`**. Carrier = the **`instance_get` PER-INSTANCE payload** (`daemon/tools/instance_read.py:1130-1167`) — **NOT the global `_build_capacity_summary` `"audit_pending"` key at `:2609`** (B11: that key is the whole-daemon capacity summary, not a per-instance record). Field names: `chat_binding`, `superseded_by`, `superseded_at`, `supersession_status`.

**REASONING.** These fields are DERIVED, never persisted as a second source of truth: `chat_binding` from the `instance_mappings` row (R10); `superseded_by`/`superseded_at`/`supersession_status` from the **DEDICATED `instance_supersessions` table's first-class columns** (`successor_instance_id` / `settled_at` / `status` — §8.5/§6.5.1) — **the standing-duty SKIP EXCLUDED (B5): it writes NO dedicated row and carries the DISTINCT ledger action `instance_supersede_skip`, so a live armed instance renders `superseded_by=null`, never `superseded_by=S`**; for a `pending` row with no `settled_at`, `superseded_at` falls back to the row's `created_at`. The ledger's `latest_for_target` (`action='instance_supersede'`) is the **act-side mirror only** — deriving these fields from it mislabels a LIVE standing-duty session. A denormalised marker in `instances.instance_metadata` is rejected as the source of truth (it may only ever be a stale-positive cache).

**CODE EVIDENCE.** `daemon/tools/instance_read.py:1130-1167` (the per-instance payload), `:2580-2593`/`:2609` (the GLOBAL capacity key — NOT the carrier); `daemon/repositories/supersession/` (NEW — §8.5/§8.6); `daemon/repositories/instance_ops/repository.py:374-407` (act-side mirror); `daemon/repositories/source/models.py:138-176`.

**WHAT WOULD CHANGE THE ANSWER.** If a denormalised marker were chosen as the source of truth (rejected by default, see Open items), the field would be read from `instances.instance_metadata` instead — but the record remains authoritative.

**STATUS.** Settled (front-door amendment).

---

## D-42 — D13 explicit invocation + ari-only custody + pin cost

**DECISION.** The supersede act is **ALSO explicitly invocable** — audited, **dry-run by default** — for (a) cleaning up already-superseded-but-alive instances ONCE and (b) any replacement path that is not the chat command. It is the SAME tool surface as the census's act (§12.2's `instance_ops` family tool), NOT a sibling family. **⇒ THE ROUTE IS RULED: a NEW PRIVILEGED TOOL CATEGORY held by `ari` ONLY** (front-door default), **dry-run by default**, with the explicit audited retire act as the ONLY way this feature changes state. **The pin ceremony cost is ONE commit, FIVE ordinals:** 4 registry entries (`daemon/tools/_tool_registry.py:494-969`, `:1350`, `:26`, `:1783` + the construction extend in `daemon/tools/instance.py`), the ari `meta.json` tail entry (`agents/ari/meta.json:11-55`, tail position, ari-EXACTLY), metrics vocabulary `VOCABULARY_VERSION` 12→13 (`daemon/checkpoint_metrics.py:301`), regenerated `.agents/shared/metrics/tool-categories.json` 67→68, plus the 20 grep-derived pin files re-pinned. **Who may hold it: ari only** (front-door default). **PER-ACT CAP (B-non-blocking-4): `25` acts per rolling 24 h per caller instance** — ari-only + dry-run default + audit-row-only already hold; the cap is the numeric bound, exceeded ⇒ a typed refusal, NO act, ONE audit row, ONE counter fire.

**REASONING.** The body-gate route (`_is_instance_ops_authorized`, `daemon/tools/instance_ops.py:231-244`, fail-closed, ONE shared helper called by ALL SIX bodies) WOULD have kept the ceremony cost at zero while narrowing custody to ari — **but it is NOT taken.** The leader's ruling selects the **new privileged category**: it makes the custody boundary **structural** (the category gate, not a body-level `if`) rather than a convention inside a shared family, and it puts the census's own detector surface behind the same gate. **The price is 5 ceremony ordinals in ONE commit** (§12.2) — and they must land together, because the category count, the vocabulary version, the regenerated artifact and the pin files move as one.

**CODE EVIDENCE.** `daemon/tools/instance_ops.py:1448` (family signature precedent, `dry_run: bool = True`); `daemon/tools/instance_ops.py:172` (`INSTANCE_OPS_AUTHORIZED_AGENTS`); `daemon/tools/instance_ops.py:231-244` (`_is_instance_ops_authorized`); `daemon/tools/_tool_registry.py:494-969`, `:1350`, `:26`, `:1783`; `agents/ari/meta.json:11-55`; `daemon/checkpoint_metrics.py:301`.

**WHAT WOULD CHANGE THE ANSWER.** If the front door prefers a separate privileged category (ari-EXACTLY), the ceremony cost applies and `VOCABULARY_VERSION` bumps 12→13 in the same commit.

**STATUS.** Settled (front-door amendment).

---

## D-43 — D15 standing constraints

**DECISION.** Any new periodic reconcile runs on the NEW central polling/event core (POK rule `polling-core-01-new-services-on-the-new-core`, wi-942c1844), never the old architecture; no new Linux/systemd/`/proc` assumptions in daemon logic (wi-5eff5f84); schema additive + reversible only; Postgres is the durable tier.

**REASONING.** §9's P4-engine placement (`daemon/api.py:4417-4620`) is the engine-native shape (`JobSpec` → `EngineRegistry.aregister` → `EngineService.set_executor` → `set_dependencies`), NOT hand-wired `asyncio.create_task` (OLD A) or `MaintenanceService.register` (OLD B). The reconcile reads no `/proc`, no systemd state, no platform-specific paths; it keys on Postgres rows only. The `pending` supersede record lives in Postgres (the DEDICATED supersession table, with its `instance_ops_audit` act-row mirror — clarification 1's split); RAM is never the source of truth (D1).

**CODE EVIDENCE.** `daemon/api.py:4417-4620`; `daemon/services/husk_recovery.py:272-315`; `daemon/services/engine/boot.py:197-198`; `daemon/services/engine/registry.py:176`; `daemon/services/engine/killswitch.py:98-110`.

**WHAT WOULD CHANGE THE ANSWER.** If a new reconcile were placed on the old architecture (OLD A/OLD B), it would violate the POK rule and the house convention.

**STATUS.** Settled (front-door amendment).

---

## D-44 — D16 prompt / shipped-skill surface

**DECISION.** **NO prompt-artifact edit** — no Ari prompt changes and no seal re-pin, because the act is a TOOL whose own `_full_doc_` is the rule, and the successor's opening-context line is a runtime context block (not a prompt artifact). The ONE registration artifact is `.agents/shared/metrics/tool-categories.json` (regenerated, never hand-edited) IF the explicit-supersede tool adds a new privileged tool category, plus the ari `meta.json` tail that grants it. If a shipped skill is required to teach the act, name it and say it must ship ("a skill that is not delivered is not a rule") — otherwise state "none" with this reason. **Answer: none** (with this reason).

**REASONING.** Prompt-artifact edits need the seal re-pin lane; the act's `_full_doc_` already carries the rule, and the opening-context line is a runtime context block. No prompt artifact is changed by this design.

**CODE EVIDENCE.** `daemon/tools/prompt_artifacts.py` (`check_write`); `daemon/services/context_messages.py:2608`; `daemon/tools/_tool_registry.py:494-969`.

**WHAT WOULD CHANGE THE ANSWER.** If a shipped skill were required to teach the act, it must be named and must ship; otherwise the rule lives only in the tool doc.

**STATUS.** Settled (front-door amendment).

---

## D-45 — Clarification 2: the two-phase window has a binding user-facing property

**DECISION.** In the window "tombstone written, binding not yet re-pointed", an incoming CHAT MESSAGE routed to the fenced predecessor **must never be swallowed**. Either the adapter/mapper detects the superseded current instance and COMPLETES THE RE-POINT before routing, OR it FAILS LOUD to the user. The count of silently dropped user messages is EXACTLY ZERO. Schedule fires in the same window are refused by the fence and swept by the reconcile (drop + log + count is correct for machine-sourced triggers).

**REASONING.** Silence is the Emperor's complaint; a dropped chat message is the failure mode being ruled out. The refusal is SOURCE-CLASSED: `superseded-target-refused` with `source_class ∈ {chat, machine}`. Chat refusals carry a DEFINED TRANSLATION including when no successor exists yet (the exact product string is **D-47**). The PREFERRED path is auto-heal at routing time (the mapper detects superseded-current and completes the re-point before routing); the LOUD path is the fallback. **⚠ THE SEAM IS CORRECTED by the architecture review:** `_mapping_instance_exists` (`daemon/sources/mapper.py:248-294`, existence-only, status-blind, fails open on read error at `:284-294`) is the **EXISTENCE CHECK** — a bool helper; **the auto-heal lives at the RESOLUTION RETURN** (`:471-477`, `return mapping["agent_instance_id"]` at `:477`), **after** that check. It also gains the **binding-key match guard** (without it a self-alarm row `(schedule_id, schedule_id)` would be re-pointed to a chat successor) and the **CAS** re-point (`repoint_instance_mapping`), never the wholesale upsert. The test suite pins "silently dropped user messages == 0" with its mutation (remove the auto-heal/loud path ⇒ the pin reddens).

**CODE EVIDENCE.** `daemon/sources/mapper.py:248-294`, `:284-294`; `daemon/sources/registry.py:1254`; §2.10 parts (a)–(d); plan §3.7 (the named auto-heal seam); plan §10.2 **P-17** + §10.3 **P-NO-SILENT-DROP**.

**WHAT WOULD CHANGE THE ANSWER.** If auto-heal at routing time proves infeasible (lock contention, missing successor), the loud path alone still satisfies the pin (explicit error, never silence).

**STATUS.** Settled (front-door clarification 2).

---

## D-46 — The census's tool-category route: a NEW PRIVILEGED CATEGORY, `ari` only, dry-run by default

**DECISION.** The census's read surface and its act move under a **NEW PRIVILEGED TOOL CATEGORY** whose holder set is **`ari` EXACTLY** (the front-door default). The census is **dry-run by default** — it executes nothing unless the operator invokes the **explicit, audited retire act**, and that act is **the ONLY way this feature changes state**. **The pin ceremony cost is ONE commit, FIVE ordinals, all together:** (1) **4 registry entries** — the `PRIVILEGED_TOOL_CATEGORIES` member (`daemon/tools/_tool_registry.py:494-969`, **24 → 25**), the `CATEGORY_MODULES` entry (`:1350`), the names in `DYNAMIC_TOOL_NAMES` (`:26`) and `KNOWN_TOOL_NAMES` (`:1783`), plus the construction extend in `daemon/tools/instance.py`; (2) **the ari `meta.json` tail entry** (`agents/ari/meta.json:11-55`, the `tools.allow` array in **tail position** — the array-ORDER pin `tests/unit/test_board_registration.py`; the prose at `daemon/tools/_tool_registry.py:481-485`) — **nothing in any other agent's meta.json**; (3) **the metrics vocabulary bump** — `daemon/checkpoint_metrics.py:301` `VOCABULARY_VERSION` **12 → 13**, with the constant and the artifact moving in the SAME change (`:280-300`); (4) **the regenerated artifact** — `.agents/shared/metrics/tool-categories.json` **67 → 68**, via `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>` (`tests/unit/tools/test_tool_category_artifact.py:18-24`); (5) **the grep-derived pin files** — **20 pin files** re-pinned (19 test files + `test/packs/metrics_read_mutation_matrix_test.py`), the count assertions **24 → 25** across **15 sites in 14 files**, a new mutation target in the matrix pack (*"a category with no mutation target is not covered by the matrix"*, `daemon/tools/_tool_registry.py:470-475`), a new registration test (copy `tests/unit/tools/test_live_view_qa_registration.py`), and a `.agents/tester/PACKS.md` append-only row.

**REASONING.** The body-gate route (narrowing `INSTANCE_OPS_AUTHORIZED_AGENTS`, `daemon/tools/instance_ops.py:172`, and adding an ari-only body gate to the census detector) was cheaper — **zero ceremony ordinals** — but it is **NOT taken**. The new category makes the custody boundary **structural** (the category gate) instead of a convention inside a shared family, and it puts the census's detector surface behind the same gate as its act. The price is paid deliberately, and the five ordinals **must land in ONE commit** because the category count, the vocabulary version, the regenerated artifact and the pin files move as one — a partial landing is a broken build.

**CODE EVIDENCE.** `daemon/tools/_tool_registry.py:26`, `:1783`, `:1350`, `:470-475`, `:481-485`, `:494-969`; `agents/ari/meta.json:11-55`; `daemon/checkpoint_metrics.py:280-301`; `tests/unit/tools/test_tool_category_artifact.py:18-24`; `tests/unit/test_board_registration.py`; the body-gate route it replaces: `daemon/tools/instance_ops.py:172`, `:231-244`, `:1448`.

**WHAT WOULD CHANGE THE ANSWER.** If the ceremony cost were rejected at the merge gate, the body-gate route is the fallback — but it is a **different** custody model (a body-level `if` inside a shared family) and must then be re-adjudicated, not silently substituted.

**STATUS.** Settled (leader ruling, architecture-review pass — decision 1 of 4). **PER-ACT CAP (B-non-blocking-4): `25` acts per rolling 24 h per caller instance** — ari-only + dry-run default + audit-row-only already hold; exceeded ⇒ a typed refusal, NO act, ONE audit row, ONE counter fire.

---

## D-47 — The loud path's user-visible wording is a PRODUCT STRING (the Emperor may want to see it)

**DECISION.** The chat translation of the superseded refusal is **EXACTLY** this string, verbatim, for **every** superseded-chat case — **including the case where the successor does not exist yet**:

> ⚠ This session has been superseded — its instance was stopped and replaced, so your message was not delivered. Please send it again; it will reach the current session. If the problem persists, start a new session with `/new`.

**The wording does not vary with the successor's existence**, so there is exactly ONE user-visible string to maintain; the successor id, when known, is appended by the transport (plan §3.4) and is **not** part of the string. **The chat path TRANSLATES the typed refusal; it never swallows it** — `daemon/sources/registry.py:1678-1683`'s generic `except Exception` arm is the swallow site, and the registry must catch the typed refusal **explicitly, before** that arm, then perform an explicit `adapter.send(...)` (the `/new`-confirmation shape, `daemon/sources/registry.py:1342-1347`) and mark the spool row `enqueued` so a redelivery is a dedup.

**REASONING.** This is **user-visible text, not a technical constant** — hence its own decision entry, and hence the flag: **the Emperor may want to see it before it ships.** The shape is fixed by D-45 (never silence, always an explicit outcome); the wording is a product choice. It is stated ONCE here and ONCE in plan §2.10(b) — the two must not drift (POK `plan-body-ledger-agreement`).

**CODE EVIDENCE.** `daemon/sources/registry.py:1678-1683` (the generic arm), `:1342-1347` (the `/new` confirmation shape); the typed refusal transport: plan §3.4.

**WHAT WOULD CHANGE THE ANSWER.** A product ruling on the wording (e.g. dropping the `/new` hint, or naming the successor inline) changes this string — and **only** this string. The transport, the token and the pin are independent of it.

**STATUS.** Settled (leader ruling, architecture-review pass — decision 2 of 4). **⚠ PRODUCT STRING — the Emperor may want to see it.**

---

## D-48 — U6 (project deletion): the prior adjudication STANDS

**DECISION.** A **superseded row does NOT block project deletion** — the behaviour is **UNCHANGED**. `daemon/repositories/project/repository.py:1429-1436` builds the non-terminal liveness set `{RUNNING, PAUSED, QUEUED, WAITING_CHILDREN}` and **omits `idle` and `waiting`**; a superseded row is **TERMINATED** ⇒ it is not in the set ⇒ it does not block deletion — **exactly the same as any TERMINATED row today.** This lane **does NOT edit** `daemon/repositories/project/repository.py`. **The residual is stated plainly:** a project deletion during the `pending` release window leaves the release's handles to be released by the reconcile, which keys on the **record** (by instance, not by project) — so the handles still get released after the project is gone, and nothing is resurrected.

**REASONING.** The architecture review did **not** raise U6, so the prior adjudication stands unchanged. The reasoning is unchanged too: (i) the row is TERMINATED and the instance is genuinely dead from the user's perspective; (ii) blocking deletion on a `pending` release would turn a crashed release into a **project-deletion lockout**; (iii) the released handles are keyed by instance, not by project. **What WOULD change it:** if the Emperor rules that pending supersessions must block deletion, the gate becomes "no `pending` `instance_supersessions` rows for the project's instances" — a read-side change, not a status-set change (the plan introduces no `superseded` status).

**CODE EVIDENCE.** `daemon/repositories/project/repository.py:1429-1436` (the liveness set); `daemon/repositories/instance/models.py:47-126` (no supersession column); plan §9.6 and §5.5.1.

**STATUS.** Settled (carried forward, architecture-review pass — decision 3 of 4).

---

## D-49 — The zombie-reaper crash-window hole: BOTH mechanisms must be true

**DECISION.** The protection of a fenced predecessor from the zombie reaper rests on **TWO mechanisms, both required**: (1) **the reconcile RE-RUNS the P-scoped teardown** — the four-step job is FIND → **complete the P-scoped teardown (status → TERMINATED + the cancel)** → releases → SETTLE — so the row reaches TERMINATED and the scan's terminal CSV excludes it; **AND** (2) **the reaper's SELECTION consults the fence** — an additive superseded exclusion — so a row that is still **RUNNING-but-fenced** (the crash window between the tombstone and the teardown) is never selected either. **⇒ The earlier claim "a superseded row is NEVER selected by the reaper" is CORRECTED: it is true only while the row is TERMINATED.**

**REASONING.** In the crash window the row's status is still `RUNNING`, so `find_zombie_instances`'s `status NOT IN (terminal_csv)` (`daemon/repositories/instance/repository.py:2664`) does **not** exclude it; the reaper's act is `terminate_instance` (`daemon/services/job_queue_service.py:2394`) ⇒ **child cascade ⇒ D8 violated**. Neither mechanism alone is sufficient: the reconcile's teardown alone leaves a window between the crash and the reconcile's next tick, and the scan exclusion alone leaves the row RUNNING (which the auto-continue selector would re-drive — P-10). **⇒ Both.**

**OUT OF SCOPE — REPORT ONLY.** The reaper's two TOCTOU defects (the `_has_live_work` probe lacks the scan's defer-lane self-shield exemption; it **FAILS OPEN** on probe error) are **NOT fixed by this lane** — they are owned by another lane and are reported in plan §15 item 8 and `## Disagreements` (D-25). The fence's protection does not depend on the reaper's guard (P-12(b)).

**CODE EVIDENCE.** `daemon/repositories/instance/repository.py:2664` (the scan's selection), `:2677-2681` (the anti-join), `:2555-2560` (the terminal CSV); `daemon/services/job_queue_service.py:2394` (the act), `:2379` (`_has_live_work`), `:2836-2841` (the fail-open); plan §3 row B25, §9.1 step 2, §10.2 P-12.

**STATUS.** Settled (leader ruling, architecture-review pass — decision 4 of 4).

---

## D-50 — `source="api"` lane: forward the user-POST lane, split the machine re-send

**DECISION.** The `source="api"` value is shared by two lanes. **FORWARD the user-POST lane** (`daemon/routers/messages.py:765`) — dropping it would silently discard a user's words, contrary to the never-swallow property (P-17). **SPLIT the machine re-send** (`daemon/services/job_queue_service.py:2745-2749`) at its source into a distinct machine-shaped source value so it falls in the machine class (drop + log + count). **Recorded per the reviewer's adjudication** (plan-review.md §"Adjudications made by the reviewer", A4/A4b).

**REASON.** Dropping the user-POST lane would silently discard user-authored API messages — that would require an explicit front-door ruling, which nobody has given. The machine re-send is machine-originated and can be re-stamped without user impact.

**STATUS.** Settled (reviewer adjudication, front door accepts).

## D-51 — D14 kill switch: default-ON; OFF = the LEGACY path WHOLESALE; read at S0 BEFORE the mint

**DECISION.** The supersession act ships **default-ON behind a documented kill switch** (`INSTANCE_SUPERSESSION_ENABLED`, plan.md §7). **THE OFF PATH (B9 ruling, stated ONCE in plan.md §2.3):** the switch is read at **S0, BEFORE S4's mint**; **OFF selects the LEGACY `/new` path WHOLESALE** — delete the binding, terminate the predecessor, mint the successor — with **NO supersession record and NO fence**. **OFF NEVER mints an orphan S** (the legacy ordering is unchanged, so the only S is the legacy spawn that consumes the binding). The fence reads the RECORD, never the switch: an already-written record keeps fencing its target after OFF, and a later ON does not retro-fence a legacy predecessor.

**REASONING.** The switch gates the ACT, not the fence; a refusal-shaped OFF would leave an unstated legacy path surviving (the B9 defect) and could mint an orphan S. Selecting the LEGACY path wholesale keeps OFF's behaviour EXACTLY today's and keeps the rollback lever honest.

**CODE EVIDENCE.** `daemon/sources/registry.py:1249`/`:1252-1268` (the `/new` site; the legacy delete `:1258`, terminate `:1265`, spawn via the mapper); the switch read `daemon/services/settings_service.py:1478-1483` (`get_overrides`, fail-open per row); the wedge precedent `daemon/services/waiting_children_watchdog.py:1117-1152`.

**STATUS.** Settled (approver iteration 001, B9 ruling — the decision was previously ABSENT from this ledger).

## D-52 — the read-error lever: ABSENT ⇒ `fail_open` (NEUTRAL = today's behaviour); `fail_closed` = audited operator OPT-IN

**DECISION.** The read-error lever `INSTANCE_SUPERSESSION_READ_ERROR_MODE` (plan.md §7.6) resolves an **ABSENT config to `fail_open`** — NEUTRAL = today's behaviour: a fence-read database error **lets the turn proceed** (logged + counted + audited). **`fail_closed` exists ONLY as an audited operator OPT-IN** (the deliberate, bounded inversion; the invariant knowingly restored). **THE AUDIT:** the lever flip goes through the `POST /api/settings` write path (`daemon/routers/settings.py:1035-1040`), which logs the audit line, and every refusal taken under EITHER mode increments the `supersession-read-failed` counter (§6) and is audited. **THE ACCEPTED CONSEQUENCE:** under the default posture, a fence-read DB error admits one turn on a superseded instance — today's behaviour — **and it is COUNTED**.

**REASONING.** A read failure must not start refusing turns that used to run — that would invert the house default for EVERY non-superseded instance: **G2 is fail-open today** (`daemon/services/instance_messaging.py:4705` "Best-effort fail-open: a failed flip never blocks the turn"). The default therefore inverts NOTHING; the deviation exists only when the operator opts in (guideline Clause 1's NEUTRAL rule, `docs/guidelines/guideline-absent-config-neutral.md:17`; the lever's documentation + exposure is exception row 13).

**CODE EVIDENCE.** `daemon/services/instance_messaging.py:4705` (the fail-open try/except at `:4710-4719`); `daemon/services/settings_service.py:1478-1483` (`get_overrides`, fail-open per row); `daemon/routers/settings.py:1035-1040` (the audited settings write path); plan.md §7.6, §3.1 (O-1), §10.2 P-READ-LEVER.

**STATUS.** Settled (approver iteration 003 — the iteration-002 lever wording had stated the default both ways; this decision is the single record).

---

## R1–R4 coverage

- **R1 (lifecycle bound to the chat)** → §5.6 (scope/eligibility) and §12.binding (the binding key).
- **R2 (new instance for same binding ⇒ predecessor truly stopped)** → §2 (the `/new` choreography), §2.10 (no silently dropped user messages; auto-heal + loud fallback), §3.7 (the named mapper auto-heal seam).
- **R3 ("truly stopped" = system-enforced release of watches/triggers/schedules)** → §4 (the release list, R1–R16). **PARTIAL:** Ari-room MEMBERSHIP is wired into the supersede release via the **SERVICE-LEVEL** `leave_room` (`daemon/repositories/room/service.py:401-416`) — an additive act that off-loads to the data layer (`daemon/repositories/room/repository.py:1155-1167`) and adds the F-3 content-free `room_left` lifecycle broadcast — though `leave_room`'s only caller today is `joined_room_context.py:1232` (S8; NOT wired into terminate); the instance-global `working_tags` (instance metadata, `daemon/repositories/room/service.py:500`) need the NEW `release_room_presence(instance_id)` (§4 R16; owned by plan §11 PHASE 5) — **OPEN until that function lands.** **C1 consequence (R3 amendments):** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. `list_member_rooms` ALREADY EXISTS (`daemon/repositories/room/repository.py:944-978`) — Phase 5's owned work is the leave sweep + owner-safe variant + tags clear, not the reader. (Owner-row caveat: a superseded OWNER's name may still render until the owner-safe variant lands; tags remain blanked either way.)
- **R4 (no revival — durable, restart-safe, checked inside the action's own path)** → §3 (fence reads the record, source-classed refusal), §9 (reconcile), §10 (tests, incl. the **P-17** silent-drop pin and its §10.3 mutation **P-NO-SILENT-DROP**).

---

## U-adjudications — doc 04's designer decisions (U10–U30)

Adjudicated below. Clusters collapsed per the commission: {U11, U20}, {U24c, U26}, {U24b, U25}, {U18, U12}. Where a leader direction already answers a U-item, that is stated and the item moves on.

---

## U-10 — Standing-duty vs legacy-zombie when `recurrence` lies

**DECISION.** Classification does **NOT** use `recurrence` at all. The (b′) predicate is `armed ∧ bound` (`is_armed` `daemon/services/scheduling_service.py:680-690` + the two binding carriers C1/C2), so a lying `recurrence` cannot misclassify a CLASS; it only affects the **CADENCE LABEL** (U-18).

**REASONING.** `recurrence` is not a cadence (a chain row stores `recurrence="once"` and re-arms itself). Using it for classification would misclassify the Emperor's **weekly** disk-watch as a plain one-shot, and a plain one-shot does NOT re-arm (`_is_one_time_executed = True`, `daemon/sources/adapters/scheduler.py:1133`). The standing-duty predicate is `∃ an ARMED arm bound to I` (§5.1) — `recurrence` is never read.

**CODE EVIDENCE.** `daemon/services/scheduling_service.py:680-690` (`is_armed`); `daemon/repositories/source/models.py:99-119` (no `recurrence`/`armed`/`chain`/`creator_instance_id` columns — all JSONB); `daemon/sources/adapters/scheduler.py:538-545`, `:1081-1141`, `:1133`, `:1143-1269` (chain re-arm).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules that `recurrence` should drive classification, the predicate gains a third conjunct and the (b′) ruling's "ANY recurrence" clause is violated.

**STATUS.** Settled.

---

## U-11 / U-20 — Class label derived vs persisted (clustered)

**DECISION.** **DERIVED at read time** (the D-19 field model, `daemon/tools/instance_read.py:22-38`: separate booleans `is_binding_current` / `is_standing_duty`, display class computed). Persisted would be a second source of truth.

**REASONING.** The read surface carries both booleans and computes the display class. Persisting a `class` column would create a second source of truth that can drift from the booleans (and from the record). The fence reads the record, not a class column.

**CODE EVIDENCE.** `daemon/tools/instance_read.py:22-38` (the field model); `daemon/repositories/instance/models.py:47-126` (no class column).

**WHAT WOULD CHANGE THE ANSWER.** If a consumer needs the class indexed/queryable at SQL level, a persisted column becomes justified — but the booleans remain authoritative and the column is a cache.

**STATUS.** Settled.

---

## U-12 / U-18 — Husk detector's exclusion arm takes the supersede class; standing-duty wins (clustered)

**DECISION.** **YES, a NEW exclusion arm is REQUIRED.** A `superseded` row with an `inbound-message` stamp gets `by_design="none"` at `daemon/tools/instance_read.py:1739-1769` ⇒ NOT excluded by `:1834-1835` ⇒ it IS flagged today. Order: **standing-duty first, then the supersede record, then the husk `by_design` arm.** Standing-duty wins (an armed arm is the louder cost signal); the U-12 exclusion arm covers it.

**REASONING.** The husk lane's candidate SQL has NO standing-duty exclusion (`daemon/services/husk_recovery.py:688-723`) and `ACTIONABLE_INTENTS` INCLUDES `"schedule-fire"` (`:189`) ⇒ an armed, schedule-bound instance that has not yet delivered a fire is a husk candidate today. The exclusion is ADDITIVE (negative control C discipline). Standing-duty wins because an armed arm is a live obligation; a husk is a dead row.

**CODE EVIDENCE.** `daemon/tools/instance_read.py:1739-1769` (Gate 0), `:1834-1835` (the exclusion); `daemon/services/husk_recovery.py:189`, `:688-723`; `daemon/repositories/instance/repository.py:184-204` (`never_dispatched_state_expr()`).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules husk wins, the standing-duty instance is terminalized — the cost problem he complained about.

**STATUS.** Settled.

---

## U-13 — Deferred-delivery release leaves a durable receipt record — **AMENDED (iteration 002): PRESERVED row, existing `skipped` member, no new `released` state**

**DECISION (AMENDED, iteration 002).** **YES: row PRESERVED (never a hard delete)**, closed with the **EXISTING `ExecutionStatus.SKIPPED` member** — **NO new `released`/`superseded` receipt-state member is introduced** (no new status anywhere; plan.md §13.3) — and the receipt lands in the supersession record (`after_snapshot`).

**REASONING.** A hard delete destroys the evidence that a delivery was ever pending. The PRESERVED row (closed as `skipped` — an existing member) keeps the row as history and the receipt in `after_snapshot` lets the reconcile verify idempotency.

**CODE EVIDENCE.** `daemon/repositories/source/models.py:234-246` (`ScheduleExecution`; `status` is a plain TEXT column `:246`); `daemon/repositories/source/models.py:40-62` (`ExecutionStatus` pure-Python enum); `daemon/repositories/source/repository.py:804-861` (`cancel_source_config` writes no reason).

**WHAT WOULD CHANGE THE ANSWER.** A decision to hard-delete (destroys pending-delivery evidence) or to archive (adds a third state without changing release semantics).

**STATUS.** Settled (D-20).

---

## U-14 — Retire composes `instance_terminate` or gets its own budget rail

**DECISION.** The census APPLY act is a **separate, user-authorised act**: its own audit action + user provenance, and it must NOT consume the shared fleet terminate budget (3/24h; 1/24h protected).

**REASONING.** The terminate budget counts rows with `action == ACTION_TERMINATE` (`daemon/repositories/instance_ops/repository.py:328-345`, `:347-372`). If the census act reused that action it would consume the budget and a second `/new` of a day would be refused. The census act carries its own action string (free TEXT) and its own counter.

**CODE EVIDENCE.** `daemon/repositories/instance_ops/repository.py:66-68` (`ACTION_TERMINATE`); `:328-372` (the budget rails); `daemon/tools/instance_ops.py:1448` (the family signature precedent with `dry_run=True`).

**WHAT WOULD CHANGE THE ANSWER.** If the Emperor rules the census act should be a terminate, it consumes the budget — the second `/new` of a day is refused.

**STATUS.** Recommendation (Emperor-adjacent).

---

## U-15 — Which binding row does a retire delete

**DECISION.** The **CHAT binding row(s) only**; schedule bindings belong to standing-duty, which the zombie census never touches.

**REASONING.** The chat binding is `(source_id, external_user_id)` of the chat source (`daemon/sources/registry.py:1254`); the schedule binding is a different row `(schedule_id, schedule_id)` (`daemon/tools/self_alarm.py:968-982`). The census only retires chat-origin legacy zombies, so only the chat binding row is touched.

**CODE EVIDENCE.** `daemon/sources/registry.py:1254`; `daemon/tools/self_alarm.py:968-982`; `daemon/repositories/source/models.py:138-176` (`instance_mappings`).

**WHAT WOULD CHANGE THE ANSWER.** If the census also retires standing-duty sessions, the schedule binding rows must be touched — but the census never does (advisory only, §12.5).

**STATUS.** Settled.

---

## U-16 — "Dry-run by default" satisfied by the family's existing default

**DECISION.** The tool's **own default MUST be dry-run**; verify whether the family's default already is, and if not, state that the tool sets it explicitly.

**REASONING.** The family precedent `daemon/tools/instance_ops.py:1448` carries `dry_run: bool = True`. The census tool follows that precedent and sets `dry_run=True` explicitly in its own signature (P1 pin). The census never mutates on a default invocation (P2 pin).

**CODE EVIDENCE.** `daemon/tools/instance_ops.py:1448` (the family signature); `daemon/tools/instance_read.py:1278-1280` (the husk detector's "NEVER repairs anything" posture).

**WHAT WOULD CHANGE THE ANSWER.** If the family default is flipped to False, the census tool must set it explicitly — the P1 pin catches the regression.

**STATUS.** Settled.

---

## U-17 — Five-class requirement needs a new observer-channel kind + `VOCABULARY_VERSION` bump

**DECISION.** A new kind IS needed (`KNOWN_KINDS` = 4 at `daemon/services/observer_channel/writer.py:148-153`), in **UNDERSCORE** form (`_KIND_RE` `:352` rejects hyphens). **The `VOCABULARY_VERSION` bump is NOT required for an observer-channel kind** — the marker moves only on the TOOL-CATEGORY axis (`tests/unit/metrics/test_metrics_family_adjudication.py:1013-1056`). It IS required if §12's census tool registers a new PRIVILEGED tool category, in which case the bump + the regenerated `.agents/shared/metrics/tool-categories.json` land in the SAME commit.

**REASONING.** Two different axes: the observer-channel `$.kind` (an event-record field, underscore grammar) vs the tool-category vocabulary (the `VOCABULARY_VERSION` marker). A new observer-channel kind is a catalog addition, not a tool-category registration. The census tool's category decision (body-gate vs new privileged category) determines whether the marker moves.

**CODE EVIDENCE.** `daemon/services/observer_channel/writer.py:148-153` (`KNOWN_KINDS`), `:352` (`_KIND_RE`), `:705-706` (enforcement); `daemon/checkpoint_metrics.py:301` (`VOCABULARY_VERSION = 12`); `tests/unit/metrics/test_metrics_family_adjudication.py:1013-1056`.

**WHAT WOULD CHANGE THE ANSWER.** If the census tool registers a new privileged category, the marker moves (12 → 13) in the same commit.

**STATUS.** Settled.

---

## U-19 — Display class when BOTH current and standing-duty

**DECISION.** Carry **BOTH** booleans; `standing-duty` wins for the COST view, `current` wins for the re-route semantics. They are ORTHOGONAL by design (the ruling says "whether or not it is current").

**REASONING.** The two notions answer different questions: "is this instance burning money for nobody?" (cost) vs "where does the next chat message go?" (routing). Collapsing them into one boolean would lose information.

**CODE EVIDENCE.** `daemon/tools/instance_read.py:22-38` (the field model); `daemon/sources/registry.py:1254` (binding resolution); `daemon/sources/mapper.py:296-323`.

**WHAT WOULD CHANGE THE ANSWER.** If a consumer needs a single winner, the cost view's `standing-duty` is the safer default (an armed arm is a live obligation).

**STATUS.** Settled.

---

## U-21 — Does the audit row need a NEW `action` value

**DECISION.** **YES — TWO DISTINCT ACTIONS** (free-text action, no schema change): `action="instance_supersede"` for the real supersession and `action="instance_supersede_skip"` for the standing-duty SKIP (**B5 ruling**). The SKIP's action MUST be distinct so a ledger scan for `instance_supersede` can never mistake a LIVE standing-duty session for a superseded one.

**REASONING.** `action` is free TEXT (`daemon/repositories/instance_ops/repository.py:66-68`); no closed-set validator. A single action would let the SKIP's row be read as a supersession (the B5 defect); two free-text actions cost nothing (no schema change) and make the discrimination structural.

**CODE EVIDENCE.** `daemon/repositories/instance_ops/repository.py:66-68` (`ACTION_TERMINATE` is a constant, not an enum); `daemon/repositories/instance_ops/models.py:128` (`action` plain Text); `daemon/repositories/instance_ops/models.py:152` (`outcome` plain Text, no CHECK).

**WHAT WOULD CHANGE THE ANSWER.** SETTLED by B5: the distinct action is now REQUIRED (a live standing-duty session must never render as superseded); a second counter beyond M4 remains unnecessary.

**STATUS.** Settled.

---

## U-22 — Does the `/new` skip write ONE row or a Tier-2 `pending`→`settle` pair

**DECISION.** The **SKIP is a single act with no cross-subsystem release ⇒ ONE row** (`action="instance_supersede_skip"` — the B5 distinct action — `outcome="committed"`, reason standing-duty; it writes NO row in `instance_supersessions`). The **SUPERSEDE** (with releases) is the Tier-2 pair (`pending` → `committed`).

**REASONING.** The skip does not release anything (no tombstone, no terminate, no release) ⇒ there is no in-flight window to heal ⇒ no `pending` state is needed. The supersede has a multi-subsystem release ⇒ Tier-2 write-ahead with a `pending` tombstone.

**CODE EVIDENCE.** `daemon/repositories/instance_ops/repository.py:157-203` (`write_audit_ahead` → `pending`); `:205-239` (`settle_audit`); `daemon/tools/instance_ops.py:1527-1551` (the Tier-2 precedent with the except arm leaving the row at `pending`).

**WHAT WOULD CHANGE THE ANSWER.** If the skip ever gains a release step, it becomes a Tier-2 pair.

**STATUS.** Settled.

---

## U-23 — Counter via bare `register_counter` or the F13 family route

**DECISION.** The **FAMILY route** (`register_family_metric` in a `w<N>.py` wiring module; the module's import IS the registration) — it carries the verdict row + band. Part-a2r chose **family F26 with band 256**; keep it.

**REASONING.** The family route gives the counter a verdict row, a `REGISTERED_FAMILIES` member, a band, and `vocab.py` `allowed_values` — the house's full registration shape. A bare `register_counter` would skip the family metadata and the band assertion. F26 is the next free id (`REGISTERED_FAMILIES` holds **20 members** at this tip — B-non-blocking-2 corrected from "22").

**CODE EVIDENCE.** `daemon/services/metrics_query/wiring/registry.py:74-150` (`register_family_metric`); `daemon/services/metrics_query/wiring/__init__.py:26-33` (import IS registration); `daemon/services/metrics_query/wiring/adjudication.py:128-152` (`REGISTERED_FAMILIES`).

**WHAT WOULD CHANGE THE ANSWER.** If the counter needs no family metadata, a bare `register_counter` suffices — but the house convention is the family route.

**STATUS.** Settled.

---

## U-24 — What exactly the successor's context line says

**DECISION.** Provide a **TEMPLATE** naming P's uuid, its class (standing-duty), and its arms (label · cadence(PROXY) · next fire); mark the final wording as the designer's/Emperor's.

**REASONING.** The line's content is a product decision (doc 03 §U24); the plan fixes the *shape* (P's id + class + arms triple) and leaves the wording. The cadence is a PROXY (D-19) and must be labelled as such.

**CODE EVIDENCE.** `daemon/services/context_messages.py:2608` (the injection seam); `daemon/services/context_block.py:37-89` (`_make_context_message`); `daemon/services/pok_context.py:117-170` (the seam to copy).

**WHAT WOULD CHANGE THE ANSWER.** The designer/Emperor's final wording.

**STATUS.** Template fixed; wording open.

---

## U-24b / U-25 — Reuse `instance_ops_audit` or mint a new ledger; which surface carries the in-flight tombstone (clustered)

**DECISION.** **REUSE the `instance_ops_audit` LEDGER for the ACT rows and ADD a DEDICATED supersession table for the state machine + handle list** (additive + reversible, record shape chosen on capacity; leader direction 1 + doc 03's recommendation + clarification 1). The dedicated row's `status='pending'` IS the tombstone (Tier-2 write-ahead); the ledger's `outcome="pending"` act row is its act-side mirror. The husk-ledger shape is REJECTED — a closed, CHECK-enforced vocabulary is a 3-edit new-kind ask.

**REASONING.** `instance_ops_audit` already has the in-flight state machine (`pending` is one of the five outcomes), the settle path, the JSON snapshots, the actor/provenance fields, and a free-text `action` ⇒ the ledger half needs no migration. The STATE MACHINE + HANDLE LIST half needs a dedicated table (one new `.sql`, additive + reversible) because the ledger's single `target` column cannot carry the successor id or the binding key as first-class columns (clarification 1). A new ledger in the husk-ledger shape would cost a new `.sql` + model + repository + pins, and the husk ledger has NO in-flight state machine (no update/delete method).

**CODE EVIDENCE.** `daemon/repositories/instance_ops/models.py:50-182`; `daemon/repositories/instance_ops/repository.py:59-64` (five outcomes), `:157-203` (write-ahead), `:205-239` (settle); `daemon/repositories/husk_recovery/repository.py:19-20` (no update/delete).

**WHAT WOULD CHANGE THE ANSWER.** If capacity re-evaluation favours the ledger-only shape (e.g. the successor id + binding key accepted as JSONB-only with a queryable view), the dedicated table is dropped. The husk-ledger shape is not the alternative — it is rejected (closed + CHECK-enforced `kind` vocabulary, no in-flight state machine).

**STATUS.** Settled (D-03) + clarification 1 (capacity-driven; the record shape is chosen on capacity, not on migration count).

---

## U-24c / U-26 — Thread chat provenance to the mapper, or stamp `provenance_class="direct"` with NULL `root_message_id` (clustered)

**DECISION.** Stamp `provenance_class` via `classify_user_origin` at the `/new` site and **DISCLOSE the NULL `root_message_id` as a limit.** Threading provenance down to the mapper widens the change surface; the classifier is the house's single source of truth (`daemon/tools/upgrade_journal.py`).

**REASONING.** The provenance columns exist (`provenance_class`, `provenance_depth`, `root_source`, `root_message_id`, `confirmed_target_id` — `daemon/repositories/instance_ops/models.py:158-172`). Threading the triggering message's source/message id down to the mapper would widen the change surface across the ingress + mapper + repository. Stamping at the `/new` site via `classify_user_origin` keeps the change local; the NULL `root_message_id` is disclosed as a limit.

**CODE EVIDENCE.** `daemon/repositories/instance_ops/models.py:158-172` (provenance columns); `daemon/tools/upgrade_journal.py` (`classify_user_origin`); `daemon/sources/registry.py:1249-1329` (the `/new` site).

**WHAT WOULD CHANGE THE ANSWER.** If a consumer needs the triggering message id, the provenance must be threaded down to the mapper.

**STATUS.** Settled (with the NULL disclosed).

---

## U-27 — Where the token rule is WRITTEN for the second actor

**DECISION.** In the record surface's own docstring **AND** the skill/template that authors the commission; register both in the dispatching-skills map. Hard fact: `daemon/` imports `disk_inflight_detector` NOWHERE (only string mentions at `daemon/tools/upgrade_journal.py:6032`/`:6042`) ⇒ a daemon-side second actor cannot parse a `kind=` message token, so the rule must also be stated on the surface the daemon actor actually reads (the audit row's `action`/`reason` field).

**REASONING.** The parser lives outside the daemon package. The token is authored correctly but not machine-parsed by any daemon consumer today. The rule must therefore be restated where the daemon actor reads (the audit row's `action`/`reason`), not only in a skill template.

**CODE EVIDENCE.** `scripts/maintenance/disk_inflight_detector.py:748-770` (parser); `daemon/tools/upgrade_journal.py:6032`, `:6042` (the only string mentions); `tests/unit/test_skill_dispatch_grammar.py:179` (the only in-repo consumer, via `sys.path.insert`).

**WHAT WOULD CHANGE THE ANSWER.** If the parser is re-homed into the daemon package, the obligation moves with it.

**STATUS.** Settled (with the daemon-parser gap carried as OPEN-1).

---

## U-28 — Do the tokens need registration as CLEANUP kinds in `CLEANUP_KIND_TOKENS`

**DECISION.** **NO.** Deliberately NON-cleanup (the disk verdict must exclude them) but they must still be SEEN by the detector. Note the hyphen problem bites first: an underscore token is not parseable as a `kind=` message token, so this question applies only to the message-token layer.

**REASONING.** `CLEANUP_KIND_TOKENS` is the disk detector's vocabulary (`scripts/maintenance/disk_inflight_detector.py:736`). Widening it would make a disk census read a supersession act as a disk-cleanup writer — the exact false-in-flight the house rule forbids. The supersede tokens are authored as hyphen-form message tokens (parseable) and are deliberately excluded from the cleanup set.

**CODE EVIDENCE.** `scripts/maintenance/disk_inflight_detector.py:732-733`, `:736` (`CLEANUP_KIND_TOKENS`); `:748-770` (parser); `:1495-1536` (`classify()` precedence).

**WHAT WOULD CHANGE THE ANSWER.** If a future consumer needs the supersede tokens in the cleanup set, the false-in-flight risk must be re-evaluated.

**STATUS.** Settled.

---

## U-29 — Does the read surface's `arms[]` need the OWNER-SIDE projection now, and which carrier

**DECISION.** **YES.** Ride Carrier A (`instance_read`), zero `api.py` touch, built from `instance_mappings` + `config["creator_instance_id"]` — **NEVER** from the agent-facing listing (which has no owner field: `daemon/tools/scheduling.py:206`, `_full_doc_` `:353-379`).

**REASONING.** Arm ownership is unreadable from the agent-facing schedule listing (it filters by AGENT and exposes no owner instance). The owner facts are `instance_mappings.mapping_metadata["bound_to_caller"]` (`daemon/tools/self_alarm.py:979`) and `source_configs.config["creator_instance_id"]` (`daemon/services/scheduling_service.py:1180`). Riding Carrier A (the read surface) needs no `api.py` change.

**CODE EVIDENCE.** `daemon/tools/scheduling.py:206`, `:353-379` (no owner field); `daemon/tools/self_alarm.py:979`; `daemon/services/scheduling_service.py:1180`; `daemon/repositories/source/repository.py:722-748` (no JSONB filter today).

**WHAT WOULD CHANGE THE ANSWER.** If the owner projection is deferred, the census cannot render arms — the census's core value.

**STATUS.** Settled.

---

## U-30 — Does the retire act also need the typed commission token

**DECISION.** Tool-internal acts do **NOT** (the Tier-2 audit row IS the surface); out-of-tool acts (scripts, `/new` ingress) **DO**. The census APPLY act is a TOOL act ⇒ audit row sufficient; the commission message that triggered it may carry the token if dispatcher-authored.

**REASONING.** The house rule: a read-only measurement lane carries no `kind=` token; the act carries one. The census APPLY act is a tool act with an audit row as its surface, so the token is optional. If a dispatcher (not the tool) authors the commission message, the token may be stamped on that message's final line.

**CODE EVIDENCE.** `daemon/tools/instance_ops.py:1448` (the family signature with `dry_run=True`); `scripts/maintenance/disk_inflight_detector.py:732-736`, `:748-770` (token grammar); `daemon/repositories/instance_ops/repository.py:186` (write-ahead).

**WHAT WOULD CHANGE THE ANSWER.** If the act is invoked from a script (not a tool), the token is required.

**STATUS.** Settled.

---

## Front-door corrections (C1–C6) and reconciliations (R1–R3)

Recorded here for the decision ledger; full detail in plan.md (Disagreements / CHANGES).

- **C1 (zombie reaper is NOT a fence row).** Report-only: the reaper's two defects (TOCTOU guard lacks self-shield exemption; fails OPEN on probe error) are owned by another lane. §15 item 8 + D-25.
- **C2 (token names are underscore forms).** `_KIND_RE` rejects hyphens; record/observer kinds are underscore; commission-message token is hyphen. Two vocabularies, per-surface. §3.1.1 / §3.4 / §6.3.
- **C3 (release must clear `schedule_executions`).** Belt-and-braces: clear instance's `schedule_executions` rows + carrier deferral bookkeeping; fire/redrive path consults the fence. §4 R13 note.
- **C4 (claim-gate fence avoids editing `task/repository.py`; `heartbeat_emit_stuck` bypasses status exclusion).** Fence consulted at the disjunct in the caller. §3 / §11.
- **C5 (D-2 confirmed: chat-born instances DO carry `dispatch_intent`).** Follows doc 02; dispatch-intent stamp cannot separate chat from husk — only `instance_mappings` presence. §5.5.
- **C6 (merge-surface refinement).** `fix/boot-recovery-stranded-lanes` is a merge-order constraint, not a blocker; verdicts per file in §11.1.
- **R1 (successor's opening-context seam).** Resolved: prefer `[SYSTEM CONTEXT: …]` seam (`daemon/services/context_messages.py:2608`), zero LLM calls, D9 holds. Rejected: content-riding via `daemon/sources/registry.py:1496-1502`/`:1607`.
- **R2 (handle vocabulary).** Resolved: §6 vocabularies imported from §3/§4 by reference.
- **R3 (D-number namespaces).** Resolved: §16 disambiguates ruling series (D6–D14) from doc 01's defect series (D1–D16); D12 = durable record of what was released.

## Review-revision adjudications (S1–S3, S8–S25, R3 amendments, binding conditions)

Recorded per the review-revision pass (plan-review.md) and the front door's binding conditions. Full detail in plan.md (§3, §4, §9, §10, §12.9, §16, CLARIFICATION 3, Open items).

### S1 — agreed, with one bound (status-blind deferral resolver)
- **B41 added** to the fence table (`daemon/sources/adapters/scheduler.py:3052-3091`); B16 extended; the busy-leg disposition is **BOUNDED**: **R5's DISARM is the cure** — the resolver still returns P via the schedule's OWN `(source_id, source_id)` binding row (`daemon/sources/adapters/scheduler.py:3066-3068`), which R10 never re-points and R6 leaves in place; B41 is the crash-window backstop, not the cure.
- **Bounded log policy:** refusal logs are **rate-limited to 2 log lines per `(instance_id, surface)` per 60-second window — one at first refusal, one at window close**; the counter increments on every refusal; the log fires on the first refusal of each window and on a final summary at window close. **Key site:** the rate-limit key is constructed at the refusal site (the fence's refusal path, `daemon/services/instance_messaging.py`-adjacent refusal + the scheduler refusal leg) — NOT in the audit writer. **Clock:** monotonic (`time.monotonic()`), injectable for tests. **Window:** tumbling 60 s anchored at the first refusal of each window; lazy close summary emitted on the next refusal after expiry (no timer thread). **Store:** an in-memory per-daemon store is acceptable FOR LOG RATE-LIMITING ONLY — it is never a source of truth for the fence (the fence reads the `instance_supersessions` record, never this store). **Limit:** 2 lines per `(instance_id, surface)` per 60-second window — one at first refusal, one at window close (the counter still increments on every refusal). **A3 settled (cycle-3): 2 lines per `(instance_id, surface)` per 60 s window — one at first refusal, one at window close.**

### S2 — ratified, with five binding conditions (D7 exception)
The front door adjudicated option (a): **FORWARD / TRANSLATE P's pre-supersession queued CHAT rows to S.** Narrowing "silently dropped user messages == 0" to in-window arrivals would require an explicit new front-door ruling — not ours to grant. D7 governs watches and schedules (artefacts that would re-create an event flood on an instance with no context for them); a queued chat message is a **user DELIVERY**, not an event subscription, so it is forwarded, not dropped. Machine-origin queued rows keep the drop disposition.
- **(i) Source class by TRUE ORIGIN, never by role.** `role == "user"` is NOT a discriminator (the scheduler adapter stamps alarm fires as `role=user` — "source=scheduler ⇒ HUMAN"). The discriminator is the `message_queue.source` column (`daemon/repositories/message_queue/models.py:64`, stamped unconditionally at `instance_messaging.py:3169`); neither `role` nor the presentation enum `type` is a discriminator. **Test name:** `test_supersession_forward_source_class_by_origin` — a scheduler-stamped `role=user` row is DROPPED while a real chat row is FORWARDED. (plan.md P-17, §4 R2 amendment, §2.10.)
- **(ii) Forwarded rows carry an explicit marker and keep their original order:** *"pre-supersession, from predecessor `<id>`, sent `<ts>`"* — so the successor can ASK the user instead of assuming a stale request is live. **Zero extra LLM calls** — the marker rides the message's own context.
- **(iii) The count of forwarded rows is part of the supersession record** (`forwarded_chat_rows` in `instance_supersessions`).
- **(iv) Idempotent under repeated supersession:** a forwarded row is marked `forwarded_from_predecessor=<P>` (in the row's metadata) so a second supersede of S travels the rows ONCE — never dropped, never duplicated.
- **(v) Non-chat queued rows are dropped + logged + counted** exactly as the source-classed refusal already designs (§3.4, §4.4(d)).

### S3 — agreed (idempotent CAS re-point from the record, then settle)
- §9.1 gained **step 2b** (idempotent CAS re-point from the record: read `successor_instance_id` + binding key from the `instance_supersessions` row; CAS on the expected predecessor; loser re-reads; no successor ⇒ the typed `SupersededBindingRefusal`, NO delete (the S-row-hard-deleted branch)) **THEN settle**. §4.2 step 7 qualified ("on the reconcile path the re-point is step 2b"). P-4 and P-13 extended.
- **Crash window pinned both ways, one test per direction:** (a) crash BEFORE the re-point — the binding still names the fenced predecessor; the reconcile re-runs step 2b and re-points it (no successor ⇒ the typed `SupersededBindingRefusal`, no delete); **the user sees an explicit refusal / loud error until the reconcile lands, never silence.** (b) crash BEFORE the releases — the predecessor is fenced but its handles are still armed; the reconcile re-runs step 2b (idempotent no-op if already re-pointed) then step 3; **the user sees the refusal (no turn) but no wake, no spend, no LLM call.** (P-13, `test_supersession_reconcile.py`.)

### R3 — ruling (membership branch taken)
- **Branch taken: data-layer membership release at T, wiring the existing `leave_room` service-level function** — NOT terminal blanking — because `leave_room` already exists as `RoomChatService.leave_room` (`daemon/repositories/room/service.py:401-416`). The release act calls `leave_room` per ACTIVE membership (additive), plus clears the instance-global `working_tags` via the new `release_room_presence(instance_id)` (Phase 5). Owner-row handling (`RoomLeaveOwnerError`) still required; until the owner-safe variant lands, an owner's **name** may still render (tags blanked either way).
- **Evidence:** `room/service.py:401-416` (`RoomChatService.leave_room`: state → `left`, never deletes; OWNER raises `RoomLeaveOwnerError`), `room/repository.py:891` (ACTIVE filter), `room/repository.py:896-921` (terminal blanking), `daemon/repositories/room/service.py:500` (instance-global `working_tags`), `joined_room_context.py:1232` (the only caller of `leave_room` today — hence S8: not wired into terminate).
- **C1 consequence:** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. `list_member_rooms` ALREADY EXISTS (`daemon/repositories/room/repository.py:944-978`) — Phase 5's owned work is the leave sweep + owner-safe variant + tags clear, not the reader.
- **Pin added:** `P-ROSTER-INVISIBLE` (three mutations: leave_room no-op → red; drop ACTIVE filter → red; drop terminal blanking → red).

### Adjudications (S9, S13, S14, S15) — one line each
- **S9 (b′ predicate vs body):** the predicate is `is_armed ∧ LIVE ∧ bound` — body wins over the coverage row; the LIVE narrowing is door-facing (three false positives excluded: fired-but-unconsumed, wedged past the lateness cap, errored adapter). Coverage row at §16 updated to cite §5.1.
- **S13 (negative control A over-compensates):** for a **superseded + machine** target the notifier must NOT compensate (re-arming a watcher that will be refused again is the unbounded loop); the row is dropped/released instead. For every other class ⇒ compensate (at-least-once preserved). CAS-claim lane branches on the typed refusal's `source_class`.
- **S14 (cancel-throws hole + mutation):** if the cancel throws, the row may rest RUNNING with a `pending` tombstone; the fence still bites (it reads the record) and the reconcile re-runs the teardown. Mutation leg "cancel primitive raises" added to §2.9.
- **S15 (CAS-only vs row lock):** CAS alone is sufficient — the predicate is the EXPECTED PREDECESSOR, not a location; the loser re-reads the current target and either joins the in-flight supersede or refuses loudly. No `SELECT … FOR UPDATE` row lock exists today and none is needed. P-14 keeps the test.

### S8–S25 correction sweep (fixed in plan.md)
- **S8** — §16 R3 row: `leave_room` EXISTS but is NOT WIRED into terminate (only caller `joined_room_context.py:1232`); the supersede path wires the release explicitly; evidence cited.
- **S10** — B12 site column: fence lands in the CALLER post-filter (`auto_continue_boot_pass.py` / `boot_consistency_reconciler.py`); `daemon/repositories/task/repository.py` stays read-only.
- **S11** — B24 row: the dead-lineage veto ALREADY blocks a settled TERMINATED row (`scheduled_fire_supervisor.py:86`); the exclusion is required for the crash window (RUNNING-but-fenced) only.
- **S12** — §3.6 L1 census: added `TARGET_RESOLUTION_NAMES` companion list (`_mapping_instance_exists`, `get_instance_mapping`, `*_resolve_*target*`) with an EXEMPT row + reason.
- **S16** — §3.7 item 3 + §2.10(c): "fenced AND no successor" is unreachable under Shape A (`successor_instance_id TEXT NOT NULL`, S4 before S5a); restrict to S's row hard-deleted with a typed refusal (no mapping delete).
- **S17** — §6.5: fence reads the dedicated table via `get_for_predecessor`; **no cache by default**; ledger reader is act-side mirror only.
- **S18** — §6.5.1: added `supersession_status`; `superseded_at` falls back to `created_at` for a pending row (or surface both).
- **S19** — D-25 + CHANGES C1: amended B25 (two mechanisms; crash window selectable).
- **S20** — fence-table count 26 → 41 (B1–B41); label convention + CHANGES updated.
- **S21** — citation tolerance noted (`child_reports.py:1430-1431`).
- **R16** — R16 row: `list_member_rooms` ALREADY EXISTS (`daemon/repositories/room/repository.py:944-978`); owned work is the leave sweep + owner-safe variant + tags clear; owner-row semantics (tags blanked either way).

### Loose-pattern stale-fact sweep (post-edit)
- (1) Table rows whose first cell appears twice: **R1–R4** (intentional cross-reference between §4 release handles and §16 coverage — left as cross-reference, not a defect).
- (2) Superseded B25 wording ("never selected by the reaper" without crash-window qualification): **fixed** — now qualified in D-25, CHANGES C1, and the B25 row.
- (3) "membership released today": **fixed** — §16 R3 row and decisions.md R3 coverage now state `leave_room` EXISTS but is NOT WIRED into terminate.
- (4) `NONE EXISTS` for `list_member_rooms`: **fixed** — R16 row now states `list_member_rooms` ALREADY EXISTS.
- (5) Old 26-row count: **fixed** — 41 (B1–B41).
- (6) "zero migrations" live claim: **none found** — plan.md §1.1's migration-count note already corrects the 119→152 count.

### Open items (struck, not deleted)
- **OPEN 28, 29, 41** — struck-closed per the review (giter merge-clean measurement bounded to 40 most recent refs; stop condition does not fire; held merge-clean evidence re-measured at merge).
- **OPEN 14** — marked re-measure-at-merge (citations corrected in place where cheap; re-derive by content, not line number).

### Cycle-3 spot-check fixes (2026-12-13)

Applied per `plan-review.md`'s cycle-3 spot-check (seven partial-FAIL amendments + one cosmetic + the A15 leader ruling); the full item list and the loose-pattern stale sweep are in plan.md's `## CYCLE-3 SPOT-CHECK FIXES`.

- **A15 — LEADER RULING.** The census stands: 11 `MessageQueue(` construction sites — 10 stamp `source=` unconditionally, 1 conditional at `daemon/repositories/task/repository.py:2765` (`source = payload.get("source")` at `:2728`, may write `None`). This commission does NOT edit that file (contested by an unmerged lane). The `None` case is handled AT THE DISCRIMINATOR — unclassified → drop + log + count, fail-closed with an audit trail. The writer-side source stamp is recorded as a FOLLOW-UP (additive, once the file is free), NOT as work in this commission.
- **A3 — settled:** 2 lines per `(instance_id, surface)` per 60 s window — one at first refusal, one at window close (added to the S1 bounded-log-policy line above).
- **A4 — rewritten:** the discriminator is the `message_queue.source` column (`daemon/repositories/message_queue/models.py:64`, stamped unconditionally at `instance_messaging.py:3169`); `injected_message`/`context_kind` are HumanMessage kwargs and the presentation enum `type` is not a discriminator (alongside `role`).
- **A7 — typed refusal, no delete:** the S3 "clear the mapping" wording is replaced by `SupersededBindingRefusal` and NO delete (the S-row-hard-deleted branch) in step 2b's crash-window lines above.
- **A8 — leave layer:** the citation re-pointed to `RoomChatService.leave_room` (`daemon/repositories/room/service.py:401-416`) in the R3 branch/evidence lines above; the `:891`/`:896-921` repository refs are now fully qualified so they cannot be read as service-layer lines.

---

## Open items


Every OPEN this plan could not close, with what would settle it.

| # | OPEN | What would settle it |
|---|---|---|
| **OPEN-1** | **The daemon has no parser for the `kind=` token.** `daemon/` imports the parser nowhere; the only in-repo consumer reaches it through an explicit `sys.path.insert` (`tests/unit/test_skill_dispatch_grammar.py:179`). A daemon-side second actor therefore cannot machine-parse the supersession act's typed reason today. | Either the parser is re-homed into the daemon package (a new import site, no behaviour change), **or** the record carries the token in a structured column (`action` / `reason`) and the grammar is restated in daemon code **at the read site** (the second actor's home). Until one of those, the token is *authored* correctly but *not machine-parsed* by any daemon consumer. |
| **OPEN-2** | ~~Rulings D1, D2, D3, D4, D5, D15 and D16 of the front-door series could not be sourced.~~ — **CLOSED by the amendment pass.** The front door supplied them; see D-38…D-44 and plan.md §16. | The **front-door Discord transcript of 2026-12-12** (the source of D6–D14), or the leader's brief carrying the full ruling list. **A ruling whose text is unknown cannot be satisfied** — the plan does not invent them. Plan.md §16.1 records the same gap. |
| **OPEN-3** | **The stage freshness guard's exact line anchors (L1 tip-identity, L2 provenance) were not re-read in this worktree** — only `scripts/upgrade/stage.sh:195` (the explicit-`VERSION` discipline, exit `78`) was verified by reading. | Read `scripts/upgrade/stage.sh` around the L1/L2 blocks and cite the verified lines in plan.md §13.4. (The blueprint's `:195` for L1 and `:287` for L2 are **blueprint-cited**, not worktree-verified, and the file's own `:195` is the VERSION block — a collision worth re-deriving.) |
| **OPEN-4** | **The live per-instance counts are out of reach** — the live DB is remote and credential-gated and `/api` answers `302`. The census is therefore a tool the plan **ships**, dry-run by default; no numbers may be planned around. | A SELECT-only session against the live database with the `ensemble_prod` credential (the front door has been asked for the live numbers separately). |
| **OPEN-5** | ~~**The `released` schedule state needs mirroring into the lowercase Pydantic/REST enum** (`daemon/models/source.py`) and **`is_armed`'s exclusion set** must learn the new value — the file's own comment requires the mirror because `is_valid()` gates the write path. The exact REST-enum file/lines were not re-read here.~~ — **CLOSED (iteration 002): NO new status is introduced.** The schedule-release disposition is CANCEL ⇒ `SourceStatus.CANCELLED` and the lowercase `cancelled` member already exist, `is_armed` already excludes `{cancelled, stopped}`, and the deferred-delivery receipt uses the existing `ExecutionStatus.SKIPPED` ⇒ **no mirror edit, no new enum member, no exclusion-set change**. | **CLOSED** — plan.md §4.3's CANCEL disposition + its four consequences; plan.md §13.3 |
| **OPEN-6** | **The room-membership release primitive does not exist** and its exact surface (owner-row handling, `working_tags` clearing, the delivery-lane target predicate) is not yet specified. | Design + implement `release_room_presence(instance_id)`; the decision of whether to build it or only fence the delivery lane is D-10's — the Emperor's E-set may change it. |
| **OPEN-7** | **The husk-vs-standing-duty precedence edge** (a REUSE-mode bound instance with an armed arm and ZERO delivered fires satisfies BOTH predicates) — the recommendation is standing-duty wins, with the husk detector gaining an explicit standing-duty exclusion. | Run the standing-duty predicate over the husk detector's flagged rows and confirm the overlap is real (doc 03 §U18). |
| **OPEN-8** | **The `late one-shot` cap** is a real gap with a named owner (`daemon/config.py`, another lane). | The owning lane's change; this plan records the gap and touches nothing. |
| **OPEN-9** | **REPORT ITEM ONLY — DO NOT FIX (B-non-blocking-3): the binary-rollback consequence.** On a binary rollback the `instance_supersessions` tombstones SURVIVE as an orphan table while the OLD binary has no fence ⇒ pending/committed predecessors become REVIVABLE again; the new migration's DOWN block matches `stage.sh`'s destructive-DDL grep ⇒ an explicit **`ENSEMBLE_ROLLBACK_SAFE`** adjudication is required at stage time. | Flag for the STAGE-TIME adjudication and the final report. NO fix attempted in this lane. |
| **OPEN-10** | **The full ledger renumber (`DEC-nn`) is DEFERRED** (B-non-blocking-1): the two D-series collide (`D-n` ruling vs `D-nn` ledger); the label convention now names them, but a renumber would break every existing `D-nn` cross-reference. | A dedicated renumber pass (one commit, all cross-references rewritten), or a ruling that the label convention suffices. |
