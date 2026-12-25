#!/usr/bin/env bash
# =============================================================================
# Test Pack: ari_wedge_d7_d8_e2e_semantics_unit_test
#
# Lane: sonic tester — commission `ari-wedge-d7-d8-followup` (v0.32.144).
#
# WHAT IT PINS — the D8-B END-TO-END SEMANTICS as ONE sequence, at the three
# notice sites that carry a system-originated notice:
#
#   1. DEFER on a busy target — a RUNNING / WAITING_CHILDREN target receives
#      NO notice: the durable enqueue never runs, so NO Task row is minted.
#      The census is a REAL ROW census (the manager stand-in writes the same
#      MessageQueue + PENDING Task rows the real
#      ``InstanceMessagingService.enqueue_message_job`` writes), so
#      task_count before == after and pending_task_count is unchanged.
#   2. REDELIVERY on a later tick — the SAME finding is re-derived and
#      DELIVERED once the target is idle (DEFER, never DROP).
#   3. THE 6 h NOTICE LEDGER IS NOT CONSUMED by the deferral — the ledger
#      holds no notice after the deferral and exactly ONE after the
#      delivery.
#   4. THE POSITIVE CASE — an IDLE target DOES receive the notice, and the
#      Task minted there is LEGITIMATE (the guard is narrow).
#
# WHY THIS PACK EXISTS — the merged tree pins the two halves of the
# owner-tap guard in SEPARATE tests (deferred-while-busy / delivered-while-
# idle) and pins the two-tick sequence only for the mid-cycle guard. The
# owner-tap task census in that suite is a MOCK CALL COUNT (the stand-in
# records the enqueue but writes no rows), so "no Task row was minted" there
# is proved by the call assertion, not by a row census. This pack closes
# both seams: ONE sequence, ONE REAL row census.
#
# WHAT IT DOES NOT CLAIM:
#   - The live scheduler recurrence (the schedule-fire re-delivery here is a
#     SECOND call of the same function, not a wall-clock recurrence).
#   - The live daemon / live PostgreSQL (hermetic: SQLite in-memory only).
#   - D3 (the claim-gate belt — untouched in this release).
#
# CONTRACT (house shape)
#   - PYTHON_BIN overridable, default $WT/.venv/bin/python; PYTHONPATH="$PWD"
#     so the tree under test wins over the shared venv's editable .pth.
#   - PER-VARIABLE env scrub. `env -u POSTGRES_*` is a SILENT NO-OP (bash does
#     not glob env names) - every name is unset ONE BY ONE.
#   - ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 are pinned EXPLICITLY.
#   - The pytest scratch root is pinned OUTSIDE the worktree
#     (ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d)) and the cache provider is
#     disabled (-p no:cacheprovider).
#   - The pytest MODULE itself is minted into that scratch dir (outside the
#     tree) - the pack leaves NO file inside the tree under test.
#   - HERMETIC: no daemon boot, no live DB, no network, no systemctl.
#   - VACUOUS-VERDICT GUARD: no pytest summary line = FAIL.
#   - TIMEOUT (exit 124) is checked BEFORE the vacuous guard.
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
# =============================================================================
set -uo pipefail

PACK_NAME="ari_wedge_d7_d8_e2e_semantics_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${PROJECT_DIR}" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }
PROJECT_DIR="$(pwd)"

PYTHON_BIN="${PYTHON_BIN:-${PROJECT_DIR}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
  echo "FATAL: python interpreter not found at ${PYTHON_BIN} (set PYTHON_BIN=<venv>/bin/python)" >&2
  echo "RESULT: FAIL (no python interpreter)"
  exit 1
fi

echo "Tree under test: ${PROJECT_DIR}"
echo "Python:           ${PYTHON_BIN}"
echo

SCRATCH_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/ari-wedge-d7d8-e2e-scratch-XXXXXX")" || {
  echo "RESULT: FAIL (cannot mint a scratch root)"
  exit 1
}
cleanup() { rm -rf "${SCRATCH_ROOT}"; }
trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

# ---------------------------------------------------------------------------
# Import guard: the tree under test must win over the shared venv's editable
# .pth (which points at a FOREIGN worktree).
# ---------------------------------------------------------------------------
RESOLVED="$(cd "${PROJECT_DIR}" && PYTHONPATH="${PROJECT_DIR}" "${PYTHON_BIN}" -c \
  'import daemon, os; print(os.path.realpath(daemon.__file__))' 2>/dev/null | head -1)"
