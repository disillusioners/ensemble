#!/usr/bin/env bash
# =============================================================================
# Test Pack: ari_wedge_d7_d8_child_reports_scope_probe_unit_test
#
# Lane: sonic tester — commission `ari-wedge-d7-d8-followup` (v0.32.144).
# LEG H — the REVIEWER's blocking finding 1, EXECUTED.
#
# THE FINDING (reviewer's words, condensed):
#   `daemon/services/child_reports.py:4196-4220` (P-C-UNDISPATCHABLE) treats
#   a pending task as UNDISPATCHABLE when
#     EXISTS(job_queue_items WHERE job_id=task.work_id
#            AND admission_state='queued' AND deleted_at IS NULL)
#     AND task.created_at < now-60s
#   and it is applied UNCONDITIONALLY at the NON-ROOT site (:5563) as well as
#   the root (:4578).  "JobItem queued" is the ordinary pre-admission state of
#   EVERY `enqueue_message_job` delivery, so a legitimately waiting CLASS-D
#   delivery older than 60 s is dropped from the pending count at the non-root
#   ladder (which has no own-queue leg); the child is stamped COMPLETED with a
#   "final" report to its parent and the still-queued JobItem is later
#   aborted.  That is incident 777eff96's shape (premature report, later turn
#   lost).  The existing suite pins only the NOTICE source.
#
# THE THREE PROBES:
#   PROBE 1 (the defect)  — NON-ROOT child; real task COMPLETED; own queue
#       holds a PENDING task whose message source is 'api' (a CLASS-D
#       delivery), with a backing `job_queue_items` row
#       (`admission_state='queued'`, `deleted_at IS NULL`) and
#       `task.created_at` OLDER than the 60 s grace.  ASSERT: the task is
#       STILL counted as actionable (`pending_tasks == 1`) and completion is
#       STILL deferred (`outcome == 'child_still_running_defer'`), and the
#       child is NOT stamped COMPLETED.
#   PROBE 2 (the intended fix) — the SAME shape with
#       `source='system:disk_watchdog_owner_tap'` and
#       `source='system:schedule_fire_notify'` ⇒ the task IS excluded
#       (`pending_tasks == 0`) and the child reports
#       (`outcome == 'regular_child_completed'`).
#   PROBE 3 (the RDRS lane) — the SAME 'api' shape through
#       `ReportDeliveryRecoveryService._find_idle_undispatchable_candidates`:
#       does the lane select the instance for re-evaluation/completion?  The
#       OBSERVED behaviour at this tip is pinned and printed.
# POST-FIX CONTRACT (fix tip, v0.32.145): PROBE 1 is GREEN — the CLASS-D
# 'api' delivery IS still counted (pending_tasks == 1) and completion IS
# still deferred (child_still_running_defer); the child is NOT stamped
# COMPLETED.  PROBE 2 passes (notice sources excluded).  PROBE 3: the 'api'
# shape is NOT a candidate of the RDRS lane.  The pack prints RESULT: PASS.
# A RED PROBE 1 would be a regression of the narrowed conjunct.
#   - PYTHON_BIN overridable, default $WT/.venv/bin/python; PYTHONPATH="$PWD".
#   - PER-VARIABLE env scrub (`env -u POSTGRES_*` is a SILENT NO-OP).
#   - ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 are pinned EXPLICITLY.
#   - The pytest scratch root is pinned OUTSIDE the worktree; the pytest
#     MODULE itself is minted into that scratch dir (no file inside the tree).
#   - HERMETIC: in-memory SQLite only, no daemon boot, no live DB, no network.
#   - VACUOUS-VERDICT GUARD: no pytest summary line = FAIL; zero tests
#     passed = FAIL.  TIMEOUT (exit 124) is checked BEFORE the vacuous guard.
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
# =============================================================================
set -uo pipefail

PACK_NAME="ari_wedge_d7_d8_child_reports_scope_probe_unit_test"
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

SCRATCH_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/ari-wedge-d7d8-scope-probe-XXXXXX")" || {
  echo "RESULT: FAIL (cannot mint a scratch root)"
  exit 1
}
cleanup() { rm -rf "${SCRATCH_ROOT}"; }
trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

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

