"""Unit pins for the slimmed model-facing docstrings of the blueprint tools.

WHAT THIS PINS
--------------
``daemon/tools/blueprint.py`` carries ten ``@tool`` functions. This file pins
the QW1 slim-doc contract for all ten (house pattern landed by core-swap M2 in
``daemon/tools/_schema_registry.py``):

1. **Swap contract.** With ``ENSEMBLE_SLIM_TOOL_DOCSTRINGS`` unset (default ON)
   or ``=1`` the serialized OpenAI payload description is the SLIM
   ``__doc__``; with ``=0`` it is the tool's ``_full_doc_``. The parameter
   schema is byte-identical in both states (only the description moves).
2. **No loss.** ``_full_doc_`` is strictly longer than the slim text and still
   carries a distinctive sentence from the pre-change docstring, so the full
   contract survives verbatim in the non-serialized channel.
3. **Keep phrases.** Each tool's slim description still names the contract
   terms the model needs (parameter names, refusal/authorization wording, the
   lease semantics) — the slimming is a compression, never a contract loss.
4. **tool_help channel.** ``tool_help("blueprint_update")`` serves the
   ``_full_doc_`` text through the ``_full_docs`` registry (populated by
   ``scan_tools_for_full_docs``), not the "No detailed documentation
   available." fallback.

The tools are built through the real ``create_instance_tools`` factory with a
``MagicMock`` manager (the same shape as
``tests/unit/tools/test_slim_doc_swap_marker.py``), so the pins observe the
production assembly path rather than a hand-built tool list.

SAFETY FENCE: pure unit tests — mocks only. No DB, no network, no live state.
"""

from __future__ import annotations

import json
import re
from typing import Any
from unittest.mock import MagicMock

import pytest

from daemon.tools._schema_registry import (
    clear_payload_cache,
    openai_tool_payloads,
)
from daemon.tools.help import create_help_tool
from daemon.tools.instance import create_instance_tools

ENV_FLAG = "ENSEMBLE_SLIM_TOOL_DOCSTRINGS"

#: The ten blueprint tools this module owns.
BLUEPRINT_TOOLS = (
    "blueprint_search",
    "blueprint_get",
    "blueprint_list",
    "blueprint_create",
    "blueprint_update",
    "blueprint_disable",
    "blueprint_claim_pending",
    "blueprint_acknowledge_pending",
    "blueprint_get_pending_count",
    "blueprint_release_lease",
)

#: Keep phrases per tool (case-insensitive) — the contract terms that MUST
#: survive slimming. Parameter names below are checked mechanically against
#: the real schema, so only the prose clauses are listed here.
KEEP_PHRASES: dict[str, tuple[str, ...]] = {
    "blueprint_search": ("search", "query", "blueprint", "project_id"),
    "blueprint_get": (
        "blueprint_id",
        "slug",
        "project_id",
        "Get a specific blueprint",
    ),
    "blueprint_list": ("list", "blueprint", "project_id"),
    "blueprint_create": (
        "create",
        "blueprint",
        "project_id",
        "name",
        "slug",
    ),
    "blueprint_update": (
        "RESTRICTED to the blueprinter agent",
        "blueprint_id",
        "status",
        "draft",
        "published",
        "Never overwrite a published blueprint directly",
    ),
    "blueprint_disable": ("disable", "blueprint_id"),
    "blueprint_claim_pending": (
        "claim",
        "pending",
        "batch_size",
        "run_token",
        "blueprinter",
    ),
    "blueprint_acknowledge_pending": ("acknowledge", "run_token", "pending"),
    "blueprint_get_pending_count": ("pending", "count", "project_id"),
    "blueprint_release_lease": (
        "lease",
        "lease_token",
        "run_token",
        "idempotent",
    ),
}

