"""Instance message API endpoints.

**Why this file is large (~1,152 lines).** The 1,000–3,000-line band
requires a why-large note: this router aggregates the message and
SSE lane surfaces — the stream endpoints and their shared
resolve/auth helpers live together by design.
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

from fastapi import APIRouter, HTTPException, Request, Response
from langchain_core.messages import HumanMessage

from daemon.auth.decorators import scope_required
from daemon.constants import (
    INJECTION_ELIGIBLE_STATUSES,
    SSE_PING_INTERVAL,
    SSE_QUEUE_MAXSIZE,
    SSE_TIMEOUT_S,
)
from daemon.models import ErrorCodes, ErrorResponse, MessageCreate, MessageResponse
from daemon.repositories.instance.models import InstanceStatus
from daemon.services.live_event_hub import LiveEventHub
from daemon.services.mission_record_service import (
    attach_founding_message_fail_open,
    resolve_or_mint_fail_open,
)
from daemon.services.tmp_image_message_hook import pre_dispatch_image_hook
from daemon.services.work_status import canonicalize_status
from daemon.utils import serialize_message
from sse_starlette.sse import EventSourceResponse


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/instances", tags=["instances-messages"])


# D13 status canonicalization (Critical Fix 3, 2026-06-27).
# The ``/messages/{message_id}`` endpoint translates the post-D13
# ``Task`` status (``running``) back to the pre-D13 ``JobItem`` status
# (``processing``) the API contract promised — frontend clients compare
# ``status === 'processing'`` directly. The translation is delegated to
# the single shared vocabulary in ``daemon.services.work_status`` so
# this router does not carry its own status map.

# Statuses that route through the RAM injection slot — Phase 1
# (agent-instance-tools): the eligibility set was hoisted to
# ``daemon.constants.INJECTION_ELIGIBLE_STATUSES`` to eliminate the
# previous fork (this router had a local frozenset; ``job_inject`` had
# an inline tuple). Both consumers now import from the same place —
# no third fork possible. See ``daemon/constants.py`` for the full
# rationale and the LOCKED-choice rationale.
#
# Semantics reminder:
# RUNNING — the agent is in an active LLM turn; set injection so the
# agent_node picks it up on its next pull-and-clear step.
# WAITING_CHILDREN — parent is parked waiting for child completion
# reports; the slot survives until the next agent turn resumes.




def _legacy_result_summary(result_text: str | None) -> str | None:
    """Render the LEGACY ``/messages/{id}/status`` ``result_summary``.

    This route predates the canonical ``_parse_task_result_summary``
    helper and re-serialises the WHOLE ``Task.result`` envelope (a
    documented divergence). F10 (W-4): the reconciler's NEW reserved
    block must not leak here — the canonical path returns the EMPTY
    summary for a reconciler-settled task, and this route would have
    rendered the whole block.

    The filter is MINIMAL: drop ONLY the reserved key from a dict
    payload. A NORMAL task's legacy semantics are unchanged (the whole
    envelope still renders — BASE behaviour), and a reconciler task
    renders exactly what it rendered at BASE (the pre-reserved-key
    top-level markers).

    Args:
        result_text: The raw ``Task.result`` column value.

    Returns:
        The rendered summary string, or ``None`` when there is no
        result at all.
    """
    if not result_text:
        return None
    try:
        import json as _json
        from daemon.constants import RECONCILIATION_RESERVED_KEY
        parsed = _json.loads(result_text)
        if isinstance(parsed, dict):
            parsed = {
                k: v for k, v in parsed.items()
                if k != RECONCILIATION_RESERVED_KEY
            }
        # result_summary expects a string; serialize the parsed payload
        # so the frontend gets a readable value regardless of the
        # original shape.
        return parsed if isinstance(parsed, str) else _json.dumps(parsed)
    except Exception:
        return result_text

def _get_manager(request: Request) -> Any:
    """Get the InstanceManager from app state."""
    return request.app.state.manager


def _get_live_hub(request: Request) -> LiveEventHub | None:
    """Get the LiveEventHub from app state, or None if not initialized.

    Phase 2 / W5: injection events reuse ``LiveEventHub.stream_message``
    with custom ``event_type`` — no new method on the hub. ``None`` is
    returned for safety when the app is constructed without a hub (tests,
    half-initialized bootstrap); callers skip the SSE emit in that case
    so the injection path still succeeds.
    """
    return getattr(request.app.state, "live_hub", None)


def _build_injection_payload(
    instance_id: str,
    event_type: str,
    content: str | None,
    timestamp: str | None,
    pending_count: int | None = None,
) -> dict[str, Any]:
    """Build the SSE payload for an injection event.

    The shape mirrors the Phase 3 contract documented in
    ``.agents/shared/planning/user-msg-injection/phase3-plan.md``::

        {
            "instance_id": str,
            "event_type": str,
            "content": str | None,
            "timestamp": str | None,
            "pending_count": int | None,  # only set on injection_pending
        }

    ``stream_message`` wraps this dict under ``event["message"]`` when
    it serializes the SSE frame, so Phase 3 frontend reads the same
    shape via ``event.message.{instance_id,event_type,content,timestamp,pending_count}``.

    ``pending_count`` is included on ``injection_pending`` events so the
    frontend can show a "N messages queued" indicator without an extra
    round-trip. It is omitted (or ``None``) on lifecycle events that
    don't carry queue depth.
    """
    payload: dict[str, Any] = {
        "instance_id": instance_id,
        "event_type": event_type,
        "content": content,
        "timestamp": timestamp,
    }
    if pending_count is not None:
        payload["pending_count"] = pending_count
    return payload


async def _emit_injection_sse(
    live_hub: LiveEventHub | None,
    instance_id: str,
    event_type: str,
    content: str | None,
    timestamp: str | None,
    pending_count: int | None = None,
    echo_id: str | None = None,
) -> None:
    """Fire-and-forget SSE emit for an injection lifecycle event.

    W5 contract: reuses ``stream_message`` with a custom ``event_type``.
    No new method is added to ``LiveEventHub``. If no SSE connection is
    registered for this instance, ``stream_message`` silently drops the
    event — callers do not need to gate on connection counts.

    ``echo_id`` (message-display-latency Phase 1) is an optional
    correlation field added to the payload when provided (additive;
    leader decision: include). When ``None`` the payload is
    byte-identical to the pre-feature shape.

    Failure mode: SSE errors are logged at WARNING and swallowed because
    the API contract has already been honored (injection is stored, or
    the slot is cleared). The LLM turn must not be blocked by SSE.
    """
    if live_hub is None:
        return
    payload = _build_injection_payload(
        instance_id, event_type, content, timestamp, pending_count
    )
    if echo_id is not None:
        payload["echo_id"] = echo_id
    try:
        await live_hub.stream_message(
            instance_id,
            message=payload,
            event_type=event_type,
        )
    except Exception as e:  # pragma: no cover - defensive
        logger.warning(
            f"[Injection] SSE emit failed for {event_type} on "
            f"{instance_id[:8]}...: {type(e).__name__}: {e}"
        )


# 1. POST /instances/{instance_id}/messages - Send message
@router.post("/{instance_id}/messages", dependencies=[scope_required("messages:write")])
async def send_message(
    instance_id: str,
    message: MessageCreate,
    request: Request,
    response: Response,
) -> dict:
    """Send a message to an instance (async via queue).

    Routing table (wc-wake-report-integrity, T2 + T4 + B1 RESOLVED 2026-09-11):
        * RUNNING → set RAM injection slot, emit ``injection_pending``
          SSE, return **202 Accepted**.
        * WAITING_CHILDREN → durable wake turn via
          ``enqueue_message_job(source="api", images, queue_id)`` — a
          durable ``MessageQueue`` + ``Task`` row, WC→RUNNING flip, real
          wake, first-class turn. Return **200 OK** with
          ``MessageResponse{message_id, job_id, queued}`` (D4). The
          legacy ``ENSEMBLE_WC_WAKE_ENQUEUE`` flag-OFF RAM-FIFO injection
          path was REMOVED entirely (B1 fix) — WC targets ALWAYS route
          through durable enqueue. ``images`` carry end-to-end.
        * PAUSED → existing auto-resume behavior (**NO CHANGE — C4**):
          cascade-resume + resume_processing_job, return 200.
        * IDLE / terminal → existing enqueue_message path (**NO CHANGE**):
          return 200.

    Empty / whitespace-only content is rejected with 400 (S4) before
    any routing decision is made.

    Note: ``injection_pending`` SSE + ``GET /{id}/injection`` fallback
    do NOT fire for WC — WC produces a real durable ``message_id`` at
    POST and the normal turn-start ``user_message`` pre-emit covers the
    FE-side indicator.
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Check instance exists and get its status FIRST (before any enqueue)
    try:
        from daemon.services.db_offload import offload as _offload
        instance_info = await _offload(manager.get_instance_info, instance_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_NOT_FOUND,
                message=f"Instance not found: {instance_id}",
            ).model_dump(),
        )

    # S4: Empty content validation. Applies to ALL paths (injection,
    # PAUSED auto-resume, IDLE/terminal enqueue) so a frontend typo
    # never produces a wasted turn. Positioned BEFORE the PAUSED branch
    # so the behavior is uniform; the PAUSED branch's auto-resume logic
    # is otherwise unchanged.
    if not message.content or not message.content.strip():
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message="Message content cannot be empty",
            ).model_dump(),
        )

    # ─────────────────────────────────────────────────────────────────────
    # Phase 2 / clipboard-image-chat — fail-fast + conversion seam
    # ─────────────────────────────────────────────────────────────────────
    # Architect amendment #7 — fail-fast at TOP of the conversion hook:
    # when ``image_refs`` is non-empty AND the daemon-global vision model
    # is unconfigured, refuse the request loudly. The error shape
    # matches the existing vision gate just below (ErrorResponse →
    # HTTPException 400) so FE error handling is uniform.
    #
    # Sits BEFORE the legacy vision gate (:222-231) and BEFORE the
    # slash-command intercept (:233+). On the ref-send path the legacy
    # vision gate naturally skips because the hook clears
    # ``message.images`` to ``None`` (see comment below the gate).
    #
    # Sync-in-POST (architect §4 ratification; no env knob per amendment
    # #12). The seam is hard-coded to call
    # ``await pre_dispatch_image_hook(...)``; to flip the default to
    # pre-dispatch pipeline, change the call site + tests — no env
    # resolver.
    if message.image_refs:
        if not manager.config.llm.model_vision:
            raise HTTPException(
                status_code=400,
                detail=ErrorResponse(
                    code=ErrorCodes.INVALID_REQUEST,
                    message=(
                        "image_refs provided but model_vision is not configured. "
                        "Set OPENAI_MODEL_VISION environment variable or model_vision in "
                        "config.yaml."
                    ),
                ).model_dump(),
            )
        # Read the in-process TmpImageStore published at lifespan boot
        # (see ``daemon/api.py:265-269``). If the app wasn't constructed
        # with one (rare; only in tests that wire a half-built manager),
        # the seam is unavailable and we 503 loudly rather than silently
        # dropping the refs.
        tmp_image_store = getattr(request.app.state, "tmp_image_store", None)
        if tmp_image_store is None:
            raise HTTPException(
                status_code=503,
                detail=ErrorResponse(
                    code=ErrorCodes.INTERNAL_ERROR,
                    message="tmp-image store is unavailable; cannot convert image_refs",
                ).model_dump(),
            )
        message = await pre_dispatch_image_hook(
            request=message,
            manager=manager,
            tmp_image_store=tmp_image_store,
            http_request=request,
        )

    # Validate images
    if message.images and not manager.config.llm.model_vision:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message="Images provided but model_vision is not configured. "
                        "Set OPENAI_MODEL_VISION environment variable or model_vision in config.yaml.",
            ).model_dump(),
        )
    # Phase 2 / clipboard-image-chat: when the request arrived with
    # ``image_refs`` (ref-send path), the conversion hook above cleared
    # ``message.images`` to ``None`` so the legacy vision gate
    # naturally skips on this branch. The two channels are XOR-validated
    # at the model layer so exactly one of ``images``/``image_refs`` is
    # non-empty at this point — ref-sends always carry refs via
    # ``image_refs`` and cleared ``images``; legacy data-URI sends carry
    # ``images`` only.


    # ── Slash-command intercept (Phase 1 / WS-1) ──────────────────────────
    # Sits AFTER images validation (~:240) and BEFORE status capture (~:243).
    # Architect §1 / plan 1.3 — 4-6 line seam:
    #   parse → if command: dispatcher → ack (200) or unknown (400) ;
    #   if `//` escape: rewrite content and fall through byte-identical ;
    #   if not a command: fall through byte-identical.
    # All status-branch bodies (:252 PAUSED, :402 RUNNING/WC, :503 IDLE/terminal)
    # are untouched for non-command traffic. Rate-limit + pending-injections
    # + unknown-command + terminal-instance (defect #2, 2026-08-31 —
    # the instance-status gate is cheap and synchronous, so a terminal
    # instance is rejected IN the ack envelope instead of acking
    # accepted and leaving the client's waiting card stranded until a
    # much-later GET reconcile — live gate: terminal event stamped
    # ~3ms post-ack, unseen by the client, card stuck waiting) cases
    # are handled BEFORE any ExecutionGate acquisition. The status
    # read at :207 doubles as the gate's input — no extra DB hit.
    #
    # NOTE (Phase 2 / round-2 review MINOR #4): ``image_refs`` + a
    # leading ``/`` slash-command in the same request is NOT
    # supported. The conversion hook above (:269) prepends a
    # ``[Image N: <desc>]\n...`` prefix to ``content`` BEFORE this
    # intercept runs, so the first whitespace-separated token the
    # command dispatcher sees is ``[Image`` (or ``[`` if the
    # conversion failed) — NEVER the user's slash. The user's slash
    # appears AFTER the prefix and never triggers the command path;
    # this is by design (the human-readable image descriptions are
    # part of the agent turn; a slash-command in the user bubble
    # would race the dispatch decision). Callers that need both
    # features must split into two separate POSTs.
    command_outcome = await manager.command_dispatcher.dispatch(
        instance_id=instance_id,
        text=message.content,
        pending_injections=manager.get_injection_count(instance_id),
        instance_status=instance_info.get("status"),
    )
    if command_outcome.kind == "ack":
        return command_outcome.ack
    if command_outcome.kind == "unknown_command":
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.UNKNOWN_COMMAND,
                message=f"Unknown command: {message.content.split(maxsplit=1)[0]}",
                details={"available": command_outcome.available or []},
            ).model_dump(),
        )
    # kind == "passthrough" — fall through. The //-escape case
    # rewrites the message content to ``sanitized_text`` (one fewer
    # leading slash) so the LLM sees the literal path.
    if command_outcome.sanitized_text is not None:
        message = message.model_copy(update={"content": command_outcome.sanitized_text})

    # Capture status once — used in the routing decision below.
    current_status = instance_info.get("status")

    # ── B10 (chat-bound instance lifecycle) — the supersession fence ────
    # Refuse a superseded target with the house's terminal-410 shape BEFORE
    # the PAUSED auto-resume, the live-injection branch and the enqueue
    # branch. A superseded row can be RUNNING in the crash window, so the
    # status-based routing below cannot be trusted to exclude it. One
    # instance_ops_audit refusal row (HTTP surface).
    from daemon.services.supersession import (
        SupersededTargetRefused,
        arefuse_if_superseded,
    )

    try:
        await arefuse_if_superseded(
            instance_id=instance_id,
            site="post_message",
            surface="B10",
            engine=getattr(manager, "engine", None),
            source="api",
            label="POST_MESSAGE",
            settings_service=getattr(manager, "_settings_service", None),
            audit=True,
            audit_action="post_message_refusal",
        )
    except SupersededTargetRefused as exc:
        raise HTTPException(
            status_code=410,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_TERMINATED,
                message=str(exc),
                details={"instance_id": instance_id, "reason": exc.token},
            ).model_dump(),
        ) from exc

    # --- PAUSED INSTANCE: Skip enqueue, go straight to resume ---
    # C4: This branch is intentionally UNCHANGED. The existing auto-resume
    # flow (``resume_instance_cascade`` + ``resume_processing_job``) is a
    # load-bearing code path that supports vision image propagation and
    # must not return 409. PAUSED continues to return 200 with the same
    # payload shape so the frontend's existing pause→resume UX is
    # unaffected by the injection work in Phase 2.
    if current_status == InstanceStatus.PAUSED.value:
        logger.info(f"Instance {instance_id[:8]}... is PAUSED, auto-resuming with user message")
        
        # Cascade resume (same pattern as resume endpoint)
        try:
            resume_result = await manager.resume_instance_cascade(instance_id)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=ErrorResponse(
                    code=ErrorCodes.INTERNAL_ERROR,
                    message=f"Failed to resume instance: {e}",
                ).model_dump(),
            )
        
        target_id = resume_result.get("target_id", instance_id)
        
        # Resume processing jobs for all resumed instances
        resume_results = {}
        # Track the fallback-enqueued message id so the response can return
        # a real ``message_id`` when ``resume_processing_job`` returns None
        # for the target instance. Without this, the user's message would
        # be silently dropped (the bug being fixed here).
        fallback_message_id: str | None = None
        for resumed_id in resume_result["resumed_ids"]:
            is_target = resumed_id == target_id
            try:
                job_result = await manager.resume_processing_job(
                    resumed_id,
                    message=message.content if is_target else "resume",
                    silent=not is_target,
                    images=message.images if is_target else None,  # Pass images for target only
                    # Phase 2 / clipboard-image-chat: forward image_refs
                    # alongside images (XOR at model layer guarantees at
                    # most one non-empty). The target instance keeps refs;
                    # non-target cascade children receive none.
                    image_refs=message.image_refs if is_target else None,
                )
            except Exception as e:
                logger.warning(f"Failed to resume processing for {resumed_id[:8]}...: {e}")
                job_result = {"status": "error", "error": str(e)}
            if job_result is None:
                if is_target:
                    # Bug fix (PAUSED auto-resume message loss): when the
                    # instance was paused BEFORE its initial Task was claimed
                    # (task stayed PENDING, never reached RUNNING), the pause
                    # cascade never wrote a ``resume_target_turn_id`` handle
                    # and the task is not in the PAUSED/RUNNING filter set.
                    # ``resume_processing_job`` therefore routes to
                    # ``invalid_or_missing_handle`` and returns ``None`` —
                    # but the cascade already flipped the instance to
                    # RUNNING, so the WorkerPool is ready to claim a fresh
                    # Task. Fall through to ``enqueue_message`` to deliver
                    # the user's message via the normal message queue. The
                    # §9.4 answer-gate fallback (which used to live inside
                    # ``resume_processing_job``) is intentionally NOT used
                    # here — the bug is at the router seam, not inside the
                    # selector. For non-target resumed instances, ``None``
                    # remains the correct outcome (silent cascade children).
                    logger.info(
                        f"resume_processing_job returned None for target "
                        f"instance {resumed_id[:8]}... — falling through "
                        f"to enqueue_message to deliver user message"
                    )
                    try:
                        fallback_result = await manager.enqueue_message(
                            instance_id=resumed_id,
                            message=message.content,
                            source="api_resume_fallback",
                            images=message.images,
                            # Phase 2 / clipboard-image-chat: forward
                            # image_refs alongside images (XOR at model
                            # layer guarantees at most one non-empty).
                            image_refs=message.image_refs,
                        )
                        fallback_message_id = fallback_result.message_id
                        job_result = {
                            "status": "queued",
                            "message_id": fallback_result.message_id,
                            "job_id": fallback_result.job_id,
                            "instance_id": resumed_id,
                            "route": "api_resume_fallback",
                        }
                    except Exception as enqueue_err:
                        logger.error(
                            f"Fallback enqueue_message failed for "
                            f"{resumed_id[:8]}...: {enqueue_err}"
                        )
                        job_result = {
                            "status": "error",
                            "error": f"resume returned None and fallback "
                                     f"enqueue failed: {enqueue_err}",
                            "route": "api_resume_fallback_failed",
                        }
                else:
                    logger.debug(
                        f"No active PROCESSING job for non-target resumed "
                        f"instance {resumed_id[:8]}... (silent cascade child) — "
                        f"no fallback enqueue"
                    )
            resume_results[resumed_id] = (
                job_result if job_result is not None
                else {"status": "no_active_job"}
            )

        # When the fallback path delivered the message, surface its real
        # ``message_id`` in the response. Otherwise the frontend sees
        # ``message_id=None`` which signals a synthesized reply — not
        # true here, the message was actually enqueued.
        response_message_id = fallback_message_id if fallback_message_id else None

        return {
            "message_id": response_message_id,
            "role": "user",
            "content": message.content,
            "thinking": None,
            "thinking_extracted": None,
            "tool_calls": None,
            "images": None,
            # message-display-latency fix: ADDITIVE ``created_at`` so the
            # PAUSED auto-resume 200 body matches the 202 body's contract
            # shape. Without this the FE provisional ``created_at`` falls
            # back to ``Date.now()`` and can mis-sort against in-flight
            # assistant messages. ``datetime.now(timezone.utc)`` mirrors the
            # legacy enqueue path's ``created_at`` (same source-of-truth
            # for the non-injection routes).
            "created_at": datetime.now(timezone.utc).isoformat(),
            "auto_resumed": True,
            "resume_info": {
                "resumed": True,
                "resumed_ids": resume_result["resumed_ids"],
                "skipped_ids": resume_result["skipped_ids"],
                "target_id": target_id,
                "resume_results": resume_results,
            },
        }

    # --- INJECTION PATH (Phase 3 / Tasks 3, 5): RUNNING ---
    # The agent is in an active turn (RUNNING). The injection queue is
    # RAM-only (Phase 1 W1) — the agent_node pulls + clears the queue
    # on its next invocation and threads each resulting HumanMessage
    # into the LLM call.
    #
    # Phase 3 append-list semantics (Task 5): ``set_injection`` appends
    # to the queue. The single-message ``injection_cleared`` event is
    # GONE — no replacement ever happens. The new lifecycle is
    # ``injection_pending`` (one per message) → ``injection_consumed``
    # (one, for all messages) when the agent picks up the queue.
    #
    # wc-wake-report-integrity (T2): ``INJECTION_ELIGIBLE_STATUSES`` is
    # ``frozenset({"running"})``. WC targets fall through to the enqueue
    # branch below — a durable ``enqueue_message`` wake turn (B1 fix,
    # 2026-09-11: the legacy ``ENSEMBLE_WC_WAKE_ENQUEUE`` flag-OFF
    # RAM-FIFO injection route was removed entirely; WC now ALWAYS
    # routes through durable enqueue). Returns 200 ``MessageResponse``
    # (not 202).
    #
    # DEFECT A (dispatch-lane stranding fix, 2026-09-14): ``running``
    # status alone is NOT sufficient for the RAM-FIFO injection lane —
    # a live graph consumer must exist to drain ``_pending_injections``
    # on its next agent_node pass. A spawn-created child that was
    # cascade-paused and cascade-resumed WITHOUT ever being dispatched
    # reads ``running`` while having NO graph; injecting into it would
    # silently strand the message in memory (incident 2026-09-14).
    # ``manager.has_live_graph_task`` is the verifier; a graphless
    # target falls through to the durable enqueue path below
    # (``enqueue_message_job`` — same-second task + JobItem
    # materialization), and the user gets the 200 enqueued response
    # instead of a 202 that nothing would ever honor.
    if current_status in INJECTION_ELIGIBLE_STATUSES and (
        manager.has_live_graph_task(instance_id)
    ):
        live_hub = _get_live_hub(request)

        # message-display-latency Phase 1: mint the stable server-side
        # echo id HERE (router = POST time) and thread it through the
        # RAM FIFO entry. The same id then appears on (a) the POST-time
        # ``user_message`` echo below, (b) the drain-time re-emit
        # (``daemon/graph.py`` — emit-twice-same-id-same-stamp), and
        # (c) the checkpointed ``HumanMessage.id`` so GET /messages
        # returns the same stable id.
        echo_id = str(uuid.uuid4())

        # W5: stream_message with custom event_type — no new method
        # added to LiveEventHub.
        #
        # Phase 2 / clipboard-image-chat (round-2 amendment #31, h4-S1):
        # thread ``image_refs`` into the RAM-FIFO entry so the
        # drain site (``daemon/graph.py:6647-6673``) can stamp them
        # onto ``HumanMessage.additional_kwargs["image_refs"]`` for
        # checkpoint persistence, and the POST-time echo
        # ``_emit_user_message_echo`` can carry refs in
        # ``additional_kwargs`` too. None when the legacy data-URI
        # path is used (refs are NOT a feature of the data-URI
        # channel).
        #
        # OPEN DEFECT (W-a, council NEEDS-FIXES, 2026-09-19): the
        # pre-existing legacy data-URI ``images`` drop on the FIFO
        # echo path is NOT closed by this round. The drain site
        # threads ``image_refs`` (refs reach the wire echo) but the
        # legacy data-URI ``images`` list is dropped at the FIFO
        # construction — the drain does NOT add a parallel
        # ``additional_kwargs["images"]`` stamp for data-URIs. Real
        # closure requires threading the ``images`` list through the
        # echo ``additional_kwargs`` the same way ``image_refs`` is
        # threaded; tracked as a follow-up. The test
        # ``test_legacy_data_uri_202_images_drop_still_open`` pins
        # the still-open status.
        entry = manager.set_injection(
            instance_id,
            message.content,
            echo_id=echo_id,
            image_refs=message.image_refs,
        )
        pending_count = manager.get_injection_count(instance_id)

        await _emit_injection_sse(
            live_hub,
            instance_id,
            event_type="injection_pending",
            content=entry.get("content"),
            timestamp=entry.get("timestamp"),
            pending_count=pending_count,
            echo_id=entry.get("echo_id"),
        )

        # message-display-latency Phase 1: emit ``user_message``
        # IMMEDIATELY at POST time so the FE renders the user bubble
        # without waiting for the in-flight turn to end. Same
        # serialization shape as the drain-time re-emit
        # (``serialize_message`` output + ``instance_id``), with
        # ``created_at`` pinned to the entry's POST timestamp so the
        # FE's ``created_at``-sorted list keeps the bubble in send
        # position. Emit-twice-same-id-same-stamp: the drain re-emit
        # reuses this exact id + timestamp and the FE collapses the
        # duplicate by ``message_id``. W5 framing: existing
        # ``stream_message`` — no new hub method. Best-effort: an SSE
        # outage must not fail the POST (the injection is already
        # queued).
        if live_hub is not None:
            try:
                # Phase 2 / clipboard-image-chat (round-2 amendment
                # #31.b, POST-time echo stamp): when the FIFO entry
                # carries refs, stamp them onto the POST-time echo
                # HumanMessage via additional_kwargs so ``serialize_message``
                # UNION-extracts them into the wire ``images`` field (Task
                # 14 / amendment #29). Same conditional-add pattern as
                # source / echo_id — byte-identical entry when the entry
                # has no refs.
                echo_kwargs: dict | None = None
                post_echo_entry_refs = entry.get("image_refs")
                if post_echo_entry_refs:
                    echo_kwargs = {"image_refs": list(post_echo_entry_refs)}
                post_echo_msg = HumanMessage(
                    content=entry.get("content", ""),
                    id=entry.get("echo_id"),
                    # ``echo_kwargs or {}``: HumanMessage rejects None
                    # for additional_kwargs (pydantic v2 ValidationError);
                    # ``serialize_message`` over default ``{}`` matches the
                    # pre-14e4f486 wire shape byte-identically for the
                    # no-refs case. Mirror sites
                    # (``daemon/services/instance_messaging.py:557-578``,
                    # ``daemon/graph.py:6987-6990``) are unaffected.
                    additional_kwargs=echo_kwargs or {},
                )
                post_serialized = serialize_message(post_echo_msg)
                post_serialized["instance_id"] = instance_id
                # created_at = the entry's POST timestamp (NOT the
                # serialization-time now) — same stamp the drain
                # re-emit will carry. ``timestamp`` is stamped
                # unconditionally by the single producer
                # ``Manager.set_injection``
                # (``daemon/manager.py:2444-2447``), so the prior
                # ``entry_ts is not None`` guard was provably dead.
                post_serialized["created_at"] = entry.get("timestamp")
                await live_hub.stream_message(
                    instance_id=instance_id,
                    message=post_serialized,
                    event_type="user_message",
                    checkpoint_id="user",
                )
            except Exception as e:  # pragma: no cover - defensive
                logger.warning(
                    f"[Injection] POST-time user_message SSE emit failed "
                    f"for {instance_id[:8]}...: {type(e).__name__}: {e}"
                )

        # 202 Accepted (NEW) signals to the frontend that the request is
        # acknowledged but the user turn will be absorbed asynchronously
        # by the agent_node on its next pull, NOT through the job queue.
        # 200 is reserved for PAUSED auto-resume and IDLE/terminal enqueue.
        # ``pending_count`` is included so the FE can show a "N messages
        # queued" indicator without a separate GET round-trip.
        # ``message_id`` (message-display-latency Phase 1) is ADDITIVE:
        # the stable server-minted echo id the FE keys its provisional
        # bubble on. Existing keys are unchanged.
        response.status_code = 202
        return {
            "status": "injected",
            "instance_id": instance_id,
            "content": entry.get("content"),
            "timestamp": entry.get("timestamp"),
            # message-display-latency fix: server-authoritative ``created_at``
            # so the FE's provisional bubble uses the SAME stamp as the
            # POST-time ``user_message`` SSE echo and the drain re-emit
            # (same-id-same-stamp principle — see
            # ``.agents/shared/planning/message-display-latency/
            # architecture-recommendation.md`` §4.3). Without this key the
            # FE provisional was getting ``undefined`` and sorting to the
            # top of the message list while ``evictPendingByAge`` treated
            # the unparseable timestamp as expired.
            "created_at": entry.get("timestamp"),
            "pending_count": pending_count,
            "message_id": entry.get("echo_id"),
        }

    # --- NORMAL PATH: IDLE / terminal → existing enqueue_message ---
    # Phase 2 note: IDLE / WAITING / QUEUED / COMPLETED / ERROR / FAILED
    # / TERMINATED all fall through to this branch as before. The state
    # routing above only diverts RUNNING / WAITING_CHILDREN to the
    # injection slot. Anything that does not match an injection-eligible
    # status continues to flow through ``enqueue_message_job`` so the
    # legacy message-queue semantics are preserved.
    # Phase 5 (cutover): the public message-Job path is the only path.
    # Every HTTP POST /messages NORMAL branch creates a JobItem mirror
    # alongside the Task row so the WorkResolver facade can read both
    # sides of the union. The legacy flag-checked helper and the
    # Task-only fallback were removed.
    #
    # ── Proposal B PR1 — user_api epoch mint (lane 1) ──────────────
    # Every enqueue on the user lane RESOLVES-OR-MINTS the target's
    # mission epoch BEFORE the dispatch (``founding_source='user_api'``,
    # commissioner NULL = the user) and threads the carrier into the
    # enqueue so the founding message is stamped at delivery. The
    # founding message id is minted INSIDE the enqueue, so the record is
    # COMPLETED after it returns (mint-then-attach; the attach is
    # guarded on NULL — first founding wins). FAIL-OPEN: a record
    # failure never fails the user's message (mode ``off`` → no-op;
    # the wrapper swallows + logs). ZERO behavior change: nothing reads
    # the record yet.
    _mission_record_service = getattr(manager, "mission_record_service", None)
    _mission_id = await asyncio.to_thread(
        resolve_or_mint_fail_open,
        _mission_record_service,
        instance_id,
        "user_api",
        founding_source="user_api",
    )
    try:
        result = await manager.enqueue_message_job(
            instance_id=instance_id,
            message=message.content,
            source="api",
            images=message.images,
            # Phase 2 / clipboard-image-chat (round-2 amendment #26,
            # C1 two-channel design): the router seam threads BOTH
            # channels in parallel. The facade must forward both —
            # ``images`` reaches the agent channel (content blocks →
            # vision routing, legacy data-URI vision path ONLY) and
            # ``image_refs`` reaches the display channel (DEDICATED
            # MessageQueue.image_refs audit column + checkpoint sidecar
            # via additional_kwargs, post-C2-f migration — refs MUST
            # NEVER land on MessageQueue.images). XOR at the model
            # layer guarantees at most one non-empty.
            image_refs=message.image_refs,
            queue_id=message.queue_id,
            # Proposal B PR1: the mission carrier rides the enqueue so
            # the founding message is stamped at delivery.
            mission_id=_mission_id,
        )
        # Mint-then-attach: the founding message id only exists now.
        # Record-side only; never fails the response.
        if _mission_id:
            await asyncio.to_thread(
                attach_founding_message_fail_open,
                _mission_record_service,
                _mission_id,
                result.message_id,
            )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=f"Failed to enqueue message: {str(e)}",
            ).model_dump(),
        )

    queued = getattr(result, "queued", False)

    response_data = MessageResponse(
        message_id=result.message_id,
        role="assistant",
        content="",  # Response will come async
        thinking=None,
        thinking_extracted=None,
        tool_calls=None,
        images=None,  # Images are stored in message_queue, not in response
        created_at=datetime.now(timezone.utc),
        # Phase 3: propagate the dispatch work unit id so callers can track
        # the job through the WorkResolver facade. ``AsyncMessageResult.job_id``
        # is set to the JobItem mirror (when the flag is ON) or to the shared
        # Task work_id (flag OFF). Both are opaque UUID4 strings.
        job_id=result.job_id,
        queued=queued,
    ).model_dump()
    
    response_data["auto_resumed"] = False
    response_data["resume_info"] = None

    return response_data


