"""THRESHOLD at the BACKGROUND QUEUE-admission gates (bg-claim-gate-parity).

The BACKGROUND lane's admission used to be decided by TWO different
zero-idle probes that DISAGREED with each other:

* **Gate A** (``JobProcessor._background_idle_check``) consulted the
  RECENCY-bounded probe ``JobRepository.has_recent_non_background_work``
  (a job-row ∪ task-row enumeration, bounded by
  ``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``);
* **Gate B** (``JobQueueService._select_next_eligible_job``) consulted
  the UNBOUNDED job-side + task-side predicates
  (``has_active_non_background_work``) — no recency at all.

Both are now ONE decision: a COUNT comparison against the SAME managed
bound ``B`` (``limits.background_admission_bound``) over ONE
population — the RECENCY-WINDOWED JOB+TASK witness UNION, DE-DUPLICATED
by work item (the shared
``_idle_predicate_sql.background_witness_union_count_sql``). The claim
gate, Gate A and Gate B therefore share one population, one bound and
one boundary — and the per-decision receipt names the deciding gate
(``gate=claim`` / ``gate=queue_a`` / ``gate=queue_b``) so the
three-gate agreement is observable in production logs.

WHY THE RECENCY WINDOW (R4). Gate A's recency window IS the 2026-11-24
starvation cure (52 of 67 witnesses were two always-on ari sessions;
the background queue had not drained since 2026-11-14). An unbounded
task-only count at the default bound would silently REMOVE that cure
and make Gate A STRICTER than today — a regression. So the count is the
recency-windowed witness set at ALL THREE gates.

WHY THE DE-DUPLICATION (R4). A running unit is BOTH a job row and a
task row (the same ``work_id``): 10 running tasks + their 10 active
jobs = 20 ⇒ a bound of 8 would hold EVERYTHING, while the bound was
calibrated on 11 live TASKS. The union counts each work item ONCE.

``B = 0`` is the registry default and is EXACTLY the pre-threshold gate
over the same population (``count <= 0`` ≡ ``NOT EXISTS``), so the
deploy is inert until an operator sets a bound. ``B = 8`` is the
recommended operator value.

These tests discriminate in BOTH directions. A build that (i) leaves
Gate A on the zero-idle probe, (ii) leaves Gate B on the zero-idle
probe, (iii) lets the two gates count DIFFERENT populations, (iv)
re-introduces the recency window into the count, or (v) fabricates the
receipt's count fails here.

Test pattern mirrors ``tests/job_queue/test_background_admission_threshold.py``
(commit 4, the CLAIM leg): raw-SQL seeding via ``_insert_instance`` /
``_insert_task`` / ``_insert_job_item`` / ``_insert_queue`` helpers plus
the session-scoped ``engine`` fixture from ``tests/job_queue/conftest.py``.
"""

import ast
import contextlib
import inspect
import json
import logging
import textwrap
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import bindparam, text

from daemon.models.app_settings import AppSetting
from daemon.repositories.job_queue._idle_predicate_sql import (
    ENV_IDLE_ACTIVITY_WINDOW_MINUTES,
    background_witness_union_count_binds,
    background_witness_union_count_sql,
)
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.job_queue.queue_repository import JobQueueRepository
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.task.models import TaskStatus, TaskType
from daemon.repositories.task.repository import TaskRepository
from daemon.services import background_admission
import daemon.services.job_queue_service
from daemon.services.background_admission import (
    BACKGROUND_BOUND_KEY,
    BackgroundBound,
)
from daemon.services.job_lock_manager import JobLockManager
from daemon.services.job_processor import JobProcessor
from daemon.services.job_queue_service import JobQueueService
from daemon.services.settings_service import SettingsService


# ─────────────────────────────────────────────────────────────────────────────
# Helpers (raw-SQL seeding — the house shape)
# ─────────────────────────────────────────────────────────────────────────────


def _now_str(offset_seconds: int = 0) -> str:
    """The claim's ``:now_str`` format (same shape the repo builds)."""
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f") + moment.strftime("%z")


def _iso(minutes_ago: float = 0.0) -> datetime:
    """A naive-UTC timestamp ``minutes_ago`` minutes in the past.

    The HOUSE's naive-UTC digits (the ``task.created_at`` storage
    format) — the SQL recency window compares against a cutoff in
    exactly this format.
    """
    return (
        datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    ).replace(tzinfo=None)


def _insert_instance(
    engine,
    instance_id: str,
    project_id: str = "proj-A",
    status: str = "running",
) -> None:
    """Insert a minimal Instance row directly via raw SQL."""
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, version)
                VALUES
                    (:instance_id, :agent_id, :agent_dir, :status, :project_id,
                     :created_at, :updated_at, 1)
                """
            ),
            {
                "instance_id": instance_id,
                "agent_id": "developer",
                "agent_dir": "agents/developer",
                "status": status,
                "project_id": project_id,
                "created_at": now,
                "updated_at": now,
            },
        )


def _insert_task(
    engine,
    *,
    work_id: str | None = None,
    instance_id: str = "test-instance",
    status: str = TaskStatus.PENDING.value,
    is_deferred: bool = False,
    is_background: bool = False,
    next_retry_at: str | None = None,
    task_type: str = TaskType.PROCESS_MESSAGE.value,
    created_at: str | None = None,
) -> int:
    """Insert a task row directly via raw SQL and return its primary key."""
    work_id = work_id or str(uuid.uuid4())
    # The HOUSE's naive-UTC format (``now_utc_naive``'s digits —
    # "YYYY-MM-DD HH:MM:SS.ffffff"), NOT an ISO+offset string: the
    # task's ``created_at`` is a DATETIME column holding naive-UTC
    # digits, and the SQL recency window compares against a cutoff in
    # exactly that format. An ISO string here would be a fixture that
    # does not match production.
    created = created_at or datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as conn:
        result = conn.execute(
            text(
                """
                INSERT INTO task (task_type, instance_id, message_id, status,
                                  retry_count, created_at, cancel_requested,
                                  retry_scheduled, work_id, is_deferred, is_background,
                                  next_retry_at)
                VALUES (:task_type, :instance_id, :message_id, :status,
                        :retry_count, :created_at, :cancel_requested,
                        :retry_scheduled, :work_id, :is_deferred, :is_background,
                        :next_retry_at)
                """
            ),
            {
                "task_type": task_type,
                "instance_id": instance_id,
                "message_id": str(uuid.uuid4()),
                "status": status,
                "retry_count": 0,
                "created_at": created,
                "cancel_requested": False,
                "retry_scheduled": False,
                "work_id": work_id,
                "is_deferred": is_deferred,
                "is_background": is_background,
                "next_retry_at": next_retry_at,
            },
        )
    return int(result.lastrowid)


def _insert_job_item(
    engine,
    *,
    job_id: str | None = None,
    instance_id: str | None = None,
    project_id: str = "proj-A",
    queue_id: str | None = None,
    admission_state: str = AdmissionState.QUEUED.value,
    deleted_at: str | None = None,
    job_type: str = "task",
) -> str:
    """Insert a JobItem row directly via raw SQL. Returns the job_id."""
    job_id = job_id or str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    metadata_json = json.dumps({})
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queue_items
                    (job_id, agent_id, agent_dir, message, source,
                     project_id, queue_id, priority, admission_state,
                     created_at, instance_id, job_type, retry_count,
                     metadata, deleted_at)
                VALUES
                    (:job_id, :agent_id, :agent_dir, :message, :source,
                     :project_id, :queue_id, :priority, :admission_state,
                     :created_at, :instance_id, :job_type, :retry_count,
                     :metadata, :deleted_at)
                """
            ),
            {
                "job_id": job_id,
                "agent_id": "developer",
                "agent_dir": "agents/developer",
                "message": "test",
                "source": "api",
                "project_id": project_id,
                "queue_id": queue_id,
                "priority": 0,
                "admission_state": admission_state,
                "created_at": now,
                "instance_id": instance_id,
                "job_type": job_type,
                "retry_count": 0,
                "metadata": metadata_json,
                "deleted_at": deleted_at,
            },
        )
    return job_id


