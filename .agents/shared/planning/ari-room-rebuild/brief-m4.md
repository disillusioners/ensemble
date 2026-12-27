# SONIC-MODULE-BRIEF — ari-room-rebuild / M4 `consumer-operator`

**Read first:** `/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/brief-m1.md`
(the substrate seams) and `.../ari-room-rebuild/design.md` (§0.6 THE SWEEP CONSUMER — the measured finding,
§2.8 the delivery seam, §2.9 the seat inventory, §2.10 the disable keys) and `.../ari-room-rebuild/decisions.md`
(D-ARR-4, D-ARR-8, D-ARR-9, D-ARR-10, §5, §7).
**You cannot query the knowledge base.**

## TASK

Two consumers of the rebuilt room:

1. **The Empress_Love hourly futurer sweep** (the hard constraint) — its `RoomChatService.append_message(...,
   tagged_members=[live ari])` must keep working AND the tagged live Ari must actually be WOKEN. The measured
   finding: the service-level append only WRITES the row; `route_post` is called from exactly one place (the
   `room_post` tool), so the sweep's tag reaches nobody today. Wire the sweep to the delivery seam M3 built.
2. **The operator seat inventory** (defect B-iii) — "a missing row is invisible from every seat except the one
   that lacks it": the operator needs the census.

## FILES (yours — disjoint from every other module; touch NOTHING else)

- `daemon/services/futurer_sweep/delivery.py`
- `daemon/services/futurer_sweep/sweep.py`
- `daemon/routers/rooms.py`
- `docs/guidelines/guideline-ari-room.md`
- `tests/unit/services/futurer_sweep/test_delivery.py`, `test_sweep_tick.py`  (existing — adapt only where your
  change moves them)
- `tests/unit/routers/test_room_*.py`  (existing — adapt only where your change moves them)
- `tests/unit/routers/test_room_seat_inventory_api.py`  ← **NEW**

Do NOT touch: anything under `daemon/repositories/room/**`, `daemon/services/room_feature.py`,
`daemon/services/joined_room_context.py`, `daemon/services/room_nudge.py`, `daemon/services/room_delivery.py`,
`daemon/tools/room.py`, `daemon/tools/_tool_registry.py`, anything under `tests/unit/services/` (except your two
named futurer files) or `tests/unit/repositories/`, `test/packs/`, `.agents/tester/PACKS.md`, `agents/**`,
`scripts/upgrade/**`, `releases/**`.

## FENCES

1. **Never** set `Empress_Love` anywhere (config, env, tests, fixtures) — the sweep's flag is NOT yours.
2. **The sweep's board note stays its home of record**; the room post stays best-effort; the sweep's status
   vocabulary (`DELIVERED` / `DELIVERY_NO_LIVE_ARI` / `DELIVERY_NO_ROOM` / `DELIVERY_APPEND_REFUSED`) must NOT
   change (it is pinned by tests) — an ADDITIVE field is allowed (a dataclass field with a default), a REMOVED or
   RENAMED member is not.
3. **Never** narrow an agent's grants; no schema change; no source under `scripts/upgrade/` or `releases/`.
4. Fail-closed, never-raise: the sweep NEVER raises out of its delivery leg (every failure is a typed status).
5. Pathspec-limited commits only — never `git add -A`, never `git stash`.

## THE SPEC

### 1. The sweep's delivery — append AND route

`daemon/services/futurer_sweep/sweep.py`'s `run_tick(manager, …)` ALREADY holds the manager (sweep.py:68-79) and
the manager owns `_room_delivery_service` (manager.py:2824) and `_room_chat_service`. Thread them into
`deliver_to_room`:
- `deliver_to_room(engine=…, room_service=<the manager's room service or the one it built>, delivery_service=
  <the manager's delivery service or None>, …)`.
- When a delivery service IS available: after the append, call
  `await delivery_service.deliver_system_tagged_post(room_id=…, author_instance_id=…, author_name=…,
  text_body=…, tagged_instance_ids=[recipient])` (M3's seam) — the seam resolves the target's seat (granting one
  if the live Ari holds none), appends and ROUTES ⇒ the most recent live Ari is INTERRUPTED by the same lane
  machinery a hand-written `@name` post uses.
- When it is NOT available (tests, a bare engine): keep today's behaviour exactly — the append, no wake. The
  seam is strictly ADDITIVE.
- The `DeliveryOutcome` may gain ONE additive field (e.g. `routed: bool | None = None`) to say whether the tag
  was routed — with a DEFAULT so every existing construction keeps working. Report the truth in `reason` too.
- `resolve_live_ari` (the census liveness) stays as it is — the sweep targets the most recent LIVE Ari by
  CENSUS, never by roster membership.

### 2. The operator seat inventory

`daemon/routers/rooms.py` — add `GET /rooms/ari-seat-inventory` (the route's existing scope dependency —
`_SCOPE_READ`, the same as the other room routes):
```
{ "room": {...the default channel's payload, or null...},
  "seats": [ {"instance_id","member_name","role","state","joined_at","last_read_seq",
              "status","liveness"} ],
  "live_ari_without_seat": [ {"instance_id","status","last_activity_at","age_seconds"} ],
  "counts": {"seats": n, "active_seats": n, "left_seats": n,
             "live_ari": n, "live_ari_without_seat": n} }
```
- The data comes from the substrate's `ari_seat_inventory()` (M1's service facade).
- The LIVENESS CLASSIFICATION is the delivery lane's ONE classifier —
  `daemon.services.room_revive.classify_member(status=…, age_seconds=…)` (live / sleeping / gone) — so the
  inventory and the delivery can never disagree about a seat. "live Ari" = an Ari instance whose liveness is NOT
  `gone`; `live_ari_without_seat` = the live Ari instances with NO ACTIVE membership row in the default channel.