# 1b. GET /instances/{instance_id}/injection - Pending injection status
# Phase 3 / Task 6: Fallback query endpoint for the frontend to reconcile
# pending injection state when SSE events were missed (e.g. mid-stream
# reconnect, dropped events during a long-lived connection). Reads the
# same RAM queue that ``send_message`` writes to and that the agent_node
# pulls+clears from. Returns ``pending=False`` when the queue is empty —
# the absence of an injection is a valid steady state, not an error.
#
# Phase 3: append-list semantics — the queue can hold multiple messages.
# The response includes ``pending_count`` (queue depth) and the
# OLDEST pending entry's content + timestamp under
# ``content`` / ``timestamp`` for backward compatibility with the
# Phase 2 single-slot response shape. Clients that need the full queue
# contents can call this endpoint repeatedly and correlate via the
# SSE ``injection_pending`` stream (which surfaces the queue depth on
# every message).
@router.get("/{instance_id}/injection", dependencies=[scope_required("instances:read")])
async def get_pending_injection(instance_id: str, request: Request) -> dict:
    """Return the pending injection queue for ``instance_id``, if any.

    Response shape::

        {
            "instance_id": str,
            "pending": bool,
            "pending_count": int,
            "content": str | None,
            "timestamp": str | None,
        }

    ``pending_count`` is the depth of the queue (0 when empty). ``content``
    and ``timestamp`` reflect the OLDEST pending entry — the entry that
    will be injected first — for backward compatibility with the
    Phase 2 single-slot shape. ``pending=False`` is returned when the
    queue is empty, the common case for IDLE/terminal instances and
    for RUNNING instances whose agent_node has already consumed the
    previous queue.
    """
    manager = _get_manager(request)

    # Verify the instance exists so a typo'd ID surfaces as 404 rather
    # than a confusing ``pending=False`` for a non-existent instance.
    try:
        await manager.get_instance(instance_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_NOT_FOUND,
                message=f"Instance not found: {instance_id}",
            ).model_dump(),
        )

    queue = manager.get_injection(instance_id)
    pending_count = manager.get_injection_count(instance_id)
    head = queue[0] if queue else None
    return {
        "instance_id": instance_id,
        "pending": head is not None,
        "pending_count": pending_count,
        "content": head.get("content") if head is not None else None,
        "timestamp": head.get("timestamp") if head is not None else None,
    }


