"""Tests for the shared bounded off-loop seam (kg1-offloop).

Covers the contract in ``daemon/services/loop_offload.py`` (the
shared seam) and its first consumer, the blueprint matcher:

* (a) a successful offloaded match is SEMANTICALLY IDENTICAL to the
      inline (pre-offload) path — same ids, same order, same scores;
* (b) ``slow`` degrades WITHIN the timeout and the event loop stays
      responsive (a probe task in the same loop keeps ticking);
* (c) ``failed`` (worker exception) degrades, logs and counts;
* (d) ``queue_full`` degrades IMMEDIATELY (non-blocking submit, the
      queue never grows);
* (e) the pool shuts down cleanly — no leaked worker threads.

Plus the degraded-path contract: the degradation is a REAL, useful
result (never an empty list dressed as success) and it is marked on the
outcome.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any

import pytest

from daemon.config import BlueprintConfig
from daemon.services import blueprint_matcher as bm
from daemon.services import loop_offload as offload
from daemon.services.blueprint_matcher import (
    PATH_BM25_ONLY,
    PATH_CACHED,
    PATH_FULL,
    BlueprintMatcher,
    _corpus_signature,
)


# ---------------------------------------------------------------------
# Doubles
# ---------------------------------------------------------------------


class _FakeBlueprint:
    def __init__(
        self,
        id: str,
        name: str,
        content: str,
        version: int = 1,
        tags: list[dict] | None = None,
    ) -> None:
        self.id = id
        self.name = name
        self.kind = "area"
        self.version = version
        self.content = content
        self.file_refs: list[str] = []
        self.tags = tags or []


class _FakeTrigger:
    def __init__(self, id: str, query_text: str, embedding: list[float]) -> None:
        self.id = id
        self.query_text = query_text
        self.embedding = embedding


class _FakeCore:
    def __init__(self) -> None:
        self.id = "core-1"
        self.name = "core"
        self.kind = "core"
        self.version = 1
        self.content = "core conventions"
        self.file_refs: list[str] = []
        self.tags: list[dict] = []


class _FakeRepo:
    """Duck-typed BlueprintRepository surface (sync)."""

    def __init__(self, core: Any, candidates: list) -> None:
        self._core = core
        self._candidates = candidates

    def get_core(self, project_id: str) -> Any:
        return self._core

    def search_candidates(self, project_id: str) -> list:
        return self._candidates


class _FakeEmbedding:
    """Duck-typed SkillEmbeddingService surface (async)."""

    def __init__(self, vector: list[float]) -> None:
        self._vector = vector

    async def embed_text(self, text: str) -> list[float]:
        return self._vector


def _axis(index: int, dim: int = 8) -> list[float]:
    """A unit vector along one axis (deterministic cosines)."""
    vector = [0.0] * dim
    vector[index] = 1.0
    return vector


@pytest.fixture
def corpus() -> list:
    """Three area blueprints with triggers.

    ``area-a`` shares terms with the query AND carries an aligned
    trigger vector; ``area-b`` / ``area-c`` share neither, so both the
    full path and the BM25-only degraded path yield exactly
    ``[core, area-a]``.
    """
    return [
        (
            _FakeBlueprint(
                "area-a",
                "area a",
                "database migration strategy",
                tags=[{"value": "db"}],
            ),
            [
                _FakeTrigger("t-a1", "database migration", _axis(0)),
                _FakeTrigger("t-a2", "schema change", _axis(0)),
            ],
        ),
        (
            _FakeBlueprint("area-b", "area b", "frontend rendering notes"),
            [_FakeTrigger("t-b1", "frontend render", _axis(1))],
        ),
        (
            _FakeBlueprint("area-c", "area c", "index tuning notes"),
            [_FakeTrigger("t-c1", "index tuning", _axis(2))],
        ),
    ]


@pytest.fixture
def cfg() -> BlueprintConfig:
    """Weights that make the match deterministic."""
    return BlueprintConfig(
        bm25_weight=1.0,
        vector_weight=0.0,
        match_threshold=0.3,
        max_results=5,
    )


@pytest.fixture
def matcher(corpus: list, cfg: BlueprintConfig) -> BlueprintMatcher:
    return BlueprintMatcher(
        _FakeRepo(_FakeCore(), corpus),
        _FakeEmbedding(_axis(0)),
        cfg,
    )


@pytest.fixture(autouse=True)
def _isolated_offload():
    """Every test gets a fresh pool and an empty result cache."""
    offload.shutdown_pool()
    offload.reset_cache()
    yield
    offload.shutdown_pool()
    offload.reset_cache()


def _fingerprint(result: Any) -> list[tuple[Any, ...]]:
    """The observable shape of a match result (ids, order, scores)."""
    return [
        (bp.id, bp.name, bp.kind, bp.version, bp.content, tuple(bp.file_refs), bp.score)
        for bp in result
    ]


def _enable_blueprint_offload(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the BLUEPRINT consumer's off-load switch ON.

    The per-consumer switch is OFF by default (the off-load doubles this
    path's CPU) — a test that exercises the off-loaded path must opt in
    exactly as the front door would.
    """
    monkeypatch.setenv(bm.ENV_BLUEPRINT_OFFLOAD_ENABLED, "true")


