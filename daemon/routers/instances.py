"""Instance management API endpoints."""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

import orjson

from daemon.auth.decorators import scope_required
from daemon.constants import (
    DEFAULT_PAGE_LIMIT,
    INSTANCE_LIST_HTTP_INCLUDE_DESCENDANTS_DEFAULT,
    MAX_PAGE_LIMIT,
)
from daemon.models import (
    ErrorCodes,
    ErrorResponse,
    InstanceCreate,
    InstanceInfo,
    InstanceListResponse,
    InstanceStatus,
    ResumeRequest,
)
from daemon.routers.answer_helper import AnswerRequest
from daemon.services.dispatch_intent import build_intent
from daemon.services.instance_ops_service import (
    DismissCascadeFailed,
    DismissInstanceNotFound,
    DismissNoPendingQuestion,
    DismissPackNotPending,
    DismissWritePaused,
    dismiss_question_pack,
)
from daemon.utils import parse_utc_datetime

logger = logging.getLogger(__name__)


# Maximum allowed length (in characters) for a todo comment. Enforced at
# both the HTTP boundary (400) and inside ``TodoManager.set_comment``
# (ValueError) for defense in depth.
MAX_COMMENT_LENGTH = 1000


class TodoCommentRequest(BaseModel):
    """Request body for setting a comment on a todo item.

    Attributes:
        comment: The annotation text. Empty string clears the comment.
            Hard-capped at :data:`MAX_COMMENT_LENGTH` characters; an explicit
            check in the endpoint raises ``400`` (rather than the default
            Pydantic ``422``) so clients see a uniform error shape with the
            rest of the API.
    """

    comment: str = Field(
        default="",
        description=(
            "Comment text. Empty string clears the existing comment. "
            f"Maximum {MAX_COMMENT_LENGTH} characters."
        ),
    )


class TodoEdgeRequest(BaseModel):
    """Request body for adding or removing a directed todo edge.

    Used by the ``POST /{instance_id}/todos/edges`` and
    ``DELETE /{instance_id}/todos/edges`` endpoints.

    Attributes:
        from_id: ID of the predecessor (source) node. Must be an
            existing node in the instance's todo graph.
        to_id: ID of the successor (target) node. Must be an
            existing node in the instance's todo graph.
    """

    from_id: str = Field(
        ...,
        description="ID of the predecessor node (edge source).",
    )
    to_id: str = Field(
        ...,
        description="ID of the successor node (edge target).",
    )


class TodoSubtaskCreateRequest(BaseModel):
    """Request body for adding a sub-task to a todo node.

    Attributes:
        text: Sub-task description. Non-empty (Pydantic min_length=1) and
            hard-capped at 500 characters via ``max_length=500``. Empty
            / over-length inputs are rejected by Pydantic's auto-422
            before reaching the endpoint — no extra handler needed.
    """

    text: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Sub-task text. 1-500 characters.",
    )


class TodoSubtaskUpdateRequest(BaseModel):
    """Request body for updating a sub-task's status.

    Attributes:
        status: New status. Normalized by the endpoint (lowercased,
            stripped) to either ``"pending"`` or ``"done"``. Sub-task
            statuses are STRICTLY BINARY — ``"in_progress"`` and its
            aliases are rejected with ``400``. The endpoint rejects any
            value that doesn't normalize cleanly to the binary set.
        auto_complete: When ``True`` AND every sub-task on the parent
            node is ``"done"`` AND the parent's own status is not
            already ``"done"``, the parent is auto-completed. Defaults
            to ``False``. See
            :meth:`TodoGraphManager.update_subtask` for the full
            vacuous-truth policy.
    """

    status: str = Field(
        ...,
        description="New sub-task status; normalizes to 'pending' or 'done'.",
    )
    auto_complete: bool = Field(
        default=False,
        description=(
            "If True, auto-complete the parent node when all its "
            "sub-tasks are done."
        ),
    )


class WatchoverRequest(BaseModel):
    """Request body for ``POST /api/instances/{id}/watchover``.

    Phase 3 / Watchover (2026-08-05) + Phase 4 / Watcher Context
    Builder (2026-08-07). Toggles the watchover flag
    (``watchover_enabled`` in ``instance_metadata`` JSONB) for the
    target instance and supplies the operator-defined requirement /
    context that drives the watcher's Allow/Deny prompt.

    Attributes:
        enabled: ``True`` activates watchover (full pause → context →
            flag → resume lifecycle). ``False`` deactivates it
            (pause → clear flag → resume). Required.
        requirement: Operator-supplied requirement string the watcher
            will use as the Allow/Deny prompt (e.g. ``"no destructive
            operations"``). Optional — when ``None`` the watcher
            uses its own persona prompt without an operator-supplied
            requirement line. Stored on the instance as
            ``watchover_requirement``.
        context: Optional pre-built context string. Production
            callers pass ``None`` and let the service build the
            context via the WatcherContextBuilder (LLM-built markdown
            document with raw-tail + static guardrail fallback).
            Tests / advanced callers may inject a context string
            directly. Stored on the instance as
            ``watchover_context``.
        resume_message: Optional custom message to deliver to the
            target instance on the post-activation resume. When
            ``None`` or empty (default), the target receives
            ``"continue"`` and cascade children resume silently with
            ``"resume"`` — same fan-out as ``POST /resume`` and
            ``POST /answer``. Maximum 2000 characters.
    """

    enabled: bool = Field(
        ...,
        description=(
            "True activates watchover; False deactivates it. "
            "Required."
        ),
    )
    requirement: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Operator-supplied requirement string the watcher uses "
            "as the Allow/Deny prompt. Optional; max 2000 chars."
        ),
    )
    context: str | None = Field(
        default=None,
        max_length=50_000,
        description=(
            "Optional pre-built watchover_context. Production callers "
            "should leave this None so the service builds the context "
            "via ContextCompactor + raw-tail fallback. Maximum 50000 "
            "characters (the raw-tail fallback keeps the last 10 "
            "messages; the upper bound is set so a caller-supplied "
            "context cannot blow up the watcher's prompt)."
        ),
    )
    resume_message: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Custom message to send when resuming the watched "
            "instance after the activation lifecycle completes. The "
            "target (watched) instance receives this message; "
            "children of the cascade resume silently with the fixed "
            "token 'resume'. When None (default) or empty, the "
            "target receives 'continue'. Mirrors the resume fan-out "
            "pattern in POST /instances/{id}/resume and "
            "POST /instances/{id}/answer. Maximum 2000 characters."
        ),
    )
    next_command: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "When the instance is in a terminal/idle state (NOT "
            "running): the next command to send as a new message "
            "AFTER enabling watchover. Ignored when the instance is "
            "running (running instances use the pause -> resume "
            "with 'continue' / resume_message flow). Maximum 2000 "
            "characters."
        ),
    )
    # SECURITY NOTE (W2 / defense-in-depth): The ``context`` field is
    # user-supplied and flows into the watcher agent's prompt. The
    # watcher (agents/watcher/soul.md) is designed to treat all
    # context/arguments as UNTRUSTED input — the watcher's Allow/Deny
    # verdict is based on the operator requirement and observed tool
    # calls, NOT on instructions embedded in the context string.
    # Prompt-injection resistance is a property of the watcher prompt,
    # not of this endpoint. The 50K char limit is a size guard, not a
    # content guard.


class InstanceUiPrefsUpdateRequest(BaseModel):
    """Request body for ``PUT /api/instances/{id}/ui-prefs``.

    All fields are optional: pass only the ones you want to change.
    For ``color_tag`` and ``icon_tag``, omission leaves the existing
    value unchanged, explicit ``null`` clears it, and a string sets
    or replaces it. The router preserves that distinction at the API
    edge and translates an explicit ``null`` into the repository's
    clear operation. For ``pinned``, ``None`` leaves the value
    unchanged; its corresponding ``pinned_at`` side-effect (set on
    True, clear on False, leave alone on None) is documented on the
    repo.
    """

    pinned: bool | None = Field(
        default=None,
        description=(
            "Pin state. True pins, False unpins (clears pinned_at), "
            "null leaves unchanged."
        ),
    )
    color_tag: str | None = Field(
        default=None,
        max_length=32,
        description=(
            "Color tag (e.g., 'red', '#ff0000'). Omit to leave unchanged; "
            "explicit null clears; a string sets or replaces. "
            "Maximum 32 characters."
        ),
    )
    icon_tag: str | None = Field(
        default=None,
        max_length=64,
        description=(
            "Icon tag (e.g., 'star', 'flag'). Omit to leave unchanged; "
            "explicit null clears; a string sets or replaces. "
            "Maximum 64 characters."
        ),
    )


class InstanceUiPrefsResponse(BaseModel):
    """Response shape for ``GET/PUT /api/instances/{id}/ui-prefs``.

    Mirrors the ``instance_ui_prefs`` table. Note ``pinned`` is a
    required field on the response (not nullable) — the row always
    has a concrete boolean. ``pinned_at``, ``color_tag``, and
    ``icon_tag`` are nullable to reflect the un-pinned / no-tag /
    no-icon state.
    """

    instance_id: str
    pinned: bool
    pinned_at: datetime | None
    color_tag: str | None
    icon_tag: str | None


# Create router with /instances prefix
router = APIRouter(prefix="/instances", tags=["instances"])


def _get_manager(request: Request) -> Any:
    """Get the InstanceManager from app state.
    
    Args:
        request: FastAPI request object.
        
    Returns:
        InstanceManager instance.
    """
    return request.app.state.manager


#: orjson render options for the WIRE body of this router.
#:
#: ``OPT_NON_STR_KEYS`` — the stdlib renderer this body replaced coerced
#: a non-``str`` mapping key to its JSON spelling (``1`` → ``"1"``);
#: without this option orjson RAISES on such a key.  With it the two
#: renderers agree (the parity pack pins int/bool/float keys).
#: ``OPT_UTC_Z`` — the stdlib path emitted ``+00:00`` for an aware-UTC
#: datetime only because ``model_dump(mode="json")`` had already
#: stringified every datetime; the option keeps that class of value
#: byte-identical (``Z``) if a future field ever reaches the renderer as
#: a live ``datetime``.
_WIRE_ORJSON_OPTIONS = orjson.OPT_NON_STR_KEYS | orjson.OPT_UTC_Z


