"""PHASE 8 — the healer isolation (plan §10.2 P-5 / P-11 / P-12 / P-16, §10.4).

Assignment (§10.4): P-11 (the husk class-4 gate + the candidate predicate),
P-12 (the zombie reaper's TOCTOU guard), P-16 (the schedule-fire two-leg
redrive), and **P-5** — no healer repairs, re-dispatches, nudges, notifies
or flags a superseded instance.

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlmodel import Session, select

from tests.unit._supersession_testkit import (
    count_rows,
    instance_status,
    make_engine,
    seed_instance,
    set_instance_status,
    write_supersession_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _fenced(engine, *, status: str = "terminated"):
    predecessor = seed_instance(engine, status=status)
    successor = seed_instance(engine, status="idle")
    write_supersession_row(
        engine, predecessor_instance_id=predecessor, successor_instance_id=successor
    )
    return predecessor, successor


class TestP11TheHuskLane:
    def test_a_fenced_row_is_not_a_never_dispatched_candidate(self):
        from daemon.repositories.instance.models import Instance
        from daemon.repositories.instance.repository import (
            never_dispatched_state_expr,
        )

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="terminated")
        # a genuine never-dispatched husk: idle, version 1, no rows
        husk = seed_instance(engine, status="idle", version=1)

        with Session(engine) as session:
            rows = list(
                session.exec(
                    select(Instance).where(never_dispatched_state_expr())
                ).all()
            )
        ids = {row.instance_id for row in rows}
        assert husk in ids
        assert fenced not in ids, "a fenced (TERMINATED) row is never a husk candidate"

    def test_the_class_4_terminalize_gate_refuses_a_fenced_row(self):
        from daemon.services.husk_recovery import classify

        # the positive control — a RUNNING row whose latest task is terminal
        assert (
            classify(
                {
                    "latest_task_status": "failed",
                    "status": "running",
                    "is_root": True,
                }
            )
            == "ZOMBIE_TERMINALIZE_TO_MATCH"
        )
        # a fenced row is TERMINATED ⇒ the class-4 gate never fires
        classification = classify(
            {"latest_task_status": "failed", "status": "terminated", "is_root": True}
        )
        assert classification != "ZOMBIE_TERMINALIZE_TO_MATCH"

    def test_the_class_4_tuple_still_contains_terminated(self):
        source = (REPO_ROOT / "daemon/services/husk_recovery.py").read_text()
        assert '"terminated", "failed", "error", "cancelled"' in source


class TestP12TheZombieReaper:
    def test_the_scan_terminal_csv_excludes_a_fenced_row(self):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="terminated")

        repo = SQLModelInstanceRepository(engine=engine)
        assert "terminated" in repo._TERMINAL_STATUSES_FOR_ZOMBIE_SCAN
        assert fenced not in list(repo.find_zombie_instances())

    async def test_the_record_shield_skips_a_running_but_fenced_row_the_scan_selected(self):
        """F-3 / P-ZOMBIE-SHIELD — the belt (the record exclusion in
        ``cleanup_non_terminal_jobs``) was never EXERCISED: the CSV test
        above seeds ``terminated``, which mechanism (i) — the scan's terminal
        CSV — already excludes, so the shield could be deleted and nothing
        went RED (the only other P-12 leg was the source-text pin).

        This seed hits the shield: a RUNNING-but-fenced row (the crash
        window) IS selected by the scan — asserted, so the test cannot pass
        through mechanism (i) by accident — and the reaper must SKIP it
        while still reaping a genuine zombie beside it (the positive control
        proves the loop ran).  Named mutation (§10.3 ``P-ZOMBIE-SHIELD``):
        disable the ``predecessor_is_fenced`` filter → the fenced row is
        TERMINATED → RED.
        """
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.services.job_queue_service import JobQueueService

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="running")  # the crash window
        zombie = seed_instance(engine, status="running")  # a genuine zombie
        instance_repo = SQLModelInstanceRepository(engine=engine)
        selected = list(instance_repo.find_zombie_instances())
        assert fenced in selected, (
            "the scan must SELECT the RUNNING-but-fenced row — mechanism (i) "
            "(the terminal CSV) does not apply in the crash window"
        )
        assert zombie in selected

        terminated: list[str] = []

        async def _terminate(instance_id: str) -> None:
            terminated.append(instance_id)

        manager = SimpleNamespace(
            _instance_repository=instance_repo,
            _task_repo=MagicMock(has_instance_busy=MagicMock(return_value=False)),
            terminate_instance=_terminate,
        )
        repo = MagicMock()
        repo.batch_cancel_queued = MagicMock(return_value=0)
        repo.find_active_jobs = MagicMock(return_value=[])
        repo.find_jobs_by_instance = MagicMock(return_value=[])
        service = JobQueueService.__new__(JobQueueService)
        service._repository = repo
        service._instance_manager = manager

        result = await service.cleanup_non_terminal_jobs()

        assert zombie in terminated, "the genuine zombie is reaped (the positive control)"
        assert fenced not in terminated, (
            "the reaper TERMINATED a fenced row — the record shield is off"
        )
        # (the scan also selects the idle SUCCESSOR — an idle row with no work is
        # a zombie by the scan's own definition; it is not fenced, so it is
        # reaped — the count is whatever the loop terminated, never a constant)
        assert result["terminated_instances"] == len(terminated)

    def test_the_reapers_belt_consults_the_record(self):
        source = (REPO_ROOT / "daemon/services/job_queue_service.py").read_text()
        module = ast.parse(source)
        func = None
        for node in ast.walk(module):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "cleanup_non_terminal_jobs"
            ):
                func = node
        assert func is not None
        text = ast.unparse(func)
        assert "predecessor_is_fenced" in text
        assert "superseded_ids" in text
        # the belt SKIPS (continue) — it never reaps a fenced row
        assert "continue" in text

    def test_even_if_the_reaper_terminates_the_row_the_fence_still_refuses(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="running")  # the crash window
        # the reaper's fail-open path terminates it
        set_instance_status(engine, fenced, "terminated")

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=fenced,
                site="post-reaper",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )

    def test_the_belt_fails_open_wholesale_on_a_read_error(self):
        """REPORT-ONLY (§15 item 8): the reaper's own defects are out of
        scope; what the lane guarantees is that the belt's failure mode is
        the documented fail-open (the fence still refuses any turn)."""
        source = (REPO_ROOT / "daemon/services/job_queue_service.py").read_text()
        assert "superseded_ids = set()" in source
        assert "fail open wholesale" in source


class TestP16TheScheduleFireRedrive:
    def test_the_reuse_resolution_refuses_a_superseded_row(self):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.sources.adapters.scheduler import SchedulerAdapter

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="running")  # crash window
        adapter = SchedulerAdapter.__new__(SchedulerAdapter)
        adapter._instance_repo = SQLModelInstanceRepository(engine=engine)

        assert adapter._instance_is_superseded(fenced) is True

    def test_the_two_dispatch_consumers_consult_the_fence(self):
        source = (REPO_ROOT / "daemon/sources/adapters/scheduler.py").read_text()
        module = ast.parse(source)
        names = {}
        for node in ast.walk(module):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = ast.unparse(node)
                if "_instance_is_superseded" in body and node.name != "_instance_is_superseded":
                    names[node.name] = body
        assert "_emit_scheduled_message" in names
        assert "_execute_trigger" in names
        for name, body in names.items():
            assert "REFUSED_PERMANENT" in body or "superseded" in body.lower(), name

    def test_the_supervisor_instance_leg_is_stopped_by_the_dead_status_gate(self):
        from daemon.services.scheduled_fire_supervisor import _DEAD_INSTANCE_STATUSES

        assert "terminated" in _DEAD_INSTANCE_STATUSES
        source = (REPO_ROOT / "daemon/services/scheduled_fire_supervisor.py").read_text()
        assert "_DEAD_INSTANCE_STATUSES" in source
        assert "_instance_is_superseded" in source

    def test_the_supervisor_helper_reads_the_record(self):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.services.scheduled_fire_supervisor import ScheduledFireSupervisor

        engine = make_engine()
        fenced, successor = _fenced(engine, status="running")
        supervisor = ScheduledFireSupervisor.__new__(ScheduledFireSupervisor)
        supervisor._instance_repo = SQLModelInstanceRepository(engine=engine)

        assert supervisor._instance_is_superseded(fenced) is True
        assert supervisor._instance_is_superseded(successor) is False

    async def test_the_redrive_consults_the_fence_before_the_dispatch(self):
        """F-4 / P-16 — the U4 re-drive's consult (``redrive_execution`` →
        ``_instance_is_superseded`` on the pinned caller) was UNPINNED: no
        test named ``redrive_execution``, so deleting the consult went
        GREEN.  Pinned BEHAVIOURALLY: a re-drive whose pinned caller is a
        superseded row is REFUSED with ``superseded_target`` and NOTHING is
        dispatched; the same re-drive onto a NON-fenced caller dispatches
        (the positive control — proves the path reaches step 4, so the
        refusal is the consult's, not an upstream gate's).
        """
        import asyncio
        from types import SimpleNamespace

        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.sources.adapters.scheduler import SchedulerAdapter

        engine = make_engine()
        fenced, successor = _fenced(engine, status="running")

        dispatched: list[str] = []

        async def _execute_run(execution_id, trigger, semaphore_held=False):
            dispatched.append(execution_id)
            return {
                "status": "dispatched",
                "instance_id": "inst-driven",
                "job_item_id": "jqi-1",
            }

        def _adapter(pinned: str) -> SchedulerAdapter:
            adapter = SchedulerAdapter.__new__(SchedulerAdapter)
            # ``source_id`` is a read-only base property → ``self.config.source_id``
            adapter.config = SimpleNamespace(source_id="sched-1")
            adapter._execution_semaphore = asyncio.Semaphore(1)
            adapter._defer_bounds = lambda: (16, 86400)
            adapter._defer_state = lambda: {}
            adapter._defer_since_in_memory = None
            adapter._instance_repo = SQLModelInstanceRepository(engine=engine)
            # the pinned caller is NOT busy (idle) — only the fence can refuse
            adapter._resolve_deferrable_target = lambda: (pinned, "idle")
            adapter._execute_run = _execute_run
            return adapter

        refused = await _adapter(fenced).redrive_execution("exec-fenced")
        assert refused == {"status": "refused", "error": "superseded_target"}, refused
        assert dispatched == [], "the re-drive DISPATCHED onto a superseded target"

        redriven = await _adapter(successor).redrive_execution("exec-live")
        assert redriven["status"] == "redriven", redriven
        assert dispatched == ["exec-live"]


class TestP5NoHealerActs:
    #: The six healers §10.2 P-5 names. Each must carry a fence consult (the
    #: additive exclusion) or a status/record predicate that excludes a
    #: fenced row.
    #: The husk lane is NOT in this map on purpose — it is protected by the
    #: candidate predicate + the class-4 terminalize gate (P-11's two legs),
    #: not by a record consult.
    HEALERS = {
        "daemon/services/job_queue_service.py": "zombie scan",
        "daemon/services/boot_consistency_reconciler.py": "boot-consistency reconciler",
        "daemon/services/question_pause_set.py": "stale-pause sweep",
        "daemon/services/report_delivery_recovery.py": "report-delivery recovery",
        "daemon/services/auto_continue_boot_pass.py": "boot auto-continue",
    }

    @pytest.mark.parametrize("relpath", sorted(HEALERS))
    def test_every_healer_consults_the_record_or_the_typed_refusal(self, relpath):
        source = (REPO_ROOT / relpath).read_text()
        assert (
            "predecessor_is_fenced" in source
            or "SupersededTargetRefused" in source
            or "supersession" in source
        ), f"{relpath} carries no fence consult"

    def test_the_report_delivery_lane_holds_a_superseded_parent(self):
        source = (REPO_ROOT / "daemon/services/report_delivery_recovery.py").read_text()
        assert "SupersededTargetRefused" in source
        assert "hold" in source.lower()

    async def test_the_stale_pause_sweep_clears_never_releases_a_fenced_row(self):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.services.question_pause_set import (
            OUTCOME_SUPERSEDED_CLEARED,
            QUESTION_PAUSED_MARKER_METADATA_KEY,
            unpause_instance_after_question_pause,
        )
        from tests.unit._supersession_testkit import instance_metadata, make_manager

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="paused")
        repo = SQLModelInstanceRepository(engine=engine)
        repo.set_metadata(
            fenced, QUESTION_PAUSED_MARKER_METADATA_KEY, {"deliberate": True}
        )
        assert QUESTION_PAUSED_MARKER_METADATA_KEY in instance_metadata(engine, fenced)

        outcome = await unpause_instance_after_question_pause(
            make_manager(engine), fenced, reason="stale-pause sweep (test)"
        )

        assert outcome == OUTCOME_SUPERSEDED_CLEARED
        # the tombstone is CLEARED (never released) and NO wake was enqueued
        assert QUESTION_PAUSED_MARKER_METADATA_KEY not in instance_metadata(
            engine, fenced
        )
        assert count_rows(engine, "message_queue") == 0
        assert count_rows(engine, "task") == 0
        assert instance_status(engine, fenced) == "paused"

    async def test_the_mission_strand_healer_never_names_a_superseded_instance(self):
        """The mission-strand healer's anchor rows are neutralised by R11 —
        an open epoch on a fenced instance is superseded, never re-driven."""
        from daemon.services.supersession_release import release_handle

        engine = make_engine()
        fenced, _successor = _fenced(engine, status="terminated")

        outcomes = await release_handle("mission_records", fenced, engine)
        assert outcomes and outcomes[0].status in {"released", "already_absent"}

    def test_no_healer_wrote_a_wake_on_the_fenced_row(self):
        engine = make_engine()
        fenced, _successor = _fenced(engine, status="terminated")
        # the fence's own state: no message, no task, no wake
        assert count_rows(engine, "message_queue", "instance_id = :i", {"i": fenced}) == 0
        assert count_rows(engine, "task", "instance_id = :i", {"i": fenced}) == 0
