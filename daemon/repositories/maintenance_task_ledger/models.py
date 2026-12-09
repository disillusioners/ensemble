"""``MaintenanceTaskLedger`` SQLModel — the durable "what has run" ledger.

WHY THIS TABLE EXISTS
======================
A maintenance CATALOG says WHAT SHOULD RUN. This table says WHAT HAS
RUN, WHEN, AND WITH WHAT RESULT. It is the ONLY source of truth for a
task's done-ness: the catalog file carries no done-ness at all, so
editing (or deleting a line from) the catalog can never silently
un-do work — the proof lives here, in the database, and the catalog
only decides what the FUTURE looks like.

The split is deliberate:

* **Catalog** (the file) — the INTENT. Human-editable. Editable with
  no DB write at all.
* **Ledger** (this table) — the PROOF. Machine-written. Never
  hand-edited.

ROW IDENTITY
============
The primary key is the COMPOSITE ``(task_id, window_key)``:

* ``task_id`` — the catalog task id (stable across windows).
* ``window_key`` — the cadence window the row belongs to:
  ``'once'`` for a run-once task, ``'YYYY-MM'`` for a check-config
  task's monthly window. The window key is a lexical-sortable string
  (ISO-shaped), so "the newest window" is a plain string ordering —
  the same TEXT-ISO comparison idiom the rest of the repo uses.

STATUS VOCABULARY (the pinned set)
===================================
``pending``
    Known, not yet attempted in this window.
``unverified``
    Attempted, but the outcome was NOT proven. NOT done.
``failed``
    Attempted and the attempt failed (``last_error`` carries the
    reason). NOT done.
``done``
    Attempted AND VERIFIED. ``completed_at`` is stamped ONLY on this
    status — a verified success is the ONLY thing that writes
    ``completed_at``; an unverified or failed attempt never stamps it.

The vocabulary is exported as module constants
(:data:`TASK_TYPES`, :data:`STATUSES`, :data:`WINDOW_ONCE`) for the
engine's use; the table itself carries NO ``CHECK`` constraint. That
is a deliberate call: this ledger is a DUMB STORE — it owns no task
semantics (no selection, no retry counting, no "done" rule). The
engine owns those, and a typo'd status failing loudly at the DB
boundary would turn a typo into a lane-killing IntegrityError instead
of a re-run. The cost of that choice is bounded: a row with an
unexpected status simply never matches the ``status='done'`` proof
read, so the task re-runs (safe direction) and the odd value is
visible in the row itself.

TIMESTAMPS
==========
Every timestamp is TEXT ISO-8601 UTC via
``daemon.services.timestamps.now_utc_iso()`` — NEVER ``sa.DateTime``
(the naive/tz trap: a naive column is rendered in the PG session
timezone and silently shifts the instant). TEXT ISO sorts
lexicographically, so "the greatest ``completed_at``" is a plain
string ordering and the PG session timezone cannot move a digit.

JSON COLUMN
===========
``evidence_json`` uses :class:`JSONBType`
(``daemon/repositories/infra/types.py``): JSONB on PostgreSQL, JSON on
SQLite. Raw PG ``JSONB`` breaks the SQLite ``create_all`` path.
``evidence_json`` holds the PROOF (what verified the task), never
"it ran" — a task is ``done`` because of what was VERIFIED, and the
evidence is what makes that reviewable after the fact.

DUAL-DRIVER CONTRACT
====================
Every string column is TEXT on BOTH drivers (never VARCHAR), so the
model and the ``.sql`` migration stay byte-identical. The model is
registered into ``SQLModel.metadata`` via
``daemon/repositories/__init__.py`` (imported by ``daemon/manager.py``
BEFORE ``create_all``) — that is the PostgreSQL source of truth. Fresh
SQLite databases pick the table up from the migration runner via
``daemon/migrations/versions/20261206_013000_create_maintenance_task_ledger.sql``.
Brand-new table ⇒ NO ``_ensure_postgres_columns`` mirror (the
``project_future`` / ``stored_watches`` precedent).

RETENTION BOUND (bounded from birth)
====================================
A store that only grows hits the same wall the critical-notes store
hit, so this table is bounded from the moment it exists:

* at most ONE row per run-once task (``window_key = 'once'``), and
* at most ONE row per check-config task per monthly window
  (``window_key = 'YYYY-MM'``),

pruned by :meth:`MaintenanceTaskLedgerRepository.prune` to the newest
``keep_windows`` windows (default 12). The prune NEVER touches a
run-once row and NEVER deletes the newest SUCCESSFUL row of a
check-config task — so the proven-good history of every check-config
task survives even when its window falls out of the retained set.

The resulting bound: ``#run-once tasks + #check-config tasks ×
(keep_windows + 1)`` rows — the ``+1`` is the protected newest
success per check-config task.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import Column, Index, Integer, Text
from sqlmodel import Field, SQLModel

from daemon.repositories.infra.types import JSONBType

#: The task-type vocabulary (the pinned pair).
TASK_TYPE_RUN_ONCE = "run-once"
TASK_TYPE_CHECK_CONFIG = "check-config"

#: Every legal ``task_type`` value.
TASK_TYPES: tuple[str, ...] = (TASK_TYPE_RUN_ONCE, TASK_TYPE_CHECK_CONFIG)

#: The status vocabulary (the pinned quartet).
STATUS_PENDING = "pending"
STATUS_UNVERIFIED = "unverified"
STATUS_FAILED = "failed"
STATUS_DONE = "done"

#: Every legal ``status`` value. ``STATUS_DONE`` is the ONLY status
#: that means "verified done"; the other three are all "not done".
STATUSES: tuple[str, ...] = (
    STATUS_PENDING,
    STATUS_UNVERIFIED,
    STATUS_FAILED,
    STATUS_DONE,
)

#: The window key of a run-once task — exactly ONE row per task id.
WINDOW_ONCE = "once"


class MaintenanceTaskLedger(SQLModel, table=True):
    """One row per (catalog task, cadence window) — what ran, and how.

    Attributes:
        task_id: The catalog task id (PK part 1).
        window_key: The cadence window (PK part 2) — ``'once'`` for a
            run-once task, ``'YYYY-MM'`` for a check-config window.
        task_type: ``'run-once'`` | ``'check-config'``.
        status: ``'pending'`` | ``'unverified'`` | ``'failed'`` |
            ``'done'``. Only ``'done'`` means verified-done.
        attempts: How many times the task was attempted in this window
            (the ENGINE counts; this store only remembers the number).
        first_attempted_at: ISO-8601 UTC stamp of the FIRST attempt in
            this window. NULL until the first attempt.
        last_attempted_at: ISO-8601 UTC stamp of the most recent
            attempt in this window. NULL until an attempt.
        completed_at: ISO-8601 UTC stamp of the VERIFIED success.
            Set ONLY when ``status='done'``; NULL otherwise.
        last_error: The most recent failure reason (advisory text).
            Empty string clears it — the API cannot null a column out
            (see the repository docstring).
        evidence_json: The PROOF — what verified the task. ``None``
            until something is proven.
        created_at: ISO-8601 UTC stamp of the row's creation.
        updated_at: ISO-8601 UTC stamp of the row's last write.
    """

    __tablename__ = "maintenance_task_ledger"

    # The index NAMES are the contract — byte-identical to the three
    # ``CREATE INDEX IF NOT EXISTS`` statements in the .sql migration
    # (the house 3-site index lockstep precedent: tool_usage / room /
    # husk_recovery).
    __table_args__ = (
        # Per-task status lookup — "is this task done in this window?"
        # and the per-task listing.
        Index(
            "ix_maintenance_task_ledger_task_status",
            "task_id",
            "status",
        ),
        # Global status sweep — "what is still pending / unverified?"
        Index(
            "ix_maintenance_task_ledger_status",
            "status",
        ),
        # Window sweep — the prune's window ranking.
        Index(
            "ix_maintenance_task_ledger_window",
            "window_key",
        ),
    )

    task_id: str = Field(
        sa_column=Column("task_id", Text, primary_key=True),
        description="Catalog task id (PK part 1).",
    )
    window_key: str = Field(
        sa_column=Column("window_key", Text, primary_key=True),
        description=(
            "Cadence window (PK part 2) — 'once' for a run-once task, "
            "'YYYY-MM' for a check-config monthly window."
        ),
    )
    task_type: str = Field(
        sa_column=Column("task_type", Text, nullable=False),
        description="'run-once' | 'check-config'.",
    )
    status: str = Field(
        sa_column=Column("status", Text, nullable=False),
        description="'pending' | 'unverified' | 'failed' | 'done'.",
    )
    attempts: int = Field(
        default=0,
        sa_column=Column("attempts", Integer, nullable=False, default=0),
        description="Attempt count for this window (engine-counted).",
    )
    first_attempted_at: Optional[str] = Field(
        default=None,
        sa_column=Column("first_attempted_at", Text, nullable=True, default=None),
        description="ISO-8601 UTC stamp of the first attempt (NULL until then).",
    )
    last_attempted_at: Optional[str] = Field(
        default=None,
        sa_column=Column("last_attempted_at", Text, nullable=True, default=None),
        description="ISO-8601 UTC stamp of the most recent attempt.",
    )
    completed_at: Optional[str] = Field(
        default=None,
        sa_column=Column("completed_at", Text, nullable=True, default=None),
        description="ISO-8601 UTC stamp of the VERIFIED success (done only).",
    )
    last_error: Optional[str] = Field(
        default=None,
        sa_column=Column("last_error", Text, nullable=True, default=None),
        description="Most recent failure reason (advisory text).",
    )
    evidence_json: Optional[dict] = Field(
        default=None,
        sa_column=Column("evidence_json", JSONBType, nullable=True, default=None),
        description="The PROOF (what verified the task), never 'it ran'.",
    )
    created_at: str = Field(
        sa_column=Column("created_at", Text, nullable=False),
        description="ISO-8601 UTC stamp of the row's creation.",
    )
    updated_at: str = Field(
        sa_column=Column("updated_at", Text, nullable=False),
        description="ISO-8601 UTC stamp of the row's last write.",
    )


__all__ = [
    "MaintenanceTaskLedger",
    "TASK_TYPES",
    "TASK_TYPE_RUN_ONCE",
    "TASK_TYPE_CHECK_CONFIG",
    "STATUSES",
    "STATUS_PENDING",
    "STATUS_UNVERIFIED",
    "STATUS_FAILED",
    "STATUS_DONE",
    "WINDOW_ONCE",
]
