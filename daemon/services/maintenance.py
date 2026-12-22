"""Maintenance service for periodic cleanup tasks.

This module provides:
- MaintenanceService: Generic background service that runs registered jobs on intervals
- CheckpointCleanupJob: The first registered job that cleans up orphaned checkpoint data

Deletion Method Policy:
- All checkpoint database access goes through the CheckpointerAdapter interface
  (see daemon.checkpoint_adapter). The adapter abstracts away the underlying
  database technology (SQLite via AsyncSqliteSaver or PostgreSQL via
  AsyncPostgresSaver).
- For whole-thread deletion: use checkpointer.adelete_thread(thread_id).
- For partial checkpoint pruning (operation D): use the adapter's
  get_checkpoint_ids / delete_checkpoints_excluding / delete_writes_excluding.
- For listing threads or finding excess groups, use list_thread_ids and
  find_excess_checkpoint_groups respectively.
- The one deliberate non-adapter deletion is the T5.19 ``message_metadata``
  side-table prune in ``_cleanup_instance``: the side table lives on the
  manager's shared engine (not the checkpoint store), so it goes through
  the injected ``MessageMetadataRepository`` directly, wrapped in a
  never-raise guard (orphans tolerated on failure).

Why use the adapter instead of raw checkpointer.conn + checkpointer.lock?
- AsyncSqliteSaver exposes .conn and .lock, but AsyncPostgresSaver does not.
- Direct access binds the code to a single backend.
- The adapter provides a uniform interface that works with both backends
  while preserving the SQLite thread-safety contract (the SQLite adapter
  still wraps its calls in saver.lock and uses saver.conn internally).

Error Handling:
- Each cleanup operation runs independently with its own try/except.
- A failure in one operation does NOT prevent subsequent operations from running.
- job.last_run is only updated when the entire execute() completes successfully.

Size rationale (tidier fix pass 2026-09-27, 3451 lines post-range): this
module predates the Maintenance Console and hosts TWO concerns by
design — the generic ``MaintenanceService`` scheduler and the
``CheckpointCleanupJob`` Op A–E engine whose three instance-sweep ops
(A/B/C) share ``_cleanup_instance`` + the pinned-subtree protection
set. Splitting the job out would fork those shared helpers or force
an import cycle; the Section-1 additions (run-lock gate, audit rows,
dual entry points) deliberately landed IN this file so the auto and
manual paths stay textually adjacent for the INV-1/INV-9 AST pins.
The third cleanup section has now landed (the starvation composite
below), so this module is FLAGGED FOR REFACTOR: extract
``DbMaintenanceStateStore`` + ``IdlePolicy`` + skip-streak telemetry
into a dedicated ``daemon/services/maintenance_state.py`` (text-only
flag; no code movement this pass).

Starvation composite (wi-4d1fa093, 2026-11-18): the per-job
``IdlePolicy`` tiering, the persisted ``max_staleness_hours``
guarantee, the restart-clock hydration seam and the skip-streak
telemetry all live in this file because they are properties of the
SCHEDULER (not of any one job) — the Section-0b state store is the
narrow persistence seam they share (EXISTING storage surfaces only:
the ``maintenance_runs`` audit table + the project-metadata KV; ZERO
new migrations).

RETENTION ESCAPE — THE MEASURED DIAGNOSIS (SCOPE (c), 2026-11-24)
==============================================================
The churn class is "finished-but-unreaped threads": the prod census
(read-only, ``ensemble_prod`` @ 10.44.0.2, 2026-11-24T08:1xZ) found
1,139 checkpoint threads, 11,273 ``checkpoints`` rows — of which
**7,829 rows sit on 93 TERMINAL instances** whose newest checkpoint
was written AFTER the last cleanup cycle ran (the cycle ran
03:25:25Z–03:38:32Z and deleted 56,312 checkpoint rows / 148,569
writes / 37,585 blobs; by 08:12Z the table had grown back to 11,273
rows across 1,139 threads ≈ **30–40 rows/min**).

WHY THE EXISTING LEGS DO NOT REACH THAT CLASS (the escape):

1. **Op D (keep-N per thread) is enforced only at the CYCLE
   CADENCE.** The per-thread cap is the ONLY bound on a thread's
   checkpoint/blob mass, and it is applied once per cycle (24h by
   default). Between cycles a thread accumulates without limit — the
   measured maximum was 909 versions for one pair at the census and
   572 for one thread within a single 4.5h window.
2. **Op B (the 168h TTL on ``instances.updated_at``) cannot touch the
   class by construction.** ``updated_at`` on a terminal instance is
   its COMPLETION time (measured: a 572-checkpoint thread's instance
   carried ``updated_at`` = 07:37:54, the same minute as its newest
   checkpoint), so a thread that finished an hour ago is 167h59m
   away from being TTL-reaped. The TTL is an AGE-OF-THE-INSTANCE
   bound, and the churn class is BY DEFINITION the newest rows.
3. **Op C (the history cap) is age-ordered, so the churn class is
   LAST in line.** The cap prunes the OLDEST terminal instances
   first; the churn class is the most recently finished set. The cap
   also runs over the ``exclude_kb=True`` candidate set (4,356 of the
   5,505 terminal instances are KB agents), so the effective cap
   applies to 1,148 rows, not 5,505.

So the escape is a CADENCE + AGE-ORDERING escape, not a missing
DELETE: the rows that grow fastest are precisely the ones every
age-ordered reap leg treats as "too recent".

WHAT THIS MODULE NOW DOES ABOUT IT (two bounded legs):

* **Op B2 — the terminal-thread full reap** (this file,
  ``_reap_terminal_threads``): a TIGHTER age bound than Op B's 168h
  (default 24h, env-tunable) on the same thread→instance join, whose
  disposition is the FULL checkpoint-footprint delete
  (``adelete_thread`` → checkpoints + writes + blobs). The instance
  ROW is deliberately preserved — the conversation lives in
  ``message_queue``; only the checkpoint footprint is expendable.
* **The backstop job** (``run_backstop_prune``, registered
  UN_GATED as ``checkpoint_backstop_prune``): a bounded per-thread
  prune + blob reclaim on a WALL-CLOCK cadence that does NOT consult
  the idle gate — the anti-starvation path for the growth itself.

POLICY OPTIONS — SURFACED FOR THE LEADER'S ADJUDICATION, NOT BAKED
==================================================================
These are the retention knobs this commission deliberately did NOT
decide. The implementation ships the conservative default of each and
exposes it as an env-tunable; the leader adjudicates the aggressiveness.

* **Keep-N depth (the per-thread history depth).** Today
  ``CHECKPOINT_MAX_PER_THREAD`` defaults to 3 — three checkpoints
  (and their blobs) per thread survive every prune. The measured
  blob mass floor is therefore ~3 blobs per live thread. Options:
  keep 3 (today, the default), keep 1 (the floor drops ~3×; a revive
  loses the deeper checkpoint history), or keep 5 (more revive
  fidelity, a proportionally larger floor). THIS MODULE CHANGES
  NOTHING HERE — the knob is untouched.
* **Per-thread vs global caps.** Today the only cap is per-thread
  (keep-N). There is NO global cap on the number of threads or on
  the total checkpoint/blob mass. Options: a global thread cap (the
  oldest N threads are reaped regardless of per-thread state), a
  global BYTE cap (the guard in ITEM 2 alerts on it, but nothing
  enforces it), or the status quo. THIS MODULE CHANGES NOTHING HERE
  — the byte guard ALERTS, it does not enforce.
* **Terminal-thread full-reap aggressiveness.** The age bound that
  makes a finished thread's checkpoint footprint expendable. Options:
  24h (the shipped default — a full day, 7× tighter than the 168h
  TTL, and safely outside any realistic revive window), 12h, 6h, or
  2h (progressively tighter; each step reclaims the finished-work
  floor sooner and makes a revive of an old conversation start
  without its checkpoint). THE DEFAULT IS 24h
  (``ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS``); the leader sets the
  policy.
"""

import asyncio
import logging
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Coroutine, NamedTuple, Protocol

from sqlalchemy import text
from sqlalchemy.engine import Engine

from daemon.checkpoint_adapter import CheckpointerAdapter
from daemon.config import PersistenceConfig
from daemon.constants import (
    CHECKPOINT_TTL_HOURS,
    MAX_INSTANCE_HISTORY,
    VACUUM_FULL_IDLE_IN_TXN_TIMEOUT_MS,
    VACUUM_FULL_LOCK_TIMEOUT_MS,
    VACUUM_FULL_STATEMENT_TIMEOUT_MS,
)
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.instance_ui_prefs.repository import (
    InstanceUiPrefsRepository,
)
from daemon.repositories.message_metadata.repository import (
    MessageMetadataRepository,
)
from daemon.services.checkpoint_prune import (
    AnalyzeOutcome,
    BlobPruneSummary,
    analyze_checkpoint_tables_after_prune,
    collect_blob_bytes_by_channel,
    prune_unreferenced_blobs,
)
from daemon.services.job_queue_service import TERMINAL_STATUSES
from daemon.services.vacuum_engine import create_vacuum_engine

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    """Get current UTC time (timezone-aware)."""
    return datetime.now(timezone.utc)


def _env_int(name: str, default: int) -> int:
    """Read an integer env knob, falling back to ``default``.

    A malformed value falls back to the default (never raises) — a
    typo in an operator's env must not take the maintenance lane down.
    """
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "maintenance knob %s=%r is not an integer — using the default %s",
            name, raw, default,
        )
        return default


