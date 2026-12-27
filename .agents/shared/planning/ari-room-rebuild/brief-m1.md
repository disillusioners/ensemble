# SONIC-MODULE-BRIEF — ari-room-rebuild / M1 `substrate`

**Read first (the full design of record):**
`/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/design.md`
and `/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/decisions.md`
(the decision ledger: D-ARR-1, D-ARR-2, D-ARR-5, D-ARR-7; §5 guardrails; §7 named mutants).

**You cannot query the knowledge base.** Everything you need is below + in those two documents.

---

## TASK

The room SUBSTRATE changes for the Ari room rebuild. You own the repository layer: the default channel's
identity constants, the MEMBER-CAP EXEMPTION for that channel, the GRANT primitive (a seat for a live instance
that holds NO membership row), the NUDGE SNAPSHOT correction (the self-echo defect A) plus the default
channel's EXCLUSION from that scan, the AUTHOR-CURSOR advance on a self-post, the seat-inventory census read,
and the NEW shared leaf `daemon/services/room_feature.py` (the two room env switches + the default-channel
predicate helpers). Every other module in this lane builds on exactly these seams.

**The Emperor's words this module serves:** "We need a default channel that never notify… Only if you/ari
instance call tool read messages on that default channel manually… Ari instance must register/join channel
manually." + defect A (the nudge self-echo) + defect B(i) (the grant path) + defect C (the cap).

## FILES (yours — disjoint from every other module; touch NOTHING else)

- `daemon/repositories/room/models.py`
- `daemon/repositories/room/membership.py`
- `daemon/repositories/room/repository.py`
- `daemon/repositories/room/service.py`
- `daemon/repositories/room/__init__.py`
- `daemon/services/room_feature.py`  ← **NEW**
- `tests/unit/repositories/test_room_default_channel_substrate.py`  ← **NEW**
- `tests/unit/repositories/test_room_*.py`  ← **the existing repositories-half room files** (adapt ONLY where
  your change moves their expectations; every other file in `tests/unit/repositories/` is NOT yours)

Do NOT touch: `daemon/services/joined_room_context.py`, `daemon/services/room_nudge.py`,
`daemon/services/room_delivery.py`, `daemon/tools/room.py`, `daemon/tools/_tool_registry.py`,
`daemon/routers/rooms.py`, `daemon/services/futurer_sweep/*`, any file under `tests/unit/services/`,
`tests/unit/tools/`, `tests/unit/routers/`, `test/packs/`, `.agents/tester/PACKS.md`, `agents/**`, `docs/**`.

## FENCES

