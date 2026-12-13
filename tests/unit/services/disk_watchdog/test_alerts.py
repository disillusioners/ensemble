"""Alert acceptance: anomaly ledger + room + watchers all receive, and
the alert row is persisted. The alert path FAILS OPEN — a surface
failure never blocks the other surfaces.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session

from daemon.models.disk_watchdog import DiskWatchdogWatcher
from daemon.services.disk_watchdog.alerts import Alerter
from daemon.services.disk_watchdog.config import WatchdogConfig

from .conftest import FakeAnomalyReporter, FakeManager, FakeRoomService


def _cfg() -> WatchdogConfig:
    return WatchdogConfig(
        mount="/",
        cap_ratio=0.90,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )


@pytest.mark.asyncio
async def test_alert_reaches_all_three_surfaces(
    engine, fake_anomaly_reporter, fake_room_service
):
    with Session(engine) as session:
        session.add(
            DiskWatchdogWatcher(
                instance_id="watcher-1",
                active=True,
                created_at="2026-12-13T12:00:00",
                updated_at="2026-12-13T12:00:00",
            )
        )
        session.add(
            DiskWatchdogWatcher(
                instance_id="watcher-inactive",
                active=False,
                created_at="2026-12-13T12:00:00",
                updated_at="2026-12-13T12:00:00",
            )
        )
        session.commit()
    manager = FakeManager(room_service=fake_room_service)
    alerter = Alerter(
        engine,
        manager=manager,
        room_message_provider=lambda: fake_room_service,
        anomaly_reporter_provider=lambda: fake_anomaly_reporter.accept_report,
    )
    outcome = await alerter.emit(
        severity="caution",
        state="firing",
        text="sustained breach",
        used_ratio=0.93,
        avail_bytes=1000,
        cfg=_cfg(),
    )
    assert outcome.anomaly_ok is True
    assert outcome.room_ok is True
    assert outcome.room_id == "room-global-1"
    assert outcome.watchers_notified == 1  # only the active watcher
    assert outcome.alert_row_id is not None
    assert len(fake_anomaly_reporter.reports) == 1
    assert fake_anomaly_reporter.reports[0]["category"] == "resource-exhaustion"
    assert len(fake_room_service.posts) == 1
    assert len(manager.delivered) == 1
    assert manager.delivered[0]["source"] == "disk_watchdog"
    assert "sustained breach" in manager.delivered[0]["message"]


@pytest.mark.asyncio
async def test_alert_row_persisted_with_fields(engine):
    from daemon.models.disk_watchdog import DiskWatchdogAlert

    alerter = Alerter(
        engine,
        anomaly_reporter_provider=lambda: None,  # no anomaly service
        room_message_provider=lambda: None,  # no room
        enqueue_message_provider=lambda *_a: _noop(),
    )
    outcome = await alerter.emit(
        severity="critical",
        state="firing",
        text="relay breach",
        used_ratio=0.97,
        avail_bytes=42,
        payload={"reason": "relay"},
        cfg=_cfg(),
    )
    assert outcome.alert_row_id is not None
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, outcome.alert_row_id)
        assert row.severity == "critical"
        assert row.state == "firing"
        assert row.ratio == pytest.approx(0.97)
        assert row.avail == 42
        assert row.payload["reason"] == "relay"


async def _noop():
    return {"ok": True}


@pytest.mark.asyncio
async def test_alert_fails_open_when_a_surface_breaks(engine):
    """A broken anomaly reporter / room / watcher never blocks the
    others: the alert row is STILL persisted, errors are recorded."""
    from daemon.models.disk_watchdog import DiskWatchdogWatcher

    with Session(engine) as session:
        session.add(
            DiskWatchdogWatcher(
                instance_id="w1",
                active=True,
                created_at="2026-12-13T12:00:00",
                updated_at="2026-12-13T12:00:00",
            )
        )
        session.commit()

    async def _broken_reporter(**_k):
        raise RuntimeError("anomaly down")

    class _BrokenRoom:
        @property
        def _repo(self):
            return self

        def find_active_system_room_by_kind(self, _kind):
            raise RuntimeError("room down")

        async def append_message(self, **_k):
            raise AssertionError("should not be reached")

    async def _broken_delivery(*_a):
        raise RuntimeError("delivery down")

    alerter = Alerter(
        engine,
        anomaly_reporter_provider=lambda: _broken_reporter,
        room_message_provider=lambda: _BrokenRoom(),
        enqueue_message_provider=_broken_delivery,
    )
    outcome = await alerter.emit(
        severity="caution",
        state="firing",
        text="breach",
        used_ratio=0.93,
        avail_bytes=10,
        cfg=_cfg(),
    )
    assert outcome.alert_row_id is not None  # the row survived
    assert len(outcome.errors) >= 2  # the failures are SAID
    assert outcome.watchers_notified == 0


@pytest.mark.asyncio
async def test_config_degraded_alert_fails_open(engine):
    """ABSENT/INVALID config: alert still fires (fail-open) and SAYS
    the config is degraded."""
    bad = WatchdogConfig(
        mount="/",
        cap_ratio=0.95,
        caution_bytes=100,
        relay_ratio=0.90,  # INVALID ordering
        sample_interval_s=60,
        sustain_s=300,
        valid=False,
        invalid_reason="relay <= cap",
    )
    captured = FakeAnomalyReporter()
    alerter = Alerter(
        engine,
        anomaly_reporter_provider=lambda: captured.accept_report,
        room_message_provider=lambda: None,
        enqueue_message_provider=lambda *_a: _noop(),
    )
    outcome = await alerter.emit(
        severity="critical",
        state="firing",
        text="config degraded — dispatch fail-closed, alert fail-open",
        used_ratio=0.0,
        avail_bytes=0,
        cfg=bad,
    )
    assert outcome.anomaly_ok is True
    assert "CONFIG DEGRADED" in outcome.text
    assert captured.reports  # the alert REACHED the ledger