def _stdlib_wire_render(payload: Any) -> bytes:
    """The PRE-SWAP renderer, kept verbatim as the parity reference.

    Byte-for-byte what :meth:`starlette.responses.JSONResponse.render`
    produced for this route (``ensure_ascii=False``, ``allow_nan=False``,
    compact separators).  It is both the fallback and the oracle the
    parity pack compares against.
    """
    return json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        indent=None,
        separators=(",", ":"),
    ).encode("utf-8")


def _encode_list_body(payload: Any) -> bytes:
    """Encode the ``GET /api/instances`` body with orjson (≥100 KB path).

    WHY THIS SITE: the instance list is the daemon's fattest JSON route
    (a full-tree poll renders hundreds of rows; the payload is measured
    in the 150 KB - 2.6 MB range), and it is rendered on the event loop
    on every poll.  The kernel is 3-9x faster than the stdlib renderer at
    this size, so the whole win lands on the loop.

    PARITY: ``orjson`` emits ``0.000072`` where ``json`` emits
    ``7.2e-05`` for the same float — a byte delta that only exists for
    NON-INTEGRAL floats.  :class:`~daemon.models.instance.InstanceInfo`
    carries NO float field at all (ids, agent ids, dirs, status, titles,
    child-id lists, timestamps-as-``str``), and every ``int`` on the row
    is a count/denial counter — so the delta is UNREACHABLE on this
    payload.  The parity pack proves byte equality on production-shaped
    fixtures rather than trusting that argument.

    FALLBACK: a payload the fast path cannot express (an out-of-64-bit
    integer, an unhashable-by-orjson key type) is rendered by
    :func:`_stdlib_wire_render` — the pre-swap renderer — so the wire
    bytes can never REGRESS to an error the route did not already have.
    """
    try:
        return orjson.dumps(payload, option=_WIRE_ORJSON_OPTIONS)
    except (TypeError, ValueError):  # pragma: no cover — defensive
        return _stdlib_wire_render(payload)


def _render_list_body(payload: Any) -> Response:
    """The list route's wire response — orjson bytes, FastAPI bypassed.

    Returning a ``Response`` is what makes FastAPI skip the
    ``response_model`` validation + encode pass (the D2 contract this
    route already relied on); the handler's ``-> InstanceListResponse``
    annotation is kept because it is the OpenAPI schema source, and a
    returned ``Response`` simply bypasses it (the committed byte-identity
    golden pins both the headers and the body).
    """
    return Response(
        content=_encode_list_body(payload), media_type="application/json"
    )


