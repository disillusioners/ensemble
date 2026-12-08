"""§10 NAMED RESIDUAL pin — a holder revived BEFORE the enumeration.

Design doc: ``.agents/shared/planning/job-lock-reaper-act/
criterion-and-arming.md`` §10 ("NAMED RESIDUAL — a holder revived
BEFORE the enumeration (acceptable for report-only)").

THE RESIDUAL
------------
A holder that was REVIVED **before** the enumeration — its
``instances`` row already reads a NON-TERMINAL status and its
``updated_at`` snapshot is already POST-revival — with NO live task
row and NO live descendant, is still judged PROVEN DEAD by the
holder-derived criterion (``daemon/services/job_lock_reclaim.py``)
and is still enumerated as a reclaim candidate. Mechanism (each step
pinned by a test below):

1. the ``discount_instance_id`` conjunct removes the holder's OWN
   non-terminal status from ``any_non_terminal``
   (``daemon/services/mission_live_guard.py:995-1006``) — BY DESIGN
   (the zombie's own status is circular bookkeeping, not liveness);
2. with no other live leg, the C1 ALL-TERMINAL branch returns
   ``live=False`` clean immediately and never consults the witness
   anchor (``daemon/services/mission_live_guard.py:1074-1094``);
3. the PHASE B ``updated_at`` CHANGE DETECTOR
   (``daemon/repositories/job_queue/lock_repository.py:548-605``) is
   BLIND here: the snapshot was taken AFTER the revival, so the
   enumeration-time value and the transaction-time value AGREE — the
   row did not MOVE inside the enumeration→delete window, it moved
   BEFORE it.

ARMING IMPLICATION
------------------
Every test docstring names NAMED RESIDUAL §10 and states what it
means for the arming ceremony: in REPORT-ONLY the residual is a
countable false-positive rate (nothing is freed — a false candidate
is precisely what report-only exists to MEASURE, and the candidate
log line carries ``holder_status=%s`` so a non-terminal revived
holder is VISIBLE to the soak); with the destructive flag ON the
residual DOES delete the lock row of a holder whose status reads
RUNNING. The design doc rules this acceptable because the delete is
DELETE-ONLY (worst case = a slightly-early slot release, not
corruption) and LEG-1 exposure is duplicated by the always-on legacy
terminality sweep — but the incidence must be MEASURED via the
``holder_status`` signal before the destructive flip (the design
doc's ARMING PRECONDITION).

Harness: file-backed SQLite under ``tmp_path`` (the same engine
factory shape the sibling suite
``test_joblock_holder_derived_reclaim.py`` uses). Real code paths —
the liveness verdict is NEVER monkeypatched. The revival is applied
as the REAL revival write shape: ``status = 'running'`` +
``updated_at = now`` (``daemon/manager.py:13121-13127``,
``_revive_terminal_instance``; ``daemon/services/instance_messaging.py:2975``
does the same flip via the ORM ``before_update`` listener that
auto-stamps ``updated_at`` — ``daemon/repositories/instance/models.py:196-201``).
No production file is written; no live DB is touched.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool
from sqlmodel import Session, SQLModel

# Register every model on ``SQLModel.metadata`` BEFORE ``create_all``.
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.models import (
    AdmissionState,
    JobItem,
    JobLock,
)
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services import job_lock_reclaim
from daemon.services.job_lock_manager import JobLockManager
from daemon.services.job_lock_reclaim import (
    LEG_DEAD_HOLDER,
    MODE_REPORT_ONLY,
    REFUSAL_RECHECK_HOLDER_CHANGED,
    VERDICT_PROVEN_DEAD,
    JobLockReclaimEvaluator,
)
from daemon.services.job_lock_sweep import JobLockSweepService

# The pre-revival (stale) stamp — what the row read BEFORE the revival.
_PRE_REVIVAL_STAMP = "2026-12-07T00:00:00+00:00"


# ─────────────────────────────────────────────────────────────────────
# Fixtures (mirrors of the sibling suite's shapes — self-contained)
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path: Path) -> Iterator:
    """File-backed SQLite engine (mirrors the sibling job-lock suites)."""
    db_path = tmp_path / f"db_{uuid.uuid4().hex[:8]}.sqlite"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=QueuePool,
        pool_size=4,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()
        if db_path.exists():
            db_path.unlink()


@pytest.fixture
def bus(monkeypatch):
    """The (h) bus gate — a QUIET bus (0 pending watchers)."""

    class _QuietBus:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def pending_watchers(self, source_task_id: str):
            self.calls.append(source_task_id)
            return []

    quiet = _QuietBus()
    monkeypatch.setattr(
        job_lock_reclaim, "get_dependency_bus", lambda: quiet
    )
    return quiet


# ─────────────────────────────────────────────────────────────────────
# Seeding helpers
# ─────────────────────────────────────────────────────────────────────


def _seed_instance(
    engine,
    *,
    instance_id: str | None = None,
    status: str = InstanceStatus.RUNNING.value,
    parent_id: str | None = None,
    updated_at: str | None = None,
) -> str:
    instance_id = instance_id or f"inst-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="test",
                agent_dir="/tmp",
                parent_id=parent_id,
                status=status,
                version=1,
                instance_metadata={},
                updated_at=updated_at or _PRE_REVIVAL_STAMP,
            )
        )
        session.commit()
    return instance_id


def _revive_holder(engine, instance_id: str) -> str:
    """The REAL revival write shape — a holder revived BEFORE enumeration.

    Mirrors ``daemon/manager.py:13121-13127``
    (``_revive_terminal_instance``): ``status = RUNNING`` and a FRESH
    ``updated_at`` (``datetime.now(timezone.utc).isoformat()``). The
    ``send_message`` revival lane (``instance_messaging.py:2975``)
    writes the same pair via the ORM ``before_update`` listener. A
    Core UPDATE is used here (no ORM events fire), but the written
    VALUES are exactly the revival path's — the pair the change
    detector reads. Returns the post-revival stamp.
    """
    revived_at = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE instances SET status = :status, "
                "updated_at = :now WHERE instance_id = :iid"
            ),
            {
                "status": InstanceStatus.RUNNING.value,
                "now": revived_at,
                "iid": instance_id,
            },
        )
    return revived_at


def _seed_job(
    engine,
    *,
    job_id: str | None = None,
    admission_state: str = AdmissionState.ACTIVE.value,
    instance_id: str | None = None,
    project_id: str = "p1",
    queue_id: str = "q1",
) -> str:
    job_id = job_id or f"job-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="test",
                agent_dir="/tmp",
                message="m",
                source="api",
                project_id=project_id,
                queue_id=queue_id,
                priority=1,
                admission_state=admission_state,
                created_at="2026-12-08T00:00:00Z",
                instance_id=instance_id,
                job_type="task",
                retry_count=0,
                version=1,
            )
        )
        session.commit()
    return job_id


def _seed_task(
    engine,
    *,
    job_id: str,
    instance_id: str | None,
    status: str = TaskStatus.PENDING.value,
    worker_id: str | None = None,
) -> int:
    """Seed the backing task row (linked by ``work_id == job_id``)."""
    with Session(engine) as session:
        task = Task(
            work_id=job_id,
            task_type="process_message",
            instance_id=instance_id,
            status=status,
            worker_id=worker_id,
            is_deferred=False,
            is_background=False,
        )
        session.add(task)
        session.commit()
        session.refresh(task)
        return int(task.id)


def _seed_lock(
    engine,
    *,
    job_id: str,
    instance_id: str | None,
    project_id: str = "p1",
    queue_id: str = "q1",
    lock_slot: int = 0,
    lock_id: str | None = None,
) -> str:
    lock_id = lock_id or f"lock-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            JobLock(
                lock_id=lock_id,
                project_id=project_id,
                queue_id=queue_id,
                job_id=job_id,
                instance_id=instance_id,
                lock_slot=lock_slot,
                acquired_at="2026-12-08T00:00:00Z",
            )
        )
        session.commit()
    return lock_id


def _lock_ids(engine, project_id: str = "p1", queue_id: str = "q1") -> set[str]:
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT lock_id FROM job_locks "
                "WHERE project_id = :project_id AND queue_id = :queue_id"
            ),
            {"project_id": project_id, "queue_id": queue_id},
        ).fetchall()
    return {r[0] for r in rows}


def _admission_state(engine, job_id: str) -> str | None:
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT admission_state FROM job_queue_items "
                "WHERE job_id = :job_id"
            ),
            {"job_id": job_id},
        ).first()
    return None if row is None else str(row[0])


def _holder_updated_at_now(engine, instance_id: str) -> str:
    """The value the reclaim transaction's change detector would read
    (the SAME SELECT the PHASE B guard 1 runs —
    ``lock_repository.py:565-571``)."""
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT updated_at FROM instances "
                "WHERE instance_id = :instance_id"
            ),
            {"instance_id": instance_id},
        ).first()
    assert row is not None
    return None if row[0] is None else str(row[0])


def _evaluator(
    engine,
    *,
    reclaim_enabled: bool = True,
) -> JobLockReclaimEvaluator:
    return JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=reclaim_enabled,
        instance_repository=SQLModelInstanceRepository(engine),
    )


def _residual_holder(engine) -> tuple[str, str]:
    """The §10 residual shape: a holder revived BEFORE the enumeration.

    Seeds the holder TERMINAL with a stale stamp, then applies the
    REAL revival write (``status='running'`` + fresh ``updated_at``).
    Returns ``(holder_id, post_revival_stamp)``. The caller adds NO
    task rows and NO descendants — that absence is the residual's
    defining conjunct.
    """
    holder = _seed_instance(
        engine,
        status=InstanceStatus.COMPLETED.value,
        updated_at=_PRE_REVIVAL_STAMP,
    )
    revived_at = _revive_holder(engine, holder)
    return holder, revived_at


def _residual_leg2_shape(engine, holder: str) -> tuple[str, str]:
    """The LEG-2 wedge shape held by ``holder``: the JobItem still
    reads ``active``, owned by the holder, with a backing task that
    reached an ORGANIC terminal verdict (the (h) zombie predicate)."""
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
    )
    _seed_task(
        engine,
        job_id=job_id,
        instance_id=holder,
        status=TaskStatus.COMPLETED.value,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    return job_id, lock_id


# ─────────────────────────────────────────────────────────────────────
# (a) the verdict: the revived-before-enumeration holder is PROVEN DEAD
# ─────────────────────────────────────────────────────────────────────


async def test_residual_holder_revived_before_enumeration_is_judged_proven_dead(
    engine, bus
):
    """NAMED RESIDUAL §10 — the revived holder reads PROVEN DEAD.

    The holder's row reads a NON-TERMINAL status (``running`` — the
    revival path's write) with a POST-revival ``updated_at``, owns NO
    task row and has NO descendant. The discounted mission-live guard
    discounts the holder's own non-terminal status
    (``mission_live_guard.py:995-1006``), the C1 ALL-TERMINAL branch
    returns ``live=False`` clean (:1074-1094), and the (h)
    instance-inflight probe finds nothing — so the ONE holder-liveness
    verdict is PROVEN DEAD.

    PASSES TODAY — this documents the hole, it does not defend it.

    ARMING IMPLICATION (§10): the criterion cannot distinguish this
    holder from a genuinely-dead one without reading
    ``Instance.status`` as a liveness authority (forbidden — it would
    re-introduce the (h) circularity and free NOTHING). Before the
    destructive flip the incidence must be measured via the candidate
    log's ``holder_status`` signal.
    """
    holder, revived_at = _residual_holder(engine)
    # NO task rows, NO descendants — the residual's defining conjunct.

    evaluator = _evaluator(engine)
    liveness = await evaluator._evaluate_holder(holder)

    assert liveness.verdict == VERDICT_PROVEN_DEAD, (
        f"NAMED RESIDUAL §10 expected PROVEN DEAD, got "
        f"{liveness.verdict!r} ({liveness.token!r}: {liveness.detail})"
    )
    assert liveness.token == VERDICT_PROVEN_DEAD
    # The snapshot is the POST-revival row: NON-TERMINAL status,
    # FRESH updated_at — the revival is visible in the very snapshot
    # the criterion judged, and it judged PROVEN DEAD anyway.
    assert liveness.snapshot is not None
    assert liveness.snapshot.status == InstanceStatus.RUNNING.value, (
        "the residual's defining shape: the holder's row reads a "
        "NON-TERMINAL status while the verdict is PROVEN DEAD"
    )
    assert liveness.snapshot.updated_at == revived_at
    # The C1 ALL-TERMINAL short-circuit is the branch that fired.
    assert "all-terminal" in liveness.detail, (
        f"expected the C1 ALL-TERMINAL branch reason, got: {liveness.detail}"
    )


# ─────────────────────────────────────────────────────────────────────
# (b) the enumeration: REPORT-ONLY enumerates the residual candidate
# ─────────────────────────────────────────────────────────────────────


async def test_residual_candidate_is_enumerated_in_report_only(engine, bus):
    """NAMED RESIDUAL §10 — REPORT-ONLY enumerates the residual candidate
    and frees NOTHING.

    A LEG-2-shaped candidate (JobItem ``admission_state='active'``,
    backing task ORGANICALLY terminal, bus quiet) held by the
    revived-before-enumeration holder lands in SET B; the arming gate
    OFF keeps every row on disk.

    ARMING IMPLICATION (§10): in report-only the residual is exactly
    what report-only exists to MEASURE — a countable false-positive
    rate, not a mutation. The candidate carries
    ``holder_status='running'`` (NON-TERMINAL), which is the soak's
    counting signal.
    """
    holder, _revived_at = _residual_holder(engine)
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    evaluator = _evaluator(engine, reclaim_enabled=False)
    report = await evaluator.run_once()

    # The candidate IS enumerated (the positive signal).
    assert report.mode == MODE_REPORT_ONLY
    assert len(report.set_b) == 1, (
        f"NAMED RESIDUAL §10 expected the residual in SET B, got "
        f"set_b={report.set_b} set_a={report.set_a} "
        f"refusals={[(r.token, r.detail) for r in report.refusals]}"
    )
    candidate = report.set_b[0]
    assert candidate.lock_id == lock_id
    assert candidate.instance_id == holder
    assert candidate.leg == LEG_DEAD_HOLDER
    assert candidate.death_reason == VERDICT_PROVEN_DEAD
    # THE SOAK'S COUNTING SIGNAL: the candidate carries the holder's
    # NON-TERMINAL status — a revived holder is visible in the report.
    assert candidate.holder_status == InstanceStatus.RUNNING.value
    # Nothing freed in report-only.
    assert report.reclaimed == 0
    assert report.reclaimed_lock_ids == []
    assert lock_id in _lock_ids(engine)
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value


async def test_residual_candidate_log_carries_the_nonterminal_holder_status(
    engine, bus, caplog
):
    """NAMED RESIDUAL §10 — the SWEEP's candidate log line carries
    ``holder_status=running`` for the revived holder.

    The candidate log format
    (``daemon/services/job_lock_sweep.py:308-321``) is
    ``"... reclaim candidate leg=%s lock_id=%s job_id=%s
    instance_id=%s slot=%s queue=%s/%s admission_state=%s
    holder_status=%s — %s"``. A revived holder's row shows its
    NON-TERMINAL status in that line — THE signal the arming soak
    counts (the design doc's ARMING PRECONDITION, §10
    :337-343). There is no other flag needed: ``holder_status`` IS the
    residual's fingerprint in the log.

    ARMING IMPLICATION (§10): a non-zero count of candidates whose
    ``holder_status`` is non-terminal during the report-only soak is
    the residual firing; that number is an INPUT to the arming gate.
    """
    holder, _revived_at = _residual_holder(engine)
    _job_id, lock_id = _residual_leg2_shape(engine, holder)

    manager = JobLockManager(
        lock_repo=LockRepository(engine),
        holder_derived_reclaim_enabled=False,
    )
    sweep = JobLockSweepService(job_lock_manager=manager, interval_seconds=1)

    with caplog.at_level(logging.INFO, logger="daemon.services.job_lock_sweep"):
        await sweep.sweep_once()

    logged = "\n".join(record.getMessage() for record in caplog.records)
    # The candidate line fired for the residual lock...
    assert "reclaim candidate" in logged, (
        f"NAMED RESIDUAL §10 expected the candidate log line; got: {logged}"
    )
    assert lock_id in logged
    # ...and it carries the holder's NON-TERMINAL status verbatim.
    assert f"holder_status={InstanceStatus.RUNNING.value}" in logged, (
        "NAMED RESIDUAL §10: the candidate log must carry the revived "
        f"holder's NON-TERMINAL status; got: {logged}"
    )
    assert holder in logged
    # Report-only ⇒ nothing freed.
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# (c) the arming risk: the armed flag DELETES the residual's lock
# ─────────────────────────────────────────────────────────────────────


async def test_residual_lock_is_reclaimed_when_armed(engine, bus):
    """NAMED RESIDUAL §10 — with the destructive flag ON the residual's
    lock row IS deleted (the arming-risk pin).

    Same shape as (b), ``reclaim_enabled=True`` in-process. PHASE A
    re-evaluates the holder (still PROVEN DEAD — nothing moved), PHASE
    B's three guards all pass (the change detector is blind — see (e);
    no live task row; no live descendant), and the DELETE proceeds.

    ARMING IMPLICATION (§10): armed, the lane frees the lock of a
    holder whose ``instances`` row reads RUNNING. The design doc
    rules the worst case "a slightly-early slot release, NOT
    corruption" (DELETE-ONLY; the JobItem is never written) — this
    pin makes that consequence EXPLICIT so the ceremony weighs a
    measured incidence, not a surprise.
    """
    holder, _revived_at = _residual_holder(engine)
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    evaluator = _evaluator(engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    assert len(report.set_b) == 1
    assert report.set_b[0].instance_id == holder
    # THE ARMING RISK, PINNED: the lock row of a RUNNING-status holder
    # is gone.
    assert report.reclaimed == 1
    assert report.reclaimed_lock_ids == [lock_id]
    assert lock_id not in _lock_ids(engine)
    # DELETE-ONLY: the JobItem's admission_state is untouched.
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value


# ─────────────────────────────────────────────────────────────────────
# (d) the control: same freshness + a LIVE task row is HELD
# ─────────────────────────────────────────────────────────────────────


async def test_control_fresh_holder_with_live_task_is_held(engine, bus):
    """NAMED RESIDUAL §10 CONTROL — a holder with the SAME fresh
    post-revival ``updated_at`` but WITH a live task row is ALIVE and
    its lock survives the ARMED flag.

    This proves the residual is SPECIFICALLY the no-live-task shape,
    not a general freshness blindness: the (h) instance-inflight probe
    (``job_lock_reclaim.py:616-643`` — the NOT-EXISTS arm over
    non-terminal task rows) finds the holder's live task row and the
    verdict is ALIVE (``HOLDER_HAS_LIVE_WORK``), so even ARMED nothing
    is freed.

    ARMING IMPLICATION (§10): the revived holder that has ALREADY
    claimed its new turn's task row is SAFE (the probe holds it); the
    exposure window is precisely REVIVED-BUT-UNCLAIMED — no task row
    yet (the orphan-sweep revival lane
    ``daemon/manager.py:13036/16095`` writes the row with NO task row;
    the worker-pool claim latency makes that window long).
    """
    holder, _revived_at = _residual_holder(engine)
    job_id, lock_id = _residual_leg2_shape(engine, holder)
    # The holder's NEW turn's work — a LIVE task row (on another job,
    # the way the sibling suite seeds the alive-holder control).
    _seed_task(
        engine,
        job_id=f"other-{uuid.uuid4().hex[:6]}",
        instance_id=holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )

    evaluator = _evaluator(engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert report.set_b == [], (
        "CONTROL FAILED — the live-task holder must never be a candidate"
    )
    hold_tokens = [hold.token for hold in report.holds]
    assert "holder_has_live_work" in hold_tokens, (
        f"expected HOLDER_HAS_LIVE_WORK, got holds={hold_tokens}"
    )
    assert any(hold.lock_id == lock_id for hold in report.holds)
    assert report.reclaimed == 0
    # The row SURVIVES the armed flag.
    assert lock_id in _lock_ids(engine)
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value


# ─────────────────────────────────────────────────────────────────────
# (e) the blindness: the PHASE B change detector cannot see a revival
#     that happened BEFORE the snapshot
# ─────────────────────────────────────────────────────────────────────


async def test_change_detector_is_blind_to_pre_enumeration_revival(
    engine, bus
):
    """NAMED RESIDUAL §10 — the PHASE B ``updated_at`` change detector
    does NOT catch a revival that happened BEFORE the enumeration.

    The detector (``lock_repository.py:548-605``) compares the
    transaction-time ``updated_at`` with the ENUMERATION-time
    snapshot. For the residual, the snapshot was taken AFTER the
    revival, so the two values AGREE — the row did not move inside the
    enumeration→delete window, it moved BEFORE it. The contrast with
    the BETWEEN-window revival (pinned by the sibling suite's
    ``test_holder_revived_between_enumeration_and_reclaim_is_kept``,
    which asserts ``recheck_holder_changed``) shows the detector's
    reach ENDS at the snapshot boundary.

    ARMING IMPLICATION (§10): the in-transaction guard set gives NO
    protection against this shape — the protection the design doc
    names is the STATUS-FREE ``updated_at``-FRESHNESS race guard (a
    "too-fresh ⇒ do not act" bound in the
    ``strand_past_race_guard`` idiom), a CEREMONY OPTION, not a
    shipped change.
    """
    holder, revived_at = _residual_holder(engine)
    _job_id, _lock_id = _residual_leg2_shape(engine, holder)

    evaluator = _evaluator(engine, reclaim_enabled=True)
    report = await evaluator.evaluate()
    assert len(report.set_b) == 1
    candidate = report.set_b[0]

    # The enumeration-time snapshot is POST-revival: it is NOT the
    # stale pre-revival stamp, and it equals the stamp the revival
    # wrote.
    assert candidate.holder_updated_at is not None
    assert candidate.holder_updated_at != _PRE_REVIVAL_STAMP, (
        "the snapshot must be POST-revival for this pin"
    )
    assert candidate.holder_updated_at == revived_at

    # The transaction-time value (what PHASE B guard 1 reads) equals
    # the snapshot: snapshot taken AFTER the revival == transaction-
    # time value. THE DETECTOR'S EQUALITY — its blindness.
    current = _holder_updated_at_now(engine, holder)
    assert current == candidate.holder_updated_at, (
        "NAMED RESIDUAL §10: the detector compares the snapshot with "
        "the transaction-time value; here they AGREE because the row "
        "moved BEFORE the snapshot, not inside the window"
    )

    # The REAL transaction confirms the detector reported "unchanged":
    # no refusal carries the change token, and the DELETE proceeds.
    # (The service-level ``reclaim()`` routes the in-transaction skips
    # into ``report.refusals`` — job_lock_reclaim.py:1237-1250.)
    outcome = await evaluator.reclaim(report)
    refusal_tokens = [refusal.token for refusal in report.refusals]
    assert REFUSAL_RECHECK_HOLDER_CHANGED not in refusal_tokens, (
        f"NAMED RESIDUAL §10 UNEXPECTED: the change detector FIRED "
        f"(tokens={refusal_tokens}) — the residual would be caught, the "
        "design doc's §10 mechanism claim is falsified"
    )
    assert outcome.reclaimed == 1
    assert outcome.slots_verified == 1