if [ -z "${RESOLVED}" ]; then
  echo "RESULT: FAIL (import guard - 'import daemon' failed under ${PYTHON_BIN})"
  exit 1
fi
case "${RESOLVED}" in
  "${PROJECT_DIR}"/*) ;;
  *)
    echo "RESULT: FAIL (import guard - daemon resolved to '${RESOLVED}', outside the tree under test ${PROJECT_DIR})"
    exit 1
    ;;
esac
echo "import guard OK (${RESOLVED})"
echo

# ---------------------------------------------------------------------------
# The pytest module — minted OUTSIDE the tree under test.
# ---------------------------------------------------------------------------
MODULE_DIR="${SCRATCH_ROOT}/module"
mkdir -p "${MODULE_DIR}"
MODULE="${MODULE_DIR}/test_leg_e_d8b_e2e_semantics.py"
cat > "${MODULE}" <<'PYEOF'
"""LEG-E — the D8-B end-to-end semantics, asserted as ONE sequence.

defer on a busy target -> deliver on the NEXT tick once idle -> the 6 h
notice ledger is NOT consumed by the deferral.  The task census is a REAL
ROW census (the manager stand-in writes the same MessageQueue + PENDING
Task rows the real durable enqueue writes).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, create_engine, select

from daemon.models.disk_watchdog import (  # noqa: F401
    DiskWatchdogAlert,
    DiskWatchdogLaneAnchor,
    DiskWatchdogSample,
    DiskWatchdogWatcher,
)
from daemon.repositories.job_queue.models import JobItem  # noqa: F401
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.source.models import SourceConfig  # noqa: F401
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.disk_watchdog import owner_tap
from daemon.services.disk_watchdog.alerts import Alerter
from daemon.services import schedule_fire_notify as sfn

from tests.unit.services.disk_watchdog.test_owner_tap import (  # noqa: E402
    FakeInstanceRepository,
    FakeManager,
    FakeService,
    _live_instance,
    _make_entry,
    _make_holder,
    _spawn_row,
)
from tests.unit.services.disk_watchdog.test_alerts_watcher_instance_busy import (  # noqa: E402
    _FakeInstanceRepo as _AlertInstanceRepo,
    _RecordingManager as _AlertRecordingManager,
    _alerter,
    _emit,
    _watch,
)
from tests.unit.services.test_schedule_fire_notify_instance_busy import (  # noqa: E402
    _FakeInstanceRepo as _SchedInstanceRepo,
    _RecordingManager as _SchedRecordingManager,
    _drain,
    _notify,
)


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture(autouse=True)
def _reset_scan_state():
    """The owner-tap scan interval gate is a PROCESS-global; without this
    the second test in the module would see the first test's scan stamp and
    skip its scan entirely."""
    owner_tap._LAST_SCAN_AT.clear()
    yield
    owner_tap._LAST_SCAN_AT.clear()


def _task_counts(engine):
    with Session(engine) as session:
        total = len(list(session.exec(select(Task))))
        pending = len(
            list(
                session.exec(
                    select(Task).where(Task.status == TaskStatus.PENDING.value)
                )
            )
        )
    return total, pending


class _RowWritingManager(FakeManager):
    """The owner-tap manager stand-in that writes REAL durable-enqueue rows.

    The repo's own owner-tap suite uses a CALL-RECORDING stand-in, so its
    "no Task row was minted" assertion is a mock call count.  This one
    writes the same MessageQueue + PENDING Task rows the real
    ``InstanceMessagingService.enqueue_message_job`` writes, so the census
    is a ROW census.
    """

    def __init__(self, engine, *, instances=(), spawn_rows=()):
        super().__init__(instances=instances, spawn_rows=spawn_rows)
        self._engine = engine

    async def enqueue_message_job(self, instance_id, message, **kwargs):
        self.delivered.append(
            {"instance_id": instance_id, "message": message, **kwargs}
        )
        with Session(self._engine) as session:
            msg = MessageQueue(
                instance_id=str(instance_id),
                content=str(message),
                source=kwargs.get("source"),
            )
            session.add(msg)
            session.commit()
            session.refresh(msg)
            session.add(
                Task(
                    instance_id=str(instance_id),
                    message_id=msg.message_id,
                    status=TaskStatus.PENDING.value,
                )
            )
            session.commit()
        return {"status": "queued"}


async def _tap(service, tmp_path, proc_root):
    return await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )


# ── the owner-tap notice site ────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("busy_status", ["running", "waiting_children"])
async def test_owner_tap_defers_while_busy_then_redelivers_once_idle(
    engine, tmp_path, busy_status
):
    """DEFER on a busy owner (no Task minted, no ledger write) then
    DELIVER on the next tick once the owner is idle."""
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = _RowWritingManager(
        engine,
        instances=[_live_instance(status=busy_status)],
        spawn_rows=[_spawn_row()],
    )
    service = FakeService(engine=engine, manager=manager)

    before = _task_counts(engine)

    # ── tick 1: the owner is BUSY → DEFER, never mint a Task ──
    r1 = await _tap(service, tmp_path, proc_root)
    assert r1["notices_sent"] == [], "a busy owner must NOT be notified"
    assert manager.delivered == []
    assert r1["entries"][0]["outcome"] == "deferred-instance-busy"
    assert r1["entries"][0].get("skipped_reason") == "instance-busy"
    assert r1["deferred_instance_busy"] == 1
    assert r1["skipped_reason"] == "instance-busy"
    after1 = _task_counts(engine)
    assert after1[0] == before[0], "a busy owner must NOT mint a Task row"
    assert after1[1] == before[1], "the pending Task count must be unchanged"
    # the 6 h notice ledger is NOT consumed by the deferral
    assert (
        owner_tap.storage.latest_notice(
            engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
        )
        is None
    )

    # ── tick 2: the owner is IDLE → the SAME finding is DELIVERED ──
    manager._instance_repository = FakeInstanceRepository(
        [_live_instance(status="idle")]
    )
    owner_tap._LAST_SCAN_AT.clear()
    before2 = _task_counts(engine)
    r2 = await _tap(service, tmp_path, proc_root)
    assert len(r2["notices_sent"]) == 1
    assert len(manager.delivered) == 1
    assert manager.delivered[0]["source"] == "system:disk_watchdog_owner_tap"
    assert r2["deferred_instance_busy"] == 0
    # the IDLE target's Task is LEGITIMATE (the guard is narrow)
    after2 = _task_counts(engine)
    assert after2[0] == before2[0] + 1, "an idle owner gets exactly one Task row"
    assert after2[1] == before2[1] + 1
    # the ledger now holds the notice — the deferral did not consume it
    assert (
        owner_tap.storage.latest_notice(
            engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
        )
        is not None
    )


@pytest.mark.asyncio
async def test_owner_tap_positive_control_idle_owner_receives_the_notice(
    engine, tmp_path
):
    """THE POSITIVE CASE: an IDLE target DOES receive the notice."""
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = _RowWritingManager(
        engine, instances=[_live_instance(status="idle")], spawn_rows=[_spawn_row()]
    )
    service = FakeService(engine=engine, manager=manager)

    before = _task_counts(engine)
    r1 = await _tap(service, tmp_path, proc_root)
    assert len(r1["notices_sent"]) == 1
    assert len(manager.delivered) == 1
    assert r1["deferred_instance_busy"] == 0
    after = _task_counts(engine)
    assert after[0] == before[0] + 1
    assert after[1] == before[1] + 1


# ── the watcher fan-out site ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_watcher_fanout_defers_while_busy_then_redelivers_once_idle(engine):
    """DEFER on a busy watcher (REAL row census) then DELIVER on the next
    emission once the watcher is idle."""
    repo = _AlertInstanceRepo({"watcher-1": "running"})
    manager = _AlertRecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    before = _task_counts(engine)
    first = await _emit(alerter)
    after1 = _task_counts(engine)
    assert first.watchers_notified == 0
    assert first.watchers_skipped == 1
    assert manager.enqueued == []
    assert after1[0] == before[0], "a busy watcher must NOT mint a Task row"
    assert after1[1] == before[1]
    assert first.watcher_receipts[0].skipped_reason == "instance-busy"

    repo._statuses["watcher-1"] = "idle"
    before2 = _task_counts(engine)
    second = await _emit(alerter)
    after2 = _task_counts(engine)
    assert second.watchers_notified == 1
    assert second.watchers_skipped == 0
    assert len(manager.enqueued) == 1
    assert after2[0] == before2[0] + 1


# ── the schedule-fire notice site ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_schedule_fire_defers_while_creator_busy_then_delivers_once_idle(
    engine,
):
    """DEFER on a busy creator (REAL row census) then DELIVER on the next
    recurrence once the creator is idle."""
    repo = _SchedInstanceRepo({"creator": "running"})
    manager = _SchedRecordingManager(engine, repo)

    before = _task_counts(engine)
    await _notify(manager)
    after1 = _task_counts(engine)
    assert manager.enqueued == [], "a busy creator must NOT be notified"
    assert after1[0] == before[0], "a busy creator must NOT mint a Task row"
    assert after1[1] == before[1]

    repo._statuses["creator"] = "idle"
    before2 = _task_counts(engine)
    await _notify(manager)
    after2 = _task_counts(engine)
    assert len(manager.enqueued) == 1, "the next recurrence re-offers the notice"
    assert after2[0] == before2[0] + 1
PYEOF

# ---------------------------------------------------------------------------
# PER-VARIABLE env scrub. `env -u POSTGRES_*` is a SILENT NO-OP (bash does
# not glob env names) - every name goes one by one.
# ---------------------------------------------------------------------------
SCRUB=(
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST
  -u POSTGRES_PORT -u POSTGRES_URL -u POSTGRES_PASSWORD_FILE
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_DB_DSN
  -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PGDSN
  -u PG_TEST_HOST -u PG_TEST_PORT -u PG_TEST_DB -u PG_TEST_USER
  -u PG_TEST_PASSWORD -u PG_TEST_URL -u PG_TEST_ALLOWED_DBS -u PG_TEST_MAINT_DB
  -u ENSEMBLE_CONFIG -u ENSEMBLE_DATA_DIR -u DATA_DIR
  -u OPENAI_API_KEY -u PLANE_API_KEY -u PLANE_MCP_API_KEY
)

START=$(date +%s)
OUT="${SCRATCH_ROOT}/pytest-output.log"
echo "--- LEG 1: the D8-B end-to-end semantics (one sequence, real row census) ---"
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="${SCRATCH_ROOT}" \
  PYTHONPATH="${PROJECT_DIR}" \
  "${PYTHON_BIN}" -m pytest \
    -q \
    -p no:cacheprovider \
    --ignore=tests/packs \
    --tb=short \
    --color=no \
    "${MODULE}" 2>&1 | tee "${OUT}"
PYTEST_EXIT="${PIPESTATUS[0]}"
END=$(date +%s)

SUMMARY="$(grep -E '^[[:space:]]*[0-9]+ (passed|failed|error|errors|skipped|deselected|xfailed|xpassed)' "${OUT}" | tail -1)"
PASSED="$(printf '%s\n' "${SUMMARY}" | grep -oE '[0-9]+ passed' | grep -oE '^[0-9]+' || true)"
FAILED="$(printf '%s\n' "${SUMMARY}" | grep -oE '[0-9]+ failed' | grep -oE '^[0-9]+' || true)"
ERRORS="$(printf '%s\n' "${SUMMARY}" | grep -oE '[0-9]+ error' | grep -oE '^[0-9]+' || true)"

if [ "${PYTEST_EXIT}" -eq 124 ]; then
  echo
  echo "RESULT: TIMEOUT (internal 280s cap exceeded)"
  exit 124
fi

if [ -z "${SUMMARY}" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS - pytest produced NO summary: the suite did not run)"
  exit 1
fi

if [ "${PASSED}" = "0" ] || [ -z "${PASSED}" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS - zero tests passed)"
  exit 1
fi

if [ "${PYTEST_EXIT}" -ne 0 ] || [ -n "${FAILED}" ] || [ -n "${ERRORS}" ]; then
  echo
  echo "RESULT: FAIL (pytest reported ${FAILED:-0} failure(s), ${ERRORS:-0} error(s))"
  exit 1
fi

echo
echo "SUMMARY: ${SUMMARY}"
echo "Pack inner runtime: $((END - START))s"
echo "RESULT: PASS"
exit 0
