# ARI ROOM REBUILD — decision ledger

**Base:** `cccfeb0096c5d7cc7a2d825bc7f2c06706529128` · **Branch:** `feature/ari-room-rebuild` ·
**Worktree:** `/home/nea/ensemble-src-wt-ari-room-rebuild` · **Lane:** sonic-developer · **Date:** 2026-12-27.
Design of record: [`design.md`](design.md). This file records WHAT was decided and WHY — it never re-decides the
design's content.

---

## 1. The Emperor's contract, as implemented

| # | Contract point | Decision | Module |
|---|---|---|---|
| 1 | Default channel silent by construction; suppressed in the DELIVERY PATH | The default channel is excluded from BOTH consumers of the room log that could notify: the joined-room context block and the nudge scan (which arms BOTH the todo carrier and the turn-end completion gate). The suppression is a server-side predicate over the room identity, never a prompt sentence. | M1, M2 |
| 2 | Every Ari enters the default channel on creation | The existing spawn auto-join is made RELIABLE (agent-id resolution at both ends, an outcome stamped in BOTH outcomes, the cap exemption) and is backstopped by the turn-start re-assert and the explicit grant. | M1, M2 |
| 3 | The default channel is read ONLY on an explicit manual `room_read` | Nothing automatic renders it; `room_read` is unchanged. | M2 |
| 4 | An instance listens only to the channels it registered/joined, plus @tag | The membership row is the only subscription (already true); pinned by tests so it cannot drift. | M1, M3 |
| 5 | Joining a non-existent channel CREATES it; registration is the only way in; the create is audited | The new `room_join` verb: resolve → join; else create (tree-scoped, `system_kind=NULL`) → join. The create writes a durable `Event` (room_join family, `created_channel:true`) on the creator's stream and fires the SSE `room_created` lifecycle broadcast. | M3 |
| 6 | The @tag interrupt path keeps working | `route_post`'s tagged lane is untouched — including inside the default channel. It is the ONE deliberate exception to the silence. | M3 |
| 7 | One system room; no shadow room | `system_kind` + the sentinel scope stay machinery-only; `room_create` already refuses the reserved name; the join-create path provably cannot produce a global-system-room row (asserted by a test). | M3 |

---

## 2. The five defects

### D-ARR-1 (defect A) — the nudge self-echo
**Decided:** `unread` in `nudge_snapshot_for_instance` counts ONLY other-authored rows; `max_seq` becomes the max seq
over other-authored rows; a new bounded `unread_authors` carries WHO; `append_message` advances the AUTHOR's own
`last_read_seq` to the new seq.
**Why:** the self-echo burns a turn per post and trains seats to ignore the nudge; the cursor advance makes the
invariant "you have read what you wrote" TRUE at the substrate level (not just in the digest's one-off SQL).
⚠️ **AMENDED IN ROUND 2 — READ §9 (D-ARR-1, amended, round 2) BEFORE USING THIS PARAGRAPH.** The advance as written
above was WRONG: unguarded, it marked every OTHER seat's unread row below the new seq as read for the author (that cursor
feeds the nudge count, the WHO clause, FOR-YOU and the boot tag re-derivation), and it rode the post's transaction. The landed
form carries the CAUGHT-UP GUARD and runs in its own best-effort transaction after the post commits. This body records the
ORIGINAL decision; §9 records the amendment that supersedes it.
**Rejected:** keeping the own-post count and filtering it only in the coordinator (the count would still drive the
watermark and the turn spend).

### D-ARR-2 (defect B-i) — the grant path
**Decided:** a NEW primitive `grant_room_seat(...)` (three-state: ACTIVE → no-op; LEFT → reactivate; absent → INSERT),
exposed to an instance through the NEW `room_join` verb (default-channel form). Distinct from `room_rejoin`, which
keeps its restore-a-LEFT-seat semantics (`allow_insert=False`).
**Why:** the commission names the grant as a path distinct from rejoin; the rejoin's own error text ("it never grants
one") stays true for rejoin. The grant is AUDITED (`granted:true` on the durable Event).
**Guards:** the instance row must exist and its `agent_id` must be `ari` for the default channel (the agent id comes
from the ROW, never from a claim); the room must be ACTIVE; the default channel is cap-exempt.

