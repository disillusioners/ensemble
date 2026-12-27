"""THE CONSULT DISPATCHER — ONE futurer job, on an EXISTING queue.

The sweep never calls an LLM inside the tick (the spine's report tick must
never block).  The tick SELECTS the subjects and ENQUEUES at most ONE
consult; the futurer's answers land afterwards, through the daemon-side
writer, and appear in the NEXT report.

THE QUEUE
---------

An EXISTING queue — ``system_background_queue``
(``daemon/services/blueprint_job_helper.py:129-161`` is the precedent:
``get_by_name(project_id, "system_background_queue")`` →
``job_queue_service.enqueue(agent_id=..., queue_id=..., metadata=...,
idempotency_key=...)``).  No new queue is created.

SINGLE-FLIGHT
-------------

Two independent guards:

* the background queue's ``concurrency_limit == 1``
  (``daemon/repositories/job_queue/models.py:195`` — the model validator at
  ``:224-236`` forces it for background/defer queues), so at most one
  consult runs at a time per project; and
* the batch's IDEMPOTENCY KEY, so one batch enqueues at most one consult
  (``daemon/services/job_queue_service.py:1465``; the partial unique index
  at ``daemon/repositories/job_queue/models.py:282-306``).

THE GRANT
----------

``agent_tag="consult"`` is THREADED on the enqueue
(``daemon/services/job_queue_service.py:1477``, persisted for retry
recovery at ``:1569-1574`` and ``:1637``).  **NO tools override** — the
persisted per-instance override primitive is DECLINED (plan §6.1 R1); this
lane adds no privilege seam.

THE EVIDENCE BUNDLE
--------------------

The job MESSAGE is bounded at 4000 characters
(``_TASK_CONTEXT_MAX_CHARS``, ``daemon/tools/instance.py:130``): it carries
the TOP subjects and the digest list.  The FULL fact set rides a STAGED
FILE whose RELATIVE path is passed in the message — the blueprint's rule: a
large artifact cannot be relayed verbatim, so stage it and pass the path.

The bundle is SECRET-FREE BY CONSTRUCTION: no credentials, no absolute host
paths.  The staged path is RELATIVE to the staged root, so the message
carries no host path at all.  (The staged ROOT itself is injected and is
UNVERIFIED — plan DISAGREEMENTS 2: the futurer's workspace guard resolves
relative paths against its workdir, and whether that root is readable by
the futurer is the host's call, not this lane's.)
"""
from __future__ import annotations

import asyncio
import json
import os
import stat
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from daemon.services.futurer_sweep.subjects import Subject

__all__ = [
    "AUDIT_TABLES",
    "CONSULT_AGENT_ID",
    "CONSULT_AGENT_TAG",
    "CONSULT_BUNDLE_UNSTAGED",
    "CONSULT_DISPATCH_FAILED",
    "CONSULT_DISPATCH_SCHEDULED",
    "CONSULT_DISPATCH_UNAVAILABLE",
    "CONSULT_ENQUEUE_REFUSED",
    "CONSULT_MESSAGE_MAX_CHARS",
    "CONSULT_NO_SUBJECTS",
    "CONSULT_QUEUE_NAME",
    "CONSULT_QUEUE_MISSING",
    "CONSULT_QUEUE_UNREADABLE",
    "CONSULT_STALL_SECONDS",
    "CONSULT_TRIGGER",
    "BatchConsultState",
    "ConsultEnvelope",
    "ConsultOutcome",
    "ConsultDispatcher",
    "build_envelope",
    "consult_idempotency_key",
    "count_rows",
    "read_batch_consults",
    "stage_facts",
]


#: EVERY NAMED MUTATING TABLE the extended consult audit covers (plan
#: §6.6) — the original six PLUS every delegation surface and the rest.
#:
#: ⚠️ THE FILE SURFACES ARE NOT IN THIS LIST, AND THAT IS AN ACCEPTED
#: RESIDUAL: ``inner_soul``'s persona artifacts (files) and the RAG/KB
#: store are NOT rows this audit can count.  **A row count can never see a
#: file write.**
AUDIT_TABLES: tuple[str, ...] = (
    # the original six
    "anomaly_reports",
    "project_operating_knowledge",
    "pok_write_gate_ledger",
    "job_queue_items",
    "board_items",
    "board_notes",
    "instance_todo_graphs",
    # the delegation surfaces
    "instances",
    "instance_hierarchy",
    "message_queue",
    "message_metadata",
    "chatrooms",
    "room_messages",
    "task",
    "bash_spawn_registry",
    "bash_spawn_path_hints",
    "report_injections",
    # the rest
    "anomaly_clusters",
    "board_item_tags",
    "job_locks",
    "dead_letter_items",
    "chatroom_members",
    "project_operating_knowledge_embeddings",
)


#: The agent the consult runs as.
CONSULT_AGENT_ID = "futurer"

#: The agent TAG threaded on the enqueue — the consult profile.
CONSULT_AGENT_TAG = "consult"

#: The EXISTING queue the consult runs on.
CONSULT_QUEUE_NAME = "system_background_queue"

#: The metadata marker — it identifies the sweep's consults in the queue.
CONSULT_TRIGGER = "futurer-sweep-consult"

#: The message bound — ``_TASK_CONTEXT_MAX_CHARS`` (``daemon/tools/instance.py:130``).
CONSULT_MESSAGE_MAX_CHARS = 4000

#: ONE spine report interval — the hourly tick.  A pending consult older
#: than this flips the subject to STALE (``CONSULT_STALLED``).
CONSULT_STALL_SECONDS = 3600

#: The staged bundle's directory name, under the injected staged root.
_STAGE_SUBDIR = "futurer-sweep"

#: The typed status a SCHEDULED (handed-off, not yet landed) dispatch carries:
#: the enqueue was scheduled and its landing is NOT yet known (the tick
#: never waits).
CONSULT_DISPATCH_SCHEDULED = "CONSULT_DISPATCH_SCHEDULED"

#: The typed status a dispatch that could NOT be handed off carries.
CONSULT_DISPATCH_FAILED = "CONSULT_DISPATCH_FAILED"

#: The typed status a dispatch that could not even be ATTEMPTED carries
#: (no dispatcher, no staged root, an unreadable queue).
CONSULT_DISPATCH_UNAVAILABLE = "CONSULT_DISPATCH_UNAVAILABLE"

#: The typed unknown an UNREADABLE queue mints (M12 — a failed read must
#: never mint "no change"; the counters are UNKNOWN, never zero).
CONSULT_QUEUE_UNREADABLE = "CONSULT_QUEUE_UNREADABLE"

#: The typed status a dispatch with no subjects carries.
CONSULT_NO_SUBJECTS = "NO_SUBJECTS"

#: The typed status a bundle that could not be staged carries.
CONSULT_BUNDLE_UNSTAGED = "CONSULT_BUNDLE_UNSTAGED"

#: The typed status a queue that could not be resolved carries.
CONSULT_QUEUE_MISSING = "CONSULT_QUEUE_MISSING"

#: The typed status a refused enqueue carries.
CONSULT_ENQUEUE_REFUSED = "CONSULT_ENQUEUE_REFUSED"


@dataclass
class ConsultEnvelope:
    """The bounded evidence bundle."""

    message: str
    relative_path: str | None = None
    staged_path: str | None = None
    subjects: list[Subject] = field(default_factory=list)
    inline_count: int = 0
    staged_count: int = 0


@dataclass
class ConsultOutcome:
    """What the dispatch did.

    THE OUTCOME CONTRACT — the caller's contract, mirrored on
    :meth:`ConsultDispatcher.enqueue_nowait`:

    * ``enqueued=True`` — the consult row is KNOWN to exist;
    * ``scheduled=True`` — the enqueue was HANDED OFF and its landing is
      NOT yet known (the tick never waits for it);
    * ``enqueued=False`` AND ``scheduled=False`` — the dispatch did NOT
      happen.  ``status`` names WHY (a typed status) and the caller MUST
      surface it: a silent zero would read as "nothing is pending" when
      the truth is "unknown".
    """

    enqueued: bool = False
    scheduled: bool = False
    job_id: str | None = None
    status: str = "NOT_ENQUEUED"
    reason: str = ""
    subject_count: int = 0


