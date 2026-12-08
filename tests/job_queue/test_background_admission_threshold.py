"""THRESHOLD-based BACKGROUND admission (bg-claim-gate-parity, 2026-12-08).

The BACKGROUND lane's admission gate used to be a BOOLEAN test — "is the
fleet idle on its non-background lanes?" — folded into the atomic claim's
inner SELECT as::

    AND NOT ( task.is_background = true AND EXISTS ( <shared witness body> ) )

It is now a COUNT comparison against a MANAGED BOUND ``B``::

    AND ( task.is_background = false
          OR (SELECT COUNT(*)<shared witness body>) <= :background_bound )

The witness population is UNCHANGED — the SAME shared definition
(``daemon/repositories/job_queue/_idle_predicate_sql
.task_idle_witness_body``) the standalone admission probe consumes, and
it stays FLEET-WIDE (explicitly NOT project-scoped).

``B = 0`` is the registry DEFAULT and is DELIBERATE: ``count <= 0`` is
exactly ``NOT EXISTS`` over the same witness set, i.e. the pre-threshold
gate. The deploy is therefore INERT until an operator sets a bound, and
the pinned global-scope test (``tests/job_queue/test_background_queue.py``)
plus commit 1's parity assertions stay green UNCHANGED.

These tests discriminate in BOTH directions — a build that (i) ignores
the bound, (ii) clamps it, (iii) correlates the count to the candidate,
(iv) applies the background conjunct to ordinary admission, or (v) cites a
hardcoded count in the receipt, fails here.

Test pattern mirrors ``tests/job_queue/test_idle_gate_claim_probe_parity.py``:
raw-SQL seeding via ``_insert_instance`` / ``_insert_task`` /
``_insert_job_item`` helpers + the session-scoped ``engine`` fixture from
``tests/job_queue/conftest.py``.
"""

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import text