### D-ARR-3 (defect B-ii) — the seat-lost context
**Decided:** the recovery line branches — LEFT → `room_rejoin`; NO ROW → `room_join` (grant). Both lines state in one
sentence that the default channel is silent (nothing nudges; read it with `room_read`; an `@tag` still reaches you).
**Why:** a single prescribed verb that dead-ends in one of the two branches teaches the seat to give up.

### D-ARR-4 (defect B-iii) — the seat inventory
**Decided:** `GET /rooms/ari-seat-inventory` (scope read): every seat with its liveness (the delivery lane's ONE
classifier) + the live Ari instances that hold NO seat + the counts.
**Why:** "a missing row is invisible from every seat except the one that lacks it" — the operator needs the census.
**Rejected:** a second seat-listing surface on an existing route (a NEW route is cleaner and does not change an
existing response shape).

### D-ARR-5 (defect C) — the cap
**Decided:** the DEFAULT CHANNEL is exempt from `ROOM_MAX_MEMBERS`; topic channels keep the cap and the existing
eviction chain (dead reclaim → stalest 6 h `idle` eviction). The dead-seat reclaim still runs for the default
channel (roster hygiene).
**Why:** the channel every Ari is REQUIRED to be in cannot carry a 16-seat economy inherited from per-tree rooms; and
the measured failure ("no stale idle seat is evictable") is exactly a legitimate seat refused because of seats that
will never be used. A dead seat never blocks a legitimate one (the reclaim sweep handles that case; the cap was the
only remaining blocker).
**Consequence:** the default channel's roster is unbounded ⇒ `room_read`'s roster render is bounded (25 + total).

### D-ARR-6 (defect D) — the disable keys
**Decided:** TWO keys. `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` keeps its narrow meaning (the spawn-time grant + the
turn-start re-assert). A NEW `ENSEMBLE_ROOM_FEATURE_ENABLED` (default ON) is the "room feature off" switch: no
context block, no nudge, no agent-facing room verb (a typed `feature-disabled` refusal), no delivery/wake, no
auto-join. Both are read at CALL TIME via `daemon/_env_flag.env_flag_enabled` (an in-process value applies on the next
call; an env-file edit needs a daemon restart because the process environment is fixed at start).
**Fence (load-bearing):** no `tools.allow` list, no `resolve_tool_filter` result and no privileged-category grant is
narrowed to achieve either switch — the tools stay granted and their bodies refuse.
**Rejected:** widening `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` to kill the whole feature (its name and its documented
meaning are about auto-join; widening it would silently change the behaviour of an operator who set it for the narrow
purpose).

### D-ARR-7 (defect E) — the nest-room plan
See §6.

---

## 3. The sweep consumer (the hard constraint)

| # | Decision |
|---|---|
| D-ARR-8 | The service-level `append_message` does NOT interrupt the tagged seat — it only writes the row (measured: `route_post` is called from exactly one place, the `room_post` tool). A NEW `RoomDeliveryService.deliver_system_tagged_post(...)` seam appends AND routes: it resolves the target seats by INSTANCE id among the ACTIVE members, GRANTS a missing seat to a live Ari target, appends the row with the resolved member names, and calls `route_post` ⇒ the tagged live seat is interrupted by the same lane machinery a hand-written `@name` post uses. |
| D-ARR-9 | The sweep is wired to the seam: `run_tick` already holds the manager (`sweep.py:68-79`), and the manager owns `_room_delivery_service` (manager.py:2824) ⇒ `deliver_to_room` receives the manager's room service AND delivery service. With no delivery service available, the sweep keeps today's append-only behaviour (strictly additive; the sweep's status vocabulary is unchanged). |
| D-ARR-10 | The sweep's board note stays its home of record; the room post stays best-effort. The `Empress_Love` flag is NEVER set anywhere (config, env, tests) — it is not this lane's to touch. |

---

## 4. The silence — the exact suppression points

| # | Suppression point | What it stops |
|---|---|---|
| D-ARR-11 | `build_joined_room_context_message` — the default channel is skipped in the per-room loop | the per-turn digest, the FOR-YOU section, the roster and the guidelines for the default channel |
| D-ARR-12 | `nudge_snapshot_for_instance` — the default channel is excluded from the scan | arm (a) (the todo carrier note) AND arm (a2) (the turn-end completion gate) ⇒ **a turn never ends by "checking" the default channel** |
| D-ARR-13 | `room_post` — an `addressed_to` target in the default channel is reported as HELD, with the fact that the channel is silent | a promise the room cannot keep (a `to:` never wakes anybody; in a silent channel it would never be seen either) |
| D-ARR-14 | NOTHING is suppressed in the @tag lane | contract §6 — the house's only lane-to-lane urgency channel (and the sweep's wake path) |

