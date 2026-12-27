# ARI ROOM REBUILD — design (default silent channel + defects A–E)

**Commission:** front door `2293e729`, 2026-12-27 — ARI ROOM REBUILD, target release v0.33.1 (the cut is NOT this lane's).
**Lane:** sonic-developer (plan → split → parallel coders → merge → handoff). **Stage only — NO push, NO tag, NO release-stage, NO live promote.**
**Base sha (landed tree):** `cccfeb0096c5d7cc7a2d825bc7f2c06706529128` (= `origin/latest` at dispatch, measured by `git ls-remote origin refs/heads/latest`).
**Worktree:** `/home/nea/ensemble-src-wt-ari-room-rebuild` — branch `feature/ari-room-rebuild`.
**Status:** DESIGN FIRST — this document and `decisions.md` are committed BEFORE any code.

> **Fence note.** Every `file:line` below was re-read from THIS worktree at the base sha
> (the stale checkout at `/home/nea/ensemble-src` is `bd0f0b158` — never edited, never cited).
> **ONE explore()** was spent at plan-open (`explore("ari room chatroom subsystem…")`, HIGH confidence).

---

## 0. DIAGNOSIS (measured at `cccfeb009`)

### 0.1 The subsystem as it stands

| Layer | File | Lines | What it owns |
|---|---|---|---|
| schema | `daemon/repositories/room/models.py` | 668 | `chatrooms` / `chatroom_members` / `room_messages`; `SYSTEM_ROOM_KIND_ARI='ari_room'`; `SYSTEM_ROOM_TREE_SCOPE_ID='00000000-0000-0000-0000-000000000000'`; `is_global_system_room()` (models.py:192-220); `RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS={terminated,error,failed}` (models.py:258-262) |
| membership | `daemon/repositories/room/membership.py` | 925 | `validate_room_join` (5 conjuncts, :262-367), `join_room_in_session` (:373-463), `rejoin_room_member_in_session` (three-state upsert, :661-799), `select_stalest_idle_seat_id` (:583-658), `leave_room` (:853-925) |
| repository | `daemon/repositories/room/repository.py` | 2751 | `nudge_snapshot_for_instance` (:2616-2751), `unread_count_excluding_self` (:2449), `derive_pending_for_member` (:2322), `append_message` (:1548), `rejoin_room` (:1388-1488), `evict_stale_idle_seat` (:1508), `_require_room_access` (:1246-1305) |
| facade | `daemon/repositories/room/service.py` | 858 | `RoomChatService` — off-loop wrappers + per-room LRU locks |
| context | `daemon/services/joined_room_context.py` | 2324 | `build_joined_room_context_message` (:2000-2294), `maybe_auto_join_tree_room` (:995-1200), `_reassert_ari_system_room_seat` (:1318-1495), `_ari_seat_lost_section` (:1498-1568), `resolve_auto_join_enabled` (:949-955) |
| nudge | `daemon/services/room_nudge.py` | 495 | `RoomNudgeCoordinator` — arm (a) todo carrier (:223-276), arm (a2) completion gate (:280-404) |
| delivery | `daemon/services/room_delivery.py` | 2110 | `RoomDeliveryService.route_post` (:395-599) — the 10-state lane map; `_tagged_lane` (:656) |
| tools | `daemon/tools/room.py` | 2155 | 7 verbs: `room_create` `room_post` `room_read` `room_set_working_tags` `room_task_decision` `room_close` `room_rejoin` |
| router | `daemon/routers/rooms.py` | 574 | operator read surface (`/instances/{id}/rooms`, `/rooms`, `/rooms/{id}/messages`) |

**The ONE global room already exists.** `is_global_system_room()` (models.py:192) is the single predicate:
`system_kind=='ari_room' AND tree_root_id==sentinel AND owner_instance_id==sentinel`. The room is materialized lazily
by `_ensure_global_system_room` (joined_room_context.py:205-262) under `SYSTEM_ROOM_LOCK_KEY` and is uniquely
constrained by the partial index `uq_chatrooms_system_kind_active` (models.py:319-325).

### 0.2 Defect A — THE NUDGE SELF-ECHO (confirmed at the SQL level)

`RoomRepository.nudge_snapshot_for_instance` (repository.py:2616) computes the per-room picture with ONE statement:
`unread` = count of rows with `seq > last_read_seq` — **with NO `author_instance_id != :iid` conjunct**
(repository.py:2719-2720). `max_seq` = the room's max seq over ALL rows (repository.py:2716-2718).
`_reminder_armed` (room_nudge.py:199-219) fires when `unread>0 AND max_seq>last_nudged_seq`.

⇒ An instance that posts into a room counts its OWN row as unread → the arm-(a) carrier prints
"📬 Nudge: 1 unread message(s) in your team chatroom(s) 'ari-room'" → `room_read` returns only the author's own
post. The arm-(a2) gate prints "You have 1 unread message(s) in your team chatroom(s) 'ari-room'." and holds END.
One turn is burned per post, and seats learn to ignore the nudge.

The digest path is ALREADY honest: `unread_count_excluding_self` (repository.py:2449) and
`_DERIVE_PENDING_FOR_MEMBER_SQL` (repository.py:438-455) both carry `author_instance_id != :instance_id`.
**The nudge path is the one that lies.**

### 0.3 Defect B — THE LOST-SEAT CLASS

* **(i) no grant path.** `rejoin_room_member_in_session` has an `allow_insert` opt-in (membership.py:669, :770-799),
  used ONLY by the internal turn-start re-assert (joined_room_context.py:1413). The agent-facing verb
  `room_rejoin` (tools/room.py:2016-2021) passes no `allow_insert` → the explicit rejoin refuses a no-row caller
  with `RoomJoinNotAMemberError` ("an explicit rejoin restores an existing seat, never grants one", membership.py:772-776).
  Spawn auto-join is best-effort (its failures are stamped, never fatal), so a row can be missing at all.
* **(ii) the seat-lost text prescribes one verb for two branches.** `_ari_seat_lost_section`
  (joined_room_context.py:1498-1568) computes a `why` for BOTH branches ("you have NO membership row…" vs
  "your membership row is LEFT…") but the recovery line is ONE: "call room_rejoin — it restores YOUR seat only"
  (joined_room_context.py:1559-1561). For the no-row branch that is a dead end.
* **(iii) no seat inventory.** The operator surfaces (`daemon/routers/rooms.py`) expose rooms and messages; nothing
  lists the SEATS with their liveness, and nothing lists the live Ari instances that hold no seat.

### 0.4 Defect C — MEMBER CAP + SEAT RE-ASSERT FAILURE

`validate_room_join` applies `ROOM_MAX_MEMBERS=16` to EVERY room (membership.py:335-348) — including the
nest-wide default channel, which every Ari enters. `rejoin_room` runs the SAME admission predicate BEFORE the
membership write (repository.py:1466-1470), so a cap-blocked seat cannot be re-asserted. The bounded remedy chain
in `_reassert_ari_system_room_seat` (joined_room_context.py:1417-1474) is: reclaim the DEAD seats → retry → evict the
stalest `idle` seat (6 h, `ROOM_IDLE_SEAT_STALE_SECONDS`, membership.py:143) → retry → else give up. The measured
failure ("RoomJoinMemberCapError — reclaiming dead seats, retrying once" then "no stale idle seat is evictable")
is exactly this chain exhausted: the room's 16 ACTIVE seats are `completed` Ari roots (LIVE for seat purposes —
`completed` is deliberately not reclaimable, models.py:238-262) or fresh `idle` seats, so nothing is evictable and a
legitimate live seat is refused because of seats that will never be used.