MODULE_DIR="${SCRATCH_ROOT}/module"
mkdir -p "${MODULE_DIR}"
MODULE="${MODULE_DIR}/test_leg_h_child_reports_scope_probe.py"
cat > "${MODULE}" <<'PYEOF'
"""LEG H — the REVIEWER's blocking finding 1, executed.

``daemon/services/child_reports.py`` P-C-UNDISPATCHABLE (:4196-4220) marks a
PENDING task as "not pending work" when its linked ``job_queue_items`` row is
still ``admission_state='queued'`` (and not soft-deleted) AND the task is
older than the 60 s grace — applied UNCONDITIONALLY at the NON-ROOT ladder
(:5563) as well as the ROOT ladder (:4578).

PROBE 1 (the defect)  : a CLASS-D delivery (``source='api'``) in the SAME
                         shape must STILL count and STILL defer completion.
PROBE 2 (the fix)     : the NOTICE sources (``system:disk_watchdog_owner_tap``
                         / ``system:schedule_fire_notify``) MUST be excluded.
PROBE 3 (the RDRS lane): the lane's candidate scan over the SAME 'api' shape.
"""

from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.repositories.dependency_bus.repository import DependencyWatcherRepository
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.job_queue.models import AdmissionState, JobItem  # noqa: F401
from daemon.repositories.message_queue.models import (  # noqa: F401
    MessageQueue,
    MessageStatus,
)
from daemon.repositories.report_injection.models import (  # noqa: F401
    ReportInjection,
    ReportInjectionState,
)
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.dependency_bus import DependencyBus, set_dependency_bus
from daemon.services.eligible_pending_sweep import DEFAULT_MIN_PENDING_AGE_SECONDS

from tests.unit.services.test_child_reports_undispatchable_pending import (  # noqa: E402
    _OLD_AGE_SECONDS,
    _build_child_reports_service,
    _instance_status,
    _seed_child_instance,
    _seed_job_item,
    _seed_message_row,
    _seed_root_instance,
    _seed_task,
)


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


@pytest.fixture(autouse=True)
def bus(engine: Engine):
    """The DependencyBus singleton — the ROOT completion authority."""
    repo = DependencyWatcherRepository(engine)
    b = DependencyBus(repo)
    loop = asyncio.new_event_loop()
    with ThreadPoolExecutor(max_workers=1) as ex:
        ex.submit(asyncio.run, b.start()).result()
    set_dependency_bus(b)
    b._repo.count_pending_for_target = lambda target_instance_id: 0
    try:
        yield b
    finally:
        try:
            with ThreadPoolExecutor(max_workers=1) as ex:
                ex.submit(asyncio.run, b.stop()).result()
        except RuntimeError:
            pass
        set_dependency_bus(None)
        loop.close()


def _seed_the_shape(engine: Engine, *, source: str, message_status: str):
    """The ONE shape, parameterised by the message SOURCE.

    Returns ``(parent_id, child_id, work_id, message_id)``.

    The seeded rows:
      * a ROOT parent instance;
      * a NON-ROOT child instance (status RUNNING, parent_id set);
      * the child's REAL task — COMPLETED (the turn that just ran);
      * a MessageQueue row carrying ``source`` (the delivery);
      * a PENDING Task linked to that message, BACKDATED past the 60 s grace;
      * a JobItem row: ``job_id == task.work_id``,
        ``admission_state='queued'``, ``deleted_at IS NULL``.
    """
    parent_id = _seed_root_instance(engine)
    child_id = _seed_child_instance(engine, parent_id=parent_id)
    # the child's REAL task — COMPLETED (not counted).
    _seed_task(
        engine,
        instance_id=child_id,
        status=TaskStatus.COMPLETED.value,
        task_type="process_message",
    )
    message_id = _seed_message_row(
        engine,
        instance_id=child_id,
        source=source,
        status=message_status,
        content=f"[{source}] a delivery that is waiting",
    )
    _, work_id = _seed_task(
        engine,
        instance_id=child_id,
        message_id=message_id,
        age_seconds=_OLD_AGE_SECONDS,
    )
    _seed_job_item(
        engine,
        job_id=work_id,
        admission_state=AdmissionState.QUEUED.value,
        instance_id=child_id,
        deleted_at=None,
    )
    return parent_id, child_id, work_id, message_id


