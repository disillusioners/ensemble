"""kv-tool-gate (2026-12-21) — the ambient Shared Meta KV block requires the tool.

Front-door order (2026-12-21): the ambient ``[SYSTEM CONTEXT: Shared Meta
KV]`` block used to be gated ONLY by the freshness / system-default flags,
never by ``tools.allow``. An agent that lost the ``shared_meta_kv`` category
(e.g. ``ari`` at 5b97a2966, Emperor ruling) kept paying ~10 KB/turn with no
tool left to read or clear the partition. This module pins the durable
suppression at the injection seam:

* :func:`ambient_kv_tool_held` resolves the agent's EFFECTIVE allow-list
  through the tool layer's own resolver pair (no second parser).
* :func:`kv_ambient_require_tool_enabled` is the house-convention kill
  switch ``ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL`` (default ON; ``=0`` restores
  the unconditional injection).
* The three emission sites (turn-1 default-project, turn-1 non-default,
  the per-turn refresh branch) consult ONE per-assembly gate local, and a
  non-holder's partition is never even fetched.

The consistency pin (class ``TestToolLayerConsistency``) is the behavioural
proof that the seam and ``create_instance_tools`` agree per role: if a
future change makes the tool surface and this helper disagree, it goes RED.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from daemon.registry import get_registry
from daemon.services.context_messages import (
    CONTEXT_KIND_SHARED_META_KV,
    _ambient_kv_gate,
    ambient_kv_tool_held,
    assemble_context_messages,
    kv_ambient_require_tool_enabled,
)
from daemon.tools.instance import create_instance_tools


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _real_meta(role: str) -> Any:
    """The REAL resolved meta.json metadata for ``role`` (tools + innate)."""
    return get_registry().get_resolved(role)


def _agent_meta_for(role: str) -> SimpleNamespace:
    """Real ``tools`` / ``innate_skills``; unrelated flags stubbed inert.

    The seam under test reads ONLY ``tools`` (and ``innate_skills`` via the
    tool layer). Everything else is pinned to its inert value so the
    orchestrator does not wander into RAG / skills / blueprint / POK.
    """
    real = _real_meta(role)
    return SimpleNamespace(
        id=role,
        tools=real.tools,
        innate_skills=real.innate_skills,
        blueprint_inactive=True,
        context_injection=None,
        skill_injection=False,
    )


class _RecordingKVRepo:
    """KV repo stub that records every partition read."""

    def __init__(self, data: dict[str, Any] | None) -> None:
        self.data = data or {}
        self.calls: list[str] = []

    def get_all_as_dict(self, context_key: str) -> dict[str, Any]:
        self.calls.append(context_key)
        return dict(self.data)


def _make_manager(kv_repo: _RecordingKVRepo) -> tuple[Any, Any]:
    """Stub manager + instance repository; KV repo is the recorder."""
    project_repo = MagicMock()
    project_repo.get.return_value = None  # no project row
    project_repo.list_critical_notes.return_value = []
    project_repo.get_recent_history.return_value = []

    manager = MagicMock()
    manager._project_repository = project_repo
    manager._shared_meta_kv_repo = kv_repo
    manager._skill_injection_service = None
    # Keep the unrelated every-turn seams inert (POK needs an engine; the
    # room block needs a room service).
    manager._engine = None
    manager._room_chat_service = None

    instance_repository = MagicMock()
    instance_repository.get_tree_root_id.return_value = "root-id"
    instance_repository.get.return_value = None
    return manager, instance_repository


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _kv_blocks(result: list[Any]) -> list[Any]:
    return [
        m
        for m in result
        if m.additional_kwargs.get("context_kind") == CONTEXT_KIND_SHARED_META_KV
    ]


# The three emission sites, addressed through the public orchestrator.
# (label, kwargs overrides)
_THREE_PATHS = [
    ("turn1_default_project", {"project_already_injected": False, "default_project": True}),
    ("turn1_non_default", {"project_already_injected": False, "default_project": False}),
    ("refresh_turn2", {"project_already_injected": True, "default_project": False}),
]


async def _assemble(
    *,
    role: str,
    kv: dict[str, Any] | None,
    project_already_injected: bool,
    default_project: bool,
) -> tuple[list[Any], _RecordingKVRepo]:
    from daemon import constants

    kv_repo = _RecordingKVRepo(kv)
    manager, instance_repo = _make_manager(kv_repo)
    project_id = (
        constants.SYSTEM_DEFAULT_PROJECT_ID if default_project else "proj-1"
    )
    persistent, ephemeral = await assemble_context_messages(
        instance_id="inst-kv-gate",
        user_query="hi",
        project_id=project_id,
        agent_meta=_agent_meta_for(role),
        manager=manager,
        instance_repository=instance_repo,
        parent_id=None,
    )
    return list(persistent) + list(ephemeral), kv_repo


@pytest.fixture
def kv_seam_flags_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Freshness + system-default flags ON, tool gate at its default."""
    monkeypatch.delenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", raising=False)
    monkeypatch.delenv("ENSEMBLE_AMBIENT_KV_FRESH", raising=False)
    monkeypatch.setattr(
        "daemon.services.context_messages._resolve_ambient_kv_fresh",
        lambda: True,
        raising=False,
    )
    monkeypatch.setattr(
        "daemon.services.context_messages._resolve_kv_ambient_system_default_enabled",
        lambda: True,
        raising=False,
    )


