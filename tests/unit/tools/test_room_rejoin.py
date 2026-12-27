"""``room_rejoin`` — SELF-SERVICE seat recovery (the seventh room verb).

The verb re-acquires the caller's OWN seat in a room it ALREADY
belongs to. Membership is still granted only at spawn: the room
machinery reclaims the seats of members whose instance went terminal,
so a revived instance can honestly answer ``not-a-member`` on every
write verb. ``room_rejoin`` puts its OWN row back — never a new grant,
never another instance, never across a tree.

Coverage map (the module brief's test list):

* the verb is one of the factory's tools (set == set(ROOM_TOOLS)) and
  its registration pins hold (category decorator, registry lists,
  privileged category);
* the layer-2 gate is the FIRST logic: a blank agent id ⇒
  ``unknown-agent`` and NO service touch at all;
* an OMITTED ``room_id`` resolves to the GLOBAL system Ari room for
  Ari callers (``find_active_system_room_by_kind``) and is REFUSED
  ``default-room-not-available`` for a non-Ari caller (never reaching
  the repository — the default must not become a capability oracle);
* an EXPLICIT ``room_id`` passes through byte-for-byte, together with
  the caller's tree root, and never consults the default resolver;
* the success envelope's shape, for ``rejoined`` True and False;
* EVERY typed refusal of the join-admission family maps to its own
  token — including the naming-registry collision (``member-name-
  collision``), a DUAL-FAMILY subclass caught BEFORE the base arm;
* an UNEXPECTED exception answers the house internal-error envelope
  and never leaks the raw exception text (the PB-F1 leak class).

The service is STUBBED through section 6: those legs pin the TOOL
contract — the arguments the verb passes and the envelope it answers.
Section 7 (``TestComposedRealService``) drives the verb through the
REAL ``RoomChatService`` + repository over file-backed SQLite (the P1
room-matrix harness) and asserts the DB side effects: the no-row
caller is refused ``not-a-member`` (slot-1's default-refusal
``rejoin_room``; SKIPPED until slot 1 lands), the happy LEFT-row
rejoin reactivates the caller's OWN row, and a collision maps to its
own token — never to ``not-a-member``.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from sqlalchemy import text
from unittest.mock import AsyncMock, MagicMock

from daemon.repositories.event.models import Event
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import ChatRoomMember
from daemon.repositories.room.membership import (
    RoomJoinCrossTreeError,
    RoomJoinError,
    RoomJoinMemberCapError,
    RoomJoinRoomCapError,
    RoomJoinRoomStateError,
    RoomJoinUnknownRoomError,
)
from daemon.repositories.room.repository import MemberNameCollisionError
from daemon.tools._tool_registry import (
    DYNAMIC_TOOL_NAMES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
)
from daemon.tools.room import (
    ROOM_CATEGORY_KEY,
    ROOM_TOOLS,
    TOKEN_CROSS_TREE,
    TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
    TOKEN_INTERNAL_ERROR,
    TOKEN_MEMBER_CAP,
    TOKEN_MEMBER_NAME_COLLISION,
    TOKEN_NOT_A_MEMBER,
    TOKEN_NOT_AUTHORIZED,
    TOKEN_NO_ROOM_SERVICE,
    TOKEN_ROOM_CAP,
    TOKEN_ROOM_CLOSED,
    TOKEN_ROOM_NOT_FOUND,
    TOKEN_UNKNOWN_AGENT,
    RoomRejoinInput,
    create_room_tools,
)
from tests.helpers.room_harness import (
    count_rows,
    join_member,
    make_room,
    make_room_engine,
    seed_instance,
)

TREE_ROOT = "tree-1"
GLOBAL_ROOM_ID = "room-global-ari"
MEMBER_NAME = "ari-abc123"


def _make_manager(
    *,
    rejoin: Any = None,
    tree_root: str | None = TREE_ROOT,
) -> tuple[MagicMock, MagicMock, MagicMock]:
    """A manager stub + its room service + repository seams.

    ``rejoin`` is the service method's return value (or an exception
    INSTANCE to raise). The default resolver's SCOPE-KEYED lookup
    answers the GLOBAL system room unless a test overrides it.
    """
    manager = MagicMock(name="InstanceManager")
    service = MagicMock(name="RoomChatService")
    repo = MagicMock(name="RoomRepository")
    repo.find_active_system_room_by_kind = MagicMock(
        return_value={"room_id": GLOBAL_ROOM_ID, "state": "active"}
    )
    service._repo = repo
    if isinstance(rejoin, BaseException):
        service.rejoin_room = AsyncMock(side_effect=rejoin)
    else:
        service.rejoin_room = AsyncMock(
            return_value=rejoin
            if rejoin is not None
            else {"member_name": MEMBER_NAME, "rejoined": True}
        )
    manager._room_chat_service = service
    manager._instance_repository = MagicMock()
    manager._instance_repository.get_tree_root_id = MagicMock(
        return_value=tree_root
    )
    return manager, service, repo


def _tools(manager: MagicMock, *, instance_id: str = "iid-1", agent_id: str = "ari"):
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=instance_id, agent_id=agent_id
        )
    }


def _call(tools: dict, payload: dict | None = None) -> str:
    return asyncio.run(tools["room_rejoin"].ainvoke(payload or {}))


# ---------------------------------------------------------------------------
# 1. the surface — the seventh verb exists and is registered
# ---------------------------------------------------------------------------


def test_the_factory_constructs_exactly_the_room_tools() -> None:
    manager, _service, _repo = _make_manager()
    tools = _tools(manager)
    assert set(tools) == set(ROOM_TOOLS)
    assert "room_rejoin" in tools
    # 7 -> 8 (ari-room-rebuild M3, 2026-12-27): ``room_join`` — the
    # registration verb — was appended AFTER ``room_rejoin`` (the
    # trailing-append discipline); the RELATIVE pin is what holds.
    assert len(ROOM_TOOLS) == 8
    assert ROOM_TOOLS[-2] == "room_rejoin"
    assert ROOM_TOOLS[-1] == "room_join"


def test_the_verb_carries_the_room_category() -> None:
    manager, _service, _repo = _make_manager()
    assert getattr(_tools(manager)["room_rejoin"], "_tool_category", None) == (
        ROOM_CATEGORY_KEY
    )
    assert ROOM_CATEGORY_KEY in PRIVILEGED_TOOL_CATEGORIES


def test_the_registry_lists_carry_the_verb() -> None:
    assert "room_rejoin" in DYNAMIC_TOOL_NAMES
    assert "room_rejoin" in KNOWN_TOOL_NAMES


def test_the_input_schema_is_module_level_and_declares_an_optional_room_id() -> None:
    assert "<locals>" not in RoomRejoinInput.__qualname__
    assert RoomRejoinInput.__module__ == "daemon.tools.room"
    fields = RoomRejoinInput.model_fields
    assert set(fields) == {"room_id"}
    assert fields["room_id"].default is None
    manager, _service, _repo = _make_manager()
    assert _tools(manager)["room_rejoin"].args_schema is RoomRejoinInput


# ---------------------------------------------------------------------------
# 2. the layer-2 gate is FIRST, and a refused caller touches no service
# ---------------------------------------------------------------------------


def test_a_blank_agent_id_is_refused_unknown_agent_and_touches_nothing() -> None:
    manager, service, repo = _make_manager()
    tools = _tools(manager, agent_id="")
    raw = _call(tools, {"room_id": "r-1"})
    assert raw.startswith("Error:"), raw
    assert "room_rejoin REFUSED" in raw
    assert f"reason={TOKEN_UNKNOWN_AGENT}" in raw
    assert not service.rejoin_room.called
    assert not repo.find_active_system_room_by_kind.called


def test_a_blank_instance_id_is_refused_not_authorized() -> None:
    manager, service, _repo = _make_manager()
    tools = _tools(manager, instance_id="")
    raw = _call(tools, {"room_id": "r-1"})
    assert f"reason={TOKEN_NOT_AUTHORIZED}" in raw, raw
    assert not service.rejoin_room.called


def test_a_missing_room_service_is_refused() -> None:
    manager, _service, _repo = _make_manager()
    manager._room_chat_service = None
    raw = _call(_tools(manager), {"room_id": "r-1"})
    assert f"reason={TOKEN_NO_ROOM_SERVICE}" in raw, raw


# ---------------------------------------------------------------------------
# 3. the OPTIONAL room_id — Ari default vs explicit pass-through
# ---------------------------------------------------------------------------


def test_an_omitted_room_id_resolves_the_global_system_room_for_ari() -> None:
    manager, service, repo = _make_manager()
    raw = _call(_tools(manager, agent_id="ari"), {})
    repo.find_active_system_room_by_kind.assert_called_once()
    assert service.rejoin_room.await_count == 1
    kwargs = service.rejoin_room.await_args.kwargs
    assert kwargs["room_id"] == GLOBAL_ROOM_ID
    assert kwargs["instance_id"] == "iid-1"
    assert kwargs["joiner_tree_root"] == TREE_ROOT
    assert kwargs["agent_id"] == "ari"
    payload = json.loads(raw)
    assert payload["room_id"] == GLOBAL_ROOM_ID


def test_an_omitted_room_id_is_refused_for_a_non_ari_caller() -> None:
    manager, service, repo = _make_manager()
    raw = _call(_tools(manager, agent_id="worker"), {})
    assert f"reason={TOKEN_DEFAULT_ROOM_NOT_AVAILABLE}" in raw, raw
    assert not repo.find_active_system_room_by_kind.called, (
        "the default must not become a capability oracle for a non-Ari"
    )
    assert not service.rejoin_room.called


def test_an_omitted_room_id_with_no_materialized_system_room_is_refused() -> None:
    manager, service, repo = _make_manager()
    repo.find_active_system_room_by_kind = MagicMock(return_value=None)
    raw = _call(_tools(manager, agent_id="ari"), {})
    assert f"reason={TOKEN_DEFAULT_ROOM_NOT_AVAILABLE}" in raw, raw
    assert "not materialized" in raw, raw
    assert not service.rejoin_room.called


def test_an_explicit_room_id_passes_through_with_the_tree_root() -> None:
    manager, service, repo = _make_manager()
    raw = _call(_tools(manager, agent_id="worker"), {"room_id": "r-explicit"})
    kwargs = service.rejoin_room.await_args.kwargs
    assert kwargs["room_id"] == "r-explicit"
    assert kwargs["joiner_tree_root"] == TREE_ROOT
    assert kwargs["instance_id"] == "iid-1"
    assert kwargs["agent_id"] == "worker"
    assert not repo.find_active_system_room_by_kind.called, (
        "an explicit room_id must not consult the default resolver"
    )
    assert json.loads(raw)["room_id"] == "r-explicit"


# ---------------------------------------------------------------------------
# 4. the success envelope
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rejoined", [True, False])
def test_the_success_envelope_shape(rejoined: bool) -> None:
    manager, _service, _repo = _make_manager(
        rejoin={"member_name": MEMBER_NAME, "rejoined": rejoined}
    )
    raw = _call(_tools(manager), {"room_id": "r-1"})
    assert not raw.startswith("Error:"), raw
    payload = json.loads(raw)
    assert payload == {
        "room_id": "r-1",
        "member_name": MEMBER_NAME,
        "state": "active",
        "rejoined": rejoined,
    }, payload
    # The wire shape is pinned key-for-key (indent=2 house style).
    assert raw == json.dumps(payload, indent=2)


def test_the_envelope_coerces_rejoined_to_a_bool() -> None:
    manager, _service, _repo = _make_manager(
        rejoin={"member_name": MEMBER_NAME, "rejoined": "yes"}
    )
    payload = json.loads(_call(_tools(manager), {"room_id": "r-1"}))
    assert payload["rejoined"] is True
    assert payload["state"] == "active"


def test_a_missing_rejoined_flag_answers_false() -> None:
    manager, _service, _repo = _make_manager(rejoin={"member_name": MEMBER_NAME})
    payload = json.loads(_call(_tools(manager), {"room_id": "r-1"}))
    assert payload["rejoined"] is False


# ---------------------------------------------------------------------------
# 5. EVERY typed refusal maps to its own token
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc, token",
    [
        (RoomJoinUnknownRoomError, TOKEN_ROOM_NOT_FOUND),
        (RoomJoinRoomStateError, TOKEN_ROOM_CLOSED),
        (RoomJoinCrossTreeError, TOKEN_CROSS_TREE),
        (RoomJoinMemberCapError, TOKEN_MEMBER_CAP),
        (RoomJoinRoomCapError, TOKEN_ROOM_CAP),
        # post-F1 the real service raises RoomJoinNotAMemberError (a
        # RoomJoinError subclass) — caught by the same base arm; the
        # stub uses the plain base to pin exactly that catch site.
        (RoomJoinError, TOKEN_NOT_A_MEMBER),
        (MemberNameCollisionError, TOKEN_MEMBER_NAME_COLLISION),
    ],
)
def test_every_typed_refusal_maps_to_its_token(exc: type, token: str) -> None:
    manager, _service, _repo = _make_manager(rejoin=exc("refused"))
    raw = _call(_tools(manager), {"room_id": "r-1"})
    assert raw.startswith("Error:"), raw
    assert "room_rejoin REFUSED" in raw
    assert f"reason={token}" in raw, raw


def test_the_subclass_refusals_are_not_collapsed_into_the_base() -> None:
    """Distinctness pin: the three NEW tokens never collapse into the
    family base's ``not-a-member`` (a subclass caught by the wrong
    branch would answer a WRONG policy statement).

    ``MemberNameCollisionError`` is the sharpest case: it subclasses
    BOTH ``RoomError`` and ``RoomJoinError``, so a base arm placed
    before it would swallow the collision and mis-report it as
    ``not-a-member`` — the collision must land on its OWN token."""
    tokens = set()
    for exc in (
        RoomJoinCrossTreeError,
        RoomJoinMemberCapError,
        RoomJoinRoomCapError,
        RoomJoinRoomStateError,
        RoomJoinUnknownRoomError,
        MemberNameCollisionError,
        RoomJoinError,
    ):
        manager, _service, _repo = _make_manager(rejoin=exc("refused"))
        raw = _call(_tools(manager), {"room_id": "r-1"})
        tokens.add(raw.split("reason=", 1)[1].split(":", 1)[0])
    assert tokens == {
        TOKEN_CROSS_TREE,
        TOKEN_MEMBER_CAP,
        TOKEN_ROOM_CAP,
        TOKEN_ROOM_CLOSED,
        TOKEN_ROOM_NOT_FOUND,
        TOKEN_MEMBER_NAME_COLLISION,
        TOKEN_NOT_A_MEMBER,
    }, tokens
    # The collision class is caught DISTINCTLY — never collapsed into
    # the base arm's not-a-member answer.
    manager, _service, _repo = _make_manager(
        rejoin=MemberNameCollisionError("dup")
    )
    raw = _call(_tools(manager), {"room_id": "r-1"})
    assert f"reason={TOKEN_MEMBER_NAME_COLLISION}" in raw, raw
    assert f"reason={TOKEN_NOT_A_MEMBER}" not in raw, raw


# ---------------------------------------------------------------------------
# 6. the never-raise backstop (the PB-F1 leak class)
# ---------------------------------------------------------------------------


def test_an_unexpected_exception_answers_the_internal_error_envelope() -> None:
    boom = "sensitive-internal-detail"
    manager, _service, _repo = _make_manager(rejoin=RuntimeError(boom))
    raw = _call(_tools(manager), {"room_id": "r-1"})
    assert raw.startswith("Error:"), raw
    assert "room_rejoin REFUSED" in raw
    assert f"reason={TOKEN_INTERNAL_ERROR}" in raw
    assert boom not in raw, raw


def test_a_faulting_tree_root_lookup_is_also_answered_generically() -> None:
    boom = "connection string leaked here"
    manager, _service, _repo = _make_manager()
    manager._instance_repository.get_tree_root_id = MagicMock(
        side_effect=RuntimeError(boom)
    )
    raw = _call(_tools(manager), {"room_id": "r-1"})
    assert f"reason={TOKEN_INTERNAL_ERROR}" in raw, raw
    assert boom not in raw, raw


# ---------------------------------------------------------------------------
# 7. composed — the verb through the REAL RoomChatService + SQLite
# ---------------------------------------------------------------------------
#
# Slot-1 marker: the F1 re-land makes the repository's rejoin_room
# REFUSE a no-row caller by default (RoomJoinNotAMemberError, a
# RoomJoinError subclass) and carries ``evict_stale_idle_seat`` on the
# service. The no-row legs SKIP (with a reason) until slot 1 merges —
# never red, never shimmed.

_F1_SUBSTRATE = hasattr(RoomChatService, "evict_stale_idle_seat")

requires_f1 = pytest.mark.skipif(
    not _F1_SUBSTRATE,
    reason=(
        "requires slot-1's default-refusal rejoin_room (a no-row "
        "caller raises RoomJoinNotAMemberError, a RoomJoinError "
        "subclass; marker: RoomChatService.evict_stale_idle_seat) — "
        "merge slot 1"
    ),
)

OWNER_ID = "owner-1"


class TestComposedRealService:
    """The stubbed legs (1-6) pin the TOOL contract; these legs drive
    ``room_rejoin`` against the REAL ``RoomChatService`` + repository
    over a file-backed SQLite engine (the P1 room-matrix harness) and
    assert the DB side effects."""

    @pytest.fixture
    def engine(self, tmp_path):
        eng = make_room_engine(tmp_path, "room_rejoin_composed.db")
        yield eng
        eng.dispose()

    @pytest.fixture
    def repo(self, engine) -> RoomRepository:
        return RoomRepository(engine)

    @pytest.fixture
    def svc(self, engine) -> RoomChatService:
        return RoomChatService(engine)

    @pytest.fixture
    def room_id(self, repo: RoomRepository, engine) -> str:
        seed_instance(engine, OWNER_ID, None)
        return make_room(
            repo,
            tree_root=OWNER_ID,
            owner=OWNER_ID,
            owner_member_name="owner",
        )

    def _manager(self, svc: RoomChatService) -> MagicMock:
        manager = MagicMock(name="InstanceManager")
        manager._room_chat_service = svc
        # The verb resolves the caller's tree root off this seam; the
        # mock seats the caller INSIDE the owner's tree (the room's
        # tree scope) so the cross-tree conjunct passes and the leg
        # isolates the membership-row behavior.
        manager._instance_repository = MagicMock()
        manager._instance_repository.get_tree_root_id = MagicMock(
            return_value=OWNER_ID
        )
        manager._room_delivery_service = MagicMock()
        return manager

    def _tools_for(self, svc: RoomChatService, caller: str) -> dict:
        return {
            t.name: t
            for t in create_room_tools(
                self._manager(svc),
                current_instance_id=caller,
                agent_id="ari",
            )
        }

    def _set_left(self, engine, room_id: str, instance_id: str) -> None:
        """Flip the membership row to LEFT via Core SQL (the seeding
        shortcut — ``svc.leave_room`` would do, but it emits a
        ``room_leave`` event this leg does not need)."""
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE chatroom_members SET state='left' "
                    "WHERE room_id=:r AND instance_id=:i"
                ),
                {"r": room_id, "i": instance_id},
            )

    @requires_f1
    def test_composed_no_row_caller_is_refused_not_a_member_through_the_real_service(
        self, engine, repo, svc, room_id
    ):
        """A caller with NO membership row is refused ``not-a-member``
        by the real service — and NOTHING is written: no row, no
        room_join/room_leave event, no change in the active count."""
        seed_instance(engine, "outsider-1", OWNER_ID)
        join_events_before = count_rows(engine, Event, kind="room_join")
        leave_events_before = count_rows(engine, Event, kind="room_leave")
        active_before = count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        )
        raw = asyncio.run(
            self._tools_for(svc, "outsider-1")["room_rejoin"].ainvoke(
                {"room_id": room_id}
            )
        )
        assert raw.startswith("Error:"), raw
        assert "room_rejoin REFUSED" in raw, raw
        assert f"reason={TOKEN_NOT_A_MEMBER}" in raw, raw
        assert f"reason={TOKEN_MEMBER_NAME_COLLISION}" not in raw, raw
        assert repo.get_member(room_id, "outsider-1") is None
        assert count_rows(engine, Event, kind="room_join") == (
            join_events_before
        )
        assert count_rows(engine, Event, kind="room_leave") == (
            leave_events_before
        )
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        ) == active_before

    def test_composed_happy_rejoin_reactivates_the_left_row(
        self, engine, repo, svc, room_id
    ):
        """The caller's OWN LEFT row is reactivated in place: the same
        row goes active, ``rejoined`` is True, and a second (idempotent)
        call answers False without growing the row count."""
        seed_instance(engine, "ari-1", OWNER_ID)
        join_member(engine, room_id, "ari-1", "ari-1")
        self._set_left(engine, room_id, "ari-1")
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, instance_id="ari-1"
        ) == 1

        tools = self._tools_for(svc, "ari-1")
        raw = asyncio.run(tools["room_rejoin"].ainvoke({"room_id": room_id}))
        assert not raw.startswith("Error:"), raw
        payload = json.loads(raw)
        assert payload == {
            "room_id": room_id,
            "member_name": "ari-1",
            "state": "active",
            "rejoined": True,
        }, payload
        row = repo.get_member(room_id, "ari-1")
        assert row is not None and row["state"] == "active"

        raw2 = asyncio.run(tools["room_rejoin"].ainvoke({"room_id": room_id}))
        assert not raw2.startswith("Error:"), raw2
        payload2 = json.loads(raw2)
        assert payload2["rejoined"] is False, payload2
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, instance_id="ari-1"
        ) == 1

    def test_composed_member_name_collision_maps_to_its_token(
        self, svc, room_id
    ):
        """The naming-registry collision is a DISTINCT refusal: its own
        token, never the base arm's ``not-a-member`` (the collision
        class subclasses ``RoomJoinError`` too, so the arm ORDER is
        what this leg pins)."""
        svc.rejoin_room = AsyncMock(
            side_effect=MemberNameCollisionError("dup")
        )
        raw = asyncio.run(
            self._tools_for(svc, OWNER_ID)["room_rejoin"].ainvoke(
                {"room_id": room_id}
            )
        )
        assert raw.startswith("Error:"), raw
        assert f"reason={TOKEN_MEMBER_NAME_COLLISION}" in raw, raw
        assert f"reason={TOKEN_NOT_A_MEMBER}" not in raw, raw
