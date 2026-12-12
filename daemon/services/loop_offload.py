"""Shared bounded-executor infrastructure for moving CPU work OFF the event loop.

This module is SHARED INFRASTRUCTURE, not blueprint-specific. The
blueprint matcher (:mod:`daemon.services.blueprint_matcher`) is its
FIRST consumer, not its only one — the compaction-estimate off-load
(step 2, class i) imports the same seam. Nothing in here may name a
consumer: the contract is generic (bounded pool, bounded queue, named
failures, clean shutdown) and the CONSUMER owns what a degraded result
means for its own domain.

WHY THIS MODULE EXISTS
-----------------------
``daemon.services.blueprint_matcher.BlueprintMatcher`` ranks a project's
area blueprints for every agent turn. The DB load is ALREADY off the
event loop (``asyncio.to_thread`` on the repository calls), but the
per-match CPU — tokenization + BM25 + a pure-Python cosine over
``candidates x triggers x dims`` (live shape: 44 x 10 x 1536 = 675 840
multiply-adds) — still ran INLINE on the daemon's event loop. That is
what pegs the loop (see ``tests/benchmarks/bench_event_loop_peg.py``).

This module owns the seam that moves that CPU OFF the loop:

* a **DEDICATED** worker pool (``LOOP_OFFLOAD_MAX_WORKERS``) —
  deliberately NOT ``asyncio.to_thread``, which uses the SHARED
  default executor and would strand a thread daemon-wide for any other
  caller (the M-1 house rule; see the ``M-1`` comment in
  ``daemon/services/upgrade_journal_sweep.py``);
* a **BOUNDED** submission queue (``LOOP_OFFLOAD_QUEUE_MAX``) —
  the queue is a real ``queue.Queue(maxsize=...)``: it can never grow
  past its cap, and a submit that finds it full is REJECTED, never
  parked;
* a **NAMED** timeout (``LOOP_OFFLOAD_TIMEOUT_S``);
* **THREE NAMED FAILURE SEMANTICS** (below);
* a generic, LRU+TTL bounded **result cache** the caller can use to
  serve a fresh result instead of a degraded one;
* a **clean shutdown** path — explicit ``shutdown_pool()`` plus an
  ``atexit`` hook — so no worker thread is leaked.

NAMED FAILURE SEMANTICS
-----------------------
``slow`` (``REASON_SLOW``)
    The worker did not answer within ``LOOP_OFFLOAD_TIMEOUT_S``
    (default **2.0 s**). The caller MUST NOT wait longer: the pending
    work is abandoned (the worker finishes in the background and its
    result is discarded) and the caller degrades immediately.

``failed`` (``REASON_FAILED``)
    The worker raised. The exception NEVER propagates into the caller's
    context assembly — it is captured, counted and logged.

``queue_full`` (``REASON_QUEUE_FULL``)
    The bounded submission queue had no room at submit time. The submit
    is **non-blocking**: the caller degrades IMMEDIATELY rather than
    awaiting a slot (which would stall the loop) and rather than growing
    the queue.

All three are OBSERVABLE: a counter (see :func:`counters`) and a WARNING
log line that NAMES the reason.

DEGRADATION IS THE CALLER'S JOB
-------------------------------
This module only classifies failures and reports them. The caller
decides what a degraded result looks like — for the blueprint matcher
that is a REAL BM25-only result (the vector stage skipped), never an
empty list dressed as success.

COST OF THE OFF-LOAD (measured — READ BEFORE ENABLING A CONSUMER)
------------------------------------------------------------------
The off-load is a CAPABILITY, not a free win. Measured on the merged
tree at the live shape (44 blueprints x 10 triggers x 1536 dims), the
SAME scoring call costs:

    on the loop thread     96.7 ms of CPU per call
    in the off-load worker 189.2 ms of CPU per call

— **1.96x CPU and 1.96x wall for IDENTICAL work** (the inline calls
ran first, so their caches were cold for them and warm for the worker
calls — the penalty is if anything under-stated).

MECHANISM: with a live asyncio loop the worker and the loop contend for
the GIL, so the same pure-Python work burns about twice the CPU when it
runs in the worker. An earlier ISOLATED micro-benchmark of a single
cosine over two shared vectors showed only +5-15% and CONTRADICTED
this figure — that benchmark had a ~24 KB working set and no hashlib
GIL release, so it never reproduced the real path's ~5.4 MB working set
(440 trigger vectors x 1536 floats). The real-path figure is the one
that counts.

CONSEQUENCE: the loop-granular time-to-first-turn falls from ~84 ms to
~0.1 ms (event-loop lag p99 932 ms -> 8.6 ms on the loaded bench leg).
The CPU is the proxy; time-to-first-turn is the consequence.

POLICY: this module only ARMS the seam (``LOOP_OFFLOAD_ENABLED``,
default ``true``). EVERY CONSUMER MUST OPT IN EXPLICITLY through its
own switch, default OFF — a consumer that moves CPU off the loop
without measuring the CPU it gives back can push the daemon toward its
sustained-CPU threshold. The blueprint matcher's switch is
``LOOP_OFFLOAD_BLUEPRINT_ENABLED`` (default ``false``); its
measurement and reasoning live in
``daemon.services.blueprint_matcher``.

ENVIRONMENT KEYS (blast radius: the off-loaded CPU stage only)
-------------------------------------------------------------
================================= ========= ==================================
key                                default   meaning
================================= ========= ==================================
``LOOP_OFFLOAD_ENABLED``      ``true``  kill switch — when false the
                                            CONSUMER runs the CPU inline
                                            (pre-offload behaviour).
``LOOP_OFFLOAD_MAX_WORKERS``  ``2``     dedicated worker-thread cap.
``LOOP_OFFLOAD_QUEUE_MAX``    ``8``     bounded submission-queue cap.
``LOOP_OFFLOAD_TIMEOUT_S``    ``2.0``   named timeout (seconds).
``LOOP_OFFLOAD_CACHE_MAX_ENTRIES`` ``64`` LRU cap of the result cache.
``LOOP_OFFLOAD_CACHE_TTL_S``  ``30.0``  result-cache freshness window.
``LOOP_OFFLOAD_SHUTDOWN_JOIN_S`` ``2.0`` drain bound at shutdown.
================================= ========= ==================================

None of these keys are MANAGED keys; none of them are secrets; none of
them touch the DB or the network. The result cache is in-process and
bounded by BOTH an LRU cap and a TTL.

THREAD SAFETY
-------------
The pool is safe to use from the event loop and from worker threads.
The result cache is LRU-bounded and lock-guarded. A CONSUMER's own
caches that the off-loaded callable touches must be thread-safe too
(the blueprint matcher's step-1 caches in
``daemon.services.blueprint_match_cache`` already are — they are
written from the worker thread).
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import os
import queue
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------
# Named failure reasons — THE CONTRACT
# ---------------------------------------------------------------------

#: The worker did not answer within the named timeout.
REASON_SLOW = "slow"
#: The worker raised (the exception never escapes to the caller).
REASON_FAILED = "failed"
#: The bounded submission queue was full at submit time.
REASON_QUEUE_FULL = "queue_full"

#: Every named reason, in a stable order (for counters / reports).
REASONS: tuple[str, ...] = (REASON_SLOW, REASON_FAILED, REASON_QUEUE_FULL)


# ---------------------------------------------------------------------
# Environment keys + defaults
# ---------------------------------------------------------------------

ENV_ENABLED = "LOOP_OFFLOAD_ENABLED"
ENV_MAX_WORKERS = "LOOP_OFFLOAD_MAX_WORKERS"
ENV_QUEUE_MAX = "LOOP_OFFLOAD_QUEUE_MAX"
ENV_TIMEOUT_S = "LOOP_OFFLOAD_TIMEOUT_S"
ENV_CACHE_MAX_ENTRIES = "LOOP_OFFLOAD_CACHE_MAX_ENTRIES"
ENV_CACHE_TTL_S = "LOOP_OFFLOAD_CACHE_TTL_S"
ENV_SHUTDOWN_JOIN_S = "LOOP_OFFLOAD_SHUTDOWN_JOIN_S"

DEFAULT_ENABLED = True
DEFAULT_MAX_WORKERS = 2
DEFAULT_QUEUE_MAX = 8
DEFAULT_TIMEOUT_S = 2.0
DEFAULT_CACHE_MAX_ENTRIES = 64
DEFAULT_CACHE_TTL_S = 30.0
DEFAULT_SHUTDOWN_JOIN_S = 2.0

THREAD_NAME_PREFIX = "loop-offload"


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off", ""}


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if value < minimum:
        return default
    return value


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if value < minimum:
        return default
    return value


# ---------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------


class LoopOffloadError(Exception):
    """Base error for the blueprint offload seam."""


class LoopOffloadQueueFull(LoopOffloadError):
    """The bounded submission queue had no room (non-blocking submit)."""


class LoopOffloadClosed(LoopOffloadError):
    """The pool was shut down (draining or closed)."""


# ---------------------------------------------------------------------
# Outcome
# ---------------------------------------------------------------------


@dataclass(frozen=True)
class OffloadOutcome:
    """The result of one offloaded call.

    Attributes:
        value: The callable's return value (``None`` on failure).
        reason: ``None`` on success; otherwise one of
            :data:`REASON_SLOW` / :data:`REASON_FAILED` /
            :data:`REASON_QUEUE_FULL`.
        detail: Human-readable detail (never agent-readable content).
        elapsed_s: Wall time spent in the call.
    """

    value: Any = None
    reason: str | None = None
    detail: str = ""
    elapsed_s: float = 0.0

    @property
    def ok(self) -> bool:
        """True when the callable completed in time without raising."""
        return self.reason is None


# ---------------------------------------------------------------------
# The bounded pool
# ---------------------------------------------------------------------


class LoopOffloadPool:
    """A dedicated, BOUNDED worker pool with a BOUNDED submission queue.

    * ``workers`` dedicated threads (``blueprint-offload-<i>``) pull work
      from a ``queue.Queue(maxsize=queue_max)``.
    * ``submit`` is **non-blocking**: a full queue raises
      :class:`LoopOffloadQueueFull` immediately — the queue is never
      grown and the caller never parks waiting for a slot.
    * ``shutdown`` drains the queue (failing every pending item so no
      awaiter hangs), signals the workers and joins them under a bounded
      drain window. Worker threads are daemons, so a stuck worker can
      never keep the interpreter alive.
    """

    def __init__(
        self,
        workers: int | None = None,
        queue_max: int | None = None,
        thread_name_prefix: str = THREAD_NAME_PREFIX,
    ) -> None:
        self._workers = (
            _env_int(ENV_MAX_WORKERS, DEFAULT_MAX_WORKERS)
            if workers is None
            else max(1, int(workers))
        )
        self._queue_max = (
            _env_int(ENV_QUEUE_MAX, DEFAULT_QUEUE_MAX)
            if queue_max is None
            else max(1, int(queue_max))
        )
        self._prefix = thread_name_prefix
        self._queue: queue.Queue = queue.Queue(maxsize=self._queue_max)
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._closed = False
        self._counters: dict[str, int] = {
            "submitted": 0,
            "completed": 0,
            "closed_rejected": 0,
            **{reason: 0 for reason in REASONS},
        }
        for index in range(self._workers):
            thread = threading.Thread(
                target=self._worker_loop,
                name=f"{self._prefix}-{index}",
                daemon=True,
            )
            thread.start()
            self._threads.append(thread)

    # -- introspection ------------------------------------------------

    @property
    def workers(self) -> int:
        """The dedicated worker-thread cap."""
        return self._workers

    @property
    def queue_max(self) -> int:
        """The bounded submission-queue cap."""
        return self._queue_max

    @property
    def closed(self) -> bool:
        """True once :meth:`shutdown` has run."""
        return self._closed

    def queue_size(self) -> int:
        """Current number of PENDING items in the bounded queue."""
        return self._queue.qsize()

    def alive_thread_count(self) -> int:
        """Number of worker threads that are still alive."""
        return sum(1 for thread in self._threads if thread.is_alive())

    def snapshot(self) -> dict[str, int]:
        """A copy of the counters (never the live dict)."""
        with self._lock:
            return dict(self._counters)

    def bump(self, counter: str, amount: int = 1) -> None:
        """Increment one counter (thread-safe)."""
        with self._lock:
            self._counters[counter] = self._counters.get(counter, 0) + amount

    # -- submission ---------------------------------------------------

    def submit(self, fn: Callable[[], Any]) -> Future:
        """Submit ``fn`` for off-loop execution. NON-BLOCKING.

        Returns:
            A :class:`concurrent.futures.Future` resolved by the worker.

        Raises:
            LoopOffloadQueueFull: the bounded queue had no room.
            LoopOffloadClosed: the pool was shut down.
        """
        future: Future = Future()
        with self._lock:
            if self._closed:
                self._counters["closed_rejected"] = (
                    self._counters.get("closed_rejected", 0) + 1
                )
                raise LoopOffloadClosed(
                    "blueprint offload pool is closed"
                )
            try:
                self._queue.put_nowait((fn, future))
            except queue.Full:
                self._counters[REASON_QUEUE_FULL] = (
                    self._counters.get(REASON_QUEUE_FULL, 0) + 1
                )
                raise LoopOffloadQueueFull(
                    "blueprint offload queue is full "
                    f"(cap={self._queue_max})"
                )
            self._counters["submitted"] = self._counters.get("submitted", 0) + 1
        return future

    # -- worker -------------------------------------------------------

    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:  # shutdown sentinel
                    return
                fn, future = item
                if not future.set_running_or_notify_cancel():
                    # Cancelled before it started — drop it.
                    continue
                try:
                    result = fn()
                except BaseException as exc:  # noqa: BLE001 - contained here
                    try:
                        future.set_exception(exc)
                    except Exception:  # noqa: BLE001 - already resolved
                        pass
                else:
                    try:
                        future.set_result(result)
                    except Exception:  # noqa: BLE001 - already resolved
                        pass
            finally:
                self._queue.task_done()

    # -- shutdown -----------------------------------------------------

    def shutdown(self, timeout_s: float | None = None) -> None:
        """Drain, signal and join the workers. Safe to call twice.

        Pending items are failed with :class:`LoopOffloadClosed` so
        no awaiter hangs on a job that will never run.
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True

        # 1. Drain the pending queue — fail every item.
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                if item is not None:
                    _fn, future = item
                    if not future.done():
                        try:
                            future.set_exception(
                                LoopOffloadClosed(
                                    "blueprint offload pool shut down "
                                    "before the job ran"
                                )
                            )
                        except Exception:  # noqa: BLE001 - already resolved
                            pass
            finally:
                self._queue.task_done()

        # 2. Signal the workers (one sentinel each).
        for _ in self._threads:
            try:
                self._queue.put_nowait(None)
            except queue.Full:  # pragma: no cover - drained above
                break

        # 3. Join under a bounded drain window.
        if timeout_s is None:
            timeout_s = _env_float(
                ENV_SHUTDOWN_JOIN_S, DEFAULT_SHUTDOWN_JOIN_S
            )
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        for thread in self._threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)


