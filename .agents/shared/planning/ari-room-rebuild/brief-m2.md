# SONIC-MODULE-BRIEF — ari-room-rebuild / M2 `context-nudge`

**Read first:** `/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/brief-m1.md`
(the M1 brief — it defines the substrate seams you build on), then
`.../ari-room-rebuild/design.md` (§0.2 defect A, §0.3 defect B, §2.2 the suppression points, §2.5, §2.7,
§2.10) and `.../ari-room-rebuild/decisions.md` (D-ARR-1, D-ARR-3, D-ARR-6, D-ARR-11, D-ARR-12, §5, §7).
**You cannot query the knowledge base.**

## TASK

The two AGENT-FACING SURFACES of the room, where the Emperor's "default channel that never notify … skip
checked on turn end too" is enforced, plus the lost-seat class's context half:

1. **The default channel is EXCLUDED from the per-turn joined-room block** — no digest, no FOR-YOU, no roster,
   no guidelines. The block is the per-turn automatic surface; the default channel must not appear in it.
2. **The nudge says WHO** (defect A's other half — the count half is M1's) and the nudge's arms stay silent for
   the default channel (M1 excludes it from the scan; your text must never name it).
3. **The seat-lost context branches per cause** (defect B-ii): a LEFT seat → `room_rejoin`; NO ROW → `room_join`
   (the grant path M1/M3 built). One sentence states that the default channel is SILENT.