from daemon.models.app_settings import AppSetting
from daemon.repositories.job_queue._idle_predicate_sql import (
    task_idle_witness_body,
    task_idle_witness_count_body,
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
    task_id = _insert_task(
        engine,
        instance_id=instance_id,
        status=TaskStatus.PENDING.value,
        is_deferred=False,
        is_background=is_background,
        next_retry_at=None,
    )
    return {
        "task_id": task_id,
        "instance_id": instance_id,
        "project_id": project_id,
    }


def _actual_witness_count(engine) -> int:
    """The REAL witness population, counted independently of the receipt.

    Rendered from the SAME shared definition the claim path uses — the
    point of the assertion is that the RECEIPT cites the population the
    GATE used, not a hardcoded number and not a different set.
    """
    body = task_idle_witness_count_body(
        task_alias="t3",
        instance_alias="i3",
        flag_column="is_background",
        flag_bind=":is_background_false",
        scope_sql="",
    )
    with engine.begin() as conn:
        return int(
            conn.execute(
                text(body),
                {
                    "status_running": TaskStatus.RUNNING.value,
                    "status_paused": TaskStatus.PAUSED.value,
                    "status_pending": TaskStatus.PENDING.value,
                    "qi_queued": AdmissionState.QUEUED.value,
                    "qi_done": AdmissionState.DONE.value,
                    "qi_dead": AdmissionState.DEAD.value,
                    "is_background_false": False,
                },
            ).scalar()
            or 0
        )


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
    assert list(fields) == [
        "count",
        "bound",
        "pool",
        "decision",
        "source",
        "gate",
    ], line
    return {
        "count": int(fields["count"]),
        "bound": int(fields["bound"]),
        "pool": int(fields["pool"]),
        "decision": fields["decision"],
        "source": fields["source"],
        "gate": fields["gate"],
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
        assert receipt["count"] == _actual_witness_count(engine) == 1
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
        assert receipt["count"] == _actual_witness_count(engine) == 1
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
        assert receipt["count"] == 3
        assert receipt["count"] == _actual_witness_count(engine)

    def test_receipt_fires_on_every_claim_call(self, engine, caplog):
        repo = _repo_with_bound(engine, 0)
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            repo.claim_pending_task("worker-1")
            repo.claim_pending_task("worker-2")
        assert len(_receipt_lines(caplog)) == 2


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

    def test_db_override_flips_the_decision_without_a_restart(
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

        # Clearing the override returns to the default.
        service.clear_override(BACKGROUND_BOUND_KEY)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="daemon.repositories.task.repository"):
            repo.claim_pending_task("worker-3")
        receipt = _parse_receipt(_receipt_lines(caplog)[-1])
        assert receipt["bound"] == 0
        assert receipt["source"] == "default"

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


class TestPopulationIsTaskSide:
    """THE POPULATION: live non-background TASKS — NOT all live work.

    The count is the task-side witness set: a task with
    ``is_background = false`` that joins an ``instances`` row, whose
    linked JobItem is not terminal, and whose status is running/paused —
    or pending with a linked JobItem that is not still queued. A task
    with no linked JobItem counts.

    JOB-ONLY witnesses (a queued/active non-background JOB row with no
    task; a settled-done mirror with no live task) are DELIBERATELY not
    counted — the two gates must count the SAME population, so a job
    row can never hold the claim gate on its own.
    """

    def test_a_job_only_witness_is_not_counted(self, engine, caplog):
        """An active JOB row with NO task does not hold the claim gate."""
        repo = _repo_with_bound(engine, 0)
        # A job-only witness: an ACTIVE non-background JobItem whose
        # work_id has NO task row. The instance row EXISTS and is
        # non-terminal — so a job-side population WOULD see it (that is
        # exactly what makes this test discriminating).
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
        assert claimed is not None, (
            "a job-only witness must NOT hold the claim gate — the count is "
            "the TASK-side witness set"
        )
        assert claimed.id == candidate["task_id"]
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 0
        assert receipt["decision"] == "admit"

    def test_a_settled_mirror_with_no_task_is_not_counted(self, engine, caplog):
        """A settled (``done``) message mirror with no live task is not counted."""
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
        assert claimed is not None
        receipt = _parse_receipt(_receipt_lines(caplog)[0])
        assert receipt["count"] == 0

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

    def test_the_count_body_carries_no_job_side_conjunct(self):
        """Structural pin: the count body is TASK-side only."""
        body = task_idle_witness_count_body(
            task_alias="t3",
            instance_alias="i3",
            flag_column="is_background",
            flag_bind=":is_background_false",
            scope_sql="",
        )
        assert "FROM task t3" in body
        assert "job_queue_items j" not in body, (
            "the threshold count must carry NO job-side conjunct — the two "
            f"gates count the SAME task-side population: {body}"
        )
        assert "JOIN job_queues" not in body, (
            "the threshold count must not join the job-side queue relation"
        )
        # The job-side EXCLUSION subqueries are part of the task-side
        # definition (a terminal / still-queued linked JobItem excludes
        # the task) — those ARE allowed.
        assert "job_queue_items _qi" in body


class TestUncorrelatedFleetWideCount:
    def test_count_body_is_the_shared_definition_without_an_outer_alias(self):
        body = task_idle_witness_count_body(
            task_alias="t3",
            instance_alias="i3",
            flag_column="is_background",
            flag_bind=":is_background_false",
            scope_sql="",
        )
        assert body.startswith("SELECT COUNT(*)")
        assert "task." not in body, (
            "the threshold count must not reference the OUTER candidate alias "
            f"('task.') — it must be uncorrelated: {body}"
        )
        shared = task_idle_witness_body(
            task_alias="t3",
            instance_alias="i3",
            flag_column="is_background",
            flag_bind=":is_background_false",
            scope_sql="",
        )
        assert body == "SELECT COUNT(*)" + shared, (
            "the threshold count must be built from the SAME shared witness "
            "definition the probes consume"
        )

    def test_count_body_carries_no_recency_filter_and_no_row_cap(self):
        body = task_idle_witness_count_body(
            task_alias="t3",
            instance_alias="i3",
            flag_column="is_background",
            flag_bind=":is_background_false",
            scope_sql="",
        )
        assert "created_at" not in body, (
            "the threshold count must carry NO recency/window filter"
        )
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