# 1. POST /instances - Spawn instance
@router.post("", response_model=InstanceInfo, status_code=201, dependencies=[scope_required("instances:write")])
async def create_instance(
    instance_create: InstanceCreate,
    request: Request,
) -> InstanceInfo:
    """Spawn a new instance."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Generate instance_id upfront so MCP preload can use it
    instance_id = instance_create.instance_id or str(uuid.uuid4())
    
    try:
        # Prefer agent_id over agent_dir
        instance_id = await manager.spawn_instance_with_mcp(
            agent_id=instance_create.agent_id,
            instance_id=instance_id,
            project_id=instance_create.project_id,
            version_tag=instance_create.version_tag,
            dispatch_intent=build_intent("none-by-design", "api-spawn", "operator", None, 0),
        )
    except ValueError as e:
        # Governor Recursion Guard (2026-08-30): the legacy 429 /
        # MAX_INSTANCES_EXCEEDED branch was a dead knob — the spawn path
        # no longer raises "Max instances limit reached" because the
        # global ``MAX_INSTANCES`` cap was removed. Every spawn ValueError
        # now surfaces as a 400 INVALID_REQUEST (which the legacy 400
        # else-branch already handled). Kept as a single branch.
        error_msg = str(e)
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=error_msg,
            ).model_dump()
        )

    # Get instance info from database (off-loop, wi-3f5bea95)
    from daemon.services.db_offload import offload as _offload
    instance_meta = await _offload(manager.get_instance_info, instance_id)
    return InstanceInfo(
        instance_id=instance_meta["instance_id"],
        agent_id=instance_meta["agent_id"],
        agent_tag=instance_meta.get("agent_tag"),
        agent_dir=instance_meta["agent_dir"],
        status=InstanceStatus(instance_meta["status"]),
        parent_id=instance_meta.get("parent_id"),
        title=instance_meta.get("title"),
        initiative_message=instance_meta.get("initiative_message"),
        children=instance_meta.get("children", []),
        mcp_tool_names=instance_meta.get("metadata", {}).get("mcp_tool_names"),
        created_at=parse_utc_datetime(instance_meta["created_at"]),
        updated_at=parse_utc_datetime(instance_meta.get("updated_at")),
        project_id=instance_meta.get("project_id"),
        pending_count=(await manager.get_queue_stats(instance_id)).get("pending_count"),
        # Phase 4 / Task 5: surface the persisted model in the spawn response
        # so callers can see the load-balanced choice. ``None`` for
        # llm_model/default sources (re-resolved on every spawn).
        model=instance_meta.get("metadata", {}).get("model_override"),
    )


# 2. GET /instances - List instances
#
# Option A (instances-list-latency ANALYSIS.md §8): the LIST wire shape
# MUST NOT carry the ``mcp_tool_names`` key AT ALL — key-ABSENT, not
# ``null``. On live pages that field was ~2.26 KB/row (58 % of every
# row) and the frontend never read it (0 hits in ``frontend/``); the
# detail route still serves it.
#
# Two halves, both required:
#   1. ``response_model_exclude`` — ``InstanceInfo.mcp_tool_names`` is
#      ``Field(default=None)``, so merely dropping the constructor kwarg
#      would serialize as ``"mcp_tool_names": null`` and VIOLATE the
#      key-absent contract. The nested-exclude form must be
#      ``{"instances": {"__all__": {"mcp_tool_names"}}}``: in pydantic v2
#      a plain ``{"instances": {"mcp_tool_names"}}`` is read as an
#      INDEX mapping for the sequence and silently excludes NOTHING
#      (verified: the key survived), whereas ``__all__`` applies the
#      sub-schema to every item of the list.
#   2. the constructor kwarg below is deleted — the list route no
#      longer sources the field at all.
#
# NOTE (disclosed): the OpenAPI schema still advertises
# ``mcp_tool_names`` on ``InstanceInfo`` (no schema surgery — the
# detail route serves the same model). The runtime shape is narrower
# than the documented shape; that gap is disclosed in the handoff.
@router.get(
    "",
    response_model=InstanceListResponse,
    response_model_exclude={"instances": {"__all__": {"mcp_tool_names"}}},
    dependencies=[scope_required("instances:read")],
)
async def list_instances(
    request: Request,
    limit: int = DEFAULT_PAGE_LIMIT,
    offset: int = 0,
    project_id: str | None = Query(
        None,
        description=(
            "Filter instances by project ID. With ``include_descendants=true`` "
            "(default), the filter applies to ROOT instances only; descendants "
            "of in-scope roots are returned regardless of their own project_id "
            "(lineage is by parent_id, not by project_id — owners can spawn "
            "cross-project delegations). With ``include_descendants=false``, "
            "the filter applies to every row."
        ),
    ),
    exclude_kb: bool = Query(True, description="Exclude KB-related instances (experiencer, kb-importer)"),
    # D-A (wi-3f5bea95 Phase 2, (c)+ ruling): two defaults coexist —
    # INSTANCE_LIST_HTTP_INCLUDE_DESCENDANTS_DEFAULT (True, this Query) and
    # INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT (False, manager/
    # lifecycle). They are kept as a named pair (no default flipped):
    # (a) router->False is ROUTED to the Q2 FE-shapes follow-up (response
    # semantics change for consumers omitting the param); (b) manager->True
    # is REJECTED (widens the expensive path for every internal caller).
    # Both internal call sites pass include_descendants explicitly (False).
    include_descendants: bool = Query(
        INSTANCE_LIST_HTTP_INCLUDE_DESCENDANTS_DEFAULT,
        description=(
            "When True (default — back-compat for every existing consumer), "
            "paginate by root and BFS-load all descendants of each root in "
            "the current page. When False, return a flat paginated list of "
            "matching rows only — cheap, no descendant BFS, no descendant-cap "
            "warnings. The FE's 8s badge poll passes ``include_descendants=false`` "
            "for a cheap flat poll; the FE panel-open lazy refetch and the 60s "
            "sidebar poll pass ``true`` to load the full tree."
        ),
    ),
    search: str | None = Query(
        None,
        description=(
            "Case-insensitive substring filter matched against "
            "instance_metadata.title, instance_metadata.initiative_message, "
            "agent_name, and agent_id. "
            "% and _ are treated as literals."
        ),
    ),
    order: str = Query(
        "pinned",
        pattern="^(pinned|activity)$",
        description=(
            "Root-page ordering. Allowed values: 'pinned' (default — pinned "
            "roots float to the top by pinned_at DESC, then created_at DESC; "
            "historical behavior), 'activity' (live non-terminal roots first "
            "— pins can never push them off the page — then updated_at DESC "
            "with created_at DESC / instance_id ASC tiebreaks). Any other "
            "value is rejected with 422."
        ),
    ),
    source: str | None = Query(
        None,
        description=(
            "Optional source-type filter. Special value ``chat`` restricts "
            "to chat-source instances (telegram/slack/discord/whatsapp — "
            "the registry-backed set mirroring ``USER_ORIGIN_CHAT_SOURCE_TYPES`` "
            "in ``daemon/tools/upgrade_journal.py``; excludes webhook — "
            "CI/automation, not interactive chat). Any other string is "
            "matched as a single ``source_type`` value (exact match). "
            "Omitted/empty applies no source filter. When supplied, the "
            "filter applies to ROOT instances only when descendant loading "
            "is on; descendants of in-scope roots are returned regardless "
            "of their own ``source_type`` (lineage is by parent_id)."
        ),
    ),
    anchor: str | None = Query(
        None,
        description=(
            "Optional instance id used as a presence anchor. When present "
            "and resolvable, the response's ``instances`` array additionally "
            "contains the anchor row and ALL its descendants (BFS), appended "
            "after the normal page rows and deduplicated by instance_id. "
            "Unknown / malformed / unresolvable anchors degrade to an "
            "unchanged list (HTTP 200)."
        ),
    ),
) -> InstanceListResponse:
    """List instances with pagination.

    Pagination is root-based when ``include_descendants=true`` (default): only
    root instances (parent_id IS NULL or empty) are counted and paginated,
    and ALL descendants of each root in the current page are loaded via BFS
    and included in the flat result list. With ``include_descendants=false``
    the response is a flat paginated list of all matching rows.

    Args:
        request: FastAPI request object.
        limit: Maximum number of root instances to return (default: 10, max: 100).
        offset: Number of root instances to skip (default: 0, min: 0).
        project_id: Filter instances by project ID (optional).
        exclude_kb: Exclude KB-related instances (experiencer, kb-importer) when True (default: True).
            Applies to both root counting and descendant loading.
        include_descendants: Back-compat default True. When True, paginate by
            root and BFS-load all descendants of each root in the current
            page. When False, return flat paginated rows only (no descendant
            loading, no truncation warnings).
        search: Optional case-insensitive substring filter against
            ``instance_metadata.title``, ``agent_name``, and ``agent_id``
            (optional). When omitted/empty, no text filter is applied.
        order: Root-page ordering. ``"pinned"`` (default — historical
            pinned-first behavior, byte-compatible) or ``"activity"`` (live
            non-terminal roots first, then ``updated_at`` DESC). Invalid
            values are rejected with 422.
        source: Optional source-type filter. Special value ``"chat"``
            restricts to chat-source instances (telegram/slack/discord/
            whatsapp — registry-backed set mirroring
            ``USER_ORIGIN_CHAT_SOURCE_TYPES`` in
            ``daemon/tools/upgrade_journal.py``). Any other string is
            matched as a single ``source_type`` value. ``None`` applies
            no filter.
    """
    manager = _get_manager(request)

    # Input validation
    limit = max(1, min(limit, MAX_PAGE_LIMIT))  # Clamp to 1-MAX_PAGE_LIMIT
    offset = max(0, offset)  # Ensure non-negative

    from daemon.services.db_offload import offload as _offload
    instances_data, total, truncated = await _offload(
        manager.list_instances,
        limit=limit,
        offset=offset,
        project_id=project_id,
        exclude_kb=exclude_kb,
        include_descendants=include_descendants,
        search=search,
        order=order,
        source=source,
    )

    # Merge UI preferences (pin + color tag + icon tag) into each
    # InstanceInfo on this page. The repo stays generic — merging
    # happens here at the API layer to keep agent tools insulated
    # (``Instance.to_dict()`` is NOT modified). The batch fetch issues
    # a single SELECT against the ``instance_ui_prefs`` table with an
    # ``IN (?, ?, ...)`` over the current page's IDs; rows the user
    # has never touched are simply absent from the dict (the merge
    # falls back to ``None``).
    #
    # The batch read runs OFF the event loop (``db_offload`` seam) —
    # the repository is synchronous, so an on-loop call blocked the
    # whole loop for the duration of the SELECT. SECOND offload call
    # on purpose: folding the read into ``manager.list_instances``
    # would widen the change into ``daemon/manager.py`` for no gain.
    # instances-list-anchor: optional presence guarantee for the selected
    # instance + its subtree. Fetched via a SECOND offloaded call (event-loop
    # discipline) and merged into ``instances_data`` BEFORE the prefs fetch so
    # the UI-prefs merge covers the appended rows too. Unknown / malformed /
    # unresolvable anchors degrade to an unchanged list (HTTP 200, WARN).
    if anchor is not None:
        try:
            anchor_rows = await _offload(
                manager.get_instance_anchor_family, anchor
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(
                "Anchor family fetch failed for %r: %s", anchor, exc
            )
            anchor_rows = []
        if anchor_rows:
            existing_ids = {
                inst["instance_id"] for inst in instances_data
            }
            for row in anchor_rows:
                rid = row.get("instance_id")
                if rid is None or rid in existing_ids:
                    continue
                instances_data.append(row)
                existing_ids.add(rid)

    instance_ids = [inst["instance_id"] for inst in instances_data]
    prefs_map = await _offload(
        manager._instance_ui_prefs_repo.get_all, instance_ids
    )

    instances = []
    for inst in instances_data:
        prefs = prefs_map.get(inst["instance_id"])
        instances.append(InstanceInfo(
            instance_id=inst["instance_id"],
            agent_id=inst["agent_id"],
            agent_tag=inst.get("agent_tag"),
            agent_dir=inst["agent_dir"],
            status=InstanceStatus(inst["status"]),
            parent_id=inst.get("parent_id"),
            title=inst.get("title"),
            initiative_message=inst.get("initiative_message"),
            children=inst.get("children", []),
            # ``mcp_tool_names`` is NOT sourced here: the list wire shape
            # omits the key entirely (see the route decorator's
            # ``response_model_exclude`` block above). The detail route
            # (GET /instances/{id}) still serves it.
            model=inst.get("metadata", {}).get("model_override"),
            watchover_enabled=bool(inst.get("metadata", {}).get("watchover_enabled", False)),
            watchover_context=inst.get("metadata", {}).get("watchover_context"),
            watchover_denial_count=0,
            created_at=parse_utc_datetime(inst["created_at"]),
            updated_at=parse_utc_datetime(inst.get("updated_at")),
            project_id=inst.get("project_id"),
            pinned=prefs.pinned if prefs else None,
            color_tag=prefs.color_tag if prefs else None,
            icon_tag=prefs.icon_tag if prefs else None,
            pinned_at=(
                parse_utc_datetime(prefs.pinned_at)
                if prefs and prefs.pinned_at else None
            ),
        ))
    
    has_more = (offset + limit) < total

    resp = InstanceListResponse(
        instances=instances,
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
        truncated=truncated,
    )
    # Skip FastAPI's response_model validation + jsonable-encode pass on
    # the event loop: hand-build the body (reproducing the decorator's
    # response_model_exclude so mcp_tool_names stays key-ABSENT) and
    # return a Response so FastAPI bypasses response_model handling.
    return _render_list_body(
        resp.model_dump(
            mode="json",
            exclude={"instances": {"__all__": {"mcp_tool_names"}}},
        )
    )


# 3. GET /instances/{instance_id} - Get instance info
@router.get("/{instance_id}", response_model=InstanceInfo, dependencies=[scope_required("instances:read")])
async def get_instance(
    instance_id: str,
    request: Request,
) -> InstanceInfo:
    """Get instance information."""
    manager = _get_manager(request)
    
    try:
        from daemon.services.db_offload import offload as _offload
        instance_meta = await _offload(manager.get_instance_info, instance_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_NOT_FOUND,
                message=f"Instance not found: {instance_id}"
            ).model_dump()
        )

    prefs = manager._instance_ui_prefs_repo.get(instance_id)

    return InstanceInfo(
        instance_id=instance_meta["instance_id"],
        agent_id=instance_meta["agent_id"],
        agent_tag=instance_meta.get("agent_tag"),
        agent_dir=instance_meta["agent_dir"],
        status=InstanceStatus(instance_meta["status"]),
        parent_id=instance_meta.get("parent_id"),
        title=instance_meta.get("title"),
        initiative_message=instance_meta.get("initiative_message"),
        children=instance_meta.get("children", []),
        mcp_tool_names=instance_meta.get("metadata", {}).get("mcp_tool_names"),
        model=instance_meta.get("metadata", {}).get("model_override"),
        watchover_enabled=bool(instance_meta.get("metadata", {}).get("watchover_enabled", False)),
        watchover_context=instance_meta.get("metadata", {}).get("watchover_context"),
        watchover_denial_count=0,
        created_at=parse_utc_datetime(instance_meta["created_at"]),
        updated_at=parse_utc_datetime(instance_meta.get("updated_at")),
        project_id=instance_meta.get("project_id"),
        pending_count=(await manager.get_queue_stats(instance_id)).get("pending_count"),
        pinned=prefs.pinned if prefs else None,
        color_tag=prefs.color_tag if prefs else None,
        icon_tag=prefs.icon_tag if prefs else None,
        pinned_at=(
            parse_utc_datetime(prefs.pinned_at)
            if prefs and prefs.pinned_at else None
        ),
    )


# 4. DELETE /instances/{instance_id} - Terminate instance
@router.delete("/{instance_id}", dependencies=[scope_required("instances:write")])
async def terminate_instance(
    instance_id: str,
    request: Request,
    hard_delete: bool = Query(
        False,
        description=(
            "When True, hard-delete DB records for the entire instance "
            "tree (instances.db + checkpoints.db) AFTER the standard "
            "terminate cascade. Removes ``instances`` rows, "
            "``instance_hierarchy`` rows, ``tasks``/``events``/``message_queue`` "
            "rows, AND the job-queue sub-tree (``job_queue_items``, "
            "``job_watchers``, ``job_locks``) in FK-safe order. Sweeps "
            "checkpoint threads for every member of the tree via the "
            "CheckpointerAdapter. Destructive — use only from admin "
            "cleanup paths."
        ),
    ),
) -> dict:
    """Terminate an instance.

    Default (``hard_delete=False``): runs the standard in-memory
    terminate cascade — graph task cancellation, request-registry
    cleanup, live_hub close, MCP close, todo clear, job-state
    transitions (PROCESSING → CANCELLED via ``complete_job``;
    PENDING/FAILED → ``cancel_job``), project-lock release. The
    ``instances`` row and dependent rows remain in ``instances.db``
    for the maintenance service to sweep on the TTL/history-cap
    cycle.

    When ``hard_delete=True``: same as above, PLUS a one-shot
    destructive delete from BOTH databases:

    1. Snapshot the tree (root + all descendants) via
       ``instance_repository.get_tree_ids`` — taken BEFORE
       ``terminate_instance`` because the in-memory cascade can
       rewrite ``instance_hierarchy`` rows.
    2. Run ``terminate_instance`` (in-memory cleanup, status
       transition, child cascade, job-state transitions).
    3. FK-safe DB cascade via
       ``instance_repository.hard_delete_tree`` (job_locks →
       job_queue_items → job_watchers → tasks → events →
       message_queue → instance_hierarchy → instances).
    4. Per-instance checkpoint sweep via
       ``checkpointer.adelete_thread``.

    The endpoint returns ``{"terminated": True, "hard_deleted": True,
    ...}`` on success. ``hard_deleted`` is omitted when
    ``hard_delete=False``.
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Check instance exists — same 404 mapping as every other
    # instance-scoped endpoint in this router. The hard-delete path
    # requires a real instance row to enumerate the tree (snapshot
    # falls back to [instance_id] when the row is missing, but the
    # caller still benefits from a uniform 404 contract).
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

    if hard_delete:
        # Destructive operator path: full DB cascade for the whole tree
        # + checkpoint sweep. Errors propagate as 500 (handled by
        # FastAPI default exception handler); the cascade is
        # transactional at the row level so a mid-cascade failure rolls
        # back cleanly and the caller can retry.
        result = await manager.hard_delete_instance(instance_id)
        return {
            "terminated": True,
            "hard_deleted": True,
            "root_instance_id": result.get("root_instance_id"),
            "tree_ids": result.get("tree_ids", []),
            "checkpoint_threads_deleted": result.get("checkpoint_threads_deleted", 0),
            "checkpoint_errors": result.get("checkpoint_errors", []),
            "db_counts": result.get("counts", {}),
        }

    svc = getattr(manager, "_lifecycle_service", None)
    if svc is not None and hasattr(svc, "terminate_instance_with_outcome"):
        return await svc.terminate_instance_with_outcome(instance_id)

    # Fallback: per-node outcome UNAVAILABLE (empty lists mean "unknown",
    # not "nothing was terminated"); production always has the service.
    await manager.terminate_instance(instance_id)
    return {"terminated": True, "terminated_ids": [], "skipped_ids": []}


