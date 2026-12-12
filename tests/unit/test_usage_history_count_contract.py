"""kg1-fix2 — the CONTRACT of ``_usage_history_tokens`` (count + docstring).

``daemon/services/instance_messaging.py::_usage_history_tokens`` is the
context-usage path's whole-history token count. Two defects made its
contract invisible (or untrue) at once:

(1) THE CONTRACT DOCSTRING WAS DROPPED. The method's contract — the
    TIER-A de-dup rule, the CLOSED SWALLOW and the F3 FINGERPRINT RULE
    — lived only in the test that pins it; a maintainer reading the
    code saw NONE of it. The docstring is restored (adapted to the
    current behaviour) and extended with the off-load snapshot rule.

(2) THE TORN COUNT. The count runs in a WORKER THREAD
    (``offload_call(...)``) over a message list the event-loop thread
    may mutate. The post-count fingerprint re-check protects the CACHE,
    not the COUNT: a list mutated inside the count window yielded a
    count that belongs to NO fingerprint, and that torn count is what
    got EMITTED. The count now runs over a SHALLOW SNAPSHOT taken on
    the event-loop thread, so the count and the fingerprint always
    describe the SAME content.

This file pins:

* (a) the off-loaded count reads a SNAPSHOT, not the live list, and the
      snapshot is SHALLOW (the membership is frozen, the messages are
      shared);
* (b) a mutation inside the count window can no longer TORN the
      emitted count — the emitted value is the count of the content the
      fingerprint describes (the PRE-mutation length);
* (c) the contract DOCSTRING is present and names the three contract
      parts (TIER-A de-dup, the closed swallow, the F3 fingerprint rule)
      plus the snapshot rule;
* (d) the surrounding contract is UNCHANGED — the TIER-A short-circuit
      still skips the recount, the cache keeps its
      ``(count, fingerprint, tokens)`` shape, a failed count is still
      LOUD and CONSERVATIVE (never ``None``), a failed off-load still
      degrades to the conservative bound, and the non-off-load path
      still counts the LIVE list (it is synchronous on the loop thread,
      so it cannot be torn).
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

import daemon.services.instance_messaging as messaging_module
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


@pytest.fixture
def offload_on(monkeypatch):
    """Force the OFF-LOAD path (the count runs in a worker thread)."""
    import daemon.services.loop_offload as offload_module

    monkeypatch.setattr(offload_module, "offload_enabled", lambda: True)


def _messages() -> list:
    return [
        HumanMessage(content="one", id="m1"),
        AIMessage(content="two", id="m2"),
    ]


# ---------------------------------------------------------------------------
# (a) The off-loaded count reads a SNAPSHOT, not the live list
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_offloaded_count_reads_a_snapshot_not_the_live_list(
    monkeypatch, offload_on,
):
    """The worker thread must not read the live, mutable message list.

    The count runs in a WORKER THREAD while the event-loop thread may
    mutate the history. Handing the worker the LIVE list is what makes
    a torn count possible, so the count must read a COPY.
    """
    service = _make_service()
    live = _messages()
    handed: list = []

    def capturing_estimator(msgs):
        handed.append(msgs)
        return len(msgs)

    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", capturing_estimator,
    )

    tokens = await service._usage_history_tokens("inst-1", live)

    assert len(handed) == 1, "the estimator must run exactly once"
    assert handed[0] is not live, (
        "the off-loaded count read the LIVE list — the worker can observe a "
        "list the event-loop thread mutates, so the count can be TORN (a "
        "count that belongs to no fingerprint)"
    )
    assert list(handed[0]) == live, "the snapshot must carry the same content"
    assert tokens == len(live)


@pytest.mark.asyncio
async def test_the_snapshot_is_shallow(monkeypatch, offload_on):
    """The snapshot freezes the MEMBERSHIP, not the message objects.

    A DEEP copy would copy every message (and its content) on every
    emit — the hot path cannot afford it. The contract is a SHALLOW
    copy: the list membership is frozen, the messages are shared.
    """
    service = _make_service()
    live = _messages()
    handed: list = []

    def capturing_estimator(msgs):
        handed.append(msgs)
        return len(msgs)

    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", capturing_estimator,
    )

    await service._usage_history_tokens("inst-1", live)

    assert handed, "the estimator must run"
    assert len(handed[0]) == len(live)
    for snap_msg, live_msg in zip(handed[0], live):
        assert snap_msg is live_msg, (
            "the snapshot must be SHALLOW — the message objects are shared, "
            "only the list membership is frozen"
        )


# ---------------------------------------------------------------------------
# (b) The TORN COUNT is gone
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_mutation_inside_the_count_window_cannot_torn_the_count(
    monkeypatch, offload_on,
):
    """The emitted count must describe ONE definite content.

    The race: the history grows WHILE the worker counts it. The
    emitted count must be the count of the content the (pre-count)
    fingerprint describes — the PRE-mutation length. A count that
    belongs to no fingerprint is a torn count, and it is what the
    consumer (the 80 % / 95 % gates) would act on.
    """
    service = _make_service()
    live = _messages()
    pre_mutation_count = len(live)

    def racing_estimator(msgs):
        # The RACE lands on the LIVE list (the event-loop thread's
        # mutation) — NOT on the list the counter was handed.
        live.append(HumanMessage(content="three (appended mid-count)", id="m3"))
        return len(msgs)

    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", racing_estimator,
    )

    tokens = await service._usage_history_tokens("inst-1", live)

    assert tokens == pre_mutation_count, (
        "the emitted count was TORN: it describes a history that no "
        f"fingerprint describes (got {tokens}, expected the pre-mutation "
        f"count {pre_mutation_count})"
    )


@pytest.mark.asyncio
async def test_a_mutation_inside_the_count_window_discards_the_cache_write(
    monkeypatch, offload_on,
):
    """F3 — the history that moved under the count lands NO cache write.

    The cached entry pairs a count with the fingerprint of the content
    it describes. A history that moved inside the count window must not
    be cached under the pre-mutation fingerprint: a later
    equal-fingerprint skip would then serve a mismatched count.
    """
    service = _make_service()
    live = _messages()
    pre_fingerprint = messaging_module._usage_messages_fingerprint(live)

    def racing_estimator(msgs):
        live.append(HumanMessage(content="three (appended mid-count)", id="m3"))
        return len(msgs)

    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", racing_estimator,
    )

    await service._usage_history_tokens("inst-1", live)

    cache = getattr(service, "_usage_history_cache", {})
    stale = [entry for entry in cache.values() if entry[1] == pre_fingerprint]
    assert not stale, (
        "the PRE-mutation fingerprint was cached with a count taken after "
        "the mutation — a later equal-fingerprint skip would serve a "
        f"mismatched count (cached entries: {list(cache.values())!r})"
    )


# ---------------------------------------------------------------------------
# (c) The CONTRACT DOCSTRING
# ---------------------------------------------------------------------------


def test_the_contract_docstring_is_present_and_names_the_three_parts():
    """The contract must be visible in the CODE, not only in a test."""
    doc = messaging_module.InstanceMessagingService._usage_history_tokens.__doc__

    assert doc, (
        "the CONTRACT DOCSTRING was dropped — a maintainer reading the "
        "code sees none of the contract (the de-dup rule, the closed "
        "swallow, the fingerprint rule, the snapshot rule)"
    )

    lowered = doc.lower()
    for needle in ("tier-a", "swallow", "fingerprint", "snapshot"):
        assert needle in lowered, (
            f"the contract docstring does not name the {needle!r} part of "
            "the contract"
        )


# ---------------------------------------------------------------------------
# (d) The surrounding contract is UNCHANGED
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_unchanged_history_is_not_recounted(monkeypatch, offload_on):
    """TIER-A — the short-circuit still skips the (expensive) recount."""
    service = _make_service()
    calls = {"n": 0}

    def counting_estimator(msgs):
        calls["n"] += 1
        return len(msgs)

    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", counting_estimator,
    )

    live = _messages()
    first = await service._usage_history_tokens("inst-1", live)
    second = await service._usage_history_tokens("inst-1", live)

    assert calls["n"] == 1, (
        "the TIER-A short-circuit must skip the recount of an unchanged "
        f"history (counted {calls['n']}×)"
    )
    assert first == second == len(live)


@pytest.mark.asyncio
async def test_the_cache_entry_keeps_its_three_field_shape(
    monkeypatch, offload_on,
):
    """The cache entry stays ``(count, fingerprint, tokens)``."""
    service = _make_service()
    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", lambda msgs: len(msgs),
    )

    live = _messages()
    await service._usage_history_tokens("inst-1", live)

    entry = service._usage_history_cache["inst-1"]
    assert isinstance(entry, tuple) and len(entry) == 3, entry
    count, fingerprint, tokens = entry
    assert isinstance(count, int) and count == len(live), entry
    assert fingerprint is not None, entry
    assert isinstance(tokens, int) and tokens == len(live), entry


@pytest.mark.asyncio
async def test_a_failed_count_is_loud_and_conservative(
    monkeypatch, offload_on, caplog,
):
    """CLOSED SWALLOW — a failed count is LOUD and CONSERVATIVE.

    Never ``None``: ``usage=None`` means the consumer's gate can never
    fire, so the failure would be invisible exactly when the history is
    too big.
    """
    service = _make_service()

    def boom(msgs):
        raise RuntimeError("the estimator exploded")

    monkeypatch.setattr(messaging_module, "estimate_messages_tokens", boom)

    live = _messages()
    with caplog.at_level(logging.WARNING):
        tokens = await service._usage_history_tokens("inst-1", live)

    assert tokens is not None, "the swallow is closed: never a silent None"
    assert tokens == _conservative_history_token_bound(live)
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "history token count FAILED" in message for message in logged
    ), logged


@pytest.mark.asyncio
async def test_a_failed_offload_degrades_to_the_conservative_bound(
    monkeypatch, offload_on, caplog,
):
    """The off-load degradation semantics are unchanged.

    A failed off-load (slow / failed / queue_full) degrades to the
    conservative byte bound with a WARNING — it never propagates and
    never yields ``None``.
    """
    import daemon.services.loop_offload as offload_module

    service = _make_service()

    async def failing_offload(fn, *, timeout_s=None, pool=None):
        return offload_module.OffloadOutcome(
            reason=offload_module.REASON_FAILED,
            detail="the worker exploded",
            elapsed_s=0.0,
        )

    monkeypatch.setattr(offload_module, "offload_call", failing_offload)

    live = _messages()
    with caplog.at_level(logging.WARNING):
        tokens = await service._usage_history_tokens("inst-1", live)

    assert tokens is not None
    assert tokens == _conservative_history_token_bound(live)
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "history token count FAILED" in message for message in logged
    ), logged


@pytest.mark.asyncio
async def test_the_non_offload_path_counts_the_live_list(monkeypatch):
    """``LOOP_OFFLOAD_ENABLED=0`` ⇒ the count runs ON the loop thread.

    That path is synchronous, so it cannot be torn — it keeps reading
    the LIVE list (no copy is spent there).
    """
    import daemon.services.loop_offload as offload_module

    service = _make_service()
    monkeypatch.setattr(offload_module, "offload_enabled", lambda: False)

    handed: list = []

    def capturing_estimator(msgs):
        handed.append(msgs)
        return len(msgs)

    monkeypatch.setattr(
        messaging_module, "estimate_messages_tokens", capturing_estimator,
    )

    live = _messages()
    tokens = await service._usage_history_tokens("inst-1", live)

    assert handed, "the estimator must run"
    assert handed[0] is live, (
        "the non-off-load path is synchronous on the loop thread — it "
        "cannot be torn, so it keeps counting the LIVE list"
    )
    assert tokens == len(live)
