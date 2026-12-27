"""Room membership mechanics — admission + the naming registry (P2).

Phase-2 of the agent group chat lane (design:
``.agents/shared/planning/group-chat/architecture-recommendation.md``
§2/§6/§9 — user-ratified 2026-11-15, the spec of record). This module
owns the THREE P2 membership primitives:

1. ``validate_room_join`` — THE pinned spawn-time admission predicate
   (architecture §2, verbatim shape): room exists ∧ ``state=active`` ∧
   the joiner's resolved tree root equals ``room.tree_root_id`` ∧
   ACTIVE membership rows (owner included) < ``ROOM_MAX_MEMBERS``
   (LEFT rows are free — excluded from the count) ∧ the tree's
   active-room budget is respected. EVERY failed conjunct raises its
   OWN typed error (all distinct, all fail-closed) — the spawn never
   proceeds on a refusal and no instance row is written.

2. The tier-4 per-room suffix registry: ``resolve_member_name`` picks
   the bare base name for the FIRST bearer and the smallest free
   ``-N`` suffix for colliders. Uniqueness is scoped PER-ROOM (never
   global), spans ALL membership rows (LEFT rows keep their names —
   roster history — and the ``UNIQUE(room_id, member_name)`` backstop
   spans them too), and is assigned INSIDE the caller's transaction
   (``build_member_row_in_session``) under the per-room lock held by
   the service layer. The ``UNIQUE`` constraint is the DB-level
   backstop for anything the lock cannot see
   (:class:`MemberNameCollisionError`).

3. ``restore_eligibility`` — the D5 two-conjunct restore rule as a
   pure predicate: eligible iff ``room.state ∈ {active, closed}`` AND
   ``member.state = active``. A LEFT member's restore grants nothing
   (the pin); a purged/absent room grants nothing (nonexistent).

Layer discipline: every DB-touching function here is SYNC and takes
the CALLER'S engine or session (the P1 repository convention — this
module never builds an engine and never reads ambient ``POSTGRES_*``).
Async callers go through ``RoomChatService`` / the spawn tool path,
which wrap in ``asyncio.to_thread`` (off-loop house discipline).

Caps (architecture §9): ``ROOM_MAX_MEMBERS=16`` counts ACTIVE rows
only (the owner counts, LEFT rows are free);
``ROOM_MAX_ACTIVE_ROOMS_PER_TREE=8`` bounds the tree's active-room
budget. Counting base for the room cap at JOIN time excludes the
target room itself (it already exists — the join adds a member, not a
room; the conjunct is the fail-closed anomaly guard for a tree
somehow over its budget). Resolution recorded in
``decisions.md`` appendix A-P2-1.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from daemon.repositories.instance.models import Instance
from daemon.repositories.room.models import (
    ChatRoom,
    ChatRoomMember,
    RoomMemberRole,
    RoomMemberState,
    RoomState,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    is_global_system_room,
    is_reclaimable_instance_status,
)
from daemon.services.event_registry import record as _event_registry_record

logger = logging.getLogger(__name__)

__all__ = [
    "ROOM_MAX_MEMBERS",
    "ROOM_MAX_ACTIVE_ROOMS_PER_TREE",
    "MEMBER_NAME_MAX_LEN",
    "ROOM_IDLE_SEAT_STALE_SECONDS",
    "RoomJoinError",
    "RoomJoinUnknownRoomError",
    "RoomJoinRoomStateError",
    "RoomJoinCrossTreeError",
    "RoomJoinMemberCapError",
    "RoomJoinRoomCapError",
    "RoomJoinNotAMemberError",
    "RoomGrantNotEligibleError",
    "RoomLeaveOwnerError",
    "RoomJoinSpec",
    "sanitize_member_name",
    "resolve_member_name",
    "validate_room_join",
    "join_room_in_session",
    "rejoin_room_member_in_session",
    "grant_room_seat_in_session",
    "select_stalest_idle_seat_id",
    "list_reclaimable_member_instance_ids",
    "restore_eligibility",
    "leave_room",
]


# ── Naming-cascade vocabulary (the pinned string values) ──────────────────
# The tier labels ride the RoomJoinSpec → spawn result line (no silent
# naming); their VALUES are pinned by tests (byte-identical) — the
# constants only name them. ROLE_CHILD is the default membership role
# (RoomMemberRole.CHILD's value, named for the spawn-tool call sites).
TIER_PARENT_PROVIDED = "parent_provided"
TIER_QUICK_MODEL = "quick_model"
TIER_AGENT_FALLBACK = "agent_fallback"
ROLE_CHILD = RoomMemberRole.CHILD.value


@dataclass(frozen=True)
class RoomJoinSpec:
    """Spawn-path room-join contract (tool → lifecycle).

    Carries the RESOLVED join parameters: ``room_id`` (admission
    validated by the caller BEFORE the spawn call), ``base_name``
    (the cascade tiers 1-3 result — tier 4's suffix is applied at
    registration INSIDE the spawn transaction), the membership
    ``role``, the child's ``agent_id`` (denormalized tag-resolution
    aid), and the cascade ``tier`` label the spawn result string
    surfaces (no silent naming).

    ``None`` everywhere = the zero-change legacy spawn path.
    """

    room_id: str
    base_name: str
    role: str = ROLE_CHILD
    agent_id: str | None = None
    tier: str = TIER_PARENT_PROVIDED

# Architecture §9 caps — typed fail-closed at join admission.
ROOM_MAX_MEMBERS = 16
ROOM_MAX_ACTIVE_ROOMS_PER_TREE = 8

# Zombie-seat remedy: an ACTIVE member whose instance sits ``idle`` with
# no update for this long is evictable (the 16-cap remedy for a
# cap-blocked live-Ari re-assert). Six hours: far beyond any plausible
# in-flight pause of a live seat, far below "forever".
ROOM_IDLE_SEAT_STALE_SECONDS = 6 * 3600

# Member names are kebab-case purpose names (the @tag/address surface,
# P3): bounded, lowercase, single-dash. The sanitize ladder never
# invents content — it normalizes or rejects.
MEMBER_NAME_MAX_LEN = 48

_KEBAB_RE = re.compile(r"[^a-z0-9]+")


class RoomJoinError(Exception):
    """Base for every spawn-time room-join admission refusal.

    The spawn tool maps each subclass to its OWN agent-readable
    refusal text (all distinct); catching this base catches the whole
    admission family. The commit-time naming backstop
    (:class:`~daemon.repositories.room.repository.MemberNameCollisionError`)
    is ALSO a member of this family (dual inheritance, deliberate):
    it is semantically a join failure, so the spawn tool's room-join
    handler catches it too — its DISTINCT commit-time text is matched
    BEFORE the admission-refusal mapping. The remaining typed room
    errors (:class:`~daemon.repositories.room.repository.RoomError`
    members below the collision) are untouched by this base.
    """


class RoomJoinUnknownRoomError(RoomJoinError):
    """Conjunct 1 — the room_id does not resolve to a row (absent or
    purged; R2: purged rooms are nonexistent)."""


class RoomJoinRoomStateError(RoomJoinError):
    """Conjunct 2 — the room exists but ``state != active`` (closed
    rooms admit no new members; the capability row is read-only)."""


class RoomJoinCrossTreeError(RoomJoinError):
    """Conjunct 3 — the joiner's resolved tree root does not equal
    ``room.tree_root_id`` (rooms are tree-scoped). Fail-closed when
    the joiner's tree root cannot be resolved at all."""


