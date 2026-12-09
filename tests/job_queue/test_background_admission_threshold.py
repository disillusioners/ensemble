"""THRESHOLD-based BACKGROUND admission (bg-claim-gate-parity, 2026-12-08).

The BACKGROUND lane's admission gate used to be a BOOLEAN test — "is the
fleet idle on its non-background lanes?" — folded into the atomic claim's
inner SELECT as::

    AND NOT ( task.is_background = true AND EXISTS ( <shared witness body> ) )

It is now a COUNT comparison against a MANAGED BOUND ``B``::

    AND ( task.is_background = false
          OR (SELECT COUNT(*)<shared witness body>) <= :background_bound )

The witness population is the RECENCY-WINDOWED JOB+TASK UNION,
DE-DUPLICATED by work item (R4 — the earlier "task-only, unchanged"
wording was superseded), and it stays FLEET-WIDE (explicitly NOT
project-scoped).

``B = 0`` is the registry DEFAULT and is DELIBERATE: ``count <= 0`` is
``NOT EXISTS`` over that union. It is NOT byte-identical to the
pre-threshold gate — at B=0 the claim gate is LOOSER on the recency axis
(older witnesses age out) AND STRICTER on the job-only axis (a
queued/active non-background JobItem with NO task now HOLDS the
background candidate, where the old task-side boolean did not — see
``TestJobOnlyWitnessBlocksAtBoundZero``). The deploy is therefore
INERT until an operator sets a bound, and the pinned global-scope test
(``tests/job_queue/test_background_queue.py``) plus commit 1's parity
assertions stay green UNCHANGED.

These tests discriminate in BOTH directions — a build that (i) ignores
the bound, (ii) clamps it, (iii) correlates the count to the candidate,
(iv) applies the background conjunct to ordinary admission, or (v) cites a
hardcoded count in the receipt, fails here.

Test pattern mirrors ``tests/job_queue/test_idle_gate_claim_probe_parity.py``:
raw-SQL seeding via ``_insert_instance`` / ``_insert_task`` /
``_insert_job_item`` helpers + the session-scoped ``engine`` fixture from
``tests/job_queue/conftest.py``.
"""

import contextlib
import json
import inspect
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import text

from daemon.models.app_settings import AppSetting
from daemon.repositories.job_queue._idle_predicate_sql import (
    background_witness_union_count_sql,
    task_idle_witness_body,
)
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.task.models import TaskStatus, TaskType
from daemon.repositories.task.repository import TaskRepository
from daemon.services import background_admission
from daemon.services.background_admission import (
    BACKGROUND_BOUND_KEY,
    BackgroundBound,
)
from daemon.services.settings_service import (
    MANAGED_KEYS,
    SettingsService,
    SettingsValidationError,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers (raw-SQL seeding — the house shape)
# ─────────────────────────────────────────────────────────────────────────────


def _now_str(offset_seconds: int = 0) -> str:
    """The claim's ``:now_str`` format (same shape the repo builds)."""
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f") + moment.strftime("%z")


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
) -> int:
    """Insert a task row directly via raw SQL and return its primary key."""
    work_id = work_id or str(uuid.uuid4())
    # The HOUSE's naive-UTC format (the ``task.created_at`` storage
    # format) — the SQL recency window compares against a cutoff in
    # exactly that format, so an aware datetime here (which the
    # sqlite adapter renders with a "+00:00" suffix) would make the
    # fixture NOT match production.
    created_at = datetime.now(timezone.utc).replace(tzinfo=None)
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
def task_repository(engine):
    """TaskRepository backed by the session-scoped in-memory engine."""
    return TaskRepository(engine)


@pytest.fixture
def app_settings_table(engine):
    """Ensure the ``app_settings`` table exists on the shared engine."""
    AppSetting.__table__.create(engine, checkfirst=True)
    return engine


