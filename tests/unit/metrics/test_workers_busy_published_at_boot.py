"""G1 / C3-cond-4 — ``ensemble_workers_busy`` is PUBLISHED at boot.

WHY THIS FILE EXISTS
====================
The Empress_Lovely_Care system schedule row (member #2) gates its fire on the
EXISTING ``ensemble_workers_busy`` gauge (``lt 3``). The wiring import
is LAZY and GUARDED (``daemon/services/metrics_query/sampler.py`` —
``_default_adapters()`` swallows an import failure and returns ``()``),
so a degraded wiring package means the gauge NEVER publishes ⇒
``metric_never_published`` ⇒ ``on_no_data="closed"`` ⇒ a SILENT
never-fire.

The boot proof leg must assert BOTH:

* the metric is REGISTERED (``checkpoint_metrics.registered_metrics()``),
* and it HAS PUBLISHED (``last_publish_monotonic() != 0``).

WHAT IS DRIVEN
==============
The REAL adapter (``daemon/services/metrics_query/wiring/w2.py`` —
``adapt_f11``) over a fake manager whose worker pools carry an IDLE
worker, and the REAL sampler's one-tick path (``MetricsSampler.tick()``
over the REAL default adapters). NO sleep: the first publish is
unconditional (``_maybe_publish_locked`` publishes when nothing has been
published yet), so the proof never waits for the 15 s cadence.

Fence discipline: in-process only — no daemon boot, no DB, no network.
"""

from __future__ import annotations

import pytest

from daemon import checkpoint_metrics as cm
from daemon.services.metrics_query.ring import TrendRingStore
from daemon.services.metrics_query.sampler import MetricsSampler
from daemon.services.metrics_query.wiring import sources as wiring_sources
from daemon.services.metrics_query.wiring import w2

#: The gauge the Empress row's condition reads (the EXISTING F11 family
#: gauge — NO new gauge).
GAUGE_NAME = "ensemble_workers_busy"


class _FakeHeartbeat:
    """The per-worker heartbeat — the binding lives HERE, not on the worker.

    The production shape is ``worker._heartbeat._current_task_id``: the
    ``Worker`` owns a ``TaskHeartbeat`` and the heartbeat owns the task
    binding. The IDLE case is an explicit ``None`` (present, not missing):
    the attended read is a plain attribute access, so a missing attribute
    would raise.
    """

    def __init__(self, task_id: object = None) -> None:
        self._current_task_id = task_id


class _FakeWorker:
    """A pool worker MIRRORING the production shape.

    The binding lives on the HEARTBEAT (``self._heartbeat``), exactly as
    production does it. A direct ``self._current_task_id`` on the worker
    is the ANTI-PATTERN: the production ``Worker`` has no such attribute,
    and the tree-wide parity pin
    (``test_worker_fake_attribute_parity.py``) exists because a double
    like that made the busy seam look wired while the readers asked the
    wrong object.
    """

    def __init__(self, task_id: object = None) -> None:
        self._heartbeat = _FakeHeartbeat(task_id)


class _FakePool:
    """A worker pool with at least ONE IDLE worker."""

    def __init__(self, *, workers: int = 1, busy: int = 0) -> None:
        self._workers = [
            _FakeWorker("task" if index < busy else None)
            for index in range(workers)
        ]
        self._heartbeat_interval_s = 30.0

    def get_stats(self) -> dict:
        return {
            "num_workers": len(self._workers),
            "wakeup_efficiency": 1.0,
            "notifications_sent": 0,
            "empty_claim_attempts": 0,
            "workers_woken_by_timeout": 0,
            "claims_skipped_due_to_busy_instance": 0,
        }


class _FakeManager:
    """The daemon's manager shape (the pools the F11 adapter reads)."""

    def __init__(self, *, workers: int = 1, busy: int = 0, chat_busy: int | None = None) -> None:
        self._worker_pool = _FakePool(workers=workers, busy=busy)
        self._chat_worker_pool = _FakePool(
            workers=workers,
            busy=busy if chat_busy is None else chat_busy,
        )
        self.engine = None
        self.checkpointer = None


@pytest.fixture(autouse=True)
def _clean_registry(monkeypatch):
    """A clean metric registry + a pinned publisher cadence.

    The publisher cadence is PROCESS-GLOBAL; pinning it keeps this file
    order-independent. The registry reset clears the published state, so
    the FIRST publish (unconditional) is the one this file observes.
    """
    monkeypatch.setattr(cm, "_publisher_cadence_provider", lambda: 3600.0)
    cm.reset_for_tests()
    yield
    cm.reset_for_tests()
    wiring_sources.unbind_sources()


def _metric() -> cm.Metric:
    """The registered metric object (by name)."""
    for metric in cm.registered_metrics():
        if metric.name == GAUGE_NAME:
            return metric
    raise AssertionError(f"{GAUGE_NAME} is not registered")


class TestPublishedAtBoot:
    def test_the_gauge_is_registered(self) -> None:
        """The wiring import IS the registration."""
        names = [m.name for m in cm.registered_metrics()]
        assert GAUGE_NAME in names
        assert _metric().kind == "gauge"

    def test_the_adapter_publishes_the_gauge(self) -> None:
        """ONE adapter run ⇒ the gauge HAS PUBLISHED."""
        wiring_sources.bind_sources(
            wiring_sources.WiringSources(manager=_FakeManager())
        )
        assert _metric().last_publish_monotonic() == 0

        w2.adapt_f11(None)

        assert _metric().last_publish_monotonic() != 0
        # Both lanes carry one IDLE worker ⇒ the busy count is 0.
        assert w2.workers_busy.get(pool="worker") == 0.0
        assert w2.workers_busy.get(pool="chat") == 0.0
        # The UNLABELLED read is the sum across the lanes — the value the
        # schedule condition reads.
        assert w2.workers_busy.get() == 0.0

    def test_one_sampler_tick_publishes_the_gauge(self) -> None:
        """The REAL sampler's one-tick path publishes it (no sleep)."""
        wiring_sources.bind_sources(
            wiring_sources.WiringSources(manager=_FakeManager())
        )
        ring = TrendRingStore(effective_interval_s=15.0)
        sampler = MetricsSampler(ring=ring)
        assert sampler._adapters, "the wiring package published NO adapters"

        sampler.tick()

        assert _metric().last_publish_monotonic() != 0

    def test_a_busy_worker_is_counted(self) -> None:
        """The published value is the busy derivation (the ONE truth)."""
        wiring_sources.bind_sources(
            wiring_sources.WiringSources(
                manager=_FakeManager(workers=2, busy=1, chat_busy=0)
            )
        )
        w2.adapt_f11(None)
        assert w2.workers_busy.get(pool="worker") == 1.0
        assert w2.workers_busy.get(pool="chat") == 0.0
        # The UNLABELLED read — the value the schedule condition reads.
        assert w2.workers_busy.get() == 1.0

    def test_a_pool_with_no_worker_publishes_nothing(self) -> None:
        """The honest absent-≠-zero posture: no worker ⇒ no series.

        A pool with NO workers has no busy count to publish, so the
        adapter writes NOTHING for that lane — the value is ABSENT, not
        a published zero (an absent series and a zero series are
        different facts).
        """
        wiring_sources.bind_sources(
            wiring_sources.WiringSources(manager=_FakeManager(workers=0))
        )
        w2.adapt_f11(None)
        published = _metric().published_snapshot() or {}
        lanes = {dict(key).get("pool") for key in published}
        assert "worker" not in lanes
        assert "chat" not in lanes