# 2. GET /instances/{instance_id}/messages/{message_id} - Get message status
@router.get("/{instance_id}/messages/{message_id}", dependencies=[scope_required("instances:read")])
async def get_message_status(instance_id: str, message_id: str, request: Request):
    """Get the status of a queued message.

    D13 (Phase 2): rewritten to query the ``task`` table instead of
    ``job_queue_items``. After D13, messages no longer create
    ``JobItem`` rows — they create ``Task`` rows via the unified
    WorkerPool path. The HTTP ``send_message`` route returns a
    ``job_id`` backed by a ``Task.id`` (see
    :meth:`InstanceMessagingService.enqueue_message` for the adapter
    contract).

    Response shape is preserved: ``message_id``, ``instance_id``,
    ``status``, ``result_summary``, ``error``. The ``status`` field
    maps the ``Task.status`` enum (``pending`` / ``running`` /
    ``completed`` / ``failed`` / ``cancelled`` / ``paused``) — the
    frontend treats these the same as the previous
    ``JobItem.status`` values.

    Fallback: if no Task row exists for the message_id (e.g., internal
    WorkerPool messages that use a different code path), return the
    ``get_queue_stats`` summary as before.
    """
    manager = _get_manager(request)

    # Check instance exists
    try:
        await manager.get_instance(instance_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_NOT_FOUND,
                message=f"Instance not found: {instance_id}"
            ).model_dump()
        )

    # D13: look up the Task row by message_id. The task table is
    # indexed on message_id (see daemon/repositories/task/models.py)
    # so this is a single indexed SELECT.
    if manager._task_repo is not None:
        try:
            task_row = await asyncio.to_thread(
                manager._task_repo.get_by_message, message_id
            )
        except Exception as e:
            logger.warning(
                f"get_message_status: task lookup failed for "
                f"message {message_id[:8]}...: {e}"
            )
            task_row = None

        if task_row is not None:
            # Map Task.result (JSON text) to result_summary, Task.error
            # to error. The frontend's status display logic is
            # job_type-agnostic so these field names are preserved.
            result_summary = None
            if task_row.result:
                result_summary = _legacy_result_summary(task_row.result)
            # Critical Fix 3 (D13): map the Task.status enum back to
            # the pre-D13 JobItem status contract. ``Task.status``
            # values are ``pending``, ``running``, ``paused``,
            # ``completed``, ``failed``, ``cancelled``; the API
            # contract promises ``pending``, ``processing``,
            # ``paused``, ``completed``, ``failed``, ``cancelled``.
            # The frontend compares ``status === 'processing'``
            # directly; returning ``"running"`` would silently break
            # the UI. The mapping is one-way — the DB stores the
            # canonical Task status, the response is the legacy API
            # contract.
            # The DB stores the canonical Task status (``running``); the
            # response uses the legacy API contract (``processing``). The
            # translation goes through the single shared vocabulary in
            # ``work_status`` so no router carries its own status map.
            mapped_status = canonicalize_status(task_row.status)
            return {
                "message_id": message_id,
                "instance_id": instance_id,
                "status": mapped_status,
                "result_summary": result_summary,
                "error": task_row.error,
            }

    # Fallback: no Task row found (e.g., internal WorkerPool messages
    # that didn't go through enqueue_message). Return queue stats so
    # the frontend can still show pending/processing counts.
    stats = await manager.get_queue_stats(instance_id)
    return {
        "message_id": message_id,
        "instance_id": instance_id,
        "queue_stats": {
            "pending_count": stats["pending_count"],
            "processing_count": stats["processing_count"],
            "oldest_message_age_seconds": stats["oldest_message_age_seconds"],
        }
    }