def _repo_with_bound(
    engine,
    bound: int,
    *,
    source: str = "db",
    pool: int = 7,
) -> TaskRepository:
    """A repository whose admission bound is PINNED for this test.

    The provider seam (D4) is the supported injection point: the
    repository consults it once per claim call, outside the claim
    transaction.
    """
    return TaskRepository(
        engine,
        background_bound_provider=lambda: BackgroundBound(
            value=bound, source=source, pool=pool
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Seeding helpers
# ─────────────────────────────────────────────────────────────────────────────


def _seed_witness(
    engine,
    *,
    status: str = TaskStatus.RUNNING.value,
    admission_state: str | None = None,
    project_id: str = "proj-A",
) -> dict:
    """Seed ONE witness task (a live non-background task).

    The witness lives on its OWN instance so the claim's per-instance
    running-task guard never masks the gate under test. A PENDING
    witness gets a future ``next_retry_at`` so the claim cannot pick the
    WITNESS instead of the candidate under test.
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
    )
    if admission_state is not None:
        _insert_job_item(
            engine,
            job_id=work_id,
            instance_id=instance_id,
            project_id=project_id,
            admission_state=admission_state,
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
    is_background: bool = True,
    project_id: str = "proj-A",
) -> dict:
    """Seed ONE candidate task (the row the claim is expected to take).

    The candidate is on its own instance, has NO linked JobItem (so the
    claim's queue-awareness guard never masks it) and is immediately
    eligible (no ``next_retry_at``).
    """
    instance_id = f"inst-candidate-{uuid.uuid4().hex[:8]}"
    _insert_instance(engine, instance_id, project_id=project_id)
    work_id = str(uuid.uuid4())
    task_id = _insert_task(
        engine,
        work_id=work_id,
        instance_id=instance_id,
        status=TaskStatus.PENDING.value,
        is_deferred=False,
        is_background=is_background,
        next_retry_at=None,
    )
    return {
        "task_id": task_id,
        # B6 (commit 9): the receipt names the task by its ``work_id``
        # (the queue's own id vocabulary — JobItem.job_id ==
        # Task.work_id), so the fixture exposes it.
        "work_id": work_id,
        "instance_id": instance_id,
        "project_id": project_id,
    }


#: THE HAND-COMPUTED WITNESS COUNTS (commit 10, 2026-12-09 — item 1).
#:
#: These are the fixture's rows counted BY HAND, per fixture, from the
#: POPULATION DEFINITION (the recency-windowed job+task union,
#: de-duplicated by work item). They are LITERALS on purpose: the
#: previous "independent oracle" (``_actual_witness_count``) rendered
#: the count from the implementation's OWN body — the DEAD task-side one
#: — so the three receipt assertions it fed were NOT independent: a
#: defect in the rendering would have cancelled itself out.
#:
#: ``TestTheOracleIsIndependent`` pins the independence structurally
#: (the expectations must be literals, never a call into the
#: implementation's renderer).
HAND_COUNTED_WITNESSES = {
    # ONE seeded witness task (RUNNING, non-background, on a live
    # instance) and NOTHING else in the population.
    "one_witness": 1,
    # THREE seeded witness tasks.
    "three_witnesses": 3,
}


def _receipt_lines(caplog) -> list[str]:
    """The receipt lines from the claim logger (in emission order)."""
    return [
        rec.getMessage()
        for rec in caplog.records
        if "event=background_admission_decided" in rec.getMessage()
    ]


def _parse_receipt(line: str) -> dict:
    """Parse the receipt fields — IN THE ORDER the contract fixes.

    ``event=background_admission_decided count=%s bound=%s pool=%s
    decision=%s source=%s gate=%s`` — a flat, single-line, lazy-%-args
    log record.

    The trailing ``gate=`` field was added by the queue-admission leg
    (bg-claim-gate-parity, commit 5): the CLAIM gate emits
    ``gate=claim``, the two queue gates emit ``gate=queue_a`` /
    ``gate=queue_b``, and the field ORDER is identical at all three so
    the three-gate agreement is observable in production logs.
    """
    parts = line.split()
    assert parts[0] == "event=background_admission_decided", line
    fields = {}
    for token in parts[1:]:
        key, _, value = token.partition("=")
        fields[key] = value
    # B6 (commit 9, 2026-12-09): the CLAIM gate now carries the SAME
    # trailing identity fields the queue gates carry — the receipt must
    # name WHAT it decided (the claimed task, or the blocked candidate).
    assert list(fields) == [
        "count",
        "bound",
        "pool",
        "decision",
        "source",
        "gate",
        "job_id",
        "project_id",
    ], line
    return {
        "count": int(fields["count"]),
        "bound": int(fields["bound"]),
        "pool": int(fields["pool"]),
        "decision": fields["decision"],
        "source": fields["source"],
        "gate": fields["gate"],
        "job_id": fields.get("job_id"),
        "project_id": fields.get("project_id"),
    }


#: The blocker populations exercised by the "B=0 restores today" test.
BLOCKING_POPULATIONS = {
    "running_no_jobitem": dict(status=TaskStatus.RUNNING.value),
    "running_active_jobitem": dict(
        status=TaskStatus.RUNNING.value,
        admission_state=AdmissionState.ACTIVE.value,
    ),
    "pending_active_jobitem": dict(
        status=TaskStatus.PENDING.value,
        admission_state=AdmissionState.ACTIVE.value,
    ),
    "pending_no_jobitem": dict(status=TaskStatus.PENDING.value),
}


# ─────────────────────────────────────────────────────────────────────────────
# (a) B=0 restores today's behaviour EXACTLY
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundZeroRestoresTheOldGate:
    """``B = 0`` ⇒ ``count <= 0`` ≡ the old ``NOT EXISTS`` gate."""

    @pytest.mark.parametrize("population", sorted(BLOCKING_POPULATIONS))
    def test_blocking_population_holds_the_background_candidate(
        self, engine, population
    ):
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine, **BLOCKING_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_background=True)
        assert repo.claim_pending_task("worker-1") is None, (
            f"population {population!r} must hold the background candidate "
            "at B=0 (the pre-threshold gate)"
        )

    def test_zero_witnesses_admits_the_background_candidate(self, engine):
        repo = _repo_with_bound(engine, 0)
        candidate = _seed_candidate(engine, is_background=True)
        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        assert claimed.id == candidate["task_id"]

    def test_the_pinned_global_scope_test_is_still_present_and_unweakened(self):
        """The pinned cross-project test must stay GREEN and UNEDITED.

        A source pin: the pinned test must still exist AND must still
        assert that the background candidate is NOT claimed. A build
        that weakens the pinned test (to make a change pass) is caught
        here; the file's own green count is reported by the lane's test
        run.
        """
        pinned = (
            Path(__file__).resolve().parent / "test_background_queue.py"
        ).read_text(encoding="utf-8")
        assert (
            "def test_background_task_blocked_when_other_project_has_active_work("
            in pinned
        ), "the pinned cross-project background test was renamed or removed"
        start = pinned.index(
            "def test_background_task_blocked_when_other_project_has_active_work("
        )
        body = pinned[start : start + 4000]
        assert "claim_pending_task(worker_id=\"worker-1\") is None" in body, (
            "the pinned cross-project background test no longer asserts that "
            "the background candidate is NOT claimed — it was weakened"
        )
        assert "is_background=True" in body


# ─────────────────────────────────────────────────────────────────────────────
# (a2) A JOB-ONLY WITNESS BLOCKS AT B=0 (the STRICTER direction, B3)
# ─────────────────────────────────────────────────────────────────────────────
#
# The pre-threshold claim gate was the TASK-side boolean: a queued or
# active non-background JOB row with NO task did not witness against the
# background lane. The R4 union COUNTS job-only witnesses, so at B=0
# such a row now HOLDS the background candidate — the STRICTER direction
# that commit 9 discloses (and that was UNDISCLOSED until then).
#
# The node discriminates in BOTH directions: the SAME fixture is HELD at
# B=0 and ADMITTED at B=1, so the hold is attributable to the counted
# job-only witness and to nothing else.


def _seed_job_only_witness(
    engine,
    *,
    admission_state: str = AdmissionState.QUEUED.value,
    project_id: str = "proj-A",
) -> str:
    """Seed ONE JOB-ONLY witness: a live non-background JobItem, NO task.

    The job sits on a NON-TERMINAL instance (so the busy-set's legacy
    clause matches) and has NO row in ``task`` with its ``job_id`` — the
    defining property of a job-only witness.
    """
    instance_id = f"inst-jobonly-{uuid.uuid4().hex[:8]}"
    _insert_instance(engine, instance_id, project_id=project_id)
    return _insert_job_item(
        engine,
        instance_id=instance_id,
        project_id=project_id,
        admission_state=admission_state,
    )


class TestJobOnlyWitnessBlocksAtBoundZero:
    """B3 — the STRICTER direction of the R4 population, pinned."""

    def test_a_job_only_witness_holds_the_background_candidate_at_bound_zero(
        self, engine
    ):
        repo = _repo_with_bound(engine, 0)
        job_id = _seed_job_only_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)

        assert repo.claim_pending_task("worker-1") is None, (
            "a JOB-ONLY witness (a live non-background JobItem with no "
            "task) must HOLD the background candidate at B=0 — the R4 "
            "union counts it"
        )
        # The candidate is still claimable in its own right (the hold is
        # the GATE's, not a claimed row).
        with engine.begin() as conn:
            status = conn.execute(
                text("SELECT status FROM task WHERE id = :id"),
                {"id": candidate["task_id"]},
            ).scalar()
        assert status == TaskStatus.PENDING.value

    def test_the_same_fixture_is_admitted_once_the_bound_allows_the_count(
        self, engine
    ):
        """The discriminator: at B=1 the SAME fixture admits."""
        repo = _repo_with_bound(engine, 1)
        _seed_job_only_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)

        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None, (
            "count == bound must ADMIT — the hold at B=0 must come from "
            "the counted job-only witness, not from another rule"
        )
        assert claimed.id == candidate["task_id"]

    def test_an_ordinary_candidate_is_still_claimed_with_a_job_only_witness(
        self, engine
    ):
        """Ordinary admission is unchanged by the job-only witness."""
        repo = _repo_with_bound(engine, 0)
        _seed_job_only_witness(engine)
        candidate = _seed_candidate(engine, is_background=False)

        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        assert claimed.id == candidate["task_id"]

    def test_the_receipt_cites_the_job_only_witness_in_the_count(
        self, engine, caplog
    ):
        """The counted population INCLUDES the job-only witness (count=1).

        The count is read from the receipt — the hand-computed oracle is
        1 (the fixture holds exactly ONE witness row, and it is a job
        row, not a task row).
        """
        repo = _repo_with_bound(engine, 0)
        _seed_job_only_witness(engine)
        _seed_candidate(engine, is_background=True)

        with caplog.at_level(
            logging.INFO, logger="daemon.repositories.task.repository"
        ):
            assert repo.claim_pending_task("worker-1") is None

        lines = _receipt_lines(caplog)
        assert len(lines) == 1, f"expected exactly ONE receipt line, got {lines}"
        receipt = _parse_receipt(lines[0])
        assert receipt["count"] == 1, (
            "the receipt must cite the job-only witness in the count "
            "(hand-computed: exactly ONE witness row in the fixture)"
        )
        assert receipt["decision"] == "hold"


# ─────────────────────────────────────────────────────────────────────────────
# (b) The B=8 boundary
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundBoundary:
    """``count <= B`` admits; ``count > B`` holds."""

    def test_eight_witnesses_are_admitted_at_bound_eight(self, engine):
        repo = _repo_with_bound(engine, 8)
        for _ in range(8):
            _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)
        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None, "count == bound must be ADMITTED"
        assert claimed.id == candidate["task_id"]

    def test_nine_witnesses_are_held_at_bound_eight(self, engine):
        repo = _repo_with_bound(engine, 8)
        for _ in range(9):
            _seed_witness(engine)
        _seed_candidate(engine, is_background=True)
        assert repo.claim_pending_task("worker-1") is None, (
            "count == bound + 1 must be HELD"
        )

    def test_bound_hundred_is_admitted_at_nine_witnesses(self, engine):
        repo = _repo_with_bound(engine, 100)
        for _ in range(9):
            _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)
        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        assert claimed.id == candidate["task_id"]


# ─────────────────────────────────────────────────────────────────────────────
# (c) Ordinary admission is UNCHANGED for every bound
# ─────────────────────────────────────────────────────────────────────────────


class TestOrdinaryAdmissionUnchanged:
    """A NON-background candidate is always claimed — at every bound."""

    @pytest.mark.parametrize("bound", [0, 8, 1000])
    @pytest.mark.parametrize("population", sorted(BLOCKING_POPULATIONS))
    def test_ordinary_candidate_is_always_claimed(self, engine, bound, population):
        repo = _repo_with_bound(engine, bound)
        _seed_witness(engine, **BLOCKING_POPULATIONS[population])
        candidate = _seed_candidate(engine, is_background=False)
        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None, (
            f"ordinary admission must not change at bound={bound} "
            f"(population {population!r})"
        )
        assert claimed.id == candidate["task_id"]

    @pytest.mark.parametrize("bound", [0, 8, 1000])
    def test_ordinary_candidate_is_claimed_on_an_empty_fleet(self, engine, bound):
        repo = _repo_with_bound(engine, bound)
        candidate = _seed_candidate(engine, is_background=False)
        claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        assert claimed.id == candidate["task_id"]

    def test_the_threshold_decides_at_bound_eight_not_the_boolean(self, engine):
        """At a NON-ZERO bound the THRESHOLD decides — not the old boolean.

        One witness on the floor: the OLD boolean gate (``any witness ⇒
        hold``) would keep the background candidate back forever; the
        threshold admits it because ``1 <= 8``. The SAME fixture at
        bound 0 is held (the pre-threshold gate). This is the case that
        tells a threshold implementation apart from one that simply
        ignores the configured bound.
        """
        _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)

        held_repo = _repo_with_bound(engine, 0)
        assert held_repo.claim_pending_task("worker-1") is None, (
            "bound 0 must hold the background candidate (the pre-threshold gate)"
        )

        admitted_repo = _repo_with_bound(engine, 8)
        claimed = admitted_repo.claim_pending_task("worker-2")
        assert claimed is not None, (
            "bound 8 with ONE witness must be ADMITTED — the threshold, not "
            "the boolean, decides"
        )
        assert claimed.id == candidate["task_id"]


# ─────────────────────────────────────────────────────────────────────────────
# (d) The receipt is truthful on BOTH branches
# ─────────────────────────────────────────────────────────────────────────────


class TestReceipt:
    """``event=background_admission_decided count= bound= pool= decision= source=``."""

    def test_receipt_on_the_hold_branch(self, engine, caplog):
        repo = _repo_with_bound(engine, 0, source="db", pool=7)
        _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None
        lines = _receipt_lines(caplog)
        assert len(lines) == 1, f"expected exactly ONE receipt line, got {lines}"
        receipt = _parse_receipt(lines[0])
        # HAND-COMPUTED (commit 10, item 1): the fixture holds exactly
        # ONE witness row (a RUNNING, non-background task on a live
        # instance) and nothing else in the population.
        assert receipt["count"] == HAND_COUNTED_WITNESSES["one_witness"] == 1
        assert receipt["bound"] == 0
        assert receipt["pool"] == 7
        assert receipt["decision"] == "hold"
        assert receipt["source"] == "db"

    def test_receipt_on_the_admit_branch(self, engine, caplog):
        repo = _repo_with_bound(engine, 8, source="env", pool=12)
        _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        lines = _receipt_lines(caplog)
        assert len(lines) == 1, f"expected exactly ONE receipt line, got {lines}"
        receipt = _parse_receipt(lines[0])
        # HAND-COMPUTED (commit 10, item 1): ONE witness row in the
        # fixture. The claimed candidate is a BACKGROUND task, so it is
        # NOT in the (non-background) population.
        assert receipt["count"] == HAND_COUNTED_WITNESSES["one_witness"] == 1
        assert receipt["bound"] == 8
        assert receipt["pool"] == 12
        assert receipt["decision"] == "admit"
        assert receipt["source"] == "env"

    def test_receipt_cites_the_real_population_not_a_hardcoded_number(
        self, engine, caplog
    ):
        """Three witnesses ⇒ the receipt must say 3 (not 0, not 1)."""
        repo = _repo_with_bound(engine, 1000)
        for _ in range(3):
            _seed_witness(engine)
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            repo.claim_pending_task("worker-1")
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        # HAND-COMPUTED (commit 10, item 1): THREE witness rows.
        assert receipt["count"] == HAND_COUNTED_WITNESSES["three_witnesses"] == 3

    def test_receipt_fires_on_every_claim_call(self, engine, caplog):
        """The receipt fires on every BACKGROUND claim call.

        RE-PINNED (bg-claim-gate-parity, commit 6, F-RECEIPT-1): the
        claim receipt is BACKGROUND-ONLY — an ORDINARY task must not
        emit a background receipt. The node therefore seeds a
        BACKGROUND candidate (so the claim is a background decision) and
        asserts the receipt fires on EVERY call; a companion node pins
        the BACKGROUND-ONLY rule (an ordinary claim emits none).
        """
        repo = _repo_with_bound(engine, 0)
        # TWO background candidates, so BOTH claim calls are background
        # decisions (a claim that finds nothing has no background
        # decision to report).
        _seed_candidate(engine, is_background=True)
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            repo.claim_pending_task("worker-1")
            repo.claim_pending_task("worker-2")
        assert len(_receipt_lines(caplog)) == 2

    def test_an_ordinary_claim_emits_no_background_receipt(self, engine, caplog):
        """F-RECEIPT-1: BACKGROUND-ONLY.

        An ordinary task must not emit a background receipt — the
        receipt is about the BACKGROUND lane's admission.
        """
        repo = _repo_with_bound(engine, 0)
        _seed_candidate(engine, is_background=False)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        assert _receipt_lines(caplog) == [], (
            "an ordinary claim must not emit a BACKGROUND admission receipt"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (e) The managed key + a live flip WITHOUT a restart
# ─────────────────────────────────────────────────────────────────────────────


class TestManagedKeyAndLiveFlip:
    """The registry entry + the write-invalidated cache."""

    def test_registry_entry_shape(self):
        spec = MANAGED_KEYS[BACKGROUND_BOUND_KEY]
        assert spec.key == BACKGROUND_BOUND_KEY
        assert spec.env_var == "LIMITS_BACKGROUND_ADMISSION_BOUND"
        assert spec.value_type == "int"
        assert spec.default == 0, (
            "the default MUST be 0 — the pre-threshold gate — so the deploy "
            "is inert until an operator sets a bound"
        )
        assert spec.ge == 0
        assert spec.le == 1000
        assert spec.requires_restart is False
        assert spec.sensitive is False
        assert spec.config_path is None, (
            "a config_path-backed key is boot-applied; this key must be "
            "DB/ENV-only so it is LIVE"
        )
        assert "8" in spec.description, (
            "the description must carry the recommended operator value (8)"
        )

    def test_unconfigured_module_resolves_the_registry_default(self):
        bound = background_admission.resolve_background_bound()
        assert bound.value == 0
        assert bound.source == "default"
        assert bound.pool == 7  # WORKER_POOL_SIZE (5) + CHAT_WORKER_POOL_SIZE (2)

    def test_the_env_tier_flips_the_bound(self, engine, app_settings_table, monkeypatch):
        """F6 — the ENV tier was UNPINNED; it is pinned here.

        The managed key declares ``env_var="LIMITS_BACKGROUND_ADMISSION_BOUND"``
        and the resolver reads the env tier DIRECTLY from ``os.environ``
        (never through pydantic). Until this node the env tier had no
        pin at all: a regression that dropped the env tier (or renamed
        the variable) would have gone unnoticed, and the env tier is a
        DEPLOY-TIME knob an operator reaches for first.
        """
        monkeypatch.setenv("LIMITS_BACKGROUND_ADMISSION_BOUND", "8")
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)

        bound = background_admission.resolve_background_bound()
        assert bound.value == 8, (
            "the ENV tier must win over the registry default"
        )
        assert bound.source == "env", (
            f"the resolved bound must report its tier, got {bound.source!r}"
        )

    def test_the_env_tier_is_skipped_when_it_is_invalid(
        self, engine, app_settings_table, monkeypatch
    ):
        """An invalid env value never wins (the ladder falls through)."""
        monkeypatch.setenv("LIMITS_BACKGROUND_ADMISSION_BOUND", "not-a-number")
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)

        bound = background_admission.resolve_background_bound()
        assert bound.value == 0, (
            "an unparseable env value must fall through to the STRICT "
            "registry default, never to a fabricated number"
        )
        assert bound.source == "default"

    def test_the_env_tier_flips_the_decision_without_a_restart(
        self, engine, app_settings_table, caplog
    ):
        service = SettingsService(engine=engine)
        background_admission.configure(
            settings_service=service,
            pool_provider=lambda: 12,
        )
        repo = TaskRepository(engine)  # the DEFAULT provider (the module)
        # Pre-flip: the default bound (0) holds a background candidate
        # while the fleet is busy.
        _seed_witness(engine)
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            assert repo.claim_pending_task("worker-1") is None
        receipt = _parse_receipt(_receipt_lines(caplog)[-1])
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"
        assert receipt["decision"] == "hold"

        # The flip: a DB override — NO RESTART.
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-2")
        assert claimed is not None, (
            "the DB override must take effect on the NEXT claim — no restart"
        )
        receipt = _parse_receipt(_receipt_lines(caplog)[-1])
        assert receipt["bound"] == 8
        assert receipt["source"] == "db"
        assert receipt["decision"] == "admit"

        # Clearing the override returns to the default. RE-PINNED
        # (commit 7 attribution guard): the HOLD receipt now requires an
        # ELIGIBLE background candidate to exist, so this node seeds a
        # FRESH one (the earlier candidate was admitted to worker-2).
        service.clear_override(BACKGROUND_BOUND_KEY)
        _seed_candidate(engine, is_background=True)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            assert repo.claim_pending_task("worker-3") is None
        receipt = _parse_receipt(_receipt_lines(caplog)[-1])
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"
        assert receipt["decision"] == "hold"

    def test_a_write_to_another_key_does_not_invalidate_the_bound(
        self, engine, app_settings_table
    ):
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        assert background_admission.resolve_background_bound().value == 8
        # A DIFFERENT key's write must not disturb the cached bound.
        service.set_override("limits.llm_concurrency", 7)
        bound = background_admission.resolve_background_bound()
        assert bound.value == 8
        assert bound.source == "db"

    def test_an_unreadable_settings_surface_degrades_to_the_strict_default(
        self, engine
    ):
        class _Broken:
            def get_overrides(self):
                raise RuntimeError("boom")

        background_admission.configure(settings_service=_Broken())
        bound = background_admission.resolve_background_bound()
        assert bound.value == 0
        assert bound.source == "default"

    def test_a_provider_that_raises_degrades_to_the_strict_default(self, engine):
        def _boom():
            raise RuntimeError("boom")

        repo = TaskRepository(engine, background_bound_provider=_boom)
        _seed_witness(engine)
        _seed_candidate(engine, is_background=True)
        assert repo.claim_pending_task("worker-1") is None


# ─────────────────────────────────────────────────────────────────────────────
# (f) No silent clamping
# ─────────────────────────────────────────────────────────────────────────────


class TestNoSilentClamping:
    """The registry's range is the validator; the claim honours it as written."""

    @pytest.mark.parametrize("bad_value", [-1, 1001])
    def test_out_of_range_overrides_are_rejected(
        self, engine, app_settings_table, bad_value
    ):
        service = SettingsService(engine=engine)
        with pytest.raises(SettingsValidationError):
            service.set_override(BACKGROUND_BOUND_KEY, bad_value)

    def test_a_bound_unsafe_for_the_pool_is_still_honoured(self, engine, caplog):
        """B=50 with a pool of 7 is honoured — the receipt shows the mismatch."""
        repo = _repo_with_bound(engine, 50, pool=7)
        for _ in range(9):
            _seed_witness(engine)
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None, "an out-of-pool bound must still be honoured"
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["bound"] == 50
        assert receipt["pool"] == 7
        assert receipt["decision"] == "admit"


# ─────────────────────────────────────────────────────────────────────────────
# (g) The count is UNCORRELATED and FLEET-WIDE
# ─────────────────────────────────────────────────────────────────────────────


class TestPopulationIsTheRecencyWindowedUnion:
    """THE POPULATION: the RECENCY-WINDOWED JOB+TASK witness UNION.

    RE-PINNED (bg-claim-gate-parity, commit 6, R4). The population is
    NO LONGER the task-side set alone. It is the union of:

    * the JOB-side witnesses (the background busy-set: the background
      lane excluded so it cannot block itself, the Fix-2B deadlock
      carve-out preserved), anchored on ``job_queue_items.created_at``;
    * the TASK-side witnesses (the shared task-side idle-witness
      definition), anchored on ``task.created_at``;

    DE-DUPLICATED BY WORK ITEM (a running unit is BOTH a job row and
    a task row — the same ``work_id`` — and counts ONCE), and bounded
    by the recency window.

    WHY THE CHANGE: Gate A's recency window IS the 2026-11-24
    starvation cure; an unbounded task-only count would silently
    remove it and make Gate A STRICTER than today.

    CONSEQUENCE: a JOB-ONLY witness (an active non-background JOB row
    with no task; a settled ``done`` message mirror with no live task)
    IS counted again — it is the job side of the union. The two
    population nodes below are therefore INVERTED by this re-pin, and
    the inversion is the point: they are what makes the union's job
    side observable.
    """

    def test_a_job_only_witness_IS_counted(self, engine, caplog):
        """An active JOB row with NO task IS in the population (R4).

        RE-PINNED: the assertion is INVERTED by the R4 population
        change — the job side of the union counts a job-only witness.
        The old ruling ("a job row can never hold the claim gate on
        its own") was the both-gates-same-population rule; R4 keeps
        the gates agreeing but widens the population they share.
        """
        repo = _repo_with_bound(engine, 0)
        # A job-only witness: an ACTIVE non-background JobItem whose
        # work_id has NO task row. The instance row EXISTS and is
        # non-terminal.
        _insert_instance(engine, "inst-job-only", project_id="proj-A")
        _insert_job_item(
            engine,
            instance_id="inst-job-only",
            project_id="proj-A",
            admission_state=AdmissionState.ACTIVE.value,
        )
        candidate = _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None, (
            "a job-only witness IS in the recency-windowed union — it "
            "holds the claim gate at B=0"
        )
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 1
        assert receipt["decision"] == "hold"

    def test_a_settled_mirror_with_no_task_IS_counted(self, engine, caplog):
        """A settled (``done``) message mirror with no live task IS
        counted (R4).

        RE-PINNED: the assertion is INVERTED by the R4 population
        change — the settled mirror is a job-side witness.
        """
        repo = _repo_with_bound(engine, 0)
        _insert_instance(engine, "inst-mirror-only", project_id="proj-A")
        _insert_job_item(
            engine,
            instance_id="inst-mirror-only",
            project_id="proj-A",
            admission_state=AdmissionState.DONE.value,
            job_type="message",
        )
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 1

    def test_a_running_task_with_its_active_jobitem_counts_ONCE(
        self, engine, caplog
    ):
        """THE DE-DUPLICATION (R4).

        A running unit is BOTH a job row and a task row (the same
        ``work_id``). The union counts it ONCE — a naive SUM would
        double-count every running unit (10 running tasks + their 10
        active jobs = 20 ⇒ a bound of 8 would hold EVERYTHING, while
        the bound was calibrated on 11 live TASKS).
        """
        repo = _repo_with_bound(engine, 0)
        work_id = str(uuid.uuid4())
        _insert_instance(engine, "inst-dedup", project_id="proj-A")
        _insert_task(
            engine,
            work_id=work_id,
            instance_id="inst-dedup",
            status=TaskStatus.RUNNING.value,
        )
        # The SAME work item's job row — the second side of the union.
        _insert_job_item(
            engine,
            job_id=work_id,
            instance_id="inst-dedup",
            project_id="proj-A",
            admission_state=AdmissionState.ACTIVE.value,
        )
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 1, (
            "a running task WITH its active JobItem is ONE work item — it "
            "must count ONCE, not twice"
        )

    def test_a_task_witness_is_counted(self, engine, caplog):
        """Positive control: a TASK row IS in the population."""
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine)
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 1
        assert receipt["decision"] == "hold"

    def test_the_count_body_is_the_structural_union(self):
        """F-STRUCT-8 — a STRUCTURAL pin of the union, not a substring.

        The former pin asserted that the body carried NO job-side
        conjunct — a SUBSTRING check that a different table alias (or
        a differently-written join) could defeat, and that the R4
        population change inverted outright.

        The pin is now structural: the rendered SQL is parsed and its
        TWO union arms are located — the JOB arm (``FROM job_queue_items``)
        and the TASK arm (``FROM task``) — and the de-duplicating
        ``UNION`` (never ``UNION ALL``) is asserted between them.
        """
        import re as _re

        sql = background_witness_union_count_sql(windowed=True)
        job_arm = _re.search(
            r"SELECT\s+j\.job_id\s+AS\s+wid\s+FROM\s+job_queue_items\b", sql
        )
        task_arm = _re.search(
            r"SELECT\s+t\.work_id\s+AS\s+wid\s+FROM\s+task\b", sql
        )
        assert job_arm, f"the union must carry the JOB-side arm: {sql}"
        assert task_arm, f"the union must carry the TASK-side arm: {sql}"
        assert job_arm.start() < task_arm.start(), (
            "the JOB arm must precede the TASK arm"
        )
        between = sql[job_arm.end(): task_arm.start()]
        assert "UNION" in between, (
            f"the two arms must be joined by a UNION: {between}"
        )
        assert "UNION ALL" not in sql, (
            "the union must DEDUPLICATE (UNION, never UNION ALL) — a "
            "running unit is both a job row and a task row"
        )
        assert "LIMIT" not in sql.upper(), (
            "the count must carry NO cap — a capped count under-reports "
            "the population and is fail-OPEN"
        )


class TestUncorrelatedFleetWideCount:
    def test_count_body_is_the_shared_definition_without_an_outer_alias(self):
        """The LIVE count is uncorrelated and built from the shared body.

        RE-PINNED (commit 10, item 1): this node used to pin the DEAD
        task-side body (``task_idle_witness_count_body``), which is
        DELETED in this commit. The live population is the recency-
        windowed JOB+TASK UNION; the node now pins THAT body, and the
        "built from the SAME shared witness definition" property is
        checked on the union's TASK arm (the job arm is the union's own
        busy-set body).
        """
        body = background_witness_union_count_sql(windowed=True)
        assert body.startswith("SELECT COUNT(*) FROM (")
        assert "task." not in body, (
            "the threshold count must not reference the OUTER candidate alias "
            f"('task.') — it must be uncorrelated: {body}"
        )
        shared = task_idle_witness_body(
            task_alias="t",
            instance_alias="i",
            flag_column="is_background",
            flag_bind=":w_is_background_false",
        )
        task_arm = "SELECT t.work_id AS wid" + shared
        # The union's task arm is the SHARED body with the ``w_``-prefixed
        # bind vocabulary (the rename keeps the parameter namespace
        # disjoint from the claim statement's own binds).
        assert task_arm.replace(":w_", ":") in body.replace(":w_", ":"), (
            "the union's TASK arm must be the SAME shared witness "
            "definition the probes consume"
        )

    def test_count_body_carries_the_recency_window_and_no_row_cap(self):
        """The LIVE count IS recency-windowed and carries NO row cap.

        RE-PINNED (commit 10, item 1): the previous node asserted the
        opposite ("the threshold count must carry NO recency/window
        filter") against the DEAD task-side body. That was TRUE of the
        dead body and FALSE of the live union — the live count IS
        recency-windowed (Gate A's 2026-11-24 starvation cure, R4). The
        node now pins the LIVE shape.
        """
        windowed = background_witness_union_count_sql(windowed=True)
        unbounded = background_witness_union_count_sql(windowed=False)
        assert ":job_window_start" in windowed
        assert ":task_window_start" in windowed
        assert ":job_window_start" not in unbounded, (
            "the unbounded variant must carry NO window conjunct (the "
            "house's two-body split — never a NULL-typed bind)"
        )
        assert ":task_window_start" not in unbounded
        for body in (windowed, unbounded):
            assert "LIMIT" not in body.upper(), (
                "the threshold count must carry NO witness row cap"
            )
            assert "witness_limit" not in body

    def test_a_witness_in_another_project_counts(self, engine, caplog):
        """The count is FLEET-WIDE — a witness in another project counts."""
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine, project_id="proj-B")
        _seed_candidate(engine, is_background=True, project_id="proj-A")
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None, (
            "a cross-project witness must hold the background candidate "
            "(the count is fleet-wide)"
        )
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 1
        assert receipt["decision"] == "hold"

    def test_the_count_is_not_correlated_to_the_candidate(self, engine, caplog):
        """A candidate whose OWN project is idle still sees the fleet count."""
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine, project_id="proj-B")
        _seed_candidate(engine, is_background=True, project_id="proj-A")
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            repo.claim_pending_task("worker-1")
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 1, (
            "the count must be the FLEET count, not the candidate's project"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (g) THE HOLD RECEIPT'S ATTRIBUTION GUARD (commit 7, 2026-12-08)
#
# The claim gate's HOLD receipt fired on ANY unsuccessful claim whose
# count exceeded the bound — including ordinary-only fleets and fleets
# with NOTHING claimable. At the default B=0 every unsuccessful ordinary
# claim then emitted a WARNING asserting the background lane was held:
# false positives that drown the receipt (the lane's ONLY persisted
# evidence of a real hold) and made the "BACKGROUND-ONLY" contract false.
#
# The guard: a HOLD receipt now requires that an ELIGIBLE PENDING
# BACKGROUND candidate actually EXISTED (a report-only EXISTS probe) AND
# the count exceeds the bound. The ADMIT branch stays row-derived.
# ─────────────────────────────────────────────────────────────────────────────


class TestHoldReceiptAttributionGuard:
    def test_an_ordinary_only_fleet_with_nothing_claimable_emits_no_receipt(
        self, engine, caplog
    ):
        """Probe A: no background candidate, nothing claimable ⇒ NO receipt.

        The reviewer's Probe A: bound 0, one ordinary running witness, no
        claimable candidate at all. Pre-fix this emitted a HOLD at
        WARNING. Post-fix: NO background receipt — there was no
        background candidate, so the background lane was not a possible
        blocker.
        """
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine)  # one ordinary running witness
        # NO candidate of any lane exists.
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None
        assert _receipt_lines(caplog) == [], (
            "an ordinary-only fleet with nothing claimable must not emit a "
            "background HOLD receipt (commit 7 attribution guard)"
        )

    def test_an_ordinary_candidate_blocked_by_the_guard_emits_no_receipt(
        self, engine, caplog
    ):
        """Probe B: an ORDINARY candidate blocked ⇒ NO background receipt.

        The reviewer's Probe B: bound 0, one ordinary running witness, an
        ORDINARY pending candidate blocked by the per-instance guard.
        Pre-fix this emitted a HOLD at WARNING. Post-fix: NO receipt —
        the fleet is busy but there is no BACKGROUND candidate waiting.
        """
        repo = _repo_with_bound(engine, 0)
        # An ordinary witness on the SAME instance as the ordinary
        # candidate would trip the per-instance guard; but simpler: seed
        # an ordinary witness (running) so the count exceeds 0 and seed
        # an ORDINARY candidate that the claim CANNOT take because its
        # instance already has a running task.
        inst = f"inst-blocked-{uuid.uuid4().hex[:8]}"
        _insert_instance(engine, inst, project_id="proj-A")
        _insert_task(
            engine,
            instance_id=inst,
            status=TaskStatus.RUNNING.value,
            is_background=False,
        )
        # The ordinary PENDING candidate on the SAME instance.
        _insert_task(
            engine,
            instance_id=inst,
            status=TaskStatus.PENDING.value,
            is_background=False,
            next_retry_at=None,
        )
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None, (
            "the per-instance guard must block the ordinary candidate"
        )
        assert _receipt_lines(caplog) == [], (
            "an ordinary blocked claim must not emit a background HOLD "
            "receipt (no background candidate existed)"
        )

    def test_a_real_background_hold_still_emits_the_receipt(
        self, engine, caplog
    ):
        """Control: a genuine background hold DOES emit the WARNING receipt."""
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine)  # ordinary running witness ⇒ count 1 > 0
        _seed_candidate(engine, is_background=True)  # a background candidate
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None
        lines = _receipt_lines(caplog)
        assert len(lines) == 1, (
            "a genuine background hold must still emit exactly ONE receipt"
        )
        receipt = _parse_receipt(lines[0])
        assert receipt["decision"] == "hold"
        assert receipt["gate"] == "claim"
        # The HOLD is a WARNING (the returned starvation signal).
        hold_records = [
            r for r in caplog.records
            if "event=background_admission_decided" in r.getMessage()
            and "decision=hold" in r.getMessage()
        ]
        assert hold_records and hold_records[-1].levelno == logging.WARNING

    def test_a_background_admit_still_emits_the_receipt(self, engine, caplog):
        """Control: a background ADMIT stays row-derived (no probe needed)."""
        repo = _repo_with_bound(engine, 8)
        _seed_candidate(engine, is_background=True)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None
        lines = _receipt_lines(caplog)
        assert len(lines) == 1
        assert _parse_receipt(lines[0])["decision"] == "admit"