def _count_non_root(service, engine: Engine, child_id: str) -> int:
    """The NON-ROOT ladder's count — ``apply_recency=False`` (P-C-RECENCY-
    ROOT-ONLY), exactly as the :5563 call site does it."""
    with Session(engine) as session:
        return service._count_actionable_pending_tasks(
            session, child_id, apply_recency=False
        )


# ── PROBE 1 — the defect ─────────────────────────────────────────────────


def test_probe1_class_d_api_delivery_is_still_counted_and_still_defers(engine: Engine):
    """PROBE 1 — a CLASS-D delivery (``source='api'``) whose JobItem is still
    ``queued`` and which is OLDER than the 60 s grace MUST still be counted as
    actionable work at the NON-ROOT ladder, and completion MUST still be
    deferred (``child_still_running_defer``).

    THE FINDING: at this tip the P-C-UNDISPATCHABLE conjunct is SOURCE-
    AGNOSTIC, so this CLASS-D delivery is excluded ⇒ the child is stamped
    COMPLETED with a "final" report while its delivery is still queued
    (incident 777eff96's shape).
    """
    service = _build_child_reports_service(engine)
    parent_id, child_id, work_id, _mid = _seed_the_shape(
        engine, source="api", message_status=MessageStatus.READY.value
    )

    # ── gather EVERY fact first, so the failure output carries the whole
    #    picture (the predicate's result AND the outcome line AND the
    #    instance status) instead of short-circuiting on the first assert.
    counted = _count_non_root(service, engine, child_id)
    result = service._process_child_completion_db_sync(
        instance_id=child_id,
        completed_message_id="msg-unrelated",
        last_content="assistant text",
    )
    status_after = _instance_status(engine, child_id)
    print(
        "PROBE 1 OBSERVED: "
        f"source='api' | task.status='pending' | "
        f"job_queue_items.admission_state='queued' | deleted_at=NULL | "
        f"task.created_at age={_OLD_AGE_SECONDS}s "
        f"(grace={DEFAULT_MIN_PENDING_AGE_SECONDS}s) | "
        f"PENDING-TASK COUNT={counted} (expected 1) | "
        f"COMPLETION OUTCOME={result.outcome!r} "
        f"(expected 'child_still_running_defer') | "
        f"INSTANCE STATUS AFTER={status_after!r} (expected 'running')"
    )

    assert counted == 1, (
        "PROBE 1: a CLASS-D delivery (source='api') whose JobItem is still "
        "'queued' and older than the "
        f"{DEFAULT_MIN_PENDING_AGE_SECONDS}s grace MUST still be counted as "
        f"actionable pending work at the NON-ROOT ladder; got pending_tasks="
        f"{counted} (the P-C-UNDISPATCHABLE conjunct is source-agnostic)"
    )
    assert result.outcome == "child_still_running_defer", (
        "PROBE 1: completion MUST still be deferred while the CLASS-D "
        f"delivery is waiting; got {result.outcome!r}"
    )
    assert status_after == InstanceStatus.RUNNING.value, (
        "PROBE 1: the child must NOT be stamped COMPLETED while a CLASS-D "
        "delivery is still queued"
    )


# ── PROBE 2 — the intended fix ───────────────────────────────────────────


@pytest.mark.parametrize(
    "source",
    ["system:disk_watchdog_owner_tap", "system:schedule_fire_notify"],
)
def test_probe2_system_notice_sources_are_excluded(engine: Engine, source: str):
    """PROBE 2 — the NOTICE sources the fix targets MUST be excluded: the
    pending notice task is NOT actionable work, so the child reports to its
    parent and completes."""
    service = _build_child_reports_service(engine)
    parent_id, child_id, _wid, _mid = _seed_the_shape(
        engine, source=source, message_status=MessageStatus.COMPLETED.value
    )

    counted = _count_non_root(service, engine, child_id)
    assert counted == 0, (
        f"PROBE 2 ({source}): the system NOTICE task must NOT be counted as "
        f"actionable pending work; got pending_tasks={counted}"
    )

    result = service._process_child_completion_db_sync(
        instance_id=child_id,
        completed_message_id="msg-unrelated",
        last_content="assistant text",
    )
    assert result.outcome == "regular_child_completed", (
        f"PROBE 2 ({source}): the child must report to its parent; got "
        f"{result.outcome!r}"
    )
    assert result.parent_id == parent_id
    assert _instance_status(engine, child_id) == InstanceStatus.COMPLETED.value


