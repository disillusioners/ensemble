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

import json
import os
import stat
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from daemon.services.futurer_sweep.subjects import Subject

__all__ = [
    "AUDIT_TABLES",
    "CONSULT_AGENT_ID",
    "CONSULT_AGENT_TAG",
    "CONSULT_MESSAGE_MAX_CHARS",
    "CONSULT_QUEUE_NAME",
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
    """What the dispatch did."""

    enqueued: bool = False
    job_id: str | None = None
    status: str = "NOT_ENQUEUED"
    reason: str = ""
    subject_count: int = 0


@dataclass
class BatchConsultState:
    """The batch's consult liveness — the rot path's raw material."""

    enqueued: int = 0
    landed: int = 0
    pending: int = 0
    oldest_pending_age_s: float | None = None
    stalled: bool = False

    @property
    def liveness(self) -> float | None:
        """landed ÷ enqueued — ``None`` when nothing was enqueued."""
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
        "The eight parts, in this exact order: near_future, far_future, "
        "quick_win, urgent, can_delay, advantages_and_tradeoffs, pick "
        "(act|defer|reject), confidence (a string token such as 0.72).\n"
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
    """Enqueue ONE futurer consult on the EXISTING background queue."""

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

    async def enqueue(
        self,
        subjects: Sequence[Subject],
        *,
        batch_id: str,
        timestamp: str,
    ) -> ConsultOutcome:
        """Enqueue the consult — never blocking, never raising."""
        if not subjects:
            return ConsultOutcome(status="NO_SUBJECTS", reason="no subjects selected")

        relative_path = None
        staged_path = None
        if self._staged_root:
            try:
                staged_path = stage_facts(self._staged_root, batch_id, subjects)
                relative_path = _relative_path(batch_id)
            except Exception as exc:  # noqa: BLE001 — a failed stage is DATA
                return ConsultOutcome(
                    status="CONSULT_BUNDLE_UNSTAGED",
                    reason="%s: %s" % (type(exc).__name__, exc),
                    subject_count=len(subjects),
                )
        else:
            # Fail closed: a consult that cannot see the full fact set would
            # advise on incomplete evidence — the false-dark this lane exists
            # to prevent.  The staged root is the HOST's choice (plan
            # DISAGREEMENTS 2 — the futurer's readable root is UNVERIFIED).
            return ConsultOutcome(
                status="CONSULT_BUNDLE_UNSTAGED",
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

        try:
            queue = await _to_thread(self._jobs._queue_repo.get_by_name, self._project_id, CONSULT_QUEUE_NAME)
        except Exception as exc:  # noqa: BLE001 — a failed lookup is DATA
            return ConsultOutcome(
                status="CONSULT_QUEUE_MISSING",
                reason="%s: %s" % (type(exc).__name__, exc),
                subject_count=len(subjects),
            )
        if queue is None:
            return ConsultOutcome(
                status="CONSULT_QUEUE_MISSING",
                reason="queue %r not found for project %s" % (CONSULT_QUEUE_NAME, self._project_id),
                subject_count=len(subjects),
            )

        metadata = {
            "trigger": CONSULT_TRIGGER,
            "batch_id": str(batch_id),
            "agent_tag": CONSULT_AGENT_TAG,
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
                status="CONSULT_ENQUEUE_REFUSED",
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
    except Exception:  # noqa: BLE001 — an unreadable queue is UNKNOWN
        return state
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
