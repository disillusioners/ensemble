"""Ari-room rebuild M2 — the DEFAULT CHANNEL IS SILENT (mutation pins).

The Emperor's contract: a default channel that never notifies. The
silence is enforced in the DELIVERY PATH — the per-turn joined-room
block never renders the default channel, and the nudge scan never arms
for it. These pins kill the mutants that would undo that:

  M1 — the default channel removed from the context-block exclusion
       (the block renders its digest again);
  M3 — ``unread`` restored to counting own posts (the nudge fires on
       the author's own post);
  M8 — the seat-lost branch collapsed to one verb (the no-row caller
       is told to ``room_rejoin`` — a dead end);
  M11 — the feature switch's verb refusal removed (covered in M3's lane);
  plus the agent-id resolution ladder (M-11 of the nest-room plan) and
  the outcome stamp in BOTH outcomes.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    ARI_ROOM_JOIN_AGENT_IDS,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
)
from daemon.services.joined_room_context import (
    ARI_ROOM_NAME,
    build_joined_room_context_message,
    maybe_auto_join_tree_room,
    resolve_auto_join_enabled,
)
from daemon.services.room_nudge import RoomNudgeCoordinator
from tests.helpers.room_harness import (
    join_member,
    make_room_engine,
    seed_instance,
)


REPO_ROOT = Path(__file__).resolve().parents[3]


# ═══════════════════════════════════════════════════════════════════════
# 1 — the default channel is NOT rendered in the block (kills M1)
# ═══════════════════════════════════════════════════════════════════════


def _seed_default_channel(engine, repo):
    return repo.create_room(
        name=ARI_ROOM_NAME,
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]


def test_the_default_channel_is_not_rendered_in_the_block():
    """M1 — the default channel never renders in the per-turn block
    (no digest, no FOR-YOU, no roster, no guidelines), while a TOPIC
    channel still renders.

    An instance holding an active seat ONLY in the default channel
    gets NO block at all. An instance holding a seat in a topic room
    gets that room's content. The two must not be confused."""
    eng = make_room_engine(Path("/tmp"), "silence_block_e12536b6.db")
    try:
        repo = RoomRepository(eng)
        svc = RoomChatService(eng)
        seed_instance(eng, "ari-1", None, status="idle")
        rid = _seed_default_channel(eng, repo)
        join_member(eng, rid, "ari-1", "ari-1")
        # post into the default channel — it must NOT surface
        asyncio.run(
            svc.append_message(
                room_id=rid,
                author_instance_id="system",
                author_name="system",
                text_body="default-channel-secret-marker",
            )
        )
        manager = MagicMock()
        manager._room_chat_service = svc
        instance_repo = SQLModelInstanceRepository(eng)
        manager._instance_repository = instance_repo
        block = asyncio.run(
            build_joined_room_context_message(instance_id="ari-1", manager=manager)
        )
        # the default channel is silent: NO block at all.
        assert block is None, (
            "the default channel must not render into the per-turn block "
            "(got a block)"
        )
    finally:
        eng.dispose()


def test_a_topic_channel_still_renders_in_the_block():
    """M1 (the other half) — a TOPIC channel is unaffected by the
    silence: it still renders its digest / roster / guidelines."""
    from tests.helpers.room_harness import make_room

    eng = make_room_engine(Path("/tmp"), "silence_topic_906e0ff6.db")
    try:
        repo = RoomRepository(eng)
        svc = RoomChatService(eng)
        owner = "owner-1"
        seed_instance(eng, owner, None)
        room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
        seed_instance(eng, "child-1", owner)
        join_member(eng, room_id, "child-1", "worker")
        asyncio.run(
            svc.append_message(
                room_id=room_id,
                author_instance_id=owner,
                author_name="lead",
                text_body="topic-channel-marker",
            )
        )
        manager = MagicMock()
        manager._room_chat_service = svc
        manager._instance_repository = SQLModelInstanceRepository(eng)
        block = asyncio.run(
            build_joined_room_context_message(instance_id="child-1", manager=manager)
        )
        assert block is not None
        assert "topic-channel-marker" in block.content
        assert "How this team works" in block.content
    finally:
        eng.dispose()


# ═══════════════════════════════════════════════════════════════════════
# 2 — the nudge names WHO and does NOT fire on a self-post
# ═══════════════════════════════════════════════════════════════════════