class RoomJoinMemberCapError(RoomJoinError):
    """Conjunct 4 — ACTIVE membership rows (owner included) already at
    ``ROOM_MAX_MEMBERS``. LEFT rows are free (excluded)."""


class RoomJoinRoomCapError(RoomJoinError):
    """Conjunct 5 — the tree's active-room budget is exhausted
    (anomaly guard: the join itself adds no room; see the counting
    base note in the module docstring / decisions appendix A-P2-1)."""


class RoomJoinNotAMemberError(RoomJoinError):
    """The explicit rejoin found NO membership row for the caller.

    An explicit rejoin only restores an existing LEFT seat; a caller
    with no membership row is refused here — it never mints a
    membership. The internal ``allow_insert=True`` path is for the
    turn-start re-assert's missing-row backstop, not the explicit verb.
    """


class RoomGrantNotEligibleError(RoomJoinError):
    """The GRANT's target is not eligible for a seat.

    The GRANT primitive (:func:`grant_room_seat_in_session`) mints the
    membership row a live instance never had — the defect state the
    Ari-room rebuild exists to repair. It is fail-closed on the
    TARGET:

    * the instance row is ABSENT (nothing can be seated for an
      instance that does not exist — the seat would outlive its
      holder), or
    * the instance row's ``agent_id`` is not an Ari agent id
      (:data:`~daemon.repositories.room.models.ARI_ROOM_JOIN_AGENT_IDS`)
      — the agent id comes from the ROW, never from a caller's claim.

    A subclass of :class:`RoomJoinError` on purpose: every existing
    catch site (``except RoomJoinError``) already handles the whole
    admission family, so the new refusal cannot escape a handler that
    the five pinned refusals are caught by.
    """


class RoomLeaveOwnerError(Exception):
    """Leave refused for the OWNER row — the owner membership is
    retired only WITH the room (D2; the purge is the only remover).

    Deliberately OUTSIDE the :class:`RoomError` family (base
    ``Exception``): this module cannot import the repository's error
    vocabulary — repository.py imports THIS module (the one-direction
    constraint that keeps the room package cycle-free). P5 catchers
    must catch this type EXPLICITLY; no room-error base will carry
    it.
    """


# ── Name normalization + the tier-4 suffix registry (pure) ────────────────


def sanitize_member_name(raw: str | None) -> str | None:
    """Normalize a purpose-name candidate to a safe per-room name.

    Lowercase; every non-``[a-z0-9]`` run collapses to ONE dash;
    leading/trailing dashes stripped; truncated to
    ``MEMBER_NAME_MAX_LEN`` (trailing dash trimmed again). Returns
    ``None`` for an empty/whitespace/unusable input — callers treat
    that as tier-2 failure (never invent a name).
    """
    if raw is None:
        return None
    cleaned = _KEBAB_RE.sub("-", raw.strip().lower()).strip("-")
    if not cleaned:
        return None
    if len(cleaned) > MEMBER_NAME_MAX_LEN:
        cleaned = cleaned[:MEMBER_NAME_MAX_LEN].rstrip("-")
    return cleaned or None


def resolve_member_name(taken: set[str], base_name: str) -> str:
    """Tier-4 suffix registry — smallest free name for ``base_name``.

    The FIRST bearer gets the bare base; each collider gets the
    smallest free ``-N`` suffix (``capturer-1``, ``capturer-2``, …).
    ``taken`` spans ALL membership rows of the room (LEFT included —
    their names stay registered under the ``UNIQUE`` backstop).
    Uniqueness is PER-ROOM by construction: ``taken`` is the caller's
    room-scoped read.
    """
    if base_name not in taken:
        return base_name
    n = 1
    while f"{base_name}-{n}" in taken:
        n += 1
    return f"{base_name}-{n}"


