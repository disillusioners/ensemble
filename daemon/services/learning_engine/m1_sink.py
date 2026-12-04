"""The M1 token-ledger SINK + DRAINER (learning-engine Phase 3, T3.2).

ONE helper (:func:`record_llm_usage`) is called at the ELEVEN LLM
emission sites (D3.2 / ``phase3-plan.md`` §3.1). It reads the token
usage off the response (the DUAL reader: ``usage_metadata`` OR the raw
``.usage``), builds one M1 row and hands it to a BOUNDED
``queue.Queue(maxsize=N)`` with ``put_nowait``. A dedicated DRAINER
THREAD writes the buffered rows to ``llm_token_ledger`` in
micro-batches, OFF the hot path.

**THE HELPER NEVER RAISES, NEVER BLOCKS, NEVER AWAITS.** It is armed
by a per-boot boolean: disarmed ⇒ one branch and return ⇒ **v1 ships
with ZERO new live write paths** (the engine is dormant; P5 wires the
arming getter at boot).

**THE DISCLOSED BOUND (D3.3).** The measurement can lose rows; the
bound is DISCLOSED, not eliminated:

* the queue holds at most ``QUEUE_MAX_SIZE`` rows; a full queue DROPS
  the incoming row and counts it under ``buffer_full``;
* a dead (or stuck) drainer loses at most ``QUEUE_MAX_SIZE`` buffered
  rows PLUS one in-flight micro-batch (``FLUSH_MAX_ROWS``) — those
  rows are counted under ``drainer_dead``;
* a failing write loses its batch after ONE bounded re-enqueue — the
  rows are counted under ``db_error``.

⇒ **THE WORST-CASE LOSS IS ``QUEUE_MAX_SIZE + FLUSH_MAX_ROWS`` ROWS
PER BOOT** (10 000 + 500 with the shipped constants), and every lost
row is COUNTED. Buffered rows are LOST-BY-DESIGN at shutdown (the
buffer is in memory — there is no WAL) and are counted too.

**THE CLOSED DROP-LABEL SET (D3.3)** is ``{buffer_full, db_error,
drainer_dead}``. THREE counters sit OUTSIDE that set because the plan's
closed set has no label for them (the phase-3 report's GAP 1, and the
B1 ruling of 2026-12-04): ``sink_error`` (a usage-read / row-build
failure inside the helper — never propagated, always counted),
``unknown_site`` (a ``site`` outside the closed vocabulary — the row
is dropped and counted) and ``late_arrival`` (a call that reaches the
sink AFTER ``stop()`` has made the stop sticky — dropped BEFORE a row
is built, so ``rows_enqueued`` never sees it). All three count CALLS,
never ROWS. They are NEVER mapped onto the three policy labels, and
``drop_total()`` sums the policy set ONLY — a CALL folded into the ROW
loss sum would let it mask a genuinely lost row.

**THE LOGS CARRY COUNTS AND DROP LABELS ONLY** — never a row
payload, never a response, never a model name (D3.3; the house leak
precedents are explicit).

**THE REPOSITORY IS INJECTED** (``configure_repository(factory)``) —
this package NEVER acquires an engine and NEVER reads an ambient
``POSTGRES_*`` variable. The drainer is the repository's ONLY caller.
"""

from __future__ import annotations

import itertools
import logging
import queue
import threading
import time
from typing import Any, Callable, Optional

from .m1_schema import (
    DROP_LABELS,
    LATE_ARRIVAL_LABEL,
    SINK_ERROR_LABEL,
    SITE_LABELS,
    UNKNOWN_SITE_LABEL,
    build_row,
)

logger = logging.getLogger(__name__)

__all__ = [
    "SITE_LABELS",
    "DROP_LABELS",
    "ARMING_ENV_KEY",
    "QUEUE_MAX_SIZE",
    "FLUSH_INTERVAL_S",
    "FLUSH_MAX_ROWS",
    "JOIN_TIMEOUT_S",
    "record_llm_usage",
    "arm",
    "resolve_arming",
    "configure_repository",
    "counters",
    "drop_total",
    "stop",
]


#: The bounded queue size (the ``N`` of D3.3).
QUEUE_MAX_SIZE = 10_000

#: The micro-batch window — the earlier of ``FLUSH_INTERVAL_S`` since
#: the first buffered row …
FLUSH_INTERVAL_S = 5.0

#: … or ``FLUSH_MAX_ROWS`` rows.
FLUSH_MAX_ROWS = 500

#: The bounded join at shutdown (the house precedent:
#: ``daemon/api.py:5076`` — ``thread.join(timeout=5.0)``).
JOIN_TIMEOUT_S = 5.0

#: The bounded QUIESCE wait before the final flush: the drainer must
#: stop competing for the buffered rows before the final flush takes
#: them, otherwise the flush and the drainer would race for the same
#: rows. The drainer notices the stop request within
#: ``POLL_INTERVAL_S`` (it checks the flag between queue reads), so
#: this bound is generous. It is drawn FROM the 5 s join budget, so
#: the drainer's shutdown budget is 5 s IN TOTAL.
QUIESCE_TIMEOUT_S = 1.0

#: The drainer's poll interval while the queue is empty.
POLL_INTERVAL_S = 0.05

#: The arming kill-switch key — P5's D5.16 key. The sink is ARMED iff
#: this variable is TRUTHY **and** the engine is enabled.
ARMING_ENV_KEY = "ENSEMBLE_LEARNING_ENGINE_ENABLED"

#: The truthy spellings. These MIRROR ``_ON_VALUES`` in
#: ``daemon/services/engine/killswitch.py``; they are NOT imported
#: because this package must not import the engine package at module
#: import time. An ABSENT or unrecognised value is UNREADABLE and
#: resolves to DISARMED (the fail-closed polarity this arming gate
#: needs — the house's ``daemon/_env_flag.py`` default policy is
#: "ON unless disabled", the WRONG polarity for a kill switch that
#: must default off).
TRUTHY_ENV_VALUES = frozenset({"1", "true", "yes", "on"})


# ── module state ──────────────────────────────────────────────────────
# The sink is a PROCESS-LOCAL singleton. All of it is created lazily
# (import-time side-effect free) and reset by ``_reset_state`` (the
# test-support seam).

_armed = False
_queue: Optional[queue.Queue] = None
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_repository_factory: Optional[Callable[[], Any]] = None
_repository: Any = None
_counters: dict[str, int] = {}
_counters_lock = threading.Lock()
_state_lock = threading.Lock()
_ordinal = itertools.count(1)
_inflight = 0
_stopped = False
_inflight_batch_id = 0
_dead_counted_batch_id = -1
_dead_counted_amount = 0


def _count(label: str, amount: int = 1) -> None:
    """Bump a counter (thread-safe)."""
    if amount <= 0:
        return
    with _counters_lock:
        _counters[label] = _counters.get(label, 0) + amount


def counters() -> dict[str, int]:
    """A snapshot of the sink's counters (the drop counts + the tallies)."""
    with _counters_lock:
        return dict(_counters)


def drop_total() -> int:
    """The sum of the counters whose label is in ``DROP_LABELS`` only.

    The plan's CLOSED POLICY set is ``{buffer_full, db_error,
    drainer_dead}``. The THREE DECLARED EXTRAS (``sink_error`` /
    ``unknown_site`` / ``late_arrival``) are DELIBERATELY EXCLUDED:
    they count CALLS that never became an enqueued row, so folding
    them into the loss accounting would let a spurious extra-label
    count MASK the loss of a genuinely enqueued row.
    """
    with _counters_lock:
        return sum(_counters.get(label, 0) for label in DROP_LABELS)


def _adjust(label: str, delta: int) -> None:
    """Adjust a counter by a (possibly negative) delta (thread-safe)."""
    with _counters_lock:
        _counters[label] = _counters.get(label, 0) + delta
        if _counters[label] <= 0:
            _counters.pop(label, None)


def _reset_state() -> None:
    """Reset the process-local sink state (TEST-SUPPORT seam).

    Stops a live drainer, drops the queue, clears the counters and
    re-arms nothing. Production code never calls this.
    """
    global _armed, _queue, _thread, _repository_factory, _repository
    global _ordinal, _inflight, _stop_event, _stopped
    global _inflight_batch_id, _dead_counted_batch_id, _dead_counted_amount
    _stop_event.set()
    thread = _thread
    if thread is not None and thread.is_alive():
        thread.join(timeout=JOIN_TIMEOUT_S)
    with _state_lock:
        _stop_event = threading.Event()
        _armed = False
        _queue = None
        _thread = None
        _repository_factory = None
        _repository = None
        _ordinal = itertools.count(1)
        _inflight = 0
        _stopped = False
        _inflight_batch_id = 0
        _dead_counted_batch_id = -1
        _dead_counted_amount = 0
        with _counters_lock:
            _counters.clear()


# ── arming ────────────────────────────────────────────────────────────


def resolve_arming(
    environ: Any,
    engine_enabled_getter: Optional[Callable[[], bool]] = None,
) -> bool:
    """Resolve the per-boot arming boolean (D3.3).

    ARMED iff BOTH: ``ENSEMBLE_LEARNING_ENGINE_ENABLED`` is TRUTHY in
    ``environ`` AND ``engine_enabled_getter()`` is truthy.

    * An ABSENT / unrecognised / falsy env value ⇒ DISARMED.
    * A ``None`` getter ⇒ DISARMED (v1 ships with ZERO live write
      paths; P5 wires the getter at boot).
    * A getter that RAISES ⇒ DISARMED (fail-closed).

    The read is PURE over the injected ``environ`` — the sink never
    touches ``os.environ`` itself, so a test never has to mutate the
    ambient environment.
    """
    raw = None
    if environ is not None:
        try:
            raw = environ.get(ARMING_ENV_KEY)
        except Exception:  # noqa: BLE001 — a hostile mapping is UNREADABLE
            raw = None
    if raw is None:
        return False
    if str(raw).strip().lower() not in TRUTHY_ENV_VALUES:
        return False
    if engine_enabled_getter is None:
        return False
    try:
        return bool(engine_enabled_getter())
    except Exception:  # noqa: BLE001 — fail-closed
        return False


def arm(enabled: bool) -> None:
    """Arm or disarm the sink (per-boot, evaluated ONCE per process).

    Disarming takes effect immediately: the helper's one branch returns
    before any work is done. Arming does NOT start the drainer thread
    — the thread starts on the first enqueue (and is lazily resurrected
    if it dies).
    """
    global _armed
    _armed = bool(enabled)


def configure_repository(factory: Optional[Callable[[], Any]]) -> None:
    """Inject the repository factory the drainer writes through.

    The factory returns an object with
    ``insert_batch(rows: list[dict]) -> int`` (the
    ``M1Repository`` surface). It is called ONCE, lazily, by the
    drainer. This package NEVER acquires an engine itself.
    """
    global _repository_factory, _repository
    with _state_lock:
        _repository_factory = factory
        _repository = None


def _get_repository() -> Any:
    """Return the injected repository (constructing it once)."""
    global _repository
    repo = _repository
    if repo is not None:
        return repo
    factory = _repository_factory
    if factory is None:
        raise RuntimeError("M1 repository factory is not configured")
    repo = factory()
    _repository = repo
    return repo


# ── the drainer ───────────────────────────────────────────────────────


def _ensure_queue() -> queue.Queue:
    """Return the bounded queue (created once)."""
    global _queue
    q = _queue
    if q is None:
        with _state_lock:
            q = _queue
            if q is None:
                q = queue.Queue(maxsize=QUEUE_MAX_SIZE)
                _queue = q
    return q


def _ensure_drainer() -> None:
    """Start the drainer thread if it is not running (lazy resurrection).

    A drainer that died is resurrected on the next enqueue. The rows
    it was holding when it died are counted under ``drainer_dead``
    (they are lost — the in-memory buffer has no WAL).

    STOP IS STICKY (Window 4): once ``stop()`` has run, a dead drainer
    is NEVER resurrected — a late arrival is counted (under
    ``late_arrival``, a CALL extra) by ``record_llm_usage`` instead,
    so the join in ``stop()`` cannot be stalled by a fresh unstoppable
    daemon thread.

    The thread captures the CURRENT stop event (not the module global
    read at call time): a replaced global would leave an orphaned
    drainer spinning on its old queue forever.
    """
    global _thread, _inflight
    global _dead_counted_batch_id, _dead_counted_amount
    if _stopped:
        return
    thread = _thread
    if thread is not None and thread.is_alive():
        return
    with _state_lock:
        if _stopped:
            return
        thread = _thread
        if thread is not None and thread.is_alive():
            return
        lost = _inflight
        bid = _inflight_batch_id
        if lost and _dead_counted_batch_id != bid:
            _count("drainer_dead", lost)
            _dead_counted_batch_id = bid
            _dead_counted_amount = lost
        _inflight = 0
        stop_event = _stop_event
        stop_event.clear()
        thread = threading.Thread(
            target=_drain_loop,
            args=(stop_event,),
            name="m1-token-drainer",
            daemon=True,
        )
        _thread = thread
        thread.start()


def _collect_batch(
    q: queue.Queue, stop_event: threading.Event
) -> list[tuple[dict, int]]:
    """Collect one micro-batch: the earlier of 5 s or 500 rows.

    Each queue item is ``(row, retries)`` — ``retries`` counts how
    many times the row has already been re-enqueued after a write
    failure (the ONE bounded re-enqueue, then drop-count).

    A stop request means the drainer takes NO further rows: the rows
    still buffered belong to the FINAL FLUSH (which runs after the
    drainer has been quiesced), so the two never compete for them.
    """
    if stop_event.is_set():
        return []
    try:
        first = q.get(timeout=POLL_INTERVAL_S)
    except queue.Empty:
        return []
    batch = [first]
    deadline = time.monotonic() + FLUSH_INTERVAL_S
    while len(batch) < FLUSH_MAX_ROWS:
        if stop_event.is_set():
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            item = q.get(timeout=min(remaining, POLL_INTERVAL_S))
        except queue.Empty:
            if time.monotonic() >= deadline:
                break
            continue
        batch.append(item)
    # Window 3: account for the batch the moment it is collected, so no
    # batch is ever both out-of-queue and uncounted.
    global _inflight, _inflight_batch_id
    if batch:
        _inflight_batch_id += 1
        _inflight = len(batch)
    return batch


def _write_batch(batch: list[tuple[dict, int]], q: Optional[queue.Queue] = None) -> None:
    """Write one micro-batch through the injected repository.

    A write failure gets ONE bounded re-enqueue per row; a row that
    fails a SECOND time is dropped and counted under ``db_error``.
    """
    global _inflight
    global _dead_counted_batch_id, _dead_counted_amount
    rows = [row for row, _ in batch]
    bid = _inflight_batch_id
    try:
        repo = _get_repository()
        repo.insert_batch(rows)
    except Exception as exc:  # noqa: BLE001 — the drop-and-count catcher
        _inflight = 0
        requeued, dropped = _requeue_or_drop(batch, q)
        logger.warning(
            "[M1] flush failed: requeued=%d dropped=%d (db_error) error=%s",
            requeued,
            dropped,
            type(exc).__name__,
        )
        return
    # Late success after a drainer_dead count (Window 4 idempotency):
    # undo the dead count so the same batch is not double-counted.
    if _dead_counted_batch_id == bid:
        _adjust("drainer_dead", -_dead_counted_amount)
        _dead_counted_batch_id = -1
        _dead_counted_amount = 0
    _inflight = 0
    _count("rows_written", len(rows))


