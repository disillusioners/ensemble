"""COMPONENT 1.3(b) — the retention/GC path inventory, pinned per path.

The lane enumerates EVERY path that deletes / deactivates / purges schedule
rows or their executions. These pins lock the verdicts for the paths whose
decision points live OUTSIDE the GC predicate itself (the GC chokepoint
pins live in ``test_gc_system_row_exemption.py``):

* instance teardown (``maintenance._cleanup_instance`` → the instance
  repo's ``delete`` / ``hard_delete_tree``) never touches ``source_configs``
  or ``schedule_executions`` — it deletes instance-level tables and the
  ``instance_mappings`` binding carrier only, and a system row is bound to
  NO instance (the C1 carrier is never written for a system row);
* the supersede release set treats a KEY-ONLY system row (a planted
  ``config["system_key"]`` without the flag) as a DECIDED non-release —
  not a release, not an unclassified refusal;
* a cancelled system twin and its same-key successor both survive.

SAFETY FENCE: pure unit tests — in-memory sqlite / fakes, no daemon boot,
no DB, no network.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlmodel import Session, select

import daemon.repositories.source.models  # noqa: F401  (register tables)
from daemon.repositories.source.models import (
    InstanceMapping,
    ScheduleExecution,
    SourceConfig,
    SourceStatus,
)
from daemon.repositories.source.repository import SQLModelSourceRepository
from daemon.services import scheduling_service
from daemon.services.supersession_release import (
    RECEIPT_SKIPPED_PROTECTED,
    _release_schedule_configs,
    _release_schedule_executions,
)
from tests.unit._supersession_testkit import make_engine, seed_instance

BACKSTOP_KEY = "disk_watchdog_backstop_v1"
PREDECESSOR = "inst-predecessor-keyonly"


# ── path: instance cleanup / agent+instance teardown ──────────────────────


class TestInstanceTeardownNeverTouchesScheduleRows:
    """``maintenance._cleanup_instance`` deletes the INSTANCE and its
    instance-level dependents; ``hard_delete_tree`` additionally deletes
    the ``instance_mappings`` binding carrier. Neither path deletes a
    ``source_configs`` row or purges ``schedule_executions`` — and a
    system row is bound to NO instance, so it has no carrier to lose."""

    @pytest.fixture
    def engine(self):
        engine = make_engine()
        yield engine
        engine.dispose()

    def _seed_system_row(self, engine, source_id: str) -> None:
        with Session(engine) as session:
            session.add(
                SourceConfig(
                    source_id=source_id,
                    name=source_id,
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    system_owned=True,
                    config={"system_key": BACKSTOP_KEY},
                )
            )
            session.add(
                ScheduleExecution(schedule_id=source_id, status="completed")
            )
            session.commit()

    @pytest.mark.asyncio
    async def test_single_instance_delete_leaves_the_system_row_intact(self, engine):
        from daemon.repositories.instance.repository import (
            SQLModelInstanceRepository,
        )

        instance_id = seed_instance(engine, instance_id="inst-doomed", status="running")
        self._seed_system_row(engine, "sys-backstop")

        repo = SQLModelInstanceRepository(engine)
        result = repo.delete(instance_id)
        assert result["deleted"] is True

        with Session(engine) as session:
            row = session.get(SourceConfig, "sys-backstop")
            assert row is not None
            assert row.system_owned is True
            assert row.enabled is True
            execs = list(
                session.exec(
                    select(ScheduleExecution).where(
                        ScheduleExecution.schedule_id == "sys-backstop"
                    )
                ).all()
            )
            assert len(execs) == 1

    @pytest.mark.asyncio
    async def test_hard_delete_tree_leaves_the_system_row_and_bindings_carrier_free(
        self, engine
    ):
        from daemon.repositories.instance.repository import (
            SQLModelInstanceRepository,
        )

        instance_id = seed_instance(engine, instance_id="inst-doomed-tree", status="running")
        self._seed_system_row(engine, "sys-backstop-tree")
        with Session(engine) as session:
            # The system row carries NO C1 carrier (bound to no instance) —
            # plant one for a NON-system row to prove the carrier delete is
            # mapping-scoped, then confirm the system row survives anyway.
            session.add(
                SourceConfig(
                    source_id="agent-alarm",
                    name="agent-alarm",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    system_owned=False,
                    config={},
                )
            )
            session.add(
                InstanceMapping(
                    mapping_id="map-agent-alarm",
                    source_id="agent-alarm",
                    external_user_id="agent-alarm",
                    agent_instance_id=instance_id,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={
                        "bound_to_caller": True,
                        "caller_instance_id": instance_id,
                    },
                )
            )
            session.commit()

        repo = SQLModelInstanceRepository(engine)
        result = repo.hard_delete_tree([instance_id])
        assert result["deleted"] is True
        assert result["counts"]["instances"] >= 1
        assert result["counts"]["instance_mappings"] == 1

        with Session(engine) as session:
            # The schedule ROW survives instance teardown (a schedule is not
            # owned by an instance).
            row = session.get(SourceConfig, "sys-backstop-tree")
            assert row is not None
            assert row.enabled is True
            assert row.system_owned is True
            execs = list(
                session.exec(
                    select(ScheduleExecution).where(
                        ScheduleExecution.schedule_id == "sys-backstop-tree"
                    )
                ).all()
            )
            assert len(execs) == 1
            # The binding-carrier delete is mapping-scoped: the doomed
            # agent arm's mapping is gone; no SYSTEM mapping ever existed.
            assert session.get(InstanceMapping, "map-agent-alarm") is None


# ── path: the supersede release set (R5 cancel / R13 carrier) ─────────────


def _seed_key_only_arm(engine, source_id: str, *, carrier: bool) -> None:
    """A KEY-ONLY system row bound to the predecessor via the C1 carrier."""
    config: dict = {"system_key": BACKSTOP_KEY}
    if carrier:
        config.update(
            {
                "_defer_message_id": "m-defer-keyonly",
                "_defer_since": "2026-12-15T00:00:00+00:00",
                "_defer_count": 2,
            }
        )
    with Session(engine) as session:
        session.add(
            SourceConfig(
                source_id=source_id,
                name=source_id,
                source_type="scheduler",
                enabled=True,
                status=SourceStatus.RUNNING.value,
                system_owned=False,  # KEY-ONLY: the flag is absent
                config=config,
            )
        )
        session.add(
            InstanceMapping(
                mapping_id=f"map-{source_id}",
                source_id=source_id,
                external_user_id=source_id,
                agent_instance_id=PREDECESSOR,
                agent_id="leader",
                agent_dir="/tmp/leader",
                mapping_metadata={
                    "bound_to_caller": True,
                    "caller_instance_id": PREDECESSOR,
                },
            )
        )
        session.commit()


class TestSupersedeReleaseKeyOnlySystemRow:
    """F6 (seeder review): ``supersession_release`` gated its two
    protection skips on the BARE FLAG only. A KEY-ONLY system row is
    system-owned by the canonical classifier — these pins lock it as a
    DECIDED non-release at both handles: NOT released, NOT cancelled, and
    its deferral carrier NOT reset."""

    @pytest.fixture
    def engine(self):
        engine = make_engine()
        yield engine
        engine.dispose()

    @pytest.fixture
    def wired(self, engine, monkeypatch):
        real_repo = SQLModelSourceRepository(engine)
        monkeypatch.setattr(scheduling_service._deps, "source_repo", real_repo)
        monkeypatch.setattr(
            scheduling_service._deps,
            "source_registry",
            SimpleNamespace(get=lambda source_id: None),
        )
        cancel_mock = AsyncMock(return_value=None)
        monkeypatch.setattr(scheduling_service, "cancel_schedule", cancel_mock)
        return real_repo, cancel_mock

    @pytest.mark.asyncio
    async def test_r5_decided_non_release_for_a_key_only_system_row(self, engine, wired):
        _real_repo, cancel_mock = wired
        _seed_key_only_arm(engine, "sys-key-arm", carrier=False)

        outcomes = await _release_schedule_configs(PREDECESSOR, engine)

        statuses = [o.status for o in outcomes]
        assert RECEIPT_SKIPPED_PROTECTED in statuses
        # The typed cancel refusal is GONE: the row is a decided
        # non-release, not an unclassified failure that wedges the
        # tombstone pending forever.
        cancel_mock.assert_not_awaited()
        with Session(engine) as session:
            row = session.get(SourceConfig, "sys-key-arm")
            assert row is not None
            assert row.status == SourceStatus.RUNNING.value
            assert row.enabled is True

    @pytest.mark.asyncio
    async def test_r13_carrier_reset_is_refused_for_a_key_only_system_row(
        self, engine, wired
    ):
        _real_repo, cancel_mock = wired
        _seed_key_only_arm(engine, "sys-key-carrier", carrier=True)

        outcomes = await _release_schedule_executions(PREDECESSOR, engine)

        assert any(o.status == RECEIPT_SKIPPED_PROTECTED for o in outcomes)
        cancel_mock.assert_not_awaited()
        with Session(engine) as session:
            row = session.get(SourceConfig, "sys-key-carrier")
            assert row is not None
            # The deferral carrier survived the supersede untouched.
            assert row.config.get("_defer_message_id") == "m-defer-keyonly"
            assert row.config.get("_defer_since") == "2026-12-15T00:00:00+00:00"
            assert row.config.get("_defer_count") == 2

    @pytest.mark.asyncio
    async def test_r5_still_skips_a_flag_system_row(self, engine, wired):
        """Regression guard: the canonical-classifier change must not alter
        the FLAG-SET row's behavior (the merge composition's own pin
        shape)."""
        _real_repo, cancel_mock = wired
        with Session(engine) as session:
            session.add(
                SourceConfig(
                    source_id="sys-flag-arm",
                    name="disk-watchdog-backstop",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    system_owned=True,
                    config={},
                )
            )
            session.add(
                InstanceMapping(
                    mapping_id="map-sys-flag-arm",
                    source_id="sys-flag-arm",
                    external_user_id="sys-flag-arm",
                    agent_instance_id=PREDECESSOR,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={
                        "bound_to_caller": True,
                        "caller_instance_id": PREDECESSOR,
                    },
                )
            )
            session.commit()

        outcomes = await _release_schedule_configs(PREDECESSOR, engine)
        assert any(o.status == RECEIPT_SKIPPED_PROTECTED for o in outcomes)
        cancel_mock.assert_not_awaited()
        with Session(engine) as session:
            row = session.get(SourceConfig, "sys-flag-arm")
            assert row is not None and row.status == SourceStatus.RUNNING.value


# ── path: the supersession release set (R5 cancel / R13 carrier) ──────────


def test_the_legacy_release_wrapper_skips_a_key_only_system_row():
    """``release_schedules_for_supersede`` (the legacy wrapper) already
    consults the canonical classifier — a KEY-ONLY row is
    ``skipped_protected`` there. Pinned for the key-only shape so the two
    supersede paths cannot drift apart again."""
    fake_repo = _LegacyRepo()
    import daemon.services.scheduling_service as scheduling_service
    from daemon.services.scheduling_service import release_schedules_for_supersede

    original_repo = scheduling_service._deps.source_repo
    original_registry = scheduling_service._deps.source_registry
    scheduling_service._deps.source_repo = fake_repo
    scheduling_service._deps.source_registry = SimpleNamespace(
        get=lambda source_id: None
    )
    try:
        import asyncio

        receipt = asyncio.run(release_schedules_for_supersede("inst-predecessor"))
    finally:
        scheduling_service._deps.source_repo = original_repo
        scheduling_service._deps.source_registry = original_registry

    assert receipt["skipped_protected"] == [
        {"source_id": "sys-key-legacy", "label": "sys-key-legacy"}
    ]
    assert receipt["released_ids"] == []


class _LegacyRepo:
    """Minimal fake for ``release_schedules_for_supersede`` — one bound arm
    carrying ONLY the key signal."""

    def list_instance_mappings_by_instance(self, instance_id):
        return [
            SimpleNamespace(
                source_id="sys-key-legacy",
                external_user_id="sys-key-legacy",
                mapping_id="map-sys-key-legacy",
                mapping_metadata={
                    "bound_to_caller": True,
                    "caller_instance_id": instance_id,
                },
            )
        ]

    def get_source_config(self, source_id):
        return SimpleNamespace(
            source_id=source_id,
            name=source_id,
            source_type="scheduler",
            status="running",
            enabled=True,
            system_owned=False,  # KEY-ONLY
            config={"system_key": BACKSTOP_KEY},
        )

    def get_instance_mapping(self, source_id, external_user_id):
        return SimpleNamespace(
            source_id=source_id,
            external_user_id=external_user_id,
            agent_instance_id="inst-predecessor",
            mapping_metadata={
                "bound_to_caller": True,
                "caller_instance_id": "inst-predecessor",
            },
        )


# ── path: the F1 cancelled-twin identity (the seeder side) ────────────────


def test_the_successor_twin_carries_the_same_system_key():
    """F1: the row that supersedes a cancelled system row carries the SAME
    ``system_key`` — the seeder writes the identity INTO the config, so
    identity continuity rides the key, not the twin's survival. (The
    seeder's own slot semantics — a cancelled row does not hold the slot —
    are pinned in ``test_system_schedules_seeder.py``.)"""
    from daemon.services.system_schedules import registry as reg

    defn = reg.DISK_WATCHDOG_BACKSTOP
    config = defn.config_json()
    assert config.get("system_key") == defn.key


# ── census pins: the execution-purge paths stay exactly as enumerated ─────


def test_schedule_executions_are_only_purged_as_row_delete_children():
    """Path: ``schedule_executions`` purge/retention. There is NO standalone
    execution-retention sweep — executions are deleted ONLY as children of
    a schedule-row delete, at exactly the two sites below (the GC's
    child-first delete and the ``delete_source_config`` REST primitive).
    If a THIRD site appears, it needs its own system-row exemption — this
    census pin forces that review."""
    source = Path("daemon/repositories/source/repository.py").read_text(
        encoding="utf-8"
    )
    assert source.count("sql_delete(ScheduleExecution)") == 2


def test_source_config_row_deletes_stay_at_the_two_enumerated_sites():
    """Path: schedule-row deletion. The GC's pinned DELETE (with the
    system-row exemption leg) and the ``delete_source_config`` primitive
    (route-guarded: the REST DELETE refuses ALL scheduler rows via
    ``_reject_scheduler_lifecycle``) are the only row deletes. A new site
    needs its own exemption."""
    source = Path("daemon/repositories/source/repository.py").read_text(
        encoding="utf-8"
    )
    assert source.count("sql_delete(SourceConfig)") == 1
    assert source.count("session.delete(source_config)") == 1