# ─────────────────────────────────────────────────────────────────────────────
# (h) G-3 — the consumer fails SAFE on an unreadable / out-of-range bound
# ─────────────────────────────────────────────────────────────────────────────


class TestG3ConsumerFailsSafe:
    """G-3: the registry REJECTS (never clamps) an out-of-range bound."""

    def test_an_out_of_range_db_tier_is_SKIPPED_not_clamped(
        self, engine, app_settings_table
    ):
        """A raw out-of-range row is skipped by the resolver, not clamped.

        The authority is the REGISTRY range; the consumer must never
        silently clamp (which would hide an operator's misconfiguration).
        The resolver skips the invalid tier and the lower tier wins.
        """
        from sqlalchemy import text as _text

        service = SettingsService(engine=engine)
        # Write a RAW out-of-range row (bypassing set_override's validation)
        # through a real SettingsService on the SAME engine so the module
        # cache is dropped by the write-path callback.
        with engine.begin() as conn:
            conn.execute(
                _text(
                    "INSERT OR REPLACE INTO app_settings "
                    "(key, value_json, value_type, updated_by, updated_at) "
                    "VALUES (:k, :v, 'int', 'tester', '2026-12-08T00:00:00Z')"
                ),
                {"k": BACKGROUND_BOUND_KEY, "v": "999999"},
            )
        background_admission.configure(settings_service=service)
        bound = background_admission.resolve_background_bound()
        # The invalid DB tier was SKIPPED (source falls to default), NOT
        # clamped to le=1000.
        assert bound.value == 0, (
            "an out-of-range DB tier must be SKIPPED (source=default), "
            "never clamped to the registry ceiling"
        )
        assert bound.source == "default"


