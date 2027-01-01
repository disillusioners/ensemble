"""The sweep tick — the daemon-side entry point."""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from daemon.services.empress_lovely_care import cached_flag_state, is_empress_lovely_care_enabled
from daemon.services.schedule_condition import evaluate, parse_condition
from daemon.services.system_schedules.registry import EMPRESS_LOVELY_CARE_SWEEP

from .consult import (
    CONSULT_DISPATCH_FAILED,
    CONSULT_DISPATCH_SCHEDULED,
    CONSULT_DISPATCH_UNAVAILABLE,
    ConsultDispatcher,
    CONSULT_TRIGGER,
    read_batch_consults,
)
from .delivery import deliver_to_room
from .subjects import BoardItemSource, select_subjects
from .writer import DaemonSweepWriter, Advice

__all__ = ["SweepStatus", "run_tick"]

logger = logging.getLogger(__name__)

# In-memory dedupe of ingested batches (best-effort within process).
_INGESTED_BATCHES: set[str] = set()

# Bounded scan limit for DONE consult batches (newest-completed first).
INGEST_SCAN_LIMIT = 500

# Bounded presentation of the census reasons in the tick detail.
MAX_CENSUS_REASONS = 3
MAX_CENSUS_REASON_CHARS = 120


@dataclass(frozen=True)
class SweepStatus:
    status: str
    detail: str = ""
    subjects: int = 0
    delivery: str | None = None
    consult: str | None = None
    batch_id: str = ""
    disposition: str | None = None

    def to_json(self) -> str:
        payload = {
            "status": self.status,
            "detail": (self.detail or "")[:500],
            "subjects": self.subjects,
            "delivery": self.delivery,
            "consult": self.consult,
            "batch_id": self.batch_id,
            "disposition": self.disposition,
        }
        return json.dumps(payload)


