"""Holder-derived job-lock reclaim criterion — seam ``job-lock-reaper-act``.

WHY THIS MODULE EXISTS
-----------------------
The shipped ``job_locks`` reclaim criterion is TERMINALITY-ONLY.
``LockRepository.clear_stale_job_locks``
(``daemon/repositories/job_queue/lock_repository.py`` — the
``DELETE FROM job_locks WHERE job_id NOT IN (… active/queued …)``
statement) runs from the ALWAYS-ON legacy sweep
(``daemon/services/job_lock_sweep.py``, every
``job_lock_sweep_interval_seconds`` = 90 s). It joins ``job_queue_items``
ONLY: it never reads ``instances``, so a lock whose HOLDER is dead while
its JobItem still reads ``active`` is invisible to it and the queue's
slot stays occupied forever (``uq_job_locks_slot`` on
``(project_id, queue_id, lock_slot)``).

The ENGINE observer registration for the same job
(``daemon/services/engine/estate.py``, ``job_id="job-lock"``) is NOT an
arming surface: ``JobSpec`` carries no ``execute_fn``, so the engine can
only shadow-observe (``SKIPPED_SHADOW``), and the per-job
``SERVICES_JOB_LOCK_SWEEP_USE_ENGINE`` flag is env-only and computed —
no managed-key surface exists. THE ALWAYS-ON LEGACY SWEEP IS THE TARGET,
and this module rides it.

THE CRITERION — one holder-death verdict, two job legs
-------------------------------------------------------
The verdict answers ONE question: **is the HOLDER provably dead?** Two
ways to answer YES, both from the holder's OWN observable state:

DEAD-1 — TERMINAL STATUS (single sample). The holder's ``instances.status``
is in ``daemon.constants.TERMINAL_INSTANCE_STATUSES``
(``completed`` / ``terminated`` / ``error`` / ``failed``).

DEAD-2 — FROZEN, PROVEN BY EVIDENCE (two samples; NEVER by age).
The holder's status is ``running`` / ``idle`` / ``queued`` — the
ambiguous set — and ALL THREE evidence legs hold:

  1. **ZERO checkpoint writes.** The holder's LangGraph thread
     (``thread_id == instance_id`` — ``daemon/graph.py``'s
     ``_thread_config``) wrote NO checkpoint between two consecutive
     sweep samples (an unchanged ``COUNT(*)`` AND an unchanged
     ``MAX(checkpoint_id)`` — ``checkpoint_id`` is a UUID whose
     lexicographic order IS chronological). ONE sample never clears.
  2. **ZERO live descendants.** No ``instances`` row with
     ``parent_id == holder`` sits in a non-terminal status.
  3. **No worker claimed.** The JobItem's backing ``task`` row
     (``task.work_id == job_id``) exists and has
     ``worker_id IS NULL`` with a non-``running``/non-``paused``
     status — the measured "active-but-never-claimed" wedge shape.

  AGE IS NOT A DISCRIMINATOR. ``acquired_at`` is never read. A
  two-sample no-progress DELTA is not an age threshold: the measured
  false-fire class (168× healthy tasks PENDING under worker-pool
  saturation) is not a LOCK-HOLDING population at all, and a live
  holder mid-LLM-call is protected by leg 3 (its task carries a
  worker) and by any progress on leg 1.

THE INVARIANT: NEVER free a lock whose holder is ALIVE
-----------------------------------------------------
These are ALIVE, unconditionally:

* ``paused`` — "suspended-but-occupying", alive by definition;
* ``waiting_children`` — waiting on a (live-by-construction) child;
* ``running`` / ``idle`` / ``queued`` **with** any live witness — a
  claimed task (``worker_id`` set, or a ``running`` / ``paused``
  task), a live descendant, or ANY checkpoint progress between
  samples.

NOTE ON THE TWO HOUSE ERRORS THIS MUST NOT INHERIT
--------------------------------------------------
* ``ALIVE_INSTANCE_STATUSES`` alone treats a FROZEN ``running`` holder
  as alive forever — it never frees the wedge. Hence DEAD-2.
* ``_LIVE_INSTANCE_NOT_EXISTS_GUARD``
  (``daemon/repositories/task/repository.py`` — the
  ``instances.status IN (waiting_children, paused, running)`` arm)
  treats ``idle`` / ``queued`` holders as DEAD — it can free LIVE
  work. This module never infers death from the absence of that
  guard's three statuses; ``idle`` / ``queued`` go through DEAD-2's
  three evidence legs.

JOB LEGS (the union is the reclaim set)
---------------------------------------
LEG 1 — TERMINAL JOB: ``admission_state`` in ``{done, dead}``, or the
JobItem row is GONE, or ``deleted_at IS NOT NULL``. Paired with a DEAD
holder verdict.

LEG 2 — LIVE JOB + DEAD HOLDER (the wedge): ``admission_state`` in
``{queued, active}``, a DEAD holder verdict, and the JobItem is not
owned by a DIFFERENT instance (``job_owner_mismatch`` refuses).

``terminal_reason`` is NEVER consulted (the measured live rows carry
``aborted``, not ``cancelled``; the column is discriminating only for
``done`` and is not an authority for anything else).

FAIL-CLOSED CENSUS GATE
------------------------
``docs/guidelines/guideline-fail-closed-census-gate.md`` binds this
lane: a census that guards a destructive action may CLEAR only when it
actually read the population it clears against. Therefore:

* UNREADABLE / ABSENT / UNKNOWN holder state NEVER evaluates to
  "reclaim" — it REFUSES toward HOLD with a NAMED token, one per
  distinct failure mode;
* an unreadable POPULATION read degrades the whole run
  (``measurement == "degraded"``) and frees NOTHING;
* an EMPTY population is an ENUMERATION ERROR with its own token —
  never "nothing to do", never a silent pass;
* assertions are POSITIVE (the reclaim happened; the exact token),
  never exclusion-only.

REPORT-ONLY FIRST RELEASE
--------------------------
``job_lock_reclaim_enabled`` (``daemon/services/settings_service.py``)
defaults to OFF, so the first release ENUMERATES and LOGS
(SET A / SET B / refusals / holds) and frees NOTHING. The PRE-EXISTING
terminality-only freeing is untouched. Arming is a managed-key / env
flip — never a code edit — and the Emperor's ceremony owns it.

THE ARMING LEVER
-----------------
``JOB_LOCK_RECLAIM_ENABLED`` (env tier) / the managed key
``job_lock_reclaim_enabled`` (DB tier), resolved through the house SSOT
resolver ``daemon.services.settings_service.resolve``: live DB row >
``os.environ`` > registry default (OFF). Resolved ONCE at service
construction (BOOT-scoped, ``requires_restart=True``), so a
``settings_set`` write applies at the next daemon restart.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from daemon.constants import (
    ALIVE_INSTANCE_STATUSES,
    TERMINAL_INSTANCE_STATUSES,
)
from daemon.repositories.job_queue.models import (
    AdmissionState,
    LockReclaimTarget,
)

logger = logging.getLogger(__name__)


# ── The managed-key / env surface ──────────────────────────────────────

#: The managed key that arms the holder-derived reclaim (DB tier).
JOB_LOCK_RECLAIM_MANAGED_KEY: str = "job_lock_reclaim_enabled"

#: The env tier of the same switch (read by the house SSOT resolver).
JOB_LOCK_RECLAIM_ENV_VAR: str = "JOB_LOCK_RECLAIM_ENABLED"

#: The registry default — OFF. The first release is REPORT-ONLY.
JOB_LOCK_RECLAIM_DEFAULT: bool = False


# ── The criterion's vocabulary ─────────────────────────────────────────

#: The terminal admission states (the job is finished — LEG 1).
TERMINAL_ADMISSION_STATES: frozenset[str] = frozenset(
    {AdmissionState.DONE.value, AdmissionState.DEAD.value}
)

#: The live admission states (the job may still be executed — LEG 2).
LIVE_ADMISSION_STATES: frozenset[str] = frozenset(
    {AdmissionState.QUEUED.value, AdmissionState.ACTIVE.value}
)

#: LEG 1 — the holder's JobItem is terminal / gone / soft-deleted.
LEG_TERMINAL_JOB: str = "terminal_job"

#: LEG 2 — the holder's JobItem is live but its HOLDER is dead.
LEG_DEAD_HOLDER: str = "dead_holder"

#: The holder-death verdicts.
VERDICT_DEAD: str = "dead"
VERDICT_ALIVE: str = "alive"
VERDICT_REFUSE: str = "refuse"

#: WHY a DEAD verdict was reached.
DEATH_TERMINAL_STATUS: str = "terminal_status"
DEATH_FROZEN_NO_PROGRESS: str = "frozen_no_progress"

#: The measurement tokens (the fail-closed census vocabulary — the
#: consumer reads the token FIRST).
MEASUREMENT_OK: str = "ok"
MEASUREMENT_DEGRADED: str = "degraded"

#: The run modes.
MODE_REPORT_ONLY: str = "report_only"
MODE_RECLAIM: str = "reclaim"

# ── The refusal tokens (one per distinct failure mode) ────────────────
#
# Every token refuses toward HOLD. A token is a PROMISE about WHY the
# sweep could not clear the row — never a generic "skipped".

#: The lock row carries no ``instance_id`` — there is no holder to probe.
REFUSAL_HOLDER_NOT_RECORDED: str = "holder_not_recorded"

#: The holder's instance row does not exist. ABSENT is not DEAD.
REFUSAL_HOLDER_STATE_MISSING: str = "holder_state_missing"

#: The holder-status read RAISED.
REFUSAL_HOLDER_STATE_UNREADABLE: str = "holder_state_unreadable"

#: The holder's status is in NEITHER the ALIVE nor the TERMINAL set.
REFUSAL_HOLDER_STATUS_UNKNOWN: str = "holder_status_unknown"

#: The JobItem population read RAISED.
REFUSAL_JOB_STATE_UNREADABLE: str = "job_state_unreadable"

#: The JobItem's ``admission_state`` is not one of the four known values.
REFUSAL_JOB_STATE_UNKNOWN: str = "job_state_unknown"

#: The lock's ``(project_id, queue_id)`` does not match its JobItem's.
REFUSAL_LOCK_QUEUE_MISMATCH: str = "lock_queue_mismatch"

#: The JobItem is owned by a DIFFERENT instance than the lock's holder.
REFUSAL_JOB_OWNER_MISMATCH: str = "job_owner_mismatch"

#: The descendant-liveness read RAISED.
REFUSAL_DESCENDANT_STATE_UNREADABLE: str = "descendant_state_unreadable"

#: The claim-witness (``task`` row) read RAISED.
REFUSAL_CLAIM_STATE_UNREADABLE: str = "claim_state_unreadable"

#: The JobItem has NO backing ``task`` row — the claim witness is
#: ABSENT, which is not proof that nobody claimed it.
REFUSAL_CLAIM_WITNESS_MISSING: str = "claim_witness_missing"

#: The checkpoint-progress read RAISED (or the ``checkpoints`` table
#: could not be read) — "no progress" cannot be asserted on blind data.
REFUSAL_PROGRESS_STATE_UNREADABLE: str = "progress_state_unreadable"

# ── The HOLD tokens (evaluated, legitimate "keep") ────────────────────

#: The holder is alive — the invariant.
HOLDER_ALIVE: str = "holder_alive"

#: A PAUSED holder is alive by definition.
HOLDER_PAUSED: str = "holder_paused"

#: A ``waiting_children`` holder is waiting on a live-by-construction
#: child.
HOLDER_WAITING_CHILDREN: str = "holder_waiting_children"

#: The holder's task carries a worker claim (or is running/paused) —
#: a live worker is on it.
HOLDER_CLAIMED: str = "holder_claimed"

#: The holder has at least one NON-TERMINAL descendant.
HOLDER_HAS_LIVE_DESCENDANTS: str = "holder_has_live_descendants"

#: A checkpoint write landed between the two samples — progress.
HOLDER_PROGRESSING: str = "holder_progressing"

#: The FIRST sample is recorded and nothing is decided. A single sample
#: NEVER proves "zero writes" — the second sample does.
HOLDER_PROGRESS_WITNESS_PENDING: str = "progress_witness_pending"

# ── The enumeration-error tokens ──────────────────────────────────────

#: The lock POPULATION read failed — the whole run degrades.
ENUMERATION_ERROR_POPULATION_UNREADABLE: str = (
    "enumeration_error:lock_population_unreadable"
)

#: The lock population read SUCCEEDED and returned ZERO rows. An empty
#: candidate set is an ENUMERATION ERROR (guideline rule 4), never
#: "nothing to do" and never a silent pass.
ENUMERATION_ERROR_EMPTY_POPULATION: str = (
    "enumeration_error:empty_lock_population"
)

#: The JobItem population read failed — every candidate is unevaluable.
ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE: str = (
    "enumeration_error:job_population_unreadable"
)

#: The holder population read failed — every LEG-2 candidate is
#: unevaluable.
ENUMERATION_ERROR_HOLDER_POPULATION_UNREADABLE: str = (
    "enumeration_error:holder_population_unreadable"
)

#: The sampled holder population (DEAD-2 evidence) could not be read.
ENUMERATION_ERROR_EVIDENCE_UNREADABLE: str = (
    "enumeration_error:holder_evidence_unreadable"
)


# ── The report shapes ──────────────────────────────────────────────────


@dataclass(frozen=True)
class ReclaimCandidate:
    """One lock the criterion would reclaim."""

    lock_id: str
    project_id: str
    queue_id: str
    job_id: str
    instance_id: str | None
    lock_slot: int
    leg: str
    job_admission_state: str | None
    holder_status: str | None
    death_reason: str
    detail: str

    def to_target(self) -> LockReclaimTarget:
        """The repository-facing reclaim target."""
        return LockReclaimTarget(
            lock_id=self.lock_id,
            project_id=self.project_id,
            queue_id=self.queue_id,
            job_id=self.job_id,
            lock_slot=self.lock_slot,
        )


@dataclass(frozen=True)
class ReclaimRefusal:
    """One lock the sweep could NOT evaluate — it HOLDS the lock."""

    lock_id: str
    project_id: str
    queue_id: str
    job_id: str
    instance_id: str | None
    token: str
    detail: str


@dataclass(frozen=True)
class ReclaimHold:
    """One lock the criterion evaluated and KEPT."""

    lock_id: str
    project_id: str
    queue_id: str
    job_id: str
    instance_id: str | None
    token: str
    detail: str


@dataclass
class ReclaimReport:
    """The enumeration result — the census receipt.

    ``measurement`` is the token a consumer reads FIRST: ``"ok"`` means
    the population was really read; ``"degraded"`` means it was not (or
    was EMPTY) and nothing may be cleared on the strength of it.
    """

    measurement: str = MEASUREMENT_OK
    mode: str = MODE_REPORT_ONLY
    population: int = 0
    set_a: list[ReclaimCandidate] = field(default_factory=list)
    set_b: list[ReclaimCandidate] = field(default_factory=list)
    refusals: list[ReclaimRefusal] = field(default_factory=list)
    holds: list[ReclaimHold] = field(default_factory=list)
    enumeration_errors: list[str] = field(default_factory=list)
    reclaimed: int = 0
    reclaimed_lock_ids: list[str] = field(default_factory=list)
    slots_verified: int = 0

    @property
    def candidates(self) -> list[ReclaimCandidate]:
        """SET A + SET B — the union the reclaim acts on."""
        return [*self.set_a, *self.set_b]

    @property
    def reclaimable(self) -> int:
        """How many locks the criterion would reclaim."""
        return len(self.set_a) + len(self.set_b)


@dataclass(frozen=True)
class ReclaimOutcome:
    """The transactional reclaim's result."""

    reclaimed: int
    reclaimed_lock_ids: tuple[str, ...]
    slots_verified: int


