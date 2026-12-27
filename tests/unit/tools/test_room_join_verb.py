"""``room_join`` — the REGISTRATION verb (the eighth room verb, the
Ari-room rebuild's M3 / D-ARR-2).

The Emperor's contract: *"Ari instance must register/join channel
manually. Join channel create new if that channel not exist."* The
verb is the registration model made explicit:

* ``channel`` omitted (or the reserved name ``ari-room``, any case) ⇒
  the DEFAULT channel — the GRANT path (M1's ``grant_room_seat``:
  absent → inserted, LEFT → reactivated, ACTIVE → no-op), Ari-only;
* a NAMED channel ⇒ an ACTIVE, non-system room with that name in the
  caller's OWN tree is JOINED through the ordinary admission — or
  CREATED (audited: a durable ``room_join`` Event carrying
  ``created_channel: true`` + the SSE ``room_created`` broadcast)
  when it does not exist.

Every leg is written against the named mutants of the lane's ledger
(``decisions.md`` §7) — the mutant a leg kills is named in its
docstring:

* **M6** (the grant's INSERT branch removed) — the default-channel
  leg: a live Ari with NO row is seated by the verb;
* **M9** (the create branch removed) — the non-existent-channel leg;
* **M10** (the create audit removed) — the same leg's Event pin;
* the SHADOW-ROOM mutant (an agent surface that writes
  ``system_kind`` / the sentinel scope / the reserved name) — the
  reserved-name leg + the source-level fence pin.

The harness: the REAL ``RoomChatService`` + repository over a
file-backed SQLite engine (the P1 room-matrix harness), the verb
driven through ``create_room_tools`` with a manager stub whose
tree-root seam is the harness's own walk. The default channel is
materialized the way the machinery does (the SENTINEL-owned system
room).
"""

from __future__ import annotations

import ast
import asyncio
import json
import re
from pathlib import Path
from typing import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.event.models import Event
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoom,
    ChatRoomMember,
)
from daemon.repositories.room.membership import (
    RoomGrantNotEligibleError,
    RoomJoinError,
)
#: The default channel's reserved name — the ONE constant (never a
#: second spelling in the test).
from daemon.services.room_feature import DEFAULT_CHANNEL_NAME
from daemon.tools.room import (
    ROOM_TOOLS,
    TOKEN_CROSS_TREE,
    TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
    TOKEN_INVALID_INPUT,
    TOKEN_INVALID_ROOM_NAME,
    TOKEN_NOT_A_MEMBER,
    TOKEN_UNKNOWN_AGENT,
    RoomJoinInput,
    create_room_tools,
)
from tests.helpers.room_harness import (
    count_rows,
    join_member,
    make_room_engine,
    resolve_tree_root_id,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_SOURCE = (REPO_ROOT / "daemon" / "tools" / "room.py").read_text(
    encoding="utf-8"
)



def _seed_agent(engine: Engine, iid: str, agent_id: str, parent: str | None = None) -> None:
    """Insert one Instance row with an EXPLICIT agent id (the grant's
    guard reads THIS row — a non-Ari row must be refused)."""
    with Session(engine) as s:
        s.add(
            Instance(
                instance_id=iid,
                agent_id=agent_id,
                agent_dir=f"/agents/{agent_id}",
                parent_id=parent,
                status="idle",
            )
        )
        s.commit()


def _materialize_default_channel(repo: RoomRepository) -> str:
    """The ONE global system room, materialized the way the machinery
    does: SENTINEL scope + owner, ``system_kind='ari_room'``."""
    return repo.create_room(
        name=DEFAULT_CHANNEL_NAME,
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]


def _manager(engine: Engine, svc: RoomChatService) -> MagicMock:
    """A manager stub whose tree-root seam is the harness's REAL walk."""
    manager = MagicMock(name="InstanceManager")
    manager._room_chat_service = svc
    manager._instance_repository = MagicMock()
    manager._instance_repository.get_tree_root_id = MagicMock(
        side_effect=lambda iid: resolve_tree_root_id(engine, iid)
    )
    manager._room_delivery_service = MagicMock()
    return manager


def _tools(manager: MagicMock, caller: str, agent_id: str = "ari") -> dict:
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=caller, agent_id=agent_id
        )
    }


