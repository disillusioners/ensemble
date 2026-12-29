"""FastAPI application factory for Ensemble Daemon.

This module contains the app factory, lifespan management, middleware,
and global error handlers. All API endpoints are in daemon/routers/.

M10 — module-band rationale (2026-09-13, refreshed 2026-10-10,
re-refreshed 2026-11-14): this file has GROWN well past the documented
~3000-3500-line band (currently ~6550 lines) — the band no longer
holds, and the split is routed to a dedicated commission (the options
sketched at the end of this docstring remain the plan). It carries
(a) the FastAPI app
factory ``create_app`` (the lifespan wiring + middleware
registration lives here), (b) the ``lifespan`` async-context
manager that boots the per-instance watchdog, the long-tool-call-
nudge scanner, the dead-letter service, the job-queue reconcile,
the job-lock reclaim sweep, and the per-instance lazy-import graph
cache (each a single, large ``try / except`` block keyed on
construction-time failure), and (c) global error handlers
(``HTTPException`` shim, request-validation handler, the
startup-shutdown banner). Co-locating app factory + lifespan
wiring + middleware + error handlers is the project-house
pattern (mirror ``daemon/services/long_tool_nudge.py`` module-
band rationale) — the alternative (splitting lifespan across
``daemon/api_lifespan.py``) would force every router to import two
modules instead of one and would scatter the related
construction-failure recovery decisions. The routers themselves
live under ``daemon/routers/``; this module owns the wiring, not
the routes.

Growth policy (2026-10-10): NEW self-contained middleware goes to
``daemon/middleware/`` (first resident: ``host_capture``, the
live-view Host/X-Forwarded-Proto capture), NOT into this file —
api.py keeps only the ``add_middleware`` wiring (plus
create_app()-local middlewares that need closure over factory
state, e.g. ``SelectiveAccessLogMiddleware``). The full api.py
split (lifespan extraction, handler extraction) remains on the
hygiene backlog; it is deliberate and deferred, not forgotten.
"""

import warnings

# Suppress langchain Pydantic V1 compatibility warning on Python 3.14+
warnings.filterwarnings(
    "ignore",
    message="Core Pydantic V1 functionality isn't compatible with Python 3.14",
    category=UserWarning,
)

import time
import sys
import logging
import threading
import asyncio
import gzip
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, Request, APIRouter
from starlette.datastructures import Headers, MutableHeaders
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from types import SimpleNamespace
from typing import Any, AsyncGenerator, Optional, TYPE_CHECKING
from pathlib import Path

if TYPE_CHECKING:  # annotation-only: avoids a runtime import cycle with daemon.manager
    from daemon.manager import InstanceManager

# Root logging wiring lives in its canonical home (log-noise-hygiene:
# dual-level handlers — console INFO / file DEBUG, per-surface env knobs
# ENSEMBLE_LOG_CONSOLE_LEVEL / ENSEMBLE_LOG_FILE_LEVEL, ANSI stripped).
# The install runs here at import time, at the same point the former
# inline setup ran (semantics otherwise unchanged).
from daemon.logging_setup import daemon_logger, install_root_logging  # noqa: E402

install_root_logging()

logger = logging.getLogger(__name__)

# M1(c): strong references for fire-and-forget background tasks (the
# one-shot bash-spawn boot reconcile) — without a live reference a
# running task can be garbage-collected mid-flight.
_BASH_RECONCILE_BG_TASKS: set[asyncio.Task[None]] = set()

# Import routers
from daemon.routers import (
    agents_router,
    custom_agents_router,
    database_router,
    instances_router,
    jobs_router,
    messages_router,
    mappings_router,
    schedules_router,
    sources_router,
    webhooks_router,
    work_router,
    projects_router,
    queues_router,
    system_queues_router,    # /api/queues (system-scoped queue surface: defer-blocked §8.5)
    skills_router,        # /api/skills (Phase 6: skill management REST API)
    dlq_router,
    mcp_servers_router,
    notifications_router,
    migration_router,
    settings_router,       # /api/settings (Phase 1: user language preference)
    skill_bank_router,        # /api/skill-bank (Skill Bank CRUD)
    blueprints_router,        # /api/projects/{project_id}/blueprints (Project Blueprints CRUD)
    recovery_router,          # /api/recovery (Phase 2: pause-report-recovery crash-recovery endpoint)
    snapshots_router,         # /api/snapshots (snapshot-uiux v1: read-only list/detail/metrics)
    maintenance_router,        # /api/maintenance (Section 1: checkpoint cleanup — Phase 1)
    missions_router,          # /api/missions (M4-i pull-forward: mission read-model HTTP surface)
    tmp_images_router,        # /api/tmp_images (Phase 1: clipboard-image-chat upload+serve)
    prompts_router,           # /api/prompts (Phase B T5: agent-prompt-immutability approval REST)
    resources_router,         # /api/resources (resource-cost-control P1: live + history + self-cost)
    mcps_gateway_read_router, # /api/mcps-gateway/{machines,sessions,audit} (Phase C: the OAuth read lane)
    wedge_capture_router,    # /api/wedge-captures (wedge-capture: the capture evidence store)
    metrics_router,         # /api/metrics (checkpoint read instrumentation surface)
    nest_reports_router,    # /api/nest-reports (nest-anomaly-report lane: the anomaly domain route)
    rooms_router,           # /api/rooms/* + /api/instances/{id}/rooms (P6 group-chat observability modal)
    tool_usage_router,      # /api/tool-usage (tool-usage-metrics-p1: ledger read door)
    maintenance_reports_router,  # /api/maintenance-reports (Central Maintenance System: the run list)
)
from daemon.routers.workspace import router as workspace_router
from daemon.routers.plane import router as plane_router  # /api/plane (Phase 3: plane-integration-revival — sync retry endpoint)
from daemon.routers.memoir import router as memoir_router  # /api/memoir/persona (Phase 5: JEV persona approval)
# wedge-capture: ``wedge_capture_router`` is re-exported by
# ``daemon.routers`` (see the import block above) — no second direct
# import, so there is exactly ONE binding of the name.

from daemon.mcp import (
    create_kb_mcp_server,
    get_kb_mcp_http_app,
    get_kb_mcp_session_manager,
    get_kb_mcp_sse_app,
    set_kb_mcp_manager,
)

# Re-export validate_agent_id from utils for backward compatibility
from daemon.utils import validate_agent_id as validate_agent_id  # noqa: F401

# Re-export send_message for backward compatibility (tests/unit/test_vision.py imports it)
from daemon.routers.messages import send_message as send_message  # noqa: F401

from daemon import __version__
from daemon.middleware.host_capture import HostCaptureMiddleware
from daemon.models import ErrorCodes, ErrorResponse, HealthResponse, LivezResponse, ReadyzResponse
from daemon.ensemble_config import EnsembleConfig
from daemon.services.live_event_hub import LiveEventHub
from daemon.services.notification_broadcaster import get_notification_broadcaster
from daemon.services.editor_utils import get_editor_preference
from daemon.services.boot_epoch import get_boot_epoch
# remote-hands center gateway (2026-10-22) — the configuration and the
# kill switch of the gateway route. The route is registered ONLY when
# ``MCPS_GATEWAY_ENABLED`` is ON.
from daemon.services.mcps_gateway.config import load_gateway_config
from daemon.services.readiness import (
    FAILURE_CLASS_BOOT_INCOMPLETE,
    LOOP_ADVISORY_LOG_THROTTLE_S,
    READINESS_FORCE_DEGRADED_ENV,
    GraceTracker,
    LoopAdvisoryTracker,
    ReadinessComposite,
    apply_forced_degradation,
    build_loop_lag_block,
    make_checkpoint_saver_probe,
    make_db_probe,
    make_queue_probe,
    refresh_readiness_composite,
    resolve_psycopg_pool,
)
from daemon.constants import SSE_TIMEOUT_S, SSE_PING_INTERVAL, SSE_QUEUE_MAXSIZE
from daemon.repositories.instance.models import InstanceStatus
from daemon.config import LiveViewsRootConfig
from daemon.routers.maintenance_reports import (
    LIVE_VIEW_ALLOWED_EXTENSIONS,
    LIVE_VIEW_FILENAME_PATTERNS,
    LIVE_VIEW_ROOT_NAME,
    RESULTS_ROOT,
)
from daemon import constants

# Determine the base path (use working directory for production)
# PyInstaller runs from INSTALL_DIR where frontend/dist is expected
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent.parent
# Angular builds to frontend/dist/frontend/browser/
FRONTEND_DIST = BASE_DIR / "frontend" / "dist" / "frontend" / "browser"


def _resolve_spa_asset(path: str) -> tuple[Path | None, bool]:
    """Resolve a SPA catch-all asset path under the (current) FRONTEND_DIST.

    Returns (candidate, refused):
      - candidate: resolved, contained file path, or None
      - refused: True -> answer 404, do NOT fall through to SPA fallback
                  (unsafe shape, resolve error, escaped root, or directory)
      - refused False with candidate None -> in-dist miss -> SPA fallback
    """
    # 2. Unsafe shape checks.
    if "\\" in path:
        return (None, True)
    if path.startswith("/"):
        return (None, True)
    if len(path) >= 2 and path[0].isalpha() and path[1] == ":":
        return (None, True)
    for seg in path.replace("\\", "/").split("/"):
        if seg == "..":
            return (None, True)

    # 3. Containment.
    try:
        root = FRONTEND_DIST.resolve()
        candidate = (FRONTEND_DIST / path).resolve()
    except (OSError, RuntimeError, ValueError):
        return (None, True)
    try:
        contained = candidate.is_relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return (None, True)
    if not contained:
        return (None, True)
    # 5. Never serve a directory.
    try:
        if candidate.is_dir():
            return (None, True)
    except (OSError, RuntimeError, ValueError):
        return (None, True)
    # 4. Contained file.
    try:
        if candidate.is_file():
            return (candidate, False)
    except (OSError, RuntimeError, ValueError):
        return (None, True)
    # 6. In-dist miss -> SPA fallback.
    return (None, False)


def _register_upgrade_alert_sink(notification_broadcaster) -> None:
    """P2.3 B3 (T8a) + M3 (tidier, P2.3 final batch): wire the terminal-class
    upgrade-journal alert sink to the SSE broadcaster. The sync→async hop
    lives in upgrade_journal (``broadcaster_alert_sink``); registration runs
    ON the loop (boot) and is last-wins. The alert sink is best-effort
    observability — it must NEVER gate daemon startup: any failure here
    (import, wiring, sink construction) is ONE warning line and boot
    continues with upgrade alerts disabled."""
    try:
        from daemon.tools.upgrade_journal import (
            broadcaster_alert_sink,
            register_alert_sink,
        )

        register_alert_sink(broadcaster_alert_sink(notification_broadcaster))
    except Exception as e:
        logger.warning(
            f"Upgrade alert-sink registration failed (upgrade SSE alerts "
            f"disabled; boot continues): {e}"
        )


# P3 / decision (f) / D-P3.9 — deferred DELETE_PHASE for the
# env-poison purge. Runs as a background asyncio task spawned
# from the lifespan startup hook. Fires on (readyz-green still
# true AND +1 s elapsed) OR (+5 s elapsed) per D-P3.9 precedence.
# The +1 s arm is the cheap still-green re-check (rides an
# already-warm pool + a single boolean); the +5 s arm is the
# hard wall-clock floor that guarantees the deferred DELETE
# cannot pile up faster than the queue can drain (a wedged
# readyz would otherwise block the +1 s arm forever).
#
# State-location decision: the doomed_ids come from the manager
# (set by manager.initialize()'s CAPTURE_PHASE at manager.py:843).
# The DELETE itself runs through the queue repo's
# delete_doomed_ids method (decision (f) §Concrete Contract).
# The reason this lives in api.py and not the queue repo: the
# asyncio task scheduling is a lifespan concern, not a repo
# concern. The repo stays pure (sync, returns a rowcount);
# the lifespan wraps it in the deferred timing.
#
# Bounded: 5-min timeout (decisions (f) failure-modes table).
# On timeout: WARN log + release; the next boot re-captures
# and re-deletes. Crash-safe: a SIGKILL between capture and
# DELETE leaves rows on disk; the next boot's CAPTURE_PHASE
# re-derives the same doomed set (predicate stable) and the
# deferred DELETE re-runs.
async def _deferred_delete_doomed_ids(manager, app, doomed_ids: list[str]) -> None:
    """Background DELETE_PHASE for the deferred env-poison purge.

    P3 / decision (f) / D-P3.9, D-P3.10, D-P3.11.
    """
    # Constants for the precedence (D-P3.9 verbatim): the +1 s
    # arm is the cheap still-green re-check; the +5 s arm is the
    # hard wall-clock floor.
    _PLUS_1_S = 1.0
    _PLUS_5_S = 5.0
    _DELETE_TIMEOUT_S = 300.0  # 5 min, per decisions (f) failure-modes
    import time
    start = time.monotonic()
    fired_via: str = ""
    # Polling loop: 100 ms ticks. Both arms are wall-clock checked
    # each tick; the +1 s arm ALSO requires readyz-green-still-true
    # (the cheap still-green re-check). A wedged readyz blocks the
    # +1 s arm but the +5 s arm fires regardless (fail-closed via
    # the wall-clock floor).
    # C5 (council 2026-10-12): the +1 s arm consults the readiness
    # composite FRESH ON EVERY TICK — read inside the loop from
    # app.state, never cached. The prior shape read
    # manager._last_readiness_result once before the loop; that
    # attribute has NO writer anywhere in the daemon, so the read was
    # always None → `is None or ...` short-circuited → the +1 s arm
    # fired UNCONDITIONALLY at t=+1 s (fail-OPEN: the DELETE could
    # race a still-warming pool), the +5 s floor was unreachable, and
    # _readyz_still_green was dead code.
    # Port-bind note: this task is armed during lifespan startup —
    # BEFORE uvicorn binds the port. That is safe BY CONSTRUCTION
    # here: the composite is a plain in-process attribute written by
    # the readiness refresh loop (never an HTTP read), and before the
    # first refresh it is None → not-green → the +1 s arm cannot fire
    # and the +5 s floor governs. The task therefore polls gracefully
    # through the pre-bind window without touching the socket.
    while True:
        now_elapsed = time.monotonic() - start
        # +1 s arm: readyz-green STILL true AND +1 s elapsed (fresh
        # composite per tick; absent/unready → NOT green → the arm
        # stays dormant and the +5 s floor governs).
        if now_elapsed >= _PLUS_1_S:
            composite = getattr(app.state, "readiness_composite", None)
            if composite is not None and _readyz_still_green(composite):
                fired_via = "+1s+readyz-green"
                break
        # +5 s arm: hard wall-clock floor (fires regardless of readyz)
        if now_elapsed >= _PLUS_5_S:
            fired_via = "+5s_wallclock"
            break
        await asyncio.sleep(0.1)
    logger.info(
        f"deferred DELETE_PHASE firing via arm={fired_via} "
        f"(elapsed={now_elapsed:.1f}s; doomed_ids={len(doomed_ids)})"
    )
    # Run the actual DELETE in a bounded asyncio task. The repo
    # method is sync (it acquires its own Session); wrapping in
    # to_thread keeps the event loop responsive during the chunked
    # DELETE (the doomed set can be up to 10k rows per the
    # task-table-intactness comment at
    # daemon/repositories/message_queue/repository.py:1144-1148).
    try:
        deleted = await asyncio.wait_for(
            asyncio.to_thread(
                manager._queue_repository.delete_doomed_ids,
                doomed_ids,
                preserve_in_flight=True,
            ),
            timeout=_DELETE_TIMEOUT_S,
        )
        logger.info(
            f"deferred DELETE_PHASE complete: {deleted} row(s) "
            f"deleted (arm={fired_via}; doomed_ids={len(doomed_ids)})"
        )
    except asyncio.TimeoutError:
        logger.warning(
            f"deferred DELETE_PHASE timed out after "
            f"{_DELETE_TIMEOUT_S}s (arm={fired_via}; doomed_ids="
            f"{len(doomed_ids)}) — the next boot's CAPTURE_PHASE "
            f"will re-derive and retry; rows remain until then"
        )
    except Exception as _del_err:
        logger.warning(
            f"deferred DELETE_PHASE failed (arm={fired_via}; "
            f"doomed_ids={len(doomed_ids)}; err={_del_err!r}) — "
            f"the next boot's CAPTURE_PHASE will re-derive and retry",
            exc_info=True,
        )
    finally:
        # Clear the manager's stashed list so a re-entrant lifespan
        # (tests that re-instantiate the manager) doesn't re-fire.
        manager._pending_doomed_ids = []


async def _boot_rehydrate_question_packs(manager) -> None:
    """Boot rehydrate of pending question packs from the durable shadow.

    fix/question-pack-boot-rehydrate, 2026-10-19. Mid-flight QA channel
    (§5.4 durability): ``QuestionManager._packs`` is RAM-only and is
    wiped on every daemon restart, while the task handle
    (``status='paused'``, ``suspension_reason='awaiting_answer'`` +
    ``resume_target_turn_id``) and the durable ``instance_metadata``
    shadow ``question_pack_payload`` survive. Without this pass every
    answer after a restart 410s ``QUESTION_PACK_LOST`` until the
    per-instance fallback in ``_resolve_pack_or_raise``
    (answer_helper.py:235-251) rehydrates one pack at a time as
    answer requests come in.

    This helper is the SINGLE entry point for the boot pass and is
    invoked from ``lifespan`` AFTER ``manager.setup_worker_pool()``
    returns — ``PoolOrchestrator.setup`` (pool_orchestrator.py:245)
    is the only site that wires ``manager._task_repo`` and it runs at
    the end of ``setup_worker_pool``. The previous call site inside
    ``manager.initialize()`` ran BEFORE that wiring and was silently
    swallowed by the boot-never-fails try/except — a future
    AttributeError would vanish from the boot log again unless this
    loud-signal contract is preserved.

    Loud-signal contract:

    * ``_task_repo`` is ``None`` — ERROR-level log naming the missing
      wiring. This is a structural defect (someone broke the boot
      order) and must NEVER regress to a quiet WARNING.
    * ``_task_repo`` is set but the rehydrate method itself raises —
      ERROR-level (it's NOT a per-row error, which stays WARNING inside
      ``rehydrate_from_payloads``).
    * Pass returns 0 of M — INFO line
      ``question-packs rehydrated: 0 (candidates M)`` so a future
      candidate-set drift is visible.
    * Pass returns N of M — INFO line ``question-packs rehydrated: N``
      with candidate count appended when M > 0.
    """
    task_repo = getattr(manager, "_task_repo", None)
    if task_repo is None:
        # Loud ERROR — wiring defect. Per the boot-order contract
        # this helper is only called after setup_worker_pool() so a
        # missing task_repo is a regression that MUST surface.
        daemon_logger.error(
            "Question-pack boot rehydration SKIPPED: manager._task_repo "
            "is not wired. setup_worker_pool() must run BEFORE the "
            "rehydrate pass. Check daemon/api.py lifespan startup order."
        )
        return

    # Discover candidate set WITHOUT consuming the rehydrate pass's
    # per-row error handling — so the summary log has a real "candidates
    # considered" denominator. Mirrors the index-served prefix scan in
    # ``InstanceManager._rehydrate_question_packs_at_boot`` (status
    # 'paused' only, OQ-1 — no suspension_reason table scan).
    candidates_count = 0
    engine = getattr(manager, "_engine", None)
    if engine is not None:
        from sqlalchemy import text

        with engine.begin() as conn:
            rows = conn.execute(
                text("SELECT DISTINCT instance_id FROM task WHERE status = 'paused'")
            ).fetchall()
        candidates_count = sum(1 for r in rows if r[0])

    try:
        restored = await manager._rehydrate_question_packs_at_boot()
    except Exception as exc:  # noqa: BLE001 — structural pass error
        # Loud ERROR — distinguishes from the per-row WARNings inside
        # the method. Without this level the boot log could lose the
        # signal entirely if the inner try/except chain swallows.
        daemon_logger.error(
            "Question-pack boot rehydration FAILED (non-fatal but "
            "loud): %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        return

    if candidates_count > 0:
        daemon_logger.info(
            "question-packs rehydrated: %d (candidates=%d)",
            restored,
            candidates_count,
        )
    else:
        daemon_logger.info(
            "question-packs rehydrated: %d",
            restored,
        )


def _readyz_still_green(readiness_composite) -> bool:
    """Cheap still-green check for the +1 s arm (C5, council
    2026-10-12): the CALLER polls app.state.readiness_composite fresh
    on every tick (the composite has exactly one writer — the
    periodic readiness refresh loop — and one initial None at app
    setup). This predicate stays a pure O(1) attribute read; it never
    re-fetches /readyz (which would defeat the "cheap" purpose) and
    never touches the manager (the old manager._last_readiness_result
    cache had no writer and was removed). A None composite means
    "not green yet" — enforced at the call site.
    """
    try:
        return bool(getattr(readiness_composite, "ready", False))
    except Exception:
        return False


def inject_reports_live_view_root(config, data_dir) -> bool:
    """Inject the daemon-managed ``reports`` live-view root (D1).

    ari-tools Phase 3. The ``reports`` root is DAEMON-INJECTED, not
    operator-declared, for two reasons:

    1. its path derives from the RUNTIME ``data_dir``
       (``ENSEMBLE_DATA_DIR > DATA_DIR > ./data``) — a static
       ``config.yaml`` cannot express it; and
    2. an operator ``live_views.roots:`` block REPLACES the seed
       dict, so a config-declared root would silently vanish.

    Injection is IDEMPOTENT and NEVER overrides an operator-declared
    ``reports`` entry.

    🔴 The ``.resolve()`` is LOAD-BEARING (A-30 / architect §5.6 G1).
    ``data_dir``'s default chain ends at the RELATIVE ``"./data"`` ⇒
    an unresolved path yields ``"data/reports"`` ⇒ the filesystem
    resolver REFUSES a non-absolute root ⇒ every published page 404s
    behind a misleading "not configured" error.

    Fail-soft: a ``None`` ``data_dir`` leaves the root ABSENT (never a
    boot failure) — ``view_write`` then returns the typed "reports
    storage is not configured" envelope.

    Args:
        config: The loaded daemon config (its ``live_views.roots``
            mapping is mutated in place).
        data_dir: The runtime data dir — absolute or relative.

    Returns:
        True iff the root was injected by this call.
    """
    roots = getattr(getattr(config, "live_views", None), "roots", None)
    if not isinstance(roots, dict):
        return False
    if "reports" in roots:
        # An operator-declared entry is honoured verbatim.
        return False
    if data_dir is None:
        return False
    roots["reports"] = LiveViewsRootConfig(
        type="filesystem",
        path=str((Path(data_dir) / "reports").resolve()),
        allowed_extensions=["html"],
        description=(
            "Agent-written report pages (view_write). "
            "Daemon-injected — do not declare it in config.yaml."
        ),
    )
    return True


def inject_maintenance_results_live_view_root(config) -> bool:
    """Inject the daemon-managed ``maintenance-reports`` live-view root.

    BR-18 (Central Maintenance System — ``phase4-plan.md:56``).  All
    FOUR pinned elements of the registration:

    1. **Mechanism** — a daemon-injected LIFESPAN registration (this
       helper is called from ``lifespan``, mirroring
       :func:`inject_reports_live_view_root`).  NOT a static
       ``config.yaml`` absolute path: an operator ``live_views.roots:``
       block REPLACES the seed dict, so a config-declared root would
       silently vanish.
    2. **Root name** — ``maintenance-reports`` (a named root, sibling of
       ``designer-artifact`` / ``planning`` / ``tmp-images``).
    3. **Form** — the RELATIVE root ``.agents/maintenancer/RESULTS/``
       resolved at daemon startup against the PROMOTE-STABLE
       LIVE-INSTALL project root (host-portable; no absolute path lives
       in the config).  The resolution goes through the seeder's OWN
       helper (``maintenance_results_dir``), which the BE list route
       (BR-17) resolves ONCE at its module import; this registration
       SHARES that already-resolved value (``RESULTS_ROOT``) rather
       than resolving a second time, so the seeder (P1), the BE list
       route (BR-17) and this registration share ONE root basis AND ONE
       resolution moment BY CONSTRUCTION (plan Task 4.8 root-resolution
       note).  The basis is the INSTALL DIR (the ancestor that owns
       ``releases/``), NOT the release dir: a promote must never MOVE the
       artifact root.
    4. **Allowlist** — the ``.md`` renderer only (the extension gate on
       the root entry below), restricted to the ``run-*.md`` /
       ``receipt-*.md`` / ``INDEX.md`` filename patterns (the per-root
       FILENAME gate is wired on the live-views service at the same
       lifespan site; both gates read the same constants).

    Injection is IDEMPOTENT and NEVER overrides an operator-declared
    ``maintenance-reports`` entry (the same posture as the ``reports``
    root above).

    Fail-soft: the artifact root's absence is NOT a boot failure — the
    seeder creates the directory at first boot, and an install with no
    runs simply has no content to serve.
    """
    roots = getattr(getattr(config, "live_views", None), "roots", None)
    if not isinstance(roots, dict):
        return False
    if LIVE_VIEW_ROOT_NAME in roots:
        # An operator-declared entry is honoured verbatim.
        return False
    # ONE resolution moment: the router's already-resolved RESULTS_ROOT
    # (the router resolves it ONCE, at its module import, through the
    # seeder's OWN helper).  Re-resolving here would be the second
    # moment the two-moments question asks about; the BASIS logic stays
    # in the seeder helper and the VALUE is shared.
    root_dir = RESULTS_ROOT
    if not root_dir.is_absolute():
        # The filesystem resolver refuses a relative root — leave the
        # root ABSENT rather than publishing a path that can never
        # resolve (the uniform-404 posture, never a boot failure).
        return False
    roots[LIVE_VIEW_ROOT_NAME] = LiveViewsRootConfig(
        type="filesystem",
        path=str(root_dir.resolve()),
        allowed_extensions=list(LIVE_VIEW_ALLOWED_EXTENSIONS),
        description=(
            "Central Maintenance System run artifacts "
            "(.agents/maintenancer/RESULTS/). Daemon-injected — do not "
            "declare it in config.yaml."
        ),
    )
    return True


def _memoir_lane_llm_config(config: Any) -> dict[str, Any]:
    """The shared MEMOIR-LANE LLM config dict — ONE builder.

    Both memoir lanes (the reflection engine and the poignancy scorer)
    call the house HA facade (``daemon.services.llm_failover``), which
    reads the backup URL from the RAW dict. Without ``base_url_backup``
    in that dict the facade is built UNCONFIGURED: every attempt uses
    the primary and NO swap can ever occur.

    ONE builder for both lanes, because a per-lane copy of this dict is
    exactly how the ``base_url_backup`` key gets typo'd in one lane and
    not the other (the defect the reflection lane already paid for).

    Args:
        config: The loaded daemon config (its ``llm`` section supplies
            the base URLs, the API key and the model).

    Returns:
        The raw ``llm_config`` dict for the memoir-lane services.
    """
    llm = getattr(config, "llm", None)
    return {
        "base_url": getattr(llm, "base_url", None),
        # ``base_url_backup`` reaches the HA facade through the RAW dict
        # (never stripped). Without it the failover path can NEVER swap
        # (see ``daemon/services/llm_failover.py``).
        "base_url_backup": getattr(llm, "base_url_backup", None),
        "api_key": getattr(llm, "api_key", None),
        "model": getattr(llm, "model", None),
    }


def _reflection_llm_config(config: Any) -> dict[str, Any]:
    """The reflection lane's LLM config dict — the IMPORTABLE seam.

    The Memoir Store v2 reflection engine calls the LLM through the
    house HA facade (``daemon.services.llm_failover``), which reads the
    backup URL from the RAW dict. Without ``base_url_backup`` in that
    dict the facade is built UNCONFIGURED: every attempt uses the
    primary and NO swap can ever occur.

    This helper is the ONE place the dict is built. It is module-level
    (not a closure inside ``lifespan``) so the wiring can be pinned by
    a test that drives the REAL dict — an AST-only pin that read the
    dict's KEY NAMES could not see a typo'd ATTRIBUTE, which leaves the
    value permanently ``None`` while every key-spelling pin stays
    GREEN.

    Args:
        config: The loaded daemon config (its ``llm`` section supplies
            the base URLs, the API key and the model).

    Returns:
        The raw ``llm_config`` dict for
        :class:`~daemon.services.memoir_reflection_service.MemoirReflectionService`.
    """
    # THE SHARED BUILDER STAYS SHARED: the poignancy lane reads the same
    # dict and is out of scope for this change — so the builder itself is
    # NOT touched.  What THIS lane overrides is exactly ONE key: the
    # MODEL.
    #
    # THE REFLECTION LANE IS PURPOSE-BOUND: it asks for the cheap
    # ``quick`` lane (``ENSEMBLE_MEMOIR_REFLECTION_MODEL``, default
    # ``quick``), NOT the global ``OPENAI_MODEL`` (= ``agentic`` on
    # live) that the shared builder carries — a measured live call of the
    # REAL reflection prompt took 78.1 s on ``agentic`` and 19.2 s on
    # ``quick``.  The alias is resolved SERVER-SIDE by the proxy.
    #
    # THE OVERRIDE IS SCOPED TO A REAL CONFIG: the daemon's ``Config``
    # ALWAYS carries the ``memoir_reflection`` section (it is a field
    # with a default factory), so the production path always overrides.
    # A config WITHOUT that section is not a daemon config (it is a
    # hand-built stub), and there the shared builder's global model
    # stands — the lane's own per-tick knob is the authoritative copy of
    # the model anyway (``ReflectionSettings.model``), so the dict's
    # value is a bookkeeping copy, not the source of truth.
    section = getattr(config, "memoir_reflection", None)
    data = _memoir_lane_llm_config(config)
    if section is not None:
        lane_model = str(getattr(section, "model", None) or "quick").strip() or "quick"
        data["model"] = lane_model
    return data


def _poignancy_llm_config(config: Any) -> dict[str, Any]:
    """The POIGNANCY lane's LLM config dict — the IMPORTABLE seam.

    The Memoir Store v2 poignancy scorer calls the LLM through the same
    house HA facade as the reflection lane, so it needs the same raw
    dict — INCLUDING ``base_url_backup``, which is what makes the
    failover swap possible. It is built by the SHARED builder (see
    :func:`_memoir_lane_llm_config`) so the two lanes can never drift
    apart on the key set.

    Args:
        config: The loaded daemon config (its ``llm`` section supplies
            the base URLs, the API key and the model).

    Returns:
        The raw ``llm_config`` dict for
        :class:`~daemon.services.memoir_poignancy_service.MemoirPoignancyService`.
    """
    return _memoir_lane_llm_config(config)


def _make_scheduled_fire_redrive(manager: Any):
    """Build the scheduled-fire supervisor's re-drive callback.

    Module-level (NOT nested in ``lifespan``) so the pin can drive the
    REAL callback path: the lifespan wiring below passes THIS callable to
    the supervisor, so a pin against it is a pin against production — not
    against a test-side copy (the copy-goes-green failure mode).

    Two legs, both TRUTHFUL:

    * **instance-bearing** → the F2 entry ``manager.resume_processing_job``
      (make-claimable + wake, then the single-consumer CAS). NOT
      ``manager._schedule_explicit_handle_resume``: that method is
      KEYWORD-ONLY with FOUR MORE required kwargs, so the old positional
      call raised ``TypeError`` on EVERY attempt and the leg never
      repaired anything (the supervisor logged a refusal and moved on).
      The truthful outcomes are handled as they are:
      ``pending_redrive`` (the durable task was found + made claimable),
      the paused-resume legs (``resuming`` / ``already_resuming`` /
      ``wake_enqueued``) and the no-work cases (``None`` →
      ``no_task_found``; a refusal dict → surfaced as-is).

    * **instance-less** → the adapter's GUARDED re-dispatch entrypoint
      (``adapter.redrive_execution``): the same slot discipline as the
      fire path (the execution semaphore is acquired — the concurrency
      cap is never inflated by a re-drive) plus the age-cap and
      deferrable-target coverage the direct call skipped.
    """

    async def _scheduled_fire_redrive(candidate: dict) -> dict:
        """F2 make-claimable + wake, or adapter re-dispatch for no-instance.

        NIT-3: ``asyncio.CancelledError`` is a ``BaseException`` and
        escapes both legs' ``except Exception`` nets. The house
        discriminator (``sup._caller_cancel_requested`` — mirrors
        ``daemon/mcp/stdio_wrapper.py::_is_caller_cancelled``) splits the
        two cases: an OUTER cancel (this sweep task is being cancelled —
        shutdown) PROPAGATES; an INNER cancellation that escaped a nested
        await is logged LOUD and returned as a truthful refusal so the
        supervisor's per-candidate leg records it and the sweep continues.
        """
        import daemon.services.scheduled_fire_supervisor as _sup

        instance_id = candidate.get("instance_id")
        if instance_id:
            try:
                resumed = await manager.resume_processing_job(
                    instance_id, message="", silent=True, images=None,
                )
            except asyncio.CancelledError:
                if _sup._caller_cancel_requested():
                    raise
                logger.error(
                    "[SCHEDULED_SUPERVISOR_REDRIVE_CANCELLED] execution=%s "
                    "instance=%s leg=resume — an inner CancelledError "
                    "escaped ``resume_processing_job`` while this sweep task "
                    "is NOT being cancelled; returned as a refusal (the "
                    "cancel is NOT swallowed silently)",
                    str(candidate.get("execution_id"))[:8],
                    str(instance_id)[:8],
                )
                return {
                    "status": "refused",
                    "error": "cancelled_in_redrive",
                    "instance_id": instance_id,
                }
            except Exception as exc:  # noqa: BLE001 — fail-soft into supervisor
                return {"status": "refused", "error": str(exc)}
            if resumed is None:
                # ``invalid_or_missing_handle`` — there is no durable work
                # to re-drive. The row keeps its prior truthful status
                # (never-started stays never-started, count+1, bounded by
                # the cap) — a refusal, never a fake dispatch.
                return {
                    "status": "refused",
                    "error": "no_task_found",
                    "instance_id": instance_id,
                }
            if isinstance(resumed, dict):
                return resumed
            return {"status": "resuming", "instance_id": instance_id}
        # No instance handle — re-dispatch the fire through the adapter. The
        # source registry owns the adapters; find the one for this schedule.
        try:
            registry = manager.get_source_registry()
            adapter = registry.get(candidate.get("schedule_id"))
            if adapter is None or not hasattr(adapter, "redrive_execution"):
                return {"status": "refused", "error": "no_adapter"}
            outcome = await adapter.redrive_execution(
                candidate["execution_id"]
            )
            if isinstance(outcome, dict):
                return outcome
            return {"status": "refused", "error": "bad_adapter_outcome"}
        except asyncio.CancelledError:
            if _sup._caller_cancel_requested():
                raise
            logger.error(
                "[SCHEDULED_SUPERVISOR_REDRIVE_CANCELLED] execution=%s "
                "leg=adapter — an inner CancelledError escaped "
                "``redrive_execution`` while this sweep task is NOT being "
                "cancelled; returned as a refusal (the cancel is NOT "
                "swallowed silently)",
                str(candidate.get("execution_id"))[:8],
            )
            return {
                "status": "refused",
                "error": "cancelled_in_redrive",
                "execution_id": candidate.get("execution_id"),
            }
        except Exception as exc:  # noqa: BLE001
            return {"status": "refused", "error": str(exc)}

    return _scheduled_fire_redrive


def _wire_skills_router_services(manager: Any) -> None:
    """Wire the skills router's collaborators at BOOT — the production seam.

    Extracted verbatim from the ``lifespan`` block (a PURE MOVE: same
    statements, same order, same log call — one field added,
    ``capture_dispatcher=``) so the production wiring is
    callable — and therefore TESTABLE — as the real seam instead of a
    test-side COPY of it. A copy goes green when production drops the
    wiring; the real seam goes RED.

    TWO dispatchers live in this story and they are NOT the same handle:

    * the ROUTER's ``set_skill_job_dispatcher``
      (``daemon/routers/skills.py:183``) binds the module-level global the
      REST ``POST /api/skills/{id}/fix`` endpoint reads;
    * the SERVICE's ``SkillMetricsService.set_job_dispatcher``
      (``daemon/services/skill_metrics_service.py:327``) binds the handle the
      CAPTURED lane reads (``skill_metrics_service.py:812``) — the only
      production call site of ``SkillJobDispatcher.enqueue_capture``.

    The service binding ALSO happens manager-side (``daemon/manager.py:8221-8222``
    at this branch; ``:8196-8197`` in live v0.29.15 / base ``0efdf106f``), inside
    ``InstanceManager.set_job_queue_service``. Both seams bind the SAME
    ``manager._skill_job_dispatcher`` instance, so the operation is idempotent.
    """
    # Wire skills router services (Phase 6 Task 2 — REST API surface).
    # The skills router uses 4 service DI accessors (created via
    # ``create_service_dependency``) plus module-level globals
    # (trigger repo, job dispatcher, usage repo, lineage repo).
    # Both patterns are pulled from manager attributes that were
    # initialized earlier in this lifespan block — see
    # ``manager._skill_*`` wiring in daemon/manager.py.
    from daemon.routers.skills import (
        get_store,
        get_search,
        get_metrics,
        get_evolution,
        set_skill_trigger_repo,
        set_skill_job_dispatcher,
        set_skill_usage_repo,
    )

    # Phase 2 services — create_service_dependency accessors.
    # Each one returns a closure whose .set_service() setter is what
    # we call here. Defensive getattr on manager attributes in case
    # a future refactor skips one of the service constructions —
    # missing services will surface as 503s at request time rather
    # than crashing the lifespan. EACH attribute is resolved ONCE via
    # getattr below and the SAME resolved value feeds BOTH the guard
    # and the boot log call at the end of this function, so a manager
    # that lacks an attribute can never raise AttributeError out of
    # the LOG line either (partial-boot parity between guard and log).
    _skill_store_service = getattr(manager, "_skill_store_service", None)
    _skill_search_service = getattr(manager, "_skill_search_service", None)
    _skill_metrics_service = getattr(manager, "_skill_metrics_service", None)
    _skill_evolution_service = getattr(
        manager, "_skill_evolution_service", None
    )
    _skill_trigger_repo = getattr(manager, "_skill_trigger_repo", None)
    _skill_job_dispatcher = getattr(manager, "_skill_job_dispatcher", None)
    _skill_usage_repo = getattr(manager, "_skill_usage_repo", None)

    if _skill_store_service is not None:
        get_store.set_service(_skill_store_service)
    if _skill_search_service is not None:
        get_search.set_service(_skill_search_service)
    if _skill_metrics_service is not None:
        get_metrics.set_service(_skill_metrics_service)
    if _skill_evolution_service is not None:
        get_evolution.set_service(_skill_evolution_service)

    # Trigger repository — module-level global + setter (no factory).
    if _skill_trigger_repo is not None:
        set_skill_trigger_repo(_skill_trigger_repo)

    # Job dispatcher — module-level global + setter. This is the
    # chokepoint the ``POST /api/skills/{id}/fix`` endpoint calls into
    # to enqueue a ``skill_evolution`` JobItem on ``system_parallel_queue``.
    if _skill_job_dispatcher is not None:
        set_skill_job_dispatcher(_skill_job_dispatcher)

    # Job dispatcher — ALSO into the SkillMetricsService (the CAPTURED lane).
    # The ROUTER setter above binds the REST-facing dispatcher; the CAPTURE
    # lane reads a DIFFERENT handle — the metrics service's OWN
    # ``_skill_job_dispatcher`` (``daemon/services/skill_metrics_service.py:812``),
    # set through the service's own setter (``set_job_dispatcher``, :327).
    # Binding it HERE makes the PRODUCTION BOOT — not a test-side injection —
    # the owner of the capture lane's dispatcher.
    metrics_service = getattr(manager, "_skill_metrics_service", None)
    if metrics_service is not None and _skill_job_dispatcher is not None:
        metrics_service.set_job_dispatcher(_skill_job_dispatcher)

    # Usage repository — module-level global + setter. The
    # ``GET /api/skills/{id}/usage-records`` endpoint reads through
    # this repo for per-event usage history (vs. the metrics
    # service's aggregate view).
    if _skill_usage_repo is not None:
        set_skill_usage_repo(_skill_usage_repo)

    logger.info(
        "Skills router wired: store=%s search=%s metrics=%s evolution=%s "
        "triggers=%s dispatcher=%s usage_repo=%s capture_dispatcher=%s",
        _skill_store_service is not None,
        _skill_search_service is not None,
        _skill_metrics_service is not None,
        _skill_evolution_service is not None,
        _skill_trigger_repo is not None,
        _skill_job_dispatcher is not None,
        _skill_usage_repo is not None,
        # The CAPTURED lane's dispatcher handle (the capture enqueue path
        # reads the metrics service's own handle, not the router's) —
        # the SAME getattr-resolved values as the guards above.
        _skill_metrics_service is not None
        and getattr(
            _skill_metrics_service,
            "_skill_job_dispatcher",
            None,
        ) is not None,
    )


def _wire_live_view_interactive_service(
    app: Any, config: Any, manager: Any
) -> None:
    """Wire the interactive live-view WRITE lane at BOOT — the production seam.

    Extracted from the ``lifespan`` block (a PURE MOVE: same runtime
    import, same shared engine, same log lines) so the production
    wiring is CALLABLE — and therefore TESTABLE — as the real seam
    instead of a test-side copy. A copy goes green when production
    drops the wiring; the real seam goes RED.

    GATED ON ``config.live_views.enabled`` (FAIL-CLOSED). The
    interactive write lane is part of the live-views subsystem, whose
    own posture is that the passcode substrate is wired ONLY inside
    the ``if config.live_views.enabled:`` block. Building this service
    unconditionally left the public write lane live with live views
    DISABLED — fail-open. The guard lives HERE (not only at the call
    site) so the seam stays inert no matter who calls it; the lifespan
    also calls it from inside the same ``enabled`` block (one gate,
    two enforcements).

    The service is built on the manager's SHARED engine (the same
    SQLAlchemy engine every repository consumes — one engine for the
    process, never a second pool onto the same DB) and installed on
    ``app.state`` so the router can resolve it per request.

    FAIL-CLOSED ON FAILURE (the passcode substrate's posture): the
    import is a RUNTIME import — the service module may be absent on a
    sibling-module tree. A failure (missing module, DB/engine error)
    leaves the service UNWIRED; the router then answers the uniform
    404 on every interactive endpoint — the lane is never half-open.
    """
    if not bool(getattr(getattr(config, "live_views", None), "enabled", False)):
        # Live views disabled ⇒ the interactive lane stays INERT: no
        # service on ``app.state`` ⇒ the router's fail-closed 404.
        return
    try:
        from daemon.services.live_view_interactive_service import (
            LiveViewInteractiveService,
        )

        live_view_interactive_service = LiveViewInteractiveService(
            engine=manager.engine,
            # The per-view notify cap's knob section (2026-12-17). The
            # cap is PER VIEW ⇒ it binds the MAIN and the public-surface
            # sidecar alike (this router is shared).
            notify_cap=getattr(config, "live_view_notify_cap", None),
        )
        app.state.live_view_interactive_service = (
            live_view_interactive_service
        )
        daemon_logger.info(
            "[LiveViews] interactive write-path service ready"
        )
    except Exception as exc:
        daemon_logger.warning(
            "[LiveViews] interactive write-path service init failed "
            "(uniform 404 on the interactive lane): %s: %s",
            type(exc).__name__,
            exc,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context manager.
    
    Handles startup initialization and shutdown cleanup for all services.
    """
    # Import services here to avoid circular imports
    from daemon.manager import InstanceManager
    from daemon.config import (
        load_config,
        warn_default_allowed_models_applied,
        warn_deprecated_allowed_models_env,
        warn_deprecated_reasoning_echo_env,
        ephemeral_redirect_boot_state,
    )
    from daemon.services.job_queue_service import JobQueueService
    from daemon.services.job_lock_manager import JobLockManager
    from daemon.services.job_processor import JobProcessor
    from daemon.services.job_feedback_observer import JobFeedbackObserver
    from daemon.services.job_queue_mgmt_service import JobQueueMgmtService
    from daemon.services.dead_letter_service import DeadLetterService
    from daemon.services.job_recovery_service import (
        JobRecoveryService,
        emit_orphan_f1_boot_log,
        emit_defer_autopromote_boot_log,
    )
    from daemon.services.dispatch_event_bus import DispatchEventBus
    from daemon.sources.credentials import CredentialManager
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository
    from daemon.repositories.job_queue.lock_repository import LockRepository
    from daemon.repositories.job_queue.dead_letter_repository import DeadLetterRepository
    from daemon.repositories.instance.repository import SQLModelInstanceRepository
    from daemon.repositories import create_job_repository

    # Phase 2 T2.6 (ephemeral-split): the kill-switch is read ONCE at boot
    # from the PROCESS env — this first capture IS the boot read and it
    # emits the one startup line (INFO when clean; ERROR naming
    # "redirect=off, operator acknowledgement, gate=enforcing" or the
    # garbage literal).  Later env changes never take effect without a
    # restart; no runtime break-glass exists (leader L2).
    try:
        ephemeral_redirect_boot_state()
    except Exception as _eph_state_exc:  # noqa: BLE001 — boot must proceed
        daemon_logger.warning(
            "ephemeral redirect: boot-state capture skipped (%s)",
            _eph_state_exc,
        )

    # Load ensemble.json FIRST (database backend selection).
    # This is the chicken-and-egg resolution: ensemble_config picks the DB engine
    # *before* config.yaml is consulted. The default data_dir matches the
    # default location of the SQLite databases (`./data/`).
    # Precedence: ENSEMBLE_DATA_DIR > DATA_DIR > ./data. Falling back to DATA_DIR
    # keeps dev.sh (which historically only set DATA_DIR) working without changes.
    data_dir = Path(
        os.environ.get("ENSEMBLE_DATA_DIR")
        or os.environ.get("DATA_DIR")
        or "./data"
    )
    # rogue-containment (fix-round 2 / B5): surface a port-ownership
    # refusal record left by a PRIOR boot ONCE. This is the reader half of
    # the durable refusal marker: a refusing boot exits 78 and cannot
    # report past the exit, so the next boot reports it here. Placed in the
    # lifespan (not only in the pre-bind gate) so EVERY entry path —
    # including `uvicorn daemon.api:app` — surfaces the record. The gate
    # also calls this first; rotation makes the report exactly-once.
    try:
        from daemon.services.port_ownership import surface_refusal_marker

        surface_refusal_marker()
    except Exception as _refusal_marker_exc:  # noqa: BLE001 — boot must proceed
        daemon_logger.warning(
            "port-ownership: refusal-marker surface skipped (%s)",
            _refusal_marker_exc,
        )

    # DB-resolution guard (rogue-containment). The __main__ preflight
    # (before uvicorn) is the exit-78 owner on BOTH entry paths; this
    # lifespan call is a defense-in-depth backstop. Pinned behaviour
    # (fix-round 2 / N5): raising SystemExit(78) here propagates through
    # uvicorn's LifespanOn as a STARTUP FAILURE — `server.started` stays
    # False and `_serve_with_bind_retry`'s tail exits 3 (crash track),
    # which is the supervisor's retry signal. It is unreachable when the
    # preflight already ran (the preflight owns exit 78 there).
    from daemon.ensemble_config import (
        assert_db_resolution_sanctioned,
        assert_prod_dsn_sanctioned,
    )
    assert_db_resolution_sanctioned(data_dir)
    ensemble_config = EnsembleConfig.load_or_create(data_dir)
    # rogue-containment p2 (component B2): tier-1 prod-DSN fence as a
    # defense-in-depth backstop — unreachable when the preflight already
    # ran (the preflight owns exit 78 there). Same exit-3 mapping as the
    # tier-2 guard above: SystemExit(78) propagates through uvicorn's
    # LifespanOn as a STARTUP FAILURE (crash track).
    assert_prod_dsn_sanctioned(ensemble_config)
    app.state.ensemble_config = ensemble_config
    # Stash the data_dir so routers (e.g. database switch) can persist
    # ensemble.json updates to the same location the lifespan loaded it
    # from, without re-deriving the precedence chain themselves.
    app.state.data_dir = data_dir

    # Load config first
    config = load_config()

    # ── db-backed-settings P1 t6 ────────────────────────────────
    # Apply DB-backed overrides (fail-open) BETWEEN load_config and
    # InstanceManager: the manager constructs the daemon-wide LLM
    # semaphore from config.limits.llm_concurrency at __init__
    # (daemon/manager.py:555), so the mutation must land before the
    # manager exists. The returned snapshot is the PRISTINE
    # pre-override tier record consumed by the ONE shared resolver
    # (daemon/services/settings_service.resolve) and wired into the
    # settings router below (set_settings_resolution_snapshot).
    from daemon.config import raw_yaml_limits
    from daemon.services.settings_service import apply_db_settings_overrides

    config, settings_snapshot = apply_db_settings_overrides(
        config,
        ensemble_config,
        raw_yaml_limits=raw_yaml_limits(),
    )

    # ── Empress_Lovely_Care — the boot re-verify ────────────────────
    # The flag is a MANAGED KEY with a DB tier: the boot-apply above
    # already resolved it and published the per-key resolution record,
    # so the boot re-verify reads THAT record — at this point in the
    # lifespan there is NO manager and NO engine yet (the runtime
    # settings service is wired much further down), so the re-verify
    # must not reach for the router's service (it would be a 503) nor
    # for manager.engine (it does not exist yet). It NEVER raises: a
    # failure resolves unreadable (⇒ OFF) and the boot continues.
    from daemon.services import empress_lovely_care

    await empress_lovely_care.reverify_at_boot()

    # ─────────────────────────────────────────────────────────────
    # Phase 1 / clipboard-image-chat / Task 3 + Task 8 — wire the
    # transient image store BEFORE the routers are mounted, so the
    # routers see a non-None ``app.state.tmp_image_store``. The store
    # is filesystem-only (no DB, no manager dependency) — safe to
    # construct this early. Boot log shape mirrors
    # ``JobLockSweepService`` (see ``daemon/api.py:797-801``):
    # a single ``[TmpImages] ready: dir=… count=… max_bytes=…`` line
    # the merge-gate tester greps for.
    #
    # The factory helper ``build_tmp_image_store`` is the same one
    # the boot integration test calls directly to verify the wiring
    # shape — keeps the lifespan code symmetric with the test fixture.
    #
    # W1 (phase-1+3 review): the boot init is wrapped in a try/except
    # so an unwritable store dir (EACCES/ENOSPC) does not crash daemon
    # boot. On failure the store is set to ``None`` and the router
    # returns 503 for every ``/api/tmp_images`` endpoint (see
    # ``_get_store`` in ``daemon/routers/tmp_images.py``). The pattern
    # mirrors the waiting-children watchdog fail-soft above
    # (daemon/api.py:916-922) — boot always completes, a degraded
    # service is logged at ERROR with the exception.
    from daemon.services.tmp_image_store import build_tmp_image_store
    tmp_image_store_max_bytes = config.services.tmp_image_store_max_bytes
    try:
        tmp_image_store = build_tmp_image_store(
            data_dir=data_dir,
            max_bytes=tmp_image_store_max_bytes,
        )
    except Exception as tmp_image_store_boot_exc:
        tmp_image_store = None
        daemon_logger.error(
            f"[TmpImages] store init FAILED — tmp-images endpoints will "
            f"return 503 until the store is restored: {tmp_image_store_boot_exc}",
            exc_info=True,
        )
    app.state.tmp_image_store = tmp_image_store
    if tmp_image_store is not None:
        daemon_logger.info(
            f"[TmpImages] ready: dir={tmp_image_store.dir} "
            f"count={tmp_image_store.count()} "
            f"max_bytes={tmp_image_store_max_bytes}"
        )

    # Apply LLM-specific class-level config that must be set before any
    # ThinkingChatOpenAI instance is created. Mirrors what __main__.py does
    # for the `python -m daemon` entry point so that `uvicorn daemon.api:app`
    # works the same way.
    from daemon.graph import ThinkingChatOpenAI
    ThinkingChatOpenAI.reasoning_echo_disabled_models = list(
        config.llm.reasoning_echo_disabled_models or []
    )
    daemon_logger.info(
        f"[Config] reasoning_echo_disabled_models={ThinkingChatOpenAI.reasoning_echo_disabled_models} "
        f"(models matching these patterns will NOT echo reasoning_content; all others echo)"
    )
    # Release-pointer invariant boot check (relcur-pointer M2): CHEAP, LOUD,
    # NON-BLOCKING. Mirrors daemon/__main__.py — detects a dangling/mismatched
    # releases/current alias vs journal current without ever gating boot
    # (metadata drift != outage). Flag readable via last_boot_check().
    from daemon.services.release_pointer_check import (
        run_boot_check as _boot_release_pointer_check,
    )

    _boot_release_pointer_check()
    # Wire the OPENAI_STREAMING operator knob (CF-125s 524 fix). The
    # chokepoint ``clean_llm_config`` reads this class var when callers
    # don't pass an explicit streaming flag — see daemon/graph.py.
    ThinkingChatOpenAI.default_streaming = bool(config.llm.streaming)
    daemon_logger.info(
        f"[Config] default_streaming={ThinkingChatOpenAI.default_streaming} "
        f"(clean_llm_config injects streaming={ThinkingChatOpenAI.default_streaming} "
        f"when callers don't pass an explicit flag; OPENAI_STREAMING env var controls it)"
    )
    # Wire the OPENAI_REQUEST_GZIP operator knob. When True,
    # ``clean_llm_config`` attaches gzip-enabled httpx clients
    # (``http_client`` / ``http_async_client``) to the LangChain
    # ChatOpenAI constructor so every outbound LLM request body is
    # gzip-compressed on the wire. When False (default) no custom
    # clients are attached and the code path is byte-identical to
    # the pre-feature state. See daemon/services/llm_gzip.py for
    # the transport wrapper.
    ThinkingChatOpenAI.default_request_gzip = bool(config.llm.request_gzip)
    daemon_logger.info(
        f"[Config] default_request_gzip={ThinkingChatOpenAI.default_request_gzip} "
        f"(clean_llm_config attaches gzip httpx clients when True; "
        f"OPENAI_REQUEST_GZIP env var controls it)"
    )
    # Wire the L0 request-timeout inject-if-absent default
    # (llm-stream-stall-hardening). ``clean_llm_config`` reads this
    # ClassVar when a construction site omits ``request_timeout`` —
    # those sites previously had NO read deadline at all (∞: langchain
    # always passes timeout explicitly, so the SDK's 600s default
    # fallback is unreachable), so the inject is a pure tightening
    # ∞→610s. See daemon/graph.py.
    ThinkingChatOpenAI.default_request_timeout = int(
        config.llm.request_timeout
    )
    daemon_logger.info(
        f"[Config] default_request_timeout={ThinkingChatOpenAI.default_request_timeout}s "
        f"(clean_llm_config injects it when a site omits request_timeout "
        f"— tightening ∞→{ThinkingChatOpenAI.default_request_timeout}s; "
        f"OPENAI_REQUEST_TIMEOUT controls it)"
    )

    # Wire the S5 degenerate re-invoke cap (empty-response-guard Phase 1).
    # Mirrors __main__.py — the router reads the graph module global on
    # every routing decision; installed ONCE at boot from LimitsConfig
    # (yaml ``limits.empty_degenerate_reinvoke_cap`` /
    # env ``LIMITS_EMPTY_DEGENERATE_REINVOKE_CAP``); restart-required.
    import daemon.graph as _graph
    _graph.EMPTY_DEGENERATE_REINVOKE_CAP = int(
        config.limits.empty_degenerate_reinvoke_cap
    )
    daemon_logger.info(
        f"[Config] empty_degenerate_reinvoke_cap={_graph.EMPTY_DEGENERATE_REINVOKE_CAP} "
        f"(router stops re-invoking on reasoning-only/<think>-only empties at the cap)"
    )

    # Wire the turn-step budget (release 1 — REPORT-ONLY by default).
    # Mirrors __main__.py — the guard reads the graph module global on
    # every node entry, so a knob installed in ONE entry point is a
    # SILENT DEFAULT on the other. The install goes through the SHARED
    # helper so both entry points install the SAME values.
    # Restart-required. ``0`` = the guard is fully OFF; the mode is
    # ``report`` (records, never trips) until an operator flips it to
    # ``enforce``.
    _turn_budget_knobs = _graph.install_turn_step_budget_knobs(
        config.limits, log=daemon_logger
    )
    daemon_logger.info(
        f"[Config] turn_step_budget={_turn_budget_knobs['turn_step_budget']} "
        f"mode={_turn_budget_knobs['turn_step_budget_mode']} "
        f"durable_events={_turn_budget_knobs['turn_step_budget_durable_events']} "
        f"(0 = the guard is OFF; 'report' records and never trips)"
    )

    # Warn-once if the removed allowlist env var is still set (no-op when
    # load_config already emitted it)
    warn_deprecated_reasoning_echo_env()

    # Warn-once if the legacy OPENAI_ALLOWED_MODELS env var is the
    # effective source (no-op when load_config already emitted it).
    warn_deprecated_allowed_models_env()

    # Warn-once when the documented default applies — neither env var
    # set (sel-default-20260927). The module-level guard makes this a
    # no-op when load_config already emitted it; firing here means a
    # startup-only process still gets the WARNING exactly once.
    warn_default_allowed_models_applied()

    # Run RAG auto-test to verify LightRAG connectivity
    # This gracefully disables RAG if it's misconfigured (wrong API key, connection refused, etc.)
    # If RAG_IS_REQUIRED is set, the service will exit with an error on test failure.
    from daemon.rag import RAGRequiredError, auto_test_rag
    try:
        await auto_test_rag()
    except RAGRequiredError as e:
        daemon_logger.error(str(e))
        raise SystemExit(1)

    # Initialize CredentialManager BEFORE InstanceManager (BLOCKER 1 for Phase 2
    # of Database Tool Category). InstanceManager needs the singleton to wire
    # it into tool factories via closure injection.
    credential_manager = CredentialManager()

    # wi-3f5bea95 Phase 1: configure the db-offload seam (lazy executor +
    # admission gate) from the resolved config BEFORE any request can arrive.
    try:
        from daemon.services import db_offload as _db_offload
        _db_offload.configure(
            max_workers=getattr(config.limits, "db_offload_max_workers", None),
            drain_bound_s=getattr(config.limits, "db_offload_drain_bound_s", None),
            wait_warn_sum=getattr(config.limits, "db_offload_wait_warn_sum", None),
        )
    except Exception as _dbo_exc:
        logger.warning(
            "db_offload configure failed: %s", _dbo_exc
        )

    # Initialize InstanceManager
    manager = InstanceManager(
        config,
        ensemble_config,
        credential_manager=credential_manager,
        tmp_image_store=tmp_image_store,
        live_views_service=None,  # wired below after the manager is alive
    )
    # ── THE DRAIN GATE (2026-12-27) — the PROCESS OWNER's mark ──
    # The manager arms the process-global drain latch when it shuts down
    # (the "every shutdown path" arming).  That latch is PROCESS-WIDE,
    # so only the PROCESS OWNER may arm it: the composition root marks
    # the manager as the daemon's own manager.  A bare manager (a unit
    # test, an embedded use) must NOT arm a process-global switch — the
    # process keeps doing other work after that manager is done.
    manager._drain_latch_owner = True
    await manager.initialize()

    # ── SATELLITES (D10): the kingdom-node start-time satellite ensure ────
    # ONE placement (plan §7): immediately AFTER manager.initialize() and
    # BEFORE capture_boot_epoch. The audit table is created BEFORE the task
    # is scheduled (plan §8 / C) so the first audit write on a fresh boot
    # can never be audit-less. Bounded fire-and-forget: the task does NOT
    # gate readyz (a satellite is not a boot dependency) and it is cancelled
    # in the shutdown sequence below (the readiness-refresher pattern).
    # Role/duty gating lives INSIDE the ensure (the arming gate's five legs,
    # incl. the C1 physical-identity leg) — this hook is the main app only.
    try:
        from daemon.repositories.satellites.models import SatelliteAuditEvent
        from daemon.repositories.satellites.repository import (
            SatelliteAuditRepository,
        )
        from daemon.satellites.ensure import default_deps
        from daemon.satellites.ensure import satellite_ensure
        from daemon.satellites.manifest import load_manifest

        # M25: create ONLY the satellites table (``__table__.create``, as the
        # CLI does) — ``metadata.create_all`` would walk the ENTIRE model
        # catalog on every boot, and boot wall clock sits under the 120 s
        # boot SLO. ``checkfirst=True`` keeps re-boots idempotent.
        SatelliteAuditEvent.__table__.create(manager.engine, checkfirst=True)
        _satellite_audit_repo = SatelliteAuditRepository(manager.engine)
        app.state.satellite_audit_repository = _satellite_audit_repo
        # DD9: ONE manifest + ONE dependency bundle shared by the boot ensure
        # and the re-ensure monitor (the monitor's health check and the
        # ensure's action path must never drift apart).
        _sat_manifest = load_manifest()
        _sat_deps = default_deps(
            manifest=_sat_manifest,
            main_port=getattr(getattr(config, "daemon", None), "port", None),
            anomaly_service=getattr(manager, "anomaly_service", None),
        )
        # DD7: task-boundary done-callback (never raises) — logs the terminal
        # result / alarms + writes ``ensure:exception`` on a raised task.
        # DD3: roll-retry knobs from config.services (env overrides apply).
        try:
            from daemon.satellites.backoff import RollRetryParams
            from daemon.satellites.ensure import ensure_task_done_callback
            from daemon.satellites.ensure import make_default_alarm

            _svc = getattr(config, "services", None)
            _roll_retry = RollRetryParams(
                max_attempts=getattr(_svc, "satellites_roll_retry_max_attempts", 6),
                base_delay_s=getattr(_svc, "satellites_roll_retry_base_delay_s", 0.5),
                factor=getattr(_svc, "satellites_roll_retry_factor", 2.0),
                per_wait_cap_s=getattr(_svc, "satellites_roll_retry_per_wait_cap_s", 5.0),
                total_cap_s=getattr(_svc, "satellites_roll_retry_total_cap_s", 20.0),
            )
        except Exception:  # noqa: BLE001 — never wedge boot on a config hiccup
            from daemon.satellites.backoff import RollRetryParams
            from daemon.satellites.ensure import ensure_task_done_callback
            from daemon.satellites.ensure import make_default_alarm

            _roll_retry = RollRetryParams()

        _sat_task = asyncio.create_task(
            satellite_ensure(
                repo=_satellite_audit_repo,
                manifest=_sat_manifest,
                env_name=None,  # the arming gate resolves (and memoises) it
                main_port=getattr(getattr(config, "daemon", None), "port", None),
                metrics_env_value=os.environ.get("LIMITS_METRICS_LISTENER_PORT"),
                # M23: main_port_raw mirrors the RAW env tier config.yaml consumes
                # (`port: ${PORT:-8088}`, Phase-0 finding F3) — the resolved int
                # cannot surface an unstable/unresolved template value, the raw can.
                # PORT is the ONLY raw source: the YAML default (`:-8088`) already
                # beats any ambient DAEMON_PORT, so reading DAEMON_PORT here could
                # only manufacture a spurious fail-closed refusal.
                main_port_raw=os.environ.get("PORT"),
                anomaly_service=getattr(manager, "anomaly_service", None),
                # DD3: in-roll collision retry bounds (config.services knobs).
                roll_retry=_roll_retry,
                # DD9: the SHARED dependency bundle — the ensure and the
                # re-ensure monitor read the SAME probe/occupants/unit-state
                # seams (one source of truth, one set of fakes).
                deps=_sat_deps,
            ),
            name="satellite-ensure",
        )
        app.state.satellite_ensure_task = _sat_task
        _sat_task.add_done_callback(
            __import__("functools").partial(
                ensure_task_done_callback,
                repo=_satellite_audit_repo,
                alarm_fn=make_default_alarm(getattr(manager, "anomaly_service", None)),
                logger=daemon_logger,
                deployment_name="views",
            )
        )
        daemon_logger.info(
            "[Satellites] ensure scheduled (post-initialize, pre-boot-epoch)"
        )

        # ── DD9 (G8): the DEFAULT-ON re-ensure monitor ───────────────────
        # The boot ensure is no longer the ONLY chance a managed satellite
        # gets: a monitor loop runs BESIDE it (same deps, same audit ledger)
        # and re-runs the ensure with a bounded backoff while the kingdom-node
        # is up. It never touches a healthy satellite, never acts mid-roll and
        # never while the boot ensure is still in flight; at the attempt cap it
        # goes LOUD (`reensure:exhausted` + alarm) and then cools down.
        # Kill switch: `services.satellites_reensure_enabled` (env
        # `ENSEMBLE_SATELLITES_REENSURE`, house false tokens) — disabled ⇒ the
        # loop NEVER starts (one INFO log, no audit rows).
        try:
            from daemon.satellites.monitor import SatelliteReEnsureMonitor

            _reensure_svc = getattr(config, "services", None)
            _reensure_enabled = bool(
                getattr(_reensure_svc, "satellites_reensure_enabled", True)
            )
            # Ambient operator kill switch wins over the config knob (the same
            # house rule identity.py applies to ENSEMBLE_SATELLITES_ENSURE:
            # an explicit false token in the environment disables the lane).
            _reensure_switch = os.environ.get("ENSEMBLE_SATELLITES_REENSURE")
            if _reensure_switch is not None:
                _reensure_token = str(_reensure_switch).strip().lower()
                if _reensure_token in ("0", "false", "no", "off"):
                    _reensure_enabled = False

            async def _sat_ensure_again() -> Any:
                """The monitor's ensure call — the UNCHANGED entry point."""
                return await satellite_ensure(
                    repo=_satellite_audit_repo,
                    manifest=_sat_manifest,
                    env_name=None,
                    main_port=getattr(getattr(config, "daemon", None), "port", None),
                    metrics_env_value=os.environ.get("LIMITS_METRICS_LISTENER_PORT"),
                    main_port_raw=os.environ.get("PORT"),
                    anomaly_service=getattr(manager, "anomaly_service", None),
                    roll_retry=_roll_retry,
                    deps=_sat_deps,
                )

            async def _sat_main_up() -> bool:
                """The main is up — the importable ASYNC gate.

                ``probe.satellites_main_up`` owns the rule (boot epoch AND the
                main is SERVING: the composite OR the main's own listener).
                The gate is a COROUTINE by design — the monitor awaits it
                (``await self._main_up()``); collapsing it without awaiting
                is the C1 defect (``bool(<coroutine>)`` is always True).
                """
                from daemon.satellites.probe import satellites_main_up

                return await satellites_main_up(
                    composite=getattr(app.state, "readiness_composite", None),
                    main_host=getattr(getattr(config, "daemon", None), "host", None),
                    main_port=getattr(getattr(config, "daemon", None), "port", None),
                )

            def _sat_ensure_in_flight() -> bool:
                """True while the boot ensure task is still running."""
                task = getattr(app.state, "satellite_ensure_task", None)
                return task is not None and not task.done()

            _sat_monitor = SatelliteReEnsureMonitor(
                manifest=_sat_manifest,
                ensure_fn=_sat_ensure_again,
                repo=_satellite_audit_repo,
                alarm=make_default_alarm(getattr(manager, "anomaly_service", None)),
                logger_=daemon_logger,
                main_up_fn=_sat_main_up,
                ensure_in_flight_fn=_sat_ensure_in_flight,
                deps=_sat_deps,
                enabled=_reensure_enabled,
                initial_delay_s=float(
                    getattr(_reensure_svc, "satellites_reensure_initial_delay_s", 45.0)
                ),
                interval_s=float(
                    getattr(_reensure_svc, "satellites_reensure_interval_s", 30.0)
                ),
                base_backoff_s=float(
                    getattr(_reensure_svc, "satellites_reensure_base_backoff_s", 2.0)
                ),
                max_backoff_s=float(
                    getattr(_reensure_svc, "satellites_reensure_max_backoff_s", 120.0)
                ),
                max_attempts=int(
                    getattr(_reensure_svc, "satellites_reensure_max_attempts", 5)
                ),
                cooldown_s=float(
                    getattr(_reensure_svc, "satellites_reensure_cooldown_s", 600.0)
                ),
            )
            app.state.satellite_reensure_monitor_task = _sat_monitor.start()
            _monitor_task = app.state.satellite_reensure_monitor_task
            if _monitor_task is not None:
                from daemon.satellites.monitor import monitor_task_done_callback

                _monitor_task.add_done_callback(
                    __import__("functools").partial(
                        monitor_task_done_callback,
                        alarm_fn=make_default_alarm(
                            getattr(manager, "anomaly_service", None)
                        ),
                        logger=daemon_logger,
                    )
                )
            daemon_logger.info(
                "[Satellites] re-ensure monitor %s (default ON; DD9/G8)",
                "scheduled" if _reensure_enabled else "disabled (kill switch)",
            )
        except Exception as _monitor_err:  # noqa: BLE001 — never wedges boot
            daemon_logger.warning(
                "[Satellites] re-ensure monitor wiring failed (boot continues): %s",
                _monitor_err,
            )
            # X14: a monitor that never starts is a SILENT safety net ⇒ ALARM
            # (the house alarm: category satellite-ensure, severity major).
            # The boot stays NON-FATAL (the warning above) — the alarm only
            # makes the dead safety net LOUD.
            try:
                await make_default_alarm(getattr(manager, "anomaly_service", None))(
                    "reensure:monitor-wiring-failed",
                    {
                        "phase": "monitor-block",
                        "summary": (
                            "the satellites re-ensure monitor FAILED to wire — the "
                            "default-ON re-ensure safety net is NOT running "
                            f"({type(_monitor_err).__name__}: {_monitor_err})"
                        ),
                        "suspected_cause": "monitor-wiring-failure",
                    },
                )
            except Exception as _alarm_err:  # noqa: BLE001 — an alarm never wedges boot
                daemon_logger.error(
                    "[Satellites] re-ensure monitor wiring alarm failed: %s",
                    _alarm_err,
                )
    except Exception as _sat_err:  # noqa: BLE001 — never wedges boot
        daemon_logger.warning(
            "[Satellites] ensure scheduling failed (boot continues): %s", _sat_err
        )
        # X14 (approver item 6): a failure BEFORE the monitor block (e.g. the
        # manifest load raising) leaves the default-ON re-ensure safety net
        # UNWIRED — and this handler used to swallow exactly that with only a
        # WARNING (NO alarm): the same class of hole this release fixes, in the
        # piece that runs unattended. The house alarm fires here in the SAME
        # single-dict shape as the in-block site above, tagged
        # phase="outer-block" so triage can tell the two wirings apart.
        # The alarm NEVER wedges boot (a failed alarm logs ERROR, below) and
        # the boot-continues semantics are unchanged.
        try:
            from daemon.satellites.ensure import (
                make_default_alarm as _sat_make_default_alarm,
            )

            _sat_err_text = f"{type(_sat_err).__name__}: {str(_sat_err)[:200]}"
            await _sat_make_default_alarm(
                getattr(manager, "anomaly_service", None)
            )(
                "reensure:monitor-wiring-failed",
                {
                    "phase": "outer-block",
                    "summary": (
                        "the satellites re-ensure monitor was NEVER WIRED "
                        "(phase=outer-block) — a failure BEFORE the monitor "
                        "block left the default-ON re-ensure safety net NOT "
                        "running (the boot continues) "
                        f"({_sat_err_text})"
                    ),
                    "error": _sat_err_text,
                    "suspected_cause": "monitor-wiring-failure",
                    "boot_continues": True,
                },
            )
        except Exception as _alarm_err:  # noqa: BLE001 — an alarm never wedges boot
            daemon_logger.error(
                "[Satellites] re-ensure monitor wiring alarm failed: %s",
                _alarm_err,
            )

    # Stop-frozen heartbeat amnesty (incident r-20260929-170301-0cb2):
    # capture THIS process's boot epoch, in DB time, as the anchor for
    # heartbeat-staleness evidence (readiness queue_freshness excludes
    # pre-epoch beats; StaleTaskRecovery clocks stop-frozen tasks from
    # the epoch). Placed immediately after the engine exists and
    # before any worker can write heartbeats — every beat older than
    # this instant belongs to a dead process. Best-effort: on failure
    # the epoch stays None and consumers fall back to legacy
    # (stricter) freshness semantics.
    from daemon.services.boot_epoch import capture_boot_epoch

    capture_boot_epoch(manager.engine)

    # ── Hard-reboot recovery (G2): reset message_queue rows stranded in
    # 'processing' by the pre-reboot process. Placement: AFTER
    # capture_boot_epoch (the predicate is boot-epoch-relative, so the
    # epoch must exist first) and BEFORE setup_worker_pool (no claimer
    # may start against the stranded rows). Reset-only — never
    # re-dispatches. Three-layer never-wedge: per-row + per-pass inside
    # the service, lifespan-level here.
    try:
        from daemon.services.message_queue_boot_recovery import recover_stuck_messages_on_startup
        recover_stuck_messages_on_startup(manager._queue_repository, get_boot_epoch())
    except Exception as mq_boot_exc:  # noqa: BLE001
        logger.warning("Message-queue boot recovery failed (never wedges boot): %s", mq_boot_exc)

    # Phase-2 critical-notes boot-state probe (B2 fix): the probe needs
    # the LIVE engine, which only exists after manager.initialize().
    # Injected here rather than inside load_config — config load runs
    # before any engine exists, and the previous in-load_config probe
    # imported a nonexistent ``get_db_engine`` (deferred on every
    # boot). Best-effort / never raises.
    from daemon.config import probe_critical_notes_boot_state

    probe_critical_notes_boot_state(engine=manager.engine)

    # Execution Gate: clear any leases left behind by a previous
    # process that died mid-execution. Done HERE (and awaited) so
    # the first ``gate.run`` after startup is guaranteed to see a
    # clean state. Doing it inside ``setup_worker_pool`` would
    # schedule-and-return-0 under the running event loop, leaving up
    # to a 5-minute window where a fresh ``gate.run`` could
    # contend against a stale lease from the previous process.
    cleared_leases = await manager._execution_gate.recover_stale_leases()
    if cleared_leases:
        daemon_logger.warning(
            f"[Startup] Cleared {cleared_leases} stale execution lease(s) "
            "from previous process"
        )

    # Set up worker pool for message processing
    manager.setup_worker_pool()
    start_time = time.time()

    # ─────────────────────────────────────────────────────────────────
    # Boot rehydrate of pending question packs (fix/question-pack-boot-
    # rehydrate, 2026-10-19). Mid-flight QA channel (§5.4): RAM packs
    # are lost on restart while the task handle
    # (``suspension_reason='awaiting_answer'`` + ``resume_target_turn_id``)
    # survives — without this pass every answer after a restart 410s
    # QUESTION_PACK_LOST until the per-instance fallback in
    # ``_resolve_pack_or_raise`` rehydrates one at a time. The earlier
    # call site lived inside ``manager.initialize()`` but that runs
    # BEFORE ``setup_worker_pool()`` (which assigns ``self._task_repo``
    # at pool_orchestrator.py:245) — the rehydrate method dereferences
    # ``self._task_repo.find_suspended_turn_for_answer``, so the early
    # call raised AttributeError and was silently swallowed by the
    # boot-never-fails try/except. THIS site is the single ordered
    # entry point after wiring is complete. Per-instance failures stay
    # WARNING (best-effort rehydrate of a single shadow row); a missing
    # ``self._task_repo`` is a wiring defect and is logged at ERROR
    # level so a future regression is visible from the boot log
    # instead of buried in a WARN line.
    await _boot_rehydrate_question_packs(manager)

    # Initialize MigrationWorker (SQLite → PostgreSQL migration orchestrator).
    # Must be created AFTER manager.initialize() so the worker can read the
    # live engine dialect, ensemble_config, and write guard from the manager.
    # The router resolves the worker from app.state.migration_worker.
    from daemon.services.migration_worker import MigrationWorker
    app.state.migration_worker = MigrationWorker(manager)

    # Section 1 / T5 + T8 — wire the MaintenanceApiService AFTER
    # ``manager.initialize()`` (the lock + repo + job handle are built
    # inside ``manager.initialize()``; the service is constructed here
    # because it needs ``manager._maintenance_service`` for the idle
    # advisory probe, which exists after ``manager.initialize()``
    # returns). Stash on ``app.state`` for the router dependency
    # ``get_maintenance_api_service``.
    from daemon.services.maintenance_api_service import MaintenanceApiService

    maintenance_api_service = MaintenanceApiService(
        config=manager.config.persistence,
        checkpointer=manager._checkpointer,
        cleanup_job=manager._checkpoint_cleanup_job,
        runs_repo=manager._maintenance_runs_repo,
        run_lock=manager._maintenance_run_lock,
        maintenance_service=manager._maintenance_service,
    )
    manager._maintenance_api_service = maintenance_api_service
    app.state.maintenance_api_service = maintenance_api_service

    # ─────────────────────────────────────────────────────────────────
    # P3 / decision (f) / D-P3.9 — deferred DELETE_PHASE for the
    # env-poison purge. The CAPTURE_PHASE ran synchronously during
    # manager.initialize() (manager.py:843 → queue repo
    # capture_doomed_ids_and_audit). The doomed-id list is stashed
    # on the manager as ``_pending_doomed_ids``. We launch a
    # background asyncio task that fires on (readyz-green still
    # true AND +1 s elapsed) OR (+5 s elapsed) per D-P3.9 precedence:
    #   - The +1 s arm is the cheap "still-green" re-check (rides
    #     an already-warm pool + a single boolean). It guarantees
    #     the DELETE never runs in the same readyz-green window
    #     as the boot path.
    #   - The +5 s arm is the hard wall-clock floor — guarantees
    #     the deferred DELETE cannot pile up faster than the queue
    #     can drain (a wedged readyz would otherwise block the
    #     +1 s arm forever; the +5 s arm fires regardless).
    # Bounded: 5-min timeout on the DELETE (matches the decisions
    # (f) failure-modes table — DELETE blocking pool forever is
    # logged WARN + releases).
    # ─────────────────────────────────────────────────────────────────
    doomed_ids = getattr(manager, "_pending_doomed_ids", None) or []
    if doomed_ids:
        delete_doomed_task = asyncio.create_task(
            _deferred_delete_doomed_ids(manager, app, doomed_ids),
            name="deferred-delete-doomed-ids",
        )
        app.state.delete_doomed_task = delete_doomed_task
        logger.info(
            f"P3/decision-f deferred DELETE_PHASE armed: "
            f"{len(doomed_ids)} doomed id(s) — fires on "
            f"(readyz-green AND +1s) OR (+5s) per D-P3.9"
        )
    else:
        logger.info(
            "P3/decision-f deferred DELETE_PHASE: no doomed ids "
            "(operator gate QUEUE_DISCARD_ON_STARTUP may be off, or "
            "no rows matched the doomed predicate; DELETE no-ops)"
        )

    # Section 1 / T7 — kill-switch boot log (ONE INFO line when OFF,
    # the PlaneSyncWatchdog no-key precedent — AM-13). INV-1 note: the
    # switch gates the API surface ONLY; the auto-cycle env dual-arm
    # is untouched (auto stays destructive-if-armed while the manual
    # API refuses — correct by design; runbook documents it).
    from daemon.constants import MAINTENANCE_ENDPOINTS_ENABLED

    if not MAINTENANCE_ENDPOINTS_ENABLED:
        daemon_logger.info(
            "Maintenance endpoints DISABLED: MAINTENANCE_ENDPOINTS_ENABLED=0 "
            "(endpoints 2–5 will 503; /availability renders "
            "state='kill_switched')"
        )

    # Section 1 / T8 — the maintenance boot sweep (AM-7) runs inside
    # ``manager.initialize()`` immediately BEFORE the maintenance
    # service starts (W1 retry + W2 structural ordering — see
    # ``daemon/services/maintenance_boot_sweep.py``); nothing left to
    # do here.

    # Initialize JobQueueService with shared engine from manager
    # Set create_tables=True to ensure job_queue_items table is created
    job_repository = create_job_repository(engine=manager.engine, create_tables=True)
    
    # Create LockRepository for job lock persistence
    lock_repo = LockRepository(engine=manager.engine)
    # Seam ``job-lock-reaper-act`` — the HOLDER-DERIVED leg's arming
    # gate. A CONFIG knob (NOT a managed key: the engine resolver never
    # consults the settings service, so a registry entry alone would be
    # a DEAD OVERRIDE). Read ONCE here, at BOOT ⇒ RESTART-SCOPED. The
    # default (False) keeps the new leg REPORT-ONLY; the PRE-EXISTING
    # terminality sweep is untouched and stays ALWAYS-ON.
    #
    # ``sweep_interval_seconds`` is the SAME config value the sweep
    # service ticks on (``config.services.job_lock_sweep_interval_seconds``
    # — the single source of truth). It is the second term of the
    # freshness guard's EFFECTIVE BOUND
    # (``max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, interval)``), resolved
    # ONCE here at BOOT: the guard's race window therefore moves WITH the
    # configured interval instead of silently re-opening the §10 hazard.
    # It never arms the lane and it never NARROWS the guard (the 120 s
    # floor always holds).
    job_lock_manager = JobLockManager(
        lock_repo=lock_repo,
        holder_derived_reclaim_enabled=(
            config.services.job_lock_sweep_holder_derived_reclaim_enabled
        ),
        sweep_interval_seconds=config.services.job_lock_sweep_interval_seconds,
    )

    # JobLockManager: clear any job locks left behind by a previous
    # process that died mid-execution (C12). Companion to the
    # Execution Gate's recover_stale_leases() above — same purpose,
    # different table. Done HERE (awaited) so the first
    # ``acquire_queue_lock`` after startup is guaranteed to see a
    # clean state. Wrapped in try/except so a sweep failure (e.g. a
    # pre-existing DB state that doesn't match the C12 query) does
    # not crash startup — the alternative would leave the daemon
    # unable to recover from a previously-broken state.
    try:
        cleared_locks = await job_lock_manager.recover_stale_job_locks()
        if cleared_locks:
            daemon_logger.warning(
                f"[Startup] Cleared {cleared_locks} stale job lock(s) "
                "from previous process"
            )
    except Exception as sweep_err:  # noqa: BLE001
        daemon_logger.warning(
            f"[Startup] Job lock recovery sweep failed (non-fatal): "
            f"{type(sweep_err).__name__}: {sweep_err}"
        )

    # bash-tool orphan reaper (plan 1.3; SHIPPED): durable-writer wiring.
    # Construct the repository from manager.engine and inject it into the
    # bash process registry singleton (the manager._watcher_repo storage
    # pattern, api.py:962). Tools never import the repo directly (no
    # import cycle; bash.py header note) — they read the injected writer.
    # Writer-unset ordering (plan D3 adjudication 2): bash calls landing
    # BEFORE this wiring produce NO row (pre-wiring callers are
    # direct-coroutine/test lanes). THIS seam is write-side only — the
    # kill lanes (terminal sweep / shutdown / boot reconcile / Phase-4
    # enumeration) live in daemon/services/bash_spawn_reaper.py.
    bash_spawn_repo = None
    try:
        from daemon.repositories.bash_spawn import BashSpawnRepository
        from daemon.services.bash_spawn_reaper import (
            CURRENT_BOOT_ID as _bash_reaper_boot_id,
        )
        from daemon.tools.bash import get_bash_process_registry

        bash_spawn_repo = BashSpawnRepository(engine=manager.engine)
        get_bash_process_registry().set_durable_writer(bash_spawn_repo)
        daemon_logger.info(
            f"[Startup] bash spawn durable registry wired "
            f"(boot_id={_bash_reaper_boot_id[:8]})"
        )
    except Exception as bash_spawn_err:  # noqa: BLE001
        daemon_logger.warning(
            f"[Startup] bash spawn durable registry wiring failed "
            f"(non-fatal, bash tool proceeds without durable rows): "
            f"{type(bash_spawn_err).__name__}: {bash_spawn_err}"
        )

    # bash-tool orphan reaper Phase 3 (task 3.2) — M1(c): the one-shot
    # boot reconcile is NO LONGER awaited in the lifespan. N rows × full
    # clamped TERM grace used to run serially on the startup critical
    # path, blocking API readiness. It stays ONE-SHOT, non-fatal and
    # failure-isolated: it now runs as a post-startup background task
    # (created here, never awaited); the S3 semantics (DB fault ⇒
    # WARNING, boot proceeds) hold — a fault inside the task logs and
    # dies with the task, never the lifespan. Honors the boot leg knob
    # (ENSEMBLE_BASH_ORPHAN_REAPER_BOOT_SWEEP) and the lane sweep
    # deadline (LANE_SWEEP_DEADLINE_SECONDS).
    try:
        from daemon.services.bash_spawn_reaper import (
            reconcile_stale_bash_spawns,
        )

        async def _bash_reconcile_background() -> None:
            try:
                cleared = await reconcile_stale_bash_spawns(
                    repo=bash_spawn_repo
                )
                if cleared:
                    daemon_logger.info(
                        f"[Startup] Reconciled {cleared} stale bash spawn "
                        "row(s) from previous process"
                    )
            except Exception as bash_reconcile_err:  # noqa: BLE001
                daemon_logger.warning(
                    f"[Startup] bash spawn reconcile failed (non-fatal): "
                    f"{type(bash_reconcile_err).__name__}: "
                    f"{bash_reconcile_err}"
                )

        _bash_reconcile_task = asyncio.create_task(
            _bash_reconcile_background()
        )
        # Keep a strong reference so the task cannot be GC'd mid-run
        # (fire-and-forget tasks need a live reference).
        _BASH_RECONCILE_BG_TASKS.add(_bash_reconcile_task)
        _bash_reconcile_task.add_done_callback(
            _BASH_RECONCILE_BG_TASKS.discard
        )
    except Exception as bash_reconcile_err:  # noqa: BLE001
        daemon_logger.warning(
            f"[Startup] bash spawn reconcile scheduling failed (non-fatal): "
            f"{type(bash_reconcile_err).__name__}: {bash_reconcile_err}"
        )

    # ─────────────────────────────────────────────────────────────
    # bash-spawn registry retention sweep (census A2 fix,
    # 2026-11-21) — PERIODIC companion lane. The five piggyback
    # lanes left closed-row retention boot-only (prune ran solely
    # inside the one-shot reconcile) and reaping cadence ==
    # instance-terminalization cadence (stall mode), so the
    # registry grew unbounded between boots. This lane ticks
    # every ENSEMBLE_BASH_REAPER_RETENTION_INTERVAL_SECONDS
    # (default 900s): prunes REAPED rows past the 30d window and
    # sweeps OPEN rows whose owning instance is TERMINAL through
    # the existing ``sweep_instance`` machinery (all D8/D9 guards
    # inherited). Honors the master switch
    # (ENSEMBLE_BASH_ORPHAN_REAPER) BEFORE any repository touch —
    # OFF ⇒ counted + rate-limited-logged no-op, never silent.
    # ALWAYS-ON wiring (enabled hardcoded True — the constructor
    # kwarg is an internal test seam, same shape as the
    # tmp-image sweep). First tick runs IMMEDIATELY inside the
    # loop, so the boot-time state gets its first prune without a
    # separate synchronous pre-tick.
    # ─────────────────────────────────────────────────────────────
    try:
        from daemon.services.bash_spawn_reaper import (
            BashSpawnRetentionSweepService,
        )

        bash_spawn_retention = BashSpawnRetentionSweepService(
            repo=bash_spawn_repo,
            instance_repo=SQLModelInstanceRepository(
                engine=manager.engine
            ),
        )
        bash_spawn_retention.start()
        app.state.bash_spawn_retention = bash_spawn_retention
        daemon_logger.info(
            "[Startup] bash spawn retention sweep started "
            f"(interval="
            f"{bash_spawn_retention._interval_seconds}s)"
        )
    except Exception as bash_retention_err:  # noqa: BLE001
        daemon_logger.warning(
            "[Startup] bash spawn retention sweep wiring failed "
            f"(non-fatal): {type(bash_retention_err).__name__}: "
            f"{bash_retention_err}"
        )

    # Create queue repository for job queue management
    queue_repo = JobQueueRepository(engine=manager.engine)

    # Create watcher repository for job lifecycle subscriptions
    from daemon.repositories.job_queue.watcher_models import JobWatcher
    from daemon.repositories.job_queue.watcher_repository import JobWatcherRepository
    JobWatcher.metadata.create_all(manager.engine)
    watcher_repo = JobWatcherRepository(engine=manager.engine)
    manager._watcher_repo = watcher_repo  # Store on manager for tools access

    # Option A depth 3 (fix e8a61da3 — usage-limit retry-supersede
    # double-silence): stored-watch quarantine repository + table.
    # Explicit ``metadata.create_all`` next to the JobWatcher
    # precedent above covers engines whose manager-level create_all
    # ran before this model module was imported.
    from daemon.repositories.job_queue.stored_watch_models import StoredWatch
    from daemon.repositories.job_queue.stored_watch_repository import (
        StoredWatchRepository,
    )
    StoredWatch.metadata.create_all(manager.engine)
    stored_watch_repo = StoredWatchRepository(engine=manager.engine)
    manager._stored_watch_repo = stored_watch_repo

    # Phase A of agent-prompt-immutability: prompt_versions +
    # prompt_audit_events (R2 mitigation). Brand-new tables — the
    # .sql migration runner applies them on SQLite, but we
    # explicitly create_all here to cover engines whose
    # manager-level create_all ran before the prompt_version model
    # module was imported (same StoredWatch precedent above).
    # The fresh-table contract (no _ensure_postgres_columns mirror
    # needed) is documented in the migration header + models.
    from daemon.repositories.prompt_version.models import (
        PromptAuditEvent,
        PromptTemplateBaseline,
        PromptVersion,
    )
    PromptVersion.metadata.create_all(manager.engine)
    PromptAuditEvent.metadata.create_all(manager.engine)

    # Phase C — User Directive #5A custom-agent config table
    # (``custom_agent_configs`` — the R-A1/R-A2 backing store).
    # Brand-new table; same create_all precedent as
    # PromptVersion / PromptAuditEvent / PromptTemplateBaseline
    # above. The .sql migration handles SQLite; the model
    # handles PG. No ``_ensure_postgres_columns`` mirror needed.
    from daemon.repositories.custom_agent_configs.models import (
        CustomAgentConfig,
    )
    CustomAgentConfig.metadata.create_all(manager.engine)

    # agent-secrets P1 (2026-10-17, plan f11965039) —
    # ``secrets`` + ``secrets_audit`` are the two new tables
    # that back the in-process ``SecretService``. The
    # ``secrets`` table holds the Fernet-encrypted secret
    # rows; ``secrets_audit`` is the append-only audit log
    # for the three P1 actions (``create`` / ``read_public`` /
    # ``retire``). Both are brand-new tables — same
    # create_all precedent as PromptVersion /
    # PromptAuditEvent / CustomAgentConfig / PromptTemplateBaseline
    # above. The .sql migration handles SQLite; the model
    # handles PG. No ``_ensure_postgres_columns`` mirror
    # needed.
    from daemon.repositories.secrets.models import Secret, SecretAuditEvent
    Secret.metadata.create_all(manager.engine)
    SecretAuditEvent.metadata.create_all(manager.engine)

    # nest-ops (2026-10-21) — ``instance_ops_audit`` is the single new
    # table that backs the ``instance_ops`` privileged tool category
    # (the audit ledger for the 6 act tools). Brand-new table — the
    # same create_all precedent as the secrets pair above; the .sql
    # migration handles SQLite and the model handles PG. No
    # ``_ensure_postgres_columns`` mirror needed.
    from daemon.repositories.instance_ops.models import InstanceOpsAudit
    InstanceOpsAudit.metadata.create_all(manager.engine)

    # ari-voice (2026-10-25) — ``notify_audit`` is the single new table
    # that backs the ``notify-user`` privileged tool category (the
    # ``notify_user`` tool's audit ledger AND its rate-limit budget
    # source). Brand-new table — the same create_all precedent as the
    # secrets pair and the instance_ops pair above; the .sql migration
    # (20261025_000001) handles SQLite and the model handles PG. No
    # ``_ensure_postgres_columns`` mirror needed. (N1 REQUIRED seam —
    # a missed import = no table on PG = every budget INSERT fails.)
    from daemon.repositories.notify_audit.models import NotifyAudit
    NotifyAudit.metadata.create_all(manager.engine)

    # remote-hands center gateway (2026-10-22) — ``mcp_gateway_audit``
    # is the append-only ledger of every remote command the center
    # forwarded (SPEC.md §8.4: who / machine / tool / args-hash /
    # outcome). Brand-new table — the same create_all precedent as the
    # secrets pair and the instance_ops pair above; the .sql migration
    # handles SQLite and the model handles PG. No
    # ``_ensure_postgres_columns`` mirror needed.
    from daemon.repositories.mcps_gateway.models import McpGatewayAudit
    McpGatewayAudit.metadata.create_all(manager.engine)

    # prompt-assent (2026-11-10) — ``prompt_assent_tokens`` is the
    # durable leg of the conversational approval lane (hash-only token
    # store; the token table IS the mint ledger). Brand-new table — the
    # same create_all precedent as the secrets / instance_ops /
    # notify_audit / mcps_gateway tables above; the .sql migration
    # (20261110_221500) handles SQLite and the model handles PG. NO
    # ``_ensure_postgres_columns`` mirror — the ensure list is ONE
    # transaction for the whole statement list (any entry's failure
    # aborts boot) and a brand-new table rides this seam instead.
    # (N1 REQUIRED seam — a missed import = no table on PG = every
    # token INSERT fails.)
    from daemon.repositories.prompt_assent.models import PromptAssentToken
    PromptAssentToken.metadata.create_all(manager.engine)

    # wedge-capture (2026-10-22) — ``wedge_captures`` is the ADDITIVE
    # metadata table behind the wedge-capture instrument: ONE row per
    # capture, holding a PATH REFERENCE plus a small metrics snapshot
    # (the payload itself lives on disk — the incident's own lesson is
    # that multi-MB blobs in the DB are how the checkpoint store
    # reached ~13 GB). Brand-new table — the same create_all precedent
    # as the secrets / instance_ops / mcps_gateway pairs above. The
    # .sql migration handles SQLite and the model handles PG. No
    # ``_ensure_postgres_columns`` mirror needed.
    from daemon.repositories.wedge_captures.models import WedgeCapture
    WedgeCapture.metadata.create_all(manager.engine)

    # nest-anomaly-report (2026-11-05) — ``anomaly_reports`` +
    # ``anomaly_clusters`` are the two new tables that back the
    # ``nest-report`` tool category (the nest-level anomaly store: one
    # agent-filed report row + the incident cluster identity anchor).
    # Brand-new tables — the same create_all precedent as the secrets /
    # instance_ops / mcps_gateway / wedge_captures pairs above. The .sql
    # migrations (20261105_020500 / 20261105_020501) handle SQLite and
    # the models handle PG. No ``_ensure_postgres_columns`` mirror
    # needed (a brand-new table has no legacy shape to repair).
    from daemon.repositories.anomaly.models import AnomalyCluster, AnomalyReport
    AnomalyReport.metadata.create_all(manager.engine)
    AnomalyCluster.metadata.create_all(manager.engine)

    # agent-secrets P1 — ``SecretService`` is constructed in
    # ``InstanceManager.__init__`` alongside
    # ``_prompt_version_service`` /
    # ``_custom_agent_lifecycle_service`` (the
    # ``SkillStoreService``-style manager-owned pattern at
    # ``manager.py:1185-1195, 1241-1255``) so direct
    # constructors (CLI tools, ad-hoc tests) get a working
    # service without this lifespan having to run. The
    # ``secrets`` + ``secrets_audit`` ``create_all`` calls
    # above stay here because the Secret / SecretAuditEvent
    # model modules are imported only at lifespan time
    # (mirrors the PromptVersion / CustomAgentConfig
    # precedent — models reach ``SQLModel.metadata`` here).
    # The service composes the colocated ``SecretCipher``
    # (Fernet via ``SYSTEM_ENCRYPTION_KEY`` — the same env
    # the existing ``daemon/sources/credentials.py`` +
    # ``daemon/services/kms_lite.py`` paths consume) +
    # the SQLAlchemy-backed port implementation
    # (``_SqlSecretStore``). The tools dereference
    # ``manager._secret_service`` at call time
    # (``daemon/tools/secrets_tools.py``); the manager
    # ``__init__`` wiring makes the ``secrets`` category
    # operational for the day-one allow-list (worker /
    # tester / leader / ari).

    # User Directive #5B (2026-10-14, RESOLUTION-CORE) —
    # ``prompt_template_baselines`` is the third table in the
    # prompt-version family: stores the shipped-template sha256
    # per (agent_id, version_tag, artifact) so the R-B2 CORE-only
    # auto-reset protocol can detect drift between shipped and
    # recorded content. Brand-new table (same create_all
    # precedent as PromptVersion / PromptAuditEvent above).
    # No ``_ensure_postgres_columns`` mirror needed — the
    # .sql migration handles SQLite, the model handles PG.
    PromptTemplateBaseline.metadata.create_all(manager.engine)

    # User Directive #5B (2026-10-14) — wire the
    # ``BaselineRepository`` + ``BaselineService`` onto the manager.
    # The repo + service sit next to the existing
    # ``_prompt_version_repo`` / ``_prompt_version_service`` (the
    # ``SkillStoreService``-style manager-owned pattern at
    # ``manager.py:1171-1204``); sibling callers + the boot orchestrator
    # below reach them through ``manager._baseline_service``.
    from daemon.repositories.prompt_version.repository import (
        BaselineRepository,
    )
    from daemon.services.baseline_service import BaselineService
    manager._baseline_repo = BaselineRepository(engine=manager.engine)
    manager._baseline_service = BaselineService(
        repo=manager._baseline_repo,
        prompt_version_repo=getattr(manager, "_prompt_version_repo", None),
    )

    # User Directive #5B (2026-10-14, RESOLUTION-CORE) — boot
    # auto-reset wiring. Run the two pc-core handoffs
    # (record_initial_baselines_for_all_predefined_agents then
    # detect_drift_for_all_predefined_agents) at the next ordered
    # site AFTER the BaselineService is wired. Non-fatal wrapper:
    # WARN + continue — NEVER block boot. The detect pass is
    # allow-stale parity (drift is reported, not gating). A
    # missing registry (e.g. cold-booted dev hosts with no
    # predefined-agent set) short-circuits to an empty call.
    try:
        from daemon.registry import get_registry, _parse_agent_dir_name
        from daemon.repositories.prompt_version.repository import (
            ActorContext, AUTH_METHOD_INTERNAL,
        )
        registry = get_registry()
        # Walk list_all — base + tagged versions in one call. The
        # list shape is ``[(base_id, None), ..., (base_id, "v2"),
        # ...]``; the BaselineService consumes version_tag=None
        # (normalized to "" inside the repo) AND tagged versions
        # in the same call. Custom agents are NOT in the registry
        # (they are user-created at runtime); the boot walker is
        # registry-only so the is_custom_agent flag is moot here.
        predefined: list[tuple[str, str | None]] = []
        for meta in registry.list_all():
            base_id, version_tag = _parse_agent_dir_name(meta.id)
            predefined.append((base_id, version_tag))
        predefined.sort(key=lambda kv: (kv[0], kv[1] or ""))

        if predefined and manager._baseline_service is not None:
            # Resolve agents_root deterministically — the path
            # that hosts the versioned prompt templates.
            from pathlib import Path as _P
            try:
                agents_root = (registry._agents_dir).resolve()
            except Exception:
                # Fallback: walk the registry's first agent's
                # path's parent.parent.
                if registry.list_all():
                    agents_root = (
                        registry.list_all()[0].path.parent.parent
                    ).resolve()
                else:
                    agents_root = None

            if agents_root is not None:
                # Normalize None → "" for the service signature.
                predefined_normalized = [
                    (a, t or "") for a, t in predefined
                ]
                # Synthetic boot actor — the "internal" lane is
                # reserved for in-process submitters; the boot
                # walker is in-process (lifespan) so internal is
                # correct. The instance_id/agent_id triple is
                # required by the ActorContext constructor
                # (anti-forgery, R3 source-forgery ticket
                # 257488dc). The "boot" subject/agent_id is a
                # stable sentinel for the audit lineage.
                boot_actor = ActorContext(
                    subject="boot:auto-reset",
                    auth_method=AUTH_METHOD_INTERNAL,
                    instance_id="boot:auto-reset",
                    agent_id="boot",
                    version_tag="",
                )
                seed_results = await manager._baseline_service \
                    .record_initial_baselines_for_all_predefined_agents(
                        predefined_normalized,
                        agents_root,
                        actor=boot_actor,
                    )
                drift_results = await manager._baseline_service \
                    .detect_drift_for_all_predefined_agents(
                        predefined_normalized,
                        agents_root,
                        actor=boot_actor,
                    )
                logger.info(
                    f"[Startup] baseline auto-reset: seeded "
                    f"{sum(len(v) for v in seed_results.values())} "
                    f"row(s), drift hits="
                    f"{sum(len(v) for v in drift_results.values())}"
                )
    except Exception as baseline_wire_err:  # noqa: BLE001
        logger.warning(
            "[Startup] baseline auto-reset wiring skipped (non-fatal): "
            "%s: %s",
            type(baseline_wire_err).__name__,
            baseline_wire_err,
        )

    # Phase C — User Directive #5A (R-A2 lifecycle ruling). Merge
    # ``custom_agent_configs`` rows into the global registry so the
    # ``/api/agents`` listing, ``resolve_to_id``, and the loader's
    # ``resolve_prompts_from_db`` hook (the empty-state posture
    # ``is_custom_agent=True`` flip) can see them. The custom
    # sweep runs AFTER the file-scan ``discover()`` so file-defined
    # rows always shadow a hypothetical same-name custom row
    # (the collision rule documented at
    # ``daemon/registry.py:AgentRegistry.discover_custom_agents``).
    # Non-fatal wrap — a custom-agent DB read failure MUST NOT
    # block boot; loud WARN + continue (the R-B4 non-fatal posture).
    try:
        from daemon.registry import get_registry as _get_registry_cc
        registry_cc = _get_registry_cc()
        registered = registry_cc.discover_custom_agents(
            config_rows=manager._custom_agent_config_repo.list_active(),
        )
        logger.info(
            f"[Startup] custom-agent discovery: registered {registered}"
        )
    except Exception as custom_discover_err:  # noqa: BLE001
        logger.warning(
            "[Startup] custom-agent discovery skipped (non-fatal): "
            "%s: %s",
            type(custom_discover_err).__name__,
            custom_discover_err,
        )

    # Phase A T13 (S9 / D-BASH-ESCAPE accepted-risk control): prompt-artifact
    # baseline drift check at boot. READ-ONLY compare of the live agents/
    # tree against the committed agents/.prompt-artifacts.sha256; drift is
    # operator-visible (WARN) and NEVER boot-blocking (allow-stale policy).
    # Agents-root resolution + reset seam live in daemon/tools/
    # prompt_artifacts.py (single source for the versioned set too).
    try:
        from daemon.tools.prompt_artifacts import log_baseline_drift_at_boot

        log_baseline_drift_at_boot(logger_=logger)
    except Exception as baseline_err:  # noqa: BLE001
        logger.warning(
            "[Startup] Prompt-artifact drift check failed (non-fatal): %s: %s",
            type(baseline_err).__name__,
            baseline_err,
        )

    # Phase 2 (Batch 2) of feature/virtual-job-management-surface:
    # construct the WorkResolverService now that the JobRepository is
    # available. The resolver is the single point that looks up a
    # work_id across the ``task`` and ``job_queue_items`` tables, and
    # is the data source for the kind-agnostic
    # ``daemon.services.work_notifier.notify_work_watchers`` helper.
    #
    # The resolver needs three repos that already exist on the manager:
    # the TaskRepository (``manager._task_repo``, set up in
    # ``setup_worker_pool``), the JobRepository (created above as
    # ``job_repository``), and the InstanceRepository (created during
    # ``manager.initialize()`` at ``manager._instance_repository``).
    from daemon.services.work_resolver import WorkResolverService
    work_resolver = WorkResolverService(
        task_repo=manager._task_repo,
        job_repo=job_repository,
        instance_repo=manager._instance_repository,
    )
    manager._work_resolver = work_resolver  # Stored on manager for tools access
    logger.info("WorkResolverService constructed and wired to InstanceManager")

    # Phase 2 (Batch 2) — late-wire the watcher_repo + work_resolver
    # into the worker pool / task processor / stale-task recovery
    # components that were constructed in ``manager.setup_worker_pool``
    # (line 198) BEFORE the resolver and JobRepository were available.
    # All three accept None at construction (deferred-wiring pattern)
    # and expose a setter that fans out to live workers, so this call
    # is safe whether the pool was started in between or not.
    #
    # Phase 2 / chat-source-worker-lane (Task #4): the chat
    # WorkerPool is ALSO a late-wire consumer — chat workers claim
    # tasks through the SAME TaskProcessor, and when a chat task
    # completes the SAME notify path runs. Each pool gets the
    # work_resolver + watcher_repo set independently (each pool owns
    # its own ``_work_resolver`` / ``_watcher_repo`` attribute per
    # ``WorkerPool.__init__``).
    for pool in (
        manager._worker_pool,
        manager._chat_worker_pool,
    ):
        if pool is not None:
            pool.set_work_resolver(work_resolver)
            pool.set_watcher_repo(watcher_repo)
    if manager._task_processor is not None:
        manager._task_processor.set_work_resolver(work_resolver)
        manager._task_processor.set_watcher_repo(watcher_repo)
    if manager._stale_recovery is not None:
        manager._stale_recovery.set_notification_deps(
            instance_manager=manager,
            work_resolver=work_resolver,
            watcher_repo=watcher_repo,
        )
    logger.info(
        "Phase 2 Batch 2: watcher_repo + work_resolver wired to "
        "TaskProcessor / WorkerPool / StaleTaskRecovery"
    )

    # Create job queue management service for auto-provisioning
    job_queue_mgmt_service = JobQueueMgmtService(
        queue_repo=queue_repo,
        job_repo=job_repository,
        task_repo=manager._task_repo,
    )
    
    # Create DispatchEventBus for event-driven job dispatch
    dispatch_event_bus = DispatchEventBus()
    dispatch_event_bus.set_event_loop(asyncio.get_running_loop())
    
    # Set DispatchEventBus on JobQueueMgmtService
    job_queue_mgmt_service._dispatch_bus = dispatch_event_bus
    
    # Initialize JobQueueService
    job_queue_service = JobQueueService(
        repository=job_repository,
        lock_manager=job_lock_manager,
        queue_repo=queue_repo,
        instance_manager=manager,
    )
    job_queue_service.set_event_loop(asyncio.get_running_loop())
    job_queue_service.set_config(config.job_system)
    job_queue_service.set_watcher_repo(watcher_repo)
    # Option A depth 4 (fix e8a61da3): wire the stored-watch GC leg's
    # repository into the sweep's service seam.
    job_queue_service.set_stored_watch_repo(stored_watch_repo)
    job_queue_service.set_dispatch_bus(dispatch_event_bus)
    # Phase 2 (Batch 2) — wire the WorkResolverService so
    # ``JobQueueService.notify_watchers`` delegates to
    # ``notify_work_watchers`` (kind-agnostic) instead of the legacy
    # JobItem-only fallback path. The resolver is constructed above
    # in this lifespan.
    job_queue_service.set_work_resolver(work_resolver)
    
    # Wire retry engine into JobQueueService
    from daemon.services.job_retry_engine import JobRetryEngine
    retry_engine = JobRetryEngine(
        job_repo=job_repository,
        queue_repo=queue_repo,
        dlq_service=None,  # Will be set after dead_letter_service is created
        config=config.job_system,
        # F12 fix (Phase 3, 2026-07-01): wire TaskRepository into the
        # retry engine so ``maybe_retry`` can cancel stale PENDING
        # tasks on the retried instance before re-admission. Without
        # this, the retry flow leaves a leftover PENDING retry child
        # alive and the new Task and stale PENDING Task can contest
        # the same LangGraph checkpoint.
        task_repo=getattr(manager, "_task_repo", None),
    )
    job_queue_service.set_retry_engine(retry_engine)
    
    # Initialize and start RetryScheduler (if enabled)
    retry_scheduler = None
    lock_dir = Path(config.persistence.db_path).parent
    if config.job_system.job_retry_scheduler_enabled:
        from daemon.services.retry_scheduler import RetryScheduler
        retry_scheduler = RetryScheduler(
            retry_engine=retry_engine,
            queue_service=job_queue_service,
            poll_interval=60.0,
            lock_dir=lock_dir,
            dispatch_bus=dispatch_event_bus,
        )
        await retry_scheduler.start()
        logger.info("RetryScheduler started")
    else:
        logger.info("RetryScheduler disabled (job_retry_scheduler_enabled is not set)")
    
    # Wire services into InstanceManager
    manager.set_job_queue_service(job_queue_service)
    manager.set_job_queue_mgmt_service(job_queue_mgmt_service)

    # Set KB MCP manager reference (FastMCP instance already created in create_app())
    set_kb_mcp_manager(manager)
    
    # Wire InstanceManager into JobQueueService
    job_queue_service.set_instance_manager(manager)
    job_queue_service.set_project_repo(manager._project_repository)
    
    # Run startup recovery for orphaned PROCESSING jobs
    instance_repo = SQLModelInstanceRepository(engine=manager.engine)
    job_recovery = JobRecoveryService(
        job_repository=job_repository,
        lock_repository=lock_repo,
        instance_repository=instance_repo,
        job_queue_service=job_queue_service,  # For notify_watchers on Path 7
        # Phase 3 (F5/F10) — wire the TaskRepository and
        # StaleTaskRecovery so ``reconcile_drift_states`` can detect
        # and repair the dual-table drift patterns (P1 stuck pending,
        # F10 zombie task). Both are constructed in
        # ``manager.setup_worker_pool`` which runs earlier in this
        # lifespan, so the refs are guaranteed available here.
        task_repository=getattr(manager, "_task_repo", None),
        stale_task_recovery=getattr(manager, "_stale_recovery", None),
        # Batch A — A2 (2026-09-11): Pattern (g) autopromote calls
        # ``worker_pool.notify_work()`` immediately after flipping
        # ``task.is_deferred=True → False`` so the freshly-eligible
        # row reaches the next claim cycle without waiting for the
        # pool's idle timeout (3s). Without the notify the flip
        # landed eligibility but scheduled nothing — see the P1
        # incident on ``feature/fix-wc-wake-resilience``.
        worker_pool=getattr(manager, "_worker_pool", None),
        # Phase 2 / chat-source-worker-lane (D5 site #10): wire
        # the manager so the wake fan-out routes through
        # ``manager._notify_all_pools()`` — both default + chat
        # pools receive the pulse. ``worker_pool=`` is retained
        # as a fallback when the manager helper is unavailable
        # (legacy test fixtures).
        instance_manager=manager,
    )
    recovery_stats = await job_recovery.recover_on_startup()
    logger.info(f"Job recovery: {recovery_stats}")

    # ─────────────────────────────────────────────────────────────
    # Agent Snapshot v1 (D3 boot sweep, PR4): mark orphaned
    # 'running' snapshot rows 'interrupted' — one idempotent startup
    # query scoped to the ONE snapshots table (same shape as job
    # recovery, zero job/task coupling — the D1 hard requirement).
    # Fail-soft: a sweep error must never block daemon boot.
    # ─────────────────────────────────────────────────────────────
    try:
        from daemon.repositories.snapshot.repository import SnapshotRepository

        snapshot_boot_sweep = SnapshotRepository(engine=manager.engine)
        interrupted_count = await asyncio.to_thread(
            snapshot_boot_sweep.mark_orphaned_running_interrupted
        )
        if interrupted_count:
            logger.info(
                f"Snapshot boot sweep: marked {interrupted_count} "
                "orphaned 'running' snapshot row(s) 'interrupted'"
            )
    except Exception as snap_sweep_exc:
        logger.warning(f"Snapshot boot sweep skipped: {snap_sweep_exc}")

    # ─────────────────────────────────────────────────────────────
    # Phase 3 (defer-seam bugfix, F5/F10): start the periodic
    # dual-table drift reconciler. The reconciler runs on its own
    # asyncio task (NOT gated on MaintenanceService._is_idle) because
    # drift states appear *during* active work — exactly the case
    # the idle-gated maintenance loop skips. StaleTaskRecovery's
    # thread is plain ``threading.Thread`` (not asyncio), so we
    # cannot piggyback on its loop without a thread→asyncio bridge.
    # A dedicated ``asyncio.create_task`` is simpler and gives us
    # configurable interval (default 300s) + clean shutdown.
    # ─────────────────────────────────────────────────────────────
    drift_interval = config.services.drift_reconcile_interval_seconds
    min_pending_age = config.services.drift_reconcile_min_pending_age_seconds
    # Pattern (f) — orphan ACTIVE JobItem recovery
    # (``.agents/shared/planning/orphan-active-job-recovery/``,
    # 802095d8 incident). The grace period for Pattern (f1)'s
    # DEAD finalization — only ACTIVE JobItems with
    # ``created_at < now - min_orphan_age`` are eligible. The
    # 15-minute default is wider than the 5-minute P1
    # grace because Pattern (f1) is a structural-orphan
    # class (not a stuck-task class) and needs a wider
    # window to avoid racing with a healthy ``active`` job
    # whose Task row is still being enqueued.
    min_orphan_age = config.services.drift_reconcile_min_orphan_age_seconds
    # Pattern-f1 subtree-alive guard window (f1-misfire batch,
    # incident 2026-08-31, JobItem 69a34b35): skip the f1 DEAD
    # finalize when the lineage tree's MAX last_activity_at is
    # within this window. Sits alongside the f1 grace above.
    f1_tree_activity_max_age = (
        config.services.f1_tree_activity_max_age_seconds
    )
    # One-shot boot log for the Pattern-f1 kill-switch
    # (ENSEMBLE_ORPHAN_F1_ENABLED, default ON, restart-to-flip).
    emit_orphan_f1_boot_log()
    # Pattern (h) zombie-active close knobs (wi-78967dba) — read
    # from config ONCE at boot; wired loop → reconcile_drift_states
    # kwargs exactly like f1_tree_activity_max_age above. One-shot
    # boot INFO log (the emit_orphan_f1_boot_log /
    # emit_defer_autopromote_boot_log precedent).
    zombie_close_enabled = (
        config.services.drift_reconcile_zombie_close_enabled
    )
    zombie_close_age_bound = (
        config.services.drift_reconcile_zombie_close_age_bound_seconds
    )
    zombie_close_batch_cap = (
        config.services.drift_reconcile_zombie_close_batch_cap
    )
    logger.info(
        f"Pattern (h) zombie-active close boot: "
        f"enabled={zombie_close_enabled}, "
        f"age_bound={zombie_close_age_bound}s, "
        f"batch_cap={zombie_close_batch_cap} "
        f"(SERVICES_DRIFT_RECONCILE_ZOMBIE_CLOSE_* to override)"
    )
    # WS3 add-on (WS4 wiring, 2026-09-06): one-shot boot log for the
    # Pattern-g defer-autopromote kill-switch
    # (ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED, default ON,
    # restart-to-flip). WS3 exported this from job_recovery_service
    # but left the lifespan wiring out of its scope. Set the env var
    # to ``0`` / ``false`` / ``off`` + restart to disable the bounded
    # unstick (operator escape hatch).
    emit_defer_autopromote_boot_log()
    drift_reconciler_task = asyncio.create_task(
        _periodic_drift_reconcile_loop(
            job_recovery=job_recovery,
            interval_seconds=drift_interval,
            min_pending_age_seconds=min_pending_age,
            min_orphan_age_seconds=min_orphan_age,
            f1_tree_activity_max_age_seconds=f1_tree_activity_max_age,
            zombie_close_enabled=zombie_close_enabled,
            zombie_close_age_bound_seconds=zombie_close_age_bound,
            zombie_close_batch_cap=zombie_close_batch_cap,
        ),
        name="drift-reconciler",
    )
    app.state.drift_reconciler_task = drift_reconciler_task
    logger.info(
        f"Drift reconciler started: interval={drift_interval}s, "
        f"min_pending_age={min_pending_age}s, "
        f"min_orphan_age={min_orphan_age}s, "
        f"f1_tree_activity_max_age={f1_tree_activity_max_age}s, "
        f"zombie_close_enabled={zombie_close_enabled}, "
        f"zombie_close_age_bound={zombie_close_age_bound}s, "
        f"zombie_close_batch_cap={zombie_close_batch_cap}"
    )

    # ─────────────────────────────────────────────────────────────
    # Batch A — A3 (2026-09-11): eligible-PENDING sweep, the
    # load-bearing systemic backstop for every "miss-reason"
    # (born-deferred-then-flipped, pool-busy at creation, notify
    # lost to crash, watchdog notices). Always ON — no env flag
    # (per project owner's HARD POLICY). Single config knobs:
    # interval + min age (tuning, not kill-switch).
    # ─────────────────────────────────────────────────────────────
    from daemon.services.eligible_pending_sweep import (
        DEFAULT_MIN_PENDING_AGE_SECONDS,
        DEFAULT_SWEEP_INTERVAL_SECONDS,
        EligiblePendingSweepService,
    )
    eligible_sweep_interval = (
        config.services.eligible_pending_sweep_interval_seconds
    )
    eligible_sweep_min_age = (
        config.services.eligible_pending_sweep_min_pending_age_seconds
    )
    eligible_pending_sweep = EligiblePendingSweepService(
        task_repository=getattr(manager, "_task_repo", None),
        worker_pool=getattr(manager, "_worker_pool", None),
        interval_seconds=eligible_sweep_interval,
        min_pending_age_seconds=eligible_sweep_min_age,
        # W-D liveness filter (feature/fix-wc-wake-resilience,
        # 2026-09-11): wire the manager's instance_repository so
        # the sweep can skip PENDING rows whose owning instance
        # is paused or terminal. The claim gate already excludes
        # those rows, so notify_work is wasted and the persistent
        # re-notify at every 90s tick never converges without this
        # filter. Mirrors the watchdog's task_repository wiring
        # pattern above.
        instance_repository=getattr(
            manager, "_instance_repository", None
        ),
        # Phase 2 / chat-source-worker-lane (D5 site #13 ⭐
        # ctor-widening): the sweep needs the manager reference so
        # the wake can fan out across BOTH pools (default + chat).
        # The legacy ``worker_pool=`` arg is retained for backward
        # compat — the sweep falls back to it when ``manager`` is
        # None (pre-Phase-2 fixtures).
        manager=manager,
    )
    # Sanity: refuse to start when the canonical defaults
    # regress (defensive — the config Field constraints enforce
    # the bound, this is a second line of defence for legacy
    # test fixtures that construct the service directly).
    if eligible_sweep_interval < 1:
        logger.error(
            f"EligiblePendingSweepService DISABLED — interval="
            f"{eligible_sweep_interval}s below the floor of 1s"
        )
    else:
        eligible_pending_sweep.start()
        app.state.eligible_pending_sweep = eligible_pending_sweep
        logger.info(
            f"EligiblePendingSweepService started: interval="
            f"{eligible_sweep_interval}s (default "
            f"{DEFAULT_SWEEP_INTERVAL_SECONDS}s), min_pending_age="
            f"{eligible_sweep_min_age}s (default "
            f"{DEFAULT_MIN_PENDING_AGE_SECONDS}s)"
        )

    # ─────────────────────────────────────────────────────────────
    # Batch C — C2 (2026-09-11): periodic orphan-watcher sweep.
    # Steady-state companion to the startup-time
    # ``DependencyBus.start()`` sweep (which cleans the restart-
    # window). The periodic sweep cleans orphans that accumulate
    # mid-run (mid-run force-cancel, mid-run task death) so the
    # parent's ``count_pending_for_target(parent)`` completion gate
    # doesn't hold the parent in ``waiting_children`` forever.
    # ALWAYS ON — no env flag (per the project owner's HARD POLICY
    # on Batch A). Single config knob: interval (default 90s, shares
    # the A3 cadence so the two sweeps tick together on the same
    # bound). Shares the same asyncio-task + cancel/await lifecycle
    # as the eligible-pending sweep above.
    # ─────────────────────────────────────────────────────────────
    from daemon.services.dependency_bus import get_dependency_bus
    from daemon.services.orphan_watcher_sweep import (
        DEFAULT_ORPHAN_SWEEP_GRACE_SECONDS,
        DEFAULT_ORPHAN_SWEEP_INTERVAL_SECONDS,
        ORPHAN_WATCHER_ENGINE_FLAG,
        ORPHAN_WATCHER_ENGINE_JOB_ID,
        OrphanWatcherSweepService,
        build_engine_executor,
        engine_owns_execution,
        rearm_legacy_loop,
    )
    orphan_sweep_interval = (
        config.services.orphan_watcher_sweep_interval_seconds
    )
    orphan_sweep_grace = (
        config.services.orphan_watcher_sweep_grace_seconds
    )
    orphan_watcher_sweep = OrphanWatcherSweepService(
        # D-9 (review hardening, 2026-11-21): explicit ``None``, NOT
        # ``get_dependency_bus()``. This constructor runs BEFORE
        # ``init_dependency_bus`` registers the singleton, so a
        # construction-time read froze ``None`` forever (the born-dead
        # trap pattern). The service late-binds — it re-reads the
        # singleton per tick — so None here documents the intent
        # instead of simulating a capture that never succeeds.
        dependency_bus=None,
        interval_seconds=orphan_sweep_interval,
        min_watcher_age_seconds=orphan_sweep_grace,
    )
    # Sanity: refuse to start when the canonical defaults regress
    # (defensive — the config Field constraint enforces the bound,
    # this is a second line of defence for legacy test fixtures
    # that construct the service directly).
    # C1 (fail-stuck fix): the construct site may suppress the legacy loop,
    # but ONLY on the full ownership CONJUNCT (flag ON ∧ engine enabled ∧
    # engine shadow OFF). When the conjunct does not hold, the legacy loop
    # owns and the engine merely shadow-observes (SKIPPED_SHADOW rows keep
    # accumulating — the correct greenlight posture). If the engine's boot
    # block later fails, the except handler RE-ARMS the legacy loop.
    _orphan_legacy_suppressed = False
    if orphan_sweep_interval < 1:
        logger.error(
            f"OrphanWatcherSweepService DISABLED — interval="
            f"{orphan_sweep_interval}s below the floor of 1s"
        )
    elif engine_owns_execution(engine_config=getattr(config, "engine", None)):
        # Engine Arc Phase-2 pilot: the engine owns execution (the full
        # conjunct holds). The legacy loop is SUPPRESSED — single-executor
        # by construction. The service object is retained on app.state so
        # the existing shutdown path's ``stop()`` stays a harmless no-op.
        # EFFECTIVE FLIP RECIPE: flag ON + ENSEMBLE_ENGINE_SHADOW_MODE=false
        # (+ engine enabled). ROLLBACK: flag OFF (or shadow ON, or engine
        # disabled) ⇒ the legacy loop owns again.
        _orphan_legacy_suppressed = True
        app.state.orphan_watcher_sweep = orphan_watcher_sweep
        logger.info(
            "OrphanWatcherSweepService legacy loop SUPPRESSED — engine owns "
            "execution (%s=1, engine enabled, shadow off); sweep object "
            "retained for shutdown",
            ORPHAN_WATCHER_ENGINE_FLAG,
        )
    else:
        orphan_watcher_sweep.start()
        app.state.orphan_watcher_sweep = orphan_watcher_sweep
        logger.info(
            f"OrphanWatcherSweepService started: interval="
            f"{orphan_sweep_interval}s (default "
            f"{DEFAULT_ORPHAN_SWEEP_INTERVAL_SECONDS}s), grace="
            f"{orphan_sweep_grace}s (default "
            f"{DEFAULT_ORPHAN_SWEEP_GRACE_SECONDS}s)"
        )

    # ─────────────────────────────────────────────────────────────
    # F3 — joblock-leak fix (2026-09-14). Periodic reclaim sweep
    # for ``job_locks`` rows orphaned by the live daemon. The
    # companion startup sweep (above) clears orphans left by a
    # PREVIOUS process that died mid-execution; this steady-state
    # sweep reclaims locks left behind by the LIVE daemon (F1
    # inline writer races, F2 cancellation mid-release, F5
    # ``force_finalize_orphan`` reaps). The method
    # ``JobLockManager.cleanup_terminal_job_locks`` has existed
    # since C12 but was DEAD CODE — no periodic caller. F3 wires
    # it into ``JobLockSweepService`` and the daemon lifespan.
    # ALWAYS-ON infrastructure (no kill-switch env var — per the
    # project owner's HARD POLICY on Batch A); the interval knob
    # tunes reclaim responsiveness vs DB load. Out-of-range
    # values FAIL FAST AT BOOT via pydantic ValidationError
    # (deliberate, council-approved behavior).
    from daemon.services.job_lock_sweep import (
        DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS,
        JobLockSweepService,
    )
    job_lock_sweep_interval = (
        config.services.job_lock_sweep_interval_seconds
    )
    # ``job_lock_sweep_interval`` is bounded by pydantic ``ge=1`` on
    # ``ServicesConfig.job_lock_sweep_interval_seconds`` — out-of-range
    # values fail fast at boot with ValidationError. No runtime
    # DISABLED branch here; the floor is enforced upstream.
    # ``JobLockSweepService.__init__`` additionally clamps via
    # ``max(1, int(interval_seconds))``, so the lifespan-side floor
    # needs no DISABLED branch (unlike ``OrphanWatcherSweepService``).
    job_lock_sweep = JobLockSweepService(
        job_lock_manager=job_lock_manager,
        interval_seconds=job_lock_sweep_interval,
    )
    job_lock_sweep.start()
    app.state.job_lock_sweep = job_lock_sweep
    logger.info(
        f"JobLockSweepService started: interval="
        f"{job_lock_sweep_interval}s (default "
        f"{DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS}s)"
    )

    # ─────────────────────────────────────────────────────────────
    # U1-SLICE FIX (2026-09-27, fix/u1-watch-reconcile) — periodic
    # backstop for held ``mission_terminal`` watcher rows. The
    # event hooks in ``JobFeedbackObserver`` (the
    # ``_fire_watcher_notify_for_terminal`` end-of-method seam
    # and the ``_finalize_job`` post-commit-outbox seam) carry
    # the in-session fast-path; this periodic sweep catches the
    # 310ms parent-lifecycle-completed vs last-child-settle race
    # the live evidence documented (incident c7f59aaf, mission
    # 538e2f59 — held row never re-evaluated in-session, only the
    # next boot would have re-fired it; pre-fix that gap was
    # unbounded). ALWAYS-ON infrastructure (no kill-switch — per
    # the project owner's HARD POLICY on Batch A codified in
    # ``job_lock_sweep.py``); the only tuning knob is the
    # interval. Default 300s = the U1 commission's upper-bound
    # guarantee (delivery latency =
    # ``min(in-session event, 300s sweep)``).
    #
    # Wired AFTER the JobLockSweepService boot block (the
    # same "infrastructure sweeps" neighborhood) so the
    # boot-time sweep has the helper available before any
    # in-flight hook fires. The first sweep tick fires
    # IMMEDIATELY at start (``_run`` calls ``sweep_once()``
    # before the first ``asyncio.sleep(interval)``) — a
    # deliberate "fast on-boot catch-up" so a freshly-restarted
    # daemon drains any held rows accumulated since the
    # previous shutdown without waiting a full interval.
    # The helper is fail-soft on partial wiring so a
    # still-bootstrapping repo is a silent no-op rather than
    # a crash.
    from daemon.services.watch_reconcile_sweep import (
        DEFAULT_WATCH_RECONCILE_SWEEP_INTERVAL_SECONDS,
        WatchReconcileSweepService,
    )
    watch_reconcile_interval = (
        config.services.watch_reconcile_sweep_interval_seconds
    )
    watch_reconcile_sweep = WatchReconcileSweepService(
        job_queue_service=job_queue_service,
        interval_seconds=watch_reconcile_interval,
    )
    watch_reconcile_sweep.start()
    app.state.watch_reconcile_sweep = watch_reconcile_sweep
    logger.info(
        f"WatchReconcileSweepService started: interval="
        f"{watch_reconcile_interval}s (default "
        f"{DEFAULT_WATCH_RECONCILE_SWEEP_INTERVAL_SECONDS}s)"
    )

    # ─────────────────────────────────────────────────────────────
    # MissionStrandHealer (watcher-loss terminal strand, 2026-10-14)
    # — periodic write-side heal for stranded mission trees.
    # ALWAYS-ON infrastructure (NO kill-switch — the same HARD
    # POLICY as the F3 / JobLockSweepService / WatchReconcileSweep
    # sweeps); the only knob is the interval (default 300s, floor
    # 1s, FAIL FAST at boot via pydantic Field(ge=1)). Wired
    # immediately AFTER the watch-reconcile sweep (same
    # infrastructure-sweeps neighborhood) and exposed on the
    # manager (``manager._mission_strand_healer``, same pattern as
    # ``manager._mission_resolver``) so the in-session
    # downgrade-path hook in ``child_reports`` can fire the heal
    # EVENT-DRIVEN. The first tick fires IMMEDIATELY at start
    # (fast on-boot catch-up — a freshly-restarted daemon drains
    # any wedge accumulated since the previous shutdown without
    # waiting a full interval).
    from daemon.services.mission_strand_healer import (
        DEFAULT_MISSION_STRAND_HEAL_INTERVAL_SECONDS,
        MissionStrandHealer,
    )
    mission_strand_heal_interval = (
        config.services.mission_strand_heal_interval_seconds
    )
    # Running-zombie strand knobs (2026-10-21) — the third strand
    # family member (a mission root stuck in ``running`` whose
    # completion event was lost). Read from ``config.services``
    # (SERVICES_ env prefix). The healer coerces the numeric knobs
    # defensively (a non-numeric value falls back to the module
    # default), so the wiring stays a direct read — same shape as the
    # interval above.
    mission_strand_healer = MissionStrandHealer(
        manager=manager,
        interval_seconds=mission_strand_heal_interval,
        running_zombie_enabled=(
            config.services.mission_strand_heal_running_zombie_enabled
        ),
        running_zombie_age_bound_seconds=(
            config.services
            .mission_strand_heal_running_zombie_age_bound_seconds
        ),
        running_zombie_batch_cap=(
            config.services
            .mission_strand_heal_running_zombie_batch_cap
        ),
    )
    mission_strand_healer.start()
    manager._mission_strand_healer = mission_strand_healer
    app.state.mission_strand_healer = mission_strand_healer
    logger.info(
        f"MissionStrandHealer started: interval="
        f"{mission_strand_heal_interval}s (default "
        f"{DEFAULT_MISSION_STRAND_HEAL_INTERVAL_SECONDS}s)"
    )

    # ─────────────────────────────────────────────────────────────
    # StaleRunningSweepService (fix/post-outage-recovery SCOPE b4,
    # Shape B) — the STEADY-STATE terminalizer for the status-stale
    # defect class: an instance whose work is FINISHED (every task
    # row terminal, every message row proven-terminal, nothing holds
    # the posture) but whose row still reads ``running`` with a frozen
    # last_activity. The existing seams are EVENT-DRIVEN (the
    # child_reports drive + the observer finalize both need a
    # completion event), the b2 boot reconciler is BOOT-ONLY, and the
    # healer's running-zombie anchor requires a terminal-COMPLETED
    # task row on a ROOT — the measured specimens (no task row /
    # non-root) fall outside all three. This lane is the missing
    # steady-state firing point: it drives the PRODUCTION completion
    # chain (child_reports, reason finalize_gap_steady_state), never a
    # raw status write, gated on the strand-healer's holding-conditions
    # vocabulary (no non-terminal task, no unproven-terminal message —
    # unknown statuses HOLD, no open injection, no bus-pending watcher,
    # no live-tree member, no pending question) plus an age bound on
    # the newest completion evidence. D14/D21 respected:
    # ``waiting_children`` stays bus-owned; ``paused`` untouched.
    # Kill-switch ``ENSEMBLE_STALE_RUNNING_SWEEP`` (default ON, ``=0``
    # disables) — same precedent as ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR.
    from daemon.services.stale_running_sweep import (
        DEFAULT_INTERVAL_SECONDS as _SRS_DEFAULT_INTERVAL,
        StaleRunningSweepService,
    )
    # Defensive coercion (the ScheduledFireSupervisor knob discipline):
    # a non-numeric interval env must never crash the boot.
    try:
        stale_running_sweep_interval = int(
            os.environ.get("ENSEMBLE_STALE_RUNNING_SWEEP_INTERVAL_SECONDS",
                           str(_SRS_DEFAULT_INTERVAL)),
        )
    except (TypeError, ValueError):
        stale_running_sweep_interval = _SRS_DEFAULT_INTERVAL
        logger.warning(
            "StaleRunningSweepService: non-numeric "
            "ENSEMBLE_STALE_RUNNING_SWEEP_INTERVAL_SECONDS=%r — using the "
            "default %ss",
            os.environ.get("ENSEMBLE_STALE_RUNNING_SWEEP_INTERVAL_SECONDS"),
            _SRS_DEFAULT_INTERVAL,
        )
    stale_running_sweep = StaleRunningSweepService(
        manager,
        interval_seconds=stale_running_sweep_interval,
    )
    stale_running_sweep.start()
    app.state.stale_running_sweep = stale_running_sweep
    manager._stale_running_sweep = stale_running_sweep
    logger.info(
        "StaleRunningSweepService started: interval=%ss (default %ss) "
        "kill_switch=%s",
        stale_running_sweep_interval,
        _SRS_DEFAULT_INTERVAL,
        "on" if os.environ.get("ENSEMBLE_STALE_RUNNING_SWEEP", "1")
        .strip().lower() not in ("0", "false", "no", "off") else "off",
    )

    # ─────────────────────────────────────────────────────────────
    # ScheduledFireSupervisor (Addendum A.4, 2026-11-24) — consumes the
    # execution receipt to re-drive fires that began no turn (never-started /
    # failed-to-dispatch) or whose dispatched row is stale past a bounded
    # deadline. Always-on, interval-driven, first tick IMMEDIATE; kill-switch
    # ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR (default ON, =0 disables). Wired after
    # the infrastructure sweeps; the re-drive callback (the module-level
    # ``_make_scheduled_fire_redrive`` — the REAL callback path the pin
    # drives) uses the F2 make-claimable + wake path
    # (manager.resume_processing_job) for instance-bearing rows and
    # re-dispatches through the adapter's GUARDED entrypoint
    # (adapter.redrive_execution) for instance-less rows. Never a direct
    # claim (single consumer CAS).
    from daemon.services.scheduled_fire_supervisor import (
        ScheduledFireSupervisor,
        kill_switch_enabled as _scheduled_supervisor_enabled,
    )

    scheduled_fire_supervisor = ScheduledFireSupervisor(
        manager,
        redrive_callback=_make_scheduled_fire_redrive(manager),
    )
    scheduled_fire_supervisor.start()
    app.state.scheduled_fire_supervisor = scheduled_fire_supervisor
    manager._scheduled_fire_supervisor = scheduled_fire_supervisor
    logger.info("ScheduledFireSupervisor started: kill_switch=%s",
                "on" if _scheduled_supervisor_enabled() else "off")

    # ─────────────────────────────────────────────────────────────
    # clipboard-image-chat Phase 3 (Tasks 4-5) — tmp-image retention
    # sweep. ALWAYS-ON infrastructure (NO kill-switch env var — per
    # the project owner's HARD POLICY on Batch A, architect amendment
    # #15); the ONLY knobs are the hourly cadence + the 30-day
    # retention window, both read from ``config.services`` and
    # FAIL-FAST at boot via pydantic ``Field(ge=1)``. ``enabled=True``
    # is HARDCODED here — the constructor kwarg is an internal test
    # seam, never a production toggle. Wired AFTER the
    # ``JobLockSweepService`` boot block and AFTER the phase-1
    # ``TmpImageStore`` wiring (the sweep consumes that store's dir).
    # The first tick runs IMMEDIATELY inside ``_run`` (sweep before
    # the first sleep), so the boot-time sweep needs no separate
    # synchronous pre-tick.
    from daemon.services.tmp_image_cleanup_service import (
        TmpImageCleanupService,
    )
    tmp_image_cleanup = TmpImageCleanupService(
        tmp_image_store,
        enabled=True,
        interval_seconds=(
            config.services.tmp_image_cleanup_interval_seconds
        ),
        retention_days=config.services.tmp_image_cleanup_retention_days,
    )
    tmp_image_cleanup.start()
    app.state.tmp_image_cleanup = tmp_image_cleanup
    daemon_logger.info(
        f"[TmpImages] cleanup service started: interval="
        f"{config.services.tmp_image_cleanup_interval_seconds}s "
        f"retention="
        f"{config.services.tmp_image_cleanup_retention_days}d"
    )

    # ─────────────────────────────────────────────────────────────
    # source-gc (board wi-ed230eb4, 2026-11-07) — unused-terminal-
    # schedule GC sweep. The collectable predicate (scheduler +
    # disabled + terminal + age) lives at the REPO layer and is NOT
    # widenable from here; this wiring only constructs + starts the
    # service over the manager's source repository (the same
    # accessor the sources router uses). Knobs FAIL FAST at boot
    # via pydantic Field(ge=1); the ENABLED kill-switch is the
    # strand-heal counter-precedent class (terminalizing-write lane
    # ships a panic-off lever). Same first-tick-immediate family
    # shape as the tmp-image sweep above: the first tick runs
    # IMMEDIATELY inside _run (sweep before the first sleep), so
    # the boot-time sweep needs no separate synchronous pre-tick.
    # ─────────────────────────────────────────────────────────────
    from daemon.services.sources_gc_service import SourcesGcService

    sources_gc = SourcesGcService(
        manager._source_repository,
        enabled=config.services.sources_gc_enabled,
        dry_run=config.services.sources_gc_dry_run,
        interval_seconds=config.services.sources_gc_interval_seconds,
        retention_days=(
            config.services.sources_gc_terminal_retention_days
        ),
        batch_cap=config.services.sources_gc_batch_cap,
    )
    sources_gc.start()
    app.state.sources_gc = sources_gc

    # ─────────────────────────────────────────────────────────────
    # live-view subsystem (Phase 1, 2026-10-07) — build the
    # LiveViewsService NOW (after the manager is alive so the
    # project-resolver closure can read the live project repo,
    # and after the tmp_image_store is wired so the ``tmp-images``
    # root can delegate to the existing substrate). The router
    # is constructed in create_app() with the same service
    # instance and mounted on the app BEFORE the SPA catch-all.
    # No background service: the subsystem is request-only (the
    # registry is read-only at request time, populated once
    # here from ``config.live_views.roots``).
    # ─────────────────────────────────────────────────────────────
    from daemon.services.live_views import HostRecorder, LiveViewsService

    # Phase 2: HostRecorder is the live-capture seam for the
    # URL base-resolution chain (see ``BaseURLResolver`` docstring).
    # The recorder is shared between the ``LiveViewsService``
    # (reads from it via ``build_url``) and the
    # ``HostCaptureMiddleware`` (writes to it on every inbound
    # HTTP request). The recorder MUST be created BEFORE the
    # service so the service's resolver constructor captures
    # the same instance the middleware writes to.
    host_recorder = HostRecorder()
    app.state.host_recorder = host_recorder

    def _resolve_project_workdir_by_shortname(shortname: str | None) -> str | None:
        """Return the main_directory of the project matching ``shortname``.

        Used to anchor the project-scoped ``planning`` and
        ``designer-artifact`` roots (REWORK 2026-10-07, M2). The
        shortname is the FIRST URL segment after the root — it
        MUST be a registered project shortname (any
        ``Project.shortnames`` entry). Unknown / unregistered /
        empty shortname → ``None`` → uniform 404.

        This is a thin shim around the project repository: the
        ``shortnames`` model field already maps every shortname
        to its owning project_id
        (``daemon/repositories/project/models.py:168-405``).
        """
        if not shortname:
            return None
        try:
            project = manager._project_repository.get_by_shortname(shortname)
        except Exception as exc:
            # DEBUG breadcrumb: shortname resolver is the
            # SOLE project-context seam after the M2 rework
            # (the per-instance variant is gone). Silent
            # swallow here would mask a misconfigured
            # project repo; log at DEBUG so prod is quiet
            # and dev / repro can see the failure.
            daemon_logger.debug(
                f"[LiveViews] shortname resolver failed for "
                f"{shortname!r}: {type(exc).__name__}: {exc}"
            )
            return None
        if project is None or not project.main_directory:
            return None
        return project.main_directory

    # ─────────────────────────────────────────────────────────────
    # PHASE 3 (ari-tools): the ``reports`` root is DAEMON-INJECTED,
    # NOT operator-declared (D1). Two reasons:
    #
    #   (1) its path derives from the RUNTIME ``data_dir``
    #       (``ENSEMBLE_DATA_DIR > DATA_DIR > ./data``) — a static
    #       ``config.yaml`` cannot express it; and
    #   (2) an operator ``live_views.roots:`` block REPLACES the
    #       seed dict (``daemon/config.py``), so a config-declared
    #       root would silently vanish.
    #
    # Injection is IDEMPOTENT and NEVER overrides an operator-declared
    # ``reports`` entry.
    #
    # 🔴 The ``.resolve()`` inside the helper is LOAD-BEARING
    # (A-30 / architect §5.6 G1): ``data_dir``'s default chain ends
    # at the RELATIVE ``"./data"`` ⇒ an unresolved path yields
    # ``"data/reports"`` ⇒ the filesystem resolver REFUSES a
    # non-absolute root (``daemon/services/live_views.py``) ⇒ every
    # published page 404s behind a misleading "not configured" error.
    #
    # Fail-soft: a missing ``app.state.data_dir`` leaves the root
    # ABSENT (never a boot failure) — ``view_write`` then returns the
    # typed "reports storage is not configured" envelope.
    inject_reports_live_view_root(
        config, getattr(app.state, "data_dir", None)
    )

    # ─────────────────────────────────────────────────────────────
    # BR-18 (Central Maintenance System): the ``maintenance-reports``
    # root is DAEMON-INJECTED, exactly like the ``reports`` root above
    # — never a static config.yaml absolute path.  Its path derives
    # from the LIVE-INSTALL project root (``.agents/maintenancer/
    # RESULTS/``) through the seeder's OWN helper, so the seeder, the
    # BE list route and this registration share ONE root basis BY
    # CONSTRUCTION (plan Task 4.8 root-resolution note).
    #
    # The root's FILENAME allowlist (``run-*.md`` / ``receipt-*.md`` /
    # ``INDEX.md``) is wired on the live-views service below; the
    # extension allowlist (``.md`` only → the markdown renderer) rides
    # the root entry itself.
    # ─────────────────────────────────────────────────────────────
    inject_maintenance_results_live_view_root(config)

    live_views_service = LiveViewsService(
        config=config.live_views,
        tmp_image_store=tmp_image_store,
        project_workdir_by_shortname_resolver=_resolve_project_workdir_by_shortname,
        # BR-18 element 4 — the per-root FILENAME allowlist: the
        # ``maintenance-reports`` root serves the three artifact shapes
        # and NOTHING else.  Every other root keeps the pre-existing
        # behaviour (extension allowlist only).
        root_filename_patterns={
            LIVE_VIEW_ROOT_NAME: LIVE_VIEW_FILENAME_PATTERNS,
        },
        # Phase 2: bind evidence is the third-tier fallback in
        # the URL base-resolution chain (operator override >
        # Host-capture auto-detect > bind evidence > path-relative).
        # The Host-capture tier is fed by ``HostCaptureMiddleware``
        # reading ``app.state.host_recorder``; the recorder itself
        # is created here and shared between the service and the
        # middleware so the service's ``build_url`` reads the
        # same state the middleware writes.
        bind_host=config.daemon.host,
        bind_port=config.daemon.port,
        host_recorder=host_recorder,
    )
    app.state.live_views_service = live_views_service

    # ─────────────────────────────────────────────────────────────
    # P2 of live-view-passcode: ``ViewPasscodeService`` + the
    # colocated per-IP ``VerifyRateLimiter`` + the cipher (for
    # grant cookie issuance/validation). Wired at the same
    # lifespan site as ``LiveViewsService`` so the router can
    # pull all three off ``app.state`` at request time (the
    # ``_resolve_passcode_service`` / ``_resolve_verify_rate_limiter``
    # helpers in ``daemon/routers/live_views.py``).
    #
    # Failure posture (architecture-recommendation.md D4:59 +
    # D7 fail-open + V6 fail-open on limiter): the cipher
    # raises ``ViewPasscodeCipherUnavailable`` on missing
    # ``SYSTEM_ENCRYPTION_KEY`` — fail-fast at construction
    # (binding P1 posture). The router collapses the missing
    # service to uniform 404; a misconfigured lifespan does
    # NOT brick the lane.
    # ─────────────────────────────────────────────────────────────
    if config.live_views.enabled:
        try:
            from daemon.services.view_passcode_service import (
                ViewPasscodeCipher,
                ViewPasscodeService,
                VerifyRateLimiter,
            )

            cipher = ViewPasscodeCipher()
            # REUSE the manager's shared engine (the same
            # SQLAlchemy engine every repository consumes —
            # ``InstanceManager.__init__`` creates ONE engine
            # for the process; a second engine to the same DB
            # would double the connection pool for zero gain).
            passcode_service = ViewPasscodeService(
                engine=manager.engine,
                cipher=cipher,
                # C4 wiring (D14): forward the operator-
                # configured strike ceiling — the value the
                # atomic UPDATE compares against in
                # ``record_failure_with_audit``. Default 10
                # (the spec ceiling from architecture-
                # recommendation.md D5) is honored when the
                # env var is unset; range gate 1..100 is
                # enforced at the config field (``daemon/
                # config.py:2714``).
                strike_ceiling=(
                    config.live_views.passcode_lockout_threshold
                ),
            )
            limiter = VerifyRateLimiter(
                capacity=config.live_views.verify_rate_limit_capacity,
                refill_per_minute=(
                    config.live_views.verify_rate_limit_refill_per_minute
                ),
            )
            app.state.view_passcode_service = passcode_service
            app.state.view_passcode_cipher = cipher
            app.state.view_passcode_grant_ttl_seconds = (
                config.live_views.passcode_grant_ttl_seconds
            )
            app.state.verify_rate_limiter = limiter
            daemon_logger.info(
                "[LiveViews] passcode substrate ready: "
                "strike_ceiling=%d grant_ttl=%ds "
                "rate_limit=%d/%d-per-min",
                # C4 wiring — read from the service's
                # configured ceiling (operator-controllable
                # via ENSEMBLE_LIVE_VIEWS_PASSCODE_LOCKOUT_
                # THRESHOLD, range 1..100, default 10),
                # not from the legacy STRIKE_CEILING class
                # alias (which would report the spec default
                # even after the operator overrode it).
                passcode_service._strike_ceiling,
                config.live_views.passcode_grant_ttl_seconds,
                config.live_views.verify_rate_limit_capacity,
                config.live_views.verify_rate_limit_refill_per_minute,
            )
        except Exception as exc:
            # The cipher raises ``ViewPasscodeCipherUnavailable``
            # on missing SYSTEM_ENCRYPTION_KEY; any DB failure
            # propagates. Both collapse to
            # "subsystem not wired" — the public-lane router
            # falls back to uniform 404 (fail-closed posture;
            # the direct lane is unaffected — requirement 5
            # byte-identical is the public lane's sister
            # guarantee).
            daemon_logger.warning(
                "[LiveViews] passcode substrate init failed "
                "(uniform 404 on the public lane, direct lane "
                "unaffected): %s: %s",
                type(exc).__name__,
                exc,
            )
        else:
            # Passcode service is wired — thread it onto the
            # manager so the ``view_link`` tool factory can
            # read it via ``manager.view_passcode_service``
            # (mirrors the live_views_service injection shape;
            # both the agent-callable tool surface and the
            # request-handling router share one instance).
            manager.set_view_passcode_service(passcode_service)

        # ─────────────────────────────────────────────────────────
        # interactive live-view WRITE lane (2026-12-12) — the public
        # Q&A path (``/views/public/interactive/{view_id}/...``).
        #
        # GATED ON ``config.live_views.enabled`` (FAIL-CLOSED): the
        # service is built ONLY when the live-views subsystem is
        # enabled — the SAME gate as the passcode substrate above.
        # It used to be built UNCONDITIONALLY, which left the public
        # write lane live with live views disabled (fail-open against
        # the subsystem's own posture). The helper owns the guard AND
        # the fail-closed try/except (a failure ⇒ warning + service
        # UNWIRED ⇒ the router answers the uniform 404); the call
        # ALSO sits inside this ``enabled`` block (belt and braces —
        # one gate, two enforcements).
        # ─────────────────────────────────────────────────────────
        _wire_live_view_interactive_service(app, config, manager)
    # Thread the service onto the manager so the ``view_link``
    # tool factory can read it via ``manager.live_views_service``
    # (mirrors the tmp_image_store injection shape; the manager
    # is the canonical seam tools reach shared per-app state
    # through). REWORK 2026-10-07 (m4): the lifespan used to
    # write the private ``_live_views_service`` field directly;
    # the public ``set_live_views_service`` setter is the same
    # wire with a name that survives grep + review.
    manager.set_live_views_service(live_views_service)
    daemon_logger.info(
        f"[LiveViews] subsystem ready: enabled={config.live_views.enabled} "
        f"roots={live_views_service.root_names() or '[]'}"
    )

    # The interactive WRITE lane is wired above, inside the SAME
    # ``config.live_views.enabled`` block as the passcode substrate —
    # see ``_wire_live_view_interactive_service``.

    # ─────────────────────────────────────────────────────────────
    # Phase 3 / plane-integration-revival — PlaneSyncWatchdogService.
    # Periodic sweep that re-drives Plane sync rows stuck in ``error``
    # or ``drift`` (the "never retries" class fix). ALWAYS-ON
    # infrastructure (no kill-switch — per the project owner's HARD
    # POLICY on Batch A codified in ``job_lock_sweep.py``); the only
    # tuning knobs are the four ``ServicesConfig.plane_sync_watchdog_*``
    # fields, all FAIL-FAST-AT-BOOT via pydantic ``Field(ge=...)``. The
    # service constructs cleanly even when the integration is
    # disabled (``PLANE_API_KEY`` empty) — ``start()`` still spawns the
    # task, but ``sweep_once`` returns a no-op summary and emits a
    # ONE-line boot log so an operator can see the gap.
    #
    # Wired AFTER the tmp_image_cleanup service and BEFORE the
    # waiting-children watchdog so the boot-sweep runs as part of the
    # "infrastructure sweeps" block — the first tick fires immediately
    # (no leading sleep) so the ~21 stuck projects observed in prod
    # start recovering without operator intervention.
    from daemon.services.plane_sync_watchdog_service import (
        PlaneSyncWatchdogService,
    )
    plane_sync_watchdog = PlaneSyncWatchdogService(
        project_repo=manager._project_repository,
        interval_seconds=(
            config.services.plane_sync_watchdog_interval_seconds
        ),
        backoff_base_seconds=(
            config.services.plane_sync_watchdog_backoff_base_seconds
        ),
        backoff_max_seconds=(
            config.services.plane_sync_watchdog_backoff_max_seconds
        ),
        max_attempts=(
            config.services.plane_sync_watchdog_max_attempts
        ),
    )
    plane_sync_watchdog.start()
    app.state.plane_sync_watchdog = plane_sync_watchdog
    daemon_logger.info(
        f"[PlaneSync] watchdog started: interval="
        f"{config.services.plane_sync_watchdog_interval_seconds}s "
        f"backoff_base="
        f"{config.services.plane_sync_watchdog_backoff_base_seconds}s "
        f"backoff_max="
        f"{config.services.plane_sync_watchdog_backoff_max_seconds}s "
        f"max_attempts="
        f"{config.services.plane_sync_watchdog_max_attempts}"
    )

    # Wire the project repository into the new /api/plane router (Phase 3).
    # The DI pattern mirrors the projects/settings/queues routers (set a
    # module-level global via the lifespan-set setter; the router's
    # ``get_project_repository`` dependency reads it back).
    from daemon.routers.plane import set_project_repository as set_plane_project_repo
    set_plane_project_repo(manager._project_repository)

    # ─────────────────────────────────────────────────────────────
    # Issue #8 — WAITING_CHILDREN hang watchdog. Periodic asyncio
    # loop that detects parents stuck in WAITING_CHILDREN because a
    # child is hung (non-terminal AND last_activity_at older than the
    # hang threshold) and delivers a guidance notice to the parent
    # via manager.enqueue_message (the WAKING path: MessageQueue +
    # Task rows, WC→RUNNING flip, worker-pool notify — a RAM
    # set_injection append never reaches a parked parent; deep-review
    # 2026-08-27) with provenance "system:watchdog". Mirrors the
    # lifespan-task pattern of the drift reconciler above
    # (asyncio.create_task + cancel/await on shutdown). Disabled when
    # ``config.services.waiting_children_watchdog_enabled`` is False —
    # the loop function returns immediately in that case.
    #
    # Boot semantics (deep-review warning 3; council round-2 W3
    # correction — doc-only): the interval/threshold bounds are
    # enforced at CONFIG VALIDATION — ``ge=1`` / ``ge=0`` fire at
    # ``Settings`` instantiation inside ``load_config()`` (the
    # ``config = load_config()`` call near the top of this lifespan),
    # which runs BEFORE and OUTSIDE the try/except below. Invalid env
    # values therefore FAIL FAST and ABORT BOOT with a pydantic
    # ValidationError — deliberate, council-approved behavior, NOT a
    # disable-with-log. The try/except covers construction-time
    # failures ONLY (repo / watchdog ctor); it disables the watchdog
    # with an ERROR log instead of crashing the already-half-booted
    # daemon, and can never see a config-bounds violation because
    # those crash earlier.
    from daemon.services.waiting_children_watchdog import (
        WaitingChildrenWatchdog,
        run_waiting_children_watchdog_loop,
    )
    # B-N4 pin: construct the repo ONCE — reused by BOTH the
    # watchdog below and the long-tool-nudge scanner block that
    # follows (two engine-holding repos on the same engine would
    # silently double the connection pool).
    instance_repo = SQLModelInstanceRepository(engine=manager.engine)
    try:
        watchdog_instance_repo = instance_repo
        waiting_children_watchdog = WaitingChildrenWatchdog(
            instance_repository=watchdog_instance_repo,
            manager=manager,
            enabled=config.services.waiting_children_watchdog_enabled,
            interval_seconds=config.services.waiting_children_watchdog_interval_seconds,
            hang_threshold_seconds=config.services.waiting_children_watchdog_hang_threshold_seconds,
            # Wedge-fix backstop: inject the manager's task_repo so
            # the wedge-pass live-carrier query has a real repo to
            # call. The watchdog also accepts ``getattr(manager,
            # "_task_repo", None)`` as a fallback, but explicit wiring
            # is preferred for diagnosability (a missing-repo warning
            # would be noise in prod).
            task_repository=getattr(manager, "_task_repo", None),
            # Wake-source gate (anomaly a370b036): the JOB-watcher
            # repository — the armed watch rows are the "this parent
            # still has a live wake source" evidence for an event-watch
            # root. The repository is built ONCE above (the
            # job-notification lanes share it) and handed to the
            # watchdog explicitly; the manager also carries it as
            # ``_watcher_repo`` (the tools access seam) as the
            # watchdog's fallback.
            watcher_repository=watcher_repo,
        )
    except Exception as watchdog_boot_exc:
        app.state.waiting_children_watchdog_task = None
        logger.error(
            f"Waiting-children watchdog DISABLED — construction failed: "
            f"{watchdog_boot_exc}",
            exc_info=True,
        )
    else:
        if waiting_children_watchdog.enabled:
            waiting_children_watchdog_task = asyncio.create_task(
                run_waiting_children_watchdog_loop(
                    waiting_children_watchdog,
                    interval_seconds=waiting_children_watchdog.interval_seconds,
                ),
                name="waiting-children-watchdog",
            )
            app.state.waiting_children_watchdog_task = waiting_children_watchdog_task
            logger.info(
                f"Waiting-children watchdog started: "
                f"interval={waiting_children_watchdog.interval_seconds}s, "
                f"hang_threshold={waiting_children_watchdog.hang_threshold_seconds}s"
            )
        else:
            app.state.waiting_children_watchdog_task = None
            logger.info("Waiting-children watchdog disabled by config")

    # ── Long-tool-call nudge scanner (feature: long-tool-call-nudge) ──
    # Mirrors the watchdog block above (AD-20 / AM-11). The wrapper in
    # daemon/graph.py and this scanner MUST share the module-level
    # ``LONG_TOOL_REGISTRY`` singleton — importing it explicitly here
    # (a per-graph or per-ctor allocation silently no-ops the whole
    # feature; pinned by the T8 identity smoke test).
    from daemon.services.long_tool_nudge import (
        LONG_TOOL_REGISTRY,
        LongToolNudgeScanner,
        run_long_tool_nudge_loop,
    )
    try:
        long_tool_nudge_scanner = LongToolNudgeScanner(
            instance_repo,
            manager,
            registry=LONG_TOOL_REGISTRY,
            # AD-7 phase-2 flip: production uses the real
            # enqueue_message delivery body (phase 1 shipped the
            # STUB_FIRE stub behind this flag).
            handoff_stub_enabled=False,
            enabled=config.long_tool_nudge.enabled,
            interval_seconds=config.long_tool_nudge.interval_seconds,
            default_threshold_seconds=(
                config.long_tool_nudge.default_threshold_seconds
            ),
        )
    except Exception as long_tool_nudge_boot_exc:
        app.state.long_tool_nudge_task = None
        logger.error(
            f"Long-tool-nudge scanner DISABLED — construction failed: "
            f"{long_tool_nudge_boot_exc}",
            exc_info=True,
        )
    else:
        # AD-42 Option (ii): the wrapper's ``finally`` reaches the
        # episode close through the registry it already holds; the
        # threshold resolver + parent lookup ride the same attach so
        # the wrapper resolves thresholds/parentage identically to
        # the scanner.
        LONG_TOOL_REGISTRY.attach_close_handler(
            long_tool_nudge_scanner.close_episode
        )
        LONG_TOOL_REGISTRY.attach_threshold_resolver(
            long_tool_nudge_scanner.resolve_threshold
        )
        LONG_TOOL_REGISTRY.attach_parent_lookup(
            long_tool_nudge_scanner.read_parent_id
        )
        if long_tool_nudge_scanner.enabled:
            long_tool_nudge_task = asyncio.create_task(
                run_long_tool_nudge_loop(
                    long_tool_nudge_scanner,
                    interval_seconds=long_tool_nudge_scanner.interval_seconds,
                ),
                name="long-tool-nudge",
            )
            app.state.long_tool_nudge_task = long_tool_nudge_task
            logger.info(
                f"Long-tool-nudge scanner started: "
                f"interval={long_tool_nudge_scanner.interval_seconds}s, "
                f"default_threshold="
                f"{long_tool_nudge_scanner.default_threshold_seconds}s"
            )
        else:
            app.state.long_tool_nudge_task = None
            logger.info("Long-tool-nudge scanner disabled by config")

    # ── LLM stream-liveness watchdog (llm-stream-stall-hardening L2) ──
    # Daemon-wide tick thread sweeping watched SSE streams. The
    # transports inside the injected LLM http clients and this loop
    # MUST share the module-level ``STREAM_WATCHDOG_REGISTRY``
    # singleton — importing it explicitly here (a per-call or
    # per-thread registry silently no-ops the whole feature; same
    # identity discipline as the LONG_TOOL_REGISTRY pin above).
    # Always-on per fix/flag policy — ``stream_stall_threshold_seconds``
    # is a tuning-only knob (no disable value); a tick/sweep failure is
    # logged and retried next tick, so watchdog breakage degrades to
    # the pre-feature 610s read-deadline behavior, never to a crash.
    from daemon.services.llm_stream_watchdog import (
        STREAM_WATCHDOG_REGISTRY,
        run_stream_watchdog_loop,
    )
    try:
        _stream_watchdog_stop = threading.Event()
        _stream_watchdog_thread = threading.Thread(
            target=run_stream_watchdog_loop,
            args=(
                STREAM_WATCHDOG_REGISTRY,
                float(config.llm.stream_stall_threshold_seconds),
                _stream_watchdog_stop,
            ),
            name="llm-stream-watchdog",
            daemon=True,
        )
        _stream_watchdog_thread.start()
        app.state.llm_stream_watchdog_thread = _stream_watchdog_thread
        app.state.llm_stream_watchdog_stop = _stream_watchdog_stop
        logger.info(
            f"[StreamWatchdog] started: "
            f"threshold={config.llm.stream_stall_threshold_seconds}s"
        )
    except Exception as stream_watchdog_boot_exc:
        app.state.llm_stream_watchdog_thread = None
        app.state.llm_stream_watchdog_stop = None
        logger.error(
            f"[StreamWatchdog] DISABLED — thread start failed: "
            f"{stream_watchdog_boot_exc}",
            exc_info=True,
        )

    # ── Resource monitor (resource-cost-control Phase 1) ──────────────
    # Observability spine: ONE sampler thread + ONE flusher thread
    # (both ``threading.Thread(daemon=True)`` — NEVER asyncio tasks;
    # D1). Boot failure of either degrades the subsystem to
    # disabled (D10) without crashing the lifespan. The facade is
    # reachable via ``app.state.resource_monitor`` for the
    # /api/resources/* endpoints (T8). Construction is wrapped in a
    # try/except so a monitor error can never break boot.
    try:
        from daemon.services.resource_monitor.facade import (
            build_resource_monitor,
        )
        _resource_monitor = build_resource_monitor(
            config_resource_monitor=config.resource_monitor,
            engine=manager.engine,
            # P2 T10/T5 provider wiring (resource-cost-control
            # integration lane): cheap lambdas over the live manager —
            # the deep-scan instances mapping, the graph-task COUNT
            # (len only, D5), and the messaging service's
            # last-seen-message-count map (cheap dict .get). All
            # defensive getattr — a missing attribute degrades that
            # column to None/False, never raises on the tick.
            graph_cache_provider=lambda: getattr(
                manager, "instances", None
            )
            or {},
            graph_tasks_provider=lambda: getattr(
                manager, "_graph_tasks", None
            )
            or {},
            state_message_counts_provider=lambda: getattr(
                getattr(manager, "_messaging_service", None),
                "_last_seen_message_count",
                None,
            )
            or {},
        )
        _resource_monitor.start()
        app.state.resource_monitor = _resource_monitor
        if _resource_monitor.enabled:
            logger.info("[ResourceMonitor] started")
        else:
            logger.warning(
                "[ResourceMonitor] DISABLED — %s",
                _resource_monitor.boot_error,
            )
    except Exception as resource_monitor_boot_exc:
        app.state.resource_monitor = None
        logger.error(
            "[ResourceMonitor] DISABLED — boot failed: %s",
            resource_monitor_boot_exc,
            exc_info=True,
        )

    # ── RAM auto-termination guard (feature/ram-auto-termination P5) ──
    # The composition root: ``app.state.ram_guard`` owns BOTH threads
    # (the tick + the execution lane — arch §15 B16); the facade
    # (``set_ram_guard``) flips the tool lanes' no-op registration to
    # live. OFF (``ENSEMBLE_RAM_GUARD`` parsed by ``load_config`` into
    # the DERIVED ``config.ram_guard_derived_switch``) is a COMPLETE
    # no-op (arch §4.6 item 6): no thread, no registration, no
    # measurement, zero DB queries, no /proc reads — and NO guard
    # object is constructed at all, so not even the boot-time ceiling
    # snapshot runs. ``app.state.ram_guard is None`` either way when
    # OFF. Boot failure degrades the subsystem to disabled (the
    # resource-monitor house shape above) without crashing the
    # lifespan.
    _boot_ram_guard(app, manager, config)

    # ── Metrics exposition listener (metrics-collection P0 T1/T2/T11) ────
    # A SEPARATE localhost-bound (127.0.0.1 only) listener on its own
    # port — NEVER a route on this app (CR-2: this app binds 0.0.0.0
    # with permissive CORS). Boot placement (A13): AFTER the resource
    # monitor and the llm_stream_watchdog. The import lives ON THE
    # LIFESPAN PATH (A27 — the PyInstaller analyzer must see it; it is
    # NOT at daemon/api.py module top level).
    #
    # DEGRADATION: a bind failure (or any boot failure) disables the
    # listener and logs it — the daemon CONTINUES (the resource-monitor
    # boot degradation block above is the pattern). The kill-switch
    # DEFAULTS OFF: nothing is exposed until an operator says so.
    try:
        from daemon.services import metrics_gate
        from daemon.services.metrics_listener import (
            MetricsListener,
            ensure_f0_1_registered,
        )

        # The F0.1 exposition families (the registry is the pinned
        # API). A registry that predates them must NOT stop the socket
        # from binding — the listener degrades to an exposition without
        # the F0.1 families.
        try:
            ensure_f0_1_registered()
        except Exception as metrics_f0_1_registration_exc:
            logger.error(
                "[Metrics] F0.1 family registration FAILED — the "
                "exposition will lack ensemble_metrics_up / "
                "ensemble_metrics_scrape_requests_total / "
                "ensemble_metrics_exposition_seconds: %s",
                metrics_f0_1_registration_exc,
                exc_info=True,
            )

        # The managed tier of the kill-switch (the boot-resolved value —
        # the DB override > env > yaml > default ladder already ran in
        # ``apply_db_settings_overrides``). This is the BOOT FALLBACK:
        # it applies whenever the managed chain carries no DB override
        # for the key.
        _metrics_managed_enabled = bool(
            getattr(config.limits, "metrics_enabled", False)
        )
        metrics_gate.set_managed_metrics_enabled(_metrics_managed_enabled)

        def _read_managed_overrides() -> dict:
            """The managed-key ladder's DB tier (the ``app_settings``
            override rows) — the SAME source the settings API writes."""
            from daemon.services.settings_service import SettingsService

            return SettingsService(engine=manager.engine).get_overrides()

        # ONE provider ⇒ ONE DB read per TTL for EVERY live managed key
        # (the kill-switch, the publisher cadence, the cardinality cap).
        # The read is performed by the RESOLVER'S REFRESHER THREAD — never
        # on a request path (a pooled checkout can block for tens of
        # seconds under the pool-poisoning class) and never on the census
        # thread (the census must NOT consume a pool slot for a boolean).
        metrics_gate.set_managed_metrics_provider(
            metrics_gate.build_managed_values_provider(_read_managed_overrides)
        )
        # The ONE boot log line: the env is unset while the managed key
        # is on — the state must never be mysterious.
        metrics_gate.log_deferral_once()

        from daemon.services.metrics_listener import derive_metrics_port

        _metrics_port = derive_metrics_port(
            config.daemon.port,
            os.environ.get("LIMITS_METRICS_LISTENER_PORT"),
        )
        if _metrics_port is None:
            # Edge policy (N8): clamp-by-disable — the listener is
            # non-fatal by design; derive_metrics_port already logged loudly.
            app.state.metrics_listener = None
        else:
            _metrics_listener = MetricsListener(
                port=_metrics_port,
            )
            if _metrics_listener.start():
                app.state.metrics_listener = _metrics_listener
            else:
                app.state.metrics_listener = None
    except Exception as metrics_listener_boot_exc:
        app.state.metrics_listener = None
        logger.error(
            "[Metrics] listener DISABLED — boot failed: %s",
            metrics_listener_boot_exc,
            exc_info=True,
        )

    # ── PostgreSQL census sampler (metrics-collection P0 T7/T10) ──────
    # A DEDICATED daemon thread on its own NON-POOLED connection — it
    # must never consume a pool slot (the census detects the failure
    # mode a pooled probe would create). Started ALONGSIDE the metrics
    # listener, after the resource monitor.
    try:
        from daemon.services.metrics_census import CensusSampler, resolve_dsn

        _census_dsn: str | None = None
        try:
            if getattr(ensemble_config, "is_postgres", False):
                _census_dsn = resolve_dsn(manager.engine)
        except Exception:  # noqa: BLE001 — a missing DSN ⇒ no census
            _census_dsn = None
        if _census_dsn:
            _metrics_census = CensusSampler(
                interval_s=int(
                    getattr(config.limits, "metrics_census_interval_s", 15)
                ),
                dsn=_census_dsn,
            )
            _metrics_census.start()
            app.state.metrics_census = _metrics_census
        else:
            app.state.metrics_census = None
            logger.info(
                "[Metrics] PostgreSQL census not started — no PostgreSQL DSN"
            )
    except Exception as metrics_census_boot_exc:
        app.state.metrics_census = None
        logger.error(
            "[Metrics] PostgreSQL census DISABLED — boot failed: %s",
            metrics_census_boot_exc,
            exc_info=True,
        )

    # ── Metrics query provider + trend sampler (central-metrics-v1 P3) ──
    # The query door's READ SUBSTRATE + the cadence-driven sampler that
    # fills the in-RAM trend rings the ``/series`` route serves.
    #
    # START ORDER (AM-13 — load-bearing): the metrics listener starts
    # FIRST, the census block runs SECOND, and the sampler starts LAST of
    # the trio.  The census PUBLISHES into the registry, so the sampler
    # must see a settled registry; the listener must never wait on
    # either.  The inverse holds at shutdown: the sampler stops FIRST.
    #
    # The provider is NOT a ``/readyz`` component (AM-24): the
    # readiness composite is parsed by the soak-gate grace discipline and
    # the query door must not grow that surface.
    #
    # DEGRADATION: a construction/start failure disables the sampler and
    # logs it — the daemon CONTINUES (the census/listener blocks above
    # are the pattern).
    try:
        from daemon import checkpoint_metrics as _cm_boot
        from daemon.services.metrics_query import (
            MetricsSampler,
            RegistryMetricsQueryProvider,
            TrendRingStore,
        )

        _metrics_sampler_interval_s = float(
            getattr(config.limits, "metrics_sampler_interval_s", 10) or 10
        )
        # The OBSERVED effective spacing (max(sampler, publisher)) — the
        # ring's depth divisor and the envelope's ``interval_s`` share it.
        try:
            _metrics_effective_interval_s = max(
                _metrics_sampler_interval_s, float(_cm_boot.publisher_cadence())
            )
        except Exception:  # noqa: BLE001 — the default is the fallback
            _metrics_effective_interval_s = max(
                _metrics_sampler_interval_s,
                float(_cm_boot.DEFAULT_PUBLISHER_CADENCE_SECONDS),
            )
        _metrics_ring = TrendRingStore(
            effective_interval_s=_metrics_effective_interval_s,
        )
        _metrics_query_provider = RegistryMetricsQueryProvider(
            census=app.state.metrics_census,
            ring=_metrics_ring,
            listener_enabled=app.state.metrics_listener is not None,
            # LATE-BINDING by necessity: the wedge-capture watchdog is
            # created ~665 lines BELOW this construction site (the
            # wedge-capture start block), so a direct attribute read here
            # would either raise or capture a permanent ``None``.  The
            # resolver is read per request, exactly like
            # ``listener_enabled`` is a process fact rather than a switch
            # — and ``getattr`` is the house pattern for an attribute
            # that may not exist yet (``daemon/routers/wedge_capture.py``,
            # ``metrics_query/wiring/sources.py``).
            capture_active=lambda: (
                getattr(app.state, "wedge_capture_watchdog", None) is not None
            ),
            sampler_interval_s=_metrics_sampler_interval_s,
        )
        app.state.metrics_query = _metrics_query_provider
        # The agent-tool door reads the SAME provider (one provider, one
        # ring, one truth) — the manager-held mount beside the app-state
        # assignment.
        manager.metrics_query_provider = _metrics_query_provider
        _metrics_sampler = MetricsSampler(
            ring=_metrics_ring,
            interval_s=_metrics_sampler_interval_s,
        )
        _metrics_sampler.start()
        app.state.metrics_sampler = _metrics_sampler
        # Metric-threshold alerts (host-resource commission, part C): bind
        # the emission bridge to the running loop + the anomaly-service
        # resolver now that the sampler booted successfully. Alert
        # EVALUATION itself runs inside the sampler tick (the adapter);
        # this only arms the emission side.
        try:
            from daemon.services.metrics_query.alerting.bridge import get_bridge

            get_bridge().bind_loop(asyncio.get_running_loop())
            from daemon.services.skill_capture_observability import (
                resolve_anomaly_service,
            )

            get_bridge().bind_service_resolver(
                lambda: resolve_anomaly_service(manager)
            )
            logger.info(
                "[MetricAlerts] armed — evaluation in the sampler tick, "
                "emission on the event loop"
            )
        except Exception as metric_alerts_arm_exc:  # noqa: BLE001
            logger.warning(
                "[MetricAlerts] arming failed: %s", metric_alerts_arm_exc,
                exc_info=True,
            )
    except Exception as metrics_query_boot_exc:
        app.state.metrics_query = None
        # Fail-visible, not implicit: the tool door's handle is cleared in
        # the SAME breath as the door's handle, so a degraded boot leaves
        # BOTH at None (the tools stay present and refuse loudly).
        manager.metrics_query_provider = None
        app.state.metrics_sampler = None
        logger.error(
            "[Metrics] query provider/sampler DISABLED — boot failed: %s",
            metrics_query_boot_exc,
            exc_info=True,
        )
        logger.warning(
            "[MetricAlerts] INACTIVE — the metrics sampler did not boot; "
            "no metric-threshold alert is evaluated "
            "(ENSEMBLE_METRICS_ENABLED gates EXPOSITION only, alerting is "
            "gated by the sampler)"
        )

    # Registry providers (metrics-collection P0 T5): the publisher
    # cadence and the HARD cardinality cap are LIVE managed keys (plan
    # §5: "No (per-request)"; §13's back-out relies on "raise the cap …
    # no restart"). They therefore read the LIVE managed-value cache
    # (the DB tier of the managed-key ladder, refreshed by the
    # listener's thread) and fall back to the BOOT value when the
    # managed chain carries no override for the key.
    #
    # The reads are PURE (a cached lookup): the registry consults its
    # providers while holding a metric's own lock — a DB round trip
    # there would be the CR-1 wedged-writer failure.
    try:
        from daemon import checkpoint_metrics as cm
        from daemon.services import metrics_gate

        _cadence_provider, _cap_provider = (
            metrics_gate.build_registry_providers(
                scrape_interval_default=int(
                    getattr(config.limits, "metrics_scrape_interval_hint_s", 15)
                ),
                cardinality_cap_default=int(
                    getattr(config.limits, "metrics_cardinality_cap", 2000)
                ),
            )
        )
        cm.set_publisher_cadence_provider(_cadence_provider)
        cm.set_cardinality_cap_provider(_cap_provider)
    except Exception as metrics_registry_provider_exc:
        logger.warning(
            "[Metrics] registry provider wiring failed: %s",
            metrics_registry_provider_exc,
        )

    # Reconcile terminal watches — notify watchers for jobs that already reached terminal state
    reconciled = await job_queue_service.reconcile_terminal_watches()
    if reconciled > 0:
        logger.info(f"Reconciled {reconciled} terminal job watches")
    
    # Initialize DeadLetterService and set on retry engine
    dlq_repository = DeadLetterRepository(engine=manager.engine)
    dead_letter_service = DeadLetterService(
        job_repository=job_repository,
        dlq_repository=dlq_repository,
        job_queue_service=job_queue_service,  # For watcher notifications
        loop=asyncio.get_running_loop(),        # For async bridge
    )
    retry_engine._dlq_service = dead_letter_service
    retry_engine._job_queue_service = job_queue_service  # Wire for Path 6 notifications
    retry_engine._loop = asyncio.get_running_loop()       # Wire event loop

    # Phase 4 (Job as Queue Proxy): wire the DLQ service into
    # JobQueueService so ``_finalize_terminal`` can route the
    # ``Decision.DEAD_LETTER`` path through ``move_to_dlq_standalone``.
    # Done after the retry engine so the dead_letter_service is fully
    # constructed first.
    job_queue_service.set_dlq_service(dead_letter_service)

    # Wire dead_letter_service into InstanceManager
    manager.set_dead_letter_service(dead_letter_service)
    
    # Initialize and start JobFeedbackObserver
    job_feedback_observer = JobFeedbackObserver(
        job_queue_service=job_queue_service,
        event_bus=manager._event_bus,
        job_repo=job_repository,
        lock_repo=lock_repo,
        project_repo=manager._project_repository,
        instance_manager=manager,
    )
    # Addendum A (b3): wire the delivery-completed callback. When a spawned
    # Task/JobItem reaches terminal, the observer closes the matching
    # schedule_executions receipt (dispatched -> executed + outcome) via the
    # durable job_item_id handle. Bounded + fail-soft (never wedges the job).
    from daemon.services.execution_receipt import make_execution_receipt_callback
    job_feedback_observer.set_execution_receipt_callback(
        make_execution_receipt_callback(manager._source_repository)
    )
    await job_feedback_observer.start()
    logger.info("JobFeedbackObserver started")

    # Initialize and start the DependencyBus. Runs after
    # JobFeedbackObserver is created and before JobProcessor.start() so
    # the bus is live when jobs flow. The bus is ALWAYS instantiated —
    # it is the SOLE completion authority (CM was removed in Phase 5).
    # See ``daemon/services/dependency_bus.py`` for the bus API.
    await init_dependency_bus(app, manager)

    # Boot wiring assertion (born-dead fix, 2026-11-21): this call is
    # the ONLY site that registers the bus singleton
    # (``set_dependency_bus``). Services constructed EARLIER in this
    # lifespan — notably ``OrphanWatcherSweepService`` (the C2 wiring
    # above) — used to capture the singleton at construction time and
    # never re-read it, leaving the periodic lane permanently on its
    # bus-is-None branch ("born dead"). The sweep now late-binds, but
    # a bus that failed to start here must be LOUD at boot, not
    # DEBUG-quiet forever: if the singleton is still None, every
    # bus-dependent lane (completion authority included) is degraded
    # this boot. Log ERROR and continue — the boot-without-bus
    # continuation is init_dependency_bus's own design decision.
    if get_dependency_bus() is None:
        logger.error(
            "BOOT WIRING ASSERTION FAILED: DependencyBus singleton is "
            "None after init_dependency_bus — every bus-dependent "
            "lane (orphan-watcher sweep, completion authority) is "
            "non-functional this boot. See the init_dependency_bus "
            "warning above for the underlying cause."
        )

    # Bootstrap system default project (Phase 1 of system_default_project feature)
    # This ensures the system project exists and has its queues provisioned
    # before any other services start using it. Must run BEFORE JobProcessor.start().
    try:
        system_project_id = manager._project_repository.ensure_system_default_project()
        constants.SYSTEM_DEFAULT_PROJECT_ID = system_project_id
        await job_queue_mgmt_service.auto_provision_system_queues(system_project_id)
        # Backfill legacy instances whose project_id is NULL/empty. Such
        # rows (created before the spawn_instance normalisation fix) are
        # invisible to project-scoped gates like the defer-queue idle
        # check, so a paused non-deferred instance on the system default
        # project fails to hold back system_defer_queue. Idempotent
        # (no-op on a clean database); runs every startup.
        try:
            backfilled = await asyncio.to_thread(
                manager._instance_repository.backfill_system_default_project_id,
                system_project_id,
            )
            if backfilled:
                logger.info(
                    f"Backfilled {backfilled} instance(s) with system default "
                    f"project_id {system_project_id}"
                )
        except Exception as backfill_err:
            logger.warning(
                f"Failed to backfill system default project_id on instances: {backfill_err}"
            )
        # Backfill legacy job_queue_items whose project_id is NULL/empty.
        # The SQLite migration ``20260424_000001`` does this on SQLite,
        # but the migration runner is a NO-OP on PostgreSQL, so PG rows
        # keep a NULL project_id. Those rows are invisible to the Jobs
        # UI's project-scoped refresh (``GET /api/jobs?project_id=…``):
        # a paused job on the system default project disappears on
        # refresh even though it shows on initial (unfiltered) page
        # load. Idempotent; runs every startup on both dialects.
        try:
            jobs_backfilled = await asyncio.to_thread(
                job_repository.backfill_system_default_project_id,
                system_project_id,
            )
            if jobs_backfilled:
                logger.info(
                    f"Backfilled {jobs_backfilled} job_queue_items row(s) with "
                    f"system default project_id {system_project_id}"
                )
        except Exception as backfill_err:
            logger.warning(
                f"Failed to backfill system default project_id on jobs: {backfill_err}"
            )
        logger.info(f"System default project bootstrapped: {system_project_id}")
    except Exception as e:
        logger.warning(f"Failed to bootstrap system default project: {e}")
    
    # Initialize and start JobProcessor
    job_processor = JobProcessor(
        queue_service=job_queue_service,
        instance_manager=manager,
        project_repo=manager._project_repository,
        queue_repo=queue_repo,
        poll_interval=30.0,
        dispatch_bus=dispatch_event_bus,
        event_dispatch_enabled=config.job_system.event_dispatch_enabled,
    )
    await job_processor.start()
    logger.info("JobProcessor started")
    
    # C7: Wire JobFeedbackObserver into JobProcessor so MESSAGE-type jobs
    # route through the observer → Task → WorkerPool path. Both the observer
    # and the processor are already constructed; the observer is already
    # started (line 354) and the bus-driven lifecycle path (report Task
    # PROCESS_REPORT → ``_process_event`` → ``_finalize_job``) is wired
    # (Phase 1 — CM removed; the lifecycle event is the SOLE completion
    # authority for parents with children tracked by the bus).
    job_processor.setup_job_feedback_observer(job_feedback_observer)
    logger.info("JobFeedbackObserver wired into JobProcessor")

    # Wire the JobFeedbackObserver onto the InstanceManager facade so the
    # observer's ``_process_event`` lifecycle handler can finalize the
    # parent job after a report turn emits its ``instance_lifecycle``
    # event (i.e. ``_process_event`` → ``_finalize_job``). The bus
    # itself is a pure state machine that only transitions PENDING →
    # FIRED watchers; it does NOT call back into the observer
    # directly — the report Task (PROCESS_REPORT) is the bridge that
    # drives the parent graph turn and produces the lifecycle event.
    manager.set_job_feedback_observer(job_feedback_observer)
    logger.info("JobFeedbackObserver wired into InstanceManager (report_lane=ON)")
    
    # Initialize LiveEventHub for live-only SSE streaming
    app.state.live_hub = manager._live_hub

    # remote-hands center gateway (2026-10-22) — the CENTER service of
    # the remote-hands protocol (SPEC.md v0.1). Wired on ``app.state``
    # so the WebSocket route resolves the SAME instance the agent tools
    # use (the roster and the live sessions are global state).
    #
    # The ROUTE is registered only when ``MCPS_GATEWAY_ENABLED`` is ON
    # (see ``create_app``); the service is wired either way so the agent
    # tools can refuse with a typed error while the transport is off.
    app.state.mcps_gateway_service = manager.mcps_gateway_service
    
    # Initialize NotificationBroadcaster and wire into InstanceManager
    notification_broadcaster = get_notification_broadcaster()
    manager.set_notification_broadcaster(notification_broadcaster)

    # P2.3 B3 (T8a): terminal-class upgrade-journal alerts → SSE, via the
    # M3-wrapped helper — a failing registration NEVER gates startup.
    _register_upgrade_alert_sink(notification_broadcaster)
    
    # Auto-provision system queues for existing projects
    try:
        projects = await asyncio.to_thread(manager._project_repository.list_projects)
        for project in projects:
            await job_queue_mgmt_service.auto_provision_system_queues(project.project_id)
        logger.info(f"Auto-provisioned system queues for {len(projects)} projects")
    except Exception as e:
        logger.warning(f"Failed to auto-provision system queues: {e}")
    
    # Start message sources
    await manager.start_sources()
    
    # Store references on app.state for health check endpoint
    app.state.manager = manager
    app.state.start_time = start_time
    app.state.credential_manager = credential_manager
    app.state.job_queue_service = job_queue_service
    app.state.job_processor = job_processor
    app.state.job_queue_mgmt_service = job_queue_mgmt_service
    app.state.retry_scheduler = retry_scheduler
    app.state.dispatch_event_bus = dispatch_event_bus

    # Store job feedback observer for cleanup
    app.state._job_feedback_observer = job_feedback_observer

    # ─────────────────────────────────────────────────────────────
    # Readiness composite refresher (Auto-Restart Phase 1, ADR-003).
    # /readyz serves an O(1) memory read of the last composite; this
    # background task is the ONLY database toucher for readiness
    # (default every 10s). Mirrors the drift-reconciler task pattern
    # above: asyncio.create_task stored on app.state, cancelled and
    # awaited in the shutdown sequence.
    # ─────────────────────────────────────────────────────────────
    readiness_task = asyncio.create_task(
        _periodic_readiness_refresh_loop(
            manager=manager,
            app_state=app.state,
            interval_seconds=config.services.readiness_refresh_interval_seconds,
            queue_freshness_threshold_seconds=(
                config.services.readiness_queue_freshness_threshold_seconds
            ),
        ),
        name="readiness-refresher",
    )
    app.state.readiness_refresher_task = readiness_task
    app.state.readiness_composite = None  # populated by the first tick
    # ── A1: the class-gated grace tracker (soak-gate-mcp-warmup) ───────
    # The tracker is the STATEFUL half of the grace (arming / expiry /
    # leak-refusal). It lives on ``app.state`` so the readiness detail
    # and the operators can observe it; the refresher owns the tick.
    # It is created HERE (not inside the loop) so the state survives a
    # refresher restart and so the readyz handler can read it.
    app.state.readiness_grace_tracker = GraceTracker()
    daemon_logger.info(
        f"[Readiness] Refresher started: interval={config.services.readiness_refresh_interval_seconds}s, "
        f"queue_freshness_threshold={config.services.readiness_queue_freshness_threshold_seconds}s"
    )

    # ─────────────────────────────────────────────────────────────
    # Memoir Store v1 Phase 3 (T3.2 / D3.1): the embedding worker —
    # a dedicated lifespan asyncio task following the readiness-
    # refresher pattern (create_task stored on app.state, cancelled
    # AND awaited in the shutdown sequence below). Knob-gated AT
    # BOOT (flag #13: "OFF ⇒ the task is never started" covers boot;
    # a RUNNING worker parks per tick instead — D3.12/AM-27). The
    # resolved memoir config tier is stashed so the /readyz advisory
    # block (T0.5) re-resolves the knob with the SAME config tier the
    # boot used, never a tier-less default.
    # ─────────────────────────────────────────────────────────────
    from daemon.services.memoir_embedding_worker import (
        MemoirEmbeddingWorker,
        register_worker,
    )
    from daemon.repositories.memoir.repository import MemoirRepository
    from daemon.tools.memoir_knob import resolve_memoir_knob as _memoir_knob_at_boot

    app.state.memoir_config = config.memoir
    _memoir_boot_knob = _memoir_knob_at_boot(config)
    if _memoir_boot_knob.enabled:
        try:
            memoir_worker = MemoirEmbeddingWorker(
                MemoirRepository(manager.engine),
                config=config,
            )
            memoir_worker_task = asyncio.create_task(
                memoir_worker.run(),
                name="memoir-embedding-worker",
            )
            # Strong references — the naming precedent is
            # ``app.state.readiness_refresher_task`` (api.py, D3.1).
            app.state.memoir_embedding_worker_task = memoir_worker_task
            app.state.memoir_embedding_worker = memoir_worker
            register_worker(memoir_worker)
            daemon_logger.info(
                "[MemoirEmbed] worker started: interval="
                f"{config.memoir.embedding_tick_s}s batch="
                f"{config.memoir.embedding_batch_cap} dims="
                f"{config.memoir.embedding_dimensions}"
            )
        except Exception as memoir_boot_exc:  # noqa: BLE001 — advisory surface
            # The embedding lane must NEVER take the daemon down
            # (DD-6 graceful degradation): lexical recall works with
            # zero embeddings; the advisory block reports not_started.
            app.state.memoir_embedding_worker_task = None
            app.state.memoir_embedding_worker = None
            daemon_logger.warning(
                f"[MemoirEmbed] worker failed to start (lexical-only "
                f"recall continues): {memoir_boot_exc}"
            )
    else:
        app.state.memoir_embedding_worker_task = None
        app.state.memoir_embedding_worker = None
        daemon_logger.info(
            "[MemoirEmbed] worker not started: memoir knob is OFF at boot "
            f"(resolution={_memoir_boot_knob.resolution}); flip "
            "ENSEMBLE_MEMOIR_ENABLED and restart to enable"
        )

    # ─────────────────────────────────────────────────────────────
    # Memoir Store v2 — the REFLECTION worker ("the dream"), phase 2
    # (plan: v2-phase2-plan.md T2.3; flags V2-5, V2-24, V2-35).
    #
    # The SAME shape as the embedding worker above: a lifespan task on
    # ``app.state``, a DEDICATED single-thread executor
    # (``memoir-reflect``), a per-tick knob re-read with park/resume,
    # and a cancel+await in the shutdown sequence below.
    #
    # The lane's own kill-switch (``ENSEMBLE_MEMOIR_REFLECTION_ENABLED``)
    # is read at BOOT to decide whether the task is created at all; a
    # RUNNING worker parks per tick instead (D3.12's shape). A failure
    # to start is ADVISORY: the daemon boots without the dream.
    # ─────────────────────────────────────────────────────────────
    from daemon.services.memoir_reflection_service import (
        MemoirReflectionService,
    )
    from daemon.services.memoir_reflection_worker import (
        MemoirReflectionWorker,
    )
    from daemon.repositories.memoir.constellation_repository import (
        MemoirConstellationRepository,
    )
    from daemon.repositories.memoir.reflection_repository import (
        MemoirReflectionRepository,
    )
    from daemon.repositories.memoir.syntheses_repository import (
        MemoirSynthesesRepository,
    )
    from daemon.repositories.memoir.repository import (
        MemoirPersonaRepository,
    )
    from daemon.services.memoir_keepsake_proposal_service import (
        MemoirKeepsakeProposalService,
    )
    from daemon.tools.memoir_knob import resolve_memoir_reflection_knob

    _reflection_boot_knob = resolve_memoir_reflection_knob(config)
    if _reflection_boot_knob.enabled:
        try:
            _reflection_engine = manager.engine
            # The KEEPSAKE PROPOSAL lane (phase 6, T6.1/T6.3): constructed
            # against the SAME engine, bound to the manager so its enqueue
            # bridge can reach the event loop (the RDRS lane-6 precedent).
            # A construction failure must not take the reflection worker
            # down — the proposal phase is a downstream CONSUMER.
            try:
                _keepsake_proposal_service = MemoirKeepsakeProposalService(
                    _reflection_engine,
                    manager=manager,
                )
            except Exception as _proposal_boot_exc:  # noqa: BLE001 — advisory
                _keepsake_proposal_service = None
                daemon_logger.warning(
                    "[MemoirProposal] service failed to construct (the "
                    f"reflection lane continues without proposals): "
                    f"{_proposal_boot_exc}"
                )
            _reflection_service = MemoirReflectionService(
                reflection_repository=MemoirReflectionRepository(_reflection_engine),
                syntheses_repository=MemoirSynthesesRepository(_reflection_engine),
                constellation_repository=MemoirConstellationRepository(
                    _reflection_engine
                ),
                persona_repository=MemoirPersonaRepository(_reflection_engine),
                keepsake_proposal_service=_keepsake_proposal_service,
                config=config,
                llm_config=_reflection_llm_config(config),
            )
            memoir_reflection_worker = MemoirReflectionWorker(
                _reflection_service,
                config=config,
            )
            memoir_reflection_worker_task = asyncio.create_task(
                memoir_reflection_worker.run(),
                name="memoir-reflection-worker",
            )
            # Strong references — the naming precedent is
            # ``app.state.memoir_embedding_worker_task`` above.
            app.state.memoir_reflection_worker_task = memoir_reflection_worker_task
            app.state.memoir_reflection_worker = memoir_reflection_worker
            daemon_logger.info(
                "[MemoirReflect] worker started: interval="
                f"{getattr(config.memoir_reflection, 'tick_interval_s', 30)}s "
                "thread=memoir-reflect"
            )
        except Exception as memoir_reflect_boot_exc:  # noqa: BLE001 — advisory
            app.state.memoir_reflection_worker_task = None
            app.state.memoir_reflection_worker = None
            daemon_logger.warning(
                f"[MemoirReflect] worker failed to start (the recall keeps "
                f"its v1 shape): {memoir_reflect_boot_exc}"
            )
    else:
        app.state.memoir_reflection_worker_task = None
        app.state.memoir_reflection_worker = None
        daemon_logger.info(
            "[MemoirReflect] worker not started: the reflection knob is OFF "
            f"at boot (resolution={_reflection_boot_knob.resolution}); flip "
            "ENSEMBLE_MEMOIR_REFLECTION_ENABLED and restart to enable"
        )


    # ─────────────────────────────────────────────────────────────
    # Memoir Store v2 — the POIGNANCY worker (phase 4, T4.3/T4.5).
    #
    # The SAME shape as the embedding worker and the reflection worker
    # above: a lifespan task on ``app.state``, a DEDICATED executor
    # (``memoir-poignancy`` — two threads, SEQUENTIAL scoring; see
    # ``daemon/services/memoir_poignancy_worker.py``), a per-tick knob
    # re-read with park/resume, and a cancel+await in the shutdown
    # sequence below.
    #
    # THE TASK IS CREATED UNCONDITIONALLY (the lane's OFF state is a
    # PER-TICK PARK, not a boot gate): AC4 requires that flipping
    # ENSEMBLE_MEMOIR_POIGNANCY_ENABLED back to ``true`` RESUMES the
    # scoring backlog — a boot-gated task would never exist to resume.
    # A failure to start is ADVISORY: the daemon boots without the
    # scorer and the episodes simply stay unscored.
    # ─────────────────────────────────────────────────────────────
    from daemon.services.memoir_poignancy_service import (
        MemoirPoignancyService,
    )
    from daemon.services.memoir_poignancy_worker import (
        MemoirPoignancyWorker,
    )
    from daemon.tools.memoir_knob import resolve_memoir_poignancy_knob

    _poignancy_boot_knob = resolve_memoir_poignancy_knob(config)
    try:
        _poignancy_service = MemoirPoignancyService(
            repository=MemoirRepository(manager.engine),
            config=config,
            llm_config=_poignancy_llm_config(config),
        )
        memoir_poignancy_worker = MemoirPoignancyWorker(
            _poignancy_service,
            config=config,
        )
        memoir_poignancy_worker_task = asyncio.create_task(
            memoir_poignancy_worker.run(),
            name="memoir-poignancy-worker",
        )
        # Strong references — the naming precedent is
        # ``app.state.memoir_reflection_worker_task`` above.
        app.state.memoir_poignancy_worker_task = memoir_poignancy_worker_task
        app.state.memoir_poignancy_worker = memoir_poignancy_worker
        daemon_logger.info(
            "[MemoirPoignancy] worker started: interval="
            f"{getattr(config.memoir_poignancy, 'tick_s', 20)}s "
            f"batch={getattr(config.memoir_poignancy, 'batch_cap', 10)} "
            f"backfill_max={getattr(config.memoir_poignancy, 'backfill_max', 0)} "
            f"thread=memoir-poignancy (resolution={_poignancy_boot_knob.resolution})"
        )
    except Exception as memoir_poignancy_boot_exc:  # noqa: BLE001 — advisory
        app.state.memoir_poignancy_worker_task = None
        app.state.memoir_poignancy_worker = None
        daemon_logger.warning(
            f"[MemoirPoignancy] worker failed to start (the episodes stay "
            f"unscored): {memoir_poignancy_boot_exc}"
        )


    # ─────────────────────────────────────────────────────────────
    # OAuth2 auth background machinery (Phase 2, T2.4/T2.8).
    # Config-gated by settings.auth.enabled: with auth OFF this
    # constructs NOTHING (FR-2 / D5 not-registered — no sweeper task,
    # no OAuthClient, no app.state attributes). With auth ON: the
    # sweeper task follows the readiness-refresher pattern above
    # (created in lifespan, cancelled AND awaited in the shutdown
    # sequence via stop_auth_background), and the boot-time discovery
    # fetch rides the task's first tick — WARN-not-fatal (NFR-7/C4):
    # an unreachable IdP NEVER fails boot and NEVER adds a second
    # exit-78 site (the P1 preflight remains the single owner).
    # ─────────────────────────────────────────────────────────────
    from daemon.services.auth_session.lifecycle import (  # noqa: F401
        start_auth_background,
        stop_auth_background,
    )

    await start_auth_background(app.state, config.auth, manager.engine)

    # ─────────────────────────────────────────────────────────────
    # OAuth2 auth Phase 3 (T3.7 lifespan half): the AuthService +
    # the D3.5 tier-2 fallback one-shot copy (AMEND v1.1 / D2).
    # Auth ON only — with auth OFF neither the config mutation nor
    # the app.state attributes exist (G2.3 introspection contract).
    # The fallback is a ONE-SHOT copy of
    # config.live_views.external_base_url onto the SAME AuthConfig
    # object create_app stashed on app.state (DI-clean: AuthService
    # never imports live_views — it receives the plain string).
    # ─────────────────────────────────────────────────────────────
    if config.auth.enabled:
        config.auth.live_view_external_base_url_fallback = (
            config.live_views.external_base_url
        )
        app.state.auth_config = config.auth
        from daemon.services.auth_service import AuthService

        app.state.auth_service = AuthService(
            config=config.auth,
            repository=app.state.auth_session_repository,
            oauth_client=app.state.oauth_client,
            bind_host=config.daemon.host,
            bind_port=config.daemon.port,
            host_recorder=host_recorder,
        )
        daemon_logger.info(
            "[Auth] AuthService ready (session validate is PG-only; "
            "redirect chain tier-1=%s tier-2=%s)",
            "set" if config.auth.external_redirect_base else "unset",
            "set" if config.auth.live_view_external_base_url_fallback else "unset",
        )

    # ─────────────────────────────────────────────────────────────
    # OAuth2 auth Phase 3 (T3.11): the MCP-KB MODULE-OWNED key store —
    # constructed in BOTH auth states (FR-42 module-lane independence;
    # D20a module-owned storage). While the store is empty the mounts
    # behave byte-identically to the pre-build open posture; the first
    # minted key (T3.12 CRUD) activates the guard.
    # ─────────────────────────────────────────────────────────────
    from daemon.mcp.kb_keys import McpKbKeyStore

    app.state.mcp_kb_key_store = McpKbKeyStore(manager.engine)
    daemon_logger.info(
        "[KbKeys] module key store ready (active_keys=%d)",
        len(app.state.mcp_kb_key_store.list_keys()),
    )
    # M-4 (2026-10-11 security review): name the empty-store window at
    # boot — while the store is empty the KB mounts are in bootstrap
    # pass-through (no key required). The WARN is the operator-visible
    # half; GET /api/mcp/kb/keys/guard-status is the runtime probe.
    if not app.state.mcp_kb_key_store.has_active_keys():
        daemon_logger.warning(
            "[KbKeys] key store EMPTY — /api/mcp/kb and /api/mcp/kb/sse "
            "are in bootstrap pass-through (requests NOT key-gated). "
            "Mint the first key via POST /api/mcp/kb/keys to activate "
            "the guard; probe posture via GET /api/mcp/kb/keys/guard-status."
        )

    # ─────────────────────────────────────────────────────────────
    # v0.15.3 P1 Item 4 — UpgradeJournalSweepService: periodic
    # reconcile_pending_op (the pending_op previously reconciled ONLY
    # at tool entry — a stale armed op starved re-arm ~20min) +
    # pending_actions GC + the executor reaper (queue + worker; the
    # manager drain seam enqueues every armed executor through
    # manager.set_upgrade_journal_sweep below). ALWAYS-ON (no kill
    # switch — HARD POLICY, same as JobLockSweepService); knobs are
    # the interval + reaper timeout (ServicesConfig, pydantic
    # fail-fast at boot). Wired AFTER the app.state wiring above and
    # BEFORE first request; shutdown mirrors the JobLockSweepService
    # block in the shutdown sequence.
    #
    # One-time boot reconcile runs here (best-effort — a torn journal
    # logs and boot continues; the launcher's boot sweep remains the
    # deeper backstop). FRESH-BOOT EDGE: on a FIRST boot there is no
    # journal and no arms, so the boot pass is a harmless no-op — no
    # false-positive clears are possible (reconcile is READ-FIRST and
    # returns None on an absent journal).
    # ─────────────────────────────────────────────────────────────
    from daemon.services.upgrade_journal_sweep import (
        DEFAULT_UPGRADE_JOURNAL_SWEEP_INTERVAL_SECONDS,
        DEFAULT_REAPER_TIMEOUT_SECONDS,
        UpgradeJournalSweepService,
    )
    from daemon.tools import upgrade_journal as _boot_uj
    from daemon.tools.upgrade_tools import (
        _resolve_install_dir,
        _self_env_marker,
    )

    upgrade_install_dir = _resolve_install_dir(_self_env_marker())
    # Post-Restart Arm-Notify (Phase 2 T9 + T18, r4 fold C2): wire the
    # manager into the sweep service as a constructor kwarg. The wake
    # delivery's ``self._manager.enqueue_message`` + ``stamp_user_origin_window``
    # are reachable only via this wired attribute — a module-level
    # ``manager`` reference would violate AC6 (parallel-machinery ban).
    # The manager singleton is in scope at this lifespan block; the
    # existing ``manager.set_upgrade_journal_sweep(upgrade_journal_sweep)``
    # call below (api.py:1514 in the pre-feature version) confirms
    # availability. No-op when manager is not yet constructed.
    # promote-handback-halt Phase 2 (T6) — the serving-green closer's
    # health seam. A PROVIDER (callable), never a captured composite:
    # the readiness composite is refreshed on a cadence and a captured
    # value would go stale (the closer would judge a long-dead snapshot).
    # It reads the SAME cached composite /readyz serves (O(1), zero DB).
    # ``None`` before the first readiness tick ⇒ the closer treats the
    # composite as missing ⇒ DEFER (never a verdict — AM-P2-8).
    def _readiness_composite_provider() -> ReadinessComposite | None:
        return getattr(app.state, "readiness_composite", None)

    upgrade_journal_sweep = UpgradeJournalSweepService(
        upgrade_install_dir,
        reconcile_interval_seconds=(
            config.services.upgrade_journal_sweep_interval_seconds
        ),
        reaper_timeout_seconds=(
            config.services.upgrade_journal_reaper_timeout_seconds
        ),
        manager=manager,
        readiness_provider=_readiness_composite_provider,
    )
    try:
        if upgrade_install_dir is not None:
            boot_note = _boot_uj.reconcile_pending_op(upgrade_install_dir)
            if boot_note:
                logger.info(
                    "UpgradeJournalSweepService boot reconcile: %s",
                    boot_note,
                )
            # upgrade-journal tear-proof §3.2 row 11 — ONE fsyncing
            # whole-document rewrite per boot.  The LAUNCHER's own journal
            # write is fsync-free on purpose (G9: launcher purity — no
            # python, no `sync`, no `dd conv=fsync`), so the boot row it
            # writes is only as durable as the filesystem's ordering
            # allows.  This rewrite (file fsync + directory fsync) is the
            # NEXT fsyncing writer ⇒ it makes that row durable.  It runs
            # ONCE per boot, right after the boot reconcile, with the
            # journal already in hand.  Never wedges boot: the helper
            # reports and skips a torn/absent/unwritable journal.
            try:
                fsync_note = _boot_uj.fsync_journal_boot(upgrade_install_dir)
                if fsync_note:
                    logger.info("upgrade_journal: %s", fsync_note)
            except Exception as boot_fsync_exc:  # noqa: BLE001 — never wedge boot
                logger.warning(
                    "upgrade_journal: boot fsync rewrite raised %s — the boot "
                    "path continues",
                    type(boot_fsync_exc).__name__,
                )
            # agent-restart §3.3 N5 + rev-5: boot-lane stale restart-arm
            # closure — an abandoned kind=restart op (daemon died between
            # arm and drain) NEVER expires on its own; this closes it as
            # ``restart_abandoned`` + frees the run_id-matched journal
            # lock BEFORE the wake boot sweep below (the event is a WAKE
            # superset member, so the arming instance receives the
            # wake-abandonment notify on this same boot pass). Never
            # auto-executes. Wrapped — never aborts boot.
            try:
                stale_note = _boot_uj.close_stale_restart_arm(
                    upgrade_install_dir
                )
                if stale_note:
                    logger.info(
                        "agent-restart boot stale-arm closure: %s",
                        stale_note,
                    )
            except Exception as stale_exc:  # noqa: BLE001 — never wedge boot
                logger.warning(
                    "agent-restart boot stale-arm closure failed "
                    "(periodic reconcile remains): %s",
                    stale_exc,
                )
            # Post-Restart Arm-Notify (Phase 2 T9, D-FA5.4 + ADR-040):
            # the wake sweep's boot pass. Wrapped in try/except (never
            # aborts boot); the wake sweep itself is wrapped at TWO levels
            # (per-wake + sweep-level) so a wake failure cannot abort boot.
            try:
                wake_result = await upgrade_journal_sweep.sweep_wake_records()
                logger.info(
                    "UpgradeJournalSweepService wake boot sweep: %s",
                    wake_result,
                )
            except Exception as wake_boot_exc:  # noqa: BLE001
                logger.warning(
                    "UpgradeJournalSweepService wake boot sweep failed "
                    "(the periodic tick will retry): %s",
                    wake_boot_exc,
                )
        # Auto-Continue RUNNING instances after restart
        # (feature/auto-continue-running-after-restart, Phase 2):
        # the pass continues every instance that was ``status='running'``
        # at the moment the daemon died, by re-scheduling its
        # interrupted turn via ``_schedule_explicit_handle_resume
        # (silent=True)``. Placement here is the ENVELOPE-try BODY
        # level — SIBLING of the ``if upgrade_install_dir is not None:``
        # block above (NOT nested inside it, so dev boots also run
        # the pass; the kill-switch
        # ``ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART=0`` is the
        # only legitimate way to disable on dev). After the wake
        # sweep (D3 / AC4) and before the periodic tick (consistent
        # state). Three-layer never-wedge: per-instance (in the
        # service) → sweep-level (in the service) → lifespan inner
        # try/except (here).
        try:
            from daemon.services.auto_continue_boot_pass import (
                continue_running_instances_after_restart,
                sweep_orphaned_live_turns,
            )
            # ── wedge-capture boot record (A8 / F-04 / RK-20) ──────────
            # The import is LAZY and ISOLATED: a failure to import the
            # diagnostics module must NEVER disable the auto-continue
            # passes (this envelope's ``except`` only WARNs, so a
            # top-level ImportError would silently skip BOTH passes —
            # a settled-item violation). The INTENT record is written
            # BEFORE the pass and carries ``mode="unknown"``; the pass
            # result is the SOLE mode authority and overwrites it.
            wedge_record = None
            try:
                from daemon.services.wedge_capture import boot_record as wedge_record
                wedge_record.write_intent_record(
                    wedge_record.resolve_capture_root(data_dir), get_boot_epoch(),
                )
            except Exception as wedge_intent_exc:  # noqa: BLE001
                logger.warning(
                    "Wedge-capture boot-record intent write failed "
                    "(auto-continue unaffected): %s", wedge_intent_exc,
                )
            continue_result = await continue_running_instances_after_restart(
                manager=manager, boot_epoch=get_boot_epoch(),
            )
            logger.info("AutoContinue boot pass: %s", continue_result)
            # D13 follow-up (NG-8) — task-less orphan sweep; never raises.
            sweep_result = await sweep_orphaned_live_turns(
                manager=manager, boot_epoch=get_boot_epoch(),
            )
            # Stranded-running surfacing pass (boot-recovery hole closure):
            # retires RUNNING instances stranded by a daemon death whose
            # checkpoint predates the boot epoch (or which have no
            # checkpoint at all). NEVER resumes (idempotency). Never raises.
            try:
                from daemon.services.auto_continue_boot_pass import (
                    surface_stranded_running_instances,
                )
                stranded_result = await surface_stranded_running_instances(
                    manager=manager, boot_epoch=get_boot_epoch(),
                )
                logger.info("Stranded-running surfacing pass: %s", stranded_result)
            except Exception as stranded_exc:  # noqa: BLE001
                logger.warning(
                    "Stranded-running surfacing pass failed (backstop "
                    "continues): %s", stranded_exc,
                )
            # The boot record — the effective-mode carrier (D16). The
            # mode comes from the PASS RESULT; the recorder never
            # re-reads the environment (A8's single-read rule).
            if wedge_record is not None:
                try:
                    wedge_record.write_boot_record(
                        wedge_record.resolve_capture_root(data_dir),
                        get_boot_epoch(),
                        effective_mode=getattr(
                            continue_result, "auto_continue_mode", "unknown",
                        ),
                        raw_env_value=getattr(
                            continue_result, "auto_continue_raw_env", None,
                        ),
                        passes={
                            "autocontinue": wedge_record.result_to_dict(
                                continue_result
                            ),
                            "orphan_sweep": wedge_record.result_to_dict(
                                sweep_result
                            ),
                        },
                    )
                except Exception as wedge_record_exc:  # noqa: BLE001
                    logger.warning(
                        "Wedge-capture boot record write failed "
                        "(never wedges): %s", wedge_record_exc,
                    )
        except Exception as cont_boot_exc:  # noqa: BLE001
            logger.warning(
                "AutoContinue boot pass failed (StaleTaskRecovery "
                "backstop will catch orphans at boot+10min): %s",
                cont_boot_exc,
            )
        # ── Boot-consistency reconciler (fix/post-outage-recovery SCOPE b) ──
        # Runs IMMEDIATELY AFTER the orphan sweep above (sibling of the
        # auto-continue / orphan-sweep passes in the lifespan BODY block —
        # NOT nested in the upgrade-install-dir if). Reconciles RUNNING
        # instances left with no durable work by the boot-window queue GC
        # leg (the 2026-11-23 outage RCA). 100% PG-derived selection; the
        # lane has its own three-layer never-wedge isolation and NEVER
        # raises — this third (lifespan) envelope is belt-and-suspenders.
        # The kill-switch is the shared
        # ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART (same logical action).
        try:
            from daemon.services.boot_consistency_reconciler import (
                reconcile_boot_consistency,
            )

            reconcile_result = await reconcile_boot_consistency(
                manager=manager, boot_epoch=get_boot_epoch(),
            )
            logger.info("BootConsistency reconciler: %s", reconcile_result)
        except Exception as boot_reconcile_exc:  # noqa: BLE001 — never wedge
            logger.error(
                "[BOOT_RECOVERY_DB_ERROR] pass=lifespan: boot-consistency "
                "reconciler raised (never-wedge holds; readyz leg may be "
                "stale): %s: %s",
                type(boot_reconcile_exc).__name__, boot_reconcile_exc,
            )
        # Stale-pause backstop boot pass (feature/fix/question-pause-
        # resume-asymmetry, R3). Placement: AFTER ``setup_worker_pool``
        # (the task repo / instance repository are live) and next to
        # the boot-orphan sweep above.
        #
        # The pass is awaited DIRECTLY on the lifespan loop — it never
        # bridges a coroutine onto the loop it is running on (the
        # sync/async self-block class; see
        # ``daemon/services/stale_pause_sweep.py``). It never raises:
        # a failure here leaves the parked instances to the periodic
        # tick.
        try:
            if not config.services.stale_pause_sweep_enabled:
                logger.info(
                    "Stale-pause boot sweep: disabled by config — skipped"
                )
            else:
                from daemon.services.stale_pause_sweep import sweep_stale_pauses

                stale_pause_result = await sweep_stale_pauses(
                    manager,
                    age_bound_seconds=(
                        config.services.stale_pause_sweep_age_bound_seconds
                    ),
                    batch_cap=config.services.stale_pause_sweep_batch_cap,
                )
                logger.info(
                    "Stale-pause boot sweep: %s", stale_pause_result
                )
        except Exception as stale_pause_exc:  # noqa: BLE001
            logger.warning(
                "Stale-pause boot sweep failed (the periodic tick will "
                "retry): %s",
                stale_pause_exc,
            )
    except Exception as boot_exc:  # best-effort — never aborts boot
        logger.warning(
            "UpgradeJournalSweepService boot reconcile failed (the "
            "periodic tick will retry): %s",
            boot_exc,
        )
    upgrade_journal_sweep.start()
    # ── wedge-capture watchdog (T17 / A9 / F-02) ─────────────────────
    # START anchor: immediately after ``upgrade_journal_sweep.start()``
    # and before ``app.state.upgrade_journal_sweep = …`` — that is the
    # one syntactically valid statement boundary (F-02: the earlier
    # ``:2718`` anchor fell INSIDE the ``logger.info(`` opened a few
    # lines below and was syntactically impossible).
    #
    # The start is OUTSIDE the upgrade-journal envelope's ``try`` and
    # carries its OWN try/except + its OWN log line — a raising start
    # is NOT misattributed to the upgrade-journal envelope, and it
    # never aborts the boot (the three-layer never-wedge contract).
    #
    # START-SITE TRUTH (W4): this site sits AFTER the awaited
    # AutoContinue boot pass above — the watchdog is NOT live during
    # that pass, so a wedge DURING the boot pass itself is outside the
    # instrument's reach. The F-02 anchor is plan-pinned and is NOT
    # moved by the fix-forward lane; boot-pass observability would be
    # a plan amendment and is out of scope here. From THIS point on,
    # the tick loop observes wedge conditions.
    try:
        from daemon.services.wedge_capture.config import WedgeCaptureConfig
        from daemon.services.wedge_capture.watchdog import WedgeCaptureWatchdog

        _wedge_config = WedgeCaptureConfig.from_env(data_dir=data_dir)
        if _wedge_config.enabled:
            _wedge_watchdog = WedgeCaptureWatchdog(
                config=_wedge_config,
                manager=manager,
                app_state=app.state,
                loop=getattr(manager, "_loop", None),
                boot_epoch=get_boot_epoch(),
                release_version=__version__,
            )
            _wedge_watchdog.start()
            app.state.wedge_capture_watchdog = _wedge_watchdog
        else:
            app.state.wedge_capture_watchdog = None
            logger.info(
                "Wedge-capture watchdog disabled "
                "(ENSEMBLE_WEDGE_CAPTURE_ENABLED=0)"
            )
    except Exception as wedge_start_exc:  # noqa: BLE001
        app.state.wedge_capture_watchdog = None
        logger.warning(
            "Wedge-capture watchdog failed to start (never wedges the "
            "boot): %s", wedge_start_exc,
        )
    app.state.upgrade_journal_sweep = upgrade_journal_sweep
    manager.set_upgrade_journal_sweep(upgrade_journal_sweep)
    logger.info(
        f"UpgradeJournalSweepService started: interval="
        f"{config.services.upgrade_journal_sweep_interval_seconds}s "
        f"(default {DEFAULT_UPGRADE_JOURNAL_SWEEP_INTERVAL_SECONDS}s), "
        f"reaper_timeout="
        f"{config.services.upgrade_journal_reaper_timeout_seconds}s "
        f"(default {DEFAULT_REAPER_TIMEOUT_SECONDS}s), install_dir="
        f"{upgrade_install_dir or '<none — dev/unresolved>'}"
    )

    # ── Supersession reconcile — the BOOT half (chat-bound instance
    # lifecycle Phase 6, plan §9.8) ───────────────────────────────────
    # Heals a crash between the supersession tombstone and its releases:
    # the RECORD-keyed sweep (``instance_supersessions`` rows still
    # ``pending``) completes the P-scoped teardown, re-runs the idempotent
    # CAS re-point from the record, re-runs the release set and settles
    # the row. A superseded (TERMINATED) predecessor is INVISIBLE to every
    # status-scoped boot pass above — the record is the only durable thing
    # that names it, so THIS pass is what makes the fence's release half
    # hold from the first moment after a crash.
    #
    # Placement: AFTER the stale-pause pass and BEFORE the P4 engine block
    # (the periodic lane starts on an already-healed table). Shape = the
    # stale-pause precedent: awaited DIRECTLY on the lifespan loop — it
    # never bridges a coroutine onto the loop it is running on — in its
    # OWN try/except, and it NEVER raises: a failure here leaves the
    # pending rows to the periodic tick / the next boot.
    try:
        from daemon.services.supersession_reconcile import (
            sweep_pending_supersessions,
        )

        supersede_boot_result = await sweep_pending_supersessions(
            manager, boot_epoch=get_boot_epoch()
        )
        logger.info("Supersession reconcile boot sweep: %s", supersede_boot_result)
    except Exception as supersede_exc:  # noqa: BLE001 — never wedge; the periodic tick retries
        logger.warning(
            "Supersession reconcile boot sweep failed (the periodic tick will retry): %s",
            supersede_exc,
        )

    # ─────────────────────────────────────────────────────────────
    # P4 — central engine boot wiring (Engine Arc Phase 1 / T4.4–T4.6).
    # ONE contiguous try/except-guarded block. DORMANT POSTURE (CS-1): N
    # observer specs registered (execute_fn withheld), zero executables,
    # shadow rows present, ALL SERVICES_*_USE_ENGINE unset — registration for
    # observation is NOT migration. Off the readyz-green critical path (D4.3:
    # after init_dependency_bus and the readiness refresher task creation).
    # F-16: disjoint from the live-defects api.py regions. F-8/F-12/F-13/
    # F-14/F-15 untouched. A failure logs WARNING and boot CONTINUES.
    # ─────────────────────────────────────────────────────────────
    _engine_block_entry_t0 = time.perf_counter()  # UNGATED whole-block telemetry (D4.9)
    _engine_svc = None  # C1: pre-bound so the except handler can drop a partial executor
    try:
        from daemon.services.engine.boot import (
            build_observer_specs,
            describe_use_engine_flags,
            run_boot_pass,
        )
        from daemon.services.engine.engine import EngineService
        from daemon.services.engine.guardrails import (
            DependencyRef,
            assert_dependencies_resolvable,
        )
        from daemon.services.engine.killswitch import EngineSwitchResolver
        from daemon.services.engine.registry import EngineRegistry
        from daemon.services.engine.watchdog import (
            EngineWatchdog,
            make_direct_db_rearm,
        )
        from daemon.repositories.engine.repository import EngineRepository
        from daemon.services.event_registry.emit import set_event_sink

        _engine_cfg = config.engine
        _engine_repo = EngineRepository(manager.engine)
        _engine_registry = EngineRegistry(_engine_repo)
        _engine_switch = EngineSwitchResolver(resolver=os.environ.get)
        _engine_svc = EngineService(
            _engine_repo,
            _engine_registry,
            _engine_cfg,
            shadow_mode=_engine_cfg.shadow_mode,
            # D3.12 — the kill-switch resolver is INJECTED into the engine.
            # The tick path consults it AT TICK TIME (D3.6) on every
            # dispatch, so a flip of the switch takes effect on the next
            # tick, with no restart. It caches nothing and the tick never
            # reads os.environ itself.
            switch_resolver=_engine_switch,
        )

        # N dormant observer specs — execute_fn withheld by construction.
        _observer_specs = build_observer_specs(config)

        # Husk-recovery lane (engine-native). FAIL-SOFT: a raise leaves the
        # observer specs + the pilot executor intact (W-6).
        _native_specs: list = []
        _all_specs = _observer_specs
        try:
            from daemon.services.husk_recovery import (
                build_husk_recovery_spec,
                compose_boot_specs,
                build_husk_recovery_executor,
            )

            _native_specs = build_husk_recovery_spec(config)
            _all_specs = compose_boot_specs(_observer_specs, _native_specs)

            async def _husk_registration_pass():
                for _spec in _native_specs:
                    await _engine_registry.aregister(_spec)

            await run_boot_pass(
                _husk_registration_pass(),
                float(_engine_cfg.boot_pass_deadline_seconds),
                "husk_recovery_registration",
            )

            # Attach unconditionally (the lane has no legacy loop to
            # suppress — the core's tick-time gates are the only gates).
            def _get_manager():
                return manager

            _engine_svc.set_executor(
                "husk-recovery",
                build_husk_recovery_executor(
                    main_loop=asyncio.get_running_loop(),
                    # AC-C15 (n-d): the manager is LATE-BOUND — the getter
                    # reads ``manager`` at CALL time (never captured at
                    # wiring time), exactly like the pilot's
                    # ``get_dependency_bus as _get_pilot_bus``.
                    manager_getter=_get_manager,
                ),
            )
            _engine_svc.set_dependencies(
                "husk-recovery",
                [DependencyRef(label="manager", getter=_get_manager)],
            )
            logger.info(
                "husk-recovery: engine executor registered; "
                "dependency 'manager' late-bound at tick"
            )
        except Exception as _exc:  # noqa: BLE001 — fail-soft (W-6)
            logger.error("husk-recovery registration failed: %s", _exc)
            _native_specs = []
            _all_specs = _observer_specs

        # Supersession-reconcile lane (engine-native — chat-bound
        # instance lifecycle Phase 6, plan §9.7). The PERIODIC half of the
        # reconcile; the boot half is the awaited lifespan block above.
        # FAIL-SOFT sibling of the husk lane (W-6): a raise leaves the
        # observer + husk specs and their executors intact — this lane is
        # simply absent (no half-lane: a partially attached executor is
        # dropped).
        _all_specs_before_supersede = _all_specs
        try:
            from daemon.services.husk_recovery import compose_boot_specs
            from daemon.services.supersession_reconcile import (
                build_supersession_reconcile_executor,
                build_supersession_reconcile_spec,
            )

            _supersede_specs = build_supersession_reconcile_spec(config)
            _all_specs = compose_boot_specs(_all_specs, _supersede_specs)

            async def _supersede_registration_pass():
                for _spec in _supersede_specs:
                    await _engine_registry.aregister(_spec)

            await run_boot_pass(
                _supersede_registration_pass(),
                float(_engine_cfg.boot_pass_deadline_seconds),
                "supersession_reconcile_registration",
            )

            def _get_manager_for_supersede():
                # LATE-BOUND — the manager is read at tick time, never
                # captured at wiring time (the husk lane's getter shape).
                return manager

            _engine_svc.set_executor(
                "supersession-reconcile",
                build_supersession_reconcile_executor(
                    main_loop=asyncio.get_running_loop(),
                    manager_getter=_get_manager_for_supersede,
                ),
            )
            _engine_svc.set_dependencies(
                "supersession-reconcile",
                [DependencyRef(label="manager", getter=_get_manager_for_supersede)],
            )
            logger.info(
                "supersession-reconcile: engine executor registered; "
                "dependency 'manager' late-bound at tick"
            )
        except Exception as _supersede_exc:  # noqa: BLE001 — fail-soft (W-6)
            logger.error(
                "supersession-reconcile registration failed: %s", _supersede_exc
            )
            _supersede_specs = []
            _all_specs = _all_specs_before_supersede
            if _engine_svc is not None:
                _engine_svc._executors.pop("supersession-reconcile", None)

        # ── disk-watchdog OBSERVABILITY JobSpec (system-disk-metric-alert
        # core-service lane, 2026-12-13) ─────────────────────────────────
        # Self-describing observer (ServiceMeta service_tag="disk_watchdog",
        # category="disk") — NO executor attached (JobSpec carries no
        # execute_fn by construction), so the engine can never dispatch
        # it. THE LIFESPAN SERVICE DOES THE ACTUAL WORK.
        # DO NOT FLIP ENSEMBLE_ENGINE_SHADOW_MODE: executing a NEW job
        # through the engine core would require flipping the GLOBAL
        # shadow mode — which would ALSO activate husk-recovery
        # (wi-942c1844 gap). The spec stays registered/observable and
        # the gap is stated in its metadata (execution:
        # "lifespan_service"). FAIL-SOFT: a registration failure logs
        # and boot CONTINUES.
        try:
            from daemon.services.disk_watchdog.engine_job import (
                build_disk_watchdog_spec,
            )

            _disk_watchdog_spec = build_disk_watchdog_spec()
            _all_specs = _engine_specs_with_disk_watchdog(
                _all_specs, _disk_watchdog_spec
            )

            await _register_disk_watchdog_spec(
                _engine_registry,
                _disk_watchdog_spec,
                _engine_cfg.boot_pass_deadline_seconds,
            )
            logger.info(
                "disk-watchdog: engine JobSpec registered (OBSERVABILITY "
                "only — no executor; the lifespan service owns execution)"
            )
        except Exception as _exc:  # noqa: BLE001 — fail-soft, boot continues
            logger.error("disk-watchdog JobSpec registration failed: %s", _exc)
            # I3: a registration failure is REPORTED, never log-only.
            await _report_disk_watchdog_registration_failure(_exc, manager)

        _engine_gated_t0 = time.perf_counter()

        async def _engine_registration_pass():
            for _spec in _observer_specs:
                await _engine_registry.aregister(_spec)

        # Deadlined registration pass (BOOT_PASS; expire ⇒ ERROR + CONTINUE).
        await run_boot_pass(
            _engine_registration_pass(),
            float(_engine_cfg.boot_pass_deadline_seconds),
            "engine_registration",
        )

        # Engine Arc Phase-2 pilot — the FIRST executable registration.
        # The SAME ownership CONJUNCT as the construct site (same
        # ``config.engine`` object ⇒ no divergent resolution):
        #   flag ON ∧ engine enabled ∧ engine shadow OFF.
        # Flag OFF/unset (or shadow ON, or engine disabled): NO executor
        # (this job stays shadow-skipped; the legacy loop owns).
        # Conjunct true: executor registered here AND the legacy loop
        # suppressed at the construct site — exactly one executor, no
        # double-execution window.
        if engine_owns_execution(engine_config=_engine_cfg):
            from daemon.services.dependency_bus import (
                get_dependency_bus as _get_pilot_bus,
            )

            _engine_svc.set_executor(
                "orphan-watcher",
                build_engine_executor(min_watcher_age_seconds=orphan_sweep_grace),
            )
            # Born-dead trap impossibility: the bus is a declared singleton
            # getter resolved at EVERY due-time (never ctor-captured). The
            # boot wiring assertion below now checks it for a REAL adopter.
            _engine_svc.set_dependencies(
                "orphan-watcher",
                [
                    DependencyRef(
                        label="dependency_bus", getter=_get_pilot_bus
                    )
                ],
            )
            logger.info(
                "orphan-watcher pilot: engine executor registered, legacy "
                "loop suppressed (%s=1); dependency_bus late-bound at tick",
                ORPHAN_WATCHER_ENGINE_FLAG,
            )

        # T4.6 — boot wiring assertion immediately after the registration pass.
        _engine_wiring_report = assert_dependencies_resolvable(
            [
                (_spec, _engine_svc.get_dependencies(_spec.id))
                for _spec in _all_specs
            ]
        )
        if not _engine_wiring_report.ok:
            for _jid, _labels in _engine_wiring_report.unresolved.items():
                for _label in _labels:
                    logger.error(
                        "engine boot wiring: unresolved dependency %s -> %s",
                        _jid,
                        _label,
                    )
            logger.error(
                "engine boot wiring summary: %s", _engine_wiring_report.summary()
            )

        # AMD-5 — the set_event_sink composition line (ONE owner: P4 T4.4).
        set_event_sink(_engine_svc.ingest_event)

        # Start the tick task and the engine-independent watchdog (AMD-2:
        # watchdog start is OUTSIDE the construction try, owns this envelope).
        await _engine_svc.start()
        _engine_watchdog = EngineWatchdog(
            _engine_svc,
            _engine_cfg,
            rearm=make_direct_db_rearm(_engine_repo),
        )
        _engine_watchdog.start()

        # Store both handles on app.state (shutdown clears them).
        app.state.engine_service = _engine_svc
        app.state.engine_watchdog = _engine_watchdog

        # P6 mount (coordination addendum): assemble the observability adapter
        # consumed by daemon/routers/engine.py. Read-only; no router change.
        from types import SimpleNamespace as _SN

        from daemon.services.dependency_bus import get_dependency_bus

        _engine_dep_bus = get_dependency_bus()  # None-safe (unwired boot ⇒ live=None)

        app.state.engine_observability = _SN(
            repository=_engine_repo,
            engine_service=_engine_svc,
            maintenance_service=getattr(manager, "_maintenance_service", None),
            switch_resolver=_engine_switch,
            # D5.4 second live source: dependency_bus bound into the snapshot
            # call (projection.event_view only forwards `bus=`).
            event_snapshot=(
                lambda bus=None, _dep=_engine_dep_bus: __import__(
                    "daemon.services.event_registry.metrics", fromlist=["snapshot"]
                ).snapshot(bus=bus, dependency_bus=_dep)
            ),
            dependency_bus=_engine_dep_bus,
            runs_reader=None,  # router default (bounded tail via repository.engine)
        )

        # Exactly ONE posture INFO line. SLO-1 GATED number (registration pass +
        # engine start + watchdog start) must be <=250ms. The UNGATED total
        # (block entry incl. imports/construction/build_observer_specs through
        # watchdog start) is reported as telemetry (D4.9 concern visibility).
        #
        # HONESTY (Phase-2 pilot, 2026-11-23): ``executable_specs`` states
        # how many registered specs have an executor ATTACHED right now.
        # Without it the line says "observer specs (execute_fn withheld)"
        # even in the pilot's OWNED posture, where the engine really does
        # execute the orphan watcher — the ceremony reads this line, so it
        # must not understate the posture. The field is ADDITIVE: the pinned
        # substrings ("...registrations=%d" / "specs (execute_fn withheld);
        # use_engine_flags=%s;") are unchanged.
        _executable_job_ids = sorted(
            getattr(_engine_svc, "_executors", {}) or {}
        )
        _executable_specs = f"{len(_executable_job_ids)}"
        if _executable_job_ids:
            _executable_specs += f" ({', '.join(_executable_job_ids)})"
        _engine_gated_elapsed_ms = (time.perf_counter() - _engine_gated_t0) * 1000.0
        _engine_block_total_elapsed_ms = (
            time.perf_counter() - _engine_block_entry_t0
        ) * 1000.0
        logger.info(
            "engine boot posture: enabled=%s shadow=%s registrations=%d observer "
            "specs (execute_fn withheld); use_engine_flags=%s; "
            "executable_specs=%s; "
            "block_elapsed_ms_gated=%.3f block_elapsed_ms_total=%.3f",
            _engine_cfg.enabled,
            _engine_cfg.shadow_mode,
            len(_observer_specs),
            describe_use_engine_flags(_observer_specs),
            _executable_specs,
            _engine_gated_elapsed_ms,
            _engine_block_total_elapsed_ms,
        )
    except Exception as _engine_boot_exc:  # noqa: BLE001 — never abort boot
        app.state.engine_service = None
        app.state.engine_watchdog = None
        logger.warning(
            "engine boot wiring failed (boot CONTINUES): %s", _engine_boot_exc
        )
        # C1 FAIL-TO-LEGACY: the construct site may have suppressed the
        # legacy loop on the strength of the pilot conjunct. The engine never
        # took ownership (registration + start did not complete), so the
        # legacy path MUST get the sweep back — otherwise the lane is DEAD.
        # The executor is dropped first so a half-started engine cannot
        # double-run the sweep next to the re-armed legacy loop.
        if _engine_svc is not None:
            try:
                # F-2: the IMPORTED constant (never a retyped literal — a
                # retyped key would silently pop nothing) and the drop's
                # RESULT, so the log says what actually happened.
                dropped = _engine_svc._executors.pop(
                    ORPHAN_WATCHER_ENGINE_JOB_ID, None
                )
                if dropped is not None:
                    # R5 — the drop is LOUD: an executor silently discarded
                    # here is the difference between "the engine owns the
                    # sweep" and "nobody owns the sweep".
                    logger.warning(
                        "orphan-watcher pilot FAIL-TO-LEGACY: dropped the engine executor for job_id=%s (engine boot wiring failed: %s) — execution returns to the legacy path",
                        ORPHAN_WATCHER_ENGINE_JOB_ID,
                        _engine_boot_exc,
                    )
                else:
                    logger.warning(
                        "orphan-watcher pilot FAIL-TO-LEGACY: no engine executor was registered for job_id=%s (nothing to drop; engine boot wiring failed: %s) — execution returns to the legacy path",
                        ORPHAN_WATCHER_ENGINE_JOB_ID,
                        _engine_boot_exc,
                    )
            except Exception as _pop_err:  # noqa: BLE001 — best effort
                # 🟢(c) — the last silent except now says something.
                logger.error(
                    "orphan-watcher pilot FAIL-TO-LEGACY: dropping the engine executor for job_id=%s raised (%s); boot CONTINUES",
                    ORPHAN_WATCHER_ENGINE_JOB_ID,
                    _pop_err,
                )
        if _orphan_legacy_suppressed:
            _orphan_legacy_suppressed = False
            app.state.orphan_watcher_sweep = orphan_watcher_sweep
            # R2 — the re-arm itself must NEVER abort the boot: this handler
            # runs in the "never abort boot" path, so a raise here would be
            # strictly worse than the dead lane it prevents.
            try:
                rearm_legacy_loop(
                    orphan_watcher_sweep,
                    reason=f"engine boot wiring failed: {_engine_boot_exc}",
                )
            except Exception as _rearm_err:  # noqa: BLE001 — never abort boot
                logger.error(
                    "orphan-watcher pilot FAIL-TO-LEGACY re-arm raised (%s); "
                    "the legacy sweep loop may still be down — boot CONTINUES",
                    _rearm_err,
                )

    # ─────────────────────────────────────────────────────────────
    # service-tool Phase 1 (1.C.14) — ServiceReconciliationService.
    # D6 boot sweep + periodic PID-liveness / start-time-match
    # reconcile for the ``service_tracking`` table (mark dead or
    # PID-recycled rows EXITED; NO re-spawn — the kernel reaps).
    #
    # A5 BLOCKING: the manager is grabbed via getattr off the
    # MANAGER singleton (``manager._service_tool_manager``) — NOT
    # off app.state (app.state never holds manager attributes; the
    # original pseudocode read a phantom source of truth and would
    # have left reconciliation receiving None and NEVER running).
    # Only the SWEEP SERVICE itself is stored on app.state
    # (``service_reconciliation_service``) for shutdown — the same
    # house pattern as the sweeps above (read manager attrs, store
    # the service).
    #
    # A6 BLOCKING: ``await svc.sweep_once()`` runs BEFORE the
    # lifespan yield — the guaranteed boot pass (precedents:
    # ``recover_stale_job_locks()`` above;
    # ``orphan_watcher_sweep.py`` startup sweep) so restart-survival
    # cannot race the first tick. A boot-sweep failure logs and
    # CONTINUES (never aborts boot).
    #
    # A8: the cadence is read DIRECTLY off the real ServicesConfig
    # field (``service_tool_reconcile_interval_seconds``, ge=1
    # fail-fast — house ``{name}_interval_seconds`` convention); no
    # getattr fallback. The D7 kill-switch
    # (``ENSEMBLE_SERVICE_TOOL_ENABLED=0``) leaves the manager
    # constructed but STOPS the sweep here — OFF = byte-identical
    # pre-feature behavior.
    # ─────────────────────────────────────────────────────────────
    try:
        from daemon.services.service_reconciliation import (
            ServiceReconciliationService,
        )
        reconcile_interval = (
            config.services.service_tool_reconcile_interval_seconds
        )
        service_tool_manager = getattr(
            manager, "_service_tool_manager", None
        )
        if not config.services.service_tool.enabled:
            # D7 kill-switch: OFF = the sweep never starts (the
            # table still works — no auto-reconcile). Byte-identical
            # to pre-Phase-1 behavior.
            logger.info(
                "ServiceReconciliationService DISABLED "
                "(service_tool_enabled=False)"
            )
        elif service_tool_manager is None:
            # A8 None-manager guard: skip start + log DISABLED
            # (template DEBUG no-op precedent —
            # eligible_pending_sweep.py).
            logger.warning(
                "ServiceReconciliationService DISABLED "
                "(no service_tool_manager)"
            )
        else:
            # A9: inject ServiceRepo DIRECTLY (narrowest collaborator),
            # not via the ServiceToolManager facade beyond fetching it.
            service_reconciliation = ServiceReconciliationService(
                repo=service_tool_manager.repo,
                interval_seconds=reconcile_interval,
            )
            if service_reconciliation.interval_seconds < 1:
                logger.error(
                    "ServiceReconciliationService DISABLED (interval < 1)"
                )
            else:
                await service_reconciliation.start()
                # A6: awaited guaranteed boot pass — prevents
                # restart-survival from racing the first tick. If the
                # first sweep fails, log loudly and continue (do not
                # abort boot).
                # Accepted residual: pre-boot-sweep tolerated (Note 11) — A6 guaranteed boot pass; failure logs + continues, never aborts boot.
                try:
                    boot_counters = await service_reconciliation.sweep_once()
                    logger.info(
                        "[ServiceTool] reconcile_boot_sweep alive=%s "
                        "reaped=%s errors=%s",
                        boot_counters["alive"],
                        boot_counters["reaped"],
                        boot_counters["errors"],
                    )
                except Exception:
                    logger.exception(
                        "ServiceReconciliationService boot sweep failed; "
                        "continuing"
                    )
                app.state.service_reconciliation_service = (
                    service_reconciliation
                )
                logger.info(
                    "ServiceReconciliationService started: interval=%ss",
                    service_reconciliation.interval_seconds,
                )
    except Exception:
        logger.exception(
            "Failed to start ServiceReconciliationService; continuing "
            "without reconciliation"
        )

    # --- VS Code Server Manager (Phase 3: editor integration) ---
    # Construct AFTER manager.initialize() but BEFORE router DI so
    # the settings router can read it via app.state. Do NOT auto-start
    # code-server — lazy start happens via PUT /api/settings/editor.
    # Crash recovery: adopt a running code-server from a stale PID
    # file if the daemon crashed and restarted.
    from daemon.services.vscode_server_manager import VSCodeServerManager
    from daemon.routers.vscode_proxy import create_vscode_proxy_app

    vscode_manager = None
    try:
        vscode_manager = VSCodeServerManager(
            config=config.vscode,
            data_dir=str(data_dir),
            workdir=None,
        )
        await vscode_manager.attach_existing()
    except Exception as e:
        logger.warning(f"VS Code manager initialization failed: {e}")
        vscode_manager = None

    if vscode_manager is not None:
        app.state.vscode_manager = vscode_manager

        # W3: Phase 3 owns the mount — mount the proxy sub-app here.
        # C1: pass project_repo so the proxy can validate ?folder= queries
        # against known project workdirs (prevents arbitrary FS access).
        vscode_app = create_vscode_proxy_app(
            vscode_manager,
            project_repo=manager._project_repository,
            # M-1 (2026-10-11 security review / leader ruling): the
            # UNPROTECTED /vscode path is loopback-PEER-gated at the
            # proxy itself — scope["client"] must be loopback or the
            # request is refused 403. The daemon binds 0.0.0.0, so the
            # previously-claimed "loopback posture" was FALSE in code;
            # this flag makes it TRUE in both auth states. When the
            # operator opts into ENSEMBLE_AUTH_VSCODE_PROTECTED=true
            # the HTTP gate OPENS (remote peers allowed) because the
            # OAuth2 middleware then owns /vscode (bearer lane).
            # R2 (2026-10-11 merge gate): the flag opens HTTP ONLY —
            # the proxy keeps its WEBSOCKET peer gate in BOTH flag
            # states (AuthMiddleware passes WS scopes untouched, so
            # without the always-on WS gate the opt-in "protected"
            # state would accept unauthenticated remote /vscode WS
            # upgrades; [REQ] §5.5 matrix: WS loopback unchanged v1).
            loopback_only=not config.auth.vscode_protected,
        )
        app.mount("/vscode", vscode_app)

        # app.mount() appends to the end of app.routes, but the
        # catch-all /{path:path} (registered in create_app()) would
        # shadow the mount — every GET /vscode/* would be consumed
        # by the SPA fallback before reaching the proxy. Move the
        # mount to just before the catch-all so routing works.
        _routes = app.router.routes
        _vscode_idx = next(
            (
                i
                for i, r in enumerate(_routes)
                if getattr(r, "path", None) == "/vscode"
            ),
            None,
        )
        _catchall_idx = next(
            (
                i
                for i, r in enumerate(_routes)
                if getattr(r, "path", None) == "/{path:path}"
            ),
            None,
        )
        if (
            _vscode_idx is not None
            and _catchall_idx is not None
            and _vscode_idx > _catchall_idx
        ):
            _mount = _routes.pop(_vscode_idx)
            _routes.insert(_catchall_idx, _mount)

        # OAuth2 Phase 3 (§5.5 / OQ-9): the /vscode Mount is a
        # lifespan-registered surface, so it is tagged here (not in
        # create_app) for the middleware's route-metadata derivation.
        # v1 default (flag false): PUBLIC + LOOPBACK-GATED — the
        # loopback restriction is the client-PEER gate the proxy itself
        # enforces (M-1, 2026-10-11 security review: the prior comment
        # claimed a pre-existing proxy loopback posture that did not
        # exist in code; the gate now makes the claim TRUE). Operator
        # opt-in ENSEMBLE_AUTH_VSCODE_PROTECTED=true leaves it UNTAGGED
        # ⇒ oauth2-protected (bearer lane) and the proxy gate opens.
        if config.auth.enabled and not config.auth.vscode_protected:
            from daemon.auth.route_meta import tag_public

            for _r in app.routes:
                if getattr(_r, "path", None) == "/vscode":
                    tag_public(_r)
                    break

        logger.info("VS Code proxy mounted at /vscode")

        # Auto-start code-server if the user's stored editor preference is
        # "vscode". Non-fatal: a failure here MUST NOT prevent the daemon
        # from booting. The helper swallows any exception and logs it.
        await _auto_start_vscode_if_preferred(manager, vscode_manager)

    # Store dead letter service for router injection
    from daemon.routers.dlq import set_dead_letter_service
    set_dead_letter_service(dead_letter_service)
    
    # Also set for jobs_crud.py which has its own dependency instance
    from daemon.routers.jobs_crud import get_dead_letter_svc
    get_dead_letter_svc.set_service(dead_letter_service)
    
    # Store DLQ repository for router injection
    from daemon.repositories.job_queue.dead_letter_repository import set_dead_letter_repository
    set_dead_letter_repository(dlq_repository)
    
    # Set JobQueueService for jobs router injection
    from daemon.routers.jobs import set_job_queue_service
    set_job_queue_service(job_queue_service)
    
    # Set project repository for projects router injection
    from daemon.routers.projects import set_project_repository
    set_project_repository(manager._project_repository)

    # Set project repository for settings router injection (Phase 1: user language preference)
    from daemon.routers.settings import set_project_repository as set_settings_project_repo
    set_settings_project_repo(manager._project_repository)

    # ── db-backed-settings P1 t6 ────────────────────────────────
    # Wire the RUNTIME settings service + resolution snapshot onto the
    # settings router's module DI. The service rides the manager's
    # SINGLE shared engine (Ruling 2 — no second pool; the throwaway
    # bootstrap engine existed only inside apply_db_settings_overrides
    # above and was already disposed). The snapshot (captured by the
    # lifespan's apply_db_settings_overrides boot-apply — the
    # load_config() → InstanceManager window) is the resolver's
    # yaml-tier SSOT for the /settings/daemon endpoints.
    from daemon.routers.settings import (
        set_settings_resolution_snapshot,
        set_settings_service,
    )
    from daemon.services.settings_service import SettingsService

    _boot_settings_service = SettingsService(engine=manager.engine)
    set_settings_service(_boot_settings_service)
    # Empress_Lovely_Care — bind the runtime settings service (the SAME
    # instance the router writes through) so the flag's L5 cache is
    # invalidated by the DB-override write path. ``empress_lovely_care`` was
    # imported by the boot re-verify above (same function scope).
    empress_lovely_care.bind_settings_service(_boot_settings_service)
    set_settings_resolution_snapshot(settings_snapshot)
    # agent-restart §5.2 (access seam): the SAME service instance is wired
    # onto the manager (via the setter seam — hygiene fold) so the
    # restart arm path can read the pending managed-setting override set
    # (``requires_restart ∧ divergent``) inside its lock-holding try —
    # no second engine, no second service.
    manager.set_settings_service(_boot_settings_service)

    # Also set project repository for queues router (has its own dependency injection)
    from daemon.routers.queues import set_project_repository as set_queues_project_repository
    set_queues_project_repository(manager._project_repository)

    # Set project repository for workspace router injection (Phase 1: workspace viewer)
    from daemon.routers.workspace import set_project_repository as set_workspace_project_repo
    set_workspace_project_repo(manager._project_repository)

    # Set JobQueueMgmtService for projects and queues routers injection
    from daemon.routers.projects import set_job_queue_mgmt_service as set_proj_mgmt_service
    set_proj_mgmt_service(job_queue_mgmt_service)
    from daemon.routers.queues import set_job_queue_mgmt_service as set_queue_mgmt_service
    set_queue_mgmt_service(job_queue_mgmt_service)

    # Set WorkResolverService for work router injection.
    # Phase 4 (2026-06-27) of feature/virtual-job-management-surface:
    # GET /api/work relies on the same WorkResolverService that the
    # watcher repo + worker pool + task processor + stale-task
    # recovery already consume (constructed earlier in this lifespan
    # block). The router follows the queues.py DI pattern (module-
    # level global + setter + Depends factory).
    from daemon.routers.work import set_work_resolver
    set_work_resolver(work_resolver)

    # Wire missions router (M4-i pull-forward, 2026-09-02): GET
    # /api/missions + /api/missions/{id} serve the mission read-model
    # projection through MissionResolver — the same READ-only
    # InstanceRepository / JobRepository the WorkResolverService
    # consumes (leaf service, zero admission-state writers; census
    # stays at 23). Always-on since WS3 (the
    # M1 mission-projection kill-switch was removed);
    # docs §8.4 holds the endpoint contract.
    #
    # M2 (mission-class, 2026-09-02, ``feature/mission-class``):
    # the same resolver instance is also stored on the manager so
    # ``create_mission_tools_if_available`` in
    # ``daemon/tools/instance.py`` can inject it into the three
    # agent tools (``get_mission`` / ``await_mission`` /
    # ``list_missions``). The resolver is shared by the HTTP router
    # AND the agent-tool factory — both consume the same
    # ``InstanceRepository`` / ``JobRepository`` view, so the two
    # surfaces stay in lock-step on the read-model shape.
    from daemon.services.mission_resolver import MissionResolver
    from daemon.routers.missions import set_missions_resolver
    mission_resolver = MissionResolver(
        instance_repo=manager._instance_repository,
        job_repo=job_repository,
    )
    manager._mission_resolver = mission_resolver  # for create_mission_tools_if_available
    set_missions_resolver(mission_resolver)

    # Wire defer-blocked transparency surface (2026-09-04, Change 2
    # backend): GET /api/queues/defer-blocked enumerates the defer
    # gate's busy-set witnesses through DeferBlockResolver — the
    # witness SELECT is DERIVED from the same `_idle_predicate_sql`
    # body constants the gate path composes, so display truth ==
    # gate truth by construction. READ-only (two SELECTs, zero DML;
    # census stays at 23). Contract + severity shapes: docs §8.5.
    from daemon.services.defer_block_resolver import DeferBlockResolver
    from daemon.routers.queues import set_defer_block_resolver
    set_defer_block_resolver(DeferBlockResolver(job_repo=job_repository))

    _wire_skills_router_services(manager)

    # ── ARM the system disk watchdog (system-disk-metric-alert
    # core-service lane, 2026-12-13) ─────────────────────────────────────
    # ``ENSEMBLE_DISK_WATCHDOG_ENABLED`` (default ON — the service is
    # critical; disabling requires an operator restart). Fail-soft: an
    # arming failure logs and boot CONTINUES (the daemon must boot
    # without its watchdog; the gap is observable via the up gauge
    # staying 0). NOT an agent-cancellable schedule row; NOT a live
    # managed off-switch — no enable/disable managed key exists, so a
    # settings_set can never kill it. The in-process sampler →
    # evaluator → fences → actuation → alerts pipeline starts HERE;
    # the hourly backstop schedule is ensured (idempotent,
    # system-owned) as part of the arm.
    if getattr(app.state, "disk_watchdog_service", None) is None:
        try:
            # NOTE (fix-round 1): import from the ``.service`` SUBMODULE,
            # never the package root. The package root binds
            # ``DiskWatchdogService`` only under ``TYPE_CHECKING`` (its
            # import-safety contract forbids runtime re-exports —
            # ``.service`` pulls in ``liveness`` → ``checkpoint_metrics``,
            # which registers metrics at import), so a package-root
            # import raises ImportError HERE — swallowed by this
            # fail-soft except — and the watchdog silently never arms.
            from daemon.services.disk_watchdog.config import (
                resolve_watchdog_config,
            )
            from daemon.services.disk_watchdog.service import (
                DiskWatchdogService,
                arm_enabled,
                set_disk_watchdog,
            )

            if arm_enabled():
                _dw_config = resolve_watchdog_config(manager.engine)
                _dw_service = DiskWatchdogService(
                    manager=manager,
                    engine=manager.engine,
                    config=_dw_config,
                    loop=asyncio.get_running_loop(),
                )
                await _dw_service.arm()
                set_disk_watchdog(_dw_service)
                app.state.disk_watchdog_service = _dw_service
                logger.info(
                    "[disk-watchdog] ARMED (mount=%s, interval=%ss, "
                    "config_valid=%s, sustain=%ss)",
                    _dw_config.mount,
                    _dw_config.sample_interval_s,
                    _dw_config.valid,
                    _dw_config.sustain_s,
                )
            else:
                logger.info(
                    "[disk-watchdog] DISABLED (%s=0) — not armed",
                    "ENSEMBLE_DISK_WATCHDOG_ENABLED",
                )
        except Exception as _dw_exc:  # noqa: BLE001 — fail-soft, boot continues
            logger.error(
                "disk-watchdog arming failed (boot continues): %s",
                _dw_exc,
            )
            await _report_disk_watchdog_arming_failure(_dw_exc, manager)

    # Start StreamableHTTP session manager within lifespan
    session_mgr = get_kb_mcp_session_manager()

    async with session_mgr.run():
        yield
    
    # rogue-containment (fix-round 2 / B3): the claim is deliberately NOT
    # released here. Lifespan shutdown runs while this process is still
    # ALIVE (uvicorn owns the listener until its own teardown; the shutdown
    # sequence below still drains services), so dropping the claim at this
    # point re-opens the exact window the claim exists to close — a
    # concurrent boot would see "no owner" and take the port. Stale claims
    # self-heal on the next boot via pid + starttime liveness; a claim owned
    # by a live process is never taken over. The pid-gated release helper in
    # daemon/services/port_ownership.py remains available for tests/manual
    # operator cleanup only.

    # ── THE DRAIN GATE (2026-12-27) — ARM IT FIRST ──
    # The daemon is going away, but turns may STILL be running tools.  A
    # mutating subprocess spawned NOW as a DIRECT CHILD of the daemon
    # would be SIGKILLed MID-VERB by the launcher's cgroup kill (the
    # 2026-12-27 v0.33.0 promote incident: ``git worktree remove`` died
    # 0.985 s after its spawn — 2,919 tracked files deleted, no git verb
    # in any log).
    #
    # The ram-guard teardown BELOW (the ``set_ram_guard(None)`` a few
    # hundred lines down) is what OPENS the un-contained fallback, so
    # the latch is armed BEFORE it — the arming is the FIRST action of
    # the shutdown sequence, and it is idempotent.
    try:
        from daemon.services.ram_guard import set_spawn_draining

        set_spawn_draining(True)
    except Exception:  # noqa: BLE001 — shutdown keeps going
        logger.exception(
            "[RamGuard] drain latch arm failed — an un-contained spawn "
            "during the drain is NOT gated"
        )

    # Shutdown sequence
    # Stop the disk watchdog FIRST (own thread, bounded join; the
    # sampler may hold a short DB connection per tick — stop it before
    # the dependency bus / job processor drain).
    _dw_service = getattr(app.state, "disk_watchdog_service", None)
    if _dw_service is not None:
        try:
            await _dw_service.disarm()
        except Exception as e:
            logger.warning(f"[disk-watchdog] shutdown error: {e}")
        try:
            from daemon.services.disk_watchdog import set_disk_watchdog

            set_disk_watchdog(None)
        except Exception:  # noqa: BLE001 — shutdown hygiene only
            pass
        app.state.disk_watchdog_service = None

    # Stop RetryScheduler first
    if retry_scheduler is not None:
        await retry_scheduler.stop()
    
    # Stop JobFeedbackObserver before processor
    if hasattr(app.state, '_job_feedback_observer'):
        await app.state._job_feedback_observer.stop()

    # Batch C — C2 (2026-09-11) orphan-watcher sweep — stop it HERE,
    # BEFORE ``shutdown_dependency_bus`` (D-10, review hardening
    # 2026-11-21). Same lifecycle as the eligible-pending sweep (the
    # ``stop()`` method cancels + awaits the asyncio task). The hoist
    # is REQUIRED by the late-bind fix: the lane re-reads the bus
    # singleton on EVERY tick, so leaving the stop in its old slot
    # (after ``shutdown_dependency_bus`` cleared the singleton) left a
    # window in which a tick could only resolve ``None`` and no-op.
    # ``stop()`` depends on nothing but its own task, so ordering it
    # first is dependency-free.
    orphan_sweep = getattr(
        app.state, "orphan_watcher_sweep", None
    )
    if orphan_sweep is not None:
        try:
            await orphan_sweep.stop()
        except Exception as e:
            logger.warning(
                f"OrphanWatcherSweepService shutdown error: {e}"
            )
        app.state.orphan_watcher_sweep = None

    # Stop the DependencyBus. The bus is flag-agnostic (always wired),
    # so this stops it whenever it was started. Safe to call when the
    # bus was never started (the helper is a no-op in that case).
    await shutdown_dependency_bus(app)

    # Stop JobProcessor
    if hasattr(app.state, 'job_processor') and app.state.job_processor:
        await app.state.job_processor.stop()
    
    # Shutdown LiveEventHub
    if hasattr(app.state, 'live_hub'):
        await app.state.live_hub.shutdown()
    
    # Shutdown NotificationBroadcaster
    if notification_broadcaster is not None:
        await notification_broadcaster.shutdown()

    # Stop the satellite ensure (SATELLITES D10) — the same shape as the
    # readiness refresher below. A cancellation between kill and start is
    # audited by the ensure itself (a terminal `ensure:interrupted` row), so
    # no run ends on a bare `kill-pending`; the bounded cancel-await keeps
    # shutdown snappy (the ensure's own I/O is bounded).
    if hasattr(app.state, "satellite_ensure_task"):
        satellite_task = app.state.satellite_ensure_task
        if satellite_task is not None and not satellite_task.done():
            satellite_task.cancel()
            # S8: bound the post-cancel await — a wedged ensure must not hang
            # shutdown (the ensure's own terminal-row commit is bounded too).
            try:
                await asyncio.wait_for(satellite_task, timeout=10.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            except Exception as e:
                logger.warning(f"[Satellites] ensure shutdown error: {e}")
        app.state.satellite_ensure_task = None

    # Stop the satellites re-ensure monitor (DD9/G8) — the same shape as the
    # ensure task above. The monitor holds no write-ahead (it is a bounded
    # retry loop, not a destructive act), so a cancellation mid-attempt needs
    # no terminal row; the bounded cancel-await keeps shutdown snappy.
    if hasattr(app.state, "satellite_reensure_monitor_task"):
        monitor_task = app.state.satellite_reensure_monitor_task
        if monitor_task is not None and not monitor_task.done():
            monitor_task.cancel()
            try:
                await asyncio.wait_for(monitor_task, timeout=10.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            except Exception as e:
                logger.warning(f"[Satellites] re-ensure monitor shutdown error: {e}")
        app.state.satellite_reensure_monitor_task = None

    # Stop the readiness composite refresher (Auto-Restart Phase 1).
    # Cheap to stop and first in line: once shutdown begins the
    # composite is stale by definition, so no point refreshing it
    # while heavier services below drain. Cancel + await with the
    # same pattern the drift reconciler uses below.
    if hasattr(app.state, "readiness_refresher_task"):
        readiness_task = app.state.readiness_refresher_task
        if readiness_task is not None and not readiness_task.done():
            readiness_task.cancel()
            try:
                await readiness_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"Readiness refresher shutdown error: {e}")
        app.state.readiness_refresher_task = None

    # Stop the memoir embedding worker (Memoir Store v1 Phase 3, D3.1/
    # D3.13): cancel + await — the same shape as the readiness refresher
    # above. The worker's loop re-raises CancelledError, so the await
    # returns promptly; a mid-batch embed thread is bounded by the client
    # timeout and abandoned cleanly (the executor is daemon-lifetime).
    if hasattr(app.state, "memoir_embedding_worker_task"):
        memoir_task = app.state.memoir_embedding_worker_task
        if memoir_task is not None and not memoir_task.done():
            memoir_task.cancel()
            try:
                await memoir_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"[MemoirEmbed] worker shutdown error: {e}")
        app.state.memoir_embedding_worker_task = None

    # Stop the Memoir Store v2 reflection worker ("the dream", phase 2
    # T2.3): cancel + await — the same shape as the embedding worker
    # above. The worker's loop re-raises CancelledError, so the await
    # returns promptly; an in-flight pass is bounded by the per-call
    # timeout and abandoned cleanly (the executor is daemon-lifetime).
    if hasattr(app.state, "memoir_reflection_worker_task"):
        reflection_task = app.state.memoir_reflection_worker_task
        if reflection_task is not None and not reflection_task.done():
            reflection_task.cancel()
            try:
                await reflection_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"[MemoirReflect] worker shutdown error: {e}")
        app.state.memoir_reflection_worker_task = None

    # Stop the Memoir Store v2 poignancy worker (phase 4, T4.3): cancel +
    # await — the same shape as the workers above. The worker's loop
    # re-raises CancelledError, so the await returns promptly; an
    # in-flight scoring call is bounded by the per-call timeout and
    # abandoned cleanly (the executor is daemon-lifetime).
    if hasattr(app.state, "memoir_poignancy_worker_task"):
        poignancy_task = app.state.memoir_poignancy_worker_task
        if poignancy_task is not None and not poignancy_task.done():
            poignancy_task.cancel()
            try:
                await poignancy_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"[MemoirPoignancy] worker shutdown error: {e}")
        app.state.memoir_poignancy_worker_task = None


    # Stop the A3 promote-txn hold's release driver (soak-gate-mcp-warmup).
    # The driver is lazily created on the FIRST deferral and ticks only
    # while deferrals are outstanding; cancelling it here means a
    # shutdown mid-hold does not leak a task. The deferred candidates
    # stay parked — the next boot's pass owns them.
    try:
        from daemon.services import promote_txn_hold as _promote_hold

        await _promote_hold.shutdown()
    except Exception as e:  # noqa: BLE001 — shutdown must never fail
        logger.warning(f"Promote-txn hold shutdown error: {e}")

    # Flush the C4 MCP state-transition journal buffer (soak-gate-mcp-warmup).
    # The daemon-side MCP journal writes are SUPPRESSED while a promote
    # txn is live (they would drop ``in_flight`` mid-promote); the
    # buffered entries are flushed here — at graceful shutdown — so a
    # buffered transition is never silently dropped.
    try:
        from daemon.mcp import init_guard as _init_guard

        flushed = _init_guard.flush_buffered_transitions()
        if flushed:
            logger.info(
                "Flushed %d buffered MCP state-transition journal entr%s",
                flushed,
                "y" if flushed == 1 else "ies",
            )
    except Exception as e:  # noqa: BLE001 — shutdown must never fail
        logger.warning(f"MCP transition journal flush error: {e}")

    # Stop the OAuth2 auth background machinery (Phase 2, T2.4 — the
    # cancel-AND-await tail of the readiness-refresher pattern; safe
    # no-op when auth is OFF — nothing was ever constructed).
    await stop_auth_background(app.state)

    # Stop the periodic drift reconciler (Phase 3 F5/F10). The
    # task is fire-and-forget under the lifespan; cancel and await
    # so the event loop drains cleanly. Mirrors the cancel/await
    # pattern used by ``MaintenanceService.stop``.
    if hasattr(app.state, "drift_reconciler_task"):
        drift_task = app.state.drift_reconciler_task
        if drift_task is not None and not drift_task.done():
            drift_task.cancel()
            try:
                await drift_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"Drift reconciler shutdown error: {e}")
        app.state.drift_reconciler_task = None

    # Stop the WAITING_CHILDREN hang watchdog (issue #8). Same
    # cancel/await pattern as the drift reconciler above. The task
    # is None when the watchdog was disabled at startup; ``getattr``
    # with a default keeps the shutdown branch safe even if the
    # task was never created (e.g. a partial startup failure before
    # the watchdog block ran).
    watchdog_task = getattr(
        app.state, "waiting_children_watchdog_task", None
    )
    if watchdog_task is not None and not watchdog_task.done():
        watchdog_task.cancel()
        try:
            await watchdog_task
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(
                f"Waiting-children watchdog shutdown error: {e}"
            )
    app.state.waiting_children_watchdog_task = None

    # Stop the long-tool-nudge scanner (mirrors the watchdog branch
    # above; the ``getattr`` guard survives partial-startup failures
    # where the task was never created).
    long_tool_nudge_task = getattr(
        app.state, "long_tool_nudge_task", None
    )
    if long_tool_nudge_task is not None and not long_tool_nudge_task.done():
        long_tool_nudge_task.cancel()
        try:
            await long_tool_nudge_task
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(
                f"Long-tool-nudge scanner shutdown error: {e}"
            )
    app.state.long_tool_nudge_task = None

    # LLM stream-liveness watchdog shutdown (llm-stream-stall-hardening).
    # Set the stop event (the loop's ``wait(interval)`` returns within
    # one tick) then join with a small timeout; a daemon thread that
    # fails to stop in time still dies with the process.
    _stream_watchdog_stop = getattr(
        app.state, "llm_stream_watchdog_stop", None
    )
    _stream_watchdog_thread = getattr(
        app.state, "llm_stream_watchdog_thread", None
    )
    if _stream_watchdog_stop is not None:
        try:
            _stream_watchdog_stop.set()
        except Exception as e:  # noqa: BLE001 — shutdown keeps going
            logger.warning(f"[StreamWatchdog] stop-event set failed: {e}")
    if _stream_watchdog_thread is not None:
        try:
            if _stream_watchdog_thread.is_alive():
                _stream_watchdog_thread.join(timeout=5.0)
            if _stream_watchdog_thread.is_alive():
                logger.warning(
                    "[StreamWatchdog] thread did not stop within 5s "
                    "(daemon thread — will die with the process)"
                )
        except Exception as e:  # noqa: BLE001 — shutdown keeps going
            logger.warning(f"[StreamWatchdog] shutdown error: {e}")
    app.state.llm_stream_watchdog_thread = None
    app.state.llm_stream_watchdog_stop = None

    # Resource monitor shutdown (resource-cost-control Phase 1).
    # D10: set the stop Event then join with a timeout on a DETACHED
    # thread — NEVER block the event loop (precedent
    # ``daemon/services/file_change_monitor.py:180-196``). The
    # sampler + flusher are daemon threads; a thread that fails to
    # stop in time still dies with the process.
    _resource_monitor = getattr(app.state, "resource_monitor", None)
    if _resource_monitor is not None:
        try:
            _resource_monitor.stop()
        except Exception as resource_monitor_stop_exc:  # noqa: BLE001
            logger.warning(
                "[ResourceMonitor] stop-event set failed: %s",
                resource_monitor_stop_exc,
            )
        # Detach the join — never blocks the loop.
        try:
            threading.Thread(
                target=_resource_monitor.join,
                kwargs={"timeout": 5.0},
                name="resource-monitor-shutdown",
                daemon=True,
            ).start()
        except Exception as resource_monitor_join_exc:  # noqa: BLE001
            logger.warning(
                "[ResourceMonitor] detached join failed: %s",
                resource_monitor_join_exc,
            )
    app.state.resource_monitor = None

    # RAM auto-termination guard shutdown (feature/ram-auto-termination
    # P5). ``stop()`` sets the stop Event on both threads; the join is
    # bounded and runs on a DETACHED thread — NEVER blocks the loop
    # (the resource-monitor house shape directly above). A guard that
    # fails to stop in time is a daemon thread and dies with the
    # process. The facade is cleared so a still-registered spawn can
    # never consult a stopping guard.
    _ram_guard = getattr(app.state, "ram_guard", None)
    if _ram_guard is not None:
        try:
            _ram_guard.stop()
        except Exception as ram_guard_stop_exc:  # noqa: BLE001
            logger.warning(
                "[RamGuard] stop-event set failed: %s",
                ram_guard_stop_exc,
            )
        try:
            threading.Thread(
                target=_ram_guard.join,
                kwargs={"timeout": 5.0},
                name="ram-guard-shutdown",
                daemon=True,
            ).start()
        except Exception as ram_guard_join_exc:  # noqa: BLE001
            logger.warning(
                "[RamGuard] detached join failed: %s",
                ram_guard_join_exc,
            )
        try:
            from daemon.services.ram_guard import set_ram_guard
            set_ram_guard(None)
        except Exception:  # noqa: BLE001 — shutdown keeps going
            pass
    app.state.ram_guard = None

    # ── wedge-capture watchdog stop (T17 / A9 / W3) ───────────────────
    # The same HOUSE detached-join form as the resource monitor above.
    # OWNERSHIP (W3): ``stop()`` sets the Event and drops the pending
    # manual capture requests and does NOT join — ALL joining is owned
    # HERE, on the DETACHED thread with a 5.0 s timeout, so no event
    # loop is ever blocked on the join. ``stop()`` is idempotent and
    # never raises; a pending manual capture request is DROPPED (never
    # captured after the stop event).
    _wedge_watchdog = getattr(app.state, "wedge_capture_watchdog", None)
    if _wedge_watchdog is not None:
        try:
            _wedge_watchdog.stop()
        except Exception as wedge_stop_exc:  # noqa: BLE001
            logger.warning(
                "Wedge-capture watchdog stop-event set failed: %s",
                wedge_stop_exc,
            )
        try:
            threading.Thread(
                target=_wedge_watchdog.join,
                kwargs={"timeout": 5.0},
                name="wedge-capture-shutdown",
                daemon=True,
            ).start()
        except Exception as wedge_join_exc:  # noqa: BLE001
            logger.warning(
                "Wedge-capture watchdog detached join failed: %s",
                wedge_join_exc,
            )
    app.state.wedge_capture_watchdog = None

    # ── Metrics trend sampler stop (central-metrics-v1 P3) ─────────────
    # Drain order: the sampler stops FIRST — it is the LAST thing that
    # STARTS (AM-13), so it is the FIRST thing that stops.  Its own
    # ``stop()`` is NOT detached: it joins the sampler thread on the
    # CALLING thread with a BOUND of ``max(5.0, interval_s)`` seconds,
    # so the event loop is blocked on that bounded join (never an
    # unbounded one).  The bound is what keeps a stuck adapter from
    # wedging the shutdown — the join is given up after the bound and
    # the drain continues.  (The LISTENER stop block below is the
    # detached shape: it is not the precedent for the sampler.)
    _metrics_sampler = getattr(app.state, "metrics_sampler", None)
    if _metrics_sampler is not None:
        try:
            _metrics_sampler.stop()
        except Exception as metrics_sampler_stop_exc:  # noqa: BLE001
            logger.warning(
                "[Metrics] trend sampler stop failed: %s",
                metrics_sampler_stop_exc,
            )
    app.state.metrics_sampler = None
    app.state.metrics_query = None
    # Symmetric teardown: the tool door's handle is cleared with the
    # door's handle, so the tool can never read a live-but-shutting-down
    # provider after the door's handle is gone.
    manager.metrics_query_provider = None

    # Metric-threshold alerts: unbind the loop before the bridge sees a
    # closing loop.
    try:
        from daemon.services.metrics_query.alerting.bridge import get_bridge

        get_bridge().bind_loop(None)
    except Exception as metric_alerts_stop_exc:  # noqa: BLE001
        logger.warning(
            "[MetricAlerts] unbind failed: %s", metric_alerts_stop_exc
        )

    # ── Metrics exposition listener stop (metrics-collection P0 T1) ─────
    # Drain order: AFTER the resource-monitor stop and the wedge-capture
    # stop. The listener's own ``stop()`` is DETACHED (stop event →
    # ``shutdown()`` → join → close on a daemon thread) — the event loop
    # is NEVER blocked on a join (the house precedent: the
    # resource-monitor stop block above).
    _metrics_listener = getattr(app.state, "metrics_listener", None)
    if _metrics_listener is not None:
        try:
            _metrics_listener.stop()
        except Exception as metrics_listener_stop_exc:  # noqa: BLE001
            logger.warning(
                "[Metrics] listener stop failed: %s",
                metrics_listener_stop_exc,
            )
    app.state.metrics_listener = None

    # ── PostgreSQL census stop (metrics-collection P0 T7/T10) ──────────
    # Drain order: with/after the listener stop, after the resource
    # monitor + wedge-capture stops. The sampler's own ``stop()`` is
    # DETACHED — the event loop is never blocked on a join.
    _metrics_census = getattr(app.state, "metrics_census", None)
    if _metrics_census is not None:
        try:
            _metrics_census.stop()
        except Exception as metrics_census_stop_exc:  # noqa: BLE001
            logger.warning(
                "[Metrics] census stop failed: %s",
                metrics_census_stop_exc,
            )
    app.state.metrics_census = None

    # Batch A — A3 (2026-09-11): stop the eligible-PENDING sweep.
    # The service exposes ``stop()`` which cancels + awaits the
    # asyncio task; the watchdog-style cancel/await is folded
    # inside the service so the shutdown branch stays compact.
    eligible_sweep = getattr(
        app.state, "eligible_pending_sweep", None
    )
    if eligible_sweep is not None:
        try:
            await eligible_sweep.stop()
        except Exception as e:
            logger.warning(
                f"EligiblePendingSweepService shutdown error: {e}"
            )
        app.state.eligible_pending_sweep = None

    # bash-spawn registry retention sweep (census A2 fix, 2026-11-21)
    # — stop the periodic lane BEFORE the durable shutdown sweep, so
    # the two reaper surfaces never race each other on the way down.
    bash_spawn_retention = getattr(
        app.state, "bash_spawn_retention", None
    )
    if bash_spawn_retention is not None:
        try:
            await bash_spawn_retention.stop()
        except Exception as e:
            logger.warning(
                f"BashSpawnRetentionSweepService shutdown error: {e}"
            )
        app.state.bash_spawn_retention = None

    # --- TmpImageCleanupService shutdown (clipboard-image-chat phase 3) ---
    # Stop the retention sweep BEFORE the JobLockSweepService
    # shutdown — the cleanup stops touching the filesystem first,
    # then the DB-side sweeps wind down. getattr-guarded so a
    # partial startup failure (service never stored) is a silent
    # no-op; WARNING on stop failure (mirrors the
    # JobLockSweepService shutdown shape).
    tmp_image_cleanup = getattr(app.state, "tmp_image_cleanup", None)
    if tmp_image_cleanup is not None:
        try:
            await tmp_image_cleanup.stop()
        except Exception as e:
            logger.warning(
                f"TmpImageCleanupService shutdown error: {e}"
            )
        app.state.tmp_image_cleanup = None

    # --- SourcesGcService shutdown (source-gc, board wi-ed230eb4) ---
    # Stop the GC sweep BEFORE the manager shuts down so no tick is
    # mid-transaction when the DB connection closes. getattr-guarded
    # so a partial startup failure (service never stored) is a
    # silent no-op; WARNING on stop failure (mirrors the
    # tmp_image_cleanup shutdown shape).
    sources_gc = getattr(app.state, "sources_gc", None)
    if sources_gc is not None:
        try:
            await sources_gc.stop()
        except Exception as e:
            logger.warning(f"SourcesGcService shutdown error: {e}")
        app.state.sources_gc = None

    # --- Central engine shutdown (Engine Arc P4 / T4.5) ---
    # Stop the engine BEFORE the sweep cluster (no engine tick can touch a
    # service the sweeps are stopping). Stop the watchdog first so it cannot
    # fire on a stopping engine, then stop the tick task, then clear BOTH
    # app.state handles. Both stops are idempotent (P2 T2.5).
    _engine_watchdog = getattr(app.state, "engine_watchdog", None)
    if _engine_watchdog is not None:
        try:
            _engine_watchdog.stop()
        except Exception as e:  # noqa: BLE001
            logger.warning("EngineWatchdog shutdown error: %s", e)
        app.state.engine_watchdog = None
    _engine_service = getattr(app.state, "engine_service", None)
    if _engine_service is not None:
        try:
            await _engine_service.stop()
        except Exception as e:  # noqa: BLE001
            logger.warning("EngineService shutdown error: %s", e)
        app.state.engine_service = None

    # --- PlaneSyncWatchdogService shutdown (Phase 3) ---
    # Stop the periodic re-drive sweep BEFORE the manager shuts down
    # so any in-flight Plane HTTP call completes before the DB
    # connection closes. Mirrors the tmp_image_cleanup / job_lock_sweep
    # shutdown shape (graceful stop with WARNING on failure).
    plane_sync_watchdog = getattr(app.state, "plane_sync_watchdog", None)
    if plane_sync_watchdog is not None:
        try:
            await plane_sync_watchdog.stop()
        except Exception as e:
            logger.warning(
                f"PlaneSyncWatchdogService shutdown error: {e}"
            )
        app.state.plane_sync_watchdog = None

    # --- ScheduledFireSupervisor shutdown (Addendum A.4) ---
    _sched_fire_supervisor = getattr(
        app.state, "scheduled_fire_supervisor", None
    )
    if _sched_fire_supervisor is not None:
        try:
            await _sched_fire_supervisor.stop()
        except Exception as e:
            logger.warning(f"ScheduledFireSupervisor shutdown error: {e}")
        app.state.scheduled_fire_supervisor = None

    # --- WatchReconcileSweepService shutdown (U1-SLICE) ---
    # Stop the held-watcher reconcile + zombie-GC sweep BEFORE
    # the JobLockSweepService shutdown — same shutdown contract
    # (graceful stop with WARNING on failure, getattr-guarded so
    # a partial startup failure is a silent no-op). Mirrors the
    # tmp_image_cleanup / job_lock_sweep / upgrade_journal_sweep
    # shutdown shapes. The U1-SLICE fix keeps the deliverability
    # guarantee intact (held rows from events that fire AFTER
    # stop() are caught by the event hooks at restart, and the
    # boot-time ``reconcile_terminal_watches`` sweep picks up
    # any survivor).
    watch_reconcile_sweep = getattr(
        app.state, "watch_reconcile_sweep", None
    )
    if watch_reconcile_sweep is not None:
        try:
            await watch_reconcile_sweep.stop()
        except Exception as e:
            logger.warning(
                f"WatchReconcileSweepService shutdown error: {e}"
            )
        app.state.watch_reconcile_sweep = None

    # --- MissionStrandHealer shutdown (watcher-loss terminal strand) ---
    # Stop the stranded-tree heal sweep BEFORE the manager shuts down
    # (same shutdown contract as the watch-reconcile sweep: graceful
    # stop with WARNING on failure, getattr-guarded so a partial
    # startup failure is a silent no-op). In-flight heals driven by
    # the event-driven hook complete independently of this task.
    mission_strand_healer = getattr(
        app.state, "mission_strand_healer", None
    )
    if mission_strand_healer is not None:
        try:
            await mission_strand_healer.stop()
        except Exception as e:
            logger.warning(f"MissionStrandHealer shutdown error: {e}")
        app.state.mission_strand_healer = None

    # --- StaleRunningSweepService shutdown (b4 Shape B) ---
    # Stop the steady-state stale-running terminalizer BEFORE the
    # manager shuts down (same shutdown contract as the strand healer
    # above: graceful stop with WARNING on failure, getattr-guarded so
    # a partial startup failure is a silent no-op).
    stale_running_sweep = getattr(app.state, "stale_running_sweep", None)
    if stale_running_sweep is not None:
        try:
            await stale_running_sweep.stop()
        except Exception as e:
            logger.warning(f"StaleRunningSweepService shutdown error: {e}")
        app.state.stale_running_sweep = None

    # --- JobLockSweepService shutdown (F3) ---
    # Stop the periodic reclaim sweep BEFORE the manager shuts down
    # so any in-flight reclaim tick completes before the DB
    # connection closes. Mirrors the OrphanWatcherSweepService
    # shutdown shape (graceful stop with WARNING on failure).
    job_lock_sweep = getattr(app.state, "job_lock_sweep", None)
    if job_lock_sweep is not None:
        try:
            await job_lock_sweep.stop()
        except Exception as e:
            logger.warning(
                f"JobLockSweepService shutdown error: {e}"
            )
        app.state.job_lock_sweep = None

    # --- UpgradeJournalSweepService shutdown (v0.15.3 P1 Item 4) ---
    # Stop the reconcile/GC ticker AND the executor reaper worker
    # before the manager shuts down. Cancelling the reaper is safe by
    # design (C2 benign-detach: the executor child leads its own
    # process group via start_new_session=True and the OS reaps it;
    # the pending_op/journal remain the durable record).
    upgrade_journal_sweep = getattr(app.state, "upgrade_journal_sweep", None)
    if upgrade_journal_sweep is not None:
        try:
            await upgrade_journal_sweep.stop()
        except Exception:
            logger.exception(
                "UpgradeJournalSweepService shutdown error"
            )
        app.state.upgrade_journal_sweep = None

    # --- ServiceReconciliationService shutdown (service-tool 1.C.15) ---
    # getattr-guarded stop — survives partial startup failures where
    # the service was never stored (kill-switch OFF, None-manager
    # guard, or a construction failure). Mirrors the
    # JobLockSweepService shape above.
    service_reconciliation = getattr(
        app.state, "service_reconciliation_service", None
    )
    if service_reconciliation is not None:
        try:
            await service_reconciliation.stop()
            logger.info("ServiceReconciliationService stopped")
        except Exception:
            logger.exception(
                "ServiceReconciliationService shutdown error"
            )
        app.state.service_reconciliation_service = None

    # --- VS Code Server shutdown ---
    # Stop the code-server process BEFORE the manager shuts down
    # (process cleanup before DB teardown).
    if hasattr(app.state, "vscode_manager"):
        try:
            await app.state.vscode_manager.stop()
        except Exception as e:
            logger.warning(f"VS Code server shutdown failed: {e}")

    # wi-3f5bea95 Phase 1: drain the db-offload seam BEFORE dispose_db_pools
    try:
        from daemon.services import db_offload as _db_offload
        await _db_offload.shutdown()
    except Exception as _dbo_exc:
        logger.warning("db_offload shutdown failed: %s", _dbo_exc)

    # tool-usage P1 (A-5c): bounded 10 s drain of the counter flusher BEFORE
    # dispose_db_pools (which runs inside manager.shutdown() below). The
    # flusher is an independent task — it does NOT ride
    # manager._background_tasks (cancel-without-drain would truncate the
    # day counters). A drain failure is contained; shutdown continues.
    try:
        _tu_flusher = getattr(manager, "_tool_usage_flusher", None)
        if _tu_flusher is not None:
            await _tu_flusher.drain()
    except Exception as _tu_exc:  # noqa: BLE001 — shutdown must never fail
        logger.warning("tool-usage flusher drain failed: %s", _tu_exc)

    # Call manager shutdown for graceful shutdown
    await manager.shutdown()


def _ram_guard_wiring_values(config) -> dict:
    """The operator's CONFIGURED values, as the guard takes them.

    A BEHAVIOURAL seam for the wiring (fix cluster F1's hygiene): the
    values the operator sets in the config are the values the guard —
    and therefore the enforcer, and therefore the transient unit — gets.
    A test asserts the whole chain, so a revert that keeps the tokens
    but changes their MEANING (a hard-coded 0, an inverted flag) reds.
    """
    return {
        "exec_swap_max_bytes": int(
            getattr(config.ram_guard, "exec_swap_max_bytes", 0) or 0
        ),
        "exec_deny_unit_spawn": bool(
            getattr(config.ram_guard, "exec_deny_unit_spawn", False)
        ),
    }


def _boot_ram_guard(app, manager, config):
    """The RAM-guard composition root — ONE boot-time construction.

    Extracted verbatim from the lifespan (cycle 2, the DRIVEN
    composition-root pin): ``app.state.ram_guard`` owns BOTH threads
    (the tick + the execution lane — arch §15 B16); the facade
    (``set_ram_guard``) flips the tool lanes' no-op registration to
    live. OFF (``ENSEMBLE_RAM_GUARD`` parsed by ``load_config`` into
    the DERIVED ``config.ram_guard_derived_switch``) is a COMPLETE
    no-op (arch §4.6 item 6): no thread, no registration, no
    measurement, zero DB queries, no /proc reads — and NO guard
    object is constructed at all, so not even the boot-time ceiling
    snapshot runs. ``app.state.ram_guard is None`` either way when
    OFF. Boot failure degrades the subsystem to disabled (the
    resource-monitor house shape) without crashing the lifespan.
    """
    app.state.ram_guard = None
    # ── D1(vi) — the BOOT SWEEP ──
    # Any ``ensemble-exec-*.service`` left by a previous daemon life is
    # an ORPHAN: its consumer is gone but it still holds a MemoryMax
    # reservation against the host.  The sweep stops + cleans them and
    # logs the count.  A failed sweep is an ERROR, never silent — the
    # units remain CAPPED, so the failure is a leak, not a safety hole.
    #
    # BOTH MANAGERS (user-bus migration, 2026-12-19): new units are minted
    # on the USER manager, but units left by a PRE-migration daemon live on
    # the legacy SYSTEM manager — ``boot_sweep`` walks both (the legacy leg
    # reports a failure loudly once the polkit grant is revoked; the units
    # stay capped, which is a leak, not a safety hole).
    #
    # ── fix cluster C2 ──
    # The sweep ran UNCONDITIONALLY and SYNCHRONOUSLY in the lifespan,
    # BEFORE the OFF check — a Boot-SLO exposure after a crash that left
    # TERM-ignoring orphans (each stop has a 20 s timeout).  It now runs
    # ONLY when the guard is enabled, and it is BOUNDED (a capped number
    # of units per boot; the rest are reported, never silently kept).
    if config.ram_guard_derived_switch:
        try:
            from daemon.services.ram_guard.platform.linux_cgroup import (
                boot_sweep as _ram_boot_sweep,
            )

            _swept, _sweep_errors = _ram_boot_sweep()
            if _swept:
                logger.info(
                    "[RamGuard] boot sweep: stopped %d lingering exec unit(s)",
                    _swept,
                )
            if _sweep_errors:
                logger.error(
                    "[RamGuard] boot sweep FAILED for %d unit(s) — they "
                    "remain capped but are leaking: %s",
                    len(_sweep_errors),
                    ", ".join(_sweep_errors),
                )
        except Exception as _sweep_exc:  # noqa: BLE001 — never aborts boot
            logger.error(
                "[RamGuard] boot sweep FAILED (%s: %s) — lingering exec "
                "units were NOT cleaned; they remain capped",
                type(_sweep_exc).__name__,
                _sweep_exc,
            )
    if config.ram_guard_derived_switch:
        import sys as _sys
        from daemon.services.ram_guard.platform.ladder import platform_supported
        if not platform_supported(_sys.platform):
            # Non-Linux: the guard is inert (no thread, no registration,
            # no measurement). Mirror the OFF line style.
            logger.info(
                "[RamGuard] OFF — platform %s unsupported", _sys.platform
            )
            try:
                from daemon.services.ram_guard import set_ram_guard
                set_ram_guard(None)
            except Exception:  # noqa: BLE001 — degradation must not raise
                pass
            return app.state.ram_guard
        _ram_guard = None
        try:
            from daemon.services.ram_guard import RamGuard, set_ram_guard
            from daemon.services.ram_guard_events import (
                make_ram_breach_emitter,
            )

            # ── D1(vii) — the BOOT CAPABILITY CHECK (the platform seam) ──
            # Resolve the platform's enforcer ONCE, before the guard
            # claims one.  The probe is NON-DESTRUCTIVE (a ``true``
            # payload) and leaves no unit behind.  On failure the daemon
            # STILL STARTS, but the guard REFUSES every execution (the
            # fail-closed default) and the boot line says so.
            _containment_mode = str(
                getattr(config.ram_guard, "containment", "require") or "require"
            )
            _capability = None
            try:
                from daemon.services.ram_guard.platform import (
                    resolve_enforcer as _ram_resolve_enforcer,
                )

                # C4 (fix cycle B): the probe uses the SAME knobs the
                # real enforcer will use, so the probe unit carries the
                # same MemorySwapMax / InaccessiblePaths shape.
                _probe_enforcer, _capability = _ram_resolve_enforcer(
                    _containment_mode,
                    swap_max_bytes=int(
                        getattr(config.ram_guard, "exec_swap_max_bytes", 0) or 0
                    ),
                    deny_unit_spawn=bool(
                        getattr(config.ram_guard, "exec_deny_unit_spawn", False)
                    ),
                )
            except Exception as _probe_exc:  # noqa: BLE001 — the probe never aborts boot
                logger.error(
                    "[RamGuard] containment capability probe FAILED "
                    "(%s: %s)",
                    type(_probe_exc).__name__,
                    _probe_exc,
                )
                _capability = None
            # ── ADDENDUM 4/5 — the DURABLE publisher (the observer) ──
            # The path is resolved HERE (the composition root), never in
            # the core: the core never resolves a path and never writes a
            # file.  A volatile path (under releases/ or /tmp) is REFUSED
            # by the publisher itself — the ENFORCEMENT path is
            # unaffected by the observer's read-side degrading.
            _snapshot_path = None
            _publisher = None
            _snapshot_published = False
            _boot_epoch_value = None
            try:
                from daemon.services.ram_guard.publisher import (
                    BudgetPublisher,
                    resolve_channel_dir,
                    resolve_snapshot_path,
                    set_volatile_mount_probe,
                )

                # ── the SHARED OBSERVER CHANNEL (fix cluster F1, item 4e) ──
                # ONE directory, TWO members: `state.json` (this lane's
                # snapshot — SINGLE-WRITER, last-write-wins) and
                # `events.jsonl` (the ledger, whose rotation the seam
                # owns).  The seam arrives by INJECTION here — the
                # import freeze forbids the ram_guard package importing
                # daemon/, so the package never names it.
                _channel = None
                try:
                    from daemon.services.observer_channel import ObserverChannel

                    _channel_dir = resolve_channel_dir(
                        getattr(config.ram_guard, "budget_snapshot_path", None)
                        or None,
                        module_file=Path(__file__),
                        data_dir=str(getattr(app.state, "data_dir", "") or "") or None,
                    )
                    if _channel_dir is not None:
                        _channel = ObserverChannel(
                            channel_path=str(_channel_dir)
                        )
                except Exception as _channel_exc:  # noqa: BLE001 — never abort boot
                    logger.error(
                        "[RamGuard] the shared observer channel could not be "
                        "opened (%s) — the durable snapshot and the event "
                        "ledger fall back to the lane's own writer; the "
                        "enforcement path is unaffected",
                        type(_channel_exc).__name__,
                    )

                # The platform's volatile-mount answer (the publisher
                # itself reads no platform file).
                try:
                    from daemon.services.ram_guard.platform.linux_paths import (
                        is_volatile_mount,
                    )

                    set_volatile_mount_probe(is_volatile_mount)
                except Exception:  # noqa: BLE001 — the probe is optional
                    pass

                _snapshot_path = resolve_snapshot_path(
                    getattr(config.ram_guard, "budget_snapshot_path", None)
                    or None,
                    module_file=Path(__file__),
                    data_dir=str(getattr(app.state, "data_dir", "") or "") or None,
                )
                _boot_epoch_value = None
                try:
                    from daemon.services.boot_epoch import get_boot_epoch as _get_boot

                    _boot_dt = _get_boot()
                    if _boot_dt is not None:
                        _boot_epoch_value = int(_boot_dt.timestamp())
                except Exception:  # noqa: BLE001 — the epoch is optional
                    _boot_epoch_value = None
                # The SEAM-BACKED snapshot writer (fix cluster G, M1): when
                # the shared channel could not be opened, the publisher
                # still writes THROUGH the seam's own discipline (its
                # advisory lock, its metadata-only shape check, its atomic
                # replace) — it is NOT a second, weaker writer.  With
                # neither wired the publisher REFUSES the snapshot and
                # says so.
                _snapshot_writer = None
                if _channel is None and _snapshot_path is not None:
                    try:
                        from daemon.services.ram_guard_events import (
                            make_durable_snapshot_writer,
                        )

                        _snapshot_writer = make_durable_snapshot_writer(
                            _snapshot_path
                        )
                    except Exception as _writer_exc:  # noqa: BLE001
                        logger.error(
                            "[RamGuard] the seam-backed snapshot writer "
                            "could not be built (%s) — the budget snapshot "
                            "will be REFUSED (not written unchecked); the "
                            "enforcement path is unaffected",
                            type(_writer_exc).__name__,
                        )
                _publisher = BudgetPublisher(
                    _snapshot_path,
                    channel=_channel,
                    snapshot_writer=_snapshot_writer,
                    boot_epoch=_boot_epoch_value,
                    instance_id="daemon-%d" % os.getpid(),
                    interval_seconds=(
                        float(config.ram_guard.budget_publish_interval_ms) / 1000.0
                    ),
                )
            except Exception as _publisher_exc:  # noqa: BLE001 — never abort boot
                logger.error(
                    "[RamGuard] the durable budget snapshot publisher could "
                    "not be created (%s) — the observer's read-side is "
                    "degraded; the enforcement path is unaffected",
                    type(_publisher_exc).__name__,
                )

            # ── item 4d — the DURABLE containment-kill append (the ORDER) ──
            # The kill path writes AND FSYNCS the record BEFORE the kill is
            # issued.  The append surface is INJECTED (the import freeze
            # forbids the package from importing any channel module), so
            # it is built here at the composition root and handed to the
            # guard.  The file sits BESIDE the budget snapshot: ONE durable
            # directory on the install tree.
            #   MARKED SEAM (item 4e): `make_durable_appender` is the narrow
            #   internal stand-in for the shared durable-channel module's
            #   append API; when that module lands this wiring delegates to
            #   it and the guard does not change.
            _durable_append = None
            _events_path = None
            try:
                from daemon.services.ram_guard_events import (
                    make_durable_appender,
                )

                _publisher_path = (
                    None if _publisher is None else getattr(_publisher, "path", None)
                )
                if _publisher_path is not None:
                    _events_path = Path(_publisher_path).parent / "events.jsonl"
                # The SHARED CHANNEL's append API when the channel was
                # opened; the lane's own appender (the degraded mode, and
                # the unit tests' seam) otherwise.  Either way the append
                # happens BEFORE the kill and the lane never truncates or
                # rotates the event log.
                _durable_append = make_durable_appender(
                    path=_events_path, channel=_channel
                )
            except Exception as _append_exc:  # noqa: BLE001 — never abort boot
                _durable_append = None
                logger.error(
                    "[RamGuard] the durable containment-kill append surface "
                    "could not be created (%s) — every kill will be counted "
                    "as an unwritten record; the enforcement path is "
                    "unaffected and the ORDER guarantee still holds",
                    type(_append_exc).__name__,
                )
            _ram_guard = RamGuard(
                enabled=True,
                ceiling_mib=config.ram_guard.ceiling_mib,
                poll_interval_ms=config.ram_guard.poll_interval_ms,
                grace_ms=config.ram_guard.grace_ms,
                pss_confirm_deadline_ms=config.ram_guard.pss_confirm_deadline_ms,
                ceiling_fraction=config.ram_guard.ceiling_fraction,
                ceiling_floor_bytes=config.ram_guard.ceiling_floor_bytes,
                ceiling_hard_cap_bytes=config.ram_guard.ceiling_hard_cap_bytes,
                fleet_fraction=config.ram_guard.fleet_fraction,
                fleet_reserve_bytes=config.ram_guard.fleet_reserve_bytes,
                fleet_hard_cap_bytes=config.ram_guard.fleet_hard_cap_bytes,
                lane_fraction=config.ram_guard.lane_fraction,
                reserve_margin_bytes=config.ram_guard.reserve_margin_bytes,
                reserve_cap_bytes=config.ram_guard.reserve_cap_bytes,
                unmeasured_budget_bytes=config.ram_guard.unmeasured_budget_bytes,
                admission_gate=config.ram_guard.admission_gate,
                containment_mode=_containment_mode,
                **_ram_guard_wiring_values(config),
                publisher=_publisher,
                budget_snapshot_path=(
                    None if _snapshot_path is None else str(_snapshot_path)
                ),
                publish_interval_seconds=(
                    float(config.ram_guard.budget_publish_interval_ms) / 1000.0
                ),
                daemon_instance_id="daemon-%d" % os.getpid(),
                boot_epoch=_boot_epoch_value,
                emitter=make_ram_breach_emitter(
                    manager=manager,
                    event_bus=getattr(manager, "_event_bus", None),
                ),
                durable_append=_durable_append,
            )
            _ram_guard.start()
            app.state.ram_guard = _ram_guard
            set_ram_guard(_ram_guard)
            # The containment actually in force: the service lane needs
            # the capability AND a mode that permits it.
            _containment_kind = "tracked"
            _containment_reason = "mode=tracked"
            if _containment_mode != "tracked":
                if _capability is not None and getattr(_capability, "available", False):
                    _containment_kind = "service"
                    _containment_reason = "capability=available"
                else:
                    _containment_reason = (
                        "mode=" + _containment_mode + " capability="
                        + str(getattr(_capability, "reason", "not-probed"))
                    )
            _enforcer_available = bool(
                _capability is not None and getattr(_capability, "available", False)
            )
            if _containment_mode == "require" and not _enforcer_available:
                logger.error(
                    "[RamGuard] containment UNAVAILABLE (%s) — the guard is "
                    "FAIL-CLOSED: every guarded execution is REFUSED with "
                    "the typed envelope naming the missing capability; "
                    "nothing is run unguarded",
                    _containment_reason,
                )
            from daemon.services.ram_guard.platform.memory_info import (
                read_mem_available_bytes as _ram_read_mem_available,
            )

            _fleet_budget = _ram_guard.budget_ledger.fleet_budget_bytes(
                mem_available_bytes=_ram_read_mem_available(Path("/proc")) or 0,
                daemon_anon_bytes=_ram_guard._daemon_anon_bytes(),
                reserve_bytes=config.ram_guard.fleet_reserve_bytes,
            )
            if _publisher is not None:
                _snapshot_published = bool(_ram_guard._publish_snapshot())
            logger.info(
                "[RamGuard] started (containment=%s reason=%s "
                "per_exec_ceiling=%d bytes source=%s fleet=%d bytes "
                "poll_ms=%d grace_ms=%d confirm_ms=%d fail_closed=%s "
                "snapshot_published=%s)",
                _containment_kind,
                _containment_reason,
                _ram_guard.resolved_ceiling_bytes,
                _ram_guard.ceiling_source,
                _fleet_budget,
                config.ram_guard.poll_interval_ms,
                config.ram_guard.grace_ms,
                config.ram_guard.pss_confirm_deadline_ms,
                "true" if (
                    _containment_mode == "require" and not _enforcer_available
                ) else "false",
                "true" if _snapshot_published else "false",
            )
            # ── The measured-anchored admission gate (v0.32.49, §11) —
            # the operator-visible boot line: the gate state + the
            # ledger knobs the reservations are derived from. ──
            logger.info(
                "ram-guard: admission gate %s (mode=measured-anchored "
                "margin=%d cap=%d unmeasured=%d)",
                "on" if config.ram_guard.admission_gate else "off",
                config.ram_guard.reserve_margin_bytes,
                config.ram_guard.reserve_cap_bytes,
                config.ram_guard.unmeasured_budget_bytes,
            )
        except Exception as ram_guard_boot_exc:
            try:
                if _ram_guard is not None:
                    _ram_guard.stop()
                    _ram_guard.join(timeout=3.0)
            except Exception:  # noqa: BLE001 — belt-and-braces; never raise
                pass
            app.state.ram_guard = None
            try:
                from daemon.services.ram_guard import set_ram_guard
                set_ram_guard(None)
            except Exception:  # noqa: BLE001 — degradation must not raise
                pass
            logger.error(
                "[RamGuard] DISABLED — boot failed: %s",
                ram_guard_boot_exc,
                exc_info=True,
            )
    else:
        # The ONE INFO line at lifespan start (arch §4.6 item 6) — the
        # quiet-daemon grep proves the guard is OFF by intent.
        logger.info(
            "[RamGuard] OFF — %s=0 (no thread, no registration, "
            "no measurement)",
            "ENSEMBLE_RAM_GUARD",
        )
    return app.state.ram_guard


async def _auto_start_vscode_if_preferred(
    manager: "InstanceManager",
    vscode_manager: "VSCodeServerManager",
) -> None:
    """Boot code-server at daemon startup if the user's editor preference is "vscode".

    Reads the editor preference from the system default project metadata KV
    via ``get_editor_preference``. If the stored value is ``"vscode"``, calls
    ``vscode_manager.ensure_running()`` (idempotent — no-op if already
    running) and logs the assigned port.

    Non-fatal contract: any exception raised here (binary missing, port
    timeout, DB error while reading the preference, etc.) is logged as a
    warning and swallowed so the daemon continues to boot. The user can
    still start code-server manually via ``PUT /api/settings/editor`` once
    the daemon is up.

    Args:
        manager: The live ``InstanceManager`` (provides ``_project_repository``
            for the editor-preference lookup).
        vscode_manager: The constructed ``VSCodeServerManager``. Must be
            non-None — the caller (``lifespan``) guards this with an
            ``if vscode_manager is not None`` check before invoking.
    """
    try:
        editor_pref = await get_editor_preference(manager._project_repository)
        if editor_pref == "vscode":
            logger.info(
                "Editor preference is 'vscode' — auto-starting code-server at boot"
            )
            await vscode_manager.ensure_running()
            logger.info(
                f"code-server auto-started on port {vscode_manager.get_port()}"
            )
        else:
            logger.debug(
                f"Editor preference is '{editor_pref}' — skipping code-server auto-start"
            )
    except Exception as autostart_err:
        logger.warning(
            f"VS Code auto-start failed (daemon will continue): {autostart_err}"
        )


async def _periodic_drift_reconcile_loop(
    job_recovery: "JobRecoveryService",
    interval_seconds: int,
    min_pending_age_seconds: int,
    min_orphan_age_seconds: int = 900,
    f1_tree_activity_max_age_seconds: int = 900,
    zombie_close_enabled: bool = True,
    zombie_close_age_bound_seconds: int = 7200,
    zombie_close_batch_cap: int = 25,
) -> None:
    """Periodic asyncio loop driving ``JobRecoveryService.reconcile_drift_states``.

    Runs every ``interval_seconds`` (default 300s) until cancelled. The
    initial tick fires after a small startup delay so the very first
    reconcile happens AFTER the system has had a chance to register
    active work — running it at t=0 would just produce empty results
    (no drift to find yet).

    Cancellation contract: ``asyncio.CancelledError`` is the
    shutdown signal. The ``except asyncio.CancelledError`` clause
    propagates it so the asyncio runtime knows the task is done.

    The loop body is wrapped in a broad ``try/except Exception`` so a
    one-cycle failure (e.g. DB connection blip) doesn't kill the
    periodic loop — drift correction is best-effort and a missed
    cycle is recovered on the next tick.

    Args:
        job_recovery: The JobRecoveryService whose
            ``reconcile_drift_states`` method is invoked.
        interval_seconds: Sleep between ticks. Configurable via
            ``SERVICES_DRIFT_RECONCILE_INTERVAL_SECONDS``.
        min_pending_age_seconds: Forwarded to
            ``reconcile_drift_states``. Configurable via
            ``SERVICES_DRIFT_RECONCILE_MIN_PENDING_AGE_SECONDS``.
        min_orphan_age_seconds: Forwarded to
            ``reconcile_drift_states`` for Pattern (f1)'s
            DEAD-finalization grace. Configurable via
            ``SERVICES_DRIFT_RECONCILE_MIN_ORPHAN_AGE_SECONDS``.
            Default 900s = 15 minutes (per
            ``.agents/shared/planning/orphan-active-job-recovery/``).
        f1_tree_activity_max_age_seconds: Forwarded to
            ``reconcile_drift_states`` for the f1 subtree-alive
            guard (f1-misfire batch, incident 2026-08-31). The
            guard skips the DEAD finalize when the lineage tree's
            MAX ``last_activity_at`` is within this window.
            Configurable via
            ``SERVICES_F1_TREE_ACTIVITY_MAX_AGE_SECONDS``.
        zombie_close_enabled: Forwarded to ``reconcile_drift_states``
            for the Pattern (h) zombie-ACTIVE close kill-switch
            (wi-78967dba). ``False`` ⇒ the leg is a COMPLETE no-op.
            Configurable via
            ``SERVICES_DRIFT_RECONCILE_ZOMBIE_CLOSE_ENABLED``.
        zombie_close_age_bound_seconds: Pattern (h) age bound on the
            monotone task-terminal-stamp clock (default 7200s).
        zombie_close_batch_cap: Pattern (h) candidates per pass
            (default 25).
    """
    # Small startup delay so the first tick fires after the system
    # has stabilized (mirrors MaintenanceService._loop's 60s initial
    # delay). Without this, the first tick would always be a no-op
    # because no drift has had time to accumulate.
    try:
        await asyncio.sleep(min(30, interval_seconds))
    except asyncio.CancelledError:
        return

    while True:
        try:
            stats = await job_recovery.reconcile_drift_states(
                min_pending_age_seconds=min_pending_age_seconds,
                min_orphan_age_seconds=min_orphan_age_seconds,
                f1_tree_activity_max_age_seconds=(
                    f1_tree_activity_max_age_seconds
                ),
                zombie_close_enabled=zombie_close_enabled,
                zombie_close_age_bound_seconds=(
                    zombie_close_age_bound_seconds
                ),
                zombie_close_batch_cap=zombie_close_batch_cap,
            )
            reconciled = stats.get("reconciled", 0)
            if reconciled > 0:
                logger.info(
                    f"Drift reconciler: applied {reconciled} corrections "
                    f"(details={len(stats.get('details', []))})"
                )
            # A1 (wi-78967dba): the (h) counter block logs whenever
            # ANY candidate was examined — NOT gated on
            # reconciled > 0 (a stuck-closed heal with examined > 0
            # and finalized = 0 must stay VISIBLE; the reconciled>0
            # gate would hide it).
            zombie_stats = stats.get("zombie_close") or {}
            if zombie_stats.get("examined", 0) > 0:
                # Tidier fold 2026-10-31: operator-facing counter
                # names print the CANONICAL spellings
                # (mission_live_holds / race_lost_noop /
                # zero_watcher_warns — the stats-dict keys), not
                # abbreviations an operator cannot grep back.
                logger.info(
                    "Drift reconciler: Pattern (h) zombie-active close: "
                    "examined=%(examined)s "
                    "age_qualified=%(age_qualified)s "
                    "mission_live_holds=%(mission_live_holds)s "
                    "error_skips=%(error_skips)s "
                    "finalized=%(finalized)s "
                    "race_lost_noop=%(race_lost_noop)s "
                    "zero_watcher_warns=%(zero_watcher_warns)s",
                    {
                        "examined": zombie_stats.get("examined", 0),
                        "age_qualified": zombie_stats.get(
                            "age_qualified", 0
                        ),
                        "mission_live_holds": zombie_stats.get(
                            "mission_live_holds", 0
                        ),
                        "error_skips": zombie_stats.get(
                            "error_skips", 0
                        ),
                        "finalized": zombie_stats.get("finalized", 0),
                        "race_lost_noop": zombie_stats.get(
                            "race_lost_noop", 0
                        ),
                        "zero_watcher_warns": zombie_stats.get(
                            "zero_watcher_warns", 0
                        ),
                    },
                )
                if zombie_stats.get("error_skips", 0) > 0:
                    from daemon.services.job_recovery_service import (
                        ZOMBIE_CLOSE_STREAK_WARN_THRESHOLD,
                    )

                    logger.warning(
                        "Drift reconciler: Pattern (h) zombie-active close "
                        "recorded %s guard/probe error skip(s) "
                        "this cycle — candidates held ACTIVE "
                        "(fail-closed); repeated skips escalate at "
                        "K=%s consecutive cycles",
                        zombie_stats.get("error_skips", 0),
                        ZOMBIE_CLOSE_STREAK_WARN_THRESHOLD,
                    )
        except asyncio.CancelledError:
            # Shutdown — propagate so the runtime knows the task is done.
            raise
        except Exception as e:
            # Best-effort: a single failed cycle is not fatal. The
            # next tick will retry. Log at ERROR so the operator has
            # visibility.
            logger.error(
                f"Drift reconciler cycle failed: {e}",
                exc_info=True,
            )

        try:
            await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            return


def _read_resume_hold_snapshot() -> Optional[dict]:
    """The A3 promote-txn hold's observable counters (readiness detail).

    Journal-free and in-process: an operator can see that resumes were
    DEFERRED (not lost) while a promote transaction was live. ``None``
    when the hold module cannot be reached (the key is then absent from
    the payload — the older-consumer tolerance contract).
    """
    try:
        from daemon.services import promote_txn_hold

        return promote_txn_hold.hold_snapshot()
    except Exception as exc:  # noqa: BLE001 — advisory only
        logger.debug(
            "[Readiness] promote-txn hold snapshot unavailable: %s: %s",
            type(exc).__name__, exc,
        )
        return None


def _read_burst_signal_snapshot(manager: "InstanceManager") -> Optional[dict]:
    """The published BURST context (readiness detail).

    CONTEXT ONLY — never an arming precondition (requirements.md §4.2
    P2: eligibility is CLASS-driven, never conjunctive on boot-age or
    burst). The two signals are the ones the daemon actually knows:

    * ``warmup_pending`` — the MCP warmup task is still running
      (``manager._warmup_task``);
    * ``resume_deferred`` — the A3 hold's deferred-candidate count.
    """
    warmup_task = getattr(manager, "_warmup_task", None)
    warmup_pending = bool(
        warmup_task is not None and not warmup_task.done()
    )
    resume_deferred = 0
    try:
        from daemon.services import promote_txn_hold

        resume_deferred = int(promote_txn_hold.pending_count())
    except Exception as exc:  # noqa: BLE001 — advisory only
        logger.debug(
            "[Readiness] promote-txn hold pending count unavailable: %s: %s",
            type(exc).__name__, exc,
        )
        resume_deferred = 0
    return {
        "warmup_pending": warmup_pending,
        "resume_deferred": resume_deferred,
    }


def _read_mcp_buffered_count() -> Optional[int]:
    """How many MCP state-transition journal entries are BUFFERED.

    The daemon-side MCP journal writes are SUPPRESSED while a promote
    transaction is live (they would drop ``in_flight`` mid-promote) and
    buffered in memory. The count is published so the buffer is not
    INVISIBLE (council A1): an operator can see that the daemon is
    holding observability back.

    ``None`` when the guard cannot be reached (the key is then absent
    from the payload — the older-consumer tolerance contract).
    """
    try:
        from daemon.mcp import init_guard

        return int(init_guard.buffered_transition_count())
    except Exception as exc:  # noqa: BLE001 — advisory only
        logger.debug(
            "[Readiness] MCP buffered-transition count unavailable: %s: %s",
            type(exc).__name__, exc,
        )
        return None


def _read_skill_sources_snapshot(manager: "InstanceManager") -> dict[str, Any]:
    """The file-backed project skill source census (readiness ``detail.skill_sources``).

    project-skill-loader Phase 4 (A11 — the block publishes ALWAYS).
    Built per readiness tick from three in-memory reads — the config
    knob (``enabled``), the file source's ``snapshot_status()``
    (``roots[]`` census + ``embeddings_pending``), and the search
    service's last-writer-wins fusion stats (``shadowed_db_skills`` +
    overflow names). ZERO filesystem reads here: the census reports
    what the lazy index already knows; an untouched project reads as
    an honest empty-roots zero.

    ADVISORY ONLY (the ``detail.grace``/``detail.mcp`` family): never
    feeds a readiness component; a broken canon root populates
    ``roots[].last_error`` while the daemon stays READY.

    A2 (tidier fold — READINESS HONESTY): the config read is hoisted
    ABOVE the builder ``try`` so ``enabled`` survives a builder
    failure. When the builder DOES fail the block reports the TRUE
    knob value plus ``degraded: True`` and a STABLE
    ``degraded_reason`` token (the exception CLASS name — never
    ``str(exc)``, which is provider text and can carry paths or
    payload fragments). Reporting ``enabled: False`` on a builder
    crash told an operator the feature was off when it was on.

    Returns the block dict — callers on this build ALWAYS get one
    (``enabled: true|false``); the exception path also returns an
    honest census (never ``None``), because A11 requires the key
    present whenever this builder runs.
    """
    enabled = False
    try:
        cfg = getattr(getattr(manager, "config", None), "project_skill_source", None)
        enabled = bool(cfg.enabled) if cfg is not None else False
    except Exception as exc:  # noqa: BLE001 — advisory only
        # Config shape unreadable: the knob value is unknown, so the
        # honest reading is the conservative False (the pre-existing
        # behavior) — flagged as degraded by the caller path below.
        # Low-6: realistic trigger is the ``cfg.enabled`` property
        # RAISING (config object present, its knob accessor broken) —
        # not merely a missing ``project_skill_source`` attribute.
        logger.debug(
            "[Readiness] skill-source config unreadable: %s: %s",
            type(exc).__name__, exc,
        )
        enabled = False
    try:
        service = getattr(manager, "_project_skill_source_service", None)
        search = getattr(manager, "_skill_search_service", None)

        roots: list[dict] = []
        embeddings_pending = 0
        if service is not None:
            status = service.snapshot_status() or {}
            roots = list(status.get("roots") or [])
            embeddings_pending = int(status.get("embeddings_pending") or 0)

        shadowed_db_skills: list[str] = []
        overflow_dropped: list[str] = []
        if search is not None:
            stats = search.last_file_corpus_stats or {}
            shadowed_db_skills = [
                str(i) for i in (stats.get("shadowed_db_ids") or [])
            ]
            overflow_dropped = [
                str(n)
                for n in (stats.get("budget_dropped_names") or [])
            ]

        return {
            "enabled": enabled,
            "db_stack_present": bool(
                getattr(search, "has_db_corpus", False)
            ),
            "roots": roots,
            "shadowed_db_skills": shadowed_db_skills,
            # S5: ordinary overflow (non-shadowing file skills beyond
            # the A7 budget) named separately from shadowing — an
            # operator seeing a name here knows the shadowing
            # replacements are all still present (shadowing names are
            # budget-EXEMPT).
            "overflow_dropped": overflow_dropped,
            "embeddings_pending": embeddings_pending,
        }
    except Exception as exc:  # noqa: BLE001 — advisory only
        logger.debug(
            "[Readiness] skill-sources snapshot unavailable: %s: %s",
            type(exc).__name__, exc,
        )
        # A11 — the block publishes ALWAYS: a manager shape this
        # builder cannot read still gets an honest census, never an
        # absent key (the None-tolerance contract for older callers is
        # exercised ONLY by passing skill_sources=None explicitly,
        # which this helper never does).
        #
        # A2 — HONESTY on the failure path: ``enabled`` is the TRUE
        # hoisted knob value (not a hardcoded False), and the failure
        # itself is surfaced as a stable token. ``degraded_reason`` is
        # the exception CLASS name — never ``str(exc)`` (provider text
        # can smuggle paths/payload into an operator-visible payload).
        return {
            "enabled": enabled,
            "degraded": True,
            "degraded_reason": type(exc).__name__,
            "db_stack_present": False,
            "roots": [],
            "shadowed_db_skills": [],
            "overflow_dropped": [],
            "embeddings_pending": 0,
        }


def _read_memoir_snapshot(app_state: Any) -> dict[str, Any]:
    """The memoir knob + embedding-worker advisory block (readiness
    ``detail.memoir``).

    Memoir Store v1 Phase 3, the wave-1 routed item T0.5: the knob's
    resolved state must be discoverable WITHOUT reading logs. Published
    in the ``detail.mcp``/``detail.skill_sources`` family — ADVISORY
    ONLY: it NEVER feeds a readiness component and NEVER contributes to
    ``reasons`` (a disabled memoir is not a degraded daemon). The route
    injects the block AFTER the composite verdict and the status code
    are decided, so the guarantee is structural, not conventional.

    CHEAP + SIDE-EFFECT FREE: two in-memory reads — the knob resolution
    (env/config tier, no DB, no filesystem) and the worker's published
    tick snapshot (module state). NO DB read on the readiness path.
    """
    block: dict[str, Any] = {}
    try:
        from daemon.tools.memoir_knob import resolve_memoir_knob

        memoir_cfg = getattr(app_state, "memoir_config", None)
        tier = SimpleNamespace(memoir=memoir_cfg) if memoir_cfg is not None else None
        knob = resolve_memoir_knob(tier)
        block["enabled"] = bool(knob.enabled)
        block["resolution"] = knob.resolution
        block["source"] = knob.source
        if knob.rejected_value is not None:
            block["rejected_value"] = knob.rejected_value
    except Exception as exc:  # noqa: BLE001 — advisory only
        block["enabled"] = None
        block["degraded"] = True
        block["degraded_reason"] = type(exc).__name__
    try:
        from daemon.services.memoir_embedding_worker import latest_snapshot

        block["worker"] = latest_snapshot()
    except Exception as exc:  # noqa: BLE001 — advisory only
        block["worker"] = {"phase": "unknown", "degraded_reason": type(exc).__name__}
    return block


def _read_mcp_snapshot() -> Optional[dict]:
    """The per-built-in MCP server health map (readiness ``detail.mcp``).

    C4 (soak-gate-mcp-warmup). A READ-ONLY consume of the per-boot
    quarantine registry (``daemon.mcp.init_guard``) merged with the
    built-in registry's names — every built-in is published, so the
    operator can tell "not yet initialised" from "broken" (decisions
    §3h H1/H5).

    ADVISORY ONLY: this map NEVER feeds a readiness component and never
    makes ``/readyz`` 503. A degraded MCP server is visible here while
    the daemon stays ready.

    ``None`` when the guard cannot be reached (the key is then absent
    from the payload — the older-consumer tolerance contract).
    """
    try:
        from daemon.mcp import init_guard
        from daemon.mcp.builtin_servers import get_registry

        snapshot = init_guard.state_snapshot()
        for definition in get_registry().get_all():
            name = definition.name
            if name in snapshot:
                continue
            snapshot[name] = {
                "state": "ok",
                "reason": None,
                "since": None,
                "init_attempts": 0,
                "last_error_class": None,
                "breaker_state": None,
                "recoverable": True,
            }
        return snapshot
    except Exception as exc:  # noqa: BLE001 — advisory only
        logger.debug(
            "[Readiness] MCP server health snapshot unavailable: %s: %s",
            type(exc).__name__, exc,
        )
        return None


def _format_optional_seconds(value) -> str:
    """Render an optional seconds value for the loop-lag advisory log."""
    if value is None:
        return "n/a"
    try:
        return f"{float(value):.3f}"
    except (TypeError, ValueError):
        return "n/a"


async def _periodic_readiness_refresh_loop(
    *,
    manager,
    app_state,
    interval_seconds: int,
    queue_freshness_threshold_seconds: int,
) -> None:
    """Periodic asyncio loop refreshing the /readyz cached composite.

    Auto-Restart Phase 1 (ADR-003): the /readyz handler performs zero
    database access — it reads ``app_state.readiness_composite``, which
    only this loop writes. Components (see
    ``daemon/services/readiness.py``):

    * database — SELECT 1 against the manager engine with a hard
      500ms budget (to_thread + wait_for). A timeout degrades the
      component (fail-closed).
    * queue_freshness — MAX(last_heartbeat_at) over RUNNING tasks;
      empty set = fresh. A PROBE TIMEOUT is NOT the empty set — it
      degrades the component with an explicit "queue probe timed
      out" reason (age unknown, reported as None); an unreachable
      database already reports through ``database`` and does not
      double-report here (review m4).
    * services — job_processor + live_hub bound on ``app_state``.

    Unlike the drift reconciler, the first tick fires immediately
    (t=0): a booting daemon should be able to report readiness as
    soon as the lifespan reaches this point, not one interval later.

    Cancellation contract mirrors ``_periodic_drift_reconcile_loop``:
    ``asyncio.CancelledError`` is the shutdown signal and propagates;
    any other per-cycle failure is logged and retried on the next tick
    (the previously cached composite keeps being served in the
    meantime, so a transient DB blip degrades rather than crashes).

    THE EVENT-LOOP LAG ADVISORY (ADVISORY ONLY — NEVER ARMED): each
    tick also reads the wedge-capture watchdog's loop-lag histogram
    and the refresher's OWN drift, and publishes them as
    ``detail.loop_lag``. It exists because a stalled EVENT LOOP makes
    every 1 s-class readiness probe TIME OUT — and the daemon then
    blames the COMPONENT ("database: SELECT 1 probe timed out") for a
    stall the loop caused. The advisory names the LOOP as the subject.
    It never flips a component, a reason or the status: a readiness
    FAILURE armed here would hold readyz red continuously and block
    every promote — INCLUDING the one that carries the loop fix.
    """
    # The advisory's stateful side-car (closure-local by construction:
    # the refresher owns it for its lifetime). It carries the "TWO
    # consecutive refreshes" persistence streak across the ticks.
    loop_tracker = LoopAdvisoryTracker()
    # The advisory warning's throttle (monotonic; ≥ 60 s between
    # warnings) and the band we last saw (the transition marker).
    loop_advisory_last_warn_mono: float = 0.0
    loop_advisory_last_band: str | None = None
    while True:
        try:
            services_ok = bool(
                getattr(app_state, "job_processor", None)
                and getattr(app_state, "live_hub", None)
            )
            # OAuth2 auth advisory state (P3 T3.9 / FR-30 enum) — read
            # per tick from the lifespan-constructed AuthService. None
            # when auth is OFF (attribute absent → field absent → the
            # OFF-state /readyz body stays byte-identical, NFR-1).
            # Never raises into the refresh cycle (OD-9: verdict never
            # flips due to auth state).
            auth_dependency_status = None
            auth_service = getattr(app_state, "auth_service", None)
            if auth_service is not None:
                try:
                    auth_dependency_status = auth_service.get_readiness_state()
                except Exception as auth_state_exc:  # noqa: BLE001
                    logger.warning(
                        "[Readiness] auth_dependency_status probe failed: %s",
                        auth_state_exc,
                    )
            # ── the EVENT-LOOP lag advisory (ADVISORY ONLY) ───────────
            # The LOOP, not the components: during a loop stall the
            # 1 s-class readiness probes TIME OUT and the daemon
            # reports the COMPONENT as the fault — the 1 s probes were
            # STARVED, they were not broken. The advisory names the
            # loop as the subject and NEVER arms anything (arming is a
            # separate, later, explicit step).
            now_mono = time.monotonic()
            now = datetime.now(timezone.utc)
            # The refresher's OWN drift: how long the SERVED composite
            # went un-refreshed (the previous composite's age). A
            # tz-naive or absent ``checked_at`` ⇒ unknown (None) —
            # never a guess.
            prev_composite = getattr(app_state, "readiness_composite", None)
            composite_age_s: float | None = None
            prev_checked_at = getattr(prev_composite, "checked_at", None)
            if (
                isinstance(prev_checked_at, datetime)
                and prev_checked_at.tzinfo is not None
            ):
                composite_age_s = max(
                    0.0, (now - prev_checked_at).total_seconds()
                )
            # The probe snapshot — defensive on every edge: no watchdog,
            # a watchdog without the accessor, or an accessor that
            # raises ⇒ no snapshot ⇒ no block (an advisory seam never
            # breaks the refresh).
            lag_snapshot = None
            watchdog = getattr(app_state, "wedge_capture_watchdog", None)
            if watchdog is not None:
                try:
                    lag_snapshot = watchdog.loop_lag_snapshot()
                except Exception:  # noqa: BLE001 — advisory only
                    lag_snapshot = None
            loop_lag = build_loop_lag_block(
                lag_snapshot,
                composite_age_s=composite_age_s,
                refresh_interval_s=float(interval_seconds),
                tracker=loop_tracker,
                checked_at=now,
            )
            composite = await refresh_readiness_composite(
                db_probe=make_db_probe(manager.engine),
                queue_probe=make_queue_probe(
                    manager.engine,
                    boot_epoch=get_boot_epoch(),
                    freshness_threshold_seconds=(
                        queue_freshness_threshold_seconds
                    ),
                ),
                services_ok=services_ok,
                queue_freshness_threshold_seconds=queue_freshness_threshold_seconds,
                # Checkpoint-saver probe (incident 2026-10-10 fix):
                # ``None`` → SQLite / "nothing to probe" → composite
                # stays ready on the new ``checkpoint_saver`` field.
                # PG installs pass a probe that runs
                # ``AsyncConnectionPool.check()`` against the saver's
                # pool; failure / timeout → 503 (ADR-005: never
                # restart on degraded readiness).
                checkpoint_saver_probe=(
                    make_checkpoint_saver_probe(manager.checkpointer)
                    if getattr(manager, "checkpointer", None) is not None
                    else None
                ),
                auth_dependency_status=auth_dependency_status,
                # ── A1 wiring (soak-gate-mcp-warmup) ─────────────────
                # The class-gated grace tracker (stateful; lives on
                # app.state so the detail can publish its verdict) and
                # the TWO pool handles the leak predicate samples:
                #   P1 sqlalchemy = the ADVISORY manager engine pool
                #   P2 psycopg    = the ORACLE checkpoint-saver pool
                # Both samples are IN-MEMORY reads (no DB round trip).
                grace_tracker=(
                    getattr(app_state, "readiness_grace_tracker", None)
                ),
                sqlalchemy_pool=getattr(getattr(manager, "engine", None), "pool", None),
                psycopg_pool=resolve_psycopg_pool(
                    getattr(manager, "checkpointer", None)
                ),
                # The A3 hold counters + the published burst CONTEXT.
                # CONTEXT ONLY — never an arming precondition
                # (requirements.md §4.2 P2).
                resume_hold=_read_resume_hold_snapshot(),
                burst_signals=_read_burst_signal_snapshot(manager),
                # The C4 MCP health map — ADVISORY ONLY (it never feeds
                # a readiness component; a degraded MCP server must not
                # take the readiness gate down with it).
                mcp_servers=_read_mcp_snapshot(),
                mcp_buffered_transitions=_read_mcp_buffered_count(),
                # A10 SITE 6 (project-skill-loader Phase 4): the
                # ALWAYS-published skill-source census. Readiness
                # pulls per tick; first tick lands after the manager
                # is built (no lifespan hazard).
                skill_sources=_read_skill_sources_snapshot(manager),
                # The event-loop lag advisory — ADVISORY ONLY (it never
                # feeds a component; the loop is the subject of a stall,
                # never a component).
                loop_lag=loop_lag,
            )
            # Drill knob (deferred tester probe P7): read PER TICK from
            # the environment so flipping it between ticks of an
            # in-process refresher exercises green→red→green. One-way
            # (degrade-only); see daemon/services/readiness.py.
            composite = apply_forced_degradation(
                composite,
                env_value=os.environ.get(READINESS_FORCE_DEGRADED_ENV),
            )
            app_state.readiness_composite = composite
            # A1: the MCP state-transition journal buffer drains on the
            # RELEASE path — the promote transaction is over, so the
            # suppressed entries can be written now (they were held
            # back only to protect ``in_flight``). The readiness
            # refresher ticks on a bounded cadence, so the buffer is
            # never held for longer than one tick (the graceful-shutdown
            # hook is the backstop).
            try:
                from daemon.mcp import init_guard as _init_guard

                _flushed = _init_guard.flush_if_txn_closed()
                if _flushed:
                    logger.info(
                        "Flushed %d buffered MCP state-transition journal "
                        "entr%s (the promote transaction closed)",
                        _flushed,
                        "y" if _flushed == 1 else "ies",
                    )
            except Exception as e:  # noqa: BLE001 — advisory only
                logger.warning(f"MCP transition journal flush error: {e}")
            # ── the event-loop lag advisory's WARNING ────────────────
            # ONE rate-limited warning: it fires on a band TRANSITION
            # into "advisory" and, while the band stays advisory, at most
            # once every ``LOOP_ADVISORY_LOG_THROTTLE_S`` (monotonic).
            # It names the EVENT LOOP as the subject, says that the
            # component probe timeouts in the same window may be
            # STARVATION ARTIFACTS rather than component faults, and
            # says that the failure is NOT ARMED.
            _loop_band = (loop_lag or {}).get("band")
            if _loop_band == "advisory":
                _elapsed = now_mono - loop_advisory_last_warn_mono
                _transitioned = loop_advisory_last_band != "advisory"
                if _transitioned or _elapsed >= LOOP_ADVISORY_LOG_THROTTLE_S:
                    logger.warning(
                        "[Readiness] EVENT-LOOP lag ADVISORY: p95=%ss "
                        "max=%ss loop_unresponsive=%ss drift=%ss "
                        "composite_age=%ss (fail_candidate=%s bands=%s) — "
                        "the subject is the EVENT LOOP, not the "
                        "components: component probe timeouts in the "
                        "same window may be STARVATION ARTIFACTS, not "
                        "component faults. This failure is NOT ARMED "
                        "(arming is a deferred, separate step).",
                        _format_optional_seconds((loop_lag or {}).get("p95")),
                        _format_optional_seconds((loop_lag or {}).get("max")),
                        _format_optional_seconds(
                            (loop_lag or {}).get("loop_unresponsive_s")
                        ),
                        _format_optional_seconds((loop_lag or {}).get("drift_s")),
                        _format_optional_seconds(
                            (loop_lag or {}).get("composite_age_s")
                        ),
                        (loop_lag or {}).get("fail_candidate"),
                        (loop_lag or {}).get("fail_bands"),
                    )
                    loop_advisory_last_warn_mono = now_mono
            loop_advisory_last_band = _loop_band
            if not composite.ready:
                logger.warning(
                    "[Readiness] degraded: %s (queue_max_age=%ss)",
                    "; ".join(composite.reasons) or "unknown",
                    composite.queue_max_age_seconds,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"[Readiness] refresh cycle failed: {e}", exc_info=True)

        try:
            await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            return


async def init_dependency_bus(app, manager) -> None:
    """Initialize and start the DependencyBus.

    Runs after JobFeedbackObserver is created and before
    JobProcessor.start(), so the bus is live when jobs flow. The bus
    is ALWAYS instantiated — it is the SOLE completion authority
    (CM was removed in Phase 5).

    If the bus fails to initialize, log the error and leave the singleton
    ``None``. Call sites must treat ``None`` as a hard error (no fallback).

    Args:
        app: The FastAPI app (used to stash the instance on ``app.state``
            for later shutdown).
        manager: The InstanceManager (provides the shared SQLAlchemy
            ``engine`` for the watcher repository).
    """
    from daemon.repositories.dependency_bus import DependencyWatcherRepository
    from daemon.services.dependency_bus import (
        DependencyBus,
        set_dependency_bus,
    )

    try:
        watcher_repo = DependencyWatcherRepository(engine=manager._engine)
        bus = DependencyBus(watcher_repo)
        recovered = await bus.start()
        # C1 fix: process FIRED-but-unsent FollowUps from a prior
        # crash. Each ``(watch_id, FollowUp)`` tuple corresponds to a
        # row whose child task terminated and whose finalization step
        # was either never executed (process died mid-emit) or executed
        # but never stamped (process died after the finalization
        # call, before ``mark_enqueued``). The dedup is the
        # ``enqueued_at IS NULL`` filter in
        # :meth:`DependencyBus._recover_fired_unsent` — a second crash
        # does not double-trigger because the stamp survives the
        # restart.
        #
        # Post-FollowUp-removal semantics: the bus no longer enqueues
        # messages. The recovery step is therefore a finalization
        # step, not a message-delivery step. For each unique target
        # in the recovered set, we ask the bus whether the target
        # still has any PENDING watchers. If the answer is 0 (all
        # watchers fired before the crash), the recovery decides:
        #   * If the instance has any live work
        #     (``has_instance_busy`` — PENDING + RUNNING + PAUSED),
        #     stamp the row and defer — the task's lifecycle event
        #     will drive ``_process_event`` → ``_finalize_job``
        #     naturally when its turn ends (PAUSED tasks resume
        #     and complete too, so they still count as
        #     "will drive").
        #   * Otherwise, invoke ``_finalize_job`` directly via the
        #     single finalize path with the bus error override, so
        #     the parent job transitions PROCESSING → COMPLETED/ERROR.
        # The ``_retriggered_targets`` set dedupes the per-target
        # invocation when multiple recovered rows share the same
        # parent (e.g. a parent with N completed children, all FIRED
        # in the previous process).
        #
        # We deliberately stamp ``enqueued_at`` AFTER a successful
        # finalization attempt so a transient finalize failure
        # (e.g. observer not yet wired) does NOT lock the row out
        # of a future recovery — it will be picked up on the next
        # restart.
        if recovered:
            _retriggered_targets: set[str] = set()
            for watch_id, fu in recovered:
                target_id = fu.target_instance_id

                # C4 fix (Phase 6): if the target instance is PAUSED, the
                # crash window straddled a pause transition — the
                # child's job is in PAUSED state (not PROCESSING), so
                # the heavy work below would either find no PROCESSING
                # job (→ stamp + drop, the bug) or succeed in
                # finalizing a paused job (wrongly completing it).
                # Preserve the watcher for resume — do NOT stamp
                # (``enqueued_at`` stays NULL, so a future restart
                # will re-pick it via ``bus.start()``).
                _instance_repo = getattr(manager, "_instance_repository", None)
                if _instance_repo is not None:
                    try:
                        _target_instance = await asyncio.to_thread(
                            _instance_repo.get, target_id
                        )
                        if (
                            _target_instance is not None
                            and _target_instance.status
                            == InstanceStatus.PAUSED.value
                        ):
                            logger.info(
                                f"bus crash recovery: target="
                                f"{target_id[:8]}... is PAUSED — "
                                f"preserving watcher "
                                f"{watch_id[:8]}... for resume"
                            )
                            continue
                    except Exception as paused_check_err:
                        # Don't fail recovery on a transient lookup
                        # error — fall through to the normal path.
                        logger.warning(
                            f"bus crash recovery: PAUSED check "
                            f"failed target={target_id[:8]}...: "
                            f"{paused_check_err}"
                        )

                if target_id in _retriggered_targets:
                    # Already retried this target in this recovery
                    # pass; just stamp and move on.
                    try:
                        await bus.mark_enqueued(watch_id)
                    except Exception as stamp_err:
                        logger.warning(
                            f"bus crash recovery: stamp (dedup) "
                            f"failed watch_id={watch_id[:8]}...: "
                            f"{stamp_err}"
                        )
                    continue
                _retriggered_targets.add(target_id)
                try:
                    remaining = await bus.count_pending_for_target(target_id)
                except Exception as count_err:
                    logger.warning(
                        f"bus crash recovery: pending count failed "
                        f"target={target_id[:8]}...: {count_err}"
                    )
                    # Cannot decide — stamp the row to avoid
                    # endless recovery churn. The next child
                    # completion will retrigger if applicable.
                    try:
                        await bus.mark_enqueued(watch_id)
                    except Exception as stamp_err:
                        logger.warning(
                            f"bus crash recovery: stamp (post-fail) "
                            f"failed watch_id={watch_id[:8]}...: "
                            f"{stamp_err}"
                        )
                    continue
                if remaining > 0:
                    # Other PENDING watchers exist — the bus path
                    # is still in flight. Stamp the recovered row
                    # (it was successfully fired in the previous
                    # process; the dedup is the stamp) and skip
                    # finalization. The next terminal event on
                    # the remaining source task will retrigger
                    # the finalization via the normal path in
                    # ``_emit_terminal_via_bus``.
                    try:
                        await bus.mark_enqueued(watch_id)
                    except Exception as stamp_err:
                        logger.warning(
                            f"bus crash recovery: stamp "
                            f"(pending-remain) failed "
                            f"watch_id={watch_id[:8]}...: {stamp_err}"
                        )
                    logger.info(
                        f"bus crash recovery: target="
                        f"{target_id[:8]}... still has "
                        f"{remaining} PENDING watchers — "
                        f"skipping retrigger, stamping row"
                    )
                    continue
                # No PENDING watchers — this is the LAST watcher
                # for the target. The previous process fired it
                # but didn't get to retrigger finalization
                # (crash window). Trigger now and stamp the row.
                #
                # Phase 1 (2026-06-24, report-lane decoupling):
                # the deleted ``ChildReportsService._retrigger_parent_finalize``
                # direct-finalize path is replaced with a
                # **decision**: defer to the natural path when a
                # report Task is in flight (the task's lifecycle
                # event will finalize the parent itself when its
                # turn ends), finalize directly via the single
                # ``_finalize_job`` path only when nothing else
                # will (the genuine stuck-parent case).
                #
                # **Why the ``has_instance_busy`` guard matters**:
                # in the new design, finalization happens *after*
                # a report Task's turn ends. A naive "always
                # finalize on recovery" (what the deleted
                # ``_retrigger_parent_finalize`` did) would
                # finalize a job whose report Task is still
                # PENDING and about to run — re-introducing the
                # orphan-Task bug. The guard makes recovery
                # **defer** when ANY live Task exists (PENDING +
                # RUNNING + PAUSED), and **finalize** only when
                # nothing else will (the genuine stuck-parent case:
                # report Task already ran/crashed, no live task,
                # watcher fired, job still PROCESSING). PAUSED
                # Tasks count too — they will resume and complete,
                # so deferring lets the natural path drive the
                # finalize when the pause is lifted.
                #
                # **Known limitation (in-memory bus state)**: the
                # bus's ``_parent_errored`` and the new
                # ``_parent_error_message`` are in-memory dicts.
                # If a crash occurs after a child errors but
                # before finalize, crash recovery won't see
                # ``had_parent_error`` and will finalize as
                # COMPLETED instead of ERROR. Acceptable
                # edge case — a permanent fix would require
                # persisting per-parent error state to the DB.
                logger.info(
                    f"bus crash recovery: target="
                    f"{target_id[:8]}... has 0 PENDING watchers — "
                    f"deciding: defer if any live task, "
                    f"else finalize via single path "
                    f"(no FollowUp enqueue — bus path is internal "
                    f"plumbing, not an LLM message source)"
                )

                # ─── Decision: live-work check via has_instance_busy ───
                # Bug-1 fix (2026-08-12): the prior ``has_inflight_task``
                # call checked PENDING + RUNNING only — a PAUSED Task
                # would (incorrectly) pass the "no live work" check
                # and the reaper would finalize a parent whose report
                # Task was PAUSED about to resume, re-introducing the
                # orphan-Task bug. ``has_instance_busy`` widens the
                # status set to PENDING + RUNNING + PAUSED, matching
                # the canonical predicate the claim path and zombie
                # reaper now share.
                _task_repo = getattr(manager, "_task_repo", None)
                _observer = getattr(
                    manager, "_job_feedback_observer", None
                )
                _has_inflight = False
                if _task_repo is not None:
                    try:
                        _has_inflight = await asyncio.to_thread(
                            _task_repo.has_instance_busy, target_id
                        )
                    except Exception as inflight_err:
                        logger.warning(
                            f"bus crash recovery: has_instance_busy "
                            f"check failed target={target_id[:8]}...: "
                            f"{inflight_err} — defaulting to defer "
                            f"(safe: a task may still be in flight)"
                        )
                        # Treat as in-flight (defer) — the safe
                        # default; an extra recovery cycle is
                        # acceptable, a premature finalize is not.
                        _has_inflight = True
                else:
                    # No task_repo wired (test or partial init).
                    # Defer rather than finalize directly — the
                    # row will be re-picked on next restart.
                    _has_inflight = True

                if _has_inflight:
                    # A report Task is pending, running, or paused.
                    # The PENDING/RUNNING case: it will drive the
                    # parent's lifecycle event → finalize via the
                    # natural path (``_process_event``). The PAUSED
                    # case: it will resume and complete when the
                    # user unpauses, then drive the same natural
                    # finalize path. Either way, deferring lets the
                    # natural path do the work.
                    logger.info(
                        f"bus crash recovery: target="
                        f"{target_id[:8]}... has live task — "
                        f"deferring to natural finalize path, stamping row"
                    )
                    try:
                        await bus.mark_enqueued(watch_id)
                    except Exception as stamp_err:
                        logger.warning(
                            f"bus crash recovery: stamp (defer) "
                            f"failed watch_id={watch_id[:8]}...: "
                            f"{stamp_err}"
                        )
                    continue

                # ─── No in-flight task → finalize directly via the single path ───
                # The previous ``_retrigger_parent_finalize`` did
                # the same logic in a slightly different shape
                # (hardcoded COMPLETED + bus error override). The
                # decision-based approach here mirrors
                # ``_process_event``'s finalize branch: status =
                # COMPLETED unless ``bus.had_parent_error`` is True,
                # in which case ERROR + the bus's
                # ``parent_error_message``. The clear-after-finalize
                # also mirrors ``_process_event`` (Step 1.7) so a
                # revived instance doesn't inherit the sticky
                # error state.
                if _observer is None:
                    logger.warning(
                        f"bus crash recovery: observer not wired on "
                        f"manager; cannot finalize target="
                        f"{target_id[:8]}... (row will be re-picked "
                        f"on next restart once observer is wired)"
                    )
                    continue

                try:
                    _job = await _observer._get_processing_job_for_instance(
                        target_id
                    )
                except Exception as lookup_err:
                    logger.warning(
                        f"bus crash recovery: job lookup failed "
                        f"target={target_id[:8]}...: {lookup_err} "
                        f"(row will be re-picked on next restart)"
                    )
                    continue

                if _job is None:
                    logger.debug(
                        f"bus crash recovery: no PROCESSING job for "
                        f"{target_id[:8]}..., may already be finalized"
                    )
                    try:
                        await bus.mark_enqueued(watch_id)
                    except Exception as stamp_err:
                        logger.warning(
                            f"bus crash recovery: stamp (no-job) "
                            f"failed watch_id={watch_id[:8]}...: "
                            f"{stamp_err}"
                        )
                    continue

                # ─── Conservative "any error → error" rule (same source as ``_process_event``) ───
                # Delegates to the shared helper in
                # ``daemon.services.job_feedback_observer`` so the rule
                # lives in one place. The clear-after-finalize mirrors
                # ``_process_event`` (Step 1.7) so a revived instance
                # doesn't inherit the sticky error state.
                from daemon.services.job_feedback_observer import (
                    _resolve_finalize_status,
                )
                _final_status, _final_error = _resolve_finalize_status(
                    bus, target_id, InstanceStatus.COMPLETED.value
                )

                try:
                    await _observer._finalize_job(
                        _job,
                        target_id,
                        _final_status,
                        error=_final_error,
                    )
                    # Clear the sticky error state so a revived
                    # instance doesn't inherit it — mirrors
                    # ``_process_event`` (Step 1.7).
                    if bus.had_parent_error(target_id):
                        bus.clear_parent_error(target_id)
                except Exception as finalize_err:
                    logger.warning(
                        f"bus crash recovery: _finalize_job failed "
                        f"target={target_id[:8]}...: {finalize_err} "
                        f"(row will be re-picked on next restart)"
                    )
                    # Do NOT stamp — leave the row un-stamped so a
                    # future restart retries. _finalize_job is
                    # idempotent (atomic WHERE status=PROCESSING).
                    continue

                # Finalization dispatched — stamp the row so the
                # next restart does not re-trigger.
                try:
                    await bus.mark_enqueued(watch_id)
                except Exception as stamp_err:
                    logger.warning(
                        f"bus crash recovery: stamp (post-finalize) "
                        f"failed watch_id={watch_id[:8]}...: {stamp_err}"
                    )
        set_dependency_bus(bus)
        app.state._dependency_bus = bus
        logger.info(
            f"DependencyBus started (recovered={len(recovered)} "
            f"FIRED-but-unsent watchers)"
        )
    except Exception as e:
        logger.warning(
            f"Failed to start DependencyBus (continuing without it): {e}"
        )
        set_dependency_bus(None)


async def shutdown_dependency_bus(app) -> None:
    """Stop the DependencyBus and clear the module singleton.

    Called from the lifespan shutdown sequence. Safe to call when the
    bus was never started (``app.state._dependency_bus`` missing) — the
    helper logs at WARNING on failure but never raises, so the rest of
    the shutdown sequence proceeds.
    """
    from daemon.services.dependency_bus import set_dependency_bus

    bus = getattr(app.state, "_dependency_bus", None)
    if bus is not None:
        try:
            await bus.stop()
        except Exception as e:
            logger.warning(f"Error stopping DependencyBus: {e}")
        set_dependency_bus(None)


def _tag_route_classes(app: FastAPI) -> None:
    """Set the D18/v1.4 route-class attributes (T3.8/T3.10 tagging pass).

    Called from ``create_app`` AFTER every registration (middleware
    construction derives the sets from exactly these attributes —
    see ``daemon/auth/route_meta.py``). Everything NOT tagged here is
    oauth2-protected by default (default-deny, AC-23).
    """
    from daemon.auth.route_meta import tag_module_lane, tag_routes_by_path
    from daemon.routers.mcp_kb_keys import tag_keys_router_protected

    # ── PUBLIC (public-probe tag) ───────────────────────────────────
    # Health/app-level ([REQ] §5.1 — FR-22 invariant, exact templates).
    for exact in (
        "/livez",
        "/readyz",
        "/api/health",
        "/api/info",
        "/views/livez",
        # Maintenance canary (§5.1 — boot-e2e dependency; EXEMPT from
        # the Origin guard, likewise EXEMPT from auth).
        "/api/maintenance/checkpoint-cleanup/availability",
        # OD-1 docs trio (absent when docs_enabled=false — no-op then).
        "/docs",
        "/redoc",
        "/openapi.json",
        # SPA shell (§5.1; the asset family is the §5.7 middleware rule,
        # NOT a tagged route — see the D4.7/C1 manifest in create_app).
        "/",
        # Auth-self (§5.3) — EXACT templates only: a /api/auth/* prefix
        # rule would make the reserved /api/auth/admin/* seam PUBLIC,
        # which §5.3 forbids (admin = PROTECTED + auth:admin).
        "/api/auth/login",
        "/api/auth/callback",
        "/api/auth/logout",
        "/api/auth/session",
        "/api/auth/me",
        "/api/auth/refresh",
    ):
        tag_routes_by_path(app, exact_path=exact)

    # ── MODULE-LANE (v1.4 / D19) ────────────────────────────────────
    # Webhook ingest — X-Webhook-Secret is the SOLE credential
    # (webhooks.py guard); OAuth2 never gates it and is never accepted
    # as a webhook credential (FR-40).
    tag_routes_by_path(app, path_prefix="/api/webhooks", module_lane=True)
    # MCP-KB mounts — tagged EXPLICITLY (Mounts DO traverse the parent
    # middleware, D1; the classifier must classify them). Own-key
    # enforcement is the module's (T3.11 KbKeyGuardApp).
    tag_routes_by_path(app, exact_path="/api/mcp/kb", module_lane=True)
    tag_routes_by_path(app, exact_path="/api/mcp/kb/sse", module_lane=True)
    # remote-hands center gateway (2026-10-22) — the WebSocket route the
    # controlled machines dial OUT to (SPEC.md v0.1). MODULE-LANE: the
    # credential is the module's OWN bearer enrollment token on the
    # upgrade request (§3.1 / §4.1), NOT an OAuth2 token. Without this
    # tag the OAuth2 middleware would own the request, see the
    # enrollment bearer, and reject it with a 401 — and the machine
    # would re-enroll forever.
    #
    # TAGGED BY ROUTE IDENTITY (the route NAME), NOT BY A PATH PREFIX:
    # the path is configurable (``MCPS_GATEWAY_PATH``), and a prefix
    # match with an empty prefix would match EVERY route in the app.
    # The route is only REGISTERED when ``MCPS_GATEWAY_ENABLED`` is ON,
    # so this loop is a no-op when the gateway is off.
    for _ws_route in app.routes:
        if getattr(_ws_route, "name", None) == "mcp_gateway_ws":
            tag_module_lane(_ws_route)

    # ── PROTECTED (explicit tag) ────────────────────────────────────
    # /api/mcp/kb/keys — OAuth2 human lane (T3.12): the explicit tag
    # puts its templates BEFORE the prefixing module-lane Mount in the
    # middleware's ordered resolution (Starlette first-match mirror).
    tag_keys_router_protected(app)

    logger.info("[Auth] route classes tagged (public/module-lane/protected)")


# ── Response compression (cpu-throughput-arc2 L1 row #2b) ─────────────
#
# WHY NOT THE STOCK ``starlette.middleware.gzip.GZipMiddleware``
# (VERIFIED against the SHIPPED starlette 0.52.1, read in the worktree
# venv, not from docs):
#
#   * 0.52.1 DOES exclude ``text/event-stream`` by default
#     (``DEFAULT_EXCLUDED_CONTENT_TYPES``), so the SSE lane survives —
#     but its exclusion list is exactly that ONE entry. It compresses
#     every other content type above ``minimum_size``, including
#     ``application/octet-stream``, ``image/*``, ``video/*`` (the
#     ``/views`` media + mermaid-asset lanes and the vscode proxy's
#     byte-faithful pass-through) — the opposite of this module's
#     fence, and a live CPU regression on exactly the media lanes.
#   * its default ``compresslevel=9``. Measured on a 2.6 MB instances
#     payload: level 9 = 98.4 ms / 46.2x, level 1 = 6.2 ms / 31.1x —
#     the same ~31-46x ratio class for 1/16th of the on-loop CPU. On a
#     CPU-reduction commission, level 9 would be a regression.
#   * it compresses STREAMING bodies chunk-by-chunk through a shared
#     ``gzip.GzipFile``, whose internal zlib buffer holds sub-64 KB
#     chunks — i.e. an unbounded-buffering hazard for any
#     ``StreamingResponse`` whose content type is not
#     ``text/event-stream`` (e.g. the vscode byte-faithful pass-through
#     and SPA asset streaming, both ``more_body=True``).
#
# So this module ships a FILTERED equivalent: stock's responder pattern
# (hold ``http.response.start`` until the first body message, decide
# then) plus an ALLOWLIST and a streaming guard. Everything it declines
# to touch is forwarded byte-identically: no header mutation, no
# buffering, no added latency.
#
# Contract pinned by ``tests/unit/test_gzip_middleware.py``:
#   * compressed ONLY when: client accepts gzip AND the method is not
#     HEAD AND content type is ``application/json`` /
#     ``application/<x>+json`` / ``text/*`` (minus ``text/event-stream``)
#     AND no ``Content-Encoding`` is already present AND no ``ETag`` is
#     present AND the response is single-shot (``more_body``
#     absent/False) AND the body is >= ``minimum_size`` AND gzip
#     actually shrinks it.
#   * identity (wire bytes untouched) for: small bodies, streaming /
#     chunked responses, SSE, binary/media, already-encoded responses,
#     ETag-bearing responses, HEAD, and clients that did not offer gzip.
#   * ``Vary: Accept-Encoding`` is added only when we compress
#     (mirrors the stock behaviour; keeps the identity wire shape of
#     every existing pin identical).
#
# ``minimum_size`` is MEASURED, not the stock 500: at level 1 the gzip
# cost is ~0.1-0.2 ms of on-loop CPU for a 2-8 KB body while the ratio
# only becomes interesting above ~8 KB (measured 19x at 8 KB, 28x at
# 14 KB, 66x at 109 KB, 87x at 436 KB, 105x at 1.7 MB). Below 8 KB the
# absolute wire saving is < 8 KB — noise next to HTTP framing — so
# small poll/heartbeat JSON stays byte-identical and costs zero extra
# CPU. The routes this row targets are 60-320x above the threshold
# (``/api/instances`` ~2.6 MB, ``/openapi.json`` ~513 KB, ``/metrics``).
GZIP_RESPONSE_MINIMUM_SIZE = 8192
GZIP_RESPONSE_COMPRESS_LEVEL = 1
# Content types we are willing to compress. Prefix match; the
# ``text/event-stream`` exclusion is applied first so SSE always wins.
_GZIP_COMPRESSIBLE_PREFIXES: tuple[str, ...] = (
    "application/json",
    "text/",
)
_GZIP_COMPRESSIBLE_SUFFIXES: tuple[str, ...] = ("+json",)
_GZIP_EXCLUDED_PREFIXES: tuple[str, ...] = ("text/event-stream",)


class ResponseGzipMiddleware:
    """Allowlisted response gzip (see the module comment above).

    ASGI middleware. Per-request state lives in a fresh responder
    object, never on ``self`` — a middleware instance is shared by every
    concurrent request.
    """

    def __init__(
        self,
        app,
        minimum_size: int = GZIP_RESPONSE_MINIMUM_SIZE,
        compresslevel: int = GZIP_RESPONSE_COMPRESS_LEVEL,
    ):
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            # websocket / lifespan: never touched.
            await self.app(scope, receive, send)
            return

        # HEAD keeps the identity header shape: RFC 9110 lets a HEAD
        # response carry the GET headers, but every HEAD pin in this
        # repo pairs ``Content-Length`` with the IDENTITY body size
        # (e.g. ``tests/unit/routers/test_live_views_media.py``) — a
        # compressed Content-Length on a bodiless response is a trap
        # worth one line to avoid.
        accepts_gzip = scope.get("method", "").upper() != "HEAD" and (
            _accepts_gzip(Headers(scope=scope).get("accept-encoding", ""))
        )
        responder = _ResponseGzipResponder(
            self.app,
            minimum_size=self.minimum_size,
            compresslevel=self.compresslevel,
            accepts_gzip=accepts_gzip,
        )
        await responder(scope, receive, send)


def _accepts_gzip(value: str) -> bool:
    """Does ``Accept-Encoding`` actually permit gzip?

    Stricter than stock starlette 0.52.1 (which does a bare
    ``"gzip" in value`` substring test): an explicit ``gzip;q=0`` is a
    REFUSAL and must be honoured, and a bare ``*`` covers gzip. An
    unparsable ``q`` degrades to ``q=1`` for that token.
    """
    lowered = (value or "").lower()
    if not lowered:
        return False
    wildcard_ok: bool | None = None
    for part in lowered.split(","):
        token, _, params = part.partition(";")
        token = token.strip()
        q = 1.0
        for param in params.split(";"):
            name, _, raw = param.partition("=")
            if name.strip() == "q":
                try:
                    q = float(raw.strip())
                except ValueError:
                    q = 1.0
        if token == "gzip":
            return q > 0
        if token == "*":
            wildcard_ok = q > 0
    return bool(wildcard_ok)


class _ResponseGzipResponder:
    """One request's decision state."""

    def __init__(self, app, *, minimum_size: int, compresslevel: int, accepts_gzip: bool):
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel
        self.accepts_gzip = accepts_gzip
        self.send = None
        # ``start`` is held only while the body's size is still unknown
        # (compressible content type + gzip offered).
        self.start_message: dict | None = None
        self.decided = False

    async def __call__(self, scope, receive, send):
        self.send = send
        await self.app(scope, receive, self._send)

    # -- helpers -----------------------------------------------------
    @staticmethod
    def _content_type(headers) -> str:
        return headers.get("content-type", "").split(";")[0].strip().lower()

    def _is_compressible_type(self, content_type: str) -> bool:
        if not content_type:
            return False
        if content_type.startswith(_GZIP_EXCLUDED_PREFIXES):
            return False
        if content_type.startswith(_GZIP_COMPRESSIBLE_PREFIXES):
            return True
        return content_type.endswith(_GZIP_COMPRESSIBLE_SUFFIXES)

    def _should_consider(self, message: dict) -> bool:
        """Should the start message be held to inspect the first body?"""
        if not self.accepts_gzip:
            return False
        headers = Headers(raw=message["headers"])
        if "content-encoding" in headers:
            # Already encoded upstream (e.g. the vscode proxy's
            # pass-through) — never double-compress.
            return False
        if "etag" in headers:
            # VALIDATOR SAFETY (RFC 9110 §8.8.3.2): a strong ETag must
            # identify ONE representation's bytes. Serving a gzip and an
            # identity body under the same strong ETag is a validator
            # lie; the nginx-style cure is to weaken or drop the tag, and
            # the zero-risk cure here is to leave cached/conditional
            # surfaces alone. That means the live-view text/html wrapper
            # pages and the mermaid asset, plus EVERY ``FileResponse``
            # (starlette sets ``etag``/``last-modified`` unconditionally,
            # so SPA asset serving is excluded too — and it is streaming
            # anyway). The CPU targets of this row (/api/instances,
            # /openapi.json, /api/metrics) carry no validator.
            return False
        return self._is_compressible_type(self._content_type(headers))

    # -- ASGI send interception --------------------------------------
    async def _send(self, message):
        message_type = message["type"]

        if message_type == "http.response.start":
            if not self._should_consider(message):
                # Not a candidate: forward the headers NOW so streaming
                # responses (SSE included) never gain a header delay.
                await self.send(message)
                self.decided = True
                return
            # Candidate: hold the headers until we see the first body
            # chunk — its size and ``more_body`` decide the outcome.
            self.start_message = message
            return

        if (
            message_type == "http.response.body"
            and not self.decided
            and self.start_message is not None
        ):
            self.decided = True
            body = message.get("body", b"")
            more_body = message.get("more_body", False)
            if more_body or len(body) < self.minimum_size:
                # Streaming or small: byte-identical identity.
                await self.send(self.start_message)
                await self.send(message)
                return

            compressed = gzip.compress(
                body, self.compresslevel, mtime=0
            )
            if len(compressed) >= len(body):
                # Incompressible: sending the identity bytes is smaller
                # (and avoids a pointless Content-Encoding).
                await self.send(self.start_message)
                await self.send(message)
                return

            headers = MutableHeaders(raw=self.start_message["headers"])
            headers["Content-Encoding"] = "gzip"
            headers["Content-Length"] = str(len(compressed))
            headers.add_vary_header("Accept-Encoding")
            message["body"] = compressed
            await self.send(self.start_message)
            await self.send(message)
            return

        # Any other message type (pathsend / a start that was already
        # forwarded) passes through untouched. If a held start is still
        # pending — a response that never sent a body message — flush it
        # so the client is not left hanging.
        if self.start_message is not None and not self.decided:
            self.decided = True
            await self.send(self.start_message)
            self.start_message = None
        await self.send(message)


def create_app(auth_config: "AuthConfig | None" = None) -> FastAPI:
    """Create and configure the FastAPI application.

    OAuth2 auth Phase 3 (T3.7): the optional ``auth_config`` kwarg is
    the test/DI seam — ``None`` (production) loads the real config via
    ``load_config()``. When ``auth.enabled`` is TRUE the app gains:
    the fourth (outermost) ``AuthMiddleware`` (D3.1/D3.2), the five
    public auth routes (T3.6), the OAuth2-gated ``/api/mcp/kb/keys``
    CRUD (T3.12), docs kill-switch (OD-1), and CORS origin tightening
    when ``auth.allowed_origins`` is set. When FALSE: NONE of that —
    the middleware list and route table are byte-identical to the
    pre-build app (G3.2 / FR-2 / D3.2 not-registered).

    Route-class tagging (T3.8/T3.10 — D18/D3.3 v1.4): the protection
    matrix is EXECUTED by the middleware's derived sets, which read the
    route attributes set here. The D4.7/C1 router-scope manifest with
    the class column:

        ┌────────────────────────────┬──────────────────────────────┐
        │ family (api_router mount)  │ class                        │
        ├────────────────────────────┼──────────────────────────────┤
        │ /api/auth/{login,callback, │ PUBLIC (public-probe tag,    │
        │   logout,session,me}       │ exact templates — NOT a      │
        │                            │ /api/auth/* prefix: the      │
        │                            │ reserved /api/auth/admin/*   │
        │                            │ seam stays protected §5.3)   │
        │ /api/webhooks/*            │ MODULE-LANE (module guard =  │
        │                            │ X-Webhook-Secret is the SOLE │
        │                            │ credential — D19; OAuth2     │
        │                            │ never gates it, FR-40)       │
        │ /api/mcp/kb, /api/mcp/kb/  │ MODULE-LANE (explicit Mount  │
        │   sse   [Mounts]           │ tags — Mounts DO traverse    │
        │                            │ parent middleware, D1; own   │
        │                            │ keys per T3.11)              │
        │ /api/mcp/kb/keys[/...]     │ PROTECTED (explicit tag —    │
        │  [T3.12]                   │ beats the module-lane Mount  │
        │                            │ prefix at ordered resolution)│
        │ /livez /readyz /api/health │ PUBLIC (public-probe tags —  │
        │ /api/info /views/livez     │ the FR-22 health invariant)  │
        │ /api/maintenance/.../      │ PUBLIC (boot-e2e canary)     │
        │   availability             │                              │
        │ /docs /redoc /openapi.json │ PUBLIC (OD-1 kill-switch:    │
        │                            │ routes ABSENT when           │
        │                            │ docs_enabled=false)          │
        │ / + /{path:path} assets    │ PUBLIC-ASSETS via the §5.7   │
        │  [SPA]                     │ middleware rule (NOT derived │
        │                            │ from the catch-all template  │
        │                            │ — that would default-ALLOW   │
        │                            │ smuggle, AC-23)              │
        │ ALL other api_router       │ PROTECTED (untagged default- │
        │ families (30) + /views/*   │ deny — D18; scope decorators │
        │ + maintenance siblings     │ begin in P4 per D3.7)        │
        └────────────────────────────┴──────────────────────────────┘
    """
    # Auth config: load when not injected (production path). Fail-closed:
    # an unreadable config LOUDLY breaks app construction rather than
    # silently constructing an auth-less app (a silent OFF here would be
    # an auth-bypass footgun).
    if auth_config is None:
        from daemon.config import load_config

        auth_config = load_config().auth
    auth_enabled = bool(auth_config.enabled)

    # OD-1: docs kill-switch — routes absent (404) when flipped off.
    # OFF-state (auth disabled) keeps FastAPI defaults verbatim.
    docs_kwargs: dict = {}
    if auth_enabled and not auth_config.docs_enabled:
        docs_kwargs = {"docs_url": None, "redoc_url": None, "openapi_url": None}

    app = FastAPI(
        title="Ensemble Daemon",
        version=__version__,
        lifespan=lifespan,
        **docs_kwargs,
    )

    logger.info(f"Starting Ensemble v{__version__}")

    # Create API router with /api prefix
    api_router = APIRouter(prefix="/api")
    
    # Selective access log middleware - logs only paths we want to see
    class SelectiveAccessLogMiddleware:
        """Middleware that controls access logging via custom logic."""

        # Exact paths to HIDE (exclude from logging)
        HIDE_PATTERNS = [
            "/api/instances",
            "/livez",
            "/readyz",
        ]

        # Exact (method, path) pairs to HIDE (exclude from logging)
        HIDE_METHOD_PATH = [
            ("GET", "/api/jobs"),
        ]

        # Exact paths to HIDE on success (2xx/3xx) only — error responses
        # (4xx/5xx) still log so polling failures stay visible.
        # Frontend queue-status badge polls these endpoints at high
        # frequency; success traffic is pure noise in the access log.
        HIDE_PATTERNS_SUCCESS_ONLY = [
            "/api/missions",
            "/api/queues/defer-blocked",
        ]

        # NOTE (log-noise-hygiene): the former ANSI color machinery
        # (RESET/BOLD/COLORS/status_color) is GONE — both log surfaces
        # (console + ensemble.log) are plain text now, and the line is
        # DEBUG (FE polling must not flood the LCD; ensemble.log keeps
        # it at DEBUG).

        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            method = scope.get("method", "")
            path = scope.get("path", "")
            client = scope.get("client")
            client_addr = f"{client[0]}:{client[1]}" if client else "unknown"

            status_code = 200

            async def custom_send(message):
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                await send(message)

            await self.app(scope, receive, custom_send)

            if (
                path in self.HIDE_PATTERNS
                or (method, path) in self.HIDE_METHOD_PATH
                or (
                    path in self.HIDE_PATTERNS_SUCCESS_ONLY
                    and 200 <= status_code < 400
                )
            ):
                return

            log_msg = f"{client_addr} {method} {path} {status_code}"
            logger.debug(log_msg)

    # Add CORS
    # OAuth2 Phase 3 (T3.7 / D15 / OOS-5): when auth is ON and the
    # operator set explicit origins, they REPLACE the wildcard+credentials
    # posture. When auth is OFF (or origins unset) the pre-build posture
    # below is preserved VERBATIM (no CORS hardening in this build).
    cors_kwargs: dict = {}
    if auth_enabled and auth_config.allowed_origins:
        cors_kwargs = {
            "allow_origins": list(auth_config.allowed_origins),
        }
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_kwargs.get("allow_origins", ["*"]),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # cpu-throughput-arc2 L1 #2b — response compression, registered
    # immediately AFTER CORS so LIFO execution order is
    # route → CORS → ResponseGzip: compression sits INSIDE the CORS
    # decoration, so the CORS headers are already on the response when
    # gzip decides (they are untouched; gzip only adds
    # Content-Encoding/Content-Length/Vary) and an OPTIONS preflight
    # (which CORS answers itself, tiny body) is never compressed.
    # Filtered allowlist + streaming guard — see the class/comment
    # block above for the measured 0.52.1 findings.
    app.add_middleware(
        ResponseGzipMiddleware,
        minimum_size=GZIP_RESPONSE_MINIMUM_SIZE,
        compresslevel=GZIP_RESPONSE_COMPRESS_LEVEL,
    )

    # Add selective access log middleware
    app.add_middleware(SelectiveAccessLogMiddleware)

    # Phase 2 / Host-capture for the live-view URL mint.
    # Registered LAST so it sees the headers as the client
    # sent them (BEFORE any CORS / access-log middlewares
    # mutate the request); the recorder is pass-through and
    # does not modify the request, so registration order has
    # no functional impact — ordering for clarity.
    app.add_middleware(HostCaptureMiddleware)

    # OAuth2 auth Phase 3 (T3.5/T3.7 / D3.1): FOURTH registration — LIFO
    # makes AuthMiddleware run OUTERMOST (execution order: Auth →
    # HostCapture → SelectiveAccessLog → CORS), so a rejected request
    # 401s/302s BEFORE CORS mutates headers (D4 binding rule 2) and the
    # public-path decision precedes everything (zero-I/O fast path).
    # D3.2: auth OFF ⇒ this call is SKIPPED — not-registered, never
    # registered-as-passthrough.
    if auth_enabled:
        from daemon.middleware.auth import AuthMiddleware

        app.add_middleware(AuthMiddleware, auth_config=auth_config)
        # The canonical AuthConfig object for the request path (routes +
        # middleware read app.state.auth_config; the lifespan populates
        # the D3.5 tier-2 fallback and rebinds the SAME object).
        app.state.auth_config = auth_config

    # Global exception handler
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=str(exc)
            ).model_dump()
        )

    # Health check endpoint
    @api_router.get("/health", response_model=HealthResponse)
    async def health_check(request: Request):
        """Health check endpoint.

        Reports active database backend, whether PostgreSQL env vars are
        configured, and whether a SQLite→PostgreSQL migration can currently
        start. The ``ensemble_config`` and ``migration_worker`` are read
        from ``app.state`` once the lifespan wires them up; until then the
        new fields are ``None``.
        """
        start_time = getattr(request.app.state, 'start_time', None)
        ensemble_config = getattr(request.app.state, 'ensemble_config', None)
        migration_worker = getattr(request.app.state, 'migration_worker', None)

        # Derive migration availability from the worker if it's been wired
        # up. ``is_migration_available()`` is a pure read of
        # ``manager.engine.url`` + ``ensemble_config`` + env vars, so it's
        # safe to call on every health-check request.
        migration_available: bool | None = None
        if migration_worker is not None:
            try:
                migration_available = bool(
                    migration_worker.is_migration_available().get("can_migrate")
                )
            except Exception:
                logger.debug("Health check: migration availability probe failed", exc_info=True)
                migration_available = None

        return HealthResponse(
            status="healthy",
            uptime_seconds=time.time() - start_time if start_time else 0,
            version=__version__,
            current_database=ensemble_config.database if ensemble_config is not None else None,
            postgres_env_available=(
                ensemble_config.postgres_env_available
                if ensemble_config is not None else None
            ),
            migration_available=migration_available,
        )

    # Project info endpoint
    @api_router.get("/info")
    async def get_info():
        """Get basic project information."""
        return {
            "name": "agents-ensemble",
            "version": __version__,
            "description": "Multi-Agent AI Daemon with LangGraph",
        }

    # Include routers - order matters for route matching.
    # Prefix-distinction invariant: /api/agents and
    # /api/custom-agents are DISTINCT prefixes; keep
    # custom_agents_router mounted BEFORE any future
    # /api/agents/* additions so it cannot be silently
    # shadowed by a more-specific later route.
    # F1 (overnight 2026-10-14): mounted UNCONDITIONALLY — every
    # endpoint carries @require_scope (prompts:read|write reuse —
    # no new scope minted) AND the inline _require_auth_on 503
    # AUTH_NOT_CONFIGURED gate, so auth-OFF stays fail-closed
    # (the prompts-family T5/D3 posture). Scope pin lives in the
    # scope manifest cage (tests/unit/test_router_scope_manifest.py);
    # registration census pin lives in
    # tests/integration/test_router_class_manifest.py.
    api_router.include_router(agents_router)        # /api/agents
    api_router.include_router(custom_agents_router) # /api/custom-agents (Phase C: R-A1/A2 lifecycle)
    api_router.include_router(instances_router)      # /api/instances
    api_router.include_router(messages_router)      # /api/instances/{id}/messages, /api/instances/{id}/events
    api_router.include_router(sources_router)       # /api/sources
    api_router.include_router(mappings_router)      # /api/sources/{id}/mappings
    api_router.include_router(schedules_router)     # /api/schedules
    api_router.include_router(webhooks_router)      # /api/webhooks
    api_router.include_router(jobs_router)          # /api/jobs
    api_router.include_router(work_router)          # /api/work  (Phase 4: virtual job mgmt)
    api_router.include_router(missions_router)      # /api/missions (M4-i pull-forward: mission read projection)
    api_router.include_router(projects_router)      # /api/projects
    api_router.include_router(queues_router)        # /api/queues
    api_router.include_router(system_queues_router) # /api/queues (defer-blocked §8.5)
    api_router.include_router(skills_router)        # /api/skills (Phase 6: skill management REST API)
    api_router.include_router(dlq_router)           # /api/dlq
    api_router.include_router(mcp_servers_router)    # /api/mcp-servers
    api_router.include_router(notifications_router)   # /api/notifications
    api_router.include_router(migration_router)       # /api/migration
    api_router.include_router(database_router)        # /api/database
    api_router.include_router(settings_router)       # /api/settings (Phase 1: user language preference)
    api_router.include_router(snapshots_router)        # /api/snapshots (snapshot-uiux v1: read-only list/detail/metrics)
    api_router.include_router(resources_router)         # /api/resources (resource-cost-control P1: live + history + self-cost)
    api_router.include_router(skill_bank_router)        # /api/skill-bank (Skill Bank CRUD)
    api_router.include_router(blueprints_router)        # /api/projects/{project_id}/blueprints (Project Blueprints CRUD)
    api_router.include_router(workspace_router)         # /api/workspace (Phase 1: workspace viewer)
    api_router.include_router(recovery_router)          # /api/recovery (Phase 2: pause-report-recovery crash-recovery endpoint)
    # Section 1: Maintenance Console checkpoint-cleanup surface.
    # Registered alongside the other modular routers BEFORE the SPA
    # catch-all (``/api_tmp_images`` block at :2724 follows the same
    # pattern). The Origin guard (AM-1) is the FIRST check on
    # endpoints 2–5; ``/availability`` is exempt — see
    # ``daemon/routers/maintenance.py``.
    api_router.include_router(maintenance_router)        # /api/maintenance (Section 1)
    # wedge-capture (2026-10-22) — the capture evidence store. The
    # family is declared in BOTH router manifest cages (the class
    # cage in tests/integration/test_router_class_manifest.py and the
    # scope cage in tests/unit/test_router_scope_manifest.py) — an
    # undeclared mount fails both loudly.
    api_router.include_router(wedge_capture_router)      # /api/wedge-captures
    # The daemon's metric surface (checkpoint read-path plan,
    # Track-1 item 4) — ONE endpoint rendering the existing
    # metric registry as Prometheus text-exposition. Untagged ⇒
    # OAuth2-protected by default (auth ON); the family is declared
    # in the router manifest cages (class + scope).
    api_router.include_router(metrics_router)           # /api/metrics
    # nest-reports (nest-anomaly-report lane, 2026-11-05) — the anomaly
    # DOMAIN route (``/api/nest-reports/clusters`` +
    # ``/api/nest-reports/clusters/{cluster_id}``).  It is a DOMAIN
    # route, NOT a second metrics query path: the central metrics door
    # stays FROZEN at its three series-shaped routes.  The gate is
    # IDENTICAL to the door's (the same any-of scope set
    # ``maintenance:read|metrics:read`` + the fail-closed 503
    # AUTH_NOT_CONFIGURED gate before any read).
    #
    # Mounted HERE — inside ``api_router``, BEFORE the SPA catch-all
    # (the catch-all only fires for unmatched paths; the prefix
    # /api/nest-reports is owned by this router).  The ``metrics_router``
    # include above is the placement precedent.
    api_router.include_router(nest_reports_router)      # /api/nest-reports
    # agent group chat P6 — the ROOM READ surface the observability
    # modal rides: /api/instances/{id}/rooms + /api/rooms/{id}/messages.
    # Mounted HERE (inside api_router, BEFORE the SPA catch-all) — the
    # same placement precedent as the nest-reports door above.
    api_router.include_router(rooms_router)             # /api/rooms/*
    # tool-usage-metrics-p1 (ENSEMBLE-37 Phase 1): the read-only ledger
    # door (GET /api/tool-usage/summary + /daily). Mounted HERE inside
    # api_router, BEFORE the SPA catch-all — the metrics/nest-reports
    # domain-route placement precedent. Fail-closed auth posture + the
    # any-of read scope set replicate the metrics door verbatim.
    api_router.include_router(tool_usage_router)        # /api/tool-usage
    # Central Maintenance System (BR-17): the READ-ONLY run-list door
    # (GET/HEAD /api/maintenance-reports).  Mounted HERE — inside
    # api_router, BEFORE the SPA catch-all — the tool-usage door's
    # placement precedent.  The door carries the EXISTING
    # ``maintenance:read`` scope (no new scope is minted) and the
    # fail-closed auth-OFF gate; it exposes NO write verb.
    api_router.include_router(maintenance_reports_router)  # /api/maintenance-reports
    # Phase 3 / plane-integration-revival — POST /api/plane/sync/{project_id}.
    # The router is mounted BEFORE the SPA catch-all (the catch-all
    # only fires for unmatched paths; the prefix /api/plane is owned
    # by this router). Wired immediately after recovery_router to
    # group Phase-3 features together — see plane.py for the retry
    # endpoint contract.
    api_router.include_router(plane_router)             # /api/plane (Phase 3: manual re-sync trigger)
    # Phase 1 / clipboard-image-chat — /api/tmp_images. Registered
    # here (inside ``api_router`` which is mounted via
    # ``app.include_router(api_router)`` BEFORE the SPA catch-all
    # at daemon/api.py:2612). Starlette first-match-wins would
    # otherwise send ``GET /api/tmp_images/<id>`` to the
    # index.html fallback (architect phase1-plan.md risk #1).
    api_router.include_router(tmp_images_router)       # /api/tmp_images

    # Phase B / agent-prompt-immutability T5 + T6: the 15-endpoint
    # prompt-version REST family (per phaseB-plan.md addendum S4
    # canonical 12-endpoint family + the 3 USER-DIRECTIVE-#2 deltas
    # 2026-10-14 — PATCH/DELETE /versions/{id}, GET /pending-count).
    # Mounted UNCONDITIONALLY — the per-endpoint
    # guard (T5/D3) returns 503 AUTH_NOT_CONFIGURED when auth is OFF,
    # so the router stays registered even when auth is disabled (the
    # routes still exist for dev tooling / OpenAPI generation). Scope
    # pin (prompts:{read,submit,approve,audit,write}) lives in the
    # scope manifest cage (tests/unit/test_router_scope_manifest.py);
    # registration census pin lives in
    # tests/integration/test_router_class_manifest.py. Mounted here
    # — BEFORE the SPA catch-all (api.py:3641) so Starlette
    # first-match-wins resolves /api/prompts/* to this router.
    api_router.include_router(prompts_router)         # /api/prompts (Phase B T5)
    api_router.include_router(memoir_router)          # /api/memoir/persona (Phase 5: JEV persona approval)

    # Engine Arc Phase 6 (P6-prepared, landed by P4): observability door.
    # Read-only /api/engine/* surface — three GETs, no mutating verb
    # (D6.8). Mounted inside api_router BEFORE the SPA catch-all (F-15)
    # so Starlette first-match-wins resolves /api/engine/* to this router.
    # The adapter is assembled in the P4 lifespan wiring block
    # (app.state.engine_observability). F-15 + F-5 anchors untouched.
    from daemon.routers.engine import router as engine_router

    api_router.include_router(engine_router)          # /api/engine/*

    # OAuth2 Phase 3 (T3.12 / FR-41): the MCP-KB key-management CRUD —
    # the ONE new OAuth2-human-lane family (§5.6: 30 legacy + 1 new).
    # Registered ONLY when auth is ON (untouched OFF-state route table,
    # G3.2). Registered inside api_router BEFORE the KB Mounts below so
    # Starlette first-match-wins resolves /api/mcp/kb/keys to this
    # router, and the middleware's ordered tagged-resolution classes it
    # PROTECTED (its templates precede the module-lane Mounts).
    if auth_enabled:
        from daemon.routers.mcp_kb_keys import router as mcp_kb_keys_router

        api_router.include_router(mcp_kb_keys_router)  # /api/mcp/kb/keys (OAuth2 human lane)

    # OAuth2 Phase 3 (T3.6): the auth-self router (login/callback/
    # logout+alias/me) — all PUBLIC per §5.3.
    if auth_enabled:
        from daemon.routers.auth import router as auth_router

        api_router.include_router(auth_router)         # /api/auth/*

    # remote-hands center gateway (2026-10-22) — the Phase C READ
    # surface (the OAuth API lane): the machine roster, the live
    # sessions and the remote-command audit tail.
    #
    # REGISTERED UNCONDITIONALLY — the read endpoints are ordinary
    # /api read routers (the dominant convention: 32 of the 35
    # api_router mounts are unconditional; the other 3 are 2
    # auth-ON-gated families + 1 gateway-flag-gated WebSocket mount),
    # and a browser page needs a STABLE contract: with the gateway OFF
    # the payloads degrade to EMPTY lists and ``gateway_enabled: false``
    # instead of a 404 the page cannot interpret. The kill switch
    # (``MCPS_GATEWAY_ENABLED``) still governs the TRANSPORT — the
    # WebSocket route below is not registered at all while it is off,
    # and the agent tools refuse with a typed error. The read surface
    # only REPORTS the state of the center; it never drives it.
    #
    # The OAuth2 middleware owns these routes (the same lane as every
    # other /api family) and each one carries the ``mcp:read`` scope.
    api_router.include_router(mcps_gateway_read_router)  # /api/mcps-gateway/{machines,sessions,audit}

    # remote-hands center gateway (2026-10-22) — the WebSocket route the
    # controlled machines dial OUT to (SPEC.md v0.1).
    #
    # THE KILL SWITCH IS DEFAULT OFF AND THE ROUTE IS NOT REGISTERED AT
    # ALL WHEN IT IS OFF: with ``MCPS_GATEWAY_ENABLED`` unset the daemon
    # answers 404 on the path — the route does not exist, it is not
    # "registered but rejecting". This mirrors the conditional
    # registration precedent of the auth router pair above (the
    # ``if auth_enabled:`` include) — the same shape, a different
    # switch.
    #
    # The path is configurable (``MCPS_GATEWAY_PATH``); the default
    # ``/api/mcps-gateway/ws`` lives under the ``/api`` namespace, so the
    # router is mounted inside ``api_router`` (whose prefix is ``/api``).
    # A path outside ``/api`` is mounted at the app level instead.
    gateway_config = load_gateway_config()
    mcp_gateway_router = None
    mcp_gateway_under_api = True
    if gateway_config.enabled:
        from daemon.routers.mcps_gateway import build_mcps_gateway_router

        mcp_gateway_router, mcp_gateway_under_api = build_mcps_gateway_router(
            path=gateway_config.path
        )
        if mcp_gateway_under_api:
            api_router.include_router(mcp_gateway_router)  # /api/mcps-gateway/ws
        logger.info(
            "remote-hands gateway route registered at %s "
            "(heartbeat interval=%dms, dead detect=%dms, tokens=%d, "
            "allowed machines=%d)",
            gateway_config.path,
            gateway_config.heartbeat_interval_ms,
            gateway_config.client_dead_detect_ms,
            len(gateway_config.tokens),
            len(gateway_config.allowed_machines),
        )
    else:
        logger.info(
            "remote-hands gateway is DISABLED (MCPS_GATEWAY_ENABLED) — the "
            "route %s is not registered",
            gateway_config.path,
        )

    app.include_router(api_router)

    # A gateway path OUTSIDE the /api namespace is mounted at the app
    # level (the api_router owns the /api prefix). The mount happens
    # HERE — after ``app.include_router(api_router)`` and BEFORE the SPA
    # catch-all below — so Starlette first-match-wins resolves the
    # WebSocket path to this router and never to the index.html
    # fallback.
    if mcp_gateway_router is not None and not mcp_gateway_under_api:
        app.include_router(mcp_gateway_router)

    # --- MCP KB server mounts (MUST be before catch-all SPA route) ---
    # Initialize KB MCP server first (creates FastMCP and session manager)
    kb_mcp = create_kb_mcp_server()
    # Mount SSE and StreamableHTTP apps.
    # OAuth2 Phase 3 (T3.11 / D20a): each mount sits behind the MODULE-
    # OWNED key guard (KbKeyGuardApp — pass-through while the key store
    # is empty, the pre-existing fully-open posture). The guard runs in
    # BOTH auth states (FR-42 module-lane independence) and is invisible
    # to the OAuth2 middleware (module-lane pass-through, FR-39).
    from daemon.mcp.kb_keys import KbKeyGuardApp

    app.mount("/api/mcp/kb/sse", KbKeyGuardApp(get_kb_mcp_sse_app("/api/mcp/kb/sse")))
    app.mount("/api/mcp/kb", KbKeyGuardApp(get_kb_mcp_http_app()))

    # UI serving endpoints (production)
    @app.get("/")
    async def serve_ui():
        """Serve the frontend UI."""
        index_path = FRONTEND_DIST / "index.html"
        if index_path.exists():
            return FileResponse(str(index_path))
        return JSONResponse(
            status_code=404,
            content={"error": "UI not built. Run 'npm run build' in frontend directory."}
        )

    # ─────────────────────────────────────────────────────────────
    # Health probes (Auto-Restart Phase 1, ADR-002/003). Mounted at
    # the app root — NOT under /api — so supervisor/launcher probes
    # hit http://host:PORT/livez and /readyz directly. Registered
    # BEFORE the SPA catch-all below so the path router resolves
    # them instead of falling through to index.html.
    # ─────────────────────────────────────────────────────────────
    @app.get("/livez", response_model=LivezResponse)
    async def liveness_probe(request: Request):
        """Liveness probe: does the event loop answer?

        Trivial process-alive check — zero database access, zero
        component checks. Restart policy input ONLY (ADR-002):
        restart on liveness failure; readiness failures never
        restart.
        """
        start_time = getattr(request.app.state, 'start_time', None)
        return LivezResponse(
            status="alive",
            uptime_seconds=time.time() - start_time if start_time else 0,
            version=__version__,
        )

    @app.get("/readyz", response_model=ReadyzResponse)
    async def readiness_probe(request: Request):
        """Readiness probe: serve the cached composite.

        O(1) memory read of ``app.state.readiness_composite`` — zero
        database access per request; the background refresher
        (``_periodic_readiness_refresh_loop``) is the sole DB toucher.
        200 when ready, 503 + Retry-After when degraded. ``draining``
        is a reserved Phase-4 drain-controller field (always false in
        Phase 1).
        """
        composite: ReadinessComposite | None = getattr(
            request.app.state, "readiness_composite", None
        )
        if composite is None:
            # No composite yet (lifespan refresher hasn't ticked, or
            # this app runs without the full lifespan — e.g. probe
            # tests with a mocked manager). Fail closed: not ready
            # until a computed composite exists.
            # OAuth2 auth advisory sub-field (P3 T3.9): present when the
            # lifespan built the AuthService (auth ON), absent otherwise
            # (OFF-state body byte-identical). Advisory only — the 503
            # here is the readiness composite being uncomputed, never an
            # auth verdict (OD-9).
            auth_service = getattr(request.app.state, "auth_service", None)
            auth_dependency_status = None
            if auth_service is not None:
                try:
                    auth_dependency_status = auth_service.get_readiness_state()
                except Exception as auth_state_exc:  # noqa: BLE001
                    logger.warning(
                        "[Readiness] auth_dependency_status probe failed: %s",
                        auth_state_exc,
                    )
            detail = {
                "reasons": ["readiness composite not yet computed"],
                "queue_max_age_seconds": None,
                # The composite was never computed ⇒ the age was never
                # determined. The label says so (an absent age must
                # never read as "fresh").
                "queue_max_age_seconds_reason": "unknown",
                "checked_at": None,
                "inflight_turns": None,
                # ── A1 (soak-gate-mcp-warmup) ─────────────────────────
                # The no-composite branch is the ``boot_incomplete``
                # class (§4.0) — NEVER grace-eligible. The class is
                # published so the gate can classify the tick without
                # re-deriving it from the reason string, and the grace
                # block says plainly that no grace is held.
                "component_classes": {
                    "database": FAILURE_CLASS_BOOT_INCOMPLETE,
                    "queue_freshness": FAILURE_CLASS_BOOT_INCOMPLETE,
                    "services": FAILURE_CLASS_BOOT_INCOMPLETE,
                    "checkpoint_saver": FAILURE_CLASS_BOOT_INCOMPLETE,
                },
                "grace": {"grace_active": False},
                "leak_signal": {
                    "detected": False,
                    "checkedout_rising": False,
                    "streak": 0,
                },
            }
            body = ReadyzResponse(
                status="degraded",
                components={
                    "database": False,
                    "queue_freshness": False,
                    "services": False,
                    # incident 2026-10-10: when no composite
                    # exists, fail closed on the new component
                    # too — readiness never reports green on
                    # "haven't checked yet".
                    "checkpoint_saver": False,
                },
                detail=detail,
                draining=False,
            ).model_dump()
            if auth_dependency_status is not None:
                body["auth_dependency_status"] = auth_dependency_status
                detail["auth_dependency_status"] = auth_dependency_status
            else:
                # Auth OFF → field ABSENT (model_dump would emit null —
                # popped so the OFF-state body stays byte-identical).
                body.pop("auth_dependency_status", None)
            # Memoir advisory block (Memoir Store v1 Phase 3, T0.5) —
            # the same injection the composite branch does below:
            # POST-verdict, advisory-only, never a component/reason.
            try:
                detail["memoir"] = _read_memoir_snapshot(request.app.state)
                body["detail"] = detail
            except Exception:  # noqa: BLE001 — advisory must never 500 the probe
                pass
            # Ephemeral-split kill-switch health field (Phase 2 T2.6).
            try:
                from daemon.config import ephemeral_redirect_health as _eph_health

                detail["ephemeral_redirect"] = _eph_health()
                body["detail"] = detail
            except Exception:  # noqa: BLE001 — advisory must never 500 the probe
                pass
            return JSONResponse(
                status_code=503,
                content=body,
                headers={"Retry-After": "5"},
            )
        payload = composite.to_payload(draining=False)
        # Memoir advisory block (Memoir Store v1 Phase 3, T0.5): the
        # knob's resolved state + the worker's park/latch/tick state,
        # in the ``detail.mcp``/``detail.skill_sources`` family. The
        # injection happens AFTER the composite verdict and the status
        # code are decided — structurally it can NEVER flip a readiness
        # component or contribute to ``reasons`` (a disabled memoir is
        # not a degraded daemon). Cheap: two in-memory reads, no DB.
        try:
            payload.setdefault("detail", {})["memoir"] = _read_memoir_snapshot(
                request.app.state
            )
        except Exception:  # noqa: BLE001 — advisory must never 500 the probe
            pass
        # Ephemeral-split kill-switch health field (Phase 2 T2.6): "off"
        # only when the boot env carried exactly "0". ADVISORY — never
        # affects the verdict (same post-verdict injection shape as the
        # memoir block above).
        try:
            from daemon.config import ephemeral_redirect_health as _eph_health

            payload.setdefault("detail", {})["ephemeral_redirect"] = _eph_health()
        except Exception:  # noqa: BLE001 — advisory must never 500 the probe
            pass
        if composite.ready:
            return JSONResponse(status_code=200, content=payload)
        return JSONResponse(
            status_code=503,
            content=payload,
            headers={"Retry-After": "5"},
        )

    # ─────────────────────────────────────────────────────────────
    # interactive live-view WRITE lane (2026-12-12) — the public
    # Q&A path (``/views/public/interactive/{view_id}/...``).
    #
    # 🔴 MOUNT ORDER IS LOAD-BEARING (TWICE). This include MUST
    # stay BEFORE both of the two blocks below:
    #
    # (1) BEFORE ``app.include_router(_build_live_views_router())``.
    #     The live-views router declares the parametrized catch-all
    #     ``/views/public/{root_name}/{rel_path:path}`` and Starlette
    #     is first-match-wins: included after it, that catch-all
    #     steals ``/views/public/interactive/<view_id>/state`` (and
    #     the whole write lane is dead).
    #
    # (2) BEFORE ``tag_routes_by_path(app, path_prefix="/views/public")``.
    #     That call walks ``app.routes`` and marks the anonymous /
    #     proxy-exempt lane. A route registered AFTER it stays
    #     untagged — and an untagged route is OAuth2-protected by
    #     default — so the customer could never reach the write lane.
    #
    # The router itself never imports the service module: it
    # resolves the service from ``app.state`` and duck-types it.
    # ─────────────────────────────────────────────────────────────
    from daemon.routers.live_view_interactive import (
        build_router as _build_live_view_interactive_router,
    )

    app.include_router(_build_live_view_interactive_router())

    # ─────────────────────────────────────────────────────────────
    # live-view subsystem (Phase 1, 2026-10-07) — ``/views/<root>/<rel>``
    # route family. Read-only (GET/HEAD), uniform 404 envelope, no
    # write/list/delete endpoints. Mounted on the APP (not
    # ``api_router``) at the ``/views`` prefix and registered
    # BEFORE the SPA catch-all below — Starlette first-match-wins
    # would otherwise send ``GET /views/designer-artifact/foo``
    # to the index.html fallback (architect risk #1 mirror of
    # the tmp_images precedent at ``daemon/api.py:3012-3018``).
    #
    # The service is constructed in the lifespan (so it can carry
    # the per-app ``TmpImageStore`` + the project-workdir
    # resolvers); the handlers here resolve the service from
    # ``app.state`` at request time. If the service is missing
    # (lifespan did not run / subsystem disabled) the handlers
    # return the uniform 404 — never a stack trace.
    # ─────────────────────────────────────────────────────────────
    from daemon.routers.live_views import build_router as _build_live_views_router

    app.include_router(_build_live_views_router())

    # P2 of live-view-passcode: code-seeded PUBLIC prefix tag
    # (architecture-recommendation.md D3:43-50 — the canonical
    # State-B exemption mechanism; the ``auth.anonymous_view_paths``
    # knob ships EMPTY and stays empty). The earlier PUBLIC
    # exact-tag loop at ``_tag_route_classes`` (:3526-3560)
    # runs BEFORE ``include_router`` (:4174) — the public
    # sub-routes do not exist yet at that point, so we add a
    # SECOND ``tag_routes_by_path`` call HERE, AFTER
    # ``include_router`` (the SECOND call's load-bearing
    # purpose is the prefix tag — see ADR D3:43-50 +
    # D-A1 fold). The shared machinery at
    # ``daemon/auth/route_meta.py:66-100`` supports prefix
    # tagging (correcting the plan's earlier
    # "exact-template-only" mischaracterization). Over-broad
    # exclusion is pinned by test (the
    # ``_template_prefix_matches`` truncates the legacy
    # template at its first ``{`` — the
    # ``/views/{root_name}/{rel_path:path}`` template
    # collapses to ``/views/`` which can never be swept
    # into a ``/views/public`` prefix tag).
    from daemon.auth.route_meta import (
        tag_routes_by_path as _tag_routes_by_path_public,
    )
    _tag_routes_by_path_public(app, path_prefix="/views/public")

    @app.get("/views/livez", include_in_schema=False)
    async def live_views_livez(request: Request):
        """Subsystem liveness — distinct from the daemon ``/livez`` probe.

        Returns 200 + a small JSON envelope when the service is
        wired AND the subsystem is enabled; 404 (the uniform
        view-404) otherwise. Operators can use this as a
        deployment-side smoke probe to confirm the
        ``live_views`` block loaded without consulting the
        daemon log.
        """
        from daemon.routers.live_views import _uniform_404
        service = getattr(request.app.state, "live_views_service", None)
        if service is None or not service.enabled():
            return _uniform_404()
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "enabled": True,
                "roots": service.root_names(),
            },
        )

    @app.get("/{path:path}")
    async def serve_ui_assets(path: str):
        """Serve frontend assets and SPA routing."""
        # Skip API routes
        # S1: 'vscode' prefix required — prevents /vscodefoo from
        # hitting SPA fallback. Starlette mount prefix matching does
        # NOT match /vscodefoo to the /vscode mount.
        if (path.startswith('api') or path.startswith('ws')
                or path.startswith('vscode')
                or path.startswith('views')):
            return JSONResponse(
                status_code=404,
                content={"error": "Not found"}
            )
        
        candidate, refused = _resolve_spa_asset(path)
        if refused:
            return JSONResponse(
                status_code=404,
                content={"error": "Asset not found"}
            )
        if candidate is not None:
            return FileResponse(str(candidate))
        # For SPA routing, serve index.html
        index_path = FRONTEND_DIST / "index.html"
        if index_path.exists():
            return FileResponse(str(index_path))
        return JSONResponse(
            status_code=404,
            content={"error": "Asset not found"}
        )

    # OAuth2 Phase 3 (T3.8/T3.10): the route-class tagging pass runs
    # AFTER every registration (including the late /livez, /readyz,
    # /views/livez and SPA-shell routes above) so the middleware's
    # derivation sees the complete tagged route table. It runs in BOTH
    # auth states: the tags are inert metadata while auth is OFF (no
    # middleware consumes them — G2.3/G3.2 introspection contracts are
    # about app.state/middleware, not route attributes), and tagging
    # unconditionally makes the three-class classification OBSERVABLE
    # and provably static across auth states (FR-42 / AC-41).
    _tag_route_classes(app)

    return app


# Create app instance for convenience
app = create_app()

# Create app instance for convenience
app = create_app()


async def _report_disk_watchdog_arming_failure(exc, manager) -> None:
    """H7: an arming failure publishes up=0 EXPLICITLY and REPORTS.

    The documented mitigation ("observable via the up gauge staying 0")
    was a lie while ``liveness`` was never reached: the gauge was ABSENT
    and the backstop's ``on_no_data=closed`` never fired. Both are fixed
    here — and the report is AWAITED (a bare ``alerter.emit(...)`` would
    silently never run; the behavioural pin catches exactly that).
    """
    if isinstance(exc, ImportError):
        logger.error(
            "disk-watchdog arming ImportError — likely a WRONG import "
            "path (import from .service, never the package root): %s",
            exc,
        )
    try:
        from daemon.services.disk_watchdog import liveness as _dw_live

        _dw_live.publish(up=False, last_sample_age_s=None, sustained=False)
    except Exception:  # noqa: BLE001 — metrics must never block boot
        logger.warning(
            "disk-watchdog arming-failure gauge publish failed",
            exc_info=True,
        )
    try:
        from daemon.services.disk_watchdog.alerts import Alerter

        _dw_alerter = Alerter(manager.engine, manager=manager)
        await _dw_alerter.emit(
            severity="critical",
            state="firing",
            text=(
                "disk watchdog arming FAILED at boot — the reclaim "
                f"pipeline is NOT running ({type(exc).__name__}: "
                f"{exc}). The up gauge is published 0; the hourly "
                "backstop's on_no_data=closed may skip — operator "
                "attention required."
            ),
            # NO MEASUREMENT: at boot there is no sampler instance and
            # NO disk reading at all — a placeholder 0.0/0 pair would
            # render a healthy-looking "0.0000 / 0B" reading (house
            # rule: a zero sample is NO sample, never a healthy zero).
            used_ratio=None,
            avail_bytes=None,
            payload={
                "error": f"{type(exc).__name__}: {exc}",
                "armed": False,
            },
        )
    except Exception:  # noqa: BLE001 — alerting is fail-open
        logger.warning(
            "disk-watchdog arming-failure alert failed",
            exc_info=True,
        )


def _engine_specs_with_disk_watchdog(all_specs, disk_watchdog_spec) -> list:
    """G1: type-correct engine-spec concat (the boot-concat seam).

    ``all_specs`` is a TUPLE (``build_observer_specs``/``compose_boot_specs``
    return ``tuple(...)``); the pre-fix ``all_specs + [spec]`` raised
    ``TypeError: can only concatenate tuple (not \"list\") to tuple`` — swallowed
    by the fail-soft except, so ``aregister(disk_watchdog_spec)`` NEVER ran
    and the engine JobSpec row was silently absent. This helper is the ONE
    concat site; a boot-concat pin drives it directly.
    """
    return [*all_specs, disk_watchdog_spec]


async def _register_disk_watchdog_spec(registry, spec, deadline_seconds) -> None:
    """I3: the ONE engine-JobSpec registration path (behaviourally pinned).

    The pre-fix concat TypeError meant this pass NEVER RAN; extracting it
    lets a test drive a fake registry and assert ``aregister(spec)`` is
    actually called (a source-literal pin alone would stay green under a
    re-spelled concat).
    """

    from daemon.services.engine.boot import run_boot_pass

    async def _pass():
        await registry.aregister(spec)

    await run_boot_pass(
        _pass(),
        float(deadline_seconds),
        "disk_watchdog_registration",
    )


async def _report_disk_watchdog_registration_failure(exc, manager) -> None:
    """I3: a JobSpec registration failure is an ALERT, not a log line."""
    try:
        from daemon.services.disk_watchdog.alerts import Alerter

        await Alerter(manager.engine, manager=manager).emit(
            severity="caution",
            state="firing",
            text=(
                "disk watchdog engine JobSpec REGISTRATION failed at boot "
                f"({type(exc).__name__}: {exc}) — the watchdog mechanism "
                "still runs (lifespan service); engine-level observability "
                "is absent until fixed."
            ),
            # NO MEASUREMENT: at boot there is no sampler instance and
            # NO disk reading at all — a placeholder 0.0/0 pair would
            # render a healthy-looking "0.0000 / 0B" reading (house
            # rule: a zero sample is NO sample, never a healthy zero).
            used_ratio=None,
            avail_bytes=None,
            payload={"error": f"{type(exc).__name__}: {exc}"},
        )
    except Exception:  # noqa: BLE001 — alerting is fail-open
        logger.warning(
            "disk-watchdog registration-failure alert failed",
            exc_info=True,
        )
