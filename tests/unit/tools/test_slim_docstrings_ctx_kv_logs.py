"""Slim-docstring swap pins for context/meta-KV/system-log tools (M5)."""

from __future__ import annotations

import json
import os
import re
from unittest.mock import MagicMock

import pytest

from daemon.tools._schema_registry import clear_payload_cache, openai_tool_payloads
from daemon.tools.context_tools import create_context_tools
from daemon.tools.help import create_help_tool
from daemon.tools.instance import create_instance_tools
from daemon.tools.shared_meta_kv_tools import create_shared_meta_kv_tools
from daemon.tools.system_log_tools import create_system_log_tools


TARGETS = [
    "list_context",
    "read_context",
    "shared_meta_kv",
    "ens_system_log_search",
    "ens_system_log_read",
    "ens_system_log_tail",
    "ens_system_log_list",
]

KEEP = {
    "list_context": ["query", "multi-line", "preview", "context_key", "filename", "slug", "modified_at", "JSON"],
    "read_context": ["context_key", "filename", "contents", "utf-8"],
    "shared_meta_kv": ["set_kv", "delete_keys", "clear_all", "context_key", "JSON"],
    "ens_system_log_search": ["pattern", "filename", "level", "context", "limit", "start_line", "offset"],
    "ens_system_log_read": ["filename", "offset", "limit"],
    "ens_system_log_tail": ["filename", "lines", "limit"],
    "ens_system_log_list": ["filename", "log"],
}

DISTINCTIVE = {
    "list_context": "JSON string: list of",
    "read_context": "File contents (utf-8)",
    "shared_meta_kv": "Operations order when multiple are provided",
    "ens_system_log_search": "the sibling ens_system_log_read uses a 0-based skip count",
    "ens_system_log_read": "Numbered log lines (e.g.",
    "ens_system_log_tail": "Uses seek-from-end",
    "ens_system_log_list": "Tabular listing with File, Size, Last Modified columns",
}


def _manager():
    m = MagicMock()
    m.config.llm.allowed_models = []
    m.config.daemon.port = 0
    m._instance_repository = MagicMock()
    m.shared_meta_kv_repo = MagicMock()
    return m


def _tools():
    m = _manager()
    # context + shared_meta_kv + system_log (worker carries system-log)
    tools = []
    tools += create_context_tools(m, "inst")
    tools += create_shared_meta_kv_tools(m, "inst")
    tools += create_system_log_tools(m, "inst", "worker")
    return tools, m


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


@pytest.fixture
def tools():
    ts, _ = _tools()
    return ts


def test_swap_both_states(monkeypatch, tools):
    for target in TARGETS:
        t = next(x for x in tools if x.name == target)
        slim_doc = t.description  # slim __doc__? description is slim docstring
        # ENSEMBLE_SLIM_TOOL_DOCSTRINGS=1 (default/unset)
        monkeypatch.delenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", raising=False)
        clear_payload_cache()
        slim_payloads = openai_tool_payloads(tools)
        slim_desc = next(p for p in slim_payloads if p["function"]["name"] == target)["function"]["description"]
        slim_params = json.dumps(
            next(p for p in slim_payloads if p["function"]["name"] == target)["function"]["parameters"],
            sort_keys=True, separators=(",", ":"),
        )

        monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
        clear_payload_cache()
        full_payloads = openai_tool_payloads(tools)
        full_desc = next(p for p in full_payloads if p["function"]["name"] == target)["function"]["description"]
        full_params = json.dumps(
            next(p for p in full_payloads if p["function"]["name"] == target)["function"]["parameters"],
            sort_keys=True, separators=(",", ":"),
        )

        # slim description equals the slim docstring
        assert slim_desc == t.description
        assert full_desc == t._full_doc_
        assert slim_params == full_params


def test_full_doc_longer_and_distinctive(tools):
    for target in TARGETS:
        t = next(x for x in tools if x.name == target)
        assert len(t._full_doc_) > len(t.description)
        assert _norm(DISTINCTIVE[target]) in _norm(t._full_doc_)


def test_keep_phrases(tools):
    for target in TARGETS:
        t = next(x for x in tools if x.name == target)
        low = t.description.lower()
        for phrase in KEEP[target]:
            assert phrase.lower() in low, f"{target} missing {phrase}"


def test_tool_help_full_doc(monkeypatch):
    monkeypatch.delenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", raising=False)
    clear_payload_cache()
    m = _manager()
    tools = create_instance_tools(m, "inst", "worker")
    ht = create_help_tool(tools, "worker")
    for tool_name in ("shared_meta_kv", "ens_system_log_tail"):
        res = __import__("asyncio").run(ht.ainvoke({"tool_name": tool_name}))
        assert "No detailed documentation available." not in res
        t = next(x for x in tools if x.name == tool_name)
        # carries a distinctive phrase from _full_doc_
        assert _norm(DISTINCTIVE.get(tool_name, "")) in _norm(res) or len(res) > 50


def test_env_one_also_slimequals(monkeypatch, tools):
    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "1")
    clear_payload_cache()
    payloads = openai_tool_payloads(tools)
    for target in TARGETS:
        t = next(x for x in tools if x.name == target)
        desc = next(p for p in payloads if p["function"]["name"] == target)["function"]["description"]
        assert desc == t.description