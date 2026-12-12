"""kg1-estimate — the compaction token estimate, OFF the event loop.

``daemon/graph.py::_maybe_precall_compact_95`` measures the WHOLE
LLM-bound payload through the tiktoken encoder
(``daemon.loader.estimate_messages_tokens``) — pure CPU that encodes every
message's full content. It used to run INLINE inside the async hook, ON
the daemon's event loop: that is the peg (see
``tests/benchmarks/bench_event_loop_peg.py``).

The estimate now runs on the DEDICATED, BOUNDED off-loop pool
(``daemon/services/loop_offload.py`` — the shared seam; never the shared
default executor). This file pins:

* (a) the estimate runs on the off-loop pool, NOT on the event-loop
      thread, and the event loop KEEPS TICKING while it runs;
* (b) every NAMED failure (``slow`` / ``failed`` / ``queue_full``)
      produces the CONSERVATIVE fallback — the compaction check is NEVER
      skipped and the fallback is NEVER an under-estimate;
* (c) the conservative fallback is a PROVABLE over-estimate of the REAL
      estimator (the drift pin — it fails if the estimator's model
      changes under the bound);
* (d) the 95 % gate's LOUD behaviour is unchanged (the near-ceiling WARN
      still fires) and the gate can now ALSO fire on the conservative
      fallback (EARLY, never late);
* (e) the aggregate payload cap still applies to the offloaded estimate;
* (f) the kill switch (``LOOP_OFFLOAD_ENABLED=0``) restores the
      pre-offload (inline) shape.

The system-prompt count (``estimate_tokens(system_prompt)`` — the second
sync call of the hook) rides the SAME seam and is pinned here too.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
)

import daemon.loader as loader_mod
from daemon._token_encoder import conservative_token_bound
from daemon.compaction import ContextCompactor
from daemon.config import CompactionConfig as CompactionConfigModel
from daemon.graph import (
    _estimate_payload_tokens_offloop,
    _estimate_system_prompt_tokens_offloop,
    _maybe_precall_compact_95,
)
from daemon.loader import estimate_messages_tokens
from daemon.services import loop_offload as offload
from daemon.services.instance_messaging import (
    _conservative_history_token_bound,
)


# ---------------------------------------------------------------------------
# Harness (mirrors tests/unit/services/test_proactive_compaction_fix_p1b.py)
# ---------------------------------------------------------------------------


def make_compaction_config(**overrides: Any) -> CompactionConfigModel:
    """CompactionConfig with optional overrides (mirror of the P1b suite)."""
    defaults: dict[str, Any] = {
        "enabled": True,
        "threshold": 0.80,
        "recent_message_window": 10,
        "min_recent_window": 3,
        "context_window_overrides": {},
        "context_window_default": 0,
        "target_ratio": 0.40,
        "model": "",
        "summarization_model": "",
        "min_messages_before_compaction": 10,
        "summarization_chunk_threshold": 0.60,
        "timeout_base_s": 90.0,
        "timeout_per_100k_tokens_s": 60.0,
        "timeout_cap_s": 300.0,
        "timeout_facade_margin_s": 5.0,
        "operation_budget_s": 300.0,
        "chunk_concurrency": 3,
        "proactive_enabled": True,
    }
    defaults.update(overrides)
    return CompactionConfigModel(**defaults)


def make_messages(n: int, content_prefix: str = "M") -> list:
    """Alternate human/ai messages with stable ids."""
    out = []
    for i in range(n):
        cls = HumanMessage if i % 2 == 0 else AIMessage
        out.append(cls(content=f"{content_prefix} {i}", id=f"m-{i}"))
    return out


@dataclass
class _FakeState:
    """Minimal ``StateSnapshot``-shaped stand-in (``.values`` dict)."""

    values: dict = field(default_factory=dict)
    next: tuple = ()


class _FakeGraph:
    """Graph stand-in that persists ``aupdate_state`` writes into its
    fake values so subsequent ``aget_state`` reads reflect them."""

    def __init__(self, values: dict | None = None) -> None:
        self.values: dict = dict(values or {})
        self.aupdate_calls: list[tuple[dict, dict]] = []

    async def aget_state(self, config):
        return _FakeState(values=dict(self.values))

    async def aupdate_state(self, config, update, **kwargs):
        self.aupdate_calls.append((dict(update), dict(kwargs)))
        if "messages" in update:
            msgs = list(update["messages"])
            if msgs and isinstance(msgs[0], RemoveMessage):
                msgs = msgs[1:]
            self.values["messages"] = msgs
        if "compacted_at" in update:
            self.values["compacted_at"] = update["compacted_at"]
        return None


def _make_compactor(**config_overrides: Any) -> ContextCompactor:
    return ContextCompactor(make_compaction_config(**config_overrides), {})


async def _run_hook(
    graph: _FakeGraph,
    compactor: ContextCompactor | None,
    full_messages: list,
    *,
    instance_id: str = "kg1-estimate-instance-0001",
    system_prompt: str = "system prompt",
    llm_config: dict | None = None,
):
    """Invoke the hook with sensible defaults (mirrors the closure)."""
    return await _maybe_precall_compact_95(
        instance_id=instance_id,
        instance_short=instance_id.split("-")[0],
        compactor=compactor,
        graph_ref=[graph],
        thread_config={"configurable": {"thread_id": instance_id}},
        full_messages=full_messages,
        system_prompt=system_prompt,
        llm_config=llm_config or {"model": "test-model"},
        injected_msgs=[],
        injected_report_msgs=[],
        ephemeral_context_msgs=[],
        pairing_synthesized_msgs=[],
        precall_compaction_tap_slot=None,
    )


@pytest.fixture(autouse=True)
def _reset_offload_pool():
    """Every test starts from a fresh, default-shaped off-loop pool."""
    offload.shutdown_pool()
    yield
    offload.shutdown_pool()


# ---------------------------------------------------------------------------
# (a) The estimate runs OFF the event loop, and the loop keeps ticking
# ---------------------------------------------------------------------------


async def test_the_payload_estimate_runs_off_the_loop_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The estimator must NOT run on the event-loop thread."""
    seen: list[str] = []

    def _spy(msgs):
        seen.append(threading.current_thread().name)
        return 4242

    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _spy)

    tokens, reason = await _estimate_payload_tokens_offloop(
        make_messages(3)
    )

    assert tokens == 4242
    assert reason is None
    assert seen, "the estimator never ran"
    assert all(name.startswith(offload.THREAD_NAME_PREFIX) for name in seen), (
        f"the estimator ran off the dedicated pool: {seen}"
    )


