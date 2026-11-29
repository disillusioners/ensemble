"""Task witness primitives + turn-mirror drift pins (liveness-instrument-truth P1-9b).

Lane ``fix/liveness-instrument-truth``, phase 1. Plan of record:
``.agents/shared/planning/liveness-instrument-truth/phase1-plan.md`` §4 (P1-9b:
TWP-01…TWP-19), §2 (P1-4/P1-5/P1-6/P1-7) and §6; ``plan-overview.md`` §5.2,
§7.2, §8.2, §10 (verification protocol).

HARNESS: real repositories over an in-memory SQLite engine (StaticPool),
raw-SQL seed helpers, backdated stamps — never sleeping, no network, no live
DB. Every pin is individually named with its TWP id and carries its three legs
(head-GREEN, base-RED at 3b71dd0c3, targeted mutation-RED) in the lane receipt.

BASE-LEG IMPORT PROVENANCE (plan-overview §10): the repo venv's editable .pth
points at the main checkout; pytest's default prepend mode plus PYTHONPATH must
therefore be pinned to the tree under test. The assertion below runs at
COLLECTION time BEFORE importing the module under test, using a module that
exists at both base and head (``daemon.services.child_reports``). A wrong-tree
import fails collection instead of faking a GREEN/RED.
"""

from __future__ import annotations

import ast
import logging
import subprocess
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

# ── Collection-time import provenance (MUST precede daemon.services imports) ──
_REPO_ROOT = Path(__file__).resolve().parents[3]
import daemon.services.child_reports as _cr  # noqa: E402  (provenance probe)

assert Path(_cr.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_cr.__file__} is not under {_REPO_ROOT}"
)
print(f"IMPORT_PROVENANCE child_reports={_cr.__file__} repo_root={_REPO_ROOT}")

from daemon.repositories.instance.models import Instance, InstanceStatus  # noqa: E402,F401
from daemon.repositories.job_queue.models import JobItem  # noqa: E402,F401
from daemon.repositories.job_queue.watcher_models import JobWatcher  # noqa: E402,F401
from daemon.repositories.message_queue.models import MessageQueue  # noqa: E402,F401
from daemon.repositories.report_injection.models import (  # noqa: E402,F401
    ReportInjection,
    ReportInjectionState,
)
from daemon.repositories.task.models import Task, TaskStatus, TaskType  # noqa: E402
from daemon.repositories.task.repository import (  # noqa: E402
    InvalidTransitionError,
    TaskRepository,
)
from daemon.services.timestamps import now_utc_iso, now_utc_naive  # noqa: E402

# Receipt: resolved __file__ of EVERY module under test.
print(f"IMPORT_PROVENANCE task_repository={TaskRepository.__module__} "
      f"file={__import__('daemon.repositories.task.repository', fromlist=['x']).__file__}")
print(f"IMPORT_PROVENANCE task_models={Task.__module__} "
      f"file={__import__('daemon.repositories.task.models', fromlist=['x']).__file__}")
print(f"IMPORT_PROVENANCE message_queue_models={MessageQueue.__module__} "
      f"file={__import__('daemon.repositories.message_queue.models', fromlist=['x']).__file__}")

BASE_SHA = "3b71dd0c31916850358e20497b10436b45dbb2ea"


# ─────────────────────────────────────────────────────────────────────────────
# Engine + raw-SQL seed helpers
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine() -> Engine:
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def repo(engine: Engine) -> TaskRepository:
    return TaskRepository(engine)