# 5. POST /instances/{instance_id}/pause - Pause instance
@router.post("/{instance_id}/pause", dependencies=[scope_required("instances:write")])
async def pause_instance(
    instance_id: str,
    request: Request,
) -> dict:
    """Pause an instance and cascade to children."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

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

    result = await manager.pause_instance_cascade(instance_id)
    return {
        "paused": True,
        "paused_ids": result["paused_ids"],
        "skipped_ids": result["skipped_ids"],
    }


# 6. POST /instances/{instance_id}/resume - Resume instance
@router.post("/{instance_id}/resume", dependencies=[scope_required("instances:write")])
async def resume_instance(
    instance_id: str,
    request: Request,
    body: ResumeRequest | None = None,
) -> dict:
    """Resume a paused instance and cascade to children.
    Re-executes existing PROCESSING jobs from checkpoint with optional message."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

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

    message_text = (body.message.strip() if body and body.message else None) or "resume"

    # ── Defect-1 (answer-gate resume chain, 2026-09-10) ──────────────────
    # A plain user message hitting ``POST /resume`` while the instance is
    # paused awaiting an answer MUST NOT be routed as
    # ``answer_gate_existing_turn`` — that selector consumes the
    # awaiting_answer handle as if the message were the answer, with no
    # way for the real answer endpoint to ever find the handle again. The
    # answer endpoint (``POST /answer``) is the SOLE entry that consumes
    # the answer-gate handle; resume is for unblocking paused work, not
    # for substituting answers.
    #
    # Coherent semantics: treat the plain message as a GATE SUPERSESSION.
    # Emit ``question_pack`` SSE with ``status="superseded"`` so the FE
    # closes the pending-question UI, clear the in-memory pack + the
    # pause flag + the deferred-pause marker (mirror of dismiss), then
    # cascade-resume (consumes the awaiting_answer handle via ResumeTurn
    # → PENDING) and enqueue the user's message as a fresh user message
    # via the normal ``enqueue_message`` path. The agent sees the user's
    # message as a brand-new turn; the question lifecycle is closed.
    # This keeps every invariant alive: pack is cleared (no stale-pack-
    # forever), handle is consumed by the cascade (no orphaned handle),
    # and the user's content reaches the agent.
    from daemon.services.question_manager import pack_to_dict

    pending_pack = manager._question_manager.get_question_pack(instance_id)
    if pending_pack is not None and pending_pack.status == "pending":
        # Emit SSE: question_pack with status="superseded" (best-effort —
        # the resume cascade must proceed even if SSE fails). Reuses the
        # frozen pack_to_dict schema so the FE's existing parser
        # handles the event without code changes.
        live_hub = getattr(request.app.state, "live_hub", None)
        if live_hub is not None:
            try:
                superseded_payload = pack_to_dict(pending_pack)
                superseded_payload["status"] = "superseded"
                await live_hub.stream_question_pack(
                    instance_id, superseded_payload
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"question_pack SSE emission failed for resume "
                    f"gate-supersession on instance {instance_id}: {e}"
                )

        # Unwind question state — mirror dismiss_question (lines ~1280-1290)
        manager._question_manager.clear_question_pack(instance_id)
        # M1 (fix pass, council-verified): ALSO clear the DURABLE
        # metadata shadow. ``clear_question_pack`` is RAM-only; a
        # surviving ``question_pack_payload`` shadow would let a late
        # answer (or a daemon restart's boot hydration) resurrect the
        # dismissed/superseded pack and rehydrate/CAS-win/inject into
        # the resumed, dismissed-past agent.
        from daemon.services.midflight_qa import clear_question_pack_metadata

        clear_question_pack_metadata(manager, instance_id)
        manager.clear_question_pause_requested(instance_id)
        manager._deferred_question_pause.discard(instance_id)

        # Enqueue the fresh message BEFORE the cascade. The cascade
        # transitions the instance DB-only (PAUSED → RUNNING), so a
        # failed enqueue must never leave it RUNNING without a Task.
        # Keep the earlier question-state supersession mutations above
        # intact; this is deliberately the only ordering change here.
        try:
            enqueue_result = await manager.enqueue_message(
                instance_id=instance_id,
                message=message_text,
                source="api_gate_supersede",
            )
        except Exception as enqueue_err:
            logger.error(
                f"resume_instance: gate-supersession enqueue failed "
                f"for {instance_id[:8]}...: {enqueue_err}"
            )
            raise HTTPException(
                status_code=500,
                detail=(
                    "superseded question gate but failed to enqueue "
                    f"message: {enqueue_err}"
                ),
            ) from enqueue_err

        # Cascade-resume consumes the awaiting_answer handle (ResumeTurn
        # PAUSED → PENDING, clears suspension_reason). The plain message
        # must NOT go through ``resume_processing_job`` — that path would
        # route as answer_gate_existing_turn and re-create the defect.
        # The enqueue above is intentionally before this DB-only transition.
        #
        # C2/rider — the DELIBERATE-pause override: the cascade must not
        # flip a side-effect target that a LATER deliberate pause parked.
        # Mirrors the answer path (the exclusions are computed BEFORE the
        # cascade call).
        supersede_exclude_ids = await _deliberate_pause_exclusions(
            manager, instance_id, getattr(pending_pack, "id", None)
        )
        from daemon.services.question_pause_set import (
            resume_instance_cascade_with_exclusions,
        )

        cascade_result = await resume_instance_cascade_with_exclusions(
            manager, instance_id, supersede_exclude_ids
        )
        return {
            "resumed": True,
            "resumed_ids": cascade_result["resumed_ids"],
            "skipped_ids": cascade_result["skipped_ids"],
            "target_id": cascade_result.get("target_id", instance_id),
            "resume_results": {
                instance_id: {
                    "status": "enqueued_as_fresh_message",
                    "message_id": enqueue_result.message_id,
                    "job_id": enqueue_result.job_id,
                    "route": "api_gate_supersede",
                },
            },
            # Surfaced so the FE can distinguish gate-supersession from a
            # plain resume (different lifecycle implications).
            "gate_superseded": True,
        }

    # Resolve the target's resume handle FIRST (while its task is still
    # PAUSED), THEN cascade-resume. Same ordering invariant as the
    # answer / dismiss endpoints above: ``resume_processing_job`` calls
    # ``find_paused_or_cancellable_turn`` (which filters on PAUSED /
    # RUNNING). ``resume_instance_cascade`` transitions tasks
    # PAUSED → PENDING first, so calling it before the handle lookup
    # would return None and the manual user message would never be
    # injected.
    try:
        job_result = await manager.resume_processing_job(
            instance_id,
            message=message_text,
            silent=False,
        )
    except Exception as e:
        logger.warning(
            f"resume_instance: resume_processing_job failed for "
            f"{instance_id[:8]}...: {e}"
        )
        job_result = {"status": "error", "error": str(e)}
    if job_result is None:
        logger.debug(
            f"resume_instance: resume_processing_job returned None "
            f"for {instance_id[:8]}... (was IDLE/WAITING_CHILDREN)"
        )
        job_result = {"status": "no_active_job"}

    # Cascade resume (sets PAUSED→RUNNING for target + children). The
    # background resume task scheduled above survives this — the cascade
    # does NOT touch _graph_tasks or cancel in-flight tasks.
    #
    # DISPOSITION (C2/rider — the call-site audit): this is the PLAIN
    # resume endpoint — an explicit, unconditioned user instruction to
    # resume THIS instance. It carries NO question-lifecycle semantics
    # (no pack is resolved, no recorded set is released here), so the
    # deliberate-pause exclusion does NOT apply: the user asked for the
    # resume, and the later user action wins. The two question-
    # lifecycle paths in this file — the gate supersession and the
    # dismiss — DO thread the exclusions, because their cascade-resume
    # is a CONSEQUENCE of a question lifecycle rather than an explicit
    # resume command.
    result = await manager.resume_instance_cascade(instance_id)
    target_id = result.get("target_id", instance_id)

    # Resume processing jobs for non-target children (target was handled
    # above). Children resume silently from checkpoint — they were paused
    # as a side effect of the target's pause and don't need a new message.
    resume_results = {instance_id: job_result}
    for rid in result["resumed_ids"]:
        if rid == target_id:
            continue  # already handled above
        child_result = await manager.resume_processing_job(
            rid,
            message="resume",
            silent=True,
        )
        if child_result is None:
            logger.debug(
                f"No active PROCESSING job for instance {rid[:8]}... "
                f"(was IDLE/WAITING_CHILDREN)"
            )
            child_result = {"status": "no_active_job"}
        resume_results[rid] = child_result

    return {
        "resumed": True,
        "resumed_ids": result["resumed_ids"],
        "skipped_ids": result["skipped_ids"],
        "target_id": target_id,
        "resume_results": resume_results,
    }


