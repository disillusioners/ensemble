"""Claim-path <-> probe parity for the TASK-side idle gates (2026-12-08).

The atomic claim path (``TaskRepository.claim_pending_task``) folds the
DEFER and BACKGROUND idle gates into its inner SELECT. It used to carry
an INLINE COPY of the task-side witness predicate that was STRICTER than
the standalone admission probes (``has_active_non_deferred_work`` /
``has_active_non_background_work``):

* the inline copy counted a PENDING task whose linked JobItem is still
  ``admission_state='queued'`` (never admitted — the claim's own
  queue-awareness guard makes it unclaimable), and
* the inline copy counted a RUNNING/PAUSED task whose linked JobItem is
  already terminal (``done``/``dead``) (an orphan).

The probes excluded both classes (FIX 2A, 2026-08-10; Phase-2 defensive,
2026-08-11). The code comment asserting that the claim path and the
admission probe "cannot disagree" was therefore FALSE as written.

This file pins the RESTORED invariant: one shared definition, consumed by
the claim path and by both probes. The tests discriminate in BOTH
directions — a fix that merely loosened the gate (dropping the whole
pending class, or the running/paused class, or narrowing the background
gate to the candidate's project, or dropping the ``JOIN instances``)
fails here.

FRAMING NOTE: the divergence is a CORRECTNESS/FIDELITY defect. It removes
a LATENT class (a single never-admitted or already-finished task
ANYWHERE in the house would starve ALL background work in ALL projects).
It is NOT a claim about a measured live backlog — against the live
population at census time the exclusion classes were empty, so the
change is population-neutral there.

Test pattern mirrors ``tests/job_queue/test_phase2_defensive_idle_gate.py``:
raw-SQL seeding via ``_insert_instance`` / ``_insert_task`` /
``_insert_job_item`` helpers + the session-scoped ``engine`` fixture from
``tests/job_queue/conftest.py``.
"""

import importlib
import inspect
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.task.models import TaskStatus, TaskType
from daemon.repositories.task.repository import TaskRepository


def _idle_predicate_sql():
    """Import the shared idle-predicate module lazily.

    Lazily (not at module import) so this file can also be executed
    against a tree that does NOT carry the shared renderer — the
    behavioural tests below then produce a meaningful RED count instead
    of a collection error, which is what makes the before/after
    comparison honest.
    """
    return importlib.import_module(
        "daemon.repositories.job_queue._idle_predicate_sql"
    )


def _shared_renderer():
    """The shared task-side witness renderer, or a skip if absent.

    The STRUCTURAL tests only apply to a tree that has the shared
    definition; on a pre-fix tree they skip (the behavioural tests are
    the discriminating ones).
    """
    mod = _idle_predicate_sql()
    renderer = getattr(mod, "task_idle_witness_body", None)
    if renderer is None:
        pytest.skip(
            "this tree has no shared task-side idle-witness renderer"
        )
    return mod, renderer


# ─────────────────────────────────────────────────────────────────────────────
# Helpers (raw-SQL seeding — no API-level coupling)
# ─────────────────────────────────────────────────────────────────────────────


def _now_str(offset_seconds: int = 0) -> str:
    """The claim's ``:now_str`` format (same shape the repo builds).

    ``next_retry_at`` is a TEXT column compared lexicographically against
    ``:now_str``; the format must match exactly or the comparison is
    meaningless.
    """
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f") + moment.strftime("%z")


def _insert_instance(
    engine,
    instance_id: str,
    project_id: str = "proj-A",
    status: str = "running",
) -> None:
    """Insert a minimal Instance row directly via raw SQL.

    The task-side predicate joins ``task`` against ``instances`` (INNER
    join), so a matching ``instances`` row must exist for the task to be
    a witness.
    """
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
) -> int:
    """Insert a task row directly via raw SQL and return its primary key."""
    work_id = work_id or str(uuid.uuid4())
    created_at = datetime.now(timezone.utc)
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
                "created_at": created_at,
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
    instance_id: str,
    project_id: str = "proj-A",
    admission_state: str = AdmissionState.QUEUED.value,
    deleted_at: str | None = None,
    job_type: str = "task",
) -> str:
    """Insert a JobItem row directly via raw SQL. Returns the job_id.

    ``deleted_at`` is explicit: the witness subquery filters on
    ``_qi.deleted_at IS NULL``, so a soft-deleted JobItem must NOT
    trigger either exclusion.
    """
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
                "queue_id": None,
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


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def task_repository(engine):
    """TaskRepository backed by the session-scoped in-memory engine."""
    return TaskRepository(engine)


