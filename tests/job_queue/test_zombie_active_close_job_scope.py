"""Pack M — the (h) close's JOB-SCOPED mission-live hold (ari wedge P0).

The (h) zombie-ACTIVE close's mission-live hold was TREE-scoped: the
guard's verdict answers "does ANY member of this instance's tree own
a live task row?", so ONE long-lived child made EVERY orphaned claim
in that tree immortal — the reconciler examined the right candidates
every cycle and refused them all (``examined=4 age_qualified=4
mission_live_holds=4 finalized=0``, continuously, since
2026-12-22T02:58Z). The orphan stayed ``admission_state='active'``
for 31h+ and every sibling message job behind the claim gate was
deferred forever (the ari chat wedge of 2026-12-24).

The hold is now JOB-scoped: a candidate whose OWN task is terminal is
an orphan BY DEFINITION, and a sibling tree member's live task row is
irrelevant to it. The candidate SQL already joins the job to ITS OWN
task (``ON t.work_id = j.job_id AND t.status IN (<terminal set>)``), so
``cand.task_status`` IS the job's own task's status — the seam the
fix uses.

Pins:

* **P0 ACCEPTANCE** — a candidate whose OWN task is terminal
  (``completed`` / ``cancelled``) IS finalised EVEN WHILE a sibling
  tree member holds a live task row: ``finalized >= 1`` AND
  ``mission_live_holds == 0`` (the acceptance contract asserts
  ``finalized >= 1``, NOT ``mission_live_holds``).
* **SENSITIVITY CONTROL** — with the job's OWN task LIVE
  (non-terminal) and a tree member live, the hold STILL holds
  (``mission_live_holds >= 1``, ``finalized == 0``): the guard is not
  silently deleted. (The candidate SQL cannot produce a non-terminal
  own task — the JOIN filters the terminal set — so the control
  injects the candidate directly.)
* **FAIL-CLOSED CONTROL** — an unprovable guard still SKIPS
  (``error_skips >= 1``) and NEVER finalises: both verdict shapes
  are pinned — the TREE-WALK error (``live=False, error=True``) and
  the MEMBER-ALIVE probe error (``live=True, error=True`` — the shape
  that HOLDS the tree). The added conjunct must not let either
  through to the write seam.
* **BUS-GATE CONTROL** — a pending bus watcher still skips (the bus
  gate is untouched by this change).

Mutation legs (the anti-regression directions):

* drop the own-task conjunct ⇒ the P0 acceptance pin goes RED (the
  tree-scoped hold returns);
* delete the guard call / the fail-closed leg ⇒ the fail-closed pins
  go RED;
* drop the bus gate ⇒ the bus pin goes RED.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.job_queue.repository import (
    JobRepository,
    ZombieActiveCandidate,
)
from daemon.services import job_recovery_service as _jrs
from daemon.services.dependency_bus import set_dependency_bus
from daemon.services.mission_live_guard import MissionLiveVerdict

from tests.job_queue.zombie_close_helpers import (
    insert_zombie_fixture,
    make_bus_mock,
    make_recovery_service,
    read_job_state,
)

#: The pack-local declared collected count (NEW packs only).
EXPECTED_COLLECTED = 6


def _aged(hours: float) -> datetime:
    # NAIVE-UTC (the tz discipline, daemon/services/timestamps.py).
    return (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(hours=hours)
    )


@pytest.fixture
def js_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def js_bus():
    bus = make_bus_mock(pending=[])
    set_dependency_bus(bus)
    try:
        yield bus
    finally:
        set_dependency_bus(None)


def _seed_live_sibling(
    engine,
    parent_id: str,
    *,
    task_status: str = "running",
) -> str:
    """Seed a CHILD instance that owns a LIVE (young) task row.

    This is the production shape that made the (h) hold TREE-scoped:
    one long-lived child keeps a live task row, so the guard's verdict
    is ``live=True`` for EVERY candidate in that tree. The sibling's
    task row is YOUNG (minted now) so the member-alive companion leg
    holds the tree (``live=True``, no error) — the clean-live verdict
    the P0 fix must act on.
    """
    sibling = f"inst-js-sib-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, version, parent_id,
                     last_activity_at)
                VALUES
                    (:instance_id, 'worker', 'agents/worker', 'running',
                     'test-project', :now, :now, 1, :parent_id, :now)
                """
            ),
            {
                "instance_id": sibling,
                "parent_id": parent_id,
                "now": now,
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO task
                    (task_type, instance_id, message_id, status,
                     retry_count, created_at, cancel_requested,
                     retry_scheduled, work_id, is_deferred, is_background,
                     completed_at, started_at)
                VALUES
                    ('process_message', :instance_id, NULL, :status,
                     0, :created_at, False, False, :work_id, False, False,
                     NULL, :started_at)
                """
            ),
            {
                "instance_id": sibling,
                "status": task_status,
                "created_at": now,
                "started_at": now,
                "work_id": f"job-js-sib-{uuid.uuid4().hex[:8]}",
            },
        )
    return sibling


def _own_task_id(engine, job_id: str) -> int:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id FROM task WHERE work_id = :j"),
            {"j": job_id},
        ).first()
    assert row is not None, f"no task row for job {job_id}"
    return int(row[0])


async def _drive(engine):
    service = make_recovery_service(engine)
    return await (
        service.reconcile_drift_states(
            min_pending_age_seconds=0,
            min_orphan_age_seconds=60,
        )
    )


class TestJobScopedHold:
    async def test_own_task_completed_is_finalised_despite_live_sibling(
        self, js_engine, js_bus
    ):
        """P0 ACCEPTANCE: the job's OWN task is terminal ⇒ the
        sibling's live task must NOT hold it — the reconciler
        FINALISES the orphan claim (``finalized >= 1``,
        ``mission_live_holds == 0``)."""
        ref = insert_zombie_fixture(
            js_engine, verdict="completed", age_hours=3.0
        )
        _seed_live_sibling(js_engine, ref["instance_id"])
        stats = await _drive(js_engine)
        zc = stats.get("zombie_close") or {}
        assert zc.get("finalized", 0) >= 1, (
            "a candidate whose OWN task is terminal is an orphan by "
            f"definition — it must be finalised: {zc}"
        )
        assert zc.get("mission_live_holds", 0) == 0, (
            "a sibling tree member's live task must NOT hold the "
            f"claim: {zc}"
        )
        st = read_job_state(js_engine, ref["job_id"])
        assert st["admission_state"] == "done", st
        assert st["terminal_reason"] == "zombie_active_completed", st
        assert st["lock_rows"] == 0, (
            "the write seam releases the job's own lock rows: " f"{st}"
        )

    async def test_own_task_cancelled_is_finalised_despite_live_sibling(
        self, js_engine, js_bus
    ):
        """P0 ACCEPTANCE (the second organic verdict): the
        ``cancelled`` own-task shape closes with its own provenance
        token."""
        ref = insert_zombie_fixture(
            js_engine, verdict="cancelled", age_hours=3.0
        )
        _seed_live_sibling(js_engine, ref["instance_id"])
        stats = await _drive(js_engine)
        zc = stats.get("zombie_close") or {}
        assert zc.get("finalized", 0) >= 1, zc
        assert zc.get("mission_live_holds", 0) == 0, zc
        st = read_job_state(js_engine, ref["job_id"])
        assert st["admission_state"] == "done", st
        assert st["terminal_reason"] == "zombie_active_cancelled", st

    async def test_live_own_task_still_holds(self, js_engine, js_bus):
        """SENSITIVITY CONTROL: the hold is NOT deleted — with the
        job's OWN task LIVE (non-terminal) and a tree member live,
        the close still HOLDS (``mission_live_holds >= 1``,
        ``finalized == 0``) and the JobItem stays ACTIVE.

        The candidate SQL cannot produce this shape (its JOIN filters
        the own task on the terminal set), so the candidate is
        injected directly — the pin is about the SERVICE's decision,
        not about the SQL.
        """
        ref = insert_zombie_fixture(
            js_engine, verdict="completed", age_hours=3.0
        )
        _seed_live_sibling(js_engine, ref["instance_id"])
        candidate = ZombieActiveCandidate(
            job_id=ref["job_id"],
            instance_id=ref["instance_id"],
            task_id=_own_task_id(js_engine, ref["job_id"]),
            task_status="running",  # the job's OWN task is still LIVE
            terminal_stamp=_aged(3.0),
        )
        with patch.object(
            JobRepository,
            "find_zombie_active_candidates",
            lambda self, **kwargs: [candidate],
        ):
            stats = await _drive(js_engine)
        zc = stats.get("zombie_close") or {}
        assert zc.get("mission_live_holds", 0) >= 1, (
            "the mission-live hold must still fire when the job's OWN "
            f"task is live: {zc}"
        )
        assert zc.get("finalized", 0) == 0, zc
        st = read_job_state(js_engine, ref["job_id"])
        assert st["admission_state"] == "active", st
        assert st["lock_rows"] == 1, st
        tokens = {
            d.get("pattern") for d in stats.get("details", [])
        }
        assert "zombie_close_skipped_mission_live" in tokens, tokens


class TestFailClosedStillHolds:
    async def test_tree_walk_error_skips_and_never_finalises(
        self, js_engine, js_bus
    ):
        """FAIL-CLOSED CONTROL (tree-walk error: the guard collapses
        to ``live=False, error=True``): the added conjunct must not
        let an unprovable verdict through to the write seam — the
        candidate SKIPS (``error_skips >= 1``), ``finalized == 0``,
        the JobItem stays ACTIVE with its lock intact."""
        ref = insert_zombie_fixture(
            js_engine, verdict="completed", age_hours=3.0
        )
        _seed_live_sibling(js_engine, ref["instance_id"])

        async def _fake_evaluate(**kwargs):
            # Shape-aware plant: ONLY the (h) leg's DISCOUNTED call
            # sees the unprovable verdict; the non-discounted callers
            # (f1/f2) keep their self-hold (live=True) so they do not
            # finalise the row before the (h) arm examines it.
            if kwargs.get("discount_instance_id"):
                return MissionLiveVerdict(
                    live=False,
                    reason="planted (h) guard error (probe)",
                    error=True,
                )
            return MissionLiveVerdict(
                live=True,
                reason="planted self-hold (non-discounted caller)",
            )

        with patch.object(_jrs, "evaluate_mission_live", _fake_evaluate):
            stats = await _drive(js_engine)
        zc = stats.get("zombie_close") or {}
        assert zc.get("error_skips", 0) >= 1, zc
        assert zc.get("finalized", 0) == 0, zc
        st = read_job_state(js_engine, ref["job_id"])
        assert st["admission_state"] == "active", st
        assert st["terminal_reason"] is None, st
        assert st["lock_rows"] == 1, st
        tokens = {
            d.get("pattern") for d in stats.get("details", [])
        }
        assert "zombie_close_skipped_guard_error" in tokens, tokens

    async def test_member_alive_probe_error_skips_and_never_finalises(
        self, js_engine, js_bus
    ):
        """FAIL-CLOSED CONTROL (member-alive probe error: the shape
        that HOLDS the tree — ``live=True, error=True``): the hold
        does not fire for a terminal own task, so the ERROR leg must
        stay reachable — the candidate SKIPS (``error_skips >= 1``),
        ``finalized == 0``, the JobItem stays ACTIVE."""
        ref = insert_zombie_fixture(
            js_engine, verdict="completed", age_hours=3.0
        )
        _seed_live_sibling(js_engine, ref["instance_id"])

        async def _fake_evaluate(**kwargs):
            # Shape-aware plant (see the tree-walk-error control): only
            # the (h) leg's DISCOUNTED call sees the member-alive probe
            # error (live=True, error=True — the shape that HOLDS the
            # tree); the non-discounted callers keep their self-hold.
            if kwargs.get("discount_instance_id"):
                return MissionLiveVerdict(
                    live=True,
                    reason=(
                        "planted (h) member-alive probe error (fail-miss)"
                    ),
                    error=True,
                )
            return MissionLiveVerdict(
                live=True,
                reason="planted self-hold (non-discounted caller)",
            )

        with patch.object(_jrs, "evaluate_mission_live", _fake_evaluate):
            stats = await _drive(js_engine)
        zc = stats.get("zombie_close") or {}
        assert zc.get("error_skips", 0) >= 1, (
            "an unprovable (error) verdict must SKIP, never finalise: "
            f"{zc}"
        )
        assert zc.get("finalized", 0) == 0, zc
        st = read_job_state(js_engine, ref["job_id"])
        assert st["admission_state"] == "active", st
        assert st["lock_rows"] == 1, st
        tokens = {
            d.get("pattern") for d in stats.get("details", [])
        }
        assert "zombie_close_skipped_guard_error" in tokens, tokens


class TestBusGateUnchanged:
    async def test_pending_bus_watcher_still_skips(self, js_engine):
        """BUS-GATE CONTROL: a pending dependency-bus watcher still
        skips the close (the bus gate is untouched by this change) —
        the JobItem stays ACTIVE and nothing is written."""
        ref = insert_zombie_fixture(
            js_engine, verdict="completed", age_hours=3.0
        )
        _seed_live_sibling(js_engine, ref["instance_id"])
        bus = make_bus_mock(pending=[{"watcher_id": "w-js-1"}])
        set_dependency_bus(bus)
        try:
            stats = await _drive(js_engine)
        finally:
            set_dependency_bus(None)
        zc = stats.get("zombie_close") or {}
        assert zc.get("finalized", 0) == 0, zc
        st = read_job_state(js_engine, ref["job_id"])
        assert st["admission_state"] == "active", st
        assert st["lock_rows"] == 1, st
        tokens = {
            d.get("pattern") for d in stats.get("details", [])
        }
        assert "zombie_close_skipped_bus_pending" in tokens, tokens