# ---------------------------------------------------------------------
# The process-wide pool
# ---------------------------------------------------------------------

_pool_lock = threading.Lock()
_pool: LoopOffloadPool | None = None


def get_pool() -> LoopOffloadPool:
    """Return the process-wide pool, creating it on first use.

    The pool's caps come from the environment at CREATION time, so a
    test may shut the pool down, set the env keys and get a differently
    shaped pool on the next call.
    """
    global _pool
    with _pool_lock:
        if _pool is None or _pool.closed:
            _pool = LoopOffloadPool()
            logger.info(
                "loop_offload_pool_created: workers=%s queue_max=%s",
                _pool.workers,
                _pool.queue_max,
            )
        return _pool


def shutdown_pool(timeout_s: float | None = None) -> None:
    """Shut the process-wide pool down (idempotent, never raises)."""
    global _pool
    with _pool_lock:
        pool = _pool
        _pool = None
    if pool is not None:
        try:
            pool.shutdown(timeout_s=timeout_s)
        except Exception:  # noqa: BLE001 - shutdown must never raise
            logger.warning("loop_offload_shutdown_failed", exc_info=True)


atexit.register(shutdown_pool)


def offload_enabled() -> bool:
    """True when the off-loop seam is armed (kill switch)."""
    return _env_flag(ENV_ENABLED, DEFAULT_ENABLED)