@dataclass
class BatchConsultState:
    """The batch's consult liveness — the rot path's raw material.

    ``readable`` is FALSE when the queue could not be read at all: the
    counters are then UNKNOWN, never zero (M12 — a failed read must
    never mint "no change").  ``unknown_reason`` carries the named
    unknown the provider renders.
    """

    enqueued: int = 0
    landed: int = 0
    pending: int = 0
    oldest_pending_age_s: float | None = None
    stalled: bool = False
    readable: bool = True
    unknown_reason: str | None = None

    @property
    def liveness(self) -> float | None:
        """landed ÷ enqueued — ``None`` when nothing was enqueued."""
        if not self.readable:
            return None
        if self.enqueued <= 0:
            return None
        return float(self.landed) / float(self.enqueued)


def consult_idempotency_key(project_id: str, batch_id: str) -> str:
    """The batch's idempotency key — one consult per batch."""
    return "futurer-sweep-consult:%s:%s" % (project_id, batch_id)


def _relative_path(batch_id: str) -> str:
    """The staged bundle's path RELATIVE to the staged root."""
    safe_batch = "".join(
        char if char.isalnum() or char in "-_" else "-" for char in str(batch_id)
    )
    return "%s/%s.json" % (_STAGE_SUBDIR, safe_batch)


def stage_facts(
    staged_root: str,
    batch_id: str,
    subjects: Sequence[Subject],
) -> str:
    """Stage the FULL fact set under ``staged_root``; return the ABSOLUTE path.

    The file is written with mode 0600 and carries the canonical facts of
    every subject — no credentials, no absolute host paths inside the
    payload.
    """
    root = Path(staged_root).expanduser()
    target = root / _relative_path(batch_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "batch": str(batch_id),
        "subjects": [
            {
                "kind": subject.kind,
                "id": subject.id,
                "title": subject.title,
                "digest": subject.digest,
                "priority": subject.priority,
                "facts": subject.facts,
            }
            for subject in subjects
        ],
    }
    target.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        encoding="utf-8",
    )
    os.chmod(target, stat.S_IRUSR | stat.S_IWUSR)
    return str(target)


def read_staged_facts(staged_root: str, batch_id: str) -> list[dict[str, Any]] | None:
    """Read the staged subjects list for ``batch_id`` (or None if missing)."""
    try:
        root = Path(staged_root).expanduser()
        target = root / _relative_path(batch_id)
        if not target.exists():
            return None
        payload = json.loads(target.read_text(encoding="utf-8"))
        subjects = payload.get("subjects")
        if not isinstance(subjects, list):
            return None
        return subjects
    except Exception:  # noqa: BLE001
        return None


def build_envelope(
    subjects: Sequence[Subject],
    *,
    batch_id: str,
    project_id: str,
    timestamp: str,
    relative_path: str | None = None,
) -> ConsultEnvelope:
    """Build the bounded consult message.

    The message carries the instruction, the RELATIVE staged path, the top
    subjects and the digest list — and never exceeds
    :data:`CONSULT_MESSAGE_MAX_CHARS`.  The subjects that do not fit ride
    the staged file.
    """
    header = (
        "futurer-sweep · consult · batch %s · project %s\n"
        "Read the evidence for the subjects below, then answer with ONE "
        "advice per subject.\n"
        "Reply with a fenced block whose header line is EXACTLY "
        "```futurer-advice-v1, then one key=value per line in this EXACT "
        "order: kind, subject, digest, batch, at, near_future, far_future, "
        "quick_win, urgent, can_delay, advantages_and_tradeoffs, pick "
        "(act|defer|reject), confidence (a 0.00-1.00 string), then a line "
        "that is EXACTLY ```. Use the subject's kind/id/digest and this "
        "batch id in the first five keys.\n"
        "The eight advice parts, in this exact order: near_future, "
        "far_future, quick_win, urgent, can_delay, "
        "advantages_and_tradeoffs, pick (act|defer|reject), confidence "
        "(a string token such as 0.72).\n"
    ) % (batch_id, project_id)
    if relative_path:
        header += "The full fact set is staged at: %s\n" % relative_path
    header += "\nsubjects:\n"

    lines: list[str] = []
    inline = 0
    for subject in subjects:
        line = "- kind=%s subject=%s priority=%d digest=%s title=%s" % (
            subject.kind,
            subject.id,
            subject.priority,
            subject.digest,
            str(subject.title or "").replace("\n", " ")[:120],
        )
        candidate = header + "\n".join(lines + [line])
        if len(candidate) > CONSULT_MESSAGE_MAX_CHARS:
            break
        lines.append(line)
        inline += 1

    message = header + "\n".join(lines)
    if len(message) > CONSULT_MESSAGE_MAX_CHARS:
        message = message[: CONSULT_MESSAGE_MAX_CHARS - 1]
    digest_lines = [
        "%s|%s|%s" % (subject.kind, subject.id, subject.digest) for subject in subjects
    ]
    digest_block = "\ndigests:\n" + "\n".join(digest_lines)
    if len(message) + len(digest_block) <= CONSULT_MESSAGE_MAX_CHARS:
        message += digest_block
    return ConsultEnvelope(
        message=message,
        relative_path=relative_path,
        subjects=list(subjects),
        inline_count=inline,
        staged_count=max(0, len(subjects) - inline),
    )