def _env_flag(name: str, default: bool) -> bool:
    """Read a boolean env knob (the house ``=0`` disables convention).

    ``0`` / ``false`` / ``no`` / ``off`` (case-insensitive) ⇒ False;
    anything else present ⇒ True; absent ⇒ ``default``.
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


class IdlePolicy:
    """Per-job idle-gate policy (2026-11-18, wi-4d1fa093).

    ``IDLE_GATED``
        The job only runs when the system-wide idle probe reports no
        in-flight work (the pre-2026-11-18 behaviour of EVERY job).
    ``UN_GATED``
        The job runs on its own cadence regardless of system
        busyness.

    WHY the tiering exists
    ----------------------
    The global idle gate was never satisfiable on a continuously busy
    nest (live evidence 2026-11-14 → 2026-11-18: 25/25 hourly buckets
    non-idle, zero ``maintenance_runs`` rows for 4d10h). One
    never-satisfiable gate therefore starved ALL eleven registered
    jobs — including the bounded, idempotent ones whose work does not
    compete with live traffic for the DB resources in-flight work
    holds.

    The gate is now kept ONLY where the contention is real — the two
    reclaim jobs (the checkpoint reclaim, the VACUUM) — and BOTH of
    those carry a persisted ``max_staleness_hours`` override, so they
    keep their guaranteed eventual execution even on a permanently
    busy nest (see :meth:`MaintenanceService._is_stale`).

    The table below is the SINGLE source of the classification; a job
    name that is absent from it is treated as ``IDLE_GATED`` (the
    conservative default — an unknown job never runs unattended).
    """

    IDLE_GATED = "idle_gated"
    UN_GATED = "un_gated"


#: The per-job idle-gate policy for every registered maintenance job.
#:
#: The classification principle: **the idle gate is retained only for
#: work that genuinely contends for the resources live traffic holds**
#: — the DB write path / WAL / IO bandwidth that an in-flight agent
#: turn needs. Bounded, idempotent bookkeeping (metric aggregation,
#: orphan reaping, usage-counter sweeps), in-process work (heap trim,
#: lock-map reap) and dispatch-only work (the scans that enqueue into
#: the normal worker queue) do NOT contend with live traffic and are
#: therefore un-gated.
#:
#: ``skill_ab_inactivity_sweep`` may only be un-gated in the same
#: change set as the A/B resolve CAS — the CAS landed FIRST (commit
#: ``fix(skill-evolution): atomic CAS resolve for the sanctioned A/B
#: path``), so the sweep can never resolve the same pair twice.
JOB_IDLE_POLICIES: dict[str, str] = {
    # ── the two reclaim jobs — the contention is real ─────────────
    # The checkpoint reclaim deletes from the checkpoint tables (28 GB
    # / 137k rows in the live incident) and runs ANALYZE: it competes
    # for exactly the write path live checkpointing needs. It ALSO
    # carries the persisted ``max_staleness_hours`` guarantee below.
    "checkpoint_cleanup": IdlePolicy.IDLE_GATED,
    # Plain VACUUM's entire contract is "do not run under load" — the
    # whole point of the threshold gate is that it never fights live
    # traffic for the table. It ALSO carries the persisted
    # ``max_staleness_hours`` guarantee below.
    "vacuum_maintenance": IdlePolicy.IDLE_GATED,
    # ── bounded, idempotent bookkeeping — no real contention ─────
    # The room purge's selection predicate is DORMANCY-based (closed
    # > 14d, idle > 72h, zero living participants) — its write set is
    # disjoint from the rows live traffic touches, and each room is
    # purged in its own transaction.
    "room_gc_sweep": IdlePolicy.UN_GATED,
    # Bounded metric aggregation over the skill usage records.
    "skill_metric_scan": IdlePolicy.UN_GATED,
    # Bounded delete of usage records that escaped finalization.
    "skill_orphan_sweep": IdlePolicy.UN_GATED,
    # The A/B inactivity sweep (the ONE sanctioned resolution
    # mechanism's periodic leg). Un-gated ONLY because the resolve
    # path is now atomic + CAS-guarded (the sweep can no longer
    # double-resolve a pair).
    "skill_ab_inactivity_sweep": IdlePolicy.UN_GATED,
    # Bounded purge of a deleted project's skill files + embeddings.
    "project_skill_gc": IdlePolicy.UN_GATED,
    # Dispatch-only: it enqueues rebuild work into the NORMAL worker
    # queue (the same path a user-dispatched job takes).
    "blueprint_daily_scan": IdlePolicy.UN_GATED,
    # Blueprint BUILD-lease sweep (C7 lease expiry). UN_GATED on
    # purpose: this sweep exists to free a WEDGED build slot, and a
    # wedged slot blocks EVERY subsequent blueprint trigger for that
    # project — exactly the condition an idle gate starves on (a busy
    # nest keeps the gate unsatisfiable). Its write set is one
    # project-metadata row per released lease, and it only touches
    # leases that are ALREADY past the absolute TTL — the same
    # condition the claim-time check enforces — so gating it buys no
    # extra safety, only starvation.
    "blueprint_lease_sweep": IdlePolicy.UN_GATED,
    # ── in-process only — no DB, no contention ───────────────────
    # glibc heap trim (returns free pages to the OS).
    "malloc_trim": IdlePolicy.UN_GATED,
    # DependencyBus lock-map reap (in-memory map, no DB).
    "dependency_bus_lock_reap": IdlePolicy.UN_GATED,
    # Bounded batched age DELETEs over the anomaly tables.
    "anomaly_retention": IdlePolicy.UN_GATED,
    # POK librarian (pok-write-gate Phase 10, T10.4 — the H3 pick):
    # a bounded, idempotent, READ-HEAVY pass over the POK store's
    # metrics (it reads the active rows + the ledger and writes ONE
    # metadata row per project). Its write set (the project-metadata
    # soft-max key + the ledger's ASK_EXPIRED audit rows) is disjoint
    # from the rows live traffic touches, so it does NOT contend with
    # the DB write path an in-flight turn needs ⇒ UN_GATED. An
    # IDLE_GATED job would starve on a continuously busy nest.
    "pok_librarian": IdlePolicy.UN_GATED,
    # SCOPE (c) — the checkpoint BACKSTOP. UN_GATED on purpose: this is
    # the anti-starvation path for the checkpoint growth itself, and it
    # runs on its OWN wall-clock cadence with a small pair budget. Its
    # work (a bounded per-thread prune + blob reclaim) touches only
    # rows the daily cycle would have touched anyway, and the pair
    # budget is what keeps each run cheap on a busy nest.
    #
    # It is NOT IDLE_GATED because the idle gate is exactly the
    # condition this lane exists to survive: the measured recurrence
    # (the third bloat-class recurrence — 13GB / 94k rows after 47h of
    # missed cycles) happened on a continuously busy nest, where the
    # gate was never satisfiable.
    "checkpoint_backstop_prune": IdlePolicy.UN_GATED,
}

#: The built-in ``max_staleness_hours`` guarantee per job (hours).
#:
#: The guarantee is the anti-starvation escape hatch: a job that has
#: not even ATTEMPTED for longer than this many hours runs EVEN when
#: the system is busy (the attempt clock — see ``_is_stale``). It is
#: set ONLY for the two jobs that keep the idle gate — without it
#: they could starve forever on a permanently busy nest (the live
#: incident: 4d10h with zero runs).
#:
#: The value is PERSISTED (see
#: :class:`DbMaintenanceStateStore`) so an operator can tune it; the
#: persisted override WINS over this default. A persisted ``0``
#: explicitly disables the guarantee for that job.
JOB_MAX_STALENESS_HOURS: dict[str, float] = {
    "checkpoint_cleanup": 24.0,
    "vacuum_maintenance": 24.0,
}

#: The maintenance_runs SECTION for the backstop job. It is a
#: SEPARATE section from ``checkpoint-cleanup`` on purpose: the audit
#: table's partial unique index claims one RUNNING row per section, so
#: a distinct section lets the backstop claim its own lane (the
#: process-wide ``MaintenanceRunLock`` still serialises the two lanes
#: against each other).
BACKSTOP_SECTION = "checkpoint-backstop"

#: ``maintenance_runs.section`` per job name — the persisted
#: last-success source. Only the jobs that write Section-1 audit rows
#: have an entry; every other job falls back to the process-start
#: anchor.
JOB_MAINTENANCE_SECTIONS: dict[str, str] = {
    "checkpoint_cleanup": "checkpoint-cleanup",
    "vacuum_maintenance": "vacuum-maintenance",
    # POK librarian (pok-write-gate Phase 10, T10.4): the pass writes
    # its audit row under this section — the persisted last-success
    # source for the librarian lane.
    "pok_librarian": "pok-librarian",
    # The backstop (SCOPE (c)) — its OWN section. The mapping is what
    # gives the backstop the RESTART-CLOCK INVARIANT: its persisted
    # last-success hydrates at boot, so a daemon restart does not make
    # the job due immediately (the in-memory clock alone would).
    "checkpoint_backstop_prune": BACKSTOP_SECTION,
}

#: The system-default project id — the bookkeeping home of the
#: persisted maintenance job state (the same KV the blueprint daily
#: scan uses for its persisted last-run).
MAINTENANCE_SYSTEM_PROJECT_ID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"


# ── Retention knobs (SCOPE (c), 2026-11-24) ──────────────────────────────
#
# The knobs below are the OPERATOR surface of the two new retention
# legs. Every one of them is an env var (no new config field, no new
# migration) and every one of them has a SAFE default.

#: Kill-switch for the Op B2 terminal-thread full reap. ``=0``
#: disables the leg entirely (the house ``ENSEMBLE_*`` kill-switch
#: precedent). Default: ON.
TERMINAL_REAP_KILL_SWITCH_ENV = "ENSEMBLE_CHECKPOINT_TERMINAL_REAP"

#: The Op B2 age bound, in hours — how long a TERMINAL instance's
#: checkpoint footprint is kept before the full-thread reap may take
#: it. Default 24h (a full day; 7x tighter than the 168h TTL). The
#: floor is 1h (a 0 or negative value would reap everything at once).
TERMINAL_REAP_HOURS_ENV = "ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS"

#: The Op B2 per-cycle batch bound — the maximum number of threads one
#: cycle may reap. Default 50.
TERMINAL_REAP_BATCH_ENV = "ENSEMBLE_CHECKPOINT_TERMINAL_REAP_BATCH"

#: The default Op B2 age bound (hours).
DEFAULT_TERMINAL_REAP_HOURS = 24

#: The default Op B2 per-cycle batch bound (threads).
DEFAULT_TERMINAL_REAP_BATCH = 50

#: Kill-switch for the backstop job. ``=0`` disables the job's
#: registration path at boot. Default: ON.
BACKSTOP_KILL_SWITCH_ENV = "ENSEMBLE_CHECKPOINT_BACKSTOP"

#: The backstop's wall-clock interval, in MINUTES. The backstop runs on
#: its own cadence and does NOT consult the idle gate — that is its
#: whole point (the anti-starvation path for the growth itself).
BACKSTOP_INTERVAL_ENV = "ENSEMBLE_CHECKPOINT_BACKSTOP_INTERVAL_MINUTES"

#: The backstop's per-run PAIR budget — the maximum number of
#: (thread, namespace) pairs one backstop run may prune. Deliberately
#: SMALL: the backstop runs on a busy nest, so each run must be cheap.
BACKSTOP_PAIR_BUDGET_ENV = "ENSEMBLE_CHECKPOINT_BACKSTOP_PAIR_BUDGET"

#: The default backstop interval (minutes).
DEFAULT_BACKSTOP_INTERVAL_MINUTES = 60


def backstop_registration_params() -> tuple[bool, int]:
    """``(enabled, interval_minutes)`` for the backstop job's registration.

    A tiny, EXECUTABLE seam: the manager's registration block calls
    this instead of reading the env knobs inline, so the knob shape
    (the arity of the flag/int reads, the interval floor) is pinned by
    a test that CALLS it rather than by a source-grep.

    * ``enabled`` is False when ``ENSEMBLE_CHECKPOINT_BACKSTOP`` is
      ``0``/``false``/``no``/``off`` — the kill switch that keeps the
      job unregistered.
    * ``interval_minutes`` is floored at 1 (a 0 or negative interval
      would mean "never due" under the service's ``min_interval_hours
      <= 0`` disable convention — the wrong way to express "off").
    """
    enabled = _env_flag(BACKSTOP_KILL_SWITCH_ENV, True)
    interval = max(
        1, _env_int(BACKSTOP_INTERVAL_ENV, DEFAULT_BACKSTOP_INTERVAL_MINUTES)
    )
    return enabled, interval

#: The default backstop pair budget (pairs per run).
DEFAULT_BACKSTOP_PAIR_BUDGET = 25


# ── The checkpoint_blobs BYTES guard (ITEM 2, SCOPE (c)) ───────────────────
#
# The checkpoint-blob bloat class is DEAD-TUP-BLIND: the measured
# incident (2026-11-23) found ``n_dead_tup`` reading ZERO on BOTH
# ``checkpoint_blobs`` and its TOAST relation while the relation
# carried ~29MB of heap + ~39.1GiB of TOAST (~87% of the TOAST pages
# empty). Autovacuum runs on the table without reclaiming: the space
# is the physical footprint of a table whose LIVE rows are large, not
# dead tuples waiting to be reused. A dead-tuple threshold therefore
# reads "healthy" on exactly the class it must catch.
#
# The guard measures BYTES (``pg_total_relation_size`` + the TOAST
# size via ``reltoastrelid`` — the house SQL precedent,
# ``docs/runbooks/checkpoint-maintenance.md`` §P6b) and ALERTS. It
# does not reclaim and it does not enforce: the space returns only via
# a REWRITE (see ``docs/runbooks/checkpoint-escalation-lane.md``).

#: Kill-switch for the bytes guard. ``=0`` disables the measurement
#: entirely. Default: ON.
BLOB_BYTES_GUARD_KILL_SWITCH_ENV = "ENSEMBLE_CHECKPOINT_BLOB_BYTES_GUARD"

#: The alert threshold, in BYTES. Default 32 GiB — the measured prod
#: state (~40GB total, ~39.1GiB of it TOAST) is ABOVE it, so the
#: guard fires on the class it exists to surface.
BLOB_BYTES_ALERT_THRESHOLD_ENV = "ENSEMBLE_CHECKPOINT_BLOB_BYTES_ALERT"

#: The default alert threshold in bytes (32 GiB).
DEFAULT_BLOB_BYTES_ALERT_THRESHOLD = 32 * 1024 * 1024 * 1024

#: The MINIMUM legal fast-tick interval, in seconds (design §3.1 step 2).
#: A per-job ``check_interval_seconds`` below this would busy-loop the
#: event loop. The comparison sites READ THIS GLOBAL AT CALL TIME
#: (``register()``) and at construction time (``MaintenanceJob.__post_init__``)
#: — never a captured default — so a test can monkeypatch it (mutation M1)
#: and the very next registration honours the patched floor.
MIN_CHECK_INTERVAL_SECONDS = 1.0
MAX_CHECK_INTERVAL_SECONDS = 86400.0

#: The fast-tick lane's INITIAL delay (A2): a fast job sleeps this long
#: BEFORE its first cycle, so its first run does not land seconds after
#: the boot auto-test against a strained dependency (measured RAG-host
#: outages, 2026-12-21). Module-level so the injectable-clock tests
#: (§6 A8 — "no wall-clock sleeps beyond the patched floor") can patch it.
FAST_TICK_INITIAL_DELAY_SECONDS = 30.0



@dataclass
class MaintenanceJob:
    """Represents a registered maintenance job."""

    name: str
    min_interval_hours: float
    last_run: datetime | None
    execute_fn: Callable[[], Coroutine[Any, Any, None]]
    # ── wi-4d1fa093 (2026-11-18) — the starvation composite ───────
    #: Per-job idle-gate policy (``IdlePolicy.IDLE_GATED`` /
    #: ``IdlePolicy.UN_GATED``). Resolved at registration time from
    #: :data:`JOB_IDLE_POLICIES` unless the caller passes one
    #: explicitly.
    idle_policy: str = IdlePolicy.IDLE_GATED
    #: The anti-starvation guarantee, in hours. ``None`` ⇒ no
    #: guarantee; ``<= 0`` ⇒ the guarantee is explicitly disabled.
    max_staleness_hours: float | None = None
    #: The persisted last SUCCESSFUL run (hydrated from storage at
    #: boot). ``None`` until a success is observed.
    last_success_ts: datetime | None = None
    #: The last ATTEMPT (successful or not) — in memory only. It is
    #: the starvation reference: a job that keeps ATTEMPTING (even
    #: failing) is not starved, so the ``max_staleness_hours`` escape
    #: hatch must not turn a persistently failing job into an
    #: every-tick runner on a busy system.
    last_attempt_ts: datetime | None = None
    #: The current idle-gate skip streak — reset on every success.
    consecutive_skips: int = 0
    # ── FAST-TICK LANE (design §3.1 step 1) ────────────────────────
    #: An OPTIONAL per-job own tick, in seconds. ``None`` (the default
    #: for EVERY existing job) keeps the job on the main maintenance
    #: loop exactly as before; a value ≥ :data:`MIN_CHECK_INTERVAL_SECONDS`
    #: gives the job a DEDICATED task (spawned by :meth:`MaintenanceService.start`)
    #: and EXCLUDES it from the main loop entirely. TRAILING by contract:
    #: ``last_run``/``execute_fn`` above are non-default fields, so a
    #: defaulted field placed before them would be a ``TypeError`` at import.
    check_interval_seconds: float | None = None

    def __post_init__(self) -> None:
        # ── A8 — construction-time validation (§3.1 step 3) ─────────
        # The dataclass is constructible OUTSIDE ``register()``; without
        # this guard a direct ``MaintenanceJob(check_interval_seconds=0)``
        # would busy-loop the event loop. Reads the module global
        # :data:`MIN_CHECK_INTERVAL_SECONDS` AT CONSTRUCTION TIME.
        if self.check_interval_seconds is None:
            return
        try:
            interval = float(self.check_interval_seconds)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"job '{self.name}': check_interval_seconds must be a number, "
                f"got {self.check_interval_seconds!r}"
            ) from exc
        if not math.isfinite(interval):
            raise ValueError(
                f"job '{self.name}': check_interval_seconds must be finite, "
                f"got {interval!r}"
            )
        if interval < MIN_CHECK_INTERVAL_SECONDS:
            raise ValueError(
                f"job '{self.name}': check_interval_seconds={interval}s is below "
                f"MIN_CHECK_INTERVAL_SECONDS={MIN_CHECK_INTERVAL_SECONDS}s — "
                "a sub-second fast tick would busy-loop the event loop"
            )
        if interval > MAX_CHECK_INTERVAL_SECONDS:
            raise ValueError(
                f"job '{self.name}': check_interval_seconds={interval}s is above "
                f"MAX_CHECK_INTERVAL_SECONDS={MAX_CHECK_INTERVAL_SECONDS}s — "
                "an over-large tick would silently stop probing"
            )
        if self.min_interval_hours <= 0:
            raise ValueError(
                f"job '{self.name}': check_interval_seconds={interval}s requires "
                f"min_interval_hours > 0 (got {self.min_interval_hours}) — an "
                "interval <= 0 DISABLES the job in _is_due, so a fast tick on "
                "a disabled job would never run"
            )


class MaintenanceService:
    """Generic background service for running periodic maintenance tasks.

    The service runs in a background loop, checking if registered jobs are due
    based on their minimum interval. Whether a DUE job then waits for system
    idleness is PER JOB (:class:`IdlePolicy`): bounded/idempotent jobs run
    un-gated, and only the two jobs whose work contends with live traffic
    (the checkpoint reclaim and the VACUUM) consult the idle probe (no active
    jobs AND no active LLM requests) — and both carry a persisted
    ``max_staleness_hours`` escape hatch so they cannot starve forever.

    Usage:
        service = MaintenanceService(check_interval_minutes=15)
        service.set_job_queue_service(job_queue_service)
        service.set_request_registry(manager._request_registry._requests)
        service.register("my_job", min_interval_hours=1.0, execute_fn=my_coro)
        await service.start()
    """

    def __init__(self, check_interval_minutes: int = 15):
        """Initialize the maintenance service.

        Args:
            check_interval_minutes: How often to check if jobs are due (default: 15).
        """
        self._jobs: list[MaintenanceJob] = []
        self._check_interval = check_interval_minutes * 60
        self._task: asyncio.Task | None = None
        self._running = False
        # wi-4d1fa093 (2026-11-18): the process-start anchor. The
        # staleness guarantee falls back to it when a job has neither a
        # persisted last-success nor an in-memory ``last_run`` — so a
        # fresh install still gets its guaranteed eventual execution
        # (measured from boot), and never fires heavy work instantly.
        self._started_at = utcnow()
        # wi-4d1fa093: the persisted-state seam (last-success clock +
        # the per-job ``max_staleness_hours`` override). ``None`` means
        # no persistence — the service then behaves exactly as before
        # (in-memory clock only).
        self._state_store: "MaintenanceStateStore | None" = None

        # References for idle check
        self._job_queue_service: Any = None
        self._request_registry: dict | None = None
        # Phase 1 of the defer-seam bugfix (2026-06-30): the shared
        # ``has_active_non_deferred_work`` predicate replaces the
        # ``list_all_pending`` blind-spot in ``_is_idle`` so the gate sees
        # ``task`` rows (the unified work path) and not only ``JobItem``
        # rows. Wired in by ``set_task_repository``; ``None`` means the
        # task-table probe is skipped — matches the existing "missing
        # dependency ⇒ skip the check" pattern used by the other two
        # references above.
        self._task_repository: Any = None

    def register(
        self,
        name: str,
        min_interval_hours: float,
        execute_fn: Callable[[], Coroutine[Any, Any, None]],
        last_run: datetime | None = None,
        idle_policy: str | None = None,
        max_staleness_hours: float | None = None,
        check_interval_seconds: float | None = None,
    ) -> bool:
        """Register a maintenance job.

        Args:
            name: Unique name for the job.
            min_interval_hours: Minimum hours between job executions.
            execute_fn: Async callable to execute when job is due.
            last_run: Optional initial ``last_run`` timestamp. Pass this
                when the job's prior run time has been persisted
                elsewhere (e.g. project metadata KV) so the next
                execution does not fire immediately on restart. Defaults
                to ``None`` (job is due on first check, which matches
                the original "fresh-process" semantics).
            idle_policy: Optional explicit idle-gate policy
                (``IdlePolicy.IDLE_GATED`` / ``IdlePolicy.UN_GATED``).
                ``None`` (the default) resolves the policy from
                :data:`JOB_IDLE_POLICIES` by job name; a job name that
                is absent from that table is treated as
                ``IdlePolicy.IDLE_GATED`` (the conservative default).
            max_staleness_hours: Optional explicit anti-starvation
                guarantee (hours). ``None`` (the default) resolves the
                value from :data:`JOB_MAX_STALENESS_HOURS` by job name.
            check_interval_seconds: FAST-TICK LANE (§3.1 step 2) — an
                optional per-job own tick in seconds. ``None`` (the
                default for EVERY existing job) keeps the job on the
                main loop; a value ≥ :data:`MIN_CHECK_INTERVAL_SECONDS`
                gives the job a dedicated task spawned by :meth:`start`
                and excludes it from the main loop. Must be paired with
                ``min_interval_hours > 0`` (an interval <= 0 disables a
                job in ``_is_due``, so a fast tick on a disabled job
                could never run).

        Returns:
            ``True`` when the job was registered; ``False`` when the
            registration was REFUSED (a fast-interval job offered after
            :meth:`start` — its dedicated task can no longer be spawned,
            §3.1 step 9). The refusal is never silent: it logs ERROR
            with the job name and the reason. The 15 pre-existing call
            sites ignore the return, so their behaviour is unchanged.
        """
        # ── FAST-TICK VALIDATION (A1) ─────────────────────────────────
        # Reads the module global AT CALL TIME (never a captured
        # default) so a monkeypatched MIN_CHECK_INTERVAL_SECONDS is
        # honoured by the very next registration.
        if check_interval_seconds is not None:
            try:
                interval = float(check_interval_seconds)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"job '{name}': check_interval_seconds must be a number, "
                    f"got {check_interval_seconds!r}"
                ) from exc
            if not math.isfinite(interval):
                raise ValueError(
                    f"job '{name}': check_interval_seconds must be finite, "
                    f"got {interval!r}"
                )
            if interval < MIN_CHECK_INTERVAL_SECONDS:
                raise ValueError(
                    f"job '{name}': check_interval_seconds={interval}s is below "
                    f"MIN_CHECK_INTERVAL_SECONDS={MIN_CHECK_INTERVAL_SECONDS}s — "
                    "a sub-second fast tick would busy-loop the event loop"
                )
            if interval > MAX_CHECK_INTERVAL_SECONDS:
                raise ValueError(
                    f"job '{name}': check_interval_seconds={interval}s is above "
                    f"MAX_CHECK_INTERVAL_SECONDS={MAX_CHECK_INTERVAL_SECONDS}s — "
                    "an over-large tick would silently stop probing"
                )
            if min_interval_hours <= 0:
                raise ValueError(
                    f"job '{name}': check_interval_seconds={interval}s requires "
                    f"min_interval_hours > 0 (got {min_interval_hours}) — an "
                    "interval <= 0 DISABLES the job in _is_due"
                )

        # ── A4 — post-start registration of a fast job is REFUSED
        # VISIBLY (§3.1 step 9). The dedicated task is spawned ONLY in
        # start(); a fast job registered after start() would be skipped
        # by the main loop AND have no owning task — a job that could
        # never run. No job is registered; the caller may check False.
        if check_interval_seconds is not None and self._running:
            logger.error(
                "Maintenance registration REFUSED: job '%s' declares "
                "check_interval_seconds=%s but the service is already "
                "running — a post-start fast job has no owning task. "
                "Register fast jobs BEFORE start() (the manager does).",
                name,
                check_interval_seconds,
            )
            return False

        job = MaintenanceJob(
            name=name,
            min_interval_hours=min_interval_hours,
            last_run=last_run,
            execute_fn=execute_fn,
            idle_policy=(
                idle_policy
                if idle_policy is not None
                else JOB_IDLE_POLICIES.get(name, IdlePolicy.IDLE_GATED)
            ),
            max_staleness_hours=(
                max_staleness_hours
                if max_staleness_hours is not None
                else JOB_MAX_STALENESS_HOURS.get(name)
            ),
            check_interval_seconds=check_interval_seconds,
        )
        self._jobs.append(job)
        logger.debug("Registered maintenance job: %s (interval=%sh)", name, min_interval_hours)
        return True

    def set_state_store(self, store: "MaintenanceStateStore | None") -> None:
        """Wire the persisted-state seam (the restart-clock invariant).

        The store supplies the persisted last-success (hydrated at
        boot, so a daemon restart never resets the interval clock) and
        reads/writes the per-job ``max_staleness_hours`` override.

        Args:
            store: A :class:`MaintenanceStateStore` implementation, or
                ``None`` to disable persistence (in-memory clock only —
                the pre-2026-11-18 behaviour).
        """
        self._state_store = store

    def set_job_queue_service(self, service: Any) -> None:
        """Set the JobQueueService reference for idle checking.

        Args:
            service: The JobQueueService instance.
        """
        self._job_queue_service = service

    def set_request_registry(self, registry: dict) -> None:
        """Set the request registry reference for idle checking.

        The registry should be a dict-like object where len() > 0 indicates
        active requests.

        Args:
            registry: The request registry dict from ActiveRequestRegistry._requests.
        """
        self._request_registry = registry

    def set_task_repository(self, task_repository: Any) -> None:
        """Set the TaskRepository reference for the shared idle probe.

        Phase 1 of the defer-seam bugfix (2026-06-30, Category B):
        ``_is_idle`` used to call ``list_all_pending`` on the job-queue
        repository only, which never sees ``task`` rows. This setter wires
        the same ``TaskRepository.has_active_non_deferred_work`` predicate
        used by ``claim_pending_task`` so the maintenance idle gate and the
        worker pool's claim path share one definition of "non-deferred
        in-flight work" and can never disagree.

        Args:
            task_repository: The ``TaskRepository`` instance used to call
                ``has_active_non_deferred_work(None)`` for the system-wide
                task probe. Pass ``None`` to disable the task probe (the
                gate will then only see JobItems + active LLM requests).
        """
        self._task_repository = task_repository

    async def start(self) -> None:
        """Start the maintenance service background loop."""
        if self._running:
            logger.warning("Maintenance service already running")
            return

        self._running = True
        # wi-4d1fa093 (2026-11-18) — hydrate the persisted clock BEFORE
        # the first tick. THE RESTART-CLOCK INVARIANT: ``last_run``
        # used to live ONLY in the in-memory job dict, so every daemon
        # restart reset the clock (the freshly re-registered job looked
        # "never run" and its 24h interval restarted from zero — the
        # live 2026-11-14 artifact). The persisted last-success is now
        # the source of truth; the in-memory value is only its cache.
        #
        # Fail-soft: a hydration problem must never stop the service.
        try:
            await self.hydrate_persisted_state()
        except Exception as e:  # noqa: BLE001 — hydration MUST NOT break boot
            logger.warning(f"Maintenance state hydration failed: {e}")

        self._task = asyncio.create_task(self._loop())

        # ── FAST-TICK LANE (§3.1 step 7) ─────────────────────────────
        # One dedicated task per job that declared ``check_interval_seconds``.
        # Created AFTER the main-loop task above (unchanged, created FIRST).
        # NOTE: ``__init__`` is intentionally NOT touched (protected) — the
        # dict lives here, so a never-started service has no attribute and
        # ``stop()``/``job_metrics()`` read it through ``getattr``.
        self._job_tasks: dict[str, asyncio.Task] = {}
        self._job_spawn_errors: dict[str, str] = {}
        for fast_job in self._jobs:
            if fast_job.check_interval_seconds is None:
                continue
            try:
                self._job_tasks[fast_job.name] = asyncio.create_task(
                    self._job_loop(fast_job)
                )
                logger.info(
                    "Maintenance fast-tick task started for '%s' "
                    "(check_interval_seconds=%ss, initial delay=%ss)",
                    fast_job.name,
                    fast_job.check_interval_seconds,
                    FAST_TICK_INITIAL_DELAY_SECONDS,
                )
            except Exception as e:  # noqa: BLE001 — A3: a spawn failure is LOUD, never boot-fatal
                # ``manager.py`` awaits ``start()`` UNGUARDED: an exception
                # escaping here would abort boot for ALL 15 existing jobs.
                # A3: the failure is LOUD (this ERROR log + the ``spawn_error``
                # entry in ``job_metrics()``) and the job stays UNOWNED for
                # the process lifetime — it is skipped by the main loop and
                # retried only on the next start(); Leg B covers it as
                # redundant probing meanwhile.
                logger.error(
                    "Maintenance fast-tick task spawn FAILED for '%s': %s — "
                    "the job is UNOWNED for this process lifetime (no task "
                    "owns it; it is excluded from the main loop)",
                    fast_job.name,
                    e,
                )
                self._job_spawn_errors[fast_job.name] = str(e)

        logger.info("Maintenance service started")

    async def stop(self) -> None:
        """Stop the maintenance service and wait for the loop to exit."""
        if not self._running:
            return

        self._running = False

        # ── FAST-TICK LANE (§3.1 step 8 / B3, M5) ─────────────────────
        # Cancel the per-job fast-tick tasks BEFORE the main ``_task``
        # handling below (which is unchanged). The house swallow is
        # LOAD-BEARING: ``manager.stop()`` runs its shutdown steps in a
        # loop that catches ``Exception`` only — a stray
        # ``CancelledError`` escaping this method would skip
        # ``dispose_db_pools`` and every later shutdown step (a
        # stop-semantics change for EVERY job).
        for task in (getattr(self, "_job_tasks", None) or {}).values():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if getattr(self, "_job_tasks", None) is not None:
            self._job_tasks = {}

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        logger.info("Maintenance service stopped")

    async def _loop(self) -> None:
        """Main background loop that checks and runs pending jobs."""
        # Initial delay to let the system stabilize on startup. NOTE
        # (W2, v3 fix pass): this sleep is boot stabilization ONLY —
        # it is NOT the sweep-vs-first-tick ordering guarantee. That
        # ordering is structural: the maintenance boot sweep runs in
        # ``manager.initialize()`` immediately before ``start()`` (see
        # ``maintenance_boot_sweep.run_boot_sweep_with_retry``; pinned
        # in test_checkpoint_cleanup_job_wiring_pin.py).
        await asyncio.sleep(60)

        while self._running:
            try:
                await self._run_pending_jobs()
            except Exception as e:
                logger.error(f"Maintenance loop error: {e}")

            await asyncio.sleep(self._check_interval)

    async def _job_loop(self, job: MaintenanceJob) -> None:
        """FAST-TICK LANE (§3.1 step 6): the dedicated loop for ONE job
        that declared ``check_interval_seconds``.

        Discipline (A9): ``_is_due`` and ``_run_one`` live INSIDE the
        try; ``asyncio.sleep`` lives OUTSIDE it — a ``CancelledError``
        raised at the sleep await must never be swallowed by the
        ``except Exception`` (``stop()`` depends on its propagation,
        mutation M5). ``except Exception`` ONLY — CancelledError
        propagates. The tick reuses the SAME ``_is_due``/``_run_one``
        pair as the main loop (one service, one contract — not a
        second scheduler).
        """
        # A2 — the 30 s initial delay: the fast job's FIRST run must not
        # land seconds after the boot auto-test against a strained
        # dependency. Module-level constant (injectable clock, §6 A8).
        await asyncio.sleep(FAST_TICK_INITIAL_DELAY_SECONDS)

        while self._running:
            try:
                if self._is_due(job):
                    await self._run_one(job)
            except Exception as e:
                logger.error(
                    "Maintenance fast-tick job '%s' cycle failed: %s",
                    job.name,
                    e,
                )

            await asyncio.sleep(job.check_interval_seconds)

    async def _run_pending_jobs(self) -> None:
        """Check each job and run those that are due, subject to the job's own idle policy.

        The idle gate is now PER JOB (see :class:`IdlePolicy`):

        * an ``UN_GATED`` job runs on its own cadence — no idle probe
          at all (the pre-2026-11-18 behaviour starved EVERY job on a
          continuously busy nest);
        * an ``IDLE_GATED`` job keeps the idle probe, UNLESS its
          ``max_staleness_hours`` guarantee has been exceeded — the
          escape hatch that restores the guaranteed eventual execution
          for the two reclaim jobs (the checkpoint reclaim and the
          VACUUM), whose contention with live traffic is real.
        """
        for job in self._jobs:
            # ── FAST-TICK EXCLUSION (§3.1 step 5) ─────────────────────
            # A job with its own ``check_interval_seconds`` is owned by
            # its dedicated task (spawned in ``start()``) and NEVER runs
            # from the main loop. For every pre-existing job the field
            # is ``None``, so this branch is a no-op today.
            if job.check_interval_seconds is not None:
                continue

            if not self._is_due(job):
                continue

            await self._run_one(job)

    async def _run_one(self, job: MaintenanceJob) -> None:
        """Run ONE due job — the per-job body extracted from
        ``_run_pending_jobs`` (§3.1 step 4).

        The statements are the original per-job block with EXACTLY ONE
        token changed: the idle-gate ``continue`` became ``return``
        (inside a per-job helper, skipping THIS job means returning, not
        continuing the caller's loop). The invariance test (I1b,
        Stage 2) pins the substitution.
        """
        # ITEM 2 (review cycle 1): ``forced`` is computed ONLY for
        # idle-gated jobs. An override on an UN_GATED job is inert
        # (set_max_staleness_hours refuses it, and hydration skips
        # it) — but even if a stale attribute ever survived, the
        # policy conjunction below keeps the "despite a busy
        # system" line TRUTHFUL: it must never print for a job
        # that was never waiting on the gate.
        gated = job.idle_policy == IdlePolicy.IDLE_GATED
        forced = gated and self._is_stale(job)
        if gated and not forced:
            # ``_is_idle`` is async because it wraps a sync ``list_all_pending``
            # DB call in ``asyncio.to_thread`` to keep the event loop responsive
            # under SQLite WAL write contention.
            if not await self._is_idle():
                self._record_skip(job, "system not idle")
                return
        elif forced:
            logger.warning(
                "Maintenance job '%s' running despite a busy system: "
                "max_staleness_hours=%s exceeded (last_success_ts=%s) "
                "— the guaranteed-execution override fired",
                job.name,
                job.max_staleness_hours,
                (
                    job.last_success_ts.isoformat()
                    if job.last_success_ts is not None
                    else "never"
                ),
            )

        try:
            # Stamp the ATTEMPT before the call: a job that keeps
            # attempting (even failing) is not starved, so the
            # staleness escape hatch must not turn a persistently
            # failing job into an every-tick runner.
            job.last_attempt_ts = utcnow()
            await job.execute_fn()
            job.last_run = utcnow()
            job.last_success_ts = job.last_run
            job.consecutive_skips = 0
            logger.info(f"Maintenance job '{job.name}' completed successfully")
        except Exception as e:
            logger.error(f"Maintenance job '{job.name}' failed: {e}")
            # Don't update last_run — will retry next cycle

    def _is_stale(self, job: MaintenanceJob) -> bool:
        """Has this job exceeded its ``max_staleness_hours`` guarantee?

        The guarantee is the anti-starvation escape hatch: a job that
        has not even ATTEMPTED for longer than ``max_staleness_hours``
        runs EVEN when the system is busy. The reference clock is the
        last attempt (in memory), then the persisted last-success,
        then the in-memory ``last_run``, then the process-start anchor
        (so a fresh install gets its guaranteed execution measured
        from boot instead of firing heavy work instantly under load).

        The ATTEMPT clock comes first on purpose: a job that keeps
        attempting (even failing) is not starved, and the escape hatch
        must not turn a persistently failing job into an every-tick
        runner on a busy system.

        ``max_staleness_hours`` of ``None`` means "no guarantee"
        (⇒ never stale); a value ``<= 0`` disables the guarantee
        explicitly (the persisted override can set 0 to switch the
        escape hatch off for one job).
        """
        if job.max_staleness_hours is None or job.max_staleness_hours <= 0:
            return False
        reference = (
            job.last_attempt_ts
            or job.last_success_ts
            or job.last_run
            or self._started_at
        )
        elapsed_hours = (utcnow() - reference).total_seconds() / 3600
        return elapsed_hours >= job.max_staleness_hours

    def _record_skip(self, job: MaintenanceJob, reason: str) -> None:
        """Record one idle-gate skip (the skip-streak telemetry).

        The FIRST skip of a streak logs at WARNING (carrying the
        consecutive-skip count and the last-success timestamp); every
        LATER skip of the same streak logs at DEBUG — the streak itself
        is the signal, and an hour of identical WARNING lines would
        only dilute it. The counter resets on the next success.
        """
        job.consecutive_skips += 1
        last_success = (
            job.last_success_ts.isoformat()
            if job.last_success_ts is not None
            else "never"
        )
        if job.consecutive_skips == 1:
            logger.warning(
                "Maintenance job '%s' skipped (%s): consecutive_skips=1 "
                "last_success_ts=%s",
                job.name,
                reason,
                last_success,
            )
        else:
            logger.debug(
                "Maintenance job '%s' skipped (%s): consecutive_skips=%d "
                "last_success_ts=%s",
                job.name,
                reason,
                job.consecutive_skips,
                last_success,
            )

    def job_metrics(self) -> dict[str, dict[str, Any]]:
        """One metric block per registered job.

        ``last_success_ts`` (ISO-8601 UTC; ``None`` when the job has
        never succeeded) + ``consecutive_skips`` (the current idle-gate
        skip streak). This is the standing observability surface for
        the starvation class: a job whose ``consecutive_skips`` keeps
        climbing while ``last_success_ts`` stays old is starving.

        FAST-TICK (A3): a fast job whose dedicated task FAILED to spawn
        carries an extra ``spawn_error`` key (the exception text) — the
        job is unowned for the process lifetime and must be visible to
        the operator. Jobs without a spawn error keep the exact
        two-key block shape they always had.
        """
        spawn_errors = getattr(self, "_job_spawn_errors", None) or {}
        metrics: dict[str, dict[str, Any]] = {}
        for job in self._jobs:
            block: dict[str, Any] = {
                "last_success_ts": (
                    job.last_success_ts.isoformat()
                    if job.last_success_ts is not None
                    else None
                ),
                "consecutive_skips": job.consecutive_skips,
            }
            spawn_error = spawn_errors.get(job.name)
            if spawn_error is not None:
                block["spawn_error"] = spawn_error
            metrics[job.name] = block
        return metrics

    async def hydrate_persisted_state(self) -> None:
        """Hydrate the per-job clock + staleness override from storage.

        THE RESTART-CLOCK INVARIANT (wi-4d1fa093): ``last_run`` lived
        ONLY in the in-memory job dict, so a daemon restart reset the
        clock — the re-registered job looked "never run" and its
        interval restarted from zero. The persisted last-success (the
        ``maintenance_runs`` audit rows) is now the source of truth.

        The persisted ``max_staleness_hours`` override WINS over the
        built-in default (:data:`JOB_MAX_STALENESS_HOURS`).

        Fail-soft per job: a storage problem leaves that job's
        in-memory state untouched (it then behaves exactly as before
        this change).
        """
        store = self._state_store
        if store is None:
            return
        for job in self._jobs:
            try:
                last_success = await asyncio.to_thread(
                    store.load_last_success, job.name
                )
            except Exception as e:  # noqa: BLE001 — hydration MUST NOT break boot
                logger.warning(
                    f"Maintenance state hydration failed for "
                    f"{job.name} (last_success): {e}"
                )
                last_success = None
            if last_success is not None:
                job.last_success_ts = last_success
                # An explicitly seeded ``last_run`` (register(last_run=))
                # wins — it is a more specific signal than the audit row.
                if job.last_run is None:
                    job.last_run = last_success
            try:
                persisted = await asyncio.to_thread(
                    store.load_max_staleness_hours, job.name
                )
            except Exception as e:  # noqa: BLE001 — hydration MUST NOT break boot
                logger.warning(
                    f"Maintenance state hydration failed for "
                    f"{job.name} (max_staleness_hours): {e}"
                )
                persisted = None
            if persisted is not None:
                # ITEM 2 (review cycle 1): the staleness guarantee is
                # meaningful ONLY for an idle-gated job (it is the
                # escape hatch from a gate the job actually waits on).
                # Applying it to an UN_GATED job would be inert at
                # best — and, before the policy conjunction in
                # ``_run_pending_jobs``, could emit a false "despite a
                # busy system" line. The policy is therefore part of
                # the application predicate, not merely of the log.
                if job.idle_policy == IdlePolicy.IDLE_GATED:
                    job.max_staleness_hours = persisted
                else:
                    logger.debug(
                        "maintenance state hydration: ignoring a "
                        "persisted max_staleness_hours override for "
                        "un-gated job '%s' (inert by design)",
                        job.name,
                    )

    async def set_max_staleness_hours(
        self, job_name: str, hours: float | None
    ) -> bool:
        """Persist a ``max_staleness_hours`` override for one job.

        ``hours=None`` clears the override (the built-in default
        applies again); ``hours=0`` disables the guarantee for that
        job.

        Returns ``True`` only when the job exists AND the value was
        genuinely applied: with a store wired, the persisted override
        must have actually been written — a store-side raise (or a
        ``set_metadata`` that silently no-ops because the system
        project is absent) returns ``False`` and leaves the in-memory
        value untouched, rather than reporting a persistence that did
        not happen.

        The staleness guarantee is the escape hatch from the IDLE
        gate, so it is meaningful only for an ``IDLE_GATED`` job: an
        override targeting an ``UN_GATED`` job is refused (``False``,
        nothing persisted, nothing applied) rather than accepted as
        inert configuration that would later invite a false
        "running despite a busy system" log line.
        """
        job = next((j for j in self._jobs if j.name == job_name), None)
        if job is None:
            return False
        if job.idle_policy != IdlePolicy.IDLE_GATED:
            logger.warning(
                "Refusing max_staleness_hours override for '%s': the "
                "job is UN_GATED, so the staleness escape hatch is "
                "inert (nothing persisted, nothing applied)",
                job_name,
            )
            return False
        store = self._state_store
        if store is not None:
            try:
                await asyncio.to_thread(
                    store.save_max_staleness_hours, job_name, hours
                )
            except Exception as e:  # noqa: BLE001 — a failed write MUST NOT lie
                logger.warning(
                    f"Failed to persist max_staleness_hours for "
                    f"{job_name}: {e}"
                )
                return False
        job.max_staleness_hours = (
            hours
            if hours is not None
            else JOB_MAX_STALENESS_HOURS.get(job_name)
        )
        return True

    async def is_idle(self) -> bool:
        """Public idle probe — thin wrapper over :meth:`_is_idle`.

        Section 1 / AM-12: the ``MaintenanceApiService.execute()`` path
        needs the same system-wide idle signal the auto cycle uses to
        decide ``advisory: "system_busy"`` (the gate is advisory — a
        busy signal does NOT refuse an execute; see INV-12 in the
        plan). Wrapping the existing private method lets the API layer
        reuse the established ``_is_idle`` docblock (which documents
        the known blind-spots — ``list_all_pending`` sees only
        ``admission_state='queued'``; the predicate misses some
        in-flight paths).

        ``None`` returns from the inner probe (e.g. a missing
        ``_task_repository``) collapse to ``True`` (idle — no
        refusal). Same fail-soft semantics as the private method.

        NOTE (fix/idle-gate-recency, 2026-11-24): the private probe now
        fails CLOSED on an undeterminable idle state (a probe error ⇒
        "not idle"), so the exception branch here is reached only for an
        error raised OUTSIDE the probe itself. The advisory signal stays
        advisory either way — a busy signal does NOT refuse an execute.
        """
        try:
            return await self._is_idle()
        except Exception:  # noqa: BLE001 — probe MUST be best-effort
            return True

    def _is_due(self, job: MaintenanceJob) -> bool:
        """Check if a job is due to run.

        An interval of ``<= 0`` DISABLES the job (never due) — the
        documented emergency-stop knob
        (``PERSISTENCE_CHECKPOINT_CLEANUP_INTERVAL=0``, see
        ``docs/runbooks/checkpoint-blob-prune-restore.md`` §ROLLBACK)
        relies on this. The guard is the FIRST check, ABOVE the
        ``last_run is None`` branch, so a never-run disabled job does
        not fire on its first tick either (fix cycle 1, feature/
        blob-prune-default-on: pre-fix, ``0`` meant due-EVERY-tick —
        the "stop" knob was an accelerator).

        Args:
            job: The maintenance job to check.

        Returns:
            True only when the job is enabled (interval > 0) AND it has
            never run or enough time has elapsed since last run.
        """
        if job.min_interval_hours <= 0:
            return False

        if job.last_run is None:
            return True

        elapsed_hours = (utcnow() - job.last_run).total_seconds() / 3600
        return elapsed_hours >= job.min_interval_hours

    async def _is_idle(self) -> bool:
        """Check if the system is idle (no RECENT work).

        System is considered idle when ALL of the following hold:
        - No RECENT non-deferred tasks in PENDING or RUNNING status,
          system-wide (shared ``TaskRepository.has_active_non_deferred_work``
          predicate; also folded into ``claim_pending_task`` so the gate and
          the claim path never disagree — Phase 1 of the defer-seam bugfix,
          2026-06-30).
        - No RECENT JobItems with ``admission_state`` in ('queued', 'active')
          (covers the full admission lifecycle: work waiting to start AND
          work in-flight that holds the queue lock — ``list_all_pending``
          alone missed the 'active' bucket).
        - No active LLM requests in the request registry.

        **RECENCY-BOUNDED witness set (fix/idle-gate-recency,
        2026-11-24):** "idle" now means "no RECENT meaningful activity",
        not "no non-terminal row exists". The production path consults
        ``JobRepository.has_recent_active_work`` — the same work shapes
        (queued/active job rows on ANY queue, settled ``message`` mirrors
        of non-terminal instances, in-flight non-deferred tasks) but each
        witness only counts when the work item itself was created within
        the activity window (``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``,
        default 30 minutes, read per evaluation; ``0`` disables the bound
        and restores the pre-2026-11-24 unbounded semantics).

        WHY (measured on live ensemble_prod, 2026-11-23/24): the
        unbounded witness set was held forever by the nest's NORMAL SHAPE —
        always-on sessions whose settled mirrors and long-settled job rows
        never stop counting — so EVERY idle-gated sweep was starved (the
        background queue had not drained since 2026-11-14T17:44:35Z and the
        blueprint pending-lease reaper could never fire: it is registered
        without an ``idle_policy`` ⇒ ``IDLE_GATED``, and it carries no
        ``max_staleness_hours`` escape hatch).

        The legacy unbounded probes below are kept for the mock / partial
        wiring path (a non-``bool`` probe result ⇒ the legacy probes run).

        Fail-CLOSED: a probe error returns False (BUSY) — the safe
        direction for a gate that protects live work.

        Returns:
            True if system is idle and can run maintenance tasks.
        """
        # 0. RECENCY-BOUNDED busy probe (production path).
        #
        # fix/idle-gate-recency (2026-11-24): the probe that replaced the
        # unbounded witness set. It covers the job rows AND the task rows
        # in one query and is recency-bounded (a witness counts only when
        # the work item was created within the activity window).
        #
        # A non-``bool`` result means the repository is a test double
        # (a ``MagicMock`` returns a truthy Mock) — the legacy probes
        # below then decide, exactly as before this change.
        recency_probe_used = False
        if self._job_queue_service is not None:
            repo = getattr(self._job_queue_service, "_repository", None)
            if repo is not None and hasattr(repo, "has_recent_active_work"):
                try:
                    busy = await asyncio.to_thread(repo.has_recent_active_work)
                except Exception as e:
                    # FAIL-CLOSED on ambiguity: an undeterminable idle
                    # state must be treated as BUSY (the sweeps defer).
                    logger.warning(
                        f"Maintenance idle probe failed: {e} — failing "
                        "CLOSED (system treated as BUSY; sweeps defer)"
                    )
                    return False
                if isinstance(busy, bool):
                    recency_probe_used = True
                    if busy:
                        return False
        if not recency_probe_used:
            # The LEGACY unbounded probes (job defer-predicate + task
            # defer-predicate + queued/active JobItem probes). They run
            # ONLY when the recency-bounded probe above did not answer
            # (a test double / partial wiring). Running them in the
            # production path would re-introduce the starvation: they
            # treat the mere EXISTENCE of a non-terminal row as busy.
            #
            # 1. Check for active non-deferred tasks (system-wide).
            # This is the shared ``has_active_non_deferred_work`` predicate
            # used by ``claim_pending_task`` and other defer-queue call sites
            # — keeping the gate in sync with the claim path is the whole
            # point of the Phase 1 refactor (Category B in the bugfix plan).
            # Wrapped in ``asyncio.to_thread`` because the predicate is a sync
            # SQLModel/SQLAlchemy call that takes a connection from the engine
            # pool under SQLite WAL — same rationale as ``list_all_pending``
            # below. If ``_task_repository`` was never wired (e.g. partial
            # init or test setup that doesn't care about tasks), the probe is
            # skipped, matching the existing "missing dependency ⇒ skip the
            # check" pattern.
            #
            # Phase 2 (defer-queue idle gate, 2026-07-23): check both
            # work-tracking tables. The job predicate catches active admission
            # lifecycle rows, while the task predicate below catches active Tasks
            # that have no backing JobItem. A non-bool job result is ignored so a
            # loosely configured Mock cannot make the system look busy.
            if self._job_queue_service is not None:
                repo = getattr(self._job_queue_service, "_repository", None)
                if repo is not None and hasattr(repo, "has_active_non_deferred_work"):
                    try:
                        has_work = await asyncio.to_thread(
                            repo.has_active_non_deferred_work, None
                        )
                        if isinstance(has_work, bool) and has_work:
                            return False
                    except Exception as e:
                        logger.warning(
                            f"Failed to check job repository: has_active_non_deferred_work: {e}"
                        )
            if self._task_repository is not None:
                try:
                    has_work = await asyncio.to_thread(
                        self._task_repository.has_active_non_deferred_work, None
                    )
                    if has_work:
                        return False
                except Exception as e:
                    logger.warning(f"Failed to check task repository: {e}")

            # 2. Check for queued or active JobItems (queue-policy state).
            # ``list_all_pending`` only sees ``admission_state='queued'``;
            # ``find_processing_jobs`` only sees ``admission_state='active'``.
            # Both must be checked to cover the full admission lifecycle — a
            # job that has been claimed and is executing still holds the queue
            # lock and must keep the maintenance job from running. Each call
            # is wrapped in ``asyncio.to_thread`` so SQLite WAL write
            # contention cannot block the event loop. This loop runs every
            # ``check_interval_minutes`` (default 15); if a pending query
            # deadlocks the event loop, the entire daemon freezes — same
            # root cause as the ``notify_watchers`` / ``enqueue_message``
            # deadlock chain.
            #
            # ``len(...)`` is used for the truthiness check (not ``if x:``)
            # so the gate remains correct under ``MagicMock`` test doubles
            # that don't explicitly stub ``find_processing_jobs`` — a
            # bare ``MagicMock()`` is truthy via ``__bool__`` but reports
            # ``len() == 0`` via ``__len__``, matching the production
            # "empty list ⇒ idle" semantics. ``list_all_pending`` is already
            # explicitly stubbed by every test (``MagicMock(return_value=[])``)
            # so plain truthiness is safe for it.
            if self._job_queue_service is not None:
                try:
                    repo = self._job_queue_service._repository
                    pending = await asyncio.to_thread(repo.list_all_pending)
                    if pending:
                        return False
                    processing = await asyncio.to_thread(repo.find_processing_jobs)
                    if len(processing) > 0:
                        return False
                except Exception as e:
                    logger.warning(f"Failed to check job queue: {e}")

        # 3. Check for active LLM requests
        if self._request_registry is not None:
            if len(self._request_registry) > 0:
                return False

        return True


# ── Section 0b: persisted maintenance job state (wi-4d1fa093) ─────────
#
# The restart-clock invariant needs a persistence seam: the per-job
# last-success (hydrated from storage at boot) and the per-job
# ``max_staleness_hours`` override. The seam is deliberately narrow
# (three methods) so the unit pack can drive it with a fake, and the
# production implementation is backed by EXISTING storage surfaces
# only — ZERO new migrations.


class MaintenanceStateStore(Protocol):
    """Persistence seam for the per-job maintenance state.

    All methods are SYNCHRONOUS — the service calls them through
    ``asyncio.to_thread`` (the project-wide pattern for the sync
    SQLAlchemy repositories).
    """

    def load_last_success(self, job_name: str) -> datetime | None:
        """The persisted last SUCCESSFUL run of ``job_name``.

        ``None`` when the job has never succeeded (or has no persisted
        audit trail).
        """
        ...

    def load_max_staleness_hours(self, job_name: str) -> float | None:
        """The persisted ``max_staleness_hours`` override, or ``None``."""
        ...

    def save_max_staleness_hours(
        self, job_name: str, hours: float | None
    ) -> None:
        """Persist (or clear) the ``max_staleness_hours`` override."""
        ...


class DbMaintenanceStateStore:
    """The production state store — EXISTING storage surfaces only.

    * **last-success** → the ``maintenance_runs`` audit table (the
      Section-1 table; migration
      ``20260927_000001_create_maintenance_runs_table.sql``). Only the
      jobs that write Section-1 audit rows have a persisted
      last-success (:data:`JOB_MAINTENANCE_SECTIONS`); every other
      job falls back to the process-start anchor.
    * **max_staleness_hours** → the project-metadata KV
      (``maintenance.job_state`` on the system default project) — the
      SAME existing KV surface the blueprint daily scan uses for its
      persisted last-run (``blueprint_scan_last_run``).

    Both surfaces already exist: this class adds NO table, NO column
    and NO migration.

    Every method is fail-soft: a missing table, an absent project or
    a corrupt value degrades to "no persisted state" (never raises
    into the maintenance loop).
    """

    #: The project-metadata KV key holding the per-job state blob.
    KV_KEY = "maintenance.job_state"

    def __init__(
        self,
        engine: Engine | None = None,
        project_repository: Any = None,
        system_project_id: str | None = None,
    ) -> None:
        self._engine = engine
        self._project_repository = project_repository
        self._system_project_id = system_project_id or MAINTENANCE_SYSTEM_PROJECT_ID

    # ── last-success (maintenance_runs) ───────────────────────────

    def load_last_success(self, job_name: str) -> datetime | None:
        """The persisted last SUCCESSFUL run of ``job_name``.

        ``None`` when the job has never succeeded (or has no persisted
        audit trail).

        AM-9 kind semantics (the module convention —
        ``MaintenanceRunsRepository.latest_completed_for_section``):
        the persisted LAST SUCCESS is the latest ``succeeded`` row of a kind in
        ``{auto, manual_execute}``; **``manual_dry_run`` NEVER
        surfaces**. A dry run mutates nothing, so its ``succeeded``
        row must not hydrate as a success — otherwise a newer dry-run
        row would push the real last-success forward and delay the
        next auto reclaim by up to ``max_staleness_hours``. A real
        ``manual_execute`` IS a genuine run and counts alongside
        ``auto``.
        """
        section = JOB_MAINTENANCE_SECTIONS.get(job_name)
        if section is None or self._engine is None:
            return None
        try:
            with self._engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT completed_at FROM maintenance_runs "
                        "WHERE section = :section "
                        "AND status = 'succeeded' "
                        # AM-9: manual_dry_run NEVER surfaces (it
                        # mutates nothing — it is not a run).
                        "AND kind IN ('auto', 'manual_execute') "
                        "AND completed_at IS NOT NULL "
                        "ORDER BY completed_at DESC LIMIT 1"
                    ),
                    {"section": section},
                ).first()
        except Exception as e:  # noqa: BLE001 — a missing table is not fatal
            logger.warning(
                f"maintenance last-success lookup failed for "
                f"{job_name} (section={section}): {e}"
            )
            return None
        if row is None:
            return None
        return _parse_iso_utc(row[0])

    # ── max_staleness_hours override (project metadata KV) ────────

    def _read_state_blob(self) -> dict:
        if self._project_repository is None:
            return {}
        try:
            blob = self._project_repository.get_metadata(
                self._system_project_id, self.KV_KEY
            )
        except Exception as e:  # noqa: BLE001 — degrade to "no state"
            logger.warning(
                f"maintenance job-state KV read failed: {e}"
            )
            return {}
        return blob if isinstance(blob, dict) else {}

    def load_max_staleness_hours(self, job_name: str) -> float | None:
        blob = self._read_state_blob()
        entry = blob.get(job_name)
        if not isinstance(entry, dict):
            return None
        raw = entry.get("max_staleness_hours")
        if raw is None:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            logger.warning(
                f"maintenance job-state KV holds a non-numeric "
                f"max_staleness_hours for {job_name}: {raw!r}"
            )
            return None

    def save_max_staleness_hours(
        self, job_name: str, hours: float | None
    ) -> None:
        """Persist (or clear) the ``max_staleness_hours`` override.

        Raises when the write did NOT apply — a missing project
        repository, or a ``set_metadata`` that returned ``None`` (the
        system-default project row is absent, so nothing was written).
        The caller (:meth:`MaintenanceService.set_max_staleness_hours`)
        turns the raise into an honest ``False`` — a silently dropped
        override must never be reported as persisted.
        """
        if self._project_repository is None:
            raise RuntimeError(
                "no project repository wired — max_staleness_hours "
                "override not persisted"
            )
        blob = self._read_state_blob()
        entry = blob.get(job_name)
        if not isinstance(entry, dict):
            entry = {}
        if hours is None:
            entry.pop("max_staleness_hours", None)
        else:
            entry["max_staleness_hours"] = float(hours)
        blob[job_name] = entry
        try:
            result = self._project_repository.set_metadata(
                self._system_project_id, self.KV_KEY, blob
            )
        except Exception as e:  # noqa: BLE001 — a failed write is not fatal
            logger.warning(
                f"maintenance job-state KV write failed for "
                f"{job_name}: {e}"
            )
            raise
        if result is None:
            # ``set_metadata`` returns None when the system-default
            # project row is absent — the write was a silent no-op.
            raise RuntimeError(
                f"set_metadata returned None (system project "
                f"{self._system_project_id!r} absent) — override not "
                f"persisted"
            )


def _parse_iso_utc(raw: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp into an aware UTC datetime.

    Text ISO timestamps sort lexicographically (the repository
    convention), so a naive value is assumed to be UTC. An unparsable
    value degrades to ``None`` (never raises).
    """
    if raw is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