# ─── A. helper truth table ───────────────────────────────────────────────────


class TestAmbientKvToolHeld:
    """The effective-allow resolution, per real and synthetic shapes."""

    def test_ari_real_meta_does_not_hold_it(self) -> None:
        # ari lost the category at 5b97a2966 (Emperor ruling) — 47 allow
        # entries now (was 46; +1 metrics-read, op-instruments cut
        # 2027-01-01; the +1 before that was futurer_sweep_tick,
        # Empress_Love wave 3 Part 4), none of them shared_meta_kv.
        meta = _real_meta("ari")
        assert len(meta.tools.allow) == 47
        assert "shared_meta_kv" not in meta.tools.allow
        assert ambient_kv_tool_held(meta) is False

    @pytest.mark.parametrize(
        "role", ["leader", "developer", "sonic-coder", "worker", "tester"]
    )
    def test_roles_that_really_carry_it_hold_it(self, role: str) -> None:
        meta = _real_meta(role)
        assert "shared_meta_kv" in meta.tools.allow
        assert ambient_kv_tool_held(meta) is True

    def test_synthetic_allow_without_it(self) -> None:
        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=["bash", "help"], deny=None),
            innate_skills=[],
        )
        assert ambient_kv_tool_held(meta) is False

    def test_synthetic_allow_with_it(self) -> None:
        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=["shared_meta_kv"], deny=None),
            innate_skills=[],
        )
        assert ambient_kv_tool_held(meta) is True

    def test_dict_shape_is_handled(self) -> None:
        held = SimpleNamespace(
            tools={"allow": ["shared_meta_kv"], "deny": None}, innate_skills=[]
        )
        not_held = SimpleNamespace(
            tools={"allow": ["bash"], "deny": None}, innate_skills=[]
        )
        assert ambient_kv_tool_held(held) is True
        assert ambient_kv_tool_held(not_held) is False

    def test_deny_wins_over_allow(self) -> None:
        # The tool layer removes denied entries from the allowed set.
        meta = SimpleNamespace(
            tools=SimpleNamespace(
                allow=["shared_meta_kv"], deny=["shared_meta_kv"]
            ),
            innate_skills=[],
        )
        assert ambient_kv_tool_held(meta) is False

    def test_tools_none_is_fail_open(self) -> None:
        # Mirrors _apply_tool_filter's no-config path: all tools allowed.
        assert ambient_kv_tool_held(SimpleNamespace(tools=None)) is True

    def test_agent_meta_none_is_fail_open(self) -> None:
        assert ambient_kv_tool_held(None) is True

    def test_empty_allow_no_deny_is_the_all_tools_grant(self) -> None:
        # The `watcher` case: resolve_tool_filter returns None (all tools) —
        # never under-inject an ambiguous role.
        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=[], deny=None), innate_skills=[]
        )
        assert ambient_kv_tool_held(meta) is True

    def test_innate_expansion_never_grants_it(self) -> None:
        from daemon.tools.instance import expand_allow_for_innate_skills

        assert "shared_meta_kv" not in (
            expand_allow_for_innate_skills(["bash"], ["todo"]) or []
        )
        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=["bash"], deny=None),
            innate_skills=["todo"],
        )
        assert ambient_kv_tool_held(meta) is False

    def test_empty_allow_with_deny_matches_the_tool_layer(self) -> None:
        """The empty-allow + non-empty-deny shape — the DEFAULT-UNIVERSE
        branch of ``resolve_tool_filter`` — agrees with the real tool
        surface.

        This is the ONE shape whose answer depends on the tool registry's
        scan state (the default universe is built from the registered
        categories). The production daemon is always WARM at assembly time
        (the instance's tools were built at spawn, which scans the
        registry), so the pin below warms it explicitly and asserts
        parity with ``create_instance_tools``.
        """
        from unittest.mock import MagicMock

        from daemon.tools.instance import create_instance_tools

        manager = MagicMock(name="InstanceManager")
        manager.config.llm.allowed_models = []
        manager.config.daemon.port = 0
        # Warm the registry the way the spawn path does.
        create_instance_tools(manager, "iid-warm", "leader")

        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=[], deny=["edit_file"]),
            innate_skills=[],
        )
        assert ambient_kv_tool_held(meta) is True

    def test_deny_wins_in_every_registry_state(self) -> None:
        """Deny beats allow regardless of the registry scan state.

        The category name and the tool name are BOTH ``shared_meta_kv``,
        so the deny entry removes the tool whether it is resolved as a
        category or as a literal name.
        """
        meta = SimpleNamespace(
            tools=SimpleNamespace(
                allow=["shared_meta_kv"], deny=["shared_meta_kv"]
            ),
            innate_skills=[],
        )
        assert ambient_kv_tool_held(meta) is False


# ─── B. seam, holder ────────────────────────────────────────────────────────


