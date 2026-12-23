"""Slim-docstring pins for the six POK tools (btcost-slim-pok, M3).

The POK tools keep their full internal documentation in ``_full_doc_`` and
opt in to the QW1 swap marker (``_slim_doc_target``), so the model-facing
``__doc__`` is a concise contract summary while ``tool_help`` still serves
the full text.

Legs (each independently failing on a defect):

* SWAP      — per tool: with ``ENSEMBLE_SLIM_TOOL_DOCSTRINGS`` unset/1 the
              serialized description is the slim ``__doc__``; with ``0`` it
              is ``_full_doc_``; ``function.parameters`` is canonical-JSON
              identical in both states (the kill switch never moves the
              schema).
* NO-LOSS   — ``_full_doc_`` is strictly longer than the slim description
              and still carries the pre-change text (distinctive sentence
              pins), and the marker is set on every one of the six.
* KEEP      — every contract keyword the selector / an agent needs is still
              in the slim description.
* TOOL-HELP — ``tool_help("pok_upsert")`` serves ``_full_doc_``, not the
              one-line fallback.

The surface is built through the REAL factory chain
(``create_instance_tools``) with a MagicMock manager, and payloads through
``openai_tool_payloads``; ``clear_payload_cache()`` runs after each env flip
so no memoised payload can mask a regression.
"""

from __future__ import annotations

import json
import os
import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from daemon.tools._schema_registry import clear_payload_cache, openai_tool_payloads
from daemon.tools._tool_registry import _full_docs, _tool_metadata
from daemon.tools.help import create_help_tool
from daemon.tools.instance import create_instance_tools

SLIM_ENV = "ENSEMBLE_SLIM_TOOL_DOCSTRINGS"

POK_TOOL_NAMES: tuple[str, ...] = (
    "pok_upsert",
    "pok_query",
    "pok_gate_answer",
    "pok_curate",
    "pok_census",
    "pok_reslug",
)

#: Contract keywords the slim description MUST retain (brief KEEP lists,
#: compared case-insensitively). The upsert cap phrase is checked separately:
#: the factory substitutes the placeholder, so it is matched as a pattern.
KEEP_PHRASES: dict[str, tuple[str, ...]] = {
    "pok_upsert": (
        "operating-knowledge",
        "slug",
        "body",
        "reason",
        "audience",
        "source_tier",
        "project_id",
        "write gate",
        "pok_gate_answer",
        "refus",
        "intentional_supersede",
        "carries",
    ),
    "pok_query": ("query", "domain", "project_id", "pinned", "audience"),
    "pok_gate_answer": (
        "gate_id",
        "answer",
        "confirm",
        "decline",
        "never defaults to accept",
        "body_choice",
    ),
    "pok_curate": (
        "slug",
        "pinned",
        "disputed",
        "archived",
        "basis",
        "audience",
        "source_tier",
        "project_id",
    ),
    "pok_census": ("census", "snapshot_at", "soft_max", "project_id"),
    "pok_reslug": ("old_slug", "new_slug", "reason", "rename", "project_id"),
}

#: A distinctive sentence from each PRE-CHANGE docstring (normalised
#: substring) that must survive inside ``_full_doc_``. These are literal pins
#: on the preserved text, not on the slim text.
OLD_DISTINCTIVE: dict[str, str] = {
    "pok_upsert": "the gate's primary input",
    "pok_query": "the audience tags gate ACTIVE injection only, never a read",
    "pok_gate_answer": "the LEADING VERB decides",
    "pok_curate": "the row that owns it",
    "pok_census": "the never-retrieved / never-verified populations",
    "pok_reslug": "the old slug is free",
}


def _manager() -> MagicMock:
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    return manager


def _build_tools() -> list:
    return create_instance_tools(_manager(), "slim-pok-test", "developer")


def _by_name(tools: list) -> dict:
    return {t.name: t for t in tools}


def _payloads_by_name(tools: list) -> dict:
    return {p["function"]["name"]: p for p in openai_tool_payloads(tools)}


def _collapsed(text: str) -> str:
    return " ".join(text.split())


