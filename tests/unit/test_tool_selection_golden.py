"""QW0b — golden prompt / tool-selection smoke suite (Phase 0).

This suite is the regression gate for QW1's docstring slimming and the parity
basis for Phase 2's routed-vs-bound gate. It is intentionally DETERMINISTIC
(no LLM call): tool selection is approximated by asserting that, for a fixed
golden prompt set, the expected tool is exposed to the relevant role AND its
model-facing contract — the full OpenAI parameter schema — is byte-for-byte
frozen. Only the tool DESCRIPTION may shrink; the parameter schema may not.

Pins:
* ``GOLDEN_PROMPTS`` — fixed prompts mapped to the tool a correct selector
  would choose (plus the roles that must see it).
* ``FROZEN_PARAMETER_SHA256`` — canonical JSON hash of ``function.parameters``
  captured from the pre-QW1 baseline (QW0a run at 2026-11-29). Slimming the
  docstring must leave this hash unchanged.
* ``SELECTION_KEYWORDS`` — minimal semantics the slim description must retain
  so a selector still routes the golden prompts correctly.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from daemon.tools._schema_registry import openai_tool_payloads
from daemon.tools.instance import create_instance_tools

# (prompt, expected tool, roles that must expose it)
GOLDEN_PROMPTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("spawn a new developer agent to implement the feature", "spawn_instance", ("leader", "developer")),
    ("create a tester child with a self-contained task", "spawn_instance", ("leader", "developer")),
    ("send a message to the running instance and give it more context", "send_message", ("leader", "developer", "reviewer", "tester")),
    ("wake up the completed child with a follow-up question", "send_message", ("leader", "developer", "reviewer", "tester")),
)

# Canonical-JSON sha256 of ``function.parameters`` from the BASELINE tree.
FROZEN_PARAMETER_SHA256: dict[str, str] = {
    "spawn_instance": "b8f3730c31c0d9df2a17c2fe228a84ceba0aeb63f263fb438cbc4eaf00a78e72",
    "send_message": "1f3e2ab8a1b77428e9ecad1e139f340b3e655ec0025e2d3192b80f28c10deb38",
}

# Keywords the slim description MUST retain for the selector to route correctly.
SELECTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "spawn_instance": ("spawn", "instance_id", "task", "send_message"),
    "send_message": ("message", "instance", "reviv", "paused"),
}

ROLES: tuple[str, ...] = ("leader", "developer", "reviewer", "tester")


def _payloads(role: str) -> list[dict[str, Any]]:
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    tools = create_instance_tools(manager, "golden-selection-instance", role)
    return openai_tool_payloads(tools)


def _by_name(role: str) -> dict[str, dict[str, Any]]:
    return {p.get("function", {}).get("name", ""): p for p in _payloads(role)}


def _param_hash(payload: dict[str, Any]) -> str:
    blob = json.dumps(
        payload["function"]["parameters"], sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("prompt,tool,roles", GOLDEN_PROMPTS)
def test_golden_prompt_tool_is_exposed(prompt: str, tool: str, roles: tuple[str, ...]) -> None:
    """The expected tool must be in every role's surface the golden set names."""
    assert prompt.strip(), "golden prompt must be non-empty"
    for role in roles:
        assert tool in _by_name(role), f"{tool!r} missing from {role}'s tool surface"


@pytest.mark.parametrize("tool_name", sorted(FROZEN_PARAMETER_SHA256))
def test_parameter_schema_is_frozen(tool_name: str) -> None:
    """QW1 may slim the docstring but MUST NOT change the parameter schema."""
    payload = _by_name("leader")[tool_name]
    assert _param_hash(payload) == FROZEN_PARAMETER_SHA256[tool_name], (
        f"{tool_name} parameter schema drifted from the QW0b baseline"
    )


@pytest.mark.parametrize("tool_name", sorted(SELECTION_KEYWORDS))
def test_slim_description_retains_selection_keywords(tool_name: str) -> None:
    """The slim description still carries the routing semantics of the golden set."""
    payload = _by_name("leader")[tool_name]
    description = payload["function"]["description"].lower()
    for keyword in SELECTION_KEYWORDS[tool_name]:
        assert keyword.lower() in description, (
            f"{tool_name} slim description lost selector keyword {keyword!r}"
        )


@pytest.mark.parametrize("tool_name", sorted(FROZEN_PARAMETER_SHA256))
def test_kill_switch_swaps_description_only(tool_name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """ENSEMBLE_SLIM_TOOL_DOCSTRINGS toggles the description, never the parameters."""
    from daemon.tools._schema_registry import clear_payload_cache

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "1")
    clear_payload_cache()
    slim = _by_name("leader")[tool_name]
    slim_desc = slim["function"]["description"]
    slim_params = json.dumps(slim["function"]["parameters"], sort_keys=True, separators=(",", ":"))

    monkeypatch.setenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
    clear_payload_cache()
    full = _by_name("leader")[tool_name]
    full_desc = full["function"]["description"]
    full_params = json.dumps(full["function"]["parameters"], sort_keys=True, separators=(",", ":"))

    assert slim_params == full_params, f"{tool_name} parameters changed with the kill switch"
    assert len(full_desc) > len(slim_desc), f"{tool_name} full doc did not restore"
    assert _param_hash(full) == FROZEN_PARAMETER_SHA256[tool_name]


def test_all_roles_expose_both_target_tools() -> None:
    """Sanity: the two slimming targets are visible to every primary role."""
    for role in ROLES:
        surface = _by_name(role)
        assert "spawn_instance" in surface
        assert "send_message" in surface