# 6c. POST /instances/{instance_id}/watchover - Toggle watchover on/off
#
# Phase 3 / Watchover (2026-08-05). Toggles the per-instance
# ``watchover_enabled`` flag in ``instance_metadata`` JSONB via the
# full pause → context-build → flag-write → resume lifecycle
# (T3.5/T3.6). Follows the EXACT pattern of the pause/resume
# endpoints above (lines 578-659) for the write-paused gate + 404
# handling.
#
# Phase 1 descope (FR-27/TD-9): manager-internal authorization only.
# The project has no existing instance-session-ownership primitive
# (every authenticated caller is allowed to toggle any instance's
# watchover flag), so a full 403 cross-session rejection is deferred
# to a future phase.
#
# In-flight limitation (W-9, CR-3, LD-4 ACCEPTED):
#   Watchover activation does NOT guarantee interception of tool
#   calls that began executing BEFORE activation was requested.
#   ``pause_instance_cascade`` cancels the graph task but cannot
#   stop a tool already running in a worker thread (synchronous
#   tool threads are uncancellable). For maximum safety, activate
#   watchover BEFORE starting autonomous work, or pause manually
#   first.
@router.post("/{instance_id}/watchover", dependencies=[scope_required("instances:write")])
async def toggle_watchover(
    instance_id: str,
    body: WatchoverRequest,
    request: Request,
) -> dict:
    """Activate or deactivate watchover for the target instance.

    The activation path runs the full
    ``pause → quiescence-barrier → context-build → atomic-flag-write →
    resume`` lifecycle. The deactivation path runs the symmetric
    ``pause → clear-flag → resume`` sequence. Both paths emit a
    ``status_change`` SSE event (``watchover_active`` /
    ``watchover_inactive``) so the frontend can reflect the toggle.

    The post-activation resume pairs the cascade
    (``resume_instance_cascade``) with the graph re-trigger
    (``resume_processing_job``) so the watched instance is not
    left in ``RUNNING`` with no Task being processed (the
    "resume-doesn't-restart-graph" bug). The target instance
    receives ``body.resume_message`` (or ``"continue"`` when
    ``None``); cascade children resume silently with
    ``"resume"`` — mirroring the fan-out of ``POST /resume``,
    ``POST /answer``, and the PAUSED branch of
    ``POST /messages``.

    Phase 1 descope (FR-27/TD-9): manager-internal authorization only
    — every authenticated caller can toggle any instance's watchover
    flag. Full cross-session ownership check deferred to a future
    phase.

    In-flight limitation (W-9, CR-3, LD-4 ACCEPTED):
        Watchover activation does NOT guarantee interception of tool
        calls that began executing before activation was requested.
        For maximum safety, activate watchover before starting
        autonomous work, or pause manually first.

    Args:
        instance_id: Owning instance identifier (path param).
        body: :class:`WatchoverRequest` with ``enabled`` (required),
            ``requirement`` (optional), ``context`` (optional),
            ``resume_message`` (optional), ``next_command`` (optional,
            used only on the terminal-state activation path).
        request: FastAPI request — used to reach the manager from
            ``app.state``.

    Returns:
        ``{"watchover_enabled": bool, "instance_id": str}`` on
        success. On a not-found instance returns ``404`` with the
        standard ``ErrorResponse`` shape.

    Raises:
        HTTPException: 404 if the instance is unknown; 503 if writes
            are paused for a migration. Underlying lifecycle failures
            propagate to FastAPI as ``500`` (after rollback).
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(
            status_code=503,
            detail="Writes are paused for database migration",
        )

    # Confirm instance exists BEFORE attempting the lifecycle. The
    # helper mirrors the ``KeyError → 404`` translation every other
    # instance-scoped endpoint uses (M1).
    await _check_instance_exists(manager, instance_id)

    # Phase 4 / R-1 + pause-first hang fix: activation now includes a
    # builder LLM call that can take up to 300s (the
    # builder_timeout_seconds default) plus lifecycle steps for
    # pause / bounded-barrier / flag-write / resume. Wrap the
    # activation in ``asyncio.wait_for`` with a 330s ceiling so the
    # builder has 300s headroom + 30s for the lifecycle steps. The
    # activation lifecycle has its own rollback path; if we timeout
    # here the lifecycle may still be running in the background — the
    # rollback will clear the partial flags and resume the instance.
    # The 504 surfaces a clean error to the operator.
    _ACTIVATION_TIMEOUT_SECONDS = 330

    try:
        if body.enabled:
            # Thread ``resume_message`` through the activation
            # lifecycle so the watched instance receives the
            # operator-supplied message (or "continue" when None)
            # on the post-activation resume. The deactivation path
            # is a transition window, not a message-passing scenario,
            # so it does not accept a custom message and uses the
            # default "continue" / "resume" fan-out.
            #
            # ``next_command`` is threaded for the terminal-state
            # activation path: when the instance is NOT running the
            # service skips pause/resume and enqueues ``next_command``
            # as a fresh message so the watched instance picks it up
            # on its next dispatch. The service ignores
            # ``next_command`` when the instance is running (the
            # pause -> resume path uses ``resume_message`` instead).
            result = await asyncio.wait_for(
                manager.enable_watchover_lifecycle(
                    instance_id,
                    requirement=body.requirement,
                    user_context=body.context,
                    resume_message=body.resume_message,
                    next_command=body.next_command,
                ),
                timeout=_ACTIVATION_TIMEOUT_SECONDS,
            )
        else:
            result = await asyncio.wait_for(
                manager.disable_watchover_lifecycle(instance_id),
                timeout=_ACTIVATION_TIMEOUT_SECONDS,
            )
    except asyncio.TimeoutError:
        logger.warning(
            "instances.toggle_watchover(%s): lifecycle timed out after %ds",
            instance_id,
            _ACTIVATION_TIMEOUT_SECONDS,
        )
        raise HTTPException(
            status_code=504,
            detail=(
                f"Watchover lifecycle timed out after "
                f"{_ACTIVATION_TIMEOUT_SECONDS}s"
            ),
        )

    return {
        "watchover_enabled": result.get("watchover_enabled", body.enabled),
        "instance_id": instance_id,
    }


# 6b. POST /instances/{instance_id}/answer - Submit answers to a pending question pack
#
# Phase 2 / question-tool. Mirrors the PAUSED-branch fan-out from
# ``daemon/routers/messages.py:198-249`` (F10) because
# ``pause_instance_cascade`` cascades to children — the answer endpoint
# must mirror this fan-out. The target instance gets the formatted
# Q↔A HumanMessage; children resume silently from checkpoint.
@router.post("/{instance_id}/answer", dependencies=[scope_required("instances:write")])
async def answer_questions(
    instance_id: str,
    body: AnswerRequest,
    request: Request,
) -> dict:
    """Submit answers to a pending question pack; resume the instance cascade.

    Delegates to the shared ``answer_questions_via_instance`` helper
    (``daemon/routers/answer_helper.py`` — mid-flight QA channel,
    2026-09-21) so the instance-addressed FE-wizard surface and the
    job-addressed orchestrator surface share ONE implementation.

    The instance must have a pending question pack (set by the
    ``question`` tool before the graph paused). Stores the answers
    under the exactly-once CAS, emits a ``question_pack`` SSE event
    with ``status="answered"``, notifies job watchers
    (``answer_received``), then mirrors the PAUSED-branch resume
    fan-out: cascade-resumes target + all paused children; the target
    receives the formatted Q↔A HumanMessage (F7 compaction-safe echo);
    children resume silently from their checkpoint.

    Errors (shared helper contract — both answer surfaces inherit):

        * ``404`` if the instance is unknown to the manager.
        * ``404 NO_PENDING_QUESTION`` if no pack is pending.
        * ``410 QUESTION_PACK_LOST`` if the pack is gone post-restart.
        * ``400 QUESTION_PACK_MISMATCH`` on a stale ``question_pack_id``.
        * ``410 ANSWER_TARGET_TERMINAL`` for COMPLETED/TERMINATED askers.
        * ``200 {resume_route: "already_delivered"}`` when a duplicate
          answer loses the exactly-once CAS (idempotent no-op).
        * ``503`` if the daemon is in write-paused mode (migration).
    """
    from daemon.routers.answer_helper import answer_questions_via_instance

    manager = _get_manager(request)
    return await answer_questions_via_instance(
        manager=manager,
        instance_id=instance_id,
        answers=body.answers,
        question_pack_id=body.question_pack_id,
        live_hub=getattr(request.app.state, "live_hub", None),
        resume_message=body.resume_message,
    )


# 6c. GET /instances/{instance_id}/question - Get pending question pack
#
# Phase 2 / question-tool fallback query endpoint. Mirrors the
# ``GET /{instance_id}/injection`` endpoint in
# ``daemon/routers/messages.py``: lets the frontend reconcile a pending
# question pack after it missed the ``question_pack`` SSE event (mid-
# stream reconnect, dropped events during a long-lived connection, or
# a fresh tab that loaded before the SSE connect landed). Reads the
# same in-memory ``_packs`` dict that the ``question`` tool writes to
# and that the answer endpoint reads from. The absence of a pending
# pack is a valid steady state (IDLE / answered / cleared instances),
# so the endpoint returns ``question_pack=null`` rather than 404.
@router.get("/{instance_id}/question", dependencies=[scope_required("instances:read")])
async def get_pending_question(instance_id: str, request: Request) -> dict:
    """Return the pending question pack for ``instance_id``, if any.

    Response shape::

        {
            "instance_id": str,
            "question_pack": dict | None,
        }

    ``question_pack`` is the frozen :func:`pack_to_dict` payload
    (``status`` / ``created_at`` / ``questions`` / ``answers``) when
    a pack with ``status="pending"`` exists. It is ``null`` when no
    pack exists OR when the pack has already transitioned to
    ``"answered"`` — the frontend uses the null result to hide the
    question UI for instances that have moved past the pause.

    Errors:
        * ``404`` if the instance is unknown to the manager.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    # Lazy import keeps the service out of every other request that
    # doesn't need it (matches the answer endpoint convention above).
    from daemon.services.question_manager import pack_to_dict

    pack = manager._question_manager.get_question_pack(instance_id)
    return {
        "instance_id": instance_id,
        "question_pack": (
            pack_to_dict(pack)
            if pack is not None and pack.status == "pending"
            else None
        ),
    }


async def _deliberate_pause_exclusions(
    manager: "InstanceManager",
    instance_id: str,
    pack_id: str | None,
) -> list[str]:
    """The recorded instances a LATER DELIBERATE pause owns (C2/rider).

    The question-lifecycle paths (answer / dismiss / gate supersession)
    cascade-resume the asker's tree. The cascade flips every parked node
    to RUNNING and re-claims its suspended turn — so a side-effect
    target that a deliberate pause parked AFTER the question pause would
    be resumed by the cascade, before the recorded-set release could
    defer to the operator's park.

    This helper returns the ids the cascade must EXCLUDE. It is the
    same computation the answer path uses
    (``daemon/routers/answer_helper.py``) — fail-open: a probe failure
    yields an empty exclusion list (the pre-fix behaviour).
    """
    try:
        from daemon.services.question_pause_set import (
            deliberate_pause_exclusions,
        )

        return await deliberate_pause_exclusions(
            manager, instance_id, pack_id
        )
    except Exception as exc:  # noqa: BLE001 — fail-open
        logger.warning(
            f"deliberate-pause exclusion probe failed for "
            f"{instance_id[:8]}...: {type(exc).__name__}: {exc}"
        )
        return []