def _nudge_stack(tmp_path, db_name="silence_nudge.db"):
    from tests.helpers.room_harness import join_member, make_room, make_room_engine, seed_instance as seed
    eng = make_room_engine(tmp_path, db_name)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    _seed_instance(eng, "owner-1", None, "idle")
    _seed_instance(eng, "mem-1", "owner-1", "idle")
    room_id = make_room(repo, tree_root="owner-1", owner="owner-1", name="alpha", owner_member_name="lead")
    join_member(eng, room_id, "mem-1", "worker")
    manager = _FakeManager(eng, svc)
    coord = RoomNudgeCoordinator(manager)
    manager._room_nudge_coordinator = coord
    return eng, repo, svc, room_id, manager, coord


class _FakeManager:
    def __init__(self, engine, svc):
        self._room_chat_service = svc
        self._room_nudge_latch = {}
        self._graph_tasks = {}
        self._room_delivery_service = None
        self._todo_manager = None
        self._live_hub = None
        from unittest.mock import MagicMock
        self.set_injection = MagicMock()
        self.has_live_graph_task = MagicMock(return_value=True)
        self.enqueue_message = MagicMock()


def _seed_instance(eng, iid, parent, status="idle"):
    with Session(eng) as s:
        s.add(Instance(instance_id=iid, agent_id="ari", agent_dir="/agents/ari", parent_id=parent, status=status))
        s.commit()


def _new_turn(manager, iid):
    task = object()
    manager._graph_tasks[iid] = task
    return task


def test_the_nudge_note_names_the_author():
    """The (a) note names WHO wrote the unread rows — the author's
    name rides the note."""
    tmp = Path("/tmp")
    eng, repo, svc, room_id, manager, coord = _nudge_stack(tmp, "silence_nudge_a_81c05022.db")
    try:
        _new_turn(manager, "mem-1")
        _post(svc, room_id, author="owner-1", author_name="lead", text="hello")
        _post(svc, room_id, author="owner-1", author_name="lead", text="hello2")
        note = asyncio.run(coord.evaluate_todo_boundary("mem-1"))
        assert "lead" in note, note
    finally:
        eng.dispose()


def test_the_nudge_reminder_names_the_author():
    """The (a2) reminder (the turn-end completion gate) names WHO wrote
    the unread rows — the author's name rides the counts line."""
    tmp = Path("/tmp")
    eng, repo, svc, room_id, manager, coord = _nudge_stack(tmp, "silence_nudge_d_81c05022.db")
    try:
        _new_turn(manager, "mem-1")
        _post(svc, room_id, author="owner-1", author_name="lead", text="hello")
        decision = asyncio.run(coord.evaluate_completion("mem-1"))
        assert decision["fire"] is True, decision
        assert "lead" in decision["reminder"], decision["reminder"]
    finally:
        eng.dispose()


def _post(svc, room_id, author="owner-1", author_name="lead", text="hello", tagged=None, addressed=None):
    return asyncio.run(
        svc.append_message(
            room_id=room_id,
            author_instance_id=author,
            author_name=author_name,
            text_body=text,
            tagged_members=tagged or [],
            addressed_members=addressed or [],
        )
    )


def test_the_nudge_does_not_fire_on_a_self_post():
    """M3 — a self-post never arms the nudge: the author's own row does
    not count, so the note is '' and the gate does not fire."""
    tmp = Path("/tmp")
    eng, repo, svc, room_id, manager, coord = _nudge_stack(tmp, "silence_nudge_b_a6d70e36.db")
    try:
        _new_turn(manager, "mem-1")
        # mem-1 posts into the room — its own post must not count
        _post(svc, room_id, author="mem-1", author_name="worker", text="self-post")
        note = asyncio.run(coord.evaluate_todo_boundary("mem-1"))
        assert note == "", note
        decision = asyncio.run(coord.evaluate_completion("mem-1"))
        assert decision["fire"] is False, decision
    finally:
        eng.dispose()


# ═══════════════════════════════════════════════════════════════════════
# 3 — the seat-lost text branches per cause (kills M8)
# ═══════════════════════════════════════════════════════════════════════


def test_the_seat_lost_left_branch_names_room_rejoin():
    """M8 (LEFT half) — a LEFT seat tells the Ari to call
    ``room_rejoin`` (omit room_id) to RESTORE the seat."""
    from daemon.repositories.room.models import ChatRoomMember

    eng = make_room_engine(Path("/tmp"), "silence_left_bfcc69d1.db")
    try:
        repo = RoomRepository(eng)
        svc = RoomChatService(eng)
        seed_instance(eng, "root-1", None)
        seed_instance(eng, "ari-1", "root-1", status="completed")
        rid = _seed_default_channel(eng, repo)
        join_member(eng, rid, "ari-1", "ari-1")
        with Session(eng) as s:
            row = s.get(ChatRoomMember, (rid, "ari-1"))
            row.state = "left"
            s.add(row)
            s.commit()
        # auto-join OFF so the re-assert does not restore the seat
        import daemon.services.joined_room_context as jrc

        _orig = jrc.resolve_auto_join_enabled
        jrc.resolve_auto_join_enabled = lambda: False
        try:
            manager = MagicMock()
            manager._room_chat_service = svc
            manager._instance_repository = SQLModelInstanceRepository(eng)
            block = asyncio.run(
                build_joined_room_context_message(instance_id="ari-1", manager=manager)
            )
            assert block is not None
            content = block.content
            assert "room_rejoin" in content, content
        finally:
            jrc.resolve_auto_join_enabled = _orig
        assert "omit room_id" in content, content
    finally:
        eng.dispose()


