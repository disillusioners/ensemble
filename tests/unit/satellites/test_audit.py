"""Unit tests for the satellite audit ledger (D8): model round-trip into an
in-memory SQLite DB via ``SQLModel.metadata.create_all``, the
``commit_kill_pending`` audit-before-signal primitive, commit failure
propagation, and ``list_recent`` ordering.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel import Session

from daemon.repositories.satellites.models import (
    OUTCOME_KILLED,
    OUTCOME_KILL_PENDING,
    SatelliteAuditEvent,
)
from daemon.repositories.satellites.repository import SatelliteAuditRepository


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    return eng


def _row(**overrides) -> SatelliteAuditEvent:
    kwargs = dict(
        verb="ensure",
        outcome=OUTCOME_KILL_PENDING,
        deployment_name="views",
        declared_port=19861,
        ts="2026-12-19T00:00:00+00:00",
        created_at="2026-12-19T00:00:00+00:00",
        detail='{"probe": "not-living"}',
    )
    kwargs.update(overrides)
    return SatelliteAuditEvent(**kwargs)


def _all(engine) -> list[SatelliteAuditEvent]:
    with Session(engine) as session:
        return list(session.exec(select(SatelliteAuditEvent)))


def test_table_registered():
    assert "satellite_audit_events" in SQLModel.metadata.tables


def test_model_round_trip(engine):
    repo = SatelliteAuditRepository(engine)
    row = _row(
        occupant_pid=4242,
        occupant_starttime=5000,
        occupant_exe="/opt/ens/releases/v1.0.0/ensemble-prod",
        occupant_argv0="/opt/ens/releases/v1.0.0/ensemble-prod",
        occupant_cmdline_sha256="a" * 64,
        occupant_cwd="/opt/ens",
        occupant_attribution="/opt/ens/releases/v1.0.0",
        occupant_cgroup_leaf=(
            "/user.slice/user-1000.slice/user@1000.service/app.slice/"
            "ensemble-satellite-views@dev-fenced-rig.service"
        ),
        probe_outcome="not-living",
        env_name="dev",
        env_source="explicit",
    )
    expected_id = row.id
    assert repo.commit(row) == 1

    stored = _all(engine)
    assert len(stored) == 1
    got = stored[0]
    assert got.id and got.id == expected_id
    assert got.verb == "ensure"
    assert got.outcome == OUTCOME_KILL_PENDING
    assert got.declared_port == 19861
    assert got.deployment_name == "views"
    assert got.env_name == "dev"
    assert got.env_source == "explicit"
    assert got.occupant_pid == 4242
    assert got.occupant_starttime == 5000
    assert got.occupant_argv0 == "/opt/ens/releases/v1.0.0/ensemble-prod"
    assert got.occupant_cmdline_sha256 == "a" * 64
    assert got.probe_outcome == "not-living"
    # Defaults
    assert got.actor == "kingdom-node"
    assert got.detail == '{"probe": "not-living"}'


def test_model_defaults_for_nullable_columns(engine):
    repo = SatelliteAuditRepository(engine)
    row = _row()
    repo.commit(row)
    got = _all(engine)[0]
    assert got.install_root is None
    assert got.occupant_pid is None
    assert got.occupant_cgroup_leaf is None
    assert got.probe_outcome is None
    assert got.ts  # default factory supplied
    assert got.created_at
    assert got.id


def test_commit_kill_pending_requires_the_kill_pending_outcome(engine):
    repo = SatelliteAuditRepository(engine)
    with pytest.raises(ValueError):
        repo.commit_kill_pending(_row(outcome=OUTCOME_KILLED))
    # Nothing was written by the refused call.
    assert _all(engine) == []


def test_commit_kill_pending_commits(engine):
    repo = SatelliteAuditRepository(engine)
    assert repo.commit_kill_pending(_row()) == 1
    stored = _all(engine)
    assert len(stored) == 1
    assert stored[0].outcome == OUTCOME_KILL_PENDING


def test_commit_raises_on_failure(engine):
    """The caller-facing failure contract: a DB failure must RAISE (the kill
    path aborts — no row, no signal)."""
    repo = SatelliteAuditRepository(engine)
    SatelliteAuditEvent.__table__.drop(engine)  # simulate a missing table
    with pytest.raises(OperationalError, match="no such table"):
        repo.commit(_row())


def test_commit_rejects_non_row(engine):
    repo = SatelliteAuditRepository(engine)
    with pytest.raises(TypeError):
        repo.commit({"outcome": OUTCOME_KILL_PENDING})


def test_list_recent_orders_newest_first_and_limits(engine):
    repo = SatelliteAuditRepository(engine)
    repo.commit(_row(created_at="2026-12-19T00:00:01+00:00", ts="2026-12-19T00:00:01+00:00"))
    repo.commit(_row(created_at="2026-12-19T00:00:02+00:00", ts="2026-12-19T00:00:02+00:00"))
    repo.commit(_row(created_at="2026-12-19T00:00:03+00:00", ts="2026-12-19T00:00:03+00:00"))

    recent = repo.list_recent(limit=2)
    assert [row.created_at for row in recent] == [
        "2026-12-19T00:00:03+00:00",
        "2026-12-19T00:00:02+00:00",
    ]
    everything = repo.list_recent()
    assert len(everything) == 3


def test_list_recent_default_limit_and_invalid_limit(engine):
    repo = SatelliteAuditRepository(engine)
    repo.commit(_row())
    assert len(repo.list_recent(limit=0)) == 1  # invalid limit falls back to 50
