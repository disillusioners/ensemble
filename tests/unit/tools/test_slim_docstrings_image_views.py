"""Unit pins for the slim-image-views module (M4, sonic/blueprint-token-cost).

Five swap targets — ``image_save`` / ``image_list`` / ``image_get`` /
``explain_image`` (``daemon/tools/image_tools.py``) and ``view_link``
(``daemon/tools/live_views.py``) — carry a slim model-facing docstring plus
a ``_full_doc_`` attribute holding the full pre-change text, and opt in to
the QW1 swap via ``_slim_doc_target = True`` (core-swap M2 marker):

* default / ``ENSEMBLE_SLIM_TOOL_DOCSTRINGS=1`` / unset → serialized
  description == the slim docstring;
* ``ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0`` → serialized description ==
  ``_full_doc_`` (no loss — the full pre-change text);
* parameter schemas are NEVER touched by the swap;
* ``tool_help("<name>")`` serves ``_full_doc_`` (not the
  "No detailed documentation available." fallback).

Tools are built through ``create_instance_tools`` (MagicMock manager) so the
pins run against the real registration + payload-assembly path.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from daemon.tools._schema_registry import (
    clear_payload_cache,
    openai_tool_payloads,
)
from daemon.tools.instance import create_instance_tools

TARGET_NAMES = (
    "image_save",
    "image_list",
    "image_get",
    "explain_image",
    "view_link",
)

# Phrases each slim description MUST keep (case-insensitive; module brief).
KEEP_PHRASES: dict[str, tuple[str, ...]] = {
    "image_save": (
        "content_b64",
        "content_type",
        "feature",
        "page",
        "version",
        "source_agent",
        "retention_class",
        "normal",
        "protected",
        "Error:",
        "image_get",
        "image_list",
    ),
    "image_list": (
        "feature",
        "page",
        "version",
        "source_agent",
        "retention_class",
        "provenance",
        "Error: tmp-image store not initialized",
    ),
    "image_get": (
        "image_id",
        "content_b64",
        "content_type",
        "Error: tmp-image not found",
        "32",
    ),
    "explain_image": (
        "any readable path",
        "ssrf",
        "10 mb",
        "png",
        "webp",
        "image",
    ),
    "view_link": (
        "designer-artifact",
        "planning",
        "tmp-images",
        "root_name",
        "path",
        "refresh",
        "passcode",
        "Public URL",
        "Authenticated URL",
        "Generation",
        "Locked",
        "Error:",
    ),
}

# Distinctive fragments of the PRE-CHANGE docstrings: they must survive in
# ``_full_doc_`` (no loss) and must be GONE from the slim description.
DISTINCTIVE_OLD: dict[str, str] = {
    "image_save": "O_EXCL collision",
    "image_list": "TORN-SIDECAR EXCLUSION",
    "image_get": "architect risk #7",
    "explain_image": "ONLY route that gets image pixels read",
    "view_link": "P2 of live-view-passcode",
}


def _collapse(text: str | None) -> str:
    """Whitespace-collapse — the docs are hard-wrapped, so a phrase can
    straddle a newline."""
    return " ".join((text or "").split())


def _canon_params(payload: dict) -> str:
    return json.dumps(
        payload["function"]["parameters"], sort_keys=True, separators=(",", ":")
    )


@pytest.fixture()
def tools():
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    return create_instance_tools(manager, "slim-image-views-test", "ari")


@pytest.fixture()
def real_registry(monkeypatch):
    """Point the agent registry at THIS worktree's agents/ and isolate the
    process-global tool-doc registries (same pattern as the core-swap M2
    test)."""
    import daemon
    import daemon.registry
    from daemon.registry import AgentRegistry
    from daemon.tools._tool_registry import _full_docs, _tool_metadata, clear_registry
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


def _tool_by_name(tools, name):
    for t in tools:
        if getattr(t, "name", "") == name:
            return t
    pytest.fail(f"tool {name!r} missing from create_instance_tools('ari') output")


# ---------------------------------------------------------------------------
# 1. Description states (slim / unset / swap) + stable parameter schemas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", TARGET_NAMES)
def test_payload_description_swap_and_stable_params(
    name, tools, monkeypatch: pytest.MonkeyPatch
):
    tool = _tool_by_name(tools, name)

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "1")
    clear_payload_cache()
    slim = openai_tool_payloads([tool])[0]

    monkeypatch.delenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", raising=False)
    clear_payload_cache()
    unset = openai_tool_payloads([tool])[0]

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
    clear_payload_cache()
    full = openai_tool_payloads([tool])[0]

    # Slim in the default-ish states; swapped to _full_doc_ when disabled.
    assert _collapse(slim["function"]["description"]) == _collapse(tool.description)
    assert _collapse(unset["function"]["description"]) == _collapse(tool.description)
    assert full["function"]["description"] == tool._full_doc_

    # The swap touches ONLY the description; parameters stay identical.
    slim_params = _canon_params(slim)
    assert _canon_params(unset) == slim_params
    assert _canon_params(full) == slim_params


# ---------------------------------------------------------------------------
# 2. No loss: _full_doc_ superset + distinctive old sentence survives
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", TARGET_NAMES)
def test_full_doc_superset_and_no_loss(name, tools):
    tool = _tool_by_name(tools, name)
    slim = tool.description or ""
    full = getattr(tool, "_full_doc_", "")

    assert tool._slim_doc_target is True
    assert isinstance(full, str) and full.strip()
    assert len(full) > len(slim)

    old_fragment = DISTINCTIVE_OLD[name]
    assert old_fragment in _collapse(full), (
        f"{name}: distinctive pre-change docstring fragment {old_fragment!r} "
        "missing from _full_doc_ — no-loss contract broken"
    )
    assert old_fragment not in _collapse(slim), (
        f"{name}: slim description still carries {old_fragment!r} — not slim"
    )


# ---------------------------------------------------------------------------
# 3. Slim description keeps every mandated phrase
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", TARGET_NAMES)
def test_slim_description_keeps_phrases(name, tools):
    slim_l = _collapse(_tool_by_name(tools, name).description).lower()
    for phrase in KEEP_PHRASES[name]:
        assert phrase.lower() in slim_l, (
            f"{name}: KEEP phrase {phrase!r} missing from slim description"
        )


# ---------------------------------------------------------------------------
# 4. tool_help serves _full_doc_ (not the no-docs fallback)
# ---------------------------------------------------------------------------


def test_tool_help_serves_full_doc(real_registry, tools):
    from daemon.tools.help import create_help_tool

    help_tool = create_help_tool(tools, "ari")

    for name, phrase in (
        ("view_link", DISTINCTIVE_OLD["view_link"]),
        ("image_save", DISTINCTIVE_OLD["image_save"]),
    ):
        out = help_tool.invoke({"tool_name": name})
        assert "No detailed documentation available." not in out, (
            f"tool_help({name!r}) fell back to the no-docs message"
        )
        assert phrase in _collapse(out), (
            f"tool_help({name!r}) does not carry a _full_doc_ phrase "
            f"({phrase!r})"
        )