# ─────────────────────────────────────────────────────────────────────────────
# (i) F2 — the receipt's attribution probe is REPORT-ONLY
# ─────────────────────────────────────────────────────────────────────────────


class TestReceiptProbeIsReportOnly:
    """F2: no SEPARATE count-then-decide query — the probe never decides."""

    def test_the_candidate_identity_probe_never_reaches_a_return(self):
        """AST: ``background_candidate_*`` is report-only.

        The attribution probe (a read for an eligible PENDING background
        candidate) is read AFTER the claim statement ran and exists ONLY
        to gate whether a HOLD receipt is warranted. It must never appear
        in a RETURN expression — that would turn it into a decision
        input and re-open the count-then-claim TOCTOU class.

        RE-PINNED (commit 9, B6): the probe now returns the candidate's
        IDENTITY (work_id + project) instead of a boolean, so the pin
        looks for the IDENTITY variable names.
        """
        import ast
        import textwrap

        from daemon.repositories.task import repository as task_repo_mod

        src = textwrap.dedent(
            inspect.getsource(task_repo_mod.TaskRepository.claim_pending_task)
        )
        tree = ast.parse(src)
        returns = [n for n in ast.walk(tree) if isinstance(n, ast.Return)]
        assert returns
        for node in returns:
            segment = ast.get_source_segment(src, node) or ""
            assert "background_candidate_id" not in segment, (
                "the attribution probe must NOT decide the claim's outcome "
                "— it is report-only (F2)"
            )
            assert "background_candidate_determined" not in segment, (
                "the attribution probe must NOT decide the claim's outcome "
                "— it is report-only (F2)"
            )

    def test_the_probe_is_a_report_only_helper_with_markers(self):
        """The helper documents REPORT-ONLY and is called from the receipt path.

        RE-PINNED (commit 9, B6): the helper is now
        ``_background_candidate_identity`` (it returns the candidate's
        identity, not a boolean).
        """
        from daemon.repositories.task.repository import TaskRepository

        helper_src = inspect.getsource(
            TaskRepository._background_candidate_identity
        )
        assert "REPORT-ONLY" in helper_src
        claim_src = inspect.getsource(TaskRepository.claim_pending_task)
        assert "_background_candidate_identity" in claim_src