@dataclass(frozen=True)
class HolderEvidence:
    """The DEAD-2 evidence snapshot for one holder (one sample)."""

    instance_id: str
    status: str
    #: The JobItem's backing-task claim shape.
    claim: str  # "unclaimed" | "claimed" | "running_task" | "missing" | "unreadable"
    #: Non-terminal descendants of the holder.
    live_descendants: int
    #: The holder thread's checkpoint fingerprint (count, max id) — or
    #: ``None`` when the read failed / the table is absent.
    checkpoint_fingerprint: tuple[int, str | None] | None


@dataclass(frozen=True)
class HolderVerdict:
    """One holder's death verdict."""

    verdict: str  # VERDICT_DEAD | VERDICT_ALIVE | VERDICT_REFUSE
    reason: str  # DEATH_* for dead; HOLDER_* for alive; REFUSAL_* for refuse
    detail: str


# ── The evaluator ──────────────────────────────────────────────────────


class JobLockReclaimEvaluator:
    """The holder-derived criterion: enumerate, then (gated) reclaim.

    Args:
        engine: The DB engine — the same one the lock repository uses.
        reclaim_enabled: The ARMING GATE. ``False`` (the default, and
            the registry default) means REPORT-ONLY: the enumeration
            runs and NOTHING is freed.
        project_id: Optional scope — only locks of this project are
            evaluated.
        queue_id: Optional scope — only locks of this queue are
            evaluated. The scope is applied to the POPULATION READ, so
            the sweep can never touch another queue's population.
    """

    def __init__(
        self,
        engine: Engine,
        *,
        reclaim_enabled: bool = False,
        project_id: str | None = None,
        queue_id: str | None = None,
    ) -> None:
        self._engine = engine
        self._reclaim_enabled = bool(reclaim_enabled)
        self._project_id = project_id
        self._queue_id = queue_id
        #: The DEAD-2 two-sample store: holder_id -> (count, max_id).
        #: In-memory by design: a restart simply re-samples, so no stale
        #: sample can survive a boot (fail-closed toward "pending").
        self._progress_samples: dict[str, tuple[int, str | None]] = {}

    @property
    def reclaim_enabled(self) -> bool:
        """The arming gate as resolved at construction (BOOT-scoped)."""
        return self._reclaim_enabled

    # ── the population reads ──────────────────────────────────────────

    def _read_lock_population(self) -> list[dict[str, Any]]:
        """Read the lock population this lane is scoped to."""
        clauses: list[str] = []
        params: dict[str, Any] = {}
        if self._project_id is not None:
            clauses.append("project_id = :project_id")
            params["project_id"] = self._project_id
        if self._queue_id is not None:
            clauses.append("queue_id = :queue_id")
            params["queue_id"] = self._queue_id
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        stmt = text(
            "SELECT lock_id, project_id, queue_id, job_id, instance_id, "
            "lock_slot FROM job_locks"
            f"{where} ORDER BY lock_id"
        )
        with self._engine.begin() as conn:
            rows = conn.execute(stmt, params).mappings().all()
        return [dict(row) for row in rows]

    def _read_job_population(
        self, job_ids: Sequence[str]
    ) -> dict[str, dict[str, Any]]:
        """Read the JobItem rows for the lock population."""
        if not job_ids:
            return {}
        stmt = text(
            "SELECT job_id, admission_state, instance_id, project_id, "
            "queue_id, deleted_at FROM job_queue_items "
            "WHERE job_id IN :job_ids"
        ).bindparams(bindparam("job_ids", expanding=True))
        with self._engine.begin() as conn:
            rows = conn.execute(stmt, {"job_ids": list(job_ids)}).mappings().all()
        return {str(row["job_id"]): dict(row) for row in rows}

    def _read_holder_population(
        self, instance_ids: Sequence[str]
    ) -> dict[str, str]:
        """Read the holder instances' statuses."""
        if not instance_ids:
            return {}
        stmt = text(
            "SELECT instance_id, status FROM instances "
            "WHERE instance_id IN :instance_ids"
        ).bindparams(bindparam("instance_ids", expanding=True))
        with self._engine.begin() as conn:
            rows = conn.execute(stmt, {"instance_ids": list(instance_ids)}).mappings().all()
        return {str(row["instance_id"]): str(row["status"]) for row in rows}

    def _read_claim_population(
        self, job_ids: Sequence[str]
    ) -> dict[str, tuple[str, str | None]]:
        """Read the backing-task claim shape for each JobItem.

        Returns ``{job_id: (task_status, worker_id)}``. A ``job_id``
        ABSENT from the map means "no ``task`` row is linked to this
        JobItem" (``work_id`` join) — the claim witness is MISSING,
        which refuses toward HOLD (it is not proof that nobody claimed).
        """
        if not job_ids:
            return {}
        stmt = text(
            "SELECT work_id, status, worker_id FROM task "
            "WHERE work_id IN :job_ids"
        ).bindparams(bindparam("job_ids", expanding=True))
        with self._engine.begin() as conn:
            rows = conn.execute(stmt, {"job_ids": list(job_ids)}).mappings().all()
        return {
            str(row["work_id"]): (str(row["status"]), row["worker_id"])
            for row in rows
        }

    def _read_live_descendants(
        self, instance_ids: Sequence[str]
    ) -> dict[str, int]:
        """Count NON-TERMINAL descendants per holder (one batched read)."""
        if not instance_ids:
            return {}
        terminal = sorted(TERMINAL_INSTANCE_STATUSES)
        stmt = text(
            "SELECT parent_id, status FROM instances "
            "WHERE parent_id IN :parent_ids"
        ).bindparams(bindparam("parent_ids", expanding=True))
        with self._engine.begin() as conn:
            rows = conn.execute(
                stmt, {"parent_ids": list(instance_ids)}
            ).mappings().all()
        counts: dict[str, int] = {iid: 0 for iid in instance_ids}
        for row in rows:
            parent = str(row["parent_id"])
            status = str(row["status"])
            if status not in terminal:
                counts[parent] = counts.get(parent, 0) + 1
        return counts

    def _read_checkpoint_fingerprints(
        self, instance_ids: Sequence[str]
    ) -> dict[str, tuple[int, str | None]]:
        """The holder threads' checkpoint fingerprints.

        ``thread_id == instance_id`` (the LangGraph thread id recipe —
        ``daemon/graph.py`` ``_thread_config``). The fingerprint is
        ``(COUNT(*), MAX(checkpoint_id))`` over ``checkpoint_ns = ''``
        (the ROOT namespace — subgraph checkpoints live under a
        non-empty ``checkpoint_ns`` and are not the progress witness).

        A read failure (including a missing ``checkpoints`` table)
        propagates: the caller refuses the affected holders toward HOLD
        — "zero writes" can never be asserted over blind data.
        """
        if not instance_ids:
            return {}
        stmt = text(
            "SELECT thread_id, COUNT(*) AS n, MAX(checkpoint_id) AS newest "
            "FROM checkpoints WHERE checkpoint_ns = '' "
            "AND thread_id IN :thread_ids GROUP BY thread_id"
        ).bindparams(bindparam("thread_ids", expanding=True))
        with self._engine.begin() as conn:
            rows = conn.execute(
                stmt, {"thread_ids": list(instance_ids)}
            ).mappings().all()
        out: dict[str, tuple[int, str | None]] = {
            iid: (0, None) for iid in instance_ids
        }
        for row in rows:
            out[str(row["thread_id"])] = (
                int(row["n"] or 0),
                None if row["newest"] is None else str(row["newest"]),
            )
        return out

    # ── the criterion ─────────────────────────────────────────────────

    def evaluate(self) -> ReclaimReport:
        """Enumerate the population and classify every lock.

        Read-only: this NEVER writes. (It DOES advance the in-memory
        two-sample store — the DEAD-2 evidence needs two ticks.)
        """
        report = ReclaimReport(
            mode=MODE_RECLAIM if self._reclaim_enabled else MODE_REPORT_ONLY
        )

        try:
            locks = self._read_lock_population()
        except Exception as exc:  # noqa: BLE001 — the census failed
            return self._degrade(
                report,
                ENUMERATION_ERROR_POPULATION_UNREADABLE,
                exc,
                "lock population",
            )

        report.population = len(locks)
        if not locks:
            # An EMPTY candidate set is an ENUMERATION ERROR (guideline
            # rule 4): "nothing was checked" must never read as
            # "everything is clear".
            report.measurement = MEASUREMENT_DEGRADED
            report.enumeration_errors.append(
                ENUMERATION_ERROR_EMPTY_POPULATION
            )
            logger.info(
                "JobLockReclaim: lock population is EMPTY (0 rows read) — "
                "%s; an empty candidate set is never a clear census "
                "(measurement=degraded, nothing reclaimed)",
                ENUMERATION_ERROR_EMPTY_POPULATION,
            )
            return report

        job_ids = sorted({str(lock["job_id"]) for lock in locks})
        holder_ids = sorted(
            {
                str(lock["instance_id"])
                for lock in locks
                if lock.get("instance_id") is not None
            }
        )

        # ── the JobItem population ──
        try:
            jobs = self._read_job_population(job_ids)
        except Exception as exc:  # noqa: BLE001
            report = self._degrade(
                report,
                ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE,
                exc,
                "job population",
            )
            for lock in locks:
                report.refusals.append(
                    self._refusal(
                        lock,
                        REFUSAL_JOB_STATE_UNREADABLE,
                        f"job population unreadable: {type(exc).__name__}",
                    )
                )
            return report

        # ── the holder population ──
        holders: dict[str, str] = {}
        holder_read_failed = False
        if holder_ids:
            try:
                holders = self._read_holder_population(holder_ids)
            except Exception as exc:  # noqa: BLE001
                holder_read_failed = True
                report.enumeration_errors.append(
                    f"{ENUMERATION_ERROR_HOLDER_POPULATION_UNREADABLE}: "
                    f"{type(exc).__name__}"
                )
                logger.error(
                    "JobLockReclaim: holder population UNREADABLE (%s: %s) — "
                    "the affected candidates are refused",
                    type(exc).__name__,
                    exc,
                    exc_info=True,
                )

        # ── the DEAD-2 evidence (only holders in the ambiguous set) ──
        ambiguous = [
            iid
            for iid in holder_ids
            if holders.get(iid) in ("running", "idle", "queued")
        ]
        claims: dict[str, tuple[str, str | None]] = {}
        live_descendants: dict[str, int] = {}
        fingerprints: dict[str, tuple[int, str | None]] = {}
        claim_error = descendant_error = progress_error = False
        if ambiguous:
            try:
                claims = self._read_claim_population(job_ids)
            except Exception as exc:  # noqa: BLE001
                claim_error = True
                logger.error(
                    "JobLockReclaim: claim witness UNREADABLE (%s: %s)",
                    type(exc).__name__,
                    exc,
                    exc_info=True,
                )
            try:
                live_descendants = self._read_live_descendants(ambiguous)
            except Exception as exc:  # noqa: BLE001
                descendant_error = True
                logger.error(
                    "JobLockReclaim: descendant liveness UNREADABLE (%s: %s)",
                    type(exc).__name__,
                    exc,
                    exc_info=True,
                )
            try:
                fingerprints = self._read_checkpoint_fingerprints(ambiguous)
            except Exception as exc:  # noqa: BLE001
                progress_error = True
                logger.error(
                    "JobLockReclaim: checkpoint progress UNREADABLE (%s: %s) — "
                    "'zero writes' can never be asserted over blind data",
                    type(exc).__name__,
                    exc,
                    exc_info=True,
                )
            if claim_error or descendant_error or progress_error:
                report.enumeration_errors.append(
                    ENUMERATION_ERROR_EVIDENCE_UNREADABLE
                )

        # One verdict per HOLDER per pass: ``_holder_verdict`` advances the
        # two-sample store, so a holder holding SEVERAL locks must not be
        # sampled twice in the same pass (the second call would compare the
        # fingerprint against the sample the first call just wrote —
        # a false "no progress" verdict).
        verdict_cache: dict[str, HolderVerdict] = {}

        for lock in locks:
            evidence = self._build_evidence(
                lock=lock,
                holders=holders,
                holder_read_failed=holder_read_failed,
                claims=claims,
                live_descendants=live_descendants,
                fingerprints=fingerprints,
                claim_error=claim_error,
                descendant_error=descendant_error,
                progress_error=progress_error,
            )
            self._classify_one(
                lock, jobs, evidence, holder_read_failed, verdict_cache, report
            )

        # Bound the two-sample store to the live population: a holder
        # that leaves the population loses its sample, so a later
        # re-entry starts a FRESH two-sample window (fail-closed — a
        # stale sample can never manufacture a "zero writes" verdict).
        live = set(ambiguous)
        self._progress_samples = {
            iid: sample
            for iid, sample in self._progress_samples.items()
            if iid in live
        }

        return report

    def _degrade(
        self,
        report: ReclaimReport,
        token: str,
        exc: BaseException,
        what: str,
    ) -> ReclaimReport:
        """Mark the whole run degraded and free nothing."""
        report.measurement = MEASUREMENT_DEGRADED
        report.enumeration_errors.append(f"{token}: {type(exc).__name__}")
        logger.error(
            "JobLockReclaim: %s UNREADABLE (%s: %s) — DEGRADED, nothing is "
            "reclaimed (an unread census is never a clear census)",
            what,
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        return report

    def _build_evidence(
        self,
        *,
        lock: Mapping[str, Any],
        holders: Mapping[str, str],
        holder_read_failed: bool,
        claims: Mapping[str, tuple[str, str | None]],
        live_descendants: Mapping[str, int],
        fingerprints: Mapping[str, tuple[int, str | None]],
        claim_error: bool,
        descendant_error: bool,
        progress_error: bool,
    ) -> HolderEvidence | None:
        """Assemble one holder's evidence snapshot (or None)."""
        instance_id = lock.get("instance_id")
        if instance_id is None:
            return None
        instance_id = str(instance_id)
        if holder_read_failed or instance_id not in holders:
            return None
        status = holders[instance_id]
        if status not in ("running", "idle", "queued"):
            # DEAD-1 / paused / waiting_children / unknown — no evidence
            # legs needed (the status alone decides).
            return HolderEvidence(
                instance_id=instance_id,
                status=status,
                claim="n/a",
                live_descendants=0,
                checkpoint_fingerprint=None,
            )

        job_id = str(lock["job_id"])

        if claim_error:
            claim = "unreadable"
        elif job_id not in claims:
            claim = "missing"
        else:
            task_status, worker_id = claims[job_id]
            if worker_id is not None:
                claim = "claimed"
            elif task_status in ("running", "paused"):
                claim = "running_task"
            else:
                claim = "unclaimed"

        if descendant_error:
            live_desc = -1  # unreadable sentinel
        else:
            live_desc = int(live_descendants.get(instance_id, -1))
            if instance_id not in live_descendants and not descendant_error:
                # No child rows at all -> zero live descendants.
                live_desc = 0

        if progress_error:
            fingerprint = None
        else:
            fingerprint = fingerprints.get(instance_id, (0, None))

        return HolderEvidence(
            instance_id=instance_id,
            status=status,
            claim=claim,
            live_descendants=live_desc,
            checkpoint_fingerprint=fingerprint,
        )

    def _holder_verdict(
        self, evidence: HolderEvidence
    ) -> HolderVerdict:
        """The ONE holder-death verdict both job legs consume."""
        status = evidence.status

        # ── DEAD-1: a terminal instance status ──
        if status in TERMINAL_INSTANCE_STATUSES:
            return HolderVerdict(
                VERDICT_DEAD,
                DEATH_TERMINAL_STATUS,
                f"holder instance status={status} — terminal",
            )

        # ── the unconditional ALIVE statuses ──
        if status == "paused":
            return HolderVerdict(
                VERDICT_ALIVE,
                HOLDER_PAUSED,
                "holder is PAUSED — suspended-but-occupying is ALIVE by "
                "definition",
            )
        if status == "waiting_children":
            return HolderVerdict(
                VERDICT_ALIVE,
                HOLDER_WAITING_CHILDREN,
                "holder is waiting_children — waiting on a live child",
            )

        # ── DEAD-2: the ambiguous set needs all three evidence legs ──
        if status not in ("running", "idle", "queued"):
            return HolderVerdict(
                VERDICT_REFUSE,
                REFUSAL_HOLDER_STATUS_UNKNOWN,
                f"holder instance status {status!r} is in neither the ALIVE "
                "nor the TERMINAL set — UNKNOWN is not DEAD",
            )

        # Leg 3 — no worker claimed.
        if evidence.claim == "unreadable":
            return HolderVerdict(
                VERDICT_REFUSE,
                REFUSAL_CLAIM_STATE_UNREADABLE,
                "the claim witness could not be read — 'no worker claimed' "
                "is UNKNOWN",
            )
        if evidence.claim == "missing":
            return HolderVerdict(
                VERDICT_REFUSE,
                REFUSAL_CLAIM_WITNESS_MISSING,
                "the JobItem has no backing task row — the claim witness is "
                "ABSENT, not proof of no claim",
            )
        if evidence.claim in ("claimed", "running_task"):
            return HolderVerdict(
                VERDICT_ALIVE,
                HOLDER_CLAIMED,
                "the JobItem's backing task carries a worker claim — a live "
                "worker may be on it",
            )

        # Leg 2 — zero live descendants.
        if evidence.live_descendants < 0:
            return HolderVerdict(
                VERDICT_REFUSE,
                REFUSAL_DESCENDANT_STATE_UNREADABLE,
                "the descendant liveness could not be read",
            )
        if evidence.live_descendants > 0:
            return HolderVerdict(
                VERDICT_ALIVE,
                HOLDER_HAS_LIVE_DESCENDANTS,
                f"holder has {evidence.live_descendants} non-terminal "
                "descendant(s)",
            )

        # Leg 1 — zero checkpoint writes between two samples.
        fingerprint = evidence.checkpoint_fingerprint
        if fingerprint is None:
            return HolderVerdict(
                VERDICT_REFUSE,
                REFUSAL_PROGRESS_STATE_UNREADABLE,
                "the checkpoint progress could not be read — 'zero writes' "
                "cannot be asserted over blind data",
            )
        previous = self._progress_samples.get(evidence.instance_id)
        self._progress_samples[evidence.instance_id] = fingerprint
        if previous is None:
            return HolderVerdict(
                VERDICT_ALIVE,
                HOLDER_PROGRESS_WITNESS_PENDING,
                "first progress sample recorded — a single sample never "
                "proves 'zero writes'",
            )
        if fingerprint != previous:
            return HolderVerdict(
                VERDICT_ALIVE,
                HOLDER_PROGRESSING,
                "the holder thread wrote a checkpoint between samples",
            )
        return HolderVerdict(
            VERDICT_DEAD,
            DEATH_FROZEN_NO_PROGRESS,
            "no checkpoint write, no live descendant and no worker claim "
            "across two consecutive samples — FROZEN",
        )

    def _classify_one(
        self,
        lock: Mapping[str, Any],
        jobs: Mapping[str, Mapping[str, Any]],
        evidence: HolderEvidence | None,
        holder_read_failed: bool,
        verdict_cache: dict[str, HolderVerdict],
        report: ReclaimReport,
    ) -> None:
        """Classify ONE lock into SET A / SET B / refusal / hold."""
        job_id = str(lock["job_id"])
        instance_id = lock.get("instance_id")
        instance_id = None if instance_id is None else str(instance_id)

        if instance_id is None:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_HOLDER_NOT_RECORDED,
                    "the lock carries no instance_id — there is no holder "
                    "whose death could be proven",
                )
            )
            return

        if evidence is None:
            # The holder row is missing, or the holder population could
            # not be read. Distinguish the two arms for the operator.
            if holder_read_failed:
                token = REFUSAL_HOLDER_STATE_UNREADABLE
                detail = "the holder population could not be read — the "
                "holder's state is UNKNOWN"
            else:
                token = REFUSAL_HOLDER_STATE_MISSING
                detail = (
                    f"holder instance {instance_id} has no row — ABSENT is "
                    "not DEAD (the row may live in another database)"
                )
            report.refusals.append(self._refusal(lock, token, detail))
            return

        verdict = verdict_cache.get(evidence.instance_id)
        if verdict is None:
            verdict = self._holder_verdict(evidence)
            verdict_cache[evidence.instance_id] = verdict

        if verdict.verdict == VERDICT_REFUSE:
            report.refusals.append(
                self._refusal(lock, verdict.reason, verdict.detail + " — HOLD")
            )
            return
        if verdict.verdict == VERDICT_ALIVE:
            report.holds.append(
                ReclaimHold(
                    lock_id=str(lock["lock_id"]),
                    project_id=str(lock["project_id"]),
                    queue_id=str(lock["queue_id"]),
                    job_id=job_id,
                    instance_id=instance_id,
                    token=verdict.reason,
                    detail=verdict.detail + " — HELD",
                )
            )
            return

        # ── the holder is DEAD: which job leg? ──
        job = jobs.get(job_id)
        admission_state: str | None = None
        if job is not None:
            raw_state = job.get("admission_state")
            raw_state = getattr(raw_state, "value", raw_state)
            admission_state = (
                None if raw_state is None else str(raw_state).strip().lower()
            )
            job_queue_id = job.get("queue_id")
            job_project_id = job.get("project_id")
            if (
                job_queue_id is None
                or job_project_id is None
                or str(job_queue_id) != str(lock["queue_id"])
                or str(job_project_id) != str(lock["project_id"])
            ):
                report.refusals.append(
                    self._refusal(
                        lock,
                        REFUSAL_LOCK_QUEUE_MISMATCH,
                        f"lock is ({lock['project_id']}/{lock['queue_id']}) "
                        f"but its JobItem is ({job_project_id}/"
                        f"{job_queue_id}) — a misaligned row is not ours to "
                        "free",
                    )
                )
                return

        job_is_terminal: bool
        job_detail: str
        if job is None:
            job_is_terminal = True
            job_detail = "JobItem row is GONE — the lock is an orphan"
        elif job.get("deleted_at") is not None:
            job_is_terminal = True
            job_detail = "JobItem is soft-deleted (deleted_at set)"
        elif admission_state in TERMINAL_ADMISSION_STATES:
            job_is_terminal = True
            job_detail = f"JobItem admission_state={admission_state}"
        elif admission_state in LIVE_ADMISSION_STATES:
            job_is_terminal = False
            job_detail = f"JobItem admission_state={admission_state}"
        else:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_JOB_STATE_UNKNOWN,
                    f"admission_state={admission_state!r} is not one of the "
                    "four known values — INDETERMINATE, HOLD",
                )
            )
            return

        if job_is_terminal:
            report.set_a.append(
                ReclaimCandidate(
                    lock_id=str(lock["lock_id"]),
                    project_id=str(lock["project_id"]),
                    queue_id=str(lock["queue_id"]),
                    job_id=job_id,
                    instance_id=instance_id,
                    lock_slot=int(lock["lock_slot"] or 0),
                    leg=LEG_TERMINAL_JOB,
                    job_admission_state=admission_state,
                    holder_status=evidence.status,
                    death_reason=verdict.reason,
                    detail=f"{job_detail}; {verdict.detail}",
                )
            )
            return

        # LEG 2 — the job is live; the JobItem must not be owned by a
        # DIFFERENT instance (that instance may be live and running it).
        job_owner = job.get("instance_id") if job is not None else None
        if job_owner is not None and str(job_owner) != instance_id:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_JOB_OWNER_MISMATCH,
                    f"the JobItem is owned by instance {job_owner} while the "
                    f"lock's holder is {instance_id} — another instance owns "
                    "the work",
                )
            )
            return

        report.set_b.append(
            ReclaimCandidate(
                lock_id=str(lock["lock_id"]),
                project_id=str(lock["project_id"]),
                queue_id=str(lock["queue_id"]),
                job_id=job_id,
                instance_id=instance_id,
                lock_slot=int(lock["lock_slot"] or 0),
                leg=LEG_DEAD_HOLDER,
                job_admission_state=admission_state,
                holder_status=evidence.status,
                death_reason=verdict.reason,
                detail=f"{job_detail} (NOT terminal); {verdict.detail}",
            )
        )

    @staticmethod
    def _refusal(
        lock: Mapping[str, Any], token: str, detail: str
    ) -> ReclaimRefusal:
        """Build one refusal row (the lock HOLDS)."""
        return ReclaimRefusal(
            lock_id=str(lock["lock_id"]),
            project_id=str(lock["project_id"]),
            queue_id=str(lock["queue_id"]),
            job_id=str(lock["job_id"]),
            instance_id=(
                None
                if lock.get("instance_id") is None
                else str(lock["instance_id"])
            ),
            token=token,
            detail=detail,
        )

    # ── the transactional reclaim ─────────────────────────────────────

    def reclaim(self, report: ReclaimReport) -> ReclaimOutcome:
        """Reclaim the report's candidates — ONE transaction, idempotent.

        The reclaim is a HARD delete of the lock row: the row IS the
        slot claim (``uq_job_locks_slot``), so deleting it releases the
        slot in the same statement. The delete is delegated to
        ``LockRepository.reclaim_locks``, which owns the transaction
        idiom and the in-transaction slot-visibility check.
        """
        if not self._reclaim_enabled:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )
        if report.measurement != MEASUREMENT_OK:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )
        candidates = report.candidates
        if not candidates:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )

        from daemon.repositories.job_queue.lock_repository import LockRepository

        outcome = LockRepository(self._engine).reclaim_locks(
            [candidate.to_target() for candidate in candidates]
        )
        report.reclaimed = outcome.reclaimed
        report.reclaimed_lock_ids = list(outcome.reclaimed_lock_ids)
        report.slots_verified = outcome.slots_verified
        return ReclaimOutcome(
            reclaimed=outcome.reclaimed,
            reclaimed_lock_ids=tuple(outcome.reclaimed_lock_ids),
            slots_verified=outcome.slots_verified,
        )

    def run_once(self) -> ReclaimReport:
        """Enumerate, then reclaim if (and only if) the gate is armed."""
        report = self.evaluate()
        if not self._reclaim_enabled:
            return report
        if report.measurement != MEASUREMENT_OK:
            logger.error(
                "JobLockReclaim: measurement=%s — NOTHING is reclaimed on a "
                "degraded census",
                report.measurement,
            )
            return report
        outcome = self.reclaim(report)
        logger.info(
            "JobLockReclaim: reclaimed %d lock(s) in ONE transaction "
            "(slots verified inside the transaction: %d)",
            outcome.reclaimed,
            outcome.slots_verified,
        )
        return report


