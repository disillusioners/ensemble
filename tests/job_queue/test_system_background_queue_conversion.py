"""Tests for the system_background_queue -> FIFO + peak-gated conversion.

Covers:
(a) applying the migration converts seeded rows;
(b) second apply is idempotent;
(c) DOWN restores;
(d) static PG<->SQLite parity of the two UPDATE statements;
(e) provisioning creates fifo + the new description;
(f) read surface (hold/age fields);
(g) schema fields present.
"""

from __future__ import annotations

import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, text
from sqlmodel import SQLModel, Session

import daemon
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401
import daemon.repositories.project.models  # noqa: F401
from daemon.migrations.runner import MigrationRunner
from daemon.repositories.job_queue.queue_repository import JobQueueRepository
from daemon.services.job_queue_mgmt_service import JobQueueMgmtService
from daemon.services import peak_hours
from daemon.routers.schemas import JobQueueResponse

REPO_ROOT = Path(__file__).resolve().parents[2]
VERSIONS_DIR = REPO_ROOT / "daemon" / "migrations" / "versions"
MIGRATION_FILENAME = "20261210_000001_system_background_queue_to_fifo_peak_gated.sql"
MIGRATION_VERSION = "20261210_000001"
NEW_DESCRIPTION = "System background queue - FIFO; does not pull during blueprint peak hours (Settings -> Blueprint peak hours)"
OLD_DESCRIPTION = "System background queue - only processes when ALL projects are idle"


# ---------------------------------------------------------------------------
# Migration fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mig_engine(tmp_path):
    db_path = tmp_path / "conv.sqlite"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture
def seeded_engine(mig_engine):
    from daemon.repositories.job_queue.models import JobQueue, JobItem, AdmissionState
    from daemon.repositories.task.models import Task
    from daemon.repositories.project.models import Project

    eng = mig_engine
    with Session(eng) as session:
        for pid in ("p1", "p2", "p3"):
            session.add(Project(project_id=pid, name=pid, project_type="software", status="active"))
        session.commit()

        for pid in ("p1", "p2", "p3"):
            session.add(
                JobQueue(
                    queue_id=f"q-bg-{pid}",
                    project_id=pid,
                    queue_name="system_background_queue",
                    queue_name_lower="system_background_queue",
                    queue_type="background",
                    concurrency_limit=1,
                    is_system=True,
                    is_paused=False,
                    description=OLD_DESCRIPTION,
                )
            )
        session.add(
            JobQueue(
                queue_id="q-other",
                project_id="p1",
                queue_name="other_bg_queue",
                queue_name_lower="other_bg_queue",
                queue_type="background",
                concurrency_limit=1,
                is_system=False,
                is_paused=False,
                description="other",
            )
        )
        session.commit()

        for i, pid in enumerate(("p1", "p2"), start=1):
            session.add(
                JobItem(
                    job_id=f"job-{i}",
                    agent_id="a",
                    agent_dir="/d",
                    message="m",
                    source="api",
                    job_type="task",
                    project_id=pid,
                    queue_id=f"q-bg-{pid}",
                    admission_state=AdmissionState.QUEUED.value,
                )
            )
        session.add(
            JobItem(
                job_id="job-other",
                agent_id="a",
                agent_dir="/d",
                message="m",
                source="api",
                job_type="task",
                project_id="p1",
                queue_id="q-other",
                admission_state=AdmissionState.QUEUED.value,
            )
        )
        session.commit()

        for i in (1, 2):
            session.add(
                Task(
                    work_id=f"job-{i}",
                    instance_id="inst",
                    status="pending",
                    is_background=True,
                )
            )
        session.add(
            Task(
                work_id="job-other",
                instance_id="inst",
                status="pending",
                is_background=True,
            )
        )
        session.commit()
    return eng

def _scoped_versions_dir(tmp_path) -> Path:
    target = tmp_path / "versions"
    target.mkdir()
    shutil.copy(VERSIONS_DIR / MIGRATION_FILENAME, target / MIGRATION_FILENAME)
    return target


# ---------------------------------------------------------------------------
# (a) conversion
# ---------------------------------------------------------------------------