# ─────────────────────────────────────────────────────────────────────────────
# (h) The receipt carries IDENTITY, and the HOLD is BRANCH-derived
#      (B6 + B7, commit 9, 2026-12-09)
# ─────────────────────────────────────────────────────────────────────────────
#
# B6: the emitter supports ``job_id`` / ``project_id``; the queue gates
# passed them; the CLAIM gate passed NEITHER — so a HOLD receipt could
# not name the task it blocked. The claim gate now names WHAT it
# decided: the claimed task on an ADMIT, the blocked candidate on a
# HOLD.
#
# B7: at the reviewed HEAD the HOLD branch ALSO required
# ``count > bound`` — the decision was PARTLY count-derived, and the
# comment claiming "never re-derived from the count here" was FALSE.
# The conjunct is GONE: the HOLD is derived from the BRANCH (the claim
# took nothing AND a background candidate existed).


class TestClaimReceiptIdentity:
    """B6 — the claim gate's receipt names what it decided."""

    def test_the_hold_receipt_names_the_blocked_candidate(
        self, engine, caplog
    ):
        repo = _repo_with_bound(engine, 0)
        candidate = _seed_candidate(engine, is_background=True)
        _seed_witness(engine)

        with caplog.at_level(
            logging.INFO, logger="daemon.repositories.task.repository"
        ):
            assert repo.claim_pending_task("worker-1") is None

        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["decision"] == "hold"
        assert receipt["job_id"] == candidate["work_id"], (
            "the HOLD receipt must name the background candidate it "
            "blocked (its work_id)"
        )
        assert receipt["project_id"] == candidate["project_id"], (
            "the HOLD receipt must name the candidate's project"
        )

    def test_the_admit_receipt_names_the_claimed_task(self, engine, caplog):
        repo = _repo_with_bound(engine, 8)
        candidate = _seed_candidate(engine, is_background=True)

        with caplog.at_level(
            logging.INFO, logger="daemon.repositories.task.repository"
        ):
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None

        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["decision"] == "admit"
        assert receipt["job_id"] == candidate["work_id"], (
            "the ADMIT receipt must name the claimed task"
        )
        assert receipt["project_id"] == candidate["project_id"], (
            "the ADMIT receipt must name the claimed task's project"
        )


