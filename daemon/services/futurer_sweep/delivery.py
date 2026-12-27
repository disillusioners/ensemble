"""The LIVE DELIVERY route for the futurer sweep (re-derived).

Posts the sweep's advice to the Ari room through the room SERVICE seam
(``RoomChatService.append_message``), mirroring ``rag_health_delivery``.
The board note is the HOME OF RECORD; the room post is best-effort and
NEVER raises — every failure is a TYPED status.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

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

DELIVERY_STATUSES: tuple[str, ...] = (
    DELIVERED,
    DELIVERY_NO_LIVE_ARI,
    DELIVERY_NO_ROOM,
    DELIVERY_APPEND_REFUSED,
)

ROOM_AUTHOR_NAME = "futurer-sweep"
ROOM_AUTHOR_INSTANCE_ID = "00000000-0000-0000-0000-futurersweep0"


@dataclass
class DeliveryOutcome:
    delivered: bool = False
    status: str = DELIVERY_APPEND_REFUSED
    reason: str = ""
    recipient_instance_id: str | None = None
    room_id: str | None = None
    message: str = ""

    @property
    def failed(self) -> bool:
        return not self.delivered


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
    author_instance_id: str | None = None,
    author_name: str | None = None,
    now: datetime | None = None,
    recipient_instance_id: str | None = None,
    body: Any = None,
    **kwargs: Any,
) -> DeliveryOutcome:
    """Post the sweep's advice to the Ari room — NEVER raising."""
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

    try:
        from daemon.repositories.room.models import RoomMessageKind  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        class RoomMessageKind:  # type: ignore[no-redef]
            MESSAGE = "message"

    try:
        result = await svc.append_message(
            room_id=room_id,
            author_instance_id=author_instance_id or ROOM_AUTHOR_INSTANCE_ID,
            author_name=author_name or ROOM_AUTHOR_NAME,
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
        )
    return DeliveryOutcome(
        delivered=True,
        status=DELIVERED,
        reason="posted to the system ari room",
        recipient_instance_id=recipient,
        room_id=room_id,
        message=message,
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