4. **The spawn auto-join is RELIABLE and its outcome is visible to the instance** (defect B-ii's sibling):
   the agent-id resolution ladder, and the outcome stamped in BOTH outcomes.
5. **The room feature switch** (defect D): with the feature OFF, there is no block and no nudge.

## FILES (yours — disjoint from every other module; touch NOTHING else)

- `daemon/services/joined_room_context.py`
- `daemon/services/room_nudge.py`
- `tests/unit/services/test_joined_room_context.py`, `test_joined_room_for_you.py`,
  `test_ari_room_seat_recovery.py`, `test_room_nudge.py`  (existing — adapt only where your change moves them)
- `tests/unit/tools/test_instance_auto_join.py`  (existing — the auto-join outcome + agent-id resolution)
- `tests/unit/services/test_ari_room_default_channel_silence.py`  ← **NEW**

Do NOT touch: anything under `daemon/repositories/room/**`, `daemon/services/room_feature.py`,
`daemon/services/room_delivery.py`, `daemon/tools/room.py`, `daemon/tools/_tool_registry.py`,
`daemon/routers/rooms.py`, `daemon/services/futurer_sweep/*`, anything under `tests/unit/repositories/`,
`tests/unit/tools/` (except `test_instance_auto_join.py`), `tests/unit/routers/`, `test/packs/`,
`.agents/tester/PACKS.md`, `agents/**`, `docs/**`, `daemon/graph.py`, `daemon/tools/todo_tools.py`.

## FENCES

1. **The suppression lives in the DELIVERY PATH — never in a prompt sentence.** No `agents/*.md` edit (the prompt
   artifacts are DB-versioned and seal-pinned). Do not add a "the room is silent" line to any prompt.
2. **Never** narrow an agent's grants; **never** set `Empress_Love`; no source under `scripts/upgrade/` or
   `releases/`; **no schema change** (the migration delta is NONE).
3. **One predicate**: the default channel is `is_default_channel(...)` from the substrate leaf
   (`daemon.services.room_feature`) — never a second copy of the predicate.
4. Fail-closed, never-raise: a room-store fault degrades to NO block / NO note (never to a broken turn).
5. **The public import surface must not break**: `from daemon.services.joined_room_context import ARI_ROOM_NAME,
   ARI_ROOM_JOIN_AGENT_IDS, resolve_auto_join_enabled, SYSTEM_ROOM_KIND_ARI, SYSTEM_ROOM_TREE_SCOPE_ID,
   ROOM_GUIDELINES_TEXT, build_joined_room_context_message` must keep working. M1 MOVED `ARI_ROOM_NAME` and
   `ARI_ROOM_JOIN_AGENT_IDS` into the substrate leaf — RE-EXPORT them from your module.
6. **The room feature switch does NOT narrow the tools** — it only stops the automatic surfaces (your two files).
   The verbs' refusals are M3's.
7. Pathspec-limited commits only — never `git add -A`, never `git stash`. Keep the house docstring culture.

## THE SPEC

### 1. The default channel leaves the per-turn block
In `build_joined_room_context_message`'s per-room loop (joined_room_context.py:2072-2242), SKIP the room when it
is the default channel (`is_default_channel(room_payload)`). No digest, no FOR-YOU, no roster, no guidelines, no
budget share. The seat-lost section still renders (it is about the SEAT, not the messages). The block's
`ROOM_BLOCK_MAX_CHARS` budget accounting must be unaffected for the remaining rooms (a skipped room must not
consume a share — measure the budget AFTER the skip).
A legacy per-tree `ari_room` row (a RETIRED system room, already filtered by the existing system-room branch)
stays filtered exactly as today.

### 2. The nudge says WHO
`RoomNudgeCoordinator` reads the snapshot M1 changed: `unread` (other-authored only), `max_seq` (other-authored
max) and the NEW `unread_authors` (distinct author names, seq order, ≤3). The (a) carrier note and the (a2)
completion reminder must name WHO — e.g. "1 unread message(s) in 'topic' — 1 from c08f1e77" — while staying
within the house caps (`_MAX_NOTE_CHARS=300` for the (a) note; the (a2) reminder's shape is pin-asserted
elsewhere — keep its sections, extend the counts line).
Keep the loop-guard semantics EXACTLY: the reminder fires only when `unread>0 AND max_seq>last_nudged_seq AND
the turn is unspent`; a self-post must NOT arm the nudge (M1's snapshot makes that true — your text must not
re-introduce a count that can fire on the author's own post).

### 3. The seat-lost context, per cause
`_ari_seat_lost_section` (joined_room_context.py:1498-1568) now branches:
- LEFT seat → "Recovery: call `room_rejoin` (omit room_id) — it restores YOUR seat."
- NO ROW → "Recovery: call `room_join` (omit channel) — it GRANTS you a seat (you never had one)."
Both branches add ONE sentence: the default channel is SILENT — nothing in it nudges you; read it with
`room_read` when you want it; an `@tag` still reaches you.
Keep the escaping discipline (the room id + the why string ride `escape_for_context_block`), the never-raise
rule and the "no section when the seat is ACTIVE" rule.

### 4. The auto-join: reliable + a visible outcome
`maybe_auto_join_tree_room` (joined_room_context.py:995-1200):
- **the agent-id resolution ladder**: the gate `agent_id not in ARI_ROOM_JOIN_AGENT_IDS` must resolve the id
  FIRST — `daemon.registry.get_registry().resolve_to_id(agent_id) or agent_id` (the EXACT pattern at
  `daemon/manager.py:13198`; `resolve_to_id` maps `agents/ari` / `./agents/ari` / an absolute agent dir → the
  canonical id, and returns `None` for an unknown spelling) → the instance row's `agent_id` as the last resort
  (a SEPARATE row read, never a variant of step 1) — so a spawn spelled `agents/ari` joins the default channel
  like any other Ari (the nest-room plan's M-11). Fail-closed on an unresolvable id (no join) — never a wrong
  join. NOTE: the resolved id must also be the one handed to the membership write, so the seat's `agent_id`
  column carries the canonical spelling.
- **the outcome is stamped in BOTH outcomes**: today only the SKIP is stamped (`ari_room_auto_join` instance
  metadata, `_stamp_skip`). Stamp the JOINED outcome too (status + room id + the final member name), so THE
  INSTANCE ITSELF can read its own outcome (its metadata is readable by it). The metadata key stays
  `ari_room_auto_join`; the payload gains the joined fields. Keep the stamp's failure mode (never fatal).
- Keep the existing lock ordering (the global system lock before the per-room lock) and the never-raise
  contract.

### 5. The room feature switch
- `build_joined_room_context_message` returns `None` when `resolve_room_feature_enabled()` is False (no block at
  all — the room feature is off).
- The nudge coordinator's scan is empty when the switch is off ⇒ BOTH arms are inert (the (a) carrier note is
  "" and the (a2) gate never fires). Implement it as ONE check in the coordinator's snapshot read (the single
  place both arms read from), not two copies.
- `resolve_auto_join_enabled()` (your module's public name) keeps its exact behaviour: alias it to the
  substrate's `resolve_room_auto_join_enabled` (M1's leaf) — one behaviour, two names.
- The switch is read at CALL TIME (no boot capture) — an in-process value applies on the next call.

## WORKTREE

- `/home/nea/ensemble-src-wt-ari-room-m2` (absolute; it exists — use it)
- Branch `feature/ari-room-m2-context-nudge` (already created), base = the integration tip WITH M1 merged
- Run pytest: `cd /home/nea/ensemble-src-wt-ari-room-m2 && PYTHONPATH=$PWD ./.venv/bin/python -m pytest …`

## MERGE ORDER

- **Slot 2 of 5** — merge AFTER `m1-substrate`, BEFORE `m5-pack-integration`. Commit on your branch only; do NOT
  merge, push or tag.

## TESTS (mutation-meaningful)

`tests/unit/services/test_ari_room_default_channel_silence.py` (new) + the existing files you own:
1. the default channel is NOT rendered in the block (kills mutant **M1**); a topic channel still is;
2. the nudge note names the author (and the (a2) reminder too) — and does NOT fire on a self-post (kills **M3**
   at the coordinator level);
3. the seat-lost text: the LEFT branch names `room_rejoin`, the NO-ROW branch names `room_join` (kills **M8**);
4. the auto-join: an `agents/ari`-spelled spawn joins; the outcome metadata is stamped in BOTH outcomes;
5. the feature switch: with it off, the builder returns None and the coordinator's note is "".
6. The existing `test_joined_room_context.py` / `test_ari_room_seat_recovery.py` / `test_room_nudge.py` /
   `test_instance_auto_join.py` stay green — adapt ONLY where your change moves an expectation (say so in your
   report; do NOT weaken a test).
**Net-new reds = 0** against the lane's base red set (the five PRE-EXISTING base reds are listed in the M1
brief; none of them is in your files).

