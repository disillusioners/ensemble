"""Backstop schedule acceptance: the condition is the sustained-breach
GAUGE (never the banned avail-bytes predicate), the row is SYSTEM-OWNED,
and the upsert is idempotent by label."""

from __future__ import annotations

import pytest
from sqlmodel import Session

from daemon.repositories.source.models import SourceConfig
from daemon.services.disk_watchdog import liveness
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import (
    BACKSTOP_LABEL,
    DiskWatchdogService,
)

from .conftest import FakeManager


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


class _Repo:
    """A SourceConfig repository stand-in over the real table."""

    def __init__(self, engine):
        self.engine = engine

    def list_source_configs(self, _a=None, _b=None, limit=200, offset=0):
        from sqlmodel import select

        with Session(self.engine) as session:
            stmt = (
                select(SourceConfig)
                .order_by(SourceConfig.created_at)
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def create_source_config(
        self, source_type, name, config, credentials=None, enabled=True,
        autostart=True, source_id=None, system_owned=False,
    ):
        import uuid
        from datetime import datetime, timezone

        row = SourceConfig(
            source_id=source_id or str(uuid.uuid4()),
            source_type=source_type,
            name=name,
            config=config,
            credentials=credentials,
            enabled=enabled,
            autostart=autostart,
            system_owned=bool(system_owned),
            status="stopped",
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row


def _service(engine) -> DiskWatchdogService:
    manager = FakeManager()
    manager._source_repository = _Repo(engine)
    return DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=_cfg(),
        ensure_backstop=False,
        sampler=None,
    )


@pytest.mark.asyncio
async def test_backstop_created_system_owned_with_gauge_condition(engine):
    svc = _service(engine)
    source_id = await svc.ensure_backstop_schedule()
    assert source_id
    with Session(engine) as session:
        row = session.get(SourceConfig, source_id)
        assert row.system_owned is True  # THE PROTECTION FLAG
        assert row.source_type == "scheduler"
        assert row.name == BACKSTOP_LABEL
        condition = row.config["condition"]
        assert condition["type"] == "metric"
        assert condition["metric"] == liveness.GAUGE_SUSTAINED
        assert condition["op"] == "gte"
        assert condition["threshold"] == 1
        assert row.config["recurrence"] == "cron"
        assert row.config["schedule"] == "0 * * * *"  # hourly


@pytest.mark.asyncio
async def test_backstop_condition_is_never_the_avail_bytes_predicate(engine):
    """NEGATIVE pin: the old ``ensemble_disk_avail_bytes < 11958000000``
    condition is NOT used anywhere on the backstop row."""
    svc = _service(engine)
    source_id = await svc.ensure_backstop_schedule()
    with Session(engine) as session:
        row = session.get(SourceConfig, source_id)
        text = str(row.config)
    assert "ensemble_disk_avail_bytes" not in text
    assert "11958000000" not in text
    assert "lt" != str(row.config["condition"]["op"])
    # The condition reads the PUBLISHED gauge of the watchdog itself.
    assert row.config["condition"]["metric"].startswith(
        "ensemble_disk_watchdog_"
    )


@pytest.mark.asyncio
async def test_backstop_idempotent_no_duplicate(engine):
    """A second ensure ADOPTS the live row — never duplicates."""
    svc = _service(engine)
    first = await svc.ensure_backstop_schedule()
    second = await svc.ensure_backstop_schedule()
    assert first == second
    rows = _Repo(engine).list_source_configs()
    mine = [r for r in rows if r.name == BACKSTOP_LABEL]
    assert len(mine) == 1


@pytest.mark.asyncio
async def test_backstop_recovers_after_cancel(engine):
    """A CANCELLED row no longer owns the label — a fresh protected row
    is minted (the idempotent upsert keys on LIVE rows)."""
    svc = _service(engine)
    first = await svc.ensure_backstop_schedule()
    with Session(engine) as session:
        row = session.get(SourceConfig, first)
        row.status = "cancelled"
        session.add(row)
        session.commit()
    second = await svc.ensure_backstop_schedule()
    assert second != first
    rows = _Repo(engine).list_source_configs()
    live = [
        r for r in rows if r.name == BACKSTOP_LABEL and r.status != "cancelled"
    ]
    assert len(live) == 1
    assert live[0].system_owned is True


@pytest.mark.asyncio
async def test_comment_justification_carried(engine):
    """The wiring carries the 'improvement, not the mechanism' comment
    (the commission's code-comment requirement)."""
    import pathlib

    svc_text = (
        pathlib.Path(__file__).parents[4]
        / "daemon/services/disk_watchdog/service.py"
    ).read_text(encoding="utf-8")
    assert "NOT the mechanism" in svc_text
    assert "improves the system" in svc_text
    assert "schedule_condition" in svc_text
    # W5 (fix-round 2): the old line read
    #   assert "Do NOT resume central-maintenance-weekly-v2" not in svc_text or True
    # which can NEVER fail. D3 ruled central-maintenance-weekly-v2 dead and
    # NOT a dependency of this service — assert the NAME is absent outright.
    assert "central-maintenance-weekly-v2" not in svc_text