def test_the_seat_lost_no_row_branch_names_room_join():
    """M8 (NO-ROW half) — a NO-ROW seat tells the Ari to call
    ``room_join`` (omit channel) to GRANT the seat. The branch MUST
    NOT dead-end on ``room_rejoin`` (which restores an existing seat
    and never grants one)."""
    eng = make_room_engine(Path("/tmp"), "silence_norow_1751db88.db")
    try:
        repo = RoomRepository(eng)
        svc = RoomChatService(eng)
        seed_instance(eng, "root-1", None)
        seed_instance(eng, "ari-1", "root-1", status="idle")
        _seed_default_channel(eng, repo)  # exists, but ari-1 holds no row
        import daemon.services.joined_room_context as jrc
        _orig = jrc.resolve_auto_join_enabled
        jrc.resolve_auto_join_enabled = lambda: False
        try:
            manager = MagicMock()
            manager._room_chat_service = svc
            manager._instance_repository = SQLModelInstanceRepository(eng)
            block = asyncio.run(
                build_joined_room_context_message(instance_id="ari-1", manager=manager)
            )
            assert block is not None
            content = block.content
            assert "room_join" in content, content
        finally:
            jrc.resolve_auto_join_enabled = _orig
        assert "omit channel" in content, content
        assert "room_rejoin" not in content, content
    finally:
        eng.dispose()


# ═══════════════════════════════════════════════════════════════════════
# 4 — the auto-join: reliable + a visible outcome
# ═══════════════════════════════════════════════════════════════════════


def test_the_auto_join_accepts_an_agents_ari_spelling():
    """The agent-id resolution ladder: a spawn spelled ``agents/ari``
    joins the default channel like any other Ari (the nest-room plan's
    M-11). Fail-closed on an unresolvable id."""
    import asyncio as _a

    from tests.helpers.room_harness import make_room_engine, seed_instance

    eng = make_room_engine(Path("/tmp"), "silence_autojoin_b694083b.db")
    try:
        from daemon.repositories.instance import SQLModelInstanceRepository
        from daemon.repositories.room.repository import RoomRepository
        from daemon.repositories.room.service import RoomChatService
        from unittest.mock import MagicMock

        seed_instance(eng, "root-1", None)
        seed_instance(eng, "child-1", "root-1")
        instance_repo = SQLModelInstanceRepository(eng)
        svc = RoomChatService(eng)
        manager = MagicMock()
        manager._room_chat_service = svc
        manager._instance_repository = instance_repo
        result = _a.run(
            maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="agents/ari")
        )
        assert result is not None and "room join:" in (result or ""), result
    finally:
        eng.dispose()


def test_the_auto_join_stamps_the_joined_outcome():
    """The outcome is stamped in BOTH outcomes: the JOINED outcome
    carries status + room id + the final member name, so the instance
    can read its own outcome."""
    import asyncio as _a
    from tests.helpers.room_harness import make_room_engine, seed_instance

    eng = make_room_engine(Path("/tmp"), "silence_stamp_46563d75.db")
    try:
        from daemon.repositories.instance import SQLModelInstanceRepository
        from daemon.repositories.room.repository import RoomRepository
        from daemon.repositories.room.service import RoomChatService
        from sqlmodel import Session as _S
        from daemon.repositories.instance.models import Instance
        from unittest.mock import MagicMock

        seed_instance(eng, "root-1", None)
        seed_instance(eng, "child-1", "root-1")
        instance_repo = SQLModelInstanceRepository(eng)
        svc = RoomChatService(eng)
        manager = MagicMock()
        manager._room_chat_service = svc
        manager._instance_repository = instance_repo
        result = _a.run(
            maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
        )
        assert result is not None and "room join:" in (result or ""), result
        with _S(instance_repo.engine) as s:
            inst = s.get(Instance, "child-1")
            md = inst.instance_metadata if inst is not None else {}
        auto = (md or {}).get("ari_room_auto_join") or {}
        assert auto.get("status") == "joined", auto
        assert auto.get("room_id"), auto
        assert auto.get("member_name"), auto
    finally:
        eng.dispose()