def _naive_now() -> datetime:
    """The naive-UTC frame used by every seeded stamp (DC-A fix)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _stamp(seconds_ago: float) -> str:
    return (_naive_now() - timedelta(seconds=seconds_ago)).isoformat()


def _insert_instance(
    engine: Engine,
    instance_id: str,
    *,
    status: str = "running",
    parent_id: str | None = None,
    last_activity_at: datetime | None = None,
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, last_activity_at, version,
                     parent_id)
                VALUES
                    (:instance_id, 'worker', 'agents/worker', :status, 'test',
                     :created_at, :updated_at, :last_activity_at, 1,
                     :parent_id)
            """),
            {
                "instance_id": instance_id,
                "status": status,
                "created_at": _stamp(3600),
                "updated_at": _stamp(1),
                "last_activity_at": (
                    last_activity_at.isoformat()
                    if last_activity_at is not None
                    else None
                ),
                "parent_id": parent_id,
            },
        )


def _insert_task(
    engine: Engine,
    *,
    instance_id: str,
    status: str,
    work_id: str,
    task_type: str = TaskType.PROCESS_MESSAGE.value,
    created_seconds_ago: float = 100,
    created_at: datetime | None = None,
    started_at: datetime | None = None,
    last_heartbeat_at: datetime | None = None,
    message_id: str | None = None,
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO task
                    (task_type, instance_id, status, retry_count,
                     created_at, started_at, last_heartbeat_at,
                     cancel_requested, retry_scheduled, work_id,
                     message_id, is_deferred, is_background, version)
                VALUES
                    (:task_type, :instance_id, :status, 0,
                     :created_at, :started_at, :last_heartbeat_at,
                     0, 0, :work_id,
                     :message_id, 0, 0, 0)
            """),
            {
                "task_type": task_type,
                "instance_id": instance_id,
                "status": status,
                "created_at": (
                    created_at.isoformat()
                    if created_at is not None
                    else _stamp(created_seconds_ago)
                ),
                "started_at": (
                    started_at.isoformat() if started_at is not None else None
                ),
                "last_heartbeat_at": (
                    last_heartbeat_at.isoformat()
                    if last_heartbeat_at is not None
                    else None
                ),
                "work_id": work_id,
                "message_id": message_id,
            },
        )


def _insert_message(
    engine: Engine,
    *,
    instance_id: str,
    message_id: str = "msg-witness-1",
    enqueued_at: datetime | None = None,
    status: str = "ready",
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO message_queue
                    (message_id, instance_id, content, type, source,
                     status, priority, retry_count, max_retries,
                     enqueued_at, metadata)
                VALUES
                    (:message_id, :instance_id, 'witness', 'agent', 'api',
                     :status, 1, 0, 3, :enqueued_at, '{}')
            """),
            {
                "message_id": message_id,
                "instance_id": instance_id,
                "status": status,
                "enqueued_at": (
                    enqueued_at.isoformat()
                    if enqueued_at is not None
                    else _stamp(50)
                ),
            },
        )


