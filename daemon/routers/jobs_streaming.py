"""Job Queue SSE Streaming API endpoints."""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Request
from sse_starlette.sse import EventSourceResponse

from daemon.auth.decorators import scope_required
from daemon.services.job_queue_service import JobQueueService
from daemon.services.mission_resolver import (
    mission_projection_to_dict as _mission_projection_to_dict,
)
from .schemas import JobNotFoundResponse
from .jobs_crud import get_job_queue_service, TERMINAL_STATUSES

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jobs", tags=["jobs"])


# ── Resolver-gated read adapter ─────────────────────────────────────────────
# Phase 7 (Job as Queue Proxy): every read path resolves through
# :meth:`JobQueueService.get_work` (a :class:`WorkRecord`) so the
# ``status`` is sourced from the joined Instance rather than the
# JobItem mirror. The resolver is the only read path; the prior
# kill-switch has been removed. ``_ResolvedWork`` projects the unified
# WorkRecord view onto the SSE wire-format keys the frontend already
# consumes; the ``queue_id`` field is forced to ``None`` because the
# WorkRecord does not surface the JobItem-only queue affinity.


@dataclass(frozen=True)
class _ResolvedWork:
    """Normalized view over a :class:`WorkRecord` for SSE event payloads.

    Phase 7 (Job as Queue Proxy): the only construction path is
    :meth:`from_work_record`. ``queue_id`` is always ``None`` because
    the unified WorkRecord view-model does not carry the JobItem
    queue affinity (Task rows never had one; JobItem rows lose it
    because WorkRecord is a deliberate denormalisation).

    Fix C — read-model split: the SSE payload now carries the two
    additive split-semantics fields (``job_type`` /
    ``mission_liveness``) so the FE work-view can render mission
    vs mirror rows distinctly. The fields are sourced from the
    resolver's :class:`WorkRecord` so all four read surfaces
    (``work_resolver`` primary + ``jobs_crud`` /
    ``jobs_management`` delegation / ``jobs_streaming`` here)
    agree on the split semantics. See
    ``docs/job-task-system.md §8.2`` for the contract.
    """

    work_id: str
    status: str
    instance_id: str | None
    queue_id: str | None
    result_summary: str | None
    error_message: str | None
    job_type: str | None
    mission_liveness: str | None

    # 7d4a3bd9 Fix 1 (2026-09-26, reviewer-flagged A4.2): the SSE
    # payload now carries the postmortem escalation flag off the
    # joined Instance row (read-side surface; same
    # ``WorkRecord.completion_gate_escalated`` flag the
    # jobs_crud / work_notifier surfaces already read). The completed
    # payload swaps the surfaced ``status`` field to the DISTINCT
    # unverified string ``completed (gate escalated — unverified)``
    # (canonical constant
    # ``daemon.constants.COMPLETION_GATE_ESCALATED_DISPLAY``) when the
    # flag is True and the status is ``completed``, so the SSE
    # completed event agrees with the HTTP router rendering and the
    # unverified shape is loud at the FE SSE consumer. Defensive
    # ``getattr`` on partial rows / test doubles — same fail-soft
    # contract as the other WorkRecord readers.
    completion_gate_escalated: bool | None = None
    # F10 drift-reconciler receipt block (additive). Threaded through
    # BOTH serializers (``to_payload`` AND ``to_completed_payload``)
    # — the TERMINAL ``completed`` event is where a consumer learns
    # the row settled, so dropping the block there would lose the
    # structured discriminator exactly when it matters.
    reconciliation: dict[str, Any] | None = None

    # M1 (mission-class, 2026-09-02) — three additive mission
    # projection fields mirroring ``WorkRecord``. Always-on since WS3
    # (the M1 mission-projection kill-switch was
    # removed): they surface on every SSE payload. See
    # ``daemon.services.mission_resolver`` for the truthmaker (Instance
    # + W4-hazard).
    mission_id: str | None = None
    mission_epoch: int | None = None
    mission_terminal_reason: str | None = None

    # M2 (mission-class, 2026-09-02, ``feature/mission-class``) —
    # anti-trap guardrails (contract draft §3). Mirrors the WorkRecord
    # additions:
    #
    # * ``outcome`` — ALWAYS ``None`` on the SSE payload (transport
    #   surface). The asymmetric outcome token: ``outcome: null`` on
    #   transport = "NOT done" by construction (draft §3.2).
    # * ``mission_ref`` — cross-reference payload tying the work row
    #   to its linked mission (mandatory on terminal payloads per
    #   draft §3.3; surfaced uniformly on every payload for shape
    #   uniformity with the JobResponse surface).
    outcome: str | None = None
    mission_ref: dict[str, Any] | None = None

    @classmethod
    def from_work_record(cls, record: Any) -> "_ResolvedWork":
        """Project a :class:`WorkRecord` (resolver path) onto the SSE view.

        Field renames vs JobItem:

        * ``record.error`` → ``error_message`` (keeps the wire name the
          frontend already expects).
        * ``queue_id`` is ``None`` — the resolver's :class:`WorkRecord`
          does not surface the JobItem ``queue_id`` column because the
          worker-pool ``task`` side has no equivalent concept.
        * ``status`` is already canonicalized by the resolver — Task
          ``running`` → ``processing``, and Instance statuses (e.g.
          ``error`` → ``failed``, ``terminated`` → ``cancelled``) pass
          through the same canonical map. The output lines up with
          :data:`TERMINAL_STATUSES` directly.
        * ``job_type`` / ``mission_liveness`` — Fix C additive fields.
          Pass through verbatim from the WorkRecord so the FE can
          render the mission/mirror split; ``None`` for non-job rows
          (reports) where the concept does not apply.
        """
        return cls(
            work_id=record.work_id,
            status=record.status,
            instance_id=record.instance_id,
            queue_id=None,
            result_summary=record.result_summary,
            error_message=record.error,
            job_type=getattr(record, "job_type", None),
            mission_liveness=getattr(record, "mission_liveness", None),
            # M1 (mission-class, 2026-09-02) — additive mission
            # projection fields (always-on; see the field
            # declarations above and ``mission_resolver.py``).
            # Source verbatim from the WorkRecord so all four Fix-C
            # read surfaces (work_resolver primary + jobs_crud /
            # jobs_streaming here) emit the same mission values for
            # the same row.
            mission_id=getattr(record, "mission_id", None),
            mission_epoch=getattr(record, "mission_epoch", None),
            mission_terminal_reason=getattr(
                record, "mission_terminal_reason", None
            ),
            # M2 — anti-trap guardrails (contract draft §3). Source
            # verbatim from the WorkRecord so all four Fix-C read
            # surfaces stay in lock-step on the new keys. Both fields
            # ride the same resolver-backed path as the M1 trio — no
            # new writers, no new queries.
            outcome=getattr(record, "outcome", None),
            mission_ref=getattr(record, "mission_ref", None),
            # 7d4a3bd9 Fix 1 — postmortem escalation flag off the
            # joined Instance (same additive field as the WorkRecord
            # and the other read surfaces — defensive getattr for
            # partial rows / test doubles).
            completion_gate_escalated=bool(
                getattr(record, "completion_gate_escalated", False)
            ),
            reconciliation=getattr(record, "reconciliation", None),
        )

    def to_payload(self, *, work_id: str) -> dict[str, Any]:
        """Emit the connected/status_update payload keys."""
        payload: dict[str, Any] = {
            "job_id": work_id,
            "status": self.status,
            "instance_id": self.instance_id,
            "queue_id": self.queue_id,
        }
        # Fix C — surface the split-semantics fields on every SSE
        # payload so the FE work-view can distinguish mission vs
        # mirror rows without a second resolver round-trip. Backward
        # compatible: ``None`` for rows where the concept does not
        # apply (Task/report rows) — older FE clients ignore the
        # extra keys.
        payload["job_type"] = self.job_type
        payload["mission_liveness"] = self.mission_liveness
        # M1 (mission-class, 2026-09-02) — additive mission fields.
        # Always-on since WS3: the three keys surface verbatim from
        # the WorkRecord on every payload (the former
        # the M1 mission-projection kill-switch OFF-omission
        # behavior was removed with the kill-switch). Additive vs the
        # pre-M1 Fix-C key set — older FE clients ignore the extra
        # keys.
        payload.update(
            _mission_projection_to_dict(
                mission_id=self.mission_id,
                mission_epoch=self.mission_epoch,
                mission_terminal_reason=self.mission_terminal_reason,
            )
        )
        # M2 (mission-class) — anti-trap guardrails. ``outcome``
        # stays ``None`` on transport (draft §3.2). ``mission_ref``
        # is the cross-reference payload — mandatory on terminal
        # payloads (draft §3.3), surfaced uniformly on every payload
        # for shape uniformity with the JobResponse surface.
        payload["outcome"] = self.outcome
        payload["mission_ref"] = self.mission_ref
        # 7d4a3bd9 Fix 1 — the escalation flag rides the SSE payload
        # uniformly (additive vs the pre-amendment shape; the FE
        # narrowings depend on it). Status swap to the distinct
        # unverified string happens in ``to_completed_payload`` only
        # — the connected / status_update payloads ride the canonical
        # ``status`` field unchanged because the escalation lives in
        # the row's pre-terminal history (the FE sees the canonical
        # status mid-flight and the swap on the terminal completed
        # event).
        payload["completion_gate_escalated"] = (
            self.completion_gate_escalated
        )
        payload["reconciliation"] = self.reconciliation
        return payload

    def to_completed_payload(self, *, work_id: str) -> dict[str, Any]:
        """Emit the completed payload keys (includes terminal-state fields)."""
        # 7d4a3bd9 Fix 1 — the completed event swaps the surfaced
        # ``status`` field to the DISTINCT unverified string when the
        # row carries ``completion_gate_escalated=True`` and the
        # canonical status is ``completed``. The swap uses the same
        # canonical constant the HTTP router (jobs_crud /
        # work_notifier / missions) renders — single source
        # ``daemon.constants.COMPLETION_GATE_ESCALATED_DISPLAY``.
        # ``status`` is otherwise passed through verbatim so the
        # completed payload stays backward-compatible (the FE narrowings
        # add the new union member on the consumer side).
        surfaced_status = self.status
        if (
            self.completion_gate_escalated
            and surfaced_status == "completed"
        ):
            from daemon.constants import COMPLETION_GATE_ESCALATED_DISPLAY

            surfaced_status = COMPLETION_GATE_ESCALATED_DISPLAY

        payload: dict[str, Any] = {
            "job_id": work_id,
            "status": surfaced_status,
            "result_summary": self.result_summary,
            "error_message": self.error_message,
            "queue_id": self.queue_id,
        }
        # Fix C — same as ``to_payload``; the completed event also
        # needs the split-semantics fields so the FE can mark a
        # completed mirror with a still-running mission correctly.
        payload["job_type"] = self.job_type
        payload["mission_liveness"] = self.mission_liveness
        # M1 — same additive mission fields as ``to_payload``,
        # unconditionally included (always-on since WS3). The
        # completed event is the most likely place the FE renders a
        # mission terminal marker, so keeping the keys present keeps
        # the renderer-side branch simple.
        payload.update(
            _mission_projection_to_dict(
                mission_id=self.mission_id,
                mission_epoch=self.mission_epoch,
                mission_terminal_reason=self.mission_terminal_reason,
            )
        )
        # M2 — anti-trap guardrails (same as ``to_payload``).
        # ``outcome`` stays ``None`` on the completed-event transport
        # payload — the FE renderer must use the mission tool for the
        # outcome answer.
        payload["outcome"] = self.outcome
        payload["mission_ref"] = self.mission_ref
        # 7d4a3bd9 Fix 1 — same additive flag as the
        # connected/status_update payload; the FE consumes it
        # alongside the surfaced string.
        payload["completion_gate_escalated"] = (
            self.completion_gate_escalated
        )
        # F10 — the reconciliation block MUST ride the TERMINAL
        # completed event too. ``to_payload`` (the connected /
        # status_update serializer) carries it, but the completed
        # serializer builds a FRESH dict — without this the block is
        # DROPPED on the terminal event, i.e. exactly when a consumer
        # needs the structured discriminator. Additive on BOTH
        # serializers (house convention — cf. the Fix-C surface pin).
        payload["reconciliation"] = self.reconciliation
        return payload


