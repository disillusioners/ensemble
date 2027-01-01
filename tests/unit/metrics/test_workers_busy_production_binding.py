"""THE BUSY SEAM — production-driven movement, loud failure, ONE derivation.

THE DEFECT THIS FILE PINS
=========================
The production ``Worker`` (``daemon/services/worker_pool.py``) keeps its
task binding on its HEARTBEAT: ``Worker.__init__`` builds
``self._heartbeat = TaskHeartbeat(...)``, and ``TaskHeartbeat`` owns
``_current_task_id``. ``Worker.run`` brackets the claim→complete span
with ``self._heartbeat.set_task(task.id)`` and
``self._heartbeat.set_task(None)``.

TWO READERS LOOK IN THE WRONG PLACE. Both read the binding off the
WORKER itself, with a defaulting ``getattr``:

* ``daemon/services/metrics_query/wiring/w2.py`` :: ``_busy_count(pool)``
  — the gauge ``ensemble_workers_busy`` ("The number of workers
  currently holding a task.");
* ``daemon/tools/instance_read.py`` :: ``_build_capacity_summary(manager)``
  — the ``fleet_capacity_summary`` payload's ``worker_pool.busy``.

The production ``Worker`` has NO ``_current_task_id`` attribute, so both
readers are STRUCTURALLY 0 — forever, in every environment, in every
release — EVEN THOUGH THE BINDING IS LIVE AND CORRECT. The gauge can
never observe a busy worker, so a gate that refuses to fire while the
house is busy can never fire at all.

THE THREE PINS IN THIS FILE
============================
1. MOVEMENT (production-driven) — the busy count must go 0 -> 1 -> 0
   across a REAL task on the REAL ``Worker`` class. The observation is
   RECORDED inside the ``run_task`` collaborator and asserted OUTSIDE
   the worker thread; the same instant also records the LIVE BINDING
   (``worker._heartbeat._current_task_id``), so the RED proves the READ
   is broken, not the binding.
2. LOUD FAILURE — an UNREADABLE binding (a worker-like object with no
   ``_heartbeat``, or a ``_heartbeat`` with no ``_current_task_id``)
   must NOT become a published zero. The truth is UNKNOWN, and unknown
   is not zero. The GAUGE-side pin enforces TWO CONJUNCTS: the
   derivation RAISED, AND no value was published for that lane DURING
   the failure (the gauge's ``set`` call is INSTRUMENTED for the
   duration of the adapter call — a snapshot read afterwards could not
   tell a leftover series from one written during the failure). The
   TOOL-side pin enforces the explicit-unknown payload plus an ERROR
   record.
3. ONE DERIVATION — the two call sites must agree: same pool, same
   moment, same non-zero number.

RECORD, DO NOT RAISE
=====================
The observations are RECORDED inside the ``run_task`` double and the
assertions happen OUTSIDE the worker thread. This is the single most
important correctness property of the file: ``Worker.run`` wraps its
body in ``except Exception``, so an assertion raised inside ``run_task``
would be SWALLOWED by the worker and the test would pass VACUOUSLY.

NO NEW PRODUCTION MODULE IS IMPORTED
=====================================
The canonical derivation is a PRODUCTION concern; these pins drive the
EXISTING call sites (which exist at base) so that a broken seam shows
up as a broken SEAM, not as an ImportError.

Fence discipline: in-process only — no daemon boot, no DB, no network.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import pytest

from daemon import checkpoint_metrics as cm
from daemon.services.metrics_query.wiring import sources as wiring_sources
from daemon.services.metrics_query.wiring import w2
from daemon.services.metrics_query.wiring.w2 import _busy_count
from daemon.services.worker_pool import Worker
from daemon.tools import instance_read

#: The gauge the busy derivation feeds.
GAUGE_NAME = "ensemble_workers_busy"

#: How long the worker thread gets to finish its single scripted task.
JOIN_TIMEOUT_SECONDS = 15.0

#: The task id the scripted task carries.
TASK_ID = 4242


# ── the collaborator doubles ───────────────────────────────────────────────
# NAMING: none of these carries a "worker" token next to a stand-in
# marker, so the tree-wide parity pin
# (test_worker_fake_attribute_parity.py) does not discover them as
# Worker stand-ins. The names are load-bearing, not decorative.
class _TaskRepoDouble:
    """The task-repository surface the worker and its heartbeat touch."""

    def __init__(self) -> None:
        self.heartbeats: list[int] = []

    def update_heartbeat(self, task_id: int) -> bool:
        """The eager first beat (TaskHeartbeat._beat_now)."""
        self.heartbeats.append(task_id)
        return True

    def has_pending_tasks_blocked_by_busy_instance(self) -> bool:
        """The per-instance guard probe — no blocked tasks in this script."""
        return False

    def fail_task(self, task_id: int, error: str) -> None:
        """The failure lane — never reached in the happy path."""
        return None


class _ClaimedTask:
    """The claimed-task shape the worker reads."""

    def __init__(self, task_id: int = TASK_ID) -> None:
        self.id = task_id
        # NOT "process_message" — that value would enter the post-claim
        # JobItem-activation path, which is not what this file tests.
        self.task_type = "unit_test_task"
        # A string of length >= 8: the worker's debug log slices
        # ``task.instance_id[:8]``.
        self.instance_id = "instance-0123456789"
        self.work_id = None


class _PoolDouble:
    """The pool surface the worker drives (and both readers walk)."""

    def __init__(self) -> None:
        # Both readers walk ``pool._workers``.
        self._workers: list[Any] = []
        self.stats: dict[str, int] = {}
        self.wait_calls = 0

    def incr_stat(self, key: str, delta: int = 1) -> None:
        self.stats[key] = self.stats.get(key, 0) + delta

    def wait_for_work(
        self,
        timeout: float = 3.0,
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Deterministic stop: the worker hands us ITS OWN stop event.

        Setting it ends the claim loop after the one scripted task, so
        the test never sleeps-and-hopes for the thread to wind down.
        """
        self.wait_calls += 1
        if stop_event is not None:
            stop_event.set()
        return False

    def get_stats(self) -> dict[str, Any]:
        """The pool stats both readers use for the pool SIZE."""
        return {
            "num_workers": len(self._workers),
            "wakeup_efficiency": 1.0,
            "notifications_sent": 0,
            "empty_claim_attempts": 0,
            "workers_woken_by_timeout": 0,
            "claims_skipped_due_to_busy_instance": 0,
        }


class _Observation:
    """What the readers saw, before / during / after the one task."""

    def __init__(self) -> None:
        self.busy_before: int | None = None
        self.busy_during: int | None = None
        self.busy_after: int | None = None
        self.binding_during: Any = "<not observed>"
        self.capacity_during: Any = "<not observed>"
        self.errors: list[str] = []
        self.worker_finished = False
        self.claimed = 0
        self.completed = 0
        self.failed = 0


class _RecordingTaskProcessor:
    """The processor surface the worker calls — it RECORDS, never raises."""

    def __init__(self, task: _ClaimedTask, observation: _Observation) -> None:
        # The Worker constructor reads ``self._task_processor._task_repo``
        # for its TaskHeartbeat.
        self._task_repo = _TaskRepoDouble()
        self._task = task
        self._claims = 0
        self.observation = observation
        # Installed by the harness once the objects exist (the pool needs
        # the worker, the worker needs the processor — the cycle is broken
        # with late assignment instead of a constructor cycle).
        self.pool: Any = None
        self.manager: Any = None
        self.worker: Any = None

    def claim_task(self, worker_id: str, lane: str = "default") -> _ClaimedTask | None:
        """One task on the FIRST claim, nothing afterwards."""
        self._claims += 1
        return self._task if self._claims == 1 else None

    def run_task(self, task: Any, cancellation_token: Any = None) -> None:
        """Observe BOTH readers and the live binding, in flight.

        RECORD, DO NOT RAISE — see the module docstring. An exception
        raised here is swallowed by ``Worker.run``'s own ``except
        Exception`` handler, which would make every assertion in this
        file VACUOUS.
        """
        observation = self.observation
        try:
            observation.busy_during = _busy_count(self.pool)
        except Exception as exc:  # noqa: BLE001 — recorded, never raised
            observation.errors.append(
                f"the busy derivation raised {type(exc).__name__}: {exc}"
            )
            observation.busy_during = None
        try:
            # THE BINDING ITSELF — the production truth, one level down.
            observation.binding_during = self.worker._heartbeat._current_task_id
        except Exception as exc:  # noqa: BLE001 — recorded, never raised
            observation.errors.append(
                f"the binding read raised {type(exc).__name__}: {exc}"
            )
            observation.binding_during = "<unreadable>"
        try:
            payload = instance_read._build_capacity_summary(self.manager)
            observation.capacity_during = (payload.get("worker_pool") or {}).get("busy")
        except Exception as exc:  # noqa: BLE001 — recorded, never raised
            observation.errors.append(
                f"the capacity read raised {type(exc).__name__}: {exc}"
            )
            observation.capacity_during = "<raised>"


class _UnboundSlot:
    """A worker-like object with NO ``_heartbeat`` at all (unreadable)."""


class _SilentHeartbeat:
    """A heartbeat-like object with NO ``_current_task_id`` (unreadable)."""


class _HeadlessSlot:
    """A worker-like object whose ``_heartbeat`` carries NO binding."""

    def __init__(self) -> None:
        self._heartbeat = _SilentHeartbeat()


class _CensusDouble:
    """The fleet census the capacity builder marginalizes."""

    groups: list[tuple[Any, Any, int]] = []
    total = 0


class _InstanceRepositoryDouble:
    """The repository surface the capacity builder reads the census from."""

    def count_fleet_by_status_and_agent(self, exclude_kb: bool = True) -> _CensusDouble:
        return _CensusDouble()


class _ManagerDouble:
    """The manager shape both call sites read the pool from."""

    def __init__(self, pool: Any) -> None:
        self._worker_pool = pool
        self._chat_worker_pool = None
        self._instance_repository = _InstanceRepositoryDouble()
        self.engine = None


# ── the harness ───────────────────────────────────────────────────────────
def _drive_one_task() -> tuple[_Observation, Worker, _PoolDouble, _ManagerDouble]:
    """Run ONE real task through the REAL production Worker."""
    task = _ClaimedTask()
    observation = _Observation()
    processor = _RecordingTaskProcessor(task, observation)
    pool = _PoolDouble()
    manager = _ManagerDouble(pool)
    worker = Worker("w1", processor, pool)
    processor.pool = pool
    processor.manager = manager
    processor.worker = worker
    pool._workers.append(worker)

    observation.busy_before = _busy_count(pool)

    worker.start()
    worker.join(timeout=JOIN_TIMEOUT_SECONDS)

    observation.worker_finished = not worker.is_alive()
    observation.claimed = worker._tasks_claimed
    observation.completed = worker._tasks_completed
    observation.failed = worker._tasks_failed
    observation.busy_after = _busy_count(pool)
    return observation, worker, pool, manager


@pytest.fixture(autouse=True)
def _clean_registry():
    """A clean metric registry — the publisher state is process-global."""
    cm.reset_for_tests()
    yield
    cm.reset_for_tests()
    wiring_sources.unbind_sources()


# ── PIN 1 — the movement ──────────────────────────────────────────────────
def test_the_busy_count_moves_with_the_production_worker() -> None:
    """0 -> 1 -> 0 across one real task, on the REAL production Worker."""
    # The seam under test is the production class — no fake stands in
    # for it.
    assert Worker.__module__ == "daemon.services.worker_pool", (
        "the movement test must drive the production Worker class, "
        f"not {Worker!r}"
    )

    observation, worker, _pool, _manager = _drive_one_task()

    assert observation.worker_finished, (
        "the worker thread did not finish within "
        f"{JOIN_TIMEOUT_SECONDS}s — the movement never happened"
    )
    # The scripted task really ran (this pins the pin against a vacuous
    # pass: a worker that never claimed, or that failed the task, is a
    # DIFFERENT failure, not a green movement).
    assert observation.claimed == 1, (
        f"the worker claimed {observation.claimed} tasks, expected 1"
    )
    assert observation.completed == 1, (
        f"the worker completed {observation.completed} tasks, expected 1 "
        f"(failed={observation.failed}) — the task never ran to completion"
    )
    assert observation.failed == 0, (
        f"the worker failed {observation.failed} tasks — the happy path "
        "was not taken, so the movement proof is void"
    )
    assert not observation.errors, (
        "a reader raised while the task was in flight:\n"
        + "\n".join(observation.errors)
    )

    # 1) IDLE before the worker starts.
    assert observation.busy_before == 0, (
        "the busy count must start at 0 for an idle worker; got "
        f"{observation.busy_before!r}"
    )

    # 2) THE BINDING IS LIVE — the production truth, one level down.
    #    This is the half of the pair that PROVES the binding works.
    assert observation.binding_during == TASK_ID, (
        "the production binding was NOT live while the task was in "
        f"flight: worker._heartbeat._current_task_id = "
        f"{observation.binding_during!r}, expected {TASK_ID}"
    )

    # 3) THE READ — 1 while the task is in flight.
    assert observation.busy_during == 1, (
        "the busy READ looks in the wrong place: the production binding "
        f"IS live (worker._heartbeat._current_task_id = "
        f"{observation.binding_during!r}) but the busy derivation read "
        f"{observation.busy_during!r}, expected 1. The readers ask the "
        "WORKER for `_current_task_id`, which the production Worker does "
        "not have — the binding lives on worker._heartbeat."
    )

    # 4) IDLE again once the worker cleared the task.
    assert observation.busy_after == 0, (
        "the busy count must return to 0 once the worker cleared the task; "
        f"got {observation.busy_after!r}"
    )