class TestHoldIsBranchDerived:
    """B7 — the HOLD comes from the BRANCH, not from re-comparing the count."""

    def test_a_hold_whose_re_read_count_is_at_or_below_the_bound_still_emits(
        self, engine, caplog
    ):
        """B7 (a) — the residual the review named, closed.

        THE FIXTURE: the background candidate sits on an instance that
        already has a RUNNING task, so the claim's PER-INSTANCE guard
        excludes it and the claim takes nothing. The re-read count is
        1 (the running task is a witness) and the bound is 1 — so
        ``count > bound`` is FALSE.

        At the reviewed HEAD the HOLD branch required that conjunct, so
        this genuine hold emitted NO receipt: the lane's only persisted
        evidence of a real hold went SILENT whenever the count happened
        to sit at or below the bound. With the conjunct dropped the
        receipt is emitted from the BRANCH.
        """
        repo = _repo_with_bound(engine, 1)
        candidate = _seed_candidate(engine, is_background=True)
        # A RUNNING task on the CANDIDATE's own instance: it witnesses
        # (count = 1) and it blocks the candidate through the
        # per-instance guard.
        _insert_task(
            engine,
            instance_id=candidate["instance_id"],
            status=TaskStatus.RUNNING.value,
            is_deferred=False,
            is_background=False,
            next_retry_at=None,
        )

        with caplog.at_level(
            logging.INFO, logger="daemon.repositories.task.repository"
        ):
            assert repo.claim_pending_task("worker-1") is None, (
                "the per-instance guard must exclude the candidate"
            )

        lines = _receipt_lines(caplog)
        assert len(lines) == 1, (
            f"a genuine hold must emit its receipt even when the re-read "
            f"count is at or below the bound, got {lines!r}"
        )
        receipt = _parse_receipt(lines[0])
        assert receipt["decision"] == "hold"
        assert receipt["count"] == 1
        assert receipt["bound"] == 1
        assert receipt["count"] <= receipt["bound"], (
            "the fixture's whole point: the re-read count is NOT above "
            "the bound — the receipt must come from the branch"
        )
        assert receipt["job_id"] == candidate["work_id"]


