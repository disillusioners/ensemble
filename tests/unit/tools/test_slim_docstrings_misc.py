"""Unit pins for the M7 slim-docstring lane (seven high-payload tools).

The seven tools covered here already carried a ``_full_doc_`` attribute
(used by ``tool_help``); this module verifies that the model-facing
``__doc__`` was slimmed while the full contract survives in
``_full_doc_`` and that the QW1 swap marker (``_slim_doc_target``) is
opted in, so ``ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0`` restores the full text.
"""
from __future__ import annotations

import inspect
import json
import os
import re
from typing import Any
from unittest.mock import MagicMock

import pytest

from daemon.tools._schema_registry import clear_payload_cache, openai_tool_payloads
from daemon.tools.help import create_help_tool
from daemon.tools.instance import create_instance_tools


# --------------------------------------------------------------------------- #
# Per-tool metadata
# --------------------------------------------------------------------------- #
ROLE_FOR = {
    "generate_chart": "ari",
    "generate_image": "ari",
    "skill_feedback": "ari",
    "board_link": "ari",
    "view_write": "ari",
    "project_cn_add": "leader",
    "kms_attach": "worker",
}

# One distinctive sentence per tool, taken from the PRE-SLIM (old)
# serialized description. Each must survive in the new ``_full_doc_`` after
# whitespace normalisation — this is the "no loss" pin.
OLD_SENTENCE = {
    "generate_chart": "Use this for any structural artifact: architectures, process flows, state machines, data models, timelines.",
    "generate_image": "Paste each returned marker line VERBATIM on its own line where the image should appear in your reply — never wrap, strip, or reformat markers.",
    "skill_feedback": "Both feed the per-skill usefulness rollup and the skill-keeper evolution loop directly — the agent's judgments become training signal for the next skill revision.",
    "project_cn_add": "Truncation never substitutes for this rejection.",
    "kms_attach": "This tool is the ONLY way a secret-shaped ``env_key`` gets written going forward in the new flow (LANE-2 env-ref mode).",
    "board_link": "A link WITHOUT the param still shows the gate form.",
    "view_write": "Served byte-for-byte — the tool never wraps, mutates or sanitises it.",
}

KEEP_PHRASES = {
    "generate_chart": [
        "Generate a validated Mermaid diagram",
        "description",
        "diagram_type",
        "project_id",
        "fresh",
        "render_image",
        "Charter",
    ],
    "generate_image": [
        "prompt",
        "aspect_ratio",
        "width",
        "height",
        "n",
        "seed",
        "prompt_optimizer",
        "markers",
        "Error",
    ],
    "skill_feedback": [
        "Record feedback on a skill's usefulness",
        "skill_id",
        "applied",
        "usefulness",
        "note",
        "improvement_note",
        "pf:",
    ],
    "project_cn_add": [
        "critical notes",
        "entry_id",
        "summary",
        "priority",
        "reference",
        "detail_ref",
        "category",
        "source_agent",
        "REJECT",
        "supersede",
    ],
    "kms_attach": [
        "handle",
        "env_source",
        "env_key",
        "MCP",
        "__KMS_REF__",
        "__KMS_ENV__",
        "exactly one",
        "ERROR: INVALID_ARGUMENT",
    ],
    "board_link": ["board", "link", "refresh"],
    "view_write": ["view", "publish", "write", "path", "html", "title", "overwrite", "refresh"],
}

# Distinctive phrases that live ONLY in ``_full_doc_`` (not the slim doc).
FULL_DOC_ONLY_PHRASE = {
    "generate_chart": "npx -y @mermaid-js/mermaid-cli",
    "generate_image": "MARKER DISCIPLINE",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# --------------------------------------------------------------------------- #
# Tool builders
# --------------------------------------------------------------------------- #
_TOOL_CACHE: dict[str, list[Any]] = {}


def _tools_for(role: str) -> list[Any]:
    if role not in _TOOL_CACHE:
        manager = MagicMock(name="InstanceManager")
        manager.config.llm.allowed_models = []
        manager.config.daemon.port = 0
        _TOOL_CACHE[role] = create_instance_tools(manager, f"inst-{role}", role)
    return _TOOL_CACHE[role]


def _tool_obj(tools: list[Any], name: str) -> Any:
    for t in tools:
        if getattr(t, "name", None) == name:
            return t
    raise KeyError(f"tool {name!r} not built")


def _payload(tools: list[Any], name: str, env_value: str | None) -> dict[str, Any]:
    if env_value is None:
        os.environ.pop("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", None)
    else:
        os.environ["ENSEMBLE_SLIM_TOOL_DOCSTRINGS"] = env_value
    clear_payload_cache()
    payloads = openai_tool_payloads(tools)
    for p in payloads:
        if p.get("function", {}).get("name") == name:
            return p
    raise KeyError(f"no payload for {name!r}")


# --------------------------------------------------------------------------- #
# 1 + 2 + 3: swap behaviour, parameters, no-loss
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("tool_name", sorted(ROLE_FOR))
def test_slim_and_full_swap(tool_name: str) -> None:
    role = ROLE_FOR[tool_name]
    tools = _tools_for(role)
    tool_obj = _tool_obj(tools, tool_name)

    assert getattr(tool_obj, "_slim_doc_target", False) is True
    slim_doc = inspect.getdoc(tool_obj.coroutine or tool_obj.func)
    assert isinstance(slim_doc, str) and slim_doc
    full_doc = getattr(tool_obj, "_full_doc_", None)
    assert isinstance(full_doc, str) and len(full_doc) > len(slim_doc)

    # Slim state (default/unset)
    p_slim = _payload(tools, tool_name, "1")
    assert p_slim["function"]["description"] == tool_obj.description
    assert p_slim["function"]["description"] == slim_doc

    # Full state (kill switch off)
    p_full = _payload(tools, tool_name, "0")
    assert p_full["function"]["description"] == full_doc

    # Parameters canonical JSON identical in both states
    assert json.dumps(p_slim["function"]["parameters"], sort_keys=True) == json.dumps(
        p_full["function"]["parameters"], sort_keys=True
    )

    # No loss: a distinctive sentence of the OLD serialized description
    # survives in _full_doc_ (whitespace-normalised).
    old_sentence = OLD_SENTENCE[tool_name]
    assert _norm(old_sentence) in _norm(full_doc), (
        f"{tool_name}: old distinctive sentence missing from _full_doc_"
    )

    # Every KEEP phrase present in the slim description (case-insensitive).
    for phrase in KEEP_PHRASES[tool_name]:
        assert phrase.lower() in slim_doc.lower(), (
            f"{tool_name}: KEEP phrase missing from slim doc: {phrase!r}"
        )


# --------------------------------------------------------------------------- #
# 4: tool_help serves _full_doc_ (not the fallback) for chart + image
# --------------------------------------------------------------------------- #
def test_tool_help_serves_full_doc() -> None:
    role = "ari"
    tools = _tools_for(role)
    help_tool = create_help_tool(tools, role)

    for tool_name, phrase in (("generate_chart", "npx -y @mermaid-js/mermaid-cli"), ("generate_image", "MARKER DISCIPLINE")):
        result = help_tool.invoke({"tool_name": tool_name})
        assert isinstance(result, str)
        assert "No detailed documentation available." not in result
        assert phrase in result, f"{tool_name}: expected full-doc phrase {phrase!r} missing"


# --------------------------------------------------------------------------- #
# Cleanup: restore env
# --------------------------------------------------------------------------- #
def teardown_module(module) -> None:  # noqa: D401
    os.environ.pop("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", None)
    clear_payload_cache()