def _requeue_or_drop(batch: list[tuple[dict, int]], q: Optional[queue.Queue] = None) -> tuple[int, int]:
    """Re-enqueue a failed batch ONCE; drop (and count) the rest.

    Returns ``(requeued, dropped)`` so the caller can log them separately.
    ``q`` is the loop's CAPTURED queue (W6) — never the replaceable
    module global read at call time.
    """
    if q is None:
        q = _queue
    dropped = 0
    requeued = 0
    for row, retries in batch:
        if retries >= 1:
            # Second consecutive failure for this row ⇒ DROP-AND-COUNT.
            dropped += 1
            continue
        if q is None:
            dropped += 1
            continue
        try:
            q.put_nowait((row, retries + 1))
            requeued += 1
        except queue.Full:
            # The buffer is full: the remainder is dropped and counted.
            dropped += 1
    if dropped:
        _count("db_error", dropped)
    return requeued, dropped


def _drain_loop(stop_event: threading.Event) -> None:
    """The drainer thread body: collect → write, until stopped.

    The stop event is the one captured when the thread was created —
    a replaced module global would leave this thread spinning on its
    old queue forever.
    """
    q = _ensure_queue()
    while not stop_event.is_set():
        batch = _collect_batch(q, stop_event)
        if not batch:
            continue
        _write_batch(batch, q)


# ── the hot-path helper ───────────────────────────────────────────────


def record_llm_usage(
    response: Any,
    *,
    instance_id: Optional[str],
    site: str,
    attempt: int = 1,
) -> None:
    """Record one LLM call's token usage (the ONE sink helper).

    NEVER raises, NEVER blocks, NEVER awaits. Disarmed ⇒ one branch and
    return (zero work: no row is built, no attribute of ``response`` is
    read, nothing is queued).

    Armed ⇒ the row is built through the DUAL reader and handed to the
    bounded queue with ``put_nowait``. A full queue ⇒ the row is
    dropped and counted under ``buffer_full``. A ``site`` outside the
    closed vocabulary ⇒ the row is dropped and counted under
    ``unknown_site``. A failure while reading the usage or building the
    row ⇒ the call is dropped and counted under ``sink_error`` — never
    propagated into the model call. A call that arrives after ``stop()``
    has made the stop sticky ⇒ the call is dropped and counted under
    ``late_arrival`` (a CALL extra — never a policy label, never a row)
    and the drainer is never resurrected.
    """
    if _stopped:
        # Window 4 (B1, ruled 2026-12-04): a late arrival is COUNTED
        # under ``late_arrival`` — a CALL extra — instead of
        # resurrecting a drainer. This branch returns BEFORE any row is
        # built, so this is a CALL that never became a ROW: it must
        # never be counted under ``drainer_dead`` (a POLICY label that
        # counts the ROWS a dead drainer was holding) or ``drop_total()``
        # would sum a call as a lost row and mask a genuine loss.
        _count(LATE_ARRIVAL_LABEL)
        return
    if not _armed:
        return
    try:
        if site not in SITE_LABELS:
            _count(UNKNOWN_SITE_LABEL)
            return
        row = build_row(
            response,
            instance_id=instance_id,
            site=site,
            call_ordinal=next(_ordinal),
            attempt=attempt,
        )
        q = _ensure_queue()
        _ensure_drainer()
        q.put_nowait((row, 0))
    except queue.Full:
        _count("buffer_full")
    except Exception:  # noqa: BLE001 — never propagate into the model call
        _count(SINK_ERROR_LABEL)
    else:
        _count("rows_enqueued")


# ── shutdown ──────────────────────────────────────────────────────────