def test_conversion_applies(seeded_engine, tmp_path):
    versions = _scoped_versions_dir(tmp_path)
    runner = MigrationRunner(seeded_engine, migrations_dir=versions)
    applied = runner.run_pending_migrations()
    assert MIGRATION_VERSION in applied

    with seeded_engine.connect() as conn:
        # 3 converted to fifo + new description
        rows = conn.execute(
            text(
                "SELECT queue_type, description FROM job_queues "
                "WHERE queue_name = 'system_background_queue'"
            )
        ).fetchall()
        assert len(rows) == 3
        for qt, desc in rows:
            assert qt == "fifo"
            assert desc == NEW_DESCRIPTION
        # unrelated queue untouched
        other = conn.execute(
            text(
                "SELECT queue_type, description FROM job_queues "
                "WHERE queue_name = 'other_bg_queue'"
            )
        ).fetchone()
        assert other[0] == "background"
        assert other[1] == "other"
        # 2 tasks flipped
        flipped = conn.execute(
            text("SELECT COUNT(*) FROM task WHERE is_background = 0")
        ).scalar()
        assert flipped == 2
        # unrelated task still TRUE
        unrelated = conn.execute(
            text("SELECT is_background FROM task WHERE work_id = 'job-other'")
        ).scalar()
        assert unrelated in (1, True)


# ---------------------------------------------------------------------------
# (b) idempotent
# ---------------------------------------------------------------------------


def test_conversion_idempotent(seeded_engine, tmp_path):
    versions = _scoped_versions_dir(tmp_path)
    runner = MigrationRunner(seeded_engine, migrations_dir=versions)
    runner.run_pending_migrations()
    second = runner.run_pending_migrations()
    assert second == []


# ---------------------------------------------------------------------------
# (c) DOWN restores
# ---------------------------------------------------------------------------


def test_conversion_down_restores(seeded_engine, tmp_path):
    versions = _scoped_versions_dir(tmp_path)
    runner = MigrationRunner(seeded_engine, migrations_dir=versions)
    runner.run_pending_migrations()
    runner.rollback_migration(MIGRATION_VERSION)

    with seeded_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT queue_type, description FROM job_queues "
                "WHERE queue_name = 'system_background_queue'"
            )
        ).fetchall()
        assert len(rows) == 3
        for qt, desc in rows:
            assert qt == "background"
            assert desc == OLD_DESCRIPTION
        # tasks re-flagged
        bg = conn.execute(
            text("SELECT COUNT(*) FROM task WHERE is_background = 1")
        ).scalar()
        # 2 flipped back + 1 unrelated = 3
        assert bg == 3


# ---------------------------------------------------------------------------
# (d) static parity
# ---------------------------------------------------------------------------


def _normalize_sql(sql: str) -> str:
    collapsed = " ".join(sql.split()).strip().lower()
    collapsed = collapsed.replace("( ", "(").replace(" )", ")")
    return collapsed


def _split_sql_statements(sql_text: str) -> list[str]:
    # quote-aware split on ';' respecting single-quoted strings
    stmts = []
    buf = []
    in_single = False
    i = 0
    n = len(sql_text)
    while i < n:
        ch = sql_text[i]
        if ch == "'":
            buf.append(ch)
            in_single = not in_single
            i += 1
            continue
        if ch == ";" and not in_single:
            stmts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        stmts.append("".join(buf))
    return [s.strip() for s in stmts if s.strip()]


def _extract_sqlite_statements() -> list[str]:
    raw = (VERSIONS_DIR / MIGRATION_FILENAME).read_text(encoding="utf-8")
    # take UP section only
    up_match = None
    import re

    m = re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", raw, re.DOTALL)
    assert m
    up_sql = m.group(1)
    # strip full-line comments
    code_lines = [ln for ln in up_sql.splitlines() if not ln.lstrip().startswith("--")]
    clean = "\n".join(code_lines)
    stmts = _split_sql_statements(clean)
    return [s for s in stmts if s.lstrip().upper().startswith("UPDATE")]


def _extract_pg_statements() -> list[str]:
    manager_text = (REPO_ROOT / "daemon" / "manager.py").read_text(encoding="utf-8")
    header = "System background queue -> FIFO + peak-gated (2026-12-10)"
    idx = manager_text.find(header)
    assert idx != -1
    end_marker = manager_text.find("Reconcile stuck tasks with terminal JobItems", idx)
    assert end_marker != -1
    block = manager_text[idx:end_marker]
    import re

    tuples = re.findall(r"\(\s*((?:\"[^\"]*\"\s*)+)\)", block)
    stmts = []
    for raw in tuples:
        joined = "".join(re.findall(r"\"([^\"]*)\"", raw))
        if joined.lstrip().upper().startswith("UPDATE"):
            stmts.append(joined)
    assert len(stmts) == 2, stmts
    return stmts