# ── Section 1: CheckpointCleanup summary shape ──────────────────────────────────
#
# T1.2/1.3 — Section 1 of the Maintenance Console surfaces structured
# summaries from each checkpoint-cleanup cycle. Two dataclasses carry
# the per-cycle numbers, plus a ``to_summary_dict`` that emits the
# FROZEN wire shape (plan-overview §2 — ``/status`` ``last_run.summary``
# block + the dry-run response shape; see INV-5 / AM-11).


@dataclass
class TerminalReapSummary:
    """One cycle's Op B2 (terminal-thread full reap) counters.

    Op B2 is the TIGHTER-age sibling of Op B: a terminal instance
    whose ``updated_at`` is older than the reap bound loses its whole
    CHECKPOINT FOOTPRINT (``checkpoints`` + ``checkpoint_writes`` +
    ``checkpoint_blobs`` for that thread) while its instance ROW and
    its conversation (``message_queue``) survive.

    The counters are the audit surface — a cycle that reaps nothing
    and a cycle that was switched off must be distinguishable from
    the row alone, so ``skipped_reason`` names the latter explicitly.
    """

    #: The age bound the cycle applied (hours).
    age_hours: int = 0
    #: The per-cycle batch bound the cycle applied (threads).
    batch_bound: int = 0
    #: Terminal instances past the bound (before the batch bound).
    candidates: int = 0
    #: Threads whose checkpoint footprint was reaped.
    reaped_threads: int = 0
    #: Candidates skipped because the instance was no longer terminal
    #: at the TOCTOU re-read (a revive landed between the listing and
    #: the delete).
    skipped_not_terminal: int = 0
    #: Candidates skipped because the instance is in a PINNED subtree.
    skipped_pinned: int = 0
    #: Per-candidate failures (never raised — the leg is isolated).
    errors: int = 0
    #: Why the leg did nothing at all (``None`` when it ran):
    #: ``"kill_switch"`` / ``"protected_set_unavailable"`` /
    #: ``"candidate_listing_failed"``.
    skipped_reason: str | None = None

    def to_summary_dict(self) -> dict[str, Any]:
        """The ``terminal_reap`` block of ``maintenance_runs.summary_json``."""
        return {
            "age_hours": self.age_hours,
            "batch_bound": self.batch_bound,
            "candidates": self.candidates,
            "reaped_threads": self.reaped_threads,
            "skipped_not_terminal": self.skipped_not_terminal,
            "skipped_pinned": self.skipped_pinned,
            "errors": self.errors,
            "skipped_reason": self.skipped_reason,
        }


@dataclass
class BackstopPruneSummary:
    """One backstop run's counters.

    The backstop is the ANTI-STARVATION path: a bounded per-thread
    prune + blob reclaim on a wall-clock cadence that does NOT consult
    the idle gate. It is deliberately SMALL per run (the pair budget)
    so that running it on a continuously busy nest stays cheap.
    """

    #: The pair budget this run applied.
    pair_budget: int = 0
    #: Pairs found over the retention cap (before the budget).
    excess_pairs: int = 0
    #: Pairs actually pruned this run.
    pruned_pairs: int = 0
    #: Checkpoint rows deleted this run.
    deleted_checkpoints: int = 0
    #: Write rows deleted this run.
    deleted_writes: int = 0
    #: Blob rows deleted this run.
    deleted_blobs: int = 0
    #: Bytes freed by the blob delete (the adapter's measured value).
    bytes_freed: int = 0
    #: Per-pair failures (never raised).
    errors: int = 0
    #: Why the run did nothing (``None`` when it ran):
    #: ``"kill_switch"`` / ``"pair_scan_failed"``.
    skipped_reason: str | None = None

    def to_summary_dict(self) -> dict[str, Any]:
        """The ``backstop`` block of ``maintenance_runs.summary_json``."""
        return {
            "pair_budget": self.pair_budget,
            "excess_pairs": self.excess_pairs,
            "pruned_pairs": self.pruned_pairs,
            "deleted_checkpoints": self.deleted_checkpoints,
            "deleted_writes": self.deleted_writes,
            "deleted_blobs": self.deleted_blobs,
            "bytes_freed": self.bytes_freed,
            "errors": self.errors,
            "skipped_reason": self.skipped_reason,
        }