async def stop() -> dict:
    """Shut the sink down: (0) QUIESCE, (1) FINAL FLUSH, (2) BOUNDED
    JOIN, (3) DROP-AND-COUNT.

    IN ORDER (D3.3 B-C):

    0. **QUIESCE** — the drainer is asked to stop (the stop event is
       set) and we wait up to ``QUIESCE_TIMEOUT_S`` for it to finish
       its in-flight write. The quiesce wait is drawn FROM the 5 s
       join budget (``JOIN_TIMEOUT_S``), so the drainer's shutdown
       budget is 5 s IN TOTAL.
    1. **FINAL FLUSH** — the remaining buffered rows are written in
       ONE transaction through ``M1Repository.insert_batch``. A failed
       final flush ⇒ the rows that did not land are counted under
       ``db_error``. NOTE: the final ``insert_batch`` DB call is
       UNBOUNDED — a hung database hangs ``stop()`` forever (and
       ``stop()`` is sync-in-async, so it blocks the event loop). The
       5 s budget above covers quiesce + drain + join only; the final
       flush is NOT capped by it.
    2. **BOUNDED JOIN** — ``thread.join(timeout=remaining)`` (the
       house precedent, ``daemon/api.py:5076``). The remaining budget
       is ``JOIN_TIMEOUT_S`` minus the quiesce wait, so the drainer's
       shutdown budget is 5 s IN TOTAL.
    3. **DROP-AND-COUNT** — whatever did not land is counted: a stuck
       drainer ⇒ ``drainer_dead`` for the rows it holds; rows that
       arrived after the first drain (producer TOCTOU) are re-drained
       and counted under ``drainer_dead``.

    STOP IS STICKY (Window 4): ``_stopped`` is set here and checked by
    ``_ensure_drainer`` / ``record_llm_usage``, so a late arrival is
    counted (under the ``late_arrival`` CALL extra, never a policy
    label) instead of resurrecting a drainer.

    Returns the counter snapshot (the drop counts + the tallies). Safe
    on a never-armed / never-started sink: it returns the counts and
    writes nothing.
    """
    global _armed, _stopped
    global _inflight
    global _dead_counted_batch_id, _dead_counted_amount
    _armed = False
    _stopped = True
    _stop_event.set()
    thread = _thread
    q = _queue
    started = time.monotonic()

    # (0) QUIESCE — let the drainer finish its in-flight write.
    if thread is not None and thread.is_alive():
        thread.join(timeout=QUIESCE_TIMEOUT_S)

    # (1) FINAL FLUSH — take what is left in the queue.
    buffered = _drain_queue(q)
    if buffered:
        rows = [row for row, _ in buffered]
        try:
            repo = _get_repository()
            repo.insert_batch(rows)
        except Exception as exc:  # noqa: BLE001 — the drop-and-count catcher
            _count("db_error", len(rows))
            logger.warning(
                "[M1] final flush failed: db_error rows=%d error=%s",
                len(rows),
                type(exc).__name__,
            )
        else:
            _count("rows_written", len(rows))

    # (2) BOUNDED JOIN.
    if thread is not None:
        remaining = max(0.0, JOIN_TIMEOUT_S - (time.monotonic() - started))
        thread.join(timeout=remaining)
        # (3) DROP-AND-COUNT — Window 2: count _inflight unconditionally
        # whenever the thread exists (not only when it is alive), so a
        # drainer that died holding its batch is counted too.
        lost = _inflight
        bid = _inflight_batch_id
        if lost and _dead_counted_batch_id != bid:
            _count("drainer_dead", lost)
            _dead_counted_batch_id = bid
            _dead_counted_amount = lost
        _inflight = 0
        if thread.is_alive():
            logger.warning(
                "[M1] drainer did not stop within %.1fs: drainer_dead rows=%d",
                JOIN_TIMEOUT_S,
                lost,
            )
    # Window 1: re-drain rows that arrived after the first drain
    # (producer TOCTOU) and count them under drainer_dead. Runs
    # regardless of whether a drainer thread existed.
    leftover = _drain_queue(q)
    if leftover:
        _count("drainer_dead", len(leftover))

    return counters()

def _drain_queue(q: Optional[queue.Queue]) -> list[tuple[dict, int]]:
    """Take everything currently buffered (the final flush's scope)."""
    out: list[tuple[dict, int]] = []
    if q is None:
        return out
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            break
    return out