def _insert_report_injection(
    engine: Engine, *, report_message_id: str, state: str = "PENDING"
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO report_injections
                    (injection_id, parent_instance_id, child_instance_id,
                     child_message_id, report_message_id, content,
                     created_at, state)
                VALUES
                    ('inj-twp-1', 'parent-x', 'child-x', 'cm-1',
                     :report_message_id, 'report', :created_at, :state)
            """),
            {
                "report_message_id": report_message_id,
                "created_at": _stamp(10),
                "state": state,
            },
        )


def _report_injection_state(engine: Engine, report_message_id: str) -> str:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT state FROM report_injections WHERE report_message_id = :m"),
            {"m": report_message_id},
        ).first()
    return str(row[0]) if row else "MISSING"


def _instance_status(engine: Engine, instance_id: str) -> str:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status FROM instances WHERE instance_id = :i"),
            {"i": instance_id},
        ).first()
    return str(row[0]) if row else "MISSING"


def _drift_fixture(
    engine: Engine,
    *,
    instance_id: str = "drift-root",
    work_id: str = "work-drift-1",
    parent_id: str | None = None,
    task_status: str = TaskStatus.COMPLETED.value,
) -> None:
    """A RUNNING instance whose only Task row is terminal ⇒ drift."""
    _insert_instance(engine, instance_id, status="running", parent_id=parent_id)
    _insert_task(
        engine,
        instance_id=instance_id,
        status=task_status,
        work_id=work_id,
        message_id=f"msg-{work_id}",
        created_seconds_ago=120,
    )


def _method_source(source: str, name: str) -> str:
    """Extract one 4-space-indented method block, byte-for-byte."""
    lines = source.splitlines(keepends=True)
    starts = [
        i for i, line in enumerate(lines)
        if line.startswith(f"    def {name}(")
    ]
    assert len(starts) == 1, f"expected one definition of {name}, got {len(starts)}"
    start = starts[0]
    end = next(
        (
            i for i in range(start + 1, len(lines))
            if lines[i].startswith("    def ") or lines[i].startswith("    async def ")
        ),
        len(lines),
    )
    return "".join(lines[start:end]).rstrip() + "\n"


def _method_code_reads_attribute(source: str, name: str) -> bool:
    """True if the method's CODE (not its docstring) reads ``name``."""
    fn = ast.parse(textwrap.dedent(source)).body[0]
    body = list(fn.body)
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    for node in body:
        for child in ast.walk(node):
            if isinstance(child, ast.Attribute) and child.attr == name:
                return True
            if isinstance(child, ast.Name) and child.id == name:
                return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
# TWP-01…TWP-04 — the restored live-delivery probe
# ─────────────────────────────────────────────────────────────────────────────


def test_twp_01_live_delivery_probe_returns_pending_running_any_type(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-01: the restored probe returns pending+running rows of ANY task_type.

    Base-RED: the method was removed by 5f28bd29b (AttributeError).
    Mutation: add a task_type filter ⇒ the process_message row disappears.
    """
    iid = "live-any-type"
    _insert_instance(engine, iid)
    _insert_task(engine, instance_id=iid, status="pending", work_id="w-pending",
                 task_type=TaskType.PROCESS_MESSAGE.value)
    _insert_task(engine, instance_id=iid, status="running", work_id="w-running",
                 task_type=TaskType.PROCESS_REPORT.value)
    _insert_task(engine, instance_id=iid, status="paused", work_id="w-paused")
    _insert_task(engine, instance_id=iid, status="completed", work_id="w-completed")
    _insert_task(engine, instance_id=iid, status="failed", work_id="w-failed")
    _insert_task(engine, instance_id=iid, status="cancelled", work_id="w-cancelled")

    rows = repo.list_live_delivery_tasks_for_instance(iid)
    assert {row.work_id for row in rows} == {"w-pending", "w-running"}
    assert {row.task_type for row in rows} == {
        TaskType.PROCESS_MESSAGE.value,
        TaskType.PROCESS_REPORT.value,
    }


def test_twp_02_live_delivery_probe_excludes_terminal_and_paused(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-02: completed/failed/cancelled/paused are excluded (PAUSED not live).

    Mutation: include 'paused' in the status IN-list ⇒ the row appears.
    """
    iid = "live-terminal-only"
    _insert_instance(engine, iid)
    for status in ("completed", "failed", "cancelled", "paused"):
        _insert_task(engine, instance_id=iid, status=status,
                     work_id=f"w-{status}")
    assert repo.list_live_delivery_tasks_for_instance(iid) == []


def test_twp_03_live_delivery_probe_orders_created_at_desc(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-03: ORDER BY created_at DESC (insertion order is the opposite).

    Mutation: drop the ordering ⇒ SQLite returns rowid/insertion order.
    """
    iid = "live-order"
    _insert_instance(engine, iid)
    for name, age in (("old", 300), ("mid", 200), ("new", 100)):
        _insert_task(engine, instance_id=iid, status="pending",
                     work_id=f"w-{name}", created_seconds_ago=age)
    rows = repo.list_live_delivery_tasks_for_instance(iid)
    assert [row.work_id for row in rows] == ["w-new", "w-mid", "w-old"]


def test_twp_04_live_delivery_probe_is_wider_than_carrier_probe(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-04: the generic probe is NOT the PROCESS_REPORT carrier query.

    Mutation: alias the two methods ⇒ the process_message row vanishes.
    """
    iid = "live-wider"
    _insert_instance(engine, iid)
    _insert_task(engine, instance_id=iid, status="pending", work_id="w-msg",
                 task_type=TaskType.PROCESS_MESSAGE.value)
    _insert_task(engine, instance_id=iid, status="running", work_id="w-report",
                 task_type=TaskType.PROCESS_REPORT.value)

    delivery = repo.list_live_delivery_tasks_for_instance(iid)
    carriers = repo.list_live_process_report_carriers_for_instance(iid)
    assert {row.work_id for row in delivery} == {"w-msg", "w-report"}
    assert {row.work_id for row in carriers} == {"w-report"}


# ─────────────────────────────────────────────────────────────────────────────
# TWP-05…TWP-07 — the live-only heartbeat helper + the byte-identical sibling
# ─────────────────────────────────────────────────────────────────────────────


def test_twp_05_live_heartbeat_ignores_completed_row(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-05: a COMPLETED row's fresh heartbeat is NOT live evidence.

    The sibling still counts it (proving the change is additive).
    Mutation: drop the status filter ⇒ the new helper returns True.
    """
    iid = "hb-completed"
    _insert_instance(engine, iid)
    _insert_task(engine, instance_id=iid, status="completed", work_id="w-done",
                 last_heartbeat_at=_naive_now() - timedelta(seconds=1))
    assert repo.child_has_recent_heartbeat(iid, 60) is True
    assert repo.child_has_recent_live_heartbeat(iid, 60) is False


def test_twp_06_live_heartbeat_accepts_running_row(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-06: a RUNNING row's fresh heartbeat IS live evidence.

    Mutation: invert the status filter ⇒ the helper returns False.
    """
    iid = "hb-running"
    _insert_instance(engine, iid)
    _insert_task(engine, instance_id=iid, status="running", work_id="w-live",
                 last_heartbeat_at=_naive_now() - timedelta(seconds=1))
    assert repo.child_has_recent_live_heartbeat(iid, 60) is True

    with pytest.raises(ValueError, match="threshold_seconds must be >= 0"):
        repo.child_has_recent_live_heartbeat(iid, -1)


def test_twp_07_sibling_heartbeat_helper_is_byte_identical_to_base(
    repo: TaskRepository,
) -> None:
    """TWP-07: child_has_recent_heartbeat is byte-identical to 3b71dd0c3.

    CONTROL at base (GREEN there too). Mutation: change the sibling's SQL
    in the throwaway tree ⇒ the source blocks differ ⇒ RED.
    """
    current = (_REPO_ROOT / "daemon/repositories/task/repository.py").read_text(
        encoding="utf-8"
    )
    base = subprocess.run(
        ["git", "show", f"{BASE_SHA}:daemon/repositories/task/repository.py"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert _method_source(current, "child_has_recent_heartbeat") == (
        _method_source(base, "child_has_recent_heartbeat")
    )


# ─────────────────────────────────────────────────────────────────────────────
# TWP-08…TWP-12 — the witness primitive
# ─────────────────────────────────────────────────────────────────────────────


def test_twp_08_freshest_witness_max_over_three_task_columns(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-08: MAX over task.created_at / started_at / last_heartbeat_at.

    One fixture per column. Mutation: drop any one column ⇒ RED.
    """
    t_created = _naive_now() - timedelta(seconds=300)
    t_started = _naive_now() - timedelta(seconds=200)
    t_heartbeat = _naive_now() - timedelta(seconds=100)

    _insert_instance(engine, "witness-created")
    _insert_task(engine, instance_id="witness-created", status="completed",
                 work_id="w-created", created_seconds_ago=300)

    _insert_instance(engine, "witness-started")
    _insert_task(engine, instance_id="witness-started", status="completed",
                 work_id="w-started", created_seconds_ago=600,
                 started_at=t_started)

    _insert_instance(engine, "witness-heartbeat")
    _insert_task(engine, instance_id="witness-heartbeat", status="completed",
                 work_id="w-heartbeat", created_seconds_ago=600,
                 last_heartbeat_at=t_heartbeat)

    got = repo.freshest_witness_at_batch([
        "witness-created", "witness-started", "witness-heartbeat"
    ])
    assert abs((got["witness-created"] - t_created).total_seconds()) < 1
    assert abs((got["witness-started"] - t_started).total_seconds()) < 1
    assert abs((got["witness-heartbeat"] - t_heartbeat).total_seconds()) < 1
    assert all(isinstance(value, datetime) for value in got.values())


def test_twp_09_freshest_witness_includes_message_queue_enqueued_at(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-09: message_queue.enqueued_at is a witness column.

    Mutation: drop the message_queue leg ⇒ the older task stamp wins.
    """
    enqueued = _naive_now() - timedelta(seconds=5)
    _insert_instance(engine, "witness-mq")
    _insert_task(engine, instance_id="witness-mq", status="completed",
                 work_id="w-mq", created_seconds_ago=600)
    _insert_message(engine, instance_id="witness-mq",
                    message_id="msg-mq", enqueued_at=enqueued)

    got = repo.freshest_witness_at("witness-mq")
    assert got is not None
    assert abs((got - enqueued).total_seconds()) < 1


def test_twp_10_freshest_witness_none_without_any_witness_row(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-10: no task/message rows ⇒ None (UNKNOWN, never 'stale').

    Mutation: return the epoch ⇒ the pin goes RED.
    """
    _insert_instance(engine, "witness-empty", last_activity_at=_naive_now())
    assert repo.freshest_witness_at("witness-empty") is None


def test_twp_11_freshest_witness_never_reads_last_activity_at(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-11: a fresh instances.last_activity_at is NOT a witness.

    Behavioural leg (fresh instance stamp, no witness rows ⇒ None) PLUS a
    source-level leg (no ``last_activity_at`` in the method body).
    Mutation: add the last_activity_at leg ⇒ either leg goes RED.
    """
    _insert_instance(engine, "witness-activity-only",
                     last_activity_at=_naive_now())
    assert repo.freshest_witness_at("witness-activity-only") is None

    source = (_REPO_ROOT / "daemon/repositories/task/repository.py").read_text(
        encoding="utf-8"
    )
    assert not _method_code_reads_attribute(
        _method_source(source, "freshest_witness_at"), "last_activity_at"
    )


def test_twp_12_freshest_witness_batch_returns_every_requested_key(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-12: one key per requested id; missing ⇒ None.

    Mutation: drop missing ids from the result ⇒ RED.
    """
    _insert_instance(engine, "witness-present")
    _insert_task(engine, instance_id="witness-present", status="pending",
                 work_id="w-present", created_seconds_ago=10)

    requested = ["witness-present", "missing-a", "missing-b"]
    got = repo.freshest_witness_at_batch(requested)
    assert set(got) == set(requested)
    assert got["witness-present"] is not None
    assert got["missing-a"] is None
    assert got["missing-b"] is None


# ─────────────────────────────────────────────────────────────────────────────
# TWP-13…TWP-19 — drift elevation, feed, counter, contract preservation
# ─────────────────────────────────────────────────────────────────────────────

_BASE_RESULT_KEYS = {
    "work_id", "found", "snapshot_status", "updated_counts", "drift_flags"
}
_DRIFT_KIND = "instance_running_without_inflight_task"


def test_twp_13_reconcile_result_is_strict_superset_of_base_shape(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-13: base keys unchanged + turn_mirror_drift / _count added.

    Base-RED is BEHAVIOURAL: neither new key exists at 3b71dd0c3.
    Mutation: drop either key ⇒ RED.
    """
    _drift_fixture(engine)
    result = repo.reconcile_turn_mirror("work-drift-1")
    assert _BASE_RESULT_KEYS <= set(result)
    assert "turn_mirror_drift" in result
    assert "turn_mirror_drift_count" in result
    assert isinstance(result["turn_mirror_drift"], dict)
    assert isinstance(result["turn_mirror_drift_count"], int)
    # The existing drift_flags shape is NOT widened.
    assert set(result["drift_flags"][_DRIFT_KIND]) == {"instance_id", "status"}


def test_twp_14_reconcile_drift_is_structured_warning(
    engine: Engine, repo: TaskRepository, caplog: pytest.LogCaptureFixture
) -> None:
    """TWP-14: DEBUG ⇒ WARNING with extra={'liveness_drift': {...}}.

    Mutation: keep logger.debug ⇒ no WARNING record ⇒ RED.
    """
    _drift_fixture(engine)
    with caplog.at_level(logging.WARNING):
        repo.reconcile_turn_mirror("work-drift-1")

    warnings = [
        record for record in caplog.records
        if record.levelno == logging.WARNING
        and "Turn mirror drift" in record.getMessage()
    ]
    assert len(warnings) == 1
    payload = getattr(warnings[0], "liveness_drift", None)
    assert isinstance(payload, dict)
    assert set(payload) == {"instance_id", "status", "work_id", "detected_at"}
    assert payload["instance_id"] == "drift-root"
    assert payload["status"] == "running"
    assert payload["work_id"] == "work-drift-1"


def test_twp_15_drift_sink_receives_the_drift_record(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-15: the optional keyword-only sink gets the same record object.

    A raising sink is logged and swallowed (fail-open).
    Mutation: drop the sink call ⇒ RED.
    """
    _drift_fixture(engine)
    received: list[dict[str, Any]] = []
    repo.reconcile_turn_mirror(
        "work-drift-1", drift_sink=received.append
    )
    assert len(received) == 1
    record = received[0]
    assert set(record) == {"instance_id", "status", "work_id", "detected_at"}
    assert record["instance_id"] == "drift-root"
    assert record["status"] == "running"
    assert record["work_id"] == "work-drift-1"
    assert datetime.fromisoformat(record["detected_at"])

    # Fail-open: a raising sink never fails the reconciler.
    def _boom(_record: dict[str, Any]) -> None:
        raise RuntimeError("sink fault")

    result = repo.reconcile_turn_mirror("work-drift-1", drift_sink=_boom)
    assert result["found"] is True


class _RacingConnection:
    """A connection that moves the Task row out from under the snapshot.

    Used to prove the FOR UPDATE snapshot guards still make the mirror writes
    no-ops when the row changes between the SELECT and the guarded UPDATEs.
    """

    def __init__(self, real: Any, work_id: str) -> None:
        self._real = real
        self._work_id = work_id
        self._raced = False

    def execute(self, statement: Any, params: Any = None) -> Any:
        result = (
            self._real.execute(statement, params)
            if params is not None
            else self._real.execute(statement)
        )
        sql = str(statement)
        if (
            not self._raced
            and "FROM task" in sql
            and "WHERE work_id" in sql
        ):
            self._raced = True
            self._real.execute(
                text("UPDATE task SET status = 'pending' WHERE work_id = :w"),
                {"w": self._work_id},
            )
        return result


def test_twp_16_snapshot_guards_and_turn_transitions_contract_unchanged(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-16: CONTROL row — GREEN at base and head.

    (a) a raced status change makes the guarded report_injections write a
        no-op; (b) an unknown Task status still raises ValueError.
    Mutation: weaken the snapshot guard ⇒ the injection is delivered ⇒ RED.
    """
    work_id = "work-guard"
    _drift_fixture(engine, work_id=work_id)
    _insert_report_injection(engine, report_message_id=f"msg-{work_id}")

    with engine.connect() as conn:
        racing = _RacingConnection(conn, work_id)
        result = repo.reconcile_turn_mirror(work_id, connection=racing)

    assert result["found"] is True
    assert result["snapshot_status"] == "completed"
    assert result["updated_counts"]["report_injections"] == 0
    assert _report_injection_state(engine, f"msg-{work_id}") == "PENDING"

    _drift_fixture(engine, instance_id="bogus-instance", work_id="work-bogus",
                   task_status="not-a-status")
    with pytest.raises(ValueError, match="Unknown Task status"):
        repo.reconcile_turn_mirror("work-bogus")


def test_twp_19_drift_counter_increments_per_drift_event(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-19: turn_mirror_drift_count grows by one per detected drift.

    Mutation: return a constant counter ⇒ the second call stays at 1 ⇒ RED.
    """
    _drift_fixture(engine, work_id="work-count-1")
    _insert_task(engine, instance_id="drift-root", status="completed",
                 work_id="work-count-2", created_seconds_ago=60)

    first = repo.reconcile_turn_mirror("work-count-1")
    second = repo.reconcile_turn_mirror("work-count-2")
    assert first["turn_mirror_drift_count"] == 1
    assert second["turn_mirror_drift_count"] == 2


def _make_drift_sink(engine: Engine, repo: TaskRepository, on_verdict: Any,
                     logger: Any) -> Any:
    """Wire the peer-owned adapter (lazy import — see TWP-17/18 docstrings)."""
    from daemon.repositories.instance.repository import SQLModelInstanceRepository
    from daemon.services.liveness_truth import LivenessDriftSink

    return LivenessDriftSink(
        on_verdict=on_verdict,
        task_repository=repo,
        instance_repository=SQLModelInstanceRepository(engine),
        logger=logger,
    )


def test_twp_17_root_failure_observation_is_rate_limited_and_read_only(
    engine: Engine, repo: TaskRepository, caplog: pytest.LogCaptureFixture
) -> None:
    """TWP-17: a ROOT's failed-latest drift emits ONE text-free WARNING.

    The verdict is produced by the peer-owned ``LivenessDriftSink`` (imported
    LAZILY so the rest of this file keeps its behavioural base-REDs); a child
    emits neither the warning nor the counter. No status write occurs.
    Mutation: drop the observation (or fire it for a child) ⇒ RED.
    """
    _drift_fixture(engine, instance_id="root-failure-1", work_id="work-root-1",
                   parent_id=None, task_status=TaskStatus.FAILED.value)
    _drift_fixture(engine, instance_id="child-failure-1", work_id="work-child-1",
                   parent_id="parent-of-child", task_status=TaskStatus.FAILED.value)

    verdicts: list[Any] = []
    sink_logger = logging.getLogger("twp.root.observation")
    sink = _make_drift_sink(engine, repo, verdicts.append, sink_logger)

    with caplog.at_level(logging.WARNING, logger=sink_logger.name):
        root_result = repo.reconcile_turn_mirror("work-root-1", drift_sink=sink)
        child_result = repo.reconcile_turn_mirror("work-child-1", drift_sink=sink)
        # A second drift for the SAME root: counter grows, warning does not.
        _insert_task(engine, instance_id="root-failure-1", status="failed",
                     work_id="work-root-2", created_seconds_ago=30)
        second_root = repo.reconcile_turn_mirror("work-root-2", drift_sink=sink)

    warnings = [
        r for r in caplog.records
        if r.name == sink_logger.name and r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "root_failure_unlanded" in warnings[0].getMessage()
    # Text-free: the reason token + an 8-char prefix, never the full id.
    assert "root-failure-1" not in warnings[0].getMessage()

    root_record = root_result["turn_mirror_drift"][_DRIFT_KIND]
    child_record = child_result["turn_mirror_drift"][_DRIFT_KIND]
    assert root_record["root_failure_unlanded"] == 1
    assert "root_failure_unlanded" not in child_record
    # The counter is per drift record; the WARNING is once per (id, kind).
    assert second_root["turn_mirror_drift"][_DRIFT_KIND][
        "root_failure_unlanded"
    ] == 1

    assert len(verdicts) == 3
    from daemon.liveness_vocabulary import (
        FLAVOR_FAILED_OR_CANCELLED_LATEST,
        LivenessClass,
    )
    for verdict in verdicts:
        assert verdict.klass is LivenessClass.STATUS_CLAIM_REFUTED
        assert verdict.flavor == FLAVOR_FAILED_OR_CANCELLED_LATEST
    assert _instance_status(engine, "root-failure-1") == "running"
    assert _instance_status(engine, "child-failure-1") == "running"


def test_twp_18_feed_reuses_shared_liveness_vocabulary(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-18: the sink returns a LivenessVerdict with a shared class value.

    Mutation: return a bespoke parallel class value or a plain dict ⇒ RED.
    Base-RED is weak (the peer module does not exist at 3b71dd0c3); the
    load-bearing evidence is the mutation leg.
    """
    from daemon.liveness_vocabulary import (
        LIVENESS_CLASS_VALUES,
        LivenessClass,
        LivenessVerdict,
    )

    _drift_fixture(engine, instance_id="verdict-root", work_id="work-verdict",
                   task_status=TaskStatus.FAILED.value)
    verdicts: list[Any] = []
    sink = _make_drift_sink(
        engine, repo, verdicts.append, logging.getLogger("twp.verdict")
    )
    record: dict[str, Any] = {
        "instance_id": "verdict-root",
        "status": "running",
        "work_id": "work-verdict",
        "detected_at": now_utc_iso(),
    }
    verdict = sink(record)

    assert isinstance(verdict, LivenessVerdict)
    assert not isinstance(verdict, dict)
    klass_value = (
        verdict.klass.value
        if isinstance(verdict.klass, LivenessClass)
        else verdict.klass
    )
    assert klass_value in LIVENESS_CLASS_VALUES
    assert verdicts and verdicts[0] is verdict


def test_twp_20_get_by_instance_has_real_sql_id_desc_tie_break(
    engine: Engine, repo: TaskRepository
) -> None:
    """TWP-20: get_by_instance orders by created_at DESC, id DESC.

    Two rows share an IDENTICAL created_at; a third is strictly older. The
    greatest-id row of the tie group must come first, on both identical reads,
    so the I4(b) terminal witness and the drift sink's flavour are
    deterministic. Mutation: drop ``col(Task.id).desc()`` ⇒ RED.
    """
    iid = "tie-instance"
    _insert_instance(engine, iid)
    tie_stamp = _naive_now() - timedelta(seconds=100)
    old_stamp = tie_stamp - timedelta(seconds=100)
    _insert_task(engine, instance_id=iid, status="completed",
                 work_id="w-tie-a", created_at=tie_stamp)
    _insert_task(engine, instance_id=iid, status="failed",
                 work_id="w-tie-b", created_at=tie_stamp)
    _insert_task(engine, instance_id=iid, status="completed",
                 work_id="w-tie-old", created_at=old_stamp)

    first = repo.get_by_instance(iid)
    second = repo.get_by_instance(iid)
    first_ids = [row.id for row in first]
    second_ids = [row.id for row in second]

    assert len(first_ids) == 3
    assert first_ids == second_ids
    tie_ids = [row.id for row in first if row.created_at == tie_stamp]
    old_ids = [row.id for row in first if row.created_at == old_stamp]
    assert len(tie_ids) == 2 and len(old_ids) == 1
    assert tie_ids == sorted(tie_ids, reverse=True)
    assert first_ids == tie_ids + old_ids
    assert [row.created_at for row in first] == sorted(
        [row.created_at for row in first], reverse=True
    )

    terminal = {"completed", "failed", "cancelled"}
    witness_first = next(row for row in first if row.status in terminal)
    witness_second = next(row for row in second if row.status in terminal)
    assert witness_first.id == witness_second.id == max(tie_ids)