# ─────────────────────────────────────────────────────────────────────────────
# (i) THE ORACLE IS INDEPENDENT (commit 10, 2026-12-09 — item 1)
# ─────────────────────────────────────────────────────────────────────────────
#
# The three receipt assertions used to compare the receipt's count with
# ``_actual_witness_count(engine)`` — a helper that RENDERED the count
# from the implementation's OWN body (the DEAD task-side one). That is
# not an oracle: a defect in the rendering cancels itself out against
# the expectation, so the assertions proved nothing about the count.
#
# The expectations are now HAND-COMPUTED LITERALS (the fixture's rows
# counted by hand, per fixture). This node pins that independence
# STRUCTURALLY: the expectations must be literals, never a call into the
# implementation's renderer.


class TestTheOracleIsIndependent:
    def test_the_receipt_expectations_are_hand_computed_literals(self):
        """AST: the count expectations are LITERALS, not rendered counts.

        The mutation this pins: "the oracle re-rendered from the
        implementation" — i.e. an expectation expressed as a call into
        the implementation's own body (``background_witness_union_count_
        sql`` and friends). That mutation makes the assertion VACUOUS
        (it can only ever agree with the code it is supposed to check),
        and this node goes RED when it happens.
        """
        import ast
        import textwrap

        src = textwrap.dedent(
            inspect.getsource(
                __import__(
                    "tests.job_queue.test_background_admission_threshold",
                    fromlist=["*"],
                )
            )
        )
        tree = ast.parse(src)
        forbidden = {
            "background_witness_union_count_sql",
            "background_witness_union_count_statement",
            "background_witness_union_count_binds",
            "task_idle_witness_count_body",
            "background_witness_count_statement",
            "background_witness_count_binds",
        }
        offenders = []
        checked = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            # Only the RECEIPT's count comparisons matter.
            left = node.left
            if not (
                isinstance(left, ast.Subscript)
                and isinstance(left.value, ast.Name)
                and left.value.id == "receipt"
            ):
                continue
            checked += 1
            for comparator in node.comparators:
                # ANY call in the expectation re-derives the number from
                # somewhere else - and "somewhere else" is, in practice,
                # the implementation. The expectation must be a LITERAL
                # (or a subscript into the hand-computed table), never a
                # call.
                for call in ast.walk(comparator):
                    if isinstance(call, ast.Call):
                        func = call.func
                        name = (
                            getattr(func, "id", None)
                            or getattr(func, "attr", None)
                        )
                        offenders.append((name, call.lineno))
        assert checked >= 3, (
            "the pin must actually see the receipt's count comparisons "
            f"(found {checked}) — it has silently stopped pinning anything"
        )
        assert not offenders, (
            "the receipt's count expectation must be HAND-COMPUTED, never "
            "re-rendered from the implementation: "
            f"{offenders} (the forbidden implementation helpers are "
            f"{sorted(forbidden)})"
        )

    def test_the_hand_computed_counts_are_the_fixtures_own_numbers(self):
        """The hand-computed numbers are the fixture's rows, counted by hand."""
        assert HAND_COUNTED_WITNESSES["one_witness"] == 1
        assert HAND_COUNTED_WITNESSES["three_witnesses"] == 3
        # The union's population counts a JOB-ONLY witness too — the
        # hand count must reflect the LIVE definition, not the dead
        # task-side one.
        assert HAND_COUNTED_WITNESSES["one_witness"] != 0