def _predicate_only(stmt: str) -> str:
    import re

    parts = re.split(r"\bwhere\b", stmt, maxsplit=1, flags=re.IGNORECASE)
    assert len(parts) == 2
    return _normalize_sql(parts[1])


def test_static_parity():
    sql_stmts = _extract_sqlite_statements()
    pg_stmts = _extract_pg_statements()
    assert len(sql_stmts) == 2, sql_stmts
    assert len(pg_stmts) == 2, pg_stmts
    for sql_s, pg_s in zip(sql_stmts, pg_stmts):
        assert _predicate_only(sql_s) == _predicate_only(pg_s), (
            _predicate_only(sql_s),
            _predicate_only(pg_s),
        )


# ---------------------------------------------------------------------------
# (e) provisioning
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_provisioning_fifo():
    from unittest.mock import AsyncMock, call

    mock_queue_repo = MagicMock()
    mock_job_repo = MagicMock()
    mock_queue_repo.get_by_name.return_value = None
    created = MagicMock()
    created.queue_id = "sys-bg"
    created.queue_name = "system_background_queue"
    created.queue_type = "fifo"
    mock_queue_repo.create.return_value = created
    # side_effect list for 5 queues
    mock_queue_repo.create.side_effect = [
        MagicMock(queue_name="system_fifo_queue", queue_type="fifo"),
        MagicMock(queue_name="system_parallel_queue", queue_type="parallel"),
        MagicMock(queue_name="system_kb_fifo_queue", queue_type="fifo"),
        MagicMock(queue_name="system_defer_queue", queue_type="defer"),
        created,
    ]
    svc = JobQueueMgmtService(mock_queue_repo, mock_job_repo)
    await svc.auto_provision_system_queues("proj-1")
    # find the background call
    bg_call = None
    for c in mock_queue_repo.create.call_args_list:
        if c.kwargs.get("queue_name") == "system_background_queue":
            bg_call = c
    assert bg_call is not None
    assert bg_call.kwargs.get("queue_type") == "fifo"
    assert (
        bg_call.kwargs.get("description")
        == "System background queue - FIFO; does not pull during blueprint peak hours (Settings -> Blueprint peak hours)"
    )


# ---------------------------------------------------------------------------
# (f) read surface
# ---------------------------------------------------------------------------


def _fake_project_repo_peak(start, end, tz, now_hour=None):
    repo = MagicMock()

    def get_metadata(pid, key):
        mapping = {
            "blueprint_peak_hours_start": start,
            "blueprint_peak_hours_end": end,
            "blueprint_peak_hours_tz_offset": tz,
        }
        return mapping.get(key)

    repo.get_metadata = get_metadata
    return repo


@pytest.fixture(autouse=True)
def _reset_peak():
    peak_hours.reset_for_tests()
    yield
    peak_hours.reset_for_tests()