# ── PIN 2 — the loud failure (the metric call site) ───────────────────────
class _GaugeSetSpy:
    """Instruments the busy gauge's ``set`` call for a bounded window.

    The gauge object is a SLOTTED ``cm.Metric`` (no instance ``__dict__``),
    so the spy is installed on the class and filtered by object identity:
    the calls it records ARE the calls the ``ensemble_workers_busy`` object
    itself received. The window is the adapter call and nothing else.
    """

    def __init__(self, gauge: Any, calls: list[tuple[Any, dict[str, Any]]]) -> None:
        self._gauge = gauge
        self._calls = calls
        self._original = type(gauge).set

    def __enter__(self) -> "_GaugeSetSpy":
        gauge = self._gauge
        original = self._original
        calls = self._calls

        def _spy(metric: Any, value: Any, labels: Any = None, **kwargs: Any) -> Any:
            if metric is gauge:
                merged = dict(labels or {})
                merged.update(kwargs)
                calls.append((value, merged))
            return original(metric, value, labels, **kwargs)

        type(gauge).set = _spy  # type: ignore[method-assign]
        return self

    def __exit__(self, *exc: Any) -> bool:
        type(self._gauge).set = self._original  # type: ignore[method-assign]
        return False


def test_the_metric_read_is_loud_when_the_binding_is_unreadable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unreadable binding must NOT become a published ZERO.

    THE CONTRACT — TWO CONJUNCTS, BOTH ENFORCED
    ===========================================
    (i)  the derivation RAISED for the unreadable binding: an UNKNOWN must
         never default to a zero;
    (ii) NO value was published for that lane DURING the failure: the
         adapter's ``set`` call on the busy gauge is INSTRUMENTED for the
         duration of that call, and the instrumented call must NOT have
         happened for the failing lane.

    (ii) is a CONJUNCTION with (i), not an alternative to it. A
    disjunction would be vacuous here: the derivation raises FIRST, so an
    "or"-shaped assertion would never reach the caller-side arm and the
    caller could publish a fabricated zero behind a green gate.

    WHAT (ii) DOES NOT CLAIM
    ========================
    (ii) does NOT claim the lane's series is ABSENT, and it does not
    assert absence: ``daemon/checkpoint_metrics.py::Metric.set`` writes
    into a PERSISTENT per-label ``_series`` map, and the metrics layer has
    NO series-removal primitive anywhere (no ``remove_series`` /
    ``clear_series`` / ``unset``, no ``_series.pop``) — a lane that is not
    ``set`` keeps its last value and the registry exports it untimestamped.
    Absence is therefore NOT achievable in this cut, and inspecting
    ``_series`` / ``published_snapshot`` AFTERWARDS could not tell a
    leftover series from one written during the failure. The honest,
    enforceable claim is the narrower one: NO NEW value was published for
    that lane DURING the failure.
    """
    pool = _PoolDouble()
    # A worker-like object with NO `_heartbeat` at all.
    pool._workers.append(_UnboundSlot())
    manager = _ManagerDouble(pool)
    wiring_sources.bind_sources(wiring_sources.WiringSources(manager=manager))

    gauge = w2.workers_busy
    recorded: list[tuple[Any, dict[str, Any]]] = []

    derivation_raised: Exception | None = None
    busy: int | None = None
    caller_raised: Exception | None = None

    with caplog.at_level(logging.ERROR):
        # (i) THE DERIVATION ITSELF — does it refuse to answer?
        try:
            busy = _busy_count(pool)
        except Exception as exc:  # noqa: BLE001 — the loud shape (i)
            derivation_raised = exc
        # (ii) THE CALLER — instrumented for the duration of the call.
        with _GaugeSetSpy(gauge, recorded):
            try:
                w2.adapt_f11(None)
            except Exception as exc:  # noqa: BLE001 — the loud shape (i)
                caller_raised = exc
    error_records = [r for r in caplog.records if r.levelno >= logging.ERROR]

    # (i) THE DERIVATION RAISED.
    assert derivation_raised is not None, (
        "the derivation did NOT raise for an unreadable binding: it returned "
        f"{busy!r} — a defaulting getattr turned the UNKNOWN into a zero. "
        "That fabricated zero is exactly what this pin exists to kill."
    )

    # (ii) NOTHING WAS PUBLISHED FOR THAT LANE DURING THE FAILURE.
    lane_calls = [
        (value, labels) for value, labels in recorded if labels.get("pool") == "worker"
    ]
    assert not lane_calls, (
        "the caller PUBLISHED a value for the failing lane DURING the "
        f"failure: {lane_calls!r} — the derivation raised (so the truth is "
        f"UNKNOWN) and the adapter still wrote a number for that lane on "
        f"the {GAUGE_NAME} gauge. A fabricated zero that means 'unknown' "
        "is exactly what this pin exists to kill. NOTE: this pin does not "
        "claim the lane's series is absent — the metrics layer has no "
        "series-removal primitive, so a leftover series is indistinguishable "
        "from one written during the failure; what is enforced is that NO "
        "NEW value was published for that lane during the failure."
    )

    # (iii) THE FAILURE WAS LOUD — logged at ERROR, or the exception
    #       escaped the adapter (an uncaught loud failure).
    assert error_records or caller_raised is not None, (
        "the failure was SILENT: the derivation raised, nothing was "
        "published, but no ERROR-level record was logged and the exception "
        "did not escape the adapter — an unknown that nobody is told about."
    )


# ── PIN 2b — the loud failure (the tool call site) ────────────────────────
def test_the_capacity_payload_does_not_fabricate_a_zero(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The capacity payload must NOT carry a fabricated ``busy: 0``."""
    pool = _PoolDouble()
    # A worker-like object whose ``_heartbeat`` carries NO binding.
    pool._workers.append(_HeadlessSlot())
    manager = _ManagerDouble(pool)

    raised: Exception | None = None
    payload: dict[str, Any] | None = None
    with caplog.at_level(logging.ERROR):
        try:
            payload = instance_read._build_capacity_summary(manager)
        except Exception as exc:  # noqa: BLE001 — the loud shape (i)
            raised = exc
    error_records = [r for r in caplog.records if r.levelno >= logging.ERROR]

    if raised is not None:
        # A raise is loud — the caller refused to answer.
        return

    busy = (payload or {}).get("worker_pool", {}).get("busy", "<MISSING>")
    explicit_unknown = busy is None or (
        isinstance(busy, str) and busy.lower() in {"unknown", "unreadable"}
    )
    assert explicit_unknown, (
        "the capacity payload FABRICATED a busy count where the truth is "
        f"unknown: worker_pool.busy = {busy!r} for a worker whose "
        "binding cannot be read. The unknown must be explicit (e.g. "
        "busy: None), never a zero."
    )
    assert error_records, (
        "the unreadable binding was not logged at ERROR — a silent "
        "unknown is indistinguishable from an idle house"
    )


# ── PIN 3 — ONE derivation, two call sites ───────────────────────────────
def test_the_two_call_sites_agree_on_one_derivation() -> None:
    """The metric read and the tool read report the SAME non-zero value."""
    observation, _worker, _pool, _manager = _drive_one_task()

    assert observation.worker_finished, (
        "the worker thread did not finish within "
        f"{JOIN_TIMEOUT_SECONDS}s — the comparison never happened"
    )
    assert not observation.errors, (
        "a reader raised while the task was in flight:\n"
        + "\n".join(observation.errors)
    )
    assert observation.busy_during != 0, (
        "the busy count NEVER MOVED: the metric derivation read "
        f"{observation.busy_during!r} while a real task was in flight "
        f"(the binding was live: worker._heartbeat._current_task_id = "
        f"{observation.binding_during!r})"
    )
    assert observation.capacity_during == observation.busy_during, (
        "the two call sites DISAGREE: the metric derivation read "
        f"{observation.busy_during!r} and the capacity payload read "
        f"{observation.capacity_during!r} for the SAME pool at the SAME "
        "moment — there must be ONE derivation behind both"
    )