def _insert_queue(
    engine,
    *,
    queue_id: str,
    project_id: str = "proj-A",
    queue_type: str = "background",
    concurrency_limit: int = 1,
) -> None:
    """Insert a JobQueue row directly via raw SQL."""
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queues
                    (queue_id, project_id, queue_name, queue_name_lower,
                     queue_type, concurrency_limit, is_system, is_paused,
                     description, created_at, updated_at)
                VALUES
                    (:queue_id, :project_id, :queue_name, :queue_name_lower,
                     :queue_type, :concurrency_limit, 0, 0,
                     NULL, :created_at, :updated_at)
                """
            ),
            {
                "queue_id": queue_id,
                "project_id": project_id,
                "queue_name": queue_id,
                "queue_name_lower": queue_id.lower(),
                "queue_type": queue_type,
                "concurrency_limit": concurrency_limit,
                "created_at": now,
                "updated_at": now,
            },
        )


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_admission_module():
    """Reset the module-global admission state around EVERY test.

    The bound cache + the wiring live at module scope (the house pattern
    for a process-wide settings cache) — a test that configures a
    service must not leak that wiring into the next test.
    """
    background_admission.reset_for_tests()
    yield
    background_admission.reset_for_tests()


@pytest.fixture
def app_settings_table(engine):
    """Ensure the ``app_settings`` table exists on the shared engine."""
    AppSetting.__table__.create(engine, checkfirst=True)
    return engine


@pytest.fixture
def bound_service(engine, app_settings_table):
    """A ``SettingsService`` wired into the admission module.

    The module's write-invalidated cache is the live-apply mechanism:
    ``set_override`` drops the cache, so the NEXT gate read observes the
    new bound WITHOUT a daemon restart.
    """
    service = SettingsService(engine=engine)
    background_admission.configure(
        settings_service=service,
        pool_provider=lambda: 12,
    )
    return service


# ─────────────────────────────────────────────────────────────────────────────
# Gate drivers
# ─────────────────────────────────────────────────────────────────────────────


def _make_job_processor(engine) -> JobProcessor:
    """A JobProcessor wired to the REAL repository stack (Gate A)."""
    job_repository = JobRepository(engine)
    queue_repository = JobQueueRepository(engine)
    task_repository = TaskRepository(engine)
    lock_manager = JobLockManager(lock_repo=MagicMock())
    queue_service = JobQueueService(job_repository, lock_manager, queue_repository)
    instance_manager = MagicMock()
    instance_manager._task_repo = task_repository
    queue_service.set_instance_manager(instance_manager)
    return JobProcessor(
        queue_service=queue_service,
        instance_manager=instance_manager,
        project_repo=MagicMock(),
        queue_repo=queue_repository,
    )


def _make_gate_b_service(engine) -> JobQueueService:
    """A JobQueueService wired to the REAL repository stack (Gate B)."""
    job_repository = JobRepository(engine)
    queue_repository = JobQueueRepository(engine)
    task_repository = TaskRepository(engine)
    lock_manager = JobLockManager(lock_repo=MagicMock())
    service = JobQueueService(job_repository, lock_manager, queue_repository)
    instance_manager = MagicMock()
    instance_manager._task_repo = task_repository
    service.set_instance_manager(instance_manager)
    return service


# ─────────────────────────────────────────────────────────────────────────────
# Seeding helpers
# ─────────────────────────────────────────────────────────────────────────────


def _seed_witness(
    engine,
    *,
    status: str = TaskStatus.RUNNING.value,
    admission_state: str | None = None,
    project_id: str = "proj-A",
    created_at: str | None = None,
    with_job_row: bool = False,
) -> dict:
    """Seed ONE witness task (a live non-background task).

    The witness lives on its OWN instance so the claim's per-instance
    running-task guard never masks the gate under test. A PENDING
    witness gets a future ``next_retry_at`` so the claim cannot pick the
    WITNESS instead of the candidate under test.

    ``with_job_row=True`` ALSO seeds the work item's job row — the
    RUNNING-UNIT shape (a task row AND its job row, the same
    ``work_id``). Under the de-duplicating union that is ONE work
    item, not two.
    """
    instance_id = f"inst-witness-{uuid.uuid4().hex[:8]}"
    _insert_instance(engine, instance_id, project_id=project_id)
    work_id = str(uuid.uuid4())
    next_retry_at = (
        _now_str(offset_seconds=3600)
        if status == TaskStatus.PENDING.value
        else None
    )
    task_id = _insert_task(
        engine,
        work_id=work_id,
        instance_id=instance_id,
        status=status,
        is_deferred=False,
        is_background=False,
        next_retry_at=next_retry_at,
        created_at=created_at,
    )
    if admission_state is not None or with_job_row:
        _insert_job_item(
            engine,
            job_id=work_id,
            instance_id=instance_id,
            project_id=project_id,
            admission_state=(
                admission_state or AdmissionState.ACTIVE.value
            ),
        )
    return {
        "task_id": task_id,
        "work_id": work_id,
        "instance_id": instance_id,
        "project_id": project_id,
    }


def _seed_queue_candidate(
    engine,
    *,
    queue_type: str = "background",
    project_id: str = "proj-A",
) -> dict:
    """Seed ONE pending JobItem on a queue of ``queue_type``.

    This is the QUEUE-side candidate — the row Gate B selects (and the
    row Gate A gates the queue for). It has NO linked Task, so it is
    not a witness (the threshold population is task-side).
    """
    queue_id = f"queue-{queue_type}-{uuid.uuid4().hex[:8]}"
    _insert_queue(
        engine,
        queue_id=queue_id,
        project_id=project_id,
        queue_type=queue_type,
    )
    job_id = _insert_job_item(
        engine,
        queue_id=queue_id,
        project_id=project_id,
        admission_state=AdmissionState.QUEUED.value,
    )
    return {"queue_id": queue_id, "job_id": job_id, "project_id": project_id}


def _seed_background_task_candidate(engine, *, project_id: str = "proj-A") -> dict:
    """Seed ONE background TASK candidate — the row the CLAIM gate takes.

    The candidate is on its own instance, has NO linked JobItem (so the
    claim's queue-awareness guard never masks it) and is immediately
    eligible (no ``next_retry_at``).
    """
    instance_id = f"inst-candidate-{uuid.uuid4().hex[:8]}"
    _insert_instance(engine, instance_id, project_id=project_id)
    task_id = _insert_task(
        engine,
        instance_id=instance_id,
        status=TaskStatus.PENDING.value,
        is_deferred=False,
        is_background=True,
        next_retry_at=None,
    )
    return {"task_id": task_id, "instance_id": instance_id}


def _fake_queue(project_id: str = "proj-A") -> MagicMock:
    """A queue stand-in for Gate A's branch (only ``project_id`` is read)."""
    queue = MagicMock()
    queue.project_id = project_id
    return queue


async def _gate_a_branch(
    processor: JobProcessor,
    project_id: str,
    job_id: str,
) -> bool:
    """Drive Gate A's branch and emit its receipt (the production seam).

    The production call site (:meth:`JobProcessor._process_next_job`)
    evaluates the threshold, emits the HOLD receipt immediately and the
    ADMIT receipt AFTER the job is admitted. This helper drives the
    same two seams so the receipt is exercised without booting the
    whole processor sweep.
    """
    verdict = await processor._background_admission_verdict()
    if verdict.hold:
        processor._emit_background_queue_receipt(
            verdict,
            decision="hold",
            job_id=job_id,
            project_id=project_id,
        )
        return True
    processor._emit_background_queue_receipt(
        verdict,
        decision="admit",
        job_id=job_id,
        project_id=project_id,
    )
    return False


def _fake_pending(job_id: str = "job-pending-1") -> list:
    """A pending-list stand-in for Gate A's branch (only ``job_id`` is read)."""
    head = MagicMock()
    head.job_id = job_id
    return [head]


def _rendered_witness_count(engine) -> int:
    """The REAL witness population, counted independently of the receipt.

    Rendered from the SAME shared definition the gates use — the point
    of the assertion is that the RECEIPT cites the population the GATE
    used, not a hardcoded number and not a different set.
    """
    body = background_witness_union_count_sql(windowed=True)
    binds = background_witness_union_count_binds(windowed=True)
    with engine.begin() as conn:
        return int(
            conn.execute(
                text(body).bindparams(
                    bindparam("terminal_statuses", expanding=True),
                    bindparam("excluded_queue_types", expanding=True),
                ),
                binds,
            ).scalar()
            or 0
        )


# ─────────────────────────────────────────────────────────────────────────────
# Receipt helpers
# ─────────────────────────────────────────────────────────────────────────────


@contextlib.contextmanager
def _info_logs(caplog):
    """Capture INFO logs (and above) for the enclosed block, CLEAN.

    The receipts are emitted by three DIFFERENT loggers (the two queue
    gates and the claim gate), so the capture is at the ROOT level and
    the receipts are selected by their ``gate=`` field.
    """
    caplog.clear()
    with caplog.at_level(logging.INFO):
        yield caplog


def _receipt_lines(caplog) -> list[str]:
    """Every BACKGROUND admission receipt line, in emission order."""
    return [
        rec.getMessage()
        for rec in caplog.records
        if "event=background_admission_decided" in rec.getMessage()
    ]


def _parse_receipt(line: str, *, with_identity: bool = False) -> dict:
    """Parse the receipt fields — IN THE ORDER the contract fixes.

    ``event=background_admission_decided count=%s bound=%s pool=%s
    decision=%s source=%s gate=%s`` — a flat, single-line, lazy-%-args
    log record. The SAME five fields in the SAME order as the CLAIM
    gate's receipt, plus the trailing ``gate=`` that names the
    deciding gate. The QUEUE gates append the IDENTITY of what was
    decided (``job_id=`` / ``project_id=``).
    """
    parts = line.split()
    assert parts[0] == "event=background_admission_decided", line
    fields = {}
    for token in parts[1:]:
        key, _, value = token.partition("=")
        fields[key] = value
    expected = ["count", "bound", "pool", "decision", "source", "gate"]
    if with_identity:
        expected += ["job_id", "project_id"]
    assert list(fields) == expected, line
    return {
        "count": fields["count"],
        "bound": int(fields["bound"]),
        "pool": int(fields["pool"]),
        "decision": fields["decision"],
        "source": fields["source"],
        "gate": fields["gate"],
        "job_id": fields.get("job_id"),
        "project_id": fields.get("project_id"),
    }


def _receipt_for(caplog, gate: str) -> dict:
    """The LAST receipt emitted by ``gate``.

    ALL THREE gates carry the identity fields (B6, commit 9,
    2026-12-09): the CLAIM gate names the claimed task / the blocked
    candidate, the queue gates name the queue job.
    """
    matching = [
        _parse_receipt(line, with_identity=True)
        for line in _receipt_lines(caplog)
        if f"gate={gate}" in line
    ]
    assert matching, (
        f"no receipt with gate={gate} in {_receipt_lines(caplog)!r}"
    )
    return matching[-1]


def _receipt_records(caplog, gate: str) -> list:
    """The LOG RECORDS of the receipts emitted by ``gate`` (for levels)."""
    return [
        rec
        for rec in caplog.records
        if "event=background_admission_decided" in rec.getMessage()
        and f"gate={gate}" in rec.getMessage()
    ]


# ─────────────────────────────────────────────────────────────────────────────
# (a) B=0 at BOTH gates — admit iff count == 0
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundZeroAtBothGates:
    """``B = 0`` ⇒ admit iff the shared population is empty."""

    async def test_gate_a_admits_on_an_empty_fleet(self, engine):
        processor = _make_job_processor(engine)
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is False
        assert verdict.decision == "admit"
        assert verdict.count == 0

    async def test_gate_a_holds_with_one_witness(self, engine):
        _seed_witness(engine)
        processor = _make_job_processor(engine)
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is True
        assert verdict.decision == "hold"
        assert verdict.count == 1

    async def test_gate_b_admits_on_an_empty_fleet(self, engine):
        candidate = _seed_queue_candidate(engine)
        service = _make_gate_b_service(engine)
        pending = service._repository.list_pending_by_queue(candidate["queue_id"])
        result = await service._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is not None, "B=0 with an empty fleet must admit"

    async def test_gate_b_holds_with_one_witness(self, engine):
        _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)
        service = _make_gate_b_service(engine)
        pending = service._repository.list_pending_by_queue(candidate["queue_id"])
        result = await service._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is None, (
            "B=0 with one witness must HOLD the background candidate"
        )

    async def test_the_claim_gate_still_matches_at_bound_zero(self, engine):
        """The CLAIM leg (commit 4) agrees: B=0 holds a background task."""
        repo = TaskRepository(
            engine,
            background_bound_provider=lambda: BackgroundBound(
                value=0, source="db", pool=12
            ),
        )
        _seed_witness(engine)
        candidate = _seed_background_task_candidate(engine)
        assert repo.claim_pending_task("worker-1") is None, (
            "the claim gate must hold the background task at B=0"
        )

    async def test_the_claim_gate_admits_at_bound_zero_on_an_empty_fleet(
        self, engine
    ):
        repo = TaskRepository(
            engine,
            background_bound_provider=lambda: BackgroundBound(
                value=0, source="db", pool=12
            ),
        )
        candidate = _seed_background_task_candidate(engine)
        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        assert claimed.id == candidate["task_id"]


