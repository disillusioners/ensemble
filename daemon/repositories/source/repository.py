"""SQLModel-based Source Repository implementation.

Module map (the four surfaces this file carries):
* **config CRUD** — source configs, instance mappings, processed messages.
* **GC + archive** — the scheduler GC sweep and its archive ledger.
* **receipt seams** — the execution-receipt writes (dispatched / executed /
  never-started / failed-to-dispatch) and the supervisor's CAS stamps.
* **v5 lineage resolver** — the six-state delivery-lineage verdict ladder.

A future split moves the v5 lineage resolver (and its deferred model
imports) into ``source/lineage.py``; the map above is that split's seam map.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Literal, Sequence

from sqlalchemy import (
    String, and_, bindparam, case, cast, delete as sql_delete, exists, insert,
    or_, text, update, update as sql_update,
)
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from sqlmodel import Session, select, col, func

from .models import (
    SourceConfig,
    InstanceMapping,
    ProcessedMessage,
    ScheduleExecution,
    ScheduleExecutionArchive,
    SourceConfigArchive,
    SourceStatus,
    ExecutionStatus,
)


logger = logging.getLogger(__name__)


# Single source of truth for the seconds-per-day conversion used by the
# GC age math (tidier low: kill the hardcoded 86400.0 split).
_SECONDS_PER_DAY = 86400


# ── v5 delivery-lineage vocabulary (design §3.1, six RATIFIED states) ──────
class LineageVerdict(str, Enum):
    """The delivery-lineage verdict states — the SIX-STATE canonical
    vocabulary (LIVE / LANDED / DEAD / BEGAN / NO_DELIVERY / UNKNOWN)."""

    LIVE = "live"
    LANDED = "landed"
    DEAD = "dead"
    BEGAN = "began"
    NO_DELIVERY = "no_delivery"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DeliveryVerdict:
    """The verdict OBJECT. ``evidence_nonempty`` is the ONLY legal source of
    the ``fire_began`` bool — never a receipt column (design §2.7)."""

    state: LineageVerdict
    outcome: str | None = None
    evidence_nonempty: bool = False
    job_items: tuple[dict[str, Any], ...] = ()
    messages: tuple[dict[str, Any], ...] = ()
    tasks: tuple[dict[str, Any], ...] = ()


#: Per-source row cap. A judgement call, not a measurement: the resolver only
#: needs the NEWEST few rows per source to decide the ladder (design §3.2).
_LINEAGE_LIMIT = 100

#: The live/terminal status sets used by the classifier (design §3.1).
_LIVE_TASK_STATUSES = frozenset({"pending", "running", "paused"})
_TERMINAL_TASK_STATUSES = frozenset({"completed", "failed", "cancelled"})
_LIVE_JOB_STATUSES = frozenset({"queued", "active"})
_LIVE_MESSAGE_STATUSES = frozenset({"pending", "ready", "processing", "retrying"})

#: The refusal-loop bound multiplier — the SINGLE source of the ``×3``.
#: The service layer's pre-check and the repository's atomic WHERE clause
#: MUST agree numerically, so neither may re-derive the multiplier: both
#: call ``redrive_attempt_budget`` (the public helper below).
_REDRIVE_ATTEMPTS_MULTIPLIER = 3


def redrive_attempt_budget(max_redrives: int) -> int:
    """The refusal-loop attempt budget for ``max_redrives`` re-drives.

    The ONE public source of the bound: the service layer's pre-check and
    the repository's atomic WHERE clause both read it from here, so the two
    layers can never drift apart (a drift would either re-drive forever or
    drop the repair path).
    """
    return max(1, max_redrives) * _REDRIVE_ATTEMPTS_MULTIPLIER


def _lineage_models() -> tuple[type, type, type]:
    """The three lineage models — DEFERRED (never a module-level import).

    The job_queue / message_queue / task models import the source models
    back, so a module-level import here would be an import cycle. The
    deferred imports stay INSIDE the call sites; this helper is the ONE
    place that spells them out.
    """
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.repositories.task.models import Task

    return JobItem, MessageQueue, Task


def _naive_utc(iso: str | datetime) -> datetime | None:
    """Convert an aware ISO-8601 string (or a datetime) to a NAIVE-UTC datetime.

    ``MessageQueue.enqueued_at`` is stored as naive-UTC while
    ``lookback_cutoff`` is an aware ISO string. Convert ONCE, at the boundary,
    so the comparison is exact on BOTH engines.

    FAIL-CLOSED (M5): an unparseable stamp returns ``None`` — never a
    guess — and the ONLY caller maps ``None`` to the EXPLICIT-UNKNOWN
    verdict (the supervisor skips an UNKNOWN verdict, so a garbage cutoff
    can never mint a second delivery). A trailing ``"Z"`` is normalised to
    ``"+00:00"`` (the house pattern —
    ``daemon/repositories/message_queue/repository.py:164-168``) because
    ``datetime.fromisoformat`` did not accept ``"Z"`` before 3.11.
    """
    if isinstance(iso, datetime):
        dt = iso
    else:
        raw = str(iso)
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        # A naive input is ALREADY UTC by house convention.
        return dt.replace(tzinfo=None)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _rows_as_dicts(rows: Any) -> tuple[dict[str, Any], ...]:
    out: list[dict[str, Any]] = []
    for row in rows:
        mapping = row._mapping if hasattr(row, "_mapping") else row
        out.append(dict(mapping))
    return tuple(out)


def _classify_delivery(
    job_rows: tuple[dict[str, Any], ...],
    msg_rows: tuple[dict[str, Any], ...],
    task_rows: tuple[dict[str, Any], ...],
) -> DeliveryVerdict:
    """The §3.2 ladder. INVARIANT V: the order is load-bearing.

    The Task decides the turn FIRST (a terminal Task outranks a live-looking
    JobItem — R-B); within each layer the NEWEST row decides.
    """
    evidence = bool(job_rows or msg_rows or task_rows)

    def v(state: LineageVerdict, outcome: str | None = None) -> DeliveryVerdict:
        """The ONE evidence-bearing verdict shape.

        Every ladder rung except the empty ``NO_DELIVERY`` carries the SAME
        evidence (the three row tuples + ``evidence_nonempty``); only the
        state (and the landed outcome) differs. The construction is
        byte-identical to the per-rung constructions it replaces.
        """
        return DeliveryVerdict(
            state,
            outcome=outcome,
            evidence_nonempty=True,
            job_items=job_rows,
            messages=msg_rows,
            tasks=task_rows,
        )

    # STEP 1 — THE TASK IS THE TURN.
    if task_rows:
        newest = task_rows[0]
        status = str(newest.get("status"))
        if status in _LIVE_TASK_STATUSES:
            return v(LineageVerdict.LIVE)
        if status in _TERMINAL_TASK_STATUSES:
            return v(
                LineageVerdict.LANDED,
                outcome="completed" if status == "completed" else "error",
            )

    # STEP 2 — THE JOBITEM IS THE QUEUE'S MIRROR OF THE TURN.
    if job_rows:
        newest = job_rows[0]
        state = str(newest.get("admission_state"))
        if state in _LIVE_JOB_STATUSES:
            return v(LineageVerdict.LIVE)
        if state == "done":
            outcome = (
                "completed"
                if str(newest.get("terminal_reason")) == "completed"
                else "error"
            )
            return v(LineageVerdict.LANDED, outcome=outcome)
        if state == "dead":
            return v(LineageVerdict.DEAD, outcome="error")

    # STEP 3 — THE MESSAGEQUEUE IS THE ENQUEUE.
    if msg_rows:
        newest = msg_rows[0]
        if str(newest.get("status")) in _LIVE_MESSAGE_STATUSES:
            return v(LineageVerdict.LIVE)
        # A TERMINAL MQ row (completed/failed) with no newer turn signal:
        # the fire BEGAN but did not resolve — never a second delivery.
        return v(LineageVerdict.BEGAN)

    # STEP 4 — any live Task row that is not the newest.
    for row in task_rows[1:]:
        if str(row.get("status")) in _LIVE_TASK_STATUSES:
            return v(LineageVerdict.LIVE)

    # STEP 5/6 — any evidence at all, else no delivery.
    if evidence:
        return v(LineageVerdict.BEGAN)
    return DeliveryVerdict(LineageVerdict.NO_DELIVERY)


# W3 (plan council, binding) — per-source-id first-warning latch for the
# archive-PK collision path (AM-3). Collisions are REACHABLE (the generic
# REST create path accepts ``source_type="scheduler"`` with a
# caller-supplied id) and PERMANENT (an archived terminal row is never
# re-collectable), so without the latch the sweep would re-WARN hourly
# ≈ 24 noise lines/day forever. FIRST collision per id → WARNING +
# counted; the SAME id on later ticks → counted SILENTLY. The latch
# resets on daemon restart (acceptable: bounded by collided ids only).
# Lives at the IntegrityError catch site (this module) per phase4 §2
# AM-3 / decisions.md D1 AM-3.
_ARCHIVE_COLLISION_WARNED: set[str] = set()

# Terminal statuses the GC may collect (phase4 §5 predicate leg 3 —
# 'error' is EXCLUDED per SP-5/LEADER RULING 3: an error row preserves
# misconfigured-but-wanted intent; next user touch rewrites status).
_GC_TERMINAL_STATUSES = ("stopped", "cancelled")


# ── THE SYSTEM-ROW EXEMPTION (component 1.3(b), system-schedule-row-class,
#    2026-12-15) ───────────────────────────────────────────────────────────
#
# A SYSTEM-OWNED schedule row is NEVER collected by this GC — not while it
# is live, and NOT after it was cancelled.  The exemption consults the ONE
# canonical classifier
# (``daemon.services.schedule_row_class.is_system_row``): a row is SYSTEM
# iff ``system_owned is True`` OR ``config["system_key"]`` is non-empty —
# EITHER signal suffices, and the rule is deliberately STATUS-BLIND (a
# CANCELLED system row still carries its ``system_key``, so it is still a
# system row — and the row that supersedes it carries the same key).
#
# The exemption is asserted at BOTH decision points of the GC: the
# candidate scan (a system row is never offered as a candidate) and the
# destructive path (the locked re-assert refuses it even when the scan was
# bypassed — the AM-1 "never trust the earlier SELECT" doctrine).
#
# WHY THE IMPORT IS LAZY: a module-scope services import from this file is
# a STRUCTURAL CYCLE RISK, not a demonstrated breakage. The cycle is real
# in the dependency graph — ``daemon/services/__init__.py`` pulls modules
# that import ``daemon.repositories`` at module scope
# (``job_lock_manager.py``, ``context_messages.py``), re-entering the
# partially initialized repository package — but forcing the module-scope
# import still resolves in a fresh process today, so the lazy import is
# DEFENSIVE rather than load-bearing. The house pattern for this class of
# risk is the function-local import (``supersession_release.py`` does the
# same for every one of its imports).
def _is_system_row(row: Any) -> bool:
    """Is ``row`` a SYSTEM-OWNED schedule row?

    A thin delegation to the canonical row-class classifier
    (``daemon.services.schedule_row_class.is_system_row``) — NOT a second
    classifier.  The import is function-local (see the block comment above).
    """
    from daemon.services.schedule_row_class import is_system_row

    return is_system_row(row)


#: Skips are logged ONCE per source_id per process — the sweep runs hourly
#: and an unbounded WARNING per tick would drown the log (house latch
#: pattern: ``_ARCHIVE_COLLISION_WARNED`` in this same module).
_SYSTEM_ROW_SKIP_WARNED: set[str] = set()


def _note_system_row_skipped(row: Any, *, site: str) -> None:
    """Loudly record that the GC deliberately did NOT touch a system row.

    Silent protection is a bug: the operator must be able to see that a
    system-owned row exists in the GC-eligible shape and was left alone.
    """
    source_id = str(getattr(row, "source_id", "?") or "?")
    if source_id in _SYSTEM_ROW_SKIP_WARNED:
        return
    _SYSTEM_ROW_SKIP_WARNED.add(source_id)
    logger.warning(
        "[SourcesGC] system-owned schedule row skipped — PROTECTED from "
        "collection (%s): source_id=%s, label=%r, status=%r "
        "(the GC never collects a system-owned row in ANY status; it stays "
        "in place for the daemon to manage)",
        site,
        source_id,
        getattr(row, "name", None),
        getattr(row, "status", None),
    )


@dataclass
class GcCandidate:
    """One collectable scheduler row as selected by ``gc_find_candidates``.

    ``config_json`` is ``json.dumps()`` of the LIVE config dict and is
    the SOLE reconstruction input for a restored schedule (advisory C —
    no restore API exists in v1; update-of-missing raises). The
    one-shot|cron shape is derived at SERVICE layer from the config
    keys (``run_at`` / ``schedule`` — scheduler.py:511/:513), not here.
    """

    source_id: str
    name: str
    status: str
    updated_at: str
    age_days: float
    config_json: str


@dataclass
class GcRowResult:
    """Outcome of ONE ``gc_archive_and_delete`` attempt (per-source).

    ``skipped_reason`` values: ``not_found`` · ``system_owned`` (the
    component-1.3(b) exemption — a SYSTEM-OWNED row is NEVER collected,
    in ANY status; asserted FIRST among the locked-row legs) ·
    ``non_scheduler`` ·
    ``enabled`` · ``non_terminal_status`` · ``unparseable_updated_at`` ·
    ``not_old_enough`` · ``raced`` (the advisory-A DELETE matched 0 rows
    — a concurrent resume re-stamped the row) · ``archive_id_collision``
    (AM-3: a stale archive row already holds this id). ``error`` carries
    the exception text for the collision case; all other skips leave it
    ``None``. ``dry_run=True`` + ``skipped_reason=None`` means the
    predicate re-assert PASSED and the row WOULD have been collected.
    """

    source_id: str
    deleted: bool = False
    dry_run: bool = False
    archived_config: bool = False
    archived_executions: int = 0
    deleted_mappings: int = 0
    deleted_processed: int = 0
    deleted_executions: int = 0
    skipped_reason: str | None = None
    error: str | None = None


class SQLModelSourceRepository:
    """SQLModel-based Source repository for source configs, instance mappings, and message deduplication."""

    def __init__(self, engine: Engine):
        """Initialize repository with a database engine."""
        self.engine = engine

    def _get_dialect_insert(self, session: Session):
        """Get dialect-appropriate insert function for upsert operations.

        Generic ``sqlalchemy.insert()`` does not support
        ``on_conflict_do_update()`` — that method is dialect-specific. This
        helper returns the dialect-specific insert callable so the caller can
        chain ``on_conflict_do_update`` for both SQLite and PostgreSQL.

        Args:
            session: SQLAlchemy Session whose bound engine determines dialect.

        Returns:
            Dialect-specific insert callable. Both ``sqlite`` and
            ``postgresql`` dialect inserts support ``on_conflict_do_update``.
        """
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            return pg_insert
        return sqlite_insert

    # ==================== Source Config Operations ====================

    def create_source_config(
        self,
        source_type: str,
        name: str,
        config: dict[str, Any],
        credentials: str | None = None,
        enabled: bool = True,
        autostart: bool = True,
        source_id: str | None = None,
        system_owned: bool = False,
    ) -> SourceConfig:
        """Create a new source configuration.

        ``system_owned`` (disk-watchdog commission, 2026-12-13): the
        PROTECTION FLAG — only a daemon-side write path (the disk
        watchdog's hourly backstop) sets it True; every existing caller
        keeps the default False. Agent-facing create paths never pass
        it, so agents can never mint a protected row.

        Concurrency note (M11):
            This is an INSERT of a brand-new row. The ``config`` JSON/JSONB
            column is written exactly once, with the full dict supplied by the
            caller. There is no prior row to read first, so this path is
            **full-replace by design and safe** — no read-modify-write race.
            Per-key atomic updates of an existing config (e.g. the internal
            ``_run_counter`` bookkeeping field) go through
            ``increment_scheduler_run_counter``, which uses dialect-aware
            ``jsonb_set`` / ``json_set`` with ``RETURNING``.
        """
        with Session(self.engine) as session:
            now = datetime.now(timezone.utc).isoformat()
            source_id = source_id or str(uuid.uuid4())

            source_config = SourceConfig(
                source_id=source_id,
                source_type=source_type,
                name=name,
                config=config,
                credentials=credentials,
                enabled=enabled,
                autostart=autostart,
                system_owned=bool(system_owned),
                status=SourceStatus.STOPPED.value,
                error_message=None,
                created_at=now,
                updated_at=now,
            )
            
            session.add(source_config)
            session.commit()
            session.refresh(source_config)
            
            logger.info(f"Created source config: source_id={source_id}, name={name}")
            return source_config

    def update_source_config(
        self,
        source_id: str,
        source_type: str | None = None,
        name: str | None = None,
        config: dict[str, Any | None] = None,
        credentials: str | None = None,
        enabled: bool | None = None,
        autostart: bool | None = None,
    ) -> SourceConfig | None:
        """Update a source configuration.

        Concurrency note (M11):
            The ``config`` field is **always written as a full replace**:
            ``source_config.config = config`` assigns the supplied dict
            wholesale inside the SQLAlchemy UPDATE. Callers are expected to
            build and pass a complete config object — there is no partial
            key-level merge at this layer, so the JSON/JSONB column is never
            subject to a read-modify-write race in this repository method.
            If a future caller needs to mutate a single nested key, route
            through the ``increment_scheduler_run_counter``-style dialect-aware
            ``jsonb_set`` / ``json_set`` ``RETURNING`` pattern rather than
            reintroducing a Python read-modify-write here.
        """
        with Session(self.engine) as session:
            # W6 fix (leader-authorized): acquire the PARENT row lock FIRST,
            # before any child delete. Both delete paths (this one and
            # gc_archive_and_delete) now take the parent lock first -> no
            # lock-order cycle -> no PG deadlock. Previously this method
            # deleted children (taking child row locks) then deleted the
            # parent (taking the parent lock) while gc_archive_and_delete
            # did the reverse (parent lock first, then child deletes) ->
            # circular wait on the same source_id. Delete order, return
            # shape, and all other behavior are unchanged beyond locking.
            source_config = session.get(SourceConfig, source_id, with_for_update=True)
            if source_config is None:
                return None
            
            if source_type is not None:
                source_config.source_type = source_type
            if name is not None:
                source_config.name = name
            if config is not None:
                source_config.config = config
            if credentials is not None:
                source_config.credentials = credentials
            if enabled is not None:
                source_config.enabled = enabled
            if autostart is not None:
                source_config.autostart = autostart
            
            source_config.updated_at = datetime.now(timezone.utc).isoformat()
            try:
                session.commit()
            except StaleDataError:
                # W7: a concurrent GC delete (or any other writer that
                # removed the row) between our read and commit makes the
                # ORM flush target a vanished row. Treat as "not found" so
                # the caller (scheduling_service resume path) maps it to
                # the honest 404-family outcome instead of HTTP 500.
                session.rollback()
                logger.info(
                    f"Source config vanished during update (concurrent "
                    f"delete): source_id={source_id}"
                )
                return None
            session.refresh(source_config)
            
            logger.info(f"Updated source config: source_id={source_id}")
            return source_config

    def increment_scheduler_run_counter(self, source_id: str) -> int | None:
        """Atomically increment and return the scheduler run counter for a source.

        The counter is stored in the source's config field (_run_counter) so it persists
        even if sessions crash. Initializes to 0 if not present.

        Uses atomic SQL with a dialect-aware JSON update and RETURNING to avoid
        race conditions on both SQLite (``json_set``/``json_extract``) and
        PostgreSQL (``jsonb_set``/``->>``).

        Args:
            source_id: The source ID to increment the counter for.

        Returns:
            The new counter value, or None if the source was not found.
        """
        with Session(self.engine) as session:
            # Dialect-aware atomic update of the JSON ``_run_counter`` field.
            # SQLite uses json_set/json_extract; PostgreSQL uses jsonb_set/->>.
            if session.bind is not None and session.bind.dialect.name == "postgresql":
                update_sql = text("""
                    UPDATE source_configs
                    SET config = jsonb_set(
                        COALESCE(config, '{}'::jsonb),
                        '{_run_counter}',
                        to_jsonb(
                            COALESCE((config->>'_run_counter')::int, 0) + 1
                        )
                    ),
                    updated_at = :updated_at
                    WHERE source_id = :source_id
                    RETURNING (config->>'_run_counter')::int AS counter
                """)
            else:
                update_sql = text("""
                    UPDATE source_configs
                    SET config = json_set(
                        COALESCE(config, '{}'),
                        '$._run_counter',
                        COALESCE(CAST(json_extract(config, '$._run_counter') AS INTEGER), 0) + 1
                    ),
                    updated_at = :updated_at
                    WHERE source_id = :source_id
                    RETURNING CAST(json_extract(config, '$._run_counter') AS INTEGER) as counter
                """)
            result = session.execute(
                update_sql,
                {"source_id": source_id, "updated_at": datetime.now(timezone.utc).isoformat()},
            ).fetchone()

            session.commit()

            if result is None:
                logger.warning(f"Source not found for run counter increment: source_id={source_id}")
                return None

            new_counter = result[0]
            logger.debug(f"Incremented run counter: source_id={source_id}, new_value={new_counter}")
            return new_counter

    def get_source_config(self, source_id: str) -> SourceConfig | None:
        """Get a source configuration by source_id."""
        with Session(self.engine) as session:
            return session.get(SourceConfig, source_id)

    # ------------------------------------------------------------------
    # Scheduler deferred-delivery episode state (commission
    # ``scheduler-deferred-alarm-delivery``; plan §(c) C0 / decisions.md
    # DEC-9, DEC-12, DEC-19, DEC-22).
    # ------------------------------------------------------------------
    #
    # The episode carrier rides the ``source_configs.config`` JSON/JSONB
    # column as ATOMIC siblings of ``_run_counter`` (the same
    # dialect-aware ``jsonb_set`` / ``json_set`` + ``RETURNING`` pattern as
    # ``increment_scheduler_run_counter`` above):
    #
    #   ``_defer_gen``        — the generation number (canonical spelling;
    #                            the architect's ``_deferred_gen`` is
    #                            SUPERSEDED)
    #   ``_defer_message_id`` — the live delivery's ``message_id`` (the
    #                            forward-carried coalescing anchor — the
    #                            predecessor is NEVER matched by
    #                            idempotency key)
    #   ``_defer_count``      — the occurrences coalesced into the current
    #                            generation
    #   ``_defer_since``      — the NON-DELIVERY episode start (set-if-
    #                            absent; the 24h age cap's clock)
    #
    # NEVER a Python read-modify-write: ``update_source_config`` replaces
    # the whole ``config`` dict (its docstring forbids per-key mutation),
    # so a per-key update MUST go through this method.

    def apply_scheduler_defer_state(
        self,
        source_id: str,
        *,
        count_delta: int = 0,
        count_cap: int = 16,
        gen_delta: int = 0,
        set_message_id: str | None = None,
        set_since: str | None = None,
        reset_count: bool = False,
        clear_since: bool = False,
        clear_message_id: bool = False,
    ) -> dict[str, Any] | None:
        """Atomically apply the scheduler deferral-episode state mutation.

        ONE dialect-aware statement (``UPDATE ... RETURNING``) — never a
        Python read-modify-write.  The clearing parameters are IN the
        signature on purpose: set-if-absent alone can OPEN an episode but
        never CLOSE one, so a recurring schedule would re-trip the age cap
        forever (plan §(c) C0, "should-fix d").

        Args:
            source_id: The scheduler row's source id.
            count_delta: Occurrences to add to ``_defer_count`` (capped at
                ``count_cap``; ``GREATEST``/``MAX`` floor 0).
            count_cap: The saturation cap for ``_defer_count`` (the
                ``SchedulingConfig.defer_max_count`` value).
            gen_delta: Generations to add to ``_defer_gen``.
            set_message_id: Set ``_defer_message_id`` to this value.
            set_since: Set ``_defer_since`` — SET-IF-ABSENT (``COALESCE``
                inside the statement, so a plain overwrite would reset the
                age each cycle and the age cap would never trip).
            reset_count: Reset ``_defer_count`` to 0 before applying
                ``count_delta`` (the generation-rollover reset).
            clear_since: Clear ``_defer_since`` (the episode ends).
            clear_message_id: Clear ``_defer_message_id``.

            Precedence: when both are given, ``set_message_id`` wins over
            ``clear_message_id`` and ``set_since`` wins over
            ``clear_since``.

        Returns:
            The updated ``config`` dict, or ``None`` when the row was not
            found.
        """
        params: dict[str, Any] = {
            "source_id": source_id,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "count_delta": int(count_delta),
            "count_cap": int(count_cap),
            "gen_delta": int(gen_delta),
        }

        # ---- the fragments (dialect-specific expressions) ---------------
        gen_fragment = (
            "COALESCE(CAST(json_extract(config, '$._defer_gen') AS INTEGER), 0) + :gen_delta"
        )
        count_fragment = (
            "MIN(:count_cap, MAX(0, COALESCE(CAST(json_extract(config, '$._defer_count') "
            "AS INTEGER), 0) + :count_delta))"
        )
        if reset_count:
            count_fragment = "MIN(:count_cap, MAX(0, :count_delta))"

        with Session(self.engine) as session:
            is_pg = session.bind is not None and session.bind.dialect.name == "postgresql"

            if is_pg:
                # PostgreSQL: ``jsonb_set`` on a JSONB column.  The merge
                # operator (``||``) replaces the WHOLE value of each key
                # (the keys are scalars, so a deep merge is not needed).
                #
                # Every bound parameter carries an EXPLICIT cast: PG cannot
                # resolve the type of an uncast bind parameter inside
                # ``LEAST`` / ``GREATEST`` / ``jsonb_build_object``
                # ("could not determine polymorphic type because input has
                # type unknown").
                pieces: list[str] = []
                if gen_delta:
                    pieces.append(
                        "'_defer_gen', to_jsonb(COALESCE((config->>'_defer_gen')::int, 0) "
                        "+ CAST(:gen_delta AS int))"
                    )
                if reset_count or count_delta:
                    if reset_count:
                        pg_count = (
                            "LEAST(CAST(:count_cap AS int), "
                            "GREATEST(0, CAST(:count_delta AS int)))"
                        )
                    else:
                        pg_count = (
                            "LEAST(CAST(:count_cap AS int), GREATEST(0, "
                            "COALESCE((config->>'_defer_count')::int, 0) "
                            "+ CAST(:count_delta AS int)))"
                        )
                    pieces.append(f"'_defer_count', to_jsonb({pg_count})")
                if set_message_id is not None:
                    pieces.append(
                        "'_defer_message_id', to_jsonb(CAST(:set_message_id AS text))"
                    )
                elif clear_message_id:
                    pieces.append("'_defer_message_id', NULL::jsonb")
                if set_since is not None:
                    # SET-IF-ABSENT (COALESCE) — a plain overwrite would
                    # reset the age on every cycle and the cap would never
                    # trip (decisions.md DEC-22).
                    pieces.append(
                        "'_defer_since', to_jsonb(COALESCE(config->>'_defer_since', "
                        "CAST(:set_since AS text)))"
                    )
                elif clear_since:
                    pieces.append("'_defer_since', NULL::jsonb")
                if not pieces:
                    # Nothing to mutate — read the row back unchanged.
                    row = session.get(SourceConfig, source_id)
                    return dict(row.config or {}) if row is not None else None
                update_sql = text(
                    "UPDATE source_configs "
                    "SET config = COALESCE(config, '{}'::jsonb) || jsonb_build_object("
                    + ", ".join(pieces)
                    + "), updated_at = :updated_at "
                    "WHERE source_id = :source_id "
                    "RETURNING config"
                )
            else:
                # SQLite: ``json_set`` with one path/value pair per key.
                pieces = []
                if gen_delta:
                    pieces.append(f"'$._defer_gen', {gen_fragment}")
                if reset_count or count_delta:
                    pieces.append(f"'$._defer_count', {count_fragment}")
                if set_message_id is not None:
                    pieces.append("'$._defer_message_id', :set_message_id")
                elif clear_message_id:
                    pieces.append("'$._defer_message_id', NULL")
                if set_since is not None:
                    pieces.append(
                        "'$._defer_since', COALESCE(json_extract(config, '$._defer_since'), :set_since)"
                    )
                elif clear_since:
                    pieces.append("'$._defer_since', NULL")
                if not pieces:
                    row = session.get(SourceConfig, source_id)
                    return dict(row.config or {}) if row is not None else None
                update_sql = text(
                    "UPDATE source_configs "
                    "SET config = json_set(COALESCE(config, '{}'), "
                    + ", ".join(pieces)
                    + "), updated_at = :updated_at "
                    "WHERE source_id = :source_id "
                    "RETURNING config"
                )

            if set_message_id is not None:
                params["set_message_id"] = set_message_id
            if set_since is not None:
                params["set_since"] = set_since

            result = session.execute(update_sql, params).fetchone()
            session.commit()

            if result is None:
                logger.warning(
                    "Source not found for scheduler defer-state update: source_id=%s",
                    source_id,
                )
                return None

            new_config = result[0]
            if isinstance(new_config, str):
                import json as _json

                new_config = _json.loads(new_config)
            return dict(new_config or {})

    def get_source_config_by_name(self, name: str) -> SourceConfig | None:
        """Get a source configuration by name."""
        with Session(self.engine) as session:
            stmt = select(SourceConfig).where(SourceConfig.name == name)
            return session.exec(stmt).first()

    def list_source_configs(
        self,
        enabled: bool | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[SourceConfig]:
        """List source configurations with optional filters.

        ``limit``/``offset`` page ONE window of rows ordered
        ``created_at DESC``. The default ``limit=100`` is a page size for
        paged callers — it is NOT a completeness contract: callers that
        must observe EVERY row (boot auto-start, unpaged listings) page
        with a fixed page size (``SOURCE_CONFIG_PAGE_SIZE``) until a short
        page instead of relying on this default (wi-b97ec302: >100 newer
        inert scheduler rows evicted the oldest chat rows from page 1).
        """
        with Session(self.engine) as session:
            stmt = select(SourceConfig)
            
            if enabled is not None:
                stmt = stmt.where(SourceConfig.enabled == enabled)
            if status is not None:
                stmt = stmt.where(SourceConfig.status == status)
            
            stmt = stmt.order_by(col(SourceConfig.created_at).desc()).offset(offset).limit(limit)
            return list(session.exec(stmt))

    def count_source_configs(
        self,
        enabled: bool | None = None,
        status: str | None = None,
    ) -> int:
        """Count source configurations with the same filters as ``list_source_configs``.

        Dialect-safe aggregate (plain ``COUNT(*)`` — identical on SQLite
        and PostgreSQL). Used by the LIST surfaces so a paged response can
        carry the untruncated ``total`` alongside the returned page.
        """
        with Session(self.engine) as session:
            stmt = select(func.count()).select_from(SourceConfig)
            if enabled is not None:
                stmt = stmt.where(SourceConfig.enabled == enabled)
            if status is not None:
                stmt = stmt.where(SourceConfig.status == status)
            return int(session.exec(stmt).one())

    def update_source_status(
        self,
        source_id: str,
        status: str,
        error_message: str | None = None,
    ) -> SourceConfig | None:
        """Update the status of a source configuration."""
        with Session(self.engine) as session:
            # W6 fix (leader-authorized): acquire the PARENT row lock FIRST,
            # before any child delete. Both delete paths (this one and
            # gc_archive_and_delete) now take the parent lock first -> no
            # lock-order cycle -> no PG deadlock. Previously this method
            # deleted children (taking child row locks) then deleted the
            # parent (taking the parent lock) while gc_archive_and_delete
            # did the reverse (parent lock first, then child deletes) ->
            # circular wait on the same source_id. Delete order, return
            # shape, and all other behavior are unchanged beyond locking.
            source_config = session.get(SourceConfig, source_id, with_for_update=True)
            if source_config is None:
                logger.warning(f"Source not found for status update: source_id={source_id}")
                return None

            if not SourceStatus.is_valid(status):
                raise ValueError(f"Invalid status: {status}")

            source_config.status = status
            source_config.error_message = error_message
            source_config.updated_at = datetime.now(timezone.utc).isoformat()

            session.commit()
            session.refresh(source_config)

            logger.info(f"Updated source status: source_id={source_id}, status={status}")
            return source_config

    def cancel_source_config(self, source_id: str) -> SourceConfig | None:
        """Atomically transition a source to terminal CANCELLED state (ADR-007).

        Writes ``enabled=False`` AND ``status='cancelled'`` in ONE session /
        commit. Replaces the previous plan's two-call sequence
        (``update_source_config`` + ``update_source_status`` were independent
        sessions, see architecture §3.2) — the atomic method honors the
        plan's own "same transaction" contract honestly.

        Cancel is terminal — the row cannot be re-armed via ``start`` (the
        boot filter at ``registry.py:292`` skips ``status in {STOPPED,
        CANCELLED}``). Cancel NEVER routes through ``delete_source_config``
        (which would purge ``schedule_executions`` history at
        ``repository.py:281-284``).

        Returns:
            The updated SourceConfig row, or ``None`` if the source_id
            does not exist.
        """
        if not SourceStatus.is_valid(SourceStatus.CANCELLED.value):
            # Defensive: invariant guard so a future rename of the enum
            # value fails loud at the cancel site rather than silently
            # writing an invalid status.
            raise RuntimeError(
                "SourceStatus.CANCELLED is not a valid enum value; "
                "the cancel path is broken (architecture §3.2 invariant)."
            )
        with Session(self.engine) as session:
            # W6 fix (leader-authorized): acquire the PARENT row lock FIRST,
            # before any child delete. Both delete paths (this one and
            # gc_archive_and_delete) now take the parent lock first -> no
            # lock-order cycle -> no PG deadlock. Previously this method
            # deleted children (taking child row locks) then deleted the
            # parent (taking the parent lock) while gc_archive_and_delete
            # did the reverse (parent lock first, then child deletes) ->
            # circular wait on the same source_id. Delete order, return
            # shape, and all other behavior are unchanged beyond locking.
            source_config = session.get(SourceConfig, source_id, with_for_update=True)
            if source_config is None:
                logger.warning(
                    f"Source not found for cancel: source_id={source_id}"
                )
                return None

            source_config.enabled = False
            source_config.status = SourceStatus.CANCELLED.value
            source_config.updated_at = datetime.now(timezone.utc).isoformat()

            session.commit()
            session.refresh(source_config)

            logger.info(
                f"Atomically cancelled source: source_id={source_id}, "
                f"status={source_config.status}, enabled={source_config.enabled}"
            )
            return source_config

    def delete_source_config(self, source_id: str) -> dict[str, Any]:
        """Delete a source configuration and all associated mappings."""
        with Session(self.engine) as session:
            # W6 fix (leader-authorized): acquire the PARENT row lock FIRST,
            # before any child delete. Both delete paths (this one and
            # gc_archive_and_delete) now take the parent lock first -> no
            # lock-order cycle -> no PG deadlock. Previously this method
            # deleted children (taking child row locks) then deleted the
            # parent (taking the parent lock) while gc_archive_and_delete
            # did the reverse (parent lock first, then child deletes) ->
            # circular wait on the same source_id. Delete order, return
            # shape, and all other behavior are unchanged beyond locking.
            source_config = session.get(SourceConfig, source_id, with_for_update=True)
            if source_config is None:
                logger.warning(f"Source config not found for deletion: source_id={source_id}")
                return {"deleted": False, "source_id": source_id, "error": "Not found"}
            
            # Delete all mappings for this source
            session.exec(
                sql_delete(InstanceMapping).where(InstanceMapping.source_id == source_id)
            )
            
            # Delete processed messages for this source
            session.exec(
                sql_delete(ProcessedMessage).where(ProcessedMessage.source_id == source_id)
            )
            
            # Delete schedule executions for this source
            session.exec(
                sql_delete(ScheduleExecution).where(ScheduleExecution.schedule_id == source_id)
            )
            
            # Delete source config
            session.delete(source_config)
            session.commit()
            
            logger.info(f"Deleted source config and associated data: source_id={source_id}")
            return {
                "deleted": True,
                "source_id": source_id,
                "name": source_config.name
            }

    # ==================== Source-GC Operations ====================

    @staticmethod
    def _gc_parse_age_seconds(
        updated_at: str | None, now: datetime
    ) -> float | None:
        """Parse a ``updated_at`` ISO stamp into an age in seconds.

        Returns ``None`` when the stamp is missing or unparseable — the
        caller SKIPS + counts (fail-MISS: never delete on unprovable
        age). A naive parsed stamp is attached UTC under the documented
        assume-UTC policy (``daemon/services/timestamps.py`` doctrine).
        """
        if not updated_at:
            return None
        try:
            parsed = datetime.fromisoformat(str(updated_at))
        except (TypeError, ValueError):
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = now - parsed
        return age.total_seconds()

    def gc_find_candidates(
        self,
        *,
        retention_days: int,
        now: datetime,
        limit: int,
    ) -> tuple[list[GcCandidate], int]:
        """Select collectable scheduler rows for one GC tick.

        Predicate (phase4 §5 — single source of truth, repo layer):
        ``source_type == 'scheduler' AND enabled == False AND status IN
        ('stopped','cancelled') AND age(now - fromisoformat(updated_at))
        > retention_days`` — AND the SYSTEM-ROW EXEMPTION leg (component
        1.3(b)): a row for which ``is_system_row(row)`` is True is NEVER
        collectable, in ANY status (the rule is deliberately status-blind,
        so a CANCELLED system row is exempt too). The type/enabled/status
        legs prefilter in SQL; the SYSTEM-ROW and AGE legs evaluate in
        Python against the loaded rows (the system leg consults the
        canonical classifier, which reads the JSON ``config["system_key"]``
        signal — not expressible portably in the SQL prefilter; the age
        leg parses ``updated_at`` at 103-row scale). Unparseable/missing
        age → SKIP + count (fail-MISS). ``ORDER BY updated_at ASC`` (AM-2):
        oldest-first, so the batch cap defers the NEWEST rows
        deterministically.

        NOTE (batch-window nuance): a system row that is itself in the
        disabled+terminal shape may occupy one slot of the ``limit``
        window before the Python exclusion drops it — the sweep then
        returns fewer than ``limit`` collectable rows for that tick.
        System rows are daemon-minted and few; accepted as fail-safe
        (fewer deletions, never more).

        Args:
            retention_days: Age threshold in days. Re-checked >= 1
                here (the config knob is fail-fast ``ge=1``; the repo
                does not trust its callers).
            now: Timezone-aware reference instant for the age math.
            limit: Batch cap for this tick (``>= 1``).

        Returns:
            ``(candidates, skipped_unparseable)`` — at most ``limit``
            candidates, oldest ``updated_at`` first, plus the number of
            prefiltered rows whose age could not be proven.
        """
        retention_days = max(1, int(retention_days))
        limit = max(1, int(limit))
        with Session(self.engine) as session:
            stmt = (
                select(SourceConfig)
                .where(SourceConfig.source_type == "scheduler")
                .where(SourceConfig.enabled == False)  # noqa: E712 — SQL prefilter leg
                .where(
                    col(SourceConfig.status).in_(_GC_TERMINAL_STATUSES)
                )
                .order_by(col(SourceConfig.updated_at).asc())
                .limit(limit)
            )
            rows = list(session.exec(stmt))

        candidates: list[GcCandidate] = []
        skipped_unparseable = 0
        for row in rows:
            # ── THE SYSTEM-ROW EXEMPTION LEG (component 1.3(b)) ──────────
            # A SYSTEM-OWNED row is NEVER collectable — in ANY status.
            # Status-blind on purpose: the canonical classifier says a row
            # is SYSTEM iff system_owned is True OR config["system_key"] is
            # non-empty, so a CANCELLED system row is still a system row.
            # Evaluated in Python because the key signal lives inside the
            # JSON ``config`` column (not portable SQL).
            if _is_system_row(row):
                _note_system_row_skipped(row, site="candidate scan")
                continue
            age_seconds = self._gc_parse_age_seconds(row.updated_at, now)
            if age_seconds is None:
                skipped_unparseable += 1
                continue
            if age_seconds <= retention_days * _SECONDS_PER_DAY:
                # Within retention — not collectable. SQL cannot do
                # this leg soundly (ISO TEXT comparison), so rows that
                # fail it are simply dropped here (not "skips" — they
                # are not GC-eligible yet).
                continue
            candidates.append(
                GcCandidate(
                    source_id=row.source_id,
                    name=row.name,
                    status=row.status,
                    updated_at=row.updated_at,
                    age_days=age_seconds / _SECONDS_PER_DAY,
                    config_json=json.dumps(row.config or {}),
                )
            )
        return candidates, skipped_unparseable

    def gc_count_error_rows(self) -> int:
        """Count scheduler rows parked at ``status='error'`` (SP-5/AM-7).

        Cheap ``COUNT(*)`` telemetry for the sweep report — the
        phase-9.3-planner revisit trigger reads this instead of
        folklore. Error rows are NEVER collected (excluded by the
        terminal-status leg); this counter only OBSERVES them.
        """
        with Session(self.engine) as session:
            stmt = select(func.count()).select_from(SourceConfig).where(
                SourceConfig.source_type == "scheduler",
                SourceConfig.status == SourceStatus.ERROR.value,
            )
            return int(session.exec(stmt).one())

    def _archive_rows(self, session, locked, now):
        """Assemble + add the archive rows for one source (no commit).

        Returns the list of live ``ScheduleExecution`` rows archived so
        the caller can count them. Raises ``IntegrityError`` on an
        archive-PK collision (AM-3) — the caller owns the catch.
        """
        executions = list(
            session.exec(
                select(ScheduleExecution).where(
                    ScheduleExecution.schedule_id == locked.source_id
                )
            )
        )
        session.add(
            SourceConfigArchive(
                source_id=locked.source_id,
                source_type=locked.source_type,
                name=locked.name,
                config=json.dumps(locked.config or {}),
                enabled=bool(locked.enabled),
                autostart=bool(locked.autostart),
                status=locked.status,
                error_message=locked.error_message,
                created_at=locked.created_at,
                updated_at=locked.updated_at,
                archived_at=now.isoformat(),
            )
        )
        for execution in executions:
            session.add(
                ScheduleExecutionArchive(
                    execution_id=execution.execution_id,
                    schedule_id=execution.schedule_id,
                    triggered_at=execution.triggered_at,
                    instance_id=execution.instance_id,
                    status=execution.status,
                    error_message=execution.error_message,
                    completed_at=execution.completed_at,
                    archived_at=now.isoformat(),
                )
            )
        return executions

    def gc_archive_and_delete(
        self,
        *,
        source_id: str,
        now: datetime,
        retention_days: int = 14,
        dry_run: bool = False,
    ) -> GcRowResult:
        """Archive + delete ONE scheduler source row (ONE transaction).

        NEVER trusts the earlier ``gc_find_candidates`` SELECT (AM-1
        critical): inside the single transaction the row is re-read
        under ``with_for_update`` (house idiom,
        ``instance/repository.py:1988-1992``; renders no lock on SQLite
        per :1949-1954) and ALL FIVE predicate legs are re-asserted
        from the locked row — the SYSTEM-ROW EXEMPTION (component 1.3(b),
        asserted FIRST: a system-owned row is NEVER collectable in ANY
        status — live, stopped, or CANCELLED), source_type,
        ``enabled == False``, terminal status, and the AGE re-parsed from
        the FRESH ``updated_at``. A resume that landed between candidacy
        and this call re-stamps ``updated_at`` and/or flips ``enabled``;
        the re-assert (plus the advisory-A ``updated_at`` pin on the final
        DELETE, whose 0-rowcount ⇒ raced-skip) makes such a row
        skipped+counted instead of silently deleted.

        THE SYSTEM-ROW LEG is the load-bearing protection of component
        1.3(b) ("retention/GC never touches a system row"): it re-derives
        the row class from the LOCKED row via the canonical classifier
        (``daemon.services.schedule_row_class.is_system_row`` — flag OR
        non-empty ``config["system_key"]``, EITHER suffices), so even a
        direct call to this method with a system-owned ``source_id``
        cannot archive+delete the row or purge its ``schedule_executions``.

        Archive INSERTs are PLAIN and fail-loud (AM-3 — NEVER
        ``ON CONFLICT``): a colliding id means a STALE archive row for
        a re-created source, and absorbing the fresh snapshot silently
        would be audit corruption. ``IntegrityError`` → rollback →
        FIRST collision per source_id warns loudly via the
        ``_ARCHIVE_COLLISION_WARNED`` latch, later ticks for the same
        id count silently (W3) → skipped, sweep continues.

        Deletes run child-first (``delete_source_config`` :522-534
        parity): instance_mappings → processed_messages (parity no-op
        today — scheduler sources produce zero rows; kept for parity)
        → schedule_executions → source_config. The final DELETE
        additionally pins ``enabled = false AND status IN (terminal)
        AND updated_at = :locked_value`` (advisory A) — rowcount 0 ⇒
        raced-skip ⇒ rollback, NOTHING archived.

        Not-found → skipped, never raise. ``dry_run=True`` performs the
        full locked re-assert and reports the outcome WITHOUT writing
        (``deleted=False`` + ``dry_run=True`` + ``skipped_reason=None``
        = the row WOULD be collected).

        Signature note (recorded in the lane implementation-notes): the
        plan's binding signature is ``(*, source_id, now, dry_run)``,
        but its own AM-1 four-leg re-assert includes the AGE leg
        (P16's "drop a leg → RED" mutation needs it to have teeth), and
        an age check needs a retention threshold the signature does not
        carry. ``retention_days`` is therefore an ADDITIVE keyword with
        the shipped default (14) as the fail-closed fallback — the
        service always passes the live knob; plan-signature callers
        keep working and still get the age leg at production-default
        strength.
        """
        result = GcRowResult(source_id=source_id)
        with Session(self.engine) as session:
            locked = session.get(SourceConfig, source_id, with_for_update=True)
            if locked is None:
                result.skipped_reason = "not_found"
                return result

            # --- THE SYSTEM-ROW LEG (component 1.3(b)) — asserted FIRST ---
            # A SYSTEM-OWNED row is NEVER collectable, in ANY status. The
            # canonical classifier is status-blind by design: a CANCELLED
            # system row still carries its ``system_key``, so it is still a
            # system row (and the row that supersedes it carries the same
            # key). This leg must run BEFORE the archive INSERTs so a
            # protected row is neither archived nor deleted — even when
            # this method is called directly, bypassing the candidate scan.
            if _is_system_row(locked):
                _note_system_row_skipped(locked, site="archive+delete")
                result.skipped_reason = "system_owned"
                return result

            # --- AM-1: re-assert the remaining FOUR legs from the locked row ---
            if locked.source_type != "scheduler":
                result.skipped_reason = "non_scheduler"
                return result
            if locked.enabled:
                result.skipped_reason = "enabled"
                return result
            if locked.status not in _GC_TERMINAL_STATUSES:
                result.skipped_reason = "non_terminal_status"
                return result
            retention_days = max(1, int(retention_days))
            age_seconds = self._gc_parse_age_seconds(locked.updated_at, now)
            if age_seconds is None:
                result.skipped_reason = "unparseable_updated_at"
                return result
            if age_seconds <= retention_days * _SECONDS_PER_DAY:
                result.skipped_reason = "not_old_enough"
                return result

            if dry_run:
                result.dry_run = True
                return result

            # --- Archive INSERTs: PLAIN, fail-loud (AM-3) ---
            # The row assembly lives in ``_archive_rows`` (behaviour-
            # neutral extraction, tidier fold 6) so the IntegrityError
            # catch below stays the single owner of the collision path.
            try:
                executions = self._archive_rows(session, locked, now)
                session.flush()
            except IntegrityError as collision_err:
                session.rollback()
                result.skipped_reason = "archive_id_collision"
                result.error = str(collision_err)
                if source_id not in _ARCHIVE_COLLISION_WARNED:
                    _ARCHIVE_COLLISION_WARNED.add(source_id)
                    logger.warning(
                        f"[SourcesGC] archive id collision — stale archive "
                        f"row for a re-created source: source_id={source_id} "
                        f"(re-create with a FRESH id or purge the stale "
                        f"archive row); skipped"
                    )
                # Same id on a later tick: counted silently (no log line).
                return result

            # --- Child-first deletes (delete_source_config parity) ---
            result.deleted_mappings = session.exec(
                sql_delete(InstanceMapping).where(
                    InstanceMapping.source_id == source_id
                )
            ).rowcount
            result.deleted_processed = session.exec(
                sql_delete(ProcessedMessage).where(
                    ProcessedMessage.source_id == source_id
                )
            ).rowcount
            result.deleted_executions = session.exec(
                sql_delete(ScheduleExecution).where(
                    ScheduleExecution.schedule_id == source_id
                )
            ).rowcount

            # --- Final DELETE with the advisory-A pinned WHERE ---
            delete_stmt = sql_delete(SourceConfig).where(
                SourceConfig.source_id == source_id,
                SourceConfig.enabled == False,  # noqa: E712 — predicate pin
                col(SourceConfig.status).in_(_GC_TERMINAL_STATUSES),
                SourceConfig.updated_at == locked.updated_at,
            )
            deleted_count = session.exec(delete_stmt).rowcount
            if not deleted_count:
                # Raced-skip: a concurrent writer re-stamped the row
                # between the locked read and this DELETE (closes the
                # SQLite micro-window — with_for_update renders no lock
                # there). Roll back; archive NOTHING. Zero the per-row
                # telemetry: the child deletes above were rolled back, so
                # reporting them would claim rolled-back deletions (tidier).
                session.rollback()
                result.deleted_mappings = 0
                result.deleted_processed = 0
                result.deleted_executions = 0
                result.archived_executions = 0
                result.archived_config = False
                result.skipped_reason = "raced"
                return result

            session.commit()

            result.deleted = True
            result.archived_config = True
            result.archived_executions = len(executions)
            # NO per-row INFO here — the §8 observability contract is
            # FINAL: the tick summary line (§8.3, emitted by the
            # service) is the record, per-row lines are WARNING-only
            # (§8.6), and the durable trace is the archive tables
            # (§8.7). A mass-collect tick would otherwise flood the
            # log with one line per source.
            return result

    # ==================== Instance Mapping Operations ====================

    def create_instance_mapping(
        self,
        source_id: str,
        external_user_id: str,
        agent_instance_id: str,
        agent_id: str,
        agent_dir: str,
        metadata: dict[str, Any | None] = None,
        mapping_id: str | None = None,
    ) -> InstanceMapping:
        """Create or update an instance mapping (atomic dialect-aware upsert).

        Replaces the previous SELECT-then-INSERT/UPDATE pattern that produced
        duplicate mappings under concurrent first-message access from the same
        external user. We rely on the dialect-aware
        ``INSERT ... ON CONFLICT(source_id, external_user_id) DO UPDATE``,
        which is a single atomic round trip and is enforced by the
        ``uq_instance_mappings_source_user`` unique constraint added on the
        model.
        """
        with Session(self.engine) as session:
            now = datetime.now(timezone.utc).isoformat()
            mapping_id = mapping_id or str(uuid.uuid4())
            metadata_payload = metadata or {}

            insert_fn = self._get_dialect_insert(session)
            stmt = insert_fn(InstanceMapping).values(
                mapping_id=mapping_id,
                source_id=source_id,
                external_user_id=external_user_id,
                agent_instance_id=agent_instance_id,
                agent_id=agent_id,
                agent_dir=agent_dir,
                mapping_metadata=metadata_payload,
                last_message_at=now,
                created_at=now,
            ).on_conflict_do_update(
                index_elements=["source_id", "external_user_id"],
                set_={
                    "agent_instance_id": agent_instance_id,
                    "agent_id": agent_id,
                    "agent_dir": agent_dir,
                    "mapping_metadata": metadata_payload,
                    "last_message_at": now,
                },
            )
            session.execute(stmt)
            session.commit()

            mapping = session.exec(
                select(InstanceMapping).where(
                    InstanceMapping.source_id == source_id,
                    InstanceMapping.external_user_id == external_user_id,
                )
            ).first()
            logger.info(
                f"Upserted instance mapping: source_id={source_id}, "
                f"external_user_id={external_user_id}, mapping_id={mapping.mapping_id if mapping else mapping_id}"
            )
            return mapping

    def get_instance_mapping(
        self,
        source_id: str,
        external_user_id: str,
    ) -> InstanceMapping | None:
        """Get an instance mapping by source_id and external_user_id."""
        with Session(self.engine) as session:
            stmt = select(InstanceMapping).where(
                InstanceMapping.source_id == source_id,
                InstanceMapping.external_user_id == external_user_id
            )
            return session.exec(stmt).first()

    def get_instance_mapping_by_instance(
        self,
        agent_instance_id: str,
    ) -> InstanceMapping | None:
        """Get an instance mapping by agent_instance_id."""
        with Session(self.engine) as session:
            stmt = select(InstanceMapping).where(
                InstanceMapping.agent_instance_id == agent_instance_id
            )
            return session.exec(stmt).first()

    def list_instance_mappings_for_instance(
        self,
        agent_instance_id: str,
    ) -> list[InstanceMapping]:
        """ALL mapping rows whose current target is ``agent_instance_id``.

        The standing-duty classifier's C1 carrier (plan §5.2): the
        self-alarm rows ``(source_id, source_id)`` are distinguished from
        the chat binding by their ``mapping_metadata`` sub-flags
        (``bound_to_caller`` / ``caller_instance_id``), which are filtered
        by the CALLER — this reader deliberately returns every row so it
        stays a plain, unfiltered read (the single-row
        ``get_instance_mapping_by_instance`` above is NOT sufficient: an
        instance with both a chat binding and self-alarm arms is
        ambiguous under that call).
        """
        with Session(self.engine) as session:
            stmt = select(InstanceMapping).where(
                InstanceMapping.agent_instance_id == agent_instance_id
            )
            return list(session.exec(stmt).all())

    def repoint_instance_mapping(
        self,
        source_id: str,
        external_user_id: str,
        new_agent_instance_id: str,
        expected_predecessor_instance_id: str,
    ) -> bool:
        """Compare-and-set re-point of a binding (plan §2.2 / §3.7).

        ``UPDATE instance_mappings SET agent_instance_id = :new WHERE
        source_id = :sid AND external_user_id = :euid AND
        agent_instance_id = :expected`` — touches NO other column. NEVER
        the wholesale upsert (:meth:`create_instance_mapping`, whose
        ``ON CONFLICT`` SET replaces ``mapping_metadata`` wholesale and
        would drop the self-alarm binding keys / re-open E1) and NEVER a
        delete. The CAS IS the concurrency guard (no ``SELECT … FOR
        UPDATE`` exists here): a loser's 0-row result means the binding
        already moved; the caller re-reads, never overwrites.

        Returns True iff exactly one row was re-pointed.
        """
        with Session(self.engine) as session:
            result = session.execute(
                text(
                    "UPDATE instance_mappings "
                    "SET agent_instance_id = :new "
                    "WHERE source_id = :sid "
                    "  AND external_user_id = :euid "
                    "  AND agent_instance_id = :expected"
                ),
                {
                    "new": new_agent_instance_id,
                    "sid": source_id,
                    "euid": external_user_id,
                    "expected": expected_predecessor_instance_id,
                },
            )
            session.commit()
            return int(result.rowcount or 0) == 1

    def list_instance_mappings_by_instance(
        self,
        agent_instance_id: str,
    ) -> list[InstanceMapping]:
        """List ALL instance mappings bound to one agent instance.

        The singular ``get_instance_mapping_by_instance`` returns
        ``.first()`` and is UNFILTERED — an instance can hold BOTH a chat
        mapping and a self-alarm mapping under different unique keys, so
        a release path that needs the FULL per-instance handle list (the
        supersede schedule release — the disk-watchdog commission's
        ``release_schedules_for_supersede`` consumer) needs every row,
        not the first. Order is deterministic on ``mapping_id`` so a
        re-run of the release visits the same rows in the same order.
        """
        with Session(self.engine) as session:
            stmt = (
                select(InstanceMapping)
                .where(InstanceMapping.agent_instance_id == agent_instance_id)
                .order_by(col(InstanceMapping.mapping_id))
            )
            return list(session.exec(stmt))

    def update_mapping_last_message(
        self,
        source_id: str,
        external_user_id: str,
    ) -> bool:
        """Update the last_message_at timestamp for an instance mapping."""
        with Session(self.engine) as session:
            mapping = session.exec(
                select(InstanceMapping).where(
                    InstanceMapping.source_id == source_id,
                    InstanceMapping.external_user_id == external_user_id
                )
            ).first()
            if mapping is None:
                return False
            
            mapping.last_message_at = datetime.now(timezone.utc).isoformat()
            session.commit()
            
            logger.debug(
                f"Updated last_message_at: source_id={source_id}, external_user_id={external_user_id}"
            )
            return True

    def delete_instance_mapping(self, mapping_id: str) -> dict[str, Any]:
        """Delete an instance mapping."""
        with Session(self.engine) as session:
            mapping = session.get(InstanceMapping, mapping_id)
            if mapping is None:
                logger.warning(f"Instance mapping not found for deletion: mapping_id={mapping_id}")
                return {"deleted": False, "mapping_id": mapping_id, "error": "Not found"}
            
            session.delete(mapping)
            session.commit()
            
            logger.info(f"Deleted instance mapping: mapping_id={mapping_id}")
            return {"deleted": True, "mapping_id": mapping_id}

    def list_instance_mappings(
        self,
        source_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[InstanceMapping]:
        """List all instance mappings for a source."""
        with Session(self.engine) as session:
            stmt = (
                select(InstanceMapping)
                .where(InstanceMapping.source_id == source_id)
                .order_by(col(InstanceMapping.last_message_at).desc())
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def cleanup_inactive_mappings(
        self,
        max_age_days: int = 30,
    ) -> int:
        """Clean up inactive instance mappings older than max_age_days."""
        with Session(self.engine) as session:
            cutoff_time = datetime.now(timezone.utc) - timedelta(days=max_age_days)
            cutoff_str = cutoff_time.isoformat()
            
            # Find inactive mappings
            stmt = select(InstanceMapping).where(
                ((InstanceMapping.last_message_at == None) & (InstanceMapping.created_at < cutoff_str))
                | ((InstanceMapping.last_message_at != None) & (InstanceMapping.last_message_at < cutoff_str))
            )
            inactive_mappings = list(session.exec(stmt))
            
            # Delete them
            for mapping in inactive_mappings:
                session.delete(mapping)
            
            session.commit()
            
            deleted_count = len(inactive_mappings)
            if deleted_count > 0:
                logger.info(f"Cleaned up {deleted_count} inactive instance mappings older than {max_age_days}d")
            
            return deleted_count

    # ==================== Deduplication Operations ====================

    def check_and_mark_processed(
        self,
        source_id: str,
        external_message_id: str,
    ) -> bool:
        """Check if a message has already been processed and mark it as processed.
        
        Uses atomic check-and-insert with UNIQUE constraint.
        
        Note: This is an atomic operation - if INSERT succeeds, the message
        is marked as processed. If the caller fails to handle the message,
        it will be permanently dropped. Callers must handle their own errors
        before calling this if different behavior is needed.
        
        Returns:
            True if message was already processed (duplicate).
            False if this is a new message (and now marked as processed).
        """
        with Session(self.engine) as session:
            now = datetime.now(timezone.utc).isoformat()
            
            processed = ProcessedMessage(
                source_id=source_id,
                external_message_id=external_message_id,
                processed_at=now,
            )
            
            try:
                session.add(processed)
                session.commit()
                return False  # New message, not a duplicate
            except IntegrityError:
                # Unique constraint violation - message already exists
                session.rollback()
                logger.debug(
                    f"Duplicate message detected: source_id={source_id}, "
                    f"external_message_id={external_message_id}"
                )
                return True  # Duplicate

    # ── Seam A2: the inbound spool (tri-state) ──────────────────────────
    # ``check_and_mark_processed`` above is BYTE-IDENTICAL (CG-2 hash pin).
    # The registry ALONE uses the methods below; the mapper's True=duplicate
    # wrapper keeps calling the bool method unchanged.

    def spool_inbound(
        self,
        source_id: str,
        external_message_id: str,
        *,
        payload: dict[str, Any],
        edit_token: str | None = None,
    ) -> Literal["new", "redrive", "dedup"]:
        """Persist the inbound BEFORE the mint (W1) and decide delivery.

        The state machine (seam-a §3) — the bool contract is NOT reused:

        * absent row            → ONE INSERT (identity + 'marked' + payload
          + token) → ``"new"`` (AC-A2.10: no insert-then-update — a
          ``marked`` row with a NULL payload is a torn/corrupt T5 shape).
        * state marked | lost   → unchanged → ``"redrive"`` (a prior
          attempt never reached a delivery commit).
        * state enqueued, same token (or both None) → ``"dedup"`` (legacy
          DB-default rows are enqueued ⇒ dedup by construction, W-3).
        * state enqueued, NEW non-NULL token → UPDATE state/payload/token
          → ``"redrive"`` (W-8: an EDIT is always dispatched).

        NO payload text is logged here (AC-A2.4) — ids and state only.
        """
        with Session(self.engine) as session:
            now = datetime.now(timezone.utc).isoformat()
            row = session.get(
                ProcessedMessage, (source_id, external_message_id)
            )
            if row is None:
                session.add(
                    ProcessedMessage(
                        source_id=source_id,
                        external_message_id=external_message_id,
                        processed_at=now,
                        state="marked",
                        payload=payload,
                        edit_token=edit_token,
                    )
                )
                try:
                    session.commit()
                    return "new"
                except IntegrityError:
                    # A concurrent first delivery won the PK race; re-read
                    # it and apply the same state machine to the winner.
                    session.rollback()
                    row = session.get(
                        ProcessedMessage, (source_id, external_message_id)
                    )
                    if row is None:  # pragma: no cover - defensive
                        raise

            if row.state in ("marked", "lost"):
                return "redrive"
            # state == 'enqueued' (includes pre-migration DB-default rows).
            if edit_token is None or row.edit_token == edit_token:
                return "dedup"
            # W-8: a NEW non-NULL token on an enqueued row is an EDIT.
            row.state = "marked"
            row.payload = payload
            row.edit_token = edit_token
            row.updated_at = now
            session.commit()
            return "redrive"

    def mark_enqueued(
        self,
        source_id: str,
        external_message_id: str,
        *,
        instance_id: str | None = None,
        session=None,
    ) -> None:
        """After a delivery commit: state='enqueued', payload=NULL (R1).

        ONE UPDATE — the payload clear and the state stamp are the same
        write, so a crash cannot leave an 'enqueued' row holding content.

        ``session`` (optional): when provided, the UPDATE runs on that
        session and is NOT committed here (the caller owns the
        transaction). When None (default), a fresh session is opened and
        committed — the original behaviour.
        """
        stmt = sql_update(ProcessedMessage).where(
            ProcessedMessage.source_id == source_id,
            ProcessedMessage.external_message_id == external_message_id,
        ).values(
            state="enqueued",
            instance_id=instance_id,
            updated_at=datetime.now(timezone.utc).isoformat(),
            payload=None,
        )
        if session is None:
            with Session(self.engine) as own:
                own.exec(stmt)
                own.commit()
            return
        session.exec(stmt)

    def mark_lost(
        self,
        source_id: str,
        external_message_id: str,
        *,
        instance_id: str | None = None,
        error_class: str | None = None,
    ) -> None:
        """On a loss exit: state='lost', payload KEPT (AC-A2.3).

        ``error_class`` is carried by the A4 caller's ledger row; the spool
        has no error_class column (the A2 model adds exactly 5 columns),
        so it is used in the id-bearing DEBUG line only — never logged
        with the payload.
        """
        with Session(self.engine) as session:
            session.exec(
                sql_update(ProcessedMessage)
                .where(
                    ProcessedMessage.source_id == source_id,
                    ProcessedMessage.external_message_id == external_message_id,
                )
                .values(
                    state="lost",
                    instance_id=instance_id,
                    updated_at=datetime.now(timezone.utc).isoformat(),
                )
            )
            session.commit()
        logger.debug(
            "Spool row marked lost: source_id=%s, external_message_id=%s, "
            "error_class=%s",
            source_id,
            external_message_id,
            error_class,
        )

    def find_spool_rows(
        self,
        states: Sequence[str],
        older_than: str,
        limit: int,
    ) -> list[ProcessedMessage]:
        """Read-only selector for Seam C — NO lane logic here.

        ``older_than`` is an ISO-8601 UTC string compared against the
        TEXT ``processed_at`` column (the house timestamp frame).
        """
        with Session(self.engine) as session:
            stmt = (
                select(ProcessedMessage)
                .where(
                    col(ProcessedMessage.state).in_(list(states)),
                    ProcessedMessage.processed_at < older_than,
                )
                .order_by(ProcessedMessage.processed_at)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def cleanup_old_processed_messages(
        self,
        max_age_hours: int = 24,
    ) -> int:
        """Clean up processed messages older than max_age_hours."""
        with Session(self.engine) as session:
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
            cutoff_str = cutoff_time.isoformat()
            
            # Find messages to delete first
            count_stmt = select(ProcessedMessage).where(
                ProcessedMessage.processed_at < cutoff_str
            )
            messages_to_delete = list(session.exec(count_stmt))
            deleted_count = len(messages_to_delete)
            
            # Delete them
            stmt = sql_delete(ProcessedMessage).where(
                ProcessedMessage.processed_at < cutoff_str
            )
            session.exec(stmt)
            session.commit()
            
            if deleted_count > 0:
                logger.info(f"Cleaned up {deleted_count} processed messages older than {max_age_hours}h")
            
            return deleted_count

    # ==================== Schedule Execution Operations ====================

    def record_execution_start(
        self,
        schedule_id: str,
        instance_id: str | None = None,
        execution_id: str | None = None,
        *,
        detail: str | None = None,
    ) -> ScheduleExecution:
        """Record a new execution with status 'triggered'.
        
        Args:
            schedule_id: The schedule that triggered this execution
            instance_id: Optional instance ID associated with the execution
            execution_id: Optional execution ID (generated if not provided)
            detail: Optional SCHEDULE METRIC CONDITION detail (the
                ``{"condition": …}`` payload the metric-condition gate
                recorded on a fire that PASSED the gate) stored on the
                row's ``error_message`` at INSERT. Keyword-only;
                ``None`` (the default) is byte-for-byte today's
                behaviour — every pre-existing caller passes nothing.
        """
        with Session(self.engine) as session:
            execution = ScheduleExecution(
                schedule_id=schedule_id,
                instance_id=instance_id,
                status=ExecutionStatus.TRIGGERED.value,
                error_message=detail,
            )
            
            # Use provided execution_id if available
            if execution_id:
                execution.execution_id = execution_id
            
            session.add(execution)
            session.commit()
            session.refresh(execution)
            
            logger.info(f"Recorded execution start: execution_id={execution.execution_id}, schedule_id={schedule_id}")
            return execution

    # ── SCHEDULE METRIC CONDITIONS (commission schedule-metric-conditions,
    # module sched-metric-gate) ── the ONE narrow preservation rule shared
    # by every terminal writer in the record_execution_* family: keep the
    # STORED ``error_message`` ONLY when the incoming message is None AND
    # the stored value starts with the condition sentinel (``{"condition":``
    # — owned by ``daemon.services.schedule_condition.detail_json``). The
    # fire's "why did this fire?" answer then survives the row's terminal
    # closure (the operator reads the FINAL row). Every other case is
    # today's semantics byte-for-byte.
    _CONDITION_DETAIL_PREFIX = '{"condition":'

    def _preserve_condition_detail(
        self, incoming: str | None, stored: str | None
    ) -> str | None:
        """Apply the narrow condition-detail preservation rule.

        Returns the value to write: the STORED sentinel payload when
        ``incoming`` is None and ``stored`` carries the condition detail,
        otherwise ``incoming`` unchanged.
        """
        if (
            incoming is None
            and stored
            and stored.startswith(self._CONDITION_DETAIL_PREFIX)
        ):
            return stored
        return incoming

    def record_execution_complete(
        self,
        execution_id: str,
        status: str = ExecutionStatus.COMPLETED.value,
        error_message: str | None = None,
    ) -> ScheduleExecution | None:
        """Update execution status to completed or failed."""
        if not ExecutionStatus.is_valid(status):
            raise ValueError(f"Invalid execution status: {status}. Must be one of: {', '.join(s.value for s in ExecutionStatus)}")

        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                logger.warning(f"Execution not found for update: execution_id={execution_id}")
                return None

            # Addendum A: the generic legacy ``failed`` callback (fire-and-
            # forget executor) must NOT clobber the more specific receipt
            # status ``failed-to-dispatch`` written by the adapter's direct
            # write. The specific terminal status wins.
            if (
                status == ExecutionStatus.FAILED.value
                and execution.status == ExecutionStatus.FAILED_TO_DISPATCH.value
            ):
                return execution

            execution.status = status
            # SCHEDULE METRIC CONDITIONS: the fire's condition detail rides
            # ``error_message`` (written at INSERT by
            # ``record_execution_start(detail=...)``). When the completion
            # carries NO message and the row STORES the condition sentinel,
            # KEEP the stored value instead of wiping it — "why did this
            # fire?" survives the row's completion. Bounded to that sentinel
            # ONLY (see ``_preserve_condition_detail``).
            execution.error_message = self._preserve_condition_detail(
                error_message, execution.error_message
            )
            execution.completed_at = datetime.now(timezone.utc).isoformat()
            
            session.commit()
            session.refresh(execution)
            
            logger.info(f"Recorded execution completion: execution_id={execution_id}, status={status}")
            return execution

    def list_schedule_executions(
        self,
        schedule_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScheduleExecution]:
        """List executions for a schedule."""
        with Session(self.engine) as session:
            stmt = (
                select(ScheduleExecution)
                .where(ScheduleExecution.schedule_id == schedule_id)
                .order_by(col(ScheduleExecution.triggered_at).desc())
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def get_latest_execution(self, schedule_id: str) -> ScheduleExecution | None:
        """Get the most recent execution for a schedule."""
        with Session(self.engine) as session:
            stmt = (
                select(ScheduleExecution)
                .where(ScheduleExecution.schedule_id == schedule_id)
                .order_by(col(ScheduleExecution.triggered_at).desc())
                .limit(1)
            )
            return session.exec(stmt).first()

    def get_running_executions(self, schedule_id: str) -> list[ScheduleExecution]:
        """Get currently running executions (status='triggered' but not completed)."""
        with Session(self.engine) as session:
            stmt = (
                select(ScheduleExecution)
                .where(
                    ScheduleExecution.schedule_id == schedule_id,
                    ScheduleExecution.status == ExecutionStatus.TRIGGERED.value,
                )
                .order_by(col(ScheduleExecution.triggered_at).desc())
            )
            return list(session.exec(stmt))


    # ── Addendum A receipt writes (fix/post-outage-recovery SCOPE b3) ──────
    # The missing delivery-completed callback's write side. All methods are
    # idempotent / guarded: a terminal receipt is NEVER overwritten by a late
    # dispatch-phase callback, and an absent row is created (the fire-start
    # callback is fire-and-forget via an executor, so ordering is not assumed).

    #: Transient dispatch-phase states that a durable-handle write may advance.
    _RECEIPT_OPEN_STATES = (
        ExecutionStatus.TRIGGERED.value,
        ExecutionStatus.QUEUED.value,
        ExecutionStatus.DISPATCHED.value,
    )

    #: States a RECEIPT-CLOSING seam may advance to ``executed``.
    #: = _RECEIPT_OPEN_STATES + the supervisor's FALSE verdict.
    #:
    #: DELIBERATELY SEPARATE from _RECEIPT_OPEN_STATES, which has FIVE
    #: consumers (the def plus :1407/:1440/:1478/:1517/:1557 in the design):
    #: :1407 is the RESURRECTION GUARD and MUST NOT BE WIDENED. Only the two
    #: closing seams consume this narrower/wider constant. ``never-started``
    #: is NOT here (the fire produced nothing) and ``executed`` is NOT here
    #: (a closed receipt is never rewritten — I4).
    _RECEIPT_CORRECTABLE_STATES = _RECEIPT_OPEN_STATES + (
        ExecutionStatus.FAILED_TO_DISPATCH.value,
    )

    #: States the supervisor may terminalize. An 'executed' row is NEVER here.
    _REDRIVABLE_RECEIPT_STATES = (
        ExecutionStatus.NEVER_STARTED.value,
        ExecutionStatus.FAILED_TO_DISPATCH.value,
        ExecutionStatus.DISPATCHED.value,
        ExecutionStatus.TRIGGERED.value,
    )

    #: The refusal-loop bound. ``redrive_count`` no longer bounds it (I6), so
    #: a row refused every tick would be re-attempted forever without this.
    #: A judgement call, not a measurement — tune after the first sweep.
    #: The multiplier itself lives ONCE at module level
    #: (``_REDRIVE_ATTEMPTS_MULTIPLIER``); the service layer reads the same
    #: value through the public ``redrive_attempt_budget`` helper.

    @staticmethod
    def _max_redrive_attempts(max_redrives: int) -> int:
        """The refusal-loop bound — delegated to the PUBLIC helper, so the
        service layer and this repository can never drift apart."""
        return redrive_attempt_budget(max_redrives)

    def upsert_execution_dispatched(
        self,
        schedule_id: str,
        execution_id: str,
        instance_id: str,
        task_id: str | None = None,
        job_item_id: str | None = None,
    ) -> ScheduleExecution | None:
        """Open-or-advance a receipt to the OPEN ``dispatched`` state.

        Writes the durable handles (``instance_id`` / ``task_id`` /
        ``job_item_id``) that make the repair path decidable. A row already
        in a TERMINAL state (``executed`` / ``never-started`` / …) is left
        untouched — a late dispatch callback can never resurrect a closed
        receipt. ``queued``/``triggered`` are transient and may advance.
        """
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                execution = ScheduleExecution(
                    execution_id=execution_id,
                    schedule_id=schedule_id,
                )
                session.add(execution)
            if execution.status in self._RECEIPT_OPEN_STATES:
                execution.status = ExecutionStatus.DISPATCHED.value
                execution.instance_id = instance_id
                execution.task_id = task_id
                execution.job_item_id = job_item_id
                execution.completed_at = None
                # SCHEDULE METRIC CONDITIONS: the fire's condition detail
                # SURVIVES the dispatched advance — without this the
                # manager-ful fire path (``_route_via_job_queue`` →
                # ``_write_receipt_dispatched``) would wipe it at the FIRST
                # step after start and the completion-time preservation
                # would have nothing left to preserve. Bounded to the
                # sentinel only (see ``_preserve_condition_detail``).
                execution.error_message = self._preserve_condition_detail(
                    None, execution.error_message
                )
            session.commit()
            session.refresh(execution)
            return execution

    def record_execution_never_started(
        self,
        schedule_id: str,
        execution_id: str,
        reason: str | None = None,
        *,
        instance_id: str | None = None,
    ) -> ScheduleExecution | None:
        """Terminalize a fire that began NO turn (zero task/message/children).

        ``instance_id`` stays NULL by contract (the only permitted NULL
        states are never-started / failed-to-dispatch). The truthful status
        IS the distinction the operator reads.
        """
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                execution = ScheduleExecution(
                    execution_id=execution_id,
                    schedule_id=schedule_id,
                )
                session.add(execution)
            if execution.status in self._RECEIPT_OPEN_STATES or execution.status in (
                ExecutionStatus.NEVER_STARTED.value,
                ExecutionStatus.FAILED_TO_DISPATCH.value,
                ExecutionStatus.FAILED.value,
                ExecutionStatus.SKIPPED.value,
                ExecutionStatus.DEFERRED.value,
            ):
                execution.status = ExecutionStatus.NEVER_STARTED.value
                # Preserve or receive; never invent, never erase (§2.2.3).
                execution.instance_id = instance_id or execution.instance_id
                execution.error_message = self._preserve_condition_detail(
                    reason, execution.error_message
                )
                execution.completed_at = datetime.now(timezone.utc).isoformat()
            session.commit()
            session.refresh(execution)
            return execution

    # ── SCHEDULE METRIC CONDITIONS (commission schedule-metric-conditions,
    # module sched-metric-gate) ── the gate's OWN ledger rows: a condition
    # outcome (skip / error) is a TERMINAL, side-effect-free receipt — the
    # fire produced NO instance row, NO message_queue row, NO Task row, NO
    # turn; this row is the ONLY durable trace of the tick.

    #: The ONLY statuses :meth:`record_condition_outcome` may mint. A FIRE
    #: outcome must never pass through here — the fire runs today's status
    #: vocabulary (``triggered`` → ``dispatched`` / ``executed`` / …) with
    #: its condition detail on ``error_message`` (see the ExecutionStatus
    #: comment block in models.py for the ``triggered``-keying proof).
    _CONDITION_OUTCOME_STATUSES = (
        ExecutionStatus.SKIPPED_BY_CONDITION.value,
        ExecutionStatus.CONDITION_ERROR.value,
    )

    def record_condition_outcome(
        self,
        *,
        schedule_id: str,
        execution_id: str,
        status: str,
        detail: str | None = None,
    ) -> ScheduleExecution | None:
        """Record ONE terminal condition-outcome row (skip / error).

        Modeled on :meth:`record_execution_never_started`: insert-if-absent,
        then set status / ``error_message=detail`` / ``completed_at=now``.
        ``instance_id`` stays NULL by contract — a condition outcome began
        NO turn and touched NO instance (the only permitted NULL-instance
        states besides never-started / failed-to-dispatch).

        Args:
            schedule_id: The schedule whose tick was gated.
            execution_id: The fire's OWN minted execution id (the gate runs
                on the id minted at the top of ``_emit_scheduled_message``,
                so the outcome row and a fire of the SAME tick can never be
                confused).
            status: Exactly one of ``skipped_by_condition`` /
                ``condition_error`` — anything else is REFUSED (this
                method must never mint a fire status).
            detail: The ``{"condition": …}`` payload (≤900 chars) carrying
                metric / op / threshold / observed / decision — the
                operator's "why did this tick not fire?".

        Raises:
            ValueError: for any status outside the two condition statuses.
        """
        if status not in self._CONDITION_OUTCOME_STATUSES:
            raise ValueError(
                f"record_condition_outcome refuses non-condition status "
                f"{status!r} (allowed: {self._CONDITION_OUTCOME_STATUSES}) — "
                f"a fire outcome must never be minted here"
            )
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                execution = ScheduleExecution(
                    execution_id=execution_id,
                    schedule_id=schedule_id,
                )
                session.add(execution)
            if execution.status in self._RECEIPT_OPEN_STATES or execution.status in (
                self._CONDITION_OUTCOME_STATUSES
            ):
                execution.status = status
                # instance_id stays NULL by contract (the condition outcome
                # began no turn) — never inherited, never invented.
                execution.instance_id = None
                execution.error_message = detail
                execution.completed_at = datetime.now(timezone.utc).isoformat()
            session.commit()
            session.refresh(execution)
            return execution

    def record_execution_failed_to_dispatch(
        self,
        execution_id: str,
        reason: str | None = None,
        *,
        schedule_id: str | None = None,
    ) -> ScheduleExecution | None:
        """Terminalize a fire whose enqueue/claim path failed."""
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                if schedule_id is None:
                    logger.warning(
                        "failed-to-dispatch receipt %s: row absent and no "
                        "schedule_id to create it",
                        execution_id,
                    )
                    return None
                execution = ScheduleExecution(
                    execution_id=execution_id,
                    schedule_id=schedule_id,
                )
                session.add(execution)
            if execution.status in self._RECEIPT_OPEN_STATES or execution.status in (
                ExecutionStatus.NEVER_STARTED.value,
                ExecutionStatus.FAILED_TO_DISPATCH.value,
                ExecutionStatus.FAILED.value,
                ExecutionStatus.SKIPPED.value,
                ExecutionStatus.DEFERRED.value,
            ):
                execution.status = ExecutionStatus.FAILED_TO_DISPATCH.value
                execution.error_message = self._preserve_condition_detail(
                    reason, execution.error_message
                )
                execution.redrive_reason = reason
                execution.completed_at = datetime.now(timezone.utc).isoformat()
            session.commit()
            session.refresh(execution)
            return execution

    def record_execution_terminal_by_job(
        self,
        job_item_id: str,
        outcome: str,
        error_message: str | None = None,
    ) -> ScheduleExecution | None:
        """The delivery-completed callback: ``dispatched`` → ``executed``.

        Keyed by the durable ``job_item_id`` handle (== Task.work_id ==
        JobItem.job_id). Bounded to the OPEN states — a receipt already
        terminalized by another path is never rewritten. Returns the updated
        row (or ``None`` when no receipt carries that handle).

        A.1 HANDLE RULE: like the ``heal_execution_receipt_executed`` seam,
        this write REFUSES a row with no ``instance_id`` — a completed fire
        never carries a NULL handle. The row keeps its prior truthful state.
        """
        with Session(self.engine) as session:
            # ONE conditional statement, rowcount-checked (I4). A.1: a
            # completed fire never carries a NULL instance handle.
            # SCHEDULE METRIC CONDITIONS: the fire's condition detail
            # SURVIVES the terminal closure when the incoming
            # ``error_message`` is None and the stored value carries the
            # condition sentinel — "why did this fire?" stays answerable
            # on the FINAL row an operator reads. Bounded to the sentinel
            # only (see ``_preserve_condition_detail``); every other row
            # keeps today's overwrite semantics byte-for-byte.
            if error_message is None:
                _em_value = case(
                    (
                        col(ScheduleExecution.error_message).like(
                            self._CONDITION_DETAIL_PREFIX + "%"
                        ),
                        col(ScheduleExecution.error_message),
                    ),
                    else_=None,
                )
            else:
                _em_value = error_message
            stmt = (
                update(ScheduleExecution)
                .where(col(ScheduleExecution.job_item_id) == job_item_id)
                .where(col(ScheduleExecution.status).in_(self._RECEIPT_CORRECTABLE_STATES))
                .where(col(ScheduleExecution.instance_id).is_not(None))
                .values(
                    status=ExecutionStatus.EXECUTED.value,
                    outcome=outcome,
                    error_message=_em_value,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                )
            )
            res = session.exec(stmt)
            session.commit()
            if res.rowcount == 1:
                logger.info(
                    "[EXECUTION_RECEIPT] closed job=%s outcome=%s",
                    str(job_item_id)[:8], outcome,
                )
            # Return the row as before (re-read); the rowcount only decides
            # the log (execution_receipt.py's `closed` flag is out of scope).
            return session.exec(
                select(ScheduleExecution).where(
                    col(ScheduleExecution.job_item_id) == job_item_id
                )
            ).first()

    def heal_execution_receipt_executed(
        self,
        execution_id: str,
        outcome: str,
        instance_id: str | None = None,
    ) -> tuple[ScheduleExecution | None, int]:
        """Close a receipt whose delivery LANDED but whose dispatched
        write was LOST (NIT-1, fix/post-outage-recovery b4).

        Keyed by the execution id (NOT the ``job_item_id`` handle — that
        handle is exactly what was lost with the fail-soft dispatched
        write). Bounded to the OPEN states: a row already terminalized
        by another path is never rewritten.

        A.1 HANDLE RULE (fix/post-outage-recovery F1, leader decision —
        the deviation is NOT ratified): a completed fire may never
        carry a NULL ``instance_id``. The heal therefore REQUIRES a
        non-NULL instance handle — from the ``instance_id`` argument
        or already on the row — and REFUSES otherwise, keeping the
        row's prior truthful (open) state. A refused heal is retried
        by the next sweep pass if a handle surfaces; the row is never
        closed ``executed`` with a NULL handle.

        BACKFILL-ONLY HANDLE (design §2.2.2 — the ``:1567-1568``
        backfill this method inherits): the ``instance_id`` argument is
        a BACKFILL, never a REWRITE. The row's OWN handle is the
        truthful one (the fire ran on it); a later argument must not
        clobber it. The write is therefore
        ``instance_id = coalesce(instance_id, :handle)`` — the row's
        value wins whenever it is non-NULL, and the argument only fills
        a NULL. (An overwrite would rewrite the receipt's provenance
        onto a different instance.)

        Returns ``(row, rowcount)`` — the SAME tuple pattern as
        ``terminalize_execution_redrive_failed``. ``rowcount == 1``
        means THIS call WROTE the row; ``0`` means the write was
        REFUSED (an already-closed receipt, or a handle-less row). The
        caller MUST gate its "healed" disposition on the ROWCOUNT: an
        already-``executed`` row reads ``status == 'executed'`` with
        ``rowcount == 0``, so inferring "healed" from the status alone
        counts a heal that never happened.
        """
        with Session(self.engine) as session:
            # Conditional UPDATE + rowcount (I4): an already-closed row and a
            # handle-less row both match zero rows. The `instance_id` argument
            # may supply the A.1 handle; the row's existing one is preserved.
            stmt = (
                update(ScheduleExecution)
                .where(col(ScheduleExecution.execution_id) == execution_id)
                .where(col(ScheduleExecution.status).in_(self._RECEIPT_CORRECTABLE_STATES))
            )
            values: dict[str, Any] = dict(
                status=ExecutionStatus.EXECUTED.value,
                outcome=outcome,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
            if instance_id:
                # BACKFILL-ONLY (design §2.2.2): the argument FILLS a NULL
                # handle and NEVER overwrites the row's own one —
                # `coalesce(instance_id, :handle)` keeps the row's value
                # whenever it is non-NULL.
                #
                # The A.1 handle requirement is SATISFIED BY THE WRITE ITSELF
                # in this branch (the row's handle ends non-NULL either
                # way), so no separate guard leg is needed — the constant-True
                # ``or_(is_not(None), <true>)`` clause this replaces was a
                # tautology, and dropping it keeps the WHERE dialect-neutral.
                values["instance_id"] = func.coalesce(
                    col(ScheduleExecution.instance_id),
                    bindparam("heal_handle_value", value=instance_id),
                )
            else:
                stmt = stmt.where(col(ScheduleExecution.instance_id).is_not(None))
            res = session.exec(stmt.values(**values))
            session.commit()
            if res.rowcount == 1:
                logger.info(
                    "[EXECUTION_RECEIPT_HEAL] closed execution=%s outcome=%s",
                    str(execution_id)[:8], outcome,
                )
            row = session.get(ScheduleExecution, execution_id)
            return row, res.rowcount

    # ── Supervisor selection / CAS (Addendum A.4) ──────────────────────────

    def select_supervisor_candidates(
        self,
        stale_before: str,
        lookback_cutoff: str,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """DB-derived re-drive candidates, bounded by recency.

        Selection = ``status ∈ {never-started, failed-to-dispatch}`` OR
        ``status ∈ {dispatched, triggered}`` with ``triggered_at <
        stale_before``. ALL rows are bounded by ``triggered_at >=
        lookback_cutoff`` so legacy rows (which predate the receipt
        contract) are never re-driven en masse. Read-only.

        ``triggered`` JOINS the stale class (Addendum A.4 fix): it is
        today's OPEN state — the fire-start callback writes it, and the
        receipt write that would advance it to ``dispatched`` can be lost
        (the fire path's ``CancelledError`` leg and the fail-soft
        receipt write). A row resting at ``triggered`` past the deadline
        is a fire whose receipt never landed — invisible to the
        supervisor unless it is selected here.
        """
        open_terminal = (
            ExecutionStatus.NEVER_STARTED.value,
            ExecutionStatus.FAILED_TO_DISPATCH.value,
        )
        stale_dispatched = (
            ExecutionStatus.DISPATCHED.value,
            ExecutionStatus.TRIGGERED.value,
        )
        with Session(self.engine) as session:
            stmt = (
                select(ScheduleExecution)
                .where(
                    col(ScheduleExecution.triggered_at) >= lookback_cutoff,
                )
                .where(
                    col(ScheduleExecution.status).in_(open_terminal)
                    | (
                        col(ScheduleExecution.status).in_(stale_dispatched)
                        & (col(ScheduleExecution.triggered_at) < stale_before)
                    )
                )
                .order_by(col(ScheduleExecution.triggered_at).asc())
                .limit(limit)
            )
            rows = list(session.exec(stmt))
        return [
            {
                "execution_id": r.execution_id,
                "schedule_id": r.schedule_id,
                "instance_id": r.instance_id,
                "task_id": r.task_id,
                "job_item_id": r.job_item_id,
                "status": r.status,
                "triggered_at": r.triggered_at,
                "redrive_count": r.redrive_count or 0,
                "redrive_attempts": r.redrive_attempts or 0,
                "supervisor_terminalized_at": r.supervisor_terminalized_at,
            }
            for r in rows
        ]

    def claim_execution_redrive(
        self,
        execution_id: str,
        tick_stamp: str,
        max_redrives: int,
        *,
        max_redrive_attempts: int | None = None,
    ) -> str:
        """CAS stamp for at-most-one-re-drive-per-reason, LINEAGE-GUARDED.

        Returns ``"claimed"`` / ``"cap-exceeded"`` / ``"attempts-exceeded"`` /
        ``"lineage-exists"`` / ``"lost"``.

        The decision and BOTH budget bounds live in the WHERE clause of the
        same atomic UPDATE that spends the stamp (DG-N1): a concurrent sweep
        cannot slip past the Python pre-checks. The three ``NOT EXISTS`` legs
        are the SAME sources the probe reads (job_queue_items, message_queue,
        task), with no time floor — a superset of the probe's evidence.

        The stamp advances ``redriven_at`` + ``redrive_attempts`` and NEVER
        ``redrive_count`` (which is spent at acceptance) nor the STATUS.
        """
        JobItem, MessageQueue, Task = _lineage_models()

        if max_redrive_attempts is None:
            max_redrive_attempts = self._max_redrive_attempts(max_redrives)
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                return "lost"
            if execution.status not in self._REDRIVABLE_RECEIPT_STATES:
                return "lost"
            if (execution.redrive_count or 0) >= max_redrives:
                return "cap-exceeded"
            if (execution.redrive_attempts or 0) >= max_redrive_attempts:
                return "attempts-exceeded"
            prior = execution.redriven_at
            if prior is not None and prior >= tick_stamp:
                return "lost"

            needle = f"%{execution_id}%"
            # (A) the exact handle OR the portable scheduler needle.
            job_ids = (
                select(JobItem.job_id)
                .where(col(JobItem.deleted_at).is_(None))
                .where(
                    (col(JobItem.job_id) == execution.job_item_id)
                    | (
                        (col(JobItem.source) == "scheduler")
                        & cast(JobItem.job_metadata, String).like(needle)
                    )
                )
            )
            # (B) the portable needle, PRIMARY on BOTH engines (DG-N2). The
            # exact JSON path is deliberately NOT used here: it can raise on
            # malformed JSON and a claim guard must never raise.
            msg_ids = (
                select(MessageQueue.message_id)
                .where(col(MessageQueue.source) == "scheduler")
                .where(cast(MessageQueue.message_metadata, String).like(needle))
            )
            # (C) via the MQ message_id or the JobItem work_id (both TEXT).
            task_ids = select(Task.id).where(
                (col(Task.message_id).in_(msg_ids))
                | (col(Task.work_id).in_(job_ids))
            )
            stmt = (
                update(ScheduleExecution)
                .where(col(ScheduleExecution.execution_id) == execution_id)
                .where(col(ScheduleExecution.status).in_(self._REDRIVABLE_RECEIPT_STATES))
                .where(col(ScheduleExecution.redrive_count) < max_redrives)
                # DG-N1 — the refusal-loop bound INSIDE the atomic statement.
                # NULL-SAFE (W6): the column is declared NOT NULL, but a
                # database created before the NOT NULL DEFAULT 0 migration
                # may carry NULLs — `coalesce(..., 0)` keeps the bound
                # meaningful instead of making the comparison NULL (which
                # would refuse EVERY claim on such a row).
                .where(
                    func.coalesce(col(ScheduleExecution.redrive_attempts), 0)
                    < max_redrive_attempts
                )
                .where(
                    (col(ScheduleExecution.redriven_at).is_(None))
                    | (col(ScheduleExecution.redriven_at) < tick_stamp)
                )
                .where(~exists(job_ids))
                .where(~exists(msg_ids))
                .where(~exists(task_ids))
                .values(
                    redriven_at=tick_stamp,
                    # COALESCE, never a Python `or`: a Column is truthy, so
                    # `Column or 0` would degrade to NULL + 1 = NULL.
                    redrive_attempts=func.coalesce(
                        ScheduleExecution.redrive_attempts, 0
                    ) + 1,
                )
            )
            res = session.exec(stmt)
            session.commit()
            if res.rowcount != 1:
                # Distinguish the failure class in this order (marker
                # discipline): a delivery present, then the attempt cap.
                if self._has_delivery_lineage(session, execution_id):
                    return "lineage-exists"
                row = session.get(ScheduleExecution, execution_id)
                if row is not None and (
                    row.redrive_attempts or 0
                ) >= max_redrive_attempts:
                    return "attempts-exceeded"
                return "lost"
            return "claimed"

    def _has_delivery_lineage(self, session: Session, execution_id: str) -> bool:
        """True iff ANY durable delivery evidence exists for this execution.

        The SAME three sources as the claim's ``NOT EXISTS``, on a fresh read.
        Used ONLY to distinguish 'lineage-exists' from 'lost' after a
        zero-rowcount UPDATE — the UPDATE itself is the authority.
        """
        JobItem, MessageQueue, Task = _lineage_models()

        needle = f"%{execution_id}%"
        job_ids = (
            select(JobItem.job_id)
            .where(col(JobItem.deleted_at).is_(None))
            .where(
                (col(JobItem.source) == "scheduler")
                & cast(JobItem.job_metadata, String).like(needle)
            )
        )
        msg_ids = (
            select(MessageQueue.message_id)
            .where(col(MessageQueue.source) == "scheduler")
            .where(cast(MessageQueue.message_metadata, String).like(needle))
        )
        task_ids = select(Task.id).where(
            (col(Task.message_id).in_(msg_ids))
            | (col(Task.work_id).in_(job_ids))
        )
        return any(
            session.exec(q.limit(1)).first() is not None
            for q in (job_ids, msg_ids, task_ids)
        )

    def advance_execution_redrive_dispatched(
        self,
        execution_id: str,
        instance_id: str | None,
        *,
        outcome: str | None = None,
    ) -> ScheduleExecution | None:
        """Advance a RE-DRIVEN row to the OPEN ``dispatched`` state.

        Called ONLY after a SUCCESSFUL re-drive (the supervisor's
        post-action step) — the claim itself never writes a status.

        ``instance_id`` is REQUIRED: ``dispatched`` means a turn started,
        so the handle is never NULL (A.1). A row that cannot carry a
        handle keeps its prior truthful status (the caller re-arms the
        re-drive; the cap bounds it).

        ``outcome`` (the terminal outcome of the delivered turn) closes the
        receipt as ``executed`` instead of resting it open: the
        delivery-completed callback is bounded to the OPEN states, so a
        callback that landed while the row still sat in a re-drive-able
        state was SKIPPED by it — the outcome is the truth and must not be
        dropped.

        A row already in a TERMINAL state is never rewritten.
        """
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                return None
            if execution.status not in (
                ExecutionStatus.NEVER_STARTED.value,
                ExecutionStatus.FAILED_TO_DISPATCH.value,
                ExecutionStatus.DISPATCHED.value,
                ExecutionStatus.TRIGGERED.value,
            ):
                # Already terminal (executed / skipped / …) — never rewritten.
                return execution
            if not instance_id:
                # A.1: 'dispatched' REQUIRES the instance handle. The row
                # keeps its prior truthful status instead.
                logger.warning(
                    "source-repo: redrive advance for execution %s refused — "
                    "no instance handle (a 'dispatched' receipt never "
                    "carries a NULL instance_id)",
                    execution_id,
                )
                return execution
            if outcome:
                execution.status = ExecutionStatus.EXECUTED.value
                execution.outcome = outcome
                execution.completed_at = datetime.now(timezone.utc).isoformat()
            else:
                execution.status = ExecutionStatus.DISPATCHED.value
            # R-A: the BUDGET is spent only by a re-drive that HAPPENED —
            # the claim spends redrive_attempts, this acceptance spends
            # redrive_count. Exactly one counter per disposition (I8).
            execution.redrive_count = (execution.redrive_count or 0) + 1
            execution.instance_id = instance_id
            session.add(execution)
            session.commit()
            session.refresh(execution)
            return execution

    def terminalize_execution_redrive_failed(
        self,
        execution_id: str,
        reason: str,
        *,
        fire_began: bool = False,
    ) -> tuple[ScheduleExecution | None, int]:
        """Cap-exhausted / dead-lineage terminal write with a LOUD reason.

        VERDICT-AWARE (v5): ``fire_began`` is keyword-only with a default, so
        a caller that does not know the verdict still binds and writes no
        verdict.

        Returns ``(row, rowcount)``. ``rowcount == 1`` means THIS call
        WROTE the row; ``0`` means an already-terminal row (an
        ``executed`` row, or a row outside the admissible set) refused it.

        ⚠ REPEAT WRITES ALSO RETURN ``rowcount == 1`` (W5): the WHERE
        admits ``failed-to-dispatch`` (it is one of the admissible
        ``_REDRIVABLE_RECEIPT_STATES``), so terminalizing an ALREADY
        ``failed-to-dispatch`` row matches one row and writes it again —
        the rowcount is 1 even though this call did not CREATE the
        terminalization. The caller must therefore distinguish the two
        cases on the row's PRIOR status, not on the rowcount alone; the
        supervisor's ``_record_terminalization`` gates its counter on
        ``prior_status != 'failed-to-dispatch'`` so a repeat is never
        double-counted. ``failed-to-dispatch`` is DELIBERATELY kept in
        the WHERE (the re-stamp of the reason + the sticky marker is
        intended).
        """
        with Session(self.engine) as session:
            stamp = datetime.now(timezone.utc).isoformat()
            stmt = (
                update(ScheduleExecution)
                .where(col(ScheduleExecution.execution_id) == execution_id)
                .where(col(ScheduleExecution.status).in_(self._REDRIVABLE_RECEIPT_STATES))
                .values(
                    # Defence-in-depth: a caller that KNOWS the fire began
                    # writes the truthful OPEN 'dispatched' instead of the
                    # false verdict. Unreachable via the supervisor flow.
                    status=case(
                        (bindparam("fire_began", value=fire_began),
                         ExecutionStatus.DISPATCHED.value),
                        else_=ExecutionStatus.FAILED_TO_DISPATCH.value,
                    ),
                    redrive_reason=reason,
                    error_message=reason,
                    completed_at=stamp,
                    # Sticky-forever marker; the heal/callback seams stay
                    # marker-UNGATED so truth can still land (R-C).
                    supervisor_terminalized_at=stamp,
                )
            )
            res = session.exec(stmt)
            session.commit()
            row = session.get(ScheduleExecution, execution_id)
            return row, res.rowcount

    # ── NIT-1 (fix/post-outage-recovery b4): the delivery-evidence probe ──

    def find_scheduler_delivery_evidence(
        self,
        execution_id: str,
        lookback_cutoff: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """The JobItems minted for this scheduled execution — the durable
        DELIVERY EVIDENCE.

        The fire path wrote ``metadata.scheduler.execution_id`` on EVERY
        scheduled enqueue (the adapter's metadata builder), so a JobItem
        carrying that id was positive proof the enqueue committed — proof
        that SURVIVED the loss of the receipt's own fail-soft
        ``dispatched`` write (the exact NIT-1 shape: a fire whose
        delivery LANDED but whose receipt never advanced, resting at
        ``triggered`` with a NULL ``instance_id``, which the supervisor's
        instance-less leg would otherwise RE-DISPATCH as a SECOND
        delivery for the same execution).

        Bounded three ways (cheap by construction): ``source='scheduler'``
        (the metadata predicate only needs to scan scheduler-originated
        rows), ``created_at >= lookback_cutoff`` (the supervisor's
        lookback window — the same bound its own selection uses), and
        ``LIMIT``. The metadata predicate is a dialect-portable
        ``CAST(metadata AS VARCHAR) LIKE`` — JSONB on PostgreSQL and the
        TEXT-backed JSON on SQLite both render the id. The needle is a
        UUID, so no LIKE wildcard can leak into the pattern.

        Read-only — no row mutation. Returns at most ``limit`` rows of
        ``{job_id, instance_id, admission_state, terminal_reason,
        created_at}``, newest first.

        Retained for the b4 real-substrate pins; the supervisor now calls
        ``resolve_execution_delivery``.
        """
        from sqlalchemy import String, cast

        from daemon.repositories.job_queue.models import JobItem

        needle = f"%{execution_id}%"
        with Session(self.engine) as session:
            rows = session.exec(
                select(
                    JobItem.job_id,
                    JobItem.instance_id,
                    JobItem.admission_state,
                    JobItem.terminal_reason,
                    JobItem.created_at,
                )
                .where(col(JobItem.source) == "scheduler")
                .where(col(JobItem.created_at) >= lookback_cutoff)
                .where(cast(JobItem.job_metadata, String).like(needle))
                .where(col(JobItem.deleted_at).is_(None))
                .order_by(col(JobItem.created_at).desc())
                .limit(limit)
            ).all()
        out: list[dict[str, Any]] = []
        for row in rows:
            mapping = row._mapping if hasattr(row, "_mapping") else row
            out.append(
                dict(
                    job_id=mapping["job_id"],
                    instance_id=mapping["instance_id"],
                    admission_state=mapping["admission_state"],
                    terminal_reason=mapping["terminal_reason"],
                    created_at=mapping["created_at"],
                )
            )
        return out

    def resolve_execution_delivery(
        self,
        execution_id: str,
        job_item_id: str | None = None,
        *,
        lookback_cutoff: str | None = None,
    ) -> DeliveryVerdict:
        """THE THREE-SOURCE DELIVERY RESOLVER (design §2.1.1).

        (A) job_queue_items — exact handle OR the portable scheduler needle,
            with NO time floor (a floor drops evidence — R4).
        (B) message_queue — the portable needle PRIMARY on BOTH engines (a
            malformed JSON payload can never raise — DG-N2), floored at
            ``lookback_cutoff - 1h`` (the RATIFIED slack — B4).
        (C) task — via ``task.message_id = message_queue.message_id`` or
            ``task.work_id = job_queue_items.job_id``, newest first (B5).

        The claim's ``NOT EXISTS`` guards use these SAME three sources.
        """
        JobItem, MessageQueue, Task = _lineage_models()

        needle = f"%{execution_id}%"
        with Session(self.engine) as session:
            # ── LEG A — job_queue_items ──────────────────────────────────
            a_clauses = []
            if job_item_id:
                a_clauses.append(col(JobItem.job_id) == job_item_id)
            a_clauses.append(
                and_(
                    col(JobItem.source) == "scheduler",
                    cast(JobItem.job_metadata, String).like(needle),
                )
            )
            job_rows = _rows_as_dicts(
                session.exec(
                    select(
                        JobItem.job_id, JobItem.instance_id,
                        JobItem.admission_state, JobItem.terminal_reason,
                        JobItem.created_at,
                    )
                    .where(col(JobItem.deleted_at).is_(None))
                    .where(or_(*a_clauses))
                    .order_by(col(JobItem.created_at).desc())
                    .limit(_LINEAGE_LIMIT)
                ).all()
            )

            # ── LEG B — message_queue ────────────────────────────────────
            # DG-N2: the portable needle is PRIMARY on BOTH engines. The
            # exact JSON path is a SECONDARY, PG-ONLY narrowing — never
            # evaluated on SQLite, where malformed JSON could raise.
            #
            # W9 — the two dialects must AGREE on every row. The CLAIM's
            # leg-B guard (`claim_execution_redrive`) is the PORTABLE LIKE
            # only, so a PG-ONLY JSON narrowing that is AND-ed on top of
            # the LIKE makes the classifier STRICTER than the claim: if
            # the metadata key path ever changed, PG would classify the
            # row as NO_DELIVERY while the claim's portable LIKE still
            # REFUSED it (a dialect-divergent verdict). The JSON check is
            # therefore OR-ed with the portable LIKE (the JSON match is a
            # SUBSET of the LIKE match, so the predicate stays the LIKE
            # on both engines and the two legs cannot diverge).
            b_stmt = select(
                MessageQueue.message_id, MessageQueue.instance_id,
                MessageQueue.status, MessageQueue.processing_task_id,
                MessageQueue.enqueued_at,
            ).where(col(MessageQueue.source) == "scheduler")
            if lookback_cutoff:
                # B4 (RATIFIED, Q-a): the 1h slack. NOT triggered_at - 60s.
                cutoff = _naive_utc(lookback_cutoff)
                if cutoff is None:
                    # FAIL CLOSED (M5): an unparseable cutoff ⇒ the EXPLICIT
                    # UNKNOWN verdict. The supervisor skips an UNKNOWN verdict
                    # (never re-drives it), so a garbage cutoff can never
                    # mint a second delivery.
                    logger.error(
                        "[SOURCE_REPO_LINEAGE_CUTOFF_UNPARSEABLE] "
                        "execution=%s cutoff=%r — the lineage lookback cutoff "
                        "is unparseable; the verdict is UNKNOWN (fail closed)",
                        str(execution_id)[:8], lookback_cutoff,
                    )
                    return DeliveryVerdict(LineageVerdict.UNKNOWN)
                b_stmt = b_stmt.where(
                    col(MessageQueue.enqueued_at) >= cutoff - timedelta(hours=1)
                )
            portable_needle = cast(MessageQueue.message_metadata, String).like(needle)
            if self.engine.dialect.name == "postgresql":
                b_stmt = b_stmt.where(
                    or_(
                        portable_needle,
                        MessageQueue.message_metadata["scheduler"]["execution_id"]
                        .as_string() == execution_id,
                    )
                )
            else:
                b_stmt = b_stmt.where(portable_needle)
            msg_rows = _rows_as_dicts(
                session.exec(
                    b_stmt.order_by(col(MessageQueue.enqueued_at).desc())
                    .limit(_LINEAGE_LIMIT)
                ).all()
            )

            # ── LEG C — task ─────────────────────────────────────────────
            msg_ids = [r["message_id"] for r in msg_rows if r.get("message_id")]
            work_ids = [r["job_id"] for r in job_rows if r.get("job_id")]
            c_clauses = []
            if msg_ids:
                c_clauses.append(col(Task.message_id).in_(msg_ids))
            if work_ids:
                c_clauses.append(col(Task.work_id).in_(work_ids))
            task_rows: tuple[dict[str, Any], ...] = ()
            if c_clauses:
                task_rows = _rows_as_dicts(
                    session.exec(
                        select(
                            Task.id, Task.work_id, Task.instance_id,
                            Task.status, Task.created_at,
                        )
                        .where(or_(*c_clauses))
                        # B5 — the NEWEST Task decides the turn (§3.2).
                        .order_by(col(Task.created_at).desc())
                        .limit(_LINEAGE_LIMIT)
                    ).all()
                )

        return _classify_delivery(job_rows, msg_rows, task_rows)


__all__ = [
    "SQLModelSourceRepository",
    "GcCandidate",
    "GcRowResult",
    "LineageVerdict",
    "DeliveryVerdict",
    "redrive_attempt_budget",
]
