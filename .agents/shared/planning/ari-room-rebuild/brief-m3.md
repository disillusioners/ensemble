# SONIC-MODULE-BRIEF — ari-room-rebuild / M3 `delivery-tools`

**Read first:** `/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/brief-m1.md`
(the substrate seams you build on: `grant_room_seat`, the room-feature leaf, the default-channel predicate),
then `.../ari-room-rebuild/design.md` (§0.6 the sweep finding, §1 the contract map, §2.2, §2.3 the registration
model, §2.8 the delivery seam, §2.10 the disable keys) and `.../ari-room-rebuild/decisions.md`
(D-ARR-2, D-ARR-6, D-ARR-8, D-ARR-9, D-ARR-13, D-ARR-14, §5, §7).
**You cannot query the knowledge base.**

## TASK

The agent-facing VERBS + the delivery lane:

1. **The `room_join` verb** — the Emperor's "Ari instance must register/join channel manually. Join channel
   create new if that channel not exist." It is the registration model made explicit: the default channel ⇒ the
   GRANT path (M1's primitive); a named channel ⇒ join it, or CREATE it (audited) if it does not exist.
2. **The system-producer delivery seam** — `RoomDeliveryService.deliver_system_tagged_post(...)`: append AND
   route, so a system producer's @tag actually INTERRUPTS the tagged live seat (the sweep's contract). Today the
   service-level append only writes the row (the sweep's tag reaches nobody until the seat's next turn).
3. **The room feature switch** — every verb refuses with a typed `feature-disabled` token when the feature is off
   (the tools STAY GRANTED — the fence is that grants must not be narrowed), and `route_post` wakes nobody.

## FILES (yours — disjoint from every other module; touch NOTHING else)

- `daemon/services/room_delivery.py`
- `daemon/tools/room.py`
- `daemon/tools/_tool_registry.py`
- `tests/unit/services/test_room_delivery.py`, `test_room_interrupt_lanes.py`, `test_room_delivery_refactor_pins.py`
  (existing — adapt only where your change moves them)
- `tests/unit/tools/test_room_*.py` (existing — adapt only where your change moves them)
- `tests/unit/tools/test_module_level_inputs_c.py` + `tests/unit/tools/fixtures/module_level_inputs_c_base.json`
  (the agent-visible schema fixture — REGENERATE it in the SAME commit as the new verb)
- `tests/unit/tools/test_pok_gate_tool_unit.py`  (the `KNOWN_TOOL_NAMES` count pin)
- `tests/unit/tools/test_room_join_verb.py`  ← **NEW**
- `tests/unit/services/test_room_feature_disabled.py`  ← **NEW**

Do NOT touch: anything under `daemon/repositories/room/**`, `daemon/services/room_feature.py`,
`daemon/services/joined_room_context.py`, `daemon/services/room_nudge.py`, `daemon/routers/rooms.py`,
`daemon/services/futurer_sweep/*`, anything under `tests/unit/services/` (except your three named files) or
`tests/unit/routers/`, `test/packs/`, `.agents/tester/PACKS.md`, `agents/**`, `docs/**`.

## FENCES

1. **Never narrow an agent's grants.** The room tools stay exactly as granted (the `room` category stays
   privileged, the `tools.allow` lists are untouched, `resolve_tool_filter` untouched). A feature-off switch
   refuses INSIDE the body with a typed token — it does not remove a tool.
2. **Never** set `Empress_Love`; no source under `scripts/upgrade/` or `releases/`; **no schema change**.
3. **The @tag interrupt path keeps working** — the tagged lane (`route_post` → `_tagged_lane`) is NOT changed.
   The default channel's silence does NOT extend to an explicit @tag.
4. **No shadow room**: the agent-facing surface must NEVER write `system_kind`, never use the sentinel scope,
   and never create a room named `ari-room` (the reserved name). Assert it with a test.
5. One predicate for the default channel: `is_default_channel` from the substrate leaf — no second copy.
6. Fail-closed, never-raise (the house refusal envelope: `Error: {label} REFUSED — reason={token}: {message}`).
7. Pathspec-limited commits only — never `git add -A`, never `git stash`. Keep the house docstring culture.