async def test_the_loop_keeps_ticking_while_the_estimate_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A probe task in the SAME loop keeps ticking during the estimate."""
    started = threading.Event()

    def _slow(msgs):
        started.set()
        time.sleep(0.4)  # a stuck encoder (the GIL is released)
        return 777

    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _slow)

    ticks = 0

    async def _probe() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.005)
            ticks += 1

    probe_task = asyncio.ensure_future(_probe())
    before = ticks
    tokens, reason = await _estimate_payload_tokens_offloop(make_messages(3))
    probe_task.cancel()

    assert reason is None, "the estimate answered in time"
    assert tokens == 777
    assert started.is_set()
    assert ticks - before >= 3, (
        "the event loop was blocked during the off-loop estimate "
        f"(probe ticked {ticks - before}x)"
    )


# ---------------------------------------------------------------------------
# (b) The NAMED degradations — never a skipped check, never an under-estimate
# ---------------------------------------------------------------------------


def _stuck(msgs):
    """A stuck worker (the GIL is released, so the loop stays responsive)."""
    time.sleep(2.0)
    return 10


async def test_slow_degrades_to_the_conservative_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``slow`` — the worker did not answer in time."""
    monkeypatch.setenv(offload.ENV_TIMEOUT_S, "0.05")

    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _stuck)

    messages = make_messages(4)
    tokens, reason = await _estimate_payload_tokens_offloop(messages)

    assert reason == offload.REASON_SLOW
    # The check is NOT skipped: a token count the gate can act on.
    assert tokens == _conservative_history_token_bound(messages)
    assert tokens >= estimate_messages_tokens(messages)
    assert offload.counters()[offload.REASON_SLOW] >= 1