@dataclass
class BlobBytesGuard:
    """The checkpoint_blobs BYTES guard of one maintenance cycle.

    THE SIGNAL IS BYTES, NOT DEAD TUPS: the bloat class this guard
    exists to surface is dead-tuple-BLIND (the measured incident:
    ``n_dead_tup`` = 0 on a relation carrying ~39.1GiB of TOAST).

    The guard ALERTS and COUNTS. It never reclaims — the space returns
    only via a rewrite (the escalation lane's decision), and the
    guard's promise is "relieve growth", never "return the space".
    """

    #: The measurement reached the server.
    ran: bool = False
    #: Why it did not run (``None`` when it ran): ``kill_switch`` /
    #: ``no_shared_engine`` / ``not_postgresql`` /
    #: ``engine_build_failed`` / ``query_failed``.
    skipped_reason: str | None = None
    #: The alert threshold the cycle applied (bytes).
    threshold_bytes: int = 0
    #: ``pg_total_relation_size`` of ``checkpoint_blobs`` (heap + TOAST
    #: + indexes).
    total_bytes: int = 0
    #: The heap alone.
    heap_bytes: int = 0
    #: The TOAST relation (``reltoastrelid``) — where the mass lives.
    toast_bytes: int = 0
    #: The total is ABOVE the threshold.
    over_threshold: bool = False
    #: The operator-visible alert was emitted this cycle.
    alerted: bool = False
    #: The measurement timestamp.
    captured_at: str = ""

    def to_summary_dict(self) -> dict[str, Any]:
        """The ``blob_bytes_guard`` block of ``maintenance_runs.summary_json``."""
        return {
            "ran": self.ran,
            "skipped_reason": self.skipped_reason,
            "threshold_bytes": self.threshold_bytes,
            "total_bytes": self.total_bytes,
            "heap_bytes": self.heap_bytes,
            "toast_bytes": self.toast_bytes,
            "over_threshold": self.over_threshold,
            "alerted": self.alerted,
            "captured_at": self.captured_at,
        }


@dataclass
class CheckpointRowPruneSummary:
    """Op D (per-thread retention) per-cycle counters.

    The fields populated depend on the cycle kind:

    * **destructive** (``run_checkpoint_prunes(destructive=True)`` /
      auto ``_prune_per_thread_checkpoints``): ``deleted_checkpoints`` +
      ``deleted_writes`` accumulate the actual DELETE return values.
    * **dry-run** (``run_checkpoint_prunes(destructive=False)``): the
      auto cycle never calls this path; the manual dry-run pre-computes
      ``would_delete_checkpoints`` + ``would_delete_writes`` from the
      adapter's read-only ``count_writes_excluding`` (T2b) plus the
      existing ``get_checkpoint_ids``-driven keep-set arithmetic.

    ``scanned_pairs`` (always populated; one extra read-only
    ``GROUP BY`` per cycle — see T1.4 rationale) lets the wire shape
    express ``scanned_pairs=12, excess_pairs=0`` consistently with the
    contract example.

    v3.2 projection (R-1): ``would_free_bytes_after_row_prune`` is the
    sum across the excess pairs of "blobs currently referenced but
    whose ONLY referencers are excess rows D will delete" (per-pair
    computed by ``count_blobs_referenced_only_by_excess``; skipped pairs
    contribute 0 per R-4). Pairs whose ``ids_to_keep`` is empty
    (max_per_thread=0 edge) contribute 0 — the loop never queries the
    adapter for them, matching the destructive arm's skip; they do NOT
    collapse to the pair's referenced-set total. Field is DRY-RUN ONLY
    — the destructive arm is out of
    scope (auto never calls this method; manual destructive execute
    computes the real reclaim at execute time, not at the dry-run).
    """

    backend: str = "postgres"
    scanned_pairs: int = 0            # len(find_all_thread_ns_pairs()) — ALL groups
    excess_pairs: int = 0             # len(find_excess_checkpoint_groups(N))
    deleted_checkpoints: int = 0      # destructive: sum(delete_checkpoints_excluding)
    deleted_writes: int = 0           # destructive: sum(delete_writes_excluding)
    would_delete_checkpoints: int = 0 # dry-run: sum(cnt - N) per excess pair
    would_delete_writes: int = 0      # dry-run: sum(count_writes_excluding) (T2b)
    would_free_bytes_after_row_prune: int = 0  # [v3.2 R-1] dry-run projection only
    # ── Track-1 item 4: the version census (PRE-prune readings) ─────
    # ``max_versions`` — the largest version count any single
    # ``(thread_id, checkpoint_ns)`` pair held when this pass scanned
    # it. It is derived from the SAME ``find_all_thread_ns_pairs``
    # GROUP BY the prune already runs (no second scan) and is a
    # PRE-prune reading: the pressure this cycle is about to relieve (a
    # post-prune reading would be the cap by construction). It rides
    # the run summary's ``version_census`` block — NOT the frozen
    # ``to_summary_dict`` wire shape below. The census' ``excess_pairs``
    # is this summary's OWN ``excess_pairs`` (the canonical count of
    # pairs over the retention cap).
    max_versions: int = 0

    def to_summary_dict(self) -> dict[str, Any]:
        """The FROZEN ``checkpoint_rows`` + ``writes`` blocks of a cycle summary.

        Matches the contract v3 example in plan-overview §2:
        ``{"checkpoint_rows": {"scanned_pairs", "deleted", "excess_pairs"},
        "writes": {"deleted"}}`` — ONE shape. Flavor variation on the
        summary wire lives ONLY inside the ``blobs`` block (dual-flavor
        keys, AM-11): ``/status.last_run`` never contains
        ``manual_dry_run`` rows (AM-9), and the auto cycle's Op D is
        always destructive — so ``deleted`` is the actual delete count
        on every row that surfaces through this shape. The manual
        dry-run response (§3 ``would_delete`` block) is composed by
        ``MaintenanceApiService`` directly from the
        ``would_delete_*`` fields above — NOT through this method.

        EXCLUSION: ``would_free_bytes_after_row_prune`` lives on this
        dataclass but is NOT part of this frozen summary shape — it is
        consumed ONLY by the ``MaintenanceApiService`` manual dry-run
        wire composer (the §3 projection fields).
        """
        return {
            "checkpoint_rows": {
                "scanned_pairs": self.scanned_pairs,
                "deleted": self.deleted_checkpoints,
                "excess_pairs": self.excess_pairs,
            },
            "writes": {"deleted": self.deleted_writes},
        }


# ── VACUUM FULL escalation (maintenance-tabs-vacuum, MANUAL-ONLY) ───────────────

# The FULL phase targets EXACTLY the three checkpoint tables, in this
# order (decisions.md §D-7.5 — the tables the cleanup deletes from;
# test-plan.md §2.3 test_vacuum_full_true_runs_full_on_three_tables).
_VACUUM_FULL_TABLES: tuple[str, ...] = (
    "checkpoints",
    "checkpoint_writes",
    "checkpoint_blobs",
)

# Headroom pre-flight SQL (task 2.9, Plan Review B3 re-spec). The
# prior draft's pg_stat_file()/pg_tablespace_size() mechanism was
# infeasible (directory-entry size / space-USED respectively — the
# check would silently always-pass). This resolves the tablespace
# PATH (reltablespace=0 → pg_default → empty string → the data
# directory) and stats it daemon-side.
_VACUUM_FULL_TABLESPACE_PATH_SQL = (
    "SELECT COALESCE("
    "pg_tablespace_location("
    "  (SELECT reltablespace FROM pg_class"
    "   WHERE oid = 'checkpoints'::regclass)), "
    "pg_tablespace_location("
    "  (SELECT oid FROM pg_tablespace WHERE spcname = 'pg_default'))"
    ") AS tablespace_path"
)
_VACUUM_FULL_DATA_DIRECTORY_SQL = "SHOW data_directory"
# One round-trip: summed relation size of the 3 FULL tables.
_VACUUM_FULL_TABLE_BYTES_SQL = (
    "SELECT COALESCE(SUM(pg_relation_size(c.oid)), 0) FROM pg_class c "
    "WHERE c.oid IN ('checkpoints'::regclass, "
    "'checkpoint_writes'::regclass, 'checkpoint_blobs'::regclass)"
)


class _HeadroomOutcome(NamedTuple):
    """Result of the VACUUM FULL free-space headroom pre-flight.

    ``skipped=True`` (degrade-to-skip) carries ``None`` free/required
    and NEVER refuses — the check is informational when unavailable;
    the residual ENOSPC path (task 2.11) is the only safety net then.
    """

    skipped: bool
    free_bytes: int | None
    required_bytes: int | None
    tables_bytes: int | None
    refuse: bool


# The single degrade-to-skip shape all five skip-return sites share
# (tidier pass T2): ``skipped=True`` + ``refuse=False`` + everything
# else ``None``. ``_HeadroomOutcome`` is an immutable NamedTuple, so a
# module-level instance is safe to return from every site. The ONE
# variant site (statvfs succeeded, then the table-size query failed)
# uses ``_SKIP_OUTCOME._replace(free_bytes=free_bytes)`` so the
# measured free bytes ride the same shape.
_SKIP_OUTCOME = _HeadroomOutcome(
    skipped=True,
    free_bytes=None,
    required_bytes=None,
    tables_bytes=None,
    refuse=False,
)


@dataclass
class VacuumFullResult:
    """Merged result of the manual-only VACUUM FULL escalation phase.

    The SINGLE source of truth for the FULL-phase result (task 2.7,
    Plan Review 2026-10-12 B4): 3 base fields + 5 optional
    refusal/headroom fields. ``to_summary_dict()`` emits EXACTLY
    those 8 keys in canonical order (explicit dict literal in field
    order — NOT ``dataclasses.asdict``, whose order is
    implementation-observed rather than contractual); the audit row's
    ``summary_json.vacuum_full`` and the poll response carry it.

    Escalated      → escalated=True, vacuumed_tables populated,
                     refusal_reason=None.
    Refused        → escalated=False, refusal_reason set (one of
                     ``"insufficient_free_space"`` /
                     ``"headroom_check_unavailable"``), free/required
                     populated (refuse) or None (unavailable), ZERO
                     VACUUM FULL issued.
    Degrade-to-skip → escalated=True (FULL proceeds), refusal_reason
                     None, headroom_check_skipped=True.
    No-op          → escalated=False, vacuumed_tables=(),
                     duration_ms=0, everything else default.
    """

    vacuumed_tables: tuple[str, ...] = ()
    duration_ms: int = 0
    bytes_reclaimed: int | None = None
    escalated: bool = False
    refusal_reason: str | None = None
    free_bytes: int | None = None
    required_bytes: int | None = None
    headroom_check_skipped: bool = False

    def to_summary_dict(self) -> dict[str, Any]:
        """The canonical 8-key wire shape (order is load-bearing —
        N2': the audit-row ``summary_json.vacuum_full`` consumers
        detect missing fields positionally)."""
        return {
            "vacuumed_tables": list(self.vacuumed_tables),
            "duration_ms": self.duration_ms,
            "bytes_reclaimed": self.bytes_reclaimed,
            "escalated": self.escalated,
            "refusal_reason": self.refusal_reason,
            "free_bytes": self.free_bytes,
            "required_bytes": self.required_bytes,
            "headroom_check_skipped": self.headroom_check_skipped,
        }


# ── Version census (plan Track-1 item 4) ─────────────────────────────────────
#
# The census answers the question the maintenance LOG cannot answer
# reliably: how much retention pressure is on the checkpoint store, and
# where does its storage mass live?
#
# WHY IT LANDS IN ``maintenance_runs.summary_json``: the maintenance
# cycle's own "Skipping <job>: system not idle" line WAS logger.DEBUG
# — invisible at prod INFO — so a grep-based starvation audit was a
# FALSE-NEGATIVE channel (the Phase-2 audit's finding). That line is
# logger.INFO since plan Track-1 item 8, so the log channel works
# again — but the audit row REMAINS the reliable channel: it is written
# on EVERY terminal cycle and is queryable after the fact.
#
# HONESTY — what each number is:
#
# * ``max_versions`` / ``excess_pairs`` / ``scanned_pairs`` — PRE-prune
#   readings (the pressure the cycle just relieved). They are derived
#   from the prune pass' OWN ``find_all_thread_ns_pairs`` GROUP BY (no
#   second scan): the adapter already returns the per-pair version
#   count. A post-prune reading would be the retention cap by
#   construction and would say nothing.
# * ``blob_bytes_by_channel`` / ``blob_bytes_total`` / ``blob_rows`` —
#   POST-prune readings: the LIVE storage mass, the number the
#   read-amplification audit measured (the ``messages`` channel carried
#   ~99.6 % of the bytes). The byte figure is the STORED size
#   (``pg_column_size`` — no detoasting, so the census stays cheap on a
#   multi-GB table).
# * ``version_threshold`` — the retention cap the excess count was
#   measured against (the shipped keep-3 policy; the operator-tunable
#   ``checkpoint_max_per_thread``).


@dataclass
class CheckpointVersionCensus:
    """One maintenance cycle's checkpoint version census."""

    #: The census ran (the version part is always available once the
    #: cycle reached the census point).
    ran: bool = False
    #: WHY the per-channel blob breakdown is missing (``None`` when it
    #: was taken): ``no_shared_engine`` / ``not_postgresql`` /
    #: ``engine_build_failed`` / ``query_failed`` — the reasons the
    #: blob-byte census itself reports when it could not run — plus
    #: ``census_failed``, the reason THIS census records when the
    #: collection RAISED (the census wrapper caught the exception; the
    #: breakdown is unavailable, NOT zero).
    blob_skipped_reason: str | None = None
    backend: str = "postgres"
    max_versions: int = 0
    excess_pairs: int = 0
    version_threshold: int = 0
    scanned_pairs: int = 0
    blob_rows: int = 0
    blob_bytes_total: int = 0
    blob_bytes_by_channel: dict[str, int] = field(default_factory=dict)
    captured_at: str = ""

    def to_summary_dict(self) -> dict[str, Any]:
        """The census block of ``maintenance_runs.summary_json``."""
        return {
            "ran": self.ran,
            "blob_skipped_reason": self.blob_skipped_reason,
            "backend": self.backend,
            "max_versions": self.max_versions,
            "excess_pairs": self.excess_pairs,
            "version_threshold": self.version_threshold,
            "scanned_pairs": self.scanned_pairs,
            "blob_rows": self.blob_rows,
            "blob_bytes_total": self.blob_bytes_total,
            "blob_bytes_by_channel": dict(self.blob_bytes_by_channel),
            "captured_at": self.captured_at,
        }


@dataclass
class CheckpointRunResult:
    """One checkpoint-cleanup cycle result — wires into the audit table.

    T1.3 — assembled by ``CheckpointCleanupJob.run_checkpoint_prunes``
    (manual entry point) and by ``CheckpointCleanupJob.execute``
    (auto-cycle summary assembly). ``to_summary_dict`` emits the FROZEN
    wire shape for ``maintenance_runs.summary_json`` and ``/status``
    ``last_run.summary`` (plan-overview §2): exactly
    ``{checkpoint_rows, writes, blobs, duration_ms}`` — flavor
    variation lives ONLY inside the ``blobs`` block (dual-flavor keys,
    AM-11); there is NO top-level ``skipped_truncated`` (the §2 example
    carries it inside ``blobs`` only).

    Track-1 item 4 — the ADDITIVE ``version_census`` block. The
    census answers the retention-pressure question the maintenance LOG
    cannot: the cycle's own skip line is DEBUG (a grep-based audit is
    a FALSE-NEGATIVE channel) and the Phase-2 audit named
    ``maintenance_runs.summary_json`` as THE reliable observability
    channel. The block is ADDITIVE (no existing key is renamed or
    removed) and is present only when the cycle actually took a census
    — its own ``ran`` / ``blob_skipped_reason`` fields say which.
    """

    rows: CheckpointRowPruneSummary = field(default_factory=CheckpointRowPruneSummary)
    blobs: BlobPruneSummary = field(default_factory=BlobPruneSummary)
    duration_ms: int = 0
    skipped_truncated: bool = False   # [AM-10/AM-15] 1000-entry cap fired
    # v1.1 — the FULL-phase block rides the result ONLY when the
    # manual escalation was requested (refusals included — the
    # operator sees WHY no FULL ran). ``None`` (auto cycle, dry-run,
    # non-escalated manual runs) keeps the FROZEN wire shape.
    vacuum_full: VacuumFullResult | None = None
    # Track-1 item 4 — the version census block (see the class
    # docstring). ``None`` ⇒ the cycle took no census (the key is
    # absent from the summary — an absent census is NOT a zero census).
    version_census: "CheckpointVersionCensus | None" = None
    # SCOPE (c) — the Op B2 (terminal-thread full reap) block. ADDITIVE
    # (no existing key is renamed or removed). ``None`` ⇒ the cycle
    # took no terminal reap (the key is absent from the summary).
    terminal_reap: "TerminalReapSummary | None" = None
    # ITEM 2 (SCOPE (c)) — the checkpoint_blobs BYTES guard block.
    # ADDITIVE. ``None`` ⇒ the cycle took no measurement (the key is
    # absent from the summary).
    blob_bytes_guard: "BlobBytesGuard | None" = None

    def to_summary_dict(self) -> dict[str, Any]:
        """The FROZEN wire shape (plan-overview §2 — last_run.summary)."""
        rows_dict = self.rows.to_summary_dict()
        blobs_dict = self.blobs.to_summary_blobs_dict()
        # skipped_truncated inside the blobs block is the canonical flag;
        # the dataclass-level field is the same signal pre-serialization
        # (kept for the dry-run wire composer in MaintenanceApiService).
        summary: dict[str, Any] = {
            **rows_dict,
            "blobs": blobs_dict,
            "duration_ms": self.duration_ms,
        }
        if self.vacuum_full is not None:
            # v1.1 — additive 5th key, manual-escalated runs only
            # (the auto-cycle FROZEN 4-key shape is untouched).
            summary["vacuum_full"] = self.vacuum_full.to_summary_dict()
        if self.version_census is not None:
            # Track-1 item 4 — additive 5th/6th key, every cycle that
            # took a census. Additive only: no existing key is renamed
            # or removed.
            summary["version_census"] = self.version_census.to_summary_dict()
        if self.terminal_reap is not None:
            # SCOPE (c) — additive key: the Op B2 (terminal-thread full
            # reap) counters. An absent block means the cycle took no
            # reap; a present block with ``skipped_reason`` names why.
            summary["terminal_reap"] = self.terminal_reap.to_summary_dict()
        if self.blob_bytes_guard is not None:
            # ITEM 2 (SCOPE (c)) — additive key: the checkpoint_blobs
            # BYTES guard. The occupancy signal is bytes, NOT dead
            # tuples (the bloat class is dead-tuple-blind).
            summary["blob_bytes_guard"] = (
                self.blob_bytes_guard.to_summary_dict()
            )
        return summary


