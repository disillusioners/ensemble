"""The ``room_created`` lifecycle broadcast carries REAL ids (M15).

The narrow source exception of the ari-room rebuild's M5 module
(anomaly ``cfc83459`` — PRE-EXISTING since 2026-11-16, surfaced by
M3's create-audited-channel leg).

``RoomChatService.create_room`` reads the three ids it broadcasts off
the repository's return value — but ``RoomRepository.create_room``
returns the PAIR ``{"room": {...}, "owner_member": {...}}``
(``repository.py``), so every one of those reads was ``""`` and the
``room_created`` SSE broadcast has carried EMPTY ids since it landed.

With ``room_join`` now CREATING channels (the contract: "that create
is audited"), an empty-id broadcast is an audit hole on a live path:
an operator watching the SSE room channel saw a ``room_created`` event
with no room id to act on.

THE PIN (this file): a real ``RoomChatService.create_room`` over a
file-backed SQLite engine with a RECORDING lifecycle notifier ⇒ the
``room_created`` event carries the REAL ``room_id`` /
``tree_root_id`` / ``owner_instance_id`` and NOT the room name (the
content-free rule is load-bearing: the name never rides the SSE
channel).

MUTANT M15 — "the broadcast reads the OUTER pair": revert the fix in
``daemon/repositories/room/service.py`` (read ``room.get("room_id")``
off the outer pair instead of the nested ``room`` payload) ⇒ the
``room_id`` / ``tree_root_id`` / ``owner_instance_id`` assertions below
go RED on the empty ids. The pin therefore has teeth: it fails on the
revert, not only on an absent feature.
"""

from __future__ import annotations

import asyncio
from typing import Iterator

import pytest
from sqlalchemy.engine import Engine

import daemon.repositories.event.models  # noqa: F401 — register event
import daemon.repositories.instance.models  # noqa: F401 — register instances
from daemon.repositories.room import RoomChatService, RoomRepository
from tests.helpers.room_harness import make_room_engine


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_created_broadcast.db")
    yield eng
    eng.dispose()


class _Recorder:
    """The recording lifecycle notifier — the manager's SSE seam shape."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def __call__(self, *, room_id: str, kind: str, data: dict) -> None:
        self.calls.append({"room_id": room_id, "kind": kind, "data": dict(data)})

    def of_kind(self, kind: str) -> list[dict]:
        return [c for c in self.calls if c["kind"] == kind]


def test_the_room_created_broadcast_carries_the_real_ids(engine):
    """M15 — the ``room_created`` broadcast carries the REAL ids.

    The repository returns the PAIR ``{"room": ..., "owner_member":
    ...}``; the broadcast must read the NESTED room payload. Reverting
    the fix empties all three ids ⇒ this assertion goes RED."""
    svc = RoomChatService(engine)
    recorder = _Recorder()
    svc.set_lifecycle_notifier(recorder)

    created = asyncio.run(
        svc.create_room(
            name="scene-3",
            tree_root_id="tree-root-1",
            owner_instance_id="ari-child",
            owner_member_name="producer",
            owner_agent_id="ari",
        )
    )

    # The service's own return shape is UNCHANGED (the outer pair) —
    # the fix touched the BROADCAST, not the contract.
    assert "room" in created and "owner_member" in created, created
    room_id = created["room"]["room_id"]
    assert room_id, created

    broadcasts = recorder.of_kind("room_created")
    assert len(broadcasts) == 1, recorder.calls
    event = broadcasts[0]

    # The event's own room id (the SSE channel the event rides) ...
    assert event["room_id"] == room_id, event
    # ... and the payload's three ids — the M15 teeth.
    assert event["data"]["room_id"] == room_id, event
    assert event["data"]["tree_root_id"] == "tree-root-1", event
    assert event["data"]["owner_instance_id"] == "ari-child", event

    # NOTHING is empty: the three ids are exactly the room's own.
    for key in ("room_id", "tree_root_id", "owner_instance_id"):
        assert event["data"][key], (key, event)


def test_the_broadcast_never_carries_the_room_name(engine):
    """The content-free rule is load-bearing: the room NAME never rides
    the SSE channel (the F-3 rule the broadcast was minted under)."""
    svc = RoomChatService(engine)
    recorder = _Recorder()
    svc.set_lifecycle_notifier(recorder)

    asyncio.run(
        svc.create_room(
            name="secret-channel-name",
            tree_root_id="tree-root-2",
            owner_instance_id="ari-2",
            owner_member_name="producer",
            owner_agent_id="ari",
        )
    )

    broadcasts = recorder.of_kind("room_created")
    assert len(broadcasts) == 1, recorder.calls
    event = broadcasts[0]
    blob = repr(event)
    assert "secret-channel-name" not in blob, event
    # The name is not a payload key either.
    assert "name" not in event["data"], event
    assert set(event["data"]) == {
        "room_id",
        "tree_root_id",
        "owner_instance_id",
    }, event


def test_a_default_channel_create_broadcasts_its_sentinel_ids(engine):
    """The default channel's create broadcasts the SENTINEL scope —
    the machinery materializes it through the SAME producer, and its
    broadcast must be as truthful as a topic channel's."""
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )
    from daemon.services.room_feature import DEFAULT_CHANNEL_NAME

    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    recorder = _Recorder()
    svc.set_lifecycle_notifier(recorder)

    created = asyncio.run(
        svc.create_room(
            name=DEFAULT_CHANNEL_NAME,
            tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_member_name="system",
            owner_agent_id="ari",
            system_kind=SYSTEM_ROOM_KIND_ARI,
        )
    )
    room_id = created["room"]["room_id"]
    broadcasts = recorder.of_kind("room_created")
    assert len(broadcasts) == 1, recorder.calls
    event = broadcasts[0]
    assert event["room_id"] == room_id, event
    assert event["data"]["room_id"] == room_id, event
    assert event["data"]["tree_root_id"] == SYSTEM_ROOM_TREE_SCOPE_ID, event
    assert event["data"]["owner_instance_id"] == SYSTEM_ROOM_TREE_SCOPE_ID, event


def test_a_notifier_fault_never_fails_the_create(engine):
    """The broadcast stays BEST-EFFORT: a notifier fault never fails the
    create (the observability-must-not-break-mutation rule). The fix
    did not change that posture."""
    svc = RoomChatService(engine)

    async def _boom(*, room_id: str, kind: str, data: dict) -> None:
        raise RuntimeError("injected notifier fault")

    svc.set_lifecycle_notifier(_boom)

    created = asyncio.run(
        svc.create_room(
            name="scene-4",
            tree_root_id="tree-root-3",
            owner_instance_id="ari-3",
            owner_member_name="producer",
            owner_agent_id="ari",
        )
    )
    assert created["room"]["room_id"], created