# ─────────────────────────────────────────────────────────────────────────────
# (j) The COUNT must not run on an ORDINARY claim (commit 10, item 2)
# ─────────────────────────────────────────────────────────────────────────────
#
# The receipt's count is an UNCAPPED union count over the whole fleet —
# the most expensive statement in the claim path. It used to run on EVERY
# claim, including the ORDINARY ones (which never emit a background
# receipt at all). "Background-only means it" is now true in the CODE.


def _is_standalone_count_read(statement: str) -> bool:
    """Is this statement the RECEIPT's STANDALONE count read?

    The claim's OWN statement also folds the union count into its WHERE
    clause (that is the atomic gate, and it runs for every candidate -
    SQL does not promise that a disjunction short-circuits, which is a
    PERFORMANCE property, never a semantic one). The receipt's count
    read is a SEPARATE, STANDALONE ``SELECT COUNT(*) FROM (...)`` on the
    same connection - and THAT is the statement this lane moved into
    the background-only branch.
    """
    stripped = statement.strip()
    return stripped.startswith(
        "SELECT COUNT(*) FROM (SELECT j.job_id AS wid"
    )


@contextlib.contextmanager
def _captured_statements(engine):
    """Capture every SQL statement the engine executes inside the block."""
    from sqlalchemy import event

    statements: list[str] = []

    def _record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", _record)


class TestTheCountIsBackgroundOnly:
    def test_an_ordinary_claim_issues_no_count_query(self, engine):
        """An ORDINARY claim must not run the (uncapped) union count."""
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=False)

        with _captured_statements(engine) as statements:
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is not None, "the ordinary candidate must be claimed"

        count_statements = [
            s for s in statements if _is_standalone_count_read(s)
        ]
        assert not count_statements, (
            "an ORDINARY claim must issue NO count query — the receipt's "
            f"count is background-only, but these ran: {count_statements}"
        )

    def test_a_background_claim_still_issues_the_count_query(self, engine):
        """The discriminator: a BACKGROUND decision still cites the count."""
        repo = _repo_with_bound(engine, 0)
        _seed_witness(engine)
        candidate = _seed_candidate(engine, is_background=True)

        with _captured_statements(engine) as statements:
            claimed = repo.claim_pending_task("worker-1")
        assert claimed is None, "the background candidate must be held"

        count_statements = [
            s for s in statements if _is_standalone_count_read(s)
        ]
        assert len(count_statements) == 1, (
            "a BACKGROUND decision must read the count it cites EXACTLY "
            "ONCE (the doubled uncapped read was deleted); got "
            f"{len(count_statements)}: {count_statements}"
        )


class TestB4PgParityDisclosurePin:
    """B4 (commit 12): the PG-parity residual is disclosed in the
    ``_idle_predicate_sql`` docstring. Pin the disclosure so it cannot
    silently outlive the code.
    """

    def test_residual_docstring_discloses_fail_open_under_count(self):
        import inspect

        from daemon.repositories.job_queue import _idle_predicate_sql

        src = inspect.getsource(
            _idle_predicate_sql.background_witness_union_count_sql
        )
        assert "FAIL-OPEN" in src, "B4 disclosure must state fail-open direction"
        assert "UNDER-COUNT" in src or "under-count" in src.lower(), (
            "B4 disclosure must document the task-side lexical under-count"
        )
        assert "background-witness-cross-dialect-normalisation" in src, (
            "B4 must route the normalisation as a named seam"
        )
        assert "background_admission_bound > 0" in src, (
            "B4 must state the arming consequence"
        )