# ─────────────────────────────────────────────────────────────────────────────
# Seeding helpers
# ─────────────────────────────────────────────────────────────────────────────


def _seed_blocker(
    engine,
    *,
    status: str,
    admission_state: str | None = None,
    project_id: str = "proj-A",
    instance_id: str | None = None,
    deleted_at: str | None = None,
    instance_row: bool = True,
) -> dict:
    """Seed ONE blocker task (a potential witness for the idle gates).

    The blocker lives on its OWN instance so the claim's per-instance
    running-task guard never masks the gate under test. A PENDING
    blocker gets a future ``next_retry_at`` so the claim cannot pick the
    BLOCKER instead of the candidate under test — the blocker's
    un-claimability then comes from its own backoff schedule and not
    from the gate, which keeps the assertion about the gate honest.

    Returns a dict with the seeded identifiers.
    """
    instance_id = instance_id or f"inst-blocker-{uuid.uuid4().hex[:8]}"
    if instance_row:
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
    )
    if admission_state is not None:
        _insert_job_item(
            engine,
            job_id=work_id,
            instance_id=instance_id,
            project_id=project_id,
            admission_state=admission_state,
            deleted_at=deleted_at,
        )
    return {
        "task_id": task_id,
        "work_id": work_id,
        "instance_id": instance_id,
        "project_id": project_id,
    }


def _seed_candidate(
    engine,
    *,
    is_background: bool = False,
    is_deferred: bool = False,
    project_id: str = "proj-A",
    instance_id: str | None = None,
) -> dict:
    """Seed ONE candidate task (the row the claim is expected to take).

    The candidate is on its own instance, has NO linked JobItem (so the
    claim's queue-awareness guard never masks it) and is immediately
    eligible (no ``next_retry_at``).
    """
    instance_id = instance_id or f"inst-candidate-{uuid.uuid4().hex[:8]}"
    _insert_instance(engine, instance_id, project_id=project_id)
    task_id = _insert_task(
        engine,
        instance_id=instance_id,
        status=TaskStatus.PENDING.value,
        is_deferred=is_deferred,
        is_background=is_background,
        next_retry_at=None,
    )
    return {
        "task_id": task_id,
        "instance_id": instance_id,
        "project_id": project_id,
    }


#: The blocker populations exercised by the background-gate tests.
#:
#: ``blocks`` is the EXPECTED verdict: True -> the blocker is a witness
#: (the background candidate must NOT be claimed); False -> the blocker
#: is NOT a witness (the background candidate MUST be claimed).
BLOCKER_POPULATIONS = {
    # LIVE foreground work — must block.
    "running_no_jobitem": dict(status=TaskStatus.RUNNING.value),
    "paused_no_jobitem": dict(status=TaskStatus.PAUSED.value),
    "running_active_jobitem": dict(
        status=TaskStatus.RUNNING.value,
        admission_state=AdmissionState.ACTIVE.value,
    ),
    "paused_active_jobitem": dict(
        status=TaskStatus.PAUSED.value,
        admission_state=AdmissionState.ACTIVE.value,
    ),
    # Claimable pending work — must block.
    "pending_no_jobitem": dict(status=TaskStatus.PENDING.value),
    "pending_active_jobitem": dict(
        status=TaskStatus.PENDING.value,
        admission_state=AdmissionState.ACTIVE.value,
    ),
    # NEVER-ADMITTED pending work (FIX 2A class) — must NOT block.
    "pending_queued_jobitem": dict(
        status=TaskStatus.PENDING.value,
        admission_state=AdmissionState.QUEUED.value,
    ),
    # ORPHANED work (Phase-2 defensive class) — must NOT block.
    "running_done_jobitem": dict(
        status=TaskStatus.RUNNING.value,
        admission_state=AdmissionState.DONE.value,
    ),
    "running_dead_jobitem": dict(
        status=TaskStatus.RUNNING.value,
        admission_state=AdmissionState.DEAD.value,
    ),
    "paused_done_jobitem": dict(
        status=TaskStatus.PAUSED.value,
        admission_state=AdmissionState.DONE.value,
    ),
    "pending_done_jobitem": dict(
        status=TaskStatus.PENDING.value,
        admission_state=AdmissionState.DONE.value,
    ),
    # SOFT-DELETED JobItems are invisible to the exclusions — the task
    # then counts like a task with no live JobItem -> must block.
    "pending_queued_softdeleted": dict(
        status=TaskStatus.PENDING.value,
        admission_state=AdmissionState.QUEUED.value,
        deleted_at="2026-12-01T00:00:00+00:00",
    ),
    "running_done_softdeleted": dict(
        status=TaskStatus.RUNNING.value,
        admission_state=AdmissionState.DONE.value,
        deleted_at="2026-12-01T00:00:00+00:00",
    ),
}