def counters() -> dict[str, int]:
    """The process-wide counter snapshot (named reasons + totals)."""
    try:
        return get_pool().snapshot()
    except Exception:  # noqa: BLE001 - counters must never raise
        return {}


def default_timeout_s() -> float:
    """The named timeout in seconds (read from the env on every call)."""
    return _env_float(ENV_TIMEOUT_S, DEFAULT_TIMEOUT_S)


def _consume_future(future: "asyncio.Future") -> None:
    """Retrieve a late exception so asyncio never logs it as unretrieved."""
    try:
        if not future.cancelled():
            future.exception()
    except Exception:  # noqa: BLE001 - best effort
        pass


async def offload_call(
    fn: Callable[[], Any],
    *,
    timeout_s: float | None = None,
    pool: LoopOffloadPool | None = None,
) -> OffloadOutcome:
    """Run ``fn`` off the event loop under the named failure semantics.

    Args:
        fn: A zero-argument callable. It MUST NOT touch the event loop
            (no awaits, no loop-affine resources).
        timeout_s: Override for the named timeout (default: the
            ``LOOP_OFFLOAD_TIMEOUT_S`` value, default 2.0 s).
        pool: Override for the pool (tests).

    Returns:
        :class:`OffloadOutcome` — ``reason is None`` on success,
        otherwise one of the three named reasons. The callable's
        exception is NEVER re-raised.
    """
    active = pool if pool is not None else get_pool()
    timeout = default_timeout_s() if timeout_s is None else float(timeout_s)
    started = time.perf_counter()

    try:
        future = active.submit(fn)
    except LoopOffloadQueueFull as exc:
        logger.warning("loop_offload_queue_full: %s", exc)
        return OffloadOutcome(
            reason=REASON_QUEUE_FULL,
            detail=str(exc),
            elapsed_s=time.perf_counter() - started,
        )
    except LoopOffloadClosed as exc:
        active.bump(REASON_FAILED)
        logger.warning("loop_offload_failed: %s", exc)
        return OffloadOutcome(
            reason=REASON_FAILED,
            detail=str(exc),
            elapsed_s=time.perf_counter() - started,
        )

    loop = asyncio.get_running_loop()
    wrapped = asyncio.wrap_future(future, loop=loop)
    try:
        done, _pending = await asyncio.wait({wrapped}, timeout=timeout)
    except asyncio.CancelledError:
        # The CALLER was cancelled — never swallow a cancellation.
        wrapped.add_done_callback(_consume_future)
        raise

    if not done:
        # SLOW — the loop must NOT wait longer. The worker finishes in
        # the background; its result is discarded.
        wrapped.add_done_callback(_consume_future)
        active.bump(REASON_SLOW)
        elapsed = time.perf_counter() - started
        logger.warning(
            "loop_offload_slow: timeout_s=%.3f elapsed_s=%.3f",
            timeout,
            elapsed,
        )
        return OffloadOutcome(
            reason=REASON_SLOW,
            detail=f"no answer within {timeout:.3f}s",
            elapsed_s=elapsed,
        )

    try:
        value = wrapped.result()
    except asyncio.CancelledError as exc:
        # The JOB was cancelled (the CALLER's cancellation surfaces
        # through ``asyncio.wait`` above and is re-raised there).
        active.bump(REASON_FAILED)
        elapsed = time.perf_counter() - started
        logger.warning("loop_offload_failed: CancelledError: %s", exc)
        return OffloadOutcome(
            reason=REASON_FAILED,
            detail=f"CancelledError: {exc}",
            elapsed_s=elapsed,
        )
    except BaseException as exc:  # noqa: BLE001 - never escapes the seam
        # A worker that raises KeyboardInterrupt / SystemExit must NOT
        # escape into the event loop (it would crash-loop the daemon).
        active.bump(REASON_FAILED)
        elapsed = time.perf_counter() - started
        logger.warning(
            "loop_offload_failed: %s: %s", type(exc).__name__, exc
        )
        return OffloadOutcome(
            reason=REASON_FAILED,
            detail=f"{type(exc).__name__}: {exc}",
            elapsed_s=elapsed,
        )

    active.bump("completed")
    return OffloadOutcome(
        value=value,
        elapsed_s=time.perf_counter() - started,
    )