def _events(engine: Engine, kind: str) -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(Event).where(Event.kind == kind)).all()
        return [json.loads(r.data) for r in rows]


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_join_verb.db")
    yield eng
    eng.dispose()


@pytest.fixture
def stack(engine):
    """The default channel (sentinel-owned) + one live Ari root."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    default_room_id = _materialize_default_channel(repo)
    _seed_agent(engine, "ari-root", "ari")
    return engine, repo, svc, default_room_id


# ── 1. the default channel — the GRANT path ────────────────────────────


class TestTheDefaultChannelGrant:
    def test_an_ari_with_no_row_is_granted_a_seat(self, stack):
        """Kills **M6** at the verb level: ``room_join`` with NO channel
        routes to the default channel and GRANTS the caller a seat —
        the membership row exists, ACTIVE, and the durable Event
        carries ``granted: true`` (the audit distinction M1 defined)."""
        engine, repo, svc, default_room_id = stack
        assert repo.get_member(default_room_id, "ari-root") is None
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-root")["room_join"].ainvoke({})
        )
        assert raw.startswith("{"), raw
        payload = json.loads(raw)
        assert payload["room_id"] == default_room_id, payload
        assert payload["default_channel"] is True, payload
        assert payload["granted"] is True, payload
        assert payload["rejoined"] is False, payload
        assert payload["created"] is False, payload
        assert payload["silent"] is True, payload
        assert payload["member_name"], payload
        row = repo.get_member(default_room_id, "ari-root")
        assert row is not None and row["state"] == "active", row
        granted_events = [
            e for e in _events(engine, "room_join") if e.get("granted") is True
        ]
        assert any(
            e.get("instance_id") == "ari-root"
            and e.get("room_id") == default_room_id
            for e in granted_events
        ), granted_events

    def test_the_grant_is_idempotent_and_subsumes_the_left_seat(self, stack):
        """M1's three states through the verb: ACTIVE → no-op (neither
        flag), LEFT → ``rejoined`` (the grant subsumes the restore)."""
        engine, repo, svc, default_room_id = stack
        tools = _tools(_manager(engine, svc), "ari-root")
        asyncio.run(tools["room_join"].ainvoke({}))
        again = json.loads(asyncio.run(tools["room_join"].ainvoke({})))
        assert again["granted"] is False and again["rejoined"] is False, again
        with Session(engine) as s:
            row = s.get(ChatRoomMember, (default_room_id, "ari-root"))
            row.state = "left"
            s.commit()
        restored = json.loads(asyncio.run(tools["room_join"].ainvoke({})))
        assert restored["granted"] is False and restored["rejoined"] is True, restored
        assert repo.get_member(default_room_id, "ari-root")["state"] == "active"

    def test_the_member_name_rides_the_grant(self, stack):
        engine, repo, svc, default_room_id = stack
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-root")["room_join"].ainvoke(
                {"member_name": "coordinator"}
            )
        )
        assert json.loads(raw)["member_name"] == "coordinator", raw
        assert repo.get_member(default_room_id, "ari-root")["member_name"] == (
            "coordinator"
        )

    def test_a_non_ari_is_refused_default_room_not_available(self, stack):
        """The non-Ari refusal — the typed ``default-room-not-available``
        token, BEFORE any write (no row, no event)."""
        engine, repo, svc, default_room_id = stack
        _seed_agent(engine, "worker-1", "worker")
        raw = asyncio.run(
            _tools(_manager(engine, svc), "worker-1", agent_id="worker")[
                "room_join"
            ].ainvoke({})
        )
        assert raw.startswith("Error:"), raw
        assert "room_join REFUSED" in raw, raw
        assert f"reason={TOKEN_DEFAULT_ROOM_NOT_AVAILABLE}" in raw, raw
        assert repo.get_member(default_room_id, "worker-1") is None
        assert count_rows(engine, ChatRoomMember, room_id=default_room_id) == 1  # the sentinel seed only
        assert _events(engine, "room_join") == []

    def test_the_registry_ladder_resolves_an_agent_dir_spelling(self, stack):
        """The nest-room plan's M-11: a caller spelled ``agents/ari`` is
        an Ari (the registry ladder) — seated, not refused."""
        engine, repo, svc, default_room_id = stack
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-root", agent_id="agents/ari")[
                "room_join"
            ].ainvoke({})
        )
        assert raw.startswith("{"), raw
        assert repo.get_member(default_room_id, "ari-root") is not None

    def test_an_unresolvable_tree_root_is_cross_tree(self, stack, monkeypatch):
        """The default channel waives tree scoping, NOT root resolution
        (fail-closed) — the verb's own check names the token."""
        engine, repo, svc, default_room_id = stack
        manager = _manager(engine, svc)
        manager._instance_repository.get_tree_root_id = MagicMock(return_value=None)
        raw = asyncio.run(_tools(manager, "ari-root")["room_join"].ainvoke({}))
        assert raw.startswith("Error:"), raw
        assert f"reason={TOKEN_CROSS_TREE}" in raw, raw
        assert repo.get_member(default_room_id, "ari-root") is None

    def test_a_non_ari_INSTANCE_ROW_is_refused_by_the_grant_guard(self, stack):
        """The authority is the ROW (M1): a caller whose agent id SAYS
        ari but whose instance row says otherwise is refused
        ``default-room-not-available`` (the ``RoomGrantNotEligibleError``
        arm) — and nothing is written."""
        engine, repo, svc, default_room_id = stack
        _seed_agent(engine, "impostor-1", "worker")
        raw = asyncio.run(
            _tools(_manager(engine, svc), "impostor-1", agent_id="ari")[
                "room_join"
            ].ainvoke({})
        )
        assert raw.startswith("Error:"), raw
        assert f"reason={TOKEN_DEFAULT_ROOM_NOT_AVAILABLE}" in raw, raw
        assert repo.get_member(default_room_id, "impostor-1") is None

    def test_an_unmaterialized_default_channel_is_refused(self, engine):
        """No global room yet (it materializes on the first Ari spawn):
        the typed ``default-room-not-available`` refusal, never a birth."""
        repo = RoomRepository(engine)
        svc = RoomChatService(engine)
        _seed_agent(engine, "ari-root", "ari")
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-root")["room_join"].ainvoke({})
        )
        assert raw.startswith("Error:"), raw
        assert f"reason={TOKEN_DEFAULT_ROOM_NOT_AVAILABLE}" in raw, raw
        assert "materialized" in raw, raw
        assert count_rows(engine, ChatRoom) == 0