class ConsultDispatcher:
    """Enqueue ONE futurer consult on the EXISTING background queue.

    THE OUTCOME CONTRACT (the caller's contract — the provider's block
    producer is the caller today):

    * ``enqueued=True`` — the consult row is KNOWN to exist;
    * ``scheduled=True`` — the enqueue was HANDED OFF and its landing is
      NOT yet known (the tick never waits for it);
    * ``enqueued=False`` AND ``scheduled=False`` — the dispatch did NOT
      happen.  ``status`` names WHY (a typed status) and the caller MUST
      surface it: a silent zero would read as "nothing is pending" when
      the truth is "unknown".

    THE SYNC ENTRY POINT — :meth:`enqueue_nowait`
    ---------------------------------------------

    The tick is a SYNC caller (the spine resolves the block by string and
    calls ``builder(ctx)``), so the dispatcher carries a genuine
    sync-callable entry point.  It NEVER raises and NEVER waits for the
    consult to land: it prepares the evidence bundle and resolves the
    queue inline (both bounded LOCAL work — a file write and one
    SELECT), then hands the enqueue itself to the daemon's event loop —
    or to a one-shot worker thread when the caller has no loop — and
    RETURNS IMMEDIATELY.
    """

    def __init__(
        self,
        job_queue_service: Any,
        *,
        project_id: str,
        staged_root: str | None = None,
    ) -> None:
        self._jobs = job_queue_service
        self._project_id = project_id
        self._staged_root = staged_root
        #: The last BACKGROUND dispatch failure — the tick's own visibility
        #: into a failure that happened after the block was rendered.
        self._last_dispatch_error: str | None = None

    # ── the sync entry point (the provider's call) ───────────────────────

    def enqueue_nowait(
        self,
        subjects: Sequence[Subject],
        *,
        batch_id: str,
        timestamp: str,
    ) -> ConsultOutcome:
        """Hand the consult to the queue — SYNC, NON-BLOCKING, NEVER RAISES.

        THE TICK NEVER WAITS: this method returns as soon as the enqueue
        is HANDED OFF (or refused).  It never calls an LLM, never waits
        for the consult to land and never raises out of itself — every
        failure is a TYPED outcome (see the class docstring's outcome
        contract).

        The hand-off is:
        * the daemon's RUNNING event loop, when there is one — the enqueue
          is scheduled onto it and this method returns immediately;
        * a ONE-SHOT worker thread, when the caller has no running loop
          (the daemon's report render may run off the loop's thread) — the
          thread ends with the enqueue.
        """
        envelope, failure = self._prepare(
            subjects, batch_id=batch_id, timestamp=timestamp
        )
        if failure is not None:
            return failure
        if envelope is None:  # pragma: no cover — _prepare returns one or the other
            return ConsultOutcome(
                status=CONSULT_DISPATCH_UNAVAILABLE,
                reason="the evidence bundle could not be prepared",
                subject_count=len(subjects),
            )

        queue, failure = self._resolve_queue()
        if failure is not None:
            return failure
        if queue is None:  # pragma: no cover — _resolve_queue returns one or the other
            return ConsultOutcome(
                status=CONSULT_DISPATCH_UNAVAILABLE,
                reason="the background queue could not be resolved",
                subject_count=len(subjects),
            )

        coroutine = self._enqueue_row(
            envelope, queue=queue, subjects=subjects, batch_id=batch_id
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None:
            try:
                asyncio.run_coroutine_threadsafe(coroutine, loop)
            except Exception as exc:  # noqa: BLE001 — a refused hand-off is DATA
                coroutine.close()
                return ConsultOutcome(
                    status=CONSULT_DISPATCH_FAILED,
                    reason="%s: %s" % (type(exc).__name__, exc),
                    subject_count=len(subjects),
                )
            return ConsultOutcome(
                scheduled=True,
                status=CONSULT_DISPATCH_SCHEDULED,
                reason="the consult was handed to the running event loop",
                subject_count=len(subjects),
            )

        # No running loop: hand the enqueue to a one-shot worker thread so
        # the tick is never blocked and the consult is never lost.
        try:
            worker = threading.Thread(
                target=self._run_background,
                args=(coroutine,),
                name="futurer-sweep-consult",
                daemon=True,
            )
            worker.start()
        except Exception as exc:  # noqa: BLE001 — a refused hand-off is DATA
            coroutine.close()
            return ConsultOutcome(
                status=CONSULT_DISPATCH_FAILED,
                reason="%s: %s" % (type(exc).__name__, exc),
                subject_count=len(subjects),
            )
        return ConsultOutcome(
            scheduled=True,
            status=CONSULT_DISPATCH_SCHEDULED,
            reason="the consult was handed to a worker thread (no running loop)",
            subject_count=len(subjects),
        )

    def last_dispatch_error(self) -> str | None:
        """The last BACKGROUND dispatch failure, or ``None``.

        A handed-off enqueue fails AFTER the block was rendered, so the
        failure would otherwise be invisible.  It is recorded here and
        surfaced by the NEXT tick — the rot stays visible (plan §5.3).
        """
        return self._last_dispatch_error

    def _run_background(self, coroutine: Any) -> None:
        """Run a handed-off enqueue to completion — never raising.

        The outcome is recorded on the dispatcher: a successful enqueue
        CLEARS the recorded failure, a failed one RECORDS it, so the next
        tick can surface it (the failure is never swallowed).
        """
        try:
            outcome = asyncio.run(coroutine)
        except Exception as exc:  # noqa: BLE001 — a failed hand-off is DATA
            self._last_dispatch_error = "%s(%s): %s" % (
                CONSULT_DISPATCH_FAILED,
                type(exc).__name__,
                exc,
            )
            return
        if getattr(outcome, "enqueued", False):
            self._last_dispatch_error = None
            return
        self._last_dispatch_error = "%s(%s)" % (
            getattr(outcome, "status", "UNKNOWN"),
            getattr(outcome, "reason", "") or "the consult was not enqueued",
        )

    # ── the async entry point (the original caller) ──────────────────────

    async def enqueue(
        self,
        subjects: Sequence[Subject],
        *,
        batch_id: str,
        timestamp: str,
    ) -> ConsultOutcome:
        """Enqueue the consult — never blocking, never raising."""
        envelope, failure = self._prepare(
            subjects, batch_id=batch_id, timestamp=timestamp
        )
        if failure is not None:
            return failure
        if envelope is None:  # pragma: no cover — _prepare returns one or the other
            return ConsultOutcome(
                status=CONSULT_DISPATCH_UNAVAILABLE,
                reason="the evidence bundle could not be prepared",
                subject_count=len(subjects),
            )

        queue, failure = await _to_thread(self._resolve_queue)
        if failure is not None:
            return failure
        if queue is None:  # pragma: no cover — _resolve_queue returns one or the other
            return ConsultOutcome(
                status=CONSULT_DISPATCH_UNAVAILABLE,
                reason="the background queue could not be resolved",
                subject_count=len(subjects),
            )

        return await self._enqueue_row(
            envelope, queue=queue, subjects=subjects, batch_id=batch_id
        )

    # ── the internals ─────────────────────────────────────────────────────

    def _prepare(
        self,
        subjects: Sequence[Subject],
        *,
        batch_id: str,
        timestamp: str,
    ) -> tuple[ConsultEnvelope | None, ConsultOutcome | None]:
        """Stage the bundle and build the envelope — the bounded half."""
        if not subjects:
            return None, ConsultOutcome(
                status=CONSULT_NO_SUBJECTS, reason="no subjects selected"
            )

        relative_path = None
        staged_path = None
        if self._staged_root:
            try:
                staged_path = stage_facts(self._staged_root, batch_id, subjects)
                relative_path = _relative_path(batch_id)
            except Exception as exc:  # noqa: BLE001 — a failed stage is DATA
                return None, ConsultOutcome(
                    status=CONSULT_BUNDLE_UNSTAGED,
                    reason="%s: %s" % (type(exc).__name__, exc),
                    subject_count=len(subjects),
                )
        else:
            # Fail closed: a consult that cannot see the full fact set would
            # advise on incomplete evidence — the false-dark this lane exists
            # to prevent.  The staged root is the HOST's choice (plan
            # DISAGREEMENTS 2 — the futurer's readable root is UNVERIFIED).
            return None, ConsultOutcome(
                status=CONSULT_BUNDLE_UNSTAGED,
                reason="no staged root is configured for the evidence bundle",
                subject_count=len(subjects),
            )

        envelope = build_envelope(
            subjects,
            batch_id=batch_id,
            project_id=self._project_id,
            timestamp=timestamp,
            relative_path=relative_path,
        )
        return envelope, None

    def _resolve_queue(self) -> tuple[Any | None, ConsultOutcome | None]:
        """Resolve the EXISTING background queue — one bounded SELECT.

        The house precedent reaches into the service's own repository the
        same way (``daemon/services/blueprint_job_helper.py:129-161`` —
        ``get_by_name(project_id, "system_background_queue")``); the
        service exposes NO public accessor, so this lane ALIGNS with the
        precedent rather than inventing one.

        A queue that cannot be found is a TYPED refusal, not a silent
        zero: the caller must be able to say "the consult could not be
        dispatched" instead of "nothing is pending".
        """
        try:
            queue = self._jobs._queue_repo.get_by_name(
                self._project_id, CONSULT_QUEUE_NAME
            )
        except Exception as exc:  # noqa: BLE001 — a failed lookup is DATA
            return None, ConsultOutcome(
                status=CONSULT_QUEUE_MISSING,
                reason="%s: %s" % (type(exc).__name__, exc),
            )
        if queue is None:
            return None, ConsultOutcome(
                status=CONSULT_QUEUE_MISSING,
                reason="queue %r not found for project %s"
                % (CONSULT_QUEUE_NAME, self._project_id),
            )
        return queue, None

    async def _enqueue_row(
        self,
        envelope: ConsultEnvelope,
        *,
        queue: Any,
        subjects: Sequence[Subject],
        batch_id: str,
    ) -> ConsultOutcome:
        """Write the consult row — the ASYNC half, never raising."""
        metadata = {
            "trigger": CONSULT_TRIGGER,
            "batch_id": str(batch_id),
            "agent_tag": CONSULT_AGENT_TAG,
            "subjects": [
                "%s|%s|%s" % (subject.kind, subject.id, subject.digest)
                for subject in list(subjects)[:12]
            ],
        }
        try:
            job = await self._jobs.enqueue(
                agent_id=CONSULT_AGENT_ID,
                message=envelope.message,
                source=CONSULT_TRIGGER,
                project_id=self._project_id,
                priority=9,
                queue_id=queue.queue_id,
                metadata=metadata,
                idempotency_key=consult_idempotency_key(self._project_id, batch_id),
                job_type="task",
                agent_tag=CONSULT_AGENT_TAG,
            )
        except Exception as exc:  # noqa: BLE001 — a failed enqueue is DATA
            return ConsultOutcome(
                status=CONSULT_ENQUEUE_REFUSED,
                reason="%s: %s" % (type(exc).__name__, exc),
                subject_count=len(subjects),
            )
        return ConsultOutcome(
            enqueued=True,
            job_id=getattr(job, "job_id", None),
            status="ENQUEUED",
            subject_count=len(subjects),
        )


def count_rows(engine: Any, tables: Sequence[str] = AUDIT_TABLES) -> dict[str, int]:
    """The row count of each named table — the audit's measurement.

    A table that cannot be read counts as ``-1``: UNKNOWN, never zero.
    A fabricated zero is the false-dark this lane exists to prevent.
    """
    from sqlalchemy import text as sql_text  # noqa: PLC0415

    counts: dict[str, int] = {}
    try:
        from sqlmodel import Session  # noqa: PLC0415

        with Session(engine) as session:
            for table in tables:
                try:
                    row = session.exec(sql_text("SELECT COUNT(*) FROM %s" % table)).one()
                    counts[table] = int(row[0])
                except Exception:  # noqa: BLE001 — an unreadable table is UNKNOWN
                    counts[table] = -1
    except Exception:  # noqa: BLE001 — an unreadable engine is UNKNOWN
        return {table: -1 for table in tables}
    return counts


def residual_rows(
    before: dict[str, int], after: dict[str, int]
) -> dict[str, int]:
    """The tables whose row count MOVED inside the audit window.

    A residual write ⇒ the advice is DISCARDED and a
    ``SWEEP_ADVICE_REJECTED`` note is written.  The audit bounds the
    DAMAGE, not the residue: a residual POK row SURVIVES (there is no
    delete path in the POK store) and stays index-visible.
    """
    residual: dict[str, int] = {}
    for table, count in after.items():
        before_count = before.get(table, -1)
        if before_count < 0 or count < 0:
            continue
        if count > before_count:
            residual[table] = count - before_count
    return residual


async def _to_thread(func: Any, *args: Any) -> Any:
    """Run a blocking call off the event loop."""
    import asyncio  # noqa: PLC0415

    return await asyncio.to_thread(func, *args)


def read_batch_consults(
    engine: Any,
    *,
    project_id: str,
    batch_id: str,
    now: datetime | None = None,
) -> BatchConsultState:
    """The batch's consult liveness — read from the job queue rows.

    ENQUEUED = the batch's consult rows; LANDED = the rows whose
    ``admission_state`` is ``done``; PENDING = enqueued but not landed.
    A pending consult older than :data:`CONSULT_STALL_SECONDS` (ONE spine
    report interval — the hourly tick) makes the batch STALLED, and the
    provider records the typed status ``CONSULT_STALLED``.

    AN UNREADABLE QUEUE IS UNKNOWN, NEVER ZERO (M12): a read failure
    returns a state whose ``readable`` is False and whose
    ``unknown_reason`` carries the NAMED unknown — the provider renders
    it as ``UNMEASURABLE(<reason>)`` instead of a zeroed counter, because
    a zeroed counter is indistinguishable from "no consult was enqueued"
    and would read as "no change".
    """
    from sqlmodel import Session, select  # noqa: PLC0415

    from daemon.repositories.job_queue.models import (  # noqa: PLC0415
        AdmissionState,
        JobItem,
    )

    moment = now or datetime.now(timezone.utc)
    state = BatchConsultState()
    try:
        with Session(engine) as session:
            rows = session.exec(
                select(JobItem).where(
                    JobItem.project_id == project_id,
                    JobItem.job_type == "task",
                )
            ).all()
    except Exception as exc:  # noqa: BLE001 — an unreadable queue is UNKNOWN
        return BatchConsultState(
            readable=False,
            unknown_reason="%s(%s)" % (CONSULT_QUEUE_UNREADABLE, type(exc).__name__),
        )
    for row in rows:
        metadata = dict(getattr(row, "job_metadata", None) or {})
        if metadata.get("trigger") != CONSULT_TRIGGER:
            continue
        if str(metadata.get("batch_id") or "") != str(batch_id):
            continue
        state.enqueued += 1
        if str(row.admission_state or "") == AdmissionState.DONE.value:
            state.landed += 1
            continue
        state.pending += 1
        try:
            created = datetime.fromisoformat(str(row.created_at))
        except (TypeError, ValueError):
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        age = (moment - created).total_seconds()
        if state.oldest_pending_age_s is None or age > state.oldest_pending_age_s:
            state.oldest_pending_age_s = age
    if (
        state.oldest_pending_age_s is not None
        and state.oldest_pending_age_s > CONSULT_STALL_SECONDS
    ):
        state.stalled = True
    return state