### 0.5 Defect D — THE ROOM-DISABLE KEY

`ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` is read at **call time** via `daemon/_env_flag.env_flag_enabled`
(joined_room_context.py:949-955; disable values `0/false/no/off/disabled`). Two call sites:
`maybe_auto_join_tree_room` (joined_room_context.py:1003 — the spawn-time auto-join) and
`build_joined_room_context_message` (joined_room_context.py:2035 — the turn-start seat re-assert).
**It is NOT read at boot** (no capture at manager boot) — but the PROCESS environment is fixed at process start, so
an operator editing the env file needs a daemon restart for the new value to reach `os.environ`;
in-process flips (tests, an injected value) take effect on the very next call.
**It does NOT** disable the room tool category, the per-turn digest, the nudge, the delivery/wake, or the @tag path —
and it is NOT consulted by the explicit `join_room` spawn parameter (the spawn tool inserts inside the spawn
transaction) nor by any agent-facing room verb.

### 0.6 The sweep consumer (the hard constraint) — MEASURED

`daemon/services/futurer_sweep/delivery.py:243-252` appends the sweep's advice with
`tagged_members=[<the most recent LIVE ari INSTANCE id>]` — a UUID, resolved by
`resolve_room_targets`' UUID fallback (room_delivery.py:275-316) **only if that instance holds an ACTIVE seat**.