# ── 2. the reserved name — the shadow-room fence ───────────────────────


class TestTheReservedNameNeverCreates:
    @pytest.mark.parametrize("spelling", ["ari-room", "ARI-ROOM", "Ari-Room"])
    def test_the_reserved_name_routes_to_the_default_channel(self, stack, spelling):
        """Kills the SHADOW-ROOM mutant: ``channel='ari-room'`` (any case)
        is the DEFAULT channel — the caller is GRANTED there, and NO
        room is created (the chatrooms count is unchanged)."""
        engine, repo, svc, default_room_id = stack
        rooms_before = count_rows(engine, ChatRoom)
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-root")["room_join"].ainvoke(
                {"channel": spelling}
            )
        )
        assert raw.startswith("{"), raw
        payload = json.loads(raw)
        assert payload["room_id"] == default_room_id, payload
        assert payload["default_channel"] is True and payload["created"] is False
        assert count_rows(engine, ChatRoom) == rooms_before
        assert repo.get_member(default_room_id, "ari-root") is not None

    def test_the_agent_surface_never_writes_the_system_markers(self):
        """The source-level fence (contract §7): the ``room_join`` body
        never WRITES ``system_kind`` (no call passes it as a keyword,
        no store names it) and never touches the sentinel scope
        constant; it only READS the kind through the machinery's own
        scope-keyed lookup and filters a resolved room on
        ``system_kind is None``. ``room_create``'s reserved-name
        refusal is intact."""
        tree = ast.parse(MODULE_SOURCE)
        body = next(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "room_join"
        )
        writes = [
            ast.unparse(node)
            for node in ast.walk(body)
            if (isinstance(node, ast.Call) and any(
                kw.arg == "system_kind" for kw in node.keywords
            ))
            or (
                isinstance(node, (ast.Subscript, ast.Attribute))
                and isinstance(node.ctx, ast.Store)
                and "system_kind" in ast.unparse(node)
            )
        ]
        assert writes == [], writes
        assert "SYSTEM_ROOM_TREE_SCOPE_ID" not in ast.unparse(body)
        assert "SYSTEM_ROOM_KIND_ARI" in ast.unparse(body)  # the scope-keyed LOOKUP
        create_body = next(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "room_create"
        )
        assert "TOKEN_RESERVED_ROOM_NAME" in ast.unparse(create_body)


