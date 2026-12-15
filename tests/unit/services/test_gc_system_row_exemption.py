"""COMPONENT 1.3(b) — retention/GC NEVER touches a system-owned schedule row.

The sources GC (``SourcesGcService`` → ``SQLModelSourceRepository
.gc_find_candidates`` + ``.gc_archive_and_delete``) is the ONE runtime path
that DELETES ``source_configs`` rows (and purges their
``schedule_executions``). Its predicate — ``source_type='scheduler' AND
enabled == False AND status IN ('stopped','cancelled') AND age >
retention_days`` — had NO system-row leg, so a system row that reached the
disabled+terminal shape (the one-shot completion disable, or a CANCELLED
system twin) was archived + DELETED after the retention window: the
daemon-owned feature silently removed out from under the user.

These pins lock the exemption at BOTH decision points of the GC:

* the candidate scan never OFFERS a system row as a candidate;
* the destructive path REFUSES one even when the scan was bypassed
  (``skipped_reason == "system_owned"``) and writes NOTHING — no archive
  row, no execution purge, no row delete.

The classifier is the ONE canonical row-class rule
(``daemon.services.schedule_row_class.is_system_row`` — ``system_owned is
True`` OR non-empty ``config["system_key"]``, EITHER signal suffices) and
it is deliberately STATUS-BLIND: a CANCELLED system row is still a system
row, and the row that supersedes it carries the SAME key (the F1
cancelled-twin decision — pinned here).

SAFETY FENCE: pure unit tests — in-memory sqlite, no daemon boot, no DB,
no network.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

import daemon.repositories.source.models  # noqa: F401  (register tables)
from daemon.repositories.source.models import (
    ScheduleExecution,
    ScheduleExecutionArchive,
    SourceConfig,
    SourceConfigArchive,
    SourceStatus,
)
from daemon.repositories.source.repository import (
    SQLModelSourceRepository,
    _SYSTEM_ROW_SKIP_WARNED,
)

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
BACKSTOP_KEY = "disk_watchdog_backstop_v1"


@pytest.fixture
def engine():
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    from sqlmodel import SQLModel

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _reset_skip_latch():
    _SYSTEM_ROW_SKIP_WARNED.clear()
    yield
    _SYSTEM_ROW_SKIP_WARNED.clear()


def _add_source(engine, **kwargs) -> None:
    """Seed one ``source_configs`` row in the GC-eligible shape by default
    (disabled + stopped + older than any retention window used here)."""
    defaults: dict = dict(
        source_type="scheduler",
        enabled=False,
        status=SourceStatus.STOPPED.value,
        updated_at=(NOW - timedelta(days=30)).isoformat(),
        config={},
    )
    defaults.update(kwargs)
    defaults.setdefault("name", defaults["source_id"])
    with Session(engine) as session:
        session.add(SourceConfig(**defaults))
        session.commit()


def _add_execution(engine, schedule_id: str) -> None:
    with Session(engine) as session:
        session.add(ScheduleExecution(schedule_id=schedule_id, status="completed"))
        session.commit()


def _live_rows(engine) -> dict[str, SourceConfig]:
    with Session(engine) as session:
        return {row.source_id: row for row in session.exec(select(SourceConfig)).all()}


def _executions(engine) -> list[ScheduleExecution]:
    with Session(engine) as session:
        return list(session.exec(select(ScheduleExecution)).all())


def _archives(engine) -> tuple[list, list]:
    with Session(engine) as session:
        return (
            list(session.exec(select(SourceConfigArchive)).all()),
            list(session.exec(select(ScheduleExecutionArchive)).all()),
        )


# ── the candidate scan never OFFERS a system row ──────────────────────────


def test_a_flag_system_row_is_never_a_gc_candidate(engine):
    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="sys-flag", system_owned=True)
    _add_source(engine, source_id="agent-row")  # same shape, agent-owned

    candidates, _skipped = repo.gc_find_candidates(
        retention_days=14, now=NOW, limit=100
    )

    ids = [c.source_id for c in candidates]
    assert "sys-flag" not in ids
    assert "agent-row" in ids
    # The protected row is still exactly where it was.
    rows = _live_rows(engine)
    assert rows["sys-flag"].system_owned is True
    assert rows["sys-flag"].enabled is False


def test_a_key_only_system_row_is_never_a_gc_candidate(engine):
    """EITHER signal suffices: a row carrying ONLY
    ``config["system_key"]`` (no flag) is still system-owned and exempt."""
    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="sys-key", config={"system_key": BACKSTOP_KEY})

    candidates, _skipped = repo.gc_find_candidates(
        retention_days=14, now=NOW, limit=100
    )

    assert [c.source_id for c in candidates] == []
    assert "sys-key" in _live_rows(engine)


# ── the F1 cancelled-twin decision ────────────────────────────────────────


def test_a_cancelled_system_row_is_never_collected(engine):
    """F1 DECISION: a CANCELLED system row is still a system row.

    The canonical classifier is status-blind — the row still carries its
    ``system_key``/protection flag after the cancel, and the row that
    supersedes it (the seeder's fresh twin) carries the SAME key. GC must
    therefore never collect the twin: its ``schedule_executions`` are the
    audit trail of a daemon-owned row, and collecting it would be exactly
    the "garbage-collected out from under the user" the class forbids.
    """
    repo = SQLModelSourceRepository(engine)
    _add_source(
        engine,
        source_id="sys-cancelled",
        system_owned=True,
        status=SourceStatus.CANCELLED.value,
        enabled=False,
    )
    _add_execution(engine, "sys-cancelled")

    candidates, _ = repo.gc_find_candidates(retention_days=14, now=NOW, limit=100)
    assert [c.source_id for c in candidates] == []

    result = repo.gc_archive_and_delete(
        source_id="sys-cancelled", now=NOW, retention_days=14
    )
    assert result.deleted is False
    assert result.skipped_reason == "system_owned"

    rows = _live_rows(engine)
    assert rows["sys-cancelled"].status == SourceStatus.CANCELLED.value
    assert len(_executions(engine)) == 1
    cfg_archive, exec_archive = _archives(engine)
    assert cfg_archive == []
    assert exec_archive == []


def test_a_cancelled_twin_and_its_same_key_successor_both_survive(engine):
    """The F1 shape after the seeder re-mints: the CANCELLED twin and the
    fresh live successor BOTH carry the same ``system_key`` and BOTH must
    survive the sweep (the twin is history; the successor runs the
    feature)."""
    repo = SQLModelSourceRepository(engine)
    _add_source(
        engine,
        source_id="sys-twin-cancelled",
        system_owned=True,
        status=SourceStatus.CANCELLED.value,
        config={"system_key": BACKSTOP_KEY},
    )
    _add_source(
        engine,
        source_id="sys-twin-live",
        system_owned=True,
        status="running",
        enabled=True,
        config={"system_key": BACKSTOP_KEY},
    )
    _add_execution(engine, "sys-twin-cancelled")

    candidates, _ = repo.gc_find_candidates(retention_days=14, now=NOW, limit=100)
    assert [c.source_id for c in candidates] == []

    rows = _live_rows(engine)
    assert rows["sys-twin-cancelled"].config["system_key"] == BACKSTOP_KEY
    assert rows["sys-twin-live"].config["system_key"] == BACKSTOP_KEY
    assert len(_executions(engine)) == 1


# ── the destructive path refuses even when the scan is bypassed ───────────


def test_gc_archive_and_delete_refuses_a_system_row_even_when_called_directly(engine):
    """AM-1 discipline: the locked re-assert re-derives the row class from
    the LOCKED row, so a direct call with a system-owned ``source_id``
    (bypassing the scan) cannot archive+delete the row or purge its
    executions."""
    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="sys-direct", system_owned=True)
    _add_execution(engine, "sys-direct")

    result = repo.gc_archive_and_delete(
        source_id="sys-direct", now=NOW, retention_days=14
    )

    assert result.deleted is False
    assert result.skipped_reason == "system_owned"
    assert result.archived_config is False
    assert result.archived_executions == 0
    assert result.deleted_executions == 0
    assert "sys-direct" in _live_rows(engine)
    assert len(_executions(engine)) == 1
    cfg_archive, exec_archive = _archives(engine)
    assert cfg_archive == []
    assert exec_archive == []


def test_gc_archive_and_delete_refuses_a_key_only_system_row(engine):
    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="sys-key-direct", config={"system_key": BACKSTOP_KEY})

    result = repo.gc_archive_and_delete(
        source_id="sys-key-direct", now=NOW, retention_days=14
    )
    assert result.deleted is False
    assert result.skipped_reason == "system_owned"
    assert "sys-key-direct" in _live_rows(engine)


def test_dry_run_on_a_system_row_reports_the_protected_skip(engine):
    """A dry run must answer "would NOT be collected" for a protected row
    (consistent with every other skip leg) and write NOTHING."""
    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="sys-dry", system_owned=True)

    result = repo.gc_archive_and_delete(
        source_id="sys-dry", now=NOW, retention_days=14, dry_run=True
    )

    assert result.deleted is False
    assert result.skipped_reason == "system_owned"
    assert result.dry_run is False  # a skip, like every other refused leg
    assert "sys-dry" in _live_rows(engine)


# ── no over-blocking: the GC still does its job for agent rows ────────────


def test_a_normal_terminal_agent_row_is_still_collected(engine):
    """The exemption must not neuter the GC: an agent-owned row in the
    same disabled+terminal+aged shape IS collected (archived + deleted,
    executions archived first) — the control leg."""
    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="agent-eligible")
    _add_execution(engine, "agent-eligible")

    candidates, _ = repo.gc_find_candidates(retention_days=14, now=NOW, limit=100)
    assert [c.source_id for c in candidates] == ["agent-eligible"]

    result = repo.gc_archive_and_delete(
        source_id="agent-eligible", now=NOW, retention_days=14
    )
    assert result.deleted is True
    assert result.skipped_reason is None
    assert result.archived_config is True
    assert result.archived_executions == 1
    assert "agent-eligible" not in _live_rows(engine)
    cfg_archive, exec_archive = _archives(engine)
    assert len(cfg_archive) == 1
    assert len(exec_archive) == 1


# ── observability: a protected skip is never silent ───────────────────────


def test_a_protected_skip_is_logged_once_per_row(engine, caplog):
    """Silent protection is a bug: the operator must be able to see that a
    system-owned row existed in the GC-eligible shape and was left alone.
    The latch keeps it to ONE warning per source per process (the sweep
    runs hourly)."""
    import logging

    repo = SQLModelSourceRepository(engine)
    _add_source(engine, source_id="sys-loud", system_owned=True)

    with caplog.at_level(logging.WARNING, logger="daemon.repositories.source.repository"):
        repo.gc_find_candidates(retention_days=14, now=NOW, limit=100)
        first = [
            r
            for r in caplog.records
            if r.levelno == logging.WARNING and "PROTECTED from collection" in r.getMessage()
        ]
        assert first, "a protected-row skip must be operator-visible"
        repo.gc_find_candidates(retention_days=14, now=NOW, limit=100)
        again = [
            r
            for r in caplog.records
            if r.levelno == logging.WARNING and "PROTECTED from collection" in r.getMessage()
        ]
    assert len(again) == len(first), "the latch must keep it one line per source"
