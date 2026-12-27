"""SQLModel-based JobQueue Repository implementation."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple

from sqlalchemy import and_, delete as sql_delete, func, or_, select as sql_select, text
from sqlalchemy import bindparam, exists, literal, not_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlmodel import Session as SQLModelSession, select, col, update as sqlmodel_update

from .models import ACTIVE_ADMISSION_STATES, AdmissionState, JobItem, JobLock, JobQueue, QueueType
from daemon.constants import NON_TERMINAL_TASK_STATUSES
from ._idle_predicate_sql import (
    background_busy_binds,
    background_busy_statement,
    defer_busy_binds,
    defer_busy_statement,
    idle_job_witness_binds_all_queues,
    idle_job_witness_binds_background,
    idle_job_witness_statement_all_queues,
    idle_job_witness_statement_background,
    idle_task_witness_binds_all_queues,
    idle_task_witness_binds_background,
    idle_task_witness_statement_all_queues,
    idle_task_witness_statement_background,
    resolve_idle_activity_window_minutes,
)
from ._idle_predicate_sql import IDLE_ACTIVITY_WINDOW_LEGACY, IDLE_WITNESS_LIMIT

logger = logging.getLogger(__name__)


# ── Re-fix burst ledger literals (E1) ────────────────────────────────────
# The job type / evolution type the durable burst-cap count filters on.
# Mirrors ``daemon/services/skill_job_dispatcher.py``
# (``JOB_TYPE_EVOLUTION`` / ``EVOLUTION_TYPE_FIX``) — kept as literals
# here because a REPOSITORY must not import a SERVICE module (layering
# inversion); the drift between the two copies is pinned by
# ``tests/unit/test_skill_fix_burst_guard.py``.
_JOB_TYPE_EVOLUTION = "skill_evolution"
_EVOLUTION_TYPE_FIX = "FIX"


def build_fix_admission_count_statement(
    *,
    is_postgres: bool,
    skill_id: str,
    since_iso: str,
) -> Any:
    """Build the durable FIX-admission COUNT statement for ONE dialect.

    The statement is built by a MODULE-LEVEL function (not inline in
    the repository method) for exactly one reason: the PostgreSQL
    branch of the dialect split had ZERO coverage, because every test
    runs on SQLite — a mutation of the PG branch alone left the whole
    pin set green while PostgreSQL is the PRODUCTION dialect. With the
    builder extracted, a pin can compile the statement for BOTH
    dialects WITHOUT touching a database (``sqlalchemy.dialect``
    compilers are pure) and assert that the PostgreSQL branch really
    uses the ``->>`` operator while the SQLite branch really uses
    ``json_extract``.

    Dialect split (the house convention — mirrors
    ``daemon/repositories/task/repository.py:2410-2422``): ``metadata``
    is ``JSONBType`` — ``JSONB`` on PostgreSQL (the ``->>`` operator
    exists) and ``JSON``/TEXT on SQLite (where ``->>`` does NOT exist —
    ``json_extract`` is the SQLite spelling).

    Args:
        is_postgres: Which dialect's branch to build.
        skill_id: The skill identity (the metadata ``skill_id``).
        since_iso: Inclusive lower bound on ``created_at`` (ISO-8601
            string — the column is a text ISO timestamp).

    Returns:
        A ``SELECT count(*)`` statement over ``job_queue_items``.
    """
    if is_postgres:
        skill_expr = JobItem.job_metadata["skill_id"].as_string()
        evolution_expr = (
            JobItem.job_metadata["evolution_type"].as_string()
        )
    else:
        skill_expr = func.json_extract(
            JobItem.job_metadata, "$.skill_id"
        )
        evolution_expr = func.json_extract(
            JobItem.job_metadata, "$.evolution_type"
        )
    return (
        select(func.count())
        .select_from(JobItem)
        .where(JobItem.job_type == _JOB_TYPE_EVOLUTION)
        .where(skill_expr == skill_id)
        .where(evolution_expr == _EVOLUTION_TYPE_FIX)
        .where(JobItem.created_at >= since_iso)
        .where(JobItem.deleted_at.is_(None))
    )


# ── Legacy status → AdmissionState read-path translation ───────────────────
# Phase 7b: the ``JobStatus`` enum was removed. This map translates
# legacy status filter values (still accepted by ``list()`` /
# ``list_by_queue()`` for backward compatibility with callers that pass
# the old 7-value vocabulary) into the 4-value ``AdmissionState``
# vocabulary that replaced it. Multiple legacy values collapse onto
# fewer admission states (e.g. completed/failed/cancelled → done).
_LEGACY_TO_ADMISSION: dict[str, str] = {
    "pending": AdmissionState.QUEUED.value,
    "processing": AdmissionState.ACTIVE.value,
    "paused": AdmissionState.ACTIVE.value,
    "completed": AdmissionState.DONE.value,
    "failed": AdmissionState.DONE.value,
    "cancelled": AdmissionState.DONE.value,
    "dead_letter": AdmissionState.DEAD.value,
    # Gap A (tester-live round, 2026-09-11): ``settled`` is the M3
    # mirror-receipt terminal — as a FILTER token it must pin the
    # admission IN-clause to ``done`` exactly like the rest of the
    # done cluster. Without this entry ``_statuses_to_admission``
    # dropped the token, a ``settled`` solo filter skipped the
    # admission IN-clause entirely, and the per-kind branch's
    # ``terminal_reason IS NULL`` hedge matched DEAD rows (dead rows
    # carry no ``terminal_reason`` discriminator) — dead-letter
    # receipts leaked into ``?status=settled`` (3 vs 2 live).
    "settled": AdmissionState.DONE.value,
    # M3 (2026-10-03, report-delivery-bug-family) —
    # ``orphaned_no_task`` is the FP3 system-level orphan stamp
    # written by ``reconcile_turn_mirror`` when the driving Task
    # row is GONE and the mission is no longer live (occurrence
    # #5, job ``fb0cf25c``). As a FILTER token it must pin the
    # admission IN-clause to ``done`` so prod rows carrying
    # ``terminal_reason='orphaned_no_task'`` (an ``admission_state=
    # 'done'`` row) surface under ``?status=orphaned_no_task``;
    # without this entry the filter would drop the token at the
    # ``_statuses_to_admission`` gate and the per-kind branch
    # would never run.
    "orphaned_no_task": AdmissionState.DONE.value,
}


# Phase 5: JobItem mirror columns dropped from the SQLModel in Phase B.
# ``atomic_transition`` strips these from ``**extra_updates`` before
# building the UPDATE ``set_values`` so callers (complete_job,
# fail_job, terminate_job) can keep passing their kwargs without
# raising. NOTE: ``failed_at`` is intentionally NOT a member — it
# was re-added to the model in Phase 5 Batch 2 to preserve the live
# retry marker for JobRetryEngine; its removal is deferred to a
# future batch that migrates the retry engine off it.
_REMOVED_JOB_COLUMNS: frozenset[str] = frozenset({
    "status",
    "started_at",
    "completed_at",
    "result_summary",
    "error_message",
    "cancelled_at",
})

# Soft-delete semantics: a soft-deleted JobItem (``deleted_at`` set)
# is OUTSIDE all reconciliation BY DESIGN — every reconcile query
# filters ``deleted_at IS NULL`` deliberately. Its ``admission_state``
# is frozen at deletion time (a deletion-time snapshot, not a
# liveness claim), so tombstoned rows never match a reconcile
# predicate regardless of what the stored value says.


# ── Fix B legacy zombie reap — cutover bound ─────────────────────────────
#
# The 3 pre-Fix-B legacy zombie ACTIVE message JobItems
# (08-01 × 1; 08-14 × 2) — instances dead/gone, no driving Task
# — must be retired by a one-time reconciliation method
# (``reap_legacy_mirror_zombies`` below). The cutover bound
# separates "legacy" rows (anything created BEFORE this timestamp,
# which the reconcile cycle reaps) from "forward" rows (anything
# created AFTER — the inline T0 writer
# ``finalize_mirror_job_at_completion`` owns these; the reap MUST
# NOT match them).
#
# Bound choice: ``2026-09-02T00:00:00+00:00`` — midnight UTC of the
# day the leader decided to land the reap (post the Fix B ship
# moment). The 3 zombies are dated 08-01 and 08-14; both are
# well-before the bound. Any forward message mirror JobItem
# created post-Fix-B has ``created_at >= now()`` which is past
# the bound, so the reap is self-extinguishing on the first
# complete cycle (a no-op the moment the 3 rows are gone).
#
# The bound is a CONSTANT, not a config knob: per the leader's
# design note, this is a one-time reconciliation, not a load-bearing
# correctness sweep. Pinning it in code prevents a config flip from
# silently widening the predicate to current rows.
LEGACY_MIRROR_ZOMBIE_CUTOVER_ISO: str = "2026-09-02T00:00:00+00:00"


# Snapshot shape returned by ``reap_legacy_mirror_zombies``.
#
# The reconciler invokes the reap from a maintenance cadence
# (300s loop); the result needs to outlive the SQLModel session
# without triggering ``DetachedInstanceError``. A plain
# ``NamedTuple`` gives callers stable attribute access (``r.job_id``,
# ``r.instance_id``, ``r.admission_state``, ``r.terminal_reason``)
# without depending on the underlying ORM instance.
class _ReapedTerminalMessageMirror(NamedTuple):
    job_id: str
    instance_id: str | None
    admission_state: str
    terminal_reason: str | None


class _ReapedLegacyZombie(NamedTuple):
    job_id: str
    instance_id: str | None
    admission_state: str
    terminal_reason: str | None


def _statuses_to_admission(statuses: list[str | None]) -> list[str]:
    """Translate legacy status filter values to ``admission_state`` values.

    Multiple legacy values collapse onto fewer AdmissionState values
    (e.g. completed/failed/cancelled → done). The result is de-duplicated.

    Args:
        statuses: List of legacy status strings (may contain None).

    Returns:
        De-duplicated list of ``AdmissionState`` value strings.
    """
    result: list[str] = []
    seen: set[str] = set()
    for s in statuses:
        if s is None:
            continue
        mapped = _LEGACY_TO_ADMISSION.get(s)
        if mapped and mapped not in seen:
            seen.add(mapped)
            result.append(mapped)
    return result


def _is_postgres(session: SQLModelSession) -> bool:
    """Return True when the session's bound engine is PostgreSQL."""
    return (
        session.bind is not None
        and session.bind.dialect.name == "postgresql"
    )


def _terminal_reason_variants(canonical_token: str) -> tuple[str, ...]:
    """Map-derived terminal_reason IN-list for a canonical status token.

    Delegates to
    :func:`daemon.services.work_status.terminal_reason_variants_for` —
    the reverse index derived from ``_STATUS_CANONICAL_MAP`` (single
    source of truth). Defect provenance (2026-09-10,
    ``fix/jobs-status-combo-filter``): the per-kind ``cancelled``
    branch was strict ``terminal_reason == 'cancelled'`` while the
    read layer (:func:`daemon.services.work_status._derive_legacy_status`)
    canonicalized ``aborted`` / ``orphan_retired`` /
    ``watchover_terminated`` onto ``cancelled`` — rows carrying those
    discriminators silently dropped out of ``?status=cancelled`` (and
    the panel's combo). The hand-copied strict value at the SQL site
    was the drift mechanism; consulting the map-derived reverse index
    here means any future alias added to the canonical map flows
    through to BOTH layers automatically.

    Lazy import (function-level, not module-level) because
    ``daemon.repositories.job_queue.__init__`` imports this module
    first and ``daemon.services.__init__`` pulls heavyweight service
    modules — a top-level import here would drag the whole services
    package into every ``import daemon.repositories.job_queue`` and
    risks a partial-initialization cycle. After the first call the
    import is cached (sys.modules hit) — the per-query cost is a
    dict lookup.
    """
    from daemon.services.work_status import terminal_reason_variants_for

    return terminal_reason_variants_for(canonical_token)


def _non_terminal_task_status_binds(prefix: str) -> dict[str, str]:
    """The SSOT non-terminal task-status IN-binds under ``prefix``.

    Shared by the pattern-(h) candidate query's instance-inflight
    NOT EXISTS probe and ``force_finalize_orphan``'s A2 in-txn
    recheck (W2 fold; deduplicated tidier fold 2026-10-31). The
    SSOT is ``daemon.constants.NON_TERMINAL_TASK_STATUSES``; the
    binds are FIXED-ARITY, so a drifted SSOT must raise LOUD — a
    silently truncated live-status set would be fail-OPEN. Bind
    names carry the truthful spellings.
    """
    nt = sorted(NON_TERMINAL_TASK_STATUSES)
    if len(nt) != 4 or set(nt) != {
        "pending",
        "running",
        "paused",
        "processing",
    }:
        raise RuntimeError(
            "NON_TERMINAL_TASK_STATUSES cardinality drifted "
            f"({len(nt)} statuses: {nt}) — the fixed arity-4 "
            "IN-binds would silently truncate the live-task set "
            "(fail-open); extend the candidate SQL's NOT EXISTS "
            "binds, the A2 recheck binds, and the cardinality pin "
            "TOGETHER"
        )
    return {
        f"{prefix}_pending": "pending",
        f"{prefix}_running": "running",
        f"{prefix}_paused": "paused",
        f"{prefix}_processing": "processing",
    }


#: The shared IN-list fragment for the two probe sites (format with
#: the site's bind prefix — ``nt`` for the candidate query, ``s``
#: for the A2 recheck).
_NON_TERMINAL_IN_SQL_TEMPLATE = (
    "(:{p}_pending, :{p}_running, :{p}_paused, :{p}_processing)"
)


class ZombieActiveCandidate(NamedTuple):
    """One pattern-(h) zombie-ACTIVE candidate row (wi-78967dba).

    ``terminal_stamp`` is the age key — ``MAX(completed_at)`` over
    the instance's Task rows (the monotone terminal-stamp clock;
    falls back to the backing Task's own stamp only for NULL-instance
    rows where no instance-scoped MAX exists). ``task_status`` is the
    backing Task's ORGANIC terminal verdict — the provenance-token
    source (``zombie_active_<task_status>``).
    """

    job_id: str
    instance_id: str | None
    task_id: int
    task_status: str
    terminal_stamp: datetime | None


# ── Recency helpers for the idle gates (fix/idle-gate-recency, 2026-11-24) ──