def _utc_hour_id(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H")


def _utc_now_iso(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.isoformat()


def _census_reasons(census: Any) -> list[str]:
    """The per-source REASON a census could not produce a denominator.

    The disposition names the CLASS of unknown; the per-source reason — a
    capped board page, a failed scope probe — lives only on the read.
    Without it an operator sees THAT the sweep is dark and never WHY, and
    the 200-item cap is now REACHABLE (the board read is unbound), so the
    sweep goes dark exactly when the board is busiest.  Deduped,
    order-preserving and bounded so the detail stays ONE short clause.
    """
    reasons: list[str] = []
    for read in census or []:
        error = getattr(read, "error", None)
        if not error:
            continue
        text = " ".join(str(error).split())
        if not text:
            continue
        if len(text) > MAX_CENSUS_REASON_CHARS:
            text = text[:MAX_CENSUS_REASON_CHARS] + "..."
        if text not in reasons:
            reasons.append(text)
    return reasons[:MAX_CENSUS_REASONS]


async def run_tick(manager: Any, *, now: datetime | None = None) -> SweepStatus:
    try:
        return await _run_tick_impl(manager, now=now)
    except Exception as exc:  # noqa: BLE001 — never propagate
        return SweepStatus(
            status="TICK_ERROR",
            detail=f"{type(exc).__name__}: {exc}",
            batch_id=_utc_hour_id(now),
        )


async def _run_tick_impl(manager: Any, *, now: datetime | None = None) -> SweepStatus:
    batch_id = _utc_hour_id(now)
    now_iso = _utc_now_iso(now)

    # 1. Flag re-read.
    flag = cached_flag_state()
    if getattr(flag, "source", None) == "unreadable":
        try:
            flag = await is_empress_lovely_care_enabled()
        except Exception:  # noqa: BLE001
            flag = cached_flag_state()
    if not getattr(flag, "enabled", False):
        return SweepStatus(status="UNARMED", detail="flag not armed", batch_id=batch_id)

    # 2. Busy re-check through the SAME evaluator.
    condition = parse_condition(EMPRESS_LOVELY_CARE_SWEEP.condition)
    decision = await asyncio.to_thread(evaluate, condition)
    if getattr(decision, "decision", "error") != "fire":
        reason = getattr(decision, "reason", "") or "not-fire"
        return SweepStatus(
            status="DEFERRED_BUSY",
            detail=str(reason),
            batch_id=batch_id,
        )

    board_service = getattr(manager, "board_service", None)
    engine = getattr(manager, "_engine", None) or getattr(manager, "engine", None)
    job_queue_service = getattr(manager, "job_queue_service", None)
    if job_queue_service is None:
        job_queue_service = getattr(manager, "_job_queue_service", None)

    # D-ARR-9 (the sweep consumer): the manager owns the room chat
    # service and the delivery service (manager.py builds both). Both
    # are threaded into the delivery leg so the tagged live Ari is
    # WOKEN through the delivery lane's system-producer seam — the
    # measured defect was that the service-level append only WRITES the
    # row. ``None`` (a bare engine, a stub manager) keeps today's
    # append-only behaviour; the room post stays best-effort and the
    # board note stays the home of record (D-ARR-10).
    room_service = getattr(manager, "_room_chat_service", None)
    delivery_service = getattr(manager, "_room_delivery_service", None)

    import daemon.constants as dc

    # The WRITE scope.  The anchor, the INGEST scan and the consult
    # DISPATCHER all share ONE scope: the dispatcher's ``project_id`` is
    # the idempotency key AND the scope the ingest scan reads back, and
    # the queue lookup is project-scoped.  The SUBJECT READ is a
    # DIFFERENT thing and is NOT bound to it (step 4).
    write_project_id = getattr(manager, "project_id", None) or dc.SYSTEM_DEFAULT_PROJECT_ID
    if write_project_id is None:
        write_project_id = ""

    # 3. INGEST finished consults since the last tick.
    delivery_status: str | None = None
    if engine is not None and board_service is not None:
        try:
            from daemon.services.pok_service import POKService

            pok_service = POKService(engine)
        except Exception:  # noqa: BLE001
            pok_service = None
        writer = DaemonSweepWriter(
            board_service=board_service,
            pok_service=pok_service,
            project_id=str(write_project_id or ""),
            author_instance="daemon:futurer-sweep",
        )

        # find finished consults
        #
        # THE SCAN'S COST — BOUNDED BY DESIGN, AND MEASURED.
        #
        # The scan loads WHOLE ``JobItem`` rows, so each row carries its
        # ``job_metadata`` — and a consult row's metadata carries the
        # EVIDENCE BUNDLE (the frozen facts of the batch's subjects).
        # The per-row cost is therefore bounded by the two subject caps:
        # ``MAX_FACTS_CHARS_PER_SUBJECT`` (M = 1200 chars per subject)
        # times ``MAX_SUBJECTS_PER_BATCH`` (N = 12 subjects per batch).
        #
        #   THE ARITHMETIC (the bound):  M x N = 1200 x 12 = 14,400
        #   chars of facts per row; at the scan limit of 500 rows that
        #   is 7,200,000 chars = 6.87 MiB of facts ALONE (plus the JSON
        #   envelope, the digest list and the per-subject fields).
        #
        #   THE MEASUREMENT (the real number): a produced consult row
        #   whose facts FILL the M budget serialises to ~15,083 bytes of
        #   metadata per row, so a 500-row scan is ~7.19 MiB.
        #
        # So the scan's worst case is ~7 MiB of transient row data per
        # tick — BOUNDED by the M/N caps and the 500-row limit, and
        # never unbounded by the number of consults ever dispatched.
        # (The rows are released when the scan's list goes out of scope;
        # only the subjects that survive the filter are retained.)
        finished_rows: list[Any] = []
        try:
            from daemon.repositories.job_queue.repository import JobRepository

            rows = JobRepository(engine).list_done_by_project(
                write_project_id, limit=INGEST_SCAN_LIMIT
            )
            for row in rows or []:
                metadata = dict(getattr(row, "job_metadata", None) or {})
                if metadata.get("trigger") != CONSULT_TRIGGER:
                    continue
                b = str(metadata.get("batch_id") or "")
                if not b or b in _INGESTED_BATCHES:
                    continue
                finished_rows.append((row, b, metadata))
        except Exception as exc:  # noqa: BLE001
            logger.warning("futurer-sweep ingest scan failed (%s)", type(exc).__name__)
            finished_rows = []

        for row, b, metadata in finished_rows:
            try:
                # Resolve the top subject for this batch.
                kind = "lane"
                sid = b
                digest = ""
                subjects_meta = metadata.get("subjects")
                if isinstance(subjects_meta, list) and subjects_meta:
                    parts = str(subjects_meta[0]).split("|", 2)
                    if len(parts) == 3:
                        kind, sid, digest = parts[0], parts[1], parts[2]
                if not digest:
                    digest = "0" * 64

                from .subjects import Subject

                subject = Subject(
                    kind=kind,
                    id=sid,
                    title="",
                    facts={},
                    digest=digest,
                    priority=0,
                )

                # Extract the consult's answer.
                content = getattr(row, "result_summary", None)
                if not content:
                    content = metadata.get("result_summary")
                if not content:
                    checkpointer = getattr(manager, "_checkpointer", None)
                    if checkpointer is not None and getattr(row, "instance_id", None):
                        try:
                            from daemon.services.completion_content import (
                                get_last_assistant_message,
                            )

                            content, _ = await get_last_assistant_message(
                                checkpointer, row.instance_id
                            )
                        except Exception:  # noqa: BLE001
                            content = None

                if not content:
                    logger.warning(
                        "futurer-sweep ingest: no content for batch %s; will retry next tick",
                        b,
                    )
                    continue

                from .writer import Advice, parse_advice

                parsed = parse_advice(content)
                if parsed is None:
                    receipt = writer.write_rejection(
                        subject,
                        digest=digest,
                        batch_id=b,
                        timestamp=now_iso,
                        detail="advice-unparseable len=%d" % len(content),
                    )
                    _INGESTED_BATCHES.add(b)
                    try:
                        await deliver_to_room(
                            engine=engine,
                            room_service=room_service,
                            delivery_service=delivery_service,
                            message=getattr(receipt, "board_note_ref", {}).get("text", "")
                            if isinstance(getattr(receipt, "board_note_ref", None), dict)
                            else "",
                        )
                    except Exception:  # noqa: BLE001
                        pass
                    continue

                advice_keys = (
                    "near_future",
                    "far_future",
                    "quick_win",
                    "urgent",
                    "can_delay",
                    "advantages_and_tradeoffs",
                    "pick",
                    "confidence",
                )
                advice = Advice(**{k: parsed[k] for k in advice_keys})

                receipt = writer.write_advisory(
                    subject,
                    advice,
                    digest=digest,
                    batch_id=b,
                    timestamp=now_iso,
                )
                try:
                    outcome = await deliver_to_room(
                        engine=engine,
                        room_service=room_service,
                        delivery_service=delivery_service,
                        message=getattr(receipt, "board_note_ref", {}).get("text", "")
                        if isinstance(getattr(receipt, "board_note_ref", None), dict)
                        else "",
                    )
                    delivery_status = getattr(outcome, "status", None)
                except Exception:  # noqa: BLE001
                    delivery_status = "DELIVERY_APPEND_REFUSED"
                _INGESTED_BATCHES.add(b)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "futurer-sweep ingest failed for batch %s (%s)", b, type(exc).__name__
                )

    # 4. SELECT subjects.
    #
    # The board is ONE global namespace, so the READ is bound to the
    # WHOLE board (NO ``project_id``): a project-scoped read is not a
    # narrower view but an arbitrary slice that cannot see the rows
    # carrying a NULL project.  The WRITE scope above is a different
    # thing and does NOT narrow the read.
    #
    # The three stubbed sources (mission / anomaly / lane) are GONE: each
    # fabricated a COMPLETE read of an EMPTY population, which turned
    # "I read nothing" into "there was nothing to do".
    sources = []
    if board_service is not None:
        sources.append(BoardItemSource(board_service))

    selection = select_subjects(sources)
    subjects = list(selection.subjects or [])
    disposition = selection.disposition
    # The CENSUS REASON(S): the disposition names the CLASS of unknown and
    # the reason names the CAUSE.  Carried into the detail on BOTH paths
    # so an unreadable read is DIAGNOSABLE from the tick's own output.
    reasons = _census_reasons(getattr(selection, "census", None))
    reasons_clause = ("; reasons=%s" % ", ".join(reasons)) if reasons else ""
    if not subjects:
        # The BARE "no subjects selected" is reserved for a disposition of
        # None; a named disposition is carried VERBATIM so the tick never
        # reports an UNKNOWN denominator as a quiet hour.
        detail = (
            "no subjects selected"
            if disposition is None
            else "no subjects selected; disposition=%s" % disposition
        )
        detail = "%s%s" % (detail, reasons_clause)
        return SweepStatus(
            status="NO_SUBJECTS",
            detail=detail,
            subjects=0,
            delivery=delivery_status,
            batch_id=batch_id,
            disposition=disposition,
        )

    # 5. ENQUEUE one consult.
    consult_status: str | None = None
    handed_off = False
    if job_queue_service is not None:
        try:
            dispatcher = ConsultDispatcher(
                job_queue_service,
                project_id=str(write_project_id or ""),
            )
            outcome = await dispatcher.enqueue(
                subjects, batch_id=batch_id, timestamp=now_iso
            )
            consult_status = getattr(outcome, "status", None)
            # THE HAND-OFF (v0.33.8): the outcome reports the enqueue was
            # handed off — ``enqueued``/``scheduled`` truthy, status
            # ENQUEUED / CONSULT_DISPATCH_SCHEDULED.
            handed_off = bool(
                getattr(outcome, "enqueued", False)
                or getattr(outcome, "scheduled", False)
                or consult_status in ("ENQUEUED", CONSULT_DISPATCH_SCHEDULED)
            )
        except Exception as exc:  # noqa: BLE001 — a failed dispatch is DATA
            consult_status = "%s: %s" % (CONSULT_DISPATCH_FAILED, type(exc).__name__)
    else:
        consult_status = CONSULT_DISPATCH_UNAVAILABLE

    # THE STATUS LITERAL (v0.33.8, the front door's second addendum —
    # RULING 1): ``DISPATCH_SCHEDULED`` ONLY when the consult outcome
    # reports a HAND-OFF.  Otherwise the top-level status CARRIES UP THE
    # CONSULT'S OWN TYPED TOKEN verbatim (``CONSULT_QUEUE_MISSING``,
    # ``CONSULT_ENQUEUE_REFUSED``, ``CONSULT_DISPATCH_UNAVAILABLE``,
    # ...), so a reader keying on ``status`` alone can never read a
    # failed-closed dispatch as a scheduled one.  ONE exception: a
    # dispatch EXCEPTION carries the CLEAN ``CONSULT_DISPATCH_FAILED``
    # token — the exception type stays visible in ``consult`` and in
    # ``detail`` (``consult=CONSULT_DISPATCH_FAILED: <Type>``), never in
    # the status.  There is NO separate refusal literal of the tick's own —
    # the consult's OWN typed token is CARRIED UP verbatim.
    if handed_off:
        tick_status = "DISPATCH_SCHEDULED"
    else:
        tick_status = str(
            consult_status or CONSULT_DISPATCH_UNAVAILABLE
        ).split(":", 1)[0].strip()

    # The detail names the CONSULT STATUS, never "enqueued consult": the
    # dispatch can legitimately fail to enqueue (a typed refusal, or an
    # unreadable row), and a detail that claims an enqueue that did not
    # happen is a lie the tick cannot afford.  The detail is UNCHANGED by
    # the ruling: it is "consult=<consult_status>" verbatim, so the typed
    # refusal (and any exception type) stays named here.
    detail = "consult=%s" % (consult_status or "unknown")
    if disposition is not None:
        detail = "%s; disposition=%s" % (detail, disposition)
    detail = "%s%s" % (detail, reasons_clause)
    return SweepStatus(
        status=tick_status,
        detail=detail,
        subjects=len(subjects),
        delivery=delivery_status,
        consult=consult_status,
        batch_id=batch_id,
        disposition=disposition,
    )