#: A distinctive sentence from each PRE-CHANGE docstring. It must survive in
#: ``_full_doc_`` (normalised whitespace) and must NOT survive in the slim text
#: — that pair is what proves the full text moved rather than vanished.
DISTINCTIVE_OLD_SENTENCE: dict[str, str] = {
    "blueprint_search": (
        "Formatted string with matched blueprint names, kinds, and scores."
    ),
    "blueprint_get": "Formatted blueprint content, or an error / not-found message.",
    "blueprint_list": (
        "Formatted list with name, slug, kind, version for each blueprint."
    ),
    "blueprint_create": (
        "Success message with the new blueprint ID, or an authorization error."
    ),
    "blueprint_update": "Only the 'blueprinter' agent can update blueprints.",
    "blueprint_disable": "Use for stale or irrelevant blueprints.",
    "blueprint_claim_pending": (
        'Returns "No pending updates." if the queue is empty.'
    ),
    "blueprint_acknowledge_pending": (
        "Must be called AFTER successfully processing and saving all "
        "blueprints from the batch."
    ),
    "blueprint_get_pending_count": (
        "Returns the number of unprocessed pending records "
        "(status: available or retryable)."
    ),
    "blueprint_release_lease": "under the ``lease_token`` key",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _normalise(text: str) -> str:
    """Collapse all whitespace runs to single spaces (docstring re-wraps)."""
    return " ".join(text.split())


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _manager() -> MagicMock:
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    return manager


@pytest.fixture(scope="module")
def tools() -> list:
    """The real assembled tool list for a tester instance (blueprint granted)."""
    return create_instance_tools(_manager(), "slim-blueprint-test", "tester")


@pytest.fixture(scope="module")
def by_name(tools: list) -> dict[str, Any]:
    return {getattr(t, "name", None): t for t in tools}


def _payloads_for(tools: list, monkeypatch: pytest.MonkeyPatch, value: str | None):
    """Serialize ``tools`` under one kill-switch state, keyed by tool name."""
    if value is None:
        monkeypatch.delenv(ENV_FLAG, raising=False)
    else:
        monkeypatch.setenv(ENV_FLAG, value)
    clear_payload_cache()
    return {p["function"]["name"]: p for p in openai_tool_payloads(tools)}


def _param_names(tool: Any) -> list[str]:
    schema = getattr(tool, "args_schema", None)
    if schema is not None and hasattr(schema, "model_json_schema"):
        return list(schema.model_json_schema().get("properties", {}))
    return []


# ---------------------------------------------------------------------------
# 0. The roster itself
# ---------------------------------------------------------------------------


def test_all_ten_blueprint_tools_are_exposed(by_name: dict[str, Any]) -> None:
    """A lost tool would make every per-tool pin below vacuously pass."""
    missing = [n for n in BLUEPRINT_TOOLS if n not in by_name]
    assert not missing, f"blueprint tools missing from the assembled surface: {missing}"


def test_every_target_carries_the_marker_and_a_full_doc(
    by_name: dict[str, Any],
) -> None:
    for name in BLUEPRINT_TOOLS:
        tool = by_name[name]
        assert getattr(tool, "_slim_doc_target", False) is True, (
            f"{name}: missing the _slim_doc_target opt-in marker"
        )
        full = getattr(tool, "_full_doc_", None)
        assert isinstance(full, str) and full.strip(), f"{name}: _full_doc_ empty"


# ---------------------------------------------------------------------------
# 1. Swap contract: slim by default, _full_doc_ under =0, schema identical
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_default_serializes_the_slim_doc(
    tools: list, by_name: dict[str, Any], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    payload = _payloads_for(tools, monkeypatch, None)[name]
    assert payload["function"]["description"] == by_name[name].description


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_explicit_one_serializes_the_slim_doc(
    tools: list, by_name: dict[str, Any], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    payload = _payloads_for(tools, monkeypatch, "1")[name]
    assert payload["function"]["description"] == by_name[name].description


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_zero_serializes_the_full_doc(
    tools: list, by_name: dict[str, Any], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    payload = _payloads_for(tools, monkeypatch, "0")[name]
    assert payload["function"]["description"] == by_name[name]._full_doc_


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_parameters_identical_in_both_states(
    tools: list, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Only the description moves; the parameter schema never does."""
    slim = _payloads_for(tools, monkeypatch, "1")[name]["function"]["parameters"]
    full = _payloads_for(tools, monkeypatch, "0")[name]["function"]["parameters"]
    assert _canonical(slim) == _canonical(full)


# ---------------------------------------------------------------------------
# 2. No loss: _full_doc_ is longer and keeps a distinctive old sentence
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_full_doc_is_strictly_longer_than_slim(
    by_name: dict[str, Any], name: str
) -> None:
    tool = by_name[name]
    assert len(tool._full_doc_) > len(tool.description)


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_distinctive_old_sentence_lives_in_full_doc_only(
    by_name: dict[str, Any], name: str
) -> None:
    tool = by_name[name]
    sentence = _normalise(DISTINCTIVE_OLD_SENTENCE[name])
    assert sentence in _normalise(tool._full_doc_), (
        f"{name}: the distinctive old sentence was LOST, not moved"
    )
    assert sentence not in _normalise(tool.description), (
        f"{name}: the old sentence still lives in the slim text"
    )


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_slim_doc_is_nonempty_and_never_a_bare_pointer(
    by_name: dict[str, Any], name: str
) -> None:
    slim = by_name[name].description.strip()
    assert slim
    # A bare pointer ("See tool_help(...)") loses the first-sentence meaning.
    assert not re.fullmatch(
        r'(?i)(for details,? )?see tool_help\(?["\']?' + name + r'["\']?\)?\.?',
        slim,
    ), f"{name}: the slim description degenerated into a bare pointer"


# ---------------------------------------------------------------------------
# 3. Keep phrases + every real parameter name survive in the slim text
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_keep_phrases_survive_slimming(by_name: dict[str, Any], name: str) -> None:
    slim = by_name[name].description.lower()
    for phrase in KEEP_PHRASES[name]:
        assert phrase.lower() in slim, f"{name}: keep phrase {phrase!r} lost"


@pytest.mark.parametrize("name", BLUEPRINT_TOOLS)
def test_every_parameter_name_survives(by_name: dict[str, Any], name: str) -> None:
    tool = by_name[name]
    params = _param_names(tool)
    assert params, f"{name}: no parameters resolved from the args schema"
    for param in params:
        assert param in tool.description, (
            f"{name}: parameter {param!r} is not named in the slim description"
        )


# ---------------------------------------------------------------------------
# 4. tool_help serves the _full_doc_ text
# ---------------------------------------------------------------------------


def test_tool_help_serves_the_full_doc(tools: list, by_name: dict[str, Any]) -> None:
    help_tool = create_help_tool(tools, "tester")
    out = help_tool.invoke({"tool_name": "blueprint_update"})
    assert "No detailed documentation available." not in out
    full = _normalise(by_name["blueprint_update"]._full_doc_)
    # The served text must carry a whole _full_doc_ paragraph verbatim.
    probe = "Compare / stage / publish workflow: when revising a published"
    assert _normalise(probe) in _normalise(out)
    assert _normalise(probe) in full