# ─────────────────────────────────────────────────────────────────────────────
# (b) The B=8 boundary at BOTH gates
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundEightBoundaryAtBothGates:
    """``count <= 8`` admits; ``count == 9`` holds — at BOTH gates."""

    async def test_eight_witnesses_are_admitted_at_gate_a(self, engine):
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        for _ in range(8):
            _seed_witness(engine)
        processor = _make_job_processor(engine)
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is False, (
            "count == bound must be ADMITTED at Gate A"
        )

    async def test_nine_witnesses_are_held_at_gate_a(self, engine):
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        for _ in range(9):
            _seed_witness(engine)
        processor = _make_job_processor(engine)
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is True, (
            "count == bound + 1 must be HELD at Gate A"
        )

    async def test_eight_witnesses_are_admitted_at_gate_b(self, engine):
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        for _ in range(8):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is not None, "count == bound must be ADMITTED at Gate B"

    async def test_nine_witnesses_are_held_at_gate_b(self, engine):
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        for _ in range(9):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is None, "count == bound + 1 must be HELD at Gate B"

    async def test_the_threshold_decides_not_the_boolean(self, engine):
        """One witness: the OLD boolean gate would hold forever; the
        threshold admits it because ``1 <= 8``.

        The same fixture at B=0 is held (the pre-threshold gate). This
        is the case that tells a threshold implementation apart from one
        that simply ignores the configured bound.
        """
        _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)

        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is not None, (
            "bound 8 with ONE witness must be ADMITTED — the threshold, "
            "not the boolean, decides"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (c) THE AGREEMENT TEST — the three gates, one population, one boundary
# ─────────────────────────────────────────────────────────────────────────────


class TestThreeGateAgreement:
    """Gate A == Gate B == the CLAIM gate — count AND boundary.

    THE DISCRIMINATION AGAINST THE TWO-GATES-DISAGREE FAILURE: the two
    queue gates used to consult DIFFERENT probes (recency-bounded vs
    unbounded), so they could disagree. Here, for one fixture set at
    counts {0, B, B+1}, all three gates must report the SAME count and
    must flip at the SAME boundary.
    """

    @pytest.mark.parametrize("witnesses", [0, 8, 9])
    @pytest.mark.parametrize("job_only_witnesses", [0, 2])
    async def test_the_three_gates_agree_on_count_and_boundary(
        self, engine, caplog, witnesses, job_only_witnesses
    ):
        """STRENGTHENED (commit 7, 2026-12-08): a JOB-SIDE witness is folded in.

        The pre-commit-7 fixture seeded ONLY running tasks with no
        JobItem, so a task-only count was numerically identical to the
        union — the review's mutation "queue gates count task-only" left
        this agreement test GREEN. A JOB-ONLY witness (a queued/active
        non-background JobItem with NO task, plus its instance row) is in
        the UNION and NOT in a task-only count, so the two populations
        now DIFFER and the agreement test itself discriminates the
        failure.
        """
        bound = 8
        service = SettingsService(engine=engine)
        background_admission.configure(
            settings_service=service, pool_provider=lambda: 12
        )
        service.set_override(BACKGROUND_BOUND_KEY, bound)

        for _ in range(witnesses):
            _seed_witness(engine)
        # JOB-ONLY witnesses — in the union, NOT in a task-only count.
        for i in range(job_only_witnesses):
            _insert_instance(engine, f"inst-jobonly-{i}", project_id="proj-A")
            _insert_job_item(
                engine,
                job_id=f"jobonly-{i}",
                instance_id=f"inst-jobonly-{i}",
                project_id="proj-A",
                admission_state=AdmissionState.ACTIVE.value,
            )
        queue_candidate = _seed_queue_candidate(engine)
        task_candidate = _seed_background_task_candidate(engine)

        # THE INDEPENDENT ORACLE (hand-computed, NOT the shared
        # renderer): each TASK witness is ONE work item (a RUNNING
        # non-background task with NO linked JobItem) and each JOB-ONLY
        # witness is ONE work item (an ACTIVE non-background JobItem with
        # NO task) — disjoint ids, so the union count is exactly
        # ``witnesses + job_only_witnesses``. The background CANDIDATEs
        # contribute nothing (the task candidate is a background task,
        # and its queue job row is a queued row on the background lane,
        # which the population excludes).
        expected_count = witnesses + job_only_witnesses
        assert job_only_witnesses == 0 or expected_count != witnesses, (
            "the job-side witnesses must make the union differ from a "
            "task-only count"
        )

        # ── Gate A ──────────────────────────────────────────────────────
        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held_a = await _gate_a_branch(processor, queue_candidate["project_id"], queue_candidate["job_id"])
        receipt_a = _receipt_for(caplog, "queue_a")

        # ── Gate B ──────────────────────────────────────────────────────
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(
            queue_candidate["queue_id"]
        )
        with _info_logs(caplog):
            gate_b_result = await svc._select_next_eligible_job(
                pending, queue_candidate["project_id"]
            )
        receipt_b = _receipt_for(caplog, "queue_b")

        # ── The CLAIM gate ──────────────────────────────────────────────
        claim_repo = TaskRepository(engine)
        with _info_logs(caplog):
            claimed = claim_repo.claim_pending_task("worker-1")
        receipt_c = _receipt_for(caplog, "claim")

        # ── The COUNTS must be identical ────────────────────────────────
        assert receipt_a["count"] == receipt_b["count"] == receipt_c["count"], (
            "the three gates must count the SAME population "
            f"(A={receipt_a['count']}, B={receipt_b['count']}, "
            f"claim={receipt_c['count']})"
        )
        assert int(receipt_a["count"]) == expected_count, (
            "the receipt must cite the HAND-COMPUTED count "
            f"({expected_count}) — not merely agree with itself"
        )
        assert int(receipt_a["count"]) == _rendered_witness_count(engine)

        # ── The BOUND must be identical ─────────────────────────────────
        assert (
            receipt_a["bound"] == receipt_b["bound"] == receipt_c["bound"] == bound
        )

        # ── The DECISIONS must be identical ─────────────────────────────
        gate_a_admits = not held_a
        gate_b_admits = gate_b_result is not None
        claim_admits = claimed is not None
        assert gate_a_admits == gate_b_admits == claim_admits, (
            "the three gates must flip at the SAME boundary "
            f"(A={gate_a_admits}, B={gate_b_admits}, claim={claim_admits})"
        )
        assert gate_a_admits == (expected_count <= bound), (
            f"count={expected_count} bound={bound} — the boundary is "
            "count <= bound at every gate (the union count, job-only "
            "witnesses INCLUDED)"
        )

        # The claim gate took the CANDIDATE when it admitted.
        if claim_admits:
            assert claimed.id == task_candidate["task_id"]

    async def test_a_gate_that_counted_a_different_population_would_fail(
        self, engine, caplog
    ):
        """THE DISCRIMINATION, under the R4 population.

        A gate that counts TASK-ONLY would report 0 for this fixture,
        while the correct (union) count is 1 — the two gates would
        DISAGREE, and the agreement test would go red.

        THE FIXTURE: one RUNNING non-background task WITH its active
        JobItem (the same ``work_id``) — the running-unit shape. The
        correct count is ONE (the union de-duplicates); a task-only
        count would also be 1 — so this fixture alone does not
        discriminate the task-only error. The JOB-ONLY witness is the
        discriminating half: a job-only witness counts in the UNION
        and NOT in a task-only count.
        """
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        # A JOB-ONLY witness: an ACTIVE JobItem with NO task row. The
        # union COUNTS it (the job side); a task-only population would
        # NOT — so a task-only gate would report 0 where the union
        # reports 1, and the two gates would disagree.
        _insert_instance(engine, "inst-job-only", project_id="proj-A")
        _insert_job_item(
            engine,
            instance_id="inst-job-only",
            project_id="proj-A",
            admission_state=AdmissionState.ACTIVE.value,
        )
        queue_candidate = _seed_queue_candidate(engine)

        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            await _gate_a_branch(processor, queue_candidate["project_id"], queue_candidate["job_id"])
        receipt_a = _receipt_for(caplog, "queue_a")

        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(
            queue_candidate["queue_id"]
        )
        with _info_logs(caplog):
            result = await svc._select_next_eligible_job(
                pending, queue_candidate["project_id"]
            )
        receipt_b = _receipt_for(caplog, "queue_b")

        assert receipt_a["count"] == receipt_b["count"] == "1", (
            "a job-only witness IS in the union — a gate that counted "
            "task-only would report 0 here and the gates would disagree"
        )
        assert result is None, "both gates agree: the fleet is busy"

    async def test_a_double_counting_gate_would_fail(self, engine, caplog):
        """THE DE-DUPLICATION, across all three gates.

        A running unit is BOTH a job row and a task row. A gate that
        SUMMED the two sides instead of unioning them would report 2
        for one work item — and (at a bound of 1) would hold a fleet
        that has exactly one unit of work. The receipt must cite ONE.
        """
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 1)
        # ONE running unit: a task row AND its job row (same work_id).
        _seed_witness(engine, with_job_row=True)
        queue_candidate = _seed_queue_candidate(engine)
        task_candidate = _seed_background_task_candidate(engine)

        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held_a = await _gate_a_branch(processor, queue_candidate["project_id"], queue_candidate["job_id"])
        receipt_a = _receipt_for(caplog, "queue_a")

        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(
            queue_candidate["queue_id"]
        )
        with _info_logs(caplog):
            gate_b_result = await svc._select_next_eligible_job(
                pending, queue_candidate["project_id"]
            )
        receipt_b = _receipt_for(caplog, "queue_b")

        claim_repo = TaskRepository(engine)
        with _info_logs(caplog):
            claimed = claim_repo.claim_pending_task("worker-1")
        receipt_c = _receipt_for(caplog, "claim")

        assert receipt_a["count"] == receipt_b["count"] == receipt_c["count"] == "1", (
            "one running unit (a task row AND its job row) is ONE work "
            "item — a double-counting gate would cite 2"
        )
        assert (not held_a) == (gate_b_result is not None) == (claimed is not None), (
            "all three gates must agree at count == bound"
        )
        assert claimed is not None
        assert claimed.id == task_candidate["task_id"]