# ── the SSE ROOM-RESOLUTION PRE-BRANCH (P6 — A-P6-11; F-3 per A-P6-26) ────
#
# Architecture §8: *"SSE observability only (+room-resolution pre-branch,
# ``routers/messages.py:960-963``; hub ``services/live_event_hub.py``)"*,
# and the §13 P6 row: *"UI per §13.1 (R3) + SSE pre-branch + audit
# surfacing"*.
#
# WHAT IT DOES (F-3 — leader adjudication, option b): a client that
# points the events stream at a ROOM id gets a ROOM-SCOPED,
# CONTENT-FREE channel. The room id resolves to its owner instance for
# LIVENESS validation only (a room whose owner instance is gone is a
# typed 404 — the stream needs a live anchor); the CONNECTION itself is
# registered as a room channel (``live_hub.add_room_channel``) and
# receives ONLY the content-free ``room_*`` audit-class lifecycle
# events (created / joined / left / closed / purged shapes —
# ids/counts/outcomes, broadcast via
# ``live_hub.broadcast_room_event``). NO message bodies, NO
# checkpoint / tool-result / question-pack content, NO context-usage
# snapshots, and NO owner identity disclosure beyond what the
# resolution ack already carries. The pre-F-3 behavior — the queue
# aliased onto the owner's instance stream (the dual-key registration)
# — leaked the owner's content-bearing events to any outsider who
# named a room id; that ride-along is REMOVED.
#
# The human's authorization stays ROLE-LEVEL (the route's
# ``instances:read`` scope — the observability premise is unchanged);
# room CONTENT stays behind the fail-closed read API (the observability
# modal's typed routes — the modal does NOT depend on SSE content).
#
# The OWNER's OWN instance stream is UNCHANGED: a direct instance-id
# subscription keeps the historical registration, the initial
# context-usage snapshot, the question-pack replay and every
# content-bearing event, byte-for-byte.
#
# OBSERVABILITY ONLY — the pre-branch resolves a STREAM TARGET and
# nothing else: it never routes, wakes, revives, delivers or writes.
# The delivery lanes remain the P3 router's job; the SSE lane stays a
# read-only surface.
#
# FAIL-CLOSED: an id that is neither a live instance nor an existing
# room answers the typed 404 exactly as before. A PURGED room has no
# rows ⇒ it is NONEXISTENT (R2) ⇒ 404 — the pre-branch never invents a
# room that the substrate does not carry.


