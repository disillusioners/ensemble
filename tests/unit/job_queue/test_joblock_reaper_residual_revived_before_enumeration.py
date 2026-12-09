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
The §10 hazard is now **CLOSED when the lane is armed** by the
STATUS-FREE FRESHNESS GUARD
(``daemon/services/job_lock_reclaim.py`` —
``HOLDER_ROW_FRESHNESS_GUARD_SECONDS``): the revival bumped the
holder row's ``updated_at``, so the row is FRESH and its liveness
cannot be established ⇒ the candidate is refused by the EXACT named
token ``REFUSAL_HOLDER_ROW_FRESH`` and its lock SURVIVES. The guard
reads a TIMESTAMP, never ``Instance.status`` (the zombie's own status
is circular bookkeeping, not liveness), it can only UNDER-reclaim, and
it has NO disabling knob.

**THE PRE-GUARD BEHAVIOUR (the hazard this file used to pin — kept
here so the record survives the fix).** Before the guard shipped, the
ARMED flag DELETED the residual's lock row: PHASE A re-evaluated the
holder (still PROVEN DEAD — nothing moved), PHASE B's three guards all
passed (the change detector is blind to a pre-enumeration revival, see
below; no live task row; no live descendant), and the DELETE
proceeded — so the lane freed the lock of a holder whose ``instances``
row read ``RUNNING``. The design doc ruled the worst case "a
slightly-early slot release, NOT corruption" (the transaction is
DELETE-ONLY — the JobItem is never written) and required the
incidence to be MEASURED via the ``holder_status`` signal before the
destructive flip. The guard supersedes that acceptance: the hazard is
now structurally impossible while the lane is armed.