# ── Admission (the pinned predicate) ──────────────────────────────────────


def validate_room_join(
    engine: Engine,
    *,
    room_id: str,
    joiner_tree_root: str | None,
    agent_id: str | None = None,
) -> dict[str, Any]:
    """THE pinned spawn-time admission predicate — 5 conjuncts, typed.

    Conjuncts (architecture §2, exact shape; every failure typed and
    DISTINCT):

    1. room exists (absent/purged → :class:`RoomJoinUnknownRoomError`)
    2. ``room.state == active`` (→ :class:`RoomJoinRoomStateError`)
    3. ``joiner_tree_root == room.tree_root_id`` — ``None`` (the
       joiner's root could not be resolved) fails CLOSED
       (→ :class:`RoomJoinCrossTreeError`). SYSTEM-LEVEL COMMISSION
       #2 (D-XR-2 / D1): the ONE global system room (the SENTINEL
       room — :func:`is_global_system_room`) waives tree scoping for
       ``agent_id == "ari"`` ONLY; the unresolvable-root refusal is
       retained, a legacy per-tree ``ari_room`` row keeps the
       conjunct, and ``agent_id=None`` admits nothing.
    4. ``COUNT(members WHERE state=active) < ROOM_MAX_MEMBERS`` — the
       owner's seeded row COUNTS, LEFT rows are FREE
       (→ :class:`RoomJoinMemberCapError`). **THE DEFAULT CHANNEL IS
       EXEMPT** (see below); every other conjunct is unchanged.
    5. the tree's active-room budget — ACTIVE rooms sharing the
       room's ``tree_root_id``, EXCLUDING the target room, must be
       ``< ROOM_MAX_ACTIVE_ROOMS_PER_TREE``
       (→ :class:`RoomJoinRoomCapError`; counting base recorded in
       decisions appendix A-P2-1)

    THE MEMBER-CAP EXEMPTION (defect C; the nest-room plan's R-1
    ruling, adopted by the decision ledger D-ARR-5): the cap conjunct
    is SKIPPED for the default channel (:func:`is_global_system_room`
    — the ONE predicate). WHY: the default channel is the NEST-WIDE
    channel every live Ari is REQUIRED to hold a seat in; the
    16-seat economy is inherited from the per-TREE room model and
    does not apply to the one channel that is not tree-scoped. The
    measured failure this fixes: a legitimate live seat was refused
    because 16 ACTIVE seats were held by instances that would never
    use them (the eviction chain had nothing evictable left), so the
    channel's own required-membership rule was defeated by a budget
    rule from a different scope. A TOPIC room keeps the cap, the same
    typed :class:`RoomJoinMemberCapError` and the same message text.

    Returns the detached room payload on success.
    """
    with Session(engine) as session:
        room = session.get(ChatRoom, room_id)
        if room is None:
            raise RoomJoinUnknownRoomError(
                f"room join refused: room={room_id} not found (absent or "
                f"purged — R2: purged rooms are nonexistent)"
            )
        if room.state != RoomState.ACTIVE.value:
            raise RoomJoinRoomStateError(
                f"room join refused: room={room_id} state={room.state!r} "
                f"(only active rooms admit members)"
            )
        if is_global_system_room(room) and agent_id == "ari":
            # SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari
            # room: ONE global room, reachable by every Ari in every
            # tree. Tree-root EQUALITY is waived ONLY for this
            # (SENTINEL room, agent_id) pair. The key is the SENTINEL
            # ROOM, not the kind (decisions.md D-XR-15 / T1.10): a
            # LEGACY per-tree ari_room row keeps the tree-root conjunct
            # below, so it can never be admitted cross-tree, never
            # adopted as the global room, never read as it, and never
            # resolved as the default room_id. The unresolvable-root
            # fail-closed posture is RETAINED: the system room waives
            # tree scoping, not root resolution. NO new error class —
            # the non-Ari path falls to the unchanged elif below with
            # the byte-identical tree-scoped text (the five-refusal
            # taxonomy and the distinct-text pins stay intact).
            if joiner_tree_root is None:
                raise RoomJoinCrossTreeError(
                    f"room join refused: joiner tree root unresolved for "
                    f"room={room_id} (the system room waives tree "
                    f"scoping, not root resolution)"
                )
        elif joiner_tree_root is None or joiner_tree_root != room.tree_root_id:
            raise RoomJoinCrossTreeError(
                f"room join refused: joiner tree root "
                f"{joiner_tree_root!r} != room tree root "
                f"{room.tree_root_id!r} for room={room_id} (rooms are "
                f"tree-scoped; cross-tree joins fail closed)"
            )
        # CONJUNCT 4 — the member cap. THE DEFAULT CHANNEL IS EXEMPT
        # (defect C / D-ARR-5): the cap is a per-TREE room economy and
        # the default channel is the NEST-WIDE channel every live Ari
        # must hold a seat in — a legitimate seat must never be refused
        # because of seats that will never be used. A TOPIC room keeps
        # the cap, the same typed error and the same message text.
        if not is_global_system_room(room):
            active_members = len(
                session.exec(
                    select(ChatRoomMember).where(
                        ChatRoomMember.room_id == room_id,
                        ChatRoomMember.state == RoomMemberState.ACTIVE.value,
                    )
                ).all()
            )
            if active_members >= ROOM_MAX_MEMBERS:
                raise RoomJoinMemberCapError(
                    f"room join refused: room={room_id} already has "
                    f"{active_members} active members (ROOM_MAX_MEMBERS="
                    f"{ROOM_MAX_MEMBERS}; owner counts, LEFT rows are free)"
                )
        sibling_rooms = len(
            session.exec(
                select(ChatRoom).where(
                    ChatRoom.tree_root_id == room.tree_root_id,
                    ChatRoom.state == RoomState.ACTIVE.value,
                    ChatRoom.room_id != room_id,
                )
            ).all()
        )
        if sibling_rooms >= ROOM_MAX_ACTIVE_ROOMS_PER_TREE:
            raise RoomJoinRoomCapError(
                f"room join refused: tree {room.tree_root_id} already "
                f"holds {sibling_rooms} other active rooms "
                f"(ROOM_MAX_ACTIVE_ROOMS_PER_TREE="
                f"{ROOM_MAX_ACTIVE_ROOMS_PER_TREE})"
            )
        from daemon.repositories.room.repository import room_payload

        return room_payload(room)