def _parse_witness_timestamp(value: Any) -> datetime | None:
    """Parse a witness timestamp into an aware UTC datetime.

    Accepts:

    * a ``datetime`` (the PG ``timestamp`` column comes back typed);
    * an ISO-8601 string with an offset (``2026-11-23T23:41:03.281284+00:00``
      — the shape ``job_queue_items.created_at`` carries);
    * a naive ISO-8601 string (the SQLite ``DATETIME`` storage format,
      ``2026-11-23 23:51:50.527540``) — treated as UTC.

    Returns ``None`` when the value cannot be parsed — the caller then
    fails CLOSED (the witness counts, the gate holds).
    """
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(
            tzinfo=timezone.utc
        )
    if not isinstance(value, str):
        return None
    text_value = value.strip()
    if not text_value:
        return None
    if text_value.endswith("Z"):
        text_value = text_value[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text_value)
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
            try:
                parsed = datetime.strptime(text_value, fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            return None
    return parsed if parsed.tzinfo is not None else parsed.replace(
        tzinfo=timezone.utc
    )


def _witness_set_is_busy(
    job_rows: list[Any],
    task_rows: list[Any],
    window_minutes: int,
) -> bool:
    """Return True iff the witness set holds the gate.

    ``window_minutes == 0`` means "no recency bound" — every witness counts
    (the pre-2026-11-24 unbounded semantics, reachable through the
    kill-switch).

    Otherwise a witness counts only when its creation timestamp is within
    the window. Fail-CLOSED: an unparseable / absent timestamp counts as a
    witness (the gate holds), and a witness set larger than
    :data:`IDLE_WITNESS_LIMIT` counts as busy (it cannot be proven idle).
    """
    if window_minutes == IDLE_ACTIVITY_WINDOW_LEGACY:
        return bool(job_rows) or bool(task_rows)
    if len(job_rows) > IDLE_WITNESS_LIMIT or len(task_rows) > IDLE_WITNESS_LIMIT:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
    for row in list(job_rows) + list(task_rows):
        try:
            created_at = row._mapping["created_at"]
        except (AttributeError, KeyError, TypeError):
            # A witness whose anchor cannot be read at all → fail CLOSED.
            return True
        stamp = _parse_witness_timestamp(created_at)
        if stamp is None:
            # Unparseable / absent anchor → fail CLOSED (BUSY).
            return True
        if stamp >= cutoff:
            return True
    return False


def _count_recent_work_items(
    job_rows: list[Any],
    task_rows: list[Any],
    window_minutes: int,
    *,
    window_minutes_given: bool = False,
) -> int | None:
    """Count the DISTINCT RECENT work items across the two witness sides.

    THE HOUSE RECENCY FILTER, APPLIED IN PYTHON: a witness counts only
    when its own creation timestamp is within the window
    (``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``, default 30; ``0``
    disables the bound and restores the pre-2026-11-24 unbounded
    semantics). An UNPARSEABLE or ABSENT anchor FAILS CLOSED — the
    count cannot be determined (``None``), because a string comparison
    in SQL could not tell "old" from "unparseable".

    THE DE-DUPLICATION: the two sides are unioned into a SET of
    work-item ids (the job row's ``job_id`` and the task row's
    ``work_id`` are the SAME value for the same work item), so a
    running unit counts ONCE — never twice.

    THE CAP FAILS CLOSED: an enumeration larger than
    :data:`IDLE_WITNESS_LIMIT` cannot be proven small ⇒ ``None``.

    Returns:
        The count, or ``None`` when it cannot be determined.
    """
    if (
        len(job_rows) > IDLE_WITNESS_LIMIT
        or len(task_rows) > IDLE_WITNESS_LIMIT
    ):
        # Overflow: the population cannot be proven small ⇒ HOLD.
        return None
    if window_minutes == IDLE_ACTIVITY_WINDOW_LEGACY:
        cutoff = None
    else:
        cutoff = datetime.now(timezone.utc) - timedelta(
            minutes=window_minutes
        )
    work_items: set[str] = set()
    for rows, key in ((job_rows, "job_id"), (task_rows, "work_id")):
        for row in rows:
            try:
                created_at = row._mapping["created_at"]
                work_id = row._mapping[key]
            except (AttributeError, KeyError, TypeError):
                # A witness whose anchor cannot be read at all ⇒ the
                # count is undeterminable ⇒ HOLD.
                return None
            if cutoff is not None:
                stamp = _parse_witness_timestamp(created_at)
                if stamp is None:
                    # Unparseable / absent anchor ⇒ fail CLOSED.
                    return None
                if stamp < cutoff:
                    continue
            work_items.add(str(work_id))
    return len(work_items)


def count_recent_non_background_work_items(
    engine: Engine,
    *,
    window_minutes: int | None = None,
) -> int | None:
    """Count the DISTINCT RECENT non-background WORK ITEMS (shared).

    THE ONE implementation behind BOTH repositories'
    ``count_non_background_witnesses()`` — so the queue gates and the
    claim gate can never read a DIFFERENT population because they
    happened to hold a different repository object.

    See :meth:`JobRepository.count_non_background_witnesses` for the
    full contract (the population, the recency rule, the de-duplication
    and the fail-closed cap).

    Returns:
        The count, or ``None`` when it cannot be determined.
    """
    window = (
        resolve_idle_activity_window_minutes()
        if window_minutes is None
        else int(window_minutes)
    )
    try:
        with engine.begin() as conn:
            job_rows = conn.execute(
                idle_job_witness_statement_background(),
                idle_job_witness_binds_background(),
            ).fetchall()
            task_rows = conn.execute(
                idle_task_witness_statement_background(),
                idle_task_witness_binds_background(),
            ).fetchall()
    except Exception as e:
        logger.warning(
            "count_recent_non_background_work_items failed: %s — the count "
            "is UNDETERMINABLE (the caller must HOLD)",
            e,
        )
        return None
    return _count_recent_work_items(job_rows, task_rows, window)


class JobRepository:
    """SQLModel-based Job Queue repository for CRUD operations.
    
    Provides persistence for job queue items with support for
    project-based job serialization.
    """
    
    def __init__(self, engine: Engine):
        """Initialize repository with a database engine."""
        self.engine = engine

    # --------------------------------------------------------
    # INTERNAL HELPERS
    # --------------------------------------------------------

    def _get_dialect_insert(self, session: SQLModelSession):
        """Return the dialect-appropriate insert callable for upsert ops.

        Generic ``sqlalchemy.insert()`` lacks ``on_conflict_do_nothing()`` —
        that method is dialect-specific. This helper returns the right
        insert callable so callers can chain ``on_conflict_do_nothing`` /
        ``on_conflict_do_update`` for both SQLite and PostgreSQL.

        Args:
            session: SQLAlchemy/SQLModel Session whose bound engine
                determines the dialect.

        Returns:
            Dialect-specific ``insert`` callable. Both ``sqlite`` and
            ``postgresql`` dialect inserts support ``on_conflict_do_nothing``.
        """
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            return pg_insert
        return sqlite_insert

    def _json_set_text_sql(self, column: str, key: str, param: str) -> str:
        """Return a dialect-aware SQL fragment that sets ``key`` on a
        JSON/JSONB ``column`` to a bound-parameter text value.

        The two supported backends use different syntax for in-place
        JSON mutation:

        * PostgreSQL: ``COALESCE(column, '{}'::jsonb) || jsonb_build_object(
          'key', :param)`` — the ``||`` operator is atomic and overwrites
          an existing key. The ``COALESCE`` is REQUIRED, not cosmetic:
          on PostgreSQL ``NULL::jsonb || <anything>`` evaluates to NULL,
          so without it a NULL column would make the whole assignment
          NULL and the stamp would be silently lost (the SQLite branch
          has always had the equivalent guard via ``json_set``'s
          ``COALESCE``).
        * SQLite: ``json_set(COALESCE(column, '{}'), '$.key', :param)`` —
          ``COALESCE`` keeps the call safe when the column is NULL,
          and ``json_set`` overwrites an existing key.

        The two branches are pinned to the SAME observable behaviour for
        a NULL column: the key lands and the column is a JSON object
        afterwards (see ``tests/postgres/test_skill_revival_pg_dialect.py``).

        The ``key`` is interpolated as a static constant and ``param``
        is interpolated as a bound-parameter reference. Callers MUST
        pass a static string for ``key`` (this method is not user-input-safe
        by design) and bind the actual value to ``:param`` themselves.

        Args:
            column: Bare column reference (e.g. ``"metadata"``).
            key: Static JSON key to set.
            param: Bound-parameter name (e.g. ``"message_id"``).

        Returns:
            SQL fragment suitable for direct interpolation into a
            ``text()`` statement.
        """
        if self.engine.dialect.name == "postgresql":
            # ``jsonb_build_object`` accepts ``anyelement``, so an
            # untyped bound param raises ``IndeterminateDatatype``; the
            # explicit ``CAST`` anchors it. The ``COALESCE`` guards the
            # NULL column: on PG ``NULL::jsonb || …`` yields NULL (the
            # stamp would be silently lost), so mirror the SQLite
            # branch's ``COALESCE`` contract.
            return (
                f"COALESCE({column}, '{{}}'::jsonb) || "
                f"jsonb_build_object('{key}', "
                f"CAST(:{param} AS text))"
            )
        # SQLite: ``{{}}`` escapes to the literal ``{}`` default JSON
        # object in the f-string output.
        return f"json_set(COALESCE({column}, '{{}}'), '$.{key}', :{param})"

    # --------------------------------------------------------
    # CREATE
    # --------------------------------------------------------

    def create(
        self,
        agent_id: str,
        agent_dir: str,
        message: str,
        source: str = "api",
        project_id: str | None = None,
        priority: int = 5,
        job_metadata: dict[str, Any | None] = None,
        queue_id: str | None = None,
        idempotency_key: str | None = None,
        job_type: str = "task",
        instance_id: str | None = None,
        job_id: str | None = None,
        max_retries: int | None = None,
        agent_tag: str | None = None,
    ) -> JobItem:
        """Create a new job queue item.

        Args:
            agent_id: Agent ID (e.g., 'developer').
            agent_dir: Path to the agent directory.
            message: Job message/content.
            source: Source of the job ("api", "telegram", "scheduler", "webhook").
            project_id: Optional project ID for job serialization.
            priority: Job priority (1-10, default 5).
            job_metadata: Optional metadata dictionary.
            queue_id: Optional queue ID for job routing.
            idempotency_key: Optional idempotency key for deduplication.
            job_type: Job type ("task" or "message", default "task").
            instance_id: Optional pre-set instance ID (for MESSAGE jobs).
            job_id: Optional caller-supplied UUID4 string for the
                JobItem primary key. When provided, this value is used
                verbatim instead of the model's ``default_factory``.
                Required by the POC ``enqueue_message_job`` path to
                satisfy the linkage contract
                (``JobItem.job_id == Task.work_id``): the caller mints
                one shared UUID and passes it to both
                ``_prepare_enqueued_message(work_id=...)`` and to this
                method so the two rows share a single handle. When
                ``None`` (the default — every existing caller), the
                model's ``default_factory=lambda: str(uuid.uuid4())``
                mints a fresh UUID, preserving prior behaviour. New
                code that needs a stable cross-system handle should
                always pass an explicit value rather than relying on
                the implicit default.
            max_retries: Maximum retry attempts for this JobItem. ``None``
                (default) defers to the queue-level / config fallback chain
                (``JobRetryEngine.get_max_retries``). The
                ``enqueue_message_job`` POC path passes ``0`` so message-
                type JobItems are not picked up by the retry sweeper
                (they are finalized via the observer instead).

        Returns:
            Created JobItem object.
        """
        with SQLModelSession(self.engine) as db_session:
            job = JobItem(
                # W2 fix: pass ``job_id`` through verbatim — when the
                # caller supplies ``None``, the model's
                # ``default_factory=lambda: str(uuid.uuid4())``
                # mints a fresh UUID4 (preserving the pre-linkage
                # behaviour). The previous ``job_id if job_id is not
                # None else str(uuid.uuid4())`` shadowed the
                # ``default_factory`` and pre-minted a UUID even when
                # a caller-supplied value was supplied downstream,
                # creating two competing UUID sources for the
                # linkage contract (``JobItem.job_id == Task.work_id``).
                job_id=job_id,
                agent_id=agent_id,
                agent_dir=agent_dir,
                message=message,
                source=source,
                project_id=project_id,
                priority=priority,
                # Phase 4 cleanup (admission_state is the sole authority):
                # admission_state is set directly to QUEUED. The legacy
                # ``status`` column was dropped from the JobItem model
                # in Phase 5; no ``status=`` kwarg can be passed.
                admission_state=AdmissionState.QUEUED.value,
                job_metadata=job_metadata or {},
                queue_id=queue_id,
                idempotency_key=idempotency_key,
                job_type=job_type,
                instance_id=instance_id,
                max_retries=max_retries,
                agent_tag=agent_tag,
            )

            db_session.add(job)
            db_session.commit()
            db_session.refresh(job)

            return job

    def create_or_get_by_idempotency_key(
        self,
        *,
        agent_id: str,
        agent_dir: str,
        message: str,
        source: str = "api",
        project_id: str | None = None,
        priority: int = 5,
        job_metadata: dict[str, Any | None] = None,
        queue_id: str | None = None,
        idempotency_key: str,
        job_type: str = "task",
        instance_id: str | None = None,
        job_id: str | None = None,
        agent_tag: str | None = None,
    ) -> tuple[JobItem | None, bool]:
        """Atomically insert a job or return the existing one with the same key.

        Uses ``INSERT ... ON CONFLICT DO NOTHING`` (PostgreSQL) / the SQLite
        equivalent, keyed on the partial unique index ``idx_job_idempotency``
        (``WHERE idempotency_key IS NOT NULL``), to atomically claim the
        idempotency key. This closes the TOCTOU race in the previous
        read-then-insert ``enqueue`` pattern (M6): two concurrent enqueues
        with the same key would both pass ``find_by_idempotency_key`` and
        the loser's INSERT would raise an unhandled ``IntegrityError``.

        Args:
            agent_id: Agent ID.
            agent_dir: Path to the agent directory.
            message: Job message.
            source: Job source ("api", "telegram", ...).
            project_id: Optional project ID.
            priority: Job priority (1-10).
            job_metadata: Optional metadata dict.
            queue_id: Optional queue ID for routing.
            idempotency_key: Required idempotency key. Must be non-null.
            job_type: Job type ("task" or "message").
            instance_id: Optional pre-set instance ID (for MESSAGE jobs).
            job_id: Optional explicit JobItem UUID. When supplied, the
                     newly inserted row uses this exact ID. If an existing
                     idempotent row wins, its existing ID is returned.

        Returns:
            Tuple ``(job, created)`` where ``job`` is the JobItem that now
            holds the key (either the row we just inserted or the
            pre-existing winner) and ``created`` is ``True`` if a new row
            was inserted by THIS call, ``False`` if an existing row was
            returned (i.e. another writer beat us to it).

        Raises:
            ValueError: If ``idempotency_key`` is None or empty (the
                partial unique index only matches non-null keys, so
                calling this with no key is a programming error).
        """
        if not idempotency_key:
            raise ValueError(
                "create_or_get_by_idempotency_key requires a non-empty "
                "idempotency_key"
            )

        with SQLModelSession(self.engine) as db_session:
            insert_fn = self._get_dialect_insert(db_session)
            now = datetime.now(timezone.utc).isoformat()
            new_job_id = job_id or str(uuid.uuid4())

            # Build the values dict. The Core ``Table`` uses the DB
            # column name ``metadata`` for the JSON column, while the
            # SQLModel Python attribute is ``job_metadata``. We must
            # use the DB column name when calling ``Table.insert().values()``
            # (SQLAlchemy would raise ``Unconsumed column names`` otherwise).
            values = {
                "job_id": new_job_id,
                "agent_id": agent_id,
                "agent_dir": agent_dir,
                "message": message,
                "source": source,
                "project_id": project_id,
                "priority": priority,
                # Phase 4 cleanup: admission_state is the sole
                # authority. Set explicitly to QUEUED so the raw
                # INSERT values mirror the ORM create() above.
                # ``status`` was dropped from the JobItem model in
                # Phase 5 and must NOT appear here.
                "admission_state": AdmissionState.QUEUED.value,
                "metadata": job_metadata or {},  # DB column name, not job_metadata
                "queue_id": queue_id,
                "idempotency_key": idempotency_key,
                "job_type": job_type,
                "instance_id": instance_id,
                "created_at": now,
                "agent_tag": agent_tag,
            }

            # ON CONFLICT keyed on the partial unique index
            # ``idx_job_idempotency`` (WHERE idempotency_key IS NOT
            # NULL AND deleted_at IS NULL). We MUST pass
            # ``index_where`` matching the partial index predicate so
            # PostgreSQL can infer the right index for conflict
            # detection (required for partial-index inference). The
            # ``deleted_at IS NULL`` clause mirrors
            # ``find_by_idempotency_key``'s filter and allows the
            # soft-delete → recreate pattern: a caller soft-deletes a
            # job and then submits a fresh enqueue with the same key —
            # the old row is excluded from the index, so the new
            # INSERT wins. We pass ``JobItem.__table__`` (the
            # SQLAlchemy ``Table``) rather than the ORM class so
            # ``insert(...).values(...)`` is a pure Core insert —
            # mixing ORM classes into Core ``insert()`` tries to
            # invoke ORM bulk-persistence paths that fail on SQLModel
            # ``Table`` objects.
            job_table = JobItem.__table__
            stmt = (
                insert_fn(job_table)
                .values(**values)
                .on_conflict_do_nothing(
                    index_elements=["idempotency_key"],
                    index_where=text(
                        "idempotency_key IS NOT NULL AND deleted_at IS NULL"
                    ),
                )
            )

            result = db_session.execute(stmt)
            inserted = result.rowcount == 1
            db_session.commit()

            # Fetch the row holding the key — either the one we just
            # inserted or the pre-existing winner. The partial unique
            # index guarantees at most one row exists with a given key.
            job = db_session.exec(
                select(JobItem)
                .where(JobItem.idempotency_key == idempotency_key)
                .where(JobItem.deleted_at.is_(None))
            ).first()

            if inserted and job is None:
                # Extremely defensive — the INSERT reported rowcount=1
                # but the follow-up SELECT came back empty. Log and
                # surface to caller; the caller will treat this as a
                # duplicate (the row is provably there for the next
                # read).
                logger.warning(
                    "create_or_get_by_idempotency_key: INSERT succeeded "
                    "but follow-up SELECT returned no row for key=%r",
                    idempotency_key,
                )

            return job, inserted

    # --------------------------------------------------------
    # RE-FIX BURST LEDGER (E1 — durable windowed FIX cap)
    # --------------------------------------------------------

    def count_fix_admissions_since(
        self,
        skill_id: str,
        since_iso: str,
    ) -> int:
        """Count committed ``skill_evolution`` FIX admissions for ONE skill.

        The durable half of the re-fix burst guard (phase1-plan §9 E1;
        decisions.md DS-20). The RAM cooldown in
        ``SkillJobDispatcher`` drains on restart and a sliding window
        still permits a slow trickle; this count is read from COMMITTED
        job rows, so it survives a restart.

        ⚠ THE COUNT IS **NOT** KEYED ON ``idempotency_key`` — that shape
        is DEAD BY CONSTRUCTION: ``JobQueueService.enqueue`` gives a
        re-admission a unique synthetic key
        (``f"{idempotency_key}#{uuid.uuid4().hex[:8]}"``,
        ``daemon/services/job_queue_service.py:1596-1608``) under a
        partial UNIQUE index (``idx_job_idempotency``,
        ``daemon/repositories/job_queue/models.py:300-306``), so a
        job-keyed count matches AT MOST ONE row ever and the cap could
        NEVER trip (council finding F-9). The count is keyed on the
        SKILL IDENTITY read from the job metadata
        (``metadata->>'skill_id'``) — the census confirmed every
        evolution row carries ``skill_id``.

        Dialect split: ``metadata`` is ``JSONBType`` — ``JSONB`` on
        PostgreSQL (the ``->>`` operator exists) and ``JSON``/TEXT on
        SQLite (where ``->>`` does NOT exist — ``json_extract`` is the
        SQLite spelling).

        ⚠ The filter is UNINDEXED: there is no ``created_at`` index on
        ``job_queue_items`` and the JSON path has no index either. The
        scan is bounded by the window + ``job_type`` at the
        FIX-admission volume (116 lifetime evolution rows) and is
        pinned as such.

        Args:
            skill_id: The skill identity (the metadata ``skill_id``).
            since_iso: Inclusive lower bound on ``created_at`` (ISO-8601
                string — the column is a text ISO timestamp).

        Returns:
            The number of matching committed rows (``0`` when none).
        """
        with SQLModelSession(self.engine) as db_session:
            is_postgres = db_session.bind.dialect.name == "postgresql"
            stmt = build_fix_admission_count_statement(
                is_postgres=is_postgres,
                skill_id=skill_id,
                since_iso=since_iso,
            )
            return int(db_session.exec(stmt).one())

    # --------------------------------------------------------
    # READ
    # --------------------------------------------------------

    def get(self, job_id: str) -> JobItem | None:
        """Get a job by ID.
        
        Args:
            job_id: Unique job identifier.
            
        Returns:
            JobItem if found, None otherwise.
        """
        with SQLModelSession(self.engine) as db_session:
            job = db_session.get(JobItem, job_id)
            return job

    def get_by_instance(self, instance_id: str) -> JobItem | None:
        """Get the most recent non-deleted job for an instance ID.

        Args:
            instance_id: Instance identifier.

        Returns:
            Most recent non-deleted JobItem matching ``instance_id``, or ``None``
            if none exists. ``ORDER BY created_at DESC`` ensures determinism when
            multiple job rows exist for the same instance (e.g. a CANCELLED job
            left from a prior terminate plus a fresh PROCESSING job from a revive).
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.instance_id == instance_id)
                .where(JobItem.deleted_at.is_(None))
                .order_by(JobItem.created_at.desc(), JobItem.job_id)
            )
            job = db_session.exec(stmt).first()
            return job

    def get_active_by_instance(
        self, instance_id: str, job_id: str | None = None
    ) -> JobItem | None:
        """Get the active (QUEUED or ACTIVE) job for an instance.

        Filters on ``admission_state`` (not ``status``) so callers see jobs in
        any admission-active state regardless of status mirror value. Excludes
        terminal admission states (``COMPLETED``, ``FAILED``, ``CANCELLED``,
        ``DEAD_LETTER``) and soft-deleted rows. Used by callers that need to
        find the current live job — never a historical one.

        F13 (defer-seam bugfix Phase 3): when ``job_id`` is provided, resolve
        by exact ``JobItem.job_id`` rather than the freshest-by-``created_at``
        ordering. This prevents the observer from finalizing the WRONG
        sibling when two ACTIVE JobItems exist for the same instance (a
        legitimate state from manual DB ops, mock writes, or revive races
        where the freshly-created ACTIVE JobItem is the live one and the
        older JobItem is a leftover).

        When ``job_id`` is ``None`` (the legacy path), the freshest-by-
        ``created_at`` ordering is preserved for backward compatibility —
        callers that do not know the exact ID continue to get the most
        recently created ACTIVE JobItem.

        Args:
            instance_id: Instance identifier.
            job_id: Optional exact ``JobItem.job_id`` to resolve. When
                provided, the query filters on this exact ID (in addition
                to the active-state filters). When ``None``, falls back
                to the freshest-by-``created_at`` ordering.

        Returns:
            Active non-deleted JobItem matching ``instance_id`` (and, when
            ``job_id`` is provided, matching the exact ``job_id``). Returns
            ``None`` when no such row exists.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.instance_id == instance_id)
                .where(JobItem.deleted_at.is_(None))
                .where(JobItem.admission_state.in_(ACTIVE_ADMISSION_STATES))
            )
            if job_id is not None:
                # F13: resolve by exact ID — the queried JobItem is
                # the only candidate, so created_at ordering is
                # irrelevant. This avoids the wrong-sibling bug
                # where a freshest-by-created_at lookup would
                # shadow a freshly-created ACTIVE JobItem with an
                # older sibling.
                stmt = stmt.where(JobItem.job_id == job_id)
                return db_session.exec(stmt).first()
            # Legacy path: freshest-by-created_at ordering preserved.
            stmt = stmt.order_by(JobItem.created_at.desc(), JobItem.job_id)
            return db_session.exec(stmt).first()

    def find_active_message_job_for_instance(
        self,
        instance_id: str,
        *,
        exclude_job_id: str,
    ) -> JobItem | None:
        """Find an ACTIVE (``admission_state='active'`` ONLY) message-type
        JobItem driving ``instance_id``, excluding ``exclude_job_id``.

        claim-gate-sibling-deadlock belt (2026-10-04): the per-instance
        belt at ``JobQueueService.start_job`` calls this helper to
        determine whether a candidate message JobItem should be held
        back because another ACTIVE message JobItem already drives the
        same instance.

        FILTER SCOPE — ACTIVE-ONLY, NOT ``ACTIVE_ADMISSION_STATES``
        (council rework 2026-10-04, REQUIRED 1).

        Filtering on ``ACTIVE_ADMISSION_STATES = {queued, active}``
        reproduces the exact production deadlock at the ADMISSION
        layer: two rapid messages both land ``queued`` before the
        dispatch loop admits either; FIFO-head M1 sees M2 as a
        ``queued`` "in-flight" sibling, declines its own admission,
        and M2 is never attempted. Symmetric permanent wedge at
        admission — both messages starve. The docstring
        contract ("another ACTIVE message JobItem") was contradicted
        by the implementation.

        Tightening to ``admission_state == 'active'`` preserves
        the intended semantics:
          * FIFO-head admits (no ACTIVE sibling yet).
          * FIFO successor declines while predecessor ACTIVE.
          * Predecessor transitions to DONE → observer
            ``_trigger_next_job_by_id`` + poll re-admit the
            successor.
          * Self-exclusion via ``exclude_job_id`` is preserved
            so a candidate's own row never false-positives.

        Does NOT mirror :meth:`get_active_by_instance` (which
        uses ``ACTIVE_ADMISSION_STATES``) — that helper is for
        caller sites that need to know "is anything live for
        this instance" (different question, different intent).

        Args:
            instance_id: Target instance to check.
            exclude_job_id: The candidate's ``job_id`` — never
                returned even if it would otherwise match.

        Returns:
            The sibling ACTIVE message JobItem driving
            ``instance_id``, or ``None`` if no sibling is
            currently ACTIVE. The freshest sibling wins on ties
            (``created_at DESC``).
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.instance_id == instance_id)
                .where(JobItem.deleted_at.is_(None))
                # ACTIVE-ONLY — see FILTER SCOPE comment above.
                .where(JobItem.admission_state == AdmissionState.ACTIVE.value)
                .where(JobItem.job_type == "message")
                .where(JobItem.job_id != exclude_job_id)
                .order_by(JobItem.created_at.desc(), JobItem.job_id)
            )
            return db_session.exec(stmt).first()

    def find_by_idempotency_key(self, idempotency_key: str) -> JobItem | None:
        """Find a job by its idempotency key.
        
        Used for idempotent enqueue: before creating a new job, check if one
        already exists with the same key.
        
        Args:
            idempotency_key: The idempotency key to search for.
            
        Returns:
            JobItem if found, None otherwise.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = select(JobItem).where(JobItem.idempotency_key == idempotency_key).where(
                JobItem.deleted_at.is_(None)
            )
            job = db_session.exec(stmt).first()
            return job

    def count_active_jobs_by_project(self, project_id: str) -> int:
        """Count active jobs (QUEUED + ACTIVE admission_state) for a project
        across all queues, excluding soft-deleted jobs.

        Phase 3: queries admission_state instead of status. The defer
        idle-gate uses this count to decide "is there pending work?" so
        both 'queued' and 'active' must be included — a project with
        only 'queued' jobs (no 'active' yet) must still block defer
        queues (C2 fix for FIFO priority).

        Args:
            project_id: Project identifier.

        Returns:
            Count of active jobs for the project.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(func.count())
                .select_from(JobItem)
                .where(JobItem.project_id == project_id)
                .where(JobItem.admission_state.in_(ACTIVE_ADMISSION_STATES))
                .where(JobItem.deleted_at.is_(None))
            )
            return db_session.exec(stmt).one()

    def count_active_jobs_in_non_defer_queues(self, project_id: str) -> int:
        """Count active jobs (QUEUED + ACTIVE admission_state) for a project in
        non-defer queues only.

        Used for defer queue idle check to avoid deadlock when multiple defer queues
        exist. This JOINs with job_queues table to exclude defer queue types.

        Phase 3: queries admission_state instead of status. Must include BOTH
        'queued' AND 'active' (C2 fix) — the defer idle-gate in
        ``job_processor.py`` uses this to decide whether non-defer queues are
        idle; a project with only 'queued' work must still block defer queues
        to preserve FIFO priority.

        Args:
            project_id: Project identifier.

        Returns:
            Count of active jobs in non-defer queues for the project.
        """
        with SQLModelSession(self.engine) as db_session:
            # Import JobQueue model here to avoid circular imports
            from .models import JobQueue

            stmt = (
                select(func.count())
                .select_from(JobItem)
                .join(JobQueue, JobItem.queue_id == JobQueue.queue_id)
                .where(JobItem.project_id == project_id)
                .where(JobItem.admission_state.in_(ACTIVE_ADMISSION_STATES))
                .where(JobItem.deleted_at.is_(None))
                .where(JobQueue.queue_type != QueueType.DEFER.value)
            )
            return db_session.exec(stmt).one()

    def has_active_non_deferred_work(
        self,
        project_id: str | None = None,
        requester_instance_id: str | None = None,
    ) -> bool:
        """Return True iff there is active non-defer work that should hold a
        defer queue back.

        Phase 2 (defer-queue idle gate, 2026-07-23). The shared
        ``TaskRepository.has_active_non_deferred_work`` predicate is
        task-granular — it sees the project as "idle" during the
        inter-turn ``waiting_children`` window when no task row exists.
        This job-granular variant is BUSY iff any non-deleted JobItem
        on a non-defer queue satisfies: (a) the legacy clause —
        ``admission_state = 'active'`` AND its linked instance is
        either missing or non-terminal — or (b) the post-Fix-B clause —
        ``job_type='message' AND admission_state='done'`` with a
        non-terminal instance (the settled-mirror window; see the
        post-settle widening note below).

        The instance-status check matters: a job whose instance has
        already reached a terminal status (completed / error / terminated /
        failed) must not block the defer queue — the originating
        work is genuinely done; the residual job row is awaiting
        observer finalization but is no longer "actively working".

        **WS1 requester-instance carve-out (2026-09-06):** when the
        caller passes ``requester_instance_id`` (the candidate's
        instance_id), the predicate excludes the candidate's OWN
        settled mirrors from the busy-set. Without the carve-out, a
        deferred message sent to a COMPLETED instance REVIVES it (F7
        revive) and the revived instance's non-terminal status + its
        own settled mirrors would hold the gate against ITSELF
        forever — the held defer task becomes the instance's only
        work, no turn ever runs, every reaper is shielded. The
        carve-out ONLY applies to the post-Fix-B mirror clause (a live
        foreground turn yields an ACTIVE job which still witnesses
        correctly via the legacy clause — UNCHANGED). The carve-out
        bind is a STRING (never NULL); when omitted the predicate
        degrades to the pre-WS1 shape (system-scope and legacy
        callers see identical semantics).

        **Paused behaviour (W2 invariant, 2026-07-23):** a paused
        ``Instance`` is NOT in the terminal set
        (``completed`` / ``error`` / ``terminated`` / ``failed``) — so
        its JobItem IS counted as active non-deferred work and the
        defer queue stays held. The JobItem itself is in
        ``admission_state='active'`` (NOT ``'paused'`` / ``'queued'``)
        because pause is an *Instance* concern, not a JobItem
        concern: the per-queue lock stays held and the job stays
        admission-active. This matches the sister
        ``TaskRepository.has_active_non_deferred_work`` predicate,
        which counts ``Task.status='paused'`` as blocking for the
        same reason (the car park the task occupies is suspended,
        not released). Pause = "suspended-but-occupying", NOT idle —
        the defer / background gate contract is "wait until every
        parallel slot is either running or terminal, never paused".
        A paused instance whose job is admitted while paused is the
        2026-07-17 ``send_message``→``pause_instance``→``defer_admit``
        bug; this predicate prevents re-introducing it.

        Post-settle widening (defer-gate post-settle window fix,
        2026-09-03): the busy-set now ALSO counts the Fix-B settled
        mirror — ``job_type='message' AND admission_state='done'`` whose
        linked instance is non-terminal. I3: a settled mirror of a
        non-terminal instance counts as live for the defer/background
        gate, terminal for everything else. The busy-set's truthmaker is
        instance liveness = mission liveness, so the gate respects the
        Mission projection by construction: the gate now blocks on
        non-terminal instances of non-defer jobs, not on active job rows
        alone.

        The SQL bodies live in
        ``daemon/repositories/job_queue/_idle_predicate_sql.py`` — TWO
        scope-selected constants per variant: ``JOB_DEFER_BUSY_BODY_PROJECT``
        (project-scoped) and ``JOB_DEFER_BUSY_BODY_SYSTEM``
        (system-wide), chosen by ``defer_busy_statement`` on
        ``project_id``; with the WS1 requester-instance carve-out the
        body selection branches again on ``requester_instance_id``
        (``_WITH_CARVEOUT`` variant when set). Project and system
        bodies share structure and signatures but are DISTINCT SQL
        bodies (the single collapsed
        body's ``:project_id IS NULL OR`` scope switch was the PG
        ``AmbiguousParameter`` bug). Error posture is fail-CLOSED
        (hotfix 2026-09-04); bool contract: True = busy/hold.

        Implemented via raw SQL with ``self.engine.begin()`` because
        the JOIN produces a single round-trip and the ``LEFT JOIN
        ... OR`` predicate is awkward to express (and easy to
        misoptimize) via the SQLAlchemy ORM when the right-hand side
        is optional. Parameterized binds keep the query dialect-
        portable (works on SQLite and PostgreSQL).

        Args:
            project_id: Optional project scope. When ``None`` (the
                caller is system-wide, e.g. the maintenance idle
                probe), all projects are evaluated. When set, only
                jobs in that project are counted.
            requester_instance_id: Optional candidate instance for the
                WS1 requester-instance carve-out. When ``None`` (the
                default — system-scope and legacy callers), the
                no-carve-out body is used and semantics are identical
                to pre-WS1. When set, the candidate's own settled
                mirrors do NOT witness against the candidate (the
                legacy clause still witnesses normally for ACTIVE
                jobs).

        Returns:
            True iff busy (active non-deferred work or a live settled
            mirror — excluding the requester's own mirrors when the
            carve-out is in effect); False only on empty result. On
            repository/database errors returns True — fail-CLOSED
            (hotfix 2026-09-04): the gate refuses the defer and the
            30s reconciler tick retries; fail-OPEN admitted wrongly
            (2026-09-04 PG AmbiguousParameter).
        """
        try:
            with self.engine.begin() as conn:
                # Body: ``_idle_predicate_sql.defer_busy_statement`` — the
                # shared defer busy-set (legacy clause OR post-Fix-B
                # settled-mirror clause). The two-body helper selects
                # between the project-scoped body (``j.project_id =
                # :project_id``, plain STRING bind, no NULL trick) and
                # the system-wide body (NO project parameter at all) on
                # ``project_id`` — the bare ``:project_id IS NULL`` shape
                # that produced the PG ``AmbiguousParameter`` incident is
                # gone by construction. With WS1 the body selection
                # branches again on ``requester_instance_id`` for the
                # candidate-self-mirror carve-out.
                row = conn.execute(
                    defer_busy_statement(project_id, requester_instance_id),
                    defer_busy_binds(project_id, requester_instance_id),
                ).first()
        except Exception as e:
            # W3 (fail-CLOSED, hotfix 2026-09-04): the predicate's own
            # DB-error posture is FAIL-CLOSED — a transient error is
            # treated as BUSY (return True) so defer/background queues
            # wait for the next 30s tick instead of admitting while work
            # is live. The two call-site wrappers
            # (``JobProcessor._defer_idle_check`` / ``_background_admission_verdict``)
            # are also already fail-CLOSED, but the predicate call must
            # agree with them — returning False on error would silently
            # release the defer queue while the rest of the call chain
            # is honoring the closed posture. Mirror change in
            # ``has_active_non_background_work`` below.
            logger.warning(
                f"has_active_non_deferred_work failed "
                f"(project_id={project_id!r}, "
                f"requester_instance_id={requester_instance_id!r}): {e} — "
                "treating as True (fail-CLOSED on DB error; defer queue "
                "waits for the next tick instead of admitting)"
            )
            return True
        return bool(row[0]) if row is not None else False

    def has_active_non_background_work(
        self, project_id: str | None = None
    ) -> bool:
        """Return True iff there is active non-background work that
        should hold a background queue back.

        Phase 2 (background-queue idle gate, 2026-07-23) — bug fix
        for the defer-queue leak (2026-07-23): sister method to
        :meth:`has_active_non_deferred_work` that excludes ONLY
        the ``background`` queue type. A background queue fires
        only when every other queue type (normal, defer, parallel,
        fifo, plus queue-less work) is idle. **Defer work IS
        non-background work** — defer work in any project must
        block the background gate so a background queue is not
        admitted while defer tasks are still in flight.

        **Why defer counts as non-background work**: the background
        queue is system-wide and should starve whenever there is
        real pending work on a defer queue, just as it does for
        parallel / fifo / queue-less work. Excluding defer would
        allow a background queue to fire while defer lanes are
        still active, which is the defer-leak bug being fixed here.

        **Paused behaviour (W2 invariant, 2026-07-23):** matches the
        defer predicate exactly — a paused ``Instance`` is NOT in
        the terminal set (``completed`` / ``error`` /
        ``terminated`` / ``failed``) so its JobItem IS counted as
        active non-background work and the background queue stays
        held. The JobItem's own ``admission_state`` is ``'active'``
        (NOT ``'paused'``) because pause is an Instance concern, not
        a JobItem concern — the per-queue lock stays held even when
        the underlying instance is paused. The sister
        ``TaskRepository.has_active_non_background_work`` predicate
        mirrors this: ``Task.status='paused'`` counts as blocking
        because the task occupies its slot under suspension. Pause =
        suspended-but-occupying, NOT idle; the background gate
        contract is "wait until every parallel slot is either
        running or terminal, never paused" — a paused instance
        whose background job is admitted while paused reproduces
        the dev_run.log ``pause → background_admit`` bug.

        Post-settle widening (defer-gate post-settle window fix,
        2026-09-03): the busy-set now ALSO counts the Fix-B settled
        mirror — ``job_type='message' AND admission_state='done'``
        whose linked instance is non-terminal (same clause as the defer
        predicate; the settled mirror of a live parent mission holds
        the background gate too). The SQL body lives in
        ``daemon/repositories/job_queue/_idle_predicate_sql.py``
        (``JOB_BACKGROUND_BUSY_BODY``) — the shared-constant module
        that also carries the defer body, so the two predicates cannot
        drift.

        The ``project_id`` argument is accepted for symmetry with
        :meth:`has_active_non_deferred_work` but is INTENTIONALLY
        IGNORED — the background predicate is system-wide (the
        background queue must wait for the entire system to be idle
        on its non-background lanes, not just one project). The
        maintainer of this method must keep that invariant: do not
        add a ``project_id`` filter without revisiting the
        background-queue gate contract.

        Returns:
            True iff busy; False only on empty result. On repository/
            database errors returns True — fail-CLOSED (hotfix 2026-09-04).
        """
        del project_id  # intentionally ignored — background is system-wide
        try:
            with self.engine.begin() as conn:
                # FIX 2B (idle-gate deadlock, 2026-08-10): LEFT JOIN the
                # ``task`` table and exclude ``'queued'`` JobItems whose
                # linked Task is still ``status='pending'``. Such a
                # JobItem is UNCLAIMABLE — the queue-awareness guard in
                # ``TaskRepository.claim_pending_task``
                # (``task/repository.py`` ~lines 1068-1073) blocks the
                # Task until the JobItem leaves the queued bucket, so the
                # Task can never reach running. Pre-fix the predicate
                # counted this queued item as active non-background work
                # and the background gate stayed wedged forever,
                # deadlocking the queue.
                #
                # ``'queued'`` JobItems whose linked Task is missing
                # (no ``task`` row — direct-queue enqueue, no shared
                # work_id) OR whose linked Task is in a non-pending
                # state (running/paused/etc.) STILL count — those
                # represent genuinely-running or genuinely-claimable
                # work that should be holding the background gate. The
                # LEFT JOIN keeps ``t.status`` NULL for the no-task
                # case, so we have to spell out the NULL guard
                # explicitly: ``t.status IS NULL OR t.status != 'pending'``.
                # Without the explicit NULL check, SQL's three-valued
                # logic would evaluate ``NULL = 'pending'`` to NULL,
                # the AND to NULL, the NOT to NULL, and the WHERE
                # clause would silently drop the row (regression
                # regression: pinned by
                # ``tests/job_queue/test_idle_gate_deadlock_fix.py::
                # TestJobSideBackgroundPredicateExclusion::
                # test_queued_jobitem_without_task_returns_true``).
                row = conn.execute(
                    # Body: ``_idle_predicate_sql.background_busy_statement``
                    # — the shared background busy-set. Keeps the Fix-2B
                    # deadlock carve-out (a ``queued`` JobItem whose linked
                    # Task is still ``pending`` is unclaimable and must not
                    # hold the gate) and the system-wide scope (no project
                    # parameter at all in the shared body; ``project_id``
                    # is `del`'d above).
                    background_busy_statement(),
                    background_busy_binds(),
                ).first()
        except Exception as e:
            # W3 (fail-CLOSED, hotfix 2026-09-04): the predicate's own
            # DB-error posture is FAIL-CLOSED — a transient error is
            # treated as BUSY (return True) so the background queue
            # waits for the next 30s tick instead of admitting while
            # work is live. Symmetric with
            # ``has_active_non_deferred_work``. The higher-level
            # ``JobProcessor._background_admission_verdict`` and
            # ``JobQueueService._select_next_eligible_job`` (background
            # branch) are also already fail-CLOSED; the predicate must
            # agree — a False return on error would silently release
            # the background queue while the rest of the call chain
            # holds the closed posture.
            logger.warning(
                f"has_active_non_background_work failed: {e} — "
                "treating as True (fail-CLOSED on DB error; background "
                "queue waits for the next tick instead of admitting)"
            )
            return True
        return bool(row[0]) if row is not None else False

    # ── THRESHOLD population read (bg-claim-gate-parity, commit 5) ──
    #
    # ``count_non_background_witnesses`` is the STANDALONE read of the
    # threshold population the CLAIM gate compares against a managed
    # bound. It exists on BOTH repositories (``JobRepository`` here and
    # ``TaskRepository``) and both execute the SAME shared
    # ``SELECT COUNT(*)<shared body>`` — so whichever one a queue gate
    # happens to hold, the count is the same population and the same
    # SQL text. The queue-admission gate (Gate A / Gate B) needs it
    # because the job side admits through a multi-step Python flow
    # (pause, slot / lock, FIFO, instance spawn) — the count cannot be
    # folded into a single WHERE clause there.

    def count_non_background_witnesses(
        self, window_minutes: int | None = None
    ) -> int | None:
        """The count of DISTINCT RECENT non-background WORK ITEMS.

        THE POPULATION (R4, commit 6). ONE population, THREE gates:

        * the JOB-side witnesses — the background busy-set (the
          background lane excluded so it cannot block itself, the
          Fix-2B deadlock carve-out preserved) — anchored on
          ``job_queue_items.created_at``;
        * the TASK-side witnesses — the shared task-side idle-witness
          definition — anchored on ``task.created_at``;
        * DE-DUPLICATED BY WORK ITEM. A running unit appears as BOTH a
          job row and a task row (the same ``work_id``), so a naive SUM
          would double-count every running unit (10 running tasks +
          their 10 active jobs = 20 ⇒ a bound of 8 would hold
          EVERYTHING, while the bound was calibrated on 11 live
          TASKS). The two sides are unioned into a SET of work-item
          ids, so a running unit counts ONCE.

        WHY THE RECENCY WINDOW (R4). Gate A's recency window IS the
        2026-11-24 starvation cure (measured then: 52 of 67 witnesses
        were two always-on ari sessions; the background queue had not
        drained since 2026-11-14). An unbounded task-only count at the
        default bound would silently REMOVE that cure and make Gate A
        STRICTER than today — a regression. So the count is the
        recency-windowed witness set Gate A uses today, at ALL THREE
        gates.

        THE RECENCY FILTER IS APPLIED IN PYTHON (the house's rule): an
        unparseable / absent timestamp FAILS CLOSED (the count cannot
        be determined ⇒ ``None`` ⇒ the caller HOLDS), where a string
        comparison in SQL could not tell "old" from "unparseable".

        THE CAP FAILS CLOSED. The enumeration is capped at
        ``IDLE_WITNESS_LIMIT`` (the overflow marker is fetched) and an
        overflow means the population CANNOT be proven small ⇒ the
        count is ``None`` ⇒ the caller HOLDS. (The SQL union count used
        by the CLAIM gate is EXACT — a capped count would under-report
        and be fail-OPEN — so the two agree below the cap and diverge
        only above it, in the fail-closed direction.)

        ``window_minutes=None`` resolves the window from the
        environment (``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``,
        default 30) on EVERY evaluation; ``0`` disables the recency
        bound (the legacy unbounded semantics, the kill-switch).

        Returns:
            The number of distinct recent non-background work items, or
            ``None`` when the count cannot be determined (enumeration
            overflow, an unreadable anchor, or a DB error). The caller
            MUST map ``None`` to HOLD.
        """
        return count_recent_non_background_work_items(
            self.engine, window_minutes=window_minutes
        )

    # ── Recency-bounded idle probes (fix/idle-gate-recency, 2026-11-24) ──
    #
    # The two gates below answer "is the nest BUSY?" with a RECENCY-bounded
    # witness set instead of the unbounded "does a non-terminal row exist?"
    # question. See the module docstring of
    # ``daemon/repositories/job_queue/_idle_predicate_sql.py`` for the full
    # rationale (the measured starvation, the anchor choice and the
    # fail-closed posture).
    #
    # The recency filter is applied in PYTHON (not in SQL) so that an
    # unparseable / absent timestamp can fail CLOSED (BUSY) — a string
    # comparison in SQL could not tell "old" from "unparseable".

    def has_recent_non_background_work(
        self, window_minutes: int | None = None
    ) -> bool:
        """Return True iff RECENT non-background work exists (system-wide).

        The BACKGROUND-queue gate's probe (Gate A in
        ``JobProcessor._background_admission_verdict``). Semantically identical to
        :meth:`has_active_non_background_work` (the shared busy-set, the
        Fix-2B deadlock carve-out, the background lane excluded so it
        cannot block itself) EXCEPT that a witness only counts when the
        work item itself is recent:

        * job rows — anchor ``job_queue_items.created_at``;
        * task rows — anchor ``task.created_at``.

        "Recent" means "created within ``window_minutes`` minutes of now".
        ``window_minutes=None`` resolves the window from the environment
        (``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``, default 30) on
        EVERY evaluation; ``window_minutes=0`` disables the recency bound
        and restores the pre-2026-11-24 unbounded semantics (the
        kill-switch).

        Fail-CLOSED: a DB error, an unparseable/absent timestamp, or a
        witness set too large to enumerate all return True (BUSY) — the
        safe direction for a gate that protects live work.
        """
        window = (
            resolve_idle_activity_window_minutes()
            if window_minutes is None
            else int(window_minutes)
        )
        try:
            with self.engine.begin() as conn:
                job_rows = conn.execute(
                    idle_job_witness_statement_background(),
                    idle_job_witness_binds_background(),
                ).fetchall()
                task_rows = conn.execute(
                    idle_task_witness_statement_background(),
                    idle_task_witness_binds_background(),
                ).fetchall()
        except Exception as e:
            logger.warning(
                f"has_recent_non_background_work failed: {e} — treating as "
                "True (fail-CLOSED on DB error; the background queue waits "
                "for the next tick instead of admitting)"
            )
            return True
        return _witness_set_is_busy(job_rows, task_rows, window)

    def has_recent_active_work(self, window_minutes: int | None = None) -> bool:
        """Return True iff RECENT work of ANY kind exists (system-wide).

        The MAINTENANCE-registry gate's probe (``MaintenanceService.
        _is_idle``). It covers the same work shapes the pre-2026-11-24
        maintenance probe covered —

        * every QUEUED or ACTIVE job row (any queue type — the sweeps
          contend with the whole nest, so the background lane's own rows
          count too, exactly as ``list_all_pending`` +
          ``find_processing_jobs`` did),
        * every settled ``message`` mirror whose instance is non-terminal,
        * every in-flight (running / paused / claimable-pending) NON-DEFERRED
          task,

        — but each witness only counts when the work item itself was
        created within ``window_minutes`` minutes of now.

        ``window_minutes=None`` resolves the window from the environment
        (``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``, default 30) on
        EVERY evaluation; ``window_minutes=0`` disables the recency bound
        (the kill-switch).

        Fail-CLOSED: a DB error, an unparseable/absent timestamp, or a
        witness set too large to enumerate all return True (BUSY).
        """
        window = (
            resolve_idle_activity_window_minutes()
            if window_minutes is None
            else int(window_minutes)
        )
        try:
            with self.engine.begin() as conn:
                job_rows = conn.execute(
                    idle_job_witness_statement_all_queues(),
                    idle_job_witness_binds_all_queues(),
                ).fetchall()
                task_rows = conn.execute(
                    idle_task_witness_statement_all_queues(),
                    idle_task_witness_binds_all_queues(),
                ).fetchall()
        except Exception as e:
            logger.warning(
                f"has_recent_active_work failed: {e} — treating as True "
                "(fail-CLOSED on DB error; the maintenance sweeps wait for "
                "the next tick instead of running under load)"
            )
            return True
        return _witness_set_is_busy(job_rows, task_rows, window)

    def backfill_system_default_project_id(self, project_id: str) -> int:
        """Idempotently assign ``project_id`` to job rows missing one.

        Background: the SQLite-only migration
        ``20260424_000001_backfill_null_project_ids.sql`` repairs
        NULL/empty ``project_id`` on ``job_queue_items`` (and
        ``dead_letter_items``), but the migration runner is a NO-OP on
        PostgreSQL (``runner.py`` skips non-SQLite engines). On PG those
        legacy rows keep a NULL ``project_id``, which makes them
        invisible to project-scoped filters — e.g. the Jobs UI refresh
        (``GET /api/jobs?project_id=…``) drops a paused job whose
        ``project_id`` is NULL even though it belongs to the system
        default project. This method runs at startup (right after
        ``ensure_system_default_project``) on BOTH dialects so the
        repair takes effect on existing data immediately.

        Args:
            project_id: The system default project ID to stamp onto
                rows whose ``project_id`` is NULL or empty.

        Returns:
            Number of ``job_queue_items`` rows updated (0 on a clean /
            already-backfilled database).
        """
        with SQLModelSession(self.engine) as db_session:
            result = db_session.exec(
                text(
                    "UPDATE job_queue_items SET project_id = :project_id "
                    "WHERE project_id IS NULL OR project_id = ''"
                ),
                params={"project_id": project_id},
            )
            db_session.commit()
            return result.rowcount

    # --------------------------------------------------------
    # LIST
    # --------------------------------------------------------

    def list(
        self,
        statuses: list[str | None] = None,
        project_id: str | None = None,
        queue_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
        include_deleted: bool = False,
        job_types: list[str] | None = None,
        instance_id: str | None = None,
    ) -> tuple[list[JobItem], int]:
        """List jobs with optional filters and pagination.

        Args:
            statuses: Optional list of status filters.
            project_id: Optional project ID filter.
            queue_id: Optional queue ID filter.
            limit: Maximum number of jobs to return.
            offset: Number of jobs to skip.
            include_deleted: If False (default), exclude soft-deleted jobs.
            job_types: M2 (mission-class, 2026-09-02,
                ``feature/mission-class``) — optional list of
                ``JobItem.job_type`` values to include. Accepted values
                are ``"task"`` / ``"message"``. ``None`` (the default)
                returns BOTH kinds — backward-compatible with the
                pre-M2 list contract. The legacy ``statuses`` filter is
                RETAINED unchanged through the M3 window
                (contract draft §4 — additive migration, no removal).
            instance_id: Mission tree panel (2026-09-07,
                ``feature/job-queue-mission-tree``) — optional
                ``JobItem.instance_id`` equality filter. The mission
                identity rule is ``mission_id == instance_id``, so the
                HTTP layer's ``mission_id`` query param lands here.
                READ-ONLY narrowing — one extra predicate on the
                existing count + page queries (no extra SELECT).

        Returns:
            Tuple of (list of jobs, total count).
        """
        # M2 job_types validation — reject unknown values with the
        # same honest-empty-result shape the rest of the daemon uses
        # for filter typos (mirrors ``_statuses_to_admission`` /
        # status-filter validation). An unknown value degrades to an
        # empty IN-clause, so the SQL matches NOTHING (honestly-empty
        # page, no exception). Mirrors the §8.2 / M4(i) "unknown
        # filter value ⇒ empty" precedent.
        valid_job_types = {"task", "message"}
        if job_types is not None:
            unknown_types = [t for t in job_types if t not in valid_job_types]
            if unknown_types:
                # Source-less filter — IN-clause matches nothing,
                # returns empty page (the §8.2 source-less degrade).
                job_types = []

        with SQLModelSession(self.engine) as db_session:
            # M3 (mission-class, 2026-09-03) — per-kind dispatch on
            # the legacy ``statuses`` filter (ADR-MISSION-01 §6.6 I3
            # amendment). The clean rename contract: ``completed``
            # matches TASK rows only; ``settled`` matches MIRROR rows
            # only. Pre-7c rows (NULL ``terminal_reason``) keep
            # surfacing under ``completed`` — they predate the rename
            # and never carry ``job_type='message'``. ``settled``
            # carries the same NULL hedge — message rows with
            # ``terminal_reason IS NULL`` derive to ``settled`` via
            # ``_derive_legacy_status`` (per-kind dispatch on the
            # lossy ``done → completed`` fallthrough) so the filter
            # must include them (M3 sibling defect fix).
            #
            # The disambiguation lives here because the SQL builder
            # uses ``admission_state IN (...)`` as its primary
            # filter — both terminal variants collapse to
            # ``admission_state='done'`` and need an extra
            # ``terminal_reason`` / ``job_type`` clause to be
            # per-kind. ``_statuses_to_admission`` is preserved for
            # its collapsing semantic; we layer per-kind predicates
            # on top.
            #
            # Per-kind predicates are built for EVERY done-cluster
            # token in the requested set (``completed`` /
            # ``settled`` / ``failed`` / ``cancelled``); the four
            # are OR-combined so a row matches when its DERIVED
            # status is ANY of the requested tokens. Non-done
            # tokens (``pending`` / ``processing`` / ``paused``)
            # are handled purely by the admission-state IN-clause
            # above and need no per-kind branch; ``dead_letter``
            # matches via the IN-clause too and gains an
            # ``admission_state='dead'`` OR-term below ONLY when a
            # done-cluster token is also requested (the Gap B union
            # repair — see the branch site). Unknown values fall
            # through the legacy
            # admission map (the §8.2 source-less degrade precedent
            # — unknown ⇒ empty, do NOT widen).
            has_completed_token = "completed" in (statuses or [])
            has_settled_token = "settled" in (statuses or [])
            has_failed_token = "failed" in (statuses or [])
            has_cancelled_token = "cancelled" in (statuses or [])
            has_dead_letter_token = "dead_letter" in (statuses or [])
            # M3 (2026-10-03, report-delivery-bug-family) — the
            # FP3 orphan stamp ``orphaned_no_task`` is a done-cluster
            # token (see ``_LEGACY_TO_ADMISSION`` mapping above);
            # include the per-kind detection so the per-kind branch
            # below fires and prod rows carrying
            # ``terminal_reason='orphaned_no_task'`` (e.g. job
            # ``fb0cf25c``) surface under
            # ``?status=orphaned_no_task``. The branch is shape-
            # parallel to ``cancelled`` (no job_type constraint,
            # map-derived IN-list via
            # ``_terminal_reason_variants`` so a future alias
            # added to ``_STATUS_CANONICAL_MAP`` flows through
            # automatically).
            has_orphaned_no_task_token = (
                "orphaned_no_task" in (statuses or [])
            )

            # Build count query
            count_stmt = select(func.count()).select_from(JobItem)
            if not include_deleted:
                count_stmt = count_stmt.where(JobItem.deleted_at.is_(None))
            if statuses:
                admission_set = _statuses_to_admission(statuses)
                if admission_set:
                    count_stmt = count_stmt.where(
                        JobItem.admission_state.in_(admission_set)
                    )
                # M3 per-kind predicates — applied alongside the
                # admission-state IN-clause. Each done-cluster token
                # (``completed`` / ``settled`` / ``failed`` /
                # ``cancelled``) gets its own per-kind branch; the
                # four are OR-combined so a row matches when its
                # DERIVED status is any of the requested tokens.
                # Combo drop fix: the original builder only emitted
                # branches for ``completed`` and ``settled`` —
                # ``failed`` / ``cancelled`` had no per-kind branch
                # and so were silently DROPPED whenever ``settled``
                # was also in the combo (the non-empty branch list
                # AND-combined with the admission IN-clause and
                # narrowed the result to settled-eligible rows
                # only). Per-kind predicates now cover every
                # done-cluster token so the filter returns every
                # row whose derived status is in the requested set,
                # regardless of combo composition. Sibling defect
                # fix (M3): ``settled`` now carries the same NULL
                # hedge as ``completed`` — a message row with
                # ``terminal_reason IS NULL`` derives to
                # ``settled`` via ``_derive_legacy_status`` (the
                # per-kind dispatch on the lossy ``done → completed``
                # fallthrough) so the filter must include it.
                per_kind_branches: list = []
                if has_completed_token:
                    # ``completed`` ⇒ task rows only. Pre-7c hedge
                    # (terminal_reason IS NULL) is included — pre-7c
                    # rows predate the rename and never carry
                    # ``job_type='message'``. The IN-list is
                    # map-derived (see the cancelled branch below)
                    # so an alias added onto the canonical map is
                    # picked up here automatically.
                    per_kind_branches.append(
                        and_(
                            JobItem.job_type == "task",
                            or_(
                                JobItem.terminal_reason.in_(
                                    _terminal_reason_variants("completed")
                                ),
                                JobItem.terminal_reason.is_(None),
                            ),
                        )
                    )
                if has_settled_token:
                    # ``settled`` ⇒ mirror rows only. NULL hedge
                    # matches the read-API derivation — see the
                    # sibling defect note above. The ``settled``
                    # token has no canonical-map entry of its own
                    # (it's the per-kind dispatch of
                    # ``completed`` + ``job_type='message'`` in
                    # ``_derive_legacy_status``), so the variant
                    # set consulted here is the ``completed`` one,
                    # kind-gated by the ``job_type`` clause.
                    per_kind_branches.append(
                        and_(
                            JobItem.job_type == "message",
                            or_(
                                JobItem.terminal_reason.in_(
                                    _terminal_reason_variants("completed")
                                ),
                                JobItem.terminal_reason.is_(None),
                            ),
                        )
                    )
                if has_failed_token:
                    # ``failed`` ⇒ rows whose terminal_reason
                    # canonicalizes to ``failed``. No job_type
                    # constraint — a failed job can be either task
                    # or message kind (the admission-state
                    # IN-clause above already narrows to
                    # ``done``). Map-derived IN-list (the
                    # canonical map folds ``error`` onto
                    # ``failed``) so a new alias added to the map
                    # flows through without a hand-edit here.
                    per_kind_branches.append(
                        JobItem.terminal_reason.in_(
                            _terminal_reason_variants("failed")
                        )
                    )
                if has_cancelled_token:
                    # ``cancelled`` ⇒ rows whose terminal_reason
                    # canonicalizes to ``cancelled``. No job_type
                    # constraint — same rationale as ``failed``.
                    #
                    # Canonicalization-map fix (2026-09-10): the
                    # branch was strict ``== 'cancelled'`` while
                    # the read layer
                    # (``_derive_legacy_status``) canonicalizes
                    # ``aborted`` / ``orphan_retired`` /
                    # ``watchover_terminated`` onto the same
                    # token — those rows silently dropped from
                    # ``?status=cancelled`` and the panel combo.
                    # The IN-list is derived from
                    # ``_STATUS_CANONICAL_MAP`` via
                    # ``terminal_reason_variants_for`` (single
                    # source of truth) so filter and read
                    # vocabulary cannot drift again.
                    #
                    # ``dead_letter`` intentionally has NO
                    # per-kind branch: its map source (``dead``)
                    # is an admission_state spelling, not a
                    # terminal_reason spelling, and the read
                    # layer does not consult terminal_reason for
                    # non-done rows — dead rows match purely via
                    # the admission-state IN-clause above.
                    per_kind_branches.append(
                        JobItem.terminal_reason.in_(
                            _terminal_reason_variants("cancelled")
                        )
                    )
                if has_orphaned_no_task_token:
                    # M3 (2026-10-03, report-delivery-bug-family) —
                    # ``orphaned_no_task`` per-kind branch. Shape-
                    # parallel to ``cancelled`` (no job_type
                    # constraint; the orphan stamp is a system-
                    # level terminal that's kind-agnostic). The
                    # IN-list is map-derived so a future alias
                    # added to ``_STATUS_CANONICAL_MAP`` flows
                    # through without a hand-edit here.
                    per_kind_branches.append(
                        JobItem.terminal_reason.in_(
                            _terminal_reason_variants("orphaned_no_task")
                        )
                    )
                # Gap B (tester-live round, 2026-09-11) — the
                # ``dead_letter`` union branch. When a done-cluster
                # token is also requested, this OR-list AND-combines
                # with the admission IN-clause, which is then pinned
                # to BOTH buckets (``done`` from the done-cluster map
                # entries + ``dead`` from ``dead_letter``); every
                # survivor had to satisfy a done-cluster per-kind
                # shape, so dead rows — which match via admission
                # alone and carry no ``terminal_reason`` — fell out
                # of e.g. ``settled,dead_letter`` (membership traded
                # sides: intersection instead of union). This OR-term
                # restores the union: a row matches when its DERIVED
                # status is a requested done-cluster token OR its
                # admission state is ``dead``. Gated on a non-empty
                # done-cluster branch list — solo ``dead_letter`` and
                # ``dead_letter`` + non-done tokens keep the pure
                # admission IN-clause path (an unconditional append
                # would narrow ``pending,dead_letter`` to dead-only).
                if has_dead_letter_token and per_kind_branches:
                    per_kind_branches.append(
                        JobItem.admission_state == AdmissionState.DEAD.value
                    )
                if per_kind_branches:
                    count_stmt = count_stmt.where(or_(*per_kind_branches))
            if project_id:
                count_stmt = count_stmt.where(JobItem.project_id == project_id)
            if queue_id:
                count_stmt = count_stmt.where(JobItem.queue_id == queue_id)
            if job_types is not None:
                count_stmt = count_stmt.where(JobItem.job_type.in_(job_types))
            if instance_id is not None:
                # Mission tree panel — same predicate the page query
                # applies below, so ``total`` stays consistent with
                # the returned rows.
                #
                # W-1 (second-pass review fold, 2026-09-07): the gate
                # is ``is not None`` so an EMPTY-STRING filter
                # filters-by-empty (matches no rows ⇒ empty page /
                # total 0) instead of being silently DROPPED —
                # symmetry with the page query below and honest
                # "you asked for an impossible value" semantics.
                count_stmt = count_stmt.where(
                    JobItem.instance_id == instance_id
                )
            total = db_session.exec(count_stmt).one()

            # Build list query with filters
            stmt = select(JobItem)
            if not include_deleted:
                stmt = stmt.where(JobItem.deleted_at.is_(None))
            if statuses:
                admission_set = _statuses_to_admission(statuses)
                if admission_set:
                    stmt = stmt.where(JobItem.admission_state.in_(admission_set))
                # M3 per-kind predicates — mirrors the count query
                # above so the page and the total stay consistent.
                # Per-kind branches are OR-combined so a row matches
                # when its DERIVED status is ANY of the requested
                # tokens. The previous builder only emitted
                # branches for ``completed`` and ``settled`` — the
                # non-empty branch list AND-combined with the
                # admission IN-clause and silently dropped every
                # other row whenever ``settled`` was in the combo
                # (the live-measured drop: ``['settled','failed']``
                # returned 1 row instead of 4). Per-kind predicates
                # now cover every done-cluster token
                # (``completed`` / ``settled`` / ``failed`` /
                # ``cancelled``); see the count-query branch above
                # for the full rationale. The ``settled`` branch
                # also carries the NULL hedge (M3 sibling defect
                # fix) — a message row with ``terminal_reason IS
                # NULL`` derives to ``settled`` via
                # ``_derive_legacy_status``.
                per_kind_branches: list = []
                if has_completed_token:
                    per_kind_branches.append(
                        and_(
                            JobItem.job_type == "task",
                            or_(
                                JobItem.terminal_reason.in_(
                                    _terminal_reason_variants("completed")
                                ),
                                JobItem.terminal_reason.is_(None),
                            ),
                        )
                    )
                if has_settled_token:
                    per_kind_branches.append(
                        and_(
                            JobItem.job_type == "message",
                            or_(
                                JobItem.terminal_reason.in_(
                                    _terminal_reason_variants("completed")
                                ),
                                JobItem.terminal_reason.is_(None),
                            ),
                        )
                    )
                if has_failed_token:
                    per_kind_branches.append(
                        JobItem.terminal_reason.in_(
                            _terminal_reason_variants("failed")
                        )
                    )
                if has_cancelled_token:
                    per_kind_branches.append(
                        JobItem.terminal_reason.in_(
                            _terminal_reason_variants("cancelled")
                        )
                    )
                if has_orphaned_no_task_token:
                    # M3 (2026-10-03, report-delivery-bug-family) —
                    # list-query mirror of the count-query branch
                    # above so the page and the total stay
                    # consistent. Same shape-parallel rationale as
                    # the count site.
                    per_kind_branches.append(
                        JobItem.terminal_reason.in_(
                            _terminal_reason_variants("orphaned_no_task")
                        )
                    )
                # Gap B union branch — mirrors the count query above:
                # when a done-cluster token is also requested, the
                # AND-composition would otherwise drop dead rows from
                # the combo; this OR-term keeps both sides of the
                # union. Same non-empty-branch gate as the count site
                # so solo/non-done combos are untouched.
                if has_dead_letter_token and per_kind_branches:
                    per_kind_branches.append(
                        JobItem.admission_state == AdmissionState.DEAD.value
                    )
                if per_kind_branches:
                    stmt = stmt.where(or_(*per_kind_branches))
            if project_id:
                stmt = stmt.where(JobItem.project_id == project_id)
            if queue_id:
                stmt = stmt.where(JobItem.queue_id == queue_id)
            if job_types is not None:
                stmt = stmt.where(JobItem.job_type.in_(job_types))
            if instance_id is not None:
                # Mission tree panel — mission identity is
                # ``mission_id == instance_id``; narrow in SQL on the
                # existing query (no extra round-trip).
                #
                # W-1 (second-pass review fold, 2026-09-07): mirrors
                # the count-query gate above — empty string filters
                # by empty (⇒ empty page), it is not dropped.
                stmt = stmt.where(JobItem.instance_id == instance_id)

            stmt = stmt.order_by(
                col(JobItem.created_at).desc(),
                col(JobItem.priority).desc()
            ).offset(offset).limit(limit)

            jobs = list(db_session.exec(stmt))

            return jobs, total

    def list_pending_by_project(self, project_id: str) -> list[JobItem]:
        """List pending jobs for a specific project, ordered by priority.

        Phase 3: queries admission_state='queued' instead of status='pending'.
        Under the new model, 'queued' is the admission bucket that covers
        PENDING-status jobs (the dual-write keeps status in sync).

        Phase 5 (Option B): includes ``job_type='message'`` JobItems so message
        dispatch flows through the queue and respects ``concurrency_limit``.
        ``batch_cancel_queued`` and ``find_active_jobs`` still exclude message
        mirrors for cleanup safety.

        Args:
            project_id: Project identifier.

        Returns:
            List of pending JobItem objects for the project.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.project_id == project_id)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.deleted_at.is_(None))
                .order_by(col(JobItem.priority).desc(), JobItem.created_at.asc())
            )
            jobs = list(db_session.exec(stmt))
            return jobs

    def list_done_by_project(self, project_id: str, limit: int = 500) -> list[JobItem]:
        """List DONE-admission jobs for a specific project, newest first.

        Ordering approximation: JobItem carries NO completion timestamp
        (completion lives on the Instance), so "newest-completed first" is
        approximated by ``created_at DESC`` — newest-CREATED first.

        Added for the futurer sweep's bounded ingest scan (Empress Love wave 5):
        pushes ``admission_state == 'done'`` into the SQL predicate instead
        of scanning every JobItem for the project in Python. No soft-delete
        filtering is applied (kept to the scan's original semantics).

        Args:
            project_id: Project identifier.
            limit: Maximum number of rows to return (default 500).

        Returns:
            List of JobItem objects in ``done`` admission state.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.project_id == project_id)
                .where(JobItem.admission_state == AdmissionState.DONE.value)
                .order_by(col(JobItem.created_at).desc())
                .limit(limit)
            )
            jobs = list(db_session.exec(stmt))
            return jobs

    def list_all_pending(self) -> list[JobItem]:
        """List all pending jobs (for jobs without project_id).

        Phase 3: queries admission_state='queued' instead of status='pending'.

        Phase 5 (Option B): includes ``job_type='message'`` JobItems so message
        dispatch flows through the queue. See ``list_pending_by_queue`` for
        the rationale.

        Returns:
            List of all pending JobItem objects.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.deleted_at.is_(None))
                .order_by(col(JobItem.priority).desc(), col(JobItem.created_at).asc())
            )
            jobs = list(db_session.exec(stmt))
            return jobs

    def find_processing_jobs(self) -> list[JobItem]:
        """Find all jobs currently in ACTIVE admission_state.

        Used for startup recovery to identify orphaned jobs.

        Phase 3: queries admission_state='active' instead of status='processing'.
        Under the new model, 'active' includes both PROCESSING-status jobs AND
        PAUSED-status jobs (a paused job keeps its lock and stays 'active' in
        admission — pause is an Instance concern). See ``JobRecoveryService``.
        The PAUSED-instance branch in recover_on_startup distinguishes
        paused-vs-orphaned via Instance.status, NOT via this query's result.

        Returns:
            List of all processing JobItem objects.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = select(JobItem).where(JobItem.admission_state == AdmissionState.ACTIVE.value).where(
                JobItem.deleted_at.is_(None)
            )
            jobs = list(db_session.exec(stmt))
            return jobs

    def find_jobs_by_instance(
        self, instance_id: str, job_type: str | None = None
    ) -> list[JobItem]:
        """Find all active jobs for a given instance.

        Used for termination cleanup: cancel ALL MESSAGE jobs for an instance.
        Uses JobItem.instance_id column (indexed) — no JSON filtering needed.

        Phase 3: queries admission_state IN ('queued', 'active') instead of
        status IN ('pending', 'processing', 'failed', 'paused'). Under the
        new model, any queued-or-active job for an instance should be found;
        terminal ('done'/'dead') jobs are excluded. FAILED-status jobs that
        are awaiting retry are admission_state='queued' (set by atomic_retry
        in Phase 2) and remain included via that path.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.instance_id == instance_id)
                .where(JobItem.deleted_at.is_(None))
                .where(JobItem.admission_state.in_(ACTIVE_ADMISSION_STATES))
            )
            stmt = stmt.order_by(JobItem.created_at.asc())
            if job_type:
                stmt = stmt.where(JobItem.job_type == job_type)
            return list(db_session.exec(stmt))

    def list_pending_by_queue(self, queue_id: str) -> list[JobItem]:
        """List pending jobs for a specific queue, ordered by priority.

        Phase 3: queries admission_state='queued' instead of status='pending'.

        Phase 5 (Option B): includes ``job_type='message'`` JobItems so message
        dispatch flows through the queue and respects ``concurrency_limit``.
        This is the central enabler of the message branch in
        ``JobProcessor._process_next_job``.

        Args:
            queue_id: Queue identifier.

        Returns:
            List of pending JobItem objects for the queue.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(JobItem)
                .where(JobItem.queue_id == queue_id)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.deleted_at.is_(None))
                .order_by(col(JobItem.priority).desc(), JobItem.created_at.asc())
            )
            jobs = list(db_session.exec(stmt))
            return jobs

    def list_by_queue(
        self,
        queue_id: str,
        statuses: list[str | None] = None,
        admission_states: list[str | None] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[JobItem], int]:
        """List jobs for a specific queue with optional filters and pagination.

        Args:
            queue_id: Queue identifier.
            statuses: Optional list of legacy status value filters
                (e.g. ``"processing"``, ``"pending"``). Mutually inclusive
                with ``admission_states`` — both filters are applied with
                ``AND`` semantics when supplied.
            admission_states: Optional list of ``AdmissionState`` value
                filters. Phase 3 admission-decision migration: prefer this
                over ``statuses`` for any queue-admission query. PAUSED
                jobs are ``admission_state='active'`` (lock held) and are
                only matched via this filter, not via
                ``statuses=['processing']``.
            limit: Maximum number of jobs to return.
            offset: Number of jobs to skip.

        Returns:
            Tuple of (list of jobs, total count).
        """
        with SQLModelSession(self.engine) as db_session:
            # Build count query
            count_stmt = select(func.count()).select_from(JobItem)
            count_stmt = count_stmt.where(JobItem.queue_id == queue_id)
            count_stmt = count_stmt.where(JobItem.deleted_at.is_(None))
            if statuses:
                # Phase 4 cleanup: translate legacy status filter to
                # admission_state (status column is frozen at INSERT default).
                admission_set = _statuses_to_admission(statuses)
                if admission_set:
                    count_stmt = count_stmt.where(
                        JobItem.admission_state.in_(admission_set)
                    )
            if admission_states:
                count_stmt = count_stmt.where(JobItem.admission_state.in_(admission_states))
            total = db_session.exec(count_stmt).one()

            # Build list query with filters
            stmt = select(JobItem).where(JobItem.queue_id == queue_id)
            stmt = stmt.where(JobItem.deleted_at.is_(None))
            if statuses:
                admission_set = _statuses_to_admission(statuses)
                if admission_set:
                    stmt = stmt.where(JobItem.admission_state.in_(admission_set))
            if admission_states:
                stmt = stmt.where(JobItem.admission_state.in_(admission_states))

            stmt = stmt.order_by(
                col(JobItem.priority).desc(),
                col(JobItem.created_at).desc()
            ).offset(offset).limit(limit)

            jobs = list(db_session.exec(stmt))

            return jobs, total

    # --------------------------------------------------------
    # STATE TRANSITIONS
    # --------------------------------------------------------

    # Reserved for a deliberate first-touch-timestamp caller; do NOT wire without re-reading architecture-recommendation.md §6.2 — preserve-on-re-complete freezes failure-time stamps on re-armed jobs. See Phase 3 plan Rev 2.1 (council 2bb126df W8) for the rationale. Cross-ref §6.2 (Decision table — Approach A: Default False, no call-site wiring; re-scope B7(b) as verify+pin).
    def atomic_transition(
        self,
        job_id: str,
        from_status: str | None,
        to_status: str,
        preserve_completed_at: bool = False,
        **extra_updates: Any,
    ) -> JobItem | None:
        """
        Atomically transition a job's status in a single guarded UPDATE.

        Replaces the prior SELECT → Python status check → ORM setattr →
        commit pattern (which was racy under PostgreSQL READ COMMITTED
        isolation — two concurrent callers could both pass the Python
        check and clobber each other's terminal-status writes).

        The new implementation issues a single
        ``UPDATE job_queue_items SET admission_state = :to_admission, ...extra
         WHERE job_id = :job_id AND admission_state = :from_admission``
        and inspects ``rowcount``. On PostgreSQL, the EvalPlanQual
        recheck guarantees the status predicate is re-evaluated after the
        row lock is acquired, so a concurrent writer that flipped the
        status between our check and our write cannot slip past us. On
        SQLite, the single-statement UPDATE is inherently atomic at the
        database level.

        Args:
            job_id: The job to transition.
            from_status: Current expected status. Acts as the SQL-level
                guard; if the row's status does not match this value the
                update is a no-op and ``InvalidTransitionError`` is
                raised (after disambiguating "row not found" from
                "status mismatch" via a follow-up SELECT).
                ``None`` is permitted by the signature for symmetry with
                the state machine's "create" transition; in practice no
                caller passes ``None`` and the SQL guard becomes
                ``status IS NULL`` (always false for persisted rows).
            to_status: Target status.
            preserve_completed_at: **RESERVED** — see the verbatim
                reservation comment immediately above this signature
                (``daemon/repositories/job_queue/repository.py:1134``,
                Phase 3 plan Rev 2.1, council 2bb126df W8,
                architecture-recommendation.md §6.2). When ``True``
                AND ``completed_at`` is present in ``extra_updates``,
                the SQL UPDATE emits
                ``completed_at = COALESCE(completed_at, :completed_at)``
                instead of the byte-identical default
                ``completed_at = :completed_at`` form — protecting an
                existing first-touch timestamp from being clobbered by
                a re-armed-then-re-completed job. **Default ``False``
                is MANDATORY** (not just caller-compatible) per the
                architecture: the verified re-arm path
                (``rearm_with_lock`` ``repository.py:1974-2167`` +
                observer call ``job_feedback_observer.py:1470-1474``)
                means preserve-on-default would freeze stale/failure
                timestamps on legitimately re-run jobs. **Zero callers
                wire ``True`` in Phase 3** (Task 3.8 was DELETED per
                AF-P3-7 — see ``phase3-plan.md`` §Rev 2 Changelog row
                9). The flag is intentionally DEFINED but UNWIRED at
                all 4 stamp sites (``complete_job:2275``,
                ``fail_job:2298``, ``terminate_job:2504``, observer
                fail-safe ``job_feedback_observer.py:1885-1891``); the
                reservation comment is the safety net until a
                deliberate first-touch caller arrives.
            **extra_updates: Additional fields to set in the same
                UPDATE statement. Supported keys observed across
                callers: ``started_at``, ``completed_at``,
                ``cancelled_at``, ``instance_id``, ``result_summary``,
                ``error_message``. All map directly to ``JobItem``
                columns.

        Returns:
            The updated ``JobItem`` after the UPDATE commits, or
            ``None`` if the job does not exist.

        Raises:
            InvalidTransitionError: If the transition is not allowed by
                the state machine, or if the row exists but its current
                status does not match ``from_status`` (a concurrent
                writer changed it first).
        """
        # Lazy import to avoid circular dependency with services package
        from daemon.services.job_state_machine import job_state_machine, InvalidTransitionError

        # Phase 7b: the ``JobStatus`` enum was removed. ``atomic_transition``
        # accepts either legacy status strings or AdmissionState strings on
        # ``from_status`` / ``to_status``; the map translates legacy values
        # to admission values for the state-machine pre-check and the SQL
        # guard. The mapping is lossy (multiple legacy values collapse onto
        # one AdmissionState), so the Python pre-check is permissive — the
        # SQL guard (``WHERE admission_state = :from_admission``) remains
        # the race-safety boundary.
        from_admission = (
            None if from_status is None
            else _LEGACY_TO_ADMISSION.get(from_status, from_status)
        )
        to_admission = _LEGACY_TO_ADMISSION.get(to_status, to_status)

        # Validate transition is allowed on the admission vocabulary —
        # cheap fail-fast before opening a session / issuing the UPDATE.
        # Preserves the original method's ordering of side-effects.
        job_state_machine.validate_transition(
            from_admission, to_admission, job_id=job_id
        )

        # Phase 5: strip JobItem mirror columns that were dropped from
        # the model in Phase B. Callers (complete_job, fail_job,
        # terminate_job) still pass these kwargs for backward
        # compatibility — silently drop them so the UPDATE only
        # touches columns that exist in the schema. ``failed_at`` is
        # re-added to the model and is NOT in ``_REMOVED_JOB_COLUMNS``,
        # so it flows through unchanged.
        #
        # ``preserve_completed_at`` (RESERVED — see the verbatim
        # reservation comment at ``repository.py:1134``, Phase 3 plan
        # Rev 2.1 council 2bb126df W8) carves out an opt-in path that
        # flows ``completed_at`` through the filter when the caller has
        # explicitly opted in. With the default ``False`` (MANDATORY
        # per architecture §6.2), behavior is byte-identical: the
        # column is still stripped. With ``True``, the kwarg is
        # preserved AND the SQL UPDATE emits
        # ``completed_at = COALESCE(completed_at, :completed_at)``
        # below instead of ``completed_at = :completed_at`` — see the
        # ``if preserve_completed_at and 'completed_at' in
        # extra_updates:`` branch.
        strip_columns = _REMOVED_JOB_COLUMNS
        if preserve_completed_at and "completed_at" in extra_updates:
            # Opt-in caller — let ``completed_at`` flow into the UPDATE
            # via the COALESCE branch below.
            strip_columns = _REMOVED_JOB_COLUMNS - {"completed_at"}
        filtered_updates = {
            k: v for k, v in extra_updates.items()
            if k not in strip_columns
        }
        set_values: dict[str, Any] = {
            "admission_state": to_admission,
            **filtered_updates,
        }
        # COALESCE branch (RESERVED — see comment above). Only fires
        # when the caller passes BOTH ``preserve_completed_at`` set to
        # True AND a ``completed_at`` kwarg. Zero callers in Phase 3 (Task
        # 3.8 DELETED per AF-P3-7); see the reservation comment at
        # ``repository.py:1134``.
        completed_at_coalesce_value: Any | None = None
        if preserve_completed_at and "completed_at" in extra_updates:
            completed_at_coalesce_value = extra_updates["completed_at"]

        with SQLModelSession(self.engine) as session:
            # Atomic UPDATE with admission_state guard. PostgreSQL
            # EvalPlanQual re-evaluates the predicate after the row
            # lock is acquired; SQLite's single-statement UPDATE is
            # atomic at the database level. Either way, two
            # concurrent writers cannot both observe the predicate
            # as true.
            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.job_id == job_id)
            )
            if from_admission is not None:
                stmt = stmt.where(JobItem.admission_state == from_admission)
            stmt = stmt.values(**set_values)
            if completed_at_coalesce_value is not None:
                # Reserved COALESCE branch — see the verbatim
                # reservation comment at ``repository.py:1134``.
                #
                # This branch issues a raw ``text()`` SQL UPDATE because
                # SQLAlchemy's ORM compilation rejects columns that
                # aren't on the SQLModel (``sqlalchemy/sql/crud.py:381``
                # raises ``CompileError`` for "Unconsumed column names").
                # The ``JobItem`` SQLModel has no ``completed_at``
                # attribute after Phase 5; the COALESCE branch is
                # reserved for a future schema re-introduction. The raw
                # ``text()`` form lets us reference the column by name
                # without going through SQLAlchemy's compile-time
                # column resolution. ``bindparam`` with ``value=``
                # inlines the parameter at compile time so the SQL is
                # fully self-contained.
                from sqlalchemy import bindparam, text as sa_text
                stmt = sa_text(
                    "UPDATE job_queue_items "
                    "SET admission_state = :__to_admission__, "
                    "    completed_at = COALESCE(completed_at, :__preserve_completed_at__) "
                    "WHERE job_id = :job_id "
                    "AND admission_state = :from_admission"
                ).bindparams(
                    bindparam("__to_admission__", value=to_admission),
                    bindparam(
                        "__preserve_completed_at__",
                        value=completed_at_coalesce_value,
                    ),
                    bindparam("job_id", value=job_id),
                    bindparam("from_admission", value=from_admission),
                )
            result = session.exec(stmt)
            session.commit()

            if result.rowcount == 0:
                # UPDATE matched no rows. Two possibilities:
                #   (a) the job_id doesn't exist at all, or
                #   (b) the job exists but its status no longer matches
                #       ``from_status`` (concurrent transition).
                # Disambiguate with a follow-up SELECT — same session,
                # so we see the post-UPDATE state.
                existing = session.get(JobItem, job_id)
                if existing is None:
                    return None
                raise InvalidTransitionError(
                    job_id=job_id,
                    from_state=existing.admission_state,
                    to_state=to_status,
                )

            # Re-read the row to return a fully-populated JobItem instance
            # (mirrors the gold-template `transition_status_if` approach).
            job = session.get(JobItem, job_id)
            if job is None:
                # Vanishingly unlikely race: row was deleted between the
                # UPDATE and the SELECT. Preserve the "return None for
                # missing job" contract rather than raising.
                return None

            logger.info(
                "Job transition: %s | %s -> %s | admission: %s -> %s | extra_fields=%s",
                job_id, from_status, to_status, from_admission, to_admission,
                list(extra_updates.keys()),
            )

            return job

    def atomic_retry(
        self,
        job_id: str,
        max_retries: int,
        next_retry_at: str,
        from_admission_state: str = AdmissionState.DONE.value,
    ) -> JobItem | None:
        """Atomically retry a failed job.

        Single guarded UPDATE::

            UPDATE job_queue_items
SET admission_state = 'queued',
                    retry_count = retry_count + 1,   -- atomic SQL increment
                    next_retry_at = :next_retry_at,
                    failed_at = NULL
                WHERE job_id = :job_id
              AND admission_state = :from_admission_state
              AND retry_count < :max_retries
            RETURNING *

        Phase 4 (Job as Queue Proxy): the SQL guard moved from
        ``status = 'failed'`` to ``admission_state = :from_admission_state``
        (default ``'done'`` — the dual-write mirror for
        ``status='failed'``). The plan's §3.2 retry-without-instance
        guarantee removes the intermediate FAILED state in NEW code
        paths — the canonical ``_finalize_terminal(Decision.RETRY)``
        transitions ``active → queued`` directly via the dual-write
        co-move and never visits ``status='failed'`` as an
        intermediate. The legacy ``fail_job`` helper still produces
        rows with ``status='failed'`` + ``admission_state='done'``
        (Phase 2 dual-write mapping) — those are the rows this
        method's default ``from_admission_state='done'`` matches.
        Phase 4 callers that operate on a freshly-finalized active
        job pass ``from_admission_state='active'`` explicitly so
        the SQL guard matches the canonical source state.

        The SQL-level ``admission_state = :from_admission_state AND
        retry_count < :max_retries`` guard is the race-safety boundary.
        PostgreSQL EvalPlanQual re-evaluates the predicate after
        acquiring the row lock (so a concurrent writer that flipped the
        status between the caller's read and this UPDATE cannot slip
        past us); SQLite's single-statement UPDATE is atomic at the
        database level. The ``retry_count = retry_count + 1`` expression
        lets the database compute the increment atomically — no
        read-modify-write race where two concurrent callers could
        both observe ``retry_count = N`` and both write ``N + 1``.

        Args:
            job_id: The job to retry.
            max_retries: Effective retry cap (resolved by the caller
                via the fallback chain ``job.max_retries`` →
                ``queue.default_max_retries`` →
                ``config.default_max_retries``). Used as the SQL
                guard: if the row's ``retry_count`` has already
                reached this value the UPDATE is a no-op.
            next_retry_at: ISO timestamp for the next retry attempt
                (already backoff-computed by the caller).
            from_admission_state: Admission-state guard (default
                ``'done'`` for legacy ``fail_job`` callers; Phase 4
                callers operating on a canonical active job pass
                ``'active'``). The job is transitioned to
                ``'queued'`` only if this guard matches.

        Returns:
            The updated ``JobItem`` after the UPDATE commits, or
            ``None`` if no row matched — i.e. the job does not
            exist, its admission_state is no longer ``from_admission_state``
            (concurrent ``done`` / ``dead`` transition), or its
            ``retry_count`` has already reached ``max_retries``.
            Callers treat ``None`` uniformly as "skip retry".
        """
        with SQLModelSession(self.engine) as session:
            # Atomic guarded UPDATE. ``retry_count = retry_count + 1``
            # is a SQL expression (not a Python read-then-add), so the
            # increment happens server-side and is not subject to a
            # read-modify-write race. The SQL guard is what makes
            # concurrent retries safe: after the first writer
            # commits, the row's status is ``'pending'`` and the
            # second writer's UPDATE matches zero rows.
            #
            # Phase 4 cleanup: the guard now lives on
            # ``admission_state`` (the queue-proxy authority per
            # Plan §3.1). The ``failed_at IS NOT NULL`` predicate
            # restores the pre-Phase-4 ``status='failed'`` semantics:
            # ``admission_state='done'`` covers completed, cancelled,
            # AND failed jobs, but only failed jobs carry the
            # ``failed_at`` timestamp and are retryable.
            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.job_id == job_id)
                .where(JobItem.admission_state == from_admission_state)
                .where(JobItem.failed_at.isnot(None))
                .where(JobItem.retry_count < max_retries)
                .values(
                    # Phase 4 cleanup: ``status`` is no longer
                    # written (admission_state is the sole
                    # authority). admission_state moves to QUEUED
                    # directly.
                    admission_state=AdmissionState.QUEUED.value,
                    # Phase 7c: clear ``terminal_reason`` so a
                    # retried-failed job doesn't leak the previous
                    # ``'failed'`` discriminator into its ``queued``
                    # lifetime (which would surface via ``JobResponse``
                    # until the next failure resets it).
                    terminal_reason=None,
                    retry_count=JobItem.retry_count + 1,
                    next_retry_at=next_retry_at,
                    failed_at=None,
                )
            )
            result = session.exec(stmt)
            session.commit()

            if result.rowcount == 0:
                # UPDATE matched no rows. Three possibilities, all
                # indistinguishable from the UPDATE alone — and all
                # collapse to "no-op, do not retry":
                #   (a) ``job_id`` doesn't exist at all,
                #   (b) the job exists but its status is no longer
                #       ``'failed'`` (concurrent ``CANCELLED`` /
                #       ``DEAD_LETTER`` transition),
                #   (c) the job exists but ``retry_count >= max_retries``
                #       (already at the cap).
                # The caller treats ``None`` uniformly as "skip retry",
                # so no further disambiguation is required here.
                logger.debug(
                    "atomic_retry no-op for %s (missing, concurrent "
                    "transition, or retry_count at cap)",
                    job_id,
                )
                return None

            # Re-read the row to return a fully-populated ``JobItem``
            # (mirrors ``atomic_transition`` / ``start_job``).
            job = session.get(JobItem, job_id)
            if job is None:
                # Vanishingly unlikely race: row was deleted between
                # the UPDATE and the SELECT. Preserve the "return None
                # for missing job" contract rather than raising.
                return None

            logger.info(
                "Job retry scheduled: %s | retry_count=%s | next_retry_at=%s",
                job_id,
                job.retry_count,
                next_retry_at,
            )

            return job

    def finalize_active_to_done(
        self,
        job_id: str,
        derived_status: str,
        result_summary: str | None = None,
        error_message: str | None = None,
        terminal_reason: str | None = None,
    ) -> JobItem | None:
        """Phase 4 cleanup (Job as Queue Proxy): transition ``active → done``.

        This is the low-level building block behind the single
        terminal-write boundary ``JobQueueService._finalize_terminal``
        (Plan §3.2 / §6.1). Phase 4 cleanup makes ``admission_state``
        the sole write authority; the legacy ``status`` column is no
        longer written (Phase 5 drops the column outright).

        Single guarded UPDATE::

            UPDATE job_queue_items
            SET admission_state = 'done',
                terminal_reason  = :terminal_reason
            WHERE job_id = :job_id
              AND admission_state = 'active'
            RETURNING *

        The ``admission_state = 'active'`` predicate is the race-safety
        guard: a concurrent writer that flipped the job out of ACTIVE
        (e.g. concurrent CANCELLED via ``_terminate_instance_db_sync``)
        sees rowcount=0 and we no-op. Mirrors the gold-template
        ``atomic_transition`` pattern, but the canonical column is now
        ``admission_state`` and ``status`` is no longer co-moved.

        Args:
            job_id: The job to finalize.
            derived_status: Caller's terminal-spelling indicator
                (COMPLETED → 'completed', ERROR/FAILED → 'failed',
                TERMINATED → 'cancelled'). Retained for logging /
                observability but no longer written to the DB.
            result_summary: Filled for COMPLETED; ``None`` is acceptable
                for ERROR/TERMINATED (the caller can pass ``None`` to
                keep the prior value, or pass an explicit string to
                overwrite).
            error_message: Filled for ERROR/TERMINATED; same rules as
                ``result_summary``.
            terminal_reason: Phase 7c — records HOW the job terminated
                (``"completed"`` / ``"failed"`` / ``"cancelled"`` /
                ``"aborted"``). ``None`` means "no opinion" — the
                column keeps its prior value. The caller
                (``_finalize_terminal``) is responsible for deriving
                the right value; this method does NOT infer one from
                ``derived_status`` so a misuse can't write
                ``"cancelled"`` for a natural completion.

        Returns:
            The updated ``JobItem`` after the UPDATE commits, or
            ``None`` if no row matched — i.e. the job does not exist
            or its ``admission_state`` is no longer ``'active'``
            (concurrent terminal transition).
        """
        now = datetime.now(timezone.utc).isoformat()
        # Build SET clause dynamically — only ``admission_state`` and
        # (Phase 7c) ``terminal_reason`` are written here. The
        # remaining terminal-side fields (``completed_at``,
        # ``cancelled_at``, ``result_summary``, ``error_message``)
        # live on the Instance; the JobItem mirror columns were
        # dropped in Phase 5 so they cannot be targeted by this
        # UPDATE.
        #
        # Phase 4 cleanup: ``status`` is no longer written here
        # (admission_state is the sole authority). The
        # ``derived_status`` parameter is retained for the caller's
        # logging / observability (it tells us WHICH terminal path
        # fired — COMPLETED, FAILED, CANCELLED) but no longer
        # participates in the SQL write.
        set_values: dict[str, Any] = {
            "admission_state": AdmissionState.DONE.value,
        }
        # Phase 7c: only set terminal_reason when the caller provided
        # an explicit value. ``None`` means "don't touch the column"
        # (backward-compat for callers that haven't been migrated yet
        # — pre-7c rows keep their NULL).
        if terminal_reason is not None:
            set_values["terminal_reason"] = terminal_reason
        # failed_at stamp (paused-race amendment, 2026-08-25): mirror
        # of the observer's Step-1 stamp. The reconciler's alive-
        # instance guard suppressed the only other live writer of
        # ``failed_at``; a ``terminal_reason='failed'`` finalize must
        # stamp it so ``atomic_retry`` (which requires
        # ``failed_at IS NOT NULL``) accepts the row. FAILED only —
        # 'completed'/'cancelled'/'aborted' finalizes keep NULL
        # (not retryable).
        if terminal_reason == "failed":
            set_values["failed_at"] = now

        with SQLModelSession(self.engine) as session:
            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.job_id == job_id)
                # Phase 4: admission_state is the authoritative guard.
                .where(JobItem.admission_state == AdmissionState.ACTIVE.value)
                .values(**set_values)
            )
            result = session.exec(stmt)
            session.commit()

            if result.rowcount == 0:
                # Two possibilities: job doesn't exist, or it already
                # left ACTIVE (concurrent terminal transition).
                # Disambiguate via follow-up SELECT.
                existing = session.get(JobItem, job_id)
                if existing is None:
                    logger.debug(
                        "finalize_active_to_done: job %s not found", job_id
                    )
                    return None
                logger.debug(
                    "finalize_active_to_done: job %s no-op "
                    "(admission_state=%s, expected 'active')",
                    job_id,
                    existing.admission_state,
                )
                return None

            # Re-read to return a fully-populated JobItem.
            job = session.get(JobItem, job_id)
            if job is None:
                return None
            logger.info(
                "Job finalized (active → done): %s | status=%s | admission_state=done",
                job_id,
                derived_status,
            )
            return job

    # --------------------------------------------------------
    # Inline mirror terminal writer — task_processor on_success
    # --------------------------------------------------------
    #
    # Fix B (2026-09-02, drift-history-and-constitution.md §4):
    # the inline idempotent mirror transition that retires f2's
    # mirror slice. Called from ``ProcessMessageProcessor.on_success``
    # immediately after ``TaskRepository.complete_task`` returns the
    # just-completed Task — the message-mirror JobItem reaches
    # ``admission_state='done'`` at the true event time (T0) instead
    # of waiting for the f-sweep's 300s polling window (the source of
    # Incident B's 7-hour lag).
    #
    # Scope discipline: ONLY ``job_type == "message"`` JobItems get
    # this treatment. Mission (task-type) jobs keep their existing
    # bus-gated finalize (``_finalize_terminal`` after the parent's
    # subtree drains); the inline transition is structurally wrong
    # for missions because it bypasses the wait-for-children contract.
    #
    # The census notes 8 legacy writers bypass ``validate_transition``;
    # this new writer goes through the legal-transition machinery
    # (``job_state_machine.validate_transition``) BEFORE issuing the
    # SQL guard. The transition is recorded as a registered authority
    # in ``KNOWN_ADMISSION_STATE_WRITERS`` (Phase 0 census gate).
    #
    # Idempotency / race-safety contract:
    #
    #   * rowcount == 0 → silent no-op (the row is already terminal
    #     OR is a non-message JobItem OR doesn't exist). The caller
    #     must treat ``None`` as "we did not win the race — that's
    #     fine, somebody else did".
    #   * The SQL guard is ``admission_state IN ('queued','active')``
    #     so the inline transition is race-safe against:
    #       - the observer's Step-2 ``_finalize_job_db_sync``,
    #       - ``reconcile_terminal_task`` (Step 4 post-commit),
    #       - the instance-terminal cascade (``_terminate_instance_db_sync``),
    #       - ``force_finalize_orphan`` (legacy reaper),
    #       - and f2's pre-retirement path.
    #     Whichever writer wins the SQL guard, the others see rowcount
    #     == 0 and no-op — exactly one ``active → done`` transition
    #     per row, ever. The post-Fix-B inline transition makes the
    #     single winner race WIN-at-T0 instead of at-f-sweep-time.

    def finalize_mirror_job_at_completion(
        self,
        job_id: str | None,
    ) -> JobItem | None:
        """Fix B — inline idempotent mirror transition.

        For ``job_type == 'message'`` JobItems, transitions
        ``admission_state IN ('queued','active','paused') → 'done'`` with
        ``terminal_reason='completed'``. ``terminal_reason`` is the only
        mirror-side stamp because ``completed_at`` was removed from the
        JobItem model. Race-safe: rowcount == 0 is a silent no-op.

        Scope discipline: only message-type JobItems are transitioned.
        For task-type JobItems (missions), ``None`` is returned and
        the caller MUST keep the existing bus-gated finalize path —
        missions cannot be finalized at T0 because their driving Task
        may have live children that must drain first (Mechanism B
        in the f-sweep design).

        Args:
            job_id: The JobItem's primary key (== ``Task.work_id`` per
                the Fix A linkage contract). ``None`` returns
                ``None`` — there is no JobItem to look up.

        Returns:
            The updated ``JobItem`` after the UPDATE commits, or
            ``None`` if no row was matched (job missing, non-message
            job_type, or already-terminal). The method NEVER raises
            on race-loss — race-safety is the core property.

        Notes:
            Validates the transition through
            ``job_state_machine.validate_transition`` BEFORE the
            SQL guard (``(active, done)`` and ``(queued, done)`` are
            both legal per the 4-value admission vocabulary in
            ``daemon/services/job_state_machine.py:53-62``). The
            Python pre-check is a fail-fast that surfaces programming
            errors; the SQL ``admission_state IN (...)`` predicate
            remains the authoritative race-safety boundary.

            Registered in ``KNOWN_ADMISSION_STATE_WRITERS`` as
            ``"daemon/repositories/job_queue/repository.py:finalize_mirror_job_at_completion"``
            — Phase 0 census gate enforces the registration.
        """
        if job_id is None:
            return None

        # Lazy import — the state-machine module imports the model
        # which imports sqlmodel; the existing ``atomic_transition``
        # uses the same lazy pattern to avoid the cycle.
        from daemon.services.job_state_machine import job_state_machine

        with SQLModelSession(self.engine) as session:
            # Read first to honor the SCOPE DISCIPLINE (only
            # message-type) and to capture the current admission_state
            # for the validate_transition pre-check. A row that is
            # already terminal short-circuits here (no-op) without
            # touching the SQL guard — same race-safe shape as
            # ``finalize_active_to_done``.
            job = session.get(JobItem, job_id)
            if job is None:
                return None
            if job.job_type != "message":
                # Scope discipline: missions keep their bus-gated
                # finalize. The Task completed but the JobItem
                # mirror is NOT inline-transitioned here; the
                # observer's existing path handles it via
                # ``_finalize_terminal`` after subtree drain.
                logger.debug(
                    f"finalize_mirror_job_at_completion: job "
                    f"{job_id[:8]}... is job_type={job.job_type!r}, "
                    f"NOT message — leaving to bus-gated finalize "
                    f"(scope discipline)"
                )
                return None
            current_admission = job.admission_state
            # Short-circuit on already-terminal states BEFORE
            # ``validate_transition``: ``(dead, done)`` is an illegal
            # transition per the state-machine vocabulary, so calling
            # ``validate_transition`` on a DEAD row would raise
            # ``InvalidTransitionError`` — which would defeat the
            # race-safety contract. The short-circuit is the
            # race-loss-safe path; ``validate_transition`` only runs
            # on rows that need it.
            if current_admission in (
                AdmissionState.DONE.value,
                AdmissionState.DEAD.value,
            ):
                logger.debug(
                    f"finalize_mirror_job_at_completion: job "
                    f"{job_id[:8]}... already terminal "
                    f"(admission_state={current_admission!r}) — "
                    f"silent no-op (race-loss is benign)"
                )
                return None
            # Pre-check legal transition. ``(queued, done)`` and
            # ``(active, done)`` are both enumerated in
            # ``VALID_TRANSITIONS``; a residual non-canonical
            # ``paused`` spelling is normalized to the active branch
            # for the same defensive symmetry used by the observer.
            transition_source = current_admission
            if transition_source == "paused":
                transition_source = AdmissionState.ACTIVE.value
            job_state_machine.validate_transition(
                transition_source,
                AdmissionState.DONE.value,
                job_id=job_id,
            )

            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.job_id == job_id)
                # The SQL guard is the authoritative race-safety
                # boundary. The Python pre-check above is fail-fast
                # for programming errors; the SQL ``IN`` predicate
                # is what protects against the concurrent writers
                # enumerated in the docstring.
                .where(
                    JobItem.admission_state.in_([
                        AdmissionState.QUEUED.value,
                        AdmissionState.ACTIVE.value,
                        # Residual legacy/drift rows may still carry the
                        # non-canonical ``paused`` spelling.  The observer
                        # already includes this defensive member.
                        "paused",
                    ])
                )
                # The ``completed_at`` column was dropped from the
                # model in Phase B; the stamp lives on the Instance
                # row. Mirror-side stamp is ``terminal_reason='completed'``
                # only — matches the spec's "organic-style terminal_reason"
                # requirement and the pre-Fix-B ``_pattern_f_finalize_done``
                # shape (``result_summary`` is no longer on JobItem).
                .values(
                    admission_state=AdmissionState.DONE.value,
                    terminal_reason="completed",
                )
            )
            result = session.exec(stmt)
            # F1 (joblock-leak fix): atomic same-commit lock release.
            # Mirrors the R8 pattern: the in-transaction job-keyed
            # SELECT+DELETE release inside ``_finalize_job_db_sync``
            # — the inline ``SELECT + DELETE`` rides the SAME
            # ``session.commit()`` as the JobItem UPDATE so a
            # process crash between the JobItem transition and the
            # lock release cannot orphan the lock (which is the
            # root-cause seam of the 7807e521 event-keying family
            # the Fix-B inline writer previously delegated to).
            # Without the same-commit release, the observer's
            # ``_process_event`` -> ``_finalize_job_db_sync`` is
            # the only path that releases locks for inline-mirror
            # finalized rows, and it never fires when the Fix-B
            # inline writer wins the SQL guard race (the bus
            # never publishes a terminal event for an already-
            # terminal row). The release is scoped to the job's
            # OWN ``job_id`` (W1 job-scoped release — NOT
            # instance-wide: a sibling concurrent job's lock or a
            # post-revive successor's lock on the same instance MUST
            # survive this finalize; canonical job-keyed shape is
            # ``LockRepository.release_by_job``). ``job_id`` alone is
            # the scoping key — not the full ``(project_id,
            # queue_id, job_id)`` triple — because
            # ``JobItem.project_id``/``queue_id`` are nullable
            # (virtual jobs); keying the DELETE on them could
            # silently no-op and resurrect the F1 leak class.
            # ``JobLock.job_id`` is a UUID-minted, indexed,
            # non-nullable column, so job_id alone uniquely
            # identifies the job's own lock rows. The release is
            # idempotent — a second concurrent writer sees
            # ``rowcount == 0`` on the DELETE.
            #
            # Benign no-op on race loss: the DELETE is
            # staged and committed alongside the JobItem UPDATE
            # regardless of who wins the SQL guard race. If a
            # concurrent writer (observer's ``_finalize_job_db_sync``
            # or ``_terminate_instance_db_sync``) already
            # transitioned the JobItem, our UPDATE ``rowcount == 0``
            # (logged below as a DEBUG no-op), but the lock DELETE
            # still commits. That is a benign no-op on race loss — the
            # second DELETE returns ``rowcount == 0`` against an
            # already-empty slot, no observable effect.
            locks_released = 0
            instance_id_for_release = (
                job.instance_id if job is not None else None
            )
            if (
                instance_id_for_release is not None
                and instance_id_for_release != ""
            ):
                # W1: job-scoped — releases ONLY this job's own lock
                # rows (the guard above is kept solely to preserve
                # the base behavior for virtual-job rows, which hold
                # no per-queue lock).
                lock_stmt = select(JobLock).where(
                    JobLock.job_id == job_id
                )
                locks_to_release = list(session.exec(lock_stmt).all())
                for lock in locks_to_release:
                    session.delete(lock)
                locks_released = len(locks_to_release)
            session.commit()

            if result.rowcount == 0:
                # Concurrent writer beat us to the JobItem
                # transition. The SQL guard saw a non-{queued,active}
                # state on commit — most likely the observer's
                # ``_finalize_job_db_sync`` or
                # ``_terminate_instance_db_sync``. The lock DELETE
                # above is a benign no-op on race loss
                # (the other writer already released the same lock);
                # we still return ``None`` because our JobItem UPDATE
                # was a no-op.
                logger.debug(
                    f"finalize_mirror_job_at_completion: job "
                    f"{job_id[:8]}... — SQL guard lost the race "
                    f"(rowcount=0; concurrent writer won; benign "
                    f"no-op on race loss — DELETE returned 0 rows; "
                    f"the winning writer already released the lock)"
                )
                return None

            # Re-read to return a fully-populated JobItem AND to
            # surface the freshly-stamped terminal_reason for the
            # caller's logging path.
            job_after = session.get(JobItem, job_id)
            if job_after is None:
                return None
            logger.info(
                f"Fix B: mirror JobItem finalized (inline) "
                f"{job_id[:8]}... admission_state={current_admission}→done "
                f"terminal_reason=completed "
                f"(instance={job_after.instance_id[:8] if job_after.instance_id else '?'}...)"
                f" locks_released={locks_released}"
            )
            return job_after

    # --------------------------------------------------------
    # F-1 bounded terminal-message-mirror backstop
    # --------------------------------------------------------
    #
    # The inline writer is the event-time owner, but a process can die
    # after Task completion and before the writer is reached (or the
    # writer can soft-fail during the cutover-to-deploy window).  This
    # leg is intentionally un-aged: every ACTIVE message mirror whose
    # linked Task is terminal is reconciled on the periodic cadence.
    # The receipt follows the Task; the mirror is not a second source
    # of task outcome semantics.
    #
    # The candidate scan is deliberately limited to non-deleted rows,
    # and each guarded UPDATE owns its full transition semantics.  The
    # deliberate standalone guards keep the shared primitive deferred
    # to the ledger rather than introducing a new write path here.
    #
    # Registered in ``KNOWN_ADMISSION_STATE_WRITERS`` as
    # ``"daemon/repositories/job_queue/repository.py:reconcile_terminal_message_mirrors"``.

    def reconcile_terminal_message_mirrors(
        self,
        *,
        task_repository: Any,
    ) -> list["_ReapedTerminalMessageMirror"]:
        """Bounded F-1 backstop for missed inline mirror finalization.

        A message JobItem is a receipt for its linked Task.  Once that
        Task reaches a terminal state, the receipt must follow it even
        if the process crashed between the Task commit and the inline
        ``done`` write.  Unlike the one-time legacy zombie reap, this
        leg has no age bound: it is the permanent loss-recovery seam
        for cutover stragglers and future soft-fail windows.

        The scan is bounded to non-deleted ACTIVE message mirrors.  A
        candidate is considered only when ``get_by_work_id`` returns a
        Task in ``COMPLETED``, ``FAILED`` or ``CANCELLED``; absent and
        live Tasks are deliberately skipped.  The same guarded
        ``admission_state='active'`` UPDATE and
        ``job_state_machine.validate_transition`` pre-check used by
        the other terminal writers apply here.  Returned records are
        detached snapshots, so callers can safely audit them after the
        session closes.

        Args:
            task_repository: A ``TaskRepository`` (or duck type) exposing
                ``get_by_work_id(work_id) -> Task | None``.  ``None`` is
                rejected because the terminal-task dimension is required.

        Returns:
            A list of detached terminal-message-mirror snapshots.  A
            second call is naturally empty because every matched row
            is moved to ``done`` and the SQL guard rejects a repeat
            update.
        """
        if task_repository is None:
            raise ValueError(
                "reconcile_terminal_message_mirrors: task_repository is "
                "required (terminal-task dimension)"
            )

        from daemon.repositories.task.models import TaskStatus
        from daemon.services.job_state_machine import job_state_machine

        terminal_task_statuses: frozenset[str] = frozenset({
            TaskStatus.COMPLETED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
        })

        reconciled: list[_ReapedTerminalMessageMirror] = []

        with SQLModelSession(self.engine) as session:
            # No created_at predicate is intentional: F-1 covers
            # both legacy rows and rows created during/after cutover.
            stmt = (
                select(JobItem)
                .where(JobItem.job_type == "message")
                # F-1 covers ALL pre-terminal admission states: a mirror
                # whose linked Task is terminal should follow it regardless
                # of where in the dequeue lifecycle the mirror is stuck.
                # The inline writer's IN-list at :1858-1866 already admits
                # ``{queued, active, paused}``; the backstop scan must
                # look at the same set, otherwise a ``queued`` row found
                # by the scan hits ``rowcount == 0`` and never
                # reconciles. ``(queued, done)`` is a legal transition
                # per ``VALID_TRANSITIONS``; ``paused`` is normalized to
                # the active branch for ``validate_transition`` exactly
                # as the inline writer does below.
                .where(
                    JobItem.admission_state.in_([
                        AdmissionState.QUEUED.value,
                        AdmissionState.ACTIVE.value,
                        "paused",
                    ])
                )
                # Soft-deleted mirrors are audit records, not live
                # work; only a non-deleted row is eligible for repair.
                .where(JobItem.deleted_at.is_(None))
                .order_by(JobItem.created_at.asc())
            )
            try:
                candidates = list(session.exec(stmt))
            except Exception as scan_err:
                logger.error(
                    "reconcile_terminal_message_mirrors: candidate scan "
                    "failed (%s); skipping this cycle",
                    scan_err,
                    exc_info=True,
                )
                return []

            for candidate in candidates:
                job_id = candidate.job_id
                task = None
                task_id: str | None = None
                try:
                    task = task_repository.get_by_work_id(job_id)
                    task_id = getattr(task, "id", None)
                except Exception as task_err:
                    logger.warning(
                        "reconcile_terminal_message_mirrors: Task lookup "
                        "failed for job %s... task_id=%s (%s); "
                        "continuing with remaining rows",
                        job_id[:8], task_id, task_err,
                        exc_info=True,
                    )
                    continue

                if task is None or (
                    getattr(task, "status", None) not in terminal_task_statuses
                ):
                    continue
                task_status = getattr(task, "status", "unknown")

                # A legacy/drift row can still carry the non-canonical
                # ``paused`` admission spelling.  Normalize it to the
                # active branch for the formal transition check while
                # retaining the SQL guard's observer symmetry. A
                # ``queued`` row's true source state is ``queued`` —
                # ``(queued, done)`` is enumerated in
                # ``VALID_TRANSITIONS`` and is the legitimate Fix B
                # transition used by ``finalize_mirror_job_at_completion``
                # when a Task completes before dispatch promote.
                source_state = getattr(candidate, "admission_state", None)
                transition_source = source_state
                if transition_source == "paused":
                    transition_source = AdmissionState.ACTIVE.value
                job_state_machine.validate_transition(
                    transition_source,
                    AdmissionState.DONE.value,
                    job_id=job_id,
                )

                update_stmt = (
                    sqlmodel_update(JobItem)
                    .where(JobItem.job_id == job_id)
                    # The SQL guard mirrors the inline writer's IN-list
                    # exactly: ``{queued, active, paused}``. A
                    # ``queued`` row discovered by the widened scan must
                    # be admitted by the guard or ``rowcount == 0``
                    # would silently no-op the recovery.
                    # ``paused`` stays as a non-canonical defensive
                    # member for residual legacy/drift rows.
                    .where(
                        JobItem.admission_state.in_([
                            AdmissionState.QUEUED.value,
                            AdmissionState.ACTIVE.value,
                            "paused",
                        ])
                    )
                    .values(
                        admission_state=AdmissionState.DONE.value,
                        terminal_reason="completed",
                    )
                )
                # F1 (joblock-leak fix, backstop variant): atomic
                # same-commit lock release mirrors the inline writer
                # and R8 — the in-transaction job-keyed SELECT+DELETE
                # release inside ``_finalize_job_db_sync``.
                # The lock release rides the SAME ``session.commit()``
                # as the JobItem UPDATE so a process crash between
                # the JobItem transition and the lock release cannot
                # orphan the lock. Scoped to the job's OWN
                # ``job_id`` (W1 job-scoped release — NOT
                # instance-wide: a sibling concurrent job's lock or
                # a post-revive successor's lock on the same
                # instance MUST survive this reconcile; canonical
                # job-keyed shape is
                # ``LockRepository.release_by_job``; ``job_id``
                # alone because the ``JobItem`` partition keys are
                # nullable). Idempotent
                # — concurrent writers see ``rowcount == 0`` on the
                # DELETE.
                #
                # Benign no-op on race loss: the DELETE is
                # staged and committed alongside the JobItem UPDATE
                # regardless of who wins the SQL guard race. If a
                # concurrent writer (``_finalize_job_db_sync`` /
                # ``_terminate_instance_db_sync``) already
                # transitioned the JobItem, our UPDATE ``rowcount ==
                # 0`` (logged below as a DEBUG no-op), but the lock
                # DELETE still commits. That is a benign no-op on race
                # loss — the second DELETE returns ``rowcount == 0``
                # against an already-empty slot, no observable effect.
                locks_released = 0
                instance_id_for_release = (
                    getattr(candidate, "instance_id", None)
                )
                if (
                    instance_id_for_release is not None
                    and instance_id_for_release != ""
                ):
                    # W1: job-scoped — releases ONLY this job's own
                    # lock rows (the guard above is kept solely to
                    # preserve the base behavior for virtual-job
                    # rows, which hold no per-queue lock).
                    lock_stmt = select(JobLock).where(
                        JobLock.job_id == job_id
                    )
                    locks_to_release = list(
                        session.exec(lock_stmt).all()
                    )
                    for lock in locks_to_release:
                        session.delete(lock)
                    locks_released = len(locks_to_release)
                try:
                    result = session.exec(update_stmt)
                    session.commit()
                except Exception as write_err:
                    # A transient DB error on this row must not abort
                    # the remaining backstop candidates.  Roll back the
                    # failed transaction before continuing.
                    try:
                        session.rollback()
                    except Exception:
                        pass
                    logger.warning(
                        "reconcile_terminal_message_mirrors: write failed "
                        "for job %s... task_id=%s (%s); continuing with "
                        "remaining rows",
                        job_id[:8], task_id, write_err,
                        exc_info=True,
                    )
                    continue

                if result.rowcount == 0:
                    # Concurrent writer beat us to the JobItem
                    # transition. The lock DELETE above is a benign
                    # double-release on race loss (the other writer
                    # already released the same lock); we still
                    # ``continue`` because our JobItem UPDATE was a
                    # no-op.
                    logger.debug(
                        "reconcile_terminal_message_mirrors: job %s... "
                        "SQL guard lost the race; benign no-op on "
                        "race loss (DELETE returned 0 rows; the "
                        "winning writer already released the lock)",
                        job_id[:8],
                    )
                    continue

                refreshed = session.get(JobItem, job_id)
                if refreshed is None:
                    continue
                logger.info(
                    "reconcile_terminal_message_mirrors: message mirror "
                    "job %s... admission_state=%s→done "
                    "terminal_task=%s terminal_reason=completed "
                    "locks_released=%d",
                    job_id[:8], source_state, task_status, locks_released,
                )
                reconciled.append(_ReapedTerminalMessageMirror(
                    job_id=refreshed.job_id,
                    instance_id=refreshed.instance_id,
                    admission_state=refreshed.admission_state,
                    terminal_reason=refreshed.terminal_reason,
                ))

        return reconciled

    # --------------------------------------------------------
    # Fix B legacy zombie mirror reap — one-time reconciliation
    # --------------------------------------------------------
    #
    # Retire the 3 pre-Fix-B legacy zombie ACTIVE message JobItems
    # whose instances are dead/gone and whose driving Tasks are
    # absent or terminal — the rows the inline T0 writer
    # (``finalize_mirror_job_at_completion``) cannot reach because
    # no Task will ever fire ``complete_task`` on them again.
    #
    # **D2-exempt — legacy one-time reconciliation, NOT a load-bearing
    # correctness sweep.** Once the 3 rows are gone, the predicate
    # never matches again (forward rows have ``created_at >= now()``
    # which is past the ``LEGACY_MIRROR_ZOMBIE_CUTOVER_ISO`` bound).
    # Future operators may add NEW terminal_reason values via the
    # Phase 2 StrEnum work — ``'orphan_retired'`` is one of those.
    # See ``docs/job-task-system.md`` §8.1 for the disposition.
    #
    # Idempotency is structural: once reaped, a row no longer has
    # ``admission_state='active'`` and the SQL guard rejects any
    # subsequent match. The second call is naturally a no-op; no
    # marker column needed.
    #
    # Race-safety: same guarded UPDATE shape as the inline writer.
    # The SQL predicate ``admission_state='active'`` is the
    # authoritative race-safety boundary — concurrent writers
    # (the observer, the cascade, ``force_finalize_orphan``) that
    # already moved the row out of ACTIVE see ``rowcount == 0``
    # and no-op.
    #
    # Registered in ``KNOWN_ADMISSION_STATE_WRITERS`` as
    # ``"daemon/repositories/job_queue/repository.py:reap_legacy_mirror_zombies"``
    # — Phase 0 census gate enforces the registration.

    # Notify carve-out (engine phase, Shape (b) §2 site 3 — EXEMPT from
    # the terminal-write notify contract; see
    # watch-notification-reliability/architecture-recommendation.md):
    # this D2-exempt one-time cutover reap (≤3 legacy rows) writes
    # ``terminal_reason='orphan_retired'``, which is NOT in
    # ``_TERMINAL_STATUSES`` — firing the canonical notify here would
    # require a misrepresenting token, so the site is classified
    # ``exempt`` in the terminal-write census
    # (tests/job_queue/test_terminal_write_census.py) instead of
    # hooked.
    def reap_legacy_mirror_zombies(
        self,
        *,
        task_repository: Any,
        instance_repository: Any,
    ) -> list["_ReapedLegacyZombie"]:
        """Fix B — one-time reconciliation reap for the 3 pre-Fix-B
        legacy zombie ACTIVE message JobItems.

        Predicate (ALL must hold — per the leader-decision design):

          * ``job_type == 'message'``
          * ``admission_state == 'active'``
          * ``created_at < LEGACY_MIRROR_ZOMBIE_CUTOVER_ISO``
          * Linked ``instance`` is ``None`` (absent) OR its
            ``status`` is in ``TERMINAL_INSTANCE_STATUSES``.
          * Linked ``task`` (looked up via
            ``task_repository.get_by_work_id(job_id)``) is ``None``
            OR its ``status`` is in
            ``{TaskStatus.COMPLETED.value, TaskStatus.FAILED.value,
              TaskStatus.CANCELLED.value}``.

        For each matching row, issues a guarded conditional
        UPDATE — ``WHERE admission_state='active'`` — that stamps
        ``admission_state='done'`` and
        ``terminal_reason='orphan_retired'`` (the audit-truthful
        stamp; these rows did NOT complete organically). The
        UPDATE goes through ``job_state_machine.validate_transition``
        BEFORE the SQL guard (same shape as
        ``finalize_mirror_job_at_completion``; the example, not
        the bypass class). An INFO log per reaped row carries
        ``job_id`` + the reason for the audit trail.

        Args:
            task_repository: A ``TaskRepository`` (or duck-type)
                exposing ``get_by_work_id(work_id) -> Task | None``.
                Used to evaluate the "linked task is absent or
                terminal" dimension of the predicate. ``None`` is
                rejected — the predicate dimension is required.
            instance_repository: A repository (or duck-type)
                exposing ``get(instance_id) -> Instance | None``.
                Used to evaluate the "linked instance is absent or
                terminal" dimension. ``None`` is rejected.

        Returns:
            The list of reaped ``_ReapedLegacyZombie`` records
            (post-stamp). Each record carries ``job_id``,
            ``instance_id``, ``admission_state``, and
            ``terminal_reason``. The records are detached,
            immutable NamedTuples — they outlive the SQLModel
            session without triggering ``DetachedInstanceError``.
            Naturally empty once the 3 legacy rows are gone —
            the predicate no longer matches forward rows.
        """
        if task_repository is None:
            raise ValueError(
                "reap_legacy_mirror_zombies: task_repository is "
                "required (predicate dimension)"
            )
        if instance_repository is None:
            raise ValueError(
                "reap_legacy_mirror_zombies: instance_repository is "
                "required (predicate dimension)"
            )

        # Lazy imports — the state-machine + status sets live in
        # service / model modules that the repository otherwise
        # doesn't import. The lazy import matches the
        # ``finalize_mirror_job_at_completion`` style above.
        from daemon.services.job_state_machine import job_state_machine
        from daemon.constants import TERMINAL_INSTANCE_STATUSES
        from daemon.repositories.task.models import TaskStatus

        _TERMINAL_TASK_STATUSES: frozenset[str] = frozenset({
            TaskStatus.COMPLETED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
        })

        cutover_iso = LEGACY_MIRROR_ZOMBIE_CUTOVER_ISO

        reaped: list[_ReapedLegacyZombie] = []

        with SQLModelSession(self.engine) as session:
            # SQL-side candidate scan: only message-type, ACTIVE,
            # pre-cutover rows. Instance + task status checks
            # happen in Python (we need cross-system lookups and
            # the cardinality is tiny — bounded by the 3 legacy
            # rows + zero forward matches after cleanup).
            stmt = (
                select(JobItem)
                .where(JobItem.job_type == "message")
                .where(
                    JobItem.admission_state == AdmissionState.ACTIVE.value
                )
                .where(JobItem.created_at < cutover_iso)
                # Soft-deleted mirrors are audit-only: the reap and
                # the F-1 backstop both require this predicate.
                .where(JobItem.deleted_at.is_(None))
                .order_by(JobItem.created_at.asc())
            )
            try:
                candidates = list(session.exec(stmt))
            except Exception as scan_err:
                logger.error(
                    "reap_legacy_mirror_zombies: candidate scan failed "
                    "(%s); skipping this cycle",
                    scan_err,
                    exc_info=True,
                )
                return []

            if not candidates:
                # Self-extinguishing path — most cycles land here
                # after the 3 zombies are reaped. Single
                # DEBUG-level line keeps the periodic log quiet
                # (this method runs every 300s).
                logger.debug(
                    "reap_legacy_mirror_zombies: no legacy "
                    "candidates (created_at < %s); self-extinguishing",
                    cutover_iso,
                )
                return reaped

            logger.info(
                "reap_legacy_mirror_zombies: scanning %d "
                "candidate message JobItem(s) (created_at < %s)",
                len(candidates),
                cutover_iso,
            )

            # Capture scalar attributes into Python locals before
            # the per-row ``session.get`` returns a (still-bound)
            # ``JobItem`` — the SQLModel session expires attributes
            # on commit by default, so callers that touch the
            # returned instances AFTER the ``with`` block exits
            # would hit ``DetachedInstanceError`` on lazy loads.
            # Snapshotting the fields the caller + audit log need
            # avoids the trap.
            for candidate in candidates:
                job_id = candidate.job_id
                instance_id = candidate.instance_id
                created_at = candidate.created_at
                task_id: str | None = None

                # Dimension 4: linked instance — absent or terminal.
                instance = None
                if instance_id is not None:
                    try:
                        instance = instance_repository.get(instance_id)
                    except Exception as inst_err:
                        # Soft-fail: a transient lookup error on
                        # one row does NOT abort the reap. Skip
                        # the row and log; the next cycle retries.
                        logger.warning(
                            "reap_legacy_mirror_zombies: instance "
                            "lookup failed for job %s... "
                            "instance_id=%s task_id=%s (%s); "
                            "skipping row",
                            job_id[:8],
                            (instance_id or "?"),
                            task_id,
                            inst_err,
                            exc_info=True,
                        )
                        continue
                if instance is not None and (
                    getattr(instance, "status", None)
                    not in TERMINAL_INSTANCE_STATUSES
                ):
                    logger.debug(
                        "reap_legacy_mirror_zombies: job %s... "
                        "skipped — instance %s... alive "
                        "(status=%s)",
                        job_id[:8],
                        (instance_id or "?")[:8],
                        getattr(instance, "status", "?"),
                    )
                    continue

                # Dimension 5: linked task — absent or terminal.
                task = None
                try:
                    task = task_repository.get_by_work_id(job_id)
                    task_id = getattr(task, "id", None)
                except Exception as task_err:
                    logger.warning(
                        "reap_legacy_mirror_zombies: task lookup "
                        "failed for job %s... task_id=%s (%s); "
                        "skipping row",
                        job_id[:8], task_id, task_err,
                        exc_info=True,
                    )
                    continue
                if task is not None and (
                    getattr(task, "status", None)
                    not in _TERMINAL_TASK_STATUSES
                ):
                    logger.debug(
                        "reap_legacy_mirror_zombies: job %s... "
                        "skipped — task %s... non-terminal "
                        "(status=%s); inline writer owns this",
                        job_id[:8],
                        getattr(task, "id", "?"),
                        getattr(task, "status", "?"),
                    )
                    continue

                # Pre-check legal transition (active → done).
                # ``(active, done)`` is enumerated in
                # ``VALID_TRANSITIONS``; this is the same
                # fail-fast the inline writer uses.
                job_state_machine.validate_transition(
                    AdmissionState.ACTIVE.value,
                    AdmissionState.DONE.value,
                    job_id=job_id,
                )

                # Guarded UPDATE — the SQL predicate is the
                # authoritative race-safety boundary.
                update_stmt = (
                    sqlmodel_update(JobItem)
                    .where(JobItem.job_id == job_id)
                    .where(
                        JobItem.admission_state
                        == AdmissionState.ACTIVE.value
                    )
                    .values(
                        admission_state=AdmissionState.DONE.value,
                        terminal_reason="orphan_retired",
                    )
                )
                result = session.exec(update_stmt)
                # Per-row commit so the next iteration sees the
                # freshly-stamped terminal_reason on a re-read
                # AND a concurrent reader (the observer) sees the
                # row's new state immediately. Single
                # transaction-per-row keeps race-loss clean: if a
                # concurrent writer flips the row first, our
                # ``WHERE admission_state='active'`` predicate
                # sees ``rowcount == 0`` and we no-op.
                session.commit()

                if result.rowcount == 0:
                    logger.debug(
                        "reap_legacy_mirror_zombies: job %s... "
                        "SQL guard lost the race (concurrent "
                        "writer flipped out of active first); "
                        "no-op",
                        job_id[:8],
                    )
                    continue

                # Snapshot the audit fields BEFORE the next
                # ``session.commit()`` expires attributes on the
                # returned JobItem. The instance is detached
                # after the ``with`` block exits.
                instance_state = (
                    getattr(instance, "status", "absent")
                    if instance is not None
                    else "absent"
                )
                task_state = (
                    getattr(task, "status", "absent")
                    if task is not None
                    else "absent"
                )
                created_at_short = (created_at or "")[:19]
                logger.info(
                    f"Fix B legacy zombie reap: job "
                    f"{job_id[:8]}... reaped "
                    f"(admission_state=active→done, "
                    f"terminal_reason='orphan_retired', "
                    f"instance={instance_state}, task={task_state}, "
                    f"created_at={created_at_short})"
                )
                # Re-read for the audit-log + return value. The
                # attributes we need (``job_id``,
                # ``admission_state``, ``terminal_reason``,
                # ``instance_id``) are populated eagerly here
                # before any subsequent commit expires them.
                refreshed = session.get(JobItem, job_id)
                if refreshed is None:
                    continue
                # Snapshot into the reaped list BEFORE the
                # per-row commit expires any future accesses.
                # We replace the SQLModel ORM instance with a
                # small immutable NamedTuple so callers can read
                # the fields without triggering lazy loads (and
                # without ``DetachedInstanceError``).
                reaped.append(_ReapedLegacyZombie(
                    job_id=refreshed.job_id,
                    instance_id=refreshed.instance_id,
                    admission_state=refreshed.admission_state,
                    terminal_reason=refreshed.terminal_reason,
                ))

        return reaped

    # --------------------------------------------------------
    # UPDATE
    # --------------------------------------------------------

    def update(self, job_id: str, **updates) -> JobItem | None:
        """Update a job's fields.

        Defense-in-depth guard: callers must NOT pass ``status=`` here.
        Status changes are routed through :meth:`atomic_transition`
        (and its convenience wrappers ``start_job`` /
        ``start_job_atomic`` / ``complete_job`` / ``fail_job`` /
        ``cancel_job`` / ``terminate_job``) so the SQL-level
        ``WHERE status = :from_status`` guard prevents concurrent
        clobbering of terminal statuses. Bypassing that path by
        writing ``status`` directly here would reintroduce the very
        race the atomic-transition fix was designed to eliminate.

        Any field other than ``status`` is updated as a plain ORM
        setattr — these updates are not part of the state-machine
        contract (e.g. ``priority``, ``message``, ``job_metadata``)
        and are safe to write directly. The ``JobItem.version``
        column provides additional cross-process optimistic locking
        for those ORM-flushed writes via SQLAlchemy's
        ``version_id_col`` machinery.

        Args:
            job_id: Job identifier.
            **updates: Fields to update. ``status`` is rejected — use
                :meth:`atomic_transition` (or one of its wrappers)
                instead.

        Returns:
            Updated JobItem if found, None otherwise.

        Raises:
            ValueError: If ``status`` is supplied via ``updates`` (use
                :meth:`atomic_transition` for status changes).
        """
        if "status" in updates:
            raise ValueError(
                "Use atomic_transition for status changes "
                "(see JobRepository.atomic_transition / "
                "start_job_atomic / complete_job / fail_job / "
                "cancel_job / terminate_job)"
            )
        # Phase 4 cleanup: ``admission_state`` is the sole authority.
        # Direct ORM writes to ``admission_state`` would bypass the
        # central transition path (``atomic_transition`` and its
        # wrappers — ``start_job``, ``start_job_atomic_with_lock``,
        # ``finalize_active_to_done``, ``atomic_retry``, ``cancel_job``)
        # and create a row that violates the queued/active/done/dead
        # invariant. Reject the same way ``status`` is rejected.
        if "admission_state" in updates:
            raise ValueError(
                "Use atomic_transition (or its wrappers — "
                "start_job / start_job_atomic_with_lock / "
                "finalize_active_to_done / atomic_retry / cancel_job) "
                "for admission_state changes"
            )

        with SQLModelSession(self.engine) as db_session:
            job = db_session.get(JobItem, job_id)
            if job is None:
                return None

            for key, value in updates.items():
                if hasattr(job, key):
                    setattr(job, key, value)

            db_session.commit()
            db_session.refresh(job)

            return job

    def stamp_message_id(self, job_id: str, message_id: str) -> None:
        """Stamp ``message_id`` onto ``job_queue_items.metadata`` after enqueue.

        Phase 1 of the defer-seam bugfix: ``claim_pending_task`` correlates
        MESSAGE JobItems to their original ``message_id`` via the JSON
        extraction at ``job_queue_items.metadata->>'message_id'`` (PG) /
        ``json_extract(metadata, '$.message_id')`` (SQLite). The extraction
        always returned NULL because the admission path never wrote the
        value, so the cross-system guard could not match active MESSAGE
        JobItems to the corresponding ``message_queue`` row → self-deadlock.

        This method performs a dialect-aware single-statement UPDATE so
        concurrent writers targeting different keys compose correctly
        (mirrors the gold-template pattern in
        ``InstanceRepository.set_metadata``):

        * PostgreSQL: ``COALESCE(metadata, '{}'::jsonb) || jsonb_build_object('message_id', :message_id)``
        * SQLite:     ``json_set(COALESCE(metadata, '{}'), '$.message_id', :message_id)``

        Both branches land the key even when the column is NULL (on PG
        ``NULL::jsonb || …`` would otherwise yield NULL and silently
        drop the stamp — the ``COALESCE`` is the guard, pinned in
        ``tests/postgres/test_skill_revival_pg_dialect.py``).

        No-op when the row does not exist (``rowcount = 0`` is not an
        error; the caller will handle the missing row on the next read).

        Args:
            job_id: Job identifier whose metadata to stamp.
            message_id: Original message_id to correlate against.
        """
        with SQLModelSession(self.engine) as db_session:
            sql_fragment = self._json_set_text_sql(
                "metadata", "message_id", "message_id"
            )
            stmt = text(
                f"UPDATE job_queue_items SET metadata = {sql_fragment} "
                f"WHERE job_id = :job_id"
            )
            db_session.execute(
                stmt,
                {"message_id": message_id, "job_id": job_id},
            )
            db_session.commit()

    def start_job(
        self,
        job_id: str,
        instance_id: str,
    ) -> JobItem | None:
        """Mark a job as processing (started) — atomically.

        Can only be called on PENDING jobs. Uses a single guarded
        ``UPDATE … WHERE job_id = :job_id AND status = 'pending'`` so
        two concurrent callers cannot both succeed: the SQL-level
        status predicate is re-evaluated after the row lock is acquired
        (PostgreSQL EvalPlanQual) or the entire UPDATE is atomic at
        the database level (SQLite), eliminating the TOCTOU race the
        prior ``get()`` + Python check + ORM ``update()`` pattern had
        under PostgreSQL READ COMMITTED.

        Contract (preserved from the pre-fix implementation):
          * Job does not exist → returns ``None``.
          * Job exists but is not PENDING → raises ``ValueError`` with
            message ``"Cannot start job in '<status>' state, must be
            PENDING"``. Two production callers in
            ``job_queue_service.trigger_next_job_sync`` and several
            tests depend on catching this specific exception class
            and message — the fix must not change them.

        Args:
            job_id: Job identifier.
            instance_id: Instance ID that is processing this job.

        Returns:
            Updated ``JobItem`` after the UPDATE commits, or ``None``
            if the job does not exist.

        Raises:
            ValueError: If the job exists but its current status is not
                ``pending`` (a concurrent writer changed it first, or it
                was already started/completed/failed/cancelled).
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        set_values: dict[str, Any] = {
            # Phase 5 cleanup: ``started_at`` was dropped from the
            # JobItem model in Phase B (execution timing now lives on
            # ``Instance``). Only ``admission_state`` and ``instance_id``
            # are written here.
            "admission_state": AdmissionState.ACTIVE.value,
            "instance_id": instance_id,
        }

        with SQLModelSession(self.engine) as session:
            # Single guarded UPDATE: only matches rows that are still
            # QUEUED. PostgreSQL EvalPlanQual re-evaluates the
            # admission_state predicate after the row lock is
            # acquired; SQLite's single-statement UPDATE is atomic at
            # the database level. Either way, two concurrent writers
            # cannot both observe the predicate as true.
            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.job_id == job_id)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .values(**set_values)
            )
            result = session.exec(stmt)
            session.commit()

            if result.rowcount == 0:
                # UPDATE matched no rows. Two possibilities:
                #   (a) the job_id doesn't exist at all, or
                #   (b) the job exists but its admission_state is no
                #       longer QUEUED (concurrent transition).
                #       Disambiguate with a follow-up SELECT — same
                #       session, so we see the post-UPDATE state.
                existing = session.get(JobItem, job_id)
                if existing is None:
                    return None
                raise ValueError(
                    f"Cannot start job in admission_state "
                    f"'{existing.admission_state}', must be 'queued'"
                )

            # Re-read the row to return a fully-populated JobItem
            # instance (mirrors the gold-template `transition_status_if`
            # and the in-file `atomic_transition` approach).
            job = session.get(JobItem, job_id)
            if job is None:
                # Vanishingly unlikely race: row was deleted between
                # the UPDATE and the SELECT. Preserve the "return None
                # for missing job" contract rather than raising.
                return None

            return job

    def start_job_atomic(
        self,
        job_id: str,
        instance_id: str,
    ) -> JobItem | None:
        """Start a job atomically (PENDING -> PROCESSING).

        Note: No deleted_at IS NULL check needed here — defense is at the query level above
        (list_pending_by_project, list_all_pending, list_pending_by_queue all exclude deleted jobs)
        """
        now = datetime.now(timezone.utc).isoformat()
        return self.atomic_transition(
            job_id,
            from_status="pending",
            to_status="processing",
            started_at=now,
            instance_id=instance_id,
        )

    def start_job_atomic_with_lock(
        self,
        job_id: str,
        instance_id: str,
        project_id: str,
        queue_id: str,
        concurrency_limit: int,
    ) -> tuple[JobItem | None, bool]:
        """Atomically acquire a queue lock AND transition PENDING -> PROCESSING
        in a SINGLE transaction.

        B1 Fix (Phase 2 of "Job as Queue Proxy"): the PostgreSQL constraint
        trigger ``trg_job_locks_active_guard`` (installed in
        ``daemon/manager.py::_ensure_postgres_columns``) fires at COMMIT
        of every transaction that INSERTs into ``job_locks``. It requires
        the matching ``job_queue_items.admission_state = 'active' AND
        deleted_at IS NULL`` row to be visible at COMMIT time.

        The pre-fix flow ran two SEPARATE transactions:

            TX-A: ``LockRepository.try_acquire_slot`` — INSERT job_locks
                  → COMMIT (trigger fires here, admission_state='queued' →
                  raises ``integrity_constraint_violation``)
            TX-B: ``JobRepository.start_job_atomic`` — UPDATE admission_state='active'
                  → COMMIT

        Every job start in production hit the trigger at the TX-A commit
        and aborted. This method collapses both writes into one
        ``engine.begin()`` block so the trigger sees both the lock row
        AND the active admission_state at COMMIT.

        Returns:
            Tuple ``(job, lock_acquired)``:

            - ``(JobItem, True)`` — lock acquired AND status transitioned
              PENDING -> PROCESSING. Both writes committed atomically.
            - ``(None, False)`` — no slot was available. Transaction
              rolled back; no rows persisted (no lock, no status change).
            - Raises ``ValueError`` — lock acquired but the status UPDATE
              matched 0 rows (status was no longer PENDING: a concurrent
              ``start_job`` / ``cancel_job`` / etc. changed it first).
              Transaction rolled back so the lock is auto-released — the
              caller does NOT need to release the lock manually.
              Matches the contract of :meth:`start_job` /
              :meth:`start_job_atomic` for "not in PENDING" so callers
              (``_try_start_job``, ``start_job``, ``trigger_next_job_sync``)
              keep their ``except ValueError`` handlers.

        Args:
            job_id: Job identifier.
            instance_id: Pre-generated UUID for the new instance. MUST be
                a fresh value; reused on retry within the same transaction
                is fine because the rollback also discards the lock row.
            project_id: Project owning the queue.
            queue_id: Queue identifier. For the project-based legacy
                path this is the synthesized ``"project:{project_id}"``.
            concurrency_limit: Maximum concurrent jobs allowed on this
                queue (``queue.concurrency_limit``). For the project-based
                legacy path this is ``1``.

        Raises:
            ValueError: If the job exists but its status is not PENDING
                when the UPDATE fires (concurrent transition). The
                transaction — including the lock INSERT — is rolled back
                atomically; no caller cleanup is required.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        dialect = self.engine.dialect.name

        with self.engine.begin() as conn:
            # 1. Atomically claim a slot. Same dialect-branching pattern
            # as ``LockRepository.try_acquire_slot`` — raw ``text()`` so
            # we stay inside the engine.begin() transaction.
            if dialect == "postgresql":
                lock_insert_stmt = text(
                    """
                    INSERT INTO job_locks
                        (lock_id, project_id, queue_id, job_id,
                         instance_id, lock_slot, acquired_at)
                    VALUES
                        (:lock_id, :project_id, :queue_id, :job_id,
                         :instance_id, :slot, :now)
                    ON CONFLICT (project_id, queue_id, lock_slot) DO NOTHING
                    """
                )
            else:
                lock_insert_stmt = text(
                    """
                    INSERT OR IGNORE INTO job_locks
                        (lock_id, project_id, queue_id, job_id,
                         instance_id, lock_slot, acquired_at)
                    VALUES
                        (:lock_id, :project_id, :queue_id, :job_id,
                         :instance_id, :slot, :now)
                    """
                )

            # D7 FIX B: capacity-aware admission. A paused job (instance
            # paused OR its task paused) KEEPS its lock row but does NOT
            # count against concurrency_limit. Admit only when the number
            # of non-paused locks is below the limit. Paused holders
            # retain their slots; new admissions take any free slot
            # (possibly beyond the 0..limit-1 range -> sparse slots).
            #
            # THE BOUND (D7-B, 2026-12-25): the capacity invariant is
            # over the NON-PAUSED HOLDERS, never over the ROW count. The
            # row count per queue can EXCEED ``concurrency_limit`` (a
            # paused holder keeps its row and a new admission takes any
            # free slot -> sparse slots), and a holder that RESUMES
            # re-enters the non-paused count WITHOUT a capacity
            # re-check -> the non-paused holder count can reach
            # ``concurrency_limit + R`` (R = the holders that were paused
            # and have since resumed). ``JobLock``'s docstring states
            # the bound; the resume path that must re-check it is
            # ``InstanceLifecycleService._resume_cascade_db_sync``.
            lock_rows = conn.execute(
                text(
                    "SELECT job_id, instance_id FROM job_locks "
                    "WHERE project_id = :project_id AND queue_id = :queue_id"
                ),
                {"project_id": project_id, "queue_id": queue_id},
            ).fetchall()

            paused_lock_count = 0
            for _job_id, _instance_id in lock_rows:
                _is_paused = False
                if _instance_id:
                    _inst_row = conn.execute(
                        text(
                            "SELECT status FROM instances "
                            "WHERE instance_id = :instance_id"
                        ),
                        {"instance_id": _instance_id},
                    ).first()
                    if _inst_row is not None and _inst_row[0] == "paused":
                        _is_paused = True
                if (not _is_paused) and _job_id:
                    _task_row = conn.execute(
                        text(
                            "SELECT 1 FROM task "
                            "WHERE work_id = :work_id AND status = 'paused' "
                            "LIMIT 1"
                        ),
                        {"work_id": _job_id},
                    ).first()
                    if _task_row is not None:
                        _is_paused = True
                if _is_paused:
                    paused_lock_count += 1

            non_paused_count = len(lock_rows) - paused_lock_count
            if non_paused_count >= concurrency_limit:
                # Capacity full (counting only non-paused work). The
                # paused holders keep their slots; do not admit.
                return None, False

            # Try to insert into any free slot. Existing locks (paused or
            # not) keep their slots; ON CONFLICT DO NOTHING guards races.
            lock_acquired = False
            for slot in range(len(lock_rows) + 1):
                lock_id = str(uuid.uuid4())
                result = conn.execute(
                    lock_insert_stmt,
                    {
                        "lock_id": lock_id,
                        "project_id": project_id,
                        "queue_id": queue_id,
                        "job_id": job_id,
                        "instance_id": instance_id,
                        "slot": slot,
                        "now": now_iso,
                    },
                )
                if (result.rowcount or 0) == 1:
                    lock_acquired = True
                    break

            if not lock_acquired:
                # All probed slots taken. ``engine.begin()`` commits the
                # empty transaction on normal exit (no-op) — caller sees
                # ``(None, False)``.
                return None, False

            # 2. UPDATE job_queue_items in the SAME transaction. The
            # PostgreSQL ``trg_job_locks_active_guard`` trigger fires at
            # COMMIT; because both the lock INSERT and this UPDATE are
            # staged in one transaction, the trigger sees both at COMMIT
            # and accepts the new active state.
            #
            # Raw ``text()`` SQL (not ``sqlmodel_update``) so we share
            # the same transaction handle and can read ``rowcount``
            # directly. Phase 5 cleanup: ``status`` and ``started_at``
            # were dropped from the JobItem model in Phase B —
            # ``admission_state`` is the sole authority (queue-side
            # vocabulary), and execution timing now lives on
            # ``Instance``. The guard moved from the removed ``status``
            # column to ``admission_state`` itself: a job can only
            # start if it's currently ``queued``.
            update_stmt = text(
                """
                UPDATE job_queue_items
                SET admission_state = :admission_state,
                    instance_id = :instance_id
                WHERE job_id = :job_id
                  AND admission_state = :admission_state_guard
                  AND deleted_at IS NULL
                """
            )
            update_result = conn.execute(
                update_stmt,
                {
                    "admission_state": AdmissionState.ACTIVE.value,
                    "instance_id": instance_id,
                    "job_id": job_id,
                    "admission_state_guard": AdmissionState.QUEUED.value,
                },
            )

            if (update_result.rowcount or 0) == 0:
                # admission_state guard matched 0 rows: either the
                # job doesn't exist, or its admission_state is no
                # longer QUEUED (concurrent start_job / cancel_job /
                # etc.). Disambiguate with a follow-up SELECT in the
                # same transaction so we can raise the right
                # exception. Whatever we decide, raising inside
                # ``engine.begin()`` triggers ROLLBACK of BOTH the
                # lock INSERT and the failed UPDATE — the caller never
                # sees a partially-committed lock.
                existing = conn.execute(
                    text("SELECT admission_state FROM job_queue_items WHERE job_id = :job_id"),
                    {"job_id": job_id},
                ).first()
                current_admission = existing[0] if existing is not None else None
                if current_admission is None:
                    # Job doesn't exist — treat as "lock not acquired"
                    # so callers' ``None-returning`` branches trigger.
                    # The transaction rolls back via the raise below;
                    # the lock INSERT is undone automatically.
                    raise ValueError(
                        f"Cannot start job '{job_id}': job not found"
                    )
                raise ValueError(
                    f"Cannot start job in '{current_admission}' admission_state, "
                    f"must be 'queued'"
                )

        # Transaction committed successfully — re-read the row to
        # return a fully-populated ``JobItem`` (mirrors ``start_job`` /
        # ``atomic_transition``).
        with SQLModelSession(self.engine) as session:
            job = session.get(JobItem, job_id)
            if job is None:
                # Vanishingly unlikely race: row was deleted between the
                # COMMIT and the SELECT. Preserve the "return None for
                # missing job" contract rather than raising.
                return None, True
            return job, True

    def rearm_with_lock(
        self,
        job_id: str,
        instance_id: str,
    ) -> tuple["JobItem | None", bool]:
        """Atomically re-acquire a queue lock AND transition DONE -> ACTIVE
        in a SINGLE transaction (F9 fix).

        Mirrors the B1 fix pattern (:meth:`start_job_atomic_with_lock`) but for
        the orphan-race post-commit re-arm path. The pre-fix flow in
        :meth:`daemon.services.job_feedback_observer.JobFeedbackObserver._finalize_job`
        ran in two SEPARATE transactions — the lock DELETE + admission_state
        UPDATE landed in TX-A (committed cleanly because admission_state
        was already 'done' before the DELETE), but the subsequent
        ``atomic_transition(done -> active)`` in TX-B fired the
        ``trg_job_queue_items_active_lock_guard`` constraint trigger with
        no matching ``job_locks`` row, raising
        ``integrity_constraint_violation`` on PostgreSQL.

        The fix collapses both writes (lock INSERT + admission_state UPDATE)
        into one ``engine.begin()`` block so the PG triggers see both
        rows visible at COMMIT and accept the re-arm. ``concurrency_limit``
        and ``(project_id, queue_id)`` are looked up from the JobItem and
        JobQueue tables inside the transaction so callers (the observer)
        only need to pass the job identity.

        Args:
            job_id: Job identifier (the JobItem to re-arm).
            instance_id: Pre-existing instance_id — the re-arm keeps the
                instance that previously ran the job (the post-commit
                late-child re-check detected a generation change on this
                instance). MUST match ``job.instance_id`` in the DB.

        Returns:
            Tuple ``(job, lock_acquired)``:

            - ``(JobItem, True)`` — lock acquired AND admission_state
              transitioned ``done`` -> ``active``. Both writes committed
              atomically inside one transaction.
            - ``(None, False)`` — no-op: missing job, ``admission_state``
              is not ``done`` (concurrent transition raced ahead), or all
              ``concurrency_limit`` slots are taken. Transaction is
              rolled back / left empty — no rows persisted.

        Raises:
            ValueError: Lock acquired but the admission_state UPDATE
                matched 0 rows — defensive catch-all for the race where
                the in-method SELECT saw ``admission_state='done'`` but a
                concurrent actor flipped it before our UPDATE landed.
                The transaction — including the lock INSERT — is rolled
                back atomically; callers do NOT need to release the lock
                manually.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        dialect = self.engine.dialect.name

        with self.engine.begin() as conn:
            # 1. Pre-flight: look up the JobItem to find (project_id,
            # queue_id) and verify admission_state. Doing this inside
            # the same transaction that holds the writes means we see a
            # consistent snapshot. Returns (None, False) for the
            # missing-job / wrong-state branches BEFORE any lock INSERT.
            existing = conn.execute(
                text(
                    "SELECT project_id, queue_id, admission_state "
                    "FROM job_queue_items WHERE job_id = :job_id"
                ),
                {"job_id": job_id},
            ).first()
            if existing is None:
                # Missing job — commit empty transaction, return no-op.
                return None, False
            project_id, queue_id, current_admission = existing
            if current_admission != AdmissionState.DONE.value:
                # Not in 'done' — the post-finalize re-arm only applies
                # to a completed job. Any other state means a concurrent
                # actor moved the job; the re-arm should be a no-op.
                return None, False

            # 2. Look up the queue's concurrency_limit. Default to 1 if
            # the queue row is missing (defensive — a 'done' JobItem
            # without a queue row is a pre-F9 migration artefact).
            concurrency_limit = 1
            if queue_id is not None:
                queue_row = conn.execute(
                    text(
                        "SELECT concurrency_limit FROM job_queues "
                        "WHERE queue_id = :queue_id"
                    ),
                    {"queue_id": queue_id},
                ).first()
                if queue_row is not None and queue_row[0]:
                    concurrency_limit = int(queue_row[0])

            # 3. Atomically claim a slot. Same dialect-branching
            # pattern as ``start_job_atomic_with_lock`` — raw
            # ``text()`` SQL so we share the same transaction handle.
            if dialect == "postgresql":
                lock_insert_stmt = text(
                    """
                    INSERT INTO job_locks
                        (lock_id, project_id, queue_id, job_id,
                         instance_id, lock_slot, acquired_at)
                    VALUES
                        (:lock_id, :project_id, :queue_id, :job_id,
                         :instance_id, :slot, :now)
                    ON CONFLICT (project_id, queue_id, lock_slot) DO NOTHING
                    """
                )
            else:
                lock_insert_stmt = text(
                    """
                    INSERT OR IGNORE INTO job_locks
                        (lock_id, project_id, queue_id, job_id,
                         instance_id, lock_slot, acquired_at)
                    VALUES
                        (:lock_id, :project_id, :queue_id, :job_id,
                         :instance_id, :slot, :now)
                    """
                )

            lock_acquired = False
            for slot in range(concurrency_limit):
                lock_id = str(uuid.uuid4())
                result = conn.execute(
                    lock_insert_stmt,
                    {
                        "lock_id": lock_id,
                        "project_id": project_id,
                        "queue_id": queue_id,
                        "job_id": job_id,
                        "instance_id": instance_id,
                        "slot": slot,
                        "now": now_iso,
                    },
                )
                if (result.rowcount or 0) == 1:
                    lock_acquired = True
                    break

            if not lock_acquired:
                # All slots taken — commit empty transaction, return
                # ``(None, False)`` (matches ``start_job_atomic_with_lock``
                # contract for the no-slot case).
                return None, False

            # 4. UPDATE job_queue_items in the SAME transaction. The
            # PostgreSQL ``trg_job_queue_items_active_lock_guard``
            # trigger fires at COMMIT; because both the lock INSERT
            # and this UPDATE are staged in one transaction, the
            # trigger sees both at COMMIT and accepts the new
            # active state.
            update_stmt = text(
                """
                UPDATE job_queue_items
                SET admission_state = :admission_state,
                    instance_id = :instance_id
                WHERE job_id = :job_id
                  AND admission_state = :admission_state_guard
                  AND deleted_at IS NULL
                """
            )
            update_result = conn.execute(
                update_stmt,
                {
                    "admission_state": AdmissionState.ACTIVE.value,
                    "instance_id": instance_id,
                    "job_id": job_id,
                    "admission_state_guard": AdmissionState.DONE.value,
                },
            )

            if (update_result.rowcount or 0) == 0:
                # admission_state guard matched 0 rows: a concurrent
                # actor flipped the state between our pre-flight SELECT
                # and this UPDATE. Rollback (raise) so the lock INSERT
                # is undone atomically — caller never sees a
                # half-committed lock row.
                raise ValueError(
                    f"Cannot re-arm job '{job_id}': admission_state "
                    f"changed from 'done' between pre-flight SELECT and "
                    f"UPDATE (race lost)"
                )

        # Transaction committed successfully — re-read the row to
        # return a fully-populated ``JobItem``.
        with SQLModelSession(self.engine) as session:
            job = session.get(JobItem, job_id)
            if job is None:
                # Vanishingly unlikely race: row was deleted between the
                # COMMIT and the SELECT. Preserve the "return None for
                # missing job" contract rather than raising.
                return None, True
            return job, True

    def reset_active_to_queued(
        self,
        job_id: str,
        instance_id: str,
    ) -> bool:
        """Crash-recovery helper: flip an orphaned message JobItem
        ``active -> queued`` AND release its slot lock in ONE transaction.

        Used by :class:`daemon.services.job_recovery_service.JobRecoveryService`
        when a daemon crash is detected between ``start_job`` (slot acquired,
        ``admission_state='active'``) and ``enqueue_message`` (Task row created).
        Without this reset the JobItem would stay ``active`` forever, the
        slot would remain claimed, queue concurrency would be permanently
        exhausted, and the observer would wait indefinitely for an
        instance-completion event that never arrives.

        Why a NEW method (not a reuse of :meth:`rearm_with_lock`):
            ``rearm_with_lock`` only handles the ``done -> active`` re-arm
            direction with `INSERT lock + UPDATE state`; it explicitly
            returns ``(None, False)`` for any state that is not ``done``.
            The crash-recovery direction is the OPPOSITE
            (``active -> queued``) with `DELETE lock + UPDATE state`, so
            reusing ``rearm_with_lock`` is a category error. The
            ``trg_job_locks_active_guard`` PG trigger fires on any
            mutation of ``job_locks``; doing DELETE+UPDATE inside the same
            ``engine.begin()`` block is the same transactional shape used
            by :meth:`start_job_atomic_with_lock`, which the
            ``trg_job_locks_active_guard`` review (V12) confirmed as
            correct.

        Args:
            job_id: The orphaned message JobItem to flip back to queued.
            instance_id: The instance_id the job was bound to. Currently
                used only as a corroborating log signal — the
                ``admission_state='active'`` guard on the UPDATE is the
                authority.

        Returns:
            ``True`` iff the UPDATE affected exactly one row (the job
            was in ``active`` state and was successfully flipped to
            ``queued``). ``False`` for missing job / wrong state / no
            slot lock to release — caller treats this as "leave the job
            alone, it was already moved by another actor".
        """
        with self.engine.begin() as conn:
            # 1. Release the slot lock (if any) for this job. The DELETE
            # is scoped by ``job_id`` so concurrent lock operations on
            # OTHER jobs in the same queue are unaffected. No-op if no
            # lock row exists.
            lock_delete = conn.execute(
                text("DELETE FROM job_locks WHERE job_id = :job_id"),
                {"job_id": job_id},
            )
            # 2. Flip the JobItem's admission_state in the SAME
            # transaction. Guarded on ``admission_state='active'`` so a
            # concurrent ``complete_job`` / ``cancel_job`` / etc. that
            # already moved the job cannot have its terminal write
            # clobbered. ``rowcount`` is the authoritative contract:
            # 0 -> state changed, leave alone; 1 -> reset succeeded.
            update_result = conn.execute(
                text(
                    "UPDATE job_queue_items "
                    "SET admission_state = :queued_state "
                    "WHERE job_id = :job_id "
                    "  AND admission_state = :active_state "
                    "  AND deleted_at IS NULL"
                ),
                {
                    "queued_state": AdmissionState.QUEUED.value,
                    "active_state": AdmissionState.ACTIVE.value,
                    "job_id": job_id,
                },
            )

            updated = (update_result.rowcount or 0) == 1
            if updated:
                logger.info(
                    f"reset_active_to_queued: released {lock_delete.rowcount or 0} "
                    f"lock row(s) and reset job {job_id[:8]}... (instance "
                    f"{instance_id[:8]}...) from active to queued for crash "
                    f"recovery"
                )
            else:
                # State changed — DELETE may already have removed the
                # lock row. Rollback keeps the DB consistent: the
                # transaction either commits both DELETE+UPDATE or
                # commits neither. With ``rowcount==0`` on the UPDATE
                # the commit still lands (we did no work) — caller
                # checks the return value.
                logger.debug(
                    f"reset_active_to_queued: job {job_id[:8]}... not in "
                    f"active state (or missing) — no-op for crash recovery"
                )
            return updated

    def complete_job(
        self,
        job_id: str,
        result_summary: str | None = None,
    ) -> JobItem | None:
        """Complete a job (PROCESSING -> COMPLETED)."""
        now = datetime.now(timezone.utc).isoformat()
        return self.atomic_transition(
            job_id,
            from_status="processing",
            to_status="completed",
            completed_at=now,
            result_summary=result_summary,
        )

    def fail_job(
        self,
        job_id: str,
        error_message: str,
    ) -> JobItem | None:
        """Fail a job (PROCESSING -> FAILED).

        Phase 4 cleanup: also writes ``failed_at`` so the retry
        engine can distinguish a ``done``-admission row that came
        through the FAILED path (retryable) from one that came
        through COMPLETED / CANCELLED (terminal, not retryable).
        The dual-write ``status='failed'`` mirror that previously
        carried this information is gone.
        """
        now = datetime.now(timezone.utc).isoformat()
        return self.atomic_transition(
            job_id,
            from_status="processing",
            to_status="failed",
            completed_at=now,
            error_message=error_message,
            failed_at=now,
        )

    def cancel_job(self, job_id: str) -> JobItem | None:
        """Cancel a job from any cancellable state in a single atomic UPDATE.

        Replaces the prior read-then-dispatch pattern (read job, branch on
        ``status`` in Python, then call ``atomic_transition`` with the
        read ``from_status``). That pattern was vulnerable to a TOCTOU race:
        a concurrent ``start_job`` could transition PENDING -> PROCESSING
        between our read and our UPDATE-WHERE-status='pending', causing
        the dispatched ``PENDING -> CANCELLED`` transition to no-op
        (rowcount=0), raise ``InvalidTransitionError``, and silently
        LOSE the cancel even though ``PROCESSING -> CANCELLED`` is a
        valid transition.

        The new implementation issues a single guarded UPDATE covering
        all cancellable states (PENDING, PROCESSING, FAILED) in one
        statement:

            UPDATE job_queue_items
            SET admission_state='done', terminal_reason='cancelled'
            WHERE job_id=:job_id AND admission_state IN ('queued','active')

        On PostgreSQL, EvalPlanQual re-evaluates the admission_state-IN predicate
        after the row lock is acquired, so a concurrent writer that
        flipped the status between our check and our write cannot slip
        past us. On SQLite, the single-statement UPDATE is atomic at
        the database level. Either way, two concurrent writers cannot
        both observe the predicate as true.

        A disambiguation SELECT only runs when ``rowcount == 0`` to
        distinguish "job doesn't exist" (returns ``None``) from "job
        is in a non-cancellable terminal state" (raises ``ValueError``,
        preserving the original error contract).

        Phase 7c: ``terminal_reason='cancelled'`` is written in the same
        UPDATE so the resolver can surface ``cancelled`` (not the lossy
        legacy ``completed`` default) for ``admission_state='done'``
        rows that came through this path.

        Args:
            job_id: Job identifier.

        Returns:
            Updated JobItem after the UPDATE commits, or ``None`` if the
            job does not exist.

        Raises:
            ValueError: If the job exists but is in a non-cancellable
                state (e.g. COMPLETED, CANCELLED).
        """
        now = datetime.now(timezone.utc).isoformat()
        # Cancellable set includes PAUSED so the atomic UPDATE-WHERE-IN
        # covers the PAUSED→CANCELLED transition defined in
        # ``daemon/services/job_state_machine.py`` TRANSITIONS (the
        # ``"cancel_after_pause"`` transition added in Phase 1 of the
        # pause/resume redesign, 2026-06-25). Without ``PAUSED`` here,
        # calling ``cancel_job`` on a paused job would no-op (rowcount=0)
        # and raise ``ValueError`` even though the state machine marks
        # the transition as legal. PAUSED is non-terminal, so it belongs
        # in this set alongside PENDING / PROCESSING / FAILED.
        cancellable_admission = (
            AdmissionState.QUEUED.value,
            AdmissionState.ACTIVE.value,
        )

        with SQLModelSession(self.engine) as session:
            # Atomic UPDATE with admission_state-IN guard. Single
            # statement covers queued/active (PENDING, PROCESSING,
            # FAILED-awaiting-retry, PAUSED) so a concurrent start_job
            # that flips QUEUED -> ACTIVE between our read and write is
            # still matched by the guard and the cancel is preserved.
            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.job_id == job_id)
                .where(JobItem.admission_state.in_(cancellable_admission))
                .values(
                    # Phase 4 cleanup: ``status`` is no longer
                    # written (admission_state is the sole
                    # authority). CANCELLED → admission_state =
                    # DONE directly. ``cancelled_at`` was dropped in
                    # Phase 5; cancellation time is now derivable from
                    # the Instance side (Instance.status /
                    # Instance.terminated_at).
                    admission_state=AdmissionState.DONE.value,
                    # Phase 7c: discriminator for ``done`` rows. The
                    # resolver surfaces ``cancelled`` here rather than
                    # ``completed`` (the lossy legacy default). See
                    # ``work_resolver._job_to_record`` — terminal_reason
                    # takes priority for ``admission_state='done'``.
                    terminal_reason="cancelled",
                )
            )
            result = session.exec(stmt)
            session.commit()

            if result.rowcount == 0:
                # UPDATE matched no rows. Two possibilities:
                #   (a) the job_id doesn't exist at all, or
                #   (b) the job exists but is in a non-cancellable state
                #       (COMPLETED, CANCELLED).
                # Disambiguate via follow-up SELECT — same session, so
                # we see the post-UPDATE state.
                existing = session.get(JobItem, job_id)
                if existing is None:
                    return None
                raise ValueError(
                    f"Cannot cancel job in admission_state "
                    f"'{existing.admission_state}', must be 'queued' or 'active'"
                )

            # Re-read the row to return a fully-populated JobItem.
            job = session.get(JobItem, job_id)
            if job is None:
                # Vanishingly unlikely race: row deleted between UPDATE
                # and re-read. Surface as "not found" for symmetry.
                return None
            return job

    def find_batch_cancel_queued_ids(self) -> list[str]:
        """Pre-SELECT the queued job_ids matching the batch-cancel predicate.

        Site-4 companion read for the engine-phase event-driven
        completion hook (watch-notification-reliability
        architecture-recommendation.md, Shape (b) §2/§3): the caller
        captures the candidate ids BEFORE :meth:`batch_cancel_queued`
        runs, then re-verifies via :meth:`find_terminal_among_ids` which
        of them actually transitioned. ``RETURNING`` is rejected
        (PG-only; breaks the SQLite boot test path).

        The predicate MUST stay byte-identical to
        :meth:`batch_cancel_queued`'s WHERE clause (``queued`` +
        non-mirror + non-deleted) — a drift here would capture ids the
        UPDATE never intended to touch. Pure read; no writes.
        """
        with SQLModelSession(self.engine) as session:
            stmt = (
                select(JobItem.job_id)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.job_type != "message")
                .where(JobItem.deleted_at.is_(None))
            )
            return [row for row in session.exec(stmt)]

    def find_terminal_among_ids(self, job_ids: list[str]) -> list[str]:
        """Re-SELECT which of ``job_ids`` are now in terminal admission.

        Site-4 race guard (Shape (b) §3): a captured id that did NOT
        transition — a concurrent actor moved it out of ``queued``
        between the pre-SELECT and the bulk UPDATE — must NOT be
        notified: a false terminal deletes real watcher rows and
        delivers a phantom ``[JOB_EVENT]``. Only ids currently in
        ``admission_state='done'`` (the bulk cancel's target state) are
        returned. Pure read; no writes.
        """
        if not job_ids:
            return []
        with SQLModelSession(self.engine) as session:
            stmt = (
                select(JobItem.job_id)
                .where(JobItem.job_id.in_(job_ids))
                .where(JobItem.admission_state == AdmissionState.DONE.value)
            )
            return [row for row in session.exec(stmt)]

    def batch_cancel_queued(self) -> int:
        """Atomically cancel ALL queued (admission_state='queued') jobs in one UPDATE.

        Used by the ``POST /api/jobs/cleanup`` "system reset" endpoint to
        bulk-cancel the queued side of the job board. Skips active jobs
        (they need the ``terminate_instance`` cascade) and skips terminal
        jobs (already done/dead). Single SQL statement; race-safe under
        PostgreSQL EvalPlanQual and SQLite single-statement atomicity.

        Excludes ``job_type='message'`` JobItems, which are pure mirrors
        of Task rows — cancelling them here would desync the JobItem
        mirror from its authoritative Task row. Same invariant as
        ``list_pending_by_project`` / ``list_pending_by_queue`` /
        ``list_all_pending``.

        Maps the matching rows to ``admission_state='done'`` with
        ``terminal_reason='cancelled'`` — matches the single-job
        :meth:`cancel_job` semantics so any downstream resolver sees the
        same canonical ``cancelled`` discriminator.

        Returns:
            Number of rows cancelled (``rowcount`` from the UPDATE).
        """
        with SQLModelSession(self.engine) as session:
            stmt = (
                sqlmodel_update(JobItem)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.job_type != "message")
                .where(JobItem.deleted_at.is_(None))
                .values(
                    admission_state=AdmissionState.DONE.value,
                    terminal_reason="cancelled",
                )
            )
            result = session.exec(stmt)
            session.commit()
            return result.rowcount or 0

    def find_active_jobs(self) -> list[JobItem]:
        """List all active (non-terminal, lock-held) jobs grouped by admission state.

        Used by the cleanup endpoint to discover the active-side (lock /
        instance) jobs that need the cancel cascade. Mirrors the
        ``admission_state='active'`` invariant from
        ``ACTIVE_ADMISSION_STATES`` — the caller routes queued jobs to a
        single batch UPDATE and active jobs to one ``cancel_job`` call
        per row.

        Excludes ``job_type='message'`` JobItems. Those are pure mirrors
        of Task rows and the cleanup cascade (``cancel_job`` ->
        ``terminate_instance``) would either be a no-op or, worse,
        trigger destructive instance termination on a Task that has
        other live work. Skipping them keeps the cleanup surface to
        real lock-holding jobs only. Same invariant as
        ``list_pending_by_project`` / ``list_pending_by_queue`` /
        ``list_all_pending``.

        Returns:
            List of ``JobItem`` with ``admission_state == 'active'`` and
            ``deleted_at IS NULL``. Ordered by ``created_at`` so cancel
            cascades fire in FIFO order — releases the oldest held lock
            first when many active jobs cluster on one project.
        """
        with SQLModelSession(self.engine) as session:
            stmt = (
                select(JobItem)
                .where(JobItem.admission_state == AdmissionState.ACTIVE.value)
                .where(JobItem.job_type != "message")
                .where(JobItem.deleted_at.is_(None))
                .order_by(JobItem.created_at.asc(), JobItem.job_id)
            )
            return list(session.exec(stmt))

    def terminate_job(
        self,
        job_id: str,
        error_message: str,
    ) -> JobItem | None:
        """Terminate a job (PROCESSING -> CANCELLED). No retry triggered."""
        now = datetime.now(timezone.utc).isoformat()
        return self.atomic_transition(
            job_id,
            from_status="processing",
            to_status="cancelled",
            completed_at=now,
            error_message=error_message,
        )

    # --------------------------------------------------------
    # ORPHAN ACTIVE JOBS (System Cleanup reaper)
    # --------------------------------------------------------

    def find_orphan_active_jobs(self) -> list[JobItem]:
        """Return ``admission_state='active'`` rows that are orphaned.

        An *orphan active job* is one whose ``instance_id`` either
        points at a non-existent row or at one in a terminal status
        (``completed`` / ``failed`` / ``cancelled`` / ``dead``). These
        jobs slipped through the natural finalize path (the underlying
        worker ended but the
        ``job_feedback_observer._finalize_job`` / ``_finalize_instance``
        hooks never ran) and are stuck ``active`` forever — they
        inflate the queue ``active_jobs`` counter and survive every
        restart because no lock is held on them.

        Exclusion rationale:

        * ``job_type != 'message'`` is **NOT** filtered here. The
          earlier cleanup path (which only cancelled non-message jobs)
          is what caused the original bug: message jobs were assumed
          to be self-finalising via the Task observer, but the
          observer itself can fail in edge cases (process killed
          mid-ack, DB write race) leaving a ``message`` JobItem stuck
          ``active``. Including them here makes the reaper the safety
          net for both kinds.
        * ``deleted_at IS NULL`` — soft-deleted rows are already
          hidden and should stay terminal-on-paper.
        * The orphan test is a ``NOT EXISTS`` against ``instances``
          so live ``active`` jobs (whose instance is still in a
          non-terminal status) are untouched. The check is
          deliberately race-tolerance friendly — concurrent INSERTs
          into ``instances`` cannot make a truly-orphaned row suddenly
          look alive because the ``instances`` row would still need to
          be in a non-terminal status, which a freshly-finalised worker
          never is.
        * A row with ``instance_id IS NULL`` is also orphan: there is
          no underlying instance to ever fire the observer feedback,
          so a stuck-active flag here can only mean the lock was
          already released under us.

        Implementation notes:

        The ``NOT IN :terminal_statuses`` predicate is built with an
        ``expanding=True`` ``bindparam`` so SQLAlchemy renders the
        IN-list correctly on both PostgreSQL (``NOT IN (:p1, :p2, …)``)
        and SQLite (the dialect expands it the same way at execute
        time). Without ``expanding=True`` SQLAlchemy binds the tuple
        as a single parameter, which is a syntax error on both
        backends. Built as a typed ``select(literal(1))`` subquery
        wrapped in ``exists(...)`` rather than a bare ``text(...)``
        because the inverted form (``~exists(...)``) needs a
        ``ColumnElement`` — a ``TextClause`` cannot be inverted and
        raises ``AssertionError``.

        Returns:
            List of ``JobItem`` rows that are stuck ``active`` but
            whose underlying instance is gone or terminal. Ordered by
            ``created_at`` so reaping follows FIFO and operator-facing
            counters update from oldest to newest.
        """
        terminal_instance_statuses = ("completed", "failed", "cancelled", "dead")

        # Correlated EXISTS subquery: 1 row iff the job's instance is
        # alive (non-terminal). The ``expanding=True`` bindparam turns
        # ``i.status NOT IN :terminal_statuses`` into a properly
        # parameterised list, instead of a single placeholder that the
        # backends interpret as a literal and reject.
        live_instance_subquery = (
            select(literal(1))
            .select_from(text("instances i"))
            .where(text("i.instance_id = job_queue_items.instance_id"))
            .where(
                text("i.status NOT IN :terminal_statuses").bindparams(
                    bindparam("terminal_statuses", expanding=True)
                )
            )
        )

        with SQLModelSession(self.engine) as session:
            stmt = (
                select(JobItem)
                .where(JobItem.admission_state == AdmissionState.ACTIVE.value)
                .where(JobItem.deleted_at.is_(None))
                # Orphan = NULL instance_id OR no live (non-terminal)
                # instance backing the row. ``not_`` of the EXISTS
                # subquery is the only form that emits portable SQL
                # across both PostgreSQL and SQLite.
                .where(
                    (JobItem.instance_id.is_(None))
                    | not_(exists(live_instance_subquery))
                )
                .order_by(JobItem.created_at.asc(), JobItem.job_id)
                # Bind the tuple at execute time so the expanding
                # IN-list sees the full set of terminal statuses.
                .params(terminal_statuses=list(terminal_instance_statuses))
            )
            return list(session.exec(stmt))

    def force_finalize_orphan(
        self,
        job_id: str,
        terminal_reason: str = "cancelled",
        recheck_instance_inflight: bool = False,
    ) -> JobItem | None:
        """Force ``active → done`` on an orphan JobItem.

        An *orphan* is an ``admission_state='active'`` row whose
        underlying instance is already terminal (or missing) — i.e.
        the row slipped through the natural finalize path (the
        worker process died before observer feedback could write the
        terminal transition). See :meth:`find_orphan_active_jobs`
        for the full predicate.

        Implementation choice
        ----------------------

        Naïvely the reaper might worry that the deferred
        PostgreSQL constraint triggers
        ``trg_job_queue_items_active_lock_guard`` /
        ``trg_job_locks_active_guard`` (installed by
        ``daemon/manager.py::_ensure_postgres_columns``) would
        reject the UPDATE. They do not:

        * ``trg_job_queue_items_active_lock_guard`` body is
          ``IF NEW.admission_state = 'active' AND ...`` — the
          reaper sets ``NEW.admission_state = 'done'``, so the IF
          is FALSE and the trigger returns NEW untouched. (For
          ``job_type='message'`` the IF is FALSE on the first
          conjunct anyway, so the trigger is a no-op for message
          orphans as well.)
        * ``trg_job_locks_active_guard`` only fires on INSERT/UPDATE
          of ``job_locks``. The reaper's lock-release DELETE is
          guarded by ``job_id NOT IN (active job ids)`` — the same
          atomic invariant as ``LockRepository.clear_terminal_job_locks``.
          Once the JobItem UPDATE commits to ``admission_state='done'``
          (this method runs both writes in ONE ``engine.begin()``
          transaction), the JobItem is no longer in the active
          set, and ``trg_job_locks_active_guard`` is satisfied.

        A bare ``UPDATE … SET admission_state='done'`` therefore
        works against a real PG trigger suite without any bypass.
        The early-round fix shipped an elaborate synthetic-lock-row
        mechanism (INSERT sentinel → UPDATE → DELETE in one
        transaction) on the assumption the trigger would reject us
        — but the assumption is wrong and the synthesis is itself
        broken: a DEFERRABLE INITIALLY DEFERRED trigger inspects
        committed state, so on PG the sentinel INSERT would still
        fail the ``trg_job_locks_active_guard`` check at COMMIT
        (the matching active JobItem is already 'done' by then).
        The whole branch is removed in this round.

        F5 (joblock-leak fix): atomic same-commit lock release.
        Mirrors the F1 inline writer and R8/R9/R10 — the
        JobItem UPDATE and the ``job_locks`` DELETE ride the SAME
        ``engine.begin()`` transaction so a process crash between
        the JobItem transition and the lock release cannot orphan
        the lock. The lock release is scoped to the orphan job's
        OWN ``job_id`` (W1 job-scoped release — NOT instance-wide:
        a sibling concurrent job's lock or a post-revive
        successor's lock on the same instance MUST survive this
        reap; canonical job-keyed shape is
        ``LockRepository.release_by_job``; ``job_id`` alone
        because the ``JobItem`` partition keys are nullable).
        If the JobItem has no ``instance_id`` (a virtual-job row
        that holds no per-queue lock), the DELETE is skipped —
        the orphan reaper's existing docstring claim ("a real
        orphan has no lock row to delete") holds for that class.

        Args:
            job_id: Target orphan ``JobItem.job_id``.
            terminal_reason: Discriminator written into
                ``terminal_reason`` (e.g. ``"cancelled"``,
                ``"orphaned"``). Phase 7c's resolver surfaces
                ``terminal_reason`` instead of the lossy legacy
                ``completed`` default.

        Returns:
            The reaped ``JobItem`` (``done`` / ``terminal_reason``),
            or ``None`` if the row no longer matches the orphan
            predicate (e.g. a concurrent finalize flipped it).
        """
        # F5 atomic release: do the JobItem UPDATE and the lock
        # DELETE in a SINGLE ``engine.begin()`` block so they
        # commit atomically. The instance_id is captured INSIDE
        # the transaction (before the UPDATE) so the DELETE can
        # scope to the right row; if the row is missing, we
        # return ``None`` before issuing either write.
        with self.engine.begin() as conn:  # type: ignore[arg-type]
            instance_row = conn.execute(
                text(
                    "SELECT instance_id FROM job_queue_items "
                    "WHERE job_id = :job_id "
                    "  AND deleted_at IS NULL"
                ),
                {"job_id": job_id},
            ).first()
            if instance_row is None:
                return None
            instance_id_for_release = instance_row[0]

            if recheck_instance_inflight and instance_id_for_release:
                # A2 probe/commit TOCTOU closure (wi-78967dba, T1.9 —
                # parameterized per reviewer council W2): a retry
                # child minted between the caller's candidate inflight
                # probe and this UPDATE inherits the instance_id but
                # carries a FRESH work_id — invisible to the guarded
                # UPDATE below. Re-run the instance inflight probe
                # (one SELECT) INSIDE this transaction, AFTER the row
                # capture, BEFORE any write: a live row ⇒ abort (no
                # writes issued — return None; the caller skips and
                # the next cycle re-evaluates). A probe EXCEPTION
                # aborts the transaction via the context manager
                # (nothing written) and propagates to the caller.
                # DEFAULT-False: the existing callers
                # (``cleanup_non_terminal_jobs`` orphan reaper,
                # ``job_queue_service.py:2180``) issue byte-identical
                # SQL with the flag absent.
                # W2 fold (code-review council, 2026-10-31;
                # deduplicated tidier fold 2026-10-31): the shared
                # SSOT bind helper raises LOUD on cardinality drift
                # — never a silently truncated live-status set.
                inflight = conn.execute(
                    text(
                        "SELECT 1 FROM task "
                        "WHERE instance_id = :iid "
                        "  AND status IN "
                        f"{_NON_TERMINAL_IN_SQL_TEMPLATE.format(p='s')} "
                        "LIMIT 1"
                    ),
                    {
                        "iid": instance_id_for_release,
                        **_non_terminal_task_status_binds("s"),
                    },
                ).first()
                if inflight is not None:
                    return None

            result = conn.execute(
                text(
                    "UPDATE job_queue_items "
                    "SET admission_state = :done_state, "
                    "    terminal_reason = :terminal_reason "
                    "WHERE job_id = :job_id "
                    "  AND admission_state = :active_state "
                    "  AND deleted_at IS NULL"
                ),
                {
                    "done_state": AdmissionState.DONE.value,
                    "active_state": AdmissionState.ACTIVE.value,
                    "terminal_reason": terminal_reason,
                    "job_id": job_id,
                },
            )
            rowcount = result.rowcount or 0

            if rowcount == 0:
                # Concurrent finalize flipped the row first — we
                # lost the race. The OTHER writer owns the lock
                # release atomically. No-op on the lock side too.
                return None

            # F5 atomic release (W1 job-scoped): DELETE the orphan
            # job's OWN lock rows in the SAME transaction. Mirrors
            # the F1 inline writer's job-scoped lock release + the
            # ``LockRepository.release_by_job`` job-keyed shape (NOT
            # instance-wide — sibling/successor locks on the same
            # instance survive). The JobItem UPDATE just flipped
            # ``admission_state='active' → 'done'`` so the job_id
            # is no longer in the active set; the DELETE is the
            # standard terminal-job lock cleanup.
            if instance_id_for_release:
                conn.execute(
                    text(
                        "DELETE FROM job_locks "
                        "WHERE job_id = :job_id"
                    ),
                    {"job_id": job_id},
                )

        with SQLModelSession(self.engine) as session:
            return session.get(JobItem, job_id)

    def find_zombie_active_candidates(
        self,
        *,
        age_bound_seconds: int,
        batch_cap: int,
    ) -> list[ZombieActiveCandidate]:
        """Return pattern-(h) zombie-ACTIVE candidates (wi-78967dba).

        The zombie-ACTIVE shape: a ``job_type='task'`` JobItem that is
        ``admission_state='active'`` (not soft-deleted) whose backing
        Task (``task.work_id == job_id``, unique) carries an ORGANIC
        terminal verdict, while the instance-scoped inflight probe is
        EMPTY (no PENDING/RUNNING/PAUSED/legacy-processing Task on the
        job's instance — a pending retry child would fail this leg).
        Age-qualified in SQL: the monotone terminal-stamp clock
        (``MAX(task.completed_at)`` over the instance's Task rows —
        NOT ``instances.last_activity_at``, which is enqueue-
        refreshable and frozen-by-design for a stalled instance) must
        be older than ``age_bound_seconds``.

        Deterministic ORDER BY (S5, reviewer council): oldest-terminal-
        first (``MAX(terminal stamp) ASC``) with ``job_id`` as the
        tiebreak — ``LIMIT batch_cap`` without ORDER BY is
        non-deterministic across ticks (starvation/overflow possible);
        the stable order guarantees progress and reproducibility.
        Remainder (beyond the cap) re-appears on the next tick.

        ONE SQL round-trip (D-12) — the pre-filtered shape keeps the
        drift loop's per-candidate work off the round-trip budget
        (the v0.27.14 incident class). NULL-instance rows (virtual
        jobs) are eligible: the inflight NOT EXISTS passes vacuously
        and the age falls back to the backing Task's own stamp; the
        close then skips lock release (the ``force_finalize_orphan``
        NULL-instance branch, S4).

        Status sets: non-terminal = ``daemon.constants.
        NON_TERMINAL_TASK_STATUSES`` (the SSOT incl. legacy
        ``processing`` — a superset of ``has_instance_busy``; the
        fail-closed posture keeps MORE shapes held); terminal = the
        three organic verdicts.

        Args:
            age_bound_seconds: minimum age (seconds) of the instance's
                terminal-stamp clock before the row may close.
            batch_cap: maximum rows returned per pass.

        Returns:
            Candidates in oldest-terminal-first order, ``job_id``
            tiebreak, capped at ``batch_cap``.
        """
        from daemon.constants import NON_TERMINAL_TASK_STATUSES
        from daemon.repositories.task.models import TaskStatus
        from daemon.services.timestamps import now_utc_naive

        # Naive-UTC bind (the tz discipline, daemon/services/
        # timestamps.py): aware binds into timestamp-without-tz
        # columns silently shift by the session offset.
        cutoff = now_utc_naive() - timedelta(seconds=age_bound_seconds)
        stmt = text(
            """
            SELECT j.job_id          AS job_id,
                   j.instance_id     AS instance_id,
                   t.id              AS task_id,
                   t.status          AS task_status,
                   COALESCE(tm.max_completed_at, t.completed_at)
                                     AS terminal_stamp
              FROM job_queue_items j
              JOIN task t
                ON t.work_id = j.job_id
               AND t.status IN (:terminal_completed,
                                :terminal_failed,
                                :terminal_cancelled)
              LEFT JOIN (
                    SELECT instance_id,
                           MAX(completed_at) AS max_completed_at
                      FROM task
                     WHERE completed_at IS NOT NULL
                     GROUP BY instance_id
                   ) tm
                ON tm.instance_id = j.instance_id
             WHERE j.job_type = 'task'
               AND j.admission_state = 'active'
               AND j.deleted_at IS NULL
               AND COALESCE(tm.max_completed_at, t.completed_at)
                       IS NOT NULL
               AND COALESCE(tm.max_completed_at, t.completed_at)
                       <= :cutoff
               AND NOT EXISTS (
                    SELECT 1
                      FROM task t2
                     WHERE t2.instance_id = j.instance_id
                       AND t2.status IN (:nt_pending, :nt_running,
                                         :nt_paused, :nt_processing)
                   )
             ORDER BY COALESCE(tm.max_completed_at, t.completed_at) ASC,
                      j.job_id ASC
             LIMIT :batch_cap
            """
        )
        # Explicit bind params (NOT interpolated IN-lists) — the
        # dual-driver pattern from ``has_instance_busy``: identical
        # on PostgreSQL (psycopg) and SQLite. The non-terminal binds
        # come from the shared SSOT helper (W2 fold, deduplicated
        # tidier fold 2026-10-31 — cardinality drift raises LOUD in
        # ONE place; the cardinality pin
        # (test_zombie_active_close_static) locks the contract).
        with self.engine.connect() as conn:
            rows = conn.execute(
                stmt,
                {
                    "terminal_completed": TaskStatus.COMPLETED.value,
                    "terminal_failed": TaskStatus.FAILED.value,
                    "terminal_cancelled": TaskStatus.CANCELLED.value,
                    "cutoff": cutoff,
                    **_non_terminal_task_status_binds("nt"),
                    "batch_cap": batch_cap,
                },
            ).all()
        return [
            ZombieActiveCandidate(
                job_id=r[0],
                instance_id=r[1],
                task_id=int(r[2]),
                task_status=r[3],
                terminal_stamp=r[4],
            )
            for r in rows
        ]

    # --------------------------------------------------------
    # DELETE
    # --------------------------------------------------------

    def soft_delete(self, job_id: str) -> JobItem | None:
        """Soft-delete a job by setting deleted_at timestamp.
        
        Idempotent - if already deleted, returns the job as-is.
        
        Args:
            job_id: Job identifier.
            
        Returns:
            JobItem if found, None otherwise.
        """
        with SQLModelSession(self.engine) as db_session:
            job = db_session.get(JobItem, job_id)
            if job is None:
                return None
            if job.deleted_at is not None:
                return job  # Already deleted, idempotent
            job.deleted_at = datetime.now(timezone.utc).isoformat()
            db_session.commit()
            db_session.refresh(job)
            return job

    def restore(self, job_id: str) -> JobItem | None:
        """Restore a soft-deleted job by clearing deleted_at.
        
        Args:
            job_id: Job identifier.
            
        Returns:
            Restored JobItem if found, None otherwise.
        """
        with SQLModelSession(self.engine) as db_session:
            job = db_session.get(JobItem, job_id)
            if job is None:
                return None
            job.deleted_at = None
            db_session.commit()
            db_session.refresh(job)
            return job

    def hard_delete(self, job_id: str) -> dict[str, Any]:
        """Hard delete — use soft_delete() for normal operations.
        
        Args:
            job_id: Job identifier.
            
        Returns:
            Dictionary with deletion status.
        """
        with SQLModelSession(self.engine) as db_session:
            job = db_session.get(JobItem, job_id)
            if job is None:
                return {"deleted": False, "job_id": job_id, "error": "Not found"}

            db_session.delete(job)
            db_session.commit()

            return {
                "deleted": True,
                "job_id": job_id,
                "agent_dir": job.agent_dir,
            }

    def hard_delete_terminal(self) -> int:
        """Hard delete all terminal jobs (admission_state='done').

        Phase 4: renamed from ``hard_delete_completed``. The query now
        gates on ``admission_state='done'`` which covers COMPLETED,
        FAILED, and CANCELLED (all terminal jobs). Use soft_delete()
        for normal operations.
        
        Returns:
            Number of jobs deleted.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = sql_delete(JobItem).where(
                JobItem.admission_state == AdmissionState.DONE.value
            )
            result = db_session.exec(stmt)
            db_session.commit()
            return result.rowcount

    def hard_delete_by_project(self, project_id: str) -> int:
        """Hard delete all jobs for a specific project — use soft_delete() for normal operations.
        
        Args:
            project_id: Project identifier.
            
        Returns:
            Number of jobs deleted.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = sql_delete(JobItem).where(
                JobItem.project_id == project_id
            )
            result = db_session.exec(stmt)
            db_session.commit()
            return result.rowcount

    def find_retryable_jobs(self, project_id: str = None) -> list[JobItem]:
        """Find jobs eligible for retry (QUEUED admission_state with
        next_retry_at set and passed).

        Phase 3: queries admission_state='queued' AND next_retry_at IS NOT NULL
        AND next_retry_at <= now. Under the new model, retried jobs are
        back in admission_state='queued' (set by ``atomic_retry`` in Phase 2).
        A fresh queued job (never tried) also matches
        admission_state='queued' but has ``next_retry_at IS NULL`` — so
        the ``next_retry_at IS NOT NULL`` clause is the discriminator that
        selects ONLY retried jobs waiting for their retry window.

        Jobs that are being cancelled (transitioning to admission_state='done')
        are naturally excluded because their admission_state is no longer
        'queued'.

        Args:
            project_id: Optional project ID to filter by.

        Returns:
            List of JobItem objects that are QUEUED with a non-null
            next_retry_at <= now.
        """
        with SQLModelSession(self.engine) as session:
            now = datetime.now(timezone.utc).isoformat()
            stmt = (
                select(JobItem)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.next_retry_at.is_not(None))
                .where(col(JobItem.next_retry_at) <= now)
                .where(JobItem.deleted_at.is_(None))
            )

            if project_id is not None:
                stmt = stmt.where(JobItem.project_id == project_id)

            stmt = stmt.order_by(
                col(JobItem.priority).desc(), JobItem.created_at.desc()
            )
            return list(session.exec(stmt))