**THE REMAINING MEASUREMENT (report-only).** In REPORT-ONLY the guard
is INERT — the candidate is still ENUMERATED and LOGGED with its
``holder_status`` — so the report-only soak can still measure the
incidence of a NON-TERMINAL ``holder_status`` among the candidates.
That measurement is the arming ceremony's INPUT (the design doc's
ARMING PRECONDITION), and it is unaffected by the guard.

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
Size-band rationale: this file sits in the 1000-3000 line band because it
pins the §10 residual hazard, the status-free freshness guard, and their
measurement in one place.
"""

from __future__ import annotations

import inspect
import logging
import uuid
from datetime import datetime, timedelta, timezone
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

from daemon.config import ServicesConfig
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
    HOLDER_ROW_FRESHNESS_GUARD_SECONDS,
    LEG_DEAD_HOLDER,
    MODE_REPORT_ONLY,
    REFUSAL_HOLDER_ROW_FRESH,
    REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE,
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
    sweep_interval_seconds: int | None = None,
) -> JobLockReclaimEvaluator:
    return JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=reclaim_enabled,
        instance_repository=SQLModelInstanceRepository(engine),
        sweep_interval_seconds=sweep_interval_seconds,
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
# (c) the arming gate: the §10 STATUS-FREE FRESHNESS GUARD refuses the
#     residual (the hazard is CLOSED when armed)
# ─────────────────────────────────────────────────────────────────────


async def test_residual_lock_is_refused_when_armed_by_the_freshness_guard(
    engine, bus
):
    """§10 — with the destructive flag ON the residual's lock row is
    REFUSED BY NAME and SURVIVES (the §10 hazard is CLOSED).

    THE PRE-GUARD BEHAVIOUR (the hazard this node used to pin): with
    the destructive flag ON the residual's lock row WAS deleted — the
    armed lane freed the lock of a holder whose ``instances`` row read
    ``RUNNING``. That record is preserved in the design doc §10 (the
    PRE-GUARD behaviour) and in this node's docstring.

    THE SHIPPED BEHAVIOUR: the §10 STATUS-FREE FRESHNESS GUARD
    (``daemon/services/job_lock_reclaim.py`` —
    ``HOLDER_ROW_FRESHNESS_GUARD_SECONDS``) reads the holder row's
    ``updated_at``. The revival wrote a FRESH stamp, so the holder row
    is inside the guard's race window ⇒ its liveness cannot be
    established ⇒ the candidate is REFUSED with the EXACT named token
    ``REFUSAL_HOLDER_ROW_FRESH`` and the lock row SURVIVES.

    THE ASSERTION IS POSITIVE (the guideline's rule: assert the
    reclaim did NOT happen BY NAME, not merely "nothing was deleted"):
    the refusal token is asserted, the candidate set is asserted EMPTY,
    and the lock row is asserted present.
    """
    holder, _revived_at = _residual_holder(engine)
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    evaluator = _evaluator(engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    # THE CANDIDATE IS NOT A CANDIDATE ANY MORE: the guard refused it.
    assert report.set_a == [], (
        "the §10 freshness guard must keep the residual out of SET A"
    )
    assert report.set_b == [], (
        f"§10 freshness guard: the residual must NOT be a candidate; "
        f"refusals={[(r.token, r.detail) for r in report.refusals]}"
    )
    # THE EXACT NAMED TOKEN (a positive assertion, not an exclusion).
    refusal_tokens = [refusal.token for refusal in report.refusals]
    assert REFUSAL_HOLDER_ROW_FRESH in refusal_tokens, (
        f"§10 freshness guard: expected {REFUSAL_HOLDER_ROW_FRESH!r}, got "
        f"tokens={refusal_tokens}"
    )
    assert any(refusal.lock_id == lock_id for refusal in report.refusals), (
        "§10 freshness guard: the refusal must name the residual's lock"
    )
    # NOTHING WAS FREED.
    assert report.reclaimed == 0
    assert report.reclaimed_lock_ids == []
    assert lock_id in _lock_ids(engine), (
        "§10 freshness guard: the residual's lock row must SURVIVE"
    )
    # The JobItem is untouched (the guard refuses before any write).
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
    """§10 — the PHASE B ``updated_at`` change detector does NOT catch a
    revival that happened BEFORE the enumeration.

    The detector (``lock_repository.py:548-605``) compares the
    transaction-time ``updated_at`` with the ENUMERATION-time
    snapshot. For the residual, the snapshot was taken AFTER the
    revival, so the two values AGREE — the row did not move inside the
    enumeration→delete window, it moved BEFORE it. The contrast with
    the BETWEEN-window revival (pinned by the sibling suite's
    ``test_holder_revived_between_enumeration_and_reclaim_is_kept``,
    which asserts ``recheck_holder_changed``) shows the detector's
    reach ENDS at the snapshot boundary.

    THE DETECTOR IS STILL BLIND — the §10 closure is a DIFFERENT
    guard (the STATUS-FREE freshness guard), and this node proves the
    two are INDEPENDENT: the change-detector token never fires for
    this shape, and the refusal that DOES fire is the freshness
    guard's.

    THE ENUMERATION half runs REPORT-ONLY (the freshness guard is
    INERT there, so the candidate is still enumerated — and the
    snapshot it carries is the POST-revival one).
    """
    holder, revived_at = _residual_holder(engine)
    _job_id, lock_id = _residual_leg2_shape(engine, holder)

    # ── the enumeration half (report-only: the guard is inert) ──
    evaluator = _evaluator(engine, reclaim_enabled=False)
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
        "§10: the detector compares the snapshot with the "
        "transaction-time value; here they AGREE because the row "
        "moved BEFORE the snapshot, not inside the window"
    )

    # ── the armed half: the detector does NOT fire; the freshness
    #    guard does ──
    armed = _evaluator(engine, reclaim_enabled=True)
    armed_report = await armed.run_once()
    refusal_tokens = [refusal.token for refusal in armed_report.refusals]
    assert REFUSAL_RECHECK_HOLDER_CHANGED not in refusal_tokens, (
        f"§10 UNEXPECTED: the change detector FIRED (tokens={refusal_tokens}) "
        "— the residual would be caught by the detector, and the "
        "design doc's §10 mechanism claim would be falsified"
    )
    # The refusal that DOES fire is the freshness guard's.
    assert REFUSAL_HOLDER_ROW_FRESH in refusal_tokens, (
        f"§10: expected the freshness guard's token, got {refusal_tokens}"
    )
    # Nothing was freed and the lock row survives.
    assert armed_report.reclaimed == 0
    assert armed_report.slots_verified == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# (f) the guard is INERT while report-only (the soak keeps measuring)
# ─────────────────────────────────────────────────────────────────────


async def test_freshness_guard_is_inert_while_report_only(engine, bus, caplog):
    """§10 — the freshness guard is INERT while the lane is REPORT-ONLY:
    the fresh (revived) holder's candidate is still ENUMERATED and still
    LOGGED with ``holder_status=running``.

    THE SOAK'S MEASUREMENT MUST SURVIVE THE FIX. The arming
    ceremony's INPUT is the count of candidates whose ``holder_status``
    is non-terminal (the design doc's ARMING PRECONDITION). If the
    guard fired while report-only, that count would read zero and the
    ceremony would arm on a blind measurement.

    ⇒ report-only: the candidate IS in SET B, the sweep's candidate log
    line carries ``holder_status=running``, the lock row SURVIVES.
    """
    holder, _revived_at = _residual_holder(engine)
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    manager = JobLockManager(
        lock_repo=LockRepository(engine),
        holder_derived_reclaim_enabled=False,
    )
    sweep = JobLockSweepService(job_lock_manager=manager, interval_seconds=1)

    with caplog.at_level(logging.INFO, logger="daemon.services.job_lock_sweep"):
        await sweep.sweep_once()

    logged = "\n".join(record.getMessage() for record in caplog.records)
    # THE CANDIDATE IS STILL ENUMERATED ...
    assert "reclaim candidate" in logged, (
        f"§10: the report-only enumeration must still log the candidate; "
        f"got: {logged}"
    )
    assert lock_id in logged
    # ... WITH THE NON-TERMINAL HOLDER STATUS (the soak's signal) ...
    assert f"holder_status={InstanceStatus.RUNNING.value}" in logged, (
        "§10: the report-only candidate log must still carry the "
        f"revived holder's status; got: {logged}"
    )
    # ... AND NOTHING IS FREED.
    assert lock_id in _lock_ids(engine)
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value


# ─────────────────────────────────────────────────────────────────────
# (g) the guard is DEFAULT-ON for arming and has NO disable surface
# ─────────────────────────────────────────────────────────────────────


async def test_freshness_guard_is_default_on_and_has_no_disable_surface(
    engine, bus
):
    """§10 — the freshness guard is DEFAULT-ON when the lane is armed and
    CANNOT be switched off.

    TWO HALVES, both pinned:

    1. **BEHAVIOURAL** — an armed evaluator built with the DEFAULT
       constructor (no parameter that can disable or narrow the guard)
       still applies the guard: the fresh holder's candidate is refused
       with ``REFUSAL_HOLDER_ROW_FRESH`` and its lock survives. (The one
       bound-affecting constructor parameter, ``sweep_interval_seconds``,
       can only WIDEN the bound — effective bound
       ``max(120, interval) >= 120`` — so arming without the guard
       remains unreachable.)
    2. **NO DISABLE SURFACE** — the guard is not behind a knob:
       * the evaluator's constructor has NO parameter that can disable
         or narrow the guard (the only bound-affecting parameter,
         ``sweep_interval_seconds``, can only WIDEN the bound; the pin's
         assertion rejects any disable-named knob);
       * ``ServicesConfig`` exposes NO freshness/guard field (and the
         only knob that reaches this lane is the arming gate, whose
         default is report-only);
       * the criterion module does not read the environment at all (it
         does not even import ``os``), so no env var can switch the
         guard off.

    ⇒ "arming without the guard" is NOT REACHABLE BY CONFIGURATION.
    """
    holder, _revived_at = _residual_holder(engine)
    _job_id, lock_id = _residual_leg2_shape(engine, holder)

    # ── half 1: the BEHAVIOURAL default-on pin ──
    evaluator = JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=True,
        instance_repository=SQLModelInstanceRepository(engine),
    )
    report = await evaluator.run_once()
    refusal_tokens = [refusal.token for refusal in report.refusals]
    assert REFUSAL_HOLDER_ROW_FRESH in refusal_tokens, (
        f"§10: a DEFAULT-CONSTRUCTED armed evaluator must apply the "
        f"freshness guard; got tokens={refusal_tokens}"
    )
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)

    # ── (d) the None (default) constructor path keeps the floor ──
    default_evaluator = JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=True,
        instance_repository=SQLModelInstanceRepository(engine),
        sweep_interval_seconds=None,
    )
    assert (
        default_evaluator.freshness_bound_seconds
        >= HOLDER_ROW_FRESHNESS_GUARD_SECONDS
    ), (
        "§10: a default-constructed (None interval) evaluator's bound must "
        "be >= the floor; got "
        f"{default_evaluator.freshness_bound_seconds}"
    )

    # ── (a)+(b) interval sweep: bound >= floor for EVERY constructible
    # interval; the min over the sweep == the floor (no narrowing) ──
    _INTERVALS = (1, 30, 90, 119, 120, 121, 300, 3600)
    _bounds = []
    for _i in _INTERVALS:
        _ev = JobLockReclaimEvaluator(
            engine,
            reclaim_enabled=True,
            instance_repository=SQLModelInstanceRepository(engine),
            sweep_interval_seconds=_i,
        )
        _bounds.append((_i, _ev.freshness_bound_seconds))
        assert _ev.freshness_bound_seconds >= HOLDER_ROW_FRESHNESS_GUARD_SECONDS, (
            f"§10: interval={_i} produced bound "
            f"{_ev.freshness_bound_seconds} < floor "
            f"{HOLDER_ROW_FRESHNESS_GUARD_SECONDS}"
        )
    assert min(b for _, b in _bounds) == HOLDER_ROW_FRESHNESS_GUARD_SECONDS, (
        "§10: no constructible interval may produce a bound below the floor; "
        f"min={min(b for _, b in _bounds)} intervals={_bounds}"
    )
    assert JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=True,
        instance_repository=SQLModelInstanceRepository(engine),
        sweep_interval_seconds=1,
    ).freshness_bound_seconds == max(
        HOLDER_ROW_FRESHNESS_GUARD_SECONDS, 1
    ), "§10: bound must be max(floor, interval), floor arm intact"

    # ── (c) behavioural bite: a fast interval (30) with a holder row
    # aged ~60s (between 30 and the 120 floor) is REFUSED — a narrowed
    # guard would have RECLAIMED it ──
    _stamp60 = (
        datetime.now(timezone.utc) - timedelta(seconds=60)
    ).isoformat()
    _holder60 = _seed_instance(
        engine,
        status=InstanceStatus.COMPLETED.value,
        updated_at=_stamp60,
    )
    _job60 = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=_holder60,
    )
    _seed_task(
        engine,
        job_id=_job60,
        instance_id=_holder60,
        status=TaskStatus.COMPLETED.value,
    )
    _lock60 = _seed_lock(
        engine, job_id=_job60, instance_id=_holder60, lock_slot=1
    )
    _ev30 = JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=True,
        instance_repository=SQLModelInstanceRepository(engine),
        sweep_interval_seconds=30,
    )
    _report60 = await _ev30.run_once()
    _tokens60 = [r.token for r in _report60.refusals]
    assert REFUSAL_HOLDER_ROW_FRESH in _tokens60, (
        f"§10: a 60s-old holder under a 30s interval must be REFUSED by "
        f"the 120s floor; got tokens={_tokens60}"
    )
    assert _report60.reclaimed == 0
    assert _lock60 in _lock_ids(engine)

    # ── half 2: the NO-DISABLE-SURFACE pins ──
    ctor_params = inspect.signature(
        JobLockReclaimEvaluator.__init__
    ).parameters
    assert not [
        name
        for name in ctor_params
        if "fresh" in name.lower() or "guard" in name.lower()
    ], (
        "§10: the freshness guard must have NO constructor parameter — "
        f"got {list(ctor_params)}"
    )

    # The lane's CONFIG SURFACE is EXACTLY the two known knobs — there
    # is no guard knob beside them.
    lane_fields = sorted(
        name
        for name in ServicesConfig.model_fields
        if name.startswith("job_lock_sweep")
    )
    assert lane_fields == [
        "job_lock_sweep_holder_derived_reclaim_enabled",
        "job_lock_sweep_interval_seconds",
    ], (
        "§10: the freshness guard must have NO config field — the "
        f"lane's config surface is {lane_fields}"
    )
    # The ONLY knob that reaches this lane is the arming gate, and its
    # shipped default is report-only (the guard is inert there).
    assert (
        ServicesConfig.model_fields[
            "job_lock_sweep_holder_derived_reclaim_enabled"
        ].default
        is False
    )

    # No environment read: the criterion module does not import ``os``.
    module_source = Path(job_lock_reclaim.__file__).read_text()
    assert "import os" not in module_source, (
        "§10: the criterion module must not read the environment — no "
        "env var may switch the freshness guard off"
    )


# ─────────────────────────────────────────────────────────────────────
# (h) the guard does NOT block a genuinely STALE holder row
# ─────────────────────────────────────────────────────────────────────


async def test_armed_stale_holder_row_is_still_reclaimed(engine, bus):
    """§10 — the freshness guard refuses only FRESH rows: a holder row
    stamped OUTSIDE the guard's window is reclaimed as before.

    THE GUARD IS A RACE-WINDOW BOUND, NOT A RETENTION POLICY. It can
    only UNDER-reclaim — a genuinely dead holder whose row was last
    touched hours ago is still reclaimed, so the guard does not turn the
    lane into a no-op.
    """
    stale = (
        datetime.now(timezone.utc) - timedelta(hours=1)
    ).isoformat()
    holder = _seed_instance(
        engine,
        status=InstanceStatus.COMPLETED.value,
        updated_at=stale,
    )
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    evaluator = _evaluator(engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    # The candidate IS a candidate (the guard did not fire).
    assert len(report.set_b) == 1, (
        f"§10: a stale holder row must stay a candidate; "
        f"refusals={[(r.token, r.detail) for r in report.refusals]}"
    )
    assert report.set_b[0].instance_id == holder
    # ... AND IT IS RECLAIMED.
    assert report.reclaimed == 1
    assert report.reclaimed_lock_ids == [lock_id]
    assert lock_id not in _lock_ids(engine)
    # DELETE-ONLY: the JobItem's admission_state is untouched.
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value


# ─────────────────────────────────────────────────────────────────────
# (i) an UNREADABLE holder stamp ⇒ refused by name, never reclaimed
# ─────────────────────────────────────────────────────────────────────


async def test_armed_unparseable_holder_stamp_is_refused_by_name(
    engine, bus
):
    """§10 — a holder row whose ``updated_at`` is NOT a readable
    timestamp is refused with the EXACT named token
    ``REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE``.

    FRESHNESS CANNOT BE ESTABLISHED ⇒ NEVER RECLAIM. The guard does
    not fall back to "assume it is stale" (an unread stamp is not a
    stale stamp) and it does not fall back to the guard's other token
    (the two arms are DISTINCT named refusals).

    (``instances.updated_at`` is ``NOT NULL`` in the schema, so the
    NULL arm of the same token is unreachable through a row write; the
    reachable arm is an UNPARSEABLE stamp, which the guard treats
    identically.)
    """
    holder = _seed_instance(
        engine,
        status=InstanceStatus.COMPLETED.value,
        updated_at="not-a-timestamp",
    )
    _job_id, lock_id = _residual_leg2_shape(engine, holder)

    evaluator = _evaluator(engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    refusal_tokens = [refusal.token for refusal in report.refusals]
    assert REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE in refusal_tokens, (
        f"§10: expected {REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE!r}, got "
        f"{refusal_tokens}"
    )
    assert REFUSAL_HOLDER_ROW_FRESH not in refusal_tokens, (
        "§10: the UNREADABLE arm must carry its OWN token, not the "
        f"FRESH one; got {refusal_tokens}"
    )
    assert report.set_b == []
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# (j) the guard's EFFECTIVE BOUND is DERIVED from the sweep interval
#     (a 120 s FLOOR widened to the configured interval)
# ─────────────────────────────────────────────────────────────────────


async def test_freshness_guard_bound_is_derived_from_the_sweep_interval(
    engine, bus
):
    """§10 — the guard's effective bound MOVES WITH the configured sweep
    interval (``max(120, interval)``), so a slow interval can no longer
    silently re-open the §10.1 hazard.

    THE HAZARD THIS PINS (the historical one): with a FIXED 120 s bound
    and a CONFIGURED sweep interval of 300 s, a holder revived at t=0 is
    up to 300 s old at the next tick ⇒ NOT fresh ⇒ the guard PASSES ⇒
    the armed lane can again free the lock of a holder that was revived
    before the enumeration. The guard was MONOTONE-SAFE (it under-refuses,
    never over-refuses), so this was never an emergency — but it stopped
    catching the race, which is the whole reason it shipped.

    THE SHIPPED BEHAVIOUR: the effective bound is DERIVED from the
    configured interval at construction ⇒ ``max(120, 300) = 300``. The
    holder row below is stamped 200 s ago — INSIDE the 300 s derived
    bound (and OUTSIDE the old fixed 120 s bound) ⇒ the candidate is
    REFUSED with the EXACT named token ``REFUSAL_HOLDER_ROW_FRESH`` and
    the lock row SURVIVES.

    THE ASSERTION IS POSITIVE (the exact token, naming the lock) — not
    an exclusion-only "nothing was deleted".
    """
    evaluator = _evaluator(
        engine,
        reclaim_enabled=True,
        sweep_interval_seconds=300,
    )
    # THE DERIVED BOUND — NOT the 120 s constant.
    assert evaluator.freshness_bound_seconds == 300, (
        "§10: the guard's effective bound must be DERIVED from the "
        f"configured sweep interval; expected 300, got "
        f"{evaluator.freshness_bound_seconds}"
    )

    # The LEG-2 residual shape, with the holder row stamped 200 s ago
    # (RELATIVE — never a hard-coded calendar stamp).
    stamp = (
        datetime.now(timezone.utc) - timedelta(seconds=200)
    ).isoformat()
    holder = _seed_instance(
        engine,
        status=InstanceStatus.COMPLETED.value,
        updated_at=stamp,
    )
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    report = await evaluator.run_once()

    # THE EXACT NAMED TOKEN (a positive assertion, not an exclusion).
    refusal_tokens = [refusal.token for refusal in report.refusals]
    assert REFUSAL_HOLDER_ROW_FRESH in refusal_tokens, (
        f"§10: expected {REFUSAL_HOLDER_ROW_FRESH!r}, got "
        f"tokens={refusal_tokens}"
    )
    # ... AND IT NAMES THIS LOCK.
    assert any(refusal.lock_id == lock_id for refusal in report.refusals), (
        "§10: the freshness refusal must name the residual's lock"
    )
    # THE CANDIDATE SETS ARE EMPTY.
    assert report.set_a == [], (
        "§10: the derived-bound guard must keep the residual out of SET A"
    )
    assert report.set_b == [], (
        f"§10: the derived-bound guard must keep the residual out of "
        f"SET B; refusals={[(r.token, r.detail) for r in report.refusals]}"
    )
    # NOTHING WAS FREED AND THE LOCK ROW SURVIVES.
    assert report.reclaimed == 0
    assert report.reclaimed_lock_ids == []
    assert lock_id in _lock_ids(engine), (
        "§10: the residual's lock row must SURVIVE the derived bound"
    )
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value


async def test_freshness_guard_keeps_the_120s_floor_with_a_fast_interval(
    engine, bus
):
    """§10 — the guard's bound NEVER DROPS BELOW its 120 s FLOOR, so a
    FAST sweep interval cannot narrow (let alone disable) the guard.

    THE HAZARD THIS PINS (the inverse one): if the effective bound were
    simply the configured interval, a FAST interval (30 s) would shrink
    the race window below the floor — and a holder revived between two
    ticks of a 30 s sweep would be PAST the bound at the next tick ⇒
    the guard would PASS ⇒ the §10.1 hazard re-opens, this time
    through a FAST interval rather than a slow one.

    THE SHIPPED BEHAVIOUR: the effective bound is
    ``max(120, 30) = 120`` — the floor is NOT lowered by a fast
    interval. The holder row below is stamped 100 s ago — INSIDE the
    120 s floor (and OUTSIDE the 30 s interval) ⇒ the candidate is
    REFUSED with the EXACT named token ``REFUSAL_HOLDER_ROW_FRESH`` and
    the lock row SURVIVES. A lowered bound would have RECLAIMED it.
    """
    evaluator = _evaluator(
        engine,
        reclaim_enabled=True,
        sweep_interval_seconds=30,
    )
    # THE FLOOR HOLDS — the bound is NOT the interval.
    assert evaluator.freshness_bound_seconds == 120, (
        "§10: a fast sweep interval must NOT lower the guard's 120 s "
        f"floor; expected 120, got {evaluator.freshness_bound_seconds}"
    )

    # The LEG-2 residual shape, with the holder row stamped 100 s ago
    # (RELATIVE — never a hard-coded calendar stamp).
    stamp = (
        datetime.now(timezone.utc) - timedelta(seconds=100)
    ).isoformat()
    holder = _seed_instance(
        engine,
        status=InstanceStatus.COMPLETED.value,
        updated_at=stamp,
    )
    job_id, lock_id = _residual_leg2_shape(engine, holder)

    report = await evaluator.run_once()

    # THE EXACT NAMED TOKEN (a positive assertion, not an exclusion).
    refusal_tokens = [refusal.token for refusal in report.refusals]
    assert REFUSAL_HOLDER_ROW_FRESH in refusal_tokens, (
        f"§10: expected {REFUSAL_HOLDER_ROW_FRESH!r}, got "
        f"tokens={refusal_tokens}"
    )
    # ... AND IT NAMES THIS LOCK.
    assert any(refusal.lock_id == lock_id for refusal in report.refusals), (
        "§10: the freshness refusal must name the residual's lock"
    )
    assert report.set_a == []
    assert report.set_b == [], (
        f"§10: the 120 s floor must keep the residual out of SET B; "
        f"refusals={[(r.token, r.detail) for r in report.refusals]}"
    )
    # NOTHING WAS FREED AND THE LOCK ROW SURVIVES (a lowered bound
    # would have reclaimed it).
    assert report.reclaimed == 0
    assert report.reclaimed_lock_ids == []
    assert lock_id in _lock_ids(engine), (
        "§10: the residual's lock row must SURVIVE the 120 s floor"
    )
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value