async def test_failed_degrades_to_the_conservative_bound(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``failed`` — the worker raised; the exception never escapes."""
    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _boom)

    messages = make_messages(4)
    with caplog.at_level(logging.WARNING):
        tokens, reason = await _estimate_payload_tokens_offloop(messages)

    assert reason == offload.REASON_FAILED
    assert tokens == _conservative_history_token_bound(messages)
    assert tokens >= estimate_messages_tokens(messages)
    # LOUD: the degradation is a WARNING naming the reason.
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "token estimate DEGRADED" in message and "reason=failed" in message
        for message in logged
    ), logged
    assert offload.counters()[offload.REASON_FAILED] >= 1


def _boom(msgs):
    raise RuntimeError("worker exploded")


async def test_queue_full_degrades_immediately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``queue_full`` — the bounded queue had no room; degrade NOW."""
    monkeypatch.setenv(offload.ENV_MAX_WORKERS, "1")
    monkeypatch.setenv(offload.ENV_QUEUE_MAX, "1")
    offload.shutdown_pool()
    pool = offload.get_pool()
    assert pool.workers == 1
    assert pool.queue_max == 1

    started = threading.Event()
    release = threading.Event()

    def _block():
        started.set()
        release.wait(5.0)
        return 0

    pool.submit(_block)
    assert started.wait(2.0), "the worker never picked the blocking job"
    # Fill the single queue slot.
    pool.submit(lambda: time.sleep(5.0))

    messages = make_messages(4)
    t0 = time.perf_counter()
    tokens, reason = await _estimate_payload_tokens_offloop(messages)
    elapsed = time.perf_counter() - t0
    release.set()

    assert reason == offload.REASON_QUEUE_FULL
    assert tokens == _conservative_history_token_bound(messages)
    assert elapsed < 0.5, f"the queue-full path waited {elapsed:.3f}s"
    assert pool.queue_size() <= pool.queue_max
    assert offload.counters()[offload.REASON_QUEUE_FULL] >= 1


async def test_the_system_prompt_count_degrades_to_the_byte_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The SECOND sync call rides the same seam and the same fallback."""
    monkeypatch.setenv(offload.ENV_TIMEOUT_S, "0.05")
    monkeypatch.setattr(loader_mod, "estimate_tokens", _stuck_tokens)

    prompt = "a system prompt with some words in it"
    tokens, reason = await _estimate_system_prompt_tokens_offloop(prompt)

    assert reason == offload.REASON_SLOW
    assert tokens == conservative_token_bound(prompt)
    assert tokens >= 0


def _stuck_tokens(text):
    time.sleep(2.0)
    return 1


async def test_the_system_prompt_count_runs_off_the_loop_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []

    def _spy(text):
        seen.append(threading.current_thread().name)
        return 99

    monkeypatch.setattr(loader_mod, "estimate_tokens", _spy)

    tokens, reason = await _estimate_system_prompt_tokens_offloop("prompt")

    assert tokens == 99
    assert reason is None
    assert seen and all(
        name.startswith(offload.THREAD_NAME_PREFIX) for name in seen
    ), seen


# ---------------------------------------------------------------------------
# (c) The drift pin — the conservative bound is NEVER an under-estimate
# ---------------------------------------------------------------------------


def _payload_shapes() -> list:
    """The payload shapes the bound must dominate (the drift pin)."""
    shapes = [
        [],
        [HumanMessage(content="hello", id="m1")],
        make_messages(6),
        [
            HumanMessage(content="", id="m1"),  # empty content
            AIMessage(content="", id="m2"),
        ],
        [
            HumanMessage(
                content="multi modal",
                id="m3",
                additional_kwargs={
                    "reasoning_content": "because " * 50,
                    "thinking": "thought " * 50,
                },
            )
        ],
        [
            AIMessage(
                content="tool caller",
                id="m4",
                tool_calls=[
                    {
                        "name": "search_the_thing",
                        "args": {"query": "x" * 200, "limit": 10},
                        "id": "call-1",
                    }
                ],
            )
        ],
        [ToolMessage(content="tool output " * 100, tool_call_id="c1", name="t", id="m5")],
        [
            HumanMessage(
                content=[
                    {"type": "text", "text": "caption " * 20},
                    {"type": "image", "image_url": {"url": "file://tiny.png"}},
                    {"type": "file", "file": {"file_id": "f1"}},
                    {"type": "audio", "audio": {"data": "AAAA"}},
                ],
                id="m6",
            )
        ],
        [
            HumanMessage(
                content=[{"text": "plain block with no type"}], id="m7"
            )
        ],
        [HumanMessage(content="CJK 漢字 and emoji 🚀🚀🚀", id="m8")],
        [HumanMessage(content="x" * 5000, id="m9")],
    ]
    return shapes


@pytest.mark.parametrize("messages", _payload_shapes())
def test_the_conservative_bound_is_never_an_under_estimate(messages) -> None:
    """The bound must dominate the REAL estimator for EVERY shape.

    This is the drift pin: if the estimator's model changes (a new counted
    piece, a bigger fixed overhead), the inequality fails HERE instead of
    silently inverting the "never an under-estimate" guarantee.
    """
    exact = estimate_messages_tokens(messages)
    bound = _conservative_history_token_bound(messages)
    assert bound >= exact, (
        f"the conservative bound {bound} under-estimates the real count "
        f"{exact} — the gate could fire LATE"
    )


def test_the_conservative_bound_is_an_over_estimate_in_practice() -> None:
    """The bound is not merely >= : it is materially conservative."""
    messages = make_messages(20)
    exact = estimate_messages_tokens(messages)
    bound = _conservative_history_token_bound(messages)
    assert bound > exact, (
        f"the bound {bound} must over-estimate the exact count {exact} so "
        "the gate fires EARLY"
    )


# ---------------------------------------------------------------------------
# (d) The 95 % gate — loud behaviour unchanged, and it can fire on the
#     conservative fallback (EARLY, never late)
# ---------------------------------------------------------------------------


async def test_the_95_gate_still_fires_loudly(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The near-ceiling WARN is unchanged (kg1-estimate did not touch it)."""
    compactor = _make_compactor(
        context_window_overrides={"test-model": 600_000}
    )
    compactor.compact_state = _engine_result()

    def _est(msgs):
        return 571_000

    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _est)
    graph = _FakeGraph(values={"messages": make_messages(5)})

    with caplog.at_level(logging.WARNING):
        await _run_hook(graph, compactor, make_messages(5))

    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "compacted near ceiling" in message for message in logged
    ), logged