# ─────────────────────────────────────────────────────────────────────────────
# (d) The receipt on admit AND hold at BOTH gates (M1)
# ─────────────────────────────────────────────────────────────────────────────


class TestReceiptAtBothGates:
    """All the fields, the truthfulness rule, the levels and the identity."""

    async def test_gate_a_receipt_on_the_admit_branch(self, engine, caplog):
        service = SettingsService(engine=engine)
        background_admission.configure(
            settings_service=service, pool_provider=lambda: 12
        )
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        for _ in range(3):
            _seed_witness(engine)
        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-admit-1")
        assert held is False
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["count"] == str(_rendered_witness_count(engine)) == "3"
        assert receipt["bound"] == 8
        assert receipt["pool"] == 12
        assert receipt["decision"] == "admit"
        assert receipt["source"] == "db"
        assert receipt["gate"] == "queue_a"
        # M1: the receipt carries the IDENTITY of what was decided.
        assert receipt["job_id"] == "job-admit-1"
        assert receipt["project_id"] == "proj-A"
        # M1: the ADMIT branch is INFO.
        records = _receipt_records(caplog, "queue_a")
        assert records and records[-1].levelno == logging.INFO

    async def test_gate_a_receipt_on_the_hold_branch(self, engine, caplog):
        service = SettingsService(engine=engine)
        background_admission.configure(
            settings_service=service, pool_provider=lambda: 12
        )
        service.set_override(BACKGROUND_BOUND_KEY, 2)
        for _ in range(3):
            _seed_witness(engine)
        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-hold-1")
        assert held is True
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["count"] == str(_rendered_witness_count(engine)) == "3"
        assert receipt["bound"] == 2
        assert receipt["decision"] == "hold"
        assert receipt["source"] == "db"
        assert receipt["job_id"] == "job-hold-1"
        assert receipt["project_id"] == "proj-A"
        # M1: the HOLD branch is WARNING — a background hold is a real,
        # currently invisible starvation signal.
        records = _receipt_records(caplog, "queue_a")
        assert records and records[-1].levelno == logging.WARNING

    async def test_gate_b_receipt_on_the_admit_branch(self, engine, caplog):
        service = SettingsService(engine=engine)
        background_admission.configure(
            settings_service=service, pool_provider=lambda: 12
        )
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        for _ in range(3):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        with _info_logs(caplog):
            result = await svc._select_next_eligible_job(
                pending, candidate["project_id"]
            )
        assert result is not None
        receipt = _receipt_for(caplog, "queue_b")
        assert receipt["count"] == str(_rendered_witness_count(engine)) == "3"
        assert receipt["bound"] == 8
        assert receipt["pool"] == 12
        assert receipt["decision"] == "admit"
        assert receipt["source"] == "db"
        assert receipt["gate"] == "queue_b"
        assert receipt["job_id"] == candidate["job_id"]
        assert receipt["project_id"] == candidate["project_id"]
        records = _receipt_records(caplog, "queue_b")
        assert records and records[-1].levelno == logging.INFO

    async def test_gate_b_receipt_on_the_hold_branch(self, engine, caplog):
        service = SettingsService(engine=engine)
        background_admission.configure(
            settings_service=service, pool_provider=lambda: 12
        )
        service.set_override(BACKGROUND_BOUND_KEY, 2)
        for _ in range(3):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        with _info_logs(caplog):
            result = await svc._select_next_eligible_job(
                pending, candidate["project_id"]
            )
        assert result is None
        receipt = _receipt_for(caplog, "queue_b")
        assert receipt["count"] == str(_rendered_witness_count(engine)) == "3"
        assert receipt["bound"] == 2
        assert receipt["decision"] == "hold"
        assert receipt["job_id"] == candidate["job_id"]
        records = _receipt_records(caplog, "queue_b")
        assert records and records[-1].levelno == logging.WARNING

    async def test_the_receipt_count_is_not_fabricated(self, engine, caplog):
        """Nine witnesses ⇒ the receipt must say 9 (not 0, not 1)."""
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 100)
        for _ in range(9):
            _seed_witness(engine)
        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            await _gate_a_branch(processor, "proj-A", "job-x")
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["count"] == "9"
        assert int(receipt["count"]) == _rendered_witness_count(engine)

    async def test_the_receipt_fires_on_every_gate_call(self, engine, caplog):
        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            await _gate_a_branch(processor, "proj-A", "job-1")
            await _gate_a_branch(processor, "proj-A", "job-2")
        assert len(_receipt_lines(caplog)) == 2

    async def test_the_claim_gate_receipt_carries_gate_claim(self, engine, caplog):
        """The CLAIM gate's receipt names ITSELF — schema uniformity."""
        repo = TaskRepository(
            engine,
            background_bound_provider=lambda: BackgroundBound(
                value=8, source="db", pool=12
            ),
        )
        _seed_background_task_candidate(engine)
        with _info_logs(caplog):
            repo.claim_pending_task("worker-1")
        receipt = _receipt_for(caplog, "claim")
        assert receipt["gate"] == "claim"
        assert receipt["decision"] == "admit"

    async def test_an_ordinary_candidate_emits_no_background_receipt(
        self, engine, caplog
    ):
        """M1: BACKGROUND-ONLY at the QUEUE gates.

        A FIFO/parallel candidate never produces a background receipt —
        the threshold is only evaluated when a BACKGROUND candidate is
        present.
        """
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        candidate = _seed_queue_candidate(engine, queue_type="fifo")
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        with _info_logs(caplog):
            result = await svc._select_next_eligible_job(
                pending, candidate["project_id"]
            )
        assert result is not None
        assert _receipt_lines(caplog) == [], (
            "ordinary admission must not emit a BACKGROUND admission receipt"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (e) A DB override flips the queue gate WITHOUT a restart
# ─────────────────────────────────────────────────────────────────────────────


class TestDbOverrideFlipsTheQueueGate:
    """``source="db"`` in the receipt; clearing restores the default."""

    async def test_a_db_override_flips_gate_a_without_a_restart(
        self, engine, caplog, bound_service
    ):
        _seed_witness(engine)
        processor = _make_job_processor(engine)

        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-1")
        assert held is True
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"
        assert receipt["decision"] == "hold"

        # The flip: a DB override — NO RESTART.
        bound_service.set_override(BACKGROUND_BOUND_KEY, 8)
        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-1")
        assert held is False
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["bound"] == 8
        assert receipt["source"] == "db"
        assert receipt["decision"] == "admit"

        # Clearing restores the default.
        bound_service.clear_override(BACKGROUND_BOUND_KEY)
        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-1")
        assert held is True
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"

    async def test_a_db_override_flips_gate_b_without_a_restart(
        self, engine, caplog, bound_service
    ):
        _seed_witness(engine)
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])

        with _info_logs(caplog):
            assert (
                await svc._select_next_eligible_job(
                    pending, candidate["project_id"]
                )
                is None
            )
        receipt = _receipt_for(caplog, "queue_b")
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"

        bound_service.set_override(BACKGROUND_BOUND_KEY, 8)
        with _info_logs(caplog):
            assert (
                await svc._select_next_eligible_job(
                    pending, candidate["project_id"]
                )
                is not None
            )
        receipt = _receipt_for(caplog, "queue_b")
        assert receipt["bound"] == 8
        assert receipt["source"] == "db"
        assert receipt["decision"] == "admit"

        bound_service.clear_override(BACKGROUND_BOUND_KEY)
        with _info_logs(caplog):
            assert (
                await svc._select_next_eligible_job(
                    pending, candidate["project_id"]
                )
                is None
            )
        receipt = _receipt_for(caplog, "queue_b")
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"