def resolve_reclaim_enabled(
    engine: Engine | None = None,
) -> bool:
    """Resolve the arming gate — BOOT-scoped, fail-closed.

    The ladder is the house SSOT resolver
    (``daemon.services.settings_service.resolve``): live DB row >
    ``os.environ`` > registry default (OFF). An invalid tier is SKIPPED
    (it never wins) and the lower tier decides — so a garbage env value
    leaves the gate OFF, never ON.

    Args:
        engine: The engine used for the DB tier. ``None`` skips the DB
            tier entirely (env + default only).

    Returns:
        ``True`` iff the holder-derived reclaim is ARMED.
    """
    from daemon.services.settings_service import (
        MANAGED_KEYS,
        SettingsService,
        resolve,
    )

    if JOB_LOCK_RECLAIM_MANAGED_KEY not in MANAGED_KEYS:
        logger.error(
            "JobLockReclaim: the managed key %r is NOT registered — the "
            "arming gate stays OFF (fail closed)",
            JOB_LOCK_RECLAIM_MANAGED_KEY,
        )
        return False

    overrides: dict[str, Any] = {}
    if engine is not None:
        try:
            overrides = SettingsService(engine=engine).get_overrides()
        except Exception as exc:  # noqa: BLE001 — fail closed
            logger.warning(
                "JobLockReclaim: the managed-key DB tier could not be read "
                "(%s: %s) — the gate falls back to the env/default tiers "
                "(fail closed)",
                type(exc).__name__,
                exc,
            )
            overrides = {}

    try:
        resolved = resolve(
            JOB_LOCK_RECLAIM_MANAGED_KEY,
            snapshot=None,
            db_overrides=overrides,
        )
    except Exception as exc:  # noqa: BLE001 — fail closed
        logger.error(
            "JobLockReclaim: the arming gate could not be resolved (%s: %s) "
            "— the gate stays OFF (fail closed)",
            type(exc).__name__,
            exc,
        )
        return False

    enabled = bool(resolved.get("value"))
    logger.info(
        "JobLockReclaim: arming gate resolved at BOOT — enabled=%s "
        "(source=%s, managed_key=%s, env_var=%s)",
        enabled,
        resolved.get("source"),
        JOB_LOCK_RECLAIM_MANAGED_KEY,
        JOB_LOCK_RECLAIM_ENV_VAR,
    )
    return enabled