# ── In-transaction member-row construction (the registry mechanics) ───────


def join_room_in_session(
    session: Session,
    *,
    room_id: str,
    instance_id: str,
    base_name: str,
    role: str = RoomMemberRole.CHILD.value,
    agent_id: str | None = None,
    event_extra: dict[str, Any] | None = None,
) -> ChatRoomMember:
    """Build the membership row INSIDE the caller's transaction.

    Reads the room's registered names (ALL rows — LEFT included; the
    ``UNIQUE(room_id, member_name)`` backstop spans them), runs the
    tier-4 suffix registry (:func:`resolve_member_name`), and
    ``session.add()``s the row — the caller's commit covers it, which
    is what makes "membership row + instance JSONB in one transaction"
    (P2 exit criterion) literally one commit.

    CONTRACT: the caller MUST hold the per-room lock
    (:class:`~daemon.repositories.room.service.RoomChatService`) so
    concurrent same-room joins cannot interleave read→insert; the
    ``UNIQUE`` constraint remains the DB-level backstop and surfaces
    as :class:`MemberNameCollisionError` via the repository's typed
    integrity classifier.

    ``event_extra`` is the AUDIT seam: extra keys merged into the
    durable ``room_join`` Event's JSON data (the GRANT primitive passes
    ``{"granted": True}`` so an operator can tell a GRANT from a
    RESTORE). It exists so the grant and the join cannot drift: both
    write the SAME event through the SAME code path. The default
    (``None``) keeps the join's event data byte-identical to what it
    always was.
    """
    # The room row is read FIRST — before any pending add — so no
    # query-invoked autoflush fires after the membership row is
    # pending (the collision must keep failing at the CALLER's commit,
    # where the typed backstop classifies it; A-P2-11 emission note).
    room = session.get(ChatRoom, room_id)
    registered: set[str] = set(
        session.exec(
            select(ChatRoomMember.member_name).where(
                ChatRoomMember.room_id == room_id
            )
        ).all()
    )
    final_name = resolve_member_name(registered, base_name)
    row = ChatRoomMember(
        room_id=room_id,
        instance_id=instance_id,
        member_name=final_name,
        agent_id=agent_id,
        role=role,
        joined_at=datetime.now(timezone.utc).isoformat(),
        last_read_seq=0,
        last_delivered_seq=0,
        state=RoomMemberState.ACTIVE.value,
    )
    session.add(row)
    # A-P2-11 (closed in P3): admission emits the reserved content-free
    # ``room_join`` EventKind — SAME shape as ``room_leave`` (ids +
    # per-room name only, the OWNER's event stream) and the SAME
    # transaction, so a rolled-back admission (name collision) leaves
    # NO phantom event. The asymmetric P2 posture (join silent, leave
    # emitting) is retired; A-P2-11 documented the deferral. NO query
    # after this point — the owner stream came from the pre-add read.
    from daemon.repositories.event.models import Event, EventKind

    owner_stream = room.owner_instance_id if room is not None else instance_id
    if room is None:
        logger.warning(
            "room_join: room row missing for room=%s — event parked on joiner stream",
            room_id,
        )
    session.add(
        Event(
            instance_id=owner_stream,
            kind=EventKind.ROOM_JOIN.value,
            data=json.dumps(
                {
                    "room_id": room_id,
                    "instance_id": instance_id,
                    "member_name": final_name,
                    **(event_extra or {}),
                }
            ),
            created_at=datetime.now(timezone.utc),
        )
    )
    # Phase 5 event registry — class-2 bridge (T5.4/L-10): observe the
    # durable room_join row this transaction stages. NOTE the caller-
    # commits contract (docstring above): the commit lands in the spawn
    # txn or repository.join_room; a CALLER-transaction rollback
    # (name-collision backstop) can over-count this observation by one —
    # accepted + documented: the alternative (bridging at each commit
    # site) reaches files outside the L-10 ruling's set, and the spawn
    # path (the MAIN producer) must be covered.
    _event_registry_record("event_bus:room_join",
                           instance_id=instance_id,
                           room_id=room_id)
    return row