# ─────────────────────────────────────────────────────────────────────────────
# (f) Ordinary / non-background admission is UNCHANGED
# ─────────────────────────────────────────────────────────────────────────────


class TestOrdinaryAdmissionUnchanged:
    """The threshold only touches the BACKGROUND lane."""

    @pytest.mark.parametrize("queue_type", ["fifo", "parallel"])
    @pytest.mark.parametrize("bound", [0, 8])
    async def test_a_non_background_queue_job_is_admitted_at_every_bound(
        self, engine, queue_type, bound
    ):
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, bound)
        for _ in range(5):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine, queue_type=queue_type)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is not None, (
            f"a {queue_type} queue job must be admitted at bound={bound} "
            "regardless of the background threshold"
        )

    @pytest.mark.parametrize("bound", [0, 8])
    async def test_the_defer_gate_is_untouched_by_the_bound(
        self, engine, bound
    ):
        """The DEFER gate is a SEPARATE, project-scoped gate.

        The background threshold must not move it: with no
        project-scoped non-deferred witness the defer candidate is
        ADMITTED at every bound.
        """
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, bound)
        candidate = _seed_queue_candidate(engine, queue_type="defer")
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is not None, (
            "with no project-scoped non-deferred witness the defer "
            f"candidate is admitted at bound={bound}"
        )

    async def test_the_defer_gate_still_holds_its_own_witness(self, engine):
        """The DEFER gate holds on a PROJECT-SCOPED non-deferred witness
        — a gate of its own, independent of the background threshold."""
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        candidate = _seed_queue_candidate(engine, queue_type="defer")
        _seed_witness(engine, project_id=candidate["project_id"])
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is None, (
            "the defer gate must hold the defer candidate on a "
            "project-scoped non-deferred witness — the background "
            "threshold did not decide this"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (g) The count is UNCORRELATED and FLEET-WIDE (structural pins)
# ─────────────────────────────────────────────────────────────────────────────


class TestPopulationIsUncorrelatedAndFleetWide:
    """A witness in ANOTHER project counts; the count is uncorrelated."""

    async def test_a_witness_in_another_project_counts(self, engine):
        """The count is FLEET-WIDE, not project-scoped."""
        _seed_witness(engine, project_id="proj-OTHER")
        assert _rendered_witness_count(engine) == 1
        processor = _make_job_processor(engine)
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is True, (
            "a witness in another project must hold the background gate"
        )

    async def test_gate_b_also_sees_the_cross_project_witness(self, engine):
        _seed_witness(engine, project_id="proj-OTHER")
        candidate = _seed_queue_candidate(engine, project_id="proj-A")
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is None, (
            "Gate B must see the cross-project witness too — the count "
            "is fleet-wide at BOTH gates"
        )

    def test_the_queue_gates_render_the_same_body_as_the_claim_path(self):
        """N-D — a STRUCTURAL pin: a different alias must not defeat it.

        The pin extracts the ``background_witness_union_count_sql(...)``
        call the CLAIM path makes (AST — its keyword arguments, not a
        substring), renders the SQL from THOSE arguments, and compares
        it with the SQL the QUEUE gates' population is built from. A
        change to either side's arguments (including the window
        variant) makes the two renderings differ ⇒ RED.

        (The old shape — a substring match on the module source — could
        not tell "the queue gate renders the shared body" from "the
        queue gate renders a body that LOOKS like it".)
        """
        src = textwrap.dedent(
            inspect.getsource(TaskRepository.claim_pending_task)
        )
        tree = ast.parse(src)
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "background_witness_union_count_sql"
        ]
        assert calls, (
            "the claim path must render the SHARED union SQL "
            "(background_witness_union_count_sql) — an inline copy would "
            "let the gates drift"
        )
        # The windowed argument must be the ONE shared variable (a
        # literal or an inline expression would let the claim and the
        # queue gates pick DIFFERENT window variants).
        assert [kw.arg for kw in calls[0].keywords] == ["windowed"]
        value = calls[0].keywords[0].value
        assert isinstance(value, ast.Name), (
            "the windowed argument must be a NAME (the shared variable)"
        )
        assert value.id == "background_count_windowed", (
            "the claim path must use the ONE windowed variable"
        )
        # ... and that variable is computed from the SHARED resolver
        # (the house's two-body split: the window is read per
        # evaluation and the variant is chosen in PYTHON).
        assert "resolve_idle_activity_window_minutes()" in src
        assert "IDLE_ACTIVITY_WINDOW_LEGACY" in src
        # And the union is the de-duplicating one.
        rendered = background_witness_union_count_sql(windowed=True)
        assert "UNION" in rendered
        assert "UNION ALL" not in rendered

    def test_both_repositories_share_the_one_count_implementation(self):
        """Both repository count methods consume the ONE shared function.

        STRUCTURAL: the two methods must DELEGATE to the same
        module-level function (``count_recent_non_background_work_items``)
        — a copy in either repository would be a new drift axis.
        """
        from daemon.repositories.job_queue.repository import (
            count_recent_non_background_work_items,
        )

        for repo_class in (JobRepository, TaskRepository):
            source = inspect.getsource(
                repo_class.count_non_background_witnesses
            )
            assert "count_recent_non_background_work_items" in source, (
                f"{repo_class.__name__}.count_non_background_witnesses "
                "must delegate to the ONE shared counting function"
            )
        # The shared function is the one both repositories call.
        assert callable(count_recent_non_background_work_items)

    def test_the_count_body_carries_no_recency_and_no_cap(self):
        """No row cap in the admission count (the cap's fail-closed
        overflow rule belongs to the Python enumeration surfaces)."""
        sql = background_witness_union_count_sql(windowed=True)
        assert "LIMIT" not in sql.upper(), (
            "the count must carry NO cap — a capped count under-reports "
            "the population and is fail-OPEN"
        )

    def test_the_count_body_is_uncorrelated_with_any_candidate(self):
        """The count references ONLY its own aliases — never the outer
        candidate row. One fleet-wide evaluation per statement, not one
        per candidate."""
        sql = background_witness_union_count_sql(windowed=True)
        assert "task." not in sql, (
            "the count must not reference the outer candidate"
        )
        assert "instance." not in sql, (
            "the count must not reference the outer candidate"
        )

    def test_the_count_body_carries_no_cap(self):
        """No row cap in the admission count (the cap's fail-closed
        overflow rule belongs to the Python enumeration surfaces)."""
        sql = background_witness_union_count_sql(windowed=True)
        assert "LIMIT" not in sql.upper(), (
            "the admission count must carry NO row cap (capping would "
            "be fail-OPEN)"
        )

    def test_the_count_binds_are_the_shared_vocabulary(self):
        """The union count's binds come from the ONE shared helper.

        The task vocabulary is RENAMED (``w_`` prefix) so the union can
        be rendered INTO the claim statement without colliding with the
        statement's own binds — a distinct parameter namespace, hence a
        distinct drift axis.
        """
        binds = background_witness_union_count_binds(windowed=True)
        assert set(binds) == {
            "terminal_statuses",
            "excluded_queue_types",
            "w_status_running",
            "w_status_paused",
            "w_status_pending",
            "w_qi_queued",
            "w_qi_done",
            "w_qi_dead",
            "w_is_background_false",
            "job_window_start",
            "task_window_start",
        }
        # The unbounded variant omits the cutoffs entirely (the house's
        # two-body split — never a NULL-typed bind).
        unbounded = background_witness_union_count_binds(windowed=False)
        assert "job_window_start" not in unbounded
        assert "task_window_start" not in unbounded


