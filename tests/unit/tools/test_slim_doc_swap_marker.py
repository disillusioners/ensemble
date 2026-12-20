"""Unit pins for the core-swap marker opt-in + loader footer dedup."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from daemon.loader import load_tools_doc_for_agent
from daemon.tools._schema_registry import (
    clear_payload_cache,
    openai_tool_payloads,
)
from daemon.tools.instance import create_instance_tools


def _make_tool():
    from langchain_core.tools import tool

    @tool
    def my_tool(x: int) -> int:
        """slim desc"""
        return x

    t = my_tool
    t._full_doc_ = "FULL DOC for my_tool with details."
    return t


def test_marker_swap(monkeypatch: pytest.MonkeyPatch) -> None:
    t = _make_tool()
    t._slim_doc_target = True

    monkeypatch.delenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", raising=False)
    clear_payload_cache()
    slim = openai_tool_payloads([t])[0]
    slim_desc = slim["function"]["description"]
    slim_params = json.dumps(
        slim["function"]["parameters"], sort_keys=True, separators=(",", ":")
    )

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
    clear_payload_cache()
    full = openai_tool_payloads([t])[0]
    full_desc = full["function"]["description"]
    full_params = json.dumps(
        full["function"]["parameters"], sort_keys=True, separators=(",", ":")
    )

    assert slim_desc == "slim desc"
    assert full_desc == t._full_doc_
    assert slim_params == full_params


def test_boundary_no_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    t = _make_tool()
    # no marker set

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
    clear_payload_cache()
    p = openai_tool_payloads([t])[0]
    assert p["function"]["description"] == "slim desc"


def test_qw1_legacy_spawn_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "1")
    clear_payload_cache()
    tools = create_instance_tools(manager, "core-swap-test", "leader")
    payloads = openai_tool_payloads(tools)
    slim_desc = next(
        p for p in payloads if p["function"]["name"] == "spawn_instance"
    )["function"]["description"]

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
    clear_payload_cache()
    tools = create_instance_tools(manager, "core-swap-test", "leader")
    payloads = openai_tool_payloads(tools)
    full_desc = next(
        p for p in payloads if p["function"]["name"] == "spawn_instance"
    )["function"]["description"]

    assert full_desc != slim_desc
    assert len(full_desc) > len(slim_desc)


@pytest.fixture()
def real_registry(monkeypatch):
    import daemon
    import daemon.registry
    from daemon.registry import AgentRegistry
    from daemon.tools._tool_registry import (
        _full_docs,
        _tool_metadata,
        clear_registry,
    )
    from pathlib import Path

    agents_dir = Path(daemon.__file__).parent.parent / "agents"
    registry = AgentRegistry(agents_dir)
    registry.discover()
    monkeypatch.setattr(daemon.registry, "_registry", registry)

    saved_metadata = dict(_tool_metadata)
    saved_full_docs = dict(_full_docs)
    clear_registry()

    yield

    _tool_metadata.clear()
    _tool_metadata.update(saved_metadata)
    _full_docs.clear()
    _full_docs.update(saved_full_docs)


def test_loader_footer(real_registry) -> None:
    docs = load_tools_doc_for_agent("sonic-leader")
    footer = 'Use tool_help("tool_name") for detailed documentation.'
    assert docs.count(footer) == 1
    headers = [ln for ln in docs.splitlines() if ln.startswith("## ")]
    avail = [ln for ln in docs.splitlines() if "**Available tools:**" in ln]
    assert len(avail) == len(headers)
    assert len(headers) > 1