__all__ = [
    "DEATH_FROZEN_NO_PROGRESS",
    "DEATH_TERMINAL_STATUS",
    "ENUMERATION_ERROR_EMPTY_POPULATION",
    "ENUMERATION_ERROR_EVIDENCE_UNREADABLE",
    "ENUMERATION_ERROR_HOLDER_POPULATION_UNREADABLE",
    "ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE",
    "ENUMERATION_ERROR_POPULATION_UNREADABLE",
    "HOLDER_ALIVE",
    "HOLDER_CLAIMED",
    "HOLDER_HAS_LIVE_DESCENDANTS",
    "HOLDER_PAUSED",
    "HOLDER_PROGRESSING",
    "HOLDER_PROGRESS_WITNESS_PENDING",
    "HOLDER_WAITING_CHILDREN",
    "JOB_LOCK_RECLAIM_DEFAULT",
    "JOB_LOCK_RECLAIM_ENV_VAR",
    "JOB_LOCK_RECLAIM_MANAGED_KEY",
    "LEG_DEAD_HOLDER",
    "LEG_TERMINAL_JOB",
    "LIVE_ADMISSION_STATES",
    "MEASUREMENT_DEGRADED",
    "MEASUREMENT_OK",
    "MODE_RECLAIM",
    "MODE_REPORT_ONLY",
    "REFUSAL_CLAIM_STATE_UNREADABLE",
    "REFUSAL_CLAIM_WITNESS_MISSING",
    "REFUSAL_DESCENDANT_STATE_UNREADABLE",
    "REFUSAL_HOLDER_NOT_RECORDED",
    "REFUSAL_HOLDER_STATE_MISSING",
    "REFUSAL_HOLDER_STATE_UNREADABLE",
    "REFUSAL_HOLDER_STATUS_UNKNOWN",
    "REFUSAL_JOB_OWNER_MISMATCH",
    "REFUSAL_JOB_STATE_UNREADABLE",
    "REFUSAL_JOB_STATE_UNKNOWN",
    "REFUSAL_LOCK_QUEUE_MISMATCH",
    "REFUSAL_PROGRESS_STATE_UNREADABLE",
    "TERMINAL_ADMISSION_STATES",
    "VERDICT_ALIVE",
    "VERDICT_DEAD",
    "VERDICT_REFUSE",
    "HolderEvidence",
    "HolderVerdict",
    "JobLockReclaimEvaluator",
    "ReclaimCandidate",
    "ReclaimHold",
    "ReclaimOutcome",
    "ReclaimRefusal",
    "ReclaimReport",
    "resolve_reclaim_enabled",
]