#: Populations whose blocker MUST block the gate.
BLOCKING_POPULATIONS = (
    "running_no_jobitem",
    "paused_no_jobitem",
    "running_active_jobitem",
    "paused_active_jobitem",
    "pending_no_jobitem",
    "pending_active_jobitem",
    "pending_queued_softdeleted",
    "running_done_softdeleted",
)

#: Populations whose blocker must NOT block the gate.
NON_BLOCKING_POPULATIONS = (
    "pending_queued_jobitem",
    "running_done_jobitem",
    "running_dead_jobitem",
    "paused_done_jobitem",
    "pending_done_jobitem",
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. BACKGROUND gate — claim path, both directions
# ─────────────────────────────────────────────────────────────────────────────


class TestBackgroundGateClaimParity:
    """``claim_pending_task``'s BACKGROUND gate vs its own probe."""

    @pytest.mark.parametrize(
        "population",
        [
            "running_active_jobitem",
            "paused_active_jobitem",
            "running_no_jobitem",
            "paused_no_jobitem",
            "pending_no_jobitem",
            "pending_active_jobitem",
            "pending_queued_softdeleted",
            "running_done_softdeleted",
        ],
    )
    def test_blocking_population_holds_the_background_candidate(
        self, task_repository, engine, population
    ):
        """A genuine blocker keeps the background candidate out.

        The candidate is on its own instance with NO linked JobItem, so
        neither the per-instance guard nor the queue-awareness guard can
        be what holds it back — only the idle gate can.
        """
        _seed_blocker(engine, **BLOCKER_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is None, (
            f"blocker population {population!r} IS a witness, so the "
            "background candidate must NOT be claimed — the claim path "
            "dropped a genuine blocker (over-broad fix)."
        )
        db_candidate = task_repository.get(candidate["task_id"])
        assert db_candidate is not None
        assert db_candidate.status == TaskStatus.PENDING.value
        # The probe must agree: it sees the same blocker.
        assert task_repository.has_active_non_background_work() is True, (
            f"blocker population {population!r} must be counted by the "
            "standalone probe too — claim and probe disagreed."
        )

    @pytest.mark.parametrize(
        "population",
        [
            "pending_queued_jobitem",
            "running_done_jobitem",
            "running_dead_jobitem",
            "paused_done_jobitem",
            "pending_done_jobitem",
        ],
    )
    def test_non_blocking_population_releases_the_background_candidate(
        self, task_repository, engine, population
    ):
        """A never-admitted / already-finished blocker does NOT hold the gate.

        These are the two classes the old inline copy counted and the
        probe did not: a PENDING task whose JobItem is still ``queued``
        (never admitted — the claim's own queue-awareness guard makes it
        unclaimable) and a task whose JobItem already reached a terminal
        state (an orphan).
        """
        _seed_blocker(engine, **BLOCKER_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is not None, (
            f"blocker population {population!r} is NOT a witness, so the "
            "background candidate MUST be claimed — the claim path is "
            "stricter than the probe (the divergence this file pins)."
        )
        assert claimed.id == candidate["task_id"]
        assert claimed.status == TaskStatus.RUNNING.value
        assert task_repository.has_active_non_background_work() is False, (
            f"blocker population {population!r} must not be counted by the "
            "standalone probe either."
        )

    def test_pending_task_with_no_jobitem_still_blocks(
        self, task_repository, engine
    ):
        """BOUNDARY: a PENDING task with NO JobItem counts in every branch.

        An over-broad fix that dropped the whole pending class (or that
        treated "no JobItem" as "no blocker") would wrongly release the
        background candidate here.
        """
        blocker = _seed_blocker(engine, status=TaskStatus.PENDING.value)
        candidate = _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is None
        assert task_repository.has_active_non_background_work() is True
        db_blocker = task_repository.get(blocker["task_id"])
        assert db_blocker is not None
        assert db_blocker.status == TaskStatus.PENDING.value

    def test_pending_task_with_active_jobitem_still_blocks(
        self, task_repository, engine
    ):
        """BOUNDARY: PENDING + ``active`` JobItem is a genuine blocker.

        The queued-exclusion must NOT swallow the whole pending class.
        """
        _seed_blocker(
            engine,
            status=TaskStatus.PENDING.value,
            admission_state=AdmissionState.ACTIVE.value,
        )
        candidate = _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is None
        assert task_repository.has_active_non_background_work() is True

    def test_soft_deleted_queued_jobitem_does_not_exclude_the_task(
        self, task_repository, engine
    ):
        """BOUNDARY: the JobItem subquery filters ``deleted_at IS NULL``.

        A soft-deleted ``queued`` JobItem must NOT trigger the
        never-admitted exclusion — the task then counts exactly like a
        task with no live JobItem and still blocks the gate.
        """
        _seed_blocker(
            engine,
            status=TaskStatus.PENDING.value,
            admission_state=AdmissionState.QUEUED.value,
            deleted_at="2026-12-01T00:00:00+00:00",
        )
        _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is None, (
            "a soft-deleted queued JobItem must not exclude the pending "
            "task from the witness set (the subquery filters "
            "deleted_at IS NULL)"
        )
        assert task_repository.has_active_non_background_work() is True

    def test_soft_deleted_terminal_jobitem_does_not_exclude_the_task(
        self, task_repository, engine
    ):
        """BOUNDARY: a soft-deleted terminal JobItem must NOT exclude either.

        The terminal-exclusion is likewise scoped to live JobItems.
        """
        _seed_blocker(
            engine,
            status=TaskStatus.RUNNING.value,
            admission_state=AdmissionState.DONE.value,
            deleted_at="2026-12-01T00:00:00+00:00",
        )
        _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is None
        assert task_repository.has_active_non_background_work() is True


# ─────────────────────────────────────────────────────────────────────────────
# 2. AGREEMENT — claim path vs standalone probe, over every population
# ─────────────────────────────────────────────────────────────────────────────


class TestClaimProbeAgreement:
    """The claim path and the standalone probe must never disagree."""

    @pytest.mark.parametrize(
        "population",
        list(BLOCKER_POPULATIONS) + list(NON_BLOCKING_POPULATIONS),
    )
    def test_background_claim_matches_background_probe(
        self, task_repository, engine, population
    ):
        """``claim`` takes the background candidate IFF the probe is False."""
        _seed_blocker(engine, **BLOCKER_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_background=True)

        probe_says_busy = task_repository.has_active_non_background_work()
        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        if probe_says_busy:
            assert claimed is None, (
                f"population {population!r}: the probe says the system is "
                "busy but the claim path released the background candidate "
                "— claim and probe disagreed."
            )
        else:
            assert claimed is not None, (
                f"population {population!r}: the probe says the system is "
                "idle but the claim path refused the background candidate "
                "— claim and probe disagreed."
            )
            assert claimed.id == candidate["task_id"]

    @pytest.mark.parametrize(
        "population",
        list(BLOCKER_POPULATIONS) + list(NON_BLOCKING_POPULATIONS),
    )
    def test_defer_claim_matches_defer_probe(
        self, task_repository, engine, population
    ):
        """The DEFERRED candidate follows the project-scoped probe."""
        _seed_blocker(engine, **BLOCKER_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_deferred=True)

        probe_says_busy = task_repository.has_active_non_deferred_work("proj-A")
        claimed = task_repository.claim_pending_task(worker_id="worker-defer")

        if probe_says_busy:
            assert claimed is None, (
                f"population {population!r}: the project-scoped defer "
                "probe says the project is busy but the claim path "
                "released the deferred candidate."
            )
        else:
            assert claimed is not None, (
                f"population {population!r}: the project-scoped defer "
                "probe says the project is idle but the claim path "
                "refused the deferred candidate."
            )
            assert claimed.id == candidate["task_id"]

    def test_empty_system_agrees(self, task_repository, engine):
        """No blockers at all: the probe is False and the claim takes it."""
        bg_candidate = _seed_candidate(engine, is_background=True)

        assert task_repository.has_active_non_background_work() is False

        claimed = task_repository.claim_pending_task(worker_id="worker-empty")

        assert claimed is not None
        assert claimed.id == bg_candidate["task_id"]

    def test_empty_system_agrees_for_the_defer_lane(self, task_repository, engine):
        """A deferred candidate is itself not "non-deferred work"."""
        defer_candidate = _seed_candidate(engine, is_deferred=True)

        assert task_repository.has_active_non_deferred_work("proj-A") is False

        claimed = task_repository.claim_pending_task(worker_id="worker-empty")

        assert claimed is not None
        assert claimed.id == defer_candidate["task_id"]


# ─────────────────────────────────────────────────────────────────────────────
# 3. BLAST RADIUS — ordinary (non-background, non-deferred) admission
# ─────────────────────────────────────────────────────────────────────────────


class TestBlastRadiusOnOrdinaryAdmission:
    """Neither gate applies to an ordinary candidate — ever."""

    @pytest.mark.parametrize(
        "population",
        list(BLOCKER_POPULATIONS) + list(NON_BLOCKING_POPULATIONS),
    )
    def test_ordinary_candidate_is_always_claimed(
        self, task_repository, engine, population
    ):
        """A plain (non-background, non-deferred) candidate is claimed.

        Whatever the blocker population is, an ordinary task bypasses
        BOTH idle gates by construction (``is_deferred = false`` and
        ``is_background = false``).
        """
        _seed_blocker(engine, **BLOCKER_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_background=False, is_deferred=False)

        claimed = task_repository.claim_pending_task(worker_id="worker-plain")

        assert claimed is not None, (
            f"population {population!r}: an ordinary candidate was held "
            "back — the idle gates leaked into ordinary admission."
        )
        assert claimed.id == candidate["task_id"]
        assert bool(claimed.is_background) is False
        assert bool(claimed.is_deferred) is False


# ─────────────────────────────────────────────────────────────────────────────
# 4. DEFER gate parity (same file)
# ─────────────────────────────────────────────────────────────────────────────


class TestDeferGateParity:
    """The DEFER gate: project-scoped, same shared predicate."""

    def test_active_non_deferred_task_in_same_project_blocks(
        self, task_repository, engine
    ):
        _seed_blocker(engine, status=TaskStatus.RUNNING.value)
        _seed_candidate(engine, is_deferred=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-defer")

        assert claimed is None
        assert task_repository.has_active_non_deferred_work("proj-A") is True

    def test_phantom_pending_queued_in_same_project_does_not_block(
        self, task_repository, engine
    ):
        """A never-admitted pending task in the SAME project does not block."""
        _seed_blocker(
            engine,
            status=TaskStatus.PENDING.value,
            admission_state=AdmissionState.QUEUED.value,
        )
        candidate = _seed_candidate(engine, is_deferred=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-defer")

        assert claimed is not None
        assert claimed.id == candidate["task_id"]
        assert task_repository.has_active_non_deferred_work("proj-A") is False

    def test_stale_running_done_in_same_project_does_not_block(
        self, task_repository, engine
    ):
        """An orphaned (running + terminal JobItem) task does not block."""
        _seed_blocker(
            engine,
            status=TaskStatus.RUNNING.value,
            admission_state=AdmissionState.DONE.value,
        )
        candidate = _seed_candidate(engine, is_deferred=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-defer")

        assert claimed is not None
        assert claimed.id == candidate["task_id"]
        assert task_repository.has_active_non_deferred_work("proj-A") is False

    def test_pending_active_in_same_project_blocks(
        self, task_repository, engine
    ):
        _seed_blocker(
            engine,
            status=TaskStatus.PENDING.value,
            admission_state=AdmissionState.ACTIVE.value,
        )
        _seed_candidate(engine, is_deferred=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-defer")

        assert claimed is None
        assert task_repository.has_active_non_deferred_work("proj-A") is True

    def test_scope_asymmetry_defer_side(self, task_repository, engine):
        """Project B's work does NOT block a project-A DEFER candidate.

        DEFER is project-scoped. The background candidate is deliberately
        NOT seeded here: a background task is non-deferred work, so it
        would legitimately block the defer candidate in the same project
        (the documented C1 behaviour, pinned by
        ``tests/job_queue/test_background_queue.py``).
        """
        _seed_blocker(engine, status=TaskStatus.RUNNING.value, project_id="proj-B")
        defer_candidate = _seed_candidate(engine, is_deferred=True, project_id="proj-A")

        assert task_repository.has_active_non_deferred_work("proj-A") is False
        assert task_repository.has_active_non_deferred_work("proj-B") is True

        claimed = task_repository.claim_pending_task(worker_id="worker-asym")

        assert claimed is not None, (
            "the defer gate must stay PROJECT-SCOPED — project B's work "
            "must not block a project-A defer candidate."
        )
        assert claimed.id == defer_candidate["task_id"]

    def test_scope_asymmetry_background_side(self, task_repository, engine):
        """Project B's work DOES block a project-A BACKGROUND candidate.

        BACKGROUND is system-wide. This pins the scope asymmetry so the
        shared-predicate refactor cannot quietly narrow the background
        gate to the candidate's project.
        """
        _seed_blocker(engine, status=TaskStatus.RUNNING.value, project_id="proj-B")
        bg_candidate = _seed_candidate(engine, is_background=True, project_id="proj-A")

        assert task_repository.has_active_non_background_work() is True

        claimed_bg = task_repository.claim_pending_task(worker_id="worker-asym")

        assert claimed_bg is None, (
            "the background gate must stay SYSTEM-WIDE — project B's work "
            "must block a project-A background candidate."
        )
        db_bg = task_repository.get(bg_candidate["task_id"])
        assert db_bg is not None
        assert db_bg.status == TaskStatus.PENDING.value


# ─────────────────────────────────────────────────────────────────────────────
# 5. JOIN boundary — a task with no ``instances`` row is not a witness
# ─────────────────────────────────────────────────────────────────────────────


class TestInstancesJoinBoundary:
    """The INNER join on ``instances`` is deliberate and unchanged."""

    def test_task_without_instance_row_is_not_a_witness(
        self, task_repository, engine
    ):
        """No ``instances`` row -> no witness -> the candidate is claimed.

        The join filters on instance EXISTENCE only (``i.status`` is
        never referenced), so a task pointing at a missing instance is
        excluded from the witness set in BOTH the claim path and the
        probe.
        """
        _seed_blocker(
            engine,
            status=TaskStatus.RUNNING.value,
            instance_row=False,
        )
        candidate = _seed_candidate(engine, is_background=True)

        claimed = task_repository.claim_pending_task(worker_id="worker-bg")

        assert claimed is not None, (
            "a task whose ``instances`` row is missing must not be a "
            "witness (INNER join) — the candidate was held back."
        )
        assert claimed.id == candidate["task_id"]
        assert task_repository.has_active_non_background_work() is False


# ─────────────────────────────────────────────────────────────────────────────
# 6. STRUCTURAL — one shared definition, no second copy of the predicate
# ─────────────────────────────────────────────────────────────────────────────


class TestSharedDefinitionStructure:
    """The predicate text must exist in exactly ONE place."""

    def test_claim_source_renders_both_gates_through_the_shared_renderer(self):
        src = inspect.getsource(TaskRepository.claim_pending_task)

        assert "task_idle_witness_body(" in src, (
            "claim_pending_task no longer renders its idle gates through "
            "the shared definition"
        )
        assert 'task_alias="t2"' in src
        assert 'flag_column="is_deferred"' in src
        assert 'flag_bind=":is_deferred_false"' in src
        # RE-PINNED (bg-claim-gate-parity, commit 6, R4): the
        # BACKGROUND gate no longer renders the task-side count body
        # directly — it renders the SHARED RECENCY-WINDOWED JOB+TASK
        # UNION (``background_witness_union_count_sql``), which is
        # itself derived from the shared witness bodies. The property
        # this pin exists to protect is UNCHANGED: the claim path
        # renders its gates through the SHARED definitions and carries
        # no literal copy of a witness predicate.
        assert "background_witness_union_count_sql(" in src, (
            "claim_pending_task no longer renders its BACKGROUND gate "
            "through the SHARED union renderer"
        )

        # No SECOND literal copy of the predicate in the claim source.
        for forbidden in (
            "t2.status IN (:status_pending, :status_running, :status_paused)",
            "t2.is_deferred = :is_deferred_false",
            "t3.status IN (:status_pending, :status_running, :status_paused)",
            "t3.is_background = :is_background_false",
            "admission_state IN (:qi_done, :qi_dead)",
            "admission_state = :qi_queued",
        ):
            assert forbidden not in src, (
                f"the claim source still carries a literal copy of the "
                f"witness predicate ({forbidden!r}) — the drift this "
                "refactor removes is back."
            )

    def test_probe_sources_render_through_the_shared_renderer(self):
        for probe in (
            TaskRepository.has_active_non_deferred_work,
            TaskRepository.has_active_non_background_work,
        ):
            src = inspect.getsource(probe)
            assert "task_idle_witness_exists(" in src, (
                f"{probe.__name__} no longer renders through the shared "
                "definition"
            )
            assert "task_idle_witness_binds(" in src
            # No hand-written copy of the predicate text left behind.
            for forbidden in (
                "job_queue_items",
                "admission_state IN (:qi_done, :qi_dead)",
                "admission_state = :qi_queued",
            ):
                assert forbidden not in src, (
                    f"{probe.__name__} still carries a literal copy of the "
                    f"witness predicate ({forbidden!r}) — the second copy "
                    "of the predicate is back."
                )

    def test_rendered_body_matches_the_reference_definition(self):
        """The rendered body IS the reference predicate text."""
        _mod, task_idle_witness_body = _shared_renderer()
        body = task_idle_witness_body(
            task_alias="t",
            instance_alias="i",
            flag_column="is_background",
            flag_bind=":is_background_false",
        )
        assert "FROM task t" in body
        assert "JOIN instances i ON t.instance_id = i.instance_id" in body
        assert "t.is_background = :is_background_false" in body
        assert "t.status IN (:status_running, :status_paused)" in body
        assert "t.status = :status_pending" in body
        assert ":qi_queued" in body
        assert ":qi_done" in body
        assert ":qi_dead" in body
        assert "_qi.deleted_at IS NULL" in body

    def test_renderer_rejects_non_identifier_input(self):
        """The "no injection surface" claim is true by construction."""
        _mod, task_idle_witness_body = _shared_renderer()
        for bad_kwargs in (
            dict(
                task_alias="t3; DROP TABLE task",
                instance_alias="i3",
                flag_column="is_background",
                flag_bind=":is_background_false",
            ),
            dict(
                task_alias="t3",
                instance_alias="i3",
                flag_column="is_background) OR 1=1 --",
                flag_bind=":is_background_false",
            ),
            dict(
                task_alias="t3",
                instance_alias="i3",
                flag_column="is_background",
                flag_bind="is_background_false",
            ),
            dict(
                task_alias="t3",
                instance_alias="i3",
                flag_column="is_background",
                flag_bind=":is_background_false",
                scope_sql=" OR 1=1; DROP TABLE task --",
            ),
        ):
            with pytest.raises(ValueError):
                task_idle_witness_body(**bad_kwargs)

    def test_shared_binds_use_the_canonical_enums(self):
        _mod, _renderer = _shared_renderer()
        task_idle_witness_binds = _mod.task_idle_witness_binds
        binds = task_idle_witness_binds(
            flag_bind=":is_background_false",
            flag_value=False,
        )
        assert binds["status_running"] == TaskStatus.RUNNING.value
        assert binds["status_paused"] == TaskStatus.PAUSED.value
        assert binds["status_pending"] == TaskStatus.PENDING.value
        assert binds["qi_queued"] == AdmissionState.QUEUED.value
        assert binds["qi_done"] == AdmissionState.DONE.value
        assert binds["qi_dead"] == AdmissionState.DEAD.value
        assert binds["is_background_false"] is False
        assert "project_id" not in binds

        scoped = task_idle_witness_binds(
            flag_bind=":is_deferred_false",
            flag_value=False,
            project_id="proj-A",
        )
        assert scoped["project_id"] == "proj-A"
        assert scoped["is_deferred_false"] is False

    def test_recency_witness_bodies_are_derived_from_the_shared_renderer(self):
        """The recency-bounded witness bodies cannot drift either."""
        mod, task_idle_witness_body = _shared_renderer()
        select_list = mod._IDLE_TASK_WITNESS_SELECT
        assert mod.IDLE_TASK_WITNESS_BODY_BACKGROUND == (
            "SELECT"
            + select_list
            + task_idle_witness_body(
                task_alias="t",
                instance_alias="i",
                flag_column="is_background",
                flag_bind=":is_background_false",
            )
            + " LIMIT :witness_limit"
        )
        assert mod.IDLE_TASK_WITNESS_BODY_ALL_QUEUES == (
            "SELECT"
            + select_list
            + task_idle_witness_body(
                task_alias="t",
                instance_alias="i",
                flag_column="is_deferred",
                flag_bind=":is_deferred_false",
            )
            + " LIMIT :witness_limit"
        )

    def test_exists_wrapper_is_a_single_statement(self):
        _mod, _renderer = _shared_renderer()
        stmt = _mod.task_idle_witness_exists(
            task_alias="t",
            instance_alias="i",
            flag_column="is_background",
            flag_bind=":is_background_false",
        )
        assert stmt.startswith("SELECT EXISTS ( SELECT 1 FROM task t")
        assert stmt.endswith(")")
        assert stmt.count("FROM task t") == 1


# ─────────────────────────────────────────────────────────────────────────────
# The BACKGROUND gate's ALIAS / FLAG / BIND triple, restored to full
# strength (bg-claim-gate-parity, commit 10, 2026-12-09 — item 6)
# ─────────────────────────────────────────────────────────────────────────────
#
# Commit 1 pinned the DEFER gate's triple (``task_alias="t2"`` /
# ``flag_column="is_deferred"`` / ``flag_bind=":is_deferred_false"``) and
# the BACKGROUND gate's triple (``t3`` / ``is_background`` /
# ``:is_background_false``) at the CLAIM call site. Commit 6 (R4)
# REPLACED the background triple with a single "the union is rendered
# here" assertion \u2014 a RELAXATION: the alias/flag/bind of the background
# gate stopped being pinned.
#
# The background gate now renders through the UNION (the live
# definition), so the triple is pinned AT ITS LIVE RENDERER \u2014 as the
# keyword arguments of the ``task_idle_witness_body(...)`` call that
# builds the union's TASK arm. A different alias, a different flag
# column or a different bind makes this node RED instead of silently
# passing.


class TestBackgroundGateTripleIsPinned:
    def _union_task_arm_call(self):
        """The ``task_idle_witness_body(...)`` call that builds the union.

        Read from the MODULE SOURCE: the pin is scoped to the
        ``TASK_WITNESS_UNION_BODY`` assignment specifically, so the
        mutation of the UNION's task arm (and only that arm) is what
        reddens this node.
        """
        import ast
        import textwrap

        from daemon.repositories.job_queue import _idle_predicate_sql as mod

        src = textwrap.dedent(
            inspect.getsource(mod)
        )
        tree = ast.parse(src)
        for node in ast.walk(tree):
            # ``TASK_WITNESS_UNION_BODY: Final[str] = (...)`` is an
            # ANNOTATED assignment, so it is an ``AnnAssign``, not an
            # ``Assign``.
            is_ann = isinstance(node, ast.AnnAssign)
            is_plain = isinstance(node, ast.Assign)
            if not (is_ann or is_plain):
                continue
            if is_ann:
                target = node.target
            else:
                if not node.targets:
                    continue
                target = node.targets[0]
            if not (isinstance(target, ast.Name)
                    and target.id == "TASK_WITNESS_UNION_BODY"):
                continue
            for sub in ast.walk(node.value):
                if not isinstance(sub, ast.Call):
                    continue
                func = sub.func
                name = getattr(func, "id", None) or getattr(func, "attr", None)
                if name != "task_idle_witness_body":
                    continue
                kwargs = {
                    kw.arg: kw.value.value
                    for kw in sub.keywords
                    if isinstance(kw.value, ast.Constant)
                }
                return kwargs
        return None

    def test_the_background_triple_is_pinned_at_its_live_renderer(self):
        kwargs = self._union_task_arm_call()
        assert kwargs is not None, (
            "the union's TASK arm no longer renders the shared witness "
            "body for the BACKGROUND lane"
        )
        assert kwargs.get("task_alias") == "t", (
            "the background gate's TASK alias drifted: "
            f"{kwargs.get('task_alias')!r} (expected 't')"
        )
        assert kwargs.get("instance_alias") == "i", (
            "the background gate's INSTANCE alias drifted: "
            f"{kwargs.get('instance_alias')!r} (expected 'i')"
        )
        assert kwargs.get("flag_column") == "is_background", (
            "the background gate's FLAG COLUMN drifted: "
            f"{kwargs.get('flag_column')!r} (expected 'is_background')"
        )
        assert kwargs.get("flag_bind") == ":is_background_false", (
            "the background gate's FLAG BIND drifted: "
            f"{kwargs.get('flag_bind')!r} (expected ':is_background_false')"
        )

    def test_the_defer_triple_is_still_pinned_at_the_claim_call_site(self):
        """The DEFER half of commit 1's pin must stay at full strength."""
        src = inspect.getsource(TaskRepository.claim_pending_task)
        assert 'task_alias="t2"' in src
        assert 'flag_column="is_deferred"' in src
        assert 'flag_bind=":is_deferred_false"' in src