class TestSeamHolder:
    @pytest.mark.parametrize(
        "label,overrides", _THREE_PATHS, ids=[p[0] for p in _THREE_PATHS]
    )
    def test_holder_gets_the_block_and_the_fetch(
        self, kv_seam_flags_on, label: str, overrides: dict
    ) -> None:
        result, kv_repo = _run(
            _assemble(role="leader", kv={"topic": "auth"}, **overrides)
        )
        blocks = _kv_blocks(result)
        assert len(blocks) == 1, f"{label}: holder must get the KV block"
        assert "topic" in blocks[0].content
        assert kv_repo.calls == ["inst-kv-gate"], (
            f"{label}: holder path must read the tree-root partition once"
        )


# ─── C. seam, non-holder ────────────────────────────────────────────────────


class TestSeamNonHolder:
    @pytest.mark.parametrize(
        "label,overrides", _THREE_PATHS, ids=[p[0] for p in _THREE_PATHS]
    )
    def test_non_holder_gets_no_block_and_no_fetch(
        self, kv_seam_flags_on, label: str, overrides: dict
    ) -> None:
        result, kv_repo = _run(
            _assemble(role="ari", kv={"topic": "auth"}, **overrides)
        )
        assert _kv_blocks(result) == [], (
            f"{label}: a non-holder must not receive the ambient KV block"
        )
        assert kv_repo.calls == [], (
            f"{label}: the fetched metadata feeds ONLY this block — "
            f"a non-holder must skip the DB read too"
        )


# ─── D. empty partition ────────────────────────────────────────────────────


class TestEmptyPartitionUnchanged:
    @pytest.mark.parametrize("role", ["leader", "ari"])
    def test_empty_partition_emits_nothing(self, kv_seam_flags_on, role: str) -> None:
        result, kv_repo = _run(
            _assemble(
                role=role,
                kv={},
                project_already_injected=False,
                default_project=False,
            )
        )
        assert _kv_blocks(result) == []
        if role == "leader":
            # Holder path unchanged: the read still happens, the builder
            # returns None on the empty partition.
            assert kv_repo.calls == ["inst-kv-gate"]
        else:
            assert kv_repo.calls == []


# ─── E. kill switch ────────────────────────────────────────────────────────


class TestKillSwitch:
    def test_switch_defaults_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", raising=False)
        assert kv_ambient_require_tool_enabled() is True

    @pytest.mark.parametrize("value", ["0", "false", "no", "off", " OFF "])
    def test_disable_values(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", value)
        assert kv_ambient_require_tool_enabled() is False

    def test_gate_off_restores_the_non_holder_block(
        self, kv_seam_flags_on, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The incident-revert path: =0 restores the unconditional injection.
        monkeypatch.setenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", "0")
        result, kv_repo = _run(
            _assemble(
                role="ari",
                kv={"topic": "auth"},
                project_already_injected=False,
                default_project=False,
            )
        )
        assert len(_kv_blocks(result)) == 1
        assert kv_repo.calls == ["inst-kv-gate"]

    def test_gate_explicit_on_suppresses(
        self, kv_seam_flags_on, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", "1")
        result, kv_repo = _run(
            _assemble(
                role="ari",
                kv={"topic": "auth"},
                project_already_injected=False,
                default_project=False,
            )
        )
        assert _kv_blocks(result) == []
        assert kv_repo.calls == []

    def test_gate_composition(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ari = _real_meta("ari")
        leader = _real_meta("leader")
        monkeypatch.setenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", "0")
        assert _ambient_kv_gate(ari) is True  # switch off ⇒ unconditional
        assert _ambient_kv_gate(leader) is True
        monkeypatch.delenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL")
        assert _ambient_kv_gate(ari) is False
        assert _ambient_kv_gate(leader) is True


# ─── F. consistency pin: same definition as the tool layer ────────────────


def _manager_for_tool_surface() -> MagicMock:
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    return manager


class TestToolLayerConsistency:
    """``ambient_kv_tool_held(meta)`` == the REAL exposed tool surface.

    The helper claims to be "the same definition as the tool layer"; this
    class proves it behaviourally by building the real per-role surface.
    """

    @pytest.mark.parametrize(
        "role", ["ari", "leader", "sonic-leader", "developer"]
    )
    def test_first_half(self, role: str) -> None:
        self._check(role)

    @pytest.mark.parametrize(
        "role", ["worker", "tester", "explorer", "sonic-coder"]
    )
    def test_second_half(self, role: str) -> None:
        self._check(role)

    @staticmethod
    def _check(role: str) -> None:
        meta = _real_meta(role)
        tools = create_instance_tools(
            _manager_for_tool_surface(), "iid-consistency", role
        )
        exposed = {
            getattr(t, "name", None)
            for t in tools
            if getattr(t, "name", None) == "shared_meta_kv"
        }
        assert ambient_kv_tool_held(meta) == bool(exposed), (
            f"{role}: the seam and the tool surface disagree about "
            f"shared_meta_kv (helper={ambient_kv_tool_held(meta)}, "
            f"surface={bool(exposed)})"
        )
