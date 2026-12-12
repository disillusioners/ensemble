"""kg1-estimate — the CLOSED SWALLOW in the context-usage path.

``daemon/services/instance_messaging.py`` used to SWALLOW a failed token
computation:

    except Exception as e:
        logger.debug(f"Failed to compute context usage for {instance_id[:8]}...")
        return None

A ``None`` usage snapshot meant the consumer's gate had NOTHING to act on
— a SILENTLY DISABLED gate — and the failure was visible only at DEBUG.

The swallow is closed: the failure is now LOUD (a WARNING) and the value
served is CONSERVATIVE — the byte-bound over-estimate, never an
under-estimate — so the gate can act in the safe direction (fire early,
never late, never not at all).

This file pins:

* (a) the history-count failure is a WARNING + a conservative value
      (never ``None``);
* (b) the usage-snapshot failure is a WARNING + a conservative snapshot
      (never ``None``);
* (c) the EMIT path still emits on a failure — the consumer gets a value
      it can act on (the gate is no longer silently disabled);
* (d) the emitted value is >= the true value (conservative) — the safe
      direction;
* (e) the HAPPY path is unchanged (byte-identical emitted value) — the
      fix changed the failure path only.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import daemon.services.instance_messaging as messaging_module
from daemon.loader import estimate_messages_tokens
from daemon.services.instance_messaging import (
    _conservative_history_token_bound,
)


def _make_service(system_tokens: int = 0):
    """The service double (mirrors tests/unit/test_usage_path_tier_a_dedup.py)."""
    from daemon.services.instance_messaging import InstanceMessagingService

    service = InstanceMessagingService.__new__(InstanceMessagingService)
    service._manager = MagicMock()
    service._manager._last_context_usage = {}
    service._manager._live_hub = MagicMock()
    service._manager._live_hub.stream_context_usage = AsyncMock()
    service._manager.config = MagicMock()
    service._manager.config.llm.model = "gpt-4o"
    service._manager.config.compaction = MagicMock()
    service._get_system_prompt_tokens = AsyncMock(return_value=system_tokens)
    return service


def _messages() -> list:
    return [
        HumanMessage(content="hello there", id="m1"),
        AIMessage(content="hi", id="m2"),
        ToolMessage(content="tool output", tool_call_id="c1", name="t", id="m3"),
    ]


def _boom(msgs):
    raise RuntimeError("the estimator exploded")


# ---------------------------------------------------------------------------
# (a) The history-count swallow
# ---------------------------------------------------------------------------


async def test_the_history_count_failure_is_loud_and_conservative(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed count is a WARNING + a conservative value — never ``None``."""
    service = _make_service()
    messages = _messages()
    monkeypatch.setattr(messaging_module, "estimate_messages_tokens", _boom)

    with caplog.at_level(logging.WARNING):
        tokens = await service._usage_history_tokens("inst-1", messages)

    assert tokens is not None, "the swallow is closed: never a silent None"
    # CONSERVATIVE: an over-estimate, never an under-estimate.
    assert tokens >= estimate_messages_tokens(messages)
    assert tokens == _conservative_history_token_bound(messages)
    # LOUD: a WARNING (not a DEBUG line).
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "history token count FAILED" in message for message in logged
    ), logged
    assert not any(
        record.levelno == logging.DEBUG
        and "Failed to compute context usage" in record.getMessage()
        for record in caplog.records
    ), "the old DEBUG swallow must be gone"


# ---------------------------------------------------------------------------
# (b) The usage-snapshot swallow
# ---------------------------------------------------------------------------


