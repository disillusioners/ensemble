"""PHASE 8 — the standing-duty classifier + the rolling one-shot fixture.

Assignment (§10.4): the classifier's ``LIVE(A)`` conjunct + ``liveness=proxy``
label, the three false positives (fired one-shot / wedged / errored), the
three carriers (C1/C2/C3) and the B1-only predicate ruling, and **P-7** — the
rolling one-shot + double-deferral fixture (the deferral bookkeeping lives on
the SCHEDULE row's JSON, so the release must touch the SCHEDULE row).

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlmodel import Session

from tests.unit._supersession_testkit import (
    make_engine,
    seed_instance,
    write_supersession_row,
)

NOW = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)


def _mapping(
    *,
    source_id: str,
    instance_id: str,
    bound_to_caller: bool = True,
    caller_instance_id: str | None = None,
    external_user_id: str | None = None,
):
    return SimpleNamespace(
        source_id=source_id,
        external_user_id=external_user_id if external_user_id is not None else source_id,
        agent_instance_id=instance_id,
        mapping_metadata={
            "bound_to_caller": bound_to_caller,
            "caller_instance_id": caller_instance_id or instance_id,
        },
    )


def _config_row(*, source_id: str, status: str = "running", enabled: bool = True, config=None):
    return SimpleNamespace(
        source_id=source_id,
        source_type="scheduler",
        enabled=enabled,
        status=SimpleNamespace(value=status),
        config=dict(config or {}),
    )


class _SourceRepo:
    def __init__(self, mappings, configs):
        self._mappings = list(mappings)
        self._configs = dict(configs)

    def list_instance_mappings_for_instance(self, instance_id):
        return [m for m in self._mappings if m.agent_instance_id == instance_id]

    def get_source_config(self, source_id):
        return self._configs.get(source_id)


class TestTheLiveAConjunct:
    def test_an_armed_live_c1_arm_is_standing_duty(self):
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [_mapping(source_id="arm-1", instance_id="inst-1")],
            {
                "arm-1": _config_row(
                    source_id="arm-1",
                    config={"chain": {"next": "arm-2"}, "recurrence": "once"},
                )
            },
        )
        result = classify_standing_duty("inst-1", source_repo=repo, now=NOW)

        assert result.standing_duty is True
        assert result.classification_unknown is False
        assert len(result.arms) == 1
        assert result.arms[0]["liveness"] == "proxy"
        assert result.arms[0]["binding_key"] == "arm-1:arm-1"

    def test_a_self_re_arming_one_shot_is_live_despite_recurrence_once(self):
        """§5.6.1 — ``recurrence`` is deliberately NOT read: a self-
        re-arming one-shot stores ``recurrence='once'``."""
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [_mapping(source_id="arm-1", instance_id="inst-1")],
            {"arm-1": _config_row(source_id="arm-1", config={"interval_seconds": 3600})},
        )
        assert classify_standing_duty("inst-1", source_repo=repo, now=NOW).standing_duty

    @pytest.mark.parametrize(
        "status,config,why",
        [
            # fired one-shot — no re-fire carrier at all
            ("running", {}, "fired one-shot"),
            # wedged — the row is not running/starting
            ("stopped", {"chain": {"next": "arm-2"}}, "wedged"),
            # errored — ``error`` is NOT live
            ("error", {"chain": {"next": "arm-2"}}, "errored"),
        ],
    )
    def test_the_three_false_positives_are_not_standing_duty(self, status, config, why):
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [_mapping(source_id="arm-1", instance_id="inst-1")],
            {"arm-1": _config_row(source_id="arm-1", status=status, config=config)},
        )
        result = classify_standing_duty("inst-1", source_repo=repo, now=NOW)
        assert result.standing_duty is False, why
        assert result.arms == ()

    def test_a_past_one_shot_beyond_the_lateness_cap_is_not_live(self):
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [_mapping(source_id="arm-1", instance_id="inst-1")],
            {
                "arm-1": _config_row(
                    source_id="arm-1",
                    config={
                        "run_at": (NOW - timedelta(hours=3)).isoformat(),
                        "interval_seconds": 3600,
                    },
                )
            },
        )
        assert (
            classify_standing_duty(
                "inst-1", source_repo=repo, now=NOW, lateness_cap=3600
            ).standing_duty
            is False
        )
        # the same arm with an UNLIMITED cap still fires
        assert (
            classify_standing_duty(
                "inst-1", source_repo=repo, now=NOW, lateness_cap=None
            ).standing_duty
            is True
        )


class TestTheB1OnlyPredicate:
    def test_the_c2_creator_key_is_not_a_carrier(self):
        """C2 is a NOTIFY carrier, never a fire carrier (§5.2)."""
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [_mapping(source_id="arm-1", instance_id="inst-1", bound_to_caller=False)],
            {"arm-1": _config_row(source_id="arm-1", config={"chain": {"next": "x"}})},
        )
        assert classify_standing_duty("inst-1", source_repo=repo, now=NOW).standing_duty is False

    def test_the_c3_per_fire_watch_key_shape_is_not_a_carrier(self):
        """C3 is the ``(schedule_id, external_user)`` per-fire watch — not
        the ``(sid, sid)`` self-alarm key shape."""
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [
                _mapping(
                    source_id="arm-1",
                    instance_id="inst-1",
                    external_user_id="someone-else",
                )
            ],
            {"arm-1": _config_row(source_id="arm-1", config={"chain": {"next": "x"}})},
        )
        assert classify_standing_duty("inst-1", source_repo=repo, now=NOW).standing_duty is False

    def test_an_arm_rebound_to_another_caller_is_never_claimed(self):
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [
                _mapping(
                    source_id="arm-1",
                    instance_id="inst-1",
                    caller_instance_id="other-live-instance",
                )
            ],
            {"arm-1": _config_row(source_id="arm-1", config={"chain": {"next": "x"}})},
        )
        assert classify_standing_duty("inst-1", source_repo=repo, now=NOW).standing_duty is False

    def test_a_non_scheduler_config_row_is_not_a_carrier(self):
        from daemon.services.supersession import classify_standing_duty

        row = _config_row(source_id="arm-1", config={"chain": {"next": "x"}})
        row.source_type = "discord"
        repo = _SourceRepo([_mapping(source_id="arm-1", instance_id="inst-1")], {"arm-1": row})
        assert classify_standing_duty("inst-1", source_repo=repo, now=NOW).standing_duty is False

    def test_a_disarmed_arm_is_not_standing_duty(self):
        from daemon.services.supersession import classify_standing_duty

        repo = _SourceRepo(
            [_mapping(source_id="arm-1", instance_id="inst-1")],
            {
                "arm-1": _config_row(
                    source_id="arm-1",
                    enabled=False,
                    config={"chain": {"next": "x"}},
                )
            },
        )
        assert classify_standing_duty("inst-1", source_repo=repo, now=NOW).standing_duty is False


class TestTheAdvisoryPosture:
    def test_an_unevaluable_predicate_is_unknown_never_no_arms(self):
        from daemon.services.supersession import classify_standing_duty

        class _Broken:
            def list_instance_mappings_for_instance(self, instance_id):
                raise RuntimeError("DB down (test double)")

        result = classify_standing_duty("inst-1", source_repo=_Broken(), now=NOW)
        assert result.standing_duty is False
        assert result.classification_unknown is True

    def test_the_skip_branch_writes_one_distinct_audit_row_and_no_tombstone(self):
        from daemon.repositories.instance_ops.models import InstanceOpsAudit
        from daemon.services.supersession import (
            ACTION_SUPERSEDE_SKIP,
            run_standing_duty_skip,
        )
        from sqlmodel import select

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")

        run_standing_duty_skip(
            predecessor_instance_id=predecessor,
            arms=({"source_id": "arm-1", "liveness": "proxy"},),
            binding_source_id="src-1",
            binding_external_user_id="user-1",
            engine=engine,
        )

        with Session(engine) as session:
            rows = session.exec(select(InstanceOpsAudit)).all()
        assert len(rows) == 1
        assert rows[0].action == ACTION_SUPERSEDE_SKIP == "instance_supersede_skip"
        assert rows[0].outcome == "committed"
        # NO tombstone — P stays alive and armed
        assert (
            len(
                session.exec(select(InstanceOpsAudit)).all()
            )
            == 1
        )


class TestP7TheRollingOneShotFixture:
    def _seed_schedule(self, engine, *, instance_id: str, source_id: str = "arm-1"):
        from daemon.repositories.source.models import (
            ExecutionStatus,
            InstanceMapping,
            ScheduleExecution,
            SourceConfig,
            SourceStatus,
        )

        with Session(engine) as session:
            session.add(
                SourceConfig(
                    source_id=source_id,
                    name="rolling-one-shot",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    config={"chain": {"next": "arm-2"}, "recurrence": "once"},
                )
            )
            session.add(
                InstanceMapping(
                    mapping_id=f"map-{source_id}",
                    source_id=source_id,
                    external_user_id=source_id,
                    agent_instance_id=instance_id,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={
                        "bound_to_caller": True,
                        "caller_instance_id": instance_id,
                    },
                )
            )
            session.add(
                ScheduleExecution(
                    execution_id=f"exec-{source_id}",
                    schedule_id=source_id,
                    instance_id=instance_id,
                    status=ExecutionStatus.DEFERRED.value,
                    triggered_at=NOW.isoformat(),
                )
            )
            session.commit()

    def test_the_double_deferral_fixture_lands_on_the_schedule_row(self):
        from daemon.repositories.source.repository import SQLModelSourceRepository

        engine = make_engine()
        instance_id = seed_instance(engine, status="running")
        self._seed_schedule(engine, instance_id=instance_id)
        repo = SQLModelSourceRepository(engine)

        first = repo.apply_scheduler_defer_state(
            "arm-1",
            count_delta=1,
            gen_delta=1,
            set_message_id="msg-1",
            set_since=NOW.isoformat(),
        )
        assert first["_defer_count"] == 1

        second = repo.apply_scheduler_defer_state("arm-1", count_delta=1)
        assert second["_defer_count"] == 2
        assert second["_defer_message_id"] == "msg-1"

    async def test_r13_clears_the_carrier_on_the_schedule_row(self):
        from daemon.repositories.source.models import ExecutionStatus, ScheduleExecution
        from daemon.repositories.source.repository import SQLModelSourceRepository
        from daemon.services.supersession_release import release_handle

        engine = make_engine()
        instance_id = seed_instance(engine, status="terminated")
        self._seed_schedule(engine, instance_id=instance_id)
        repo = SQLModelSourceRepository(engine)
        repo.apply_scheduler_defer_state(
            "arm-1",
            count_delta=1,
            gen_delta=1,
            set_message_id="msg-1",
            set_since=NOW.isoformat(),
        )
        repo.apply_scheduler_defer_state("arm-1", count_delta=1)

        outcomes = await release_handle("schedule_executions", instance_id, engine)
        assert outcomes and outcomes[0].status == "released"

        row = repo.get_source_config("arm-1")
        config = dict(row.config or {})
        assert config.get("_defer_message_id") is None
        assert config.get("_defer_since") is None
        assert int(config.get("_defer_count") or 0) == 0
        # the DEFERRED execution row is terminalized, not left pending
        with Session(engine) as session:
            execution = session.get(ScheduleExecution, "exec-arm-1")
        assert execution.status == ExecutionStatus.SKIPPED.value

    def test_a_superseded_target_is_not_reusable_by_the_scheduler(self):
        """The deferred fire must not land on a fenced target (B28/B41)."""
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.sources.adapters.scheduler import SchedulerAdapter

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        adapter = SchedulerAdapter.__new__(SchedulerAdapter)
        adapter._instance_repo = SQLModelInstanceRepository(engine=engine)

        assert adapter._instance_is_superseded(predecessor) is True
        assert adapter._instance_is_superseded(successor) is False
        assert adapter._instance_is_superseded(None) is False