- Keep the router's house conventions: the scope dependency, the `_err` error shape, the response envelope, the
  truncation conventions, and the existing routes' behaviour (no change to any other route).

### 3. The guideline doc

`docs/guidelines/guideline-ari-room.md` — update it with:
- the TWO disable keys and what each one disables (the enumeration table from design §2.10): the existing
  `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` (the spawn-time grant + the turn-start re-assert) and the NEW
  `ENSEMBLE_ROOM_FEATURE_ENABLED` (everything room-shaped), both read at CALL TIME (an in-process value applies
  immediately; an env-file edit needs a daemon restart because the process environment is fixed at start);
- the default channel's SILENCE (server-side: no digest, no nudge, no turn-end check; read it with `room_read`;
  an `@tag` still reaches you);
- the registration model (`room_join`: join a channel, create it if it does not exist; the default channel is the
  grant path);
- the seat-inventory route.
Keep the doc's existing structure and tone; it is an operator-facing guideline.

## WORKTREE

- `/home/nea/ensemble-src-wt-ari-room-m4` (absolute; it exists — use it)
- Branch `feature/ari-room-m4-consumer-operator` (already created), base = the integration tip WITH M1 merged
- Run pytest: `cd /home/nea/ensemble-src-wt-ari-room-m4 && PYTHONPATH=$PWD ./.venv/bin/python -m pytest …`

## MERGE ORDER

- **Slot 4 of 5** — merge AFTER `m1-substrate` and `m3-delivery-tools` (your sweep wiring calls M3's seam; the
  seam is called DUCK-TYPED — `getattr(delivery_service, "deliver_system_tagged_post", None)` — so your code
  never imports M3's module and never breaks when the seam is absent), BEFORE `m5-pack-integration`.

## TESTS (mutation-meaningful)

`tests/unit/routers/test_room_seat_inventory_api.py` (new) + the files you own:
1. the sweep passes the manager's delivery service into the delivery leg and the seam IS called when it is
   available (kills **M12** at the wiring level) — and the append-only path is UNCHANGED when it is not;
2. the sweep's status vocabulary is unchanged (the four statuses) and the board note is still the home of record;
3. the inventory route: the seats carry their liveness (live/sleeping/gone via the delivery lane's classifier),
   the live-Ari-without-seat list is correct, and the counts match (kills **M13**);
4. the route's scope dependency and the house error shape.
5. The existing futurer-sweep + router room tests stay green — adapt ONLY where your change moves an expectation
   (say so in your report; do NOT weaken a test).
**Net-new reds = 0** against the lane's base red set (the five PRE-EXISTING base reds are listed in the M1
brief; none of them is in your files).

## REPORT

Reply to `sonic-developer` with the FROZEN **[sonic-module-report-v2]** shape (MODULE / FILES TOUCHED /
WHAT CHANGED / MIGRATION DELTA / TESTS + the BASE-vs-TIP red set-diff / MUTANTS / CONCERNS / COMMIT SHA),
under 60 lines. Do NOT merge, push or tag.


---

## M1 HAS LANDED (merged at the integration tip `013e0dafd`) — the seam you build on

Your worktree starts at that tip, so this exists:

- `await room_service.ari_seat_inventory()` (M1's async off-loop facade) → RAW facts, no policy:
  ```
  { "room": <the default channel's payload or None>,
    "seats": [ {"instance_id","member_name","role","state","joined_at","last_read_seq","status","age_seconds"} ],
    "ari_instances": [ {"instance_id","status","last_activity_at","age_seconds"} ] }   # EVERY instances row whose agent_id is an Ari id
  ```
  `age_seconds` = seconds since the instance's `last_activity_at` (None when NULL). YOU apply the liveness
  classification (`daemon.services.room_revive.classify_member(status=..., age_seconds=...)` — keyword-only, pure)
  and build the response (design §2.9): `seats[].liveness`, `live_ari_without_seat` (liveness != gone AND no ACTIVE
  membership row), and the counts.
- `from daemon.services.room_feature import is_default_channel, resolve_room_feature_enabled` — if you need the
  predicate or the switch (the inventory route is an OPERATOR read surface: it must keep working with the feature
  off — do NOT gate it on the switch).
- `RoomDeliveryService.deliver_system_tagged_post(...)` is M3's (in flight in parallel with you). Call it
  DUCK-TYPED — `getattr(delivery_service, "deliver_system_tagged_post", None)` — never import it by name from
  `daemon.services.room_delivery`, and never assume it exists. Its signature (for your fake in tests):
  `async (self, *, room_id, author_instance_id, author_name, text_body, tagged_instance_ids) -> dict` returning the
  routing summary (`tag_outcomes` / `addressed_outcomes` / `warnings`).