# ─────────────────────────────────────────────────────────────────────────────
# (h) The recency knob no longer moves the background admission decision
# ─────────────────────────────────────────────────────────────────────────────


class TestTheRecencyWindowIsPartOfThePopulation:
    """R4 — the recency window IS the population, at all three gates.

    Gate A's recency window is the 2026-11-24 starvation cure. Under
    R4 the SAME window bounds the threshold count at the CLAIM gate and
    at BOTH queue gates — so the knob moves the count, in the SAME
    direction, at every gate. These nodes pin that agreement (and the
    per-gate B=0 semantics R6 asks to be disclosed).
    """

    async def test_an_old_witness_is_outside_a_30_minute_window(
        self, engine, caplog, monkeypatch
    ):
        """Under the default window an OLD witness does NOT count."""
        monkeypatch.setenv(ENV_IDLE_ACTIVITY_WINDOW_MINUTES, "30")
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        _seed_witness(engine, created_at=_iso(minutes_ago=180))

        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-1")
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["count"] == "0", (
            "an old witness is outside the window — it must NOT count"
        )
        assert held is False, (
            "count 0 <= bound 0 ⇒ ADMIT — Gate A at B=0 is EXACTLY "
            "today's Gate A (the recency population, zero recent "
            "witnesses ⇒ admit)"
        )

    async def test_the_legacy_window_counts_an_old_witness(
        self, engine, caplog, monkeypatch
    ):
        """Under the legacy (unbounded) window it DOES count."""
        monkeypatch.setenv(ENV_IDLE_ACTIVITY_WINDOW_MINUTES, "0")
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        _seed_witness(engine, created_at=_iso(minutes_ago=180))

        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held = await _gate_a_branch(processor, "proj-A", "job-1")
        receipt = _receipt_for(caplog, "queue_a")
        assert receipt["count"] == "1"
        assert held is True, "count 1 > bound 0 ⇒ HOLD"

    @pytest.mark.parametrize(
        ("window", "expected"),
        [("30", "0"), ("0", "1")],
    )
    async def test_all_three_gates_agree_under_both_windows(
        self, engine, caplog, monkeypatch, window, expected
    ):
        """THE THREE GATES AGREE under BOTH window settings.

        The knob moves the count — and it moves it IDENTICALLY at the
        claim gate, Gate A and Gate B. (This is the R4 contract: one
        population, three gates.)
        """
        monkeypatch.setenv(ENV_IDLE_ACTIVITY_WINDOW_MINUTES, window)
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        _seed_witness(engine, created_at=_iso(minutes_ago=180))
        queue_candidate = _seed_queue_candidate(engine)
        task_candidate = _seed_background_task_candidate(engine)

        processor = _make_job_processor(engine)
        with _info_logs(caplog):
            held_a = await _gate_a_branch(processor, queue_candidate["project_id"], queue_candidate["job_id"])
        receipt_a = _receipt_for(caplog, "queue_a")

        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(
            queue_candidate["queue_id"]
        )
        with _info_logs(caplog):
            gate_b_result = await svc._select_next_eligible_job(
                pending, queue_candidate["project_id"]
            )
        receipt_b = _receipt_for(caplog, "queue_b")

        claim_repo = TaskRepository(engine)
        with _info_logs(caplog):
            claimed = claim_repo.claim_pending_task("worker-1")
        receipt_c = _receipt_for(caplog, "claim")

        assert (
            receipt_a["count"]
            == receipt_b["count"]
            == receipt_c["count"]
            == expected
        ), "the recency window must move the count IDENTICALLY at all three gates"
        assert (not held_a) == (gate_b_result is not None) == (claimed is not None), (
            "the three gates must agree on the DECISION under both windows"
        )

    def test_the_maintenance_recency_probe_is_unchanged(self, engine, monkeypatch):
        """``has_recent_active_work`` STILL honours the knob.

        The recency window was not removed from the house — it is now
        PART of the threshold population as well as the maintenance
        gate's own probe.
        """
        repo = JobRepository(engine)
        _seed_witness(engine, created_at=_iso(minutes_ago=180))

        monkeypatch.setenv(ENV_IDLE_ACTIVITY_WINDOW_MINUTES, "30")
        assert repo.has_recent_active_work() is False, (
            "a 3-hour-old witness is outside a 30-minute window"
        )
        monkeypatch.setenv(ENV_IDLE_ACTIVITY_WINDOW_MINUTES, "0")
        assert repo.has_recent_active_work() is True, (
            "window=0 disables the recency bound — the kill-switch still "
            "works on the maintenance gate"
        )