`RoomChatService.append_message` (service.py:272-314) **writes the row and nothing else**. The delivery lane
(`route_post`) is called from EXACTLY ONE place — the `room_post` tool (tools/room.py:1381). The other three
system appenders (`rag_health_delivery.py:1558`, `disk_watchdog/alerts.py:513`, `room_delivery.py:1508,1688`)
likewise only write rows.

⇒ **FINDING: the service-level append does NOT interrupt the tagged seat — it only writes the row.** The tag would
surface only via the seat's next turn-end gate (the (a2) strong form) or the next digest — and after this rebuild
the default channel is in NEITHER. The sweep's "tag/active the most recent ari instance" contract is therefore
**not honoured by the current code path**, and would be broken further by the silent default channel.
The fix is a SYSTEM-PRODUCER DELIVERY SEAM that appends AND routes (§2.8).

### 0.7 What is NOT broken today (do not "fix" it)

* The @tag interrupt path (`route_post` → `_tagged_lane`) works and must keep working (contract §6).
* The digest is already self-post-free (`unread_count_excluding_self`).
* The system room is GC-immune (`room_gc.py:378-385` — a SYSTEM room is never P-idle-purgeable).
* `room_create` already refuses the reserved name `ari-room` (tools/room.py:1032-1037) and never writes `system_kind`.
* The partial unique index makes a second `ari_room` row structurally impossible.

---

## 1. THE CONTRACT → THE MECHANISM THAT ENFORCES IT

| # | Contract point (Emperor, 2026-12-24/26 + the commission) | Mechanism (server-side) | Where |
|---|---|---|---|
| 1 | Default channel is SILENT BY CONSTRUCTION; never notifies; skip-checked at turn end; the suppression lives in the DELIVERY PATH | (a) the default channel is excluded from the joined-room context block; (b) excluded from the nudge scan (⇒ both arms of the nudge, incl. the turn-end gate, skip it); (c) `to:` routes into it are held (they were never a wake); (d) the @tag lane is the ONE deliberate exception | M2 (a,b), M1 (b), M3 (c,d) |
| 2 | Every Ari enters the default channel on creation and stays quiet there | the existing spawn auto-join made RELIABLE (agent-id resolution, outcome stamp, cap exemption) + the turn-start re-assert + the explicit grant path | M2, M1 |
| 3 | The default channel is read ONLY on an explicit manual `room_read` | nothing surfaces it automatically; `room_read` (unchanged) is the only reader | M2 |
| 4 | An instance listens ONLY to channels it registered/joined itself, plus the @tag path | membership row = the only subscription (already true for digest/nudge/route); pinned by tests; delivery into a channel the instance did not join is not a thing | M1, M3 |
| 5 | Joining a channel that does not exist CREATES it; registration is the only way in; the create is audited | the new `room_join` verb: resolve → join, else create → join; the create writes a durable `Event` row (room_join family, `created_channel:true`) + the SSE `room_created` lifecycle broadcast | M3 |
| 6 | The @tag interrupt path keeps working | `route_post`'s tagged lane is UNCHANGED — including inside the default channel | M3 |
| 7 | The room stays the ONE system room; no Ari instance ever creates a shadow room | `system_kind` is machinery-only (no agent-facing surface writes it), the sentinel scope is machinery-only, the reserved name `ari-room` is refused by `room_create`, and the join-create path provably cannot produce a global-system-room row | M3 |

