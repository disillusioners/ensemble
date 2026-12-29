"""``disk_watchdog`` — DATA + SETTINGS FOUNDATION for the system-level
disk watchdog service (feature/system-disk-metric-alert).

Seven SQLModel tables. Storage posture (the ``resource_monitor`` /
``maintenance_task_ledger`` precedents):

* **SQLite** — the companion migration
  ``daemon/migrations/versions/20261213_161500_create_disk_watchdog.sql``
  is the canonical DDL; the migration runner applies it on every
  startup (idempotent ``CREATE TABLE IF NOT EXISTS``).
* **PostgreSQL** — schema comes from ``SQLModel.metadata.create_all``
  with THESE models as the canonical source. Registration into the
  metadata happens via the one-line late-import block in
  ``daemon/manager.py`` (the app_settings / resource_monitor / board
  precedent), placed BEFORE the ``create_all`` call so brand-new
  tables arrive on existing PG databases on the next boot with zero
  operator action.
* 3-site index lockstep: SQLModel ``__table_args__`` + the ``.sql``
  migration + (any future storage test pack) carry BYTE-IDENTICAL
  index names.
* TZ posture: every TIMESTAMP column is a naive-UTC ISO-8601 TEXT
  string (the ``task`` / ``resource_daemon_bucket`` lineage — NOT the
  ``event`` table's aware-UTC). Text ISO-8601 sorts lexicographically,
  which IS chronological, and no session timezone can move a digit.
* Byte columns are ``BigInteger`` (PG ``int8``): ``size_bytes`` /
  ``used_bytes`` / ``avail_bytes`` are cumulative filesystem counters
  that exceed PG ``INTEGER`` (2^31-1 ≈ 2.1 GiB) on any real volume
  (the ``maintenance_runs`` / ``resource_monitor`` BigInteger
  precedent, incident 2026-09-28).
* The alert ``payload`` column uses
  ``daemon.repositories.infra.types.JSONBType`` — JSONB on PostgreSQL,
  JSON on SQLite (the ``board_items.linked_job_ids`` /
  ``maintenance_task_ledger.evidence_json`` precedent). The SQLite-side
  ``.sql`` record spells the column ``JSON``.

Tables (all additive; no DROP, no ALTER of any existing table):

* **samples** ``disk_watchdog_sample`` — one append-only row per
  (mount, sample tick): size / used / avail bytes plus the derived
  ``used_ratio``. The time-series spine the thresholds read.
* **lane_anchors** ``disk_watchdog_lane_anchor`` — the durable record
  that a lane was DISPATCHED for a population at a time, with the
  lane reference and its kind. The dedupe/anchor seam so a lane fires
  once per (population, window) — the 24 h window is KIND-AGNOSTIC by
  ruling (fix-round 1): a live anchor of ANY kind bars a second lane
  on the same population. The (kind, population, dispatched_at) index
  stays (the record's shape is unchanged).
* **watchers** ``disk_watchdog_watcher`` — the roster of instances
  that watch the disk service, with an ``active`` flag (+ timestamps).
* **alerts** ``disk_watchdog_alert`` — one append-only row per
  threshold crossing: severity / state / observed ratio / avail bytes
  / free-form JSON payload. There is deliberately NO CHECK constraint
  on ``severity`` / ``state`` — the table is a dumb store that owns
  no threshold semantics; the service owns the vocabulary.

This module is SCHEMA ONLY — no sampling, threshold, or alert logic
lives here (the service package owns that; another writer's lane).
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import BigInteger, Boolean, Column, Float, Index, Integer, Text, text
from sqlmodel import Field, SQLModel

from ..repositories.infra.types import JSONBType


# ── samples — disk_watchdog_sample ──────────────────────────────────────────


class DiskWatchdogSample(SQLModel, table=True):
    """ONE append-only row per (mount, sample tick).

    Carries the filesystem byte census plus the derived used-ratio.
    Rows are never mutated — the service appends and reads ranges;
    retention is the service's concern, not the schema's.
    """

    __tablename__ = "disk_watchdog_sample"

    __table_args__ = (
        # 3-site index lockstep — name MUST match
        # ``daemon/migrations/versions/20261213_161500_create_disk_watchdog.sql``.
        # The time-ordered spine: retention sweeps and "samples since T"
        # threshold reads walk ts.
        Index("idx_disk_watchdog_sample_ts", "ts"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)

    mount: str = Field(
        sa_column=Column("mount", Text, nullable=False),
        description=(
            "Filesystem mount point sampled (e.g. '/'). The managed key "
            "limits.disk_watchdog_mount supplies the default."
        ),
    )
    ts: str = Field(
        sa_column=Column("ts", Text, nullable=False),
        description="Naive-UTC ISO-8601 string — the sample tick.",
    )
    # BigInteger — filesystem capacity exceeds PG INTEGER on any real
    # volume (2^31-1 ≈ 2.1 GiB; the maintenance_runs precedent).
    size_bytes: int = Field(
        sa_column=Column("size_bytes", BigInteger, nullable=False),
        description="Total filesystem size in bytes.",
    )
    used_bytes: int = Field(
        sa_column=Column("used_bytes", BigInteger, nullable=False),
        description="Used bytes on the filesystem.",
    )
    avail_bytes: int = Field(
        sa_column=Column("avail_bytes", BigInteger, nullable=False),
        description=(
            "Available bytes to an unprivileged user (os.statvfs "
            "f_bavail semantics — the alerting-relevant number)."
        ),
    )
    used_ratio: float = Field(
        sa_column=Column("used_ratio", Float, nullable=False),
        description="used_bytes / size_bytes — 0.0 .. 1.0.",
    )


# ── lane_anchors — disk_watchdog_lane_anchor ────────────────────────────────


class DiskWatchdogLaneAnchor(SQLModel, table=True):
    """Durable anchor: a lane was DISPATCHED for a population at a time.

    ``kind`` distinguishes lane families (e.g. a deep sweep vs a relay
    lane); ``population`` is the covered population identity (e.g. the
    mount); ``lane_ref`` is the dispatched lane's reference (instance /
    job id). The (kind, population, dispatched_at) index serves the
    "was a lane already dispatched for this population in this window?"
    dedupe read — the anchor seam, so a lane fires once per
    population per window. The 24 h rule-6 window is KIND-AGNOSTIC
    (fix-round 1): the anchor CARRIES kind as the record, but the
    window read is population-only — any kind's live anchor bars a
    second lane on the same population. Rule 3's in-flight census
    remains kind-filtered by explicit design.
    """

    __tablename__ = "disk_watchdog_lane_anchor"

    __table_args__ = (
        # 3-site index lockstep — name MUST match
        # ``daemon/migrations/versions/20261213_161500_create_disk_watchdog.sql``.
        Index(
            "idx_disk_watchdog_lane_anchor_kind_population_dispatched",
            "kind", "population", "dispatched_at",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)

    kind: str = Field(
        sa_column=Column("kind", Text, nullable=False),
        description="Lane family (e.g. 'sweep' | 'relay'). Service-owned vocabulary.",
    )
    population: str = Field(
        sa_column=Column("population", Text, nullable=False),
        description=(
            "Covered population identity (e.g. the mount name). "
            "Service-owned vocabulary."
        ),
    )
    dispatched_at: str = Field(
        sa_column=Column("dispatched_at", Text, nullable=False),
        description="Naive-UTC ISO-8601 string — when the lane was dispatched.",
    )
    lane_ref: str = Field(
        sa_column=Column("lane_ref", Text, nullable=False),
        description=(
            "Reference to the dispatched lane (instance id / job id). "
            "Opaque to the schema."
        ),
    )


# ── watchers — disk_watchdog_watcher ────────────────────────────────────────


class DiskWatchdogWatcher(SQLModel, table=True):
    """Roster row: an instance that watches the disk service.

    ``active`` is the liveness flag the service flips (NOT NULL — a
    row without a liveness flag is meaningless). Timestamps are
    application-stamped naive-UTC ISO-8601 TEXT (house convention).
    """

    __tablename__ = "disk_watchdog_watcher"

    __table_args__ = (
        # 3-site index lockstep — name MUST match
        # ``daemon/migrations/versions/20261213_161500_create_disk_watchdog.sql``.
        # Serves "which instances are actively watching" and the
        # per-instance roster read in one index.
        Index("idx_disk_watchdog_watcher_instance_active", "instance_id", "active"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)

    instance_id: str = Field(
        sa_column=Column("instance_id", Text, nullable=False),
        description="Watching instance row id; joinable to daemon.instances.",
    )
    active: bool = Field(
        default=True,
        sa_column=Column("active", Boolean, nullable=False),
        description=(
            "Liveness flag. Boolean column (PG native BOOLEAN via "
            "create_all; SQLite INTEGER 0|1 via type affinity — the "
            "resource_monitor ``estimated``/``enabled`` precedent; "
            "an Integer override caused the PG DatatypeMismatch "
            "incident 2026-10-19). No server_default is declared ON "
            "PURPOSE: storage.set_watcher supplies the flag on every "
            "insert (the NOT NULL is satisfied at every write site), so "
            "a database-side default would only mask a caller bug."
        ),
    )
    created_at: str = Field(
        sa_column=Column("created_at", Text, nullable=False),
        description="Naive-UTC ISO-8601 — registration stamp.",
    )
    updated_at: str = Field(
        sa_column=Column("updated_at", Text, nullable=False),
        description="Naive-UTC ISO-8601 — bumped on any mutation.",
    )


# ── alerts — disk_watchdog_alert ────────────────────────────────────────────


class DiskWatchdogBackoff(SQLModel, table=True):
    """K2: the post-void retry backoff — ONE row per population.

    After a failed reclaim lane's anchor is VOIDED (so the spurious 24 h
    rule-6 bar clears), a retry is REFUSED until ``until_ts``. Without
    this, the anchor was the only retry backoff and a persistently
    failing lane re-dispatched every tick (~60 s) with a CRITICAL each
    cycle. A TABLE (not memory) — the backoff survives a restart.
    """

    __tablename__ = "disk_watchdog_backoff"

    population: str = Field(primary_key=True)
    until_ts: str = Field()


class DiskWatchdogAlert(SQLModel, table=True):
    """ONE append-only row per threshold crossing.

    ``severity`` / ``state`` are service-owned vocabulary (no CHECK
    constraint — the table owns no threshold semantics). ``payload``
    is a free-form JSON bag (JSONB on PG / JSON on SQLite) carrying
    the context the service wants on the row (mount, thresholds in
    force at the crossing, message text). No index: alert reads are
    by row id / small scans, not by ts — the spec pins indices only
    for samples, lane_anchors and watchers.
    """

    __tablename__ = "disk_watchdog_alert"

    id: Optional[int] = Field(default=None, primary_key=True)

    ts: str = Field(
        sa_column=Column("ts", Text, nullable=False),
        description="Naive-UTC ISO-8601 string — the crossing stamp.",
    )
    severity: str = Field(
        sa_column=Column("severity", Text, nullable=False),
        description="Service-owned severity vocabulary (e.g. 'caution' | 'critical').",
    )
    state: str = Field(
        sa_column=Column("state", Text, nullable=False),
        description="Service-owned lifecycle state (e.g. 'firing' | 'resolved').",
    )
    ratio: float = Field(
        sa_column=Column("ratio", Float, nullable=False),
        description=(
            "Observed used_ratio at the crossing — 0.0 .. 1.0. "
            "SENTINEL -1.0 = NO MEASUREMENT (the notice carried no disk "
            "reading) — it is NEVER a real reading; 0.0 is the shape of "
            "a clean volume, so it is never used to mean 'not measured'."
        ),
    )
    avail: int = Field(
        sa_column=Column("avail", BigInteger, nullable=False),
        description=(
            "Available bytes at the crossing (BigInteger — byte "
            "counter). SENTINEL -1 = NO MEASUREMENT (the notice carried "
            "no disk reading) — it is NEVER a real reading; 0 is the "
            "shape of a full volume, so it is never used to mean 'not "
            "measured'."
        ),
    )
    payload: Optional[dict] = Field(
        default=None,
        sa_column=Column("payload", JSONBType, nullable=True),
        description=(
            "Free-form JSON context (JSONB on PG / JSON on SQLite — "
            "the board_items.linked_job_ids precedent). Nullable: an "
            "alert without extra context is legal. The disk-watchdog "
            "service reserves TWO keys in it: 'measurement' ('ok' | "
            "'none' — what the row's own ratio/avail numbers mean) and "
            "'sampled_at' (the ABSOLUTE naive-UTC ISO-8601 stamp of the "
            "reading the row carries — null when the row carries no "
            "reading; NEVER a snapshot age, which would be stale by "
            "definition)."
        ),
    )


# ── lane_state — disk_watchdog_lane_state ───────────────────────────────────


class DiskWatchdogLaneState(SQLModel, table=True):
    """The anti-runaway state for ONE population (one row per host:mount).

    Written by the settle (``lane_state.record_outcome``) when a
    watchdog-dispatched lane reaches a terminal outcome, read by the
    spacing gate before every automatic dispatch. ``consecutive_noop_lanes``
    drives the doubling backoff, ``next_auto_dispatch_at`` is the single
    deadline (min spacing after a productive lane, backoff otherwise),
    and ``last_lane_ref`` is the idempotence key (the settle runs once
    per lane even if the service observes it on several ticks).
    """

    __tablename__ = "disk_watchdog_lane_state"

    population: str = Field(primary_key=True)
    consecutive_noop_lanes: int = Field(
        default=0,
        sa_column=Column(
            "consecutive_noop_lanes", Integer, nullable=False,
            server_default=text("0"),
        ),
    )
    last_lane_ref: str = Field(
        default="",
        sa_column=Column(
            "last_lane_ref", Text, nullable=False, server_default=text("''")
        ),
    )
    last_outcome: str = Field(
        default="unknown",
        sa_column=Column(
            "last_outcome", Text, nullable=False,
            server_default=text("'unknown'"),
        ),
    )
    last_reclaimed_bytes: int = Field(
        default=0,
        sa_column=Column(
            "last_reclaimed_bytes", BigInteger, nullable=False,
            server_default=text("0"),
        ),
    )
    next_auto_dispatch_at: str = Field(
        default="",
        sa_column=Column(
            "next_auto_dispatch_at", Text, nullable=False,
            server_default=text("''"),
        ),
    )
    updated_at: str = Field(
        sa_column=Column("updated_at", Text, nullable=False),
    )


# ── notice — disk_watchdog_notice ──────────────────────────────────────────


class DiskWatchdogNotice(SQLModel, table=True):
    """ONE durable notice record (the human alert + owner tap ledger).

    The rate limits are read from THIS table (the critical alert: one per
    6 h; the owner tap: one per owner per 6 h), so they survive a
    restart. ``kind`` is service-owned vocabulary (``critical_human`` /
    ``owner_tap``); ``population`` / ``subject`` / ``path`` are the
    matching dimensions; ``payload`` carries the free-form evidence.
    """

    __tablename__ = "disk_watchdog_notice"

    __table_args__ = (
        # 3-site index lockstep — names MUST match
        # ``daemon/migrations/versions/20261217_120100_create_disk_watchdog_notice.sql``.
        Index(
            "idx_disk_watchdog_notice_kind_population_notified",
            "kind", "population", "notified_at",
        ),
        Index(
            "idx_disk_watchdog_notice_kind_subject_notified",
            "kind", "subject", "notified_at",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)

    kind: str = Field(
        sa_column=Column("kind", Text, nullable=False),
        description="Service-owned notice kind ('critical_human' | 'owner_tap').",
    )
    population: str = Field(
        sa_column=Column(
            "population", Text, nullable=False, server_default=text("''")
        ),
        description="The population the notice concerns (host:{mount}).",
    )
    subject: str = Field(
        default="",
        sa_column=Column(
            "subject", Text, nullable=False, server_default=text("''")
        ),
        description="The notice's subject (e.g. an owner instance id).",
    )
    path: str = Field(
        default="",
        sa_column=Column(
            "path", Text, nullable=False, server_default=text("''")
        ),
        description="The filesystem path the notice concerns (owner tap).",
    )
    size_bytes: int = Field(
        default=0,
        sa_column=Column(
            "size_bytes", BigInteger, nullable=False, server_default=text("0")
        ),
        description="The measured size in bytes (owner tap; 0 = unknown).",
    )
    notified_at: str = Field(
        sa_column=Column("notified_at", Text, nullable=False),
        description="Naive-UTC ISO-8601 string — when the notice was emitted.",
    )
    outcome: str = Field(
        sa_column=Column("outcome", Text, nullable=False),
        description="What happened ('sent' | 'board' | 'skipped' | ...).",
    )
    payload: Optional[dict] = Field(
        default=None,
        sa_column=Column("payload", JSONBType, nullable=True),
        description=(
            "Free-form JSON evidence (JSONB on PG / JSON on SQLite). "
            "Nullable: a notice without extra context is legal."
        ),
    )