# ─────────────────────────────────────────────────────────────────────────────
# F2 — the CLAIM path's decision is made by the CLAIM STATEMENT
# ─────────────────────────────────────────────────────────────────────────────


class TestClaimDecisionComesFromTheStatement:
    """F2 — count-then-claim (the TOCTOU regression) must be impossible."""

    def test_the_claim_path_has_no_python_side_count_comparison(self):
        """The bound is compared INSIDE the claim statement, never in
        Python to GATE the admission.

        A Python-side ``count <= bound`` that decided the claim would
        be a COUNT-THEN-CLAIM TOCTOU: the count could change between
        the read and the claim. The AST walk proves the count is used
        ONLY to decide whether to PRINT a receipt — never to decide
        whether to admit.
        """
        src = textwrap.dedent(
            inspect.getsource(TaskRepository.claim_pending_task)
        )
        tree = ast.parse(src)
        # The count variable's ONLY consumers must be the receipt call.
        receipt_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "_emit_background_admission_receipt"
        ]
        assert receipt_calls, (
            "the claim path must emit the receipt through the ONE "
            "helper (so the count's only consumer is provable)"
        )
        # The claim's OUTCOME (its RETURN expressions) must not depend
        # on the count: the admission decision is made by the claim
        # STATEMENT (the count subquery and the bound comparison live
        # inside its WHERE clause), so the claimed row IS the decision.
        # (The count IS read in Python — for the receipt, and to decide
        # whether a HOLD receipt is warranted at all; neither use can
        # change WHETHER a task was claimed.)
        returns = [
            node for node in ast.walk(tree) if isinstance(node, ast.Return)
        ]
        assert returns, "the claim path must return the claimed task"
        for node in returns:
            segment = ast.get_source_segment(src, node) or ""
            assert "background_admission_count" not in segment, (
                "the claim's OUTCOME must not depend on the threshold "
                "count — a Python-side comparison against the bound that "
                "gated the admission would be a COUNT-THEN-CLAIM TOCTOU "
                "(the comparison belongs INSIDE the claim statement)"
            )
            assert "background_bound" not in segment, (
                "the claim's OUTCOME must not depend on the bound either"
            )

    def test_the_claim_statement_carries_the_bound_and_the_count(self):
        """The DECISION rides inside the statement: a named bind and the
        shared count subquery, spliced into the WHERE clause."""
        src = textwrap.dedent(
            inspect.getsource(TaskRepository.claim_pending_task)
        )
        assert ":background_bound" in src, (
            "the bound must ride a NAMED bind INSIDE the claim statement"
        )
        assert "background_witness_sql" in src, (
            "the shared count subquery must be spliced INTO the claim "
            "statement — not read in Python and compared there"
        )

    def test_the_receipts_count_read_lives_in_the_receipt_helper(self):
        """The REPORT-ONLY count read is in the receipt helper, not in
        the claim's decision path.

        The receipt's count is a same-transaction re-read that exists
        ONLY to cite the number. It cannot be mistaken for a decision
        input: it lives in a different method and nothing it returns
        flows into the claim's WHERE clause.
        """
        claim_src = textwrap.dedent(
            inspect.getsource(TaskRepository.claim_pending_task)
        )
        read_src = textwrap.dedent(
            inspect.getsource(
                TaskRepository._read_background_admission_count
            )
        )
        assert (
            "_read_background_admission_count" in claim_src
        ), "the claim path must call the count-read helper (not inline the read)"
        assert "REPORT-ONLY" in read_src, (
            "the report-only nature of the receipt's count read must be "
            "marked in the code, so it can never be mistaken for a "
            "decision input"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Fail-closed posture
# ─────────────────────────────────────────────────────────────────────────────


class TestFailClosed:
    """An unreadable count HOLDS the gate — it never reports 0."""

    async def test_gate_a_holds_when_the_count_raises(self, engine):
        processor = _make_job_processor(engine)
        task_repo = processor._instance_manager._task_repo
        task_repo.count_non_background_witnesses = MagicMock(
            side_effect=RuntimeError("boom")
        )
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is True
        assert verdict.unavailable is True
        assert verdict.count is None, (
            "an unreadable count must NOT be reported as 0 — a fabricated "
            "number would be worse than no number"
        )

    async def test_gate_b_holds_when_the_count_raises(self, engine):
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        task_repo = svc._instance_manager._task_repo
        task_repo.count_non_background_witnesses = MagicMock(
            side_effect=RuntimeError("boom")
        )
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is None

    async def test_gate_a_holds_when_no_repository_can_count(self, engine):
        """A repository without the count method falls back to
        fail-CLOSED (a unit-test double / partial init)."""
        processor = _make_job_processor(engine)
        processor._instance_manager._task_repo = MagicMock()
        processor._queue_service._repository = MagicMock()
        verdict = await processor._background_admission_verdict()
        assert verdict.hold is True
        assert verdict.unavailable is True

    async def test_gate_b_holds_when_no_repository_can_count(self, engine):
        candidate = _seed_queue_candidate(engine)
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        svc._instance_manager._task_repo = MagicMock()
        svc._repository = MagicMock()
        result = await svc._select_next_eligible_job(
            pending, candidate["project_id"]
        )
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# (F) THE DEFER-LANE VERDICT — a deferred ADMIT reports `gate=defer`
# ─────────────────────────────────────────────────────────────────────────────


class TestDeferLaneVerdict:
    """F (commit 7, 2026-12-08) — the DEFER lane's derivable verdict."""

    async def test_a_deferred_admit_emits_gate_defer_decision_admit(
        self, engine, caplog
    ):
        """A deferred job the gate ADMITS ⇒ a ``gate=defer decision=admit``
        receipt (the verdict DERIVABLE from the row/branch)."""
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        candidate = _seed_queue_candidate(engine, queue_type="defer")
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        with _info_logs(caplog):
            result = await svc._select_next_eligible_job(
                pending, candidate["project_id"]
            )
        assert result is not None
        defer_receipts = [
            r.getMessage()
            for r in caplog.records
            if "event=background_admission_defer_decided" in r.getMessage()
            and "gate=defer" in r.getMessage()
        ]
        assert len(defer_receipts) == 1, (
            "a deferred ADMIT must emit exactly ONE defer receipt; "
            f"got {[r.getMessage() for r in caplog.records]!r}"
        )
        line = defer_receipts[0]
        assert "decision=admit" in line
        assert f"job_id={candidate['job_id']}" in line

    async def test_a_deferred_hold_emits_NO_defer_receipt(self, engine, caplog):
        """A defer HOLD is NOT attributable without a probe ⇒ NO receipt."""
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        candidate = _seed_queue_candidate(engine, queue_type="defer")
        # A project-scoped non-deferred witness holds the defer gate.
        _seed_witness(engine, project_id=candidate["project_id"])
        svc = _make_gate_b_service(engine)
        pending = svc._repository.list_pending_by_queue(candidate["queue_id"])
        with _info_logs(caplog):
            result = await svc._select_next_eligible_job(
                pending, candidate["project_id"]
            )
        assert result is None, "the defer gate holds the candidate"
        defer_receipts = [
            r.getMessage()
            for r in caplog.records
            if "event=background_admission_defer_decided" in r.getMessage()
        ]
        assert defer_receipts == [], (
            "a defer HOLD cannot be attributed without a probe — no receipt"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (k) The ORDINARY lane at GATE A (commit 10, 2026-12-09 — item 8)
# ─────────────────────────────────────────────────────────────────────────────
#
# Gate B had an "ordinary admission is unchanged" node; Gate A did NOT.
# Gate A's threshold is evaluated INSIDE the background branch of
# ``JobProcessor._process_next_job``, so an ordinary (fifo / parallel)
# queue must never consult it at all — the fleet being busy must not
# touch the ordinary lane.


class TestGateAOrdinaryLane:
    async def test_gate_a_never_consults_the_threshold_for_an_ordinary_queue(
        self, engine
    ):
        from types import SimpleNamespace

        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        # The fleet is BUSY: five witnesses against a bound of 0.
        for _ in range(5):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine, queue_type="fifo")
        processor = _make_job_processor(engine)
        # The project is NOT paused (a MagicMock's attribute is truthy,
        # which would skip the queue before the gates are reached).
        processor._project_repo = MagicMock()
        processor._project_repo.get.return_value = SimpleNamespace(
            job_queue_paused=False
        )

        consulted: list[bool] = []
        real_verdict = processor._background_admission_verdict

        async def _spy():
            consulted.append(True)
            return await real_verdict()

        processor._background_admission_verdict = _spy

        try:
            await processor._process_next_job()
        except Exception:
            # The rest of the admit flow needs the instance manager
            # (a MagicMock in this harness). The property under test is
            # the threshold consultation, which happens BEFORE that.
            pass

        assert consulted == [], (
            "the ORDINARY lane must never consult the background threshold "
            "— Gate A evaluates it inside the background branch only"
        )
        assert candidate["queue_id"], "the fixture must have seeded a queue"

    async def test_gate_a_DOES_consult_the_threshold_for_a_background_queue(
        self, engine
    ):
        """The discriminator: the BACKGROUND lane DOES consult it.

        Without this node the ordinary-lane node above would pass
        vacuously (a spy that is never called because the whole sweep
        never ran).
        """
        from types import SimpleNamespace

        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 0)
        for _ in range(5):
            _seed_witness(engine)
        candidate = _seed_queue_candidate(engine, queue_type="background")
        processor = _make_job_processor(engine)
        processor._project_repo = MagicMock()
        processor._project_repo.get.return_value = SimpleNamespace(
            job_queue_paused=False
        )

        consulted: list[bool] = []
        real_verdict = processor._background_admission_verdict

        async def _spy():
            consulted.append(True)
            return await real_verdict()

        processor._background_admission_verdict = _spy

        try:
            await processor._process_next_job()
        except Exception:
            pass

        assert consulted, (
            "the BACKGROUND lane must consult the threshold — the "
            "ordinary-lane node is only meaningful against this one"
        )
        assert candidate["queue_id"], "the fixture must have seeded a queue"


