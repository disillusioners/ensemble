"""PHASE 8 — the reconcile (plan §9, §10.2 P-4 / P-10 / P-13, §10.4).

Assignment (§10.4): P-4 (the boot half heals, INCLUDING step 2b's CAS
re-point from the record), the ``pending``-row-never-settles case, the
periodic tick, P-13 (the swallowed-terminate path is healable), and **P-10**
(the boot auto-continue RELEASE-GATE property).

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlmodel import Session

from tests.unit._supersession_testkit import (
    count_rows,
    instance_status,
    make_engine,
    make_manager,
    seed_instance,
    write_supersession_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)


def _seed_binding(engine, *, source_id="src-1", external_user_id="user-1", instance_id):
    from daemon.repositories.source.models import InstanceMapping

    with Session(engine) as session:
        session.add(
            InstanceMapping(
                mapping_id=f"map-{source_id}-{external_user_id}",
                source_id=source_id,
                external_user_id=external_user_id,
                agent_instance_id=instance_id,
                agent_id="leader",
                agent_dir="/tmp/leader",
                mapping_metadata={},
            )
        )
        session.commit()


def _queue_row(engine, *, instance_id: str, message_id: str, source: str):
    from daemon.repositories.message_queue.models import MessageQueue, MessageStatus

    with Session(engine) as session:
        session.add(
            MessageQueue(
                message_id=message_id,
                instance_id=instance_id,
                content="queued before T",
                source=source,
                type="human",
                status=MessageStatus.READY.value,
                priority=0,
            )
        )
        session.commit()


class TestP4TheBootHalfHeals:
    async def test_the_boot_half_applies_the_release_set_and_settles_the_row(self):
        from daemon.services.supersession_reconcile import sweep_pending_supersessions

        engine = make_engine()
        # P is TERMINATED — invisible to every other boot pass (§9.2 Reason 1)
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, instance_id=predecessor)
        _queue_row(engine, instance_id=predecessor, message_id="m1", source="scheduler")
        record_id = write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
        )

        manager = make_manager(engine)
        digest = await sweep_pending_supersessions(
            manager, boot_epoch="epoch-1", pass_kind="boot", engine=engine
        )

        assert digest["pending_found"] == 1
        assert digest["processed"] == 1
        assert digest["committed"] == 1, digest
        assert digest["degraded"] is False

        from tests.unit._supersession_testkit import supersession_row

        row = supersession_row(engine, predecessor)
        assert row.status == "committed"
        assert row.settled_at
        # the receipt is COMPLETE — one entry per handle
        assert row.released_handles and len(row.released_handles) >= 17
        # step 2b: the binding names the SUCCESSOR, not the fenced predecessor
        from daemon.repositories.source.repository import SQLModelSourceRepository

        mapping = SQLModelSourceRepository(engine).get_instance_mapping("src-1", "user-1")
        assert mapping.agent_instance_id == successor
        # the machine row was released (dropped, counted)
        assert count_rows(engine, "message_queue", "instance_id = :i", {"i": predecessor}) == 0

    async def test_step_2b_is_idempotent_when_the_binding_already_moved(self):
        from daemon.repositories.source.repository import SQLModelSourceRepository
        from daemon.services.supersession_reconcile import reconcile_pending_supersession
        from tests.unit._supersession_testkit import supersession_row

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, instance_id=successor)  # already re-pointed
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        record = supersession_row(engine, predecessor)

        outcome = await reconcile_pending_supersession(
            record, manager=make_manager(engine), engine=engine, pass_kind="boot"
        )

        assert outcome["outcome"] == "committed"
        assert SQLModelSourceRepository(engine).get_instance_mapping(
            "src-1", "user-1"
        ).agent_instance_id == successor

    async def test_the_heal_reruns_the_p_scoped_teardown_to_terminated(self):
        from daemon.services.supersession_reconcile import reconcile_pending_supersession
        from tests.unit._supersession_testkit import supersession_row

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")  # crash window
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, instance_id=predecessor)
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        record = supersession_row(engine, predecessor)

        outcome = await reconcile_pending_supersession(
            record, manager=make_manager(engine), engine=engine, pass_kind="boot"
        )

        assert outcome["teardown_rerun"] is True
        assert instance_status(engine, predecessor) == "terminated"
        assert outcome["outcome"] == "committed"

    async def test_a_settled_record_is_never_re_healed(self):
        from daemon.services.supersession_reconcile import reconcile_pending_supersession
        from tests.unit._supersession_testkit import supersession_row

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
            status="committed",
            settled_at=NOW.isoformat(),
        )
        record = supersession_row(engine, predecessor)

        outcome = await reconcile_pending_supersession(
            record, manager=make_manager(engine), engine=engine
        )
        assert outcome["outcome"] == "skipped"


class TestThePendingRowNeverSettles:
    async def test_a_transient_failure_leaves_the_row_pending_for_the_next_pass(self):
        from daemon.services.supersession_reconcile import reconcile_pending_supersession
        from tests.unit._supersession_testkit import supersession_row

        engine = make_engine()
        # still RUNNING ⇒ the heal re-runs the teardown, which fails
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        record = supersession_row(engine, predecessor)

        async def _boom(_instance_id: str) -> None:
            raise RuntimeError("teardown still failing (test double)")

        outcome = await reconcile_pending_supersession(
            record,
            manager=make_manager(engine),
            engine=engine,
            teardown_fn=_boom,
            now=NOW,
        )
        assert outcome["outcome"] in {"retry", "error"}
        assert supersession_row(engine, predecessor).status == "pending"

    async def test_an_expired_row_settles_error_so_nothing_is_pending_forever(self):
        from daemon.services.supersession_reconcile import (
            PENDING_ERROR_AFTER_SECONDS,
            reconcile_pending_supersession,
        )
        from tests.unit._supersession_testkit import supersession_row

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        record = supersession_row(engine, predecessor)

        async def _boom(_instance_id: str) -> None:
            raise RuntimeError("permanent failure (test double)")

        outcome = await reconcile_pending_supersession(
            record,
            manager=make_manager(engine),
            engine=engine,
            teardown_fn=_boom,
            # the row was created "now"; the pass clock is an hour+ later
            now=datetime.now(timezone.utc)
            + timedelta(seconds=PENDING_ERROR_AFTER_SECONDS + 60),
        )
        assert outcome["outcome"] == "error"
        assert supersession_row(engine, predecessor).status == "error"

    async def test_the_periodic_tick_skips_a_young_record(self):
        from daemon.services.supersession_reconcile import (
            TICK_MIN_RECORD_AGE_SECONDS,
            sweep_pending_supersessions,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        digest = await sweep_pending_supersessions(
            make_manager(engine),
            pass_kind="tick",
            engine=engine,
            min_age_seconds=TICK_MIN_RECORD_AGE_SECONDS,
            now=NOW,
        )
        assert digest["skipped_young"] == 1
        assert digest["processed"] == 0

    async def test_a_pass_without_an_engine_is_degraded_never_raising(self):
        from daemon.services.supersession_reconcile import sweep_pending_supersessions
        from types import SimpleNamespace

        digest = await sweep_pending_supersessions(SimpleNamespace(), pass_kind="boot")
        assert digest["degraded"] is True
        assert digest["pending_found"] == 0


class TestP13TheSwallowedTerminateIsHealable:
    async def test_a_record_written_before_a_failed_terminate_is_healed(self):
        """§9.3 — the record is written BEFORE the terminate, so a swallowed
        terminate failure leaves a durable, fenced, healable predecessor."""
        from daemon.services.supersession import run_supersession_act
        from daemon.services.supersession_reconcile import sweep_pending_supersessions
        from tests.unit._supersession_testkit import supersession_row

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, instance_id=predecessor)

        async def _boom(_instance_id: str) -> None:
            raise RuntimeError("terminate swallowed (test double)")

        with pytest.raises(RuntimeError):
            await run_supersession_act(
                predecessor_instance_id=predecessor,
                successor_instance_id=successor,
                binding_source_id="src-1",
                binding_external_user_id="user-1",
                engine=engine,
                terminate_fn=_boom,
                release_resolver=lambda _p: _async_list([]),
            )

        # (a) the record exists and is pending
        record = supersession_row(engine, predecessor)
        assert record is not None and record.status == "pending"
        # (b) the predecessor is fenced
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=predecessor,
                site="p13",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )
        # (c) the reconcile's boot half heals it
        digest = await sweep_pending_supersessions(
            make_manager(engine), boot_epoch="epoch-2", pass_kind="boot", engine=engine
        )
        assert digest["committed"] == 1, digest
        assert supersession_row(engine, predecessor).status == "committed"
        assert instance_status(engine, predecessor) == "terminated"
        from daemon.repositories.source.repository import SQLModelSourceRepository

        assert SQLModelSourceRepository(engine).get_instance_mapping(
            "src-1", "user-1"
        ).agent_instance_id == successor


class TestP10TheBootAutoContinueGate:
    async def test_the_helper_reads_the_record_not_the_status(self):
        from daemon.services.auto_continue_boot_pass import _instance_is_superseded

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")  # the crash window
        successor = seed_instance(engine, status="running")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        manager = make_manager(engine)

        assert await _instance_is_superseded(manager, predecessor) is True
        assert await _instance_is_superseded(manager, successor) is False

    async def test_a_read_error_fails_open(self):
        from daemon.services.auto_continue_boot_pass import _instance_is_superseded
        from types import SimpleNamespace

        class _Broken:
            engine = object()  # no usable engine → predecessor_is_fenced → False

        assert await _instance_is_superseded(SimpleNamespace(engine=None), "x") is False
        assert await _instance_is_superseded(_Broken(), "x") is False

    def test_the_caller_post_filter_excludes_the_candidate_before_the_resume(self):
        """The RELEASE-GATE property: the exclusion lands in the CALLER (the
        repository stays NO EDIT), and the superseded group is never added to
        the eligible list."""
        source = (REPO_ROOT / "daemon/services/auto_continue_boot_pass.py").read_text()
        module = ast.parse(source)
        func = None
        for node in ast.walk(module):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "continue_running_instances_after_restart"
            ):
                func = node
        assert func is not None
        branches = [
            node
            for node in ast.walk(func)
            if isinstance(node, ast.If)
            and "_instance_is_superseded" in ast.unparse(node.test)
        ]
        assert branches, "the caller post-filter is missing (P-FENCE-BOOT)"
        body = ast.unparse(ast.Module(body=branches[0].body, type_ignores=[]))
        assert "skipped_superseded" in body
        assert "eligible.extend" not in body, (
            "the superseded group must never reach the eligible list"
        )
        # and the sibling pass carries the same exclusion
        sibling = (REPO_ROOT / "daemon/services/boot_consistency_reconciler.py").read_text()
        assert "_instance_is_superseded" in sibling
        assert "skipped_superseded" in sibling


async def _async_list(items):
    return list(items)