# ---------------------------------------------------------------------
# The bounded, generic result cache
# ---------------------------------------------------------------------


class _ResultCache:
    """LRU-bounded, TTL-fresh result cache (thread-safe)."""

    def __init__(self, max_entries: int, ttl_s: float) -> None:
        self._max = max(1, int(max_entries))
        self._ttl = max(0.0, float(ttl_s))
        self._data: "OrderedDict[Any, tuple[float, Any]]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any:
        if self._ttl <= 0:
            return None
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            created, value = item
            if (time.monotonic() - created) > self._ttl:
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return value

    def put(self, key: Any, value: Any) -> None:
        if self._ttl <= 0:
            return
        with self._lock:
            self._data[key] = (time.monotonic(), value)
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


_cache_lock = threading.Lock()
_cache: _ResultCache | None = None


def get_cache() -> _ResultCache:
    """Return the process-wide result cache, creating it on first use."""
    global _cache
    with _cache_lock:
        if _cache is None:
            _cache = _ResultCache(
                _env_int(ENV_CACHE_MAX_ENTRIES, DEFAULT_CACHE_MAX_ENTRIES),
                _env_float(ENV_CACHE_TTL_S, DEFAULT_CACHE_TTL_S),
            )
        return _cache


def reset_cache() -> None:
    """Drop the result cache (the next use re-reads the env keys).

    Used by the tests and by the kill switch; the cache is in-process
    only, so dropping it loses nothing that cannot be recomputed.
    """
    global _cache
    with _cache_lock:
        _cache = None