def _canonical(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


@pytest.fixture(scope="module")
def pok_surface() -> SimpleNamespace:
    """Build the real tool surface in BOTH docstring modes, once.

    Env set/restore is explicit (module scope outlives ``monkeypatch``); the
    tool-doc registry is snapshotted and restored so the scan cannot leak
    into other modules in the same process.
    """
    saved_env = os.environ.get(SLIM_ENV)
    saved_full_docs = dict(_full_docs)
    saved_metadata = dict(_tool_metadata)
    try:
        os.environ[SLIM_ENV] = "1"
        clear_payload_cache()
        slim_tools = _by_name(_build_tools())
        slim_payloads = _payloads_by_name(list(slim_tools.values()))

        os.environ[SLIM_ENV] = "0"
        clear_payload_cache()
        full_tools = _by_name(_build_tools())
        full_payloads = _payloads_by_name(list(full_tools.values()))
    finally:
        if saved_env is None:
            os.environ.pop(SLIM_ENV, None)
        else:
            os.environ[SLIM_ENV] = saved_env
        clear_payload_cache()
        _full_docs.clear()
        _full_docs.update(saved_full_docs)
        _tool_metadata.clear()
        _tool_metadata.update(saved_metadata)
    return SimpleNamespace(
        slim_tools=slim_tools,
        full_tools=full_tools,
        slim_payloads=slim_payloads,
        full_payloads=full_payloads,
    )


class TestSlimDocSwap:
    """The kill switch swaps the description ONLY; parameters never move."""

    def test_default_and_enabled_serve_the_slim_doc(
        self, pok_surface: SimpleNamespace
    ) -> None:
        for name in POK_TOOL_NAMES:
            tool = pok_surface.slim_tools[name]
            description = _collapsed(pok_surface.slim_payloads[name]["function"]["description"])
            expected = _collapsed(tool.func.__doc__ or "")
            assert description == expected, f"{name}: slim payload != __doc__"
            assert "<active_cap>" not in description, f"{name}: raw cap placeholder"

    def test_disabled_serves_the_full_doc(
        self, pok_surface: SimpleNamespace
    ) -> None:
        for name in POK_TOOL_NAMES:
            tool = pok_surface.slim_tools[name]
            description = _collapsed(pok_surface.full_payloads[name]["function"]["description"])
            assert description == _collapsed(tool._full_doc_), (
                f"{name}: kill switch did not restore _full_doc_"
            )

    def test_parameters_identical_in_both_states(
        self, pok_surface: SimpleNamespace
    ) -> None:
        for name in POK_TOOL_NAMES:
            slim = _canonical(pok_surface.slim_payloads[name]["function"]["parameters"])
            full = _canonical(pok_surface.full_payloads[name]["function"]["parameters"])
            assert slim == full, f"{name}: the kill switch moved the schema"

    def test_kill_switch_actually_changes_every_target(
        self, pok_surface: SimpleNamespace
    ) -> None:
        for name in POK_TOOL_NAMES:
            slim = pok_surface.slim_payloads[name]["function"]["description"]
            full = pok_surface.full_payloads[name]["function"]["description"]
            assert slim != full, f"{name}: no swap observed"
            assert len(full) > len(slim), f"{name}: full doc not longer"

    def test_unset_env_defaults_to_the_slim_doc(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(SLIM_ENV, raising=False)
        clear_payload_cache()
        tools = _by_name(_build_tools())
        payload = _payloads_by_name(list(tools.values()))["pok_query"]
        assert _collapsed(payload["function"]["description"]) == _collapsed(
            tools["pok_query"].func.__doc__ or ""
        )


class TestNoLoss:
    """The full pre-change text lives verbatim in ``_full_doc_``."""

    def test_full_doc_is_longer_and_marked(self, pok_surface: SimpleNamespace) -> None:
        for name in POK_TOOL_NAMES:
            tool = pok_surface.slim_tools[name]
            assert getattr(tool, "_slim_doc_target", False) is True, (
                f"{name}: missing the _slim_doc_target opt-in marker"
            )
            full = tool._full_doc_
            assert len(full) > len(tool.description or ""), f"{name}: full doc not longer"

    def test_full_doc_still_carries_the_old_sentence(
        self, pok_surface: SimpleNamespace
    ) -> None:
        for name in POK_TOOL_NAMES:
            full = _collapsed(pok_surface.slim_tools[name]._full_doc_).lower()
            needle = _collapsed(OLD_DISTINCTIVE[name]).lower()
            assert needle in full, f"{name}: pre-change sentence lost from _full_doc_"

    def test_upsert_full_doc_carries_the_live_cap(self, pok_surface: SimpleNamespace) -> None:
        tool = pok_surface.slim_tools["pok_upsert"]
        assert "<active_cap>" not in tool._full_doc_
        assert re.search(r"at \d+ active", tool._full_doc_)


class TestKeepPhrases:
    """Every contract keyword survives in the slim model-facing text."""

    def test_keep_phrases_present(self, pok_surface: SimpleNamespace) -> None:
        for name in POK_TOOL_NAMES:
            description = pok_surface.slim_tools[name].description or ""
            lowered = description.lower()
            for phrase in KEEP_PHRASES[name]:
                assert phrase.lower() in lowered, f"{name}: lost {phrase!r}"
            if name == "pok_upsert":
                # The factory substitutes <active_cap>: match the rendered form.
                assert re.search(r"at \d+ active", description), (
                    "pok_upsert: lost the live admission-cap prose"
                )


class TestToolHelp:
    """``tool_help`` serves the full doc, not the one-line fallback."""

    def test_tool_help_serves_full_doc(self, pok_surface: SimpleNamespace) -> None:
        help_tool = create_help_tool(list(pok_surface.slim_tools.values()), "developer")
        text = help_tool.invoke({"tool_name": "pok_upsert"})
        assert "No detailed documentation available." not in text
        full = _collapsed(pok_surface.slim_tools["pok_upsert"]._full_doc_).lower()
        needle = _collapsed(OLD_DISTINCTIVE["pok_upsert"]).lower()
        assert needle in _collapsed(text).lower()
        assert needle in full