# ── 3. a named channel — join it, or CREATE it (audited) ───────────────


class TestANamedChannel:
    @pytest.fixture
    def tree(self, engine):
        """A topic tree: ``ari-root`` (the caller's root) with one
        child ``ari-child``; the caller is the child (its tree root is
        ``ari-root``)."""
        repo = RoomRepository(engine)
        svc = RoomChatService(engine)
        _materialize_default_channel(repo)
        _seed_agent(engine, "ari-root", "ari")
        _seed_agent(engine, "ari-child", "ari", parent="ari-root")
        return engine, repo, svc

    def test_a_non_existent_channel_is_created_and_audited(self, tree):
        """Kills **M9** and **M10**: ``room_join('scene-3')`` CREATES the
        channel in the caller's tree (the caller is its owner-member),
        the result says ``created: true``, the durable ``room_join``
        Event carries ``created_channel: true`` + the channel name, and
        the SSE ``room_created`` broadcast fired (the SAME producer every
        create uses)."""
        engine, repo, svc = tree
        events_before = len(_events(engine, "room_join"))
        broadcasts: list[tuple] = []

        async def _spy(**kw):
            broadcasts.append((kw.get("kind"), kw.get("room_id")))

        svc.set_lifecycle_notifier(_spy)
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-child")["room_join"].ainvoke(
                {"channel": "scene-3", "member_name": "producer"}
            )
        )
        assert raw.startswith("{"), raw
        payload = json.loads(raw)
        assert payload["created"] is True, payload
        assert payload["default_channel"] is False and payload["silent"] is False
        assert payload["member_name"] == "producer", payload
        assert payload["role"] == "owner", payload
        room = repo.get_room(payload["room_id"])
        assert room is not None
        assert room["name"] == "scene-3"
        assert room["system_kind"] is None, room
        assert room["tree_root_id"] == "ari-root", room
        assert room["owner_instance_id"] == "ari-child", room
        owner_row = repo.get_member(payload["room_id"], "ari-child")
        assert owner_row is not None and owner_row["role"] == "owner"
        # ── the durable audit (M10) ──────────────────────────────────
        audit = [
            e
            for e in _events(engine, "room_join")
            if e.get("created_channel") is True
        ]
        assert len(audit) == 1, audit
        assert audit[0]["room_id"] == payload["room_id"], audit
        assert audit[0]["instance_id"] == "ari-child", audit
        assert audit[0]["room_name"] == "scene-3", audit
        assert len(_events(engine, "room_join")) == events_before + 1
        # ── the SSE lifecycle broadcast: the SAME producer every other
        # create uses (the service's ``_notify_lifecycle``). NOTE: the
        # broadcast's payload ids read EMPTY today — a PRE-EXISTING defect
        # in ``RoomChatService.create_room`` (it reads ``room_id`` off the
        # repository's ``{"room": ..., "owner_member": ...}`` PAIR instead
        # of the inner payload; service.py is M1's file — reported, out of
        # this module's set). The KIND is what this leg can pin honestly.
        assert [kind for kind, _rid in broadcasts].count("room_created") == 1, broadcasts

    def test_an_existing_channel_is_joined_not_created(self, tree):
        """``room_join`` on an EXISTING channel joins it: no create (the
        chatrooms count is unchanged), no ``created_channel`` audit row,
        the caller holds an ACTIVE seat through the ordinary join."""
        engine, repo, svc = tree
        existing = repo.create_room(
            name="scene-3",
            tree_root_id="ari-root",
            owner_instance_id="ari-root",
            owner_member_name="lead",
        )["room"]["room_id"]
        rooms_before = count_rows(engine, ChatRoom)
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-child")["room_join"].ainvoke(
                {"channel": "scene-3", "member_name": "worker"}
            )
        )
        assert raw.startswith("{"), raw
        payload = json.loads(raw)
        assert payload["created"] is False and payload["rejoined"] is False, payload
        assert payload["already_registered"] is False, payload
        assert payload["room_id"] == existing, payload
        assert payload["member_name"] == "worker", payload
        assert count_rows(engine, ChatRoom) == rooms_before
        assert repo.get_member(existing, "ari-child")["state"] == "active"
        assert _events(engine, "room_join") and not [
            e for e in _events(engine, "room_join") if e.get("created_channel")
        ]

    def test_an_already_registered_caller_is_a_no_op(self, tree):
        """An ACTIVE seat IS the registration: the verb says so and
        writes nothing (no new Event)."""
        engine, repo, svc = tree
        tools = _tools(_manager(engine, svc), "ari-child")
        asyncio.run(tools["room_join"].ainvoke({"channel": "scene-3"}))
        events_before = len(_events(engine, "room_join"))
        raw = asyncio.run(tools["room_join"].ainvoke({"channel": "scene-3"}))
        payload = json.loads(raw)
        assert payload["already_registered"] is True, payload
        assert payload["created"] is False and payload["rejoined"] is False
        assert len(_events(engine, "room_join")) == events_before

    def test_a_left_seat_is_restored_through_the_explicit_rejoin(self, tree):
        """A caller whose seat was LEFT (the eviction path's state) is
        RESTORED by the verb (the explicit rejoin's semantics — the
        admission predicate runs inside it), never faulted on the
        membership PK."""
        engine, repo, svc = tree
        existing = repo.create_room(
            name="scene-3",
            tree_root_id="ari-root",
            owner_instance_id="ari-root",
            owner_member_name="lead",
        )["room"]["room_id"]
        join_member(engine, existing, "ari-child", "worker")
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE chatroom_members SET state='left' "
                    "WHERE room_id=:r AND instance_id=:i"
                ),
                {"r": existing, "i": "ari-child"},
            )
        assert repo.get_member(existing, "ari-child")["state"] == "left"
        tools = _tools(_manager(engine, svc), "ari-child")
        raw = asyncio.run(tools["room_join"].ainvoke({"channel": "scene-3"}))
        assert raw.startswith("{"), raw
        payload = json.loads(raw)
        assert payload["rejoined"] is True and payload["created"] is False, payload
        assert payload["room_id"] == existing, payload
        assert repo.get_member(existing, "ari-child")["state"] == "active"

    def test_a_channel_in_another_tree_is_not_resolved(self, tree):
        """The scope key is the caller's OWN tree root: a channel of that
        name in ANOTHER tree is invisible (tree-scoped), so the verb
        CREATES a new channel in the caller's tree — never a cross-tree
        seat."""
        engine, repo, svc = tree
        _seed_agent(engine, "other-root", "ari")
        foreign = repo.create_room(
            name="scene-3",
            tree_root_id="other-root",
            owner_instance_id="other-root",
            owner_member_name="lead",
        )["room"]["room_id"]
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-child")["room_join"].ainvoke(
                {"channel": "scene-3"}
            )
        )
        payload = json.loads(raw)
        assert payload["created"] is True, payload
        assert payload["room_id"] != foreign, payload
        assert repo.get_member(foreign, "ari-child") is None

    def test_a_closed_channel_of_that_name_is_not_resolved(self, tree):
        """A CLOSED room of that name is "not found" to this verb (a
        channel is its ACTIVE life): the verb opens a NEW channel —
        never a seat on a read-only room."""
        engine, repo, svc = tree
        closed = repo.create_room(
            name="scene-3",
            tree_root_id="ari-root",
            owner_instance_id="ari-root",
            owner_member_name="lead",
        )["room"]["room_id"]
        asyncio.run(svc.close_room(room_id=closed, owner_instance_id="ari-root"))
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-child")["room_join"].ainvoke(
                {"channel": "scene-3"}
            )
        )
        payload = json.loads(raw)
        assert payload["created"] is True and payload["room_id"] != closed, payload

    def test_an_illegal_name_is_refused_and_nothing_is_created(self, tree):
        """The existing name bound (A-P5-17) — the ``invalid-room-name``
        token, fail-closed BEFORE any birth."""
        engine, repo, svc = tree
        rooms_before = count_rows(engine, ChatRoom)
        raw = asyncio.run(
            _tools(_manager(engine, svc), "ari-child")["room_join"].ainvoke(
                {"channel": "bad/name!"}
            )
        )
        assert raw.startswith("Error:"), raw
        assert f"reason={TOKEN_INVALID_ROOM_NAME}" in raw, raw
        assert count_rows(engine, ChatRoom) == rooms_before

    def test_an_unresolvable_tree_root_is_invalid_input(self, tree):
        engine, repo, svc = tree
        manager = _manager(engine, svc)
        manager._instance_repository.get_tree_root_id = MagicMock(return_value=None)
        raw = asyncio.run(_tools(manager, "ari-child")["room_join"].ainvoke(
            {"channel": "scene-3"}
        ))
        assert raw.startswith("Error:"), raw
        assert f"reason={TOKEN_INVALID_INPUT}" in raw, raw