def _use_resolver(request: Request) -> bool:  # noqa: ARG001 — kept for legacy test compatibility
    """Deprecated stub — Phase 7: kill-switch removed.

    Always returns ``True``. The resolver is the only read path; the
    parameter is retained only because legacy tests in
    ``tests/unit/routers/test_jobs_streaming_resolver.py`` still pass
    it to the SSE endpoint handlers.
    """
    return True


async def _resolve(service: JobQueueService, work_id: str, use_resolver: bool):  # noqa: ARG001 — see _use_resolver
    """Return a :class:`_ResolvedWork` view or ``None`` for an unknown id.

    Phase 7 (Job as Queue Proxy): the only path is the resolver.
    The ``use_resolver`` parameter is retained for backward
    compatibility with existing tests but has no effect — both
    branches collapse to the same resolver-backed result.

    Returns ``None`` when the resolver cannot resolve the work id
    (either ``get_work`` returned ``None`` or the underlying
    ``WorkResolverService`` is not wired) — the route handler maps
    that to HTTP 404.
    """
    record = await service.get_work(work_id)
    if record is None:
        return None
    return _ResolvedWork.from_work_record(record)


# ==================== Streaming Endpoints ====================


@router.get(
    "/{job_id}/events",
    dependencies=[scope_required("jobs:read")],
    responses={
        200: {"description": "SSE stream for job events"},
        404: {"model": JobNotFoundResponse, "description": "Job not found"},
    },
)
async def stream_job_events(
    job_id: str,
    request: Request,
    service: JobQueueService = Depends(get_job_queue_service),
):
    """SSE stream for real-time job updates.

    Streams events including:
    - connected: Initial connection event
    - status_update: Job status changes
    - completed: Job reached terminal state (completed, failed, or cancelled)
    - keepalive: Periodic keepalive to prevent timeout

    The stream automatically closes when the job reaches a terminal state.

    Phase 1 (Job as Queue Proxy): every read in this endpoint
    resolves through the ``WorkResolverService`` (via
    ``JobQueueService.get_work``). Execution state — including
    ``status`` — is sourced from the joined Instance rather than
    the JobItem mirror. Phase 4 froze the ``status`` column at the
    INSERT default; ``admission_state`` is the sole authority and
    is read only by internal state-machine code. The
    wire format is unchanged: ``_ResolvedWork.from_work_record``
    projects the WorkRecord onto the same JSON keys the frontend
    already consumes.
    """
    # Phase 7: resolver is unconditional. The ``_use_resolver`` call
    # and the ``use_resolver`` argument to ``_resolve`` are no-ops
    # retained for legacy test compatibility.
    use_resolver = _use_resolver(request)

    # Check work exists first. Phase 7: every branch goes through the
    # resolver — see ``_resolve``.
    initial = await _resolve(service, job_id, use_resolver)
    if initial is None:
        raise HTTPException(
            status_code=404,
            detail=JobNotFoundResponse(
                error="Job not found",
                job_id=job_id
            ).model_dump()
        )

    async def event_generator() -> AsyncGenerator[dict, None]:
        """Generate SSE events for job updates."""
        last_status = initial.status
        
        try:
            # Send initial connection event with current job state
            yield {
                "event": "connected",
                "data": json.dumps(initial.to_payload(work_id=job_id))
            }
            logger.info(
                f"SSE connected to work {job_id}, initial status: {initial.status}"
            )

            # If already in terminal state, send completed and exit
            if initial.status in TERMINAL_STATUSES:
                yield {
                    "event": "completed",
                    "data": json.dumps(initial.to_completed_payload(work_id=job_id))
                }
                logger.info(f"Work {job_id} already in terminal state: {initial.status}")
                return

            # Stream events until job reaches terminal state
            while True:
                # Check for client disconnect
                if await request.is_disconnected():
                    logger.info(f"Client disconnected from work {job_id} SSE stream")
                    break

                # Poll for work updates (same resolver-gated path as the initial lookup)
                current = await _resolve(service, job_id, use_resolver)
                
                if current is None:
                    # Work was deleted
                    yield {
                        "event": "error",
                        "data": json.dumps({"error": "Job not found"})
                    }
                    break

                # Check for status change
                if current.status != last_status:
                    previous_status = last_status
                    last_status = current.status

                    # Send status update event — spread the connected payload
                    # then attach the previous_status field the frontend expects.
                    payload = current.to_payload(work_id=job_id)
                    payload["previous_status"] = previous_status
                    yield {
                        "event": "status_update",
                        "data": json.dumps(payload)
                    }
                    logger.debug(f"Work {job_id} status changed to: {current.status}")

                    # Check if work reached terminal state
                    if current.status in TERMINAL_STATUSES:
                        # v0.13.9 fix (fix/job-completed-result-arm,
                        # 2026-09-22): the resolver's snapshot can briefly
                        # see JobItem=done while Task.result is still
                        # empty (a race between ``_finalize_job_db_sync``
                        # committing JobItem=done and ``complete_task``
                        # committing Task.result — both transactions
                        # touch the same work unit concurrently). The
                        # producer is guaranteed to commit before the
                        # pipeline returns (Item 1 awaits the
                        # ``complete_task`` future), but the SSE
                        # consumer's poll can land in the brief window
                        # where the snapshot is inconsistent. Retry a
                        # few times with brief backoff to drain the
                        # race window before emitting the completed
                        # event — bounded so a permanent seam failure
                        # (LLM fetch returning None, true producer
                        # failure) does NOT block the SSE stream
                        # forever. Bounded retry count + short sleeps
                        # (10 × 50ms = 500ms ceiling) covers the
                        # typical race window without masking real
                        # production failures.
                        for _retry in range(10):
                            if current.result_summary is not None:
                                break
                            await asyncio.sleep(0.05)
                            current = await _resolve(
                                service, job_id, use_resolver
                            )
                            if current is None:
                                break
                        # v0.13.9 follow-up (fix/job-completed-result-arm,
                        # 2026-09-22, review MINOR): if the retry loop
                        # exited because _resolve returned None
                        # (job row deleted during the 500ms window),
                        # fall-through to the completed yield would
                        # AttributeError on `current` and uncleanly
                        # kill the SSE connection. Mirror the
                        # pre-existing None guard (lines ~330-336).
                        if current is None:
                            yield {
                                "event": "error",
                                "data": json.dumps({"error": "Job not found"})
                            }
                            break
                        yield {
                            "event": "completed",
                            "data": json.dumps(current.to_completed_payload(work_id=job_id))
                        }
                        logger.info(f"Work {job_id} completed with status: {current.status}")
                        break

                # Wait before next poll (2 seconds)
                await asyncio.sleep(2)

        except asyncio.CancelledError:
            logger.info(f"SSE stream cancelled for work {job_id}")
            raise
        except Exception as e:
            logger.exception(f"Error in job SSE stream for {job_id}: {e}")
            yield {
                "event": "error",
                "data": json.dumps({"error": "Stream error", "details": "An internal error occurred in the stream"})
            }

    # Return EventSourceResponse with custom keepalive
    return EventSourceResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
        ping=5,  # Send keepalive every 5 seconds
    )


__all__ = ["router"]