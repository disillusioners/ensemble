"""PHASE 8 — the durable supersession record pins (plan §10.2 / §10.4).

Covers (this file's assignment in §10.4):
  * the Tier-2 write-ahead — the ``instance_supersessions`` tombstone and the
    ``instance_ops_audit`` act row commit in ONE session (§2.3 S5a);
  * the ``pending`` state — a teardown that raises leaves BOTH rows pending
    and the predecessor fenced (§2.9 S14 / §9.3);
  * the settle paths — committed only when no receipt entry failed; a
    ``failed`` entry leaves the tombstone pending (§4.5);
  * the JSON snapshot shape — the §4.5 receipt entry keys survive the
    round-trip through the JSON column;
  * the action name — ``instance_supersede``, NEVER the terminate action;
  * the record-BEFORE-terminate ordering (§9.3) — the tombstone is visible
    to the teardown callable;
  * **P-6** — N supersessions leave the fleet terminate budget untouched
    (``count_committed_terminates`` / ``count_committed_protected_terminates``).

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base-leg note: every test here imports the supersession modules INSIDE the
test, so on the base export each one fails with a plain ImportError (RED)
rather than breaking collection.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session, select

from tests.unit._supersession_testkit import (
    count_rows,
    instance_status,
    make_engine,
    seed_instance,
    supersession_row,
    write_supersession_row,
)


def _act_kwargs(engine, *, predecessor: str, successor: str, **extra):
    """The minimum keyword set :func:`run_supersession_act` needs."""
    kwargs = dict(
        predecessor_instance_id=predecessor,
        successor_instance_id=successor,
        binding_source_id="src-1",
        binding_external_user_id="user-1",
        engine=engine,
    )
    kwargs.update(extra)
    return kwargs


async def _noop_teardown(_instance_id: str) -> None:
    return None


def _receipt(handle: str, status: str = "released", count: int = 1) -> dict:
    return {
        "handle": handle,
        "storage": handle,
        "list_fn": f"{handle}.instance_id",
        "release_fn": f"release_{handle}",
        "count": count,
        "status": status,
        "at": "2026-12-13T00:00:00+00:00",
    }


class TestTier2WriteAhead:
    async def test_tombstone_and_act_row_commit_in_one_session(self):
        from daemon.repositories.instance_ops.models import InstanceOpsAudit
        from daemon.repositories.instance_ops.repository import (
            OUTCOME_PENDING,
            InstanceOpsAuditRepository,
        )
        from daemon.services.supersession import (
            ACTION_SUPERSEDE,
            STATUS_PENDING,
            run_supersession_act,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")

        result = await run_supersession_act(
            **_act_kwargs(
                engine,
                predecessor=predecessor,
                successor=successor,
                terminate_fn=_noop_teardown,
                release_resolver=lambda _p: _async_list([_receipt("task")]),
                reason="unit pin",
            )
        )

        record = supersession_row(engine, predecessor)
        assert record is not None
        assert record.status == "committed"
        assert record.predecessor_instance_id == predecessor
        assert record.successor_instance_id == successor
        assert record.settled_at

        with Session(engine) as session:
            act = session.exec(
                select(InstanceOpsAudit).where(
                    InstanceOpsAudit.action == ACTION_SUPERSEDE
                )
            ).all()
        assert len(act) == 1, "exactly ONE ledger act row per supersession act"
        assert act[0].target == predecessor
        assert act[0].outcome == "committed"
        assert result.audit_id == act[0].id
        # the write-ahead wrote PENDING first and settled once — the two
        # states are the SAME row, never two rows.
        assert OUTCOME_PENDING == "pending"
        assert STATUS_PENDING == "pending"
        assert InstanceOpsAuditRepository(engine).count_pending() == 0

    async def test_a_teardown_that_raises_leaves_both_rows_pending_and_fenced(self):
        from daemon.repositories.instance_ops.models import InstanceOpsAudit
        from daemon.repositories.instance_ops.repository import (
            OUTCOME_PENDING,
        )
        from daemon.services.supersession import (
            ACTION_SUPERSEDE,
            STATUS_PENDING,
            is_superseded,
            run_supersession_act,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")

        async def _boom(_instance_id: str) -> None:
            raise RuntimeError("teardown exploded (test double)")

        with pytest.raises(RuntimeError):
            await run_supersession_act(
                **_act_kwargs(
                    engine,
                    predecessor=predecessor,
                    successor=successor,
                    terminate_fn=_boom,
                    release_resolver=lambda _p: _async_list([]),
                )
            )

        record = supersession_row(engine, predecessor)
        assert record is not None and record.status == STATUS_PENDING
        assert record.settled_at is None
        with Session(engine) as session:
            act = session.exec(
                select(InstanceOpsAudit).where(
                    InstanceOpsAudit.action == ACTION_SUPERSEDE
                )
            ).all()
        assert len(act) == 1 and act[0].outcome == OUTCOME_PENDING
        # §2.9 S14 — the fence bites from the tombstone's commit onward,
        # regardless of what happened to the teardown.
        assert await is_superseded(predecessor, engine=engine) is True
        assert instance_status(engine, predecessor) == "running"


class TestSettlePaths:
    async def test_a_failed_receipt_entry_leaves_the_tombstone_pending(self):
        from daemon.services.supersession import (
            STATUS_PENDING,
            SupersessionReleaseError,
            run_supersession_act,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")

        with pytest.raises(SupersessionReleaseError) as excinfo:
            await run_supersession_act(
                **_act_kwargs(
                    engine,
                    predecessor=predecessor,
                    successor=successor,
                    terminate_fn=_noop_teardown,
                    release_resolver=lambda _p: _async_list(
                        [_receipt("task"), _receipt("job_watchers", status="failed")]
                    ),
                )
            )

        record = supersession_row(engine, predecessor)
        assert record is not None and record.status == STATUS_PENDING
        # the receipt rides the error so the operator sees WHICH handle failed
        handles = [entry["handle"] for entry in excinfo.value.released_handles]
        assert handles == ["task", "job_watchers"]

    async def test_the_receipt_snapshot_shape_survives_the_json_round_trip(self):
        from daemon.services.supersession import run_supersession_act

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")

        await run_supersession_act(
            **_act_kwargs(
                engine,
                predecessor=predecessor,
                successor=successor,
                terminate_fn=_noop_teardown,
                release_resolver=lambda _p: _async_list(
                    [_receipt("message_queue", count=3), _receipt("task")]
                ),
                forwarded_chat_rows=2,
            )
        )

        record = supersession_row(engine, predecessor)
        assert isinstance(record.released_handles, list)
        assert len(record.released_handles) == 2
        for entry in record.released_handles:
            # §4.5's shape — nothing silently lost.
            assert set(entry) >= {
                "handle",
                "storage",
                "list_fn",
                "release_fn",
                "count",
                "status",
                "at",
            }
        assert record.forwarded_chat_rows == 2


class TestTheActionName:
    async def test_the_act_never_uses_the_terminate_action(self):
        from daemon.repositories.instance_ops.repository import ACTION_TERMINATE
        from daemon.services.supersession import ACTION_SUPERSEDE

        assert ACTION_SUPERSEDE != ACTION_TERMINATE
        assert ACTION_SUPERSEDE == "instance_supersede"
        # the terminate action is what the budget counters key on
        assert ACTION_TERMINATE == "instance_terminate"


class TestRecordBeforeTerminate:
    async def test_the_tombstone_is_visible_to_the_teardown_callable(self):
        """§9.3 — the record is written BEFORE the terminate, so a swallowed
        terminate failure is never invisible: the fence already bites."""
        from daemon.services.supersession import (
            STATUS_PENDING,
            run_supersession_act,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        seen: dict[str, object] = {}

        async def _observing_teardown(instance_id: str) -> None:
            row = supersession_row(engine, instance_id)
            seen["record"] = row
            seen["status"] = None if row is None else row.status

        await run_supersession_act(
            **_act_kwargs(
                engine,
                predecessor=predecessor,
                successor=successor,
                terminate_fn=_observing_teardown,
                release_resolver=lambda _p: _async_list([]),
            )
        )

        assert seen["record"] is not None, "the teardown ran before the record"
        assert seen["status"] == STATUS_PENDING

    async def test_the_successor_is_minted_before_the_tombstone(self):
        """Shape A (§2.3): the stamp lands on S in the SAME transaction as the
        tombstone — impossible if S were minted after it."""
        from daemon.services.supersession import (
            SUPERSESSION_OPENING_CONTEXT_KEY,
            run_supersession_act,
        )
        from tests.unit._supersession_testkit import instance_metadata

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")

        await run_supersession_act(
            **_act_kwargs(
                engine,
                predecessor=predecessor,
                successor=successor,
                terminate_fn=_noop_teardown,
                release_resolver=lambda _p: _async_list([]),
                metadata_stamp={
                    SUPERSESSION_OPENING_CONTEXT_KEY: {
                        "predecessor_instance_id": predecessor,
                        "skip": False,
                    }
                },
            )
        )

        stamped = instance_metadata(engine, successor).get(
            SUPERSESSION_OPENING_CONTEXT_KEY
        )
        assert stamped is not None
        assert stamped["predecessor_instance_id"] == predecessor


class TestP6TerminateBudgetUntouched:
    async def test_n_supersessions_leave_the_terminate_counters_unchanged(self):
        from daemon.repositories.instance_ops.repository import (
            InstanceOpsAuditRepository,
        )
        from daemon.services.supersession import run_supersession_act

        engine = make_engine()
        repo = InstanceOpsAuditRepository(engine)
        before = (
            repo.count_committed_terminates(),
            repo.count_committed_protected_terminates(),
        )
        assert before == (0, 0)

        pairs = []
        for _ in range(3):
            predecessor = seed_instance(engine, status="running")
            successor = seed_instance(engine, status="idle")
            pairs.append((predecessor, successor))
            await run_supersession_act(
                **_act_kwargs(
                    engine,
                    predecessor=predecessor,
                    successor=successor,
                    terminate_fn=_noop_teardown,
                    release_resolver=lambda _p: _async_list([_receipt("task")]),
                )
            )

        after = (
            repo.count_committed_terminates(),
            repo.count_committed_protected_terminates(),
        )
        assert after == before, "a supersession must never consume the terminate budget"
        # three acts, three tombstone rows — the record is per-act
        assert count_rows(engine, "instance_supersessions") == len(pairs)
        for predecessor, _successor in pairs:
            assert supersession_row(engine, predecessor) is not None


class TestTheClosedVocabulary:
    def test_the_status_vocabulary_is_three_members_and_refused_is_not_one(self):
        from daemon.repositories.supersession.models import (
            INSTANCE_SUPERSESSION_STATUSES,
        )

        assert INSTANCE_SUPERSESSION_STATUSES == ("pending", "committed", "error")
        assert "refused" not in INSTANCE_SUPERSESSION_STATUSES

    def test_an_unknown_settle_status_is_refused_and_the_row_stays_pending(self):
        from daemon.repositories.supersession.repository import (
            InstanceSupersessionRepository,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        record_id = write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
        )

        InstanceSupersessionRepository(engine).settle(id=record_id, status="refused")

        assert supersession_row(engine, predecessor).status == "pending"


async def _async_list(items):
    return list(items)