1. **Never** narrow an agent's grants: no `tools.allow` / `resolve_tool_filter` / privileged-category edit.
2. **Never** set `Empress_Love` anywhere (config, env, tests, fixtures).
3. **No** source under `scripts/upgrade/` or `releases/`. **No** prompt-artifact edit (`agents/*.md`).
4. **No** new table / column / index — the migration delta is NONE. `git revert` is the down-path.
5. **One predicate.** "Is this the default channel?" == `daemon.repositories.room.models.is_global_system_room`
   (the sentinel scope + `system_kind=='ari_room'`). Do NOT write a second copy of it. The SQL-side spelling
   must AGREE with it — and a test must assert that agreement (the house's G1.9-style pin).
6. **Fail-closed, never-raise.** Every new read degrades (no seat / no rows) rather than raising into a turn.
   Keep the house's typed-error taxonomy: reuse the existing `RoomJoinError` subclasses; ONE new SUBCLASS is
   allowed for the grant's ineligibility (it must subclass `RoomJoinError` so the existing catch sites work).
7. **The layer direction**: `daemon/repositories/**` must NOT import from `daemon/services/**` (the repository
   returns RAW facts; the policy/classification lives in the service layer — the reverse of the W4 drift).
8. **Every DB touch off-loop** at the service layer (`asyncio.to_thread`), as the neighbours do.
9. **Pathspec-limited commits only** — never `git add -A`, never `git stash`.
10. Keep the house's docstring culture: every new public function states its CONTRACT, its failure modes and
    why (the neighbouring modules are the reference).

## THE SPEC (exact)

### 1. `daemon/services/room_feature.py` (NEW — the shared leaf)

```
ROOM_FEATURE_ENV   = "ENSEMBLE_ROOM_FEATURE_ENABLED"     # NEW switch, default ON
ROOM_AUTO_JOIN_ENV = "ENSEMBLE_ROOM_AUTO_JOIN_ENABLED"   # EXISTING switch (narrow meaning)
```
Both resolvers read at **CALL TIME** through `daemon/_env_flag.env_flag_enabled` with
`disable_values=frozenset({"0","false","no","off","disabled"})` (the existing auto-join spelling — byte-identical).
Expose:
- `resolve_room_feature_enabled() -> bool` — the "room feature OFF" switch (design §2.10).
- `resolve_room_auto_join_enabled() -> bool` — the SAME semantics as today's
  `daemon.services.joined_room_context.resolve_auto_join_enabled` (which you must NOT edit — that file is
  M2's). Your resolver is the substrate's copy; M2 re-exports/aliases it. Document the relationship in the
  docstring: two names, ONE behaviour, and M2's public name must keep working unchanged.
- `is_default_channel(room) -> bool` — a thin delegate to `models.is_global_system_room` (accepts an ORM row
  OR a payload Mapping, exactly like `is_global_system_room` does).
- `default_channel_sql_exclusion(alias: str) -> tuple[str, dict[str, Any]]` — the SQL-side spelling of "is NOT
  the default channel" + its bind parameters, so the repository can express the exclusion in a WHERE clause
  WITHOUT writing a second copy of the predicate by hand. The SQL spelling MUST be the logical negation of
  `is_global_system_room` (kind + tree scope + owner scope), and a test asserts the two agree.
- `DEFAULT_CHANNEL_NAME = "ari-room"` — the channel's name (today it lives as `ARI_ROOM_NAME` in
  `daemon/services/joined_room_context.py`, which is M2's file). You MOVE the constant here; M2 re-exports it
  so `from daemon.services.joined_room_context import ARI_ROOM_NAME` keeps working.
- `ARI_ROOM_JOIN_AGENT_IDS` — the same frozenset as today (`{"ari"}`), moved here for the same reason
  (M2 re-exports it). The repository needs it for the grant's agent guard.

### 2. The member-cap exemption (defect C) — `membership.py`

In `validate_room_join`, the `ROOM_MAX_MEMBERS` conjunct (membership.py:335-348) is **skipped when the room is
the default channel** (`is_global_system_room(room)`). Every other conjunct is unchanged, and a TOPIC room is
still refused at 16 ACTIVE seats with the SAME typed `RoomJoinMemberCapError` + the same message text.
Document WHY in the docstring: the default channel is the nest-wide channel every live Ari is REQUIRED to hold
a seat in; a 16-seat economy inherited from per-tree rooms refuses a legitimate seat because of seats that will
never be used (the nest-room plan's R-1 ruling, adopted by the decision ledger D-ARR-5).

### 3. The GRANT primitive (defect B-i) — `membership.py` + `repository.py` + `service.py`

`grant_room_seat_in_session(session, *, room_id, instance_id, base_name=None, role=..., agent_id=None) -> (row, changed)`
— the three-state upsert, DISTINCT from `rejoin_room_member_in_session`'s restore semantics:
- ACTIVE seat → **no-op**, `changed=False`, NO write, NO event.
- LEFT seat → reactivated in place (name + cursors + role kept, `joined_at` refreshed) — the rejoin's semantics.
- NO row → **INSERTED** through the tier-4 naming registry (the same mechanics as a join — delegate to
  `join_room_in_session` so the two cannot drift), with the durable `room_join` Event carrying
  `"granted": true` in its JSON data (the audit distinction: a GRANT is not a restore).

`RoomRepository.grant_room_seat(*, room_id, instance_id, joiner_tree_root, agent_id=None, base_name=None)`:
- resolve the room — absent/purged → `RoomJoinUnknownRoomError`; not ACTIVE → `RoomJoinRoomStateError`;
- resolve the INSTANCE row (the engine has it) — absent → the new typed `RoomGrantNotEligibleError` (a subclass
  of `RoomJoinError`); present but its `agent_id` NOT in `ARI_ROOM_JOIN_AGENT_IDS` → the same typed error
  (**the agent id comes from the ROW, never from a caller's claim**);
- run the admission predicate (`validate_room_join` — tree scope + the cap exemption apply; the default channel
  waives tree scoping for an Ari, exactly as today);
- write the membership row in ONE transaction and commit; return the member payload + `{"granted": bool,
  "rejoined": bool}`.
`RoomChatService.grant_room_seat(...)` — the async, off-loop wrapper (the per-room lock, like `rejoin_room`).

### 4. The nudge-snapshot correction (defect A) — `repository.py`

`nudge_snapshot_for_instance` (repository.py:2616):
- **EXCLUDE the default channel** from the scan (the SQL-side exclusion from your new leaf) ⇒ the nudge arms
  (a) and (a2) can never fire for it ⇒ a turn never ends by "checking" the default channel.
- `unread` counts ONLY rows whose `author_instance_id != :iid` (the member's OWN posts never count).
- `max_seq` becomes the max seq over OTHER-authored rows (the watermark's meaning: "new messages since the last
  nudge" must mean other seats' messages). A room with no other-authored rows reports `max_seq = 0`.
- ADD `unread_authors`: the distinct author NAMES of the unread other-authored rows, in seq order, bounded to
  3 (the nudge text names WHO).
- The `pending_tags` filter keeps its CURRENT shape (both cursors) — do not change the tag semantics.

### 5. The author-cursor advance — `repository.py`

`append_message` (repository.py:1548) advances the AUTHOR's own `last_read_seq` to the new seq, in the SAME
transaction, with the monotonic guard (`WHERE last_read_seq < :seq` — reuse `_advance_cursor`'s shape). A
non-member author (a system producer, e.g. the sweep's `00000000-0000-0000-0000-futurersweep0`) simply matches
no row ⇒ 0 rows updated ⇒ harmless. Effect: "you have read what you wrote" — your own post is never "unread"
for you (nudge, digest, `room_read`'s unread echo).

### 6. The seat-inventory census — `repository.py` + `service.py`

`RoomRepository.ari_seat_inventory()` → RAW facts only (the policy/classification is the caller's — the
repository must not import `daemon/services/**`):
```
{ "room": <the default channel's payload or None>,
  "seats": [ {"instance_id","member_name","role","state","joined_at","last_read_seq",
              "status","age_seconds"} ... ],          # every membership row (active AND left)
  "ari_instances": [ {"instance_id","status","last_activity_at","age_seconds"} ... ] }
```
`ari_instances` = every `instances` row whose `agent_id` is `ari` (the census the sweep also uses — by census
liveness, never by roster membership). `age_seconds` = seconds since the instance's last activity (the same
`last_activity_at` the liveness read uses). `RoomChatService.ari_seat_inventory()` — the async wrapper.

### 7. `daemon/repositories/room/__init__.py`

Export the new public names (`grant_room_seat*`, `ari_seat_inventory`, the room-feature resolvers you re-export
for the service layer).

## WORKTREE

- **Worktree:** `/home/nea/ensemble-src-wt-ari-room-m1` (absolute; it already exists — use it, do NOT create another)
- **Branch:** `feature/ari-room-m1-substrate` (already created; commit ONLY here)
- **Base sha:** `cccfeb0096c5d7cc7a2d825bc7f2c06706529128`
- **Your venv:** `/home/nea/ensemble-src-wt-ari-room-m1/.venv` is a symlink to the shared venv. Run pytest as
  `cd /home/nea/ensemble-src-wt-ari-room-m1 && PYTHONPATH=$PWD ./.venv/bin/python -m pytest …`
  (the `PYTHONPATH` makes THIS worktree's `daemon` win over the shared venv's editable install).

## MERGE ORDER

- **Slot 1 of 5** — merge FIRST, before `m2-context-nudge`, `m3-delivery-tools`, `m4-consumer-operator`,
  `m5-pack-integration`. You are the foundation: the other modules import your new leaf and your new primitives.
  (They branch from your merge.) Commit your work with pathspec-limited commits on your branch; do NOT merge
  anything, do NOT push.

## TESTS (mutation-meaningful — each assertion must kill a NAMED mutant)

Write `tests/unit/repositories/test_room_default_channel_substrate.py` (new) covering:
1. the cap exemption: a 20th seat in the default channel is ADMITTED; a topic room at 16 ACTIVE seats is still
   REFUSED with `RoomJoinMemberCapError` (kills mutant **M5**);
2. the grant: absent → INSERTED (+ the durable Event carries `granted:true`); LEFT → reactivated; ACTIVE →
   no-op with no write; a missing instance row → `RoomGrantNotEligibleError`; a NON-Ari instance row → the same
   typed refusal (kills **M6**/**M7**);
3. the snapshot: the default channel is absent from the scan (kills **M2**); `unread` ignores the member's own
   post (kills **M3**); `max_seq` is the max over other-authored rows; `unread_authors` names WHO;
4. the append: the author's own `last_read_seq` advances to the posted seq and another member's cursor does NOT
   move (kills **M4**);
5. the SQL-side exclusion agrees with `is_global_system_room` (both directions: a global system room is
   excluded, a legacy per-tree `ari_room` row is NOT the default channel);
6. the census: the seats list + the Ari census.
7. The EXISTING repositories-half room tests stay green. If your change moves an existing expectation, ADAPT
   that test (and say so in your report) — do NOT weaken it.
Every assertion must be mutation-meaningful: name the mutant it kills in the test's docstring.

**Run the whole `tests/unit/repositories/` room family + your new file.** The lane's BASE red set (measured at
`cccfeb009` BEFORE any edit) is:
`FAILED tests/unit/services/test_context_module_split.py::test_context_messages_is_under_three_thousand_lines`,
`FAILED tests/unit/services/test_proactive_compaction_ns_trap_fix.py::TestNsTrapCLETargeting::test_cle_guard_lineno_pin_secondary`,
`FAILED tests/unit/services/test_proactive_compaction_ns_trap_fix.py::TestNsTrapCLETargeting::test_empty_replacement_lineno_pin_secondary`,
`FAILED tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale`,
`FAILED tests/unit/tools/test_instance_auto_join.py::test_spawn_site_enumeration`
— all five are PRE-EXISTING at the base sha (none of them is yours; none is in your files). **Net-new reds = 0.**

## REPORT

Reply to `sonic-developer` with the FROZEN **[sonic-module-report-v2]** shape:
- `MODULE:` `ari-room-rebuild/m1-substrate`
- `FILES TOUCHED:` the exact list
- `WHAT CHANGED:` one paragraph per decision you implemented (with the file:line anchors)
- `MIGRATION DELTA:` (expected: NONE)
- `TESTS:` the file list, the node count, the pass/fail counts, and the BASE-vs-TIP red set-diff (the exact red
  list at your tip; every red attributed: pre-existing-at-base vs introduced-by-you)
- `MUTANTS:` the named mutants (M2/M3/M4/M5/M6/M7) each with the test that kills it
- `CONCERNS / NOT DONE:` anything you could not do or found wrong
- `COMMIT SHA:` your branch tip
Keep it under 60 lines. Do NOT merge, do NOT push, do NOT tag.