## REPORT

Reply to `sonic-developer` with the FROZEN **[sonic-module-report-v2]** shape (MODULE / FILES TOUCHED /
WHAT CHANGED / MIGRATION DELTA / TESTS + the BASE-vs-TIP red set-diff / MUTANTS / CONCERNS / COMMIT SHA),
under 60 lines. Do NOT merge, push or tag.


---

## M1 HAS LANDED (merged at the integration tip `013e0dafd`) — the seams you build on

Your worktree starts at that tip, so these exist:

- `from daemon.services.room_feature import (resolve_room_feature_enabled, resolve_room_auto_join_enabled,
  is_default_channel, ARI_ROOM_NAME, DEFAULT_CHANNEL_NAME)` — the shared leaf (M1). `is_default_channel(room)`
  accepts an ORM row OR a payload dict (your `room` payloads are dicts).
- `from daemon.repositories.room.models import ARI_ROOM_JOIN_AGENT_IDS, DEFAULT_CHANNEL_NAME, is_global_system_room`
  — the identity constants now live in the substrate (M1 MOVED them out of your file). **You must re-export
  `ARI_ROOM_NAME` and `ARI_ROOM_JOIN_AGENT_IDS` from `joined_room_context.py`** so the historical import surface
  (`from daemon.services.joined_room_context import ARI_ROOM_NAME, ARI_ROOM_JOIN_AGENT_IDS, resolve_auto_join_enabled`)
  keeps working — alias them to the leaf's / substrate's names (one value, never a second definition).
- `await room_service.grant_room_seat(*, room_id, instance_id, joiner_tree_root, agent_id=None, base_name=None)`
  — the async off-loop facade (M1; under the per-room lock). Returns the member payload + `granted`/`rejoined`.
  The agent id is read from the INSTANCE ROW inside — never from a claim.
- The nudge snapshot (M1, `repository.nudge_snapshot_for_instance`) now EXCLUDES the default channel and returns,
  per room: `unread` (other-authored only), `max_seq` (other-authored max), `unread_authors` (≤3, seq order).

### The 9 legacy expectations in YOUR files that M1's change moved (green at base, red at your tip until re-pointed)

M1's cap exemption + author-cursor advance moved these pins — they are YOURS to re-point (adapt, never weaken):
1. `tests/unit/services/test_ari_room_seat_recovery.py::test_full_room_refuses_the_reassert_without_crashing`
2. `tests/unit/services/test_ari_room_seat_recovery.py::test_full_room_of_stale_idle_seats_lets_the_live_ari_regain_a_seat`
   (the default channel no longer refuses at the cap — re-point: a full DEFAULT channel now ADMITS the live Ari's
   seat; the "stale idle seat" scenario is no longer the remedy. If the pin is about not crashing, keep that half.)
3-7. `tests/unit/services/test_joined_room_for_you.py` ×5 (the author-cursor advance: a fixture where the author IS
   a member now sees its own cursor advanced by its own post — author as a NON-member where the pin is about the
   pending predicate, or assert the new truth explicitly; the pin must stay non-vacuous)
8. `tests/unit/services/test_room_nudge.py::TestTodoBoundaryArm::test_snapshot_member_scope` (the own-post filter)
9. `tests/unit/tools/test_instance_auto_join.py::test_cap_held_after_reclaim_skip` (the cap exemption)

### The re-assert chain — simplify it to the cap-exempt reality

`_reassert_ari_system_room_seat` (joined_room_context.py:1318-1495) carries a bounded remedy chain on
`RoomJoinMemberCapError`: reclaim dead → retry → evict the stalest idle seat → retry. With the default channel
cap-exempt (M1) that chain can NO LONGER FIRE for the default channel. Simplify honestly: keep the DEAD-SEAT
RECLAIM (roster hygiene — it still runs before the grant), keep the never-raise contract, and REMOVE the
unreachable cap/evict branches from the re-assert (dead code that claims a remedy that cannot happen is a lie to
the next reader). Do NOT touch `select_stalest_idle_seat_id` / `evict_stale_idle_seat` in the substrate (M1's files)
— they stay as substrate primitives with their tests.