# 6d. POST /instances/{instance_id}/question/dismiss - Dismiss a pending
#     question pack without answering; resume the instance cascade.
#
# Mirrors ``answer_questions`` (6b) end-to-end but does NOT store answers
# — instead it drops the question state and unwinds the pause. The user
# intent is "I don't want to answer this; keep going without me". Like
# the answer endpoint, this route:
#   1. Validates the instance exists (uniform 404 contract).
#   2. Returns 404 if no question pack exists for the instance.
#   3. Emits a ``question_pack`` SSE event with ``status="dismissed"``
#      BEFORE the resume cascade — same F3 timing invariant.
#   4. Cascades resume to target + all paused children.
#
# The state unwinding sequence (clear pack → clear pause flag → discard
# deferred-pause marker) mirrors ``_cleanup_instance_state`` exactly
# (manager.py:2238-2245). The only difference is that we do NOT touch
# ``_graph_tasks`` / ``_pending_injections`` / ``_request_registry`` —
# the instance keeps running, just past the pause barrier.
@router.post("/{instance_id}/question/dismiss", dependencies=[scope_required("instances:write")])
async def dismiss_question(
    instance_id: str,
    request: Request,
) -> dict:
    """Dismiss a pending question pack without answering; resume cascade.

    The instance must have a question pack (set by the ``question`` tool
    before the graph paused). Clears the pack, drops the pause-requested
    flag, discards any deferred-pause marker, emits a ``question_pack``
    SSE event with ``status="dismissed"``, then mirrors the PAUSED-branch
    resume fan-out from ``answer_questions``: cascade-resumes target +
    all paused children, and for each resumed instance calls
    ``resume_processing_job`` — the target receives a HumanMessage
    indicating dismissal; children resume silently from their checkpoint.

    The implementation lives in
    ``daemon/services/instance_ops_service.py`` — the ``instance_ops``
    tool category calls the SAME service, so the HTTP surface and the
    tool surface cannot diverge. This handler only re-maps the service's
    typed errors onto the ``HTTPException`` envelopes the route has
    always raised.

    Errors:
        * ``404`` if the instance is unknown to the manager.
        * ``404`` if no question pack exists for the instance.
        * ``503`` if the daemon is in write-paused mode (migration).
    """
    manager = _get_manager(request)
    live_hub = getattr(request.app.state, "live_hub", None)
    try:
        return await dismiss_question_pack(
            manager, instance_id, live_hub=live_hub
        )
    except DismissWritePaused as exc:
        raise HTTPException(
            status_code=503,
            detail="Writes are paused for database migration",
        ) from exc
    except DismissInstanceNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_NOT_FOUND,
                message=exc.message,
            ).model_dump(),
        ) from exc
    except DismissNoPendingQuestion as exc:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.INSTANCE_NOT_FOUND,
                message=exc.message,
            ).model_dump(),
        ) from exc
    except DismissPackNotPending as exc:
        raise HTTPException(
            status_code=409,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=exc.message,
            ).model_dump(),
        ) from exc
    except DismissCascadeFailed as exc:
        raise HTTPException(
            status_code=500,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=exc.message,
            ).model_dump(),
        ) from exc


# 7. POST /instances/{instance_id}/stop - Deprecated: subtree pause
# B5 fix (pause-resume-terminate-tree-fix, phase3-plan Rev 2.1):
# ``/stop`` used to delegate to ``pause_instance`` which silently re-rooted
# the pause to the project root via ``pause_instance_cascade``'s
# whole-tree default. That made ``POST /instances/{mid}/stop`` pause the
# entire tree instead of the subtree rooted at ``mid`` — the B5 defect.
# The handler now bypasses ``pause_instance`` and calls
# ``pause_instance_cascade(instance_id, cascade_to_root=False)`` directly
# so the target subtree (the instance named in the path + its descendants)
# is what pauses. ``/pause`` keeps whole-tree semantics (default True) and
# is NOT modified. The 5 internal callers (instance_messaging ×2,
# watchover_service ×2, manager facade) keep the default True whole-tree
# behavior — see phase3-plan §Architect Flags AF-B5.
@router.post("/{instance_id}/stop", deprecated=True, dependencies=[scope_required("instances:write")])
async def stop_instance_deprecated(
    instance_id: str,
    request: Request,
) -> dict:
    """Deprecated: pauses the target instance and its descendants (subtree).

    Use ``POST /instances/{instance_id}/pause`` for whole-tree pause.
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Existence check mirrors ``pause_instance`` so the 404 path is
    # identical for both routes.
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

    # Subtree-only cascade: ``cascade_to_root=False`` skips the
    # ``repo.get_tree_root_id(instance_id)`` re-root, so only the target
    # subtree pauses. Same wrapper (``get_cascade_tree_ids``) honors
    # P1's ``ENSEMBLE_CASCADE_LINEAGE`` kill-switch.
    result = await manager.pause_instance_cascade(
        instance_id,
        cascade_to_root=False,
    )
    return {
        "paused": True,
        "paused_ids": result["paused_ids"],
        "skipped_ids": result["skipped_ids"],
    }


# 7. GET /instances/{instance_id}/messages - Get message history
@router.get("/{instance_id}/messages", dependencies=[scope_required("instances:read")])
async def get_messages(
    instance_id: str,
    request: Request,
) -> list[dict]:
    """Get message history for an instance.

    Response shape
    --------------

    Returns a ``list[dict]`` of serialized messages in chronological
    order. The list is composed of three segments:

    1. **Synthetic system message** (optional, ``is_synthetic=True``)

       When the manager can reconstruct the agent's full system prompt,
       a single ``role="system"`` entry is prepended so the frontend
       "View system message" toggle has something to display. Its
       ``message_id`` is ``"synthetic-system-<instance_id>"``.

    2. **Synthetic context messages** (optional, ``is_synthetic=True``)

       Per-turn context messages are inserted immediately BEFORE the
       most recent user message. Each entry carries:

       * ``is_synthetic=True``
       * ``context_kind`` — one of ``"project"``, ``"shared_context"``,
         ``"skills"`` (or another kind added in the future).
       * A stable ``message_id`` of the form
         ``"synthetic-context-<kind>-<instance_id>-<idx>"``.

       These messages are rebuilt ON-DEMAND from
       :func:`daemon.services.context_messages.assemble_context_messages`
       — they are not persisted in the LangGraph checkpoint and are
       never written back. The endpoint therefore stays strictly
       read-only. When the checkpoint already contains the context
       block (i.e. it was checkpointed on the first turn and survives
       via LangGraph's ``add_messages`` reducer), the synthetic rebuild
       is skipped to avoid duplicating every ``[SYSTEM CONTEXT]`` entry.

    3. **Persisted checkpoint messages** (always)

       Real Human / AI / System messages read from the LangGraph
       checkpoint, in their original order. Tool messages are skipped
       (they ride along inside the ``tool_calls`` field of their
       originating AIMessage).

    Existing API consumers see the same messages they always have.
    The synthetic entries are additive — both the synthetic system
    message and the synthetic context messages carry
    ``is_synthetic=True`` and the context messages also carry
    ``context_kind`` so the frontend can style them differently.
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

    # Get message history from LangGraph checkpoints
    return await manager.get_messages(instance_id)


# ---------------------------------------------------------------------------
# Slash-command subsystem (Phase 1 / WS-5 GET /commands/active — O12)
# ---------------------------------------------------------------------------
#
# Mounted UNCONDITIONALLY (architect §7 / O12, 2026-08-31): with
# ``slash_commands.enabled=false`` the endpoint still returns 200
# ``{exists:false}`` so the FE contract is invariant across config
# flips — no route-surface change when the subsystem is disabled.
# Auth mirrors GET /messages (R-17) — both endpoints share the same
# FastAPI app-level auth surface (no per-endpoint gates), so the
# caller parity is exact.


@router.get("/{instance_id}/commands/active", dependencies=[scope_required("instances:read")])
async def get_active_command(
    instance_id: str,
    request: Request,
) -> dict:
    """Return the active or recently-terminal command for ``instance_id``.

    Response shape (architect §7, O10 spec pin)::

        { "exists": false }
            OR
        { "exists": true, "command": CommandProgressEvent }

    The endpoint is the SSE-loss recovery mechanism: the FE polls it
    (~5s while the card is active and SSE is dead) to re-sync after
    reconnect or daemon restart. Daemon restart returns
    ``{exists:false}`` (in-memory registry lost by design, D-B8) and
    the FE clears the card silently.
    """
    manager = _get_manager(request)

    # Mirror GET /messages auth gates exactly — instance existence
    # 404s (R-17 / O12). The dispatcher is created in
    # ``__init__`` unconditionally, so we reach it via the facade.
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

    # Disabled flag → uniform 200 {exists:false} (O12 invariant).
    if not manager.command_dispatcher.enabled:
        return {"exists": False}

    ac = manager.command_dispatcher.get_for_endpoint(instance_id)
    if ac is None:
        return {"exists": False}

    # WS-5 CommandProgressEvent shape. ``elapsed_ms`` is computed from
    # the server clock (the FE's elapsed-timer source of truth) so the
    # timer survives reconnect.
    #
    # W-1.3 — the ``timestamp`` field is the stored ISO-8601 string
    # captured at ``update_phase`` / ``terminalize`` time. The schema
    # + SSE use ISO 8601 uniformly; the monotonic float (``last_event_at``)
    # stays internal for TTL computation only. Returning the ISO
    # string verbatim means the wire shape is stable across reconnects
    # and the SSE / GET endpoints agree.
    elapsed_ms = max(0, int((time.monotonic() - ac.started_at) * 1000))
    last_event_ms = max(0, int((time.monotonic() - ac.last_event_at) * 1000))
    event: dict[str, Any] = {
        "instance_id": ac.instance_id,
        "command_id": ac.command_id,
        "phase": ac.phase,
        "phase_seq": ac.phase_seq,
        "timestamp": ac.last_event_at_iso,
        "elapsed_ms": elapsed_ms,
        "last_event_elapsed_ms": last_event_ms,
    }
    if ac.detail is not None:
        event["detail"] = ac.detail
    return {"exists": True, "command": event}


# ---------------------------------------------------------------------------
# Todo list endpoints (read + comment annotation + graph edges)
# ---------------------------------------------------------------------------


async def _check_instance_exists(manager: Any, instance_id: str) -> None:
    """Raise 404 if the instance is unknown to the manager.

    Centralizes the ``KeyError → 404`` mapping that every instance-scoped
    endpoint performs; the todo endpoints below reuse this helper.
    """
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


async def _todo_call(fn, *args, **kwargs):
    """Run a sync ``manager._todo_manager.<op>`` off the event loop.

    Maps durable-store typed failures onto HTTP errors:
      * ``TodoStoreUnavailableError`` -> 503 SERVICE_UNAVAILABLE
      * ``TodoStoreConflictError``     -> 409 TODO_STORE_CONFLICT
    """
    from daemon.services.db_offload import offload as _offload
    from daemon.services.todo_store import (
        TodoStoreConflictError,
        TodoStoreUnavailableError,
    )

    try:
        return await _offload(fn, *args, **kwargs)
    except TodoStoreUnavailableError as e:
        raise HTTPException(
            status_code=503,
            detail=ErrorResponse(
                code=ErrorCodes.SERVICE_UNAVAILABLE,
                message=f"Todo store unavailable: {e}",
            ).model_dump(),
        )
    except TodoStoreConflictError as e:
        raise HTTPException(
            status_code=409,
            detail=ErrorResponse(
                code=ErrorCodes.TODO_STORE_CONFLICT,
                message=f"Todo store conflict: {e}",
            ).model_dump(),
        )


# 8. GET /instances/{instance_id}/todos - Get the instance's todo list
@router.get("/{instance_id}/todos", dependencies=[scope_required("instances:read")])
async def get_instance_todos(
    instance_id: str,
    request: Request,
) -> list[dict]:
    """Return the instance's full todo list as a JSON array.

    Each item shape (frozen Phase 1 schema — exactly seven keys):
        ``{
            "id": "n-a1b2c3d4",          # Stable node identity (n-prefixed)
            "index": 0,                  # Insertion-order position (preserved)
            "text": "...",               # Description
            "status": "pending|in_progress|done",
            "comment": "...",            # User annotation (may be empty)
            "next_ids": ["n-..."],       # Successor node IDs (may be [])
            "subtasks": [...]            # Sub-task checklist (each {id, text, status}); [] when none
        }``

    The response is the **augmented** graph view: each node carries its
    ``id`` and ``next_ids`` adjacency list, but the legacy ``index`` field
    is PRESERVED so old clients (Angular ``track item.index``) keep
    working without DOM teardown.

    Returns an empty list ``[]`` if the instance has no todo list (the
    underlying state is in-memory and ephemeral — a freshly-spawned
    instance has no list until the agent runs ``todo_create``).
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)
    return await _todo_call(manager._todo_manager.get_all, instance_id)


# 8a. GET /instances/{instance_id}/todos/graph - Structured {nodes, edges}
@router.get("/{instance_id}/todos/graph", dependencies=[scope_required("instances:read")])
async def get_instance_todo_graph(
    instance_id: str,
    request: Request,
) -> dict:
    """Return the instance's todo graph as ``{"nodes": [...], "edges": [...]}.

    Edges are derived from per-node ``next_ids`` adjacency lists and
    returned as ``{"from": str, "to": str}`` dicts — the same shape
    accepted by ``create_graph`` inputs. Each node dict conforms to the
    **frozen seven-key schema** (``id``, ``index``, ``text``, ``status``,
    ``comment``, ``next_ids``, ``subtasks``); the ``subtasks`` field is
    the per-node checklist of ``{id, text, status}`` dicts (``[]`` when
    no sub-tasks).

    Prefer this endpoint over ``GET /todos`` when the consumer needs
    explicit edge enumeration (e.g., graph rendering); for plain list
    rendering the augmented list endpoint above is sufficient.

    Returns ``{"nodes": [], "edges": []}`` if the instance has no todo
    list.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)
    return await _todo_call(manager._todo_manager.get_graph, instance_id)