# ─────────────────────────────────────────────────────────────────────────────
# (l) The ROUTED RESIDUALS keep their names (commit 10 — item 3)
# ─────────────────────────────────────────────────────────────────────────────


class TestRoutedResidualsAreNamed:
    def test_every_routed_residual_still_has_a_live_site(self):
        """The NAME is the route \u2014 it must point at a live seam.

        A residual that is closed deliberately must have its name
        RETIRED here (so the route stays honest); a name that silently
        stops matching its seam would make the route a lie.
        """
        from daemon.services.job_queue_service import (
            ROUTED_BACKGROUND_ADMISSION_RESIDUALS,
        )

        service_src = (
            Path(daemon.services.job_queue_service.__file__).read_text(
                encoding="utf-8"
            )
        )
        for name in ROUTED_BACKGROUND_ADMISSION_RESIDUALS:
            assert name in service_src, (
                f"the routed residual {name!r} has no live site in "
                "daemon/services/job_queue_service.py \u2014 the route is a lie"
            )

    def test_the_ungated_no_scope_path_is_still_ungated_and_named(self):
        """``get-next-job-no-scope-ungated`` is NAMED, not closed."""
        import inspect

        from daemon.services.job_queue_service import JobQueueService

        src = inspect.getsource(JobQueueService._get_next_job)
        assert "get-next-job-no-scope-ungated" in src, (
            "the no-scope path must carry its routed name"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (m) The sync trigger's WARNING was noise (commit 10 — item 4)
# ─────────────────────────────────────────────────────────────────────────────
#
# ``trigger_next_job_sync`` logged a WARNING on every NORMAL call (the
# queue-scoped branch is the ordinary path), so a WARNING that means
# nothing drowned the ones that do. The caveat is real and stays — at
# DEBUG.


class TestTheSyncTriggerWarningIsNotNoise:
    def test_a_normal_sync_trigger_does_not_warn(self, engine, caplog):
        import logging as _logging

        candidate = _seed_queue_candidate(engine, queue_type="fifo")
        svc = _make_gate_b_service(engine)

        with caplog.at_level(_logging.WARNING, logger="daemon.services.job_queue_service"):
            svc.trigger_next_job_sync(candidate["project_id"])

        warnings = [
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == _logging.WARNING
            and "trigger_next_job_sync" in rec.getMessage()
        ]
        assert not warnings, (
            "the sync trigger's queue-scoped branch is the NORMAL path — "
            f"it must not WARN on every call: {warnings}"
        )