---

## 2. THE DESIGN

### 2.1 Terminology (ONE vocabulary, used by every module)

* **default channel** — the ONE global system room: `system_kind='ari_room'` + sentinel scope. Its name is
  `ari-room` (`ARI_ROOM_NAME`, joined_room_context.py:192). Identity = `is_global_system_room(room)` — ONE
  predicate, ONE definition (the W4 lesson: a second copy of the predicate drifts).
* **topic channel** — any other room (`system_kind IS NULL`, tree-scoped). Created on join.
* **seat** — a `chatroom_members` row with `state='active'`.
* **registration** — the membership row. The ONLY subscription.

### 2.2 Where the silence is enforced (the DELIVERY PATH — not a prompt sentence)

The default channel is excluded at every CONSUMER of the room log, server-side:

1. **The per-turn context block** (`build_joined_room_context_message`, joined_room_context.py:2072-2242): the
   default channel is skipped in the per-room loop — no digest, no FOR-YOU, no roster, no guidelines. The
   seat-lost section still renders (it is about the SEAT, not the messages) and now names the right verb per branch.
2. **The nudge scan** (`nudge_snapshot_for_instance`, repository.py:2616): the default channel is excluded from the
   scan ⇒ arm (a) never fires for it and arm (a2) (the turn-end completion gate) never checks it ⇒ **a turn never
   ends by "checking" the default channel**.
3. **Delivery**: untagged posts wake nobody (already true — routing is per @tag / `to:`). `to:` (addressing) into
   the default channel is HELD and reported to the author as such (it never woke anybody anyway) — and the author is
   told the channel is silent, so `to:` there is a promise the room cannot keep; use `@tag`.
4. **The @tag lane**: UNCHANGED — the house's only lane-to-lane urgency channel (contract §6).
5. **SSE lifecycle events** (`room_created` / `room_joined` / `room_left`): UNCHANGED — content-free operator
   observability, not agent notification.

### 2.3 The registration model

* A **membership row** is the only subscription. Digest, nudge, delivery and the read predicate all key off it.
* The default channel is entered by the machinery (spawn auto-join / turn-start re-assert / explicit grant).
* A **topic channel** is entered ONLY by the instance's own `room_join` act (registration), never by the machinery.
* The agent-facing `room_join` verb (new, M3):
  * `channel` omitted, or the reserved name `ari-room` (case-insensitive) → **the default channel** — the GRANT path
    (§2.5). Non-Ari callers get the typed `default-room-not-available` refusal.
  * `channel` given → resolve an ACTIVE, non-system room with that name **in the caller's tree scope** →
    `validate_room_join` + `join_room` (the ordinary admission, cap included).
  * not found → **CREATE** it (tree-scoped to the caller's tree root, `owner=caller`, `system_kind=NULL`,
    `name` validated by the existing bound) and the caller is its owner-member; the create is audited (§1.5).
    The tool result says `created: true` so the caller knows a new channel now exists.
* `room_rejoin` KEEPS its restore-a-LEFT-seat semantics (unchanged, `allow_insert=False`).

### 2.4 The grant path (defect B-i) — a distinct primitive