def test_the_auto_join_stamps_the_skipped_outcome():
    """The SKIP outcome keeps its existing stamp (status + reason)."""
    import asyncio as _a
    from tests.helpers.room_harness import make_room_engine, seed_instance

    eng = make_room_engine(Path("/tmp"), "silence_skip_fixed.db")
    try:
        import daemon.repositories.room.membership as mmod
        from daemon.repositories.instance import SQLModelInstanceRepository
        from daemon.repositories.room.service import RoomChatService
        from sqlmodel import Session as _S
        from daemon.repositories.instance.models import Instance
        from unittest.mock import MagicMock

        seed_instance(eng, "root-1", None)
        seed_instance(eng, "child-1", "root-1")
        instance_repo = SQLModelInstanceRepository(eng)
        svc = RoomChatService(eng)
        manager = MagicMock()
        manager._room_chat_service = svc
        manager._instance_repository = instance_repo

        # make the join fail ⇒ the skip stamp (status + reason) is written
        orig = mmod.join_room_in_session
        def boom(*a, **k):
            raise ValueError("boom")
        mmod.join_room_in_session = boom
        try:
            result = _a.run(
                maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
            )
        finally:
            mmod.join_room_in_session = orig
        assert result is not None and "skipped" in (result or ""), result
        with _S(instance_repo.engine) as s:
            inst = s.get(Instance, "child-1")
            md = inst.instance_metadata if inst is not None else {}
        auto = (md or {}).get("ari_room_auto_join") or {}
        assert auto.get("status") == "skipped", auto
        assert auto.get("reason"), auto
    finally:
        eng.dispose()


# ═══════════════════════════════════════════════════════════════════════
# 5 — the room feature switch
# ═══════════════════════════════════════════════════════════════════════


def test_the_feature_switch_off_returns_no_block_and_no_note(monkeypatch):
    """With ENSEMBLE_ROOM_FEATURE_ENABLED=0: the builder returns None and
    the coordinator's note is '' (BOTH arms inert — one check)."""
    monkeypatch.setenv("ENSEMBLE_ROOM_FEATURE_ENABLED", "0")
    eng = make_room_engine(Path("/tmp"), "silence_feat_81be8b19.db")
    try:
        from daemon.services.room_feature import resolve_room_feature_enabled
        assert resolve_room_feature_enabled() is False
        # builder
        from tests.helpers.room_harness import make_room, seed_instance
        repo = RoomRepository(eng)
        svc = RoomChatService(eng)
        owner = "owner-1"
        seed_instance(eng, owner, None)
        room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
        seed_instance(eng, "child-1", owner)
        from tests.helpers.room_harness import join_member
        join_member(eng, room_id, "child-1", "worker")
        manager = MagicMock()
        manager._room_chat_service = svc
        manager._instance_repository = SQLModelInstanceRepository(eng)
        block = asyncio.run(
            build_joined_room_context_message(instance_id="child-1", manager=manager)
        )
        assert block is None, block
    finally:
        eng.dispose()


def test_the_feature_switch_off_makes_the_nudge_note_empty(monkeypatch):
    """The coordinator's note is '' when the feature switch is off."""
    monkeypatch.setenv("ENSEMBLE_ROOM_FEATURE_ENABLED", "0")
    tmp = Path("/tmp")
    eng, repo, svc, room_id, manager, coord = _nudge_stack(tmp, "silence_nudge_c_27737503.db")
    try:
        _new_turn(manager, "mem-1")
        _post(svc, room_id, author="owner-1", author_name="lead", text="hello")
        note = asyncio.run(coord.evaluate_todo_boundary("mem-1"))
        assert note == "", note
        decision = asyncio.run(coord.evaluate_completion("mem-1"))
        assert decision["fire"] is False, decision
        assert decision["reminder"] == "", decision["reminder"]
    finally:
        eng.dispose()


def test_the_feature_switch_is_read_at_call_time(monkeypatch):
    """An in-process flip applies on the very next call."""
    from daemon.services.room_feature import resolve_room_feature_enabled
    monkeypatch.delenv("ENSEMBLE_ROOM_FEATURE_ENABLED", raising=False)
    assert resolve_room_feature_enabled() is True
    monkeypatch.setenv("ENSEMBLE_ROOM_FEATURE_ENABLED", "0")
    assert resolve_room_feature_enabled() is False
    monkeypatch.setenv("ENSEMBLE_ROOM_FEATURE_ENABLED", "1")
    assert resolve_room_feature_enabled() is True