class CheckpointCleanupJob:
    """Job that cleans up orphaned and expired checkpoint data.

    This job runs 5 cleanup operations in sequence:
    (A) Delete checkpoint threads with no matching instance (orphans)
    (B) Delete checkpoint data for expired terminal instances
    (C) Enforce max_instance_history cap on terminal instances
    (D) Prune per-thread checkpoints to ``config.checkpoint_max_per_thread``
    (E) Reference-aware checkpoint_blobs prune (Phase 1 C3 — destructive
        by default since v0.20.0; the auto cycle and the manual
        ``/execute`` endpoint invoke it without an opt-in; only the
        manual preview ``/dry-run`` opts out via ``destructive=False``.
        PostgreSQL-only, isolated so blob-bucket failures can never
        affect A-D)

    Error Handling:
    - Each operation is wrapped in its own try/except.
    - A failure in one operation does NOT prevent subsequent operations.
    - The job's execute() method catches all operation failures internally.

    Thread Safety:
    - All database access is delegated to the CheckpointerAdapter. The SQLite
      implementation of the adapter wraps its operations in
      AsyncSqliteSaver's lock and uses its existing connection, preserving
      the same thread-safety contract as direct access.
    """

    def __init__(
        self,
        config: PersistenceConfig,
        checkpointer: CheckpointerAdapter,
        instance_repo: SQLModelInstanceRepository,
        on_instance_deleted: Callable[[str], None] | None = None,
        ui_prefs_repo: InstanceUiPrefsRepository | None = None,
        message_metadata_repo: MessageMetadataRepository | None = None,
        run_lock: "MaintenanceRunLock | None" = None,
        runs_repo: "MaintenanceRunsRepository | None" = None,
        shared_engine: Engine | None = None,
    ):
        """Initialize the checkpoint cleanup job.

        Args:
            config: PersistenceConfig with checkpoint_ttl_hours, max_instance_history.
            checkpointer: A CheckpointerAdapter wrapping the underlying saver.
                Use checkpointer.adelete_thread() for whole-thread deletions
                (Ops A-C) and the partial-pruning methods for Op D.
            instance_repo: Instance repository for querying instance data.
            on_instance_deleted: Optional callback invoked after BOTH checkpoint
                cleanup AND instance record deletion succeed for an instance.
                Used to release in-memory state (graph, tasks, request registry)
                in InstanceManager without creating a circular dependency.
                Signature: takes instance_id, returns None.
            ui_prefs_repo: Optional UI-prefs repository. When provided, the
                cleanup job excludes any terminal instance whose tree root
                (or any descendant of it) is currently pinned from TTL-based
                and history-cap cleanup (Operations B and C). The set of
                protected IDs is the union of every pinned instance's tree
                root's full subtree — a pinned child resolves up to its root
                and the entire sibling + descendant tree becomes protected.
                ``None`` (the default) disables protection so the job runs in
                backward-compatible mode for callers that have not wired the
                UI-prefs repo. New code should pass this as a keyword argument.
            message_metadata_repo: Optional SYNC ``message_metadata`` side-table
                repository (T5.19 — merge precondition, architect §3). When
                provided, ``_cleanup_instance`` prunes the cleaned instance's
                side-table rows (AFTER ``adelete_thread``, BEFORE the
                in-memory callback) so the table does not grow without bound;
                the prune is never-raise — a prune failure is logged as a
                WARNING and tolerated (orphaned rows never join the read
                path). ``None`` (the default) skips the prune, preserving the
                backward-compatible behavior for existing constructors.
            run_lock: Optional :class:`MaintenanceRunLock` (T3 / AM-4).
                When wired, the auto ``execute()`` participates in the
                single-flight gate: if the lock is held at cycle start
                (by a manual dry-run or execute), the auto cycle
                non-raising-skips + re-arms ``job.last_run`` + DEBUGs
                the in-flight run_id (no ops, NO row — AM-6).
                ``None`` (default) preserves today's exact behavior
                (no gate, no audit row written).
            runs_repo: Optional :class:`MaintenanceRunsRepository` (T4 /
                AM-15). When wired, the auto ``execute()`` writes a
                ``maintenance_runs`` row (kind='auto', triggered_by='system')
                whose lifecycle is ``running → succeeded|failed|interrupted``
                and whose terminal summary carries the
                :class:`CheckpointRunResult.to_summary_dict` payload. ``None``
                (default) preserves today's exact behavior (no row written).
        """
        self._config = config
        self._checkpointer = checkpointer
        self._instance_repo = instance_repo
        self._on_instance_deleted = on_instance_deleted
        self._ui_prefs_repo = ui_prefs_repo
        self._message_metadata_repo = message_metadata_repo
        # T3 — optional gate / audit kwargs. ``None`` = legacy unwired
        # path; both kwargs default ``None`` so existing unit tests that
        # construct the job unwired (and the pre-T3 existing wiring-pin
        # test) stay green — the kwargs are OPTIONAL, behavior on
        # ``None`` is byte-identical to pre-T3.
        self._run_lock = run_lock
        self._runs_repo = runs_repo
        # v1.1 — the shared engine (manager-wired) is the URL source
        # for the MANUAL-ONLY VACUUM FULL escalation engine (task
        # 2.10). ``None`` (legacy unwired constructors / the auto
        # cycle's construction shape in tests) leaves the escalation
        # unavailable — the FULL arm refuses with
        # ``headroom_check_unavailable``; the auto execute() NEVER
        # reaches it structurally (AST pins F1 i-iv).
        self._shared_engine = shared_engine

    async def execute(self) -> None:
        """Run all 5 checkpoint cleanup operations.

        Each operation runs independently with its own error handling.
        Failures are logged but do not prevent subsequent operations.

        P1 (phase1-plan.md T6, C11): emits the
        ``pinned_subtree_terminal_count`` metric once per maintenance
        tick (sum of terminal descendant counts across every pinned
        root). Makes the polarity change from transient
        ``get_tree_ids`` to permanent ``get_cascade_tree_ids`` observable
        — terminal descendants under pinned roots are now protected from
        TTL purge, and the operator can verify the new behavior is in
        effect without diffing the DB.

        T1.8 / T3 — the auto cycle captures Op D + Op E into a
        :class:`CheckpointRunResult` (ops A–C remain log-only; not in
        the contract shape) and hands it to the auto run-row write.
        The RETURN TYPE stays ``-> None`` (callers at
        ``MaintenanceService._run_pending_jobs`` ignore returns; no
        signature ripple — plan T1.8).

        Single-flight (T3 / AM-4): when ``_run_lock`` is wired, the
        lock is acquired BEFORE the conditional INSERT and released in
        ``finally``. The auto call site passes no kwargs to the blob
        arm (lands on the ``destructive=True`` default — the
        unconditional destructive prune is the auto cycle's behavior
        since feature/blob-prune-default-on retired the env-flag gate;
        INV-1 / INV-9 — the destructive ``if not destructive: ...
        continue`` guard structurally contains the dry-run SELECT-only
        arm, NOT the other way around). The lock-holder LOSES path
        (no ops, NO row, DEBUG with the in-flight run_id,
        ``job.last_run`` updated by the caller to re-arm the interval
        — the skip is non-raising)
        is the AM-4 / Focus Area 6 non-raising skip path. An INSERT
        CONFLICT on the partial unique index (the two-dev-daemons-
        on-shared-PG class, AM-5) takes the same skip path — the DB
        claim is the real gate; another daemon's run is in flight.
        """
        # Lazy imports (why: ``maintenance_run_lock`` and the
        # ``maintenance_runs`` models live on the same import graph as
        # the manager; keeping them function-local keeps THIS module
        # importable during early boot / conftest mock teardown without
        # pulling the repository layer at module import time. The
        # checkpoint_prune/timestamps imports are call-frequency
        # trivial but stay lazy for the same cold-import-cycle reason —
        # see daemon/config.py→services cold-import cycle precedent).
        from daemon.services.maintenance_run_identity import new_maintenance_run_id
        from daemon.services.timestamps import now_utc_iso
        from daemon.services.maintenance_run_lock import MaintenanceRunContext

        logger.info("Starting checkpoint cleanup job")

        # T3 — auto single-flight gate, step 1 (the in-process lock).
        # ``acquire`` is FAIL-FAST (returns ``False`` immediately when
        # held — no await-queueing). The skip is NON-RAISING so the
        # caller (MaintenanceService._run_pending_jobs) stamps
        # ``job.last_run`` on this branch too, re-arming the interval.
        ctx: MaintenanceRunContext | None = None
        if self._run_lock is not None:
            ctx = MaintenanceRunContext(
                run_id=new_maintenance_run_id(),
                kind="auto",
                started_at=now_utc_iso(),
                triggered_by="system",
            )
            if not await self._run_lock.acquire(ctx):
                in_flight_id = (
                    self._run_lock.in_flight.run_id
                    if self._run_lock.in_flight is not None
                    else "unknown"
                )
                logger.debug(
                    "checkpoint_cleanup skipped: maintenance run %s in flight",
                    in_flight_id,
                )
                return

        # P1 metric emit (C11). Computed once per tick; summed across
        # pinned roots. Stays a single INFO line so log-asserting tests
        # can pin the count without scraping the protected-set structure.
        pinned_terminal_count = self._compute_pinned_subtree_terminal_count()
        if pinned_terminal_count > 0 or self._ui_prefs_repo is not None:
            logger.info(
                "pinned_subtree_terminal_count=%d (sum of terminal "
                "descendants under pinned roots; P1 polarity change "
                "now visible)",
                pinned_terminal_count,
            )

        # T3 — single-flight gate, step 2: the conditional INSERT (the
        # DB-side claim, AM-5). The lock is held, so an in-process
        # conflict is impossible; a CONFLICT here means another daemon
        # shares this PG and owns the lane → same non-raising skip path
        # (no ops, NO row, DEBUG names the in-flight run).
        if self._runs_repo is not None and ctx is not None:
            # Lazy import (why: SQLModel repository model — avoids a
            # module-level daemon.repositories import in the hot
            # services graph; same cold-import-cycle rationale as the
            # block above).
            from daemon.repositories.maintenance_runs.models import MaintenanceRun

            inserted = True
            try:
                inserted = self._runs_repo.insert(
                    MaintenanceRun(
                        run_id=ctx.run_id,
                        section="checkpoint-cleanup",
                        kind=ctx.kind,
                        started_at=ctx.started_at,
                        status="running",
                        triggered_by=ctx.triggered_by,
                        env_flags_json={
                            # Auto cycle: destructive is the unconditional
                            # default since feature/blob-prune-default-on.
                            # The audit row records the kwarg value the
                            # cycle ran with (always True here — the auto
                            # cycle never opts out); the previous
                            # dual-arm env-state fields are gone.
                            "destructive": True,
                        },
                    )
                )
            except Exception as e:
                # Audit-table availability must not gate the auto cycle
                # (INV-1 spirit): log + continue WITHOUT the audit row.
                # [tidier fix pass] exception class + exc_info — the
                # fail-soft stance is unchanged, but the audit-write
                # failure class must be diagnosable from the log alone.
                logger.warning(
                    f"maintenance_runs insert failed (auto run_id="
                    f"{ctx.run_id}): {type(e).__name__}: {e}; "
                    f"continuing without audit row",
                    exc_info=True,
                )
            if not inserted:
                in_flight = self._runs_repo.get_running("checkpoint-cleanup")
                logger.debug(
                    "checkpoint_cleanup skipped: DB claim held by run %s "
                    "(started %s)",
                    in_flight.run_id if in_flight else "unknown",
                    in_flight.started_at if in_flight else "unknown",
                )
                if self._run_lock is not None:
                    self._run_lock.release()
                return

        try:
            # Operation A: Cleanup orphaned threads. The returned count
            # (threads whose checkpoint rows were deleted) feeds the
            # post-prune ANALYZE gate below — an orphaned thread always
            # removes at least one ``checkpoints`` row.
            orphans_deleted = await self._cleanup_orphaned_threads()

            # Operation B: Cleanup expired terminal instances
            await self._cleanup_expired_terminal()

            # Operation B2 (SCOPE (c), 2026-11-24): the terminal-thread
            # FULL reap — the TIGHTER-age sibling of Op B. It closes the
            # measured escape (the churn class = the MOST RECENT rows,
            # which every age-ordered leg treats as "too recent"): a
            # terminal instance past the (default 24h) bound loses its
            # whole checkpoint footprint — checkpoints + writes + blobs
            # — while its instance row and its conversation survive.
            #
            # Isolated like every other op: a failure here never stops
            # the ops that follow.
            try:
                terminal_reap = await self._reap_terminal_threads()
            except Exception as e:  # noqa: BLE001 — an op never breaks the cycle
                logger.error(
                    f"Terminal-thread reap operation failed: {e}", exc_info=True
                )
                terminal_reap = TerminalReapSummary()

            # Operation C: Enforce history cap
            await self._enforce_history_cap()

            # Operation D: Prune per-thread checkpoints (T1.4 — now
            # returns a ``CheckpointRowPruneSummary``; existing logs
            # unchanged, INV-1).
            rows_summary = await self._prune_per_thread_checkpoints()

            # Operation E (Phase 1 C3): reference-aware checkpoint_blobs
            # prune. Isolated per the plan — a failure in the blob bucket
            # must NEVER break the retention prune above (which has
            # already completed) or any subsequent maintenance cycle.
            # ``prune_unreferenced_blobs`` itself never raises; this
            # belt-and-braces wrapper guarantees the isolation even if
            # that contract regresses. T1.6 — captures the summary for
            # the audit row; no ``destructive`` kwarg — auto cycle uses
            # the unconditional default ``destructive=True`` since
            # feature/blob-prune-default-on retired the env-flag gate.
            blobs_summary = BlobPruneSummary()
            try:
                blobs_summary = await self._prune_unreferenced_blobs()
            except Exception as e:  # noqa: BLE001
                logger.error(f"Unreferenced blob prune operation failed: {e}")

            # ── Post-prune statistics refresh (ANALYZE) ──────────────────
            # Fires ONLY when this cycle actually deleted rows (the
            # steady state is a no-op sweep). Runs on the DEDICATED
            # autocommit maintenance engine — never the hot saver pool —
            # and is log-and-continue: a statistics refresh must never
            # fail the cleanup cycle that preceded it.
            await self._analyze_after_destructive_prune(
                rows_summary=rows_summary,
                blobs_summary=blobs_summary,
                deleted_threads=orphans_deleted,
            )

            logger.info("Checkpoint cleanup job completed")

            # Track-1 item 4 — the version census (the retention
            # pressure + the per-channel storage mass). Taken AFTER the
            # prune ops so the blob breakdown describes the LIVE mass;
            # the version half reuses the Op D pass' own scan.
            try:
                version_census = await self._collect_version_census(rows_summary)
            except Exception as e:  # noqa: BLE001 — a census never fails a cycle
                logger.error(
                    f"Version census failed: {e} — the cycle continues "
                    f"without the census block",
                    exc_info=True,
                )
                version_census = None

            # ITEM 2 (SCOPE (c)) — the checkpoint_blobs BYTES guard.
            # Taken AFTER the prune ops so the number describes the
            # post-prune relation. Never wedges: a failed measurement is
            # reported in the block itself.
            try:
                blob_bytes_guard = await self._collect_blob_bytes_guard()
            except Exception as e:  # noqa: BLE001 — a guard never breaks a cycle
                logger.error(
                    f"Blob bytes guard failed: {e}", exc_info=True
                )
                blob_bytes_guard = BlobBytesGuard()

            result = CheckpointRunResult(
                rows=rows_summary,
                blobs=blobs_summary,
                skipped_truncated=len(blobs_summary.skipped) > 1000,
                version_census=version_census,
                terminal_reap=terminal_reap,
                blob_bytes_guard=blob_bytes_guard,
            )

            # T3 — terminal write on success.
            if self._runs_repo is not None and ctx is not None:
                try:
                    self._runs_repo.mark_terminal(
                        ctx.run_id,
                        "succeeded",
                        now_utc_iso(),
                        summary_json=result.to_summary_dict(),
                    )
                except Exception as e:
                    # [tidier fix pass] class + exc_info (fail-soft kept).
                    logger.warning(
                        f"maintenance_runs succeeded-mark failed for "
                        f"{ctx.run_id}: {type(e).__name__}: {e}",
                        exc_info=True,
                    )
        except Exception as outer_exc:
            # T3 — terminal write on failure (infra faults only — pair
            # failures live in ``summary.skipped``, not this row). The
            # ops already never raise (per-op isolation); this outer
            # guard is belt-and-braces per the plan (T3.3).
            logger.error(
                f"Checkpoint cleanup job failed: {outer_exc}", exc_info=True
            )
            if self._runs_repo is not None and ctx is not None:
                try:
                    self._runs_repo.mark_terminal(
                        ctx.run_id,
                        "failed",
                        now_utc_iso(),
                        error_json={
                            "code": "execution_error",
                            "message": f"{type(outer_exc).__name__}: {outer_exc}",
                        },
                    )
                except Exception as e:
                    # [tidier fix pass] class + exc_info (fail-soft kept).
                    logger.warning(
                        f"maintenance_runs failed-mark failed for "
                        f"{ctx.run_id}: {type(e).__name__}: {e}",
                        exc_info=True,
                    )
            raise
        finally:
            # T3 — release the in-process lock on every path that
            # acquired it (success, failure, exception). The two skip
            # paths above return BEFORE this block: the lock-loss path
            # never acquired; the DB-conflict path released explicitly.
            if self._run_lock is not None:
                self._run_lock.release()

    def _compute_pinned_subtree_terminal_count(self) -> int:
        """Sum of terminal descendants across every pinned root.

        P1 (phase1-plan.md T6, C11): the metric operator observes to
        verify the polarity change is live. Walks the same protected
        subtree as :meth:`_get_protected_instance_ids` (so the count is
        consistent with the protection set the cleanup actually applies),
        then queries each member's status via the instance repo and
        counts the ones in :data:`TERMINAL_STATUSES`. Returns 0 when
        ``_ui_prefs_repo`` is not wired (backward-compatible mode).

        One DB read per protected node — bounded by total pinned
        subtree size (typically small; production trees well under 100
        nodes). Not a hot path; runs once per maintenance tick.
        """
        if self._ui_prefs_repo is None:
            return 0
        try:
            protected = self._get_protected_instance_ids()
        except Exception:
            # Mirror ``_get_protected_instance_ids``'s fail-safe: the
            # exception propagates from cleanup callers, but for the
            # metric we degrade to 0 so a transient DB hiccup doesn't
            # mask the polarity-change observation.
            logger.warning(
                "_compute_pinned_subtree_terminal_count: "
                "_get_protected_instance_ids raised; emitting 0",
                exc_info=True,
            )
            return 0
        terminal_count = 0
        for iid in protected:
            try:
                inst = self._instance_repo.get(iid)
            except Exception:
                # Best-effort — a single missing/corrupt row should
                # not poison the count. Skip and continue.
                continue
            if inst is not None and inst.status in TERMINAL_STATUSES:
                terminal_count += 1
        return terminal_count

    async def _cleanup_orphaned_threads(self) -> int:
        """(A) Delete checkpoint threads with no matching instance.

        Finds checkpoint thread IDs in the checkpoint DB that don't have
        corresponding instance records in the instances DB.

        Deletion method: checkpointer.adelete_thread(thread_id)
        Thread list is obtained via checkpointer.list_thread_ids().

        Returns:
            The number of orphaned threads whose checkpoint rows were
            deleted (0 when nothing was deleted / the sweep failed).
            The count feeds the post-prune ANALYZE gate: an orphaned
            thread always removes at least one ``checkpoints`` row, so
            a non-zero count means the planner statistics went stale.
        """
        try:
            # Get all thread IDs from checkpoint database via the adapter.
            # The SQLite adapter implementation wraps this call in
            # AsyncSqliteSaver's lock and uses its existing connection,
            # preserving thread-safe access to the same DB.
            checkpoint_threads = await self._checkpointer.list_thread_ids()

            if not checkpoint_threads:
                return 0

            # Get all instance IDs from instance repository
            instance_ids = self._get_all_instance_ids()

            # Find orphaned threads (exist in checkpoints but not in instances)
            orphaned = [t for t in checkpoint_threads if t not in instance_ids]

            if not orphaned:
                logger.debug("No orphaned checkpoint threads found")
                return 0

            logger.info(f"Found {len(orphaned)} orphaned checkpoint threads")

            # Sweep-level accounting for the one-shot INFO summary emit
            # at the end of the loop. Per-thread observation is demoted
            # to DEBUG (was conditional INFO inside the loop).
            sweep_t0 = time.perf_counter()
            pruned_rows_total = 0

            # Delete each orphaned thread using adelete_thread, then
            # prune the ``message_metadata`` side-table rows for the
            # same thread. The prune is best-effort and never-raises
            # per-thread (cpv2 final-gate finding 🟡1 — mirrors the
            # canonical pattern in ``_cleanup_instance`` step-2.5 at
            # ``maintenance.py:913-927``; the SYNC repo bridges via
            # ``asyncio.to_thread`` per decisions.md D14).
            for thread_id in orphaned:
                await self._checkpointer.adelete_thread(thread_id)

                if self._message_metadata_repo is not None:
                    try:
                        deleted_rows = await asyncio.to_thread(
                            self._message_metadata_repo.delete_for_thread,
                            thread_id,
                        )
                        # Per-thread DEBUG emit (formerly conditional
                        # INFO inside the loop — one line per orphan,
                        # mostly with ``deleted=0`` during steady state,
                        # pure noise at INFO). Aggregate into the
                        # sweep-level INFO summary below.
                        logger.debug(
                            f"_cleanup_orphaned_threads: "
                            f"message_metadata prune deleted "
                            f"{deleted_rows} row(s) for thread "
                            f"{thread_id[:8]}..."
                        )
                        pruned_rows_total += deleted_rows
                    except Exception:
                        # Never-raise guard (W3): orphan side-table
                        # rows are over-record-only and never join the
                        # read path; a broken sweep is not. Continue
                        # with the next orphaned thread.
                        logger.warning(
                            f"_cleanup_orphaned_threads: "
                            f"message_metadata prune failed for "
                            f"{thread_id[:8]}... — orphans tolerated "
                            f"(never-raise guard)",
                            exc_info=True,
                        )

            logger.info(f"Deleted {len(orphaned)} orphaned checkpoint threads")
            deleted_threads = len(orphaned)

            # ONE summary line for the sweep (replaces per-thread INFO).
            elapsed_ms = int((time.perf_counter() - sweep_t0) * 1000)
            logger.info(
                f"message_metadata prune: summary threads={len(orphaned)} "
                f"deleted={pruned_rows_total} row(s) elapsed_ms={elapsed_ms} "
                f"(op=_cleanup_orphaned_threads)"
            )
            return deleted_threads

        except Exception as e:
            logger.error(f"Orphaned threads cleanup failed: {e}")
            return 0

    async def _cleanup_expired_terminal(self) -> None:
        """(B) Delete checkpoint data, instance records, and in-memory state
        for terminal instances older than TTL.

        Finds instances in terminal states (TERMINATED, COMPLETED, ERROR, FAILED)
        where updated_at is older than checkpoint_ttl_hours, and performs full
        cleanup via _cleanup_instance (checkpoint data, DB record, in-memory state).

        Instances that belong to a pinned subtree (see
        :meth:`_get_protected_instance_ids`) are excluded from the candidate
        set so user-pinned work is preserved indefinitely.

        Deletion method: _cleanup_instance() → adelete_thread() + instance_repo.delete() + callback.
        """
        try:
            ttl_hours = self._config.checkpoint_ttl_hours
            ttl_hours = ttl_hours if ttl_hours > 0 else CHECKPOINT_TTL_HOURS

            # Compute the set of IDs to NEVER delete (pinned subtrees).
            protected = self._get_protected_instance_ids()

            # Find terminal instances older than TTL
            cutoff = utcnow() - timedelta(hours=ttl_hours)
            expired_instances = self._find_expired_terminal_instances(cutoff)

            if not expired_instances:
                logger.debug(f"No expired terminal instances found")
                return

            # Exclude protected IDs before doing any work.
            excluded = [iid for iid in expired_instances if iid in protected]
            candidates = [iid for iid in expired_instances if iid not in protected]
            if excluded:
                logger.info(
                    f"Excluded {len(excluded)} terminal instances from TTL "
                    f"cleanup (pinned)"
                )

            if not candidates:
                logger.info(
                    f"Found {len(expired_instances)} expired terminal instances, "
                    f"all pinned — skipping TTL cleanup"
                )
                return

            logger.info(
                f"Found {len(expired_instances)} expired terminal instances, "
                f"{len(candidates)} after pin exclusion"
            )

            # Full cleanup for each expired instance (checkpoint + record + in-memory)
            # Per-instance try/except ensures one failure doesn't abort the batch
            deleted = 0
            # Sweep-level accounting for the one-shot INFO summary line.
            # ``_cleanup_instance`` returns the per-thread message_metadata
            # prune count (``None`` when no prune was attempted); sum the
            # int returns and skip Nones.
            sweep_t0 = time.perf_counter()
            pruned_rows_total = 0
            for instance_id in candidates:
                try:
                    pruned_rows = await self._cleanup_instance(instance_id)
                    deleted += 1
                    if isinstance(pruned_rows, int):
                        pruned_rows_total += pruned_rows
                except Exception as e:
                    logger.error(
                        f"Failed to clean up instance {instance_id[:8]}...: {e}"
                    )

            logger.info(f"Cleaned up {deleted} expired terminal instances (checkpoints + records)")

            # ONE summary line for the sweep (replaces per-instance INFO
            # from ``_cleanup_instance`` — which now logs at DEBUG).
            elapsed_ms = int((time.perf_counter() - sweep_t0) * 1000)
            logger.info(
                f"message_metadata prune: summary threads={deleted} "
                f"deleted={pruned_rows_total} row(s) elapsed_ms={elapsed_ms} "
                f"(op=_cleanup_expired_terminal)"
            )

        except Exception as e:
            logger.error(f"Expired terminal cleanup failed: {e}")

    async def _reap_terminal_threads(self) -> TerminalReapSummary:
        """(B2) Full checkpoint-footprint reap for AGED terminal instances.

        THE ESCAPE THIS LEG CLOSES (SCOPE (c), measured 2026-11-24):
        the churn class is "finished-but-unreaped threads" — the
        fastest-growing rows are, by definition, the MOST RECENT ones,
        and every instance-level reap leg in this job is AGE-ORDERED:
        Op B's 168h TTL reads ``instances.updated_at`` (a terminal
        instance's ``updated_at`` is its COMPLETION time, so a thread
        that finished an hour ago is 167h59m from being reaped) and
        Op C's history cap prunes the OLDEST first. Meanwhile the only
        bound on a thread's mass — Op D's keep-N — is applied once per
        CYCLE, so between cycles a thread grows without limit (the
        measured prod census: 7,829 checkpoint rows on 93 terminal
        instances, all written after the last cycle ran ≈ 30–40
        rows/min).

        THE PREDICATE (the Operation B shape, a TIGHTER bound):

        * the candidate set is TERMINAL instances whose ``updated_at``
          is older than ``now - ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS``
          (default 24h — 7x tighter than the 168h TTL; the leader
          adjudicates the aggressiveness, see the module docstring's
          policy-options block);
        * the join is the thread→instance join ALONE — the thread id IS
          the instance id (no ``checkpoint_ns``, no ``version``, no
          blob join: ``checkpoint_ns`` is ``''`` on every row by
          construction, and ``version`` is a channel-mint string, so
          neither is a usable join key);
        * the PINNED subtree is excluded (the same protected set Op B
          and Op C honour).

        THE DISPOSITION: ``adelete_thread`` — the adapter's whole-thread
        delete (checkpoints + checkpoint_writes + checkpoint_blobs, one
        transaction). The INSTANCE ROW IS PRESERVED: the conversation
        lives in ``message_queue`` and the UI keeps showing it; only
        the checkpoint footprint (the resumable state + the blob mass)
        is expendable. Op B still owns the instance-row deletion at
        168h.

        THE POSTURE (the Op D/E pattern):

        * BOUNDED — a per-cycle batch bound (default 50 threads);
        * NEVER RAISES — per-candidate and outer isolation;
        * TOCTOU-GUARDED — the instance is re-read immediately before
          the delete and a non-terminal row (a revive landed in
          between) is SKIPPED, never reaped;
        * PINNED-SAFE — the protected set is honoured, and a failure to
          resolve it fails CLOSED (the leg does nothing rather than
          reaping a pinned subtree);
        * KILL-SWITCHED — ``ENSEMBLE_CHECKPOINT_TERMINAL_REAP=0``
          disables the leg;
        * COUNTED — the counters ride the ``terminal_reap`` block of the
          cycle's audit row.

        Returns:
            The :class:`TerminalReapSummary` for this cycle.
        """
        summary = TerminalReapSummary()
        summary.age_hours = max(
            1, _env_int(TERMINAL_REAP_HOURS_ENV, DEFAULT_TERMINAL_REAP_HOURS)
        )
        summary.batch_bound = max(
            1, _env_int(TERMINAL_REAP_BATCH_ENV, DEFAULT_TERMINAL_REAP_BATCH)
        )

        if not _env_flag(TERMINAL_REAP_KILL_SWITCH_ENV, True):
            summary.skipped_reason = "kill_switch"
            logger.info(
                "checkpoint_cleanup: terminal-thread reap SKIPPED "
                "(kill switch %s=0)",
                TERMINAL_REAP_KILL_SWITCH_ENV,
            )
            return summary

        try:
            # The protected set FIRST, and fail-CLOSED: a pinned
            # subtree must never be reaped, so an unreadable prefs
            # store means the leg does nothing at all.
            protected = self._get_protected_instance_ids()
        except Exception as e:
            summary.skipped_reason = "protected_set_unavailable"
            logger.warning(
                "checkpoint_cleanup: terminal-thread reap SKIPPED — the "
                "pinned set could not be resolved (fail-closed; a pinned "
                "subtree must never be reaped): %s",
                e, exc_info=True,
            )
            return summary

        cutoff = utcnow() - timedelta(hours=summary.age_hours)
        try:
            expired = self._find_expired_terminal_instances(cutoff)
        except Exception as e:
            summary.skipped_reason = "candidate_listing_failed"
            logger.error(
                "checkpoint_cleanup: terminal-thread reap candidate listing "
                "failed: %s", e, exc_info=True,
            )
            return summary

        summary.candidates = len(expired)
        if not expired:
            logger.info(
                "checkpoint_cleanup: terminal-thread reap — no terminal "
                "instance is older than %dh",
                summary.age_hours,
            )
            return summary

        candidates = [i for i in expired if i not in protected]
        summary.skipped_pinned = len(expired) - len(candidates)
        if not candidates:
            logger.info(
                "checkpoint_cleanup: terminal-thread reap — all %d "
                "candidates are in pinned subtrees (skipped)",
                len(expired),
            )
            return summary

        reaped = 0
        for instance_id in candidates[: summary.batch_bound]:
            # TOCTOU re-read — a revive may have landed between the
            # listing and this delete. A non-terminal row is NEVER
            # reaped (the revive would lose its checkpoint mid-turn).
            try:
                inst = self._instance_repo.get(instance_id)
            except Exception as e:
                summary.errors += 1
                logger.error(
                    "checkpoint_cleanup: terminal-thread reap TOCTOU "
                    "re-read failed for %s: %s",
                    instance_id[:8], e, exc_info=True,
                )
                continue
            if inst is None:
                summary.skipped_not_terminal += 1
                continue
            if inst.status not in TERMINAL_STATUSES:
                summary.skipped_not_terminal += 1
                logger.info(
                    "checkpoint_cleanup: terminal-thread reap SKIP %s — "
                    "no longer terminal (status=%s)",
                    instance_id[:8], inst.status,
                )
                continue
            try:
                await self._checkpointer.adelete_thread(instance_id)
                reaped += 1
            except Exception as e:
                summary.errors += 1
                logger.error(
                    "checkpoint_cleanup: terminal-thread reap FAILED for "
                    "%s: %s", instance_id[:8], e, exc_info=True,
                )

        summary.reaped_threads = reaped
        logger.info(
            "checkpoint_cleanup: terminal-thread reap — age_hours=%d "
            "candidates=%d batch_bound=%d reaped=%d skipped_not_terminal=%d "
            "skipped_pinned=%d errors=%d",
            summary.age_hours, summary.candidates, summary.batch_bound,
            summary.reaped_threads, summary.skipped_not_terminal,
            summary.skipped_pinned, summary.errors,
        )
        return summary

    async def _enforce_history_cap(self) -> None:
        """(C) Keep only max_instance_history terminal instances.

        Counts terminal instances with checkpoint data. If count exceeds
        max_instance_history (default 300), prunes oldest instances by updated_at.

        Each pruned instance is fully cleaned up via _cleanup_instance
        (checkpoint data, DB record, in-memory state).

        Instances that belong to a pinned subtree (see
        :meth:`_get_protected_instance_ids`) do NOT count toward the cap and
        are never pruned — the cap is computed on the protected-excluded set
        so user-pinned work never pushes non-pinned history off the back of
        the queue.

        Deletion method: _cleanup_instance() → adelete_thread() + instance_repo.delete() + callback.
        """
        try:
            max_history = self._config.max_instance_history
            max_history = max_history if max_history > 0 else MAX_INSTANCE_HISTORY

            # Compute the set of IDs to NEVER delete (pinned subtrees).
            protected = self._get_protected_instance_ids()

            # Get terminal instances ordered by updated_at (oldest first)
            terminal_instances = self._get_terminal_instances_ordered_by_age()

            # Exclude protected IDs before counting and before pruning.
            # Pinned subtrees do not count toward the history cap.
            candidates = [iid for iid in terminal_instances if iid not in protected]
            excluded_count = len(terminal_instances) - len(candidates)
            total_count = len(candidates)

            if total_count <= max_history:
                if excluded_count:
                    logger.debug(
                        f"Terminal instance history within cap: "
                        f"{total_count}/{max_history} "
                        f"({excluded_count} pinned, excluded)"
                    )
                else:
                    logger.debug(
                        f"Terminal instance history within cap: {total_count}/{max_history}"
                    )
                return

            excess = total_count - max_history
            if excluded_count:
                logger.info(
                    f"Terminal instance history exceeds cap: {total_count} > "
                    f"{max_history} (after excluding {excluded_count} pinned), "
                    f"pruning {excess} oldest"
                )
            else:
                logger.info(
                    f"Terminal instance history exceeds cap: {total_count} > {max_history}, "
                    f"pruning {excess} oldest"
                )

            # Prune the oldest instances (first 'excess' items in the list)
            # Per-instance try/except ensures one failure doesn't abort the batch
            to_delete = candidates[:excess]
            deleted = 0
            # Sweep-level accounting for the one-shot INFO summary line.
            sweep_t0 = time.perf_counter()
            pruned_rows_total = 0
            for instance_id in to_delete:
                try:
                    pruned_rows = await self._cleanup_instance(instance_id)
                    deleted += 1
                    if isinstance(pruned_rows, int):
                        pruned_rows_total += pruned_rows
                except Exception as e:
                    logger.error(
                        f"Failed to clean up instance {instance_id[:8]}...: {e}"
                    )

            logger.info(f"Pruned {deleted} terminal instances from history cap (checkpoints + records)")

            # ONE summary line for the sweep (replaces per-instance INFO
            # from ``_cleanup_instance`` — which now logs at DEBUG).
            elapsed_ms = int((time.perf_counter() - sweep_t0) * 1000)
            logger.info(
                f"message_metadata prune: summary threads={deleted} "
                f"deleted={pruned_rows_total} row(s) elapsed_ms={elapsed_ms} "
                f"(op=_enforce_history_cap)"
            )

        except Exception as e:
            logger.error(f"History cap enforcement failed: {e}")

    async def _prune_per_thread_checkpoints(self) -> CheckpointRowPruneSummary:
        """(D) For each thread, keep only the latest ``config.checkpoint_max_per_thread`` checkpoints.

        Queries the checkpoint database to find threads with more than
        ``self._config.checkpoint_max_per_thread`` checkpoints, then deletes
        the oldest ones. The retention N is operator-tunable via the
        ``CHECKPOINT_MAX_PER_THREAD`` env var (default 3, floor 1 enforced
        by ``PersistenceConfig.checkpoint_max_per_thread`` ``ge=1`` at config
        load — the ge=1 guard makes a 0 / negative value unreachable in
        practice; if it were bypassed, the failure mode would be a silent
        no-op wedge: ``find_excess_checkpoint_groups(N=0)`` returns no
        rows (the adapter ``HAVING COUNT(*) > 0`` filters every thread
        out) AND ``get_checkpoint_ids(N=0)`` returns ``[]`` which makes
        ``_prune_thread_checkpoints`` early-return without deleting —
        retention drifts unbounded, never silent-mass-prune).

        Uses checkpointer.find_excess_checkpoint_groups() to identify threads
        that exceed the cap, and the partial-pruning helpers
        (get_checkpoint_ids / delete_checkpoints_excluding /
        delete_writes_excluding) to remove the oldest checkpoints while
        keeping the most recent N.

        Schema:
        - checkpoints: (thread_id, checkpoint_ns, checkpoint_id, ...) PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
        - writes: (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, ...) PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        - checkpoint_id is a UUID string where lexicographic ordering = chronological ordering

        For each (thread_id, checkpoint_ns) pair with excess checkpoints:
        1. Find checkpoint_ids to KEEP (most recent N by lexicographic DESC order)
        2. Delete from checkpoints where checkpoint_id NOT IN keep list
        3. Delete from writes where checkpoint_id NOT IN keep list

        PR1 (C4) — observation-only timing wrapper. We bracket the whole
        method with ``time.perf_counter`` and emit one gated INFO line
        per branch via ``daemon.checkpoint_perf.log_prune`` (entry-with-
        threads / no-threads / exit) carrying the thread count + deleted
        count + duration_ms. The exit line always emits from the finally
        block; on the error branch it carries the PARTIAL deleted count
        accumulated before the failure (alongside the existing
        ``logger.error`` from the inner except). Every ``log_prune`` line
        honors ``CHECKPOINT_PERF_LOGS=0`` (W4). The try/finally sits
        OUTSIDE the existing try/except so error semantics stay identical
        (the existing ``except Exception as e`` still swallows and logs
        the error; the finally only adds timing observation).

        T1.4 — the method now returns a :class:`CheckpointRowPruneSummary`
        (was ``-> None``). Existing logs and behavior unchanged (INV-1);
        the auto ``execute()`` captures the result into its own
        ``CheckpointRunResult`` for the audit row (T1.8). The summary
        carries ``scanned_pairs`` (one extra read-only ``GROUP BY`` per
        cycle — ``find_all_thread_ns_pairs`` — no delete-behavior
        change; see T1.4 rationale in the plan) so the wire shape can
        express ``scanned_pairs=12, excess_pairs=0`` consistently with
        the contract example.
        """
        from daemon.checkpoint_perf import log_prune

        t0 = time.perf_counter()
        # W7 — both counters are accumulated live: observed_total_deleted
        # increments INSIDE the pruning loop below, so a mid-walk
        # exception still reports the partial deletion count in the exit
        # line (a post-loop assignment would log 0 despite partial
        # deletes — the exact defect W7 fixes).
        observed_thread_count = 0
        observed_total_deleted = 0
        observed_total_deleted_writes = 0
        summary = CheckpointRowPruneSummary()
        try:
            try:
                max_per_thread = self._config.checkpoint_max_per_thread
                # DEBUG-level once-per-pass observability for the
                # env-tunable retention knob. Runs at most once per
                # ``checkpoint_cleanup_interval`` (default 24h,
                # ``CHECKPOINT_CLEANUP_INTERVAL_HOURS`` in
                # ``daemon/constants.py``) so it isn't noisy. Matches the
                # file's no-op-branch convention of logging at DEBUG.
                logger.debug(
                    f"Per-thread checkpoint retention: max_per_thread={max_per_thread} "
                    f"(CHECKPOINT_MAX_PER_THREAD env)"
                )

                # T1.4 — scanned_pairs (one extra read-only GROUP BY,
                # cycle cadence is 24h; no delete-behavior change).
                all_pairs = await self._checkpointer.find_all_thread_ns_pairs()
                summary.scanned_pairs = len(all_pairs)

                # Track-1 item 4 — the version census REUSES this pass's
                # data (no second scan): ``find_all_thread_ns_pairs``
                # already carries the per-pair version count, so the
                # census' ``max_versions`` is a max over those counts and
                # its ``excess_pairs`` is the count of pairs over the
                # retention threshold. Both are PRE-prune readings (the
                # pressure this cycle is about to relieve) — a
                # post-prune reading would be the cap by construction.
                self._apply_version_census_fields(summary, all_pairs)

                # Find threads with excessive checkpoints via the adapter.
                # The SQLite adapter wraps this in AsyncSqliteSaver's lock.
                excess_pairs = await self._checkpointer.find_excess_checkpoint_groups(
                    max_per_thread
                )

                if not excess_pairs:
                    log_prune("prune", 0, 0, 0, note="no excess threads")
                    logger.debug("No threads with excessive checkpoints found")
                    return summary

                observed_thread_count = len(excess_pairs)
                summary.excess_pairs = len(excess_pairs)
                log_prune(
                    "prune-entry",
                    threads=observed_thread_count,
                    deleted=0,
                    duration_ms=0,
                    max_per_thread=max_per_thread,
                )

                logger.info(
                    f"Found {len(excess_pairs)} thread/namespace pairs with > {max_per_thread} checkpoints"
                )

                # Prune each thread's checkpoints. W7: the running total
                # increments as deletions happen so the exit line reports
                # partial progress even if a later iteration raises.
                for thread_id, checkpoint_ns, cnt in excess_pairs:
                    deleted_cps, deleted_wr = await self._prune_thread_checkpoints(
                        thread_id, checkpoint_ns, max_per_thread
                    )
                    observed_total_deleted += deleted_cps
                    observed_total_deleted_writes += deleted_wr

                logger.info(
                    f"Pruned {observed_total_deleted} checkpoints from {len(excess_pairs)} thread/namespace pairs"
                )

            except Exception as e:
                logger.error(f"Per-thread checkpoint pruning failed: {e}")
        finally:
            log_prune(
                "prune-exit",
                threads=observed_thread_count,
                deleted=observed_total_deleted,
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )
        summary.deleted_checkpoints = observed_total_deleted
        summary.deleted_writes = observed_total_deleted_writes
        return summary

    async def _prune_unreferenced_blobs(
        self, *, destructive: bool | None = None
    ) -> "BlobPruneSummary":
        """(E) Phase 1 C3 — reference-aware checkpoint_blobs prune.

        **Destructive-by-default** (feature/blob-prune-default-on). The
        anti-join DELETE is the unconditional destructive path; the
        historical dual-arm env-flag gate
        (``CHECKPOINT_BLOB_PRUNE_DRY_RUN`` /
        ``CHECKPOINT_BLOB_PRUNE_DESTRUCTIVE``) is gone — no env-var,
        config-flag, or on/off switch of any kind disables the prune.
        The auto cycle omits the kwarg and lands on the
        ``destructive=True`` default; the manual ``/execute`` API path
        passes ``destructive=True``; the manual ``/dry-run`` preview
        path passes ``destructive=False`` (the only way to opt out, and
        it stays SELECT-only).

        Deletes blobs whose (channel, version) is not referenced by
        ``checkpoint->'channel_versions'`` of any REMAINING checkpoint row
        in the same (thread_id, checkpoint_ns) — the direct anti-join
        (decision D1: no reference-table machinery). The algorithm, the
        zero-refs fail-safe, and the per-pair ``if not destructive: ...
        continue`` guard all live in
        ``daemon/services/checkpoint_prune.py`` (single owner per the C3
        file table); this wrapper only delegates to it.

        Candidates are enumerated via ``find_all_thread_ns_pairs`` (D21) —
        ALL (thread_id, checkpoint_ns) pairs, NOT
        ``find_excess_checkpoint_groups`` whose HAVING clause would skip
        single-checkpoint threads.

        Per-pair destruction is LIMIT-batched:
        ``delete_blobs_anti_join`` (PG) breaks the DELETE into chunks of
        ``CHECKPOINT_BLOB_PRUNE_DELETE_BATCH_SIZE`` rows, each chunk its
        own SERIALIZABLE transaction with bounded retry on SQLSTATE 40001
        / 40P01 (pool-hazard class closed by construction — see the
        chunk-loop comment in ``daemon/checkpoint_adapter.py``).
        PostgreSQL-only — no-ops with a WARNING on SQLite backends.

        T1.6 — the previous shape discarded the returned ``BlobPruneSummary``
        (was ``await prune_unreferenced_blobs(self._checkpointer)`` — the
        summary object landed in a no-op). It is now captured and
        returned; the auto ``execute()`` and the manual
        ``run_checkpoint_prunes`` entry point both consume it for the
        audit row.
        """
        return await prune_unreferenced_blobs(
            self._checkpointer,
            # ``None`` → service-side default (destructive=True since
            # feature/blob-prune-default-on); pass-through preserves the
            # pre-existing call-site signature ``destructive: bool |
            # None`` for the manual ``/dry-run`` (False) and ``/execute``
            # (True / None) paths.
            destructive=destructive if destructive is not None else True,
        )

    async def run_backstop_prune(self) -> BackstopPruneSummary:
        """The BACKSTOP run — the anti-starvation path for the growth.

        WHY THIS EXISTS (SCOPE (c), 2026-11-24): the retention lane's
        whole bound on a thread's mass is Op D's keep-N, and Op D is
        applied only when the maintenance CYCLE runs. The cycle is
        IDLE-GATED (``checkpoint_cleanup`` is one of the two jobs that
        keeps the idle gate — its work genuinely contends with live
        traffic for the write path). On a continuously busy nest the
        gate can be unsatisfiable for days — the measured recurrence
        (the third bloat-class recurrence: 13GB / 94k rows after 47h of
        missed cycles) — and the growth is unbounded in the meantime.

        So the BACKSTOP is a SECOND, bounded lane that:

        * runs on its OWN WALL-CLOCK cadence (default 60 min) and does
          NOT consult the idle gate (it is registered UN_GATED);
        * prunes only a BOUNDED number of pairs per run (default 25) —
          the pair budget is what keeps it cheap enough to run on a
          busy nest;
        * does the same work as Op D + Op E for those pairs (prune to
          keep-N, then reclaim the blobs the prune orphaned), so the
          per-thread mass stays bounded between the daily cycles;
        * NEVER touches an instance row (no Op A/B/C semantics — the
          backstop is a prune, not a reap: it never deletes a
          conversation);
        * is SINGLE-FLIGHT per section (its own ``maintenance_runs``
          section, ``checkpoint-backstop``; the process-wide
          ``MaintenanceRunLock`` serialises it against the daily
          cycle);
        * is KILL-SWITCHED (``ENSEMBLE_CHECKPOINT_BACKSTOP=0``) and
          NEVER RAISES.

        The counters ride the ``backstop`` block of the run's audit
        row, so an operator can see the lane's effect (and its
        starvation) without reading logs.

        Returns:
            The :class:`BackstopPruneSummary` for this run.
        """
        summary = BackstopPruneSummary()
        summary.pair_budget = max(
            1, _env_int(BACKSTOP_PAIR_BUDGET_ENV, DEFAULT_BACKSTOP_PAIR_BUDGET)
        )

        if not _env_flag(BACKSTOP_KILL_SWITCH_ENV, True):
            summary.skipped_reason = "kill_switch"
            logger.info(
                "checkpoint_backstop: SKIPPED (kill switch %s=0)",
                BACKSTOP_KILL_SWITCH_ENV,
            )
            return summary

        # Lazy imports (the same cold-import-cycle rationale as the
        # auto cycle's claim block).
        from daemon.services.maintenance_run_identity import new_maintenance_run_id
        from daemon.services.timestamps import now_utc_iso
        from daemon.services.maintenance_run_lock import MaintenanceRunContext
        from daemon.repositories.maintenance_runs.models import MaintenanceRun

        ctx: MaintenanceRunContext | None = None
        if self._run_lock is not None:
            ctx = MaintenanceRunContext(
                run_id=new_maintenance_run_id(),
                kind="auto",
                started_at=now_utc_iso(),
                triggered_by="system",
            )
            if not await self._run_lock.acquire(ctx):
                summary.skipped_reason = "in_flight"
                logger.debug(
                    "checkpoint_backstop: skipped — a maintenance run is "
                    "in flight",
                )
                return summary

        try:
            if self._runs_repo is not None and ctx is not None:
                inserted = True
                try:
                    inserted = self._runs_repo.insert(
                        MaintenanceRun(
                            run_id=ctx.run_id,
                            section=BACKSTOP_SECTION,
                            kind=ctx.kind,
                            started_at=ctx.started_at,
                            status="running",
                            triggered_by=ctx.triggered_by,
                            env_flags_json={
                                "destructive": True,
                                "pair_budget": summary.pair_budget,
                            },
                        )
                    )
                except Exception as e:
                    logger.warning(
                        f"maintenance_runs insert failed (backstop run_id="
                        f"{ctx.run_id}): {type(e).__name__}: {e}; "
                        f"continuing without audit row",
                        exc_info=True,
                    )
                if not inserted:
                    summary.skipped_reason = "db_claim_held"
                    logger.debug(
                        "checkpoint_backstop: skipped — the DB claim is "
                        "held by another run",
                    )
                    return summary

            try:
                await self._backstop_prune_pairs(summary)
            except Exception as e:
                summary.errors += 1
                logger.error(
                    "checkpoint_backstop: run failed: %s", e, exc_info=True,
                )
                if self._runs_repo is not None and ctx is not None:
                    try:
                        self._runs_repo.mark_terminal(
                            ctx.run_id,
                            "failed",
                            now_utc_iso(),
                            error_json={
                                "code": "execution_error",
                                "message": f"{type(e).__name__}: {e}",
                            },
                        )
                    except Exception as mark_err:
                        logger.warning(
                            f"maintenance_runs failed-mark failed "
                            f"(backstop run_id={ctx.run_id}): "
                            f"{type(mark_err).__name__}: {mark_err}",
                            exc_info=True,
                        )
                return summary

            logger.info(
                "checkpoint_backstop: pairs=%d/%d deleted_checkpoints=%d "
                "deleted_writes=%d deleted_blobs=%d bytes_freed=%d errors=%d",
                summary.pruned_pairs, summary.pair_budget,
                summary.deleted_checkpoints, summary.deleted_writes,
                summary.deleted_blobs, summary.bytes_freed, summary.errors,
            )

            if self._runs_repo is not None and ctx is not None:
                try:
                    self._runs_repo.mark_terminal(
                        ctx.run_id,
                        "succeeded",
                        now_utc_iso(),
                        summary_json=summary.to_summary_dict(),
                    )
                except Exception as e:
                    logger.warning(
                        f"maintenance_runs succeeded-mark failed (backstop "
                        f"run_id={ctx.run_id}): {type(e).__name__}: {e}",
                        exc_info=True,
                    )
            return summary
        finally:
            if self._run_lock is not None:
                self._run_lock.release()

    async def _backstop_prune_pairs(self, summary: BackstopPruneSummary) -> None:
        """The backstop's work — prune up to ``pair_budget`` excess pairs.

        Per pair: the Op D prune (keep the newest N checkpoints +
        their writes) followed by the Op E per-pair blob reclaim. The
        blob arm runs AFTER the row prune so the reference set it reads
        is the POST-prune one (the blobs the prune orphaned are exactly
        the ones the anti-join frees).
        """
        max_per_thread = self._config.checkpoint_max_per_thread
        try:
            excess_pairs = await self._checkpointer.find_excess_checkpoint_groups(
                max_per_thread
            )
        except Exception as e:
            summary.skipped_reason = "pair_scan_failed"
            logger.error(
                "checkpoint_backstop: pair scan failed: %s", e, exc_info=True,
            )
            return

        summary.excess_pairs = len(excess_pairs)
        if not excess_pairs:
            logger.debug(
                "checkpoint_backstop: no thread exceeds the retention cap"
            )
            return

        # The adapter returns the pairs WORST-FIRST (the SCOPE (c)
        # ordering change), so a bounded run always attacks the
        # biggest offenders.
        reclaimed: list[tuple[str, str, int]] = []
        for thread_id, checkpoint_ns, _cnt in excess_pairs[: summary.pair_budget]:
            try:
                ids_to_keep = set(
                    await self._checkpointer.get_checkpoint_ids(
                        thread_id, checkpoint_ns, max_per_thread
                    )
                )
                if not ids_to_keep:
                    # No keep-set ⇒ nothing is safe to delete (the
                    # silent-no-op wedge the keep-N docstring warns
                    # about). Skip the pair.
                    logger.warning(
                        "checkpoint_backstop: pair %s/%s has no keep-set — "
                        "skipping (no rows deleted)",
                        thread_id[:8], checkpoint_ns,
                    )
                    continue
                deleted_cps = await self._checkpointer.delete_checkpoints_excluding(
                    thread_id, checkpoint_ns, ids_to_keep
                )
                deleted_writes = await self._checkpointer.delete_writes_excluding(
                    thread_id, checkpoint_ns, ids_to_keep
                )
                summary.pruned_pairs += 1
                summary.deleted_checkpoints += int(deleted_cps)
                summary.deleted_writes += int(deleted_writes)
                reclaimed.append((thread_id, checkpoint_ns, 0))
            except Exception as e:
                summary.errors += 1
                logger.warning(
                    "checkpoint_backstop: pair %s/%s failed: %s: %s",
                    thread_id[:8], checkpoint_ns, type(e).__name__, e,
                )

        # The blob reclaim for EXACTLY the pairs this run pruned — the
        # same single-owner algorithm as Op E (the anti-join DELETE with
        # its zero-refs fail-safe and its chunked, bounded delete), with
        # the BOUNDED candidate set so the backstop never pays for the
        # all-pairs enumeration.
        if not reclaimed:
            return
        try:
            blob_summary = await prune_unreferenced_blobs(
                self._checkpointer,
                destructive=True,
                candidate_pairs=reclaimed,
            )
            summary.deleted_blobs += blob_summary.total_deleted
            summary.bytes_freed += blob_summary.total_bytes_freed
            for skipped_thread, skipped_ns, reason in blob_summary.skipped:
                logger.warning(
                    "checkpoint_backstop: blob reclaim skipped for pair "
                    "%s/%s (%s) — the row prune already landed",
                    skipped_thread[:8], skipped_ns, reason,
                )
        except Exception as e:
            summary.errors += 1
            logger.warning(
                "checkpoint_backstop: blob reclaim failed: %s: %s",
                type(e).__name__, e,
            )

    @staticmethod
    def _apply_version_census_fields(
        summary: CheckpointRowPruneSummary,
        all_pairs: list[tuple[str, str, int]],
    ) -> None:
        """Track-1 item 4 — derive the census' worst-pair version count.

        ``find_all_thread_ns_pairs`` already returns the per-pair
        version count, so the census costs NO second scan: the max over
        those counts is the worst pair's version count.

        The census' ``excess_pairs`` does NOT come from here — it is the
        prune pass' OWN ``excess_pairs`` (the count of pairs over the
        retention cap, from ``find_excess_checkpoint_groups``), which is
        the canonical number and already on the summary.

        A malformed row is skipped (never breaks the cycle).
        """
        version_counts: list[int] = []
        for pair in all_pairs:
            try:
                version_counts.append(int(pair[2]))
            except (IndexError, TypeError, ValueError):
                continue  # a malformed row never breaks the cycle
        summary.max_versions = max(version_counts) if version_counts else 0

    async def _collect_version_census(
        self,
        rows_summary: CheckpointRowPruneSummary,
    ) -> CheckpointVersionCensus:
        """Take this cycle's checkpoint version census (Track-1 item 4).

        The census rides the run's ``summary_json`` — the reliable
        observability channel (the maintenance cycle's own skip line is
        DEBUG, so a grep-based starvation audit is a FALSE-NEGATIVE
        channel — see the Phase-2 audit).

        REUSES the prune pass' data: the version half comes from the
        Op D summary (which already carries the per-pair version counts
        from the SAME ``find_all_thread_ns_pairs`` GROUP BY — no second
        scan). The blob half is ONE cheap aggregate on the DEDICATED
        per-cycle maintenance engine (the post-prune ANALYZE lane's
        shape) — never on the hot psycopg saver pool and never on the
        adapter's shared asyncpg pool (both serve the checkpoint read
        path this census protects).

        NEVER RAISES: a failed census is reported in the block itself
        (``blob_skipped_reason``), and the cleanup cycle is unaffected.
        """
        from daemon.services.timestamps import now_utc_iso

        census = CheckpointVersionCensus()
        census.ran = True
        census.backend = str(
            getattr(rows_summary, "backend", "postgres") or "postgres"
        )
        census.max_versions = int(getattr(rows_summary, "max_versions", 0) or 0)
        # The prune pass' OWN excess count (pairs over the retention
        # cap) — the canonical number, already on the row summary.
        census.excess_pairs = int(getattr(rows_summary, "excess_pairs", 0) or 0)
        census.scanned_pairs = int(
            getattr(rows_summary, "scanned_pairs", 0) or 0
        )
        try:
            census.version_threshold = int(self._config.checkpoint_max_per_thread)
        except Exception:  # noqa: BLE001 — a config read never fails a cycle
            census.version_threshold = 0
        census.captured_at = now_utc_iso()

        try:
            blob_census = await collect_blob_bytes_by_channel(self._shared_engine)
        except Exception as exc:  # noqa: BLE001 — belt-and-braces
            logger.warning(
                "[CheckpointPerf] blob byte census raised (%s: %s) — the "
                "census records the skip and the cycle continues",
                type(exc).__name__,
                exc,
            )
            blob_census = None
            # The breakdown is UNAVAILABLE — say so. An absent
            # breakdown must never read as "zero bytes".
            census.blob_skipped_reason = "census_failed"
        if blob_census is not None:
            census.blob_rows = blob_census.rows
            census.blob_bytes_total = blob_census.total_bytes
            census.blob_bytes_by_channel = dict(blob_census.by_channel)
            if not blob_census.ran:
                census.blob_skipped_reason = blob_census.skipped_reason

        logger.info(
            "[CheckpointPerf] op=version_census max_versions=%d "
            "excess_pairs=%d threshold=%d scanned_pairs=%d blob_rows=%d "
            "blob_bytes=%d channels=%d",
            census.max_versions,
            census.excess_pairs,
            census.version_threshold,
            census.scanned_pairs,
            census.blob_rows,
            census.blob_bytes_total,
            len(census.blob_bytes_by_channel),
        )
        return census

    async def _collect_blob_bytes_guard(self) -> BlobBytesGuard:
        """The checkpoint_blobs BYTES guard (ITEM 2, SCOPE (c)).

        Measures the RELATION size — ``pg_total_relation_size`` plus
        the TOAST size via ``reltoastrelid`` — and ALERTS when the
        total is above the threshold.

        WHY BYTES AND NOT ``n_dead_tup``: the bloat class is
        dead-tuple-BLIND (the measured incident: ``n_dead_tup`` = 0 on
        BOTH the table and its TOAST relation while the relation
        carried ~39.1GiB of TOAST). A dead-tuple threshold reads
        "healthy" on exactly the class it must catch.

        The guard ALERTS; it does not reclaim and it does not enforce.
        The space returns only via a rewrite, and the rewrite is the
        escalation lane's (operator-nudged, never automatic) decision.

        NEVER WEDGES: the measurement runs on the dedicated per-cycle
        maintenance engine with the VACUUM lane's timeouts, and every
        failure is reported in the block itself.
        """
        from daemon.services.timestamps import now_utc_iso

        guard = BlobBytesGuard()
        guard.captured_at = now_utc_iso()
        guard.threshold_bytes = max(
            0,
            _env_int(
                BLOB_BYTES_ALERT_THRESHOLD_ENV,
                DEFAULT_BLOB_BYTES_ALERT_THRESHOLD,
            ),
        )

        if not _env_flag(BLOB_BYTES_GUARD_KILL_SWITCH_ENV, True):
            guard.skipped_reason = "kill_switch"
            logger.info(
                "checkpoint_cleanup: blob-bytes guard SKIPPED "
                "(kill switch %s=0)",
                BLOB_BYTES_GUARD_KILL_SWITCH_ENV,
            )
            return guard

        from daemon.services.checkpoint_prune import collect_blob_relation_bytes

        try:
            measured = await collect_blob_relation_bytes(self._shared_engine)
        except Exception as exc:  # noqa: BLE001 — belt-and-braces
            logger.warning(
                "[CheckpointPerf] blob relation-bytes guard raised "
                "(%s: %s) — the occupancy signal is unavailable this cycle",
                type(exc).__name__,
                exc,
            )
            guard.skipped_reason = "query_failed"
            return guard

        guard.ran = measured.ran
        guard.skipped_reason = measured.skipped_reason
        guard.total_bytes = measured.total_bytes
        guard.heap_bytes = measured.heap_bytes
        guard.toast_bytes = measured.toast_bytes

        if measured.ran and guard.threshold_bytes > 0:
            guard.over_threshold = guard.total_bytes >= guard.threshold_bytes
            if guard.over_threshold:
                # The OPERATOR-VISIBLE alert. One WARNING line per
                # cycle (the cycle runs at most daily; the backstop
                # does not run this measurement) — the numbers are in
                # the line AND in the audit row.
                guard.alerted = True
                logger.warning(
                    "[CheckpointPerf] CHECKPOINT_BLOB_BYTES_OVER_THRESHOLD "
                    "total_bytes=%d (%.2f GiB) threshold_bytes=%d "
                    "(%.2f GiB) heap_bytes=%d toast_bytes=%d (%.2f GiB) — "
                    "the checkpoint-blob relation is above the alert "
                    "threshold (the space returns only via a rewrite; "
                    "see docs/runbooks/checkpoint-escalation-lane.md)",
                    guard.total_bytes,
                    guard.total_bytes / (1024 ** 3),
                    guard.threshold_bytes,
                    guard.threshold_bytes / (1024 ** 3),
                    guard.heap_bytes,
                    guard.toast_bytes,
                    guard.toast_bytes / (1024 ** 3),
                )
        return guard

    async def _analyze_after_destructive_prune(
        self,
        *,
        rows_summary: "CheckpointRowPruneSummary",
        blobs_summary: "BlobPruneSummary",
        deleted_threads: int = 0,
    ) -> "AnalyzeOutcome":
        """Refresh the planner statistics of the three checkpoint tables.

        Called at the END of a destructive prune path (the auto cycle's
        A→E sequence and the manual ``run_checkpoint_prunes`` arm). The
        DELETE statements change the tables' contents without changing
        PG's planner statistics, so the planner can keep working from a
        row-count picture that no longer matches the table — the
        read-path audit measured that class of plan regression on the
        pinned latest-checkpoint SELECT. Refreshing the statistics right
        after the prune keeps that window closed.

        HONESTY: the measured regression state (8.56 ms vs 0.064 ms) was
        NOT reproducible at audit time (autovacuum had already analyzed;
        the live plan was an index scan) — the pathology is EPISODIC, so
        this is PREVENTION, not a repair of an always-on regression.

        GATE: the sweep fires ONLY when the run actually deleted rows.
        The steady state of the sweep is a no-op (every (thread, ns) pair
        already inside its retention cap) and a no-op sweep must not pay
        for an ANALYZE.

        WHERE: on the DEDICATED per-cycle autocommit maintenance engine
        (the VACUUM lane's engine shape — ``daemon/services/
        checkpoint_prune.py``), never on the hot psycopg saver pool and
        never on the adapter's shared asyncpg pool (both serve the
        checkpoint read path).

        NEVER RAISES: engine-build and per-table failures are logged and
        swallowed — a statistics refresh must never fail the cleanup
        cycle that preceded it.

        Args:
            rows_summary: the Op D (per-thread retention) summary — its
                ``deleted_checkpoints`` / ``deleted_writes`` counters are
                the actual row counts.
            blobs_summary: the Op E (reference-aware blob prune) summary
                — its ``total_deleted`` counter is the actual row count.
            deleted_threads: number of orphaned threads swept by Op A.
                A THREAD count, not a row count — it is a lower-bound
                proxy used ONLY for the "did anything get deleted?"
                gate (an orphaned thread always removes at least one
                ``checkpoints`` row).

        Returns:
            The :class:`AnalyzeOutcome` (also useful for tests).
        """
        # R-e: the two units are SEPARATE — the row counts (checkpoints
        # + writes + blobs) and the thread count (Op A's orphaned
        # threads) are different quantities and must not be summed into
        # one number. The gate still fires when EITHER is non-zero (an
        # orphaned thread always removes at least one checkpoints row),
        # but each number is now reported in its own unit.
        deleted_rows = (
            int(getattr(rows_summary, "deleted_checkpoints", 0) or 0)
            + int(getattr(rows_summary, "deleted_writes", 0) or 0)
            + int(getattr(blobs_summary, "total_deleted", 0) or 0)
        )
        deleted_threads = int(deleted_threads or 0)
        return await analyze_checkpoint_tables_after_prune(
            self._shared_engine,
            deleted_rows=deleted_rows,
            deleted_threads=deleted_threads,
        )

    async def _compute_row_prune_dry_run(
        self,
        *,
        blobs_skipped: list[tuple[str, str, str]] | None = None,
    ) -> CheckpointRowPruneSummary:
        """T1.5 — read-only mirror of Op D for the manual dry-run path.

        Iterates ``find_excess_checkpoint_groups(N)`` like the
        destructive arm, but instead of DELETE statements calls the
        adapter's read-only ``count_writes_excluding`` (T2b) for the
        writes accounting and a non-mutating ``get_checkpoint_ids``-derived
        keep-set arithmetic for the checkpoints accounting. Zero
        DELETE statements; the auto cycle never calls this method
        (INV-1).

        v3.2 projection (R-1): for each excess pair with non-empty
        ``ids_to_keep`` AND whose ``(thread_id, checkpoint_ns)`` is NOT
        in ``blobs_skipped`` (the blob prune's ZERO_REFS / MAX_REFS
        cap skip list — populated by the Op E arm that runs BEFORE
        this Op D dry-run per AM-2 manual-path ordering), the per-pair
        ``count_blobs_referenced_only_by_excess`` computes the
        ``after-row-prune`` bytes (blobs whose ONLY remaining
        referencers are the excess rows D of THIS pass deletes — the
        "referenced by excess only" reading of R-1). Skipped pairs
        contribute 0 per R-4; their excess rows still delete but their
        blobs' reclaimability is unknown (the FE flag covers the
        honesty gap). The ``would_free_bytes_after_row_prune`` field
        on the returned summary is the projection this dry-run hands
        to the wire composer for ``bytes_reclaimable_after_row_prune``.

        ``blobs_skipped`` is keyword-only (no positional drift) and
        defaults to ``None`` (= empty skip-set) so the destructive arm
        does not need to thread the list. Only the manual dry-run path
        passes it (the wire composer needs the projection; auto does
        not — INV-1).
        """
        max_per_thread = self._config.checkpoint_max_per_thread
        summary = CheckpointRowPruneSummary()
        # R-4: a skipped pair's contribution to the projection is 0.
        # Build a set for O(1) membership; the blob prune's skipped
        # list is bounded by total thread+ns pair count.
        skipped_pair_keys: set[tuple[str, str]] = {
            (tid, ns) for (tid, ns, _reason) in (blobs_skipped or [])
        }
        try:
            # T1.4 — scanned_pairs (one extra read-only GROUP BY; no
            # delete-behavior change; mirrors the destructive arm).
            all_pairs = await self._checkpointer.find_all_thread_ns_pairs()
            summary.scanned_pairs = len(all_pairs)
            # Track-1 item 4 — the version census reuses this scan (the
            # dry-run arm reads the same GROUP BY the destructive arm
            # does — no second scan).
            self._apply_version_census_fields(summary, all_pairs)
            excess_pairs = await self._checkpointer.find_excess_checkpoint_groups(
                max_per_thread
            )
            summary.excess_pairs = len(excess_pairs)
            for thread_id, checkpoint_ns, cnt in excess_pairs:
                # ``cnt`` is the pair's checkpoint count (from the HAVING
                # filter); keep the most recent ``max_per_thread`` and
                # would-delete ``cnt - N``.
                would_delete_cps = max(0, cnt - max_per_thread)
                ids_to_keep_list = await self._checkpointer.get_checkpoint_ids(
                    thread_id, checkpoint_ns, max_per_thread
                )
                ids_to_keep = set(ids_to_keep_list)
                if ids_to_keep:
                    would_delete_writes = await self._checkpointer.count_writes_excluding(
                        thread_id, checkpoint_ns, ids_to_keep
                    )
                else:
                    would_delete_writes = 0
                summary.would_delete_checkpoints += would_delete_cps
                summary.would_delete_writes += would_delete_writes
                # v3.2 projection (R-1): per-pair ``after`` bytes —
                # blobs referenced ONLY by excess rows D will delete.
                # R-4: skipped pairs contribute 0 (their blobs'
                # reclaimability is unknown; the FE flag covers the
                # honesty gap). Empty keep_ids (max_per_thread=0 edge)
                # short-circuits — see adapter docstring for the set
                # algebra; we simply do not query in that case.
                if (
                    ids_to_keep
                    and (thread_id, checkpoint_ns) not in skipped_pair_keys
                ):
                    _cnt_after, bytes_after = (
                        await self._checkpointer
                        .count_blobs_referenced_only_by_excess(
                            thread_id, checkpoint_ns, ids_to_keep
                        )
                    )
                    summary.would_free_bytes_after_row_prune += bytes_after
            logger.debug(
                f"Op D dry-run: scanned={summary.scanned_pairs} "
                f"excess={summary.excess_pairs} "
                f"would_delete_checkpoints={summary.would_delete_checkpoints} "
                f"would_delete_writes={summary.would_delete_writes} "
                f"would_free_bytes_after_row_prune={summary.would_free_bytes_after_row_prune} "
                f"skipped_excluded={len(skipped_pair_keys & {(t, n) for t, n, _c in excess_pairs})}"
            )
        except Exception as e:
            # Mirror the destructive arm's per-op isolation (INV-1):
            # the dry-run is an informational scan, a failure here
            # must not abort the whole entry point — we surface the
            # partial counts we managed to compute.
            logger.error(f"Op D dry-run scan failed: {e}")
        return summary

    async def run_checkpoint_prunes(
        self, *, destructive: bool | None, vacuum_full: bool = False
    ) -> CheckpointRunResult:
        """MANUAL-ONLY entry point — Op E → Op D (AM-2, BLOCKING).

        Used by :class:`daemon.services.maintenance_api_service.MaintenanceApiService`
        for ``POST /api/maintenance/checkpoint-cleanup/dry-run`` and
        ``POST /api/maintenance/checkpoint-cleanup/execute``. The auto
        ``execute()`` MUST NOT route through this method (INV-1 / INV-9);
        the AST pin in
        ``tests/integration/test_checkpoint_cleanup_job_wiring_pin.py``
        asserts ``execute()``'s body does not call this method.

        v1.1 — VACUUM FULL is a MANUAL-ONLY escalation. The
        ``vacuum_full`` kwarg is threaded to
        ``_run_vacuum_full_after_cleanup`` AFTER the destructive prune
        completes (the single permitted intra-class call site —
        F1(iii) EXACT-CHAIN pin). The auto ``execute()`` does NOT
        accept or pass this kwarg (INV-1/INV-9 + the new AST pins);
        the dry-run path never escalates — the FULL arm is gated on
        ``destructive_effective`` as well, so even a stray
        ``vacuum_full=True`` on a destructive=False call is a no-op
        (defense-in-depth: the API service never passes the flag on
        the preview path).

        Order rationale (W-1 mechanism restated v3 / AM-2 BLOCKING):
        Op E runs BEFORE Op D in the manual path. The dry-run's
        anti-join counts blobs referenced by ANY REMAINING checkpoint
        row; under the old D-first order every server check PASSES (the
        byte-equality gate compares the echo against the STORED dry-run
        row, so it always matches) and the failure is SILENT
        over-deletion: Op D unreferences blobs the subsequent blob pass
        then deletes beyond the confirmed echo. E-first keeps
        ``actual == expected`` on the happy path; the auto-cycle keeps
        D→E (INV-1). No post-run actual-vs-expected completion gate
        ever lands (INV-13) — the AM-2 regression pin (test 57 + case
        44 freed-bytes) is the catcher.

        The manual dry-run's blob arm is still FORCED
        ``destructive=False`` (read-only preview fidelity). There is
        no env inheritance to guard against anymore — the env dual-arm
        was removed by ``feature/blob-prune-default-on``, so the
        explicit kwarg is the sole arbiter. Dry-run E→D mirrors
        destructive E→D for preview fidelity (both dry-run arms are
        read-only; ordering is immaterial for correctness there, but
        the preview should not lie about the order it will run in).
        Residual cost of E-first (accepted per decision-log AM-2):
        blobs referenced only by excess rows survive one extra cycle —
        conservative under-delete, self-healing.
        """
        t0 = time.perf_counter()
        # MANUAL entry-point blob arm — destructive-by-default
        # (feature/blob-prune-default-on). ``None`` lands on
        # ``destructive=True`` (the auto cycle path); ``False`` keeps
        # the manual preview read-only; ``True`` is the
        # ``/execute`` confirmation path. The historical INV-2 rule
        # (``manual preview never inherits an armed env``) is now
        # trivial — there is no env to inherit from; the kwarg is the
        # sole arbiter.
        # FIX C (fix cycle 1): the coercion must actually deliver the
        # documented None→True semantics — the old ``bool(destructive)``
        # coerced None to False (dry-run), silently inverting the
        # contract. The coerced value drives BOTH arms so a None call
        # composes identically to an explicit True call.
        destructive_effective = (
            destructive if destructive is not None else True
        )
        blobs = await self._prune_unreferenced_blobs(
            destructive=destructive_effective
        )
        if not isinstance(blobs, BlobPruneSummary):  # belt-and-braces typing guard
            blobs = BlobPruneSummary()
        if destructive_effective:
            rows = await self._prune_per_thread_checkpoints()
        else:
            # v3.2 (R-4): pass the blob prune's ``skipped[]`` so the
            # projection subtracts skipped pairs (their excess rows
            # still delete; their blobs' reclaimability is unknown).
            rows = await self._compute_row_prune_dry_run(
                blobs_skipped=blobs.skipped,
            )
        skipped_truncated = len(blobs.skipped) > 1000
        # ── Post-prune statistics refresh (ANALYZE) ──────────────────────
        # Sits between the destructive prune and the optional VACUUM FULL
        # escalation: the planner's statistics must describe the table as
        # it is AFTER the prune. The gate is the delete count — the
        # dry-run arm deletes nothing, so its counters stay at 0 and the
        # sweep is skipped.
        await self._analyze_after_destructive_prune(
            rows_summary=rows,
            blobs_summary=blobs,
        )
        # v1.1 — the FULL phase runs LAST, strictly AFTER the
        # destructive prune completes (F8a spy-order pin). Dry-runs
        # never escalate; refusals ride the result so the operator
        # sees WHY no FULL ran.
        full_result: VacuumFullResult | None = None
        if vacuum_full and destructive_effective:
            full_result = await self._run_vacuum_full_after_cleanup(
                vacuum_full=True
            )
        duration_ms = int((time.perf_counter() - t0) * 1000)
        # Track-1 item 4 — the version census rides the MANUAL run's
        # summary too (the same reliable channel as the auto cycle).
        try:
            version_census = await self._collect_version_census(rows)
        except Exception as e:  # noqa: BLE001 — a census never fails a run
            logger.error(
                f"Version census failed: {e} — the run continues without "
                f"the census block",
                exc_info=True,
            )
            version_census = None
        return CheckpointRunResult(
            rows=rows,
            blobs=blobs,
            duration_ms=duration_ms,
            skipped_truncated=skipped_truncated,
            vacuum_full=full_result,
            version_census=version_census,
        )

    # ── VACUUM FULL escalation (MANUAL-ONLY, v1.1) ──────────────────────────

    async def _run_vacuum_full_after_cleanup(
        self, *, vacuum_full: bool
    ) -> VacuumFullResult:
        """MANUAL-ONLY — VACUUM FULL escalation after the destructive
        prune (maintenance-tabs-vacuum v1.1).

        NEVER reachable from the auto ``execute()``: the AST pin set
        in ``tests/integration/test_checkpoint_cleanup_job_wiring_pin.py``
        (class ``TestVacuumFullStructuralGuard``) enforces (BL-1/F1(i))
        that ``execute()``'s intra-class closure cannot reach this
        method, (BL-2) that this is the daemon's single definition
        site, (F1(ii)) that no subclass exists, and (F1(iii)) that the
        SOLE daemon-wide call site is inside
        ``run_checkpoint_prunes``. The scheduled lane is structurally
        incapable of escalation — this method exists for the
        operator-opted interactive lane only (decisions.md §D-4).

        Arms:
        * ``vacuum_full=False`` → immediate no-op
          (``escalated=False, vacuumed_tables=(), duration_ms=0``),
          zero DB work, no engine built.
        * Refuse — the headroom pre-flight (task 2.9) fails:
          ``escalated=False`` + ``refusal_reason='insufficient_free_space'``
          + free/required populated, ZERO VACUUM FULL issued.
        * Degrade-to-skip — the headroom pre-flight is unavailable
          (remote DB / unresolvable tablespace path / ``os.statvfs``
          failure): log WARNING, ``headroom_check_skipped=True``, FULL
          still proceeds (the residual ENOSPC path — task 2.11 — is
          the only safety net).
        * FULL — dedicated autocommit NullPool engine (task 2.10) with
          the long VACUUM_FULL_* timeouts, ``VACUUM FULL <table>``
          against exactly ``checkpoints``, ``checkpoint_writes``,
          ``checkpoint_blobs`` IN THAT ORDER (§D-7.5); engine disposed
          in ``finally`` even on a mid-sequence raise.

        Co-location limitation (task 2.9, documented): the free-space
        check stats the tablespace path from the DAEMON host, so it is
        only meaningful when the daemon shares a filesystem view with
        the PG server. Remote-DB topologies degrade-to-skip by design.

        The per-statement FULL work runs via ``asyncio.to_thread`` —
        a VACUUM FULL may legitimately hold its ACCESS EXCLUSIVE lock
        for many minutes and must never block the event loop.

        Raises:
            sqlalchemy.exc.OperationalError: PG SQLSTATE 53100
            (residual ENOSPC race) propagates UNSWALLOWED — the caller
            ``MaintenanceApiService._execute_run`` stamps
            ``error_json={'code': 'vacuum_full_enospc',
            'retriable': True}`` on the audit row.
        """
        t0 = time.perf_counter()
        # No-op arm — immediate, zero DB work, no engine built.
        if not vacuum_full:
            return VacuumFullResult()
        # Engine gate — the escalation needs a PG shared engine to
        # derive the FULL engine URL from (task 2.10). Unwired /
        # non-PG constructors refuse the escalation outright; this is
        # a legacy/test-shape defense, never hit on the wired daemon
        # (manager.py passes ``shared_engine=self._engine`` and the
        # API service execute() gate already ensures a PG backend).
        if (
            self._shared_engine is None
            or self._shared_engine.dialect.name != "postgresql"
        ):
            logger.warning(
                "VACUUM FULL escalation refused: no PostgreSQL shared "
                "engine wired onto CheckpointCleanupJob (dialect=%r) "
                "— the interactive FULL lane needs the manager wiring",
                (
                    None
                    if self._shared_engine is None
                    else self._shared_engine.dialect.name
                ),
            )
            return VacuumFullResult(
                escalated=False,
                refusal_reason="headroom_check_unavailable",
                headroom_check_skipped=True,
            )
        engine = self._build_vacuum_full_engine()
        vacuumed: list[str] = []
        try:
            headroom = await asyncio.to_thread(
                self._check_vacuum_full_headroom, engine
            )
            if headroom.refuse:
                # Refuse-to-escalate — ZERO VACUUM FULL issued; the
                # operator sees the refusal in the run result.
                logger.warning(
                    "VACUUM FULL escalation refused: insufficient free "
                    "space (free=%s bytes < required=%s bytes = table "
                    "bytes × 1.5 safety factor)",
                    headroom.free_bytes,
                    headroom.required_bytes,
                )
                return VacuumFullResult(
                    escalated=False,
                    refusal_reason="insufficient_free_space",
                    free_bytes=headroom.free_bytes,
                    required_bytes=headroom.required_bytes,
                    headroom_check_skipped=False,
                )
            before_bytes = headroom.tables_bytes
            for table in _VACUUM_FULL_TABLES:
                await asyncio.to_thread(
                    self._vacuum_full_one_table, engine, table
                )
                vacuumed.append(table)
            duration_ms = int((time.perf_counter() - t0) * 1000)
            # Best-effort reclaim accounting: the headroom round-trip
            # already measured the pre-FULL relation size; one more
            # identical round-trip gives the post-FULL delta. Any
            # failure here is informational (None), never fatal.
            bytes_reclaimed: int | None = None
            if before_bytes is not None:
                try:
                    after_bytes = await asyncio.to_thread(
                        self._sum_full_table_bytes, engine
                    )
                except Exception as exc:  # noqa: BLE001 — post-FULL accounting is best-effort: non-fatal by contract, logged for forensics
                    logger.warning(
                        "VACUUM FULL reclaim accounting SKIPPED: "
                        "post-FULL table size query failed (%s: %s) — "
                        "bytes_reclaimed stays None (best-effort "
                        "accounting, never fatal)",
                        type(exc).__name__,
                        exc,
                    )
                    after_bytes = None
                if after_bytes is not None:
                    bytes_reclaimed = max(0, before_bytes - after_bytes)
            return VacuumFullResult(
                escalated=True,
                vacuumed_tables=tuple(vacuumed),
                duration_ms=duration_ms,
                bytes_reclaimed=bytes_reclaimed,
                headroom_check_skipped=headroom.skipped,
            )
        finally:
            # Per-cycle engine — ALWAYS disposed (NullPool + dispose
            # in ``finally``; task 2.4(e)). The ENOSPC raise path
            # disposes too.
            engine.dispose()

    def _check_vacuum_full_headroom(
        self, engine: Engine
    ) -> _HeadroomOutcome:
        """Free-space headroom pre-flight (task 2.9, B3 re-spec).

        Resolves the tablespace PATH via ``pg_tablespace_location``
        (``reltablespace=0`` → ``pg_default`` → empty string → falls
        back to ``SHOW data_directory``), stats it DAEMON-side
        (``os.statvfs`` → ``f_bavail * f_frsize`` — free bytes
        available to non-root, NOT the reserved-space-agnostic
        ``f_bfree``), and compares against
        ``sum(pg_relation_size(3 tables)) × 1.5`` (one round-trip;
        the safety factor covers WAL/CLOG churn during the rewrite).

        DEGRADE-TO-SKIP (never refuses): remote DB (engine URL host
        not local/unix-socket — the daemon-side statvfs would be
        meaningless), unresolvable tablespace path, or ``os.statvfs``
        raising OSError (permission / remote mount). Skips log one
        WARNING and return ``skipped=True`` with ``refuse=False`` —
        the FULL proceeds; the residual ENOSPC path is the only
        safety net (task 2.11).
        """
        url = self._shared_engine.url
        host = (url.host or "").lower()
        local_host = host in {
            "",
            "localhost",
            "127.0.0.1",
            "::1",
            "0.0.0.0",
        } or host.startswith("/")
        if not local_host:
            logger.warning(
                "VACUUM FULL headroom check SKIPPED: the DB is remote "
                "(host=%s) — the daemon-side statvfs would not reflect "
                "the PG host's filesystem; relying on the residual "
                "ENOSPC path",
                host or "<unix-socket>",
            )
            return _SKIP_OUTCOME
        try:
            with engine.connect() as conn:
                tablespace_path = conn.execute(
                    text(_VACUUM_FULL_TABLESPACE_PATH_SQL)
                ).scalar()
                if not tablespace_path:
                    # pg_default (reltablespace=0) lives IN the data
                    # directory — the location comes back empty/NULL.
                    tablespace_path = conn.execute(
                        text(_VACUUM_FULL_DATA_DIRECTORY_SQL)
                    ).scalar()
        except Exception as exc:  # noqa: BLE001 — degrade, never refuse
            logger.warning(
                "VACUUM FULL headroom check SKIPPED: tablespace path "
                "query failed (%s: %s) — relying on the residual "
                "ENOSPC path",
                type(exc).__name__,
                exc,
            )
            return _SKIP_OUTCOME
        if not tablespace_path:
            logger.warning(
                "VACUUM FULL headroom check SKIPPED: tablespace path "
                "unresolvable (empty pg_default location AND no data "
                "directory) — relying on the residual ENOSPC path"
            )
            return _SKIP_OUTCOME
        # Tunnel-topology heuristic (R6 hardening 2026-10-12): a
        # loopback listener AND a locally-resolvable tablespace /
        # data_directory path is NOT proof of daemon/PG co-location —
        # SSH-tunnel topologies (and similar port-forward shims) can
        # false-positive: the statvfs below measures the DAEMON
        # host's disk, not the PG host's. The pass/refuse decision
        # still stands; residual ENOSPC (B4 / task 2.11) is the
        # safety net — this WARNING is a HEURISTIC signal for
        # operators / dashboards, not a refusal. Excludes the
        # canonical <unix-socket> form (no host): unix-socket
        # co-location is the same-host canonical case, not
        # suspicious. ``os.path.exists`` is the "locally-resolvable"
        # test — the warning fires exactly when the daemon is about
        # to trust a daemon-side statvfs of the resolved path (a
        # non-resolvable path fails statvfs below and takes the
        # degrade-to-skip branch instead).
        if not host.startswith("/") and os.path.exists(tablespace_path):
            logger.warning(
                "VACUUM FULL headroom heuristic: loopback listener "
                "(host=%s) AND locally-resolvable path %r is NOT proof "
                "of daemon/PG co-location; SSH-tunnel topologies can "
                "false-positive (the statvfs measures the DAEMON host's "
                "disk, not the PG host's). The residual ENOSPC catch "
                "(B4 / task 2.11) is the safety net; the headroom "
                "check still stands.",
                host or "<loopback>",
                tablespace_path,
            )
        try:
            stat = os.statvfs(tablespace_path)
        except OSError as exc:
            logger.warning(
                "VACUUM FULL headroom check SKIPPED: os.statvfs(%r) "
                "raised OSError(%s) (permission / remote mount the "
                "daemon cannot see) — relying on the residual ENOSPC "
                "path",
                tablespace_path,
                exc.errno,
            )
            return _SKIP_OUTCOME
        free_bytes = stat.f_bavail * stat.f_frsize
        try:
            with engine.connect() as conn:
                tables_bytes = conn.execute(
                    text(_VACUUM_FULL_TABLE_BYTES_SQL)
                ).scalar()
        except Exception as exc:  # noqa: BLE001 — degrade, never refuse
            logger.warning(
                "VACUUM FULL headroom check SKIPPED: table size query "
                "failed (%s: %s) — relying on the residual ENOSPC path",
                type(exc).__name__,
                exc,
            )
            # Variant skip: statvfs already succeeded, so the measured
            # free bytes ride the shared skip shape (T2).
            return _SKIP_OUTCOME._replace(free_bytes=free_bytes)
        tables_bytes = int(tables_bytes or 0)
        required_bytes = int(tables_bytes * 1.5)
        # R6 INFO-log at headroom-check completion — the resolved
        # path + free_bytes + required_bytes + decision
        # (pass/refuse). Lets operators / dashboards correlate
        # refusal decisions with the underlying filesystem state
        # without scraping the WARNING logs.
        decision = "pass" if free_bytes >= required_bytes else "refuse"
        logger.info(
            "VACUUM FULL headroom check COMPLETED: path=%r free_bytes=%d "
            "required_bytes=%d decision=%s",
            tablespace_path,
            free_bytes,
            required_bytes,
            decision,
        )
        return _HeadroomOutcome(
            skipped=False,
            free_bytes=free_bytes,
            required_bytes=required_bytes,
            tables_bytes=tables_bytes,
            refuse=free_bytes < required_bytes,
        )

    def _vacuum_full_one_table(self, engine: Engine, table: str) -> None:
        """Issue ONE ``VACUUM FULL <table>`` on the dedicated engine.

        ``table`` comes from the hard-coded ``_VACUUM_FULL_TABLES``
        tuple (§D-7.5 — no interpolation of caller-supplied names).
        ``autocommit=True`` on the dedicated engine makes each FULL
        its own implicit transaction (VACUUM cannot run inside an
        explicit transaction block).
        """
        sql = f"VACUUM FULL {table}"
        with engine.connect() as conn:
            conn.execute(text(sql))
            # The autocommit engine commits per-statement
            # automatically; no manual commit needed.

    def _sum_full_table_bytes(self, engine: Engine) -> int:
        """Post-FULL summed relation size of the 3 tables (one
        round-trip) — the reclaim-accounting delta leg. A ``NULL`` /
        absent scalar coalesces to 0 (``scalar() or 0``); DB errors
        PROPAGATE to the caller, which treats them as informational
        (post-FULL accounting is best-effort, non-fatal, logged for
        forensics)."""
        with engine.connect() as conn:
            return int(conn.execute(text(_VACUUM_FULL_TABLE_BYTES_SQL)).scalar() or 0)

    def _build_vacuum_full_engine(self) -> Engine:
        """Build the per-cycle dedicated VACUUM FULL engine (task 2.10).

        Thin consumer of the shared
        ``daemon.services.vacuum_engine.create_vacuum_engine`` (tidier
        pass T1 — the shape formerly duplicated from
        ``VacuumMaintenanceJob._build_vacuum_engine``): the same URL
        source (the shared engine, rendered with credentials), the
        same ``autocommit=True`` (VACUUM FULL cannot run inside an
        explicit transaction) + ``NullPool`` (per-cycle, disposed in
        the caller's ``finally``) + ``echo=False`` — but with the
        LONGER ``VACUUM_FULL_*`` timeouts (60min / 5min / 2min)
        because a heap rewrite legitimately runs for many minutes on
        a large table. The trailing
        ``PG_SESSION_CONNECT_ARGS['options']`` (inside the shared
        builder) preserves the daemon's UTC session frame for the
        FULL connection.
        """
        return create_vacuum_engine(
            self._shared_engine,
            statement_ms=VACUUM_FULL_STATEMENT_TIMEOUT_MS,
            lock_ms=VACUUM_FULL_LOCK_TIMEOUT_MS,
            idle_ms=VACUUM_FULL_IDLE_IN_TXN_TIMEOUT_MS,
        )

    # ── Helper Methods ─────────────────────────────────────────────────────────

    async def _cleanup_instance(self, instance_id: str) -> int | None:
        """Delete instance record, checkpoint data, and in-memory state for an instance.

        Performs the full cleanup sequence in order:
        0. Re-verify the instance is still in a terminal status (TOCTOU guard).
           Between the time the maintenance job listed terminal instances and
           now, the instance could have been resumed by a new job. Re-fetching
           and re-checking prevents deleting a record that is no longer
           eligible for cleanup.
        1. Delete instance record from instances.db (cascades to hierarchy,
           tasks, events, message_queue tables).
        2. Delete checkpoint data from checkpoints.db (via adelete_thread).
        2.5. Prune the ``message_metadata`` side-table rows for the thread
           (T5.19 — merge precondition, architect §3). The side table has no
           FK on either backend, so without this step a deleted instance's
           rows would accumulate forever. Never-raise: a prune failure is
           logged as a WARNING and tolerated — orphaned rows are
           over-record-only and never join the read path.
        3. Invoke the on_instance_deleted callback to release in-memory state
           (graph cache, graph tasks, request registry) — only if the
           instance record was actually deleted.

        Rationale for this order:
        - If instance delete fails → checkpoint data is preserved, and the
          next maintenance cycle will retry cleanly.
        - If instance delete succeeds but checkpoint deletion fails → the
          orphan checkpoint thread is naturally swept by Operation A
          (_cleanup_orphaned_threads) on the next cycle.
        - The side-table prune (2.5) runs only after checkpoint deletion
          succeeded and before in-memory state is released, mirroring the
          architect §3 anchor ordering.

        If the instance record is not found in the DB (deleted by another
        process between query and delete), a warning is logged and both the
        checkpoint deletion and the in-memory callback are skipped. The
        orphan checkpoint data, if any, is left to Operation A to sweep.

        Args:
            instance_id: The instance ID to clean up.
        """
        # 0. TOCTOU guard — re-verify the instance is still terminal.
        # Between listing terminal instances and acting on them, the instance
        # could have been resumed by a new job. Skip in that case.
        # If the instance is already gone (get returns None), fall through
        # so the delete + checkpoint sweep still runs as a self-heal.
        instance = self._instance_repo.get(instance_id)
        if instance and instance.status not in TERMINAL_STATUSES:
            logger.debug(
                f"Instance {instance_id[:8]}... no longer terminal, skipping"
            )
            return

        # 1. Delete instance record from instances.db (with cascade)
        result = self._instance_repo.delete(instance_id)
        if not result.get("deleted", False):
            logger.warning(
                f"Instance record not found during cleanup: {instance_id[:8]}... "
                f"(skipping checkpoint and in-memory cleanup)"
            )
            return None

        # 2. Delete checkpoint data from checkpoints.db
        await self._checkpointer.adelete_thread(instance_id)

        # 2.5. Prune the message_metadata side-table rows for this thread
        # (T5.19 — merge precondition, architect §3). The side table has
        # no FK on either backend, so a deleted instance's rows would
        # otherwise persist forever (growth ≈ 2–4 rows/turn × turns ×
        # instances). Positioned AFTER adelete_thread / BEFORE the
        # in-memory callback per the architect §3 anchor.
        #
        # NEVER-RAISE GUARD (W3): adelete_thread already succeeded above;
        # a prune failure MUST NOT raise out of _cleanup_instance —
        # orphaned side-table rows are tolerated (over-record-only, they
        # never join the read path), a broken instance teardown is not.
        # The repo is SYNC (decisions.md D14) — bridged via
        # asyncio.to_thread like every other consumer of this repo.
        #
        # Returned to the caller so loop callers can aggregate a single
        # per-sweep INFO summary line (per-thread DEBUG; summary at INFO).
        pruned_rows: int | None = None
        if self._message_metadata_repo is not None:
            pruned_rows = 0
            try:
                deleted_rows = await asyncio.to_thread(
                    self._message_metadata_repo.delete_for_thread, instance_id
                )
                pruned_rows = deleted_rows
                # Per-thread emit demoted to DEBUG (formerly INFO). The
                # per-call INFO line fired on every maintenance tick,
                # typically with ``deleted=0`` (rows already gone), and
                # produced multi-thread/second noise during orphan /
                # TTL sweeps. Loop callers aggregate into ONE INFO
                # summary at the end of the sweep (search
                # ``message_metadata prune: summary``). One-shot
                # callers (e.g. ``hard_delete_instance``) keep exactly
                # one INFO line per invocation.
                logger.debug(
                    f"message_metadata prune: deleted {deleted_rows} row(s) "
                    f"for thread {instance_id[:8]}..."
                )
            except Exception:
                logger.warning(
                    f"message_metadata prune failed for {instance_id[:8]}... "
                    "— orphans tolerated (never-raise guard)",
                    exc_info=True,
                )

        # 3. Clean up in-memory state via callback (if provided).
        # The callback is best-effort in-memory cleanup, so we isolate it
        # from the surrounding flow: a failure here must not undo the
        # already-completed DB cleanup.
        if self._on_instance_deleted is not None:
            try:
                self._on_instance_deleted(instance_id)
            except Exception as e:
                logger.warning(
                    f"In-memory cleanup callback failed for {instance_id[:8]}...: {e}"
                )

        return pruned_rows

    def _get_all_instance_ids(self) -> set[str]:
        """Get all instance IDs from the instance repository.

        Returns:
            Set of all instance_id strings.
        """
        instance_ids: set[str] = set()

        # List instances in batches to avoid memory issues
        offset = 0
        limit = 100

        while True:
            # Flat pagination — ``SQLModelInstanceRepository.list`` returns the
            # 3-tuple ``(instances, total, truncated)``; this call discards ``truncated``.
            instances, total, _ = self._instance_repo.list(limit=limit, offset=offset)
            for inst in instances:
                instance_ids.add(inst.instance_id)

            offset += limit
            if offset >= total:
                break

        return instance_ids

    def _get_protected_instance_ids(self) -> set[str]:
        """Return the set of instance IDs that must NEVER be deleted by cleanup.

        The protected set is the union of every pinned instance's tree
        root's full subtree: a pinned instance always resolves up to
        its tree root via :meth:`SQLModelInstanceRepository.get_tree_root_id`,
        and the entire subtree under that root (the root itself plus
        every descendant) is collected via
        :meth:`SQLModelInstanceRepository.get_cascade_tree_ids`. This means a
        pinned child protects all of its siblings + cousins + their
        descendants under the same root.

        P1 (phase1-plan.md T6, R6, C11): enumeration switched from the
        transient ``get_tree_ids`` to the kill-switch wrapper
        ``get_cascade_tree_ids``. Polarity change: terminal descendants of
        a pinned root are now protected (previously the transient set
        could miss them when their hierarchy rows were deleted, allowing
        premature TTL purge). Matches user pin intent. Observable via the
        ``pinned_subtree_terminal_count`` metric emitted from
        :meth:`execute` so the polarity change is not silent.

        Returns an empty ``set`` when ``self._ui_prefs_repo is None``
        (the UI-prefs repo has not been wired) — that is the
        backward-compatible mode the existing tests rely on.

        Fail-safe contract: a ``get_pinned_instance_ids()`` failure is
        NOT swallowed into an empty set. Pinned instances are
        user-visible protection with a guarantee that they (and their
        subtree) are never deletable; degrading to "no protection" on a
        transient prefs-DB error would silently violate that guarantee.
        The exception propagates so the per-operation ``try/except`` in
        the callers (``_cleanup_expired_terminal``, ``_enforce_history_cap``)
        skips the entire cleanup cycle and the next cycle retries.

        Returns:
            ``set`` of protected ``instance_id`` strings. Empty when
            no instances are pinned OR when ``ui_prefs_repo`` was
            not provided. Raises whatever ``get_pinned_instance_ids``
            raises when the lookup fails.
        """
        if self._ui_prefs_repo is None:
            # UI-prefs repo not wired — backward-compatible mode the
            # existing tests rely on. No protection is possible without
            # the repo, so an empty set is the only safe answer here.
            return set()

        # Fail-closed protection: a pinned-set lookup failure propagates
        # (never degrades to "no protection") so the per-op try/except in
        # the callers skips the cycle and the next cycle retries.
        pinned_ids = self._ui_prefs_repo.get_pinned_instance_ids()

        if not pinned_ids:
            return set()

        # Resolve each pinned ID up to its tree root, dedupe, then collect
        # each root's full subtree. This bounds the round-trip count to
        # O(unique_roots + total_pinned) — typically small.
        protected: set[str] = set()
        roots: set[str] = set()
        for pinned_id in pinned_ids:
            root_id = self._instance_repo.get_tree_root_id(pinned_id)
            if root_id is None:
                # A missing ancestor or traversal depth cap can leave a live
                # pinned instance unreachable. Fail-protect its subtree.
                existing = self._instance_repo.get(pinned_id)
                if existing is not None:
                    logger.warning(
                        "Pinned instance %s has a broken parent chain or depth limit "
                        "was reached; protecting it as its own root",
                        pinned_id,
                    )
                    protected.update(
                        self._instance_repo.get_cascade_tree_ids(pinned_id)
                    )
                continue
            roots.add(root_id)

        for root_id in roots:
            subtree = self._instance_repo.get_cascade_tree_ids(root_id)
            protected.update(subtree)

        return protected

    def _find_expired_terminal_instances(self, cutoff: datetime) -> list[str]:
        """Find terminal instances older than the cutoff time.

        Args:
            cutoff: Datetime threshold. Instances with updated_at before this
                   are considered expired.

        Returns:
            List of instance_id strings for expired terminal instances.
        """
        expired: list[str] = []
        cutoff_str = cutoff.isoformat()

        # List instances by each terminal status
        for status in TERMINAL_STATUSES:
            offset = 0
            limit = 100

            while True:
                # Flat pagination — ``SQLModelInstanceRepository.list`` returns the
                # 3-tuple ``(instances, total, truncated)``; this call discards ``truncated``.
                instances, total, _ = self._instance_repo.list(
                    status=status, limit=limit, offset=offset
                )

                for inst in instances:
                    # Check if instance is older than cutoff
                    if inst.updated_at and inst.updated_at < cutoff_str:
                        expired.append(inst.instance_id)

                offset += limit
                if offset >= total:
                    break

        return expired

    def _get_terminal_instances_ordered_by_age(self) -> list[str]:
        """Get all terminal instances ordered by age (oldest first).

        Iterates every status in TERMINAL_STATUSES, so the result includes all
        terminal instances regardless of whether they have checkpoint data.

        Returns:
            List of instance_id strings for terminal instances, oldest first.
        """
        terminal_instances: list[tuple[str, str]] = []  # (instance_id, updated_at)

        for status in TERMINAL_STATUSES:
            offset = 0
            limit = 100

            while True:
                # Flat pagination — ``SQLModelInstanceRepository.list`` returns the
                # 3-tuple ``(instances, total, truncated)``; this call discards ``truncated``.
                instances, total, _ = self._instance_repo.list(
                    status=status, limit=limit, offset=offset
                )

                for inst in instances:
                    terminal_instances.append((inst.instance_id, inst.updated_at or ""))

                offset += limit
                if offset >= total:
                    break

        # Sort by updated_at (oldest first)
        terminal_instances.sort(key=lambda x: x[1])

        return [inst_id for inst_id, _ in terminal_instances]

    async def _prune_thread_checkpoints(
        self,
        thread_id: str,
        checkpoint_ns: str,
        max_per_thread: int,
    ) -> tuple[int, int]:
        """Prune checkpoints for a specific (thread_id, checkpoint_ns), keeping only the latest N.

        Uses the CheckpointerAdapter to:
        1. Find checkpoint_ids to KEEP (most recent N by lexicographic DESC).
        2. Delete checkpoints NOT in keep list.
        3. Delete corresponding writes NOT in keep list.

        checkpoint_id is a UUID string where lexicographic ordering equals
        chronological ordering, so the adapter's "newest first" ordering gives
        the most recent checkpoints.

        Args:
            thread_id: The thread ID to prune.
            checkpoint_ns: The checkpoint namespace to prune.
            max_per_thread: Number of checkpoints to keep.

        Returns:
            Tuple ``(deleted_checkpoints, deleted_writes)``. T1.4 — the
            previous shape returned only ``deleted_checkpoints``; the
            summary capture needs BOTH per-pair delete counts. Existing
            call sites that only consumed the int return (none — the
            ``_prune_per_thread_checkpoints`` caller is the only consumer)
            have been updated; the
            ``observed_total_deleted`` accumulation is joined with a new
            ``observed_total_deleted_writes`` accumulator (W7 live-count
            pattern, mirrors the existing checkpoint accumulator).
        """
        # Step 1: Get checkpoint_ids to KEEP (most recent N)
        ids_to_keep_list = await self._checkpointer.get_checkpoint_ids(
            thread_id, checkpoint_ns, max_per_thread
        )
        ids_to_keep = set(ids_to_keep_list)

        if not ids_to_keep:
            return (0, 0)

        # Step 2: Delete checkpoints NOT in keep list
        checkpoint_rows = await self._checkpointer.delete_checkpoints_excluding(
            thread_id, checkpoint_ns, ids_to_keep
        )

        # Step 3: Delete corresponding writes NOT in keep list
        write_rows = await self._checkpointer.delete_writes_excluding(
            thread_id, checkpoint_ns, ids_to_keep
        )

        return (checkpoint_rows, write_rows)
