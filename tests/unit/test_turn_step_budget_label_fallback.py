"""Degrade-path proof for the turn-step-budget agent-class label.

The production wiring block in
``InstanceMessagingService._process_message_with_tracking`` derives the
per-class label (``compose_agent_space_key``) from the instance row (and
falls back to the resolved agent meta) to feed the turn-step-budget
class table + the guard's lane id.

A failing ``from ..registry import compose_agent_space_key`` raises
``ImportError`` — NOT ``NameError``. The original wiring caught only
``NameError`` (which was there for an UNBOUND LOCAL, not the import), so
a real import failure was never caught and propagated unhandled into the
dispatch path.

This file drives the real production path with a fake graph that captures
the runnable ``config``. Under the mutation (a ``daemon.registry`` module
stub missing ONLY ``compose_agent_space_key``), the label import raises a
real ``ImportError`` while the other local registry imports
(``get_registry`` / ``resolve_recursion_limit`` /
``resolve_turn_step_budget``) still succeed. The test asserts the degrade
path fires instead of raising:

* no exception escapes ``_process_message_with_tracking``;
* ``"agent_id" not in configurable`` (the label degraded to ``None`` and
  the guard key was left unset);
* the BUDGET is unaffected (the resolver derives the class from the meta
  itself) — ``turn_step_budget == 1008`` for ``developer``;
* ``recursion_limit == 2100`` (untouched);
* the degrade was DEBUG-logged (observable, not silent).

A positive control (same drive, no mutation) proves the harness is not
vacuously passing.

The ``__all__`` contract test covers the exported observer-channel caps
(hygiene item: ``MAX_SNAPSHOT_DEPTH`` / ``MAX_STRING_CHARS`` /
``STALE_TEMP_MAX_AGE_SECONDS`` are exported alongside ``MAX_SNAPSHOT_BYTES``).
"""

from __future__ import annotations

import logging
import sys
import types

import pytest

# Reuse the existing production-path harness read-only.
from tests.unit.test_turn_step_budget_wiring import _drive


def _registry_stub_missing_compose(real_module: types.ModuleType) -> types.ModuleType:
    """Build a ``daemon.registry`` stub WITHOUT ``compose_agent_space_key``.

    Copy every public/private module-level attribute from the real module
    EXCEPT the label composer (and dunders). This keeps the OTHER local
    registry imports on the same path working — ``get_registry``
    (``_resolve_agent_meta_from_row``), ``resolve_recursion_limit``
    (``_resolve_recursion_limit_for_meta``) and
    ``resolve_turn_step_budget`` (``_resolve_turn_step_budget_for_meta``)
    — so ONLY the label import raises ``ImportError: cannot import
    name 'compose_agent_space_key'``.
    """
    stub = types.ModuleType("daemon.registry")
    for name, value in vars(real_module).items():
        if name == "compose_agent_space_key":
            continue
        if name.startswith("__") and name.endswith("__"):
            continue
        setattr(stub, name, value)
    return stub


@pytest.mark.asyncio
async def test_positive_control_label_present():
    """Without the mutation the label resolves (harness is not vacuous)."""
    captured = await _drive("test-instance", "developer", None)
    cfg = captured["config"]
    assert cfg["configurable"]["agent_id"] == "developer"
    assert cfg["configurable"]["turn_step_budget"] == 1008
    assert cfg["recursion_limit"] == 2100


@pytest.mark.asyncio
async def test_import_failure_degrades_label(monkeypatch, caplog):
    """A failing label import degrades to ``None`` instead of raising."""
    import daemon.registry as real_registry

    stub = _registry_stub_missing_compose(real_registry)
    monkeypatch.setitem(sys.modules, "daemon.registry", stub)

    caplog.set_level(logging.DEBUG)

    # This MUST NOT raise — the degrade path must fire.
    captured = await _drive("test-instance", "developer", None)

    cfg = captured["config"]
    # Label degraded to None → the guard's agent_id key is left unset.
    assert "agent_id" not in cfg["configurable"]
    # Budget + recursion limit are unaffected (resolver derives class
    # from the meta itself when the label is None).
    assert cfg["configurable"]["turn_step_budget"] == 1008
    assert cfg["recursion_limit"] == 2100

    # The degrade is observable via a DEBUG log (if the logger propagates
    # under pytest — it does here).
    assert any(
        "turn-step-budget agent class" in rec.getMessage()
        for rec in caplog.records
    ), [rec.getMessage() for rec in caplog.records]


def test_observer_channel_all_contract():
    """Every ``__all__`` name resolves, and the three writer caps export."""
    import daemon.services.observer_channel as oc

    for name in oc.__all__:
        assert hasattr(oc, name), f"__all__ name {name!r} not resolvable on package"

    for cap in (
        "MAX_SNAPSHOT_BYTES",
        "MAX_SNAPSHOT_DEPTH",
        "MAX_STRING_CHARS",
        "STALE_TEMP_MAX_AGE_SECONDS",
    ):
        assert cap in oc.__all__, f"{cap} not exported in __all__"
        assert hasattr(oc, cap), f"{cap} exported but not resolvable"