async def _resolve_sse_target(manager: Any, raw_id: str) -> tuple[str, str]:
    """Resolve the SSE stream target — ``(instance_id, room_id)``.

    The INSTANCE branch is the historical path, unchanged: a live
    instance id resolves to itself and ``room_id`` is empty. The ROOM
    branch is the pre-branch: the id resolves as a chat-room and the
    OWNER instance is returned as the LIVENESS ANCHOR — the connection
    itself is registered as a room channel (F-3), not on the owner's
    stream; the owner's identity surfaces only in the resolution ack.

    Raises:
        HTTPException: 404 when the id is neither a live instance nor
            an existing room (or the room carries no owner).
    """
    try:
        await manager.get_instance(raw_id)
        return raw_id, ""
    except KeyError:
        pass
    room_service = getattr(manager, "_room_chat_service", None)
    if room_service is None:
        raise HTTPException(
            status_code=404, detail=f"Instance not found: {raw_id}"
        )
    try:
        room = await room_service.get_room(raw_id)
    except Exception as exc:  # noqa: BLE001 — a broken room read is not-found
        logger.warning(
            "SSE room-resolution: the room read failed for %s (%r) — "
            "not-found",
            raw_id,
            exc,
        )
        room = None
    if room is None:
        raise HTTPException(
            status_code=404, detail=f"Instance not found: {raw_id}"
        )
    owner = str(room.get("owner_instance_id") or "")
    if not owner:
        raise HTTPException(
            status_code=404, detail=f"Instance not found: {raw_id}"
        )
    try:
        await manager.get_instance(owner)
    except KeyError as exc:
        # The room exists but its owner instance is gone — the stream
        # has no live target to ride.
        raise HTTPException(
            status_code=404, detail=f"Instance not found: {raw_id}"
        ) from exc
    return owner, raw_id