async def test_the_95_gate_fires_on_the_conservative_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A DEGRADED estimate still acts — EARLY, never late.

    The exact count (1_000) is far below the 95 % gate (570_000), but the
    conservative byte bound of the same payload is above it: the gate fires
    on the fallback where the exact count would not. That is the intended
    direction — the fallback can only move the decision EARLIER.
    """
    compactor = _make_compactor(
        context_window_overrides={"test-model": 600_000}
    )
    compactor.compact_state = _engine_result()
    monkeypatch.setenv(offload.ENV_TIMEOUT_S, "0.05")
    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _stuck)

    # 600 KB of text: the exact count would be ~150k tokens (below the
    # gate), the conservative byte bound is ~600k (above it).
    payload = [HumanMessage(content="x" * 600_000, id="m1")]
    graph = _FakeGraph(values={"messages": make_messages(5)})

    await _run_hook(graph, compactor, payload)

    assert compactor.compact_state.await_count == 1, (
        "the conservative fallback must let the gate act (fire early)"
    )


def _engine_result():
    """A stubbed engine that returns a REAL compaction result.

    An ``AsyncMock`` so the test can count the engine invocations
    (``await_count``) — the count IS the assertion that the gate fired.
    """
    from unittest.mock import AsyncMock

    return AsyncMock(
        return_value=SimpleNamespace(
            replacement_messages=[HumanMessage(content="summary", id="s1")],
            compaction_type="summary",
            messages_before=10,
            messages_after=1,
            tokens_before=600_000,
            tokens_saved=500_000,
            compacted_at="2026-12-12T00:00:00+00:00",
        )
    )


# ---------------------------------------------------------------------------
# (e) The aggregate payload cap still applies to the offloaded estimate
# ---------------------------------------------------------------------------


async def test_the_aggregate_payload_cap_still_applies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The kg1-tokencap aggregate budget still shapes the offloaded count."""
    monkeypatch.setenv("ENSEMBLE_TOKEN_ESTIMATE_PAYLOAD_CAP", "64")
    messages = [HumanMessage(content="word " * 500, id="m1")]
    capped = estimate_messages_tokens(messages)
    uncapped = estimate_messages_tokens(messages)  # same env -> same value
    assert capped == uncapped

    tokens, reason = await _estimate_payload_tokens_offloop(messages)
    assert reason is None
    assert tokens == capped


# ---------------------------------------------------------------------------
# (f) The kill switch restores the pre-offload (inline) shape
# ---------------------------------------------------------------------------


async def test_the_kill_switch_runs_the_estimate_inline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``LOOP_OFFLOAD_ENABLED=0`` = the pre-offload shape (inline)."""
    monkeypatch.setenv(offload.ENV_ENABLED, "0")
    seen: list[str] = []

    def _spy(msgs):
        seen.append(threading.current_thread().name)
        return 5

    monkeypatch.setattr(loader_mod, "estimate_messages_tokens", _spy)

    tokens, reason = await _estimate_payload_tokens_offloop(make_messages(2))

    assert tokens == 5
    assert reason is None
    assert seen and not any(
        name.startswith(offload.THREAD_NAME_PREFIX) for name in seen
    ), seen
