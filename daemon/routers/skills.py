"""REST API router for skill management — Phase 6 of the Skill Evolution System.

Phase 6 of the Skill Evolution System. Mounted under
``/api/skills`` (see :mod:`daemon.routers.__init__`) and exposes the
four Phase 2 services plus the trigger repository over HTTP:

* :class:`~daemon.services.skill_store_service.SkillStoreService` —
  skill CRUD + lineage bundle (``view_skill``).
* :class:`~daemon.services.skill_search_service.SkillSearchService` —
  BM25 + embedding re-rank + LLM selection.
* :class:`~daemon.services.skill_metrics_service.SkillMetricsService` —
  feedback recording + per-skill stats.
* :class:`~daemon.services.skill_evolution_service.SkillEvolutionService` —
  bundled skill/stats/A-B-test view + A/B test resolution.
* :class:`~daemon.services.skill_job_dispatcher.SkillJobDispatcher` —
  dispatches ``FIX`` evolution jobs to the skill-keeper agent.
* :class:`~daemon.repositories.skill.SkillTriggerRepository` —
  declarative condition → action rules.

DI conventions (matches :mod:`daemon.routers.jobs_crud` and
:mod:`daemon.routers.work`):

* The four Phase 2 services are wired via
  :func:`daemon.utils.create_service_dependency` so the accessors
  raise HTTP 503 ("service not initialized") when called before
  startup completes.
* The trigger repository and the job dispatcher use the
  module-level singleton + setter + ``_require_*`` access pattern
  — same shape as :mod:`daemon.routers.work` — because the
  ``create_service_dependency`` factory does not cover classes
  that take their own constructor arguments.

Response shape conventions (Phase 6 polish):

* Skill endpoints (``POST``, ``GET``, ``PUT``, ``DELETE``,
  ``/share``, ``/deactivate``, ``/fix``) return **skill objects
  directly** — no ``{"skill": …}`` envelope. Matches the
  ``/api/work`` list pattern (``GET /api/work`` returns a bare
  list, every record a flat dict) and the ``JobResponse``
  single-resource pattern. The legacy envelope caused the Skills
  page to compute ``NaN%`` for the success-rate chip because the
  front-end ``SkillService.get`` returned ``undefined`` for
  ``response.skill`` when the server omitted the wrapper.
* ``GET /api/skills/{id}`` is the canonical "skill detail"
  endpoint — it returns the full skill record **plus** the
  ``lineage`` and ``metrics`` sub-payloads inline so the detail
  page can render in one round-trip instead of three.
* ``GET /api/skills/{id}/metrics`` returns the
  :class:`~daemon.services.skill_metrics_service.SkillMetricsService.get_skill_stats`
  shape directly (no ``{"stats": …}`` envelope). The endpoint
  returns a zero-stat dict (HTTP 200) when the skill is missing
  so the front-end can render an empty analytics card without
  having to special-case a 404 — the metric endpoint is
  intentionally non-fatal for the detail page's call.
* ``GET /api/skills/{id}/lineage`` returns the
  :class:`~daemon.models.skill.SkillLineage` shape directly
  (``{parents, children, generation, origin, skill_id}``) so
  the detail page can render the lineage panel without an
  intermediate unwrap step. The previous shape
  ``{"skill_id", "lineage": {"skill", "lineage": {…}}}`` was a
  double-nest that no caller actually used.
* ``POST /api/skills/{id}/ab-test/resolve`` returns the
  resolution dict from
  :meth:`~daemon.services.skill_evolution_service.SkillEvolutionService.check_ab_test_resolution`
  directly (already flat — no change).
* ``POST /api/skills/{id}/feedback`` returns
  ``{"recorded": bool}`` — the only envelope in the file and
  intentionally preserved because it is the public signal the
  caller uses to decide whether the feedback stuck.

Error-handling conventions:

* :class:`ValueError` raised by the evolution / dispatcher services
  maps to HTTP 400 with ``{"error": str(e)}``.
* Any other exception is logged via :func:`logger.exception` and
  re-raised as HTTP 500 with
  ``{"error": "Internal error", "message": str(e)}``.
* Missing resources (``get`` returns ``None``) map to HTTP 404.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from daemon.services.skill_job_dispatcher import (
    SkillFixBurstCapRefused,
    SkillJobDispatcher,
    SkillNonServableTargetRefused,
)
from daemon.services.project_skill_source.model import ADDRESS_PREFIX
from daemon.services.skill_store_service import SkillStoreService
from daemon.services.skill_search_service import SkillSearchService
from daemon.services.skill_metrics_service import SkillMetricsService
from daemon.services.skill_evolution_service import SkillEvolutionService
from daemon.repositories.skill import (
    ActiveSkillConflictError,
    SkillTriggerRepository,
    SkillUsageRepository,
)
from daemon.utils import (
    create_service_dependency,
    raise_service_unavailable,
)

from .skill_schemas import (
    SkillCreateRequest,
    SkillFeedbackRequest,
    SkillFixRequest,
    SkillSearchRequest,
    SkillUpdateRequest,
    TriggerCreateRequest,
    TriggerUpdateRequest,
)

if TYPE_CHECKING:
    from daemon.services.skill_store_service import SkillStoreService
    from daemon.services.skill_search_service import SkillSearchService
    from daemon.services.skill_metrics_service import SkillMetricsService
    from daemon.services.skill_evolution_service import SkillEvolutionService
    from daemon.repositories.skill import SkillUsageRepository

logger = logging.getLogger(__name__)

# Router mounted under ``/api`` by ``daemon/api.py`` (another agent
# wires the include_router / set_*_calls). Public URL prefix is
# ``/api/skills`` for the resource endpoints and
# ``/api/skills/triggers`` (relative) for the trigger sub-resource.
router = APIRouter(prefix="/skills", tags=["skills"])


# ============================================================
# Service DI accessors
# ============================================================
# The four Phase 2 services are routed through
# ``create_service_dependency`` so missing initialization surfaces
# as HTTP 503 (the standard "service not initialized" response —
# see ``daemon/routers/jobs_crud.py:34-35`` and ``daemon/utils.py``).


get_store = create_service_dependency(SkillStoreService)
get_search = create_service_dependency(SkillSearchService)
get_metrics = create_service_dependency(SkillMetricsService)
get_evolution = create_service_dependency(SkillEvolutionService)


# ============================================================
# Trigger repository + job dispatcher (manual wiring)
# ============================================================
# These two collaborators take constructor arguments and don't
# fit the ``create_service_dependency`` shape. The pattern mirrors
# ``daemon/routers/work.py``: module-level ``_foo`` global + a
# ``set_foo(...)`` setter for the startup wiring + a private
# ``_require_foo()`` accessor that raises 503 if the global is
# unset. The trigger repo and dispatcher both need this — the
# router uses the trigger repo directly (no service layer in
# between), and the dispatcher is wired explicitly because its
# constructor needs the JobQueueService + queue repo.


_skill_trigger_repo: SkillTriggerRepository | None = None
_skill_job_dispatcher: SkillJobDispatcher | None = None
_skill_usage_repo: SkillUsageRepository | None = None


def set_skill_trigger_repo(repo: SkillTriggerRepository) -> None:
    """Inject the :class:`SkillTriggerRepository` singleton.

    Called from ``daemon/api.py`` lifespan startup after the engine
    factory has constructed the repo. Idempotent — calling more
    than once replaces the previously-set instance.

    Args:
        repo: The SkillTriggerRepository bound to the project
            engine.
    """
    global _skill_trigger_repo
    _skill_trigger_repo = repo


def set_skill_job_dispatcher(dispatcher: SkillJobDispatcher) -> None:
    """Inject the :class:`SkillJobDispatcher` singleton.

    Called from ``daemon/api.py`` lifespan startup after the
    dispatcher is constructed. Idempotent.

    Args:
        dispatcher: The SkillJobDispatcher singleton wired into
            the daemon's job queue + skill-keeper agent.
    """
    global _skill_job_dispatcher
    _skill_job_dispatcher = dispatcher


def set_skill_usage_repo(repo: SkillUsageRepository) -> None:
    """Inject the :class:`SkillUsageRepository` singleton.

    Called from ``daemon/api.py`` lifespan startup after the engine
    factory has constructed the repo. Idempotent — calling more
    than once replaces the previously-set instance.

    Args:
        repo: The SkillUsageRepository bound to the project
            engine.
    """
    global _skill_usage_repo
    _skill_usage_repo = repo


def _get_skill_trigger_repo() -> SkillTriggerRepository:
    """Return the wired-in SkillTriggerRepository, else 503.

    Returns:
        The SkillTriggerRepository instance.

    Raises:
        HTTPException: 503 if :func:`set_skill_trigger_repo` was
            not called during app startup.
    """
    if _skill_trigger_repo is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "Service not initialized",
                "message": "SkillTriggerRepository not initialized",
            },
        )
    return _skill_trigger_repo


def _require_skill_dispatcher() -> SkillJobDispatcher:
    """Return the wired-in SkillJobDispatcher, else 503.

    Returns:
        The SkillJobDispatcher instance.

    Raises:
        HTTPException: 503 if :func:`set_skill_job_dispatcher`
            was not called during app startup.
    """
    if _skill_job_dispatcher is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "Service not initialized",
                "message": "SkillJobDispatcher not initialized",
            },
        )
    return _skill_job_dispatcher


def _get_skill_usage_repo() -> SkillUsageRepository:
    """Return the wired-in SkillUsageRepository, else 503.

    Used by ``GET /api/skills/{id}/usage-records`` to load the
    per-skill usage history rows. Same DI shape as
    :func:`_get_skill_trigger_repo` — module-level global +
    setter + accessor that raises 503 if the global is unset.

    Returns:
        The SkillUsageRepository instance.

    Raises:
        HTTPException: 503 if :func:`set_skill_usage_repo` was
            not called during app startup.
    """
    if _skill_usage_repo is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "Service not initialized",
                "message": "SkillUsageRepository not initialized",
            },
        )
    return _skill_usage_repo


# ============================================================
# Serialization helpers
# ============================================================


def _skill_to_dict(skill: Any) -> dict[str, Any] | None:
    """Project a skill SQLModel / dict to a JSON-safe dict.

    Handles the three shapes the store service can hand back:

    1. ``Skill.to_dict()`` already called (rare — the store keeps
       the SQLModel around): returns the dict as-is.
    2. A SQLModel instance: falls back to column iteration via
       ``__table__.columns`` so test mocks without ``to_dict``
       don't crash the response shape.
    3. ``None`` for ``get_skill`` misses — propagated as ``None``
       so the calling route can return 404.

    Args:
        skill: Skill row, dict, or ``None``.

    Returns:
        JSON-safe dict, or ``None`` if ``skill`` was ``None``.
    """
    if skill is None:
        return None
    if hasattr(skill, "to_dict"):
        return skill.to_dict()
    if isinstance(skill, dict):
        return skill
    # SQLModel fallback — iterate declared columns.
    return {c.name: getattr(skill, c.name) for c in skill.__table__.columns}


def _flatten_lineage_view(bundle: dict | None, skill_id: str) -> dict[str, Any]:
    """Project ``view_skill`` into the flat :class:`SkillLineage` shape.

    The ``view_skill`` bundle returns
    ``{"skill": <metadata>, "lineage": {"parents": [...], "children": [...]}}``
    where each parent / child row carries the full lineage edge
    metadata (``parent_skill_id``, ``child_skill_id``,
    ``generation_delta``, etc.). The lineage endpoint reuses the
    bundle but strips the meta-only skill body, then projects the
    two edge lists at the top level so the front-end can render
    the lineage panel without an unwrap step.

    The result matches :class:`daemon.models.skill.SkillLineage`:
    ``{skill_id, parents, children, generation, origin}``.

    The function does NOT enrich entries with the related Skill's
    metadata — that's a separate concern handled by
    :func:`_enrich_lineage_entries`, called by the lineage
    endpoint after this projection. Keeping the two steps separate
    means the projection remains a pure function (trivially
    testable) and the enrichment can be opted in/out per request.

    Args:
        bundle: The ``view_skill`` payload (``{"skill": …,
            "lineage": …}``), or ``None`` if the skill is missing.
        skill_id: The skill id — used as a top-level key so the
            caller doesn't have to fish it out of the URL.

    Returns:
        Flat ``SkillLineage`` shape with ``content`` stripped
        from each parent / child row.
    """
    skill: Any = bundle.get("skill") if isinstance(bundle, dict) else None
    lineage = bundle.get("lineage") if isinstance(bundle, dict) else None
    parents_raw: list[Any] = (lineage or {}).get("parents") or []
    children_raw: list[Any] = (lineage or {}).get("children") or []

    def _strip(row: Any) -> Any:
        if isinstance(row, dict):
            return {k: v for k, v in row.items() if k != "content"}
        return row

    generation = 0
    origin = "imported"
    if isinstance(skill, dict):
        generation = int(skill.get("generation") or 0)
        origin = skill.get("lineage_origin") or "imported"

    return {
        "skill_id": skill_id,
        "generation": generation,
        "origin": origin,
        "parents": [_strip(p) for p in parents_raw],
        "children": [_strip(c) for c in children_raw],
    }


async def _enrich_lineage_entries(
    entries: list[Any],
    related_id_key: str,
    skill_lookup: Any,
) -> list[Any]:
    """Merge Skill metadata + edge fields for each lineage entry.

    Each entry in ``entries`` is the ``SkillLineage.to_dict()``
    row produced by :func:`_flatten_lineage_view` — it carries
    edge-only fields (``skill_id``, ``parent_skill_id``,
    ``change_summary``, ``content_diff``, ``created_at``). For a
    given entry the related Skill's primary key is one of those
    fields depending on which side of the edge we're rendering:

    * ``"parent_skill_id"`` for the ``parents`` list (each edge
      points from the central skill into its ancestor; the
      ancestor's id is on ``parent_skill_id``).
    * ``"skill_id"`` for the ``children`` list (each edge points
      from the central skill out to a descendant; the
      descendant's id is on ``skill_id``).

    The enrichment loads the related Skill via ``skill_lookup``
    (a :class:`SkillStoreService` instance — its async
    ``get_skill(id)`` method handles missing rows by returning
    ``None``) and merges ``Skill.to_dict()`` with the edge's
    ``change_summary`` / ``content_diff``. ``content`` is dropped
    so the lineage payload stays compact.

    Best-effort: a missing related Skill (deleted / orphaned edge)
    falls back to the stripped edge dict so the response shape
    never explodes because of an FK cascade.

    Args:
        entries: Lineage edge dicts from
            :func:`_flatten_lineage_view`.
        related_id_key: Which key on the edge holds the related
            Skill's id (``"parent_skill_id"`` or ``"skill_id"``).
        skill_lookup: Object exposing ``async get_skill(id)``.
            Typically the :class:`SkillStoreService` instance.

    Returns:
        A new list with each entry replaced by the merged
        ``{...skill_fields, change_summary, content_diff}`` dict.
        Non-dict entries are passed through untouched so the
        function is safe against test mocks that hand back raw
        SQLModel objects instead of dicts.
    """
    enriched: list[Any] = []
    for entry in entries:
        if not isinstance(entry, dict):
            enriched.append(entry)
            continue
        related_id = entry.get(related_id_key)
        if not related_id:
            # Malformed edge (no related-skill pointer) — keep
            # the stripped dict so the row still surfaces.
            enriched.append({k: v for k, v in entry.items() if k != "content"})
            continue
        skill: Any = None
        try:
            skill = await skill_lookup.get_skill(related_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[SkillsRouter] lineage enrichment lookup failed for "
                "related_id=%s: %s",
                related_id,
                exc,
            )
            skill = None
        if skill is None:
            enriched.append({k: v for k, v in entry.items() if k != "content"})
            continue
        merged = _skill_to_dict(skill) or {}
        # Strip content so the lineage payload stays compact.
        merged.pop("content", None)
        # Preserve the edge-level identifiers so callers can
        # still read ``parent_skill_id`` / ``skill_id`` off a
        # lineage entry — backward-compatible with the
        # pre-enrichment shape. ``change_summary`` /
        # ``content_diff`` are appended last so they win on key
        # collision (none expected — edge-only columns are
        # exactly these two).
        merged[related_id_key] = related_id
        merged["change_summary"] = entry.get("change_summary", "")
        merged["content_diff"] = entry.get("content_diff", "")
        # ``created_at`` on the edge row can differ from the
        # skill's own ``created_at`` (the edge is recorded at
        # evolution time, the skill at import time). Surface the
        # edge timestamp under a dedicated key so the FE can show
        # "this edge was created at" without overwriting the
        # skill's own ``created_at``.
        if "created_at" in entry:
            merged["edge_created_at"] = entry["created_at"]
        enriched.append(merged)
    return enriched


def _trigger_to_dict(trigger: Any) -> dict[str, Any] | None:
    """Project a trigger SQLModel / dict to a JSON-safe dict.

    Trigger rows expose ``to_dict()`` for happy-path serialization
    but the repository does not require it — fall back to
    ``vars()`` for duck-typed instances (test mocks) and to
    column iteration for raw SQLModels.

    Args:
        trigger: A SkillTrigger instance, dict, or duck-typed
            mock.

    Returns:
        JSON-safe dict mirroring the trigger's attributes.
    """
    if trigger is None:
        return None
    if hasattr(trigger, "to_dict"):
        return trigger.to_dict()
    if isinstance(trigger, dict):
        return trigger
    if hasattr(trigger, "__table__"):
        return {c.name: getattr(trigger, c.name) for c in trigger.__table__.columns}
    return vars(trigger)


def _to_http_409_conflict(e: ActiveSkillConflictError) -> HTTPException:
    """Map the Step-2 one-active-head refusal onto HTTP 409.

    The refusal is a CONFLICT, not a bad request: the request itself
    is well-formed, it simply collides with the row(s) that already
    hold the serving head for this ``(name, project_id)`` family. The
    payload NAMES the conflicting rows (id / version / generation) so
    the caller can pick which one to retire — the same identity triple
    the repository-side refusal message carries.
    """
    return HTTPException(
        status_code=409,
        detail={
            "error": str(e),
            "conflict_ids": e.conflict_ids,
            "conflicts": e.conflicts,
        },
    )


def _to_http_500(e: Exception, op: str) -> HTTPException:
    """Wrap an unexpected exception as a logged HTTP 500.

    Args:
        e: The original exception.
        op: Short operation description for the log (e.g.
            ``"create_skill"``).

    Returns:
        An HTTPException with status 500.
    """
    logger.exception("[SkillsRouter] %s failed", op)
    return HTTPException(
        status_code=500,
        detail={"error": "Internal error", "message": str(e)},
    )


# ============================================================
# Skill endpoints
# ============================================================

# IMPORTANT: ``/triggers`` literal routes MUST be registered before
# the ``/{skill_id}/...`` wildcard routes below. Starlette's path
# matcher walks the route list in order and matches the first
# pattern that fits — if ``GET /skills/{skill_id}`` is reached
# first, a request to ``GET /skills/triggers`` would resolve to
# ``skill_id="triggers"`` and return the wrong payload. Registering
# the trigger sub-resource first avoids the ambiguity without
# requiring a path-validator regex on ``{skill_id}``.


@router.get("")
async def list_skills(
    project_id: str | None = Query(
        default=None,
        description="Project scope; None = global library only.",
    ),
    category: str | None = Query(
        default=None,
        description="Optional category bucket filter.",
    ),
    active_only: bool = Query(
        default=True,
        description="Filter to status='active' rows when true.",
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    store: SkillStoreService = Depends(get_store),
) -> list[dict[str, Any]]:
    """List skills with project-scope filtering.

    Returns the skills as a flat array (no ``{"items", "total"}``
    envelope) so the response shape matches the ``GET /api/work``
    list pattern. Each item carries the full set of list-view
    columns — counters, lineage origin, A/B-test group, last-used
    timestamp — so the Skills page card can render success-rate
    chips, A/B-test badges, and the deactivate / share actions
    without a per-row detail fetch. The bulky ``content`` body is
    intentionally stripped at the store layer.

    Args:
        project_id: Project scope. ``None`` returns only globals.
        category: Category filter (Phase 3 repo layer may ignore
            this on the initial pass — kept on the route for
            forward compatibility).
        active_only: When ``True`` (default), filter to active
            rows.
        limit: Maximum rows per bucket (the store merges two
            buckets so the combined count can be up to
            ``2 * limit``).
        offset: Skip-N offset (applied per bucket).
        store: Injected SkillStoreService via Depends.

    Returns:
        Flat JSON array of skill dicts. Empty list when nothing
        matches the filters.

    Raises:
        HTTPException: 500 if the underlying service raises.
    """
    try:
        items, _total = await store.list_skills(
            project_id=project_id,
            active_only=active_only,
            limit=limit,
            offset=offset,
        )
        # Phase 3 filter hook: the v1 store does not accept a
        # category kwarg. Apply it client-side here so the wire
        # contract already supports it.
        if category:
            items = [s for s in items if s.get("category") == category]
        return items
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "list_skills")


@router.post("", status_code=201)
async def create_skill(
    body: SkillCreateRequest,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Create a new skill and refresh its embedding cache.

    Args:
        body: The create payload (name, description, content,
            optional project_id, category).
        store: Injected SkillStoreService via Depends.

    Returns:
        201 with the freshly-created skill row (no
        ``{"skill": …}`` envelope). The full row is returned
        serialized via :func:`_skill_to_dict`.

    Raises:
        HTTPException: 400 if a value-error comes out of the
            repo (e.g. UNIQUE constraint violation); 500 for any
            other failure.
    """
    try:
        skill = await store.create_skill(**body.model_dump(exclude_none=True))
        return _skill_to_dict(skill) or {}
    except ActiveSkillConflictError as e:
        raise _to_http_409_conflict(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "create_skill")


# ============================================================
# Trigger endpoints (registered before ``/{skill_id}`` to avoid
# route shadowing — see the routing-order warning above)
# ============================================================


@router.get("/triggers")
async def list_triggers(
    project_id: str | None = Query(
        default=None,
        description="Project scope; None lists globals.",
    ),
    enabled_only: bool = Query(
        default=True,
        description="When True, restrict to is_enabled=True rows.",
    ),
) -> dict[str, Any]:
    """List trigger rules.

    Args:
        project_id: Project scope.
        enabled_only: Enabled-only filter (default True).
        repo: Resolved via :func:`_get_skill_trigger_repo` —
            FastAPI will use the default for non-Depends params,
            so we resolve manually below.

    Returns:
        ``{"items": [...]}`` with each trigger serialized via
        :func:`_trigger_to_dict`.

    Raises:
        HTTPException: 503 if the repo was never initialized;
        500 on unexpected failure.
    """
    repo = _get_skill_trigger_repo()
    try:
        triggers = repo.list(
            project_id=project_id,
            enabled_only=enabled_only,
        )
        return {
            "items": [
                _trigger_to_dict(t) for t in triggers if t is not None
            ]
        }
    except Exception as e:
        raise _to_http_500(e, "list_triggers")


@router.post("/triggers")
async def create_trigger(
    body: TriggerCreateRequest,
) -> JSONResponse:
    """Create a new trigger rule.

    Args:
        body: The create payload.

    Returns:
        201 with the created trigger.

    Raises:
        HTTPException: 503 if the repo was never initialized;
        500 on unexpected failure.
    """
    repo = _get_skill_trigger_repo()
    try:
        trigger = repo.create(**body.model_dump(exclude_none=True))
        return JSONResponse(
            status_code=201,
            content={"trigger": _trigger_to_dict(trigger)},
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "create_trigger")


@router.put("/triggers/{trigger_id}")
async def update_trigger(
    trigger_id: str,
    body: TriggerUpdateRequest,
) -> dict[str, Any]:
    """Apply a partial update to a trigger rule.

    Args:
        trigger_id: The trigger's UUID4 primary key.
        body: Partial update payload. ``None`` fields are
            dropped.

    Returns:
        ``{"trigger": {...}}`` with the updated trigger.

    Raises:
        HTTPException: 404 if no row matches; 400 on
            ``ValueError``; 500 on unexpected failure.
    """
    repo = _get_skill_trigger_repo()
    try:
        trigger = repo.update(
            trigger_id,
            **body.model_dump(exclude_none=True),
        )
        if trigger is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Trigger not found", "trigger_id": trigger_id},
            )
        return {"trigger": _trigger_to_dict(trigger)}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "update_trigger")