# 3. GET /instances/{instance_id}/events - SSE stream
@router.get("/{instance_id}/events", dependencies=[scope_required("instances:read")])
async def stream_events(instance_id: str, request: Request):
    """SSE stream delivering checkpoint events."""
    manager = _get_manager(request)
    
    if manager.is_shutting_down:
        raise HTTPException(status_code=503, detail="Server is shutting down")
    
    # ── the ROOM-RESOLUTION PRE-BRANCH (P6): an instance id resolves to
    # itself; a ROOM id validates against its owner for liveness only —
    # the CONNECTION becomes a room-scoped CONTENT-FREE channel (F-3).
    target_instance_id, room_id = await _resolve_sse_target(manager, instance_id)
    
    live_hub: LiveEventHub = request.app.state.live_hub
    
    async def event_generator() -> AsyncGenerator[dict, None]:
        # 1. Connected event — carries the RESOLUTION (the resolved
        # instance, the room id, and which branch fired), so the
        # resolution is observable ON the stream. The room branch adds
        # the ``channel`` discriminator (additive — F-3); the instance
        # branch keeps the historical shape byte-for-byte.
        connected_data: dict[str, Any] = {
            "instance_id": target_instance_id,
            "room_id": room_id,
            "resolved_from": "room" if room_id else "instance",
        }
        if room_id:
            connected_data["channel"] = "room"
        yield {
            "event": "connected",
            "data": json.dumps(connected_data),
        }

        # 2. Create a queue and register it BEFORE any helper that
        # broadcasts through the live hub. Otherwise the broadcast finds
        # zero registered connections and the event is silently dropped.
        #
        # The registration IS the content boundary (F-3): a room-resolved
        # subscription registers as a ROOM CHANNEL — it can only receive
        # content-free room_* lifecycle broadcasts — while a direct
        # instance subscription keeps the historical instance-keyed
        # registration with its full content stream.
        queue: asyncio.Queue = asyncio.Queue(maxsize=SSE_QUEUE_MAXSIZE)
        if room_id:
            await live_hub.add_room_channel(room_id, queue)
        else:
            await live_hub.add_connection(target_instance_id, queue)

        # 2b. Initial context_usage snapshot. Lets the FE indicator populate
        # immediately on connect, without waiting for the next message
        # round-trip. The helper is a no-op if the instance has no messages
        # yet and is cheap to call. The event lands on the queue above and
        # is yielded by the consumer loop below.
        #
        # Run it as a background task so any DB I/O in get_messages happens
        # off the SSE send-path. create_task + add_done_callback keeps the
        # task tracked so we don't leak on early disconnect.
        #
        # INSTANCE BRANCH ONLY (F-3): a room-resolved subscription is
        # content-free — the owner's context usage is owner content and
        # MUST NOT be replayed onto a room channel.
        async def _initial_snapshot() -> None:
            try:
                await manager._messaging_service.emit_context_usage_for_instance(
                    target_instance_id
                )
            except Exception as e:
                logger.debug(f"Failed to emit initial context usage: {e}")

        snapshot_task = (
            asyncio.create_task(_initial_snapshot()) if not room_id else None
        )

        # 2c. Initial question-pack replay. Mirrors the
        # ``GET /{instance_id}/question`` endpoint in
        # ``daemon/routers/instances.py``: a client that connects (or
        # reconnects) after the ``question_pack`` SSE event was already
        # emitted should still see the current pending pack on its connect
        # path. Best-effort — any failure is logged at DEBUG and swallowed
        # so a slow replay never blocks the SSE loop. Run as a
        # ``create_task`` for symmetry with ``snapshot_task`` above
        # (keeps the SSE send-path off the critical path even though
        # ``get_question_pack`` is in-memory and cheap).
        #
        # INSTANCE BRANCH ONLY (F-3): the owner's pending question pack
        # is owner content — a room channel never receives it.
        async def _initial_question_pack_replay() -> None:
            try:
                # Lazy import keeps the service out of every other path
                # that doesn't need it (matches the convention used by
                # the answer endpoint in instances.py).
                from daemon.services.question_manager import pack_to_dict
                pending_pack = manager._question_manager.get_question_pack(
                    target_instance_id
                )
                if pending_pack is not None and pending_pack.status == "pending":
                    await live_hub.stream_question_pack(
                        target_instance_id,
                        pack_to_dict(pending_pack),
                    )
            except Exception as e:
                logger.debug(
                    f"Failed to replay pending question pack on connect: {e}"
                )

        question_replay_task = (
            asyncio.create_task(_initial_question_pack_replay())
            if not room_id
            else None
        )

        try:
            while True:
                if await request.is_disconnected():
                    break

                if manager.is_shutting_down:
                    yield {"event": "error", "data": json.dumps({"error": "server_shutdown"})}
                    break

                try:
                    event = await asyncio.wait_for(queue.get(), timeout=SSE_TIMEOUT_S)
                except asyncio.TimeoutError:
                    yield {"event": "keepalive", "data": "{}"}
                    continue

                yield {
                    "event": event["event_type"],
                    "id": event.get("event_id", ""),
                    "data": json.dumps(event),
                }
        finally:
            # Cancel the initial snapshot / question-pack replay if still
            # running so we don't do a wasted checkpointer round-trip /
            # question-pack replay after the client has gone.
            if snapshot_task is not None and not snapshot_task.done():
                snapshot_task.cancel()
            if (
                question_replay_task is not None
                and not question_replay_task.done()
            ):
                question_replay_task.cancel()
            if room_id:
                await live_hub.remove_room_channel(room_id, queue)
            else:
                await live_hub.remove_connection(target_instance_id, queue)
    
    return EventSourceResponse(event_generator(), ping=SSE_PING_INTERVAL)