`grant_room_seat(room_id, instance_id, joiner_tree_root, agent_id, base_name)` — the three-state upsert with
`allow_insert=True` exposed as an AUDITED, EXPLICIT primitive (not the rejoin's restore semantics):

* ACTIVE seat → no-op, `granted: False`.
* LEFT seat → reactivated in place (the rejoin's semantics — the grant subsumes it, and says so).
* NO row → INSERTED (the grant), with the tier-4 naming registry — the row the instance never had.

Guards (fail-closed): the instance row must EXIST and its `agent_id` must be `ari` when the target room is the
default channel (the admission waiver is agent-scoped — `agent_id` comes from the ROW, never from a claim); the
room must be ACTIVE; the default channel is EXEMPT from the member cap (§2.6).
Audit: the durable `Event` row (`room_join`) carries `granted: true` for the INSERT branch, so an operator can
tell a grant from a restore.

### 2.5 The seat-lost context (defect B-ii) — one verb per branch

`_ari_seat_lost_section` now branches:
* LEFT seat → "call `room_rejoin` (omit room_id) — it restores YOUR seat in the default channel."
* NO row → "call `room_join` (omit channel) — it GRANTS you a seat in the default channel (you never had one)."
Both lines also state, in one sentence, that the default channel is SILENT (nothing in it nudges you; read it with
`room_read` when you want it; an `@tag` still reaches you).

### 2.6 The cap fix (defect C)

* **The default channel is EXEMPT from `ROOM_MAX_MEMBERS`** (the nest-room plan's R-1 ruling, §6): every live Ari is
  entitled to a seat; the channel is nest-wide by construction; the 16-seat cap was a per-tree-room economy that
  does not apply to the one channel every Ari is required to be in.
* **Topic channels keep the cap** (16 ACTIVE seats) and the existing eviction chain: reclaim the provably-dead
  seats → retry; then evict the stalest 6 h `idle` seat → retry. A legitimate seat is therefore never refused
  because of a DEAD one (dead = `terminated|error|failed` or a missing instance row), and a topic channel that is
  genuinely full refuses honestly.
* The dead-seat reclaim sweep still runs for the default channel (hygiene: dead seats leave the roster).
* `room_read`'s roster render is bounded (25 rows + the total count) — with the cap exemption the default channel's
  roster can exceed any fixed bound, and an unbounded roster is a token bomb on a manual read.

### 2.7 The nudge fix (defect A)

* `nudge_snapshot_for_instance`: `unread` counts ONLY rows authored by ANOTHER seat (`author_instance_id != :iid`);
  `max_seq` becomes the max seq over OTHER-authored rows (the watermark's meaning: "new messages since the last
  nudge" must mean other seats' messages); a new bounded `unread_authors` list (distinct author names, seq order,
  ≤3) carries WHO.
* **A self-post advances the author's own cursor — WITH THE CAUGHT-UP GUARD (round 2, D-ARR-1 as amended).**
  `append_message` advances the author's `last_read_seq` to the new seq ONLY IF the author was already caught up
  (`AND last_read_seq >= :seq - 1` beside the monotonic `last_read_seq < :seq`): "nothing unread below the new
  seq". The advance runs in its OWN best-effort transaction AFTER the post commits — a cursor fault may never
  roll back the durable post. WHY the guard (the reviewer's finding, round 2): that cursor feeds FOUR consumers (the
  nudge's unread count, the digest's excluding-self count, the FOR-YOU derivation, the boot tag re-derivation), so an
  UNGUARDED advance silently marked every OTHER seat's unread row below the new seq as READ for the author — the
  substrate's own rule is "under-inclusion would silently drop deliverables". The self-exclusion predicates (the
  nudge's own-post filter, the digest's excluding-self count, the FOR-YOU author conjunct) are what keep an author's
  OWN post out of "unread" — the advance was never what made that true. Dropping the advance entirely was the other
  admissible choice; the guarded advance was kept because it still gives a CAUGHT-UP author the truthful "you have read
  what you wrote" cursor while REFUSING to swallow another seat's message for a GAPPED author. **The reason the advance is
  kept is NOT an agent-facing unread echo — there is none: `room_read`'s body carries no unread/count, and `unread_count`
  has ZERO production callers.** The reason is the two SELF-INCLUSIVE readers of the cursor: the boot tag re-derivation's
  candidate set (`derive_undelivered_tagged`) and the self-inclusive `unread_count` — for a CAUGHT-UP author the advance keeps
  their own row from sitting above their cursor there (for a gapped author it must not move, so another seat's row stays
  visible). The accepted consequence: in the gap case the author's own post stays above their cursor ⇒ the self-inclusive
  `unread_count` counts it and the boot re-derivation surfaces the (member, own tagged row) pair as an over-inclusive
  candidate. **That pair is harmless ONLY because the F-1 target filter drops non-targets**: `run_room_boot_regen`
  (daemon/repositories/room/boot.py:41-66) is PURE (it counts and never routes), BUT the wired `boot_deliver`
  (daemon/services/room_delivery.py:2034, wired at daemon/manager.py:6014) DOES route the same
  `derive_undelivered_tagged` candidates — it is the F-1 gate (room_delivery.py:2039-2049, the non-target skip at
  :2125-2138) that drops an untagged member / addressed-only addressee, so the own-row pair never reaches a lane.
* The nudge text says WHO: "📬 Nudge: 1 unread message(s) in 'topic' — 1 from c08f1e77 — consider checking your team chat."
  and the (a2) reminder: "You have 1 unread message(s) in 'topic' — 1 from c08f1e77." (the default channel never
  appears in either — it is excluded from the scan).

### 2.8 The system-producer delivery seam (the hard constraint)

New on `RoomDeliveryService`:

```
deliver_system_tagged_post(room_id, author_instance_id, author_name, text_body, tagged_instance_ids) -> dict
```

1. Resolve the target seats for the given INSTANCE ids among the room's ACTIVE members (the sweep targets by
   census liveness, never by roster membership — so the seam must bridge that gap).
2. For a target with NO ACTIVE seat: **grant** it one (§2.4) — a live Ari with no seat is the defect state, and the
   default channel's rule is "every live Ari holds a seat". If the grant fails (dead instance, non-Ari), the target
   is reported as unroutable.
3. Append the row (with `tagged_members` = the resolved member NAMES) and then **route it** (`route_post`) ⇒ the
   tagged live seat is INTERRUPTED by the lane machinery (injection for a running seat, the enqueue family for
   idle/queued/waiting, the revive window for a sleeping seat, the bounce notice for a gone seat).
4. The seam returns the routing summary (`tag_outcomes` / `addressed_outcomes` / `warnings`) so the caller can say
   what actually happened.

The sweep (`daemon/services/futurer_sweep/delivery.py` + `sweep.py`) is wired to it: `run_tick` already has the
manager (`sweep.py:68-79`) and the manager owns `_room_delivery_service` (manager.py:2824) ⇒ the sweep passes the
manager's room service AND delivery service into `deliver_to_room`. With no delivery service available (tests, a
bare engine), the sweep keeps today's append-only behaviour (the row is written; nobody is woken) — the seam is
strictly additive.