# ---------------------------------------------------------------------
# The DEFAULT policy — pinned so it cannot drift silently
# ---------------------------------------------------------------------


def test_defaults_pin_the_policy(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Global master ON (the seam is armed), BLUEPRINT consumer OFF.

    The off-load DOUBLES this path's CPU (measured 1.96x for identical
    work) and the live sustained-CPU captures attribute 18 of 22
    captures to this path, so the blueprint consumer must stay OFF by
    default. The global master stays ON: it only ARMS the seam for
    consumers that opt in themselves.
    """
    for key in (
        offload.ENV_ENABLED,
        offload.ENV_MAX_WORKERS,
        offload.ENV_QUEUE_MAX,
        offload.ENV_TIMEOUT_S,
        offload.ENV_CACHE_MAX_ENTRIES,
        offload.ENV_CACHE_TTL_S,
        offload.ENV_SHUTDOWN_JOIN_S,
        bm.ENV_BLUEPRINT_OFFLOAD_ENABLED,
    ):
        monkeypatch.delenv(key, raising=False)

    assert offload.offload_enabled() is True, "the global master must stay ON"
    assert bm.blueprint_offload_enabled() is False, (
        "the blueprint consumer must stay OFF by default"
    )


async def test_the_blueprint_consumer_does_not_offload_by_default(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the consumer switch OFF the CPU stage stays ON the loop."""
    monkeypatch.delenv(bm.ENV_BLUEPRINT_OFFLOAD_ENABLED, raising=False)
    seen: list[str] = []
    original = matcher._score_area

    def _spy(**kwargs: Any):
        seen.append(threading.current_thread().name)
        return original(**kwargs)

    monkeypatch.setattr(matcher, "_score_area", _spy)
    result = await matcher.match("p", "database migration")

    assert seen, "the scoring stage never ran"
    assert all(not name.startswith(offload.THREAD_NAME_PREFIX) for name in seen), (
        f"the consumer off-loaded while its switch was OFF: {seen}"
    )
    assert result.path == PATH_FULL
    assert result.reason is None
    assert offload.counters()["submitted"] == 0, "the seam was used while OFF"


# ---------------------------------------------------------------------
# (a) Success is identical to the inline path
# ---------------------------------------------------------------------


