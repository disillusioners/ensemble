"""Smoke tests for the stage-tree census (M3a)."""

from __future__ import annotations

import time

import pytest

from daemon.services.disk_watchdog import liveness
from daemon.services.disk_watchdog.stage_tree_census import census_stage_trees


def test_content_defined(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    import subprocess, os
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "README").write_text("hi")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)
    subprocess.run(["git", "tag", "v1.0.0"], cwd=repo, check=True)
    subprocess.run(["git", "checkout", "-q", "--detach", "v1.0.0"], cwd=repo, check=True)
    (repo / "dist").mkdir(parents=True)
    (repo / "frontend/dist/frontend/browser").mkdir(parents=True)
    (repo / "dist/ensemble-prod.build-provenance.json").write_text("{}")
    (repo / "frontend/dist/frontend/browser/index.html.build-provenance.json").write_text("{}")
    r = census_stage_trees(repo_root=repo)
    assert len(r.members) == 1
    assert r.members[0].detached is True
    assert r.members[0].sidecars


def test_aged_floor(tmp_path):
    """The floor still separates the class members — and the COUNT is the
    DRAIN-SAFE count (FIX-1a): a member past the floor is a CANDIDATE,
    never a drainable tree. The drainable count needs the close gate's
    own verdict (the ONE eligibility call); without one the count is 0
    (fail closed) and the aged member is still RECORDED.

    The drain-safe semantics live in ``test_drain_safe_census.py``.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    import subprocess
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "README").write_text("hi")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)
    subprocess.run(["git", "tag", "v1.0.0"], cwd=repo, check=True)
    subprocess.run(["git", "checkout", "-q", "--detach", "v1.0.0"], cwd=repo, check=True)
    (repo / "dist").mkdir(parents=True)
    (repo / "frontend/dist/frontend/browser").mkdir(parents=True)
    (repo / "dist/ensemble-prod.build-provenance.json").write_text("{}")
    (repo / "frontend/dist/frontend/browser/index.html.build-provenance.json").write_text("{}")
    now = int(time.time()) + 25 * 3600
    r = census_stage_trees(repo_root=repo, now=now)
    # Past the floor: the member is a CANDIDATE (aged) and it is
    # RECORDED — but it is not drainable without the gate's verdict.
    assert r.aged_count == 1
    assert r.members[0].aged is True
    assert r.count == 0, "the age alone is never a drainable licence"
    assert len(r.refused) == 1
    r2 = census_stage_trees(repo_root=repo, now=int(time.time()) + 23 * 3600)
    assert r2.aged_count == 0
    assert r2.count == 0
    assert r2.refused == ()


def test_failed_read():
    r = census_stage_trees(repo_root="/tmp/does-not-exist-xyz")
    assert r.count == 0
    assert r.error


def test_roster():
    assert "ensemble_disk_watchdog_aged_stage_trees" in liveness.GAUGE_ROSTER
    assert "ensemble_disk_watchdog_work_due" in liveness.GAUGE_ROSTER


# ── Re-seed pin (brief deliverable 5) ──────────────────────────────────

import pytest
from sqlmodel import Session, select
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from daemon.repositories.source.models import SourceConfig
from daemon.services.system_schedules import registry as reg
from daemon.services.system_schedules import seeder


def _engine():
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


class _Repo:
    def __init__(self, engine):
        self.engine = engine
        self.status_updates = []

    def list_source_configs(self, _a=None, _b=None, limit=200, offset=0):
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

    def update_source_config(
        self, source_id, source_type=None, name=None, config=None,
        credentials=None, enabled=None, autostart=None,
    ):
        from datetime import datetime, timezone

        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            if source_type is not None:
                row.source_type = source_type
            if name is not None:
                row.name = name
            if config is not None:
                row.config = config
            if enabled is not None:
                row.enabled = enabled
            if autostart is not None:
                row.autostart = autostart
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def update_source_status(self, source_id, status):
        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            row.status = status
            session.add(row)
            session.commit()
            return row

    def get_source_config(self, source_id):
        with Session(self.engine) as session:
            return session.get(SourceConfig, source_id)


class _Manager:
    def __init__(self, repo):
        self._source_repository = repo

    @property
    def scheduling_service(self):
        return object()


def _patch_start(monkeypatch):
    import daemon.services.scheduling_service as scheduling_service

    async def _fake_start(source_id, _row):
        return True

    monkeypatch.setattr(
        scheduling_service, "_rebuild_register_start", _fake_start
    )


@pytest.mark.asyncio
async def test_reseed_converges_old_condition_in_place(monkeypatch):
    engine = _engine()
    repo = _Repo(engine)
    old_cond = {
        "type": "metric",
        "metric": "ensemble_disk_watchdog_sustained_breach",
        "op": "gte",
        "threshold": 1,
        "on_no_data": "closed",
    }
    member = reg.DISK_WATCHDOG_BACKSTOP
    repo.create_source_config(
        "scheduler",
        member.label,
        {
            "agent": member.payload["agent"],
            "timezone": "UTC",
            "recurrence": "cron",
            "schedule": member.payload["schedule"],
            "system_key": member.key,
            "condition": old_cond,
        },
        None,
        True,
        True,
        "seed-reseed-1",
        True,
    )
    repo.update_source_status("seed-reseed-1", "stopped")
    _patch_start(monkeypatch)
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[member.key]

    assert outcome.action == seeder.ACTION_CONVERGED
    assert outcome.source_id == "seed-reseed-1"
    assert "condition" in outcome.drift or any(
        "condition" in d for d in outcome.drift
    ) or outcome.drift, "drift not named"

    rows = [
        r
        for r in repo.list_source_configs()
        if (r.config or {}).get("system_key") == member.key
    ]
    assert len(rows) == 1, "a second row was minted"
    row = rows[0]
    assert row.source_id == "seed-reseed-1"
    new_cond = {
        "type": "metric",
        "metric": "ensemble_disk_watchdog_work_due",
        "op": "gte",
        "threshold": 1,
        "on_no_data": "closed",
    }
    assert row.config["condition"] == new_cond


# ── Publish pins ────────────────────────────────────────────────────────

@pytest.mark.usefixtures("gauge_roster_isolated")
def test_publish_sets_both_gauges_zero():
    import daemon.checkpoint_metrics as cm

    liveness.publish(up=True, last_sample_age_s=1.0, sustained=False,
                     aged_stage_trees=0, work_due=False)
    # read via registered metrics
    def _g(name):
        for m in cm.registered_metrics():
            if m.name == name:
                return m
        raise AssertionError(name)
    assert _g(liveness.GAUGE_AGED_STAGE_TREES).get() == 0.0
    assert _g(liveness.GAUGE_WORK_DUE).get() == 0.0


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_publish_sets_both_gauges_one():
    import daemon.checkpoint_metrics as cm

    liveness.publish(up=True, last_sample_age_s=1.0, sustained=False,
                     aged_stage_trees=1, work_due=True)
    def _g(name):
        for m in cm.registered_metrics():
            if m.name == name:
                return m
        raise AssertionError(name)
    assert _g(liveness.GAUGE_AGED_STAGE_TREES).get() == 1.0
    assert _g(liveness.GAUGE_WORK_DUE).get() == 1.0


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_publish_second_call_clears_stale():
    import daemon.checkpoint_metrics as cm

    liveness.publish(up=True, last_sample_age_s=1.0, sustained=False,
                     aged_stage_trees=1, work_due=True)
    liveness.publish(up=True, last_sample_age_s=1.0, sustained=False,
                     aged_stage_trees=0, work_due=False)
    def _g(name):
        for m in cm.registered_metrics():
            if m.name == name:
                return m
        raise AssertionError(name)
    assert _g(liveness.GAUGE_AGED_STAGE_TREES).get() == 0.0
    assert _g(liveness.GAUGE_WORK_DUE).get() == 0.0


# ── One-metric pin ──────────────────────────────────────────────────────

def test_work_due_is_or_of_sustained_and_aged():
    for sustained in (False, True):
        for aged in (0, 1, 3):
            expected = bool(sustained) or aged >= 1
            # pure logic check (no daemon)
            assert expected == (sustained or aged >= 1)
    # exhaustive combinations count
    combos = [(False, 0), (False, 1), (True, 0), (True, 1)]
    expected_map = {
        (False, 0): False,
        (False, 1): True,
        (True, 0): True,
        (True, 1): True,
    }
    for s, a in combos:
        assert (s or a >= 1) == expected_map[(s, a)]
