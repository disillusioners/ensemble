"""Empress_Love — the daemon-injected ``[SYSTEM CONTEXT: Empress_Love]`` block.

Part 2 of the Empress_Love wave. The block is built on demand from
Part 1's renderers (``empress_love.render_on_text`` / ``render_off_text``)
and delivered to ari only, with a stable id that supersedes in place and
an AM-22 consumer-written delivery-state marker.

Measured byte counts (recorded here, NOT the plan's stale 1204/1236
figures which were measured on a different copy of the text):
* ON body (``render_on_text()``) = 1135 bytes.
* Wrapped ON block (``[SYSTEM CONTEXT: Empress_Love]\\n\\n<body>``) = 1167 bytes.
* OFF body (``render_off_text()``) = 83 bytes.

The wrapped ON block is <= 2048 bytes (``EMPRESS_LOVE_BLOCK_MAX_BYTES``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from langchain_core.messages import HumanMessage

from daemon.services import empress_love
from daemon.services.empress_love import FlagState
from daemon.services.context_block import _stable_id_for
from daemon.services.empress_love_context import (
    CONTEXT_KIND_EMPRESS_LOVE,
    EMPRESS_LOVE_TITLE,
    EMPRESS_LOVE_BLOCK_MAX_BYTES,
    _maybe_empress_love_context_message,
    build_empress_love_context_message,
    empress_love_block_state_in,
)


LOGGER_NAME = "daemon.services.empress_love_context"


class FakeRepo:
    def __init__(self, meta=None):
        self._meta = dict(meta or {})

    def get(self, instance_id):
        return SimpleNamespace(instance_metadata=dict(self._meta))

    def set_metadata(self, instance_id, key, value):
        self._meta[key] = value


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("Empress_Love", raising=False)
    monkeypatch.delenv("EMPRESS_LOVE", raising=False)
    empress_love.reset_for_tests()
    yield
    empress_love.reset_for_tests()


def _agent(agent_id):
    return SimpleNamespace(id=agent_id)


def _on_state():
    return FlagState(True, "db", "resolved")


def _off_state():
    return FlagState(False, "db", "resolved")


def _unreadable_state():
    return FlagState(False, "unreadable", "boom")


async def test_byte_cap_on_block():
    msg = build_empress_love_context_message(_on_state(), "inst-1")
    assert isinstance(msg, HumanMessage)
    assert len(msg.content.encode()) <= EMPRESS_LOVE_BLOCK_MAX_BYTES
    assert len(msg.content.encode()) == 1167


async def test_flag_off_no_block():
    empress_love._cache = _off_state()
    msg = await _maybe_empress_love_context_message(
        "inst-1", _agent("ari"), None, None, ""
    )
    assert msg is None


async def test_unreadable_no_block():
    empress_love._cache = _unreadable_state()
    msg = await _maybe_empress_love_context_message(
        "inst-1", _agent("ari"), None, FakeRepo({}), ""
    )
    assert msg is None


async def test_non_ari_no_block_even_flag_on(monkeypatch):
    # Gate first: no flag read. Prove by making the flag read raise.
    def _raise():
        raise RuntimeError("should not be called")

    import daemon.services.empress_love as _el
    monkeypatch.setattr(_el, "cached_flag_state", _raise)
    msg = await _maybe_empress_love_context_message(
        "inst-1", _agent("worker"), None, None, ""
    )
    assert msg is None


async def test_ari_on_block_shape():
    empress_love._cache = _on_state()
    msg = await _maybe_empress_love_context_message(
        "inst-42", _agent("ari"), None, None, ""
    )
    assert msg is not None
    assert msg.additional_kwargs.get("context_kind") == CONTEXT_KIND_EMPRESS_LOVE
    assert msg.additional_kwargs.get("injected_message") is True
    assert "Empress_Love" in msg.content  # title present in wrapper
    assert msg.id == _stable_id_for("empress_love", instance_id="inst-42")
    # title check via wrapper prefix
    assert msg.content.startswith(f"[SYSTEM CONTEXT: {EMPRESS_LOVE_TITLE}]")


async def test_on_block_byte_identical_across_assemblies():
    empress_love._cache = _on_state()
    m1 = await _maybe_empress_love_context_message(
        "inst-1", _agent("ari"), None, None, ""
    )
    m2 = await _maybe_empress_love_context_message(
        "inst-1", _agent("ari"), None, None, ""
    )
    assert m1 is not None and m2 is not None
    assert m1.content == m2.content
    assert m1.id == m2.id


async def test_on_then_off_exactly_one_supersede():
    # Prior delivery: marker "on".
    repo = FakeRepo({"empress_love_block_state": "on"})
    # Flag OFF now.
    empress_love._cache = _off_state()
    m1 = await _maybe_empress_love_context_message(
        "inst-1", _agent("ari"), None, repo, ""
    )
    assert m1 is not None
    # content is the OFF supersede text
    assert empress_love.render_off_text() in m1.content
    # Simulate consumer write.
    repo.set_metadata("inst-1", "empress_love_block_state", "off")
    m2 = await _maybe_empress_love_context_message(
        "inst-1", _agent("ari"), None, repo, ""
    )
    assert m2 is None


async def test_never_raise_on_flag_read(monkeypatch, caplog):
    import daemon.services.empress_love as _el

    def _raise():
        raise RuntimeError("boom")

    monkeypatch.setattr(_el, "cached_flag_state", _raise)
    with caplog.at_level("WARNING", logger=LOGGER_NAME):
        msg = await _maybe_empress_love_context_message(
            "inst-1", _agent("ari"), None, None, ""
        )
    assert msg is None
    assert any("block build failed" in r.message or "failed" in r.message.lower()
               for r in caplog.records)


async def test_empress_love_block_state_in_detection():
    on_msg = build_empress_love_context_message(_on_state(), "inst-1")
    off_msg = build_empress_love_context_message(_off_state(), "inst-1")
    assert empress_love_block_state_in([on_msg]) == "on"
    assert empress_love_block_state_in([off_msg]) == "off"
    assert empress_love_block_state_in([]) is None
    assert empress_love_block_state_in([HumanMessage(content="hi")]) is None


@pytest.mark.xfail(strict=True, reason="Part 3/3b/3c gates land in wave 2")
def test_no_authorized_bullet_names_a_refused_verb():
    from daemon.tools._tool_registry import DYNAMIC_TOOL_NAMES, KNOWN_TOOL_NAMES

    # Wave 2 registers the Empress-authorized verbs; none exist yet.
    authorized_verbs = ["empress_promote_staged_release"]
    for verb in authorized_verbs:
        assert verb in DYNAMIC_TOOL_NAMES
        assert verb in KNOWN_TOOL_NAMES


# ── Reachability proof (revision item 1) ────────────────────────────────

from unittest.mock import AsyncMock, MagicMock, patch

from daemon import constants as _consts
from daemon.registry import ContextInjectionConfig
from daemon.services.context_messages import assemble_context_messages


def _make_ari_manager():
    agent_meta = MagicMock()
    agent_meta.id = "ari"
    agent_meta.blueprint_inactive = False
    agent_meta.context_injection = ContextInjectionConfig(
        heuristic_match_shared_md_files=True,
    )
    agent_meta.skill_injection = False

    project = MagicMock()
    project.name = "SomeProject"
    project.to_dict.return_value = {"project_id": "p-1", "name": "SomeProject"}

    project_repo = MagicMock()
    project_repo.get.return_value = project
    project_repo.list_critical_notes.return_value = []
    project_repo.get_recent_history.return_value = []

    kv_repo = MagicMock()
    kv_repo.get_all_as_dict.return_value = {}

    skill_service = MagicMock()
    skill_service.inject_skills = AsyncMock(return_value=(None, []))

    manager = MagicMock()
    manager._project_repository = project_repo
    manager._shared_meta_kv_repo = kv_repo
    manager._skill_injection_service = skill_service

    instance_repository = MagicMock()
    instance_repository.get_tree_root_id.return_value = "root-id"
    return manager, instance_repository, agent_meta, project


@pytest.mark.asyncio
async def test_ari_receives_block_on_default_project_turn1(monkeypatch):
    import daemon.services.empress_love as _el
    monkeypatch.setattr(_el, "cached_flag_state", lambda: FlagState(True, "db", "resolved"))

    from daemon import constants as consts
    original = consts.SYSTEM_DEFAULT_PROJECT_ID
    consts.SYSTEM_DEFAULT_PROJECT_ID = "default-uuid"
    try:
        project = MagicMock()
        project.name = "__system_default__"
        project.to_dict.return_value = {"project_id": "default-uuid", "name": "__system_default__"}

        agent_meta = MagicMock()
        agent_meta.id = "ari"
        agent_meta.blueprint_inactive = False
        agent_meta.context_injection = ContextInjectionConfig(
            heuristic_match_shared_md_files=True,
        )
        agent_meta.skill_injection = False

        project_repo = MagicMock()
        project_repo.get.return_value = project
        project_repo.list_critical_notes.return_value = []
        project_repo.get_recent_history.return_value = []

        kv_repo = MagicMock()
        kv_repo.get_all_as_dict.return_value = {}

        skill_service = MagicMock()
        skill_service.inject_skills = AsyncMock(return_value=(None, []))

        manager = MagicMock()
        manager._project_repository = project_repo
        manager._shared_meta_kv_repo = kv_repo
        manager._skill_injection_service = skill_service

        instance_repository = MagicMock()
        instance_repository.get_tree_root_id.return_value = "root-id"

        persistent, _ = await assemble_context_messages(
            instance_id="inst-1", user_query="hi",
            project_id="default-uuid",
            agent_meta=agent_meta, manager=manager,
            instance_repository=instance_repository,
        )
        kinds = [m.additional_kwargs.get("context_kind") for m in persistent]
        assert "empress_love" in kinds, kinds
    finally:
        consts.SYSTEM_DEFAULT_PROJECT_ID = original


@pytest.mark.asyncio
async def test_nondefault_turn1_emits_exactly_one_empress_block(monkeypatch):
    import daemon.services.empress_love as _el
    monkeypatch.setattr(_el, "cached_flag_state", lambda: FlagState(True, "db", "resolved"))

    manager, instance_repository, agent_meta, project = _make_ari_manager()
    persistent, _ = await assemble_context_messages(
        instance_id="inst-1", user_query="hi",
        project_id="p-1",
        agent_meta=agent_meta, manager=manager,
        instance_repository=instance_repository,
    )
    empress_msgs = [
        m for m in persistent
        if m.additional_kwargs.get("context_kind") == "empress_love"
    ]
    assert len(empress_msgs) == 1


@pytest.mark.asyncio
async def test_non_ari_no_empress_block_on_turn1(monkeypatch):
    import daemon.services.empress_love as _el
    monkeypatch.setattr(_el, "cached_flag_state", lambda: FlagState(True, "db", "resolved"))

    manager, instance_repository, agent_meta, project = _make_ari_manager()
    agent_meta.id = "worker"
    persistent, _ = await assemble_context_messages(
        instance_id="inst-1", user_query="hi",
        project_id="p-1",
        agent_meta=agent_meta, manager=manager,
        instance_repository=instance_repository,
    )
    empress_msgs = [
        m for m in persistent
        if m.additional_kwargs.get("context_kind") == "empress_love"
    ]
    assert len(empress_msgs) == 0


# ── Consumer contract (revision item 5) ─────────────────────────────────

def test_consumer_contract_on_block():
    msg = build_empress_love_context_message(FlagState(True, "db", "resolved"), "inst-1")
    assert empress_love_block_state_in([msg]) == "on"


def test_consumer_contract_off_supersede():
    msg = build_empress_love_context_message(FlagState(False, "db", "resolved"), "inst-1")
    assert empress_love_block_state_in([msg]) == "off"


def test_consumer_contract_empty_and_foreign():
    assert empress_love_block_state_in([]) is None
    assert empress_love_block_state_in([HumanMessage(content="hi")]) is None