---

## 5. Guardrails every module must respect

1. **No grant narrowing.** No `tools.allow` edit, no `resolve_tool_filter` edit, no privileged-category grant edit.
   The room tools stay exactly as granted; a feature-off switch refuses inside the BODY with a typed token.
2. **No `Empress_Love`.** Never set anywhere (config, env, tests, fixtures).
3. **No source under `scripts/upgrade/` or `releases/`.**
4. **No prompt-artifact edit.** `agents/*.md` are DB-versioned and seal-pinned; the default channel's silence is a
   DELIVERY-PATH fact, so no prompt sentence carries it.
5. **No new authorisation surface.** The room tools' gate stays as it is (the authority that matters is the
   membership gate in each body).
6. **One predicate.** "Is this the default channel?" is `is_global_system_room()` and nothing else — no second copy.
7. **Fail-closed, never-raise.** Every new read/write path degrades (no block, no note, no seat) rather than raising
   into a turn.

---

## 6. The nest-room plan (`.agents/shared/planning/ari-nest-room/`, 2026-12-04) — disposition

| Plan item | Disposition | Why |
|---|---|---|
| **R-1 member-cap exemption** for the nest-wide room (Phase 2) | **ADOPT** (D-ARR-5) | The nest-wide room cannot carry a 16-seat economy; the leader's ruling survives even though the plan itself did not land. |
| **M-1 three-state membership upsert** | **ADOPTED ALREADY** | Landed as `rejoin_room_member_in_session` (v0.32.98); D-ARR-2 completes it with the explicit GRANT. |
| **M-11 agent-id resolution at both ends** | **ADOPT** | `ARI_ROOM_JOIN_AGENT_IDS={"ari"}` is matched against the raw spawn argument today; a spawn spelled `agents/ari` never joins. The resolution ladder (registry → raw → DB row) is added. |
| **M-4 stale-owner demotion** (the convener's self-promotion deadlock) | **NOT APPLICABLE** | The landed owner is the SENTINEL (no Instance row ⇒ the owner-ancestry chain grants nothing), so there is no owner-promotion path to deadlock. Superseded by the cross-tree design. |
| **Pinned `room_id` (`ARI_ROOM_ID`) + `NEST_SCOPE_ID="__nest__"` + convener owner** (Q1) | **SUPERSEDED / REJECTED** | The landed design already provides the uniqueness guarantee a pinned id would give: the sentinel scope + the scope-keyed lookup + the partial unique index `uq_chatrooms_system_kind_active`. Re-pinning the id now would require a data migration for no behavioural gain, and the "convener owner" contradicts the sentinel-owner rule that makes the room members-only. |
| **Ari-only admission with a NEW typed error** (`RoomJoinAriOnlyError`, Q2.5) | **REJECTED (as a new class); HONOURED as behaviour** | The landed cross-tree conjunct already refuses a non-Ari fail-closed (the sentinel scope never matches a tree root). A new repository error class would widen the pinned five-refusal taxonomy for no behavioural gain; the tool-level refusal (`default-room-not-available`) carries the truth to the agent. |
| **7-day inactivity prune** (`AriRoomPruneSweeper`, Phase 4) | **DEFERRED (not adopted)** | With the cap exemption the default channel's seat count is unbounded — but a seat in a SILENT channel costs no tokens per turn, so the prune is hygiene, not correctness. A LEFT seat is restored by the turn-start re-assert / the grant path anyway. Recorded as a follow-up, not as a silent omission. |
| **GC immunity for the nest room** (Phase 5) | **ALREADY LANDED** | `room_gc.py:378-385` — a SYSTEM room is never P-idle-purgeable. |
| **`room_close` refusal for the nest room** (Phase 5) | **ALREADY LANDED** | The sentinel owner is unreachable ⇒ `close_room`'s owner-equality check can never pass for the default channel. |
| **The convener pointer / handover** (Q4, §7) | **REJECTED** | A convener is a hierarchy inside the room; the commission's contract has no convener, and the room adds no coupling. |
| **Boot-time materialisation + adoption of the live population** (M-2) | **PARTLY ADOPTED** | The turn-start re-assert + the spawn auto-join + the explicit grant cover the "live population with no seat" case; a boot-time sweeper is not needed because the repair path is per-instance and idempotent. |
| **The pinned-PK loser re-read (M-3 / S14)** | **NOT APPLICABLE** | The id is not pinned (it is minted); the landed guarded-create + adopt path already covers the double-materialisation race. |

---

## 7. The named mutants (the mutation-meaningful contract for the test wave)

Every new assertion must kill at least one of these named mutants (the handoff's `## How to verify` lists them):

| # | Mutant | Killed by |
|---|---|---|
| M1 | the default channel removed from the context-block exclusion (the block renders its digest again) | M2's block test |
| M2 | the default channel removed from the nudge-snapshot exclusion (the nudge fires again) | M1's snapshot test + M2's nudge test |
| M3 | `unread` restored to counting own posts | M1's snapshot test |
| M4 | the author-cursor advance removed from `append_message` | M1's append test |
| M5 | the member-cap exemption for the default channel removed | M1's admission test |
| M6 | the grant's INSERT branch removed (the no-row caller refused) | M1's grant test |
| M7 | the grant's agent-id guard removed (a non-Ari could take the default channel's seat) | M1's grant test |
| M8 | the seat-lost branch collapsed to one verb | M2's context test |
| M9 | `room_join`'s create branch removed (a non-existent channel is refused instead of created) | M3's verb test |
| M10 | `room_join`'s create audit removed | M3's verb test |
| M11 | the feature switch's verb refusal removed | M3's feature-off test |
| M12 | the system delivery seam's routing call removed (the append-only regression) | M4's sweep acceptance test |
| M13 | the seat-inventory route removed | M4's router test |
| M14 | the default channel's `room_read` roster bound removed | M3's tool test |

## 8. Migration delta

**NONE.** No DDL. The down-path is `git revert` (nothing to unwind).

---

## 9. AMENDMENTS RECORDED DURING THE BUILDS (2026-12-27, the developer — nothing above is re-decided)

| # | Amendment | Why |
|---|---|---|
| D-ARR-2 (clarified) | The GRANT's agent-id guard is **UNCONDITIONAL** (a non-Ari instance row is refused for ANY room the grant targets), not default-channel-scoped as §2.4 first phrased it. | The grant is the default channel's primitive by construction; topic channels enter through the ordinary join. An unconditional guard is the fail-closed reading and cannot be bypassed by a room argument (M1's build; identical for the default channel). |
| D-ARR-5 (clarified) | Topic channels keep the cap; a cap refusal on a JOIN is honest ("room full") — the eviction chain (`select_stalest_idle_seat_id` / `evict_stale_idle_seat`) was only ever wired into the system-room re-assert and is **unreachable** now that the default channel is cap-exempt. M2 removed it from the re-assert (the dead-seat RECLAIM stays, as roster hygiene); the substrate primitives remain with their tests. | Dead code that claims a remedy that cannot happen is a lie to the next reader. |
| D-ARR-12 (consequence) | The (a2) strong-form tag RE-ATTEMPT does not cover the default channel (the whole snapshot is excluded). A default-channel @tag whose lane-(a) injection raced is NOT re-attempted at the recipient's turn end; it stays durable and is visible via `room_read`. | The Emperor's "skip checked on turn end too" is explicit; the fidelity loss is recorded, not hidden. |
| D-ARR-8 (consequence) | `route_post`'s NON-MEMBER-author path changed from "raise `RoomNotFoundError`" to "route via the machinery roster + an `author-not-a-member` warning" (M3). | Required for the seam — the sweep's author (`00000000-0000-0000-0000-futurersweep0`) holds no seat. The path was unreachable in practice before (the only caller, `room_post`, enforces membership first); member authors are byte-identical. |
| **M15** (new mutant) | The `room_created` SSE broadcast reads the OUTER pair (`created.get("room_id")` ⇒ `""`) instead of the nested room payload. | Anomaly cfc83459 (M3): `RoomChatService.create_room` has carried EMPTY ids in the broadcast since 2026-11-16 — a PRE-EXISTING defect on the audit path of every `room_join` create (contract §5). Fixed under M5's ONE narrow source exception; killed by `tests/unit/repositories/test_room_created_broadcast.py`. |

| # | Amendment | Why |
|---|---|---|
| D-ARR-1 (amended, round 2) | The author-cursor advance keeps the **CAUGHT-UP GUARD** (`AND last_read_seq >= :seq - 1` beside the monotonic guard) and moves into its OWN best-effort transaction AFTER the post commits. It was NOT dropped. | The unguarded advance marked every OTHER-authored row below the new seq as READ for the author, and that cursor feeds FOUR consumers (the nudge count, the WHO clause, FOR-YOU, the boot tag re-derivation) ⇒ it silently dropped deliverables. The self-exclusion predicates already keep an author's own post out of "unread", so the advance was never what made that true; dropping it would break the caught-up case (and the sibling pin `test_the_append_advances_only_the_authors_own_read_cursor`). **The reason the advance is kept is NOT an agent-facing unread echo — there is none (`room_read` carries no unread/count; `unread_count` has zero production callers): it is the two SELF-INCLUSIVE cursor readers** (the boot tag re-derivation's candidate set and the self-inclusive `unread_count`). The accepted consequence: in the gap case the author's own post stays above their cursor ⇒ the self-inclusive `unread_count` counts it and the boot re-derivation surfaces the (member, own tagged row) pair as an over-inclusive candidate. **That pair is harmless ONLY because the F-1 target filter drops non-targets**: `run_room_boot_regen` (daemon/repositories/room/boot.py:41-66) is PURE (it counts, never routes), but the wired `boot_deliver` (daemon/services/room_delivery.py:2034, wired at daemon/manager.py:6014) DOES route the same `derive_undelivered_tagged` candidates — the F-1 gate (room_delivery.py:2039-2049, non-target skip :2125-2138) is what drops an untagged member / addressed-only addressee, so the own-row pair never reaches a lane. |
| D-ARR-4 (amended, round 2) | The seat census obeys the SAME breadth knob as the room list (`ENSEMBLE_ALLOW_ANCHORLESS_GLOBAL_LIST`), with the SAME knob-OFF shape (`404 instance_not_found`). The module keeps EXACTLY ONE literal knob read; the census reads that same module attribute through one helper at call time. | The census is a nest-wide cross-tree breadth — exactly what the knob exists to gate (the reviewer's F2). The divergence is recorded: the AM-12 AST pin cannot see a helper call, so the census's obedience is pinned BEHAVIOURALLY (knob-OFF ⇒ 404) — and a future third anchor-less consumer would need a behavioural pin of its own. |
| F4 (round 2, recorded) | The system delivery seam GRANTS the target's seat BEFORE the append; a closed/purged room makes the append fail, leaving a granted seat with no post. | Harmless — a live Ari is entitled to the seat — and the grant is idempotent, so the seat is used by the next post. Recorded, not fixed. |
