"""THE LIVE DELIVERY ROUTE — "posts to Ari room" (plan §4.5, pinned P4).

DELIVERY vs HOME
----------------

The room post is the LIVE DELIVERY route to the front door.  The BOARD
NOTE + POK POINTER is the DURABLE FALLBACK AND HOME OF RECORD — a message
is not a home (the house ruled "the board is the home").  **BOTH.**  If
the room post fails (cap, bounce, no seat) the advice is STILL persisted
and the failure is recorded as a TYPED STATUS — never a silent drop.

RESOLVE BY LIVENESS, NEVER BY ROSTER MEMBERSHIP
-----------------------------------------------

The roster's "active" is MEMBERSHIP, not liveness: a member row does not
mean a live instance, and ``@``-mentioning a completed seat BOUNCES.  The
recipient is resolved by the EXACT verified signal — ``instances.status``
(``daemon/repositories/instance/models.py:62``) combined with
``last_activity_at`` recency (``:72``) — and then addressed by its room
member name.

THE ROOM IS CONSTANT
--------------------

``ari-room`` (``daemon/services/joined_room_context.py:192``) — ONE fixed
room.  What changes per ``/new`` is the MEMBER ROW (one per Ari instance,
named by the shortest free hex prefix), not the room name.  The post
targets the one room; the RECIPIENT moves.

THE MEMBER CAP IS A CROSS-LANE DEPENDENCY (Q3)
-----------------------------------------------

MEASURED 2026-12-23T08:07Z: the Ari room is AT ITS MEMBER CAP and the
seat re-assert FAILS ("RoomJoinMemberCapError — reclaiming dead seats,
retrying once" → "cap persists and no stale idle seat is evictable").  The
cure shapes are on board ``wi-6ea5867a``.

⇒ This module REPORTS the cap (typed status ``DELIVERY_MEMBER_CAP``); it
does NOT build around it, and the room route is NOT made load-bearing: the
board-note route is the path of record and it works today.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from daemon.services.joined_room_context import ARI_ROOM_NAME

__all__ = [
    "ARI_ROOM_NAME",
    "DELIVERED",
    "DELIVERY_APPEND_REFUSED",
    "DELIVERY_MEMBER_CAP",
    "DELIVERY_NO_LIVE_RECIPIENT",
    "DELIVERY_NO_ROOM",
    "DELIVERY_NO_SEAT",
    "DELIVERY_STATUSES",
    "LIVE_RECENCY_SECONDS",
    "LIVE_STATUSES",
    "DeliveryOutcome",
    "deliver_to_room",
    "deliver_to_room_sync",
    "resolve_live_ari",
]


#: The instance statuses that count as LIVE (the terminal ones do not).
LIVE_STATUSES: tuple[str, ...] = (
    "running",
    "waiting",
    "waiting_children",
    "queued",
    "idle",
)

#: The recency bound on ``last_activity_at`` — ONE spine report interval
#: (the hourly tick).  A named constant, not an invented number: the sweep
#: runs hourly, so an instance that has not been active for a whole
#: interval is not the live front door.
LIVE_RECENCY_SECONDS = 3600

#: Every typed delivery status.
DELIVERY_STATUSES: tuple[str, ...] = (
    "DELIVERED",
    "DELIVERY_NO_LIVE_RECIPIENT",
    "DELIVERY_NO_ROOM",
    "DELIVERY_NO_SEAT",
    "DELIVERY_MEMBER_CAP",
    "DELIVERY_APPEND_REFUSED",
)

#: The status of a delivery that landed.
DELIVERED = "DELIVERED"
#: The status of a delivery with no live recipient (liveness, not roster).
DELIVERY_NO_LIVE_RECIPIENT = "DELIVERY_NO_LIVE_RECIPIENT"
#: The status of a delivery with no room to post into.
DELIVERY_NO_ROOM = "DELIVERY_NO_ROOM"
#: The status of a delivery whose recipient holds no seat.
DELIVERY_NO_SEAT = "DELIVERY_NO_SEAT"
#: The status of a delivery refused by the MEASURED member cap (Q3).
DELIVERY_MEMBER_CAP = "DELIVERY_MEMBER_CAP"
#: The status of a delivery whose append was refused (a bounce).
DELIVERY_APPEND_REFUSED = "DELIVERY_APPEND_REFUSED"


@dataclass
class DeliveryOutcome:
    """What the delivery did — and, on failure, the TYPED status."""

    delivered: bool = False
    status: str = "DELIVERY_APPEND_REFUSED"
    reason: str = ""
    recipient_instance_id: str | None = None
    member_name: str | None = None
    room_id: str | None = None

    @property
    def failed(self) -> bool:
        """True when the delivery did NOT land."""
        return not self.delivered


def resolve_live_ari(
    engine: Any,
    *,
    now: datetime | None = None,
    max_idle_seconds: int = LIVE_RECENCY_SECONDS,
) -> str | None:
    """The MOST RECENT LIVE ari instance id, or ``None``.

    LIVENESS, NOT MEMBERSHIP: the status must be a live one and
    ``last_activity_at`` must be within the recency bound.  An instance
    that never acted (``last_activity_at IS NULL``) is not live.
    """
    from sqlmodel import Session, select  # noqa: PLC0415

    from daemon.repositories.instance.models import Instance  # noqa: PLC0415

    moment = now or datetime.now(timezone.utc)
    cutoff = moment - timedelta(seconds=int(max_idle_seconds))
    try:
        with Session(engine) as session:
            rows = session.exec(
                select(Instance)
                .where(Instance.agent_id == "ari")
                .where(Instance.status.in_(LIVE_STATUSES))
                .where(Instance.last_activity_at.is_not(None))
            ).all()
    except Exception:  # noqa: BLE001 — an unreadable table means NO recipient
        return None
    live: list[tuple[datetime, str]] = []
    for row in rows:
        activity = row.last_activity_at
        if activity is None:
            continue
        if activity.tzinfo is None:
            activity = activity.replace(tzinfo=timezone.utc)
        if activity < cutoff:
            continue
        live.append((activity, str(row.instance_id)))
    if not live:
        return None
    live.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return live[0][1]


def _member_name_for(room_repo: Any, room_id: str, instance_id: str) -> str | None:
    """The instance's ACTIVE member name in the room, or ``None``."""
    try:
        members = room_repo.list_members(room_id=room_id)
    except Exception:  # noqa: BLE001 — an unreadable roster means NO SEAT
        return None
    for member in members or []:
        if str(member.get("instance_id") or "") != str(instance_id):
            continue
        if str(member.get("state") or "active") != "active":
            continue
        name = member.get("member_name")
        return str(name) if name else None
    return None