async def test_success_is_identical_to_the_inline_path(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The offloaded result must equal the inline (switch-off) result."""
    _enable_blueprint_offload(monkeypatch)
    offloaded = await matcher.match("p", "database migration")

    monkeypatch.setenv(bm.ENV_BLUEPRINT_OFFLOAD_ENABLED, "false")
    inline = await matcher.match("p", "database migration")

    assert offloaded.path == PATH_FULL
    assert offloaded.reason is None
    assert not offloaded.degraded
    assert _fingerprint(offloaded) == _fingerprint(inline)
    # A real result, not an empty list dressed as success.
    assert len(offloaded) == 2  # core + the matching area blueprint
    assert offloaded[1].id == "area-a"


async def test_the_blueprint_consumer_still_offloads_when_its_switch_is_on(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the consumer switch ON the CPU stage runs OFF the loop."""
    _enable_blueprint_offload(monkeypatch)
    seen: list[str] = []
    original = matcher._score_area

    def _spy(**kwargs: Any):
        seen.append(threading.current_thread().name)
        return original(**kwargs)

    monkeypatch.setattr(matcher, "_score_area", _spy)
    await matcher.match("p", "database migration")

    assert seen, "the scoring stage never ran"
    assert all(name.startswith(offload.THREAD_NAME_PREFIX) for name in seen), (
        f"the scoring stage ran off the dedicated pool: {seen}"
    )


# ---------------------------------------------------------------------
# (b) SLOW — degrades within the timeout, the loop stays responsive
# ---------------------------------------------------------------------


async def test_slow_degrades_within_the_timeout_and_the_loop_stays_responsive(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_blueprint_offload(monkeypatch)
    monkeypatch.setenv(offload.ENV_TIMEOUT_S, "0.05")
    original = matcher._score_area

    def _slow(*, query_emb: Any, **kwargs: Any):
        if query_emb is not None:
            time.sleep(2.0)  # a stuck worker (GIL released)
        return original(query_emb=query_emb, **kwargs)

    monkeypatch.setattr(matcher, "_score_area", _slow)

    ticks = 0

    async def _probe() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.005)
            ticks += 1

    probe_task = asyncio.ensure_future(_probe())
    before = ticks
    started = time.perf_counter()
    result = await matcher.match("p", "database migration")
    elapsed = time.perf_counter() - started
    probe_task.cancel()

    # Degraded with the NAMED reason.
    assert result.reason == offload.REASON_SLOW
    assert result.path == PATH_BM25_ONLY
    assert result.degraded is True
    # The loop did NOT wait longer than the timeout.
    assert elapsed < 0.5, f"the caller waited {elapsed:.3f}s"
    # The loop stayed responsive: the probe kept ticking.
    assert ticks - before >= 3, "the event loop was blocked during the match"
    # The degradation is a REAL result (the area match is still there).
    assert [bp.id for bp in result] == ["core-1", "area-a"]
    # Observable: the counter moved.
    assert offload.counters()[offload.REASON_SLOW] >= 1


async def test_slow_serves_the_cached_path_result_when_available(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fresh cached result is served instead of the BM25-only path."""
    _enable_blueprint_offload(monkeypatch)
    first = await matcher.match("p", "database migration")
    assert first.path == PATH_FULL

    original = matcher._score_area

    def _slow(*, query_emb: Any, **kwargs: Any):
        if query_emb is not None:
            time.sleep(2.0)
        return original(query_emb=query_emb, **kwargs)

    monkeypatch.setattr(matcher, "_score_area", _slow)
    monkeypatch.setenv(offload.ENV_TIMEOUT_S, "0.05")

    second = await matcher.match("p", "database migration")
    assert second.reason == offload.REASON_SLOW
    assert second.path == PATH_CACHED
    assert _fingerprint(second) == _fingerprint(first)


# ---------------------------------------------------------------------
# (c) FAILED — the worker exception never escapes
# ---------------------------------------------------------------------


async def test_worker_failure_degrades_and_logs(
    matcher: BlueprintMatcher,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    original = matcher._score_area

    def _boom(*, query_emb: Any, **kwargs: Any):
        if query_emb is not None:
            raise RuntimeError("worker exploded")
        return original(query_emb=query_emb, **kwargs)

    _enable_blueprint_offload(monkeypatch)
    monkeypatch.setattr(matcher, "_score_area", _boom)

    with caplog.at_level(logging.WARNING):
        result = await matcher.match("p", "database migration")

    # The exception NEVER propagated into the result.
    assert result.reason == offload.REASON_FAILED
    assert result.path == PATH_BM25_ONLY
    # ... and the match is still a REAL result.
    assert [bp.id for bp in result] == ["core-1", "area-a"]
    # Observable: a WARNING naming the reason + the counter.
    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "blueprint_match_degraded" in message and "reason=failed" in message
        for message in messages
    ), messages
    assert offload.counters()[offload.REASON_FAILED] >= 1


# ---------------------------------------------------------------------
# (d) QUEUE FULL — degrade immediately, the queue never grows
# ---------------------------------------------------------------------


async def test_queue_full_degrades_immediately(
    matcher: BlueprintMatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_blueprint_offload(monkeypatch)
    monkeypatch.setenv(offload.ENV_MAX_WORKERS, "1")
    monkeypatch.setenv(offload.ENV_QUEUE_MAX, "1")
    offload.shutdown_pool()
    pool = offload.get_pool()
    assert pool.workers == 1
    assert pool.queue_max == 1

    started = threading.Event()
    release = threading.Event()

    def _block() -> tuple:
        started.set()
        release.wait(5.0)
        return ([], [])

    pool.submit(_block)
    assert started.wait(2.0), "the worker never picked the blocking job"
    # Fill the single queue slot.
    pool.submit(lambda: time.sleep(5.0))

    t0 = time.perf_counter()
    result = await matcher.match("p", "database migration")
    elapsed = time.perf_counter() - t0
    release.set()

    assert result.reason == offload.REASON_QUEUE_FULL
    assert result.path == PATH_BM25_ONLY
    assert elapsed < 0.5, f"the queue-full path waited {elapsed:.3f}s"
    # The queue never grew past its cap.
    assert pool.queue_size() <= pool.queue_max
    assert offload.counters()[offload.REASON_QUEUE_FULL] >= 1


# ---------------------------------------------------------------------
# (e) Clean shutdown — no leaked worker threads
# ---------------------------------------------------------------------


def test_pool_shutdown_is_clean() -> None:
    pool = offload.LoopOffloadPool(workers=2, queue_max=2)
    assert pool.alive_thread_count() == 2

    outcome = asyncio.run(offload.offload_call(lambda: 42, pool=pool))
    assert outcome.ok is True
    assert outcome.value == 42

    pool.shutdown()
    assert pool.closed is True
    assert pool.alive_thread_count() == 0, "a worker thread leaked"

    # A closed pool refuses new work instead of hanging.
    with pytest.raises(offload.LoopOffloadClosed):
        pool.submit(lambda: 1)


def test_shutdown_fails_pending_jobs_instead_of_hanging() -> None:
    pool = offload.LoopOffloadPool(workers=1, queue_max=2)
    started = threading.Event()
    release = threading.Event()

    def _block() -> tuple:
        started.set()
        release.wait(5.0)
        return ([], [])

    blocking = pool.submit(_block)
    assert started.wait(2.0)
    pending = [pool.submit(lambda: time.sleep(5.0)) for _ in range(2)]

    pool.shutdown(timeout_s=0.5)
    release.set()

    for future in pending:
        assert future.done()
        assert isinstance(future.exception(), offload.LoopOffloadClosed)
    # The blocked worker wakes up, drains the sentinel and exits.
    deadline = time.monotonic() + 3.0
    while pool.alive_thread_count() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert pool.alive_thread_count() == 0


def test_module_pool_shutdown_is_idempotent() -> None:
    pool = offload.get_pool()
    assert pool.alive_thread_count() == pool.workers
    offload.shutdown_pool()
    offload.shutdown_pool()  # never raises
    assert pool.closed is True
    assert pool.alive_thread_count() == 0


# ---------------------------------------------------------------------
# The bounded queue + the result cache themselves
# ---------------------------------------------------------------------


def test_the_submission_queue_never_grows_past_its_cap() -> None:
    pool = offload.LoopOffloadPool(workers=1, queue_max=2)
    release = threading.Event()
    started = threading.Event()

    def _block() -> tuple:
        started.set()
        release.wait(5.0)
        return ([], [])

    pool.submit(_block)
    assert started.wait(2.0)
    pool.submit(lambda: 1)
    pool.submit(lambda: 2)
    assert pool.queue_size() == 2
    with pytest.raises(offload.LoopOffloadQueueFull):
        pool.submit(lambda: 3)
    assert pool.queue_size() == 2
    release.set()
    pool.shutdown(timeout_s=1.0)


def test_the_result_cache_is_bounded_and_freshness_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(offload.ENV_CACHE_MAX_ENTRIES, "2")
    monkeypatch.setenv(offload.ENV_CACHE_TTL_S, "60")
    offload.reset_cache()
    cache = offload.get_cache()

    offload.cache_store("key", "one")
    assert offload.cache_lookup("key") == "one"
    # A different corpus signature never serves a stale result.
    assert offload.cache_lookup("other-key") is None

    offload.cache_store("key2", "two")
    offload.cache_store("key3", "three")
    assert len(cache) <= 2, "the result cache is unbounded"

    monkeypatch.setenv(offload.ENV_CACHE_TTL_S, "0")
    offload.reset_cache()
    fresh = offload.get_cache()
    offload.cache_store("key", "one")
    assert offload.cache_lookup("key") is None or len(fresh) == 0


def test_corpus_signature_changes_with_the_corpus(corpus: list) -> None:
    signature = _corpus_signature(corpus)
    assert signature == _corpus_signature(corpus)

    bumped = list(corpus)
    first, triggers = bumped[0]
    bumped[0] = (
        _FakeBlueprint(first.id, first.name, first.content, version=first.version + 1),
        triggers,
    )
    assert _corpus_signature(bumped) != signature