@router.delete("/triggers/{trigger_id}")
async def delete_trigger(
    trigger_id: str,
) -> dict[str, Any]:
    """Hard-delete a trigger rule.

    Args:
        trigger_id: The trigger's UUID4 primary key.

    Returns:
        ``{"deleted": true}`` on success, ``{"deleted": false}``
        when no row matched.

    Raises:
        HTTPException: 503 if the repo was never initialized;
        500 on unexpected failure.
    """
    repo = _get_skill_trigger_repo()
    try:
        deleted = repo.delete(trigger_id)
        return {"deleted": bool(deleted)}
    except Exception as e:
        raise _to_http_500(e, "delete_trigger")


@router.get("/{skill_id}")
async def get_skill(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
    metrics: SkillMetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    """Fetch a single skill by ID, enriched with lineage and metrics.

    The detail endpoint is the canonical "skill detail" payload:
    the full skill row (including the ``content`` body) plus the
    pre-computed ``lineage`` parents / children and the
    ``metrics`` counters. The front-end detail page consumes all
    three in a single render, so bundling them server-side keeps
    the page from making three sequential round-trips.

    The lineage bundle is fetched via :meth:`SkillStoreService.view_skill`
    and stripped of the (large) ``content`` field on the linked
    rows to keep the detail payload compact. Metrics come from
    :meth:`SkillMetricsService.get_skill_stats` — a missing skill
    surfaces as a 404 from the route, so the metrics call is
    only reached when the skill exists.

    Args:
        skill_id: The skill's UUID4 primary key. Must be non-blank.
        store: Injected SkillStoreService via Depends.
        metrics: Injected SkillMetricsService via Depends.

    Returns:
        Flat skill record (no ``{"skill": …}`` envelope) with two
        extra keys: ``lineage`` (parents + children array) and
        ``metrics`` (counters + derived rates).

    Raises:
        HTTPException: 400 if ``skill_id`` is blank; 404 if no
            row matches; 500 on unexpected failure.
    """
    if not skill_id or not skill_id.strip():
        raise HTTPException(
            status_code=400,
            detail={"error": "skill_id is required"},
        )
    try:
        skill = await store.get_skill(skill_id)
        if skill is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        detail = _skill_to_dict(skill) or {}
        # Enrich with lineage (parents + children) and metrics.
        # Each lookup is best-effort — a missing lineage / metrics
        # row should NOT 500 the detail endpoint, only 404 on a
        # truly missing skill (which we already raised above).
        bundle = await store.view_skill(skill_id)
        if bundle and isinstance(bundle, dict):
            inner_lineage = bundle.get("lineage") or {}
            # Strip ``content`` from parent / child rows so the
            # lineage payload doesn't carry tens of KB per sibling.
            parents_raw = inner_lineage.get("parents") or []
            children_raw = inner_lineage.get("children") or []
            parents = [
                {k: v for k, v in p.items() if k != "content"}
                if isinstance(p, dict) else p
                for p in parents_raw
            ]
            children = [
                {k: v for k, v in c.items() if k != "content"}
                if isinstance(c, dict) else c
                for c in children_raw
            ]
            detail["lineage"] = {"parents": parents, "children": children}
        else:
            detail["lineage"] = {"parents": [], "children": []}
        try:
            detail["metrics"] = await metrics.get_skill_stats(skill_id)
        except Exception as metrics_exc:  # noqa: BLE001
            logger.warning(
                "[SkillsRouter] get_skill(%s) metrics fetch failed: %s",
                skill_id,
                metrics_exc,
            )
            detail["metrics"] = {
                "total": 0,
                "selected": 0,
                "applied": 0,
                "completions": 0,
                "fallbacks": 0,
                "avg_iterations": 0.0,
                "avg_duration": 0.0,
                "completion_rate": 0.0,
                "applied_rate": 0.0,
                "fallback_rate": 0.0,
                "consecutive_failures": 0,
            }
        return detail
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "get_skill")