# ── 4. the house shape ─────────────────────────────────────────────────


class TestTheHouseShape:
    def test_the_gate_precedes_everything(self, stack):
        """A blank agent id ⇒ ``unknown-agent`` and NO service touch —
        the layer-2 gate is the FIRST logic (the registration pin's
        structural twin, pinned here for the verb alone)."""
        engine, repo, svc, _room = stack
        manager = _manager(engine, svc)
        service_spy = MagicMock()
        manager._room_chat_service = service_spy
        raw = asyncio.run(_tools(manager, "ari-root", agent_id="")["room_join"].ainvoke({}))
        assert raw.startswith("Error:") and f"reason={TOKEN_UNKNOWN_AGENT}" in raw, raw
        for seam in ("grant_room_seat", "create_room", "join_room", "get_member",
                     "list_rooms_for_tree", "validate_room_join", "rejoin_room"):
            getattr(service_spy, seam).assert_not_called()

    def test_the_grant_guard_arm_and_the_never_raise_backstop(self, stack):
        """The stubbed contract: the grant guard's own class maps to
        ``default-room-not-available``; the base ``RoomJoinError``
        family maps to ``not-a-member``; anything else answers the house
        internal-error envelope and never leaks the raw text."""
        engine, repo, svc, default_room_id = stack
        manager = _manager(engine, svc)
        stub = MagicMock()
        stub._repo.find_active_system_room_by_kind = MagicMock(
            return_value={"room_id": default_room_id, "name": DEFAULT_CHANNEL_NAME}
        )
        manager._room_chat_service = stub
        stub.grant_room_seat = AsyncMock(
            side_effect=RoomGrantNotEligibleError("row says worker")
        )
        raw = asyncio.run(_tools(manager, "ari-root")["room_join"].ainvoke({}))
        assert f"reason={TOKEN_DEFAULT_ROOM_NOT_AVAILABLE}" in raw, raw
        stub.grant_room_seat = AsyncMock(
            side_effect=RoomJoinError("some admission refusal")
        )
        raw_base = asyncio.run(_tools(manager, "ari-root")["room_join"].ainvoke({}))
        assert f"reason={TOKEN_NOT_A_MEMBER}" in raw_base, raw_base
        stub.grant_room_seat = AsyncMock(
            side_effect=RuntimeError("sensitive-internal-detail")
        )
        raw2 = asyncio.run(_tools(manager, "ari-root")["room_join"].ainvoke({}))
        assert "reason=internal-error" in raw2, raw2
        assert "sensitive-internal-detail" not in raw2, raw2

    def test_the_schema_is_the_module_level_model(self):
        from daemon.tools.room import RoomJoinInput as model

        fields = RoomJoinInput.model_fields
        assert set(fields) == {"channel", "member_name"}, fields
        assert fields["channel"].default is None and fields["member_name"].default == ""
        assert model is RoomJoinInput

    def test_the_verb_is_registered(self):
        assert "room_join" in ROOM_TOOLS
        assert ROOM_TOOLS.index("room_join") == len(ROOM_TOOLS) - 1

    def test_the_create_never_names_system_kind_in_source(self):
        """Belt for the AST pin above: the whole module has exactly ONE
        ``create_room(`` call site that passes ``system_kind`` — and it
        is NOT in this module at all (the machinery's)."""
        assert "system_kind=" not in MODULE_SOURCE