# ── Dead-seat reclaim + explicit REJOIN (the three-state upsert) ──────────
#
# Seat-loss fix, module 1 of the Ari-room arc. Three primitives:
#
# 1. ``list_reclaimable_member_instance_ids`` — WHICH active seats are
#    provably dead (their instance row is gone or is in an explicit
#    terminal EXIT state). The seat-level predicate is
#    :func:`~daemon.repositories.room.models.is_reclaimable_instance_status`
#    — ``completed`` is deliberately NOT reclaimable (it is the
#    between-turns resting state of a live Ari root).
# 2. ``rejoin_room_member_in_session`` — the explicit reactivation of a
#    LEFT membership row (a no-row caller is refused unless the internal
#    ``allow_insert`` opt-in is set).
# 3. ``select_stalest_idle_seat_id`` — the ZOMBIE-idle eviction selector:
#    the 16-cap remedy when a live Ari's re-assert is cap-blocked by
#    idle seats nobody will ever use again.
#
# WHY REJOIN IS NOT ``restore_eligibility``: D5's two-conjunct rule pins
# "a LEFT member's restore grants NOTHING" (``eligible=False``,
# ``reason="member_left"``). That pin is INTENTIONALLY UNCHANGED. A LEFT
# row means the participant DELIBERATELY left; re-seating it is a NEW,
# DELIBERATE decision taken by the caller (the rejoin lane), not a
# "restore the seat I never gave up" grant. Keeping the two paths apart
# is what stops a stale restore call from silently undoing an explicit
# leave: ``restore_eligibility`` answers "may I re-grant this seat as if
# it were never released?" (no, for LEFT), while ``rejoin`` answers "is
# the caller now asking, explicitly, to come back?" (a write). The write
# is therefore a distinct primitive with its own audit event, never a
# widening of the restore predicate.


def _short_id_member_name(instance_id: str, registered: set[str]) -> str:
    """Tier-4 fallback base name — the instance's hex-id prefix.

    Local implementation ON PURPOSE: ``joined_room_context``'s
    ``short_id_member_name`` is the same cascade, but this module must not
    import that service (layer direction: the service imports the
    repository, never the other way round). Kept byte-identical in shape:
    8 → 12 → 16 hex chars, first prefix not already registered; the
    16-char prefix is returned unverified as the last resort (the
    ``UNIQUE(room_id, member_name)`` backstop still stands).
    """
    hexid = str(instance_id).replace("-", "").lower()
    for length in (8, 12, 16):
        prefix = hexid[:length]
        if prefix not in registered:
            return prefix
    return hexid[:16]


def list_reclaimable_member_instance_ids(
    session: Session, room_id: str
) -> list[str]:
    """ACTIVE non-owner member instance ids whose seat is PROVABLY dead.

    "Dead" = the instance row is ABSENT, or its status is an explicit
    death state (``terminated | error | failed``). ``completed`` is NOT
    dead (it is revivable — see
    :func:`~daemon.repositories.room.models.is_reclaimable_instance_status`),
    and neither is ``idle`` / ``running`` / ``queued`` / ``paused`` /
    ``waiting``.

    The OWNER row is never reclaimable (the owner's seat is retired only
    WITH the room — D2), and neither is a LEFT row (no seat to reclaim).

    ONE batched instance query for the whole roster — no per-member round
    trip (the roster is bounded by ``ROOM_MAX_MEMBERS``, but the count of
    rooms a caller sweeps is not).
    """
    member_ids = list(
        session.exec(
            select(ChatRoomMember.instance_id).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.state == RoomMemberState.ACTIVE.value,
                ChatRoomMember.role != RoomMemberRole.OWNER.value,
            )
        ).all()
    )
    if not member_ids:
        return []
    status_by_id: dict[str, str | None] = {
        row[0]: row[1]
        for row in session.exec(
            select(Instance.instance_id, Instance.status).where(
                Instance.instance_id.in_(member_ids)
            )
        ).all()
    }
    return [
        iid
        for iid in member_ids
        # A missing instance row reads as ``None`` → reclaimable.
        if is_reclaimable_instance_status(status_by_id.get(iid))
    ]


def _parse_iso_timestamp(value: Any) -> datetime | None:
    """Tolerant ISO-8601 parse → aware UTC datetime, or ``None``.

    Accepts ``Z`` and ``+00:00`` offsets and naive strings (assumed
    UTC — the daemon writes ``datetime.now(timezone.utc).isoformat()``).
    Anything missing/unparseable returns ``None`` (callers fail closed).
    """
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def select_stalest_idle_seat_id(
    engine: Engine,
    *,
    room_id: str,
    exclude_instance_id: str | None = None,
    stale_seconds: int = ROOM_IDLE_SEAT_STALE_SECONDS,
    now: datetime | None = None,
) -> str | None:
    """The SINGLE stalest zombie ``idle`` seat of a room, or ``None``.

    ONLY the cap-blocked live-Ari re-assert remedy: when a live Ari cannot
    get its seat back because the room is at ``ROOM_MAX_MEMBERS``, one
    seat held by an instance that is ``idle`` and untouched for
    ``stale_seconds`` is evicted (the repository's
    ``evict_stale_idle_seat`` calls ``leave_room`` on it).

    Eligibility (fail-closed): an ACTIVE non-owner member row, not
    ``exclude_instance_id``, whose instance row EXISTS, whose status is
    exactly ``idle``, and whose evidence timestamp is PARSEABLE and older
    than ``now - stale_seconds``. Evidence = ``updated_at`` when
    parseable, else ``created_at``; a missing/unparseable/FUTURE
    timestamp is NOT eligible. Every other status (running / waiting /
    queued / paused / completed / terminated / error / failed) is NOT
    eligible. A freshly spawned or just-updated instance is therefore
    never eligible.

    Selection: the OLDEST evidence wins; ties break on ``instance_id``
    (deterministic). The evicted Ari is recoverable — its own next
    turn-start re-assert re-seats it.
    """
    ref_now = now if now is not None else datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    ref_now = ref_now.astimezone(timezone.utc)
    threshold = ref_now - timedelta(seconds=stale_seconds)

    with Session(engine) as session:
        member_ids = list(
            session.exec(
                select(ChatRoomMember.instance_id).where(
                    ChatRoomMember.room_id == room_id,
                    ChatRoomMember.state == RoomMemberState.ACTIVE.value,
                    ChatRoomMember.role != RoomMemberRole.OWNER.value,
                )
            ).all()
        )
        if exclude_instance_id is not None:
            member_ids = [
                iid for iid in member_ids if iid != exclude_instance_id
            ]
        if not member_ids:
            return None
        instance_rows = session.exec(
            select(
                Instance.instance_id,
                Instance.status,
                Instance.created_at,
                Instance.updated_at,
            ).where(Instance.instance_id.in_(member_ids))
        ).all()

    stalest: tuple[datetime, str] | None = None
    for iid, status, created_at, updated_at in instance_rows:
        if status != "idle":
            continue
        evidence = _parse_iso_timestamp(updated_at)
        if evidence is None:
            evidence = _parse_iso_timestamp(created_at)
        if evidence is None:
            continue
        # Future (clock skew) or not yet stale → NOT eligible.
        if evidence > ref_now or evidence >= threshold:
            continue
        if stalest is None or (evidence, iid) < (stalest[0], stalest[1]):
            stalest = (evidence, iid)
    return stalest[1] if stalest is not None else None


