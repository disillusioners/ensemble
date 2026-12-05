# Phase 3 — Legacy Reconcile (in-code)

**Lane:** `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d`.
**Implements:** D-XR-7 (the in-code reconcile) + AMD-XR-1 (the retire-first ordering).
**Depends on:** Phase 2 (strict — the reconcile runs inside Phase 2's global lock and calls Phase 2's machinery APIs).
**Blocks:** Phase 5 (security proof #9 is the reconcile's disclosure + idempotency).

---

## 1. Objective

Retire the live per-tree `ari_room` rows and carry their **live Ari members** into the global room — in code, not in a migration, under the global materialize lock, idempotently, and **disclosing every skip**.

**Why in code, not a `.sql`:** the `.sql` runner **skips non-SQLite engines** (`daemon/manager.py:9153-9160`; `daemon/migrations/runner.py:815-842`) and `_ensure_postgres_columns` is ADD-only (no data DML). A `.sql` data migration would execute on the **dev** driver and **silently skip on PostgreSQL — the live driver**.

**Why the order is retire → ensure → carry (AMD-XR-1):** the Phase-1 index is `UNIQUE (system_kind) WHERE state = 'active'`. The legacy row holds the `('ari_room','active')` slot that the global room needs ⇒ **the legacy row must be retired before the global room can be created.** The analysis §4's "retire after the carry commits" is therefore *impossible* under that index; this phase's order is the one that works.

**Live state this phase must handle (read-only evidence, `decisions.md` §0.2):** ⚠️ **S2 — E1's "exactly ONE active row" reading is SUPERSEDED (AMD-XR-22)**: the live count is a MOVING TARGET (1 → 3 → 4 across 2026-12-03) and the reconcile is **N-general** (D11) — it reads the count at RECONCILE TIME, never from this paragraph. The historical evidence, for the record: exactly one legacy room

---

## 2. File footprint (EXACT — nothing outside this list)

| Path | Action | Change |
|---|---|---|
| `daemon/repositories/room/repository.py` | MODIFY | add `list_active_member_rows` (machinery-only, near the other machinery APIs); the **room-state filter** on `list_member_rooms` (T3.7a) |
| `daemon/repositories/room/service.py` | MODIFY | the `list_member_rooms` **pass-through** of `include_closed_rooms` (T3.7b) |
| `daemon/services/joined_room_context.py` | MODIFY | add `_reconcile_legacy_per_tree_ari_rooms`; insert its call as PATH-1 step 1; the block builder's view belt (T3.7c) |
| `daemon/services/room_delivery.py` | MODIFY | the terminal-member notice target (T3.8a) — the ONE resolver `_notice_target_instance_id` at the **FOUR** live sites (T3.8b) |
| `tests/unit/repositories/test_room_system_room_global.py` | **CREATE** | ⚠️ **E11 — LEADER DECISION: the phase that owns the behaviour CREATES the test file.** This phase CREATES it; the file carries the RECONCILE proofs of T3.6 (the ordering, the idempotency, the N-general (D11), the between-rooms recovery, W1, W10, C3). **Phase 5's row on this file is MODIFY/EXTEND** (the ten named security proofs, P-11..P-20, the D4 trio, the D7 duo, the R-W12 GC proof) — it no longer creates the file. |
| `tests/unit/services/test_room_delivery.py` | MODIFY | ⚠️ **E12 — the HOST FILE for the FOUR C2 per-site notice proofs** (T3.6-7 / AC3.23): the four `test_tagged_terminal_notice_at_*` tests are added HERE (the existing pins at `:81/:858/:990/:711/:327/:167` stay **unmodified** and green). **Phase 5's row on this file is ADD-only** (the cross-tree wake test). |
| `tests/unit/tools/test_instance_auto_join.py` | MODIFY (**re-scope**) | ⚠️ **R9-3(a) — this phase OWNS the `:243` re-scope:** `test_reclaim_terminal_member` is re-scoped from the seeded **legacy per-tree** room to the **GLOBAL** room (T3.6-8 below). The base assertion (`repo.get_member(rid, "dead-1")` is None or non-active, on the LEGACY room's id) **cannot hold on the final tree** — see T3.6-8 for the reason and the new expectation |

---

## 3. Tasks — the EXACT code to write

### T3.1 — a machinery-only member-row read

**Path:** `daemon/repositories/room/repository.py` (beside the other machinery APIs from Phase 2).

**Why it is needed:** `list_members` (`repository.py:744`) is **behind the same fail-closed read predicate** (`self._require_room_access(room_id, caller_instance_id)`) — the reconciler is not a member of the legacy rooms it is retiring, so `list_members` would raise `RoomNotFoundError`. The reconcile needs the RAW rows.

```python
    def list_active_member_rows(self, room_id: str) -> list[dict[str, Any]]:
        """MACHINERY-ONLY member-row read (the legacy reconcile) — the
        RAW chatroom_members rows, WITHOUT the fail-closed read
        predicate: the reconciler is not a member of the legacy rooms
        it is retiring and carrying from. NOT exposed on the service's
        agent surface or any tool — no new auth surface (K)."""
        stmt = select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id,
            ChatRoomMember.state == RoomMemberState.ACTIVE.value,
        )
        with Session(self._engine) as session:
            return [
                {
                    "instance_id": m.instance_id,
                    "member_name": m.member_name,
                    "role": m.role,
                    "agent_id": m.agent_id,
                    "state": m.state,
                }
                for m in session.exec(stmt).all()
            ]
```

⚠️ This is the **fourth** machinery-only API (D-XR-6 named three; this one belongs to D-XR-7). All four stay out of `daemon/tools/` and `daemon/routers/`.

### T3.2 — the reconcile function (REWRITTEN: the lock, the isolation, the durable disclosure)

**Path:** `daemon/services/joined_room_context.py`, module level (a sibling of `short_id_member_name`, `_join_member_sync`, `_reclaim_dead_members`).

**It is `async`** (a refinement of the analysis's signature): the global-room creation goes through `room_service.create_room`, which is async on the service facade; the reconcile runs inside the async PATH-1 context.

**The function, verbatim:**

```python
async def _reconcile_legacy_per_tree_ari_rooms(
    room_service: Any,
    manager: Any,
    instance_id: str,
) -> dict:
    """SYSTEM-LEVEL COMMISSION #2 §4 — one-time (idempotent) legacy
    reconcile. Retires per-tree ari_room rows and carries their LIVE
    Ari members into the global room.

    ORDER (AMD-XR-1): the unique index uq_chatrooms_system_kind_active
    allows only ONE ACTIVE row per system_kind, so the legacy rows hold
    the slot the global room needs — ALL the legacy rooms are RETIRED
    FIRST (N of them, under the ONE global lock), then the global room
    is ensured, then the members are carried. A fault between the retire
    and the carry is RECOVERABLE: the enumeration covers legacy rooms in
    ANY state, so a later run completes the carry (already-carried
    members hit the idempotent skip).

    N-GENERAL (D11): the legacy set is N rooms, NOT one — live prod
    holds FOUR ACTIVE ari_room rows today and the count is a MOVING
    TARGET while the old per-tree materializer runs (decisions.md §0.2
    E6/E8). The enumeration below is therefore a SNAPSHOT OF THE
    DATABASE AT RECONCILE TIME, never a pre-computed list: every run
    re-enumerates. A fault BETWEEN two rooms leaves the already-retired
    rooms retired (their slots freed) and the not-yet-carried rooms
    untouched; the re-run re-enumerates in ANY state, skips the members
    already carried (idempotent skip), carries the rest, and re-attempts
    the index at the end. The disclosure lists scale to N: one entry per
    room, each carrying {room_id, tree_root_id, member_count}.

    ⚠️ C3 — THE RUN REACHES A STEADY STATE. The earlier body set
    ``no_op`` from "the legacy enumeration was empty", which is NEVER
    true on live: a retired row keeps ``tree_root_id != sentinel`` until
    the P-close purge, so every Ari spawn re-persisted a disclosure (the
    D-XR-18 failure) and re-fired the DDL re-attempt. ⇒ ``no_op`` is now
    "**nothing retired AND nothing carried AND no carry failures this
    run**" — a statement about what THIS RUN did, not about the
    database's shape.

    LOCKING (leader ruling D3 / A-3): the carry runs UNDER the global
    room's PER-ROOM LOCK, taken around the LOCK-HELD INTERNAL API
    (membership.join_room_in_session, reached through _join_member_sync)
    — NEVER the service join_room, which re-acquires the non-reentrant
    lock (service.py:341-342). join_room_in_session's CONTRACT requires
    the caller to hold that lock (membership.py:337-341): without it a
    concurrent PATH-2 auto-join can interleave the read→insert and
    UNIQUE(room_id, member_name) fires, aborting the whole reconcile.

    EVENT LOOP: EVERY repository call below goes through
    asyncio.to_thread — no synchronous repository call inside async
    (decisions.md §4 constraint 4). The index re-attempt (STEP 4) is a
    SYNCHRONOUS DB call too and is therefore run in asyncio.to_thread
    (C5). The index PRESENCE PROBE (STEP 4) is a synchronous DB call as
    well (sqlalchemy.inspect(engine).get_indexes) and is therefore run
    in asyncio.to_thread too — and it is SKIPPED entirely once the
    process-local _SYSTEM_INDEX_CREATED flag is set, so the steady state
    costs no probe at all (revision 5, N2).

    FAULT ISOLATION: each ROOM's step is isolated (a room-level failure
    is disclosed and the loop continues — W5) and each MEMBER's step is
    isolated (a member-level failure is disclosed and the loop
    continues).

    DURABLE DISCLOSURE (D-XR-18): the dict is PERSISTED, not logged
    only; a later no-op run records no_op: true and LEAVES THE LAST
    SUBSTANTIVE DISCLOSURE INTACT (run 2 must not hide run 1's carry).

    Carried:     members whose INSTANCE row says ``agent_id == 'ari'``
                 (W1 — the INSTANCE row is authoritative, NOT the
                 membership row: the legacy materializer HARD-CODED
                 ``owner_agent_id="ari"`` on the owner row) whose
                 instance row exists and is non-terminal (reclaim
                 semantics).
    Not carried: non-Ari members (the global room is Ari-only),
                  UNIDENTIFIED members (no resolvable agent id), and
                  terminal/missing-row members (reclaimable) — all
                 DISCLOSED in the returned dict, each with its OWN
                 reason string.
    Names:       short_id_member_name against the global room's
                 registered names; tier-4 suffix registry
                 (join_room_in_session) is the collision backstop.
    Tags:        working tags are INSTANCE-GLOBAL
                 (instances.instance_metadata['working_tags'],
                 service.py:451-501) — carried automatically by
                 membership; NO pins column exists on ChatRoomMember
                 (verified model :277-368) => nothing room-scoped to
                 lose.
    Fate:        legacy rooms are RETIRED (state=closed, closed_at=now)
                 via repo.retire_system_room — never deleted, never
                 orphaned; their message history stays readable by
                 their former members (no state check in
                 _require_room_access, repository.py:874-905) until the
                 P-close purge (14d, room_gc.py:90/:359-373).
    """
    repo = room_service._repo
    disclosure = {
        "rooms_retired": [],
        "rooms_already_closed": [],
        "members_carried": [],
        "members_skipped": [],
        "non_ari_members_left": [],
        "unidentified_members_left": [],
        "membership_agent_id_mismatch": [],
        "carry_failures": [],
        "duplicate_system_rooms_retired": [],
        "no_op": False,
    }

    # ── STEP 0 — ENUMERATE (ANY state), AT RECONCILE TIME (D11). N rooms,
    #    not one: live holds FOUR today and the count is a MOVING TARGET
    #    (decisions.md §0.2 E6/E8) — a list captured before the promote
    #    would under-count and leave legacy rows ACTIVE. Every run
    #    re-enumerates, so the reconcile is re-runnable.
    #    list_system_rooms_by_kind is deliberately NOT scope-keyed
    #    (D-XR-15): this call must SEE the legacy rooms.
    all_system_rooms = await _asyncio.to_thread(
        repo.list_system_rooms_by_kind, SYSTEM_ROOM_KIND_ARI
    )

    # (a) the LEGACY set — every system room of the kind whose scope key
    #     is NOT the sentinel, in ANY state. The ANY-state enumeration is
    #     the RECOVERY surface (AC3.19): a room retired by an EARLIER run
    #     is still enumerated, so its not-yet-carried members are still
    #     carried. C3: a CLOSED legacy room is NOT re-retired (STEP 1
    #     skips it) — it is only re-read for the carry.
    legacy = [
        r
        for r in all_system_rooms
        if r.get("tree_root_id") != SYSTEM_ROOM_TREE_SCOPE_ID
    ]

    # (b) the SENTINEL-SCOPED set — the global room(s). W10: a DUPLICATE
    #     sentinel-scoped row (the per-room lock is a string-keyed LRU —
    #     MAX_ROOM_LOCKS=1000, service.py:158-183 — and the key can be
    #     EVICTED during the index-absent window, or two daemons can
    #     race) holds the ('ari_room','active') slot forever, so the
    #     index can NEVER land. The CANONICAL winner is DETERMINISTIC:
    #     earliest created_at, then lowest room_id. The rest are retired.
    scoped = [
        r
        for r in all_system_rooms
        if r.get("tree_root_id") == SYSTEM_ROOM_TREE_SCOPE_ID
        and r.get("owner_instance_id") == SYSTEM_ROOM_TREE_SCOPE_ID
    ]
    scoped_sorted = sorted(
        scoped,
        key=lambda r: (
            str(r.get("created_at") or ""),
            str(r.get("room_id") or ""),
        ),
    )
    canonical_scoped_id = scoped_sorted[0]["room_id"] if scoped_sorted else None
    duplicates = (
        [r for r in scoped_sorted[1:]] if len(scoped_sorted) > 1 else []
    )

    if not legacy and not duplicates:
        # Nothing to do: no legacy room, no duplicate. (C3 — this is the
        # ONLY early exit, and it is a genuine "nothing to do", not a
        # proxy for "the database has no legacy rows".)
        disclosure["no_op"] = True
        await _persist_reconcile_disclosure(manager, instance_id, disclosure)
        return disclosure

    # ── STEP 1 — RETIRE FIRST, ALL OF THEM (AMD-XR-1 / D11). The unique
    # index allows one ACTIVE row per system_kind; EVERY legacy ACTIVE
    # row holds that slot, so the slot is only free once all N are
    # retired. N retire steps, ONE global lock (the lock is taken by
    # PATH 1 around this whole call) — no second materializer can
    # interleave. A retire touches only chatrooms.state /
    # closed_at / updated_at — the member rows and the message rows are
    # untouched, so the carry below can still read them. A retire
    # fires NO room_closed broadcast (A-14.3) — disclosed in T3.7.
    for room in legacy:
        # ── REVISION 5b (N3 residual) — read the room's ACTIVE MEMBER ROWS
        #    BEFORE the retire / record, so member_count is the REAL count on
        #    BOTH paths (legacy retire + already-closed record). A closed
        #    legacy room can still hold member rows the STEP 3 carry reads,
        #    so its count must be real, not 0. Fault-isolated: a fault is
        #    attributed to the ROOM (never aborts the run) and the count is
        #    recorded as None (unknown) — never silently 0. (N3: never
        #    hard-code 0 on either path — legacy retire + duplicate retire.)
        legacy_members: list[dict[str, Any]] = []
        legacy_member_read_failed = False
        try:
            legacy_members = await _asyncio.to_thread(
                repo.list_active_member_rows, room["room_id"]
            )
        except Exception as exc:  # noqa: BLE001 — the ROOM is isolated
            legacy_member_read_failed = True
            disclosure["carry_failures"].append(
                {
                    "room_id": room.get("room_id"),
                    "instance_id": None,
                    "reason": type(exc).__name__,
                }
            )
        if room.get("state") != RoomState.ACTIVE.value:
            # C3 — a CLOSED legacy room is NOT re-retired. It stays in the
            # enumeration because the carry below still has to read its
            # members (the recovery surface, AC3.19).
            disclosure["rooms_already_closed"].append(
                {
                    "room_id": room.get("room_id"),
                    "tree_root_id": room.get("tree_root_id"),
                    "member_count": None if legacy_member_read_failed else len(legacy_members),
                }
            )
            continue
        retired = await _asyncio.to_thread(
            repo.retire_system_room,
            room["room_id"],
            reason="superseded-by-global-ari-room",
        )
        disclosure["rooms_retired"].append(
            {
                "room_id": retired.get("room_id"),
                "tree_root_id": retired.get("tree_root_id"),
                "member_count": None if legacy_member_read_failed else len(legacy_members),
            }
        )

    # ── STEP 1b — RETIRE the NON-CANONICAL DUPLICATES of the global room
    #    (W10). Each holds the ('ari_room','active') slot the index needs;
    #    keeping the canonical winner (earliest created_at, then lowest
    #    room_id) and retiring the rest is what lets the index land.
    #    ⚠️ REVISION 5 (N3) — READ the duplicate's ACTIVE MEMBER ROWS BEFORE
    #    retiring it. A duplicate can hold LIVE Aris (the row was
    #    materialized and joined before the duplicate appeared); retiring it
    #    with a hard-coded member_count of 0 would DROP them SILENTLY. The
    #    count below is therefore the REAL count (never a literal 0), and the
    #    members themselves are carried into the canonical global room by the
    #    STEP 3 carry — or disclosed under members_skipped if they cannot be
    #    carried. The member read is fault-isolated like every other read: a
    #    fault is attributed to the ROOM and the retire still proceeds (the
    #    index needs the slot).
    #    REVISION 5b extends the same real-count rule to the LEGACY retire
    #    path (rooms_retired) and the already-closed record
    #    (rooms_already_closed) — both now read active member rows before
    #    recording, so no path hard-codes 0 (legacy retire + duplicate
    #    retire).
    duplicate_member_sources: list[tuple[str, list[dict[str, Any]]]] = []
    for room in duplicates:
        if room.get("state") != RoomState.ACTIVE.value:
            continue
        duplicate_members: list[dict[str, Any]] = []
        duplicate_member_read_failed = False
        try:
            duplicate_members = await _asyncio.to_thread(
                repo.list_active_member_rows, room["room_id"]
            )
        except Exception as exc:  # noqa: BLE001 — the ROOM is isolated
            duplicate_member_read_failed = True
            disclosure["carry_failures"].append(
                {
                    "room_id": room["room_id"],
                    "instance_id": None,
                    "reason": type(exc).__name__,
                }
            )
        retired = await _asyncio.to_thread(
            repo.retire_system_room,
            room["room_id"],
            reason="duplicate-global-ari-room",
        )
        disclosure["duplicate_system_rooms_retired"].append(
            {
                "room_id": retired.get("room_id"),
                "tree_root_id": retired.get("tree_root_id"),
                "canonical_room_id": canonical_scoped_id,
                "member_count": None if duplicate_member_read_failed else len(duplicate_members),
            }
        )
        duplicate_member_sources.append((room["room_id"], duplicate_members))

    # ── STEP 1c — PERSIST what has already happened (W5). A fault between
    #    the retire and the carry must not lose the retire record. The
    #    write happens ONLY when this run actually retired something —
    #    otherwise an empty disclosure would OVERWRITE the last
    #    substantive one (the D-XR-18 failure).
    if (
        disclosure["rooms_retired"]
        or disclosure["duplicate_system_rooms_retired"]
    ):
        await _persist_reconcile_disclosure(manager, instance_id, disclosure)

    #    A per-room entry index, so the carry below can fill member_count
    #    for BOTH the rooms retired by this run and the rooms already closed
    #    (D11) — the disclosure scales to N rooms.
    #    ⚠️ REVISION 5 (N3) — the DUPLICATES are in the per-room entry index too,
    #    so their member_count is filled by the same carry step as every other
    #    room (the earlier index excluded them ⇒ the duplicate's count could
    #    never be filled and the hard-coded 0 was final).
    room_entries = {
        entry["room_id"]: entry
        for entry in disclosure["rooms_retired"] + disclosure["rooms_already_closed"]
        + disclosure["duplicate_system_rooms_retired"]
    }

    # ── STEP 2 — ensure the global room exists (the members need a
    # target before they can be carried). The lookup inside
    # _ensure_global_system_room is the SCOPE-KEYED one (D-XR-15).
    global_room = await _ensure_global_system_room(room_service)
    if global_room is None:
        await _persist_reconcile_disclosure(manager, instance_id, disclosure)
        return disclosure
    global_id = global_room["room_id"]

    # ── STEP 3 — CARRY the live Ari members, UNDER THE PER-ROOM LOCK
    # (D3). The members already in the global room are skipped
    # (idempotent re-run / a previously interrupted reconcile).
    # ⚠️ REVISION 5 (N3) — the carry covers EVERY legacy room AND every retired
    # DUPLICATE's members (read BEFORE the duplicate's retire in STEP 1b).
    # A duplicate that held live Aris would otherwise be retired with its
    # members silently dropped. The duplicate's members are pre-loaded
    # (None = read them here).
    carry_sources: list[tuple[str, list[dict[str, Any]] | None]] = [
        (room["room_id"], None) for room in legacy
    ] + list(duplicate_member_sources)
    room_lock = await room_service.get_room_lock(global_id)
    async with room_lock:
        carried_rows = await _asyncio.to_thread(
            repo.list_active_member_rows, global_id
        )
        already = {row["instance_id"] for row in carried_rows}
        existing_names = {
            row["member_name"] for row in carried_rows if row.get("member_name")
        }

        for room_id, preloaded_members in carry_sources:
            # ── W5 — the ROOM-LEVEL read is inside its own try. A fault
            #    here is attributed to the ROOM (not to a member) and the
            #    loop CONTINUES with the next room.
            try:
                members = (
                    preloaded_members
                    if preloaded_members is not None
                    else await _asyncio.to_thread(
                        repo.list_active_member_rows, room_id
                    )
                )
            except Exception as exc:  # noqa: BLE001 — the ROOM is isolated
                disclosure["carry_failures"].append(
                    {
                        "room_id": room_id,
                        "instance_id": None,
                        "reason": type(exc).__name__,
                    }
                )
                continue
            entry = room_entries.get(room_id)
            if entry is not None:
                entry["member_count"] = len(members)
            # ── W1 — the ARI TEST reads the INSTANCE row's agent_id, in
            #    ONE batched query per room. The membership row's
            #    agent_id is NOT evidence: the legacy materializer
            #    HARD-CODED owner_agent_id="ari" on the owner row.
            instance_agent_ids = await _asyncio.to_thread(
                _instance_agent_ids_for_rooms,
                repo,
                [m["instance_id"] for m in members],
            )
            for member in members:
                member_iid = member["instance_id"]
                membership_agent_id = member.get("agent_id")
                instance_agent_id = instance_agent_ids.get(member_iid)
                if instance_agent_id is None:
                    # The INSTANCE row is GONE (Instance.agent_id is NOT
                    # NULL, so a present row always yields a string).
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "missing-instance-row"}
                    )
                    continue
                if instance_agent_id != "ari":
                    if membership_agent_id == "ari":
                        # ── W1's OWN skip reason: the membership row
                        #    CLAIMS 'ari' but the INSTANCE row is not an
                        #    Ari (the legacy materializer hard-coded it).
                        #    Disclosed separately — it is neither
                        #    "non-Ari" nor "unidentified".
                        disclosure["membership_agent_id_mismatch"].append(
                            {
                                "instance_id": member_iid,
                                "room_id": room_id,
                                "membership_agent_id": membership_agent_id,
                                "instance_agent_id": instance_agent_id,
                            }
                        )
                    elif membership_agent_id is None:
                        # ── UNIDENTIFIED — the membership row carries NO
                        #    agent id at all. It is NOT a "non-Ari" member:
                        #    the global room admits Ari only, and an
                        #    unidentified member is neither provably an
                        #    Ari nor provably a non-Ari. Its OWN reason
                        #    (T3.4's disclosure table).
                        disclosure["unidentified_members_left"].append(
                            {"instance_id": member_iid, "room_id": room_id}
                        )
                    else:
                        disclosure["non_ari_members_left"].append(
                            {"instance_id": member_iid, "room_id": room_id}
                        )
                    continue
                if member_iid in already:
                    continue
                try:
                    status = await _asyncio.to_thread(
                        _instance_status_for_rooms, repo, member_iid
                    )
                except Exception as exc:  # noqa: BLE001 — isolated
                    disclosure["carry_failures"].append(
                        {
                            "room_id": room_id,
                            "instance_id": member_iid,
                            "reason": type(exc).__name__,
                        }
                    )
                    continue
                if status is None:
                    # MISSING ROW and TERMINAL are DISTINCT reasons.
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "missing-instance-row"}
                    )
                    continue
                if status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "terminal-instance"}
                    )
                    continue
                try:
                    member_name = await _asyncio.to_thread(
                        _join_member_sync,
                        room_service,
                        global_id,
                        member_iid,
                        short_id_member_name(member_iid, existing_names),
                        instance_agent_id,
                    )
                except Exception as exc:  # noqa: BLE001 — isolated
                    # PER-MEMBER FAULT ISOLATION (D-XR-18): one failure
                    # must not abort the whole reconcile.
                    disclosure["carry_failures"].append(
                        {
                            "room_id": room_id,
                            "instance_id": member_iid,
                            "reason": type(exc).__name__,
                        }
                    )
                    continue
                existing_names.add(member_name)
                already.add(member_iid)
                disclosure["members_carried"].append(
                    {
                        "instance_id": member_iid,
                        "member_name": member_name,
                        "from_room": room_id,
                    }
                )

    # ── STEP 4 — RE-ATTEMPT the guarded index creation (D2 (v) /
    # D-XR-14 (v)), GATED ON "the index is absent" (C5). The legacy rows
    # are retired by now, so the index lands. Fail-soft by construction
    # (Phase 2's helper), and the helper itself is a SYNC DB call ⇒ it
    # runs in asyncio.to_thread (Phase 2's T2.9d).
    # ⚠️ REVISION 5 (N2) — the PRESENCE PROBE is a SYNCHRONOUS DB CALL
    # (sqlalchemy.inspect(engine).get_indexes("chatrooms")) and was
    # running UNWRAPPED on the event loop, under a docstring that
    # promises every repository call goes through asyncio.to_thread.
    # It is now wrapped, and the process-local flag is consulted FIRST
    # so the steady state costs NO probe at all (the free-steady-state
    # claim in the helper list below is TRUE only because of this
    # short-circuit).
    if not _SYSTEM_INDEX_CREATED and not await _asyncio.to_thread(
        _system_room_index_present, room_service._repo._engine
    ):
        result = await _reattempt_system_room_index(manager)
        if isinstance(result, dict) and result.get("created"):
            _mark_system_room_index_created()

    # ── STEP 5 — the disclosure's no_op flag (C3): "nothing retired AND
    # nothing carried AND no carry failures this run". A run that did
    # NOTHING is a no-op even when the database still holds retired
    # legacy rows — that is the steady state.
    disclosure["no_op"] = (
        not disclosure["rooms_retired"]
        and not disclosure["duplicate_system_rooms_retired"]
        and not disclosure["members_carried"]
        and not disclosure["carry_failures"]
    )

    # ── STEP 6 — PERSIST the disclosure (durable, D-XR-18). A no-op run
    # writes NOTHING (the persist helper returns early) ⇒ the LAST
    # SUBSTANTIVE disclosure survives.
    await _persist_reconcile_disclosure(manager, instance_id, disclosure)
    return disclosure

```

**The helpers this body needs** (the implementer writes them; the contracts are fixed):

- `_instance_status_for_rooms(repo, instance_id) -> str | None` — the instance's `status`, or `None` when the row is missing. Read through the **instance** repository (`SQLModelInstanceRepository(engine=room_service._repo._engine)` — the same construction as Phase 2's T2.10), inside `asyncio.to_thread` (event-loop discipline).
- `_ensure_global_system_room(room_service)` — the shared find → create → adopt-belt helper introduced by **Phase 2** (T2.9d); the reconcile calls it instead of duplicating the create. **Phase 3 must not add a second create implementation.**
- `_reattempt_system_room_index(manager)` — Phase 2's T2.9d seam (the guarded re-attempt, fail-soft).
- `_persist_reconcile_disclosure(manager, instance_id, disclosure)` — **T3.4b**.
- `_instance_agent_ids_for_rooms(repo, instance_ids) -> dict[str, str | None]` — **W1**: the INSTANCE row's `agent_id` for each id, in ONE batched query, read through the **instance** repository: `SQLModelInstanceRepository(engine=room_service._repo._engine).get_agent_ids_for(instance_ids)` (`daemon/repositories/instance/repository.py:1337-1367`). **A missing id maps to `None`** (`Instance.agent_id` is `NOT NULL`, so a present row always yields a string ⇒ `None` means the instance row is GONE). The **instance** row is authoritative; the **membership** row's `agent_id` is NOT (the legacy materializer hard-coded `owner_agent_id="ari"`).
- `_system_room_index_present(engine) -> bool` — **C5**: is the partial unique index present? Dialect-neutral: `sqlalchemy.inspect(engine).get_indexes("chatrooms")` ⇒ any index named `uq_chatrooms_system_kind_active`. A faulted probe returns **False** (⇒ the re-attempt runs; it is idempotent, so a false negative costs one DDL, never a wrong outcome). ⚠️ **REVISION 5 (N2)**: it is a **synchronous DB call** and MUST be reached through `asyncio.to_thread` — the reconcile calls it as `await _asyncio.to_thread(_system_room_index_present, engine)`.
- `_mark_system_room_index_created()` / `_SYSTEM_INDEX_CREATED` — **C5**: a process-local flag set when a re-attempt returns `created=True`. It makes the steady state free: the presence probe is not even needed once the index is known to exist. ⚠️ **REVISION 5 (N2)**: this claim is TRUE only because STEP 4 **consults the flag FIRST** (`if not _SYSTEM_INDEX_CREATED and not await …to_thread(_system_room_index_present, …)`) — without that short-circuit the probe ran on every reconcile and the "free" claim was false.

**Imports the reconcile needs in `joined_room_context.py`:** `RoomState` and `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` from `daemon.repositories.room.models` (add to the Phase-1 import block), and `SYSTEM_ROOM_TREE_SCOPE_ID` (already added by Phase 1).

### T3.3 — the PATH-1 insertion (the reconcile runs FIRST, inside the lock)

**Path:** `daemon/services/joined_room_context.py` — inside PATH 1's `async with lock:` block, **before** the lookup.

**The inserted block, verbatim:**

```python
            # SYSTEM-LEVEL COMMISSION #2 §4 — the legacy reconcile runs
            # FIRST, under the same global lock, so the per-tree rooms
            # are retired and their live Ari members carried BEFORE the
            # global room is resolved. It is idempotent: after the first
            # run it finds nothing to do.
            try:
                disclosure = await _reconcile_legacy_per_tree_ari_rooms(
                    room_service, manager, instance_id
                )
            except Exception as exc:
                logger.warning(
                    "ari-room legacy reconcile failed reason=%s instance=%s",
                    type(exc).__name__,
                    instance_id,
                )
            else:
                if disclosure.get("rooms_retired") or disclosure.get("members_carried"):
                    logger.info(
                        "ari-room legacy reconcile retired=%d carried=%d skipped=%d non_ari_left=%d",
                        len(disclosure.get("rooms_retired", [])),
                        len(disclosure.get("members_carried", [])),
                        len(disclosure.get("members_skipped", [])),
                        len(disclosure.get("non_ari_members_left", [])),
                    )
```

**Why a reconcile fault must NOT abort PATH 1:** the reconcile is a **migration of existing rows**, not a precondition for the join. If it faults, PATH 1 continues: the global room is resolved/created and the joining Ari joins it — the legacy rows are simply carried on a later attempt. The fault is logged and surfaced in the disclosure of the next run. (If the reconcile faulted and the global room could not be created either, the ordinary fault posture applies: stamp + skip.)

### T3.4 — the disclosure contract (DURABLE + EXTENDED)

**The dict keeps the four original list names** (the ledger asserts them) **and gains the extended entries** the review demanded:

| Key | Contents | Live expectation today (E6–E8 — **N = 4**) |
|---|---|---|
| `rooms_retired` | `[{room_id, tree_root_id, member_count}]` — **one entry per legacy room retired by this run** (N rooms, not one — D11); `member_count` is the number of ACTIVE member rows the carry read from that room (filled in STEP 3) | **4** entries (one per legacy room), each with `member_count: 1` |
| `members_carried` | `[{instance_id, member_name, from_room}]` — every member carried into the global room, with the **legacy→new name mapping** | **1** — instance `7270db94-576a-4145-a9db-ff6234da02e3` (room `8fc2b4d5-…`, the 23:07Z room); the other three owners are `completed` ⇒ terminal |
| `members_skipped` | `[{instance_id, reason}]` — the reason is **one of two distinct strings**: `"missing-instance-row"` or `"terminal-instance"` (never one collapsed string) | **3** — `949800f0-…`, `683cef99-…`, `610c0c95-…`, each with `reason: "terminal-instance"` |
| `non_ari_members_left` | `[{instance_id, room_id}]` — non-Ari members left behind in a retired room | `[]` |
| `rooms_already_closed` | `[{room_id, tree_root_id, member_count}]` — legacy rooms that were **already closed before this run** (enumerated, not silently skipped) | `[]` |
| `unidentified_members_left` | `[{instance_id, room_id}]` — members whose `agent_id IS NULL` (**unidentified**, NOT "non-Ari") | `[]` |
| `carry_failures` | `[{instance_id, reason}]` — members whose per-member step faulted (isolated, disclosed, never fatal to the reconcile) | `[]` |
| `membership_agent_id_mismatch` | `[{instance_id, room_id, membership_agent_id, instance_agent_id}]` — **W1**: the membership row claims `agent_id == 'ari'` but the **INSTANCE** row says otherwise (the legacy materializer hard-coded `owner_agent_id="ari"` on the owner row) ⇒ **NOT carried**, and disclosed under its OWN reason (it is neither "non-Ari" nor "unidentified") | `[]` |
| `duplicate_system_rooms_retired` | `[{room_id, tree_root_id, canonical_room_id, member_count}]` — **W10**: the NON-CANONICAL duplicate global rooms retired by this run (the canonical winner is deterministic: earliest `created_at`, then lowest `room_id`) | `[]` |
| `no_op` | `bool` — **C3**: `True` when this run retired nothing, carried nothing, and had no carry failures. It is a statement about **this run**, NOT about the database's shape: a retired legacy row keeps `tree_root_id != sentinel` until the P-close purge, so the enumeration is never empty on live — the flag would otherwise be permanently `False` and every Ari spawn would re-persist a disclosure (the D-XR-18 failure) and re-fire the DDL re-attempt. | `False` on a substantive run, `True` on a steady-state run |

**The lists are LISTS, not counts (D11).** Every room-scoped list holds **one entry per room** — the operator reads *which* room was retired and *how many* members it held, not a total that cannot be attributed. A count would hide the very fact the operator needs after a partial fault (rooms 1..k retired, room k+1 faulted).

**Disclosure hygiene (constraint 3):** the dict carries **ids, names and reasons only** — never a legacy room's title or message content.

### T3.4b — the disclosure is DURABLE (D-XR-18)

**Why log-only is not enough (the review's A-9/A-10):** a crash between the carry and the return loses a log-only disclosure, and run 2's empty `members_carried` **actively hides** run 1's carry — the operator sees "nothing happened" over a run that moved members.

**The contract (fixed; the persistence target is the implementer's choice inside the declared footprint):**

1. the disclosure is **written to a durable store** — the primary target is the **calling instance's `instance_metadata`** (a JSONB column already used for `working_tags`); a room audit row or a shared KV entry are equally acceptable **within the declared footprint**, and the implementer **declares the choice in the phase report**;
2. the write happens **inside** the reconcile (T3.2 step 5), i.e. **before** the function returns — a crash between the carry and the return still leaves the record;
3. a run that finds **nothing to do** writes **NOTHING AT ALL** — the persist helper returns EARLY on `no_op` ⇒ **the LAST SUBSTANTIVE DISCLOSURE IS LEFT INTACT** (run 2 can never erase run 1's carry). ⚠️ **S3 — the earlier wording was self-contradictory**: it said the run "writes `no_op: true`" while the implementation returns before writing anything. The implementation is the contract: **the no-op run writes nothing**, and the flag is carried in the RETURNED dict only. (The same rule applies to the mid-run persist after STEP 1 (W5): it writes ONLY when this run actually retired something — otherwise an empty disclosure would overwrite the last substantive one.)
4. the stored value carries the **same key names** as the returned dict (no second vocabulary);
5. **Disclosure hygiene still applies to the stored value** — ids, names and reasons only.

```python
async def _persist_reconcile_disclosure(
    manager: Any,
    instance_id: str,
    disclosure: dict,
) -> None:
    # D-XR-18 — persist the reconcile's disclosure.
    # A no-op run writes NOTHING (the early return below) and leaves the
    # LAST SUBSTANTIVE disclosure intact, so run 2 can never hide run 1's
    # carry (S3 - the earlier wording said it "writes no_op: true", which
    # this code does not do). The payload carries ids, names and reasons
    # only (constraint 3).
    if disclosure.get("no_op"):
        return
    try:
        await _asyncio.to_thread(
            _write_reconcile_disclosure_sync, manager, instance_id, disclosure
        )
    except Exception as exc:  # noqa: BLE001 — never abort the reconcile
        logger.warning(
            "ari-room reconcile disclosure persist failed reason=%s instance=%s",
            type(exc).__name__,
            instance_id,
        )
```

**What the implementer must verify at the code (and state in the phase report):** the exact write path for the chosen target — for the `instance_metadata` target, the instance repository's metadata write helper and its key name.

### T3.5 — the working-tags statement (nothing room-scoped to lose)

`working_tags` are **INSTANCE-GLOBAL** — stored in `instances.instance_metadata["working_tags"]` (`daemon/repositories/room/service.py:451-501`, written audited via `set_member_working_tags`) and read per-roster from the instance row (`repository.py:774`). A carried member's tags therefore survive with **zero action**, because the tags follow the *instance*, not the membership row.

**There is NO pins column on `ChatRoomMember`** (verified model `models.py:277-368`) ⇒ there is nothing room-scoped to carry and nothing to lose. This is the answer to the commission's "no lost tag metadata without disclosure": **nothing room-scoped exists.** The disclosure still lists every carried member's new name so the mapping is auditable.

### T3.6 — the SEVEN proofs this phase must produce

⚠️ **E11 / E12 — this phase OWNS the test files its proofs live in.** The reconcile proofs (items 1–6) are added to **`tests/unit/repositories/test_room_system_room_global.py`**, which this phase **CREATES** (Phase 5 EXTENDS it). The four C2 per-site notice proofs (item 7) are added to **`tests/unit/services/test_room_delivery.py`**, whose existing pins stay unmodified (Phase 5's row on it is ADD-only). **G5.2 collects the four `test_tagged_terminal_notice_at_*` names from `tests/unit/services/test_room_delivery.py`** — the named host file — and the count stays **4**.

1. **The ordering proof** — the retire precedes the global room's creation. Asserted by a test that instruments the order (the retire is recorded before the create) — not by reading the code. **For N rooms, the instrumented order must show ALL N retires before the create** (D11) — a single retire before the create proves nothing when N = 4.
2. **The idempotency proof** — running the reconcile twice: the second run retires nothing, carries nothing, and mutates no row. Asserted by a before/after row snapshot of `chatrooms` and `chatroom_members`.
3. **The N-scale proof (D11)** — a fixture with **three** legacy rooms (three distinct tree roots, three ACTIVE rows) ⇒ all three retired, the global room created once, the live members of all three carried, and the disclosure carrying **three** `rooms_retired` entries — each with its own `{room_id, tree_root_id, member_count}`.
4. **The between-rooms recovery proof (D11)** — a fault injected while carrying room **2 of 3** ⇒ the re-run carries the remaining members **without losing** room 1's and room 3's already-carried members, and the second run's disclosure still lists every room. **W5's extension: the ROOM-level attribution survives the re-run** — the failed room's id is still named in the second run's `carry_failures` (the attribution is per-room, not per-member).
5. **W1's proof — "legacy owner row stamped 'ari' on a non-Ari root is NOT carried".** The fixture's legacy room has an owner membership row whose `agent_id` is `'ari'` (the legacy materializer hard-coded it) while the **instance** row's `agent_id` is `'developer'` ⇒ the member is **NOT carried**, and it is disclosed under `membership_agent_id_mismatch` (its OWN reason — not `non_ari_members_left`, not `members_skipped`).
6. **W10's proof — the non-canonical duplicate is retired.** Two sentinel-scoped ACTIVE `ari_room` rows ⇒ the reconcile keeps the **canonical** one (earliest `created_at`, then lowest `room_id`) and retires the other into `duplicate_system_rooms_retired` ⇒ the guarded index can then land.
7. **C2's proof — the TAGGED-TERMINAL notice (per site).** Under sentinel ownership, a tagged terminal member's proposal must reach the **target member's own tree root** at EVERY ONE of the four live sites: the tagged terminal lane (`room_delivery.py:498-503`), the CAS-miss re-route (`:733-741`), the addressed terminal lane (`:909`) and the boot pass (`:1435-1442`). The proof is asserted **PER SITE** — one assertion per site, not one for the family — and each asserts that the notice was **injected / enqueued / evented** (never a silent fall-through) and that the sentinel is **never** the target. ⚠️ **E12 — the HOST FILE is `tests/unit/services/test_room_delivery.py`** (Phase 3 OWNS the four additions; the existing pins stay unmodified).

   **The four named proofs (B9 — one per site, so G5.2's count is satisfiable):**
   - `test_tagged_terminal_notice_at_tagged_lane` — `room_delivery.py:498-503`
   - `test_tagged_terminal_notice_at_cas_miss_reroute` — `room_delivery.py:733-741`
   - `test_tagged_terminal_notice_at_addressed_terminal` — `room_delivery.py:909`
   - `test_tagged_terminal_notice_at_boot_pass` — `room_delivery.py:1435-1442`
   Shared prefix: `test_tagged_terminal_notice_at_` ⇒ `grep -c 'test_tagged_terminal_notice_at_' … ⇒ expect 4`.

⚠️ **R9-3(a) — the `:243` re-scope (OWNING PHASE: Phase 3 — this is proof 8, but it is NOT one of the SEVEN reconcile proofs above and does not change that count).** `tests/unit/tools/test_instance_auto_join.py:243` (`test_reclaim_terminal_member`) seeds a **legacy per-tree** `ari_room` room, joins `dead-1` (terminal) and `live-1` (live) to it, spawns a new child and asserts that the join **reclaimed** `dead-1` from that room (`repo.get_member(rid, "dead-1")` is None or non-`active`).

**Why the base assertion cannot hold on the final tree:** this phase's reconcile **retires** the seeded legacy room and **carries** the live Aris to the global room, but `retire_system_room` touches **only** `chatrooms.state/closed_at/updated_at` — it does **not** touch `chatroom_members` — and a **skipped** member (a terminal one) is **never LEFT** and never carried ⇒ `repo.get_member(rid, "dead-1")` still returns an **ACTIVE** membership row ⇒ the base assertion is **RED** on a correct Phase-3 tree. (The reclaim itself now runs against the **global** room — the room the new child actually joins — not against the retired legacy room.)

**The re-scoped expectation (what this phase owns):** the reclaim proof is re-pointed at the **GLOBAL room** — `dead-1` (terminal) is **reclaimed from the room the child joins** (the global room: no ACTIVE membership, or a non-`active` one), `live-1`'s ACTIVE membership is **carried into the global room** and stays ACTIVE there, and the retired legacy room keeps its **stale** rows — which are **invisible** because of the room-state filter (T3.7, AC3.15) and are **not** evidence of a failed reclaim. ⇒ `:243` is therefore **NOT** green-unmodified, and it is **carved out** of the inherited-green list in this phase's §5 (below), in Phase 5's §5 and in Phase 5's AC5.10.

### T3.7 — the legacy-view state filtering (D6 / D-XR-17)

**Why (the double block):** `list_member_rooms` filters **membership** state only (`repository.py:811-838`) and the block builder calls it with `active_only=True` (`joined_room_context.py:829`) ⇒ after the carry, a member renders **two** blocks — the closed legacy room (stale roster, its own digest, its own unread count) plus the global room — for up to 14 days, against a shared `ROOM_BLOCK_MAX_CHARS = 4000` budget.

**Why the rows stay ACTIVE (the trade-off, stated):** marking the legacy rows `left` would remove the double block but would **also strip the carried member's legacy-room read access** — the read predicate grants access to **ACTIVE** members only (`repository.py:884-887`) ⇒ Q-XR-5's 14-day readable history would be lost. The ruling (D6): **keep the rows attached; filter the VIEW.**

**T3.7a — the repository query (`daemon/repositories/room/repository.py:811-838`).**

```python
    def list_member_rooms(
        self,
        instance_id: str,
        *,
        active_only: bool = True,
        include_closed_rooms: bool = False,
    ) -> list[dict[str, Any]]:
        """Every room this instance has a membership row in (P5).

        The INVERSE of :meth:`list_members` — the digest builder needs
        "which rooms am I in?" (the instance's own rooms), while the
        roster read needs "who is in this room?". The lookup is by the
        ``idx_chatroom_members_instance_id`` index.

        NOT behind the read predicate: the subject of the query IS the
        caller (their own membership rows), so there is nothing to
        authorize — the row set is the caller's own. The returned rows
        carry the membership state so the caller can filter LEFT rows
        (``active_only=False`` returns them).

        SYSTEM-LEVEL COMMISSION #2 (leader ruling D6 / D-XR-17): the
        ROOM-state filter. A RETIRED (closed) legacy room must never
        surface in a live view — the joined-room block, the rosters,
        the digests. The membership rows stay ACTIVE (the former
        members keep their 14-day readable history, Q-XR-5), so the
        filter lives on the ROOM's state, not on the membership's.
        ``include_closed_rooms=True`` restores the pre-lane behaviour;
        the only production caller passes the default.
        """
        stmt = (
            select(ChatRoomMember, ChatRoom)
            .join(ChatRoom, ChatRoom.room_id == ChatRoomMember.room_id)
            .where(ChatRoomMember.instance_id == instance_id)
        )
        if active_only:
            stmt = stmt.where(
                ChatRoomMember.state == RoomMemberState.ACTIVE.value
            )
        if not include_closed_rooms:
            # SYSTEM-LEVEL COMMISSION #2 (R-W6): the room-state filter
            # is SCOPED to the SYSTEM rooms — a RETIRED (closed) legacy
            # SYSTEM room must never surface in a live view. A NORMAL
            # closed room keeps TODAY's behaviour (it stays VISIBLE):
            # the filter changes NOTHING for it (KEEP "nothing else
            # changes").
            stmt = stmt.where(
                or_(
                    ChatRoom.system_kind.is_(None),
                    ChatRoom.state == RoomState.ACTIVE.value,
                )
            )
        stmt = stmt.order_by(ChatRoomMember.joined_at)
        with Session(self._engine) as session:
            return [
                member_payload(member)
                for member, _room in session.exec(stmt).all()
            ]
```

**T3.7b — the service pass-through (`daemon/repositories/room/service.py:515-526`).** The service method gains the same keyword and forwards it:
⚠️ **The `or_` import (R-W6):** `daemon/repositories/room/repository.py:78` imports
`from sqlalchemy import bindparam, text as sql_text` — **`or_` is NOT imported** at
base (`0f63e145d`). The implementer ADDS it to that import line
(`from sqlalchemy import bindparam, or_, text as sql_text`) — one word, one line.


```python
    async def list_member_rooms(
        self,
        instance_id: str,
        *,
        active_only: bool = True,
        include_closed_rooms: bool = False,
    ) -> list[dict[str, Any]]:
        """Every room this instance holds a membership row in (P5).

        The digest builder's "which rooms am I in?" lookup — the
        INVERSE of the roster read. The subject of the query is the
        caller themself, so no read predicate applies.

        SYSTEM-LEVEL COMMISSION #2 (D6): closed rooms are excluded by
        default — a retired legacy room never surfaces in a live view.
        """
        return await asyncio.to_thread(
            self._repo.list_member_rooms,
            instance_id,
            active_only=active_only,
            include_closed_rooms=include_closed_rooms,
        )
```

**T3.7c — the block builder's belt (`daemon/services/joined_room_context.py:829-845`).** The membership query is already filtered by T3.7a; the belt makes the skip **explicit at the render site** (a room that was closed between the query and the render is skipped, not rendered as an empty block):

```python
        for membership in memberships:
            room_id = membership.get("room_id")
            own_name = str(membership.get("member_name") or "")
            try:
                room = await room_service.get_room(room_id)
                if room is None:
                    # Purged rooms are NONEXISTENT (R2) — skip silently.
                    continue
                room_system_kind = room.get("system_kind")
                if (
                    room_system_kind is not None
                    and str(room.get("state") or "") != "active"
                ):
                    # SYSTEM-LEVEL COMMISSION #2 (D6 / D-XR-17 / R-W6):
                    # a RETIRED legacy SYSTEM room never surfaces in a
                    # live view (the block, the roster, the digest). The
                    # membership rows stay ACTIVE (history, Q-XR-5); the
                    # VIEW is filtered. ⚠️ R-W6: the filter is SCOPED to
                    # the SYSTEM rooms — a NORMAL closed room keeps
                    # TODAY's behaviour (it is still rendered).
                    continue
```

**What this changes for the operator:** the roster of a legacy room (read explicitly by room id) is unchanged; only the **live views** (the joined-room block, its roster line, its digest) stop surfacing retired rooms. **DISCLOSED** (D6).

### T3.8 — the terminal-member notice target (D4 / D-XR-16) — **FOUR** live sites

**Path:** `daemon/services/room_delivery.py`.

⚠️ **C2 — THE NOTICE RE-POINT COVERS **FOUR** LIVE SITES, NOT ONE.** The plan
re-pointed only the addressed lane (`:909`). The source has **three** further
owner-targeting sites that would keep pointing at the sentinel and would leave
the notice **DEAD** (no injection, no enqueue, no event — `_route_proposal_to_parent`
reads `parent_status=None` and falls through):

| # | Site | The current text | Which lane |
|---|---|---|---|
| 1 | `room_delivery.py:498-503` | `parent_iid=room["owner_instance_id"]` | the **tagged** terminal lane |
| 2 | `room_delivery.py:733-741` | `parent_iid = (room or {}).get("owner_instance_id") or ""` | the **CAS-miss re-route** |
| 3 | `room_delivery.py:909` | `parent_iid = room["owner_instance_id"]` | the **addressed** terminal lane |
| 4 | `room_delivery.py:1435-1442` | `parent_iid=room["owner_instance_id"]` | the **boot** pass |

⇒ **D-XR-16 is widened to FOUR sites** (recorded as an amendment in
`decisions.md`), and **Phase 3's test obligation is PER-SITE** — one proof per
site, not one proof for the family.

**The dead path (precisely):** `parent_iid = room["owner_instance_id"]` ⇒ under
sentinel ownership that is the sentinel ⇒ `get_instance_status(sentinel)` finds
**no** `Instance` row ⇒ `parent_status` is `None` ⇒ the notice is **never
routed** ⇒ every tree's terminal-member proposals become undeliverable
simultaneously.

**T3.8a — the resolver (new private method on `RoomDeliveryService`):**

```python
    async def _notice_target_instance_id(
        self,
        room: dict[str, Any],
        member_instance_id: str,
    ) -> str | None:
        # SYSTEM-LEVEL COMMISSION #2 (leader ruling D4 / D-XR-16): the
        # target of the terminal-member notice.
        #
        # In a SYSTEM room the target is the TARGET MEMBER'S OWN TREE
        # ROOT — today the room owner IS the tree root, so this restores
        # the per-tree semantics exactly. Under sentinel ownership
        # room["owner_instance_id"] is the sentinel, which has no
        # Instance row => get_instance_status(sentinel) is None => the
        # notice is NEVER routed. The sentinel path is unreachable as an
        # authority: get_tree_root_id returns None for it.
        #
        # ⚠️ W4 — the SYSTEM-ROOM test is the ONE helper
        # (is_global_system_room, Phase 1's T1.10a), NOT a re-spelled
        # two-conjunct predicate: the earlier spelling dropped the
        # `owner_instance_id` conjunct, which would have matched a
        # LEGACY per-tree ari_room row too.
        #
        # Normal rooms keep the owner target verbatim.
        if is_global_system_room(room):
            from daemon.repositories.instance.repository import (
                SQLModelInstanceRepository,
            )

            repo = SQLModelInstanceRepository(engine=self._room._repo._engine)
            return await asyncio.to_thread(
                repo.get_tree_root_id, member_instance_id
            )
        return room.get("owner_instance_id")
```

⚠️ **The import (N1 — revision 5):** `is_global_system_room` is used in this module, so the implementer ADDS it to the **EXISTING** module-level `from daemon.repositories.room.models import (...)` block (`daemon/services/room_delivery.py:49-53`) — **one name, one import**, no new import statement. **No cycle:** `daemon.repositories.room.models` imports only `daemon.repositories.infra.types` and `sqlmodel` (`models.py:60-72`) ⇒ no cycle (the same check as `phase1-plan.md:215`).

**T3.8b — the FOUR call sites.** Each of the four sites replaces its
`parent_iid = ...owner_instance_id...` assignment with the resolver call:

```python
            # site 1 — the TAGGED terminal lane (room_delivery.py:498-503)
            parent_iid = await self._notice_target_instance_id(
                room, member["instance_id"]
            )

            # site 2 — the CAS-miss re-route (room_delivery.py:733-741)
            #   ⚠️ the `or ""` NORMALIZES THE RESULT TO BASE'S TYPE:
            #   base reads `(room or {}).get("owner_instance_id") or ""`
            #   ⇒ a `str` (empty-string fallback); the resolver returns
            #   `str | None` ⇒ without the coercion a room-less re-route
            #   would hand `None` into `_terminal_outcome(parent_iid=…)`
            #   — a TYPE DRIFT against the base.
            parent_iid = (await self._notice_target_instance_id(
                room or {}, member_iid
            )) or ""

            # site 3 — the ADDRESSED terminal lane (room_delivery.py:909)
            parent_iid = await self._notice_target_instance_id(
                room, member_iid
            )

            # site 4 — the BOOT pass (room_delivery.py:1435-1442)
            parent_iid = await self._notice_target_instance_id(
                room, member["instance_id"]
            )
```

⚠️ **Site 2's `room or {}` (and its TYPE):** the resolver's helper treats a missing
`system_kind` as "not the global room" ⇒ an empty dict falls through to
`room.get("owner_instance_id")` ⇒ `None` ⇒ the site's existing
`(room or {}).get("owner_instance_id") or ""` behaviour (an empty target, no
route) is preserved for a room-less re-route. ⚠️ **The result is NORMALIZED TO
BASE'S TYPE at the call site** (`(await self._notice_target_instance_id(…)) or ""`):
base's expression yields a **`str`** (the empty-string fallback), while the
resolver yields **`str | None`** ⇒ the coercion keeps the site on base's type
exactly — a `None` must never reach `_terminal_outcome(parent_iid=…)`.

⚠️ **The local in scope at `:909` is `member_iid` (N11 — revision 5), NOT
`member_instance_id`.** `member_iid = member["instance_id"]` is bound at
`room_delivery.py:884`, inside the same lane that reaches `:909`. The site-3
call therefore passes **`member_iid`**; a snippet using `member_instance_id` is
**unbuildable** (a `NameError` at runtime) — that defect is corrected here, and
the ledger's **XR-C-76** block is re-copied to match. (The resolver's own
**parameter** is still named `member_instance_id` — that is the resolver's
signature, not the caller's local.) The `None` guard is required: an
unresolvable tree root ⇒ `parent_status` is `None` ⇒ the terminal branch's
"parent terminal → one-hop durable pending: do nothing" path (`:1163-1166`)
applies ⇒ the proposal row stays durable and unrouted (fail-closed, no
recursion, no revive).

⚠️ **`room.get("system_kind")`** — the room payload gains `system_kind` in
Phase 2's T2.11 (`room_payload`, `repository.py:367-379`).


## 4. Verification steps

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room

# G3.1 — the reconcile exists with the four disclosure lists
grep -n 'async def _reconcile_legacy_per_tree_ari_rooms' daemon/services/joined_room_context.py
grep -n '"rooms_retired"\|"members_carried"\|"members_skipped"\|"non_ari_members_left"' daemon/services/joined_room_context.py

# G3.2 — the reconcile runs FIRST inside the PATH-1 lock, before the lookup,
#        AND it is called with ALL THREE arguments.
#        ⚠️ The manager and the instance id are REQUIRED by the durable-disclosure
#        contract (D-XR-18): the disclosure is persisted against the calling
#        instance. The earlier one-argument grep would have passed an unbindable
#        call and failed the correct one (AMD-XR-26 / defect 2).
#        ⚠️ C4 — the LOOKUP probe is re-pointed: after the PATH-1 rewrite the
#        scope-keyed lookup lives INSIDE the shared helper, so the old probe
#        ('find_active_system_room_by_kind' searched from the lock) raised
#        ValueError on a correct tree. The AUTHORITATIVE probe is the helper
#        CALL '_ensure_global_system_room('.
python3 - <<'PY'
import re
src = open('daemon/services/joined_room_context.py').read()
lock_at = src.index('async with lock:', src.index('PATH 1'))
rec_at  = src.index('_reconcile_legacy_per_tree_ari_rooms(', lock_at)
look_at = src.index('_ensure_global_system_room(', lock_at)
print("RECONCILE INSIDE LOCK AND BEFORE LOOKUP:", lock_at < rec_at < look_at)
m = re.search(
    r'_reconcile_legacy_per_tree_ari_rooms\(\s*room_service\s*,\s*manager\s*,\s*instance_id\s*\)',
    src[lock_at:],
)
print("RECONCILE CALLED WITH ALL THREE ARGUMENTS:", m is not None)
PY

# G3.3 — the retire precedes the global-room create inside the reconcile
python3 - <<'PY'
src = open('daemon/services/joined_room_context.py').read()
f = src.index('async def _reconcile_legacy_per_tree_ari_rooms')
seg = src[f:src.index('\nasync def ', f+10)] if '\nasync def ' in src[f+10:] else src[f:]
print("RETIRE BEFORE ENSURE:", seg.index('retire_system_room') < seg.index('_ensure_global_system_room'))
PY

# G3.4 — the reconcile never appears on an agent-facing surface
grep -rn '_reconcile_legacy_per_tree_ari_rooms\|list_active_member_rows\|retire_system_room' daemon/tools/ daemon/routers/   # expect EMPTY

# G3.5 — the working-tags claim: there is NO pins column on ChatRoomMember
grep -n 'pins' daemon/repositories/room/models.py   # expect EMPTY

# G3.6 — the phase's own tests
#   ⚠️ E11 — the file is PHASE-3-OWNED (this phase CREATES it; Phase 5 extends
#   it), so the run is satisfiable AT THE PHASE-3 BOUNDARY (the old arrangement
#   — Phase 5 creating the file — made pytest exit 4 here: no tests collected).
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k reconcile

# G3.7 — the carry runs UNDER the global room's PER-ROOM LOCK (D3)
#   ⚠️ C4 — the old probe searched from the FUNCTION HEADER, so the first hit
#   for 'get_room_lock(global_id)' was the DOCSTRING's mention of it => the
#   ordering check compared a docstring position against a code position and
#   printed False on a CORRECT tree. The probe now searches from the FIRST
#   CODE STATEMENT (past the docstring).
python3 - <<'PY'
src = open('daemon/services/joined_room_context.py').read()
f = src.index('async def _reconcile_legacy_per_tree_ari_rooms')
seg = src[f:src.index('\nasync def ', f+10)] if '\nasync def ' in src[f+10:] else src[f:]
doc_end = seg.find('"""', seg.find('"""') + 3)
code = seg[doc_end + 3:]
lock_at = code.index('get_room_lock(global_id)')
async_with_at = code.index('async with room_lock')
join_at = code.index('_join_member_sync')
print("CARRY UNDER THE PER-ROOM LOCK:", lock_at < async_with_at < join_at)
print("NO SERVICE join_room IN THE RECONCILE:", 'room_service.join_room(' not in code)
PY

# G3.8 — NO synchronous repository call inside the async reconcile (D3 / A-10 / C5)
#   ⚠️ C4 — the old regex probe could NOT see the SYNC DB call that the
#   re-attempt helper makes (it lives in ANOTHER function) and its second
#   print was a tautology. The AUTHORITATIVE check is an AST walk over
#   EVERY sync repository call in BOTH the reconcile and the re-attempt
#   helper, and it asserts each one is inside an asyncio.to_thread(...)
#   (C5).
python3 - <<'PY'
import ast
src = open('daemon/services/joined_room_context.py').read()
tree = ast.parse(src)

#   ⚠️ REVISION 5 (N2) — the detector is WIDENED and its "wrapped" rule is CORRECTED.
#   (a) the CANDIDATE set is no longer "a call on a base named repo or manager":
#       it is ANY ast.Attribute call whose attribute is in the REPO VERB SET,
#       PLUS any call whose dotted chain touches repo / _repo / manager, PLUS
#       the BARE calls inspect( and session.execute(, PLUS the lane's OWN
#       sync DB helpers reached by bare name.
#   (b) ONLY the DIRECT arguments of a to_thread call count as WRAPPED. An
#       eagerly-evaluated `asyncio.to_thread(repo.foo())` evaluates
#       `repo.foo()` ON THE EVENT LOOP before the thread starts ⇒ it is NOT
#       wrapped and MUST be flagged. (The old detector added every DESCENDANT
#       of the to_thread call to the wrapped set, so that shape passed
#       silently.)
REPO_BASES = {'repo', '_repo', 'manager'}
REPO_VERBS = {
    'exec', 'executescript', 'execute', 'scalar', 'scalar_one',
    'scalar_one_or_none', 'get_indexes', 'get_table_names', 'get_columns',
    'get_foreign_keys', 'run', 'commit', 'rollback', 'flush', 'refresh',
    'inspect',
}
BARE_CALLS = {'inspect', 'create_engine'}
#   The lane's OWN sync DB helpers (reached by BARE name) are candidates too:
#   the reviewed defect was exactly such a call
#   (`_system_room_index_present(room_service._repo._engine)`) running
#   unwrapped on the event loop.
LANE_SYNC_HELPERS = {'_system_room_index_present'}

def chain_names(node):
    """Every Name/attr in a dotted chain (self._repo.list_x -> self,_repo,list_x)."""
    out = set()
    while isinstance(node, ast.Attribute):
        out.add(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        out.add(node.id)
    return out

def to_thread_wrapped(fn):
    """The nodes a to_thread call DEFERS to the thread.

    ONLY the DIRECT arguments count, and a Call argument does NOT: in
    `asyncio.to_thread(repo.foo())` the inner call is evaluated on the
    event loop BEFORE the thread starts, so it is not wrapped."""
    out = set()
    for outer in ast.walk(fn):
        if isinstance(outer, ast.Call) and getattr(outer.func, 'attr', None) == 'to_thread':
            for arg in list(outer.args) + [k.value for k in outer.keywords]:
                if not isinstance(arg, ast.Call):
                    out.add(id(arg))
    return out

def sync_db_calls(fn):
    wrapped = to_thread_wrapped(fn)
    bad = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        candidate = False
        if isinstance(f, ast.Attribute):
            names = chain_names(f)
            if f.attr in REPO_VERBS or (names & REPO_BASES):
                candidate = True
            if f.attr in ('exec', 'execute') and 'session' in names:
                candidate = True
        elif isinstance(f, ast.Name) and (
            f.id in BARE_CALLS or f.id in LANE_SYNC_HELPERS
        ):
            candidate = True
        if candidate and id(node) not in wrapped:
            bad.append(ast.unparse(node))
    return bad

targets = ['_reconcile_legacy_per_tree_ari_rooms', '_reattempt_system_room_index']
all_bad = []
for name in targets:
    fn = next((n for n in ast.walk(tree)
                if isinstance(n, ast.AsyncFunctionDef) and n.name == name), None)
    assert fn is not None, 'MISSING FUNCTION: ' + name
    bad = sync_db_calls(fn)
    print(name, 'SYNC DB CALLS NOT WRAPPED:', bad)
    all_bad.extend(bad)
print('NO DIRECT SYNC DB CALL IN EITHER FUNCTION:', not all_bad)
PY

# G3.9 — the disclosure is DURABLE and EXTENDED
grep -c '"rooms_already_closed"\|"unidentified_members_left"\|"membership_agent_id_mismatch"\|"duplicate_system_rooms_retired"\|"carry_failures"\|"no_op"' daemon/services/joined_room_context.py   # expect >= 6
grep -c "_persist_reconcile_disclosure" daemon/services/joined_room_context.py   # expect >= 3 (def + call + call)
grep -c "missing-instance-row" daemon/services/joined_room_context.py   # expect >= 1
grep -c "terminal-instance" daemon/services/joined_room_context.py      # expect >= 1
grep -c "terminal-or-missing-instance-row" daemon/services/joined_room_context.py   # expect 0 — the two reasons are DISTINCT

# G3.11 — the N-GENERAL reconcile (D11): N legacy rooms, ALL retired before
#   the ensure, ONE global lock, and a fault BETWEEN rooms is recoverable.
#   ⚠️ C4 — same docstring defect as G3.7: the probe searched from the
#   FUNCTION HEADER, so the first hit for 'repo.list_system_rooms_by_kind'
#   was the DOCSTRING's mention of it => False on a correct tree. The probe
#   now searches from the FIRST CODE STATEMENT.
python3 - <<'PY'
import re
src = open('daemon/services/joined_room_context.py').read()
f = src.index('async def _reconcile_legacy_per_tree_ari_rooms')
seg = src[f:src.index('\nasync def ', f+10)] if '\nasync def ' in src[f+10:] else src[f:]
doc_end = seg.find('"""', seg.find('"""') + 3)
code = seg[doc_end + 3:]
print("ENUMERATES AT RECONCILE TIME:", 'repo.list_system_rooms_by_kind' in code)
retire_at = code.index('repo.retire_system_room')
ensure_at = code.index('_ensure_global_system_room')
print("ALL RETIRES BEFORE THE ENSURE:", retire_at < ensure_at)
print("RETIRE IS INSIDE A LOOP:", 'for room in legacy:' in code[:retire_at])
print("PER-ROOM MEMBER COUNT:", '"member_count"' in code and 'entry["member_count"] = len(members)' in code)
print("IDEMPOTENT ALREADY-CARRIED SKIP:", 'if member_iid in already:' in code)
print("C3 - NO_OP IS ABOUT THIS RUN:", 'not disclosure["rooms_retired"]' in code)
print("W10 - CANONICAL DUPLICATE WINNER:", 'canonical_scoped_id' in code)
PY
#   ⚠️ E11 — the file is PHASE-3-OWNED (created by this phase).
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k "reconcile and (multiple_rooms or n_general)"

# G3.12 — the disclosure lists are LISTS of per-room entries (D11), never counts
grep -c '"rooms_retired"' daemon/services/joined_room_context.py            # expect >= 1
grep -c '"member_count"' daemon/services/joined_room_context.py             # expect >= 2 (retired + already_closed entries)
grep -c 'entry\["member_count"\] = len(members)' daemon/services/joined_room_context.py   # expect 1
grep -c '"from_room"' daemon/services/joined_room_context.py                # expect >= 1 (the legacy->new mapping)
grep -cF '"room_id": room_id' daemon/services/joined_room_context.py   # expect >= 3 (the per-room attributed disclosure entries — W5/W1)
#   ⚠️ C4 (a SECOND, previously-unflagged instance) — the old pattern was
#   'grep -c '"room_id": room\["room_id"\]'': in a GNU BRE the escaped
#   bracket does NOT match the literal '[' ⇒ the gate returned 0 on a
#   CORRECT tree. The `-F` (fixed-string) form is the AUTHORITATIVE one.
#   (The sibling 'entry["member_count"] = len(members)' pattern was
#   re-measured and returns 1 on the simulated tree ⇒ it stays as it is.)
grep -c '"membership_agent_id_mismatch"' daemon/services/joined_room_context.py   # expect >= 1 (W1 — its OWN skip reason)
grep -c '"duplicate_system_rooms_retired"' daemon/services/joined_room_context.py   # expect >= 1 (W10)

# G3.10 — the legacy-view state filter (D6) + the notice target (D4)
grep -c "include_closed_rooms" daemon/repositories/room/repository.py   # expect >= 1 (the room-state filter parameter)
grep -c "include_closed_rooms" daemon/repositories/room/service.py      # expect >= 1 (service pass-through of the parameter)
grep -c "ChatRoom.state == RoomState.ACTIVE.value" daemon/repositories/room/repository.py   # expect >= 1 (the room-state filter)
grep -c "_notice_target_instance_id" daemon/services/room_delivery.py   # expect >= 5 (def + FOUR call sites — C2)
grep -c "get_tree_root_id" daemon/services/room_delivery.py            # expect >= 1
grep -c "is_global_system_room" daemon/services/room_delivery.py       # expect >= 1 (the ONE helper — W4)
#   ⚠️ C9 — the CALL-SITE COUNT conjunct (WITHDRAWN from Phase 1's G1.9, where
#   it was FALSE at the Phase-1 boundary). This is PHASE 3's helper call site
#   (the notice target, T3.8a); Phase 2's four sites are asserted by G2.4 and
#   G2.12.
grep -c "is_global_system_room(" daemon/services/room_delivery.py       # expect >= 1 (the notice target — T3.8a)
grep -c "get_agent_ids_for" daemon/services/joined_room_context.py   # expect >= 1 (W1 — the INSTANCE row's agent_id)
grep -c "_system_room_index_present" daemon/services/joined_room_context.py   # expect >= 1 (C5 — the re-attempt gate)
```

---

## 5. Dependencies, rollback, test obligations

- **Depends on:** Phase 2 (the lock, the machinery APIs, `_ensure_global_system_room`).
- **Blocks:** Phase 5 (proof #9).
- **Rollback:** the reconcile is **one-way by design** (retire is forward-only; there is no un-retire). Reverting the code does NOT resurrect the legacy rooms' `active` state. **If the reconcile must be undone, the operator restores the legacy room rows from a database backup** — the legacy room's *membership* is preserved in the global room, so the functional loss is only the legacy room's `active` state. This one-way property is the same posture as `close_room` (forward-only, no reopen — `repository.py:606-668`).
- **Test obligations (this phase owns):**
  - the ordering proof (T3.6-1);
  - the idempotency proof (T3.6-2);
  - the disclosure shape: exactly four lists with the exact key names, and the right entries per the per-member rules;
  - a fixture with a **live** Ari, a **terminal** Ari, a **live non-Ari** and an **`agent_id IS NULL`** member in one legacy room ⇒ carried / skipped (terminal) / left / **unidentified** respectively, with the **distinct** reason strings;
  - the carry runs **under the global room's per-room lock** (asserted structurally) and **never** through the service `join_room`;
  - **no** synchronous repository call inside the async reconcile (asserted structurally);
  - a **per-member fault** (one member's join raises) is disclosed in `carry_failures` and the reconcile **continues**;
  - the disclosure is **persisted**, and a second no-op run **leaves the last substantive disclosure intact** (run 2 does not hide run 1's carry);
  - a **retired** legacy room never surfaces in the joined-room block (the view is filtered) while its membership row stays ACTIVE (the history survives);
  - in a system room, the terminal-member notice targets the **target member's own tree root** at **ALL FOUR** live sites (`room_delivery.py:498-503`, `:733-741`, `:909`, `:1435-1442`) — **one proof per site** (C2) — and the sentinel is never the target;
  - **W1's proof**: a legacy owner row stamped `'ari'` on a **non-Ari** root is NOT carried, and the mismatch is disclosed under its own reason;
  - **W5's proof**: a per-room read fault is attributed to that room in `carry_failures`, the loop continues, and the attribution survives a re-run; the mid-run persist never overwrites a substantive disclosure with an empty one;
  - **W10's proof**: a non-canonical duplicate global room is retired (the canonical winner is deterministic), which is what lets the guarded index land;
  - **C3's proof**: a steady-state run mutates nothing, creates no new retire/carry, and **leaves the last substantive disclosure intact**;
  - the legacy room ends `state='closed'` with `closed_at` set, is **not** deleted, and its member row survives;
  - a fault injected between the retire and the carry ⇒ the next run completes the carry (the recoverability property);
  - a **three-legacy-room** fixture ⇒ **all three** retired before the ensure, **all** live members carried, **three** disclosure entries with per-room `member_count` (the N-scale proof, D11);
  - a fault injected **between rooms** (room 2 of 3) ⇒ the re-run recovers without losing the already-carried members of rooms 1 and 3 (the between-rooms recovery proof, D11);
  - the reconcile's fault is non-fatal to PATH 1 (the join still happens).
- **Test obligations (inherited, must stay green unmodified):** `tests/unit/repositories/test_room_gc_repository.py:52`.
- ⚠️ **R9-3(a) — the reclaim pin `:243` is NOT in the inherited-green list (this phase OWNS its re-scope):** `tests/unit/tools/test_instance_auto_join.py:243` (`test_reclaim_terminal_member`) is **re-scoped to the GLOBAL room** by this phase (T3.6-8) — the base's legacy-room assertion cannot hold on the final tree (`retire` touches only `chatrooms.state/closed_at/updated_at`; a skipped member is never LEFT) ⇒ it is **not** claimed green-unmodified, here or anywhere else in the plan set.
- ⚠️ **`test_instance_auto_join.py:506` (`test_cap_held_after_reclaim_skip`) — green only COINCIDENTALLY, and it is NOT an "unchanged semantics" claim:** it stays green, but the cap it exercises now fires against the **GLOBAL** room (the room the child joins), not against the legacy per-tree room it seeded ⇒ its continued greenness is a **side effect of the room's move, not evidence that the reclaim/cap semantics are unchanged**. It may be cited as "still green"; it **must not** be cited as "unchanged behaviour", and it must not be used to close the R9-3(a) re-scope.
- **Phase-local risks (carried into the program risk table):** R-XR-1 (the create refused by the index — the reason this phase exists), R-XR-9 (members lost without disclosure — now bounded by the **durable** disclosure), R-XR-10 (the reconcile's per-spawn cost), R-XR-22 (retiring changes what a former member reads — **now filtered from the live views** while the history stays, D6), R-XR-36 (the reconcile is shaped for **one** legacy room ⇒ it retires one row, the global-room create still fails on the remaining conflicts, and the index never lands — **N-GENERAL is now mandatory**, D11: enumerate at reconcile time, retire ALL under the ONE lock, disclose per-room lists).

---

## 6. Acceptance criteria

| ID | Criterion |
|----|-----------|
| **AC3.1** | `_reconcile_legacy_per_tree_ari_rooms` exists in `daemon/services/joined_room_context.py` and is called as PATH-1 step 1, **inside** the global lock and **before** the lookup — **with all three arguments** `(room_service, manager, instance_id)`, matching the definition (the manager and the instance id are required by the durable disclosure). |
| **AC3.2** | The reconcile's returned dict carries the four original list names `rooms_retired`, `members_carried`, `members_skipped`, `non_ari_members_left` — **each a list** — **plus** the **six** extensions of AC3.13 (`rooms_already_closed`, `unidentified_members_left`, `carry_failures`, `no_op`, `membership_agent_id_mismatch`, `duplicate_system_rooms_retired`) — ⚠️ the earlier "the four extensions" wording was wrong: AC3.13 lists **six**. **Every room-scoped list holds one entry per room, never a count** (D11). |
| **AC3.3** | The retire of every ACTIVE legacy room happens **before** the global room is ensured (asserted by an instrumented ordering test, not by code reading). |
| **AC3.4** | The legacy enumeration covers legacy rooms in **ANY** state ⇒ a fault mid-carry is recoverable by a later run. |
| **AC3.5** | A carried member is ACTIVE, `agent_id == 'ari'`, and has a non-terminal instance row; every other member is skipped or left and **disclosed**. |
| **AC3.6** | The legacy room is retired (`state='closed'`, `closed_at` set), **not** deleted; its member row survives; its history stays readable by its former members. |
| **AC3.7** | **The second run MUTATES NOTHING and creates no new retire/carry (C3).** `no_op` is `True`; `rooms_retired`, `members_carried` and `carry_failures` are **empty**; `rooms_already_closed` MAY list the already-retired legacy rooms (the enumeration surface — AC3.19 needs them) but nothing is re-retired and nothing is re-carried. **The last substantive disclosure survives** (the persist helper returns early on `no_op`). ⚠️ **The old wording — "returns empty lists" — was FALSE on live** (a retired row keeps `tree_root_id != sentinel` until the P-close purge, so the enumeration is never empty) and is WITHDRAWN; this criterion and **AC3.19** are now reconciled: the enumeration stays ANY-state (the recovery surface) while the RETIRE is ACTIVE-only and `no_op` is about **this run**. |
| **AC3.8** | **Every** live legacy room (`f144b475-…`, `7cc17586-…`, `17091b88-…`, `8fc2b4d5-…` at 2026-12-03T23:45:15Z — **N = 4**, a moving target) ends retired (`state='closed'`, `closed_at` set) and **disclosed** (one `rooms_retired` entry each), and the database then holds **exactly one** ACTIVE `ari_room` row — the global room. The count is read **at reconcile time**, never from a pre-computed list (D11). |
| **AC3.9** | No working-tag or pin metadata is lost: the claim that tags are instance-global is asserted (no `pins` column exists), and every carried member's tags still resolve through `instances.instance_metadata`. |
| **AC3.10** | The reconcile's names never appear under `daemon/tools/` or `daemon/routers/` (no new auth surface). |
| **AC3.11** | The carry runs **under the global room's per-room lock** and reaches `join_room_in_session` through `_join_member_sync`; the service `join_room` is never called inside the reconcile (the non-reentrant wedge, D3). |
| **AC3.12** | **Every** repository call inside the async reconcile goes through `asyncio.to_thread`; no synchronous repository call appears in the function body. |
| **AC3.13** | The disclosure carries the four original list names (`rooms_retired`, `members_carried`, `members_skipped`, `non_ari_members_left`) **plus** `rooms_already_closed`, `unidentified_members_left`, `carry_failures`, `no_op`, **`membership_agent_id_mismatch`** (W1) and **`duplicate_system_rooms_retired`** (W10); the skip reasons are **distinct** (`missing-instance-row` / `terminal-instance`); every carried member carries its **legacy→new name mapping**; every `carry_failures` entry carries its **room_id** (W5). |
| **AC3.14** | The disclosure is **persisted** before the reconcile returns, and a later no-op run **does not** erase the last substantive disclosure (the durable-disclosure rule is asserted by a test, not by inspection). |
| **AC3.15** | A retired legacy room never surfaces in the joined-room block, its roster line or its digest (the room-state filter, D6) while its membership rows stay **ACTIVE** (the former members keep their 14-day readable history). |
| **AC3.16** | In a system room the terminal-member notice targets the **target member's own tree root**; the sentinel is never the target (no `Instance` row ⇒ no tree root ⇒ fail-closed). |
| **AC3.17** | A successful reconcile **re-attempts the guarded index creation** (D2 (v)); the attempt is fail-soft (it never aborts the reconcile). |
| **AC3.18** | **The reconcile is N-GENERAL (D11).** A fixture with **three** legacy rooms (three distinct tree roots, three ACTIVE rows) ⇒ **all three** are retired before the global room is ensured (**multiple retire steps under the ONE global lock**), the live members of **all three** are carried, and the disclosure carries **three** `rooms_retired` entries — each with its own `{room_id, tree_root_id, member_count}`. The reconcile does **not** stop after the first room and does **not** assume one tree root. |
| **AC3.19** | **A fault BETWEEN two rooms is recoverable (D11).** A fault injected while carrying room **2 of 3** ⇒ the re-run **does not lose** room 1's and room 3's already-carried members (the idempotent already-carried skip) **and** completes the remaining carry. **The enumeration stays ANY-state** (C3's reconciliation with AC3.7): a room retired by an earlier run is still enumerated so its not-yet-carried members are still carried — but it is **not re-retired** (the retire is ACTIVE-only). The second run's disclosure still lists every room. |
| **AC3.20** | **W1 — the carry's Ari test reads the INSTANCE row's `agent_id`** (via `get_agent_ids_for`, one batched query per room), never the membership row's: the legacy materializer hard-coded `owner_agent_id="ari"` on the owner row, so the membership row is NOT evidence. A legacy owner row stamped `'ari'` whose **instance** row is a non-Ari root is **NOT carried** and is disclosed under its OWN reason (`membership_agent_id_mismatch`). |
| **AC3.21** | **W5 — the per-room read is fault-isolated:** a fault in `list_active_member_rows` for one room is disclosed in `carry_failures` **with that room's id** and the loop continues with the next room; the mid-run persist (after STEP 1) writes only when the run actually retired something, so an empty disclosure never overwrites the last substantive one; and the attribution **survives a re-run** (the second run's disclosure still names the room that failed). |
| **AC3.22** | **W10 — a non-canonical DUPLICATE of the global room is retired.** With two sentinel-scoped ACTIVE `ari_room` rows (the lock-LRU eviction window during the index-absent window, or two daemons), the reconcile keeps the **canonical** winner (earliest `created_at`, then lowest `room_id`) and retires the other(s) into `duplicate_system_rooms_retired` — which is what lets the guarded index land. |
| **AC3.23** | **C2 — the notice target is re-pointed at ALL FOUR live sites** (`room_delivery.py:498-503` tagged terminal, `:733-741` CAS-miss re-route, `:909` addressed terminal, `:1435-1442` boot pass) ⇒ under sentinel ownership each of them reaches the target member's tree root instead of the sentinel; **one proof per site** — named `test_tagged_terminal_notice_at_tagged_lane`, `_at_cas_miss_reroute`, `_at_addressed_terminal`, `_at_boot_pass` (shared prefix `test_tagged_terminal_notice_at_`, G5.2 expects 4). ⚠️ **E12 — the HOST FILE is `tests/unit/services/test_room_delivery.py`** (Phase 3 owns the four additions; the existing pins stay unmodified). |

---

## 7. Gates

| ID | Gate | Passes when |
|----|------|--------------|
| **G3.1** | The reconcile + the four lists | G3.1 shows the function and all four key names |
| **G3.2** | The reconcile runs first, inside the lock | §4's G3.2 block prints `RECONCILE INSIDE LOCK AND BEFORE LOOKUP: True` and `RECONCILE CALLED WITH ALL THREE ARGUMENTS: True` (the LOOKUP probe is `_ensure_global_system_room(` — C4) |
| **G3.3** | The retire precedes the ensure | G3.3 prints `RETIRE BEFORE ENSURE: True` |
| **G3.4** | No agent-facing surface | G3.4's grep is **EMPTY** |
| **G3.5** | No pins column | G3.5's grep is **EMPTY** |
| **G3.6** | The phase's tests | the reconcile tests pass (ordering, idempotency, disclosure, recovery) — ⚠️ **E11: the file `tests/unit/repositories/test_room_system_room_global.py` is CREATED BY THIS PHASE** (Phase 5 extends it), so the run is satisfiable at the Phase-3 boundary |
| **G3.7** | The per-room lock | §4's G3.7 block prints `CARRY UNDER THE PER-ROOM LOCK: True` and `NO SERVICE join_room IN THE RECONCILE: True` (the probe searches from the first CODE STATEMENT — C4) |
| **G3.8** | The event-loop discipline | §4's G3.8 block's **AST** walk prints `NO DIRECT SYNC DB CALL IN EITHER FUNCTION: True` for BOTH the reconcile and the re-attempt helper (C4/C5) |
| **G3.9** | The durable, extended disclosure | §4's G3.9's greps pass (the extended keys incl. `membership_agent_id_mismatch` and `duplicate_system_rooms_retired`, the two distinct skip reasons, and **0** occurrences of the old collapsed reason) |
| **G3.10** | The view filter + the notice target | §4's G3.10's greps pass: the room-state filter is in the repository AND the service (**scoped to `system_kind IS NOT NULL` rooms — R-W6**), and the notice target resolves the tree root at **FOUR** call sites (C2: `>= 5` hits of `_notice_target_instance_id`); ⚠️ **C9 — the CALL-SITE COUNT conjunct lives here for Phase 3**: `grep -c "is_global_system_room(" daemon/services/room_delivery.py` ≥ **1** (the notice target, T3.8a) |
| **G3.11** | The N-GENERAL reconcile | §4's G3.11 block prints `ENUMERATES AT RECONCILE TIME: True`, `ALL RETIRES BEFORE THE ENSURE: True`, `RETIRE IS INSIDE A LOOP: True`, `IDEMPOTENT ALREADY-CARRIED SKIP: True`, `C3 - NO_OP IS ABOUT THIS RUN: True` and `W10 - CANONICAL DUPLICATE WINNER: True` (the probe searches from the first CODE STATEMENT — C4) |
| **G3.12** | The disclosure lists are lists | G3.12's greps pass: `member_count` is present on the per-room entries (retired **and** already-closed), the `entry["member_count"] = len(members)` fill is present, and the carried/skipped/left entries are per-member/per-room entries — **no count-only field anywhere** |