@pytest.mark.asyncio
async def test_read_surface_peak_held():
    # inside window: clock at 12:00 UTC, window 10-14
    fixed_now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    repo = _fake_project_repo_peak(10, 14, 0)
    peak_hours.configure(
        project_repository_provider=lambda: repo,
        clock=lambda: fixed_now,
    )

    oldest = datetime(2026, 1, 1, 11, 0, tzinfo=timezone.utc)  # 1h ago

    mock_queue_repo = MagicMock()
    mock_queue_repo.oldest_pending_created_at.return_value = oldest
    mock_job_repo = MagicMock()
    mock_task_repo = MagicMock()
    mock_task_repo.count_bad_state_tasks.return_value = 0
    svc = JobQueueMgmtService(
        mock_queue_repo, mock_job_repo, task_repo=mock_task_repo
    )

    q = MagicMock()
    q.queue_id = "q-bg"
    q.project_id = "proj-1"
    q.queue_name = "system_background_queue"
    q.queue_type = "fifo"
    q.concurrency_limit = 1
    q.is_system = True
    q.is_paused = False
    q.description = None
    q.created_at = "2026-01-01T00:00:00"
    q.updated_at = "2026-01-01T00:00:00"
    q.to_dict.return_value = {
        "queue_id": "q-bg",
        "project_id": "proj-1",
        "queue_name": "system_background_queue",
        "queue_type": "fifo",
        "concurrency_limit": 1,
        "is_system": True,
        "is_paused": False,
        "description": None,
        "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
    }

    # make count_jobs_by_status return queued count via mock repo method
    mock_queue_repo.get.return_value = q
    mock_queue_repo.count_jobs_by_status.return_value = {"queued": 2, "active": 0}
    mock_queue_repo.count_jobs_by_admission = mock_queue_repo.count_jobs_by_status
    mock_queue_repo.oldest_pending_created_at.return_value = oldest

    result = await svc.get_queue_with_counts("proj-1", "q-bg")
    assert result["held_for_peak_hours"] is True
    assert result["peak_hold_reason"] == "peak_hours"
    assert result["oldest_pending_age_seconds"] is not None
    assert result["oldest_pending_age_seconds"] >= 3500

    # outside window
    repo2 = _fake_project_repo_peak(14, 16, 0)  # 12 not in [14,16)
    peak_hours.configure(
        project_repository_provider=lambda: repo2,
        clock=lambda: fixed_now,
    )
    peak_hours.invalidate()
    result2 = await svc.get_queue_with_counts("proj-1", "q-bg")
    assert result2["held_for_peak_hours"] is False
    assert result2["peak_hold_reason"] is None

    # another queue -> always False
    q2 = MagicMock()
    q2.queue_id = "q-other"
    q2.project_id = "proj-1"
    q2.queue_name = "other_queue"
    q2.to_dict.return_value = {
        "queue_id": "q-other",
        "project_id": "proj-1",
        "queue_name": "other_queue",
        "queue_type": "fifo",
        "concurrency_limit": 1,
        "is_system": False,
        "is_paused": False,
        "description": None,
        "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
    }
    mock_queue_repo.get.return_value = q2
    # For get_queue_with_counts, repo.get returns q; but we pass queue_id. Need repo.get to return q2.
    # Re-run with q2 by overriding get
    mock_queue_repo.get.return_value = q2
    result3 = await svc.get_queue_with_counts("proj-1", "q-other")
    assert result3["held_for_peak_hours"] is False


@pytest.mark.asyncio
async def test_read_surface_empty_pending():
    mock_queue_repo = MagicMock()
    mock_queue_repo.oldest_pending_created_at.return_value = None
    mock_queue_repo.count_jobs_by_status.return_value = {"queued": 0, "active": 0}
    mock_queue_repo.count_jobs_by_admission = mock_queue_repo.count_jobs_by_status
    mock_job_repo = MagicMock()
    svc = JobQueueMgmtService(mock_queue_repo, mock_job_repo)

    q = MagicMock()
    q.queue_id = "q-bg"
    q.project_id = "proj-1"
    q.queue_name = "system_background_queue"
    q.to_dict.return_value = {
        "queue_id": "q-bg",
        "project_id": "proj-1",
        "queue_name": "system_background_queue",
        "queue_type": "fifo",
        "concurrency_limit": 1,
        "is_system": True,
        "is_paused": False,
        "description": None,
        "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
    }
    mock_queue_repo.get.return_value = q

    result = await svc.get_queue_with_counts("proj-1", "q-bg")
    assert result["oldest_pending_age_seconds"] is None


# ---------------------------------------------------------------------------
# (g) schema fields
# ---------------------------------------------------------------------------


def test_schema_fields_present():
    fields = JobQueueResponse.model_fields
    assert "oldest_pending_age_seconds" in fields
    assert "held_for_peak_hours" in fields
    assert "peak_hold_reason" in fields
    # defaults
    r = JobQueueResponse(
        queue_id="q",
        project_id="p",
        queue_name="n",
        queue_type="fifo",
        concurrency_limit=1,
        is_system=False,
        is_paused=False,
        created_at="2026-01-01T00:00:00",
        updated_at="2026-01-01T00:00:00",
    )
    assert r.held_for_peak_hours is False
    assert r.oldest_pending_age_seconds is None
    assert r.peak_hold_reason is None