def rejoin_room_member_in_session(
    session: Session,
    *,
    room_id: str,
    instance_id: str,
    base_name: str | None = None,
    role: str = RoomMemberRole.CHILD.value,
    agent_id: str | None = None,
    allow_insert: bool = False,
) -> tuple[ChatRoomMember, bool]:
    """Re-seat a participant INSIDE the caller's transaction — three states.

    The membership history used to be INSERT-ONLY
    (:func:`join_room_in_session` always builds a fresh ACTIVE row), so a
    re-join of a LEFT participant collided on the composite PK
    ``(room_id, instance_id)`` and surfaced as a base ``RoomError``. This
    primitive is the three-state upsert instead:

    * **row ``state=active``** — a NO-OP: the same row is returned with
      ``False``; no write, no event. An idempotent rejoin MUST NOT
      re-broadcast a join the world already knows about.
    * **row ``state=left``** — REACTIVATE in place: ``state=active``, the
      ``member_name`` is KEPT (the per-room name is the participant's
      durable identity — @tags and message history point at it), both
      cursors are KEPT (read history survives the leave), ``agent_id`` is
      filled only when the row had none, and ``joined_at`` is refreshed to
      now (the CURRENT seat, not the historical one). The row's ``role``
      is kept too — a returning member does not re-acquire a different
      role by rejoining.
    * **no row** — REFUSED with :class:`RoomJoinNotAMemberError` unless
      ``allow_insert=True``. An explicit rejoin restores an EXISTING
      seat; it never mints a membership. With ``allow_insert=True`` (the
      INTERNAL opt-in the turn-start re-assert uses as its missing-row
      backstop) the row is INSERTED through the tier-4 naming registry
      (the SAME mechanics as a join): the registered name set spans ALL
      rows (LEFT included — their names stay registered under the
      ``UNIQUE`` backstop). ``base_name=None`` falls back to the short-id
      registry (8 → 12 → 16 hex chars of ``instance_id``).

    Room resolution is fail-closed and typed: absent/purged room →
    :class:`RoomJoinUnknownRoomError`; ``state != active`` →
    :class:`RoomJoinRoomStateError`. This function NEVER creates a room —
    a rejoin without a room is a refusal, not a birth.

    Both writing branches stage ONE content-free ``room_join`` Event on
    the room OWNER's stream (ids + per-room name only — the same shape the
    admission path emits, so the two producers cannot drift) plus the
    Phase-5 event-registry observation, in the SAME transaction: the
    durable Event is rolled back WITH the caller's transaction (no phantom
    audit row). The registry observation carries the SAME accepted
    over-count caveat the join path documents (a CALLER rollback can
    observe one row that never committed). The COMMIT is the caller's
    (the repository's ``rejoin_room``).

    Returns:
        ``(member_row, changed)`` — ``changed`` is ``True`` exactly when a
        row was inserted or a LEFT row was reactivated.
    """
    from daemon.repositories.event.models import Event, EventKind

    room = session.get(ChatRoom, room_id)
    if room is None:
        raise RoomJoinUnknownRoomError(
            f"room rejoin refused: room={room_id} not found (absent or "
            f"purged — R2: purged rooms are nonexistent)"
        )
    if room.state != RoomState.ACTIVE.value:
        raise RoomJoinRoomStateError(
            f"room rejoin refused: room={room_id} state={room.state!r} "
            f"(only active rooms admit members)"
        )

    member = session.get(ChatRoomMember, (room_id, instance_id))
    if member is not None and member.state == RoomMemberState.ACTIVE.value:
        # Idempotent: already seated. NO write, NO event.
        return member, False

    if member is not None:
        # LEFT → ACTIVE, in place. Name + cursors + role kept; joined_at
        # refreshed; agent_id only filled when absent.
        now = datetime.now(timezone.utc)
        member.state = RoomMemberState.ACTIVE.value
        member.joined_at = now.isoformat()
        if member.agent_id is None and agent_id is not None:
            member.agent_id = agent_id
        session.add(member)
        session.add(
            Event(
                instance_id=room.owner_instance_id,
                kind=EventKind.ROOM_JOIN.value,
                data=json.dumps(
                    {
                        "room_id": room_id,
                        "instance_id": instance_id,
                        "member_name": member.member_name,
                    }
                ),
                created_at=now,
            )
        )
        _event_registry_record(
            "event_bus:room_join",
            instance_id=instance_id,
            room_id=room_id,
        )
        return member, True

    # No row at all. An EXPLICIT rejoin restores an existing seat, never
    # grants one: refuse unless the INTERNAL insert opt-in is set (the
    # turn-start re-assert's missing-row backstop).
    if not allow_insert:
        raise RoomJoinNotAMemberError(
            f"room rejoin refused: instance={instance_id} holds no "
            f"membership row in room={room_id} (an explicit rejoin "
            f"restores an existing seat, never grants one)"
        )
    registered: set[str] = set(
        session.exec(
            select(ChatRoomMember.member_name).where(
                ChatRoomMember.room_id == room_id
            )
        ).all()
    )
    resolved_base = base_name
    if resolved_base is None:
        resolved_base = _short_id_member_name(instance_id, registered)
    # Delegation ON PURPOSE: the insertion (suffix registry + row + the
    # SAME room_join event/observation, in THIS session) is exactly the
    # join mechanics — one implementation, so a rejoin-insert and a
    # join cannot drift.
    row = join_room_in_session(
        session,
        room_id=room_id,
        instance_id=instance_id,
        base_name=resolved_base,
        role=role,
        agent_id=agent_id,
    )
    return row, True