@router.get("/{skill_id}/view")
async def view_skill(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Return the full skill document plus its lineage graph.

    Args:
        skill_id: The skill's UUID4 primary key.
        store: Injected SkillStoreService via Depends.

    Returns:
        ``{"skill": {...}, "lineage": {"parents": [...],
        "children": [...]}}``. The ``lineage.parents`` /
        ``lineage.children`` arrays contain the
        ``SkillLineage.to_dict()`` rows.

    Raises:
        HTTPException: 404 if no row matches; 500 on unexpected
        failure.
    """
    try:
        bundle = await store.view_skill(skill_id)
        if bundle is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        return bundle
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "view_skill")


@router.put("/{skill_id}")
async def update_skill(
    skill_id: str,
    body: SkillUpdateRequest,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Apply a partial update to a skill row.

    Forwarded via ``store.update_skill(skill_id, **fields)`` so the
    embedding cache refresh hook fires when the ``content`` field
    changes. ``is_active`` is mapped to ``status`` so the public
    API stays spoke-language while the SQLModel keeps its existing
    column name.

    Args:
        skill_id: The skill to update.
        body: Partial update payload. ``None`` fields are dropped.
        store: Injected SkillStoreService via Depends.

    Returns:
        The refreshed skill row (no ``{"skill": …}`` envelope).

    Raises:
        HTTPException: 404 if no row matches; 400 on
            ``ValueError``; 500 on unexpected failure.
    """
    fields = body.model_dump(exclude_none=True)
    # ── I5: write BOTH columns, never one without the other ───────────────
    #
    # ``skills.is_active`` and ``skills.status`` are TWO DESYNCABLE COLUMNS
    # (a real production row carries ``(False, 'ab_testing')``).  This site
    # used to POP ``is_active`` and write ONLY ``status`` — which never moved
    # the row's ``is_active`` column and therefore MANUFACTURED the mirror
    # desync ``(True, 'inactive')`` on every PATCH that set ``is_active``.
    #
    # The fix keeps the public ``is_active`` flag AND derives ``status`` from
    # it, so ``store.update_skill`` persists BOTH in ONE repository call
    # (``SkillRepository.update`` writes every field it is given in a single
    # transaction).  The REST ACCEPTANCE SEMANTICS ARE UNCHANGED: the same
    # ``is_active`` field is accepted, a caller that does not send
    # ``is_active`` is untouched, and no NEW refusal is invented here —
    # the only refusal this route can now raise is the Step-2
    # one-active-head guard inherited from the repository, and it is
    # mapped onto HTTP 409 (naming the conflicting rows) rather than a
    # flat 400.
    #
    # Deliberately NOT reusing the E4 dual-column writer
    # (`daemon/services/skill_deactivation.py::write_skill_pair`, the
    # mechanism's guarded forward writer): it adds no refusal this route
    # does not already have.  The inlined translation still goes through
    # the guarded ``SkillRepository.update``, so this route CAN raise the
    # active-head conflict refusal exactly as the E4 writer would — and
    # that refusal IS mapped onto HTTP 409 below (the
    # ``except ActiveSkillConflictError`` arm calling
    # ``_to_http_409_conflict``), never flattened into a 400.
    # The inlined both-columns translation fixes the desync without
    # altering what the endpoint accepts, and it does not bypass the
    # one-active-head guard.  The lane's earlier
    # ``SkillRepository.deactivate_with_receipt`` was an ORPHANED second
    # writer with no production caller and was DELETED (tidier M1); the
    # pair-writers that remain are the repository primitives, the two E4
    # doors (``write_skill_pair`` forward / ``restore_skill_pair``
    # reversal), and this documented inline translation.
    if "is_active" in fields:
        is_active_value = bool(fields["is_active"])
        # Keep the flag (the repository persists it) and derive the paired
        # status.  ``fields["is_active"]`` is NOT popped any more.
        fields["is_active"] = is_active_value
        fields["status"] = "active" if is_active_value else "inactive"
    # NOTE (the mirror guard): ``status`` is NOT an accepted field on this
    # route (``SkillUpdateRequest`` declares description / content / category
    # / is_active only), so the pair can only ever arrive through
    # ``is_active`` — a caller cannot move ``status`` alone at this site.
    try:
        skill = await store.update_skill(skill_id, **fields)
        if skill is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        return _skill_to_dict(skill) or {}
    except HTTPException:
        raise
    except ActiveSkillConflictError as e:
        raise _to_http_409_conflict(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "update_skill")


@router.delete("/{skill_id}")
async def delete_skill(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Soft-delete (deactivate) a skill row.

    Routes through ``deactivate_skill`` rather than the hard-delete
    ``delete_skill`` so usage history remains queryable. For a
    true purge, an operator can run the SQL directly.

    Args:
        skill_id: The skill to deactivate.
        store: Injected SkillStoreService via Depends.

    Returns:
        ``{"deactivated": true}`` on success.

    Raises:
        HTTPException: 404 if no row matches; 500 on unexpected
        failure.
    """
    try:
        skill = await store.deactivate_skill(skill_id)
        if skill is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        return {"deactivated": True}
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "delete_skill")


@router.post("/{skill_id}/deactivate")
async def deactivate_skill(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Soft-delete via the POST verb (alias of DELETE).

    Identical side effect to :func:`delete_skill` but returns
    the refreshed skill row directly (no ``{"skill": …}`` envelope)
    so the caller can confirm the new ``status`` without a second
    round-trip — the same shape ``GET /{skill_id}`` uses.

    Kept as a separate verb-routed endpoint so the frontend
    can wire ``POST`` buttons on usage / error screens without
    having to negotiate a ``DELETE`` preflight.

    Args:
        skill_id: The skill to deactivate.
        store: Injected SkillStoreService via Depends.

    Returns:
        The refreshed skill row (``status`` flipped to ``inactive``).

    Raises:
        HTTPException: 404 if no row matches; 500 on unexpected
            failure.
    """
    try:
        deactivated = await store.deactivate_skill(skill_id)
        if deactivated is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        # Re-fetch so the response carries the post-update row
        # (deactivate_skill may not round-trip every field).
        # Mirrors the GET /{skill_id} envelope exactly.
        skill = await store.get_skill(skill_id)
        if skill is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        return _skill_to_dict(skill) or {}
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "deactivate_skill")


@router.post("/search")
async def search_skills(
    body: SkillSearchRequest,
    search: SkillSearchService = Depends(get_search),
) -> dict[str, Any]:
    """Run the three-stage skill search pipeline.

    Args:
        body: The search payload (query, project_id, max_results).
        search: Injected SkillSearchService via Depends.

    Returns:
        ``{"injected": [...], "low_match": [...]}`` as produced by
        :meth:`SkillSearchService.search`.

    Raises:
        HTTPException: 500 on unexpected failure.
    """
    try:
        result = await search.search(
            body.query,
            body.project_id,
            body.max_results,
            agent_id=body.agent_id,
        )
        return result
    except Exception as e:
        raise _to_http_500(e, "search_skills")


@router.get("/{skill_id}/lineage")
async def get_lineage(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Return the lineage graph for a skill (no body content).

    Returns the flat :class:`daemon.models.skill.SkillLineage`
    shape directly (``{skill_id, parents, children, generation,
    origin}``) — no doubly-nested ``.lineage.lineage`` envelope.
    ``content`` is stripped from each parent / child row to keep
    the payload compact; callers needing the central node's body
    should fetch ``GET /api/skills/{id}``.

    Each parent / child entry is enriched with the linked
    :class:`Skill`'s metadata (name, status, generation, …)
    merged with the edge's ``change_summary`` / ``content_diff``,
    so the FE can render sibling / ancestor tiles without
    per-row detail fetches. The enrichment is best-effort —
    orphaned edges (the related Skill was deleted) fall back to
    the stripped edge dict so the response never 500s on an FK
    cascade.

    Args:
        skill_id: The skill to summarise.
        store: Injected SkillStoreService via Depends.

    Returns:
        Flat ``SkillLineage`` dict. Each parent / child entry is
        ``{...skill_fields, change_summary, content_diff}``.

    Raises:
        HTTPException: 404 if no row matches; 500 on unexpected
            failure.
    """
    try:
        bundle = await store.view_skill(skill_id)
        if bundle is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        flat = _flatten_lineage_view(bundle, skill_id)
        # Enrich parents / children with linked Skill metadata +
        # edge ``change_summary`` / ``content_diff``. Routed
        # through the store's async ``get_skill`` (which already
        # wraps the sync repo in ``asyncio.to_thread``). The
        # enrichment step is purely additive — when ``get_skill``
        # returns ``None`` (orphaned edge) we fall back to the
        # stripped edge dict, preserving backward compat with
        # callers that expected the pre-enrichment shape.
        flat["parents"] = await _enrich_lineage_entries(
            flat["parents"], "parent_skill_id", store
        )
        flat["children"] = await _enrich_lineage_entries(
            flat["children"], "skill_id", store
        )
        return flat
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "get_lineage")


@router.get("/{skill_id}/metrics")
async def get_skill_metrics_endpoint(
    skill_id: str,
    metrics: SkillMetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    """Return the per-skill counter bundle + derived rates.

    Returns the
    :meth:`~daemon.services.skill_metrics_service.SkillMetricsService.get_skill_stats`
    shape **directly** (no ``{"stats": …}`` envelope) so the
    front-end :class:`SkillMetrics` interface maps 1:1. A missing
    skill surfaces as a 404 so callers can distinguish a missing
    skill from a zero-stat row (``total_selections == 0`` still
    surfaces a valid 200 with all-zero counters).

    Args:
        skill_id: The skill to summarise.
        metrics: Injected SkillMetricsService via Depends.

    Returns:
        Flat ``SkillMetrics`` dict (counters + derived rates).

    Raises:
        HTTPException: 500 on unexpected failure. (Missing skills
            surface as a zero-stat dict rather than 404 here —
            the metric endpoint is intentionally non-fatal for the
            detail page's call.)
    """
    try:
        stats = await metrics.get_skill_stats(skill_id)
        return stats
    except Exception as e:
        raise _to_http_500(e, "get_metrics")


@router.get("/{skill_id}/usage")
async def get_usage(
    skill_id: str,
    metrics: SkillMetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    """Return aggregate usage stats for a skill.

    v1 read — exposes the denormalized counter columns and the
    derived rates via
    :meth:`SkillMetricsService.get_skill_stats`. A full usage
    record feed (per-event) is a Phase 7 deliverable.

    Args:
        skill_id: The skill to summarise.
        metrics: Injected SkillMetricsService via Depends.

    Returns:
        ``{"skill_id": skill_id, "stats": {...}}`` with keys
        matching :meth:`SkillMetricsService.get_skill_stats`.

    Raises:
        HTTPException: 500 on unexpected failure.
    """
    try:
        stats = await metrics.get_skill_stats(skill_id)
        return {"skill_id": skill_id, "stats": stats}
    except Exception as e:
        raise _to_http_500(e, "get_usage")


@router.get("/{skill_id}/usage-records")
async def get_usage_records(
    skill_id: str,
    limit: int = Query(
        default=50,
        ge=1,
        description=(
            "Maximum number of usage records to return. Clamped "
            "to 200 when exceeded."
        ),
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Number of records to skip (most-recent-first ordering).",
    ),
) -> dict[str, Any]:
    """Return per-event usage records for a skill.

    Returns the most-recent usage history for the skill as a
    page of :class:`SkillUsageRecord` dicts — ordered by
    ``created_at`` descending — plus the total row count and the
    effective ``limit`` / ``offset`` used for the slice.

    The endpoint complements :func:`get_usage`, which returns
    only the aggregate counters; this one surfaces the per-event
    rows the FE needs for a usage history timeline.

    Args:
        skill_id: The skill whose usage history to fetch.
        limit: Page size (default ``50``, clamped to ``200``).
        offset: Skip-N offset (default ``0``).

    Returns:
        ``{"skill_id": skill_id, "records": [...],
        "total": int, "limit": int, "offset": int}``. Each
        record is a :class:`SkillUsageRecord.to_dict()` payload.

    Raises:
        HTTPException: 503 if the usage repo was never wired in;
            500 on unexpected failure.
    """
    repo = _get_skill_usage_repo()
    # Clamp limit so callers can't accidentally request an
    # unbounded page. The ``Query(ge=1)`` validator handles the
    # lower bound — the upper bound is enforced here so a caller
    # asking for ``limit=10000`` still gets a 200 with 200 rows
    # instead of a 422.
    effective_limit = min(int(limit), 200)
    effective_offset = max(int(offset), 0)
    try:
        items, total = await asyncio.to_thread(
            repo.get_by_skill,
            skill_id,
            effective_limit,
            effective_offset,
        )
        records = [
            (item.to_dict() if hasattr(item, "to_dict") else item)
            for item in items
        ]
        return {
            "skill_id": skill_id,
            "records": records,
            "total": int(total),
            "limit": effective_limit,
            "offset": effective_offset,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "get_usage_records")


@router.post("/{skill_id}/feedback")
async def post_feedback(
    skill_id: str,
    body: SkillFeedbackRequest,
    instance_id: str | None = Query(
        default=None,
        description=(
            "Originating instance ID. Optional — when omitted the "
            "service cannot attach feedback to a specific usage "
            "record and returns ``recorded=False``."
        ),
    ),
    agent_id: str | None = Query(
        default=None,
        description="Originating agent ID. Optional.",
    ),
    project_id: str | None = Query(
        default=None,
        description="Project scope (for audit hooks; not used at the row layer in Phase 6).",
    ),
    metrics: SkillMetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    """Stamp feedback onto the most recent usage record.

    ``instance_id`` / ``agent_id`` are OPTIONAL query parameters.
    Without ``instance_id`` the metrics service has no usage
    record to attach feedback to and the call resolves with
    ``{"recorded": False}`` — not an error. This keeps the
    endpoint safe for callers (e.g. CLI / scripted fixes) that
    don't have an originating instance handy.

    Args:
        skill_id: The skill being given feedback on.
        body: ``{"applied": bool | None, "note": str}``.
        instance_id: Originating instance ID (optional).
        agent_id: Originating agent ID (optional).
        project_id: Project scope (optional; forward-compatible).
        metrics: Injected SkillMetricsService via Depends.

    Returns:
        ``{"recorded": True}`` when a usage row was stamped,
        ``{"recorded": False}`` when no usage record was found
        (including the case where ``instance_id`` was omitted).

    Raises:
        HTTPException: 400 on ``ValueError`` from the service;
        500 on unexpected failure.
    """
    try:
        recorded = await metrics.record_feedback(
            skill_id=skill_id,
            instance_id=instance_id or "",
            agent_id=agent_id or "",
            project_id=project_id,
            applied=body.applied,
            note=body.note,
        )
        return {"recorded": bool(recorded)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "post_feedback")


@router.post("/{skill_id}/fix")
async def post_fix(
    skill_id: str,
    body: SkillFixRequest,
    project_id: str | None = Query(
        default=None,
        description="Optional project scope; None routes through the system default.",
    ),
    instance_id: str | None = Query(
        default=None,
        description="Optional originating instance ID for audit/lineage.",
    ),
    dispatcher: SkillJobDispatcher = Depends(_require_skill_dispatcher),
) -> JSONResponse:
    """Dispatch a user-reported skill fix request.

    Args:
        skill_id: The skill to fix.
        body: Issue description + optional suggested fix.
        project_id: Project scope (defaults to ``None``).
        instance_id: Originating instance ID (forwarded to the
            dispatcher for audit hooks).
        dispatcher: Injected SkillJobDispatcher via Depends.

    Returns:
        202 Accepted with ``{"job_id": str}`` when the job was
        admitted. **503 Service Unavailable** when the
        evolution-lane gate refused the admission (kill-switch
        ``ENSEMBLE_SKILL_EVOLUTION_ENABLED`` off /
        ``SkillEvolutionConfig.evolution_lane_enabled=False`` — the
        default — or the per-skill FIX cooldown is active): no job
        exists, so a 202 would be a lie. **429 Too Many Requests**
        when the DURABLE re-fix burst cap refused the admission
        (M2 — the lane is ON, the cap refused; a 429 is the truthful
        status for a cap refusal and is never a 5xx).

    Raises:
        HTTPException: 400 on ``ValueError``; 409 on a non-servable-
            target refusal (F3 — the target skill is deactivated);
            429 on a burst-cap refusal; 503 when the lane is gated
            off (``job_id is None``); 500 on unexpected failure.
    """
    # A14 (architect, MUST, 2026-10-31 — P7 hole): ``pf:`` addresses
    # are REFUSED before any dispatch. This endpoint dispatches with
    # NO existence check, so without this guard a ``pf:`` id would be
    # admitted as a fix job whenever the lane is enabled — running
    # evolution machinery against a file skill, exactly what P7
    # forbids. Mirrors the ``skill_fix`` tool refusal.
    #
    # A4 (tidier fold): refusal keys on the PREFIX, not on
    # ``is_pf_address`` parseability — a malformed ``pf:foo`` / ``pf:``
    # is still a file-skill-shaped id and must never be dispatched as
    # a DB id. The tool path now uses this exact predicate.
    if isinstance(skill_id, str) and skill_id.startswith(ADDRESS_PREFIX):
        raise HTTPException(
            status_code=400,
            detail={
                "error": (
                    "File-backed skills evolve via git PRs against "
                    "`.agents/<ns>/skills/` — skill_fix does not apply "
                    "to `pf:` addresses (P7)."
                )
            },
        )
    try:
        job_id = await dispatcher.dispatch_fix(
            project_id=project_id,
            skill_id=skill_id,
            issue_description=body.issue_description,
            suggested_fix=body.suggested_fix or "",
            current_instance_id=instance_id or "",
        )
        if not job_id:
            # Gate refused (kill-switch OFF / cooldown). No job was
            # created — surface 503 with the reason instead of a
            # fake 202 carrying job_id=null (2026-10-22
            # truthfulness fix).
            raise HTTPException(
                status_code=503,
                detail={
                    "error": (
                        "Skill-evolution lane is not accepting jobs: the "
                        "kill-switch (ENSEMBLE_SKILL_EVOLUTION_ENABLED / "
                        "evolution_lane_enabled) is off or the per-skill "
                        "FIX cooldown is active. No job was created. "
                        "While the lane is off it governs BOTH "
                        "admission (no new skill_evolution jobs) AND "
                        "queued-execution (a queued skill_evolution row "
                        "is terminally written by the job processor — "
                        "admission_state='done', "
                        "terminal_reason='lane_disabled' — never "
                        "silently executed, never left blocking the "
                        "queue head)."
                    )
                },
            )
        return JSONResponse(
            status_code=202,
            content={"job_id": job_id},
        )
    except HTTPException:
        raise
    except SkillFixBurstCapRefused as e:
        # M2 (fix wave 1) — the DURABLE burst-cap refusal is a
        # DESIGNED refusal, not an internal error: the evolution lane
        # is ON and the CAP refused the admission. Before this branch
        # the exception fell through to the generic ``except Exception``
        # -> HTTP 500 + a traceback, which told the operator "the
        # server broke" instead of "the cap refused you".
        #
        # 429 Too Many Requests: the truthful status for a rate/cap
        # refusal (the request is retryable LATER, once the window
        # rolls over) — and it does NOT lie about the lane state the
        # way a 503 ("service unavailable") would.
        raise HTTPException(
            status_code=429,
            detail={
                "error": str(e),
                # M11 — the reason is READ from the refusal class, never
                # hard-coded here: one token per concept, and the route
                # cannot drift from the class.
                "reason": e.reason,
            },
        )
    except SkillNonServableTargetRefused as e:
        # F3 (2026-11-26) — the TARGET skill is not servable (it was
        # deactivated — is_active=False). The lane is ON — the TARGET
        # refused the admission. 409 Conflict is the truthful status:
        # the request conflicts with the target's current state (and
        # is NOT retryable as-is, unlike the 429 cap refusal). The
        # reason token is READ from the refusal class (M11 — one token
        # per concept, never a hard-coded literal here).
        raise HTTPException(
            status_code=409,
            detail={
                "error": str(e),
                "reason": e.reason,
            },
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "post_fix")


@router.get("/{skill_id}/ab-test")
async def get_ab_test(
    skill_id: str,
    evolution: SkillEvolutionService = Depends(get_evolution),
) -> dict[str, Any]:
    """Return the A/B test status for a skill.

    Looks the skill up via
    :meth:`SkillEvolutionService.get_skill_metrics` (so a 404 on
    the metrics call also surfaces as a 404 here) and projects
    the ``ab_test`` sub-dict. ``ab_test`` is ``None`` when the
    skill is not enrolled in a test.

    Args:
        skill_id: The skill to query.
        evolution: Injected SkillEvolutionService via Depends.

    Returns:
        ``{"skill_id": skill_id, "ab_test": {...} | null}`` —
        ``null`` when the skill is not in a test.

    Raises:
        HTTPException: 404 if the metrics call says the skill
        was not found; 400 on ``ValueError``; 500 on unexpected
        failure.
    """
    try:
        metrics = await evolution.get_skill_metrics(skill_id)
        if not metrics.get("found"):
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        return {
            "skill_id": skill_id,
            "ab_test": metrics.get("ab_test"),
        }
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "get_ab_test")


@router.get("/{skill_id}/ab-test/stats")
async def get_ab_test_stats(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
    metrics: SkillMetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    """Return A/B comparison stats for the skill's test group.

    Steps:

    1. Load the skill row via :meth:`SkillStoreService.get_skill`
       so a 404 on the lookup surfaces as a 404 here.
    2. Read ``ab_test_group`` off the row. When ``None`` or empty
       the skill is not enrolled in a test — return an explicit
       ``stats=None`` envelope so the FE can distinguish "not in a
       test" from "test exists but stats unavailable".
    3. Otherwise, call
       :meth:`SkillMetricsService.get_ab_comparison_stats` and
       pass the result through verbatim. The service is being
       enriched in parallel with more fields (composite score,
       avg iterations, avg duration, …) — the endpoint does NOT
       hardcode field names so it picks up every new field
       automatically.

    Args:
        skill_id: The skill whose A/B comparison to read.
        store: Injected SkillStoreService via Depends.
        metrics: Injected SkillMetricsService via Depends.

    Returns:
        ``{"skill_id": skill_id, "ab_test_group": str | None,
        "stats": dict | None}``. ``stats`` is the verbatim
        output of
        :meth:`SkillMetricsService.get_ab_comparison_stats`.

    Raises:
        HTTPException: 404 if no skill matches; 500 on
            unexpected failure.
    """
    try:
        skill = await store.get_skill(skill_id)
        if skill is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        skill_dict = _skill_to_dict(skill) or {}
        ab_group = skill_dict.get("ab_test_group")
        if not ab_group:
            # Skill is not enrolled in an A/B test — return an
            # explicit null stats envelope so callers can
            # distinguish "no test" from "test exists".
            return {
                "skill_id": skill_id,
                "ab_test_group": None,
                "stats": None,
            }
        stats = await metrics.get_ab_comparison_stats(ab_group)
        return {
            "skill_id": skill_id,
            "ab_test_group": ab_group,
            "stats": stats,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise _to_http_500(e, "get_ab_test_stats")


@router.post("/{skill_id}/ab-test/resolve")
async def resolve_ab_test(
    skill_id: str,
    winner_id: str | None = Query(
        default=None,
        description=(
            "Optional forced-winner skill ID. When set, the "
            "evolution service force-selects this variant as "
            "the winner instead of falling back to the "
            "completion-rate-driven decision tree. The ID "
            "must match one of the test's two variants — "
            "anything else raises 400."
        ),
    ),
    sanctioned: bool = Query(
        default=False,
        description=(
            "C1 (2026-11-17) SANCTIONED MODE - the explicit-winner "
            "resolution for stalled/defective pairs. When true: "
            "`winner_id` (or `defective_arm_id`) AND `reason` are "
            "REQUIRED; the sample-size gate is bypassed ONLY in "
            "this mode; the resolution runs through "
            "`SkillStaleDeactivator.resolve_pair` (which captures "
            "before_test / before_winner snapshots PRE-flip and "
            "returns them in the response; reversal rides the "
            "`--reactivate` tool path) and is announced as "
            "an auditable sink record + anomaly row. The normal "
            "(unset) path stays gated exactly as today."
        ),
    ),
    reason: str = Query(
        default="",
        description=(
            "REQUIRED in sanctioned mode - auditable provenance for "
            "the resolution decision (operator/user-visible)."
        ),
    ),
    defective_arm_id: str | None = Query(
        default=None,
        description=(
            "Sanctioned mode alternative to `winner_id`: name the "
            "VERIFIED-defective member; the OTHER variant wins "
            "(E-6: never crown a verified-defective newer member)."
        ),
    ),
    evolution: SkillEvolutionService = Depends(get_evolution),
    metrics_service: SkillMetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    """Check whether the skill's A/B test should resolve.

    Steps:

    1. Look the skill up via
       :meth:`SkillEvolutionService.get_skill_metrics` so a missing
       row surfaces as 404.
    2. Read ``ab_test.ab_test_group`` off the metrics payload.
       ``None`` (skill not in a test) returns a 404 with a clear
       message.
    3. Call :meth:`SkillEvolutionService.check_ab_test_resolution`
       with the group ID and the optional ``winner_id`` and return
       the dict verbatim.

    Args:
        skill_id: The skill to resolve.
        winner_id: Optional forced-winner ID. When provided, the
            service force-selects this variant (the other is
            deactivated). When ``None``, the service runs its
            normal completion-rate-driven decision tree.
        evolution: Injected SkillEvolutionService via Depends.

    Returns:
        ``{"skill_id": skill_id, "ab_test_group": str, ...}``
        with the resolution dict fields merged in.

    Raises:
        HTTPException: 404 if the skill is missing or not in a
        test; 400 on ``ValueError`` (e.g. ``winner_id`` not in
        the test group); 500 on unexpected failure.
    """
    try:
        if sanctioned:
            return await _resolve_ab_test_sanctioned(
                skill_id=skill_id,
                winner_id=winner_id,
                defective_arm_id=defective_arm_id,
                reason=reason,
                evolution=evolution,
                metrics_service=metrics_service,
            )
        metrics = await evolution.get_skill_metrics(skill_id)
        if not metrics.get("found"):
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        ab_test = metrics.get("ab_test") or {}
        ab_group = ab_test.get("ab_test_group")
        if not ab_group:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "Skill is not in an A/B test",
                    "skill_id": skill_id,
                },
            )
        result = await evolution.check_ab_test_resolution(
            ab_group, winner_id=winner_id,
        )
        result["skill_id"] = skill_id
        result["ab_test_group"] = ab_group
        return result
    except HTTPException:
        raise
    except ActiveSkillConflictError as e:
        raise _to_http_409_conflict(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "resolve_ab_test")


async def _resolve_ab_test_sanctioned(
    *,
    skill_id: str,
    winner_id: str | None,
    defective_arm_id: str | None,
    reason: str,
    evolution: SkillEvolutionService,
    metrics_service: SkillMetricsService,
) -> dict[str, Any]:
    """C1 (DECIDED Q2): the sanctioned explicit-winner resolution.

    Contract (enforced here):
    * ``reason`` REQUIRED (auditable provenance).
    * Exactly one of ``winner_id`` / ``defective_arm_id``.
    * The target skill must be a live pair member.
    * The terminal write runs through
      ``SkillStaleDeactivator.resolve_pair`` — it WRITES the
      deactivation receipt BEFORE the first flip (the reversal
      record); it captures ``before_test`` /
      ``before_winner`` snapshots PRE-flip and returns them in the
      response, and reversal rides the ``--reactivate`` tool path.
      That service unit was dead code before this wiring.
    * The resolution is announced via the capture-observability sink
      (minted run id) and as an anomaly row.
    * The sample-size gate is bypassed ONLY on this path — the
      normal ``resolve_ab_test`` flow above is untouched.
    """
    from daemon.services import skill_capture_observability as observability
    from daemon.services.skill_deactivation import (
        PairResolutionRefused,
        SkillStaleDeactivator,
    )

    if not str(reason or "").strip():
        raise HTTPException(
            status_code=400,
            detail={
                "error": "sanctioned resolution requires a reason "
                "(auditable provenance)"
            },
        )
    if bool(winner_id) == bool(defective_arm_id):
        raise HTTPException(
            status_code=400,
            detail={
                "error": "sanctioned mode requires exactly one of "
                "winner_id / defective_arm_id"
            },
        )

    metrics = await evolution.get_skill_metrics(skill_id)
    if not metrics.get("found"):
        raise HTTPException(
            status_code=404,
            detail={"error": "Skill not found", "skill_id": skill_id},
        )
    ab_test = metrics.get("ab_test") or {}
    ab_group = ab_test.get("ab_test_group")
    if not ab_group:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Skill is not in an A/B test",
                "skill_id": skill_id,
            },
        )

    ab_test_repo = getattr(evolution, "_ab_test_repo", None)
    skill_repo = getattr(evolution, "_skill_repo", None)
    if ab_test_repo is None or skill_repo is None:
        raise HTTPException(
            status_code=503,
            detail={"error": "skill repositories not available"},
        )

    # W2 (review fix round, 2026-11-17): the resolved_at guard — 3-line
    # parity with the service-level sanctioned resolver
    # (``SkillEvolutionService.resolve_ab_test_sanctioned``). Without
    # it, a second POST on the loser's id silently INVERTED an earlier
    # explicit operator decision (no receipt, no trail). An
    # already-resolved pair member is REFUSED, never re-resolved.
    test_row = await asyncio.to_thread(
        ab_test_repo.get_by_group, ab_group
    )
    if test_row is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "No ab_test row for the group",
                "ab_test_group": ab_group,
            },
        )
    if getattr(test_row, "resolved_at", None):
        raise HTTPException(
            status_code=409,
            detail={
                "error": "ab_test_group is already resolved — a "
                "sanctioned re-resolution would invert the earlier "
                "explicit decision; reversal goes through the "
                "deactivation receipt, not a second resolution",
                "ab_test_group": ab_group,
                "resolved_at": str(getattr(test_row, "resolved_at")),
            },
        )

    resolved_winner = winner_id
    if resolved_winner is None:
        # defective_arm_id named: the OTHER variant wins (E-6 — never
        # crown a verified-defective member).
        variants = {
            str(getattr(test_row, "skill_id_old", "") or ""),
            str(getattr(test_row, "skill_id_new", "") or ""),
        }
        variants.discard("")
        if defective_arm_id not in variants:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "defective_arm_id is not a variant of "
                    "the test group",
                    "defective_arm_id": defective_arm_id,
                },
            )
        resolved_winner = next(
            vid for vid in variants if vid != defective_arm_id
        )

    deactivator = SkillStaleDeactivator(
        skill_repo=skill_repo,
        ab_test_repo=ab_test_repo,
    )
    run_id = observability.new_run_id()
    try:
        outcome = await asyncio.to_thread(
            deactivator.resolve_pair,
            ab_test_group=ab_group,
            winner_skill_id=resolved_winner,
            apply=True,
        )
    except PairResolutionRefused as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"sanctioned resolution refused: "
                f"{getattr(exc, 'reason', '') or ''} ({exc})",
                "ab_test_group": ab_group,
            },
        )
    except ActiveSkillConflictError as e:
        # The Step-2 one-active-head refusal: a CONFLICT, not a bad
        # request — 409 with the conflicting row ids.
        raise _to_http_409_conflict(e)

    outcome["skill_id"] = skill_id
    outcome["sanctioned"] = True
    outcome["reason"] = reason

    # The announcement — auditable, append-only, minted run id.
    try:
        observability.append_run_record(
            observability.build_run_record(
                stage="resolution",
                run_id=run_id,
                agent_id=None,
                prompt_source="resolve_ab_test_sanctioned",
                outcome="sanctioned_rest_route",
                extra={
                    "ab_test_group": ab_group,
                    "winner_id": resolved_winner,
                    "defective_arm_id": defective_arm_id,
                    "reason": reason,
                    "applied": bool(outcome.get("applied")),
                },
            )
        )
        await observability.emit_lane_anomaly(
            category=observability.CATEGORY_LANE_DEVIATION,
            description=(
                "Sanctioned A/B resolution (REST) applied for "
                f"ab_test_group={ab_group!r}: winner="
                f"{resolved_winner} reason={reason!r} — terminal "
                "state per the pinned spec (loser inactive+group "
                "retained, winner active+group cleared, pair row "
                "resolved). Reversible via the `--reactivate` tool "
                "path: the apply arm writes the deactivation receipt "
                "BEFORE the first flip (loser + winner claimed with "
                "their prior pairs, plus the pair-resolution entry "
                "carrying the winner's cleared group and the pair "
                "row's prior resolved state) — the response also "
                "carries receipt_path / receipt_run_id and the "
                "before_test/before_winner snapshots."
            ),
            severity="major",
            suspected_cause=(
                "operator/user-sanctioned closure of a stalled or "
                "verified-defective A/B pair (E-6 rule)"
            ),
            # W8 (review fix round, 2026-11-17): pass the SERVICE,
            # not the metrics DICT — ``resolve_anomaly_service``
            # walks service-shaped attribute paths
            # (``_skill_job_dispatcher._job_service...``); a dict
            # yields None on every path and the anomaly half
            # silently no-ops.
            holder=metrics_service,
        )
    except Exception:  # noqa: BLE001 — the resolution stands; announce best-effort
        logger.warning(
            "resolve_ab_test_sanctioned: announcement record failed "
            "for group %s (the resolution itself stands)",
            ab_group,
            exc_info=True,
        )
    return outcome


@router.get("/ab-tests/stalled")
async def list_stalled_ab_tests(
    evolution: SkillEvolutionService = Depends(get_evolution),
) -> dict[str, Any]:
    """C2: list unresolved A/B pairs in the stalled shape.

    Read-only surfacing for the sweep + the post-promote
    pending-wiring backlog: BOTH ARMS at zero traffic
    (``total_selections == 0`` AND ``total_applied == 0`` on both
    variants) AND ``comparisons == 0``, AND age >=
    ``ab_stall_timeout_days``. Each entry carries the E-6 default
    winner (by GENERATION NUMBER) or a ``park_reason`` when the rule
    cannot decide. Never mutates.
    """
    try:
        stalled = await evolution.find_stalled_ab_tests()
        return {"stalled": stalled, "count": len(stalled)}
    except Exception as e:
        raise _to_http_500(e, "list_stalled_ab_tests")


@router.post("/{skill_id}/share")
async def share_skill(
    skill_id: str,
    store: SkillStoreService = Depends(get_store),
) -> dict[str, Any]:
    """Promote a project-scoped skill to the global library.

    Implementation: clears the ``project_id`` column via
    ``store.update_skill``. The reverse ("global → project
    scope") is intentionally NOT routed here — a deliberate
    share-down is a Phase 7 admin operation.

    Args:
        skill_id: The skill to promote.
        store: Injected SkillStoreService via Depends.

    Returns:
        The updated skill row (no ``{"skill": …}`` envelope).

    Raises:
        HTTPException: 404 if no row matches; 400 on
            ``ValueError``; 500 on unexpected failure.
    """
    try:
        skill = await store.update_skill(skill_id, project_id=None)
        if skill is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "Skill not found", "skill_id": skill_id},
            )
        return _skill_to_dict(skill) or {}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})
    except Exception as e:
        raise _to_http_500(e, "share_skill")


__all__ = [
    "router",
    "set_skill_trigger_repo",
    "set_skill_job_dispatcher",
    "get_store",
    "get_search",
    "get_metrics",
    "get_evolution",
]
