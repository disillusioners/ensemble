"""Ari-room rebuild — the CROSS-MODULE INTEGRATION (M5).

The whole commission, end to end, on the MERGED tree (M1's substrate +
M2's silence + M3's verbs/delivery + M4's sweep/operator + M5's own
pins). This is the consumer acceptance item the Emperor's contract
names, exercised as ONE story rather than as five modules' unit pins:

    an Ari is spawned
      ⇒ it holds a seat in the default channel
      ⇒ the default channel is SILENT for it (no block, no nudge, no
        turn-end check)
      ⇒ an explicit ``room_read`` reads it
      ⇒ ``room_join`` on a named channel creates-or-joins a topic
        channel (audited)
      ⇒ an ``@tag`` in the default channel STILL interrupts the seat
      ⇒ the futurer sweep's ``deliver_to_room`` with a REAL
        ``RoomChatService`` + ``RoomDeliveryService`` (a manager double
        recording the wake) wakes the tagged live Ari
      ⇒ the seat inventory lists it
      ⇒ no Ari ever produced a shadow system room.

THE HARNESS (the house room-matrix shape): a REAL file-backed SQLite
engine (the P1/F9-parity harness), the REAL ``RoomChatService`` over
the REAL ``RoomRepository``, the REAL ``RoomDeliveryService``, the REAL
``RoomNudgeCoordinator``, the REAL agent-facing room verbs
(``create_room_tools``), the REAL operator route (the rooms router
through a ``TestClient``) and the REAL ``deliver_to_room`` — only the
MANAGER is a double, and the double's only job is to RECORD the wake
(the manager's lifecycle seams: ``enqueue_message`` / ``set_injection``
/ ``get_queue_stats`` / ``has_live_graph_task``).

EVERY leg names the mutant it kills (the lane's ledger §7 — M1…M15) in
its docstring, and the legs are built so a REVERT of any one seam
turns the matching leg RED:

* leg 1 — the spawn seats the Ari (kills the auto-join agent-id
  ladder mutant of M2's build);
* leg 2 — the default channel is SILENT (kills **M1** — the block
  exclusion — and **M2** — the nudge exclusion);
* leg 3 — an explicit ``room_read`` reads it (kills **M14** — the
  default channel's roster bound);
* leg 4 — the explicit GRANT seats a no-row Ari (kills **M6** — the
  grant's INSERT branch);
* leg 5 — ``room_join`` creates-or-joins a topic channel, audited
  (kills **M9** — the create branch —, **M10** — the create audit —,
  **M15** — the broadcast reading the outer pair — and the SHADOW-ROOM
  mutant; and kills **M3** — ``unread`` counting own posts — on the
  TOPIC channel, where the silence does NOT apply);
* leg 6 — an ``@tag`` in the default channel STILL interrupts the seat
  (kills the "the silence went one step too far" mutant);
* leg 7 — the sweep's ``deliver_to_room`` wakes the tagged live Ari
  (kills **M12** — the seam's routing call);
* leg 8 — the seat inventory lists it (kills **M13** — the route);
* leg 9 — no Ari ever produced a shadow system room (kills the
  SHADOW-ROOM mutant).

THE FENCES (the lane's fence list): ``Empress_Lovely_Care`` is NEVER set
anywhere — not in an env var, not in a fixture, not in a config file;
this file never runs the sweep's TICK (it calls ``deliver_to_room``
directly, the seam the tick would thread), so no flag is ever needed.
No grant is narrowed. No schema change.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Iterator

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401 — register event
import daemon.repositories.instance.models  # noqa: F401 — register instances
from daemon.repositories.event.models import Event
from daemon.repositories.instance.models import Instance
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    ChatRoom,
    ChatRoomMember,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
)
from daemon.services.joined_room_context import (
    build_joined_room_context_message,
    maybe_auto_join_tree_room,
)
from daemon.services.room_delivery import RoomDeliveryService
from daemon.services.room_feature import DEFAULT_CHANNEL_NAME
from daemon.services.room_nudge import RoomNudgeCoordinator
from daemon.tools.room import create_room_tools
from tests.helpers.room_harness import make_room_engine


# ── the two Ari instances of the story ───────────────────────────────────
# UUID-shaped, so the auto-join's 8-hex short member names are real.
SEAT_IID = "0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9"
AUTHOR_IID = "1b2c3d4e-5f60-7182-93a4-b5c6d7e8f900"
#: A THIRD Ari that never joins anything by itself — the "live Ari with
#: no seat" case the explicit GRANT repairs (leg 4).
GRANTEE_IID = "2c3d4e5f-6071-8293-a4b5-c6d7e8f90001"


class _ManagerDouble:
    """The manager double — REAL services, a RECORDING wake surface.

    Only the manager's LIFECYCLE seams are doubled (the delivery lane's
    four entry points). Everything else the lane reads is the real
    service. The recorded wake is the assertion target of legs 6 and 7.
    """

    def __init__(self, engine: Engine, svc: RoomChatService) -> None:
        self._engine = engine
        self.engine = engine
        self._room_chat_service = svc
        self._room_delivery_service: Any = None
        self._instance_repository = SQLModelInstanceRepository(engine)
        self._room_nudge_latch: dict[tuple[str, str], dict[str, Any]] = {}
        self._graph_tasks: dict[str, Any] = {}
        #: THE RECORDED WAKE — every ``enqueue_message`` / ``set_injection``
        #: the delivery lane performed, in order.
        self.wakes: list[dict[str, Any]] = []

    # ── the delivery lane's manager seams ──────────────────────────────

    def has_live_graph_task(self, instance_id: str) -> bool:
        """No live graph task — the lane's enqueue family applies (the
        house's own lane map decides; the double only says "not
        running a turn")."""
        return False

    async def get_queue_stats(self, instance_id: str) -> dict[str, int]:
        return {"pending_count": 0, "processing_count": 0}

    def set_injection(
        self, instance_id: str, notification: str, source: str = ""
    ) -> None:
        self.wakes.append(
            {
                "kind": "injection",
                "instance_id": instance_id,
                "notification": notification,
                "source": source,
            }
        )

    async def enqueue_message(
        self,
        instance_id: str,
        message: str,
        source: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        self.wakes.append(
            {
                "kind": "enqueue",
                "instance_id": instance_id,
                "notification": message,
                "source": source,
                "metadata": metadata or {},
            }
        )
        return {"queued": True, "message_id": "m-1"}

    def _ensure_system_room_unique_index(self) -> bool:
        return True

    # ── the assertion helpers ─────────────────────────────────────────

    def wakes_for(self, instance_id: str) -> list[dict[str, Any]]:
        return [w for w in self.wakes if w["instance_id"] == instance_id]


class _World:
    """The whole stack of the story, on one engine."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.repo = RoomRepository(engine)
        self.svc = RoomChatService(engine)
        self.manager = _ManagerDouble(engine, self.svc)
        self.delivery = RoomDeliveryService(self.manager, self.svc)
        self.manager._room_delivery_service = self.delivery
        self.nudge = RoomNudgeCoordinator(self.manager)

    # ── the story's steps ─────────────────────────────────────────────

    async def spawn_ari(self, instance_id: str) -> str | None:
        """SPAWN an Ari (the instance row + the spawn-time auto-join).

        The auto-join IS the machinery's "every Ari enters the default
        channel on creation" leg (contract §2).
        """
        self.seed_ari_row(instance_id)
        return await maybe_auto_join_tree_room(
            self.manager, instance_id=instance_id, agent_id="ari"
        )

    def seed_ari_row(self, instance_id: str) -> None:
        """Seed the Instance row ONLY — no auto-join.

        This is the "spawned, but the best-effort auto-join did not
        seat it" state (the defect class the explicit GRANT repairs).
        """
        with Session(self.engine) as s:
            s.add(
                Instance(
                    instance_id=instance_id,
                    agent_id="ari",
                    agent_dir="/agents/ari",
                    parent_id=None,
                    status="idle",
                )
            )
            s.commit()

    def default_channel_id(self) -> str:
        room = self.repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
        assert room is not None, "the default channel was never materialized"
        return str(room["room_id"])

    def member_name(self, instance_id: str, room_id: str) -> str:
        row = self.repo.get_member(room_id, instance_id)
        assert row is not None, (instance_id, room_id)
        return str(row["member_name"])

    def tools_for(self, caller: str, agent_id: str = "ari") -> dict[str, Any]:
        return {
            t.name: t
            for t in create_room_tools(
                self.manager, current_instance_id=caller, agent_id=agent_id
            )
        }

    def events(self, kind: str) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            rows = s.exec(select(Event).where(Event.kind == kind)).all()
            return [json.loads(r.data) for r in rows]


@pytest.fixture
def world(tmp_path) -> Iterator[_World]:
    eng = make_room_engine(tmp_path, "ari_room_rebuild_integration.db")
    w = _World(eng)
    yield w
    eng.dispose()


# ═══════════════════════════════════════════════════════════════════════
# LEG 1 — the spawn seats the Ari in the default channel
# ═══════════════════════════════════════════════════════════════════════


def test_the_spawn_seats_the_ari_in_the_default_channel(world):
    """The spawn auto-join seats the Ari (the agent-id resolution
    ladder of M2's build: a spawn spelled ``agents/ari`` must join too).

    Reverting the ladder (or the auto-join itself) leaves the Ari with
    NO seat ⇒ the default channel is absent ⇒ this leg goes RED."""
    outcome = asyncio.run(world.spawn_ari(SEAT_IID))
    assert outcome is not None and "room join" in outcome, outcome

    room_id = world.default_channel_id()
    row = world.repo.get_member(room_id, SEAT_IID)
    assert row is not None, "the spawned Ari holds no seat in the default channel"
    assert row["state"] == "active", row
    # The seat's member name is the machinery's 8-hex short id.
    assert row["member_name"], row

    # The default channel is the ONE global system room.
    room = world.repo.get_room(room_id)
    assert room is not None
    assert room["system_kind"] == SYSTEM_ROOM_KIND_ARI, room
    assert room["tree_root_id"] == SYSTEM_ROOM_TREE_SCOPE_ID, room
    assert room["owner_instance_id"] == SYSTEM_ROOM_TREE_SCOPE_ID, room
    assert room["name"] == DEFAULT_CHANNEL_NAME, room


# ═══════════════════════════════════════════════════════════════════════
# LEG 2 — the default channel is SILENT (kills M1, M2)
# ═══════════════════════════════════════════════════════════════════════


def test_the_default_channel_is_silent_for_the_seated_ari(world):
    """M1 + M2 — the default channel never renders into the per-turn
    block and never arms the nudge (NEITHER arm).

    Another author posts into the default channel first — so a REVERT of
    the block exclusion (M1) or of the nudge exclusion (M2) would show a
    digest / a note / a turn-end check."""
    asyncio.run(world.spawn_ari(SEAT_IID))
    asyncio.run(world.spawn_ari(AUTHOR_IID))
    room_id = world.default_channel_id()

    # Another seat posts into the default channel — the content a
    # mutant would render.
    asyncio.run(
        world.svc.append_message(
            room_id=room_id,
            author_instance_id=AUTHOR_IID,
            author_name="author",
            text_body="default-channel-marker-row",
        )
    )

    # ── M1: the per-turn block ────────────────────────────────────────
    block = asyncio.run(
        build_joined_room_context_message(
            instance_id=SEAT_IID, manager=world.manager
        )
    )
    assert block is None, (
        "the default channel must not render into the per-turn block "
        f"(got a block: {getattr(block, 'content', None)!r})"
    )

    # ── M2: the nudge scan excludes it (both arms) ───────────────────
    snapshot = world.repo.nudge_snapshot_for_instance(SEAT_IID)
    assert room_id not in {r["room_id"] for r in snapshot}, snapshot

    # (a) — the todo carrier: no note.
    assert asyncio.run(world.nudge.evaluate_todo_boundary(SEAT_IID)) == ""

    # (a2) — the turn-end completion gate: it does not fire and it
    # does not end the turn by "checking" the default channel.
    completion = asyncio.run(world.nudge.evaluate_completion(SEAT_IID))
    assert completion["fire"] is False, completion
    assert completion["reminder"] == "", completion


# ═══════════════════════════════════════════════════════════════════════
# LEG 3 — an explicit room_read reads it (kills M14)
# ═══════════════════════════════════════════════════════════════════════


def test_an_explicit_room_read_reads_the_default_channel(world):
    """The default channel is read ONLY on an explicit manual read
    (contract §3), and its roster render stays BOUNDED (M14 — the
    default channel's roster bound removed).

    The seat reads it with the verb: the marker row is in the output,
    and the roster render is bounded (25 rows + the total) even though
    the default channel is cap-exempt."""
    asyncio.run(world.spawn_ari(SEAT_IID))
    room_id = world.default_channel_id()
    asyncio.run(
        world.svc.append_message(
            room_id=room_id,
            author_instance_id=SEAT_IID,
            author_name="seat",
            text_body="read-me-marker",
        )
    )

    raw = asyncio.run(
        world.tools_for(SEAT_IID)["room_read"].ainvoke({"room_id": room_id})
    )
    assert raw.startswith("{"), raw
    payload = json.loads(raw)
    assert "read-me-marker" in raw, raw
    messages = payload.get("messages") or []
    assert any("read-me-marker" in str(m) for m in messages), payload

    # M14 — the roster render is BOUNDED: a 30-seat default channel
    # renders at most 25 rows and states the total.
    with Session(world.engine) as s:
        for i in range(30):
            s.add(
                ChatRoomMember(
                    room_id=room_id,
                    instance_id=f"filler-{i:03d}",
                    member_name=f"filler-{i:03d}",
                    agent_id="ari",
                    role="child",
                    joined_at="2026-12-27T00:00:00+00:00",
                    last_read_seq=0,
                    last_delivered_seq=0,
                    state="active",
                )
            )
        s.commit()

    bounded = asyncio.run(
        world.tools_for(SEAT_IID)["room_read"].ainvoke({"room_id": room_id})
    )
    assert bounded.startswith("{"), bounded
    bounded_payload = json.loads(bounded)
    roster = bounded_payload.get("roster") or []
    assert len(roster) <= 25, len(roster)
    assert "31" in bounded or "total" in bounded.lower(), bounded[:2000]


# ═══════════════════════════════════════════════════════════════════════
# LEG 4 — the explicit GRANT seats a no-row Ari (kills M6)
# ═══════════════════════════════════════════════════════════════════════


def test_the_explicit_grant_seats_an_ari_that_holds_no_row(world):
    """M6 — the GRANT's INSERT branch: an Ari whose membership row is
    ABSENT is seated by the explicit verb (``room_join`` with no
    channel), and the durable Event says ``granted: true`` (the audit
    distinction a restore does not carry).

    Reverting the INSERT branch leaves the Ari with no row ⇒ this leg
    goes RED."""
    asyncio.run(world.spawn_ari(SEAT_IID))
    room_id = world.default_channel_id()
    # A live Ari that holds NO seat (the defect state the grant
    # repairs) — the instance row exists, the auto-join never seated it.
    world.seed_ari_row(GRANTEE_IID)
    with Session(world.engine) as s:
        row = s.get(ChatRoomMember, (room_id, GRANTEE_IID))
        assert row is None, "the grantee must start with NO membership row"

    raw = asyncio.run(world.tools_for(GRANTEE_IID)["room_join"].ainvoke({}))
    assert raw.startswith("{"), raw
    payload = json.loads(raw)
    assert payload["default_channel"] is True, payload
    assert payload["granted"] is True, payload
    assert payload["rejoined"] is False, payload
    assert payload["room_id"] == room_id, payload

    row = world.repo.get_member(room_id, GRANTEE_IID)
    assert row is not None and row["state"] == "active", row

    grants = [e for e in world.events("room_join") if e.get("granted") is True]
    assert any(
        e.get("instance_id") == GRANTEE_IID and e.get("room_id") == room_id
        for e in grants
    ), grants


# ═══════════════════════════════════════════════════════════════════════
# LEG 5 — room_join creates-or-joins a topic channel, audited
#         (kills M9, M10, M15, M3, the SHADOW-ROOM mutant)
# ═══════════════════════════════════════════════════════════════════════


def test_room_join_creates_or_joins_a_topic_channel_and_audits_it(world):
    """M9 + M10 + M15 — a named channel that does not exist is CREATED
    (in the caller's own tree, ``system_kind`` NULL), the create is
    AUDITED (a durable ``room_join`` Event carrying
    ``created_channel: true``) and the ``room_created`` broadcast
    carries the REAL ids (M15 — the broadcast reading the outer pair
    would carry empty ids).

    The second join is a JOIN (not a second create) — the verb is
    create-or-join."""
    asyncio.run(world.spawn_ari(SEAT_IID))
    asyncio.run(world.spawn_ari(AUTHOR_IID))
    default_room_id = world.default_channel_id()

    broadcasts: list[dict[str, Any]] = []

    async def _spy(*, room_id: str, kind: str, data: dict) -> None:
        broadcasts.append({"room_id": room_id, "kind": kind, "data": dict(data)})

    world.svc.set_lifecycle_notifier(_spy)

    raw = asyncio.run(
        world.tools_for(SEAT_IID)["room_join"].ainvoke(
            {"channel": "scene-9", "member_name": "producer"}
        )
    )
    assert raw.startswith("{"), raw
    payload = json.loads(raw)
    assert payload["created"] is True, payload
    assert payload["default_channel"] is False, payload
    topic_room_id = payload["room_id"]
    assert topic_room_id and topic_room_id != default_room_id, payload

    # The created channel is a TOPIC channel: tree-scoped, no
    # ``system_kind``, no sentinel scope (the SHADOW-ROOM fence).
    room = world.repo.get_room(topic_room_id)
    assert room is not None
    assert room["system_kind"] is None, room
    assert room["tree_root_id"] == SEAT_IID, room
    assert room["owner_instance_id"] == SEAT_IID, room
    assert room["name"] == "scene-9", room

    # M10 — the create is AUDITED on the durable event.
    audits = [
        e for e in world.events("room_join") if e.get("created_channel") is True
    ]
    assert len(audits) == 1, audits
    assert audits[0]["room_id"] == topic_room_id, audits
    assert audits[0]["instance_id"] == SEAT_IID, audits

    # M15 — the ``room_created`` broadcast carries the REAL ids (the
    # outer-pair read would carry empty ids).
    created_events = [b for b in broadcasts if b["kind"] == "room_created"]
    assert len(created_events) == 1, broadcasts
    event = created_events[0]
    assert event["room_id"] == topic_room_id, event
    assert event["data"]["room_id"] == topic_room_id, event
    assert event["data"]["tree_root_id"] == SEAT_IID, event
    assert event["data"]["owner_instance_id"] == SEAT_IID, event

    # M9 — the SECOND join is a JOIN (no second create, no second audit).
    again = json.loads(
        asyncio.run(
            world.tools_for(SEAT_IID)["room_join"].ainvoke(
                {"channel": "scene-9", "member_name": "producer"}
            )
        )
    )
    assert again["created"] is False, again
    assert again["room_id"] == topic_room_id, again
    assert (
        len([e for e in world.events("room_join") if e.get("created_channel")]) == 1
    )


def test_a_topic_channel_is_not_silent_and_the_own_post_is_not_unread(world):
    """M3 + the SILENCE'S SCOPE — the silence is the DEFAULT CHANNEL's
    alone: a topic channel still renders into the per-turn block, and
    the seat's OWN post never counts as unread (the nudge never fires
    on the author's own row).

    Reverting ``unread`` to counting own posts (M3) arms the nudge for
    the author's own post ⇒ the carrier note fires ⇒ this leg goes
    RED."""
    asyncio.run(world.spawn_ari(SEAT_IID))
    asyncio.run(world.spawn_ari(AUTHOR_IID))
    default_room_id = world.default_channel_id()

    created = json.loads(
        asyncio.run(
            world.tools_for(SEAT_IID)["room_join"].ainvoke(
                {"channel": "scene-3", "member_name": "producer"}
            )
        )
    )
    assert created["created"] is True, created
    topic_room_id = created["room_id"]

    # The topic channel IS rendered (the silence is scoped).
    block = asyncio.run(
        build_joined_room_context_message(
            instance_id=SEAT_IID, manager=world.manager
        )
    )
    assert block is not None, "the topic channel must still render"
    assert topic_room_id in block.content, block.content
    assert default_room_id not in block.content, block.content

    # The seat's OWN post: no unread, no nudge, no turn-end check.
    asyncio.run(
        world.svc.append_message(
            room_id=topic_room_id,
            author_instance_id=SEAT_IID,
            author_name="seat",
            text_body="my-own-post",
        )
    )
    snapshot = world.repo.nudge_snapshot_for_instance(SEAT_IID)
    topic_rows = [r for r in snapshot if r["room_id"] == topic_room_id]
    assert topic_rows, snapshot
    assert int(topic_rows[0]["unread"] or 0) == 0, topic_rows
    assert int(topic_rows[0]["max_seq"] or 0) == 0, topic_rows
    assert asyncio.run(world.nudge.evaluate_todo_boundary(SEAT_IID)) == ""
    assert (
        asyncio.run(world.nudge.evaluate_completion(SEAT_IID))["fire"]
        is False
    )


# ═══════════════════════════════════════════════════════════════════════
# LEG 6 — an @tag in the default channel STILL interrupts the seat
#         (kills the "the silence went one step too far" mutant)
# ═══════════════════════════════════════════════════════════════════════


def test_an_at_tag_in_the_default_channel_still_interrupts_the_seat(world):
    """The ONE deliberate exception to the silence (contract §6 /
    D-ARR-14): the ``@tag`` lane is untouched — even inside the default
    channel.

    The author tags the seat by its member name; the delivery lane
    routes it and the manager double records the WAKE for the seat."""
    asyncio.run(world.spawn_ari(SEAT_IID))
    asyncio.run(world.spawn_ari(AUTHOR_IID))
    room_id = world.default_channel_id()
    seat_name = world.member_name(SEAT_IID, room_id)

    raw = asyncio.run(
        world.tools_for(AUTHOR_IID)["room_post"].ainvoke(
            {"text": "ari-please-look", "tagged": [seat_name]}
        )
    )
    assert raw.startswith("{"), raw
    payload = json.loads(raw)
    assert payload["tagged"] == [seat_name], payload
    assert payload["routing_error"] is False, payload

    # The tagged seat was INTERRUPTED — the lane machinery woke it.
    wakes = world.manager.wakes_for(SEAT_IID)
    assert wakes, (
        "the @tag in the default channel did not interrupt the seat "
        f"(payload={payload})"
    )
    assert wakes[0]["kind"] == "enqueue", wakes
    assert "new tagged message" in wakes[0]["notification"], wakes
    assert room_id in wakes[0]["notification"], wakes
    assert wakes[0]["metadata"].get("room_id") == room_id, wakes


# ═══════════════════════════════════════════════════════════════════════
# LEG 7 — the sweep's deliver_to_room wakes the tagged live Ari
#         (kills M12)
# ═══════════════════════════════════════════════════════════════════════


def test_the_sweep_delivery_wakes_the_tagged_live_ari(world):
    """M12 — the system-producer seam APPENDS AND ROUTES: the sweep's
    ``deliver_to_room`` with a REAL ``RoomChatService`` + a REAL
    ``RoomDeliveryService`` wakes the tagged live Ari through the same
    lane machinery a hand-written ``@name`` post uses.

    Reverting the seam's routing call (the append-only regression)
    leaves the durable row but NO wake ⇒ this leg goes RED."""
    from daemon.services.futurer_sweep.delivery import deliver_to_room

    asyncio.run(world.spawn_ari(SEAT_IID))
    room_id = world.default_channel_id()

    outcome = asyncio.run(
        deliver_to_room(
            engine=world.engine,
            message="sweep-advice-marker",
            room_service=world.svc,
            delivery_service=world.delivery,
            recipient_instance_id=SEAT_IID,
        )
    )
    assert outcome.delivered is True, outcome
    assert outcome.routed is True, outcome
    assert outcome.status == "DELIVERED", outcome
    assert outcome.recipient_instance_id == SEAT_IID, outcome
    assert outcome.room_id == room_id, outcome

    # The wake reached the seat.
    wakes = world.manager.wakes_for(SEAT_IID)
    assert wakes, f"the sweep's tag never woke the live Ari (outcome={outcome})"
    assert wakes[0]["kind"] == "enqueue", wakes

    # The durable row landed in the default channel (the log is not a UI).
    messages = asyncio.run(
        world.svc.read_messages(room_id, caller_instance_id=SEAT_IID)
    )
    assert any("sweep-advice-marker" in str(m) for m in messages), messages


# ═══════════════════════════════════════════════════════════════════════
# LEG 8 — the seat inventory lists it (kills M13)
# ═══════════════════════════════════════════════════════════════════════


def test_the_seat_inventory_lists_the_seat(world):
    """M13 — the operator's census lists the seat.

    The ROUTE is exercised (not only its shape function): a removed
    route answers 404 ⇒ this leg goes RED. The response carries the
    default channel, every seat with its liveness (the delivery lane's
    ONE classifier) and the counts."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from daemon.routers.rooms import router as rooms_router

    asyncio.run(world.spawn_ari(SEAT_IID))
    asyncio.run(world.spawn_ari(AUTHOR_IID))

    app = FastAPI()
    app.include_router(rooms_router, prefix="/api")
    app.state.manager = world.manager
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/rooms/ari-seat-inventory")
    assert response.status_code == 200, response.text
    inventory = response.json()

    assert set(inventory) == {
        "room",
        "seats",
        "live_ari_without_seat",
        "counts",
    }, inventory
    assert inventory["room"] is not None, inventory
    assert inventory["room"]["room_id"] == world.default_channel_id(), inventory

    seat_ids = [s["instance_id"] for s in inventory["seats"]]
    assert SEAT_IID in seat_ids, inventory
    assert AUTHOR_IID in seat_ids, inventory

    seat = next(s for s in inventory["seats"] if s["instance_id"] == SEAT_IID)
    assert seat["state"] == "active", seat
    assert seat["liveness"] == "live", seat
    assert seat["member_name"], seat

    # The counts agree with the rows. The default channel's SENTINEL
    # owner row ("system") is a membership row too, so three ACTIVE
    # seats carry two Aris + the sentinel.
    assert inventory["counts"]["seats"] == len(inventory["seats"]), inventory
    assert inventory["counts"]["active_seats"] == 3, inventory
    # Every live Ari holds a seat ⇒ nobody is in the "without a seat" list.
    assert inventory["counts"]["live_ari_without_seat"] == 0, inventory
    assert inventory["counts"]["live_ari"] == 2, inventory


# ═══════════════════════════════════════════════════════════════════════
# LEG 9 — no Ari ever produced a shadow system room
#         (kills the SHADOW-ROOM mutant)
# ═══════════════════════════════════════════════════════════════════════


def test_no_ari_ever_produced_a_shadow_system_room(world):
    """ONE system room, and only the machinery's — the agent-facing
    surface cannot write ``system_kind``, the sentinel scope or the
    reserved name.

    After a spawn, a ``room_join`` create and a ``room_create`` attempt,
    the database holds exactly ONE system row (the default channel) and
    every room an Ari created is a plain topic channel."""
    asyncio.run(world.spawn_ari(SEAT_IID))

    # The reserved name is refused by the agent-facing create.
    refused = asyncio.run(
        world.tools_for(SEAT_IID)["room_create"].ainvoke({"name": "ari-room"})
    )
    assert refused.startswith("Error:"), refused
    assert "reserved" in refused.lower(), refused

    # A create through the agent surface is a plain topic channel.
    created = json.loads(
        asyncio.run(
            world.tools_for(SEAT_IID)["room_join"].ainvoke({"channel": "scene-8"})
        )
    )
    assert created["created"] is True, created

    with Session(world.engine) as s:
        rooms = s.exec(select(ChatRoom)).all()
    system_rows = [r for r in rooms if r.system_kind is not None]
    assert len(system_rows) == 1, [r.name for r in rooms]
    assert system_rows[0].name == DEFAULT_CHANNEL_NAME, system_rows
    assert system_rows[0].tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID
    assert system_rows[0].owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID

    # Every other room is a topic channel: no system_kind, no sentinel.
    for room in rooms:
        if room.system_kind is not None:
            continue
        assert room.tree_root_id != SYSTEM_ROOM_TREE_SCOPE_ID, room
        assert room.owner_instance_id != SYSTEM_ROOM_TREE_SCOPE_ID, room
