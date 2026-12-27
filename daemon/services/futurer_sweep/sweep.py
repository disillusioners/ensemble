"""The sweep tick — the daemon-side entry point."""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from daemon.services.empress_love import cached_flag_state, is_empress_love_enabled
from daemon.services.schedule_condition import evaluate, parse_condition
from daemon.services.system_schedules.registry import EMPRESS_LOVE_SWEEP

from .consult import ConsultDispatcher, CONSULT_TRIGGER, read_batch_consults
from .delivery import deliver_to_room
from .subjects import (
    AnomalySource,
    BoardItemSource,
    LaneSource,
    MissionSource,
    select_subjects,
)
from .writer import DaemonSweepWriter, Advice

__all__ = ["SweepStatus", "run_tick"]

logger = logging.getLogger(__name__)

try:
    from daemon.repositories.job_queue.repository import (
        JobRepository as _JOB_REPOSITORY_ORIGINAL,
    )
except Exception:  # pragma: no cover
    _JOB_REPOSITORY_ORIGINAL = None
JobRepository = _JOB_REPOSITORY_ORIGINAL

# In-memory dedupe of ingested batches (best-effort within process).
_INGESTED_BATCHES: set[str] = set()

# Bounded scan limit for DONE consult batches (newest-completed first).
INGEST_SCAN_LIMIT = 500


@dataclass(frozen=True)
class SweepStatus:
    status: str
    detail: str = ""
    subjects: int = 0
    delivery: str | None = None
    consult: str | None = None
    batch_id: str = ""

    def to_json(self) -> str:
        payload = {
            "status": self.status,
            "detail": (self.detail or "")[:500],
            "subjects": self.subjects,
            "delivery": self.delivery,
            "consult": self.consult,
            "batch_id": self.batch_id,
        }
        return json.dumps(payload)


def _utc_hour_id(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H")


def _utc_now_iso(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.isoformat()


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
            flag = await is_empress_love_enabled()
        except Exception:  # noqa: BLE001
            flag = cached_flag_state()
    if not getattr(flag, "enabled", False):
        return SweepStatus(status="UNARMED", detail="flag not armed", batch_id=batch_id)

    # 2. Busy re-check through the SAME evaluator.
    condition = parse_condition(EMPRESS_LOVE_SWEEP.condition)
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

    import daemon.constants as dc

    project_id = getattr(manager, "project_id", None) or dc.SYSTEM_DEFAULT_PROJECT_ID
    if project_id is None:
        project_id = ""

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
            project_id=str(project_id or ""),
            author_instance="daemon:futurer-sweep",
        )

        # find finished consults
        finished_rows: list[Any] = []
        try:
            import sys as _sys

            def _resolve_job_repository():
                sweep_attr = globals().get("JobRepository", None)
                repo_mod = _sys.modules.get(
                    "daemon.repositories.job_queue.repository"
                )
                repo_attr = (
                    getattr(repo_mod, "JobRepository", None)
                    if repo_mod is not None
                    else None
                )
                if (
                    sweep_attr is not None
                    and sweep_attr is not _JOB_REPOSITORY_ORIGINAL
                ):
                    return sweep_attr
                if (
                    repo_attr is not None
                    and repo_attr is not _JOB_REPOSITORY_ORIGINAL
                ):
                    return repo_attr
                if repo_attr is not None:
                    return repo_attr
                if sweep_attr is not None:
                    return sweep_attr
                from daemon.repositories.job_queue.repository import (
                    JobRepository as _JR,
                )
                return _JR

            RepoCls = _resolve_job_repository()
            repo = RepoCls(engine)
            rows = repo.list_done_by_project(project_id, limit=INGEST_SCAN_LIMIT)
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

        staged_root = getattr(manager, "_staged_root", None) or getattr(manager, "staged_root", None)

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
                if not digest and staged_root:
                    try:
                        from .consult import read_staged_facts

                        staged = read_staged_facts(staged_root, b)
                        if isinstance(staged, list) and staged:
                            top = staged[0]
                            kind = str(top.get("kind") or kind)
                            sid = str(top.get("id") or sid)
                            digest = str(top.get("digest") or digest)
                    except Exception:  # noqa: BLE001
                        pass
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
    sources = []
    if board_service is not None:
        sources.append(BoardItemSource(board_service, project_id=project_id))
    sources.append(MissionSource(lambda: []))
    sources.append(AnomalySource(lambda: []))
    sources.append(LaneSource(lambda: {}))

    selection = select_subjects(sources)
    subjects = list(selection.subjects or [])
    if not subjects:
        return SweepStatus(
            status="NO_SUBJECTS",
            detail="no subjects selected",
            subjects=0,
            delivery=delivery_status,
            batch_id=batch_id,
        )

    # 5. ENQUEUE one consult.
    consult_status: str | None = None
    if job_queue_service is not None:
        try:
            dispatcher = ConsultDispatcher(
                job_queue_service,
                project_id=str(project_id or ""),
                staged_root=None,
            )
            outcome = await dispatcher.enqueue(
                subjects, batch_id=batch_id, timestamp=now_iso
            )
            consult_status = getattr(outcome, "status", None)
        except Exception as exc:  # noqa: BLE001
            consult_status = f"CONSULT_DISPATCH_FAILED: {type(exc).__name__}"
    else:
        consult_status = "CONSULT_DISPATCH_UNAVAILABLE"

    return SweepStatus(
        status="DISPATCH_SCHEDULED",
        detail="enqueued consult",
        subjects=len(subjects),
        delivery=delivery_status,
        consult=consult_status,
        batch_id=batch_id,
    )