# ── The GRANT primitive (defect B-i) ───────────────────────────────────────
#
# A GRANT is NOT a rejoin. The rejoin restores a seat the participant
# HAD (``allow_insert=False`` for the agent-facing verb; the internal
# ``allow_insert=True`` is the turn-start re-assert's missing-row
# backstop). The GRANT is the EXPLICIT, AUDITED primitive that mints the
# row an instance never had — the defect state the Ari-room rebuild
# exists to repair ("a live instance holding NO membership row").
#
# WHY IT IS DISTINCT (D-ARR-2): the rejoin's own refusal text ("an
# explicit rejoin restores an existing seat, never grants one") stays
# TRUE for the rejoin; the grant is a different, deliberately-named
# write with its own audit marker (``granted: true`` on the durable
# ``room_join`` Event) so an operator can tell a grant from a restore.


def _resolve_insert_base_name(
    session: Session,
    *,
    room_id: str,
    instance_id: str,
    base_name: str | None,
) -> str:
    """The base name an INSERTED membership row would take.

    ONE implementation, shared by the rejoin's insert branch and the
    grant's insert branch (the two cannot drift): the caller's
    ``base_name`` when given, else the tier-4 short-id registry
    (8 → 12 → 16 hex chars of ``instance_id``, first free prefix).
    The per-room SUFFIX is applied later, inside
    :func:`join_room_in_session` (the registry itself).
    """
    if base_name is not None:
        return base_name
    registered: set[str] = set(
        session.exec(
            select(ChatRoomMember.member_name).where(
                ChatRoomMember.room_id == room_id
            )
        ).all()
    )
    return _short_id_member_name(instance_id, registered)


def grant_room_seat_in_session(
    session: Session,
    *,
    room_id: str,
    instance_id: str,
    base_name: str | None = None,
    role: str = RoomMemberRole.CHILD.value,
    agent_id: str | None = None,
) -> tuple[ChatRoomMember, bool]:
    """GRANT a seat INSIDE the caller's transaction — three states.

    The GRANT primitive (defect B-i / D-ARR-2). Distinct from
    :func:`rejoin_room_member_in_session`'s restore semantics:

    * **row ``state=active``** — a NO-OP: the same row is returned with
      ``False``; NO write, NO event. An idempotent grant must not
      re-broadcast a seat the room already knows about.
    * **row ``state=left``** — REACTIVATED in place: ``state=active``,
      the ``member_name`` is KEPT (the per-room name is the
      participant's durable identity), both cursors are KEPT, the
      ``role`` is KEPT, ``agent_id`` is filled only when the row had
      none, and ``joined_at`` is refreshed. This is EXACTLY the
      rejoin's semantics — the grant subsumes the restore and says so.
    * **no row** — INSERTED through the tier-4 naming registry, by
      DELEGATING to :func:`join_room_in_session` (the same mechanics as
      a join — one implementation, so a grant-insert and a join cannot
      drift). The durable ``room_join`` Event of that insert carries
      ``"granted": true`` in its JSON data: the AUDIT distinction (a
      GRANT is not a RESTORE).

    Room resolution is fail-closed and typed: absent/purged room →
    :class:`RoomJoinUnknownRoomError`; ``state != active`` →
    :class:`RoomJoinRoomStateError`. This function NEVER creates a
    room — a grant without a room is a refusal, not a birth.

    The ELIGIBILITY guard (the instance row must exist and must be an
    Ari) lives in the CALLER
    (:meth:`~daemon.repositories.room.repository.RoomRepository.grant_room_seat`
    — it owns the instance lookup); this primitive is the mechanics
    only.

    Returns:
        ``(member_row, changed)`` — ``changed`` is ``True`` exactly when
        a row was inserted or a LEFT row was reactivated.
    """
    from daemon.repositories.event.models import Event, EventKind

    room = session.get(ChatRoom, room_id)
    if room is None:
        raise RoomJoinUnknownRoomError(
            f"room grant refused: room={room_id} not found (absent or "
            f"purged — R2: purged rooms are nonexistent)"
        )
    if room.state != RoomState.ACTIVE.value:
        raise RoomJoinRoomStateError(
            f"room grant refused: room={room_id} state={room.state!r} "
            f"(only active rooms admit members)"
        )

    member = session.get(ChatRoomMember, (room_id, instance_id))
    if member is not None and member.state == RoomMemberState.ACTIVE.value:
        # Idempotent: already seated. NO write, NO event.
        return member, False

    if member is not None:
        # LEFT → ACTIVE, in place. Name + cursors + role kept;
        # joined_at refreshed; agent_id only filled when absent. The
        # restore's own event shape (a restore is NOT a grant — the
        # audit marker belongs to the INSERT branch only).
        now = datetime.now(timezone.utc)
        member.state = RoomMemberState.ACTIVE.value
        member.joined_at = now.isoformat()
        if member.agent_id is None and agent_id is not None:
            member.agent_id = agent_id
        session.add(member)
        session.add(
            Event(
                instance_id=room.owner_instance_id,
                kind=EventKind.ROOM_JOIN.value,
                data=json.dumps(
                    {
                        "room_id": room_id,
                        "instance_id": instance_id,
                        "member_name": member.member_name,
                    }
                ),
                created_at=now,
            )
        )
        _event_registry_record(
            "event_bus:room_join",
            instance_id=instance_id,
            room_id=room_id,
        )
        return member, True

    # No row at all — this is the GRANT (the seat the instance never
    # had). Delegation ON PURPOSE: the insertion (suffix registry + row
    # + the room_join event/observation, in THIS session) is exactly the
    # join mechanics — one implementation, so a grant-insert and a
    # join cannot drift. The extra ``granted`` key is the audit
    # marker that tells a grant from a restore.
    resolved_base = _resolve_insert_base_name(
        session,
        room_id=room_id,
        instance_id=instance_id,
        base_name=base_name,
    )
    row = join_room_in_session(
        session,
        room_id=room_id,
        instance_id=instance_id,
        base_name=resolved_base,
        role=role,
        agent_id=agent_id,
        event_extra={"granted": True},
    )
    return row, True