**Fidelity statement (the honest version).** The seam wakes the most recent live Ari through the SAME lane
machinery the @tag path uses — the delivery is identical to a hand-written `@name` post. What is NOT delivered:
a target that is `paused` (parked by design), a target whose last turn ended outside the 6 h revive window (the
bounce notice goes to its parent, not to it), and a target that is busy in a way the lane map sends to the enqueue
family rather than an injection. Those are the lane map's own rules, unchanged.

### 2.9 The seat inventory (defect B-iii) — the operator surface

`GET /rooms/ari-seat-inventory` (scope: read) →
```
{ "room": {...the default channel payload or null...},
  "seats": [{"instance_id", "member_name", "role", "state", "joined_at",
             "last_read_seq", "status", "liveness"}],
  "live_ari_without_seat": [{"instance_id", "status", "last_activity_at", "age_seconds"}],
  "counts": {"seats": n, "active_seats": n, "left_seats": n, "live_ari": n, "live_ari_without_seat": n} }
```
The liveness classification is the delivery lane's ONE classifier (`daemon/services/room_revive.classify_member`),
so the inventory and the delivery can never disagree about a seat. "live Ari" = an Ari instance whose liveness is
not `gone` (the same predicate the delivery lane uses to decide whether a seat can be woken).

**THE BREADTH KNOB (round 2, F2).** The census is a NEST-WIDE, CROSS-TREE breadth (every Ari instance id in the
daemon) ⇒ it consults the SAME knob the room list consults (`ENSEMBLE_ALLOW_ANCHORLESS_GLOBAL_LIST` →
`_ALLOW_ANCHORLESS_GLOBAL_LIST`) and answers with the SAME knob-OFF shape (`404 instance_not_found`). The module keeps
EXACTLY ONE literal knob read (the room list's gate); the census reads THAT SAME module attribute through one helper
(`_anchorless_global_list_allowed()`) at call time, so the two surfaces can never disagree about the knob (one
`monkeypatch.setattr` on the module attribute flips both). DIVERGENCE, recorded: the module's AM-12 AST pin ("the knob
is consulted in EXACTLY ONE branch") cannot SEE the census's gate (a helper call is not a Name load), so the census's
obedience is pinned BEHAVIOURALLY instead (knob-OFF ⇒ 404, knob-ON ⇒ 200) — and a FUTURE third anchor-less consumer
would need a behavioural pin of its own.

### 2.10 The disable keys (defect D)

| Key | Read at | Disables | Does NOT disable | Restart needed? |
|---|---|---|---|---|
| `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` (EXISTS) | call time (`env_flag_enabled`) at `maybe_auto_join_tree_room` (joined_room_context.py:1003) and the turn-start re-assert gate (joined_room_context.py:2035) | the spawn-time membership grant; the turn-start seat re-assert | the room tool category; the per-turn digest; the nudge; the delivery/wake; the @tag lane; the explicit `join_room` spawn parameter; the new `room_join` verb | NO for an in-process value; YES for an env-file edit (the process environment is fixed at start) |
| `ENSEMBLE_ROOM_FEATURE_ENABLED` (NEW, default ON) | call time, same helper | EVERYTHING room-shaped: the context block, both nudge arms, every agent-facing room verb (typed `feature-disabled` refusal — the tools STAY GRANTED; the fence is that grants must not be narrowed), the auto-join + re-assert (implied), and the delivery/wake (`route_post` returns the feature-disabled warning and wakes nobody) | the row itself: a system producer's append still writes the durable row (the log is not a UI); the SSE lifecycle events | same as above |

**The fence that both keys respect:** no agent's `tools.allow` list, `resolve_tool_filter` result or
privileged-category grant is narrowed to achieve either switch. The tools stay granted; their BODIES refuse with a
typed token. (This is the v0.32.142 tool-surface cure's fence, restated.)

### 2.11 The nest-room plan disposition (defect E)

See `decisions.md` §6 for the full table. In one line: **ADOPT** the member-cap exemption (R-1) and the
three-state upsert (already landed) and the agent-id resolution (M-11); **SUPERSEDE** the pinned `room_id` +
`NEST_SCOPE_ID` + convener-owner design by the landed sentinel-scope + partial-unique-index design; **DEFER** the
7-day prune (hygiene, not correctness — a seat in a silent channel costs nothing per turn); **REJECT** a new
ari-only repository error class (the landed cross-tree conjunct already refuses non-Ari fail-closed).

---

## 3. MODULE SPLIT (disjoint file sets — the load-bearing decision)

| Module | Slug | Owns (files) | Merge slot |
|---|---|---|---|
| **M1** | `substrate` | `daemon/repositories/room/models.py`, `daemon/repositories/room/membership.py`, `daemon/repositories/room/repository.py`, `daemon/repositories/room/service.py`, **NEW** `daemon/services/room_feature.py`, `daemon/repositories/room/__init__.py` | 1 (foundational) |
| **M2** | `context-nudge` | `daemon/services/joined_room_context.py`, `daemon/services/room_nudge.py` | 2 (after M1) |
| **M3** | `delivery-tools` | `daemon/services/room_delivery.py`, `daemon/tools/room.py` | 3 (after M1, M2) |
| **M4** | `consumer-operator` | `daemon/services/futurer_sweep/delivery.py`, `daemon/services/futurer_sweep/sweep.py`, `daemon/routers/rooms.py`, `docs/guidelines/guideline-ari-room.md` | 4 (after M3) |
| **M5** | `pack-integration` | `test/packs/ari_room_rebuild_unit_test.sh` (NEW), `.agents/tester/PACKS.md`, `tests/unit/services/test_ari_room_rebuild_integration.py` (NEW), `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (regenerated) | 5 (after M1–M4) |

**Why this split.** M1 is the substrate every other module reads (the cap exemption, the grant primitive, the
snapshot change, the feature-key leaf). M2 owns the two surfaces the Emperor named (the per-turn digest and the
turn-end check). M3 owns the verbs and the delivery lane (the @tag path + the new `room_join`). M4 owns the
consumer that must not break and the operator surface. M5 is the verification wave's surface (the pack + the
registry + the cross-module integration test) and lands last because it exercises the merged tree.

**Existing test files that pin the CHANGED behaviour** are assigned to the module that changes it (M1 owns the
repository/membership pins, M2 the context/nudge/auto-join pins, M3 the tool/delivery pins, M4 the sweep pins) —
so no two modules touch one file.

## 4. MIGRATION DELTA

**NONE.** No table, column, index or constraint is added, altered or dropped. Every change is a code-path predicate
over the columns that already exist (`system_kind`, `tree_root_id`, `owner_instance_id`, `state`, `last_read_seq`).
**Down-path:** `git revert` of the feature commits (no data to unwind, no migration to roll back — the additive
grant path only ever INSERTS a membership row, and the seat-inventory surface is read-only).

## 5. TEST STRATEGY

* Every new assertion must be **mutation-meaningful**: each kills at least one NAMED mutant (listed in the
  handoff's `## How to verify`). The named mutants are in `decisions.md` §7.
* A **new pack** (`test/packs/ari_room_rebuild_unit_test.sh`) registers the new suites + the touched legacy suites;
  the pack is registered in `.agents/tester/PACKS.md` (the shared registry BOTH teams honour).
* **Net-new reds = 0** by test-id set-diff against `/home/nea/ensemble-scratch/pytest-empress-love/base-red-set.txt`;
  every red in the set this lane runs is attributed (pre-existing at the base sha, or introduced here).
* The base measurement for the room family is taken at the base sha BEFORE any edit (the lane's own base red set),
  and the tip measurement is set-diffed against it AND against the commission's base red set.

## 6. KNOWN RISKS (carried into the handoff)

* The default channel's roster is unbounded (the cap exemption) — the `room_read` roster render is bounded (25 +
  count) to keep a manual read cheap; the per-turn surfaces never render it at all.
* The default channel's message log grows forever (no prune) — DEFERRED (§2.11); a silent channel costs no tokens
  per seat, but the DB grows.
* The (a2) strong-form tag re-attempt does NOT cover the default channel (the whole snapshot is excluded) ⇒ a
  default-channel @tag whose lane-(a) injection raced is NOT re-attempted at the recipient's turn end; it stays
  durable and is visible only via `room_read`. (Recorded, not silently dropped.)
* `ENSEMBLE_ROOM_FEATURE_ENABLED=0` makes the room verbs refuse — an agent that relied on `room_read` sees a typed
  refusal instead. That is the operator's explicit choice.
* The sweep's row is still written when the room feature is off (the log is not a UI); the sweep's own status
  vocabulary is unchanged (its `reason` text carries the truth).

## 7. OPEN QUESTIONS (answered in `decisions.md`)

1. Does the default channel exempt the member cap? → **YES** (R-1 adopted).
2. Is the grant path a new verb or a new primitive? → **both**: the primitive `grant_room_seat` + the verb
   `room_join` (default channel) — the verb is how an instance asks for it.
3. Does the @tag lane work inside the default channel? → **YES** (contract §6; the sweep depends on it).
4. Does `to:` (addressing) work inside the default channel? → it is HELD and reported as held; the author is told
   the channel is silent.
5. One key or two? → **two** (the existing key stays narrow; the new key is the "room feature off" switch).