def cache_store(key: Any, payload: Any) -> None:
    """Remember a result under a caller-owned key.

    The KEY is the caller's business (the blueprint matcher uses
    ``(project_id, query, corpus_signature)`` so a stale corpus can
    never be served). This module only guarantees that the store is
    bounded (LRU cap) and fresh (TTL).
    """
    get_cache().put(key, payload)


def cache_lookup(key: Any) -> Any | None:
    """Return a FRESH cached payload for ``key``, else ``None``."""
    return get_cache().get(key)


__all__ = [
    "LoopOffloadClosed",
    "LoopOffloadError",
    "LoopOffloadPool",
    "LoopOffloadQueueFull",
    "ENV_CACHE_MAX_ENTRIES",
    "ENV_CACHE_TTL_S",
    "ENV_ENABLED",
    "ENV_MAX_WORKERS",
    "ENV_QUEUE_MAX",
    "ENV_SHUTDOWN_JOIN_S",
    "ENV_TIMEOUT_S",
    "OffloadOutcome",
    "REASONS",
    "REASON_FAILED",
    "REASON_QUEUE_FULL",
    "REASON_SLOW",
    "cache_lookup",
    "cache_store",
    "counters",
    "default_timeout_s",
    "get_cache",
    "get_pool",
    "offload_call",
    "offload_enabled",
    "reset_cache",
    "shutdown_pool",
]
