"""The LIVE DELIVERY route for the futurer sweep (re-derived).

Posts the sweep's advice to the Ari room through the room SERVICE seam
(``RoomChatService.append_message``), mirroring ``rag_health_delivery``.
The board note is the HOME OF RECORD; the room post is best-effort and
NEVER raises — every failure is a TYPED status.

THE WAKE (the ari-room rebuild, design §0.6 / §2.8, D-ARR-9)
------------------------------------------------------------
MEASURED at the lane's base: the service-level ``append_message`` only
WRITES the row — ``route_post`` is called from exactly one place (the
``room_post`` tool) — so the sweep's ``tagged_members=[<live ari>]``
reached NOBODY: the tag would surface only on the seat's next turn.
The delivery lane's system-producer seam
(``RoomDeliveryService.deliver_system_tagged_post``) appends AND routes
(the SAME lane machinery a hand-written ``@name`` post uses: it resolves
the target's seat — granting one to a live Ari that holds none — and
interrupts it). This module calls that seam DUCK-TYPED (never imported
by name, never assumed to exist): when a delivery service carrying the
seam is threaded in, the seam is the ONE post; when it is not (tests, a
bare engine, an older delivery service), today's append-only behaviour
runs byte-identically. The seam is strictly ADDITIVE: a seam fault falls
back to the append so the durable row is still written (the log is not
a UI), and the status vocabulary is unchanged — the new ``routed`` field
(``None`` = not attempted) and the ``reason`` text carry the truth.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

try:  # top-level so tests can patch ``daemon.services.futurer_sweep.delivery.RoomChatService``
    from daemon.repositories.room.service import RoomChatService
except Exception:  # noqa: BLE001 — degrades to no room service
    RoomChatService = None  # type: ignore[assignment]

try:
    from daemon.services.joined_room_context import SYSTEM_ROOM_KIND_ARI
except Exception:  # noqa: BLE001
    SYSTEM_ROOM_KIND_ARI = "ari_room"

__all__ = [
    "DELIVERED",
    "DELIVERY_APPEND_REFUSED",
    "DELIVERY_NO_LIVE_ARI",
    "DELIVERY_NO_ROOM",
    "DELIVERY_STATUSES",
    "LIVE_RECENCY_SECONDS",
    "LIVE_STATUSES",
    "ROOM_AUTHOR_INSTANCE_ID",
    "ROOM_AUTHOR_NAME",
    "SYSTEM_TAGGED_POST_SEAM",
    "TAG_REACHED_OUTCOMES",
    "DeliveryOutcome",
    "deliver_to_room",
    "resolve_live_ari",
]

LIVE_STATUSES: tuple[str, ...] = (
    "running",
    "waiting",
    "waiting_children",
    "queued",
    "idle",
)

LIVE_RECENCY_SECONDS = 3600

DELIVERED = "DELIVERED"
DELIVERY_NO_LIVE_ARI = "DELIVERY_NO_LIVE_ARI"
# Compatibility alias for the dead lane's vocabulary.
DELIVERY_NO_LIVE_RECIPIENT = DELIVERY_NO_LIVE_ARI
DELIVERY_NO_ROOM = "DELIVERY_NO_ROOM"
DELIVERY_APPEND_REFUSED = "DELIVERY_APPEND_REFUSED"

#: The sweep's status vocabulary — PINNED (tests assert the exact
#: tuple). Additive fields go on the outcome, never a new member here.
DELIVERY_STATUSES: tuple[str, ...] = (
    DELIVERED,
    DELIVERY_NO_LIVE_ARI,
    DELIVERY_NO_ROOM,
    DELIVERY_APPEND_REFUSED,
)

ROOM_AUTHOR_NAME = "futurer-sweep"
ROOM_AUTHOR_INSTANCE_ID = "00000000-0000-0000-0000-futurersweep0"

#: The delivery lane's system-producer seam — looked up by NAME on the
#: delivery service (duck-typed: this module never imports
#: ``daemon.services.room_delivery`` and never assumes the seam exists).
SYSTEM_TAGGED_POST_SEAM = "deliver_system_tagged_post"

#: The tag-lane outcomes through which the delivery lane REACHES the
#: seat — the lane's own vocabulary (``room_delivery._lane_outcome``):
#: an INJECTION into a running seat's turn, a REVIVE of a sleeping
#: seat, or the ENQUEUE family (idle / queued / waiting — the post waits
#: for the seat's next dispatch). Every other outcome (``proposal`` — a
#: bounce; ``parked_paused``; ``deferred_cursor``; ``routed`` — a held
#: ``to:``) is NOT a delivery, and ``routed`` reports ``False`` for it.
TAG_REACHED_OUTCOMES: frozenset[str] = frozenset(
    {"injected", "enqueued", "revived"}
)


@dataclass
class DeliveryOutcome:
    delivered: bool = False
    status: str = DELIVERY_APPEND_REFUSED
    reason: str = ""
    recipient_instance_id: str | None = None
    room_id: str | None = None
    message: str = ""
    # ADDITIVE (D-ARR-9): was the tag ROUTED to the live seat by the
    # delivery seam? ``None`` = not attempted (the append-only path —
    # no delivery service was threaded in); ``True`` = the seam's tag
    # lane reached the seat; ``False`` = the seam ran (or faulted) and
    # the seat was NOT reached. A default keeps every construction
    # that predates the field working.
    routed: bool | None = None

    @property
    def failed(self) -> bool:
        return not self.delivered


def _system_tagged_seam(delivery_service: Any) -> Any | None:
    """The delivery service's system-producer seam, or ``None``.

    Duck-typed by design (D-ARR-9): the attribute is looked up by NAME
    and must be callable. ``None`` (no service, an older service, a
    service without the seam) means "keep the append-only path" — the
    caller never imports the delivery module and never assumes.
    """
    if delivery_service is None:
        return None
    seam = getattr(delivery_service, SYSTEM_TAGGED_POST_SEAM, None)
    return seam if callable(seam) else None


def _outcome_from_routing_summary(
    summary: Any,
    *,
    room_id: str,
    recipient: str,
    message: str,
) -> DeliveryOutcome:
    """Fold the seam's routing summary into the sweep's typed outcome.

    The seam returns the lane's published summary shape
    (``tag_outcomes`` / ``addressed_outcomes`` / ``warnings``). The
    ``routed`` truth is read off ``tag_outcomes`` only (the sweep tags;
    it never addresses): ``True`` iff at least one tag outcome REACHED
    the seat (:data:`TAG_REACHED_OUTCOMES`). The ``reason`` names every
    outcome (and its refusal token) so the board note's status line can
    say what actually happened. The row IS written at this point (the
    seam appended it), so ``delivered`` is ``True`` whatever the lane
    did — a bounce is a delivery fact, not an append failure.
    """
    tag_outcomes: list[dict[str, Any]] = [
        entry
        for entry in ((summary or {}).get("tag_outcomes") if isinstance(summary, dict) else []) or []
        if isinstance(entry, dict)
    ]
    reached = [
        str(entry.get("outcome") or "")
        for entry in tag_outcomes
        if str(entry.get("outcome") or "") in TAG_REACHED_OUTCOMES
    ]
    routed = bool(reached)
    if not tag_outcomes:
        detail = "the tag lane produced no outcome for the target"
    else:
        detail = ", ".join(
            str(entry.get("outcome") or "deferred_cursor")
            + (f" [{entry.get('reason')}]" if entry.get("reason") else "")
            for entry in tag_outcomes
        )
    reason = (
        "posted to the system ari room; tag "
        + ("routed" if routed else "NOT routed")
        + f" ({detail})"
    )
    return DeliveryOutcome(
        delivered=True,
        status=DELIVERED,
        reason=reason,
        recipient_instance_id=recipient,
        room_id=room_id,
        message=message,
        routed=routed,
    )


async def _deliver_through_seam(
    seam: Any,
    *,
    room_id: str,
    author_instance_id: str,
    author_name: str,
    text_body: str,
    recipient: str,
) -> tuple[DeliveryOutcome | None, str | None]:
    """Run the seam; NEVER raise.

    Returns ``(outcome, None)`` when the seam answered (the row is
    written and routed per its summary), or ``(None, fault)`` when it
    FAULTED — the caller then falls back to the append-only path so the
    durable row is still written, and ``fault`` names the exception
    TYPE only (no message text — the house's safe-logging posture).
    """
    try:
        summary = await seam(
            room_id=room_id,
            author_instance_id=author_instance_id,
            author_name=author_name,
            text_body=text_body,
            tagged_instance_ids=[recipient],
        )
    except Exception as exc:  # noqa: BLE001 — never propagate out of the delivery leg
        fault = type(exc).__name__
        logger.warning(
            "futurer-sweep room delivery: the system-tagged seam faulted "
            "(%s) — falling back to the append-only post",
            fault,
        )
        return None, fault
    return (
        _outcome_from_routing_summary(
            summary, room_id=room_id, recipient=recipient, message=text_body
        ),
        None,
    )


def resolve_live_ari(
    engine: Any,
    *,
    now: datetime | None = None,
    max_idle_seconds: int = LIVE_RECENCY_SECONDS,
) -> str | None:
    """The MOST RECENT LIVE ari instance id, or ``None``."""
    try:
        from sqlmodel import Session, select  # noqa: PLC0415

        from daemon.repositories.instance.models import Instance  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None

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
    except Exception:  # noqa: BLE001
        return None
    live: list[tuple[datetime, str]] = []
    for row in rows or []:
        activity = getattr(row, "last_activity_at", None)
        if activity is None:
            continue
        if getattr(activity, "tzinfo", None) is None:
            activity = activity.replace(tzinfo=timezone.utc)
        if activity < cutoff:
            continue
        live.append((activity, str(getattr(row, "instance_id", "") or "")))
    if not live:
        return None
    live.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return live[0][1] or None


async def deliver_to_room(
    engine: Any = None,
    message: Any = None,
    *,
    text: Any = None,
    room_service: Any = None,
    delivery_service: Any = None,
    author_instance_id: str | None = None,
    author_name: str | None = None,
    now: datetime | None = None,
    recipient_instance_id: str | None = None,
    body: Any = None,
    **kwargs: Any,
) -> DeliveryOutcome:
    """Post the sweep's advice to the Ari room — NEVER raising.

    ``room_service`` is the manager's ``RoomChatService`` (built from the
    engine when absent); ``delivery_service`` is the manager's
    ``RoomDeliveryService`` (D-ARR-9). With a delivery service that
    carries the system-tagged seam, the seam is the ONE post — it
    appends the row AND routes the tag, so the most recent live Ari is
    INTERRUPTED by the same lane machinery a hand-written ``@name`` post
    uses. Without it, the append-only path runs exactly as before (the
    row is written; nobody is woken; ``routed`` stays ``None``).
    """
    # Accept message under several keyword aliases.
    if message is None:
        message = text if text is not None else body
    if message is None and "text_body" in kwargs:
        message = kwargs.pop("text_body")
    if message is None:
        message = kwargs.pop("msg", None)
    message = "" if message is None else str(message)

    # engine may have been passed under a different kwarg
    if engine is None:
        engine = kwargs.pop("eng", None) or kwargs.pop("db_engine", None)

    if recipient_instance_id is None:
        recipient_instance_id = kwargs.pop("recipient", None)

    if room_service is None:
        room_service = kwargs.pop("service", None)

    if delivery_service is None:
        delivery_service = kwargs.pop("delivery", None)

    if author_instance_id is None:
        author_instance_id = kwargs.pop("author_instance", None)

    recipient = recipient_instance_id
    if not recipient and engine is not None:
        recipient = resolve_live_ari(engine, now=now)
    if not recipient:
        return DeliveryOutcome(
            delivered=False,
            status=DELIVERY_NO_LIVE_ARI,
            reason="no live ari instance within the recency bound",
            message=message,
        )

    svc = room_service
    if svc is None and engine is not None:
        if RoomChatService is None:
            return DeliveryOutcome(
                delivered=False,
                status=DELIVERY_NO_ROOM,
                reason="room service unavailable",
                recipient_instance_id=recipient,
                message=message,
            )
        try:
            svc = RoomChatService(engine)
        except Exception as exc:  # noqa: BLE001
            return DeliveryOutcome(
                delivered=False,
                status=DELIVERY_NO_ROOM,
                reason=f"{type(exc).__name__}: {exc}",
                recipient_instance_id=recipient,
                message=message,
            )

    repo = getattr(svc, "_repo", None) if svc is not None else None
    if repo is None:
        return DeliveryOutcome(
            delivered=False,
            status=DELIVERY_NO_ROOM,
            reason="the room service carries no repository",
            recipient_instance_id=recipient,
            message=message,
        )

    room = None
    try:
        room = await asyncio.to_thread(
            repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
        )
    except Exception:  # noqa: BLE001
        room = None
    if not room:
        # fallback: try a direct get_system_room if present
        try:
            if hasattr(repo, "get_system_room"):
                room = await asyncio.to_thread(
                    repo.get_system_room, "SYSTEM", SYSTEM_ROOM_KIND_ARI, "ari-room"
                )
        except Exception:  # noqa: BLE001
            room = None
    if not room:
        return DeliveryOutcome(
            delivered=False,
            status=DELIVERY_NO_ROOM,
            reason="the ari room was not found",
            recipient_instance_id=recipient,
            message=message,
        )
    room_id = str(room.get("room_id") or room.get("id") or "")
    if not room_id:
        return DeliveryOutcome(
            delivered=False,
            status=DELIVERY_NO_ROOM,
            reason="the ari room carries no room id",
            recipient_instance_id=recipient,
            message=message,
        )

    author_iid = author_instance_id or ROOM_AUTHOR_INSTANCE_ID
    author_nm = author_name or ROOM_AUTHOR_NAME

    # THE WAKE (D-ARR-9): the delivery lane's system-producer seam is
    # the ONE post when it is available — it resolves (or grants) the
    # target's seat, appends the row with the resolved member NAMES and
    # routes it, so the tagged live Ari is interrupted. A seam fault
    # falls through to the append-only path below: the durable row is
    # still written (the log is not a UI), ``routed`` reports False.
    seam_fault: str | None = None
    seam = _system_tagged_seam(delivery_service)
    if seam is not None:
        seam_outcome, seam_fault = await _deliver_through_seam(
            seam,
            room_id=room_id,
            author_instance_id=author_iid,
            author_name=author_nm,
            text_body=message,
            recipient=recipient,
        )
        if seam_outcome is not None:
            return seam_outcome

    try:
        from daemon.repositories.room.models import RoomMessageKind  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        class RoomMessageKind:  # type: ignore[no-redef]
            MESSAGE = "message"

    try:
        result = await svc.append_message(
            room_id=room_id,
            author_instance_id=author_iid,
            author_name=author_nm,
            text_body=message,
            kind=getattr(RoomMessageKind, "MESSAGE", "message").value
            if hasattr(getattr(RoomMessageKind, "MESSAGE", "message"), "value")
            else getattr(RoomMessageKind, "MESSAGE", "message"),
            tagged_members=[recipient],
        )
    except Exception as exc:  # noqa: BLE001
        return DeliveryOutcome(
            delivered=False,
            status=DELIVERY_APPEND_REFUSED,
            reason=f"{type(exc).__name__}: {exc}",
            recipient_instance_id=recipient,
            room_id=room_id,
            message=message,
            routed=False if seam_fault else None,
        )
    if seam_fault:
        # The seam faulted and the append rescued the row: delivered,
        # NOT routed, and the reason names the fault TYPE.
        return DeliveryOutcome(
            delivered=True,
            status=DELIVERED,
            reason=(
                "posted to the system ari room (append only — the tag was "
                f"NOT routed: the delivery seam faulted with {seam_fault})"
            ),
            recipient_instance_id=recipient,
            room_id=room_id,
            message=message,
            routed=False,
        )
    return DeliveryOutcome(
        delivered=True,
        status=DELIVERED,
        reason=(
            "posted to the system ari room (append only — no delivery "
            "service was available, the tag was not routed)"
        ),
        recipient_instance_id=recipient,
        room_id=room_id,
        message=message,
        routed=None,
    )


def deliver_to_room_sync(**kwargs: Any) -> DeliveryOutcome:
    """Synchronous wrapper around :func:`deliver_to_room`."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = None
    if loop is None or not loop.is_running():
        return asyncio.run(deliver_to_room(**kwargs))
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, deliver_to_room(**kwargs)).result()