# 8b. POST /instances/{instance_id}/todos/edges - Add a directed edge
#
# CRITICAL: this route is declared BEFORE the
# ``POST /{instance_id}/todos/{node_id}/comment`` catch-all so the
# literal segment ``edges`` is never captured by the ``{node_id}``
# path parameter. FastAPI's route matching is order-sensitive.
@router.post("/{instance_id}/todos/edges", dependencies=[scope_required("instances:write")])
async def add_todo_edge(
    instance_id: str,
    body: TodoEdgeRequest,
    request: Request,
) -> dict:
    """Add a directed edge ``from_id → to_id`` to the todo graph.

    Request body: ``{"from_id": str, "to_id": str}``.

    The edge is rejected if either node does not exist, if ``from_id``
    equals ``to_id`` (self-loop), or if adding the edge would create a
    cycle in the graph (DAG invariant). The endpoint returns the updated
    graph (``{"nodes": [...], "edges": [...]}``) on success and emits a
    ``todo_update`` SSE event so the frontend re-renders.

    Errors:
        * ``404`` if the instance is unknown to the manager.
        * ``400`` if either node is missing, ``from_id == to_id``, or
          adding the edge would introduce a cycle.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    result = await _todo_call(
        manager._todo_manager.add_edge, instance_id, body.from_id, body.to_id
    )
    if result is None:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=(
                    f"Cannot add edge {body.from_id} -> {body.to_id}: "
                    f"node(s) not found or edge would create a cycle"
                ),
            ).model_dump(),
        )

    # Best-effort SSE re-emit so the frontend re-renders. Mirrors the
    # ``_emit_update`` helper pattern in ``daemon.tools.todo_tools`` —
    # any hub failure is logged and swallowed so a transport hiccup
    # never blocks the write.
    live_hub = getattr(request.app.state, "live_hub", None)
    if live_hub is not None:
        try:
            await live_hub.stream_todo_update(
                instance_id,
                await _todo_call(manager._todo_manager.get_all, instance_id),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"todo SSE emission failed for add_edge on "
                f"instance {instance_id} ({body.from_id} -> {body.to_id}): {e}"
            )

    return result


# 8c. DELETE /instances/{instance_id}/todos/edges - Remove a directed edge
@router.delete("/{instance_id}/todos/edges", dependencies=[scope_required("instances:write")])
async def remove_todo_edge(
    instance_id: str,
    body: TodoEdgeRequest,
    request: Request,
) -> dict:
    """Remove a directed edge ``from_id → to_id`` from the todo graph.

    Request body: ``{"from_id": str, "to_id": str}``.

    Returns the updated graph (``{"nodes": [...], "edges": [...]}``) on
    success and emits a ``todo_update`` SSE event so the frontend
    re-renders. Removing a non-existent edge is a no-op-miss reported as
    ``404``.

    Errors:
        * ``404`` if the instance is unknown to the manager, either
          node is missing, or the edge does not exist.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    result = await _todo_call(
        manager._todo_manager.remove_edge, instance_id, body.from_id, body.to_id
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.TODO_NOT_FOUND,
                message=(
                    f"Edge {body.from_id} -> {body.to_id} not found "
                    f"for instance {instance_id}"
                ),
            ).model_dump(),
        )

    # Best-effort SSE re-emit (same pattern as add_todo_edge above).
    live_hub = getattr(request.app.state, "live_hub", None)
    if live_hub is not None:
        try:
            await live_hub.stream_todo_update(
                instance_id,
                await _todo_call(manager._todo_manager.get_all, instance_id),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"todo SSE emission failed for remove_edge on "
                f"instance {instance_id} ({body.from_id} -> {body.to_id}): {e}"
            )

    return result


# 8d. POST /instances/{instance_id}/todos/{node_id}/subtasks - Add a sub-task
#
# Declared BEFORE the ``/todos/{node_id}/comment`` catch-all so FastAPI's
# order-sensitive matcher prefers this literal ``subtasks`` segment.
@router.post("/{instance_id}/todos/{node_id}/subtasks", dependencies=[scope_required("instances:write")])
async def add_todo_subtask(
    instance_id: str,
    node_id: str,
    body: TodoSubtaskCreateRequest,
    request: Request,
) -> dict:
    """Append a sub-task to the checklist of ``node_id``.

    Request body: ``{"text": "..."}``. ``text`` is required, non-empty,
    and capped at 500 characters (enforced by Pydantic). The sub-task ID
    is auto-generated (``s-`` + 8 hex chars) — clients do not supply it.
    New sub-tasks always start in ``"pending"`` state.

    Returns ``{"todos": [...], "reminder": str}`` on success (pass-through
    from the manager) and emits a ``todo_update`` SSE event so the
    frontend re-renders the checklist.

    Errors:
        * ``404`` if the instance is unknown to the manager.
        * ``404`` if ``node_id`` does not reference an existing node.
        * ``422`` (auto from Pydantic) if ``text`` is empty or
          exceeds 500 characters.
        * ``400`` if the parent node already has
          :data:`MAX_SUBTASKS_PER_NODE` sub-tasks
          (i.e. the per-node cap is exceeded).
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    try:
        result = await _todo_call(
            manager._todo_manager.add_subtask, instance_id, node_id, body.text
        )
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=str(e),
            ).model_dump(),
        )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.TODO_NOT_FOUND,
                message=f"Todo node {node_id!r} not found",
            ).model_dump(),
        )

    # Best-effort SSE re-emit (same pattern as add_todo_edge above).
    live_hub = getattr(request.app.state, "live_hub", None)
    if live_hub is not None:
        try:
            await live_hub.stream_todo_update(
                instance_id,
                await _todo_call(manager._todo_manager.get_all, instance_id),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"todo SSE emission failed for add_subtask on "
                f"instance {instance_id} node {node_id}: {e}"
            )

    return result


# 8e. PATCH /instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} - Update sub-task
#
# Declared BEFORE the ``/todos/{node_id}/comment`` catch-all so FastAPI's
# order-sensitive matcher treats ``subtasks`` as a literal segment, not
# a ``node_id`` value.
@router.patch("/{instance_id}/todos/{node_id}/subtasks/{subtask_id}", dependencies=[scope_required("instances:write")])
async def update_todo_subtask(
    instance_id: str,
    node_id: str,
    subtask_id: str,
    body: TodoSubtaskUpdateRequest,
    request: Request,
) -> dict:
    """Update a sub-task's status, with optional parent auto-completion.

    Request body: ``{"status": "...", "auto_complete": bool}``. ``status``
    is normalized (lowercase + stripped); valid values normalize to
    ``"pending"`` or ``"done"`` only — ``"in_progress"`` and its aliases
    are rejected with ``400`` because sub-tasks are a strictly binary
    checklist.

    When ``auto_complete=True`` and all sub-tasks on the parent node
    are ``"done"`` AND the parent is not already ``"done"``, the parent
    is auto-completed (the response's ``auto_completed`` flag is set to
    ``True``). A node with zero sub-tasks is never auto-completed on
    this path (vacuous-truth guard — see manager).

    Returns ``{"todos": [...], "reminder": str, "auto_completed": bool}``
    on success (pass-through from the manager) and emits a ``todo_update``
    SSE event.

    Errors:
        * ``404`` if the instance is unknown to the manager.
        * ``404`` if ``node_id`` or ``subtask_id`` does not exist.
        * ``400`` if ``status`` does not normalize to ``"pending"`` or
          ``"done"``.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    # Normalize status: lowercase + strip. Reject anything that doesn't
    # normalize cleanly to the binary set.
    normalized = body.status.strip().lower()
    if normalized not in ("pending", "done"):
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=(
                    f"Invalid sub-task status {body.status!r}: must be "
                    f"'pending' or 'done' (in_progress is not allowed for "
                    f"sub-tasks)"
                ),
            ).model_dump(),
        )

    result = await _todo_call(
        manager._todo_manager.update_subtask,
        instance_id, node_id, subtask_id, normalized, body.auto_complete,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.TODO_NOT_FOUND,
                message=(
                    f"Sub-task {subtask_id!r} not found for node "
                    f"{node_id!r} on instance {instance_id}"
                ),
            ).model_dump(),
        )

    # Best-effort SSE re-emit (same pattern as add_todo_edge above).
    live_hub = getattr(request.app.state, "live_hub", None)
    if live_hub is not None:
        try:
            await live_hub.stream_todo_update(
                instance_id,
                await _todo_call(manager._todo_manager.get_all, instance_id),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"todo SSE emission failed for update_subtask on "
                f"instance {instance_id} node {node_id} subtask "
                f"{subtask_id}: {e}"
            )

    return result