# ── PROBE 3 — the RDRS re-evaluation lane ────────────────────────────────


def test_probe3_rdrs_idle_undispatchable_lane_over_the_api_shape(engine: Engine):
    """PROBE 3 — the RDRS ``idle_undispatchable`` lane's candidate scan over
    the SAME 'api' shape.

    The lane's predicate MIRRORS the D8 sibling module's narrowed conjunct
    (source discriminator applied), so at the fix tip the CLASS-D 'api'
    shape is NOT a candidate of the lane.  That non-selection is pinned here
    as the post-fix contract.
    """
    from daemon.repositories.message_queue.repository import (
        SQLModelMessageQueueRepository,
    )
    from daemon.repositories.report_injection.repository import (
        ReportInjectionRepository,
    )
    from daemon.services.report_delivery_recovery import (
        ReportDeliveryRecoveryService,
    )

    class _ManagerDouble:
        def __init__(self, eng):
            self.engine = eng
            self._checkpointer = None
            self.calls: list[tuple[str, str]] = []

        async def _process_child_completion_and_notify_parent(
            self, instance_id: str, completed_message_id: str
        ) -> None:
            self.calls.append((instance_id, completed_message_id))

    manager = _ManagerDouble(engine)
    service = ReportDeliveryRecoveryService(
        task_repo=None,
        report_injection_repo=ReportInjectionRepository(engine=engine),
        queue_repo=SQLModelMessageQueueRepository(engine=engine),
        instance_repo=None,
        manager_ref=manager,
        interval_seconds=300,
        age_bound_minutes=10,
        batch_cap=100,
        recovery_retry_minutes=1,
        enabled=True,
        lane_deferred=False,
        lane_no_row_backstop=False,
        lane_pending_age=False,
        lane_recovery_retry=False,
        lane_orphan=False,
        lane_stuck_wake=False,
        lane_mission_reconciliation=False,
        lane_wc_orphan_detector=False,
        lane_idle_undispatchable=True,
    )

    parent_id, child_id, _wid, _mid = _seed_the_shape(
        engine, source="api", message_status=MessageStatus.READY.value
    )

    candidates = service._find_idle_undispatchable_candidates(
        engine, DEFAULT_MIN_PENDING_AGE_SECONDS
    )
    print(
        f"PROBE 3 OBSERVED: the RDRS idle_undispatchable lane over the "
        f"source='api' shape returned {candidates!r} "
        f"(child={child_id!r}, parent={parent_id!r})"
    )
    # POST-FIX CONTRACT — the narrowed conjunct excludes only the NOTICE
    # sources, so the CLASS-D 'api' shape is NOT a candidate of the RDRS
    # lane.
    assert (child_id, parent_id) not in candidates, (
        "PROBE 3: OBSERVED-AT-TIP CHANGED — the RDRS idle_undispatchable lane "
        f"returned {candidates!r} for the source='api' shape; at the fix tip "
        "the CLASS-D child must NOT be selected (the lane mirrors the "
        "narrowed conjunct)."
    )
PYEOF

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
echo "--- LEG 1: the reviewer's finding 1, executed (PROBE 1/2/3) ---"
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
    -s \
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

echo
echo "SUMMARY: ${SUMMARY}"
echo "Pack inner runtime: $((END - START))s"

if [ "${PYTEST_EXIT}" -ne 0 ] || [ -n "${FAILED}" ] || [ -n "${ERRORS}" ]; then
  echo
  echo "RESULT: FAIL (pytest reported ${FAILED:-0} failure(s), ${ERRORS:-0} error(s))"
  echo "NOTE: at the fix tip PROBE 1 is EXPECTED to be GREEN (the narrowed"
  echo "      conjunct keeps the CLASS-D 'api' delivery counted). A RED here"
  echo "      indicates the narrowing regressed."

  exit 1
fi

echo "RESULT: PASS"
exit 0
