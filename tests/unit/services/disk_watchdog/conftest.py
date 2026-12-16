"""Fixtures for the disk-watchdog core-service legs.

A real SQLite engine (in-memory, shared per test) carries the
disk_watchdog tables + the two tables the fences/backstop read
(``job_queue_items``, ``source_configs``) — the in-process storage
helpers run against it exactly as they run against the daemon's own
engine (K4(a): the daemon's OWN repositories + pool; SQLite here
stands in for that pool in tests — no DSN anywhere).
"""

from __future__ import annotations

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine


@pytest.fixture()
def engine():
    """One fresh in-memory SQLite engine per test with the needed tables."""
    # Import the models so SQLModel.metadata holds them (the manager's
    # late-import block does this on the daemon; tests import directly).
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import (  # noqa: F401
        MessageQueue,  # the census's second ledger (anomaly 6c7690f6)
    )
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture()
def clean_service_handle():
    """The module-global service handle starts and ends None."""
    from daemon.services.disk_watchdog.service import (
        get_disk_watchdog,
        set_disk_watchdog,
    )

    assert get_disk_watchdog() is None
    yield
    set_disk_watchdog(None)


@pytest.fixture()
def gauge_roster_isolated():
    """Isolate the liveness gauges from OTHER tests' registrations.

    ``cm.register_gauge`` appends to a process-global list; this leg
    removes its three names after the test.
    """
    import daemon.checkpoint_metrics as cm

    from daemon.services.disk_watchdog import liveness

    liveness._GAUGES.clear()
    # D3: also drop STALE metric objects at SETUP — a test that published
    # without this fixture leaves its objects in the registry, and
    # ``_gauge()`` (first-name match) would read the stale object while
    # ``publish`` writes the freshly registered one.
    with cm._METRICS_LOCK:
        cm._METRICS[:] = [
            m for m in cm._METRICS if m.name not in liveness.GAUGE_ROSTER
        ]
    yield
    with cm._METRICS_LOCK:
        cm._METRICS[:] = [
            m for m in cm._METRICS if m.name not in liveness.GAUGE_ROSTER
        ]
    liveness._GAUGES.clear()


class FakeJobQueueService:
    """A JobQueueService stand-in recording enqueue calls."""

    def __init__(self):
        self.calls: list[dict] = []
        self._counter = 0

    async def enqueue(self, **kwargs):
        """ASYNC on purpose: ``JobQueueService.enqueue`` is ``async def``.

        A sync fake (fix-round 1) HID the C1 phantom-dispatch defect — the
        production call site awaited nothing. The fake must have the real
        shape so a sync caller fails loudly here instead of silently
        enqueueing nothing.
        """
        self._counter += 1
        job_id = f"job-{self._counter:04d}"
        self.calls.append({"job_id": job_id, **kwargs})
        from types import SimpleNamespace

        return SimpleNamespace(job_id=job_id, admission_state="queued")


class FakeRoomService:
    """The room append service stand-in (the sentinel-kind lookup)."""

    def __init__(self):
        self.posts: list[dict] = []
        self.room_id = "room-global-1"

    class _Repo:
        def __init__(self, outer):
            self._outer = outer

        def find_active_system_room_by_kind(self, kind):
            assert kind == "ari_room"
            return {"room_id": self._outer.room_id}

    @property
    def _repo(self):
        return FakeRoomService._Repo(self)

    async def append_message(self, **kwargs):
        self.posts.append(kwargs)
        return {"ok": True}


class FakeManager:
    """The manager surface the service reads (record-only)."""

    def __init__(self, job_service=None, room_service=None):
        self._job_queue_service = job_service
        self._room_chat_service = room_service
        self._source_repository = None
        self.delivered: list[dict] = []

    async def enqueue_message_job(self, **kwargs):
        self.delivered.append(kwargs)
        return {"status": "queued"}


class FakeAnomalyReporter:
    """The accept_report stand-in (emit_lane_anomaly's reporter shape)."""

    def __init__(self):
        self.reports: list[dict] = []

    async def accept_report(self, **kwargs):
        self.reports.append(kwargs)
        return {"accepted": True}


@pytest.fixture()
def fake_job_service():
    return FakeJobQueueService()


@pytest.fixture()
def fake_room_service():
    return FakeRoomService()


@pytest.fixture()
def fake_anomaly_reporter():
    return FakeAnomalyReporter()


def make_sample(mount="/", used_ratio=0.5, avail_bytes=1 << 40, offset_s=0.0):
    """Build one Sample with epoch arithmetic derived from offset_s.

    The ts is a naive-UTC ISO string offset by ``offset_s`` from a
    fixed base — the evaluator's two-sample span reads it back.
    """
    from datetime import datetime, timedelta

    from daemon.services.disk_watchdog.sampler import Sample

    base = datetime(2026, 12, 13, 12, 0, 0) + timedelta(seconds=offset_s)
    size = 100_000_000_000  # 100 GB
    used = int(size * used_ratio)
    return Sample(
        mount=mount,
        ts=base.isoformat(),
        size_bytes=size,
        used_bytes=used,
        avail_bytes=avail_bytes,
        used_ratio=used_ratio,
    )


def watchdog_config(**overrides):
    """H5 — THE canonical test config (one source, no cap_ratio drift)."""
    from daemon.services.disk_watchdog.config import WatchdogConfig

    base = dict(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )
    base.update(overrides)
    return WatchdogConfig(**base)