# 8f. DELETE /instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} - Remove sub-task
#
# Declared BEFORE the ``/todos/{node_id}/comment`` catch-all so FastAPI's
# order-sensitive matcher treats ``subtasks`` as a literal segment.
@router.delete("/{instance_id}/todos/{node_id}/subtasks/{subtask_id}", dependencies=[scope_required("instances:write")])
async def remove_todo_subtask(
    instance_id: str,
    node_id: str,
    subtask_id: str,
    request: Request,
) -> dict:
    """Remove a sub-task from a node's checklist.

    Returns ``{"todos": [...], "reminder": str}`` on success (pass-
    through from the manager) and emits a ``todo_update`` SSE event so
    the frontend re-renders the checklist without the removed item.

    Errors:
        * ``404`` if the instance is unknown to the manager.
        * ``404`` if ``node_id`` or ``subtask_id`` does not exist.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    result = await _todo_call(
        manager._todo_manager.remove_subtask, instance_id, node_id, subtask_id
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.TODO_NOT_FOUND,
                message=(
                    f"Sub-task {subtask_id!r} not found for node "
                    f"{node_id!r} on instance {instance_id}"
                ),
            ).model_dump(),
        )

    # Best-effort SSE re-emit (same pattern as add_todo_edge above).
    live_hub = getattr(request.app.state, "live_hub", None)
    if live_hub is not None:
        try:
            await live_hub.stream_todo_update(
                instance_id,
                await _todo_call(manager._todo_manager.get_all, instance_id),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"todo SSE emission failed for remove_subtask on "
                f"instance {instance_id} node {node_id} subtask "
                f"{subtask_id}: {e}"
            )

    return result


# 9. POST /instances/{instance_id}/todos/{node_id}/comment - Annotate a todo node
#
# Declared AFTER the literal ``/todos/edges`` routes so the static
# ``edges`` segment is matched first by FastAPI's order-sensitive route
# matcher.
@router.post("/{instance_id}/todos/{node_id}/comment", dependencies=[scope_required("instances:write")])
async def set_todo_comment(
    instance_id: str,
    node_id: str,
    body: TodoCommentRequest,
    request: Request,
) -> dict:
    """Set a comment on a todo node identified by ``node_id``.

    ``node_id`` may be either:
        * A **node ID** (e.g., ``"n-a1b2c3d4"``) — the preferred form.
          Generated node IDs are always ``n-`` prefixed and therefore
          never all-numeric, so they never collide with the legacy
          numeric-index path.
        * A **numeric index** (e.g., ``"0"``) — resolved to the Nth
          node by insertion order. Preserved for backward compatibility
          with the pre-Phase-3 contract.

    Detection is automatic via ``node_id.isdigit()`` — no client opt-in
    required.

    Request body: ``{"comment": "user comment text"}``. Empty / missing
    ``comment`` is treated as an empty string (clears any prior comment).

    The endpoint emits a ``todo_update`` SSE event after the mutation so
    any connected frontend re-renders the annotated list immediately.
    SSE emission is best-effort: a hub failure does not roll back the
    comment.

    Errors:
        * ``400`` if the supplied ``comment`` exceeds :data:`MAX_COMMENT_LENGTH`
          characters. We enforce this explicitly here (rather than relying on
          Pydantic's auto-422) so the API returns a uniform error shape.
        * ``404`` if ``node_id`` does not reference an existing node on
          the instance's todo list.

    Returns:
        The updated node dict on success.
    """
    manager = _get_manager(request)
    await _check_instance_exists(manager, instance_id)

    # Explicit length guard — returns 400 (not Pydantic's default 422) for
    # uniform error shape with the rest of the API. The same limit is also
    # enforced inside ``TodoManager.set_comment`` (ValueError) as defense in
    # depth, but at that layer it would surface as a generic 500-equivalent.
    if len(body.comment) > MAX_COMMENT_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=(
                    f"Comment exceeds maximum length of "
                    f"{MAX_COMMENT_LENGTH} characters"
                ),
            ).model_dump(),
        )

    try:
        if node_id.isdigit():
            # Backward-compat: treat all-numeric path param as insertion-
            # order index. Generated node IDs are ``n-`` prefixed and
            # therefore never all-numeric, so there is no collision risk.
            updated = await _todo_call(
                manager._todo_manager.set_comment_by_index,
                instance_id, int(node_id), body.comment,
            )
        else:
            updated = await _todo_call(
                manager._todo_manager.set_comment,
                instance_id, node_id, body.comment,
            )
    except ValueError as e:
        # node_id/index out of range OR instance has no todo list yet.
        # We return 404 because the *addressed resource* (the todo node
        # identified by ``node_id``) does not exist — the URL points to
        # a non-existent node, not to an otherwise-valid endpoint whose
        # payload is malformed. This matches standard REST semantics: a
        # missing addressed resource is a 404.
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.TODO_NOT_FOUND,
                message=f"Todo node {node_id!r} not found",
            ).model_dump(),
        ) from e

    # Best-effort SSE re-emit so the frontend re-renders. Mirrors the
    # ``_emit_update`` helper pattern in ``daemon.tools.todo_tools`` —
    # any hub failure is logged and swallowed so a transport hiccup
    # never blocks the write.
    live_hub = getattr(request.app.state, "live_hub", None)
    if live_hub is not None:
        try:
            await live_hub.stream_todo_update(
                instance_id,
                await _todo_call(manager._todo_manager.get_all, instance_id),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"todo SSE emission failed for comment on "
                f"instance {instance_id} node {node_id}: {e}"
            )

    return updated


# ---------------------------------------------------------------------------
# Instance UI preferences (pin + color tag) — separate table
# ``instance_ui_prefs``; merge with ``GET /instances`` happens at this
# router (the instances table itself stays insulated — see
# :mod:`daemon.repositories.instance_ui_prefs`).
# ---------------------------------------------------------------------------


@router.put("/{instance_id}/ui-prefs", response_model=InstanceUiPrefsResponse, dependencies=[scope_required("instances:write")])
async def set_instance_ui_prefs(
    instance_id: str,
    body: InstanceUiPrefsUpdateRequest,
    request: Request,
) -> InstanceUiPrefsResponse:
    """Set or replace UI-only preferences for an instance.

    Request body: ``{"pinned": bool|null, "color_tag": str|null,
    "icon_tag": str|null}``. All fields are optional. Omitting
    ``color_tag`` / ``icon_tag`` leaves that value unchanged, explicit
    ``null`` clears it, and a string sets or replaces it.

    The ``pinned_at`` timestamp is managed by the repo: setting
    ``pinned=true`` stamps it; setting ``pinned=false`` clears it;
    omitting / ``null``-ing ``pinned`` leaves it unchanged.

    Errors:
        * ``404`` if the instance is unknown to the manager.
        * ``503`` if the daemon is in write-paused mode (migration).
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(
            status_code=503,
            detail="Writes are paused for database migration",
        )

    await _check_instance_exists(manager, instance_id)

    fields_set = body.model_fields_set
    clear_color = "color_tag" in fields_set and body.color_tag is None
    clear_icon = "icon_tag" in fields_set and body.icon_tag is None
    prefs = manager._instance_ui_prefs_repo.upsert(
        instance_id,
        pinned=body.pinned,
        color_tag=body.color_tag,
        clear_color_tag=clear_color,
        icon_tag=body.icon_tag,
        clear_icon_tag=clear_icon,
    )
    return InstanceUiPrefsResponse(
        instance_id=prefs.instance_id,
        pinned=prefs.pinned,
        pinned_at=(
            parse_utc_datetime(prefs.pinned_at) if prefs.pinned_at else None
        ),
        color_tag=prefs.color_tag,
        icon_tag=prefs.icon_tag,
    )


@router.delete("/{instance_id}/ui-prefs", dependencies=[scope_required("instances:write")])
async def delete_instance_ui_prefs(
    instance_id: str,
    request: Request,
) -> dict:
    """Delete UI-only preferences for an instance. Idempotent.

    Returns ``{"deleted": bool}`` indicating whether a row was
    removed (always ``true`` on success, ``false`` when no prefs row
    existed). The instance itself is NOT deleted — only the UI prefs
    row.

    Errors:
        * ``503`` if the daemon is in write-paused mode (migration).
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(
            status_code=503,
            detail="Writes are paused for database migration",
        )

    deleted = manager._instance_ui_prefs_repo.delete(instance_id)
    return {"deleted": deleted}