# ── D5 restore predicate (pure read) ──────────────────────────────────────


def restore_eligibility(
    engine: Engine, *, room_id: str, instance_id: str
) -> dict[str, Any]:
    """The D5 two-conjunct restore rule as a predicate payload.

    Eligible iff BOTH conjuncts hold: ``room.state ∈ {active, closed}``
    AND ``member.state == active``. A LEFT member's restore grants
    NOTHING (the pin); a purged/absent room resolves ``reason=
    "room_not_found"`` (nonexistent — nothing to restore into); a
    caller with no membership row was never a member.
    """
    with Session(engine) as session:
        room = session.get(ChatRoom, room_id)
        if room is None:
            return {
                "eligible": False,
                "reason": "room_not_found",
                "room_state": None,
                "member_state": None,
                "member_name": None,
            }
        member = session.get(ChatRoomMember, (room_id, instance_id))
        member_state = member.state if member is not None else None
        member_name = member.member_name if member is not None else None
        room_ok = room.state in (RoomState.ACTIVE.value, RoomState.CLOSED.value)
        member_ok = member is not None and (
            member.state == RoomMemberState.ACTIVE.value
        )
        if member is None:
            reason = "not_a_member"
        elif not member_ok:
            reason = "member_left"
        elif not room_ok:
            reason = "room_state"
        else:
            reason = "eligible"
        return {
            "eligible": bool(room_ok and member_ok),
            "reason": reason,
            "room_state": room.state,
            "member_state": member_state,
            "member_name": member_name,
        }


# ── Leave (owner exempt — D2) ─────────────────────────────────────────────


def leave_room(
    repo: Any,
    *,
    room_id: str,
    instance_id: str,
) -> dict[str, Any]:
    """Set the membership row ``state=left`` (roster history kept).

    Owner exempt: the owner row is retired only WITH the room (D2) —
    :class:`RoomLeaveOwnerError`. The row itself is never deleted
    (LEFT rows stay on disk: roster history + cursor substrate) and
    its NAME stays registered (the ``UNIQUE`` backstop spans LEFT
    rows). Emits ONE content-free ``room_leave`` audit event. The
    spawn-side ``instance_metadata["join_room"]`` echo is tolerated
    and left INERT (the design's "JSONB echo tolerated" — no JSONB
    write back).

    ``repo`` is the owning :class:`RoomRepository` (engine + typed
    error vocabulary + payload helpers).
    """
    from daemon.repositories.event.models import Event, EventKind
    from daemon.repositories.room.repository import (
        MemberNotFoundError,
        RoomNotFoundError,
        member_payload,
    )

    now = datetime.now(timezone.utc)
    with Session(repo._engine) as session:
        room = session.get(ChatRoom, room_id)
        if room is None:
            raise RoomNotFoundError(
                f"room={room_id} not found (absent or purged)"
            )
        member = session.get(ChatRoomMember, (room_id, instance_id))
        if member is None:
            raise MemberNotFoundError(
                f"no membership row for room={room_id} "
                f"instance={instance_id}"
            )
        if member.role == RoomMemberRole.OWNER.value:
            raise RoomLeaveOwnerError(
                f"room={room_id}: the OWNER row cannot leave (retired "
                f"only with the room, D2)"
            )
        payload = member_payload(member)
        already_left = member.state == RoomMemberState.LEFT.value
        if not already_left:
            member.state = RoomMemberState.LEFT.value
            session.add(
                Event(
                    instance_id=room.owner_instance_id,
                    kind=EventKind.ROOM_LEAVE.value,
                    # Content-free: ids + per-room name only.
                    data=json.dumps(
                        {
                            "room_id": room_id,
                            "instance_id": instance_id,
                            "member_name": payload["member_name"],
                        }
                    ),
                    created_at=now,
                )
            )
            session.commit()
            # Phase 5 event registry — class-2 bridge (T5.4/L-10): observe
            # the durable room_leave row AFTER the committing transaction.
            _event_registry_record("event_bus:room_leave",
                                   instance_id=instance_id,
                                   room_id=room_id)
    payload = dict(payload)
    payload["state"] = RoomMemberState.LEFT.value
    return payload