def _find_ari_room(room_repo: Any) -> dict[str, Any] | None:
    """The ONE active ari room, or ``None``."""
    try:
        room = room_repo.find_active_system_room_by_kind("ari_room")
    except Exception:  # noqa: BLE001 — an unreadable room table is NO ROOM
        return None
    if room:
        return room
    try:
        return room_repo.get_system_room(
            _SYSTEM_ROOM_SCOPE, "ari_room", ARI_ROOM_NAME
        )
    except Exception:  # noqa: BLE001
        return None


#: The sentinel scope key of the global system room
#: (``daemon/repositories/room/models.py`` — ``SYSTEM_ROOM_TREE_SCOPE_ID``).
_SYSTEM_ROOM_SCOPE = "SYSTEM"


def _cap_failure(exc: BaseException) -> bool:
    """Is this failure the MEASURED member-cap refusal?"""
    text = "%s: %s" % (type(exc).__name__, exc)
    return "MemberCap" in text or "member cap" in text.lower()


async def deliver_to_room(
    *,
    room_service: Any,
    engine: Any,
    text: str,
    author_instance_id: str,
    author_name: str = "futurer-sweep",
    now: datetime | None = None,
) -> DeliveryOutcome:
    """Post the sweep's advice to the Ari room — NEVER raising.

    The recipient is resolved by liveness; the seat is checked and
    re-asserted; ANY failure is a TYPED STATUS.  The advice is already
    persisted on the board when this runs, so a failure here never loses
    the advice.
    """
    # LIVENESS FIRST: the recipient is resolved before the room is even
    # looked up — a missing live recipient is a stronger statement than a
    # missing room, and the roster's membership decides neither.
    recipient = resolve_live_ari(engine, now=now)
    if not recipient:
        return DeliveryOutcome(
            status=DELIVERY_NO_LIVE_RECIPIENT,
            reason="no live ari instance within the recency bound",
        )

    room_repo = getattr(room_service, "_repo", None)
    if room_repo is None:
        return DeliveryOutcome(
            status=DELIVERY_NO_ROOM, reason="the room service carries no repository"
        )

    room = await asyncio.to_thread(_find_ari_room, room_repo)
    if not room:
        return DeliveryOutcome(
            status=DELIVERY_NO_ROOM,
            reason="the ari room was not found",
            recipient_instance_id=recipient,
        )
    room_id = str(room.get("room_id") or "")

    member_name = await asyncio.to_thread(_member_name_for, room_repo, room_id, recipient)
    if not member_name:
        # The seat is missing (spawn auto-join is Ari-only and best-effort).
        # Re-assert it; a cap refusal is the MEASURED cross-lane constraint.
        try:
            await room_service.rejoin_room(
                room_id=room_id,
                instance_id=recipient,
                joiner_tree_root=None,
                agent_id="ari",
                allow_insert=True,
            )
        except Exception as exc:  # noqa: BLE001 — a refusal is DATA
            status = (
                DELIVERY_MEMBER_CAP
                if _cap_failure(exc)
                else DELIVERY_NO_SEAT
            )
            return DeliveryOutcome(
                status=status,
                reason="%s: %s" % (type(exc).__name__, exc),
                recipient_instance_id=recipient,
                room_id=room_id,
            )
        member_name = await asyncio.to_thread(
            _member_name_for, room_repo, room_id, recipient
        )
        if not member_name:
            return DeliveryOutcome(
                status=DELIVERY_NO_SEAT,
                reason="the recipient holds no active seat in the ari room",
                recipient_instance_id=recipient,
                room_id=room_id,
            )

    try:
        await room_service.append_message(
            room_id=room_id,
            author_instance_id=author_instance_id,
            author_name=author_name,
            text_body=text,
            tagged_members=[member_name],
            addressed_members=[member_name],
        )
    except Exception as exc:  # noqa: BLE001 — a bounce is DATA
        status = (
            DELIVERY_MEMBER_CAP
            if _cap_failure(exc)
            else DELIVERY_APPEND_REFUSED
        )
        return DeliveryOutcome(
            status=status,
            reason="%s: %s" % (type(exc).__name__, exc),
            recipient_instance_id=recipient,
            member_name=member_name,
            room_id=room_id,
        )
    return DeliveryOutcome(
        delivered=True,
        status=DELIVERED,
        recipient_instance_id=recipient,
        member_name=member_name,
        room_id=room_id,
    )


def deliver_to_room_sync(**kwargs: Any) -> DeliveryOutcome:
    """The synchronous wrapper — for a sync caller (the writer's path)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(deliver_to_room(**kwargs))

    # Called from inside a running loop: run the delivery on its own
    # thread so the tick is never blocked by the room's locks.
    import concurrent.futures  # noqa: PLC0415

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(
            asyncio.run, deliver_to_room(**kwargs)
        ).result()