## THE SPEC

### 1. `room_join` (the registration verb)

Add the verb to `daemon/tools/room.py`:
- `ROOM_TOOLS` gains `"room_join"` (the tuple is the registration test's source of truth).
- Input schema (module level, like the other six): `channel: str | None = None` (+ an optional `member_name`).
  The schema's DESCRIPTION is agent-visible — say what it does ("register me for a channel; create it if it does
  not exist") and that the default channel is silent.
- Body (the house shape: the `_gate` FIRST, then the service guard, then the optional-id resolution, then the
  typed refusals):
  * `channel` omitted, or the reserved default name (`ari-room`, case-insensitive) → **the default channel**:
    resolve the default channel (the scope-keyed lookup `find_active_system_room_by_kind`); the caller must be an
    Ari (the agent id resolved through the ladder M2 uses) — a non-Ari gets the typed
    `default-room-not-available` refusal; then **GRANT** the seat via M1's `grant_room_seat` (the grant path:
    absent → INSERT, LEFT → reactivate, ACTIVE → no-op). The result says which one happened.
  * `channel` given (not the reserved name) → resolve an ACTIVE, non-system room with that name **in the
    caller's own tree scope** (the caller's tree root; the room's `tree_root_id` must equal it; `system_kind`
    must be NULL) → the ordinary admission (`validate_room_join` + `join_room`, the cap included).
  * not found → **CREATE** it: `create_room(name=…, tree_root_id=<the caller's tree root>, owner_instance_id=
    <the caller>, owner_member_name=<the caller's agent id or the given member_name>, system_kind=None)` — the
    creator is seeded as the owner/member in the same transaction, so the creator IS a member. The result says
    `created: true`.
  * **the create is audited**: a durable `Event` row in the `room_join` family carrying the channel name +
    `created_channel: true` (the same content-free shape as the other room events) AND the SSE `room_created`
    lifecycle broadcast (the service's `_notify_lifecycle` — the same producer every other create uses).
  * the name bound: reuse the existing `_is_valid_room_name` refusal (the `invalid-room-name` token) — never
    create a room with an illegal name.
  * a cross-tree refusal (`cross-tree`), a cap refusal (`member-cap` / `room-cap`), a closed room
    (`room-closed`), an unknown room (`room-not-found`) and an internal fault (`internal-error`) — the house's
    existing tokens, each with its own message.
  * the feature switch: with the room feature OFF, EVERY verb (including this one) refuses with the typed
    `feature-disabled` token.
* Add `"room_join"` to `daemon/tools/_tool_registry.py` — BOTH `DYNAMIC_TOOL_NAMES` and `KNOWN_TOOL_NAMES` (the
  registry's drift test compares the two against the source-discovered set).
* REGENERATE `tests/unit/tools/fixtures/module_level_inputs_c_base.json` in the SAME commit (the agent-visible
  schemas are byte-pinned; the house precedent is to regenerate the fixture with the schema change) and
  re-point the `KNOWN_TOOL_NAMES` count pin in `tests/unit/tools/test_pok_gate_tool_unit.py` (286 → 287) with a
  one-line comment naming the new verb.

### 2. The system-producer delivery seam

On `RoomDeliveryService`:
```
async def deliver_system_tagged_post(self, *, room_id: str, author_instance_id: str,
                                      author_name: str, text_body: str,
                                      tagged_instance_ids: Sequence[str]) -> dict[str, Any]
```
1. Resolve the target seats: for each target INSTANCE id, find its ACTIVE membership row in the room (the
   roster read the router already uses — `list_members(room_id, caller_instance_id=<the author>, active_only=True)`;
   the author's own membership is what the access predicate needs — if the author is not a member, degrade to a
   warning, never raise).
2. For a target with NO ACTIVE seat: **GRANT** it one via the service's `grant_room_seat` — but only when the
   target's instance row says `agent_id == "ari"` and the room is the default channel (the sweep targets the most
   recent LIVE Ari by CENSUS liveness, never by roster membership — the seam must bridge that gap). If the grant
   fails, the target is reported as unroutable (a warning) and the post continues.
3. Append the row with `tagged_members` = the resolved member NAMES (the sweep tags by instance id; names
   resolve exactly and instance ids by the UUID fallback — names are exact).
4. **Route** it: `await self.route_post(room_id=room_id, post=<the appended row>)` ⇒ the tagged lane interrupts
   the seat (injection for a running seat, the enqueue family for idle/queued/waiting, the revive window for a
   sleeping seat, the bounce notice for a gone seat).
5. Return the routing summary (`tag_outcomes` / `addressed_outcomes` / `warnings`) — the caller can say what
   actually happened.
The seam MUST NOT change the tagged lane's semantics — it is the SAME machinery a hand-written `@name` post uses.

### 3. The feature switch in the delivery lane

`route_post` returns the standard summary shape with the warnings carrying a `feature-disabled` reason and
**wakes nobody** when `resolve_room_feature_enabled()` is False. The summary shape is the router's published
contract — do not change its keys.

### 4. `room_read`'s roster bound

The default channel's roster is UNBOUNDED (the cap exemption — M1). Bound the roster render in `room_read`:
at most 25 rows (the most recent by `joined_at`) plus the total count (e.g. `"roster_truncated": true` +
`"roster_total": n`). For a topic room (cap 16) the bound is invisible. Keep the existing cursor echo, the
read-ack and the epilogue's degradation discipline.

### 5. `room_post`'s addressing in a silent channel

An `addressed_to` (`to:`) target in the **default channel** is HELD (it never woke anybody) — the author must be
told the truth: the row is held for a manual read, the channel is silent, and an `@tag` is what interrupts. Add
that to the existing delivery summary the verb returns (do not change the summary's shape).

## WORKTREE

- `/home/nea/ensemble-src-wt-ari-room-m3` (absolute; it exists — use it)
- Branch `feature/ari-room-m3-delivery-tools` (already created), base = the integration tip WITH M1 merged
- Run pytest: `cd /home/nea/ensemble-src-wt-ari-room-m3 && PYTHONPATH=$PWD ./.venv/bin/python -m pytest …`

## MERGE ORDER

- **Slot 3 of 5** — merge AFTER `m1-substrate` (and after `m2-context-nudge` if it landed first), BEFORE
  `m5-pack-integration`. Commit on your branch only; do NOT merge, push or tag.

## TESTS (mutation-meaningful)

`tests/unit/tools/test_room_join_verb.py` (new) + `tests/unit/services/test_room_feature_disabled.py` (new) +
the files you own:
1. `room_join` on the default channel GRANTS a seat for an Ari with no row (kills **M6** at the verb level);
   a non-Ari is refused with `default-room-not-available`;
2. `room_join` on a NON-existent channel CREATES it and says `created: true`, and the create writes the durable
   audit Event with `created_channel: true` (kills **M9** and **M10**);
3. `room_join` on an EXISTING channel joins it (no create, no audit row);
4. the reserved name `ari-room` never creates a room (kills the shadow-room mutant);
5. the feature switch: every verb refuses with `feature-disabled` and the tools are STILL present (kills **M11**);
6. the delivery seam: a tagged live seat is ROUTED (the routing summary carries a lane outcome — kills **M12**
   at the seam level), and a target with no seat is GRANTED then routed;
7. `route_post` with the feature off wakes nobody and carries the `feature-disabled` warning;
8. `room_read`'s roster is bounded (kills **M14**).
9. The existing room tool/delivery tests stay green — adapt ONLY where your change moves an expectation (say so
   in your report; do NOT weaken a test).
**Net-new reds = 0** against the lane's base red set (the five PRE-EXISTING base reds are listed in the M1
brief; none of them is in your files).

## REPORT

Reply to `sonic-developer` with the FROZEN **[sonic-module-report-v2]** shape (MODULE / FILES TOUCHED /
WHAT CHANGED / MIGRATION DELTA / TESTS + the BASE-vs-TIP red set-diff / MUTANTS / CONCERNS / COMMIT SHA),
under 60 lines. Do NOT merge, push or tag.
