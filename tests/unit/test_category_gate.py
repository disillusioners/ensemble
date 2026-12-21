"""Pins for the btcost-r2-m1-gate module.

Covers:
  * :func:`daemon.tools._category_gate.agent_holds_tool_category` — both
    registry states, fail-open shapes, deny-wins, innate expansion;
  * the ``## Knowledge Base`` block gate in ``daemon.loader`` (holder gets
    the block byte-identical; non-holder gets none; kill switch restores
    unconditional injection);
  * the KV render budget + compact render + byte-stability.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path if False else True:
    pass
import sys
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from daemon.registry import get_registry
from daemon.tools._category_gate import agent_holds_tool_category
from daemon.tools._tool_registry import clear_registry, scan_tools_for_full_docs
from daemon.tools.instance import create_instance_tools
from daemon.loader import compose_system_prompt, load_and_cache_prompt
from daemon.services.context_messages import (
    build_shared_meta_kv_message,
    KV_RENDER_KEY_CAP_CHARS,
    KV_RENDER_SECTION_CAP_CHARS,
    KV_RENDER_OMITTED_TAIL_KEY,
    kb_block_require_tool_enabled,
    kv_ambient_require_tool_enabled,
)


# ─── Helpers ────────────────────────────────────────────────────────────────


def _real_meta(role: str):
    return get_registry().get_resolved(role)


def _warm():
    from daemon.loader import _ensure_tool_metadata_populated
    _ensure_tool_metadata_populated()


# ─── 1. Category gate: fail-open shapes ─────────────────────────────────────


class TestCategoryGateFailOpen:
    def test_agent_meta_none_is_holder(self):
        assert agent_holds_tool_category(None, "knowledge") is True
        assert agent_holds_tool_category(None, "shared_meta_kv") is True

    def test_tools_none_is_holder(self):
        assert agent_holds_tool_category(SimpleNamespace(tools=None), "knowledge") is True

    def test_unreadable_allow_shape_is_holder(self):
        meta = SimpleNamespace(tools=SimpleNamespace(allow="bash", deny=None), innate_skills=[])
        assert agent_holds_tool_category(meta, "knowledge") is True

    def test_dict_agent_meta_supported(self):
        held = {"tools": {"allow": ["knowledge"], "deny": None}, "innate_skills": []}
        not_held = {"tools": {"allow": ["bash"], "deny": None}, "innate_skills": []}
        assert agent_holds_tool_category(held, "knowledge") is True
        assert agent_holds_tool_category(not_held, "knowledge") is False

    def test_empty_allow_empty_deny_is_holder(self):
        meta = SimpleNamespace(tools=SimpleNamespace(allow=[], deny=None), innate_skills=[])
        assert agent_holds_tool_category(meta, "knowledge") is True

    def test_deny_wins_over_allow(self):
        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=["knowledge"], deny=["knowledge"]), innate_skills=[]
        )
        assert agent_holds_tool_category(meta, "knowledge") is False

    def test_innate_expansion_never_grants_knowledge(self):
        meta = SimpleNamespace(
            tools=SimpleNamespace(allow=["bash"], deny=None), innate_skills=["todo"]
        )
        assert agent_holds_tool_category(meta, "knowledge") is False


# ─── 2. Category gate: shipped roles ─────────────────────────────────────────


class TestCategoryGateShippedRoles:
    def test_knowledge_holders(self):
        _warm()
        for role in ("leader", "developer", "planner"):
            meta = _real_meta(role)
            assert agent_holds_tool_category(meta, "knowledge") is True, role

    def test_knowledge_non_holders(self):
        _warm()
        for role in ("ari", "explorer", "kb-writer", "kb-importer"):
            meta = _real_meta(role)
            assert agent_holds_tool_category(meta, "knowledge") is False, role

    def test_shared_meta_kv_matches_tool_surface(self):
        _warm()
        manager = MagicMock(name="InstanceManager")
        manager.config.llm.allowed_models = []
        manager.config.daemon.port = 0
        for role in ("ari", "leader", "developer", "worker", "tester", "explorer", "sonic-coder"):
            meta = _real_meta(role)
            tools = create_instance_tools(manager, f"iid-{role}", role)
            exposed = any(getattr(t, "name", None) == "shared_meta_kv" for t in tools)
            assert agent_holds_tool_category(meta, "shared_meta_kv") == bool(exposed), role


# ─── 3. Registry-state independence (populated vs empty) ─────────────────────


class TestCategoryGateRegistryStates:
    def _answers(self, metas):
        return [agent_holds_tool_category(m, "knowledge") for m in metas]

    def test_category_name_case_identical_in_both_states(self):
        metas = [
            {"tools": {"allow": ["knowledge"], "deny": None}, "innate_skills": []},
            {"tools": {"allow": ["bash"], "deny": None}, "innate_skills": []},
            {"tools": {"allow": [], "deny": None}, "innate_skills": []},
            {"tools": {"allow": ["knowledge"], "deny": ["knowledge"]}, "innate_skills": []},
            None,
        ]
        # populated state
        _warm()
        warm = self._answers(metas)
        # empty state: clear + run helper (it re-warms, proving state-independence)
        clear_registry()
        cold = self._answers(metas)
        assert warm == cold, (warm, cold)

    def test_kv_category_identical_in_both_states(self):
        metas = [
            SimpleNamespace(tools=SimpleNamespace(allow=["shared_meta_kv"], deny=None), innate_skills=[]),
            SimpleNamespace(tools=SimpleNamespace(allow=["bash"], deny=None), innate_skills=[]),
            SimpleNamespace(tools=SimpleNamespace(allow=[], deny=None), innate_skills=[]),
        ]
        _warm()
        warm = [agent_holds_tool_category(m, "shared_meta_kv") for m in metas]
        clear_registry()
        cold = [agent_holds_tool_category(m, "shared_meta_kv") for m in metas]
        assert warm == cold == [True, False, True]


# ─── 4. KB block gate (loader) ──────────────────────────────────────────────


class TestKbBlockGate:
    def test_holder_gets_block_byte_identical(self, tmp_path):
        _warm()
        # a holder (leader) with the knowledge content
        content = "## Knowledge Base\n\nhello world"
        # compose without meta (fail-open) -> block present (today's behaviour)
        out = compose_system_prompt({"soul": "S"}, shared_knowledge=content)
        assert "## Knowledge Base" in out
        # with a holder meta -> block present, identical text
        meta = {"tools": {"allow": ["knowledge"], "deny": None}, "innate_skills": []}
        out2 = compose_system_prompt({"soul": "S"}, shared_knowledge=content, agent_meta=meta)
        assert out == out2  # byte-identical for holders

    def test_non_holder_gets_no_block(self):
        _warm()
        content = "## Knowledge Base\n\nhello world"
        meta = {"tools": {"allow": ["bash"], "deny": None}, "innate_skills": []}
        out = compose_system_prompt({"soul": "S"}, shared_knowledge=content, agent_meta=meta)
        assert "## Knowledge Base" not in out

    def test_kill_switch_restores_unconditional(self, monkeypatch):
        monkeypatch.setenv("ENSEMBLE_KB_BLOCK_REQUIRE_TOOL", "0")
        assert kb_block_require_tool_enabled() is False
        content = "## Knowledge Base\n\nhello world"
        meta = {"tools": {"allow": ["bash"], "deny": None}, "innate_skills": []}
        out = compose_system_prompt({"soul": "S"}, shared_knowledge=content, agent_meta=meta)
        assert "## Knowledge Base" in out  # unconditional

    def test_switch_defaults_on(self, monkeypatch):
        monkeypatch.delenv("ENSEMBLE_KB_BLOCK_REQUIRE_TOOL", raising=False)
        assert kb_block_require_tool_enabled() is True

    def test_rag_off_path(self):
        # When RAG is off the loader returns "" -> no block regardless.
        out = compose_system_prompt({"soul": "S"}, shared_knowledge="", agent_meta={"tools": {"allow": ["bash"], "deny": None}})
        assert "## Knowledge Base" not in out


# ─── 5. KV render budget + compact + byte-stability ──────────────────────────


class TestKvRenderBudget:
    def test_compact_render(self):
        msg = build_shared_meta_kv_message({"chair": "alpha"}, stable_id="kv:x")
        assert msg is not None
        assert '"chair":"alpha"' in msg.content

    def test_two_renders_identical(self):
        a = build_shared_meta_kv_message({"a": 1, "b": 2}, stable_id="kv:x")
        b = build_shared_meta_kv_message({"a": 1, "b": 2}, stable_id="kv:x")
        assert a is not None and b is not None
        assert a.content == b.content

    def test_per_key_truncation_marker(self):
        big = "x" * (KV_RENDER_KEY_CAP_CHARS + 500)
        msg = build_shared_meta_kv_message({"big": big}, stable_id="kv:x")
        assert msg is not None
        assert "truncated +" in msg.content

    def test_section_cap_sheds_with_tail_key(self):
        # Build a partition that exceeds the section cap.
        kv = {f"k{i:02d}": "v" * 200 for i in range(40)}
        msg = build_shared_meta_kv_message(kv, stable_id="kv:x")
        assert msg is not None
        assert KV_RENDER_OMITTED_TAIL_KEY in msg.content

    def test_w10_skip_stays(self):
        big = {"blob": "x" * 40_000}
        msg = build_shared_meta_kv_message(big)
        # W10 skip: a >32k escaped body returns None
        assert msg is None

    def test_empty_returns_none(self):
        assert build_shared_meta_kv_message(None) is None
        assert build_shared_meta_kv_message({}) is None