async def test_the_usage_snapshot_failure_is_loud_and_conservative(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed usage computation is a WARNING + a conservative snapshot."""
    service = _make_service(system_tokens=100)
    messages = _messages()
    monkeypatch.setattr(messaging_module, "estimate_messages_tokens", _boom)

    with caplog.at_level(logging.WARNING):
        snapshot = await service._compute_context_usage("inst-1", messages)

    assert snapshot is not None, "the swallow is closed: never a silent None"
    tokens, context_window, model_name = snapshot
    # CONSERVATIVE: the history part is an over-estimate.
    assert tokens >= estimate_messages_tokens(messages)
    assert tokens == _conservative_history_token_bound(messages)
    # The window / model still resolve — they do not depend on the payload.
    assert model_name == "gpt-4o"
    assert context_window > 0
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "usage computation FAILED" in message for message in logged
    ), logged


# ---------------------------------------------------------------------------
# (c) The emit path still emits — the gate is no longer silently disabled
# ---------------------------------------------------------------------------


async def test_the_emit_path_still_emits_on_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The consumer receives a snapshot it can act on."""
    service = _make_service(system_tokens=100)
    messages = _messages()
    monkeypatch.setattr(messaging_module, "estimate_messages_tokens", _boom)

    await service._emit_context_usage("inst-1", messages)

    assert service._manager._live_hub.stream_context_usage.await_count == 1, (
        "a failed usage computation must NOT silently disable the emit"
    )
    kwargs = service._manager._live_hub.stream_context_usage.await_args.kwargs
    assert kwargs["tokens"] >= estimate_messages_tokens(messages)


async def test_the_emitted_value_is_conservative_not_smaller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The emitted token count is >= the true count (the safe direction)."""
    service = _make_service(system_tokens=100)
    messages = _messages()
    true_tokens = estimate_messages_tokens(messages) + 100
    monkeypatch.setattr(messaging_module, "estimate_messages_tokens", _boom)

    await service._emit_context_usage("inst-1", messages)

    kwargs = service._manager._live_hub.stream_context_usage.await_args.kwargs
    assert kwargs["tokens"] >= true_tokens, (
        "the conservative snapshot must never under-report the usage"
    )


# ---------------------------------------------------------------------------
# (e) The happy path is unchanged
# ---------------------------------------------------------------------------


async def test_the_happy_path_is_unchanged() -> None:
    """No behaviour change when the computation succeeds."""
    service = _make_service(system_tokens=100)
    messages = _messages()

    await service._emit_context_usage("inst-1", messages)

    kwargs = service._manager._live_hub.stream_context_usage.await_args.kwargs
    assert kwargs["tokens"] == estimate_messages_tokens(messages) + 100
    assert kwargs["model_name"] == "gpt-4o"


async def test_the_happy_path_is_not_conservative() -> None:
    """The exact count is served on the happy path (no over-count)."""
    service = _make_service(system_tokens=0)
    messages = _messages()

    tokens = await service._usage_history_tokens("inst-1", messages)

    assert tokens == estimate_messages_tokens(messages)


# ---------------------------------------------------------------------------
# The adjacent SILENT sibling — the system-prompt lookup
# ---------------------------------------------------------------------------


def _make_service_with_real_prompt_lookup():
    """A service whose prompt lookup really runs (and really fails)."""
    from daemon.services.instance_messaging import InstanceMessagingService

    service = InstanceMessagingService.__new__(InstanceMessagingService)
    service._manager = MagicMock()
    service._manager._instance_repository = MagicMock()
    service._manager._instance_repository.get = MagicMock(
        side_effect=RuntimeError("db down")
    )
    service._manager.config = MagicMock()
    service._manager.config.llm.model = "gpt-4o"
    service._manager.config.compaction = MagicMock()
    return service


async def test_the_system_prompt_lookup_failure_is_loud(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The bare ``except Exception: return 0`` is no longer SILENT.

    The 0 it returns under-counts the engine's threshold numerator (the
    80 % gate), so the failure must be visible. It is now a WARNING —
    first detection per instance, so a sustained DB hiccup cannot flood
    the log.
    """
    service = _make_service_with_real_prompt_lookup()

    with caplog.at_level(logging.WARNING):
        tokens = await service._get_system_prompt_tokens("inst-1")

    assert tokens == 0, "the value is unchanged (a NAMED exclusion)"
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "system-prompt token lookup FAILED" in message for message in logged
    ), logged

    # Second call for the SAME instance: no second line (rate-limited).
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await service._get_system_prompt_tokens("inst-1")
    assert not [
        record
        for record in caplog.records
        if "system-prompt token lookup FAILED" in record.getMessage()
    ], "the first-detection guard must hold"


# ---------------------------------------------------------------------------
# The conservative bound itself
# ---------------------------------------------------------------------------


def test_the_conservative_bound_never_under_estimates() -> None:
    messages = _messages()
    assert _conservative_history_token_bound(messages) >= (
        estimate_messages_tokens(messages)
    )


@pytest.mark.parametrize("count", [0, 1, 25])
def test_the_conservative_bound_scales_with_the_payload(count: int) -> None:
    messages = [
        HumanMessage(content="word " * 20, id=f"m{i}") for i in range(count)
    ]
    bound = _conservative_history_token_bound(messages)
    exact = estimate_messages_tokens(messages)
    assert bound >= exact
