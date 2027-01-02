"""Instance manager orchestrating all agent instances."""

import sys
import os
import uuid
import logging
import asyncio
import contextlib
import re
import time
import json
from collections.abc import Mapping  # husk-recovery lane (Seam A/A1)
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from daemon.services.timestamps import now_utc_naive
from daemon.services import promote_txn_hold
from langgraph.graph.state import CompiledStateGraph
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from .config import Config
from .ensemble_config import EnsembleConfig
from .graph import build_instance_graph
from .loader import PromptCache, load_and_cache_prompt  # re-exported: instance_lifecycle does `from ..manager import load_and_cache_prompt` and tests patch `daemon.manager.load_and_cache_prompt`
from .loader import (  # Phase A T6 / T7 — re-exported for tests + the A6/C7 failure-counter observability surface
    resolve_prompts_from_db,
    set_prompt_version_repo,
    get_prompt_version_hook_failures,
)  # noqa: F401
from .utils import parse_think_tags, serialize_message, find_near_instance, DEFAULT_FUZZY_MATCH_DISTANCE  # noqa: F401  # re-exported for backward compat with tests/tools
from .persistence import (
    get_instance_messages,
    get_checkpointer,
)
from .services.mission_record_service import (
    MissionRecordMode,
    MissionRecordService,
    mint_cascade_resume_epoch_if_stranded_fail_open,
    # The mode ladder's OWNER — the single definition of the enforce
    # gate (the reads module imports it; it never redefines it).
    mission_records_enforce_enabled,
    resolve_mission_records_mode,
)
from .services.mission_record_reads import (
    count_outstanding_commissions as _read_outstanding_commissions,
    list_outstanding_commissions,
    read_founding_message_id as _read_founding_message_id,
    read_mission_anchor_instance_id as _read_mission_anchor_instance_id,
    read_mission_census as _read_mission_census,
    read_mission_id as _read_mission_id,
    read_open_mission_id as _read_open_mission_id,
)
from .repositories.mission_record.models import OPEN_EPOCH_STATUS_SQL
from .repositories import (
        SQLModelInstanceRepository,
        SQLModelProjectRepository,
        SQLModelSourceRepository,
        SQLModelMessageQueueRepository,
        DatabaseConfig,
        create_engine_from_config,
        create_project_repository,
        create_instance_repository,
        create_source_repository,
        create_message_queue_repository,
        create_mcp_server_repository,
        create_infra_repository,
        create_shared_meta_kv_repository,
        create_skill_repository,
        create_blueprint_repository,
        create_message_metadata_repository,
        create_prompt_version_repository,
        create_custom_agent_config_repository,
        create_blueprint_embedding_repository,
        create_blueprint_pending_repository,
        create_skill_lineage_repository,
        create_skill_embedding_repository,
        create_skill_usage_repository,
        create_skill_trigger_repository,
        create_skill_ab_test_repository,
        create_skill_bank_repository,
        PromptVersionRepository,
        MessageMetadataRepository,
        ReportInjectionRepository,
        InstanceUiPrefsRepository,
        ServiceRepo,
    )
from .repositories.task.repository import (
    TaskRepository,
    _capped_doomed_id_repr,
)
# The ``set_chat_lane_active`` setter / ``is_chat_lane_active`` getter
# are reached ONLY through ``daemon/services/pool_orchestrator.py`` now
# (Phase B extraction — see that module's docstring). The flag STORAGE
# stays in the repository module; the SET/CLEAR CALL SITES + ``_pools``
# ownership moved to the orchestrator. The repository's
# ``claim_pending_task`` reads the flag PER-CLAIM, so the orchestrator
# writes propagate to every claim without a second truth.
from .registry import get_registry
from .mcp.builtin_servers import (
    BuiltinServerRegistry,
    get_registry as get_mcp_registry,
    is_builtin_disabled,
)
from .mcp.builtin_servers.base import (
    CAUSE_DELIBERATELY_DISABLED,
    CAUSE_UNAVAILABLE,
    CAUSE_WORKSPACE_REFUSED,
)
from .plane_workspace import _header_value, current_plane_workspace
from .mcp.warmup_pool import McpWarmupPool, get_mcp_warmup_pool, build_pooled_stdio_config
from .mcp import warmup_pool as _warmup_pool_module
from .mcp.config import McpStdioConfig

from .repositories.instance.repository import (
    emit_cascade_lineage_boot_log,
    emit_governor_recursion_guard_boot_log,
    get_agent_name,
)
from .repositories.instance.models import Instance, InstanceStatus
from .repositories.message_queue.models import MessageQueue, MessageStatus, MessageType
from .repositories.task.models import SuspensionReason, Task, TaskType, TaskStatus
from .repositories.event.models import Event, EventKind
from .repositories.db_connection.models import DbConnectionConfig
from .repositories.shared_meta_kv.models import SharedMetaKV
# ``ens-db`` repair_log audit table (W1-P2, task 2.1) — registered with
# ``SQLModel.metadata`` so it is created by ``SQLModel.metadata.create_all``
# at startup on BOTH engines (SQLite + PG) without a hand-written
# migration (adjudication A4: ``runner.py:486-491`` is SQLite-only).
from .repositories.ens_db.models import RepairLog
from sqlmodel import Session, select
from sqlalchemy import text, select, update as sa_update
from .tools import create_instance_tools
from .sources import SourceRegistry, ResponseDispatcher, SourceCleanup
from .services.live_event_hub import LiveEventHub
from .services.event_bus import EventBus
from .services.job_queue_service import DemandState
from .services.dependency_bus import get_dependency_bus
from .services.instance_lifecycle import InstanceLifecycleService
from .services.sonic_preflight import is_preflight_agent, is_preflight_enabled
from .services.instance_messaging import InstanceMessagingService
from .services.context_messages import emit_ambient_kv_fresh_boot_log
from .services.malloc_tuner import trim_malloc_heap
from .services.report_integrity_guard import (
    emit_report_integrity_b_guard_boot_log,
)
from .services.attestation_resolver import emit_attestation_boot_log
from .services.messaging_types import AsyncMessageResult  # re-exported for `from daemon.manager import AsyncMessageResult`
from .services.child_reports import ChildReportsService
from .services.error_reporting import ErrorReportingService
from .services.cancellation import CancellationService
from .services.title_generation import TitleGenerationService
# agent group chat P2: room chat service (per-room locks + admission)
# and the member naming service (D-S3 cascade tiers 2-3).
from .services.room_naming import RoomNamingService
from .services.room_delivery import RoomDeliveryService  # agent group chat P3 — delivery router
from .services.room_nudge import RoomNudgeCoordinator  # agent group chat P4 — nudge layer
# agent group chat P6 — the §9 per-turn post budget (A-P6-1) and the
# GC purge sweeper (R2). Both are manager-level singletons; neither
# touches a P4-owned seam (the cap MIRRORS the latch's shape).
from .services.room_post_cap import RoomPostTurnCap
from .services.room_gc import RoomGcSweeper, ROOM_GC_INTERVAL_HOURS
from .repositories.room.service import RoomChatService
from .services.event_publisher import EventPublisherService
from .services.skill_embedding_service import SkillEmbeddingService
from .services.skill_store_service import SkillStoreService
from .services.skill_search_service import SkillSearchService
from .services.blueprint_matcher import BlueprintMatcher
from .services.blueprint_rate_limiter import BlueprintRateLimiter
from .services.blueprint_write_service import BlueprintWriteService
from .services.skill_injection_service import SkillInjectionService
from .services.prompt_version_service import PromptVersionService
from .services.secret_service import SecretService
from .services.board_service import BoardService
# nest-anomaly-report (2026-11-05, phase 2 / C3): the anomaly ACCEPT
# service — mounted on the manager as ``_anomaly_service`` (the C2
# tool contract seam, read per call by ``daemon/tools/nest_report.py``).
from .services.anomaly_service import AnomalyService
# remote-hands center gateway (2026-10-22) — the CENTER service of the
# remote-hands protocol (SPEC.md v0.1) and its DB-backed audit sink.
from .services.mcps_gateway.config import load_gateway_config
from .repositories.mcps_gateway.repository import McpGatewayAuditRepository
from .services.skill_metrics_service import SkillMetricsService
from .services.skill_evolution_service import SkillEvolutionService
from .services.skill_job_dispatcher import (
    DEFAULT_FIX_BURST_CAP,
    DEFAULT_FIX_BURST_WINDOW_SECONDS,
    EVOLUTION_TYPE_FIX,
    SKILL_EVOLUTION_KILL_SWITCH_ENV,
    SkillJobDispatcher,
    is_evolution_lane_enabled,
)
from .services.skill_trigger_engine import SkillTriggerEngine
from .services.skill_trigger_seed import seed_default_triggers
from .services.snapshot_executor import SnapshotService, compute_staleness_report
from .services.snapshot_embedding_service import SnapshotEmbeddingService
from .services.snapshot_search_service import SnapshotSearchService
from .repositories.snapshot.repository import SnapshotRepository
from .services.skill_seed_service import SkillSeedService
from .services.skill_clone_service import SkillCloneService
from .services.maintenance import (
    CheckpointCleanupJob,
    MaintenanceService,
    # checkpoint-retention-lane — the backstop registration seam
    backstop_registration_params,
)
from .services.todo_manager import TodoManager
from .services.todo_store import PersistentTodoManager  # todo-store-core: durable wrapper
from .repositories.todo_graph.repository import TodoGraphRepository  # todo-store-core: durable todo-graph store
from .services.question_manager import QuestionManager
from .cancellation import (
    CancellationToken,
    CancellationTokenSource,
    CancellationReason,
    OperationCancelledError
)
from .request_registry import ActiveRequestRegistry
from .compaction import ContextCompactor
from .constants import ALIVE_INSTANCE_STATUSES
from .write_pause_guard import WriteGuardSession, WritePauseGuard

# Worker pool imports (lazy import to avoid circular dependency)
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .services.worker_pool import WorkerPool
    from .services.task_processor import TaskProcessor
    from .services.stale_task_recovery import StaleTaskRecovery
    from .services.mcp_service import McpService
    # prompt-reload lane (2026-11-06): return type of the thin
    # ``refresh_instance_prompt`` delegate — TYPE_CHECKING-only (the
    # runtime import is function-local in the delegate; a module-level
    # import risks the manager↔services cycle).
    from .services.prompt_refresh import PromptRefreshResult
    # Pool orchestration moved out of InstanceManager (Phase B,
    # chat-lane-followups). TYPE_CHECKING-only — the runtime import
    # happens in __init__ after the class body is fully defined (the
    # orchestrator's own TYPE_CHECKING references InstanceManager,
    # which is exactly the cycle this seam avoids).
    from .services.pool_orchestrator import PoolOrchestrator
    # Designer-agent tmp_images substrate (Phase 1 WP7/8/9): the
    # shared store surfaced from ``app.state.tmp_image_store`` so the
    # image tools can write / list / read without re-deriving the
    # data_dir. Runtime import is inlined in ``__init__``.
    from .services.tmp_image_store import TmpImageStore
    # live-view subsystem (Phase 1, 2026-10-07): the shared
    # registry / URL-minter surfaced from
    # ``app.state.live_views_service`` so the ``view_link`` tool
    # can mint URLs without re-deriving the project-workdir
    # resolvers. Runtime import is inlined in ``__init__`` next
    # to the tmp_image_store one (same pattern).
    from .services.live_views import LiveViewsService
    # The metrics query provider (the ONE read substrate shared by the
    # HTTP query door and the agent-tool door). TYPE_CHECKING-only — the
    # runtime import would be a needless module-load cycle for a type
    # annotation, and the mount itself is set by the lifespan.
    from .services.metrics_query.protocol import MetricsQueryProvider
    # agent group chat P2: the room-join spec riding
    # ``spawn_instance`` — TYPE_CHECKING-only so the quoted
    # ``"RoomJoinSpec | None"`` parameter annotation resolves for
    # type checkers; the annotation string is never evaluated at
    # runtime.
    from .repositories.room.membership import RoomJoinSpec



logger = logging.getLogger(__name__)

# Size rationale (~16135 lines, refreshed 2026-11-02 — the previous
# ~15317 count had drifted): the InstanceManager facade is the
# daemon's single coordination point by design — lifecycle, repositories,
# message/job queues, source adapters, tool construction, and the
# deferred-execution + provenance seams. It is a DEFERRED-DECOMPOSITION
# LEDGER (not an aspiration): every subsystem that grew a service
# (job_state_machine, instance_lifecycle, watchover_service,
# upgrade_journal_sweep, settings_service …) was EXTRACTED from here
# behind a facade method; the pattern continues. The agent-restart
# additions (inherited-provenance store + funnel lane + drain env mint +
# settings seam) follow the same shape — small additive blocks, each a
# future extraction candidate. Do NOT split ad hoc; extract behind a
# facade method when a block outgrows its seam.

def fmt_iso(dt) -> str:
    """datetime → journal ISO literal (``%Y-%m-%dT%H:%M:%SZ``, UTC). Tiny
    shared helper (hygiene fold 2026-10-19) so the inherited-provenance
    mint and any future writer agree with ``upgrade_journal.now_iso``'s
    format byte-for-byte."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# ── agent-restart §2.4: inherited-provenance knobs ──────────────────────────
# The inherited-window TTL aliases the user-origin provenance-window TTL SSOT
# (``upgrade_journal.USER_ORIGIN_WINDOW_S`` — 60min, the DF-4 hazard
# boundary); named here so the inherit lane reads intent-first (hygiene
# fold; same value, one source).  The promote NONCE TTL is a SEPARATE
# control (now 8h) and is deliberately NOT aliased here.
PROVENANCE_TTL_S = 60 * 60  # = upgrade_journal.USER_ORIGIN_WINDOW_S

# ── agent-restart §2.4: inherited-provenance depth cap ──────────────────────
# Mechanism-B inherited windows deepen at most 4 levels
# (user → ari → maintenancer → grandchild); a dispatch whose claim would
# exceed the cap is CLEARED, never minted (fail-closed; §2.5 vector (b)).
_INHERITED_PROVENANCE_MAX_DEPTH: int = 4

# ── O3 instance-graph cache bounding (resource-cost-control, 2026-10-18) ──
# DEFAULT post-terminal TTL (hours) for releasing in-memory graphs of
# non-active cached instances. Both constants are the DEFAULT tier of
# their managed-key ladder (DB > env > yaml > default — see
# ``daemon/services/settings_service.py``); the EFFECTIVE values are read
# off ``config.limits`` via the ``_effective_instance_cache_*`` helpers
# below and resolved + logged once at ``InstanceManager.__init__``. The
# registry defaults in ``settings_service.py`` MUST mirror these.
# Default NARROWED 24h → 6h (leader-ruled) so idle graphs release faster.
INSTANCE_CACHE_TTL_HOURS = 6

# LRU max-entries cap over the in-memory instance-graph cache. Beyond
# the cap the least-recently-used NON-ACTIVE (terminal/paused) entries
# are evicted; active entries are NEVER evicted and recency is last
# graph ACCESS/reuse (see ``_touch_cached_instance``), not creation.
INSTANCE_CACHE_MAX_ENTRIES = 64

# ── project-skill-loader A17: the orphan-purge gc tick interval ─────────────
# Hours between ``ProjectSkillSourceService.gc_sweep()`` runs. The purge is
# one idempotent statement pair (``project_skill_files`` rows whose project
# no longer exists + the embeddings orphaned by it), so daily is ample; the
# job is UN_GATED by ``MaintenanceService`` (wi-4d1fa093: bounded idempotent
# bookkeeping — no live-traffic contention) and advisory-grade (a failure
# is WARN-logged and retried next cycle, never raised).
PROJECT_SKILL_GC_INTERVAL_HOURS: float = 24.0

# liveness-instrument-truth: frozen allowed_from tuple for the resume-failure
# CAS write (P3-4 / D3.12). Passed BY NAME to transition_status_if; a row
# that is not still `running` (e.g. already completed by a natural
# completion, or a legitimately-parked waiting_children parent) is NOT
# clobbered and the call reports "no transition" (WARNING path).
RESUME_FAILURE_ALLOWED_FROM = ("running",)


def _effective_instance_cache_ttl_hours(manager: Any) -> int:
    """Effective post-terminal TTL (hours) for ``manager``'s graph cache.

    Reads ``manager.config.limits.instance_cache_ttl_hours`` (mutated
    in place at boot by ``apply_db_settings_overrides``) and falls back
    to :data:`INSTANCE_CACHE_TTL_HOURS` when the attribute is missing or
    non-numeric. The ``isinstance`` guard also pins spec'd MagicMock
    managers — whose auto-attributes are NOT ints — to the default, so
    the pre-existing eviction tests stay deterministic.
    """
    config = getattr(manager, "config", None)
    limits = getattr(config, "limits", None)
    raw = getattr(limits, "instance_cache_ttl_hours", None)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return INSTANCE_CACHE_TTL_HOURS


def _effective_instance_cache_max_entries(manager: Any) -> int:
    """Effective LRU max-entries cap for ``manager``'s graph cache.

    Same config-read + fallback posture as
    :func:`_effective_instance_cache_ttl_hours`.
    """
    config = getattr(manager, "config", None)
    limits = getattr(config, "limits", None)
    raw = getattr(limits, "instance_cache_max_entries", None)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return INSTANCE_CACHE_MAX_ENTRIES


def _heal_config_preserving_env(
    default_config: dict[str, Any],
    existing_config: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build the schema-drift heal config WITHOUT dropping the operator's env.

    C3 / BLOCKING 3 (soak-gate-mcp-warmup). The built-in schema-version
    heal used to be a WHOLE-CONFIG REPLACE
    (``update_mcp_server(..., config=definition.build_config({}))``), so
    the operator-set env (the pinned ``CONTEXT7_API_URL``) and the
    KMS-marker keys written by ``mcp_set_env`` / ``kms_attach`` were
    DROPPED on the first boot after the upgrade. That silently defeats
    the point of making the base URL settable — and it makes C2's DNS
    pre-check validate the DEFAULT host instead of the configured one.

    The heal is therefore ENV-PRESERVING:

    * the TEMPLATE-derived defaults are rebuilt (``build_config({})``),
    * the row's ``config.env`` is merged OVER them — the SAME precedence
      ``build_pooled_stdio_config`` pins (the row is the live state and
      wins on every key),
    * every key the row carries is retained, including keys the new
      schema does not declare — a schema narrowing must not silently
      discard a KMS marker.

    Only the ``env`` axis is preserved; ``transport`` / ``command`` /
    ``args`` stay template-derived (the bootstrap path always
    regenerates them from the definition).
    """
    healed: dict[str, Any] = dict(default_config or {})
    row_env: dict[str, str] = {}
    if isinstance(existing_config, dict):
        candidate = existing_config.get("env")
        if isinstance(candidate, dict):
            row_env = {
                k: v
                for k, v in candidate.items()
                if isinstance(k, str) and isinstance(v, str)
            }
    if row_env:
        merged_env: dict[str, str] = {
            **(healed.get("env") or {}),
            **row_env,
        }
        healed["env"] = merged_env
    return healed


def _build_message_content(message: str, images: list[str] | None) -> str | list:
    """Build multimodal content array for messages with optional images.
    
    Args:
        message: The text content of the message.
        images: Optional list of base64 image data URIs.
        
    Returns:
        String message if no images, otherwise list with text and image_url blocks.
    """
    if images:
        content = [{"type": "text", "text": message}]
        for img in images:
            content.append({"type": "image_url", "image_url": {"url": img}})
        return content
    return message


# Patterns for extracting project keywords from messages
# Use [a-zA-Z][\w-]* to match identifiers starting with a letter (not partial words)
# Use (?!\w) to ensure identifier is not followed by another word character
_PROJECT_PATTERNS = [
    r'\b([a-zA-Z][\w-]*)(?!\w)\s+(?:project|prj|proj)',           # "abc project", "abc prj"
    r'\b([a-zA-Z][\w-]*)(?!\w)\s+(?:system|sys)',                  # "abc system", "abc sys"
    r'\b([a-zA-Z][\w-]*)(?!\w)\s+(?:app|application)',            # "abc app", "abc application"
    r'\b([a-zA-Z][\w-]*)(?!\w)\s+(?:service|svc)',                 # "abc service", "abc svc"
    r'\b([a-zA-Z][\w-]*)(?!\w)\s+(?:module|mod)',                 # "abc module", "abc mod"
    r'(?:project|prj|proj)\s+\b([a-zA-Z][\w-]*)(?!\w)',            # "project abc", "prj abc"
    r'(?:the\s+)?\b([a-zA-Z][\w-]*)(?!\w)\s+(?:repo|repository)', # "abc repo", "the abc repository"
]
_PROJECT_REGEX = re.compile('|'.join(_PROJECT_PATTERNS), re.IGNORECASE)


def extract_project_keywords(message: str) -> list[str]:
    """Extract potential project name keywords from a message.
    
    Looks for patterns like "X project", "X system", "X prj", etc.
    Also includes capitalized words that might be project names.
    
    Args:
        message: The user message to extract keywords from.
    
    Returns:
        List of potential project name keywords.
    """
    keywords = set()
    
    # Extract from patterns
    matches = _PROJECT_REGEX.findall(message)
    for match in matches:
        # match can be a tuple from groups, filter out empty strings
        for word in (match if isinstance(match, tuple) else (match,)):
            if word and len(word) > 1:  # Skip single chars
                keywords.add(word)
    
    # Extract capitalized words (potential proper nouns/project names)
    # Match words starting with uppercase followed by lowercase/numbers
    cap_pattern = r'\b([A-Z][a-z0-9]+)\b'
    cap_matches = re.findall(cap_pattern, message)
    for word in cap_matches:
        if len(word) > 2:  # Skip short words like "The", "For", etc.
            keywords.add(word)
    
    return list(keywords)


class ActivityCallbackHandler(BaseCallbackHandler):
    """Callback to update message activity during LLM/graph execution.
    
    This ensures long-running tasks are not incorrectly marked as "stuck"
    by the worker pool health checks, as long as there's recent activity.
    """
    
    def __init__(self, queue_repository, message_id: str, update_interval_seconds: float = 5.0):
        """Initialize with SQLModelMessageQueueRepository.
        
        Args:
            queue_repository: The message queue repository for activity updates.
            message_id: The message ID to update activity for.
            update_interval_seconds: Minimum seconds between activity updates.
        """
        self.queue_repository = queue_repository
        self.message_id = message_id
        self.update_interval = update_interval_seconds
        self._last_update = time.monotonic()
    
    def _maybe_update(self) -> None:
        """Throttled activity update to avoid excessive DB writes."""
        now = time.monotonic()
        if now - self._last_update >= self.update_interval:
            try:
                self.queue_repository.update_activity(self.message_id)
            except Exception as e:
                logger.warning(f"Failed to update activity for {self.message_id}: {e}")
            self._last_update = now
    
    def on_llm_start(self, serialized, prompts, **kwargs) -> None:
        self._maybe_update()
    
    def on_llm_new_token(self, token: str, **kwargs) -> None:
        self._maybe_update()
    
    def on_llm_end(self, response: LLMResult, **kwargs) -> None:
        self._maybe_update()
    
    def on_tool_start(self, serialized, input_str, **kwargs) -> None:
        self._maybe_update()
    
    def on_tool_end(self, output, **kwargs) -> None:
        self._maybe_update()
    
    def on_chain_start(self, serialized, inputs, **kwargs) -> None:
        self._maybe_update()
    
    def on_chain_end(self, outputs, **kwargs) -> None:
        self._maybe_update()


class CancellationCallbackHandler(BaseCallbackHandler):
    """Callback that checks for cancellation at key points during LLM execution."""
    
    def __init__(
        self, 
        cancellation_token: CancellationToken,
        check_interval_tokens: int = 10
    ):
        self._token = cancellation_token
        self._check_interval = check_interval_tokens
        self._token_count = 0
    
    def _check_cancellation(self) -> None:
        """Check for cancellation and raise if cancelled."""
        self._token.check()
    
    def on_llm_start(self, serialized, prompts, **kwargs) -> None:
        """Check cancellation before LLM call."""
        self._check_cancellation()
    
    def on_llm_new_token(self, token: str, **kwargs) -> None:
        """Check cancellation periodically during streaming."""
        self._token_count += 1
        if self._token_count % self._check_interval == 0:
            self._check_cancellation()
    
    def on_tool_start(self, serialized, input_str, **kwargs) -> None:
        """Check cancellation before tool execution."""
        self._check_cancellation()
    
    def on_chain_start(self, serialized, inputs, **kwargs) -> None:
        """Check cancellation before chain step."""
        self._check_cancellation()


def _get_message_event_type(msg: dict) -> str:
    """Determine event type based on message content.

    Args:
        msg: Serialized message dict

    Returns:
        Event type string: "user_message" | "assistant_message" | "thinking"
            | "tool_call" | "tool_result"
    """
    if msg.get("role") == "user":
        return "user_message"
    if msg.get("role") == "tool":
        return "tool_result"
    if msg.get("tool_calls"):
        return "tool_call"
    if msg.get("thinking") or msg.get("thinking_extracted"):
        return "thinking"
    return "assistant_message"


def _compute_message_content_hash(msg: dict) -> str:
    """Compute a hash of the key content fields for deduplication.

    Args:
        msg: Serialized message dict

    Returns:
        A string hash representing the message content
    """
    import hashlib
    import json

    # Key fields that matter for content comparison
    content_parts = {
        "content": msg.get("content"),
        "tool_calls": msg.get("tool_calls"),
        "role": msg.get("role"),
    }
    # Normalize: sort keys and remove None values for consistent hashing
    content_str = json.dumps(content_parts, sort_keys=True, default=str)
    return hashlib.md5(content_str.encode()).hexdigest()[:16]


@dataclass
class MessageResult:
    """Result of sending a message to an instance."""
    content: str
    thinking: str | None = None
    thinking_extracted: str | None = None  # Extracted from <think/> tags in content
    tool_calls: list[dict[str, Any]] | None = None


def _dormant_descendants_with_work_en_route(
    msg_repo: Any | None,
    job_repo: Any | None,
    descendant_ids: list[str],
) -> set[str]:
    """Return the subset of dormant descendant ids with work en route.

    Module-level (not a method) DELIBERATELY: it is a pure function of
    its arguments, and test stubs that bind
    ``InstanceManager.count_live_descendants`` via ``MethodType`` then
    need no second attribute binding for the two-set semantics to run
    (a missing method on a partial stub would otherwise fail open at
    the gate with ``live_descendants=-1`` — observed in the
    b08f40fe regression suite before this was made module-level).

    Work en route = a not-yet-processed ``message_queue`` row
    (PENDING / READY / PROCESSING / RETRYING) OR a not-yet-settled
    ``job_queue_items`` row (``admission_state`` in
    ``ACTIVE_ADMISSION_STATES`` = QUEUED | ACTIVE) targeting the
    descendant. Backs the CONDITIONAL-live arm of
    ``InstanceManager.count_live_descendants`` (incident b08f40fe).

    Wiring tolerance: a ``None`` lane contributes no signal (no wiring
    ⇒ no work could exist there) — it is NOT an error. DB errors on a
    WIRED lane propagate — the gate's DB seam fails open with
    ``live_descendants=-1``; this helper never swallows a read error
    into a not-live verdict.
    """
    with_work: set[str] = set()
    if msg_repo is not None:
        # One batched query for all dormant descendants.
        pairs = msg_repo.get_unprocessed_for_instances(descendant_ids)
        with_work.update(iid for iid, _message_id in pairs)
    if job_repo is not None:
        for iid in descendant_ids:
            if iid in with_work:
                continue
            if job_repo.get_active_by_instance(iid) is not None:
                with_work.add(iid)
    return with_work


class InstanceManager:
    """Manages all agent instances, their graphs, and lifecycle."""

    #: The live metrics query provider — the ONE read substrate shared by
    #: the HTTP query door (``app.state.metrics_query``) and the agent-tool
    #: door.  Mounted by the lifespan right beside the app-state assignment;
    #: ``None`` when the metrics stack is boot-degraded or on a test double
    #: that never mounted it.  A CLASS-LEVEL default means ``getattr``
    #: always succeeds (never an AttributeError on an unmounted manager).
    metrics_query_provider: "MetricsQueryProvider | None" = None

    @property
    def metrics_query(self) -> "MetricsQueryProvider | None":
        """The metrics query provider (or ``None`` when not mounted).

        The tool factory resolves the provider through this seam, so the
        agent-tool door reads the SAME provider and the SAME in-RAM trend
        ring as the HTTP door — one provider, one ring, one truth.
        """
        return self.metrics_query_provider

    def _ensure_system_room_unique_index(self) -> dict[str, Any]:
        """SYSTEM-LEVEL COMMISSION #2 (leader ruling D2 / D-XR-14) —
        GUARDED creation of the partial unique index on
        chatrooms(system_kind).

        WHY THIS IS NOT A SHARED-STATEMENT-LIST ENTRY: the shared list
        of _ensure_postgres_columns runs inside ONE transaction with NO
        exception handling (manager.py:1140, :1150-1152, :9389-9395,
        :10957) — "a single bad entry there aborts the whole boot and
        rolls back every OTHER lane's ensure statement".

        WHAT IT CONTAINS: a database holding >=2 ACTIVE system_kind rows
        (today's per-tree materializer produces one per Ari-bearing
        tree) — the unique index cannot be created there. The boot must
        NOT abort: the reconcile (runtime, first Ari spawn) retires the
        duplicates, and Phase 3 re-attempts this helper at the end of
        that successful reconcile.

        NON-BRICKING MEANS *ANY* sqlalchemy.exc.DBAPIError (leader ruling
        R-W3, 2026-12-04): the duplicate-rows conflict is a DBAPIError,
        and so is every OTHER database fault (a typo in the DDL, a
        permissions failure, a dead connection). The boot must SURVIVE
        every one of them — the helper returns created=False and the
        boot transaction continues. A DISTINCT loud warning is emitted
        per class, so a uniqueness conflict and an unrelated DB fault
        never read alike.

        THE PYSQLITE CAVEAT (R-W3): pysqlite's legacy
        ``isolation_level=""`` opens a transaction IMPLICITLY only
        before DML (INSERT/UPDATE/DELETE/REPLACE); a DDL statement
        otherwise runs in AUTOCOMMIT mode, so the explicit SAVEPOINT
        below is what puts the CREATE UNIQUE INDEX inside a transaction
        on SQLite and the explicit ROLLBACK TO is what recovers it. On
        PostgreSQL (psycopg) the DDL is transactional inside the
        transaction ``engine.begin()`` opens. The SAVEPOINT is therefore
        the FIRST statement on the connection — the helper never relies
        on the driver opening a transaction.
        """
        from sqlalchemy import text
        from sqlalchemy.exc import DBAPIError, IntegrityError

        index_name = "uq_chatrooms_system_kind_active"
        ddl = (
            f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} "
            "ON chatrooms (system_kind) "
            "WHERE system_kind IS NOT NULL AND state = 'active'"
        )
        try:
            with self._engine.begin() as conn:
                conn.execute(text("SAVEPOINT ens_system_room_uq"))
                try:
                    conn.execute(text(ddl))
                except DBAPIError as exc:
                    # ROLLBACK TO (not ROLLBACK): it recovers the
                    # transaction — on PostgreSQL a failed statement poisons
                    # it until the rollback — while keeping the OUTER
                    # transaction alive. RELEASE then destroys the
                    # savepoint.
                    #
                    # R-W3: each of the two recovery statements is
                    # INDIVIDUALLY guarded — a failure of the recovery
                    # must not escape and brick the boot that this
                    # helper exists to protect.
                    try:
                        conn.execute(
                            text("ROLLBACK TO SAVEPOINT ens_system_room_uq")
                        )
                        conn.execute(
                            text("RELEASE SAVEPOINT ens_system_room_uq")
                        )
                    except DBAPIError as recovery_exc:
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s recovery_class=%s "
                            "reconcile may be required",
                            index_name,
                            type(exc).__name__,
                            type(recovery_exc).__name__,
                        )
                        return {
                            "created": False,
                            "index": index_name,
                            "conflicting_active_system_kind_rows": 0,
                        }
                    # ⚠️ THE COUNT MUST NEVER RAISE OUT OF THIS HANDLER.
                    # This query runs INSIDE the failure path, so a fault
                    # here (a missing table, a lost connection, or a
                    # non-DBAPIError that the outer ``except DBAPIError``
                    # would NOT catch) would escape the handler and
                    # brick the very boot this helper exists to protect
                    # (R-W3: the boot survives EVERY database fault).
                    # The count is an OPERATOR SIGNAL, not a
                    # precondition: the uniqueness conflict is ALREADY
                    # established by the caught exception, so a faulted
                    # count degrades to 0, is disclosed as its OWN
                    # warning, and the run continues.
                    conflicting = 0
                    try:
                        conflicting = int(
                            conn.execute(
                                text(
                                    "SELECT count(*) FROM chatrooms "
                                    "WHERE system_kind IS NOT NULL AND state = 'active'"
                                )
                            ).scalar()
                            or 0
                        )
                    except Exception as count_exc:  # noqa: BLE001 — the boot must survive
                        logger.warning(
                            "system-room unique index conflict count failed: "
                            "index=%s error_class=%s reconcile required",
                            index_name,
                            type(count_exc).__name__,
                        )
                    if isinstance(exc, IntegrityError):
                        # CLASS 1 — the uniqueness conflict: the count of
                        # conflicting ACTIVE system_kind rows is the
                        # operator's signal.
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s conflicting_active_system_kind_rows=%d "
                            "reconcile required",
                            index_name,
                            conflicting,
                        )
                    else:
                        # CLASS 2 — any OTHER database fault. A DISTINCT
                        # warning: it must never read like a uniqueness
                        # conflict (R-W3).
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s reconcile may be required",
                            index_name,
                            type(exc).__name__,
                        )
                    return {
                        "created": False,
                        "index": index_name,
                        "conflicting_active_system_kind_rows": conflicting,
                    }
                conn.execute(text("RELEASE SAVEPOINT ens_system_room_uq"))
        except DBAPIError as exc:
            # The OUTER transaction could not be opened or committed. The
            # helper must NEVER raise: the boot survives (R-W3).
            logger.warning(
                "system-room unique index creation failed: "
                "index=%s error_class=%s reconcile may be required",
                index_name,
                type(exc).__name__,
            )
            return {
                "created": False,
                "index": index_name,
                "conflicting_active_system_kind_rows": 0,
            }
        return {
            "created": True,
            "index": index_name,
            "conflicting_active_system_kind_rows": 0,
        }

    def __init__(
        self,
        config: Config,
        ensemble_config: EnsembleConfig | None = None,
        credential_manager: "CredentialManager | None" = None,
        tmp_image_store: "TmpImageStore | None" = None,
        live_views_service: "LiveViewsService | None" = None,
        view_passcode_service: "ViewPasscodeService | None" = None,
    ):
        """Initialize the instance manager.

        Args:
            config: Configuration object with LLM, limits, and persistence settings.
            ensemble_config: Optional EnsembleConfig controlling database backend
                selection. When None or is_sqlite, the existing SQLite engine
                creation path is used (backward compatible). When is_postgres,
                ``create_postgres_engine`` is used instead.
            credential_manager: Optional shared :class:`CredentialManager` used
                by the database tool layer to decrypt connection credentials at
                query time. Injected from ``app.state.credential_manager`` in
                production (N5: shared singleton, not per-instance); falls back
                to constructing a fresh one for tests that build ``InstanceManager``
                directly.
            tmp_image_store: Optional shared :class:`TmpImageStore` used by the
                image tools (``image_save`` / ``image_list`` / ``image_get``).
                Injected from ``app.state.tmp_image_store`` in production so
                the lifespan ``tmp_image_store_max_bytes`` budget is shared
                with the HTTP router and the agent-facing tools; falls back
                to ``None`` for tests that build ``InstanceManager`` without
                going through the lifespan — tools referencing it fall back
                to a clean ``"Error: ..."`` string and never crash the agent
                turn.
            live_views_service: Optional shared :class:`LiveViewsService` used
                by the ``view_link`` tool (Phase 1, 2026-10-07). Same
                injection shape as ``tmp_image_store``: the lifespan
                constructs the service once at boot (so it can carry the
                per-app TmpImageStore + the project-workdir resolvers) and
                threads it through; the tool factory reads it via the
                public property ``manager.live_views_service``. Tests that
                construct ``InstanceManager`` directly may pass ``None``
                and the tool returns a typed error envelope.
            view_passcode_service: Optional shared :class:`ViewPasscodeService`
                used by the ``view_link`` tool (P2 of live-view-passcode,
                2026-10-17) for the public-lane passcode mint / refresh
                path. Same injection shape as ``live_views_service``;
                tests that build ``InstanceManager`` directly may leave
                ``None`` and the tool returns a typed error envelope.
        """
        self.config = config
        self._ensemble_config = ensemble_config
        self.db_path = Path(config.persistence.db_path)
        self._checkpointer: Any = None  # CheckpointerAdapter — set by initialize()
        self._loop: asyncio.AbstractEventLoop | None = None  # Set during initialize()
        self.prompt_cache = PromptCache()

        # Write-pause gate for Phase 3 SQLite→PostgreSQL hot-swap.
        # Services/tools open sessions via WriteGuardSession which consults
        # this guard; pause_writes() blocks new sessions and drains the
        # in-flight ones so the migration can swap engines safely.
        self._write_guard = WritePauseGuard()
        # Initialize context compactor
        if self.config.compaction.enabled:
            # ``base_url_backup`` reaches the HA facade through
            # ``ContextCompactor`` at summarize-call time. See
            # ``daemon/services/llm_failover.py``.
            self._compactor = ContextCompactor(
                config=self.config.compaction,
                llm_config={
                    "base_url": self.config.llm.base_url,
                    "base_url_backup": self.config.llm.base_url_backup,
                    "api_key": self.config.llm.api_key,
                    "model": self.config.llm.model,
                    "model_vision": self.config.llm.model_vision,
                    "temperature": self.config.llm.temperature,
                    "request_timeout": self.config.llm.request_timeout,
                    # Proxy-buffering header opt-out — consumed by the
                    # compactor's ``default_headers`` site and stripped
                    # again by ``clean_llm_config`` (same pattern as
                    # ``base_url_backup``).
                    "buffer_response_header": self.config.llm.buffer_response_header,
                },
                # COMPACTION NEVER-BLOCKED (Verdict A) — the compactor
                # reads per-instance escalation metadata off the
                # instance row via ``_manager._instance_repository``
                # inside the 95% pre-call hook (graph.py). Pass
                # ``self`` so the read is wired at construction.
                manager=self,
            )
            logger.info(
                f"Context compaction enabled: threshold={self.config.compaction.threshold}, "
                f"recent_window={self.config.compaction.recent_message_window}, "
                f"min_window={self.config.compaction.min_recent_window}"
            )
        else:
            self._compactor = None

        # Maps instance_id to tuple of (graph, agent_dir). INSERTION ORDER
        # is the O3 LRU recency order: registration appends (newest), the
        # graph ACCESS path (``InstanceLifecycleService.get_instance``)
        # calls ``_touch_cached_instance`` to move a reused entry to the
        # end. ``_enforce_instance_cache_cap`` evicts from the front.
        self.instances: dict[str, tuple[CompiledStateGraph, str]] = {}

        # ── O3 instance-graph cache bounding (resource-cost-control) ──
        # Resolve the effective knobs ONCE at construction
        # (restart-required semantics — the config fields were already
        # mutated in place by the boot-apply ``apply_db_settings_overrides``
        # that runs strictly BEFORE ``InstanceManager(...)``). Cached on
        # the instance so the periodic sweep never re-reads config.
        self._instance_cache_ttl_hours = _effective_instance_cache_ttl_hours(self)
        self._instance_cache_max_entries = _effective_instance_cache_max_entries(self)
        # Source tier for the startup line — the boot-apply publishes its
        # per-key resolution record; absent (e.g. direct construction in
        # tests, or a pre-boot process) reads as "default".
        _cache_tier = "default"
        try:
            from .services.settings_service import (
                get_last_applied_resolution,
            )

            _res = (get_last_applied_resolution() or {}).get(
                "limits.instance_cache_ttl_hours"
            )
            if _res:
                _cache_tier = _res.get("source", "default")
        except Exception:
            _cache_tier = "default"
        logger.info(
            "[InstanceCache] effective: ttl_hours=%s max_entries=%s "
            "(ttl source=%s; restart-required)",
            self._instance_cache_ttl_hours,
            self._instance_cache_max_entries,
            _cache_tier,
        )

        # Maps instance_id to the asyncio.Task currently running the graph for that instance
        # Used to cancel graph execution when stop is called
        self._graph_tasks: dict[str, asyncio.Task] = {}

        # Maps (instance_id, msg_id) to the created_at timestamp from first emission.
        # Persists across _process_message_internal calls so re-emitted messages
        # keep their original timestamp instead of getting a fresh one.
        self._original_timestamps: dict[str, str] = {}

        # Maps (instance_id, msg_id) to a content hash for deduplication.
        # Used to detect if a message was updated between streaming and final state.
        self._emitted_message_content: dict[str, str] = {}

        # Last context-usage token count broadcast per instance. Used to
        # suppress redundant context_usage SSE events (see
        # ``InstanceMessaging._emit_context_usage``).
        self._last_context_usage: dict[str, int] = {}

        # LLM concurrency setting
        self._llm_semaphore = asyncio.Semaphore(config.limits.llm_concurrency)

        # Create ONE shared database engine for all repositories
        # This prevents database lock contention when multiple components
        # (watchdog thread, async processors, etc.) access the same SQLite file
        #
        # Database backend is selected by ensemble_config:
        #   - ensemble_config.is_postgres  → sync PostgreSQL engine via psycopg
        #                                     (Phase 2 will introduce async sessions)
        #   - ensemble_config.is_sqlite (or None) → existing sync SQLite path
        if self._ensemble_config is not None and self._ensemble_config.is_postgres:
            from .repositories.factory import create_postgres_engine
            # Manager-engine pool knob (devops incident fix item #7):
            # thread the ladder-resolved value EXPLICITLY — the
            # ensemble.json EnsembleConfig passed below carries NO
            # .limits, so the factory cannot read the knob off it
            # (severed-knob defect: every tier silently degraded to the
            # default). ``self.config`` is the YAML Config whose limits
            # were boot-applied (apply_db_settings_overrides ran before
            # InstanceManager construction) — same read shape as
            # pool_orchestrator.py's worker-pool resolution.
            self._engine = create_postgres_engine(
                self._ensemble_config,
                manager_pool_size=self.config.limits.manager_pool_size,
            )
        else:
            db_config = DatabaseConfig.sqlite(db_path=str(self.db_path))
            self._engine = create_engine_from_config(db_config)
        
        # Create tables once for all repositories
        from sqlmodel import SQLModel

        # Import SchemaMigration to register it with SQLModel.metadata
        # This ensures the schema_migrations table is created
        from .migrations.models import SchemaMigration

        # Agent Snapshot v1 (PR3): register the snapshot models with
        # SQLModel.metadata BEFORE create_all so the `snapshots` /
        # `snapshot_embeddings` tables are created on fresh AND
        # existing PG databases (design-exploration §3.3 — no
        # _ensure_postgres_columns mirror for brand-new tables).
        #
        # Wave 3 R16: ``SnapshotUsageCounter`` is in the same
        # package; the include-block MUST add it so the
        # ``snapshot_usage_counters`` table joins ``create_all`` on
        # fresh DBs (PG) AND on the in-memory SQLite used by tests.
        from .repositories.snapshot.models import (  # noqa: F401
            Snapshot,
            SnapshotEmbedding,
            SnapshotUsageCounter,
        )

        # Section 1 / T4 — register the MaintenanceRun SQLModel with
        # ``SQLModel.metadata`` BEFORE ``create_all`` so the
        # ``maintenance_runs`` table + the partial unique index on
        # ``(section) WHERE status='running'`` + the composite
        # ``(section, completed_at)`` index are built on BOTH drivers
        # (PG and SQLite). No CREATE-TABLE mirror in
        # ``_ensure_postgres_columns`` — brand-new tables need none
        # (snapshot precedent verbatim, ``manager.py:530-546``). The
        # ONLY ``maintenance_runs`` entry in ``_ensure_postgres_columns``
        # is the ``expected_bytes`` int4→int8 widening DO block
        # (incident 2026-09-28, >2GiB dry-run byte totals). The canonical DDL
        # ``daemon/migrations/versions/20260927_000001_*.sql`` is doc
        # only — the runner is a NO-OP on PG. [AM-15, R-3 cite fix]
        from .repositories.maintenance_runs.models import (  # noqa: F401
            MaintenanceRun,
        )

        # Slice ⑥ (plugin subsystem): register the drift_events
        # model with ``SQLModel.metadata`` BEFORE ``create_all`` so
        # the table is created on BOTH drivers (snapshot precedent
        # for brand-new tables — no _ensure_postgres_columns
        # mirror). The SQLite-side canonical DDL lives at
        # ``daemon/migrations/versions/20261007_000001_create_drift_events.sql``.
        from .plugin_subsystem.drift_event_publisher import (  # noqa: F401
            DriftEvent,
        )

        # OAuth2 auth Phase 2 (T2.2): register the four auth models
        # with ``SQLModel.metadata`` BEFORE ``create_all`` so the
        # auth_sessions / auth_states / auth_bearer_tokens /
        # auth_bootstrap_consumption tables (+ their __table_args__
        # indexes) are created on BOTH drivers at manager init
        # (snapshot/maintenance_runs precedent for brand-new tables —
        # no _ensure_postgres_columns mirror; D17 inert-tables posture:
        # created on both backends, never touched while auth is OFF).
        # The SQLite-side canonical DDL auto-applies via the migration
        # runner from ``daemon/migrations/versions/20261011_0300*.sql``.
        from .repositories.auth_session.models import (  # noqa: F401
            AuthBootstrapConsumption,
            AuthSession,
            AuthState,
            BearerToken,
        )

        # OAuth2 auth Phase 3 (T3.11 / D20a): register the MODULE-OWNED
        # MCP-KB key model — a separate lane's store (own per-table
        # migration 20261011_030100_create_mcp_kb_keys.sql), created on
        # BOTH drivers, INDEPENDENT of auth.enabled (FR-42: the module
        # lane exists identically in both auth states; D20a: no
        # cross-store lookups — the auth lanes never read this table).
        from .repositories.mcp_kb_keys.models import (  # noqa: F401
            McpKbKey,
        )

        # Completion-subsystem Proposal B PR1 (mission-record anchor):
        # the two mission-record tables are registered with
        # ``SQLModel.metadata`` BEFORE ``create_all`` so they are created
        # on BOTH drivers at manager boot (snapshot/maintenance_runs
        # precedent for brand-new tables — no _ensure_postgres_columns
        # mirror for the tables themselves). The registration import now
        # lives in ``daemon/repositories/__init__.py`` (the 8/8 sibling
        # new-table convention) — this module imports that package, so
        # the models are registered before ``create_all`` runs. The
        # SQLite-side canonical DDL auto-applies via the migration runner
        # (20261025_122631_create_mission_records.sql +
        # 20261025_122700_create_mission_commissions.sql). PR1 contract:
        # mints write, NOTHING reads these tables for decisions (the
        # ENSEMBLE_MISSION_RECORDS mode ladder ships default ``dry``).
        # NAME COLLISION (read-only note): the legacy mission READ-MODEL
        # is the ``MissionRecord`` dataclass at
        # ``daemon/services/mission_resolver.py:241`` (wired at
        # ``api.py:3132``) — a DIFFERENT symbol from the
        # ``mission_records`` table registered here. No module imports
        # both, so no import alias is needed.
        from .models.app_settings import AppSetting  # noqa: F401  # db-backed-settings P1: register app_settings before create_all
        # resource-cost-control Phase 1: register the 4 observability
        # tables BEFORE create_all so the PG boot path lands them on
        # existing PG databases (SQLModel.metadata.create_all is the
        # PG source-of-truth per architecture-recommendation §2.4).
        # SQLite path is the migration runner below.
        from .models.resource_monitor import (  # noqa: F401  # resource-cost-control P1: register before create_all
            ResourceDaemonBucket,
            ResourceInstanceSample,
            ResourcePidMap,
            ResourceLimitPolicy,
        )
        # ari-tools Phase 1 (the Workbook): register the 3 board tables
        # BEFORE create_all so the PG boot path lands them on existing PG
        # databases (SQLModel.metadata.create_all is the PG
        # source-of-truth per the app_settings / resource_monitor
        # precedent). Brand-new tables need no
        # ``_ensure_postgres_columns`` mirror. The SQLite path is the
        # migration runner below
        # (20261020_060000_create_board_tables.sql).
        from .models.board import (  # noqa: F401  # ari-tools P1: register before create_all
            BoardItem,
            BoardNote,
            BoardItemTag,
        )
        # bash-tool orphan reaper Phase 1 (plan 1.1): register
        # BashSpawnRecord BEFORE create_all so the PG boot path lands
        # the bash_spawn_registry table on existing PG databases
        # (SQLModel.metadata.create_all is the PG source-of-truth per
        # the app_settings / resource_monitor / board precedent).
        # Brand-new table ⇒ NO _ensure_postgres_columns mirror; SQLite
        # path is the migration runner below
        # (20261031_110000_create_bash_spawn_registry.sql).
        # disk-watchdog v2.1 (requirement A): the SIBLING path-hint table
        # registers beside it — same brand-new-table convention (PG via
        # create_all, NO mirror); SQLite path is
        # 20261220_120000_create_bash_spawn_path_hints.sql.
        from .repositories.bash_spawn.models import (  # noqa: F401  # bash-tool orphan reaper P1
            BashSpawnPathHint,
            BashSpawnRecord,
        )
        # project-skill-loader Phase 4 — A10 SITE 5: register the 3
        # lane tables BEFORE create_all. Per the corrected A10 ruling
        # this registration (not the ``_ensure_postgres_columns``
        # mirror) is the OPERATIVE fresh-PG-table artifact — create_all
        # runs next and lands the tables on existing PG databases
        # exactly like the board tables above. The SQLite path is the
        # Phase-1 .sql files (20261031_120000/120001/120002); the
        # mirror entries in ``_ensure_postgres_columns`` are the
        # defense-in-depth belt.
        from .repositories.project_skill_file.models import (  # noqa: F401  # psl P4: register before create_all
            ProjectSkillEmbedding,
            ProjectSkillFile,
            ProjectSkillUsageRecord,
        )
        # Memoir Store v1 Phase 1 (T1.3): register the 4 memoir tables
        # BEFORE create_all so the PG boot path lands them on existing PG
        # databases (SQLModel.metadata.create_all is the PG
        # source-of-truth per the app_settings / resource_monitor /
        # board / bash_spawn / PSL precedent). The SQLite path is the
        # Phase-1 .sql file (20261105_102821_create_memoir_tables.sql).
        # The PG-only ``tsv`` generated column is NOT a model (SQLite has
        # no to_tsvector) — it is added by the ``_ensure_postgres_columns``
        # ensure below.
        from .repositories.memoir.models import (  # noqa: F401  # memoir P1: register before create_all
            MemoirEpisode,
            MemoirPersona,
            MemoirPersonaVersion,
            MemoirSynthesis,
        )
        # Memoir Store v2 Phase 1 (T1.3): register the SIX v2 substrate
        # tables BEFORE create_all so the PG boot path lands them on
        # existing PG databases (SQLModel.metadata.create_all is the PG
        # source-of-truth per the app_settings / resource_monitor /
        # board / bash_spawn / PSL / memoir-v1 precedent).
        #
        # V2-D 1.2: these are BRAND-NEW tables, so they carry NO
        # ``_ensure_postgres_columns`` entry — ``create_all`` OWNS them.
        # Only the EVOLUTION of an EXISTING table (the four new
        # ``memoir_episodes`` columns) needs the ensure, and that is the
        # two-entry pair added below.
        #
        # The SQLite path is the Phase-1 .sql file
        # (20261109_021154_create_memoir_v2_tables.sql).
        from .repositories.memoir.models import (  # noqa: F401  # memoir v2 P1: register before create_all
            MemoirJevLedger,
            MemoirLine,
            MemoirProposalLedger,
            MemoirReflectionState,
            MemoirStar,
            MemoirStarAlias,
        )
        # POK Phase 1 (project-operating-knowledge, user GO
        # 2026-11-07): register the 2 lane tables BEFORE create_all so
        # the PG boot path lands them on existing PG databases
        # (SQLModel.metadata.create_all is the PG source-of-truth per
        # the app_settings / resource_monitor / board / bash_spawn /
        # PSL / memoir precedent). Brand-new tables ⇒ NO
        # ``_ensure_postgres_columns`` mirror; SQLite path is the
        # Phase-1 .sql files (20261107_110001 / 20261107_110002).
        # B7: AC9 = scratch-PG boot materializes BOTH tables.
        from .repositories.pok.models import (  # noqa: F401  # pok P1: register before create_all
            ProjectOperatingKnowledge,
            ProjectOperatingKnowledgeEmbedding,
        )
        # Agent group chat Phase 2 / P1 (user-ratified design,
        # 2026-11-15): register the 3 room substrate tables BEFORE
        # create_all so the PG boot path lands them on existing PG
        # databases (SQLModel.metadata.create_all is the PG
        # source-of-truth per the app_settings / resource_monitor /
        # board / bash_spawn / PSL / memoir / POK precedent).
        # Brand-new tables ⇒ NO ``_ensure_postgres_columns`` mirror;
        # SQLite path is the ONE multi-table .sql file
        # (20261115_080000_create_chatroom_tables.sql — the ratified
        # single-file-3-tables precedent: board / memoir-v2).
        from .repositories.room.models import (  # noqa: F401  # group-chat P1: register before create_all
            ChatRoom,
            ChatRoomMember,
            RoomMessage,
        )
        # tool-usage P1 (decision-support metrics): register the aggregated
        # ledger table BEFORE create_all so the PG boot path lands it on
        # existing databases (SQLModel.metadata.create_all is the PG
        # source-of-truth precedent). Brand-new table ⇒ NO
        # ``_ensure_postgres_columns`` mirror; the SQLite path is
        # 20261121_020000_create_tool_usage_daily.sql. (decision-support)
        from .repositories.tool_usage.models import (  # noqa: F401  # tool-usage P1: register before create_all
            ToolUsageDaily,
        )
        # engine-arc Phase 1 (Substrate, T1.5): register the 2 engine
        # substrate tables BEFORE create_all so the PG boot path lands
        # them on existing PG databases (SQLModel.metadata.create_all is
        # the PG source-of-truth per the app_settings / resource_monitor /
        # board / bash_spawn / PSL / memoir / POK / room precedent).
        # Brand-new tables ⇒ NO ``_ensure_postgres_columns`` mirror;
        # the SQLite path is the two Phase-1 .sql files
        # (20261121_120000_create_engine_jobs.sql +
        # 20261121_120001_create_engine_runs.sql).
        #
        # Dormancy: this block only MATERIALIZES the substrate. Nothing
        # executes — no tick loop, no dispatch, no execute_fn call path
        # exists in the Phase-1 tree (acceptance gate AC7).
        from .repositories.engine.models import (  # noqa: F401  # engine-arc P1: register before create_all
            EngineJob,
            EngineRun,
        )
        # husk-recovery A0: register the ledger table BEFORE create_all so
        # the PG boot path materializes it on existing PG databases. Precedent:
        # the POK ledger (``POKWriteGateLedger``) rides the module import at
        # ``from .repositories.pok.models import ...`` above — same pattern,
        # one explicit import here because the ledger has its own module.
        # Brand-new table ⇒ NO ``_ensure_postgres_columns`` mirror; the
        # SQLite path is 20261128_132500_create_husk_recovery_ledger.sql.
        from .repositories.husk_recovery.models import (  # noqa: F401  # husk-recovery A0: register before create_all
            HuskRecoveryLedger,
        )

        # interactive-qa-live-views (iqlv-data module): register the 4
        # core tables BEFORE create_all so the PG boot path lands them
        # on existing PG databases (brand-new tables — NO
        # _ensure_postgres_columns mirror; snapshot precedent).
        from .repositories.live_view_interactive.models import (  # noqa: F401
            LiveViewInteractiveAnswer,
            LiveViewInteractiveCommit,
            LiveViewInteractiveQuestion,
            LiveViewInteractiveView,
        )

        # chat-bound-instance-lifecycle P1: register the supersession
        # record table BEFORE create_all so the PG boot path
        # materializes it on existing PG databases. Precedent: the
        # husk-recovery ledger import above — same pattern, one
        # explicit import here because the record has its own module.
        # Brand-new table ⇒ NO ``_ensure_postgres_columns`` mirror; the
        # SQLite path is 20261213_171634_create_instance_supersessions.sql.
        from .repositories.supersession.models import (  # noqa: F401  # chat-bound P1: register before create_all
            InstanceSupersession,
        )

        # disk-watchdog (system-disk-metric-alert, DATA lane): register
        # the 5 new tables BEFORE create_all so the PG boot path lands
        # them on existing PG databases (the app_settings /
        # resource_monitor / live_view_interactive precedent). Brand-new
        # tables — NO _ensure_postgres_columns mirror. The SQLite path is
        # 20261213_161500_create_disk_watchdog.sql (+ the K2 backoff
        # table in 20261214_070000_create_disk_watchdog_backoff.sql).
        from .models.disk_watchdog import (  # noqa: F401
            DiskWatchdogAlert,
            DiskWatchdogBackoff,
            DiskWatchdogLaneAnchor,
            DiskWatchdogLaneState,
            DiskWatchdogNotice,
            DiskWatchdogSample,
            DiskWatchdogWatcher,
        )

        # todo-store-core (per-instance todo store persistence): register
        # the durable todo-graph table BEFORE create_all so the PG boot
        # path materializes it on existing PG databases (the
        # app_settings / resource_monitor / disk_watchdog precedent).
        # Brand-new table ⇒ NO ``_ensure_postgres_columns`` mirror; the
        # SQLite path is 20261218_120000_create_instance_todo_graphs.sql.
        from .repositories.todo_graph.models import InstanceTodoGraph  # noqa: F401  # todo-store-core: register before create_all

        # satellites Phase-1 (kingdom-node start-time ensure, ops/audit
        # slice): register the satellite audit ledger BEFORE create_all so
        # the PG boot path lands the table on existing PG databases (the
        # app_settings / resource_monitor / board / memoir / notify_audit
        # precedent — SQLModel.metadata.create_all is the PG source of
        # truth). Brand-new table ⇒ NO ``_ensure_postgres_columns`` mirror;
        # the SQLite path is 20261219_120000_create_satellite_audit_events.sql.
        # The ensure task is scheduled AFTER this registration, so the FIRST
        # audit write on a fresh boot can never be audit-less (NC14).
        from .repositories.satellites.models import (  # noqa: F401  # satellites P1: register before create_all
            SatelliteAuditEvent,
        )

        # L3: the backoff table is boot-critical (a missing row re-admits
        # the dispatch storm) — fail the boot loudly if it is not regged.
        assert "disk_watchdog_backoff" in SQLModel.metadata.tables
        # disk-watchdog v2.1 (requirement A): the spawn path-hint sibling
        # table must be registered beside bash_spawn_registry — a missing
        # table would fail every hint insert at the bash seam (fail-open,
        # so silent) and leave the owner tap without attribution input.
        assert "bash_spawn_path_hints" in SQLModel.metadata.tables
        SQLModel.metadata.create_all(self._engine)

        # Run file-based migrations using MigrationRunner
        from .migrations.runner import MigrationRunner
        migration_runner = MigrationRunner(self._engine)
        applied = migration_runner.run_pending_migrations()
        if applied:
            logger.info(f"Applied {len(applied)} migrations: {applied}")

        # ── SYSTEM-LEVEL COMMISSION #2 (D2 / D-XR-14): the GUARDED
        # system-room index creation. UNCONDITIONAL — SQLite AND
        # PostgreSQL — because the .sql record is MANUAL-only (never
        # auto-applied) and the SQLite path on an EXISTING database has
        # no other creator. Fail-soft: a duplicate-rows failure warns
        # ("... reconcile required") and the boot continues; Phase 3
        # re-attempts it at the end of a successful reconcile.
        self._ensure_system_room_unique_index()

        # Postgres-specific schema evolution. create_all() only creates
        # tables that don't exist — it does NOT add columns to existing
        # tables, and the migration runner skips non-SQLite engines. So
        # for production Postgres we explicitly add columns that
        # newer code depends on.
        #
        # Currently this only adds task.last_heartbeat_at (the
        # per-task liveness signal for StaleTaskRecovery — see
        # docs/bugs/child-completion-report-lost-under-concurrent-task-processing.md
        # §9.1 and the per-instance guard follow-up). The IF NOT EXISTS
        # clauses make the call idempotent — safe to re-run on every
        # startup.
        if self._ensemble_config is not None and self._ensemble_config.is_postgres:
            self._ensure_postgres_columns()
            # Phase 4: drop the legacy completion-state columns on
            # PostgreSQL. The SQLite migration runner NO-OPs on
            # PostgreSQL (runner.py lines 446-448), so the equivalent
            # ALTER TABLE ... DROP COLUMN IF EXISTS statements are
            # executed here. Idempotent via IF EXISTS.
            self._ensure_postgres_drop_legacy_columns()
            # ── The keepsake-proposal DECISION columns (the review axis) ──
            # A SEPARATE, fail-soft ensure — NOT the shared statement list.
            # The shared list of ``_ensure_postgres_columns`` runs inside
            # ONE transaction: a single bad entry there aborts the whole
            # boot and rolls back every OTHER lane's ensure statement. This
            # lane's DDL therefore runs in its own transaction with its own
            # try/except, so a failure is CONTAINED (a warning; the boot
            # continues) instead of taking the other lanes' schema with
            # it. RELEASE-GATED: the live daemon runs OLDER code, so the
            # columns exist only after a daemon built from this source
            # boots — until then a review attempt degrades to a typed
            # refusal, never a crash.
            self._ensure_memoir_proposal_decision_columns()
            # ── Phase 5: drop the seven legacy job_queue_items columns ──
            # (status, started_at, completed_at, result_summary,
            # error_message, cancelled_at, failed_at). admission_state
            # is the sole authority after Phase 4 cleanup.
            #
            # Phase 5 Batch 2 activated: JobItem SQLModel no longer
            # maps the seven legacy columns (see
            # daemon/repositories/job_queue/models.py — the
            # ``status`` field and the six timing/result columns
            # have been removed; the ``status`` indexes are gone).
            # The migration runner is a NO-OP on PostgreSQL, so the
            # equivalent ALTER TABLE ... DROP COLUMN IF EXISTS
            # statements run here at startup via
            # ``_ensure_postgres_drop_admission_legacy()``. See its
            # docstring for idempotency and lock-cost notes.
            #
            # The legacy ``JobStatus`` enum was removed in Phase 7b; callers
            # now use inline status string literals or the
            # ``_ADMISSION_TO_LEGACY_STATUS`` map. Activating the
            # column drop here is safe because those callers either
            # (a) interpolate the legacy value strings into a
            # ``status`` parameter that is read-only after the drop
            # (DEAD column, missing on PG) — handled by the PG
            # helper's IF EXISTS clauses — or (b) were migrated in
            # Phase 7b. The smoke tests in Task 5 confirm the helper
            # activates without ORM-level errors against a fresh
            # database; the production readers are out of scope for
            # this batch.
            self._ensure_postgres_drop_admission_legacy()

        # ── tool-usage P1 (decision-support metrics): off-loop flusher ────
        # The observation tap fans out into the flusher's counter map; the
        # flusher drains via asyncio.to_thread on its OWN supervisor task
        # (NOT manager._background_tasks — A-5c cancel-without-drain). The
        # api.py lifespan drains it explicitly BEFORE dispose_db_pools.
        # Every failure here is contained — a measurement substrate never
        # aborts boot. (decision-support: layer-2 candidacy data)
        try:
            from .repositories.tool_usage.repository import ToolUsageRepository
            from .services.tool_usage_observation import (
                ToolUsageFlusher,
                is_collection_enabled,
                register_sink,
            )

            self._tool_usage_repository = ToolUsageRepository(self._engine)
            self._tool_usage_flusher = ToolUsageFlusher(self._tool_usage_repository)
            register_sink(self._tool_usage_flusher.ledger_sink)
            self._tool_usage_flusher.start()
            logger.info(
                "[ToolUsage] collection %s (decision-support metrics substrate)",
                "ON" if is_collection_enabled() else "OFF",
            )
        except Exception as exc:  # noqa: BLE001 — substrate never aborts boot
            logger.warning("[ToolUsage] flusher startup failed: %s", exc)
            self._tool_usage_flusher = None

        # ── Memoir Store v1 (memoir P1) — the persona seed ────────────────
        # Boot order (AM-11): (1) model registration → (2) create_all →
        # (3) the migration runner → (4) _ensure_postgres_columns (the
        # memoir tsv ALTER + GIN) → (5) the persona seed → (6) the
        # embedding worker task starts LAST (the api.py lifespan).
        #
        # The seed is an INSERT into ``memoir_persona_versions``, so it
        # CANNOT run before (2). It runs on BOTH drivers — the migration
        # runner is SQLite-only, so a migration-carried INSERT would
        # never seed PostgreSQL (the operative driver).
        #
        # The seed is KNOB-INDEPENDENT (flag #13): the kill-switch gates
        # the SURFACES, not the substrate. It runs with the knob OFF.
        #
        # A SEED FAILURE NEVER ABORTS THE BOOT (D1.13 / AM-39): the
        # persona is CONTENT, not schema. ``seed_persona_if_absent``
        # logs ``WARNING [Memoir] persona seed failed: <exc>`` and
        # returns None; the boot continues and the briefing renders its
        # keepsakes-only stable zone with the "persona unavailable"
        # prefix.
        from .repositories.memoir.seed import seed_persona_if_absent

        seed_persona_if_absent(self._engine)

        # ── tool-usage P3 (decision-support metrics): daily digest seeder ─
        # Boot-time idempotent seeder (D-10) — creates the daily 08:00
        # Asia/Ho_Chi_Minh digest schedule row before lifespan start_all()
        # (manager.py ~16945) so it registers + starts automatically at
        # promote. Builds its own repos from self._engine (D-1); never
        # reads self._project_repository (not yet assigned at this site).
        # Every failure is contained — a measurement substrate never
        # aborts boot. (decision-support: layer-2 candidacy data)
        try:
            from .repositories.source.seed import seed_tool_usage_digest_schedule

            seed_tool_usage_digest_schedule(self._engine)
        except Exception as exc:  # noqa: BLE001 — substrate never aborts boot
            logger.warning("[ToolUsageDigest] seeder startup failed: %s", exc)

        # ── Central Maintenance System (P1): weekly trigger chain ─────────
        # The chain is ONE self-rescheduling one-shot row whose ``run_at``
        # is rewritten at each fire.  This boot hook is the chain's
        # survival net: it runs BEFORE any adapter exists (sources start
        # later, at the api lifespan's ``manager.start_sources()``), so it
        # must NEVER blanket-re-mint a past ``run_at`` — that would
        # pre-empt the adapter's past-due auto-fire and silently skip the
        # missed week (BR-1 / R-P1-8).  The guard is ARCHIVE-AWARE: an
        # archived CANCELLED chain is never revived, an archived STOPPED
        # chain is revived only when its snapshot carries a chain block
        # (BR-3).
        #
        # Every failure is contained — a trigger chain never aborts boot.
        try:
            from .repositories.source.maintenance_seed import (
                seed_central_maintenance_schedule,
            )

            outcome = seed_central_maintenance_schedule(self._engine)
            if outcome is not None:
                logger.info(
                    "[CentralMaintenance] chain guard: action=%s source_id=%s "
                    "run_at=%s (%s)",
                    outcome.action,
                    outcome.source_id,
                    outcome.run_at,
                    outcome.detail,
                )
        except Exception as exc:  # noqa: BLE001 — a trigger chain never aborts boot
            logger.warning("[CentralMaintenance] chain guard failed: %s", exc)

        # ── The memoir kill-switch line (once per boot) ───────────────────
        # The knob's resolved state is emitted ONCE at boot so the
        # "unset ⇒ ENABLED by default" default is never silent (D0.7 /
        # AM-26). The VALUE is never cached here — every consumer reads
        # the knob at CALL TIME (D0.5 / AM-27).
        try:
            from .tools.memoir_knob import emit_boot_state

            # ``self.config`` is the daemon ``Config`` (the object that
            # carries the ``memoir:`` section). ``self._ensemble_config``
            # is the DATABASE-BACKEND config — a different object, and
            # it has no ``memoir`` section.
            emit_boot_state(getattr(self, "config", None))
        except Exception as exc:  # noqa: BLE001 — a knob line never aborts boot
            logger.error("[Memoir] kill-switch resolution failed: %s", exc)

        # ── Database Tool Category (Phase 2) ──────────────────────────────
        # ConnectionPoolManager is a shared singleton at the manager level (C3)
        # so N instances share M connection pools instead of proliferating them.
        # Both the repository and the pool manager need access to the engine,
        # which is why this block sits here, after engine/migrations/columns.
        # Imports are inline to avoid circular dependencies at module load time.
        from .services.tmp_image_store import TmpImageStore
        # Accept the shared store when wired by the lifespan; tests and
        # direct ``InstanceManager(...)`` callers may leave ``None`` and
        # the public property returns ``None`` (tool-layer fails closed).
        self._tmp_image_store: "TmpImageStore | None" = tmp_image_store

        # live-view subsystem (Phase 1, 2026-10-07) — same
        # injection shape as ``_tmp_image_store``. The lifespan
        # builds the service in daemon/api.py once the manager
        # is alive (so the project-workdir resolvers can read
        # the live project repo) and threads it through here; the
        # ``view_link`` tool factory reads it via the public
        # property ``manager.live_views_service``. Tests that
        # construct ``InstanceManager`` directly may leave
        # ``None`` and the tool returns a typed error envelope.
        from .services.live_views import LiveViewsService
        self._live_views_service: "LiveViewsService | None" = live_views_service
        # P2 of live-view-passcode: the passcode substrate
        # mirrors the live_views_service injection shape. The
        # tool reads it via ``manager.view_passcode_service``;
        # the router reads it off ``app.state.view_passcode_service``
        # (same instance). ``None`` default keeps tests that
        # build ``InstanceManager`` directly working without
        # a cipher.
        from .services.view_passcode_service import ViewPasscodeService
        self._view_passcode_service: "ViewPasscodeService | None" = (
            view_passcode_service
        )

        from .sources.credentials import CredentialManager
        if credential_manager is None:
            credential_manager = CredentialManager()
        self._credential_manager = credential_manager

        from .repositories.db_connection.repository import DbConnectionRepository
        self._db_connection_repository = DbConnectionRepository(self._engine)

        from .services.db_pool_manager import ConnectionPoolManager
        self._db_pool_manager = ConnectionPoolManager(
            self._db_connection_repository,
            self._credential_manager,
        )

        # ── Infra asset repository (shared singleton) ────────────────
        # One repository at the manager level, bound to the shared
        # engine — every instance and every tool call goes through
        # this single object (C3: prevents per-instance engine
        # allocation / lock contention). Tables are created by the
        # MigrationRunner via the infra-info migration, so
        # ``create_tables=False`` here. The default type registry
        # (``server``, ``k8s_cluster``, ``datacenter``, …) is
        # seeded idempotently on every startup by
        # :meth:`_bootstrap_infra_types` (called below with
        # try/except) — the inline ``bootstrap_default_types()``
        # call that used to live here was the C1 bug (it bypassed
        # the fault-tolerance wrap).
        self._infra_repository = create_infra_repository(
            engine=self._engine,
            create_tables=False,
        )

        # ── Shared Context Metadata repository (shared singleton) ──
        # One repository at the manager level, bound to the shared
        # engine (C3 — same singleton rationale as ``_infra_repository``).
        # Table is created by ``SQLModel.metadata.create_all()`` at
        # startup — no migration file required. ``create_tables=False``
        # here matches the ``_infra_repository`` wiring immediately
        # above. The model was imported at module level so it is
        # registered with ``SQLModel.metadata`` before ``create_all()``
        # runs.
        self._shared_meta_kv_repo = create_shared_meta_kv_repository(
            engine=self._engine,
            create_tables=False,
        )

        # NEW: Message queue repository for SQLModel-based operations
        self._queue_repository = create_message_queue_repository(engine=self._engine, create_tables=False)

        # Report-injection queue repository. Backs the DB-backed, queued,
        # persistent report-delivery path (the deadlock fix for
        # parent-waits-for-child when the parent holds its graph turn
        # open). Shares the engine with the other repos. The
        # ``report_injections`` table is created by
        # ``SQLModel.metadata.create_all()`` (model registered via
        # ``daemon/repositories/__init__.py``).
        self._report_injection_repo = ReportInjectionRepository(engine=self._engine)

        # Message-metadata side table (Phase 1 C2 — langgraph-checkpoint-perf).
        # SYNC repo (decisions.md D14) that backs the ``MessageTapSlot``
        # at the 4 approved tap sites (entry path, agent_node single-return,
        # 2 compaction sites — decisions.md D1). ``create_tables=False``
        # because the manager-level ``SQLModel.metadata.create_all()``
        # at line ~445 already created the table from the registered
        # model — see ``daemon/repositories/message_metadata/__init__.py``.
        # The repo is the read primitive for the PR3 C1 read-flip (PR2
        # ships the primitive without callers — Hard Constraint #1).
        self._message_metadata_repo = create_message_metadata_repository(
            engine=self._engine,
            create_tables=False,
        )

        # Mission-record anchor (completion-subsystem Proposal B PR1).
        # The SINGLE WRITER for ``mission_records`` /
        # ``mission_commissions`` — the commissioning lanes call it
        # through the fail-open wrappers in
        # :mod:`daemon.services.mission_record_service`. The mode ladder
        # (``ENSEMBLE_MISSION_RECORDS=off|dry|enforce``) is resolved
        # ONCE at boot and cached (restart-read; ship default ``dry`` =
        # mints write, NOTHING reads — zero behavior change).
        self._mission_record_service = MissionRecordService(self._engine)

        # F5 (house switch pattern): resolve the mission-records mode
        # ladder ONCE, at boot, OUTSIDE any swallow-envelope — an
        # unrecognized ``ENSEMBLE_MISSION_RECORDS`` token raises a LOUD
        # ValueError here, so an operator typo fails the daemon start
        # (exactly like the other kill-switches) instead of silently
        # degrading a live lane. The resolver CACHES the value
        # (restart-read): a mid-run env mutation can no longer flip it.
        # Bound ONCE here — the backfill block below reuses the local
        # instead of re-resolving (the resolver is cached, so the two
        # are equivalent; binding keeps the boot read explicit).
        _mission_records_mode = resolve_mission_records_mode()

        # F5 (the operator's boot observable): ONE INFO line naming the
        # RESOLVED mode, so an operator can tell ``dry`` from ``enforce``
        # from the boot log ALONE (the enforce-promotion runbook §1.1
        # reads this line).
        #
        # EMITTED ONLY WHEN THE MODE IS NOT ``off``: under ``off`` the
        # lane is inert, so there is NO mission-records boot line at all
        # — and that ABSENCE is the signal (the other two observables —
        # the enforce boot backfill line and the sweep's ``(mode=…)``
        # field — are silent under ``off`` too).
        #
        # SIDE-EFFECT-FREE: a logger call only — no read, no write, no
        # probe. It sits OUTSIDE every swallow envelope (the backfill
        # block's ``try`` starts below), so it is emitted even if the
        # backfill itself fails. An UNRECOGNIZED
        # ``ENSEMBLE_MISSION_RECORDS`` token raises the loud ValueError
        # at the resolver line ABOVE, OUTSIDE any envelope — the daemon
        # does not start, so "daemon up + no line" means ``off``, and
        # "daemon not up" means a bad token (or another boot failure).
        if _mission_records_mode != MissionRecordMode.OFF:
            logger.info(
                "mission_records: mode resolved (mode=%s)",
                _mission_records_mode,
            )

        # ── Proposal B PR1 — adoption-delta (b): advisory nudge-commission
        # backfill (mode-gated: PR3 makes it COMMITTING in enforce) ────
        # Best-effort historical coverage of the existing
        # ``instance_ops_audit`` nudge rows (the tiny surface: 6 rows / 1
        # committed nudge all-time): committed non-dry nudges whose
        # target is STILL NON-TERMINAL mint ADVISORY commission rows
        # (``provenance='backfill'``, deterministic ids, EXCLUDED from
        # routing authority forever). IDEMPOTENT (deterministic UUID5
        # commission ids + epoch-0 resolve-if-none). NEVER breaks boot:
        # the envelope swallows everything but logs loudly.
        #
        # MODE LADDER (PR3 — proposal-b §5.2 + the PR1 notes §(b)):
        # * ``off``     — skipped entirely (no mints, no reads, no
        #                 backfill).
        # * ``dry``     — the ship default: DRY-RUN ONLY (the loggable
        #                 plan; zero writes).
        # * ``enforce`` — the COMMITTING run (``dry_run=False``): the
        #                 advisory rows are minted at boot. IDEMPOTENT:
        #                 a re-boot re-derives the SAME UUID5 ids and
        #                 pre-checks them (conflict = no-op), so every
        #                 subsequent boot is a no-op scan.
        # RETENTION STORY: advisory rows are DURABLE by design — they
        # are the historical ledger ("if dropped, the ledger is worse
        # than no ledger"); there is NO pruning/TTL. They are excluded
        # from EVERY read that consults commissions (routing, census
        # record-leg, quiet, L3 hold — and the to-come sweep) by the ONE
        # consistent ``advisory_backfill = False`` predicate, so their
        # persistence is audit-only and can never arm a gate.
        #
        # ORDERING (independent-review F1): this block runs AFTER the
        # ``self._mission_record_service`` assignment above. It used to
        # sit next to the migration block (≈200 lines EARLIER), where
        # ``self._mission_record_service`` did not exist yet — the
        # resulting AttributeError was swallowed by the boot envelope
        # below, so the documented dry-run plan NEVER ran and never
        # logged on the default ``dry`` path.
        try:
            if _mission_records_mode == MissionRecordMode.ENFORCE:
                # SYNC context (manager __init__ — the migration block
                # above is sync too): call the backfill directly. The
                # COMMITTING run (writes; idempotent on re-boot).
                _backfill = (
                    self._mission_record_service.backfill_advisory_nudge_commissions(
                        dry_run=False,
                    )
                )
                if _backfill.get("scanned"):
                    logger.info(
                        "mission_records: advisory nudge-commission "
                        "backfill COMMITTED run (enforce boot): %s",
                        _backfill,
                    )
            elif _mission_records_mode == MissionRecordMode.DRY:
                # SYNC context (manager __init__ — the migration block
                # above is sync too): call the backfill directly. The
                # DRY-RUN preview (the PR1/PR2 boot posture).
                _backfill = (
                    self._mission_record_service.backfill_advisory_nudge_commissions(
                        dry_run=True,
                    )
                )
                if _backfill.get("scanned"):
                    logger.info(
                        "mission_records: advisory nudge-commission backfill "
                        "dry-run plan: %s",
                        _backfill,
                    )
            # ``off`` — skipped entirely.
        except Exception as _backfill_exc:  # noqa: BLE001 — never break boot
            logger.warning(
                "mission_records: backfill failed at boot (ignored): "
                "%s: %s",
                type(_backfill_exc).__name__,
                _backfill_exc,
            )

        # Instance UI preferences (pin + color tag). Global-scope table
        # keyed by instance_id; merge happens at the API router layer so
        # the repository stays generic. Shares the engine with the
        # other repos. The ``instance_ui_prefs`` table is created by
        # ``SQLModel.metadata.create_all()`` (model registered via
        # ``daemon/repositories/__init__.py``).
        self._instance_ui_prefs_repo = InstanceUiPrefsRepository(engine=self._engine)

        # Service-tool store (service-tool Phase 1.C.13 — wiring 1.A's
        # repo + 1.B's manager into the facade). ``ServiceRepo`` is
        # the frozen-interface (F3) sync store for the
        # ``service_tracking`` table; ``ServiceToolManager`` is the
        # manager-held facade (NOT a module singleton) the five
        # ``service_*`` tools dereference at CALL time via
        # ``manager._service_tool_manager``. The cap + kill-switch
        # come from the 1.C config knobs
        # (``ServicesConfig.service_tool.*``, fail-fast at boot);
        # the D6 reconcile sweep injects ``_service_tool_repo``
        # directly (A9 — narrowest collaborator) from the api
        # lifespan.
        self._service_tool_repo = ServiceRepo(engine=self._engine)
        from .services.service_tool_manager import ServiceToolManager
        self._service_tool_manager = ServiceToolManager(
            repo=self._service_tool_repo,
            cap=self.config.services.service_tool.max_concurrent,
            enabled=self.config.services.service_tool.enabled,
        )

        # Fast-path hint set for the report-injection drain: holds the
        # parent instance ids that have at least one PENDING
        # ``report_injections`` row. Bumped post-commit in
        # ``child_reports._dispatch_post_commit_side_effects`` and
        # discarded by ``ReportInjectionSlot.drain`` once a DB drain
        # confirms empty. Best-effort (the DB claim is the source of
        # truth) — lets the per-LLM-call drain skip the DB round-trip
        # for instances with no pending reports.
        self._report_injection_pending: set[str] = set()

        # P3 / decision (f) / D-P3.9 — the deferred DELETE_PHASE
        # doomed-id list (set by discard_on_startup's CAPTURE_PHASE;
        # consumed by the lifespan startup hook's deferred DELETE).
        # Empty list when the operator's config gate disables the
        # wipe (QUEUE_DISCARD_ON_STARTUP=false) or no rows match
        # the doomed predicate.
        self._pending_doomed_ids: list[str] = []
        
        # discard_on_startup: safe "backlog clear". Clears only unstarted
        # / terminal work (PENDING tasks + their messages); RUNNING and
        # PAUSED tasks (and the messages backing them) are preserved so:
        #   * a paused instance still blocks system_defer_queue after
        #     restart (the defer idle gate reads the task table), and
        #   * a paused instance can still be resumed after restart
        #     (its backing message survives), and
        #   * StaleTaskRecovery can still find in-flight RUNNING tasks.
        # The previous implementation wiped the task + message tables
        # unconditionally, which orphaned paused instances on restart.
        if config.queue.discard_on_startup:
            # F-1 (durability-f1-f2 / phase1, plan §2a, §13a): capture
            # the boot epoch BEFORE the queue wipe so consumers (the
            # auto-continue boot pass at api.py:1553, etc.) observe a
            # consistent epoch across the wipe. Lazy import avoids any
            # module-load-time cycle. Best-effort: failure to capture
            # is swallowed (the function is non-raising in practice;
            # the try/except is a belt for unexpected DB / engine
            # states) and consumers fall back to ``None``.
            # Post-review fix: the resolution itself lives INSIDE the
            # try (review yellow #1) — with the name resolved after
            # the except, a lazy-import failure left ``get_boot_epoch``
            # unbound and the NEXT reference raised NameError,
            # crashing ``InstanceManager.__init__`` and defeating the
            # swallow-to-None contract. A boot must never die because
            # boot_epoch failed.
            _boot_epoch = None
            try:
                from daemon.services.boot_epoch import (
                    capture_boot_epoch as _capture_boot_epoch,
                    get_boot_epoch as _get_boot_epoch,
                )
                _capture_boot_epoch(self._engine)
                _boot_epoch = _get_boot_epoch()
            except Exception as _boot_epoch_err:
                logger.warning(
                    f"discard_on_startup: capture_boot_epoch failed "
                    f"({_boot_epoch_err!r}) — the boot-recovery discard will "
                    f"REFUSE with reason discard_refused:boot_epoch_unavailable; "
                    f"nothing is deleted and consumers fall back to None "
                    f"boot_epoch.",
                    exc_info=True,
                )
            # P3 / decision (f) / D-P3.9 — split the env-poison
            # purge: CAPTURE_PHASE (sync, pre-pool, this call) +
            # DELETE_PHASE (background, post-readyz-green, fires
            # from the lifespan startup hook on
            # (readyz-green still true AND +1 s elapsed) OR
            # (+5 s elapsed) per D-P3.9 precedence). The original
            # synchronous ``clear_all(preserve_in_flight=True)``
            # was the boot-storm class: capturing + deleting in
            # one pre-pool shot left the daemon DOWN until the
            # wipe completed. The capture-and-defer split moves
            # the slow part (row DELETE) off the boot critical
            # path while preserving:
            #   - boot_epoch ordering (capture pre-wipe + again
            #     post-init api.py:424-426) preserved verbatim
            #   - queue_freshness readiness uses post-init
            #     boot_epoch; unchanged
            #   - StaleTaskRecovery runs against the post-
            #     capture, pre-delete state — slightly different
            #     window than today (today it's pre-delete, after
            #     the fix it's "between capture and delete"), but
            #     the wipe assumption that the task table is
            #     intact is preserved (the task-table wipe below
            #     still runs synchronously in-band)
            #   - audit log at repository.py:1136-1143 preserved
            #     verbatim — the env-poison family audit trail
            #     is the queue repo's contract
            #   - idempotency: 2nd boot's CAPTURE_PHASE sees the
            #     same doomed set if DELETE didn't complete
            #   - config gate QUEUE_DISCARD_ON_STARTUP preserved
            #     (no-ops the whole flow when false; the
            #     capture returns [] and DELETE no-ops)
            try:
                self._pending_doomed_ids = (
                    self._queue_repository.capture_doomed_ids_and_audit(
                        preserve_in_flight=True,
                        boot_epoch=_boot_epoch,
                    )
                )
                logger.info(
                    f"discard_on_startup: CAPTURE_PHASE complete — "
                    f"stashed {len(self._pending_doomed_ids)} doomed "
                    f"id(s) for the deferred DELETE_PHASE (D-P3.9; "
                    f"DELETE moves off the boot critical path)"
                )
            except Exception as _capture_err:
                # Capture failure is NON-FATAL — the rows remain
                # on disk; the next boot's CAPTURE_PHASE will
                # re-derive the same doomed set (predicate stable)
                # and DELETE will run. Idempotency preserved.
                logger.warning(
                    f"discard_on_startup: CAPTURE_PHASE failed "
                    f"({_capture_err!r}) — the next boot will "
                    f"re-capture and retry; rows remain in the "
                    f"queue until then",
                    exc_info=True,
                )
                self._pending_doomed_ids = []

            # Also discard backlog tasks (linked to messages).
            # Restart-wipe coherence probe (f1-misfire batch,
            # Point 5): before wiping, name any task rows whose
            # JobItem is ACTIVE on an alive instance — wiping those
            # strands the JobItem with nothing to drive it (the
            # 802095d8 / f1-misfire surface). CHOSEN: WARN, not
            # skip — silently retaining PENDING rows against an
            # explicit operator knob could wedge idle gates that
            # count PENDING work, while RUNNING/PAUSED (the live
            # classes) are already preserved. The joined WARNING
            # gives the operator the exact job-id audit trail.
            #
            # FP1 (2026-10-03, report-delivery-bug-family) — the
            # ``clear_all(preserve_in_flight=True)`` predicate was
            # EXTENDED to also preserve PENDING tasks that anchor a
            # non-terminal JobItem (the env-poison dev-boot-on-prod
            # incident family stranding ACTIVE JobItems with their
            # PENDING driving tasks deleted). The PRESERVATION is in
            # the predicate; the OBSERVABILITY arm below warns when
            # the integrity smell "COMPLETED task + ACTIVE JobItem"
            # is detected — a data inconsistency the operator needs
            # to see even though the wipe itself is now safe for
            # this class.
            task_repo = TaskRepository(
                engine=self._engine,
                on_pending_task=lambda: self._notify_all_pools()
            )
            try:
                stranded_work_ids = (
                    task_repo
                    .find_work_ids_on_active_jobs_with_alive_instances()
                )
            except Exception as probe_err:
                # Boot-path guard: a probe failure must never break
                # boot. The operator-mandated backlog clear below
                # proceeds without the stranded-job audit trail.
                logger.warning(
                    f"discard_on_startup: restart-wipe coherence "
                    f"probe failed ({probe_err}) — proceeding with "
                    f"the backlog clear without the stranded-job "
                    f"WARNING."
                )
                stranded_work_ids = []
            if stranded_work_ids:
                logger.warning(
                    f"discard_on_startup: about to wipe "
                    f"{len(stranded_work_ids)} task row(s) whose "
                    f"JobItem is ACTIVE on an ALIVE instance — these "
                    f"JobItems will be stranded (no driving Task) "
                    f"until Pattern-f1 or manual cleanup: "
                    f"{sorted(stranded_work_ids)}"
                )
            # FP1 observability arm — the COMPLETED-task / ACTIVE-
            # JobItem integrity smell. The new preserve predicate
            # keeps these rows (so the wipe is safe for this class),
            # but the operator needs to see the inconsistency. Probe
            # runs in a separate try/except so a probe failure does
            # not abort the wipe itself.
            try:
                completed_active_work_ids = (
                    task_repo.find_completed_tasks_on_active_jobs()
                )
            except Exception as probe_err:
                logger.warning(
                    f"discard_on_startup: completed-task / active-"
                    f"job integrity probe failed ({probe_err}) — "
                    f"proceeding with the wipe without the integrity "
                    f"WARNING."
                )
                completed_active_work_ids = []
            if completed_active_work_ids:
                logger.warning(
                    f"discard_on_startup: detected "
                    f"{len(completed_active_work_ids)} work_id(s) "
                    f"with a COMPLETED Task row anchoring an ACTIVE "
                    f"JobItem (data integrity smell — Task is "
                    f"terminal, JobItem is not). The new FP1 "
                    f"preserve predicate keeps these rows so the "
                    f"wipe does NOT strand the JobItem, but the "
                    f"underlying inconsistency needs operator "
                    # polish(...): m2 — cap the doomed-id list via
                    # the same ``_capped_doomed_id_repr`` helper the
                    # wipe JOURNAL log uses (m1). Re-introducing an
                    # uncapped list here would recreate the m1 log-
                    # flood class (180-400KB single log line on a
                    # 5k-row integrity smell). Small lists render
                    # identically (``repr`` of a short list is
                    # byte-identical to the raw interpolation); large
                    # lists get the ``[+ N more truncated]`` marker.
                    f"investigation: {_capped_doomed_id_repr(completed_active_work_ids)}"
                )
            task_count = task_repo.clear_all(
                preserve_in_flight=True,
                # F-1 belt consumer (pre-promote fix): reuse the
                # belt's already-captured variable — the queue-side
                # lazy import binds ONLY the aliased names, so the
                # prior bare get_boot_epoch() here was an unbound
                # NameError on every discard_on_startup boot.
                # _boot_epoch is pre-initialized to None at :788, so
                # it is bound on both the try and except paths.
                boot_epoch=_boot_epoch,
            )
            logger.info(
                f"Cleared {task_count} backlog task(s) "
                f"(discard_on_startup=backlog-clear; running/paused preserved)"
            )
        
        # NEW: Request registry for cancellation support
        self._request_registry = ActiveRequestRegistry()

        # NEW: RAM injection queue for user message injection feature.
        # Maps instance_id → list of {"content": str, "timestamp": str}
        # entries (FIFO queue). Multiple pending messages can accumulate for
        # the same instance; the agent_node consumes ALL of them on its next
        # LLM call, in oldest-first order.
        # RAM-only: no DB persistence. The injected HumanMessage IS persisted
        # to checkpoint via C2 (agent_node returns both [injected..., response]).
        # Threaded into the LangGraph agent node via factory closure (C1).
        # NOTE: This queue is mutated only by synchronous helpers in this class.
        # All callers (HTTP router and agent_node) run on the asyncio event loop.
        # The mutation methods contain no internal ``await``, so cooperative
        # single-thread asyncio gives them atomicity. Do NOT call these from a
        # thread pool (e.g. a sync FastAPI ``def`` endpoint) without first
        # adding an asyncio.Lock.
        self._pending_injections: dict[str, list[dict[str, str]]] = {}

        # Per-instance consecutive-call counter for ``get_instance_info`` throttling.
        # Reset on any non-gii tool/message — see ``ToolThrottleSlot`` in graph.py.
        self._gii_throttle: dict[str, int] = {}

        # Per-instance loop-breaker state for the general hallucination detector.
        # Each entry: ``{"count": int, "last_summary": str, "last_repair_at": str}``.
        # RAM-only (no DB persistence) — follows the ``_gii_throttle`` /
        # ``_pending_injections`` pattern. A restarted session starts fresh.
        # Cleanup follows the same 5-path pattern as ``_gii_throttle``; Phase 3
        # wires those paths up.
        self._loop_breaker_state: dict[str, dict] = {}

        # Context Injection Restructure — Phase 3 (B2 fix): per-instance
        # cache of the LAST ``(injection_text, injected_skill_ids)`` tuple
        # produced by :meth:`SkillInjectionService.inject_skills`. The
        # messaging path writes this on first attempt; the ``agent_node``
        # ``ContextSlot.assemble()`` reads it so a retry of the same user
        # message reuses the same matched skills (otherwise the retry
        # would either re-run the search or, after the refactor, lose
        # skills entirely — see plan risk register B3).
        #
        # Mirrors the ``_pending_injections`` indirection pattern so the
        # messaging path (which holds the compiled graph but no slot
        # reference) can hand the result to the ``agent_node``-side slot
        # through the manager. Stored as ``None`` for "search ran but
        # yielded no injection" so the retry short-circuits without
        # re-running the search; absent key means "first attempt never
        # ran the search" (retry should re-run).
        self._context_skill_results: dict[
            str, tuple[str | None, list[str]] | None
        ] = {}

        # NEW: per-instance user-message counter for ``skill_search_interval``
        # gating. Mirrors ``_context_skill_results`` — same lifetime, same
        # defensive cleanup in :meth:`_cleanup_instance_state`, the TTL sweep,
        # and the dead-task branch. The messaging path calls
        # :meth:`get_and_increment_skill_search_count` on every new user
        # message to decide whether the expensive skill search should run,
        # then :meth:`reset_skill_search_count` immediately after a real
        # search so the next ``interval - 1`` messages can reuse the cache.
        self._skill_search_message_counts: dict[str, int] = {}

        # NEW: per-instance marker — the last ``_context_skill_results``
        # write came from an EXPLICIT ``load_skill`` (``<meta>`` tag) path,
        # not an auto-search. The ``skill_search_interval`` gate checks this
        # so an explicit load does NOT feed the interval cache — the next
        # ordinary message must run a fresh auto-search, not reuse the
        # explicit result. Cleared in the same 3 cleanup sites as
        # ``_context_skill_results`` and ``_skill_search_message_counts``.
        self._explicit_skill_loaded: set[str] = set()

        # Quick-win #7 (revive-once guard): per-child cumulative counter
        # of AGENT-TOOL-initiated terminal revives, keyed by the CHILD
        # instance id. RAM-only — a daemon restart resets it (accepted
        # v1 limitation). Incremented ONLY via
        # :meth:`note_agent_tool_revive`, which is called solely from
        # the agent-tool ``send_message`` terminal-revive branch
        # (``daemon/tools/instance.py``) AND the FAILED branch of
        # ``job_continue`` (``daemon/tools/job_queue.py``); the user-API
        # revive path (``daemon/services/instance_messaging.py``) never
        # touches it.
        #
        # SCOPE (fix-revive-guard-scope, 2026-09-05): single-sourced on
        # the canonical "REVIVE-ONCE GUARD (quick-win #7, scoped)" block
        # at the ``send_message`` terminal-revive call site in
        # ``daemon/tools/instance.py``. Mental model: the counter is a
        # FAILURE-revive budget — ERROR / FAILED prior consumes;
        # COMPLETED / TERMINATED are free follow-ups; a burned budget
        # refuses every later agent-tool revive (accepted-edge,
        # INTENTIONAL).
        # Full contract on the accessor methods below.
        self._agent_tool_revive_counts: dict[str, int] = {}

        # Empty-response streak TELEMETRY (empty-response-guard Phase 1,
        # item 4): per-instance count of CONSECUTIVE predicate-empty,
        # tool-call-free LLM responses observed by ``agent_node``
        # (bumped via :meth:`note_empty_response`, reset via
        # :meth:`reset_empty_response_streak`). RAM-only — a daemon
        # restart resets it. NON-GATING: it never routes; the S1 raise
        # (response_validation) and the S5 degenerate cap (graph.py)
        # own the behavior. Same defensive cleanup in
        # ``_cleanup_instance_state``, the ``_cleanup_stale_injections``
        # TTL sweep, and the dead-task branch as the other RAM dicts.
        # Coverage boundary: with the guard ON, a raising
        # empty-as-entire-answer storm never reaches ``agent_node``'s
        # response handling — those surface as validation-exhaustion
        # errors; the streak measures PASSED empties (nudge flow,
        # kill-switch-OFF storms, degenerate reasoning-only tails).
        self._empty_response_streaks: dict[str, int] = {}

        # NEW: EventBus for hybrid event delivery (DB + streaming)

        # NEW: Source repository for source config and session mapping management
        # Must be created before SourceRegistry
        self._source_repository = create_source_repository(engine=self._engine, create_tables=False)

        # Seam A4 (2026-11-28) — install the ONE intake loss sink. The
        # repository wraps the manager's engine (no engine of its own);
        # ``record_intake_loss`` stays fail-open when the ledger table
        # is not yet present, so boot never depends on this write.
        # House pattern: configure at init next to the sibling repo.
        from daemon.repositories.husk_recovery.repository import (
            HuskRecoveryLedgerRepository,
        )
        from daemon.services.dispatch_loss import configure_loss_repository

        configure_loss_repository(HuskRecoveryLedgerRepository(engine=self._engine))

        # Scheduled-tasks (phase 2+4): the shared scheduling service module.
        # Mounted LAZILY via the ``scheduling_service`` property — first
        # access wires the source repo + registry deps. No daemon-restart
        # semantics: phase-3 REST and the agent tools reach the same module.
        self._scheduling_service = None

        # agent-secrets P1 (plan f11965039, 2026-10-17): the
        # ``SecretService`` slot is a default ``None`` here; the
        # real service is constructed later in this ``__init__``
        # alongside the other manager-owned siblings
        # (``_prompt_version_service`` / ``_custom_agent_lifecycle_service``).
        # The default ``None`` mirrors the
        # ``getattr(manager, "_secret_service", None)`` access
        # shape in ``daemon/tools/secrets_tools.py`` so any
        # pre-construction access returns ``None`` and the
        # tool-boundary ``RuntimeError`` envelope fires
        # consistently.
        self._secret_service = None

        # NEW: MCP Server repository for MCP server configuration storage
        self._mcp_server_repository = create_mcp_server_repository(engine=self._engine, create_tables=False)

        # Skill Bank — standalone user-facing CRUD (NOT gated by skill_evolution)
        self._skill_bank_repo = create_skill_bank_repository(
            engine=self._engine, create_tables=False
        )

        # Prompt-version repository + service — Phase A of the
        # agent-prompt-immutability commission (T5). The repo is
        # held next to the skill_bank_repo (manager.py:1171-1173)
        # and the service is manager-owned (SkillStoreService
        # pattern at manager.py:111-122) so inner_soul +
        # agent_mother rewrite paths and future router endpoints
        # can reach it without app.state wiring. The two
        # brand-new tables (prompt_versions + prompt_audit_events)
        # are created via SQLModel.metadata.create_all at manager
        # boot (registered when the repositories package is
        # imported above); the explicit per-model create_all calls
        # in api.py lifespan (next to the StoredWatch precedent)
        # cover engines whose manager-level create_all ran before
        # the model module was imported. The .sql migration file
        # (20261013_214000_create_prompt_versions.sql) covers
        # fresh SQLite via the MigrationRunner.
        self._prompt_version_repo = create_prompt_version_repository(
            engine=self._engine, create_tables=False
        )
        self._prompt_version_service = PromptVersionService(
            repo=self._prompt_version_repo
        )

        # Phase C — User Directive #5A custom-agent config repository.
        # Sibling of ``_prompt_version_repo`` — same construction
        # pattern (``engine=``, ``create_tables=False`` — the api
        # lifespan covers create_all; the .sql migration covers
        # SQLite). The router's POST /api/custom-agents / DELETE
        # endpoints reach it via ``manager._custom_agent_config_repo``
        # (the SkillStoreService-style manager-owned pattern at
        # ``manager.py:1171-1213``).
        #
        # CONSTRUCTION ORDER (residual-fix cluster C, 2026-10-14):
        # MUST be assigned BEFORE ``_custom_agent_lifecycle_service``
        # below — the service constructor consumes the repo
        # (``config_repo=self._custom_agent_config_repo``); assigning
        # it after the service was a use-before-assign that raised
        # AttributeError on every full ``InstanceManager`` boot.
        self._custom_agent_config_repo = create_custom_agent_config_repository(
            engine=self._engine, create_tables=False
        )

        # Phase C — User Directive #5A custom-agent lifecycle
        # service. Owns the wide-transaction coordination between
        # ``_custom_agent_config_repo`` + ``_prompt_version_repo``
        # (the R-A1 atomicity invariant: config row + v1 versions
        # + audit rows all commit in one ``engine.begin()``).
        # Constructed AFTER ``_prompt_version_repo`` — the
        # service borrows the prompt-version repo's
        # ``create_initial_approved_v1`` helper for the v1 rows.
        from .services.custom_agent_lifecycle_service import (
            CustomAgentLifecycleService,
        )
        self._custom_agent_lifecycle_service = CustomAgentLifecycleService(
            config_repo=self._custom_agent_config_repo,
            prompt_version_repo=self._prompt_version_repo,
        )
        # agent-secrets P1 (plan f11965039, 2026-10-17):
        # ``SecretService`` is the in-process agent-secrets service
        # (the ``SkillStoreService`` / ``PromptVersionService``
        # sibling pattern). Constructed here so direct constructors
        # (CLI tools, ad-hoc tests) get a working service without
        # the api.py lifespan having run. ``SecretCipher`` is
        # unconditional (``is_available`` returns False when
        # ``SYSTEM_ENCRYPTION_KEY`` is unset, but construction does
        # NOT raise — boot-tolerance invariant). The corresponding
        # ``secrets`` + ``secrets_audit`` SQLModel ``create_all``
        # calls remain in the api.py lifespan (the
        # PromptVersion / CustomAgentConfig precedent — model
        # modules are imported only at lifespan time).
        self._secret_service = SecretService(engine=self._engine)
        # ari-tools Phase 1 (the Workbook): the DB-backed global work
        # board. Engine-bound, one dependency, mirrors the SecretService
        # pattern. Constructed here (not in the api.py lifespan) so
        # direct constructors and ad-hoc tests get a working service
        # without the lifespan having run.
        self._board_service = BoardService(engine=self._engine)
        # nest-anomaly-report (phase 2 / C3): the anomaly ACCEPT
        # service, mounted beside the board service (the critical gate
        # writes board rows THROUGH the manager's board service —
        # agents never see a board tool from this lane, R3). The C2
        # tool contract: ``daemon/tools/nest_report.py`` dereferences
        # ``manager._anomaly_service`` (public alias
        # ``manager.anomaly_service``) PER CALL — a degraded boot
        # leaves the tool PRESENT and refusing ``tool-disabled``.
        self._anomaly_service = AnomalyService(
            engine=self._engine,
            config=self.config.nest_report,
            manager=self,
        )
        # remote-hands center gateway (2026-10-22): the CENTER service of
        # the remote-hands protocol (SPEC.md v0.1). One instance per
        # process — the roster of the enrolled machines and the live
        # sessions are GLOBAL state, exactly like the board. Constructed
        # here (not in the api.py lifespan) so direct constructors and
        # ad-hoc tests get a working service without the lifespan having
        # run.
        #
        # The transport itself (the WebSocket route) is registered only
        # when ``MCPS_GATEWAY_ENABLED`` is ON — the service exists either
        # way so that the agent tools can refuse with a typed error
        # instead of vanishing.
        from .services.mcps_gateway.service import McpGatewayService

        _gateway_config = load_gateway_config()
        self._mcps_gateway_service = McpGatewayService(
            config=_gateway_config,
            audit_sink=McpGatewayAuditRepository(
                engine=self._engine,
                # The server-side hung-query bound (QA C9): same budget
                # as the request-level read bound, so a HUNG query is
                # aborted by PostgreSQL and the pooled connection is
                # RELEASED when ``asyncio.wait_for`` fires. See the
                # repository's ``__init__`` note.
                read_timeout_ms=_gateway_config.read_timeout_ms,
            ),
        )
        # Phase A T6 / T7: register the repo with the loader so the
        # ``load_and_cache_prompt`` hook can lazily look it up. The
        # loader MUST NOT import the repository class at module load
        # (zero-DB-imports invariant — A6/C7); the manager is the
        # sole writer to this module-level reference. Idempotent; the
        # loader's setter overwrites on each manager re-init (e.g. in
        # tests).
        from . import loader as _loader_module
        _loader_module.set_prompt_version_repo(self._prompt_version_repo)

        # NEW: Session repository for session management
        # Must be created before SourceRegistry for scheduler session mode
        self._instance_repository = create_instance_repository(engine=self._engine, create_tables=False)

        # P1 (phase1-plan.md §T1 acceptance, C4): one-time INFO log
        # naming the resolved cascade-lineage mode. Default 'permanent'
        # (instances.parent_id); 'hierarchy' falls back to legacy
        # instance_hierarchy. Restart-required to flip. See FT-004 for
        # the kill-switch removal ticket.
        emit_cascade_lineage_boot_log()

        # Governor Recursion Guard (2026-08-30): one-time INFO log naming
        # the resolved kill-switch state. Default enabled; restart-required
        # to flip. See _resolve_governor_recursion_guard_enabled for env
        # syntax. Mirrors the cascade-lineage wrapper precedent.
        emit_governor_recursion_guard_boot_log()

        # WC-wake enqueue routing pivot REMOVED (B1, 2026-09-11): the
        # ``ENSEMBLE_WC_WAKE_ENQUEUE`` flag and the legacy
        # ``emit_wc_wake_enqueue_boot_log`` wrapper were deleted. WC
        # ALWAYS routes through durable ``enqueue_message`` — no
        # boot-time log, no flag state. Mirrors the governor-guard
        # wrapper precedent (kept).
        emit_ambient_kv_fresh_boot_log()

        # Report-integrity (b) terminal-waiting guard (wc-wake-report-
        # integrity Wave 2 stage iii, 2026-08-30): one-time INFO log
        # naming the resolved kill-switch state. Default DISABLED
        # (stage-ii log-only ship state); restart-required to flip;
        # OPERATOR-OWNED flip per C2-D2.5-FLIP — no auto-flip exists.
        # Mirrors the governor-guard / WC-wake wrapper precedents.
        emit_report_integrity_b_guard_boot_log()

        # Leader completion attestation (feature/leader-completion-
        # attestation, Phase 4 task 4.2): one-time INFO log naming
        # the resolved tri-state mode (off|dry|enforce), the window
        # knob, the deny-bound knob, the derived attestation_enabled
        # flag, and the O1 N_le_min_recent_window boot-assert verdict.
        # Default mode=dry at ship (D2 RESOLVED); restart-required to
        # flip. Mirrors the WC-wake / governor-guard wrapper precedents.
        # The resolver itself is Pattern C — fail-OPEN with one-shot
        # WARN for invalid env values (ruling 4); the daemon never
        # refuses to start on a typo'd attestation env.
        emit_attestation_boot_log()

        # NEW: Pluggable message sources system
        self.source_registry = SourceRegistry(
            source_repo=self._source_repository,
            manager=self,
            instance_repo=self._instance_repository,
        )
        
        # Create LiveEventHub for live-only SSE streaming
        self._live_hub = LiveEventHub()
        
        # Create EventBus for lifecycle event broadcasting to global subscribers
        # JobFeedbackObserver subscribes to this for job completion feedback
        from .repositories.event.repository import EventRepository
        event_repo = EventRepository(engine=self._engine)
        self._event_bus = EventBus(event_repo=event_repo)

        # Per-instance todo state for the todo tool surface. The durable
        # tier (todo-store-core): the DB (``instance_todo_graphs``) is the
        # source of truth, RAM is a cache — PersistentTodoManager
        # delegates to the pure in-memory TodoGraphManager and mirrors
        # every mutation to the durable row via TodoGraphRepository
        # (CAS, commit-before-ack, fail-loud on DB failure).
        self._todo_manager = PersistentTodoManager(
            TodoManager(), TodoGraphRepository(self._engine)
        )

        # Per-instance in-memory question-pack state for the question tool
        # surface. QuestionManager mirrors TodoManager's threading.Lock +
        # dict-keyed-by-instance_id pattern. Question packs live for the
        # lifetime of the daemon process — there is no DB persistence.
        self._question_manager = QuestionManager()

        # Per-instance "pause requested by the question tool" flag. The
        # conditional post-tools edge in ``daemon.graph.build_instance_graph``
        # reads this flag; when True, the graph routes to
        # ``question_pause_node`` which sets the deferred-pause marker (see
        # below) and clears the flag in its ``finally`` block. Cleared on
        # terminate / release / hard-delete via ``_cleanup_instance_state``.
        self._question_pause_requested: dict[str, bool] = {}

        # C2 fix — per-instance "deferred question pause" marker.
        # ``question_pause_node`` (which runs INSIDE the graph task) sets
        # this marker; the actual ``pause_instance_cascade`` invocation
        # runs from the post-graph completion path in
        # ``daemon.services.instance_messaging`` AFTER ``_graph_tasks`` is
        # popped, so there is no graph task to self-cancel. The
        # conditional-edge flag above decides whether the graph routes to
        # ``question_pause_node`` at all; this set carries the result
        # forward to the post-graph code that performs the cascade.
        self._deferred_question_pause: set[str] = set()

        # Watchover — per-instance watchover enabled flag is read from
        # ``instance_metadata`` JSONB (DB-backed, no in-memory dict needed).
        # This in-memory set carries the deferred termination marker from
        # ``watchover_terminate_node`` (which runs INSIDE the graph task) to
        # the post-graph completion path, mirroring the C2-safe deferred
        # pattern used by ``_deferred_question_pause`` above. The cascade
        # MUST NOT run inside the graph task (self-cancel / torn-state bug).
        # The post-graph consumer runs in ``instance_messaging.py``
        # (``_drain_deferred_watchover_terminate``).
        self._deferred_watchover_terminate: set[str] = set()

        # ── P2.2 Dispatch B (self-restart/self-upgrade) — additive state ──
        #
        # Per-instance USER-ORIGIN WINDOW (D-FA3.2). Stamped at the top of
        # ``_process_message_with_tracking`` (the one funnel every dispatch
        # lane — API chat, external channels, internal reports, agent
        # sends — flows through with the triggering message's source and
        # content in hand). Only sources passing
        # upgrade_journal.classify_user_origin (the single source of truth:
        # exact "api" + registry-backed chat source_type — verdict §4,
        # gate-bug-final-verdict.md) stamp the window; every other source
        # (all internal_*, scheduler, cascade_resume, agent:*) CLEARS it —
        # the window is strictly per-turn, so an agent-dispatched turn never
        # inherits a stale user authorization. Instance-scoped by key
        # (children never inherit — their sources are internal_*, S-06). The
        # live 3-factor gate in daemon/tools/upgrade_tools.py reads it.
        self._user_origin_windows: dict[str, dict] = {}

        # Per-instance LAST-STAMP OBSERVATION (W1 hardening — verdict §4:
        # the gate refusal must name the OBSERVED source value, which cost a
        # diagnostic cycle when it didn't). Written by stamp_user_origin_window
        # on EVERY turn — stamped or cleared — with the observed source and
        # the classifier's fail-closed detail token. Deliberately separate
        # from _user_origin_windows: a CLEARED window must still be able to
        # say why. In-memory only, dies with the daemon (the gate refusal
        # degrades to "no stamp recorded" after a restart — still fail-closed).
        self._user_origin_last_stamp: dict[str, dict] = {}

        # Per-instance INHERITED provenance windows (agent-restart §2.4,
        # mechanism B — system-minted inherited stamp). Written ONLY by the
        # dispatch funnel (:meth:`_inherit_provenance_window`, called from
        # the :meth:`_process_message_with_tracking` stamp site adjacent to
        # the ``stamp_user_origin_window`` call) when the dispatch source is
        # ``internal_agent:<caller_iid>`` AND the caller's direct window or
        # inherited entry is live at claim time. Entry shape:
        # ``{root_source, root_message_id, root_stamped_at, depth,
        # expires_at}`` — the restart provenance gate reads BOTH stores via
        # a dedicated helper; the upgrade factor-2 gate NEVER touches this
        # store (§2.6 decision-layer isolation). Anti-spoof: depth cap 4,
        # ``expires_at = min(parent_expiry, now + 60min)`` (monotonic decay),
        # cleared on every non-inheriting dispatch, wiped by daemon restart
        # (fail-closed), revive = fresh dispatch. In-memory only.
        self._inherited_provenance_windows: dict[str, dict[str, dict]] = {}

        # Runtime SettingsService seam (agent-restart §5.2): the api
        # lifespan wires the router-module service onto the manager so the
        # restart arm path can read pending managed-setting overrides
        # (``requires_restart ∧ divergent``) inside the lock-holding try.
        # ``None`` until wired (unit seams, partial boot) — the arm path
        # degrades to an empty override list, never blocks.
        self._settings_service: Any = None

        # Per-instance DEFERRED SYSTEM-EXECUTION marker (D-FA1.4). The actor
        # tools (system_restart / system_upgrade) set it while arming (the
        # DURABLE state is the journal pending_op — written before the tool
        # returns); the post-graph completion path (the C2-safe consumer in
        # instance_messaging.py, mirroring _drain_deferred_watchover_terminate)
        # pops it at exact turn-end and fires the daemonized executor. A lost
        # marker degrades to the fallback (restart.sh bounded waiter / boot
        # sweep) — latency, never silent loss (D-FA5.4).
        self._pending_system_executions: dict[str, dict] = {}

        # Watchover activation/deactivation service (Phase 3, T3.4-T3.6).
        # Holds no I/O state — it delegates everything to the manager
        # facade below. Constructed here so the router can call
        # ``manager.enable_watchover_lifecycle(...)`` /
        # ``manager.disable_watchover_lifecycle(...)``.
        from .services.watchover_service import WatchoverService

        self._watchover_service = WatchoverService(self)

        self.source_dispatcher = ResponseDispatcher(
            registry=self.source_registry,
            subscriber_id="response_dispatcher"
        )
        self._source_cleanup: SourceCleanup | None = None

        # NEW: Project repository for project context injection
        # Using the new repository layer with proper transaction management
        self._project_repository = create_project_repository(engine=self._engine, create_tables=False)

        # Skill Evolution Phase 2: skill repositories (Phase 1 schema already created via SQLModel.metadata.create_all)
        if self.config.skill_evolution is not None:
            self._skill_repo = create_skill_repository(engine=self._engine, create_tables=False)
            self._skill_lineage_repo = create_skill_lineage_repository(engine=self._engine, create_tables=False)
            self._skill_embedding_repo = create_skill_embedding_repository(engine=self._engine, create_tables=False)
        else:
            self._skill_repo = None
            self._skill_lineage_repo = None
            self._skill_embedding_repo = None

        # Project Blueprint: blueprint repository (Phase 1 schema created via SQLModel.metadata.create_all)
        self._blueprint_repo = create_blueprint_repository(engine=self._engine, create_tables=False)
        # Phase 2 / C3: pending-experience queue repository. The
        # ``project_blueprint_pending_updates`` table is auto-created
        # by ``SQLModel.metadata.create_all`` at line 439 because the
        # model is registered via the import above. The repo itself
        # is constructed regardless of any flag — the smart-scan
        # trigger (see Item 4) checks ``get_pending_count`` on every
        # nudge, so the repo must be available for read-only consumers
        # even when the blueprinter is disabled.
        self._blueprint_pending_repo = create_blueprint_pending_repository(
            engine=self._engine, create_tables=False,
        )

        # C7 (Phase 3): BlueprintTriggerCoordinator — the single
        # chokepoint for ALL blueprint build enqueuing. Lease is
        # persisted as project metadata. ``_job_queue_service`` is
        # late-bound via ``set_job_queue_service()`` below because it
        # is not constructed yet at this point in the init sequence.
        from .services.blueprint_trigger_coordinator import (
            BlueprintTriggerCoordinator,
        )
        self._blueprint_trigger_coordinator = BlueprintTriggerCoordinator(
            project_repository=self._project_repository,
            job_queue_service=None,
        )

        # G7 (C6): one-core-per-project DB constraint. Called here — AFTER
        # ``self._blueprint_repo`` and ``self._project_repository`` are
        # assigned — so the auto-dedup pre-flight can reach them. The
        # helper itself catches and logs errors so a constraint failure
        # cannot crash startup; the app-level UX guard in
        # ``BlueprintRepository.create`` is the safety net.
        self._ensure_blueprint_g7_unique_index()
        # Backfill: opt in existing projects that already have blueprints
        self._backfill_blueprint_active()

        # ── Project Blueprint: embedding repo + service (G4 fix) ───────
        # INDEPENDENT of skill_evolution. Operates on the same
        # ``project_blueprint_triggers`` table, but is constructed
        # whenever a blueprint embedding model is configured.
        # skill_evolution is NOT a prerequisite.
        _blueprint_embedding_configured = (
            getattr(self.config.blueprint, "embedding_model", None) is not None
        )
        if _blueprint_embedding_configured:
            self._blueprint_embedding_repo = create_blueprint_embedding_repository(
                engine=self._engine, create_tables=False,
            )
            # ``base_url_backup`` reaches raw-SDK/embedding consumers through
            # ``SkillEmbeddingService`` and the HA facade. See
            # ``daemon/services/llm_failover.py``.
            blueprint_llm_config: dict[str, Any] = {
                "base_url": self.config.llm.base_url,
                "base_url_backup": self.config.llm.base_url_backup,
                "api_key": self.config.llm.api_key,
                "model": self.config.llm.model,
                "model_vision": self.config.llm.model_vision,
                "temperature": self.config.llm.temperature,
                "request_timeout": self.config.llm.request_timeout,
            }
            self._blueprint_embedding_service = SkillEmbeddingService(
                config=self.config.blueprint,  # BlueprintConfig, NOT skill_evolution
                embedding_repo=self._blueprint_embedding_repo,
                llm_config=blueprint_llm_config,
            )
        else:
            self._blueprint_embedding_repo = None
            self._blueprint_embedding_service = None
        # NOTE: ``BlueprintMatcher`` construction is deferred to after the
        # skill_evolution block below (it lives there historically); we
        # just gate it on the blueprint embedding service, not the skill
        # service. See the ``BlueprintMatcher`` block ~line 940.

        # Keep backward compatible name for tools
        self.project_store = self._project_repository

        # NEW: Optional JobQueueService reference (set via set_job_queue_service)
        self._job_queue_service: Any = None
        self._job_queue_mgmt_service: Any = None
        self._dead_letter_service: Any = None
        # Phase 5: SkillJobDispatcher — constructed by
        # ``set_job_queue_service`` once the JobQueueService and its
        # ``_queue_repo`` are reachable. Initialized to None so
        # ``getattr(manager, '_skill_job_dispatcher', None)`` calls
        # succeed during the window between ``__init__`` and
        # ``set_job_queue_service``.
        self._skill_job_dispatcher: Any = None

        # NEW: Optional notification broadcaster (set via set_notification_broadcaster)
        self._notification_broadcaster: Any = None

        # Worker pool for message queue redesign. The pool slots
        # remain on the manager so cross-package readers
        # (``daemon/api.py:455`` late-wires ``work_resolver`` /
        # ``watcher_repo``; ``tests/integration/chat_source_harness.py:213``
        # boots the drain barrier; ``tests/integration/test_chat_source_enqueue_wake_e2e.py``
        # asserts pool counters) reach the pools via
        # ``manager._worker_pool`` / ``manager._chat_worker_pool``
        # without going through the orchestrator.
        #
        # The orchestrator (constructed below) OWNS the construction
        # + teardown + ``set_chat_lane_active`` lifecycle; the slots
        # here are just type-annotated placeholders the orchestrator
        # fills in during ``setup``.
        self._worker_pool: WorkerPool | None = None
        self._task_processor: TaskProcessor | None = None
        self._stale_recovery: StaleTaskRecovery | None = None

        # Chat-source worker lane (chat-source-worker-lane, Phase 2 → Phase B).
        # The chat WorkerPool is constructed INSIDE the
        # USE_WORKER_POOL-gated body of ``PoolOrchestrator.setup`` —
        # the kill-switch disables both pools together. The slot
        # below is set by the orchestrator at the same time as the
        # default pool.
        self._chat_worker_pool: WorkerPool | None = None

        # Phase B — wire the pool orchestrator BEFORE assigning
        # ``self._pools`` and ``self._notify_all_pools``. The
        # orchestrator's ``__init__`` initializes ``_pools = []``
        # (E3 — boot-window guard) so any early wake that touches
        # ``_pools`` before ``setup_worker_pool`` runs cannot crash
        # on a missing attribute. The list is populated in
        # ``setup_worker_pool`` AFTER both pools construct;
        # ``_notify_all_pools`` iterates it with per-entry
        # None-checks so a future third lane is a one-list-entry
        # change.
        from .services.pool_orchestrator import PoolOrchestrator
        self._orchestrator = PoolOrchestrator(self)
        # Shared list reference (same Python object as
        # ``orchestrator._pools``). Manager-side reads at
        # ``tests/integration/test_chat_source_shutdown.py:180``
        # (``len(manager._pools) == 2``) and
        # ``tests/integration/test_chat_source_pool_wiring.py:169-273``
        # (``manager._worker_pool in manager._pools``) observe the
        # same list as the orchestrator. Both ``setup`` (populates)
        # and ``shutdown`` (clears) live on the orchestrator now;
        # the manager reads via this alias.
        self._pools: list[WorkerPool] = self._orchestrator.pools

        # Phase 2 / D5 fan-out seam — bound-method instance attribute
        # (adjudication fix, 2026-09-19, preserved verbatim through
        # Phase B extraction). Service modules detect the helper via
        # ``manager.__dict__.get("_notify_all_pools")`` — the dict
        # lookup is the production-honest check (Mock managers do
        # NOT auto-populate ``__dict__``, so the lookup
        # differentiates a real ``InstanceManager`` from test
        # Mocks). Storing the bound method as an instance attribute
        # makes the lookup find it on real managers while still
        # ``None`` on Mock managers. Without this assignment the
        # helper is a class-level method (in
        # ``InstanceManager.__dict__``, NOT ``manager.__dict__``)
        # and the service-site guard silently returns None — every
        # service site would fall through to the legacy
        # ``_worker_pool.notify_work()`` path and the chat pool
        # would NEVER wake from the 11 service sites, including
        # CRITICAL site #12 (``instance_messaging.py``) which every
        # registry-minted chat row traverses.
        #
        # The implementation body moved to
        # ``PoolOrchestrator.notify_all``; the manager-side method
        # is a thin delegating wrapper (same signature, same name,
        # same semantics) — the self-assignment below promotes it
        # from the class ``__dict__`` to the instance ``__dict__``
        # so the production-honest probe finds it.
        self._notify_all_pools = self._notify_all_pools

        # Execution Gate: the single owner of graph.astream per
        # thread_id. Now a per-process asyncio.Lock (see
        # ``daemon/services/execution_gate.py``) — the two physical
        # dispatchers (MessageJobHandler and ProcessMessageProcessor)
        # can never run astream concurrently for the same instance
        # because all callers funnel through MainLoopBridge onto the
        # main event loop. Replaces the previous DB-backed lease
        # (``instance_execution_leases`` table) which is no longer
        # used at runtime.
        from .services.execution_gate import ExecutionGateService
        self._execution_gate = ExecutionGateService()

        # Slash-command dispatcher (Phase 1 / WS-1 + WS-5 ack/GET parts).
        # Owns the parse layer, command registry, O10 state registry
        # (active slot per instance + daemon-wide terminal ring LRU +
        # TTL), and the dispatch-time guards (rate-limit +
        # pending-injections). Routers reach it via
        # ``manager.command_dispatcher``. The /compact executor (WS-2)
        # is the O-B7 handler that registers itself into the
        # dispatcher's registry; this slice leaves the registry empty.
        from .services.command_dispatcher import CommandDispatcher
        slash_cfg = self.config.slash_commands
        self._command_dispatcher = CommandDispatcher(
            enabled=slash_cfg.enabled,
            escape_prefix=slash_cfg.escape_prefix,
            min_interval_s=slash_cfg.min_interval_s,
            state_ttl_s=slash_cfg.state_ttl_s,
            max_state_per_instance=slash_cfg.max_state_per_instance,
        )
        # Phase 1 / WS-2: back-reference the manager so the executor
        # handler can resolve the engine / compactor / live_hub without
        # taking a parameter. The dispatcher constructor signature is
        # FROZEN — we attach the ref via a public-attr set rather than
        # threading a kwarg through (preserves backward compat with all
        # WS-1 tests that construct ``CommandDispatcher(...)`` directly).
        self._command_dispatcher._manager = self  # type: ignore[attr-defined]

        # Shutdown flag for graceful shutdown
        self._shutting_down = False

        # Background tasks for cleanup operations (tracked for cancellation on shutdown)
        self._background_tasks: list[asyncio.Task] = []

        # Warm-up pool background task reference
        self._warmup_task: asyncio.Task | None = None

        # Maintenance service for periodic cleanup tasks
        self._maintenance_service: MaintenanceService | None = None
        # Section 1 / T3 — gate + audit registry handles (one instance
        # each, owned by the manager). ``MaintenanceApiService``
        # (T5) is wired later in the same initialize() pass; see the
        # api lifespan for ``app.state.maintenance_api_service``.
        self._maintenance_run_lock: "MaintenanceRunLock | None" = None
        self._maintenance_runs_repo: "MaintenanceRunsRepository | None" = None
        self._maintenance_api_service: "MaintenanceApiService | None" = None
        # The POK librarian job handle (pok-write-gate Phase 10, T10.4)
        # — the H3 periodic pass. Assigned at the registration site
        # below; the handle exists so the job is reachable (and
        # pinnable) without re-deriving it.
        self._pok_librarian_job: Any | None = None

        # Phase 1 / WS-2 — register the ``/compact`` slash command
        # into the dispatcher. Lazy import inside the helper to
        # avoid pulling compact_executor (which imports
        # ``langchain_core.messages`` etc.) at the top of
        # ``InstanceManager.__init__`` — keeps the boot path
        # lightweight and avoids import cycles
        # (command_dispatcher → compact_executor).
        try:
            from .services.compact_executor import register_compact_command

            register_compact_command(self._command_dispatcher)
            logger.info(
                "[/compact] registered /compact command "
                "(availability predicate unpopulated — O-B6)"
            )
        except Exception as _compact_reg_err:  # pragma: no cover — defensive
            logger.warning(
                "[/compact] registration failed; /compact will be "
                "unavailable until daemon restart: %s",
                _compact_reg_err,
            )

        # Bootstrap built-in MCP servers
        self._bootstrap_builtin_servers()

        # Bootstrap default infra asset types (Phase 1.5). Seeds the
        # global ``infra_asset_types`` registry with the 9 built-in
        # type definitions on first run, and upserts in place on
        # subsequent startups so schema drift propagates safely.
        self._bootstrap_infra_types()

        # Bootstrap the plugin registry (slice ⑤ tier-1 wiring; the
        # slice-③ "standalone+CI, consumer lands at ⑤" decision — THIS
        # is that consumer). Scans the plugins root via
        # ``plugin_registry.load_registry`` and populates
        # ``self._plugin_registry``. Graceful degradation is
        # contractual: an absent/invalid plugins tree never blocks
        # boot — refusals are logged per plugin and the daemon
        # continues with whatever validated (possibly nothing).
        self._bootstrap_plugin_registry()

        # ── Initialize Services ──────────────────────────────────────────────────
        # Services are initialized after all internal state is set up.
        # They receive references to the manager facade and required state.
        # Repositories/config are accessed through the manager facade so that tests
        # can mock manager._instance_repository and services see the mocks.

        # Cancellation service (no deps on other services)
        self._cancellation_service = CancellationService(
            manager=self,
        )

        # Event publisher service (no deps on other services)
        self._events_service = EventPublisherService(
            manager=self,
        )

        # Title generation service (depends on config, instance_repository via manager)
        self._title_gen_service = TitleGenerationService(
            manager=self,
            logger=logger,  # Pass manager's logger so tests can mock it
        )

        # agent group chat P2 — room chat service (per-room lock
        # registry + off-loop facade over the room repository) and the
        # member naming service (D-S3 cascade tiers 2-3). Both depend
        # only on the engine/config via the manager; the spawn tool
        # and (P5) the room tools consume them.
        self._room_chat_service = RoomChatService(self._engine)
        # agent group chat P6 — F-3 (A-P6-26): fan the room lifecycle
        # transitions to the SSE ROOM-SCOPED channels — content-free
        # ``room_*`` audit-class events only (ids/counts/outcomes; the
        # hub's fail-closed guard drops anything content-bearing).
        self._room_chat_service.set_lifecycle_notifier(
            self._broadcast_room_lifecycle
        )
        self._room_naming_service = RoomNamingService(
            manager=self,
            logger=logger,
        )
        # agent group chat P3 — delivery router (lane map + addressing +
        # Ruling-A proposals). Depends on the room chat service + the
        # manager facade.
        self._room_delivery_service = RoomDeliveryService(
            manager=self,
            room_service=self._room_chat_service,
            logger=logger,
        )
        # agent group chat P4 — the nudge layer: ONE manager-level RAM
        # latch registry (keyed (instance_id, room_id)) shared by BOTH
        # nudge arms — the todo-tool factory's reminder-slot note (a)
        # and the room_completion_gate graph node (a2) — plus the
        # coordinator that evaluates the guards (unread>0 + read-
        # watermark + per-turn spend) over the room substrate. The
        # registry object identity is load-bearing (both closures read
        # THIS dict); the coordinator never swaps it.
        self._room_nudge_latch: dict[tuple[str, str], dict[str, Any]] = {}
        self._room_nudge_coordinator = RoomNudgeCoordinator(
            manager=self,
            logger=logger,
        )
        # agent group chat P6 — the §9 PER-TURN POST BUDGET (A-P6-1,
        # BINDING): a MANAGER-LEVEL per-instance_id counter, reset at
        # the turn boundary. The registry is a manager attribute (the
        # same shape as the P4 latch above — the service owns the
        # policy, the manager owns the dict); the turn identity is the
        # id of the instance's root graph task, so the shape MIRRORS
        # the P4 latch WITHOUT touching any P4-owned seam.
        self._room_post_turn_counter: dict[str, dict[str, Any]] = {}
        self._room_post_turn_cap = RoomPostTurnCap(
            manager=self,
            logger=logger,
        )
        # agent group chat P6 — the GC PURGE sweeper (R2): the
        # P-close (14d) / P-idle (72h + no living participant) purge
        # triggers, wired on the maintenance seam below. It reuses the
        # EXISTING purge_room transaction (the R2 mechanics live in the
        # repository; the sweeper owns only the decision).
        self._room_gc_sweeper = RoomGcSweeper(
            manager=self,
            logger=logger,
        )

        # Child reports service (depends on config, checkpointer, instance_repository via manager)
        self._child_reports_service = ChildReportsService(
            manager=self,
            events_service=self._events_service,
        )

        # Error reporting service (depends on config, repositories via manager)
        self._error_reporting_service = ErrorReportingService(
            manager=self,
            events_service=self._events_service,
        )

        # Instance messaging service (depends on many services)
        self._messaging_service = InstanceMessagingService(
            manager=self,
            cancellation_service=self._cancellation_service,
            child_reports_service=self._child_reports_service,
            events_service=self._events_service,
        )

        # Instance lifecycle service (depends on many services, including messaging)
        self._lifecycle_service = InstanceLifecycleService(
            manager=self,
            cancellation_service=self._cancellation_service,
            events_service=self._events_service,
            job_queue_service=self._job_queue_service,
        )

        # Update messaging service with lifecycle service reference
        # (lifecycle service needs messaging for some operations)
        # Note: This is done after both are created to avoid circular issues

        # NEW: CompletionRegistry for synchronous agent invoke-and-wait
        from .services.completion_registry import get_completion_registry
        self._completion_registry = get_completion_registry()

        # MCP service for managing MCP tool lifecycle
        from .services.mcp_service import McpService
        self._mcp_service = McpService(manager=self)

        # ── Project Skill Source (project-skill-loader Phase 4) ────────
        # Constructed UNCONDITIONALLY (A10 SITE 4 — the Agent-Snapshot
        # precedent, ``manager.py:2499-2553`` flavor: repositories +
        # services built ALONGSIDE the other repositories, decoupled
        # from ``config.skill_evolution``). Construction is CHEAP by
        # design (Q8b: no LLM, no DB, no filesystem reads — the first
        # scan is lazy per root on first touch). The knob
        # (``ENSEMBLE_PROJECT_SKILL_SOURCE_ENABLED``, boot-time only)
        # does NOT gate construction — it gates INJECTION: knob OFF ⇒
        # ``_project_skill_source`` (the Phase-3 tool contract
        # attribute) stays ``None`` and every service gets
        # ``file_source=None`` (byte-identical search/list/view
        # results, zero ``pf-`` rows). ``_project_skill_source_service``
        # always holds the constructed service for observability
        # (``detail.skill_sources`` publishes ``enabled:false`` with an
        # honest empty-roots census under OFF — A11).
        from .services.project_skill_source.service import (
            ProjectSkillSourceService,
        )
        from .repositories.project_skill_file.repository import (
            ProjectSkillEmbeddingRepository,
            ProjectSkillFileRepository,
            ProjectSkillUsageRecordRepository,
        )
        self._project_skill_source_file_repo = ProjectSkillFileRepository(
            self._engine
        )
        self._project_skill_source_embedding_repo = (
            ProjectSkillEmbeddingRepository(self._engine)
        )
        self._project_skill_source_usage_repo = (
            ProjectSkillUsageRecordRepository(self._engine)
        )
        self._project_skill_source_service = ProjectSkillSourceService(
            instance_repository=self._instance_repository,
            project_repository=self._project_repository,
            file_repository=self._project_skill_source_file_repo,
            embedding_repository=self._project_skill_source_embedding_repo,
            # The evolution-lane embedding service doesn't exist yet at
            # this point in init; bound post-cluster via
            # ``set_embedding_service`` when the evolution config
            # present (None stays None in the M10 shape — file skills
            # degrade to BM25-only, A4 fail-soft).
            embedding_service=None,
            llm_config={},
        )
        # Phase-3 tool-contract attributes (``skill_tools.py`` reads
        # these via getattr; absent ⇒ soft-fail):
        #   * ``_project_skill_source``            — knob-gated
        #   * ``_project_skill_file_repository``   — invalid-rows mirror
        #   * ``_project_skill_usage_repository``  — metrics-only feedback
        self._project_skill_file_repository = (
            self._project_skill_source_file_repo
        )
        self._project_skill_usage_repository = (
            self._project_skill_source_usage_repo
        )
        _pfss_enabled = bool(
            getattr(
                self.config, "project_skill_source", None
            ).enabled
            if getattr(self.config, "project_skill_source", None) is not None
            else True
        )
        if _pfss_enabled:
            self._project_skill_source = self._project_skill_source_service
            # Boot-time EXTRA_ROOTS hygiene (task 6): log-loud on
            # nonexistent configured paths — dev-only knob, but a
            # silently-absent root is undiagnosable at 2am.
            cfg = getattr(self.config, "project_skill_source", None)
            for _extra in (
                cfg.extra_roots if cfg is not None else []
            ):
                if not os.path.isabs(_extra):
                    logger.warning(
                        "[ProjectSkillSource] EXTRA_ROOTS entry %r is not "
                        "absolute — ignored (fail-closed, W-5)",
                        _extra,
                    )
                elif not os.path.isdir(_extra):
                    logger.warning(
                        "[ProjectSkillSource] EXTRA_ROOTS entry %r does not "
                        "exist on disk — the resolver will never bind it "
                        "(W-5 binding still applies per-project)",
                        _extra,
                    )
        else:
            self._project_skill_source = None
            logger.info(
                "[ProjectSkillSource] file source DISABLED via "
                "ENSEMBLE_PROJECT_SKILL_SOURCE_ENABLED (boot-time only, "
                "restart required) — file_source=None on every service; "
                "search/list/view results are byte-identical to the "
                "pre-loader daemon; zero pf- rows expected in any skill "
                "table."
            )

        # Skill Evolution services (Phase 2 — wire through to manager facade)
        if self.config.skill_evolution is not None:
            # ``base_url_backup`` reaches the raw-SDK/embedding consumers
            # (``SkillEmbeddingService`` / ``SkillSearchService``) and the
            # HA facade at chat-call time. See
            # ``daemon/services/llm_failover.py``.
            skill_llm_config: dict[str, Any] = {
                "base_url": self.config.llm.base_url,
                "base_url_backup": self.config.llm.base_url_backup,
                "api_key": self.config.llm.api_key,
                "model": self.config.llm.model,
                # Dedicated Stage-3 skill-search selector model
                # (``SkillSearchService._llm_select`` resolves key
                # ``selector_model``). Literal default "quick" — the
                # selector never rides the main model.
                "selector_model": self.config.skill_evolution.selector_model,
                "model_vision": self.config.llm.model_vision,
                "temperature": self.config.llm.temperature,
                "request_timeout": self.config.llm.request_timeout,
                # Opt-in outbound request-body gzip compression
                # (``OPENAI_REQUEST_GZIP``). Threaded through the raw
                # SDK helper factories (skill_search /
                # skill_embedding / skill_evolution) so they can build
                # gzip-enabled httpx clients when the operator knob is
                # on. Default False — no client is attached and the
                # openai SDK uses its built-in default httpx client
                # (zero behavior change).
                "request_gzip": self.config.llm.request_gzip,
            }
            self._skill_embedding_service = SkillEmbeddingService(
                config=self.config.skill_evolution,
                embedding_repo=self._skill_embedding_repo,
                llm_config=skill_llm_config,
            )
            self._skill_store_service = SkillStoreService(
                skill_repo=self._skill_repo,
                lineage_repo=self._skill_lineage_repo,
                embedding_service=self._skill_embedding_service,
            )
            self._skill_search_service = SkillSearchService(
                skill_repo=self._skill_repo,
                embedding_repo=self._skill_embedding_repo,
                embedding_service=self._skill_embedding_service,
                llm_config=skill_llm_config,
                config=self.config.skill_evolution,
                # Agent-ownership filter (2026-10-21): the search
                # layer joins skills.source_skill_bank_id ->
                # skill_bank.id to keep owner-private planner
                # skills out of other agents' injection results.
                skill_bank_repo=self._skill_bank_repo,
                # A10 SITE 1 (project-skill-loader Phase 4): the file
                # source is fused into the search corpus when the knob
                # is ON (``_project_skill_source`` is the knob-gated
                # Phase-3 tool-contract attribute — ``None`` under OFF
                # keeps this service byte-identical to its pre-fusion
                # behavior, NFR-COMPAT-1).
                file_source=self._project_skill_source,
            )
        else:
            self._skill_embedding_service = None
            self._skill_store_service = None
            self._skill_search_service = None

        # Project Blueprint: matching engine (BM25 + vector fusion).
        # G4 fix: construct whenever the BLUEPRINT embedding service is
        # available, REGARDLESS of whether skill_evolution is configured.
        # ``self._blueprint_matcher`` is no longer gated on
        # ``self._skill_embedding_service is not None`` (rev 1 mistake —
        # it coupled blueprints to skill_evolution).
        if self._blueprint_embedding_service is not None:
            self._blueprint_matcher = BlueprintMatcher(
                repository=self._blueprint_repo,
                embedding_service=self._blueprint_embedding_service,
                config=self.config.blueprint,
            )
        else:
            self._blueprint_matcher = None
            logger.info(
                "BlueprintMatcher not initialized — "
                "BLUEPRINT_EMBEDDING_MODEL not set"
            )

        # Project Blueprint Phase 4: rate limiter + circuit breaker for
        # the blueprinter agent. Caps revisions per hour per project and
        # trips a circuit breaker after N consecutive failures.
        # In-process only — no persistence (state resets on restart,
        # acceptable for a background maintenance agent).
        self._blueprint_rate_limiter = BlueprintRateLimiter()

        # Skill Evolution Phase 4: Tier 0 metrics recorder + Tier 1
        # trigger engine. The four new repositories (``usage``,
        # ``trigger``, ``ab_test``) and the two services
        # (``_skill_metrics_service``, ``_skill_trigger_engine``) are
        # only created when ``skill_evolution`` is configured — same
        # graceful-disabled pattern as the Phase 2 services above.
        # The metrics service also needs ``_instance_repository`` so
        # it can read/clear the ``last_injected_skill_ids`` metadata
        # key the Phase 3 injection service stamps onto instances.
        #
        # The CAPTURED-flow eligibility check (Phase 5) needs the
        # evolution service and a resolver that maps ``agent_id`` to
        # ``AgentMetadata`` (for the ``skill_injection`` gate). The
        # evolution service depends on the metrics service (for
        # ``get_ab_comparison_stats``) and the metrics service
        # depends on the evolution service (for ``check_and_capture``)
        # — a constructor-level cycle. We break it by:
        #
        #   1. Constructing the metrics service with
        #      ``evolution_service=None`` and the registry-backed
        #      ``agent_id_resolver``.
        #   2. Constructing the evolution service with
        #      ``metrics_service=self._skill_metrics_service``.
        #   3. Wiring the back-reference via
        #      ``set_evolution_service``.
        if self.config.skill_evolution is not None:
            self._skill_usage_repo = create_skill_usage_repository(
                engine=self._engine, create_tables=False
            )
            self._skill_trigger_repo = create_skill_trigger_repository(
                engine=self._engine, create_tables=False
            )
            self._skill_ab_test_repo = create_skill_ab_test_repository(
                engine=self._engine, create_tables=False
            )

            # Registry-backed resolver. Returns ``AgentMetadata | None``
            # for the given ``agent_id``. Used by the CAPTURED check
            # to gate on ``skill_injection``. Wrapped in a closure so
            # the metrics service stays decoupled from the registry
            # module (and trivially mockable in tests).
            def _resolve_agent_meta(
                agent_id: str,
                version_tag: str | None = None,
                instance_id: str | None = None,
            ) -> Any:
                # C1 fix: prefer the versioned meta when ``version_tag``
                # is supplied so the ``skill_injection`` gate matches
                # the caller's resolved variant. Falls back to the
                # base (resolved) meta when the tag is missing or the
                # version is unknown — same ``get_version() or
                # get_resolved()`` fallback pattern used by
                # ``_apply_tool_filter`` and
                # ``_check_team_membership``.
                #
                # W2 fix: when ``version_tag`` is not supplied but
                # ``instance_id`` is, look up the instance to read its
                # bound ``agent_tag`` so v2/etc. callers gate on their
                # v2 ``skill_injection`` flag rather than the base
                # one. ``record_task_completion`` now passes
                # ``instance_id`` so the resolver is version-aware
                # without changing ``SkillMetricsService.record_task_completion``'s
                # public signature.
                registry = get_registry()
                resolved_tag = version_tag
                if resolved_tag is None and instance_id is not None:
                    try:
                        _instance = self._instance_repository.get(
                            instance_id
                        )
                        if _instance is not None:
                            resolved_tag = getattr(
                                _instance, "agent_tag", None
                            )
                    except Exception as _resolve_exc:  # pragma: no cover
                        logger.debug(
                            f"_resolve_agent_meta: instance lookup "
                            f"failed for {instance_id[:8]}...: "
                            f"{_resolve_exc}"
                        )
                return (
                    registry.get_version(agent_id, resolved_tag)
                    or registry.get_resolved(agent_id)
                )

            self._skill_metrics_service = SkillMetricsService(
                usage_repo=self._skill_usage_repo,
                skill_repo=self._skill_repo,
                trigger_repo=self._skill_trigger_repo,
                ab_test_repo=self._skill_ab_test_repo,
                config=self.config.skill_evolution,
                instance_repo=self._instance_repository,
                evolution_service=None,  # back-ref set below
                agent_id_resolver=_resolve_agent_meta,
            )
            # Slice ⑥ (plugin subsystem): drift-event store + boot
            # wiring for the publisher seam.  Library callers keep
            # the log-only default; the daemon persists.  The
            # engine's ``drift_event_observed`` condition reads the
            # ``drift_events`` table through this repository.
            from daemon.plugin_subsystem.drift_event_publisher import (
                DriftEventPublisher,
                DriftEventRepository,
                configure_drift_event_publisher,
            )

            _drift_event_repo = DriftEventRepository(self._engine)
            configure_drift_event_publisher(
                DriftEventPublisher(_drift_event_repo)
            )
            self._skill_trigger_engine = SkillTriggerEngine(
                trigger_repo=self._skill_trigger_repo,
                metrics_service=self._skill_metrics_service,
                drift_event_repo=_drift_event_repo,
            )

            # Skill Evolution Phase 3: injection service (depends
            # on both the Phase 2 ``_skill_search_service`` and the
            # Phase 4 ``_skill_ab_test_repo`` so it's initialized
            # here, after both blocks). Renders the search results
            # into an injectable ``HumanMessage`` body and handles
            # deterministic A/B variant selection.
            self._skill_injection_service = SkillInjectionService(
                search_service=self._skill_search_service,
                config=self.config.skill_evolution,
                ab_test_repo=self._skill_ab_test_repo,
                skill_repo=self._skill_repo,
            )
            # A10 SITE 2 (project-skill-loader Phase 4): hand the file
            # source to the injection service through the Phase-3
            # ``set_file_source`` seam — this is what makes STEP-0
            # (file-canon interception in ``inject_explicit_skill``)
            # and the Phase-4 ``inject_skills`` instance threading
            # LIVE in production wiring. Knob OFF ⇒ ``None`` ⇒ STEP-0
            # skipped entirely (approver N8) — byte-identical DB path.
            if self._project_skill_source is not None:
                self._skill_injection_service.set_file_source(
                    self._project_skill_source
                )

            # Skill Evolution Phase 5: evolution service (Tier 2/3
            # analysis, evolution, CAPTURED gate, A/B resolution).
            # Constructed AFTER the metrics service so it can hold a
            # back-reference; the metrics service then receives the
            # evolution service via ``set_evolution_service`` to close
            # the loop. ``llm_config`` reuses the same dict pattern as
            # the Phase 2 services above.
            self._skill_evolution_service = SkillEvolutionService(
                skill_repo=self._skill_repo,
                lineage_repo=self._skill_lineage_repo,
                usage_repo=self._skill_usage_repo,
                embedding_service=self._skill_embedding_service,
                metrics_service=self._skill_metrics_service,
                ab_test_repo=self._skill_ab_test_repo,
                config=self.config.skill_evolution,
                llm_config=skill_llm_config,
            )
            self._skill_metrics_service.set_evolution_service(
                self._skill_evolution_service
            )
            # Phase 4: SkillCloneService — bridges skill_bank templates
            # to project-scoped skills. Used by the injection pipeline
            # to clone-on-miss and by Phase 5's auto-load builder
            # (``_build_auto_load_block`` in context_messages) to
            # materialize the auto-load set.
            self._skill_clone_service = SkillCloneService(
                skill_repo=self._skill_repo,
                skill_bank_repo=self._skill_bank_repo,
                embedding_service=self._skill_embedding_service,
                # F1 — the P5 open-A/B belt in the SHARED head election
                # needs the A/B repository; the resolver's half skips
                # the belt when it is absent, so handing it over here
                # is what makes the two halves agree in PRODUCTION.
                # The attribute is created ABOVE (line 3122) in this
                # same block, so it always exists at this point.
                ab_test_repo=self._skill_ab_test_repo,
            )
            # Phase 4 (W1 fix): wire the clone service back into the
            # injection service so ``inject_explicit_skill`` can use
            # the clone-on-miss path. This must come AFTER
            # ``_skill_clone_service`` is assigned (it's the dependency)
            # but is otherwise order-free — the injection service
            # uses the clone service lazily on the next inject call,
            # not at this point. Guarded with ``hasattr`` so test
            # managers that skip Phase 3 init don't crash here.
            if getattr(self, "_skill_injection_service", None) is not None:
                self._skill_injection_service.set_clone_service(
                    self._skill_clone_service
                )
                # P3-WP2 wiring fix — capability gate (proof-b).
                # Wire the four lookup callables the injection
                # service needs to run the pre-flight BEFORE
                # composing injected content. The lookup closures
                # read the bank row by ``source_skill_bank_id`` and
                # parse ``requirement_json``; the mcp_lookup wraps
                # ``McpServerRepository.get_mcp_server_by_name``
                # into the ``McpLookupResult`` projection the
                # resolver expects; tools_allow reads the agent's
                # effective meta; env_lookup snapshots ``os.environ``
                # at wire time. Day-1 contract: gate is a no-op
                # when ANY lookup is missing (test fixtures,
                # pre-Phase-3 deployments).
                self._wire_skill_injection_capability_gate()
                # E4.1 (skill-system-revival Phase 1, plan §9 E4 / open item
                # E-7): the SHIPPED, idempotent boot-time reconciliation of
                # the stale/shadow skill rows.
                #
                # WHY HERE (the ordering proof):
                #   * it is the LAST call of the skill-services init block,
                #     under the SAME "skill repos present" guard as the
                #     injection wiring above;
                #   * the block runs strictly AFTER ``run_pending_migrations()``
                #     (manager.py:1019) and AFTER ``self._ensure_postgres_columns()``
                #     (manager.py:1036) — so this call is NEVER inside the
                #     one-transaction ensure list (critical note 48a7f77f:
                #     any entry's failure there aborts the boot);
                #   * it completes BEFORE the first injection can occur (the
                #     service is only reachable after this block returns).
                #     The guarantee is NOT timing-dependent anyway: E4.3's
                #     injection-side filter excludes the stale rows even when
                #     this reconciliation has not run yet (DS-24).
                #
                # It is idempotent by construction (a RULE, not a list), it
                # never hard-deletes, never re-activates, and it REFUSES any
                # row whose A/B test is unresolved (no winner is ever
                # declared). Failures are contained: the reconciliation is a
                # SEPARATE boot step, so a fault here logs and continues.
                self._run_skill_stale_deactivation_reconciliation()
        else:
            self._skill_usage_repo = None
            self._skill_trigger_repo = None
            self._skill_ab_test_repo = None
            self._skill_metrics_service = None
            self._skill_trigger_engine = None
            self._skill_injection_service = None
            self._skill_evolution_service = None
            self._skill_clone_service = None  # Phase 4: clone-on-miss service
            # ``_skill_job_dispatcher`` is initialized in
            # ``set_job_queue_service`` — guard against the rare
            # case where that setter is never called so attribute
            # lookups (``getattr(manager, '_skill_job_dispatcher',
            # None)``) still see ``None`` rather than ``AttributeError``.
            self._skill_job_dispatcher = None

            # ── A10 SITE 3 + B1 None-safe construction ────────────────
            # (project-skill-loader Phase 4). Knob ON + evolution
            # absent ⇒ the M10 FILE-ONLY mode: the services are
            # CONSTRUCTED with None-shaped deps instead of left dark
            # (planner ruling B1 option (a)). This overrides the
            # ``_skill_search_service = None`` the search-cluster
            # else-branch set above — "attribute exists" was verified
            # to mean EXISTS-AS-None at this site; the CONSTRUCTION
            # here is the fix. ``skill_repo=None`` is the explicit
            # file-only corpus signal; stage 2 skips (no embedding
            # service), stage 3 skips (no config) ⇒ deterministic
            # degraded selection with the ``degraded: "file_only"``
            # marker (A9 pinned semantics). Knob OFF ⇒ everything
            # stays None (M4: today's "not yet available" soft-fail).
            if self._project_skill_source is not None:
                self._skill_search_service = SkillSearchService(
                    skill_repo=None,
                    embedding_repo=None,
                    embedding_service=None,
                    llm_config={},
                    config=None,
                    skill_bank_repo=None,
                    file_source=self._project_skill_source,
                )
                self._skill_injection_service = SkillInjectionService(
                    search_service=self._skill_search_service,
                    config=None,
                    ab_test_repo=None,
                    skill_repo=None,
                )
                self._skill_injection_service.set_file_source(
                    self._project_skill_source
                )
                logger.info(
                    "[ProjectSkillSource] M10 file-only mode ACTIVE "
                    "(skill_evolution absent, knob ON): file-skill "
                    "search/view/list live with BM25-only ranking "
                    "(degraded: file_only); create/fix stay DB-gated."
                )

        # Phase-4 wiring close-out: bind the evolution-lane embedding
        # service into the file source NOW that the cluster has run
        # (construction was cheap/None-shaped above; the A4(vii)
        # trigger-query embedding refresh needs it). Evolution absent ⇒
        # stays None (fail-soft BM25-only file skills).
        if self._skill_embedding_service is not None:
            self._project_skill_source_service.set_embedding_service(
                self._skill_embedding_service
            )

        # ── Agent Snapshot v1 (Wave 2b — Wave 1b review NIT #6) ────────
        # Snapshot repository + services constructed ALONGSIDE the other
        # repositories (skill_repository pattern) so tool factories and
        # the consumption seam never hand-assemble dependencies. The
        # repository is unconditional (read paths + boot sweep are
        # always available); the embedding service is best-effort — its
        # failures degrade search to BM25+tag-overlap by design.
        self._snapshot_repo = SnapshotRepository(engine=self._engine)
        # LLM config: same dict shape the skill services use (the raw-SDK
        # consumers read ``base_url`` / ``base_url_backup`` / ``api_key`` /
        # ``request_gzip``). Built unconditionally here — the snapshot
        # subsystem is decoupled from ``config.skill_evolution`` at the
        # service layer, so it must not depend on that block having run.
        snapshot_llm_config: dict[str, Any] = {
            "base_url": self.config.llm.base_url,
            "base_url_backup": self.config.llm.base_url_backup,
            "api_key": self.config.llm.api_key,
            "model": self.config.llm.model,
            "model_vision": self.config.llm.model_vision,
            "request_timeout": self.config.llm.request_timeout,
            "request_gzip": self.config.llm.request_gzip,
        }
        # Embedding endpoint config (duck-typed): reuse the skill-evolution
        # embedding fields when the operator configured them (same
        # endpoint serves both caches); otherwise all-None so the service
        # resolves model/base_url/api_key from its own fallbacks.
        _snapshot_embed_src: Any = (
            self.config.skill_evolution
            if self.config.skill_evolution is not None
            else SimpleNamespace(
                embedding_model=None,
                embedding_base_url=None,
                embedding_api_key=None,
                embedding_dimensions=None,
            )
        )
        self._snapshot_embedding_service = SnapshotEmbeddingService(
            config=_snapshot_embed_src,
            snapshot_repo=self._snapshot_repo,
            llm_config=snapshot_llm_config,
        )
        self._snapshot_service = SnapshotService(
            self,
            self._snapshot_repo,
            snapshot_embedding_service=self._snapshot_embedding_service,
        )
        # Decision Module (P1, shadow-only) — overlay wiring.
        # D1: the PRODUCTION construction goes through the SINGLE named
        # factory, which stamps the configured predicate from the
        # EXPLICIT decision signal (resolve_values, not from_source).
        #
        # B-2 (council round 4) — the dependency is DEFENSIVE. The
        # decision config is OPTIONAL: a config object without the
        # section (a ``MagicMock(spec=Config)`` fixture, a legacy
        # config, a partially-initialised config) must NOT raise out of
        # the manager — the module is simply NOT INSTALLED (inert, seam
        # OFF, no overlay in the search service). That is the doctrine:
        # fail CLOSED to inert, never fail the boot.
        self._decision_kill_resolver = None
        self._decision_overlay = None
        try:
            from daemon.services.decision.factory import (
                build_decision_overlay_defensively,
            )

            _dec = build_decision_overlay_defensively(
                engine=self._engine,
                config=self.config,
                settings_service_getter=lambda: self._settings_service,
                board_service=self._board_service,
            )
            if _dec is not None:
                self._decision_kill_resolver = _dec.kill_resolver
                self._decision_overlay = _dec.overlay
            else:
                # B-2 — the decision config is absent or invalid: the
                # module is NOT INSTALLED (inert, seam OFF). The
                # manager does NOT raise.
                logger.warning(
                    "[DecisionModule] overlay NOT installed "
                    "(no usable decision config — inert)"
                )
        except Exception as exc:  # noqa: BLE001 — the module is OPTIONAL
            # TYPE only (B-1): the daemon log is agent-readable.
            logger.warning(
                "[DecisionModule] overlay NOT installed (non-fatal): %s",
                type(exc).__name__,
            )
        self._snapshot_search_service = SnapshotSearchService(
            snapshot_repo=self._snapshot_repo,
            embedding_service=self._snapshot_embedding_service,
            llm_config=snapshot_llm_config,
            staleness_fn=compute_staleness_report,
            decision_overlay=self._decision_overlay,
        )
        # R16 — monitoring counters (Wave 3). Always wired (the
        # service holds no expensive state and the row count is the
        # source of truth). The tool surface consults it on every
        # ``snapshot_create`` (capture path) and the WARM branch of
        # the unified ``spawn_instance`` spawn path; the surface endpoint
        # ``GET /api/settings/snapshot-usage-metrics`` reads it for
        # the FE.
        from .services.snapshot_metrics_service import SnapshotMetricsService
        self._snapshot_metrics_service = SnapshotMetricsService(
            engine=self._engine,
        )

        # Initialize MCP warm-up pool (non-blocking background warmup)
        self._init_warmup_pool()

        # ── Empress_Lovely_Care — the write-path callback ───────────────────────
        # The flag flips WITHOUT a daemon restart (the settings write path
        # invalidates the L5 cache), so the Empress system-schedule row's
        # enablement must follow the flip. The subscription happens HERE,
        # at CONSTRUCTION time: the callback list is process-global, and a
        # re-``initialize()`` must never subscribe twice.
        #
        # The import is LAZY (import-safety: the registry/flag modules stay
        # importable on their own).
        from daemon.services import empress_lovely_care as _empress_lovely_care_module

        self._empress_lovely_care_reconcile_tasks: set[asyncio.Task] = set()
        _empress_lovely_care_module.register_state_callback(
            self._on_empress_lovely_care_state_change
        )

    def _has_non_terminal_injection_for(self, report_message_id: str) -> bool:
        """Return ``True`` if a non-terminal ``report_injections`` row exists for ``report_message_id``.

        Phase 2 (pause-report-recovery task 2.3) helper for the FM-1
        type-aware guard. Looks up the
        ``ReportInjection.report_message_id`` column and returns
        ``True`` when the row's state is PENDING or DEFERRED (both
        non-terminal — the obligation is still owed).

        Handles the ``report_message_id IS NULL`` shape (C4) by
        returning ``False`` — a NULL-keyed row is a Site-1 marker
        shape, and the FM-1 guard's exemption predicate explicitly
        covers ONLY rows WITH an artifact. NULL-keyed rows are
        reconciled by the recovery sweep / router (task 2.1+2.2)
        before the FM-1 loop sees them.

        Lookup-error default (D1, 2026-08-20): a repository
        exception returns ``True`` (exempt/preserve) — a transient
        DB error must not let FM-1 kill a PENDING PROCESS_REPORT
        task. See the inline D1 comment for the rationale.

        Args:
            report_message_id: The ``message_id`` of the candidate
                ``completion_report`` ``MessageQueue`` row.

        Returns:
            ``True`` when a PENDING or DEFERRED
            ``report_injections`` row references this
            ``report_message_id``, OR when the lookup itself failed
            (D1 safe default — preserve the task); ``False``
            otherwise (including the NULL-keyed shape and the
            terminal INJECTED / TASK_DELIVERED shape).
        """
        from .repositories.report_injection.models import (
            ReportInjectionState,
        )

        if report_message_id is None:
            return False
        try:
            row = self._report_injection_repo.find_row_by_report_message_id(
                report_message_id
            )
        except Exception as exc:  # noqa: BLE001 — FM-1 exemption predicate
            # D1 (2026-08-20, leader-decided): lookup error → EXEMPT
            # (return True). Passive+recoverable beats destructive+
            # recoverable — the pre-D1 ``return False`` let the FM-1
            # loop KILL the PENDING PROCESS_REPORT task on a
            # transient DB error (recreating the incident variant
            # (c) freeze). A false exemption merely leaves the task
            # to the worker pool / claim lane, which is exactly
            # where a healthy row would be delivered anyway.
            logger.warning(
                f"_has_non_terminal_injection_for: lookup failed "
                f"message_id={report_message_id[:8]}...: "
                f"{type(exc).__name__}: {exc} — defaulting to "
                f"EXEMPT (True) so FM-1 preserves the task"
            )
            return True
        if row is None:
            return False
        return row.state in (
            ReportInjectionState.PENDING.value,
            ReportInjectionState.DEFERRED.value,
        )

    async def _is_parent_terminal(self, parent_id: str) -> bool | None:
        """Return ``True`` if parent is NON-terminal, ``False`` if terminal, ``None`` if missing.

        Phase 2 (pause-report-recovery task 2.1) helper for the
        router's deferred-recovery step. Used to decide whether the
        terminal-parent revival path is needed before re-entering
        child completion.

        This is an ``async def`` because the router awaits the
        result (``await self._is_parent_terminal(...)`` at
        ``resume_processing_job``). The repository lookup is a
        blocking sync call, so it runs in a worker thread via
        ``asyncio.to_thread`` — calling ``self._instance_repository.get``
        directly on the loop would block the event loop.

        Args:
            parent_id: The parent instance ID to inspect.

        Returns:
            ``True`` — parent is RUNNING / IDLE / WAITING / etc.
            (the natural completion path will drain the report).
            ``False`` — parent is COMPLETED / TERMINATED / ERROR /
            FAILED (revival required before re-entry).
            ``None`` — parent row missing (caller skips the
            recovery).
        """
        try:
            inst = await asyncio.to_thread(
                self._instance_repository.get, parent_id
            )
        except Exception as exc:  # noqa: BLE001 — lookup-fail → None (caller skips)
            logger.warning(
                f"_is_parent_terminal: lookup failed "
                f"parent={parent_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            return None
        if inst is None:
            return None
        return inst.status not in (
            InstanceStatus.COMPLETED.value,
            InstanceStatus.TERMINATED.value,
            InstanceStatus.ERROR.value,
            InstanceStatus.FAILED.value,
        )

    def _get_event_loop(self) -> asyncio.AbstractEventLoop:
        """Return the manager's asyncio loop (sync accessor).

        Phase 2 helper for the periodic recovery sweep (which runs
        on a plain ``threading.Thread`` and needs the canonical
        loop to schedule async coroutines via
        ``asyncio.run_coroutine_threadsafe``).

        F5 (2026-08-20): loop-fallback hardening — ported from
        the recovery service's hardened copy
        (``daemon/services/report_delivery_recovery.py`` Y3, also
        same day). Both copies now share the same contract: when
        the manager's stored loop is unset / closed AND
        ``asyncio.get_event_loop()`` raises ``RuntimeError``,
        this helper logs a WARNING and raises ``RuntimeError``
        (NOT ``asyncio.new_event_loop()``).

        Why drop the ``new_event_loop`` fallback: a brand-new
        loop is NOT the manager's canonical loop. Scheduling
        onto it from a worker thread while blocking on
        ``.result(timeout=8.0)`` is a confusing failure mode —
        a fresh, never-running loop would just hang the worker
        on ``.result()`` until the 8s budget expires, masking
        the real problem (the daemon loop is closed / absent).
        A caller that genuinely needs a loop MUST wire one —
        silent fallback hides the misconfiguration.

        Returns:
            The manager's loop (``self._loop``, set during
            ``initialize()``) when it is non-None and not
            closed. Otherwise the live ``asyncio.get_event_loop()``
            if one is set on this thread. Otherwise raises
            ``RuntimeError`` (caller is expected to absorb the
            error in its per-row ``except Exception`` and retry
            next sweep cycle).

        Caller audit (F5, 2026-08-20) — every production caller
        already wraps ``.result(timeout=8.0)`` in
        ``except Exception``, so the new ``RuntimeError`` is
        absorbed naturally and the row is bumped to
        ``out.errors``:

        * ``daemon/manager.py`` ``_reenter_completion_via_loop``
          (~line 6434) — ``try / except Exception`` absorbs
          the new RuntimeError.
        * ``daemon/manager.py`` ``_fetch_subshape_a_content_sync``
          (~line 6696) — ``try / except Exception`` absorbs
          the new RuntimeError.

        Caller test bindings:

        * ``tests/unit/test_resume_router_deferred_recovery.py``
          line 1230 sets ``holder._loop`` to
          ``asyncio.get_running_loop()`` (the test's live loop),
          so the ``loop is not None and not loop.is_closed()``
          branch returns immediately. No regression.
        * ``tests/unit/test_resume_router_deferred_recovery.py``
          line 491 sets ``manager._loop = None`` but does NOT
          actually invoke ``_get_event_loop`` (the test path
          uses ``manager._session_scope()`` directly), so the
          hardening branch is not exercised.
        * ``tests/unit/test_report_delivery_recovery_service.py``
          exercises the recovery service's OWN hardened copy
          (``service._get_event_loop``), not the manager's —
          independent path, no regression.
        """
        loop = getattr(self, "_loop", None)
        if loop is not None:
            if not loop.is_closed():
                return loop
            # Manager's stored loop is closed (shutdown /
            # restart-replay path). Fall through to
            # ``asyncio.get_event_loop()`` and accept that
            # the closed-loop branch is now observable — if
            # the live-resolution path also fails, the
            # terminal branch raises.
            logger.warning(
                "InstanceManager._get_event_loop: manager._loop "
                "is closed — falling back to "
                "asyncio.get_event_loop()"
            )
        try:
            return asyncio.get_event_loop()
        except RuntimeError:
            # Terminal branch: no live loop available. The
            # caller MUST retry on the next cycle — DO NOT
            # create a fresh loop (Y3: a fresh loop masks the
            # closed-loop state behind a confusing dead-lock
            # on ``.result()``). Log a WARNING for operator
            # visibility and raise ``RuntimeError``.
            logger.warning(
                "InstanceManager._get_event_loop: no live event "
                "loop available (manager._loop closed or unset, "
                "no running loop in this thread); the caller "
                "will retry on the next sweep cycle"
            )
            raise RuntimeError(
                "report-delivery recovery: no live event loop "
                "available (manager._loop closed and no running "
                "loop in caller thread)"
            ) from None

    @contextlib.contextmanager
    def _session_scope(self):
        """Yield a ``WriteGuardSession`` over the manager's engine.

        Phase 2 helper (pause-report-recovery). Wraps a SQLModel
        ``Session`` with the write-pause guard so the Phase 2
        reconciliation / revival paths share the same gate the rest
        of the daemon uses. Closes the session on exit.
        """
        session = Session(self._engine)
        try:
            with WriteGuardSession(session, self._write_guard) as guarded:
                yield guarded
        finally:
            session.close()


    def get_blueprint_write_service(
        self,
        project_id: str,
    ) -> BlueprintWriteService:
        """Factory for the canonical write boundary (C5).

        Returns a :class:`BlueprintWriteService` bound to ``project_id``
        and the manager's blueprint subsystem. Used by the REST router,
        the blueprinter tools, and (in Phase 3) the admission
        coordinator. ALL blueprint writes route through this service so
        the five invariants (rate-limit, embed-before-commit, revision
        capture, atomic publish unit, rate-limit record) are enforced on
        every path.
        """
        return BlueprintWriteService(
            repository=self._blueprint_repo,
            embedding_repository=self._blueprint_embedding_repo,
            embedding_service=self._blueprint_embedding_service,
            rate_limiter=self._blueprint_rate_limiter,
            config=self.config.blueprint,
            project_id=project_id,
            manager=self,  # for save-plan metadata + future history hooks
        )

    def _bootstrap_builtin_servers(self) -> None:
        """Bootstrap built-in MCP servers on daemon startup.

        For each registered built-in server definition:
        1. Check if server is disabled via MCP_DISABLE_BUILT_IN_{NAME} env var
        2. If disabled:
           - If DB record exists → deactivate it (set is_active=False)
           - If no DB record → skip (don't create)
        3. If not disabled:
           - If no DB record → create with is_active=True
           - If DB record exists and is_builtin=True:
             - If schema version differs → update config (preserve is_active)
             - If is_active=False (previously disabled) → reactivate (set is_active=True)
             - Otherwise → no-op (idempotent)
           - If DB record exists and is_builtin=False → log warning, skip

        Fault-tolerant: per-server try/except, logs errors and continues.
        Idempotent: safe to run multiple times.
        """
        registry = get_mcp_registry()
        definitions = registry.get_all()
        registered_names = {d.name for d in definitions}
        if not definitions:
            logger.info("No built-in MCP servers registered")
            self._deactivate_orphaned_builtin_servers(registered_names)
            return

        logger.info(f"Bootstrapping {len(definitions)} built-in MCP servers...")

        # P2-G (plane-pm-issue-tools, 2026-11-02): builtin names whose row
        # was DEACTIVATED on a workspace refusal this boot. The layer-3
        # cross-check reads this so a policy-refused server is never
        # classified as "never registered" (P3-E).
        policy_refused: set[str] = set()

        for definition in definitions:
            try:
                # Check if server is disabled via env var (FIRST)
                if is_builtin_disabled(definition.name):
                    existing = self._mcp_server_repository.get_mcp_server_by_name(definition.name)
                    if existing is None:
                        logger.info(f"Built-in MCP server '{definition.name}' disabled (MCP_DISABLE_BUILT_IN_{definition.name.upper()}), skipping creation")
                        continue
                    elif existing.is_builtin:
                        self._mcp_server_repository.update_mcp_server(existing.id, is_active=False)
                        logger.info(f"Built-in MCP server '{definition.name}' disabled (MCP_DISABLE_BUILT_IN_{definition.name.upper()}), deactivated existing record")
                    else:
                        logger.warning(f"Skipping built-in MCP server '{definition.name}': a user-created server with this name already exists")
                    continue

                # Module availability pre-check — runs AFTER disable so user
                # intent wins. If a DB record exists for a now-unavailable
                # builtin, the disable path above already deactivated it; we
                # just need to NOT create a fresh record.
                #
                # Resolved ONCE here: the BOOLEAN is threaded through the
                # body; the heal site below re-reads the MEMOISED
                # resolution (same object — P2-H's conditionality gate).
                available = definition.is_available()
                if not available:
                    pkg = definition.required_package
                    # W-7 / P5 / P5c (plane-pm-issue-tools Phase 3): the
                    # skip is LOUD and TYPED. The base INFO line named
                    # neither the agents that expected the server nor the
                    # env vars that were missing — which is exactly why a
                    # project-manager with ``mcp_full_access: ["plane"]``
                    # and zero plane tools produced no error anywhere.
                    # R-3: this WARNING is the ONLY reason interpolator —
                    # every other emitter points at it.
                    referencing = self._agents_referencing_builtin_mcp(
                        definition.name
                    )
                    # C1 (reviewer-adjudicated tidier must-fix
                    # 2026-11-02): a FAILED enumeration (None) renders
                    # as "could not be determined" — never as the false
                    # fact "no agent references it" (the empty-list
                    # case, which IS assertable).
                    if referencing is None:
                        agents_part = (
                            "; the referencing agents could not be "
                            "determined (registry unavailable)"
                        )
                    elif referencing:
                        agents_part = (
                            f"; agents with mcp_full_access="
                            f"['{definition.name}']: "
                            f"{', '.join(referencing)}"
                        )
                    else:
                        agents_part = (
                            "; no agent references it via mcp_full_access"
                        )
                    cause = definition.unavailability_cause()
                    if cause == CAUSE_WORKSPACE_REFUSED:
                        reason = definition.unavailable_reason() or (
                            "workspace resolution refused"
                        )
                        # P2-G: deactivate any pre-existing ACTIVE row so
                        # the warmup pool, the schema discovery, and the
                        # layer-3 cross-check never treat a refused server
                        # as registered. Mirrors the MCP_DISABLE_BUILT_IN_*
                        # path above. AD2 boundary: the row's
                        # config.headers is NEVER logged or echoed here.
                        existing = self._mcp_server_repository.get_mcp_server_by_name(
                            definition.name
                        )
                        if (
                            existing is not None
                            and existing.is_builtin
                            and existing.is_active
                        ):
                            self._mcp_server_repository.update_mcp_server(
                                existing.id, is_active=False
                            )
                            policy_refused.add(definition.name)
                            logger.warning(
                                "Builtin '%s' deactivated — workspace refused "
                                "(POLICY): %s%s",
                                definition.name,
                                reason,
                                agents_part,
                            )
                        else:
                            if existing is not None:
                                policy_refused.add(definition.name)
                            logger.warning(
                                "Builtin '%s' skipped — workspace refused "
                                "(POLICY): %s%s",
                                definition.name,
                                reason,
                                agents_part,
                            )
                    elif cause == CAUSE_DELIBERATELY_DISABLED:
                        # An operator decision is NOT an operational
                        # warning (P5c: the deliberately-disabled cause
                        # produces no WARNING). The one-line notice is
                        # already emitted by the definition itself.
                        logger.info(
                            "Builtin '%s' skipped — deliberately disabled%s",
                            definition.name,
                            agents_part,
                        )
                    elif pkg is not None:
                        logger.warning(
                            "Builtin '%s' skipped — package '%s' not installed "
                            "(pip install %s)%s",
                            definition.name,
                            pkg,
                            pkg,
                            agents_part,
                        )
                    else:
                        missing_names = definition.missing_env_vars()
                        if not missing_names and cause == CAUSE_UNAVAILABLE:
                            # C3 (reviewer-adjudicated tidier must-fix
                            # 2026-11-02): an UNAVAILABLE cause with NO
                            # missing env vars is the quarantine/package
                            # shape — the config is PRESENT, so "missing
                            # environment configuration: unknown" was a
                            # FALSE fact. Render the typed
                            # unavailable_reason() (which names the
                            # quarantine / missing package) VERBATIM,
                            # with the init-guard remediation pointer.
                            detail = definition.unavailable_reason() or (
                                "unknown"
                            )
                            cause_display = detail
                            logger.warning(
                                "Builtin '%s' skipped — %s "
                                "(see the init-guard quarantine state on "
                                "GET /api/mcp-servers)%s",
                                definition.name,
                                detail,
                                agents_part,
                            )
                        else:
                            missing = ", ".join(missing_names) or (
                                "unknown"
                            )
                            cause_display = f"missing: {missing}"
                            logger.warning(
                                "Builtin '%s' skipped — missing environment "
                                "configuration: %s (see server definition "
                                "docs)%s",
                                definition.name,
                                missing,
                                agents_part,
                            )
                        # F3 (reviewer fold 2026-11-02): the stale-row NOTICE —
                        # shape (b), deliberately NOT deactivation. P2-G scoped
                        # deactivation to the workspace-REFUSED cause (a policy
                        # verdict); an unavailable boot is a TRANSIENT config
                        # absence and P2-H's posture is to DEFER mutations on
                        # non-available boots (the heal defers — same posture).
                        # The availability gate (mcp_service) already blocks
                        # delivery, so this is OPERATOR SIGNAL only: a
                        # pre-existing ACTIVE row survives with its persisted
                        # slug and would otherwise emit NO signal at all.
                        # AD2 boundary: echo the x-workspace-slug SCALAR only —
                        # never the config.headers dict (it carries the bearer).
                        # C3: the cause line is cause-aware — the quarantine
                        # shape names the quarantine, the missing-env shape
                        # names the vars.
                        unavailable_detail = cause_display
                        stale = (
                            self._mcp_server_repository.get_mcp_server_by_name(
                                definition.name
                            )
                        )
                        if (
                            stale is not None
                            and stale.is_builtin
                            and stale.is_active
                        ):
                            stale_headers = (
                                stale.config.get("headers")
                                if isinstance(stale.config, dict)
                                else None
                            )
                            # A1: case-insensitive header-NAME lookup —
                            # a case-variant ``X-Workspace-Slug`` key in
                            # a persisted row reads the same as the
                            # canonical lowercase key.
                            persisted_slug = _header_value(
                                stale_headers, "x-workspace-slug"
                            )
                            logger.warning(
                                "Builtin '%s' has a STALE ACTIVE row while the "
                                "server is unavailable this boot — the row is "
                                "NOT delivered to agents while unavailable "
                                "(per-instance availability gate skips it); "
                                "the row stays ACTIVE and is re-delivered on "
                                "the next available boot. Persisted "
                                "x-workspace-slug: %r. Cause: %s. "
                                "Remediation: restore the missing environment "
                                "configuration (or clear the quarantine), or "
                                "disable the builtin deliberately "
                                "(PLANE_MCP_ENABLED=false)%s",
                                definition.name,
                                persisted_slug,
                                unavailable_detail,
                                agents_part,
                            )
                    continue

                default_config = definition.build_config({})
                schema_dicts = definition.get_config_schema()
                schema_version = definition.schema_version

                existing = self._mcp_server_repository.get_mcp_server_by_name(definition.name)

                if existing is None:
                    # Create new built-in server
                    self._mcp_server_repository.create_mcp_server(
                        name=definition.name,
                        description=definition.description,
                        config=default_config,
                        is_builtin=True,
                        config_schema=schema_dicts,
                        config_schema_version=schema_version,
                    )
                    logger.info(f"Created built-in MCP server: {definition.name}")
                elif existing.is_builtin:
                    # P2-H (plane-pm-issue-tools): the heal is CONDITIONAL
                    # on availability — a workspace refusal defers it, so a
                    # refusal boot leaves the row's config_schema_version
                    # UNCHANGED. Structurally the skip branch above already
                    # returned; this explicit gate states the invariant so
                    # a future refactor that reorders the two cannot
                    # silently heal a refused row.
                    if not available:  # pragma: no cover — defensive double gate
                        continue
                    # Check if previously disabled (is_active=False) and reactivate
                    if not existing.is_active:
                        self._mcp_server_repository.update_mcp_server(
                            existing.id,
                            is_active=True,
                        )
                        logger.info(f"Reactivated built-in MCP server: {definition.name}")
                    # P2-I (plane-pm-issue-tools): the plane-scoped
                    # SLUG-EQUALITY heal trigger. The schema-version heal
                    # is one-shot; under the ADJ-1 live-exempt rule a
                    # permitted-slug change on live would otherwise leave
                    # the persisted headers['x-workspace-slug'] STALE
                    # until the next schema bump. A plane row whose
                    # persisted slug differs from the RESOLVED slug heals
                    # NOW (headers re-materialised from the current env;
                    # operator env axis preserved). PLANE-SCOPED ONLY —
                    # webfetch/context7 rows are untouched.
                    slug_drift = False
                    if definition.name == "plane":
                        resolved_slug = current_plane_workspace().slug or ""
                        existing_headers = (
                            existing.config.get("headers")
                            if isinstance(existing.config, dict)
                            else None
                        )
                        # A1: the drift computation reads the
                        # ACTUALLY-PERSISTED value — a case-variant
                        # header NAME (``X-Workspace-Slug``) reads the
                        # same as the canonical key, so drift is
                        # computed from the real value instead of a
                        # spurious ``None`` (a None-vs-resolved mismatch
                        # healed rows whose slug actually MATCHED).
                        # Value case-sensitivity is UNCHANGED — the
                        # comparison stays exact.
                        persisted_slug = _header_value(
                            existing_headers, "x-workspace-slug"
                        )
                        slug_drift = persisted_slug != resolved_slug
                    if existing.config_schema_version != schema_version or slug_drift:
                        # C3 / BLOCKING 3: the heal is ENV-PRESERVING.
                        # The operator-set env (the pinned
                        # ``CONTEXT7_API_URL``) and the KMS-marker keys
                        # SURVIVE the schema-version change; only the
                        # template-derived defaults are rebuilt. The
                        # previous whole-config replace silently DROPPED
                        # them on the first boot after the upgrade.
                        healed_config = _heal_config_preserving_env(
                            default_config,
                            existing.config,
                        )
                        self._mcp_server_repository.update_mcp_server(
                            existing.id,
                            config=healed_config,  # template defaults rebuilt, operator env preserved
                            config_schema=schema_dicts,
                            config_schema_version=schema_version,
                        )
                        if slug_drift and existing.config_schema_version == schema_version:
                            logger.warning(
                                "Built-in MCP server '%s' config refreshed — persisted "
                                "workspace slug differed from the resolved slug "
                                "(slug-equality trigger; operator-set env keys "
                                "PRESERVED, template defaults rebuilt)",
                                definition.name,
                            )
                        else:
                            logger.warning(
                                "Built-in MCP server '%s' config refreshed due to schema version change (%s → %s) — operator-set env keys PRESERVED, template defaults rebuilt",
                                definition.name,
                                existing.config_schema_version,
                                schema_version,
                            )
                    else:
                        logger.debug(f"Built-in MCP server already exists: {definition.name}")
                else:
                    # User-created server with same name — skip
                    logger.warning(
                        f"Skipping built-in MCP server '{definition.name}': "
                        f"a user-created server with this name already exists"
                    )

            except Exception as e:
                logger.error(f"Failed to bootstrap built-in MCP server '{definition.name}': {e}")
                continue  # Fault-tolerant: continue with other servers

        self._deactivate_orphaned_builtin_servers(registered_names)

        # W-7 layer 3 (plane-pm-issue-tools Phase 3): the REGISTRY-vs-ROW
        # cross-check. ``mcp_full_access`` is validated against the builtin
        # REGISTRY (a definition exists) but never against a ROW — so a
        # defined-but-unavailable server passed validation while the agent
        # silently received nothing. This single check covers both failure
        # shapes (skipped server AND absent/deactivated row) and is exactly
        # where the original incident was invisible.
        self._cross_check_mcp_full_access_rows(
            registry, policy_refused
        )

        logger.info("Built-in MCP server bootstrap complete")

    def _agents_referencing_builtin_mcp(self, server_name: str) -> list[str] | None:
        """Agent IDs whose ``mcp_full_access`` names ``server_name``.

        Read-only registry query (``AgentRegistry.
        agents_referencing_builtin_mcp``); degrades to ``None`` when
        the registry cannot be reached — the skip WARNING must still
        fire, and it must state that the referencing agents could NOT
        be determined rather than asserting the false fact "no agent
        references it" (C1, reviewer-adjudicated tidier must-fix
        2026-11-02: an empty list and a failed enumeration are
        DIFFERENT facts; the caller renders them differently).
        """
        try:
            # FUNCTION-LOCAL on purpose: the module-level ``get_registry``
            # binding (daemon/manager.py:101) is resolved at IMPORT time, so
            # ``patch("daemon.registry.get_registry", ...)`` would not reach it.
            # A local import re-reads the module attribute at CALL time and
            # keeps the observability seam patchable.
            from daemon.registry import get_registry

            return get_registry().agents_referencing_builtin_mcp(server_name)
        except Exception as exc:  # noqa: BLE001 — observability must not crash boot
            logger.debug(
                "Could not enumerate agents referencing builtin '%s': %s",
                server_name,
                exc,
            )
            return None

    def _cross_check_mcp_full_access_rows(
        self,
        builtin_registry: BuiltinServerRegistry,
        policy_refused: set[str],
    ) -> None:
        """Layer 3 — declared capability vs DELIVERED capability.

        For every agent's ``mcp_full_access`` entry, if no registered
        (``is_active=True``) ``mcp_servers`` row of that name exists,
        emit a WARNING naming the agent + the server. P3-E: the
        cross-check is POINTER-ONLY — it emits agent + server + a pointer
        to the R-3 skip WARNING above and never re-interpolates the
        reason (that would create a second, divergent rendering of the
        same fact).

        Buckets:
        * **policy-refused** (P2-G deactivated the row on a workspace
          refusal) ⇒ stays at **WARNING** — it still costs the agent its
          tools;
        * **deliberately off** (``MCP_DISABLE_BUILT_IN_*`` or the plane
          kill-switch) ⇒ a DEBUG line, not a WARNING — an intentional
          integration-off environment must not warn on every boot;
        * anything else (definition unavailable, row absent, unknown
          builtin name) ⇒ WARNING.
        """
        try:
            # FUNCTION-LOCAL on purpose — see the note in
            # ``_agents_referencing_builtin_mcp`` above: the module-level
            # binding is import-time resolved and would bypass the
            # ``daemon.registry.get_registry`` patch seam.
            from daemon.registry import get_registry

            agent_registry = get_registry()
            declarations: dict[str, list[str]] = (
                agent_registry.agents_by_mcp_full_access()
            )
        except Exception as exc:  # noqa: BLE001 — observability must not crash boot
            # C2 (reviewer-adjudicated tidier must-fix 2026-11-02): a
            # failed cross-check enumeration is a LOST capability-gap
            # signal — the layer exists to catch declared-but-undelivered
            # tools, and a registry outage silencing it at DEBUG made
            # the loss invisible. WARNING, matching the severity of the
            # gap it failed to check.
            logger.warning(
                "mcp_full_access cross-check skipped (registry unavailable): %s",
                exc,
            )
            return

        for server_name in sorted(declarations):
            agents = sorted(declarations[server_name])
            try:
                row = self._mcp_server_repository.get_mcp_server_by_name(
                    server_name
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug(
                    "mcp_full_access cross-check could not read the "
                    "'%s' row: %s",
                    server_name,
                    exc,
                )
                continue
            delivered = row is not None and row.is_active
            if delivered:
                continue
            definition = builtin_registry.get_by_name(server_name)
            if server_name in policy_refused:
                # P3-E: policy-refused, NOT never-registered — still a
                # WARNING (the agent still loses its tools). F8 wording
                # truthfulness: the row's TRUE state at this point is
                # INACTIVE in BOTH policy paths (deactivated this boot OR a
                # pre-existing inactive row skipped) — the message states
                # the row state, never the action.
                logger.warning(
                    "Agent capability gap: %s declare(s) mcp_full_access "
                    "['%s'] but the builtin was POLICY-REFUSED this boot "
                    "(the row is INACTIVE; see the workspace-refused "
                    "WARNING above)",
                    ", ".join(agents),
                    server_name,
                )
            elif definition is not None and (
                is_builtin_disabled(server_name)
                or definition.unavailability_cause() == CAUSE_DELIBERATELY_DISABLED
            ):
                logger.debug(
                    "Agent(s) %s declare(s) mcp_full_access ['%s'] but the "
                    "builtin is deliberately disabled — intentional, not a "
                    "warning",
                    ", ".join(agents),
                    server_name,
                )
            else:
                # F8 wording truthfulness: "no row exists" renders ONLY when
                # none exists — an INACTIVE row is a different true state.
                if row is None:
                    logger.warning(
                        "Agent capability gap: %s declare(s) mcp_full_access "
                        "['%s'] but no registered MCP server row exists for it "
                        "(see the builtin skip WARNING above)",
                        ", ".join(agents),
                        server_name,
                    )
                else:
                    logger.warning(
                        "Agent capability gap: %s declare(s) mcp_full_access "
                        "['%s'] but the registered row exists yet is INACTIVE "
                        "(not delivered to agents; see the builtin skip "
                        "WARNING above)",
                        ", ".join(agents),
                        server_name,
                    )

    def _deactivate_orphaned_builtin_servers(self, registered_names: set[str]) -> None:
        """Deactivate built-in MCP server DB rows no longer in the registry.

        When a builtin server definition is removed from the codebase
        (e.g. ``openspace`` was deleted alongside its integration), the
        bootstrap loop above never visits it, leaving a stale ``is_active=True``
        row that the warmup pool and schema discovery then try to spawn.
        This sweep deactivates those orphans so the rest of the system
        treats them like any other inactive server.

        Idempotent: only touches rows that are both ``is_builtin=True`` and
        still active. User-created servers (``is_builtin=False``) are never
        touched, so an operator re-adding a builtin name as a custom server
        is safe.

        Args:
            registered_names: Names of builtins currently registered in the
                ``BuiltinServerRegistry``.
        """
        try:
            all_builtin_rows = self._mcp_server_repository.list_mcp_servers(
                is_active=True, is_builtin=True, limit=500
            )
        except Exception as e:
            logger.warning(
                f"Failed to scan for orphaned built-in MCP servers: {e}"
            )
            return

        orphaned = [
            row for row in all_builtin_rows
            if row.name not in registered_names
        ]
        for row in orphaned:
            self._mcp_server_repository.update_mcp_server(row.id, is_active=False)
            logger.info(
                f"Deactivated orphaned built-in MCP server "
                f"'{row.name}' (definition removed from registry)"
            )

    def _bootstrap_infra_types(self) -> None:
        """Seed default infra asset type definitions on daemon startup.

        Delegates to
        :meth:`SQLModelInfraRepository.bootstrap_default_types` which
        idempotently upserts the 9 built-in types from
        :data:`~daemon.repositories.infra.types.INFRA_TYPE_DEFINITIONS`
        (Phase 1.5 of the infra info storage design). On a fresh
        database all 9 are inserted; on subsequent startups the
        upsert path bumps ``updated_at`` so schema drift between
        daemon versions propagates.

        Fault-tolerant: a failure here is logged but does not block
        daemon startup — the rest of the system can still run, and
        the missing types can be re-seeded by calling
        ``bootstrap_default_types`` again from a maintenance path
        (e.g. a CLI tool) once the underlying issue is fixed.
        """
        try:
            result = self._infra_repository.bootstrap_default_types()
        except Exception as e:
            logger.error(
                f"Failed to bootstrap default infra asset types: {e}. "
                f"The daemon will continue without them — investigate "
                f"and re-run the bootstrap once the root cause is fixed."
            )
            return

        if result.new_count > 0:
            logger.info(
                f"Seeded {result.new_count} new infra asset types "
                f"({result.updated_count} updated) on startup"
            )
        else:
            logger.debug(
                f"Infra asset types already registered: "
                f"{len(result.registered)} total, {result.updated_count} updated"
            )

    def _bootstrap_plugin_registry(self) -> None:
        """Scan the plugins root and populate the plugin registry (slice ⑤).

        Boot-scan wiring for the slice-③ ``plugin_registry`` module (REC
        §1.2 component 3; the "standalone+CI, consumer lands at ⑤"
        decision — this method is that consumer). Delegates to
        :func:`daemon.plugin_subsystem.plugin_registry.load_registry`,
        which never raises for absent/invalid plugin trees (an absent
        root scans empty; per-plugin validation failures land in the
        registry's refusal surface).

        Fault-tolerant (mirrors :meth:`_bootstrap_infra_types`): a
        failure here is logged but does not block daemon startup —
        the tool lane (``create_instance_tools``) binds plugin Port
        tools independently of this registry, and both surfaces
        degrade to "not bound" when the plugin tree is absent or
        invalid.
        """
        # None until a scan succeeds — consumers treat None as "no
        # plugins" (same read as an empty registry).
        self._plugin_registry = None
        try:
            from .plugin_subsystem.plugin_registry import (
                DEFAULT_PLUGINS_ROOT,
                load_registry,
            )

            registry = load_registry(DEFAULT_PLUGINS_ROOT)
        except Exception as e:  # noqa: BLE001 — boot must not crash on plugin-tree problems
            logger.warning(
                f"Plugin registry boot-scan failed; continuing without "
                f"plugins: {e}"
            )
            return

        self._plugin_registry = registry
        declared = registry.names()
        refused = registry.refused_names()
        logger.info(
            f"Plugin registry boot-scan: {len(declared)} plugin(s) "
            f"({', '.join(declared) if declared else 'none'}), "
            f"{len(registry.skill_ids())} plugin-skill(s)"
        )
        for name in refused:
            for refusal in registry.refusals(name):
                logger.warning(
                    f"Plugin {name!r} refused at boot-scan: {refusal}"
                )

    def _init_warmup_pool(self) -> None:
        """Initialize and warm up the MCP connection pool.

        Registers all built-in STDIO servers with the pool and starts background
        warmup. Does NOT block startup — warmup runs as a background task.

        Skips servers that are inactive in the database (either disabled via
        env var or manually deactivated).
        """
        if not self.config.mcp_pool.enabled:
            logger.info("MCP warm-up pool disabled by config")
            return

        # Build pool with config-injected tool_call_timeout, then register it as
        # the module-level singleton so other call sites (e.g. _warmup_and_report,
        # _drain_warmup_pool) observe the same instance.
        pool = McpWarmupPool(
            tool_call_timeout=self.config.mcp_pool.tool_call_timeout,
            idle_reap_seconds=self.config.mcp_pool.idle_reap_seconds,
        )
        _warmup_pool_module._mcp_warmup_pool = pool

        registry = get_mcp_registry()

        for definition in registry.get_all():
            name = definition.name

            # Skip servers disabled via env var (e.g.
            # ``MCP_DISABLE_BUILT_IN_WEBFETCH=true``). When disabled,
            # ``_bootstrap_builtin_servers`` does NOT create a DB record,
            # so the existing "is_active=False" check below would not
            # catch it — we have to consult ``is_builtin_disabled`` first.
            if is_builtin_disabled(name):
                logger.info(
                    f"MCP server '{name}' disabled (env var), "
                    f"skipping warmup pool registration"
                )
                continue

            # Module availability pre-check (DEBUG here, INFO at bootstrap).
            # Bootstrap is the canonical "user can act on this" event with
            # actionable install hint; warmup is downstream of bootstrap so the
            # INFO already fired there — DEBUG here avoids a duplicate notice
            # in the operator's log.
            if not definition.is_available():
                logger.debug(
                    f"MCP server '{name}' unavailable (module not installed), "
                    f"skipping warmup pool registration"
                )
                continue

            # Fix for MCP warmup-pool config starvation (2026-10-02, defect
            # pinned here): the pre-fix code passed ``build_config({})``
            # to ``McpStdioConfig`` directly, ignoring any env the row
            # had accumulated via ``mcp_set_env`` / ``kms_attach`` after
            # bootstrap. The pool's first ``_create_pooled_connection``
            # therefore spawned a stdio subprocess with NO BYOK / KMS
            # marker env, even when the DB row held all 4 BYOK values
            # (live symptom: ``od_generate_design`` returned
            # "BYOK not configured" with the row holding the right env).
            #
            # The fix routes the merged config through
            # ``build_pooled_stdio_config`` which overlays the row's
            # ``config.env`` on the definition defaults. The **PRECEDENCE
            # (PINNED)**: row env wins on every key — see the helper
            # docstring for the full rationale. The row is the live
            # state; the definition is only the default-fallback when the
            # row has no env entries of its own (e.g. plane on a fresh
            # install).
            existing = self._mcp_server_repository.get_mcp_server_by_name(name)
            if existing is not None and not existing.is_active:
                logger.debug(f"Skipping warmup for inactive MCP server: {name}")
                continue

            row_config = (existing.config if existing is not None else None) or None
            try:
                stdio_config = build_pooled_stdio_config(definition, row_config)
            except Exception as build_err:
                # Defensive: a malformed row config (e.g. env value is
                # not a string after a botched migration) must not crash
                # the entire pool init. Fall back to the pre-fix
                # definition-only config so the server still starts;
                # the row's bad env is then a separate operator-visible
                # issue, not a daemon-boot blocker. Logged at WARNING
                # so it shows up in the journal.
                logger.warning(
                    "MCP server '%s' row config invalid for warmup pool: %s. "
                    "Falling back to definition defaults.",
                    name,
                    build_err,
                )
                config_dict = definition.build_config({})
                if config_dict.get("transport") != "stdio":
                    continue
                stdio_config = McpStdioConfig(**config_dict)

            pool_size = self.config.mcp_pool.servers.get(
                name, self.config.mcp_pool.default_pool_size
            )
            # Per-server timeout override. Built-in servers that run
            # long-running tools (e.g. an agent-execution tool that may
            # run for several minutes) opt in by overriding
            # ``tool_call_timeout`` on their definition; servers without
            # an override return ``None`` and fall back to the pool-wide
            # default. ``getattr`` (not direct attribute access) keeps
            # this resilient if a third-party definition subclasses the
            # ABC without re-declaring the property.
            server_timeout = getattr(definition, "tool_call_timeout", None)
            # C2 (soak-gate-mcp-warmup): the DNS pre-check resolver. The
            # definition maps the EFFECTIVE merged env to the URL whose
            # host the pre-check resolves (``None`` for a server with no
            # URL-bearing base — the pre-check is skipped for it). The
            # resolver is stored, not the resolved URL, so an env change
            # (``mcp_set_env`` / ``kms_attach``) is picked up by the next
            # attempt.
            precheck_resolver = getattr(definition, "get_precheck_url", None)
            pool.register_server(
                name,
                stdio_config,
                pool_size=pool_size,
                tool_call_timeout=server_timeout,
                precheck_resolver=precheck_resolver,
            )

        # Wire pool into MCP service for use during tool execution
        self._mcp_service.set_warmup_pool(pool)

        # Schedule warmup in background — do not block startup
        # Note: This uses asyncio.get_running_loop() which must be called from an async context.
        # If called during __init__ (sync), we defer to initialize() instead.
        try:
            loop = asyncio.get_running_loop()
            # Store task for tracking
            self._warmup_task = loop.create_task(self._warmup_and_report())
            logger.info(
                f"MCP warm-up pool initialized: {len(pool._configs)} server(s) registered, "
                f"warmup running in background"
            )
        except RuntimeError:
            # No running loop (during __init__), defer warmup to initialize()
            logger.debug("Deferring MCP warm-up pool to initialize()")

    async def _warmup_and_report(self) -> None:
        """Background task to warm up pool and start health checks.

        After the pool itself is warm, eagerly prime the MCP service's
        in-memory schema cache for every active server. This moves the
        per-server cold-discovery cost (npx/uvx subprocess + list_tools
        RPC) out of the first user-initiated ``spawn_instance`` path so
        the very first instance after startup is fast, not just the
        second and later ones.
        """
        pool = get_mcp_warmup_pool()
        try:
            await pool.warmup()
            status = pool.get_status()
            logger.info(f"MCP warm-up pool ready: {status}")
            pool.start_health_check(self.config.mcp_pool.health_check_interval)
        except Exception as e:
            logger.warning(f"MCP warm-up pool warmup failed: {e}")
            return

        # Eagerly prime the schema cache so the first instance spawn is
        # an in-memory hit. Best-effort; failures are logged and don't
        # block startup.
        try:
            await self._mcp_service.eager_warm_schemas()
        except Exception as e:
            logger.warning(f"MCP schema eager warm failed: {e}")

    async def _drain_warmup_pool(self) -> None:
        """Drain the MCP warm-up pool during shutdown."""
        pool = get_mcp_warmup_pool()
        try:
            await asyncio.wait_for(pool.drain(), timeout=15.0)
        except asyncio.TimeoutError:
            logger.warning("MCP pool drain timed out, forcing cleanup")
        except Exception as e:
            logger.warning(f"Error draining MCP pool: {e}")

    @property
    def checkpointer(self):
        """Get the checkpointer adapter instance.

        The checkpointer is created lazily on first access and but it must be initialized explicitly via initialize().

        Returns:
            ``CheckpointerAdapter`` wrapping either an ``AsyncSqliteSaver``
            (SQLite backend) or an ``AsyncPostgresSaver`` (PostgreSQL backend).
            Use ``.raw_saver`` to access the underlying LangGraph saver for
            ``aget`` / ``aput`` / ``alist`` operations.
        """
        return self._checkpointer

    @property
    def engine(self):
        """Public read-only access to the database engine.

        Returns:
            The shared SQLAlchemy Engine instance used by all repositories.
        """
        return self._engine

    @property
    def db_connection_repository(self):
        """Public read-only access to the DB-connection registry repository.

        Used by the database tool layer (``create_db_tools``) and HTTP routes
        to manage ``DbConnectionConfig`` rows. Constructed in ``__init__`` with
        the shared engine; no credential decryption happens here — that's
        the responsibility of the tool layer (matches the
        ``routers/sources.py`` encryption pattern).
        """
        return self._db_connection_repository

    @property
    def message_metadata_repo(self):
        """Public read-only access to the ``MessageMetadataRepository``.

        Phase 1 C2 of the langgraph-checkpoint-perf plan. The repo is
        SYNC (decisions.md D14) — the 4 ``MessageTapSlot`` tap sites
        bridge via ``asyncio.to_thread`` (see
        ``daemon/services/message_tap.py``). The read primitive
        ``get_for_thread`` is exposed for the PR3 C1 read-flip; PR2
        ships the primitive without callers (Hard Constraint #1 — no
        read-path changes in PR2).
        """
        return self._message_metadata_repo

    @property
    def mission_record_service(self) -> MissionRecordService:
        """Public read-only access to the :class:`MissionRecordService`.

        Completion-subsystem Proposal B PR1 — the SINGLE WRITER for the
        mission-record tables. Callers (the commissioning lanes) go
        through the fail-open wrappers in
        :mod:`daemon.services.mission_record_service`; direct reads of
        the underlying tables for DECISIONS are PR2/PR3 territory (the
        ``enforce`` flip) and do not exist in PR1.
        """
        return self._mission_record_service

    @property
    def db_pool_manager(self):
        """Public read-only access to the shared :class:`ConnectionPoolManager`.

        This is the singleton pool owner for all DB-connection tool calls.
        Kept at the manager level (C3 fix) so N instances share M pools
        rather than multiplying them. Disposed in ``shutdown()`` —
        see the ``dispose_db_pools`` step.
        """
        return self._db_pool_manager

    @property
    def infra_repository(self):
        """Public read-only access to the shared :class:`SQLModelInfraRepository`.

        Used by the infrastructure tool layer
        (:func:`daemon.tools.infra.create_infra_tools`) to manage
        ``InfraAsset`` / ``InfraAssetType`` / ``InfraAssetHistory`` rows.
        Constructed once in ``__init__`` with the shared engine so all
        instances share one repository bound to the same engine —
        preventing per-instance engine allocation and lock contention
        (C3). The default type registry is seeded by
        :meth:`_bootstrap_infra_types` (with try/except fault
        tolerance) later in ``__init__``.

        There is exactly one source of truth for this repository
        (C1 fix) — the ``_infra_repository`` attribute set in
        ``__init__``.
        """
        return self._infra_repository

    @property
    def shared_meta_kv_repo(self) -> "SharedMetaKVRepository":
        """Public read-only access to the shared :class:`SharedMetaKVRepository`.

        Used by the Shared Meta KV layer to read/write
        rows in the ``shared_context_metadata`` table (table name kept
        for backwards compatibility). Constructed once in
        ``__init__`` with the shared engine so all callers share one
        repository bound to the same engine — preventing per-call
        engine allocation and lock contention (C3, matching the
        ``infra_repository`` wiring immediately above).
        """
        return self._shared_meta_kv_repo

    @property
    def tmp_image_store(self) -> "TmpImageStore | None":
        """Public read-only access to the shared :class:`TmpImageStore`.

        Designer-agent substrate (Phase 1 WP7/8/9) — the agent-facing
        ``image_save`` / ``image_list`` / ``image_get`` tools reach the
        store through this seam (mirrors the
        ``app.state.tmp_image_store`` the routers also use). The
        lifespan constructs the store once at boot and injects it via
        ``InstanceManager.__init__(tmp_image_store=...)``; tests that
        construct an ``InstanceManager`` directly may pass ``None``
        and the tools fail closed (``"Error: tmp-image store not
        initialized"``) the same way the HTTP router returns 503.

        Lazily resolved: ``_tmp_image_store`` is set at
        ``InstanceManager.__init__`` time; this property is the
        canonical accessor used by the ``image_save`` /
        ``image_list`` / ``image_get`` tools. Tests that
        construct ``InstanceManager`` directly may pass
        ``None`` and the tools fail closed (``"Error: tmp-image store
        not initialized"``) the same way the HTTP router returns 503.
        """
        store = self._tmp_image_store
        if store is not None:
            return store
        # Defensive fallback removed (P2 wave-1 cleanup rider):
        # no code path assigns ``self._app_state`` on ``InstanceManager``
        # — the prior ``getattr(self, "_app_state", None)`` lookup was
        # provably dead (always returned ``None``). Production wiring is
        # via the ``InstanceManager.__init__(tmp_image_store=...)``
        # kwarg (canonical, never re-derives). If a future wiring
        # requirement surfaces (e.g. app-bound store injection in
        # tests), re-introduce the fallback with a real assignment
        # site — the dead branch masked a missing wiring step.
        return None

    @property
    def live_views_service(self) -> "LiveViewsService | None":
        """Public read-only access to the shared :class:`LiveViewsService`.

        live-view subsystem Phase 1 (2026-10-07) — the agent-facing
        ``view_link`` tool reaches the registry through this seam
        (mirrors the ``app.state.live_views_service`` the routers
        also use). The lifespan constructs the service once at boot
        and injects it via
        ``InstanceManager.__init__(live_views_service=...)``. Tests
        that construct ``InstanceManager`` directly may pass
        ``None`` and the tool returns ``"Error: live-views service
        not initialized"`` — never a crash, never a stack trace.
        """
        return self._live_views_service

    def set_live_views_service(
        self, service: "LiveViewsService | None"
    ) -> None:
        """Inject the shared :class:`LiveViewsService` post-construction.

        REWORK 2026-10-07 (m4): the lifespan previously wrote
        the private ``_live_views_service`` field directly. The
        public setter is the same one-line wire with a name that
        survives grep and code review (the prior private-attr
        write looked like a typo in the call site). Idempotent;
        the lifespan calls it exactly once at boot, but a
        second call replaces the service reference (testing
        seam only — production boot calls it once).
        """
        self._live_views_service = service

    # ─────────────────────────────────────────────────────────────
    # P2 of live-view-passcode: the ViewPasscodeService is the
    # other half of the live-views subsystem that tools
    # reach through the manager facade (the same canonical
    # seam pattern as ``live_views_service`` above). The
    # router pulls it off ``app.state``; the ``view_link``
    # tool reads it off the manager so the agent-callable
    # surface and the request-handling surface share one
    # service instance.
    # ─────────────────────────────────────────────────────────────

    @property
    def view_passcode_service(self) -> "ViewPasscodeService | None":
        """Public read-only access to the shared :class:`ViewPasscodeService`.

        The ``view_link`` tool reaches the passcode substrate
        through this seam (mirrors the
        ``app.state.view_passcode_service`` the routers also
        use). The lifespan constructs the service once at boot
        and injects it via :meth:`set_view_passcode_service`.
        Tests that construct :class:`InstanceManager` directly
        may pass ``None`` and the tool returns ``"Error:
        view-passcode service not initialized"`` — never a
        crash, never a stack trace.
        """
        return self._view_passcode_service

    def set_view_passcode_service(
        self, service: "ViewPasscodeService | None"
    ) -> None:
        """Inject the shared :class:`ViewPasscodeService` post-construction.

        Mirror of :meth:`set_live_views_service` for the
        passcode substrate. Idempotent; the lifespan calls it
        exactly once at boot, but a second call replaces the
        service reference (testing seam only).
        """
        self._view_passcode_service = service

    @property
    def credential_manager(self):
        """Public read-only access to the shared :class:`CredentialManager`.

        Injected from ``app.state.credential_manager`` in production so all
        long-lived components share one Fernet key handle; falls back to a
        freshly constructed one for tests that build ``InstanceManager``
        directly without going through the FastAPI lifespan.
        """
        return self._credential_manager

    @property
    def ensemble_config(self) -> "EnsembleConfig | None":
        """Public read-only access to the ``EnsembleConfig`` selecting the DB backend.

        Returns:
            The :class:`EnsembleConfig` instance passed to ``__init__``, or
            ``None`` if the manager was constructed without one (legacy
            SQLite-only call sites). Used by services that need to
            introspect the current backend (e.g. :class:`MigrationWorker`
            checking ``is_sqlite`` before kicking off a hot-swap) and by
            HTTP endpoints that report the active backend in ``/health``.
        """
        return self._ensemble_config

    @property
    def data_dir(self) -> "Path":
        """Directory containing the SQLite database files and ``ensemble.json``.

        The migration worker uses this when rewriting ``ensemble.json`` so
        the file lands next to the database files (where the lifespan
        code in ``api.py`` originally loaded it from). Computed from
        ``self.db_path.parent`` because the SQLite path config is the
        only data-directory anchor the manager has after construction.
        """
        return self.db_path.parent

    @property
    def write_guard(self) -> WritePauseGuard:
        """Public read-only access to the write-pause guard.

        Services / tools that open a ``Session`` directly (the 6 sites
        being migrated in Phase 3) wrap it in
        ``WriteGuardSession(Session(engine), manager.write_guard)`` so
        the migration entry point can drain in-flight writes before
        swapping the underlying engine.

        Returns:
            The shared :class:`WritePauseGuard` instance owned by this
            manager.
        """
        return self._write_guard

    @property
    def execution_gate(self) -> "ExecutionGateService":
        """Public read-only access to the Execution Gate.

        The Execution Gate is the single owner of ``graph.astream``
        per ``thread_id`` (== ``instance_id``). Both dispatchers
        (MessageJobHandler on the JobQueue side, ProcessMessageProcessor
        on the WorkerPool side) call ``gate.run(...)`` to acquire the
        per-instance lock before driving the langgraph thread. The
        lock blocks concurrent callers on the same event loop; there
        is no contention return path.

        Always available after ``__init__`` completes.

        Returns:
            The :class:`ExecutionGateService` instance owned by this
            manager.
        """
        return self._execution_gate

    @property
    def command_dispatcher(self) -> "CommandDispatcher":
        """Public read-only access to the slash-command dispatcher.

        The dispatcher (Phase 1 / WS-1 + WS-5 ack/GET parts) owns the
        parse layer, command registry, O10 state registry (active slot
        per instance + daemon-wide terminal ring LRU + TTL), and the
        dispatch-time guards (rate-limit + pending-injections). The
        /compact executor (WS-2) registers itself into the
        dispatcher's registry and is the O-B7 durability seam.

        Routers reach it via ``app.state.manager.command_dispatcher``
        from the POST /messages intercept seam and the GET
        /commands/active endpoint (WS-5 / O12).

        Returns:
            The :class:`CommandDispatcher` instance owned by this
            manager.
        """
        return self._command_dispatcher

    @property
    def is_write_paused(self) -> bool:
        """Return ``True`` if ``pause_writes()`` is currently in effect.

        The migration entry point (and tests) can poll this to
        coordinate other shutdown / recovery actions.
        """
        return self._write_guard.is_write_paused

    def pause_writes(self) -> None:
        """Block new writes and wait for in-flight writes to drain.

        Phase 3 of the SQLite→PostgreSQL migration calls this before
        swapping the underlying engine so no in-flight write lands on
        a half-migrated database. ``resume_writes()`` must be called
        once the new engine is in place.

        Blocks the calling thread until the in-flight write counter
        reaches zero. Safe to call from any thread; uses
        ``threading`` primitives only (no ``asyncio`` locks) because
        the codebase runs sync ``Session`` work inside
        ``asyncio.to_thread`` workers.
        """
        self._write_guard.pause_writes()

    def resume_writes(self) -> None:
        """Re-allow new writes after a migration.

        Counterpart to :meth:`pause_writes`. Wakes any thread that
        was blocked trying to open a new session and returns the
        guard to its default "writes allowed" state.
        """
        self._write_guard.resume_writes()

    async def _ensure_empress_lovely_care_adapter_started(
        self, source_id: str | None, row: Any
    ) -> None:
        """Ensure the Empress_Lovely_Care row's adapter is STARTED (the ON path).

        ``start_all()`` runs ONCE at boot, so a post-boot arm must start
        the adapter itself. The registry already holding the adapter ⇒
        ``start_adapter`` (idempotent on ``_running``); nothing
        registered ⇒ the rebuild+register seam — and NEVER a blind
        ``register()`` of an adapter that is already registered (the
        registry raises ``ValueError`` on a duplicate ``source_id``).
        """
        if not source_id:
            return
        registry = getattr(self, "source_registry", None)
        if registry is None:
            logger.warning(
                "[empress-lovely-care-schedule] the source registry is absent — the "
                "adapter is left to the boot filter"
            )
            return
        try:
            adapter = registry.get(source_id)
        except Exception:  # noqa: BLE001 — a broken registry degrades
            adapter = None
        if adapter is not None:
            try:
                await registry.start_adapter(source_id)
            except Exception as exc:  # noqa: BLE001 — reported, never fatal
                logger.warning(
                    "[empress-lovely-care-schedule] start_adapter FAILED for %s (%s)",
                    source_id,
                    type(exc).__name__,
                )
            return
        try:
            module = self.scheduling_service
            await module._rebuild_register_start(source_id, row)
        except Exception as exc:  # noqa: BLE001 — reported, never fatal
            logger.warning(
                "[empress-lovely-care-schedule] rebuild+start FAILED for %s (%s) — "
                "the row persists and starts on the next boot",
                source_id,
                type(exc).__name__,
            )

    async def _ensure_empress_lovely_care_adapter_stopped(self, source_id: str | None) -> None:
        """Ensure the Empress_Lovely_Care row's adapter is STOPPED (the OFF path).

        The stop seam evicts the registry entry FIRST and then drains
        the captured adapter — a no-op when the adapter was never
        registered.
        """
        if not source_id:
            return
        try:
            module = self.scheduling_service
            await module._evict_and_stop_adapter(source_id)
        except Exception as exc:  # noqa: BLE001 — reported, never fatal
            logger.warning(
                "[empress-lovely-care-schedule] stop FAILED for %s (%s)",
                source_id,
                type(exc).__name__,
            )

    async def _reconcile_empress_lovely_care_schedule(self) -> None:
        """CONCILE the Empress_Lovely_Care system schedule row with the FLAG.

        The row's enablement is owned by the operator's flag
        (``Empress_Lovely_Care``), NOT by the static ``enabled_default``: while
        the flag is OFF (or unreadable) the row is DISABLED — the boot
        filter never starts it. While the flag is ON the row is ENABLED
        AND its adapter is STARTED (``start_all()`` runs only at boot,
        so a post-boot arm must start the adapter itself).

        NEVER raises: a boot pass must not wedge the daemon (the caller
        wraps this call in its own fail-soft try/except as well).
        """
        acted: tuple[bool, str] | None = None
        failed = False
        try:
            from daemon.services import empress_lovely_care
            from daemon.services.system_schedules import registry as _sysreg
            from daemon.services.system_schedules import seeder as _sysseeder

            definition = _sysreg.EMPRESS_LOVELY_CARE_SWEEP
            state = await empress_lovely_care.is_empress_lovely_care_enabled()
            want = bool(state.enabled)
            acted = (want, state.source)

            repo = getattr(self, "_source_repository", None)
            if repo is None:
                logger.warning(
                    "[empress-lovely-care-schedule] reconcile skipped: no source "
                    "repository (the row is left untouched)"
                )
                return

            row = await asyncio.to_thread(
                _sysseeder.find_system_row, repo, definition.key
            )
            if row is _sysseeder.SCAN_UNREADABLE or row is None:
                logger.warning(
                    "[empress-lovely-care-schedule] reconcile skipped: no readable "
                    "row for %s (the row is left untouched)",
                    definition.key,
                )
                return

            source_id = getattr(row, "source_id", None)
            current = bool(getattr(row, "enabled", None))
            action = "unchanged"
            if current != want:
                updater = getattr(repo, "update_source_config", None)
                if not callable(updater):
                    logger.warning(
                        "[empress-lovely-care-schedule] reconcile skipped: the source "
                        "repository has no update path (the row keeps "
                        "enabled=%s)",
                        current,
                    )
                    return
                try:
                    # ONLY the changed field is written (the repository
                    # leaves every ``None`` field untouched).
                    await asyncio.to_thread(
                        updater,
                        source_id=source_id,
                        enabled=want,
                    )
                except Exception as exc:  # noqa: BLE001 — reported, not fatal
                    logger.warning(
                        "[empress-lovely-care-schedule] reconcile WRITE FAILED for "
                        "%s (%s) — the row keeps enabled=%s",
                        source_id,
                        type(exc).__name__,
                        current,
                    )
                    return
                action = "enabled" if want else "disabled"

            logger.info(
                "[empress-lovely-care-schedule] reconcile source=%s enabled=%s "
                "source_id=%s action=%s",
                state.source,
                want,
                source_id,
                action,
            )

            if want:
                await self._ensure_empress_lovely_care_adapter_started(source_id, row)
            else:
                await self._ensure_empress_lovely_care_adapter_stopped(source_id)
        except Exception as exc:  # noqa: BLE001 — never raises out of here
            failed = True
            logger.warning(
                "[empress-lovely-care-schedule] reconcile FAILED (%s) — the boot "
                "continues",
                type(exc).__name__,
            )

        finally:
            if acted is not None and not failed:
                try:
                    from daemon.services import empress_lovely_care as _el

                    observed_state = _el.cached_flag_state()
                    observed = (
                        bool(observed_state.enabled),
                        observed_state.source,
                    )
                    if observed != acted:
                        hook = getattr(
                            self, "_schedule_empress_lovely_care_reconcile_followup", None
                        )
                        if callable(hook):
                            hook()
                        else:
                            InstanceManager._schedule_empress_lovely_care_reconcile_followup(
                                self
                            )
                except Exception:  # noqa: BLE001 — never raises out of here
                    pass

    def _schedule_empress_lovely_care_reconcile_followup(self) -> None:
        """Schedule ONE follow-up reconcile, single-flight aware.

        Used by the bounded re-check at the end of a reconcile: when the
        flag changed between the act and the finish, exactly one follow-up
        is scheduled (which applies the same rule). Prunes done tasks and
        skips if a reconcile is already pending — never raises.
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.warning(
                "[empress-lovely-care-schedule] follow-up skipped: no running loop"
            )
            return
        try:
            tasks = getattr(self, "_empress_lovely_care_reconcile_tasks", None)
            if tasks is None:
                tasks = set()
                self._empress_lovely_care_reconcile_tasks = tasks
            for finished in [task for task in list(tasks) if task.done()]:
                tasks.discard(finished)
            current = asyncio.current_task()
            if current is not None:
                tasks.discard(current)
            if any(not task.done() for task in tasks):
                logger.info(
                    "[empress-lovely-care-schedule] reconcile already in flight — "
                    "state change coalesced (source=%s)",
                    "followup",
                )
                return
            task = loop.create_task(self._reconcile_empress_lovely_care_schedule())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        except Exception as exc:  # noqa: BLE001 — never raises out of here
            logger.warning(
                "[empress-lovely-care-schedule] follow-up scheduling FAILED (%s) — "
                "skipped",
                type(exc).__name__,
            )

    def _on_empress_lovely_care_state_change(self, state: Any) -> None:
        """The flag's write-path callback — reconcile the row.

        The flag flips WITHOUT a daemon restart (the settings write path
        invalidates the L5 cache), so the row's enablement must follow
        the flip. The subscriber is notified INSIDE the flag's resolve
        (the reader's thread), so the reconcile is SCHEDULED on the
        running loop — never awaited inline (a subscriber must not block
        the reader).

        SINGLE-FLIGHT. The reconcile's FIRST act is another flag
        consult, and an unreadable consult notifies the subscribers
        again — an UN-COALESCED notify would make the reconcile feed
        itself: reconcile -> consult -> unreadable -> notify -> reconcile
        -> ... (a DB connection attempt and a
        ``[empress-lovely-care-schedule] reconcile ...`` log row per iteration,
        for as long as the flag stays unreadable). So a state change
        that arrives while a reconcile is IN FLIGHT is COALESCED: one
        info line, no new task.

        Outside a running loop there is nothing to schedule onto: the
        reconcile is SKIPPED (and said so) — it never raises.
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.warning(
                "[empress-lovely-care-schedule] state callback outside a running "
                "loop — reconcile skipped"
            )
            return
        try:
            tasks = getattr(self, "_empress_lovely_care_reconcile_tasks", None)
            if tasks is None:
                # Defensive: a manager whose ``__init__`` never ran (a
                # partial fake) still gets a working set.
                tasks = set()
                self._empress_lovely_care_reconcile_tasks = tasks
            # Prune the FINISHED tasks FIRST: a task that is done but
            # not yet discarded (its done-callback runs on a later loop
            # tick) must NOT coalesce a NEW state.
            for finished in [task for task in list(tasks) if task.done()]:
                tasks.discard(finished)
            if any(not task.done() for task in tasks):
                logger.info(
                    "[empress-lovely-care-schedule] reconcile already in flight — "
                    "state change coalesced (source=%s)",
                    getattr(state, "source", "unknown"),
                )
                return
            task = loop.create_task(self._reconcile_empress_lovely_care_schedule())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        except Exception as exc:  # noqa: BLE001 — never raises out of here
            logger.warning(
                "[empress-lovely-care-schedule] state callback FAILED (%s) — the "
                "reconcile is skipped",
                type(exc).__name__,
            )

    async def initialize(self) -> None:
        """Initialize the checkpointer adapter.

        Must be called after SessionManager construction, typically in the FastAPI
        lifespan startup. This ensures the checkpointer is created within
        an async context.

        The backend is selected from ``self._ensemble_config``:

        - ``is_postgres`` → builds a ``PostgresCheckpointerAdapter`` via
          ``create_postgres_checkpointer`` (no file path; the PostgreSQL
          checkpointer connects to the configured DSN).
        - ``is_sqlite`` (default) → builds a ``SqliteCheckpointerAdapter`` wrapping
          an ``AsyncSqliteSaver`` at the path recorded in
          ``ensemble_config.sqlite.checkpoints_db``.

        Note: The checkpointer uses a separate database connection from the
        main application database to avoid SQLite lock contention. For
        PostgreSQL, the ``instances.db`` and ``checkpoints.db`` live in the
        same PostgreSQL server but are managed by independent connections.
        """
        self._loop = asyncio.get_running_loop()
        # ``get_checkpointer`` dispatches on ensemble_config.is_postgres and
        # returns the appropriate ``CheckpointerAdapter``. ``self._ensemble_config``
        # is guaranteed to be set by the lifespan (api.py) before ``initialize()``
        # is called, but fall back to a default SQLite config for safety so
        # tests calling ``manager.initialize()`` directly still work.
        if self._ensemble_config is not None:
            # Checkpoint-pool sizing knobs (plan Track-1 item 5 —
            # severed-knob repair D5): thread the ladder-resolved values
            # EXPLICITLY. The ensemble.json EnsembleConfig passed below
            # carries NO .limits, so the checkpointer factory cannot read
            # the knobs off it (the former getattr() read inside
            # create_postgres_checkpointer was severed: every tier
            # silently degraded to the default). ``self.config`` is the
            # YAML Config whose limits were boot-applied
            # (apply_db_settings_overrides ran before InstanceManager
            # construction) — same read shape as the manager engine pool
            # threading in the ctor (create_postgres_engine) and
            # pool_orchestrator.py's worker-pool resolution.
            self._checkpointer = await get_checkpointer(
                self._ensemble_config,
                checkpoint_pool_max_size=self.config.limits.checkpoint_pool_max_size,
                checkpoint_pool_timeout_s=self.config.limits.checkpoint_pool_timeout_s,
            )
        else:
            from daemon.ensemble_config import EnsembleConfig
            # R-b: the SAME checkpoint-pool knobs are threaded here. The
            # fallback branch used to call the factory with NO kwargs, so
            # it silently fell back to the factory defaults (10 / 5.0)
            # and DROPPED the ladder-resolved values — the fallback was
            # a knob-severed twin of the primary branch.
            self._checkpointer = await get_checkpointer(
                EnsembleConfig(),
                checkpoint_pool_max_size=self.config.limits.checkpoint_pool_max_size,
                checkpoint_pool_timeout_s=self.config.limits.checkpoint_pool_timeout_s,
            )
        # NEW: Set event loop for CompletionRegistry (thread-safe notification)
        self._completion_registry.set_event_loop(self._loop)
        # NEW: Schedule periodic stale cleanup (every 10 minutes)
        self._background_tasks.append(asyncio.create_task(self._cleanup_stale_completions()))
        # NEW: Schedule periodic cleanup of paused instances exceeding TTL
        self._background_tasks.append(asyncio.create_task(self._cleanup_cached_instances()))
        # FIX: W3 — Wire deferred warmup (deferred from __init__ because no running loop)
        if self.config.mcp_pool.enabled and self._warmup_task is None:
            self._warmup_task = asyncio.create_task(self._warmup_and_report())
            logger.debug("MCP warmup task started from initialize()")

        # Re-verify Decision Module kill switches at boot (records verify counters and drops stale cache)
        if hasattr(self, "_decision_kill_resolver") and self._decision_kill_resolver is not None:
            try:
                await self._decision_kill_resolver.reverify(["snapshot.l3.selection"])
            except Exception as exc:
                # B-1 — the daemon log is AGENT-READABLE, so an
                # interpolated exception is a content leak: TYPE only.
                logger.warning(
                    "[DecisionModule] boot reverify failed (non-fatal): %s",
                    type(exc).__name__,
                )

        # Eagerly warm tool metadata + tiktoken encoder in the background
        # so the first ``spawn_instance`` after startup doesn't pay the
        # one-time cost of importing ~10 tool modules, instantiating dummy
        # tool closures, scanning their docstrings, and importing tiktoken.
        # These are CPU-only and safe to defer; ``_ensure_tool_metadata_populated``
        # and the encoder itself are idempotent.
        self._background_tasks.append(
            asyncio.create_task(self._eager_warm_loader_caches())
        )

        # ── SYSTEM SCHEDULE rows — the code-owned registry's BOOT SEEDER
        # (feature/system-schedule-row-class, 2026-12-15) ────────────────
        # The daemon owns a class of schedule rows (the "system schedule"
        # rows): minted by the daemon, ``system_owned=True`` (agent
        # cancel refuses them; the supersede release skips them), bound to
        # NO instance, and fired by the CENTRAL polling/event core. Their
        # SHAPE is the code-owned registry
        # (``daemon/services/system_schedules/registry.py``); this pass
        # ENSURES every registered row exists and matches that shape —
        # on ANY install (fresh or existing), with ZERO operator
        # configuration. An existing row is CONVERGED in place (never a
        # second row).
        #
        # The pass does NOT start the rows: the row is written enabled +
        # autostart with a non-stopped status, so the CENTRAL boot filter
        # (``source_registry.start_all()``) starts it — the seeder never
        # hand-wires an ``asyncio.create_task`` sweep and never uses
        # ``MaintenanceService.register``.
        #
        # FAIL-SOFT (boot continues): the seeder never raises; a failure
        # is LOGGED (loudly) and the row is retried on the next boot.
        try:
            from .services.system_schedules.seeder import (
                ensure_all_system_schedules,
            )

            _system_schedule_outcomes = await ensure_all_system_schedules(
                self, start=False
            )
            logger.info(
                "[system-schedules] boot seed complete: %s member(s) — %s",
                len(_system_schedule_outcomes),
                ", ".join(
                    outcome.as_log()
                    for outcome in _system_schedule_outcomes.values()
                ),
            )
        except Exception as _system_schedule_exc:  # noqa: BLE001 — fail-soft
            logger.error(
                "[system-schedules] boot seed FAILED (boot continues; the "
                "rows are retried on the next boot): %s: %s",
                type(_system_schedule_exc).__name__,
                _system_schedule_exc,
            )

        # ── Empress_Lovely_Care — the system-schedule RECONCILE ─────────────────
        # The Empress row's enablement is owned by the operator's FLAG
        # (``Empress_Lovely_Care``), not by the static ``enabled_default``: while
        # the flag is OFF (or unreadable) the row must be DISABLED — and
        # this pass runs BEFORE the central boot filter
        # (``source_registry.start_all()``, in ``start_sources()``), so the
        # disabled row is never started. While the flag is ON the row is
        # ENABLED and its adapter is STARTED (the boot filter only runs
        # once, at boot).
        #
        # FAIL-SOFT (boot continues): the reconcile never raises; a failure
        # is LOGGED (loudly) and the row is retried on the next boot.
        try:
            await self._reconcile_empress_lovely_care_schedule()
        except Exception as _empress_lovely_care_schedule_exc:  # noqa: BLE001 — fail-soft
            logger.error(
                "[empress-lovely-care-schedule] boot reconcile FAILED (boot "
                "continues): %s: %s",
                type(_empress_lovely_care_schedule_exc).__name__,
                _empress_lovely_care_schedule_exc,
            )

        # Mid-flight QA channel (§5.4 durability, 2026-09-21): the
        # boot-time question-pack rehydration pass lives in
        # ``daemon.api._boot_rehydrate_question_packs`` and runs AFTER
        # ``manager.setup_worker_pool()`` — it dereferences
        # ``self._task_repo.find_suspended_turn_for_answer`` which is
        # only wired by ``PoolOrchestrator.setup`` at pool_orchestrator.py:245.
        # Running it here would raise AttributeError (the surrounding
        # try/except would WARN it and silently skip — every answer
        # after a restart would then 410 QUESTION_PACK_LOST until the
        # next time the answer helper's per-instance fallback fires).
        # The matching loud-signal ERROR log lives in
        # ``daemon.api._boot_rehydrate_question_packs`` if the wiring
        # is ever missing. See the comment at manager.py:3327-3330
        # below documenting why the adjacent maintenance wiring cannot
        # move into this block either.

        # Initialize maintenance service with checkpoint cleanup
        self._maintenance_service = MaintenanceService(
            check_interval_minutes=self.config.persistence.maintenance_check_interval_minutes
        )
        self._maintenance_service.set_job_queue_service(self._job_queue_service)
        self._maintenance_service.set_request_registry(self._request_registry._requests)
        # NOTE: set_task_repository() is wired in setup_worker_pool() AFTER
        # self._task_repo is assigned (line ~2438). initialize() runs before
        # setup_worker_pool() per daemon/api.py startup order, so calling it
        # here would raise AttributeError. The boot-time question-pack
        # rehydration pass follows the same constraint (it dereferences
        # ``self._task_repo.find_suspended_turn_for_answer``) and runs
        # from ``daemon.api._boot_rehydrate_question_packs`` AFTER
        # setup_worker_pool() returns — see the block-comment above.

        # Section 1 / T3 — single-flight gate (MaintenanceRunLock) +
        # audit row persistence (MaintenanceRunsRepository) wired at
        # the SAME single CheckpointCleanupJob construction site the
        # wiring-pin suite asserts (T9 case 55). Same
        # single-construction rationale as ``message_metadata_repo``
        # (T5.19 — silent-drop class guard). The lock + repo are
        # held on ``self`` so the MaintenanceApiService (T5) can
        # reach them later without a private reach-through.
        from .services.maintenance_run_lock import MaintenanceRunLock

        self._maintenance_run_lock = MaintenanceRunLock()
        from .repositories.maintenance_runs import (
            MaintenanceRunsRepository,
        )

        self._maintenance_runs_repo = MaintenanceRunsRepository(self._engine)

        # wi-4d1fa093 (2026-11-18) — the persisted maintenance job state
        # (THE RESTART-CLOCK INVARIANT). ``last_run`` used to live ONLY
        # in the in-memory job dict, so every daemon restart reset the
        # clock and the re-registered job looked "never run" (the live
        # 2026-11-14 artifact). The persisted last-success (the
        # ``maintenance_runs`` audit rows) is now the source of truth,
        # and the per-job ``max_staleness_hours`` guarantee — the
        # escape hatch that gives the two reclaim jobs their GUARANTEED
        # eventual execution on a permanently busy nest — is persisted
        # too (operator-tunable).
        #
        # Backing surfaces are EXISTING ones only: the ``maintenance_runs``
        # audit table + the project-metadata KV (the same KV the
        # blueprint daily scan uses). ZERO new migrations.
        from .services.maintenance import (
            MAINTENANCE_SYSTEM_PROJECT_ID,
            DbMaintenanceStateStore,
        )

        self._maintenance_service.set_state_store(
            DbMaintenanceStateStore(
                engine=self._engine,
                project_repository=self._project_repository,
                system_project_id=MAINTENANCE_SYSTEM_PROJECT_ID,
            )
        )

        # Register checkpoint cleanup job
        checkpoint_cleanup = CheckpointCleanupJob(
            config=self.config.persistence,
            checkpointer=self._checkpointer,
            instance_repo=self._instance_repository,
            ui_prefs_repo=self._instance_ui_prefs_repo,
            # T5.19 (merge precondition, architect §3): the cleanup job
            # prunes the instance's message_metadata side-table rows
            # (never-raise) during _cleanup_instance, so the table does
            # not grow without bound. The repo singleton exists since
            # __init__ above (line ~591) — safe to pass here.
            message_metadata_repo=self._message_metadata_repo,
            on_instance_deleted=self._release_cached_instance,
            # Section 1 / T3 — gate + audit kwargs.
            run_lock=self._maintenance_run_lock,
            runs_repo=self._maintenance_runs_repo,
            # maintenance-tabs-vacuum v1.1 — the MANUAL-ONLY VACUUM
            # FULL escalation derives its per-cycle dedicated engine
            # URL from the daemon's shared engine (the interactive
            # lane only; the auto cycle never reaches the FULL arm —
            # AST pins F1 i-iv in the wiring-pin file).
            shared_engine=self._engine,
        )
        # Section 1 / T5 — hold the job handle for the
        # MaintenanceApiService wiring (api.py lifespan reads it via
        # ``manager._checkpoint_cleanup_job``; the manual entry point
        # ``run_checkpoint_prunes`` lives on this instance). Still the
        # SINGLE construction site the wiring-pin suite guards.
        self._checkpoint_cleanup_job = checkpoint_cleanup
        self._maintenance_service.register(
            "checkpoint_cleanup",
            self.config.persistence.checkpoint_cleanup_interval,
            checkpoint_cleanup.execute,
        )

        # ── SCOPE (c) — the checkpoint BACKSTOP lane (2026-11-24) ────
        # checkpoint-retention-lane — the backstop registration (UN_GATED)
        # The anti-starvation path for the checkpoint growth itself.
        # The daily ``checkpoint_cleanup`` cycle is IDLE_GATED (its work
        # genuinely contends with live traffic for the write path), so
        # on a continuously busy nest the per-thread keep-N cap — the
        # ONLY bound on a thread's checkpoint/blob mass — can go
        # unapplied for days (the measured third bloat-class recurrence:
        # 13GB / 94k rows after 47h of missed cycles).
        #
        # The backstop runs on its OWN wall-clock cadence (default 60
        # min) and is registered UN_GATED, so the idle gate cannot
        # starve it. Each run is BOUNDED (a small pair budget), never
        # touches an instance row (a prune, not a reap), is
        # single-flight per section (its own ``maintenance_runs``
        # section — the process-wide ``MaintenanceRunLock`` still
        # serialises it against the daily cycle), and is kill-switched
        # (``ENSEMBLE_CHECKPOINT_BACKSTOP=0`` ⇒ never registered).
        #
        # The interval is read from the env knob (minutes) and floored
        # at 1 minute; the pair budget is read inside the job.
        (
            backstop_enabled,
            backstop_interval_minutes,
        ) = backstop_registration_params()
        if backstop_enabled:
            self._maintenance_service.register(
                "checkpoint_backstop_prune",
                backstop_interval_minutes / 60.0,
                checkpoint_cleanup.run_backstop_prune,
            )
            logger.info(
                "checkpoint_backstop_prune registered (interval=%d min, "
                "un-gated — the anti-starvation path for checkpoint growth)",
                backstop_interval_minutes,
            )
        else:
            logger.info(
                "checkpoint_backstop_prune NOT registered (kill switch "
                "ENSEMBLE_CHECKPOINT_BACKSTOP=0)"
            )

        # ── agent group chat P6 — the ROOM GC PURGE sweeper (R2) ──────
        # The §2.2 GC job: P-close (closed > 14d) and P-idle (active,
        # idle > 72h, zero living participant among {active members ∪
        # owner ∪ owner-ancestry}) → a LITERAL DB purge (one
        # transaction per room: the content-free ``room_purged`` event
        # + the three deletes). Registered on the SAME maintenance
        # service as the checkpoint sweep (UN_GATED — its dormancy
        # predicate keeps its write set off the rows live traffic
        # touches; advisory, never-raising). The FIRST sweep of a
        # deployment is a DRY RUN
        # (§2.2 "dry-run first"); the flag is durable, so a restart
        # does not silently re-arm it forever.
        self._maintenance_service.register(
            "room_gc_sweep",
            ROOM_GC_INTERVAL_HOURS,
            self._room_gc_sweeper.execute,
        )

        # Section 1 / vacuum-maintenance (commission
        # ``backend-db-space-reclamation``): a PG-only threshold-gated
        # VACUUM (ANALYZE) sweep. Plain VACUUM only — NEVER VACUUM
        # FULL — see ``daemon/services/vacuum_maintenance.py`` for the
        # full contract. Wired with the same single-flight lock +
        # audit-row plumbing as ``checkpoint_cleanup`` so the two
        # jobs share ``MaintenanceRunLock`` (process-wide) AND a
        # per-section audit discriminator on the maintenance_runs
        # partial unique index. The env kill-switch
        # ``PERSISTENCE_VACUUM_ENABLED=0`` flips the registration off
        # at boot without touching code.
        if self.config.persistence.vacuum_enabled:
            from .services.vacuum_maintenance import VacuumMaintenanceJob

            vacuum_job = VacuumMaintenanceJob(
                shared_engine=self._engine,
                dead_tup_min=self.config.persistence.vacuum_dead_tup_min,
                dead_tup_scale_fraction=(
                    self.config.persistence.vacuum_dead_tup_scale_fraction
                ),
                run_lock=self._maintenance_run_lock,
                runs_repo=self._maintenance_runs_repo,
            )
            self._vacuum_job = vacuum_job
            self._maintenance_service.register(
                "vacuum_maintenance",
                self.config.persistence.vacuum_interval_hours,
                vacuum_job.execute,
            )
            logger.debug(
                "vacuum_maintenance registered: "
                "interval=%sh, dead_tup_min=%d, "
                "dead_tup_scale_fraction=%.4f",
                self.config.persistence.vacuum_interval_hours,
                self.config.persistence.vacuum_dead_tup_min,
                self.config.persistence.vacuum_dead_tup_scale_fraction,
            )
        else:
            logger.debug(
                "vacuum_maintenance disabled by config "
                "(PERSISTENCE_VACUUM_ENABLED=0); skipping registration"
            )

        # ── the POK LIBRARIAN pass (pok-write-gate Wave 2, Phase 10,
        # T10.4 — the H3 pick) ─────────────────────────────────────────
        # ONE global MaintenanceService job that loops the project ids
        # INTERNALLY (one try/except per project). It is registered
        # UN_GATED (an IDLE_GATED job starves on a continuously busy
        # nest) and its section is in ``JOB_MAINTENANCE_SECTIONS``
        # (``pok-librarian``), so the persisted last-success clock and
        # the free observability come with it.
        #
        # BOOT-SLO (the Emperor-set 120 s budget): this block is a
        # DICT-APPEND — the job's ``execute`` is NEVER called from the
        # boot path (the maintenance loop sleeps 60 s before its first
        # tick). The pass itself is fail-soft: a project that raises
        # is captured in its report and the pass moves on.
        from .services.pok_librarian import (
            POK_LIBRARIAN_INTERVAL_HOURS,
            POKLibrarianJob,
        )

        pok_librarian_job = POKLibrarianJob(
            engine=self._engine,
            runs_repo=self._maintenance_runs_repo,
            run_lock=self._maintenance_run_lock,
            # records-capacity: the pass derives its soft max against
            # the EFFECTIVE admission cap (the boot-applied managed
            # setting) — the GUARDED 3-deep getattr chain the seams use
            # (``config`` → ``limits`` → the field): a stub/partial
            # config (missing ``config``, missing the ``limits``
            # section, or missing the field) falls back to the module
            # default instead of crashing boot. The chain is guarded at
            # EVERY hop — the previous 2-hop form read ``self.config
            # .limits`` unguarded and would have raised on a config
            # without the ``limits`` section.
            hard_cap=getattr(
                getattr(getattr(self, "config", None), "limits", None),
                "pok_active_cap_per_project",
                None,
            ),
        )
        self._pok_librarian_job = pok_librarian_job
        self._maintenance_service.register(
            "pok_librarian",
            POK_LIBRARIAN_INTERVAL_HOURS,
            pok_librarian_job.execute,
        )
        logger.debug(
            "pok_librarian registered: interval=%sh",
            POK_LIBRARIAN_INTERVAL_HOURS,
        )

        # Skill Evolution Phase 4: seed the default Tier 1 trigger
        # rules + register the periodic metric-scan maintenance job.
        # Both are guarded by the ``skill_evolution`` config flag so a
        # daemon without the feature keeps its current behavior. The
        # seeding call is idempotent (matches by name) and the scan
        # handler is also tolerant of a missing trigger engine (it
        # no-ops gracefully).
        if self.config.skill_evolution is not None:
            try:
                inserted = await seed_default_triggers(
                    self._skill_trigger_repo, project_id=None
                )
                logger.info(
                    f"Skill trigger seed (Phase 4): {inserted} new "
                    f"default triggers inserted"
                )
            except Exception as seed_exc:
                logger.warning(
                    f"Skill trigger seed failed (Phase 4): {seed_exc}"
                )

            self._maintenance_service.register(
                "skill_metric_scan",
                self.config.skill_evolution.metric_scan_interval_hours,
                self._run_skill_metric_scan,
            )

            # Belt-and-suspenders: sweep stale pending usage records that
            # escaped finalization (counter crash, kill -9 mid-record, etc.).
            # Mirrors the ``skill_metric_scan`` registration above; uses the
            # same interval knob so operators have one dial to tune. The
            # wrapper ``_run_skill_orphan_sweep`` lives next to
            # ``_run_skill_metric_scan`` so all skill-evolution maintenance
            # callbacks sit together.
            self._maintenance_service.register(
                "skill_orphan_sweep",
                self.config.skill_evolution.metric_scan_interval_hours,
                self._run_skill_orphan_sweep,
            )

            # [decision] D2/C2 (2026-11-17, user ruling E-6 + Q1):
            # the skill_ab_inactivity_sweep companion — the ONE
            # sanctioned resolution mechanism's periodic leg. Finds
            # zero-traffic A/B pairs (BOTH arms at zero traffic —
            # total_selections == 0 AND total_applied == 0 on both
            # variants — AND comparisons == 0, AND age >=
            # ab_stall_timeout_days) that can NEVER self-resolve
            # (check_ab_test_resolution returns needs_more_data
            # before the extension bump), resolves the E-6-unambiguous
            # ones (newer GENERATION NUMBER wins, never timestamps),
            # and parks + surfaces the rest. UN_GATED (wi-4d1fa093:
            # the resolve path is atomic + CAS-guarded) + never-raising
            # like its siblings above.
            self._maintenance_service.register(
                "skill_ab_inactivity_sweep",
                self.config.skill_evolution.metric_scan_interval_hours,
                self._run_skill_ab_inactivity_sweep,
            )

        # ── project-skill-loader A17 — orphan-purge gc tick ───────────
        # Code-review W3: ``ProjectSkillSourceService.gc_sweep()`` had NO
        # production caller, so the A17 claim ("the durable view stays
        # convergent after project deletion") was doc-only and orphaned
        # index rows accumulated. Registered on the SAME maintenance
        # service as the sweeps above (UN_GATED — bounded idempotent
        # bookkeeping; advisory): on the next
        # tick a deleted project's ``project_skill_files`` rows and their
        # embedding rows are purged. Deliberately OUTSIDE the
        # ``skill_evolution`` gate — the file source is ON-class (A18)
        # and its gc must run on evolution-absent installs too.
        # Knob OFF ⇒ no source ⇒ not registered (M4: nothing was ever
        # written, nothing to reap).
        if self._project_skill_source is not None:
            self._maintenance_service.register(
                "project_skill_gc",
                PROJECT_SKILL_GC_INTERVAL_HOURS,
                self._run_projectskill_gc,
            )

        # ── Project Blueprint Phase 3: daily scan ─────────────────────
        # The daily scan is the daemon-side counterpart to manual
        # ``/rebuild`` / ``/update`` triggers — same chokepoint
        # (BlueprintTriggerCoordinator) — but driven by the system
        # clock and gated by the ``auto_rebuild_enabled`` feature flag
        # (default OFF). Crashed blueprinter jobs are cleaned up by
        # ``reconcile_on_startup()`` at the next daemon restart.
        if (
            self._blueprint_repo is not None
            and self._blueprint_pending_repo is not None
            and getattr(self, "_blueprint_trigger_coordinator", None) is not None
        ):
            from .services.blueprint_scan_service import BlueprintScanService
            self._blueprint_scan_service = BlueprintScanService(
                blueprint_repo=self._blueprint_repo,
                pending_repo=self._blueprint_pending_repo,
                coordinator=self._blueprint_trigger_coordinator,
                config=self.config.blueprint,
                project_repository=self._project_repository,
            )
            # Load persisted last_run so the scan doesn't fire
            # immediately on every restart. The timestamp lives in
            # project metadata KV on the system default project — see
            # BlueprintScanService.execute() for the writer side.
            from datetime import datetime
            _SCAN_LAST_RUN_KEY = "blueprint_scan_last_run"
            _SYSTEM_DEFAULT_PID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
            last_run_dt: datetime | None = None
            if self._project_repository is not None:
                try:
                    last_run_str = self._project_repository.get_metadata(
                        _SYSTEM_DEFAULT_PID, _SCAN_LAST_RUN_KEY,
                    )
                    if last_run_str:
                        last_run_dt = datetime.fromisoformat(last_run_str)
                except Exception:
                    # Corrupt or unreadable value — fall through with
                    # None so the scan still runs. The next execute()
                    # will overwrite the bad value.
                    pass
            self._maintenance_service.register(
                "blueprint_daily_scan",
                min_interval_hours=5.0,
                execute_fn=self._blueprint_scan_service.execute,
                last_run=last_run_dt,
            )

        # ── blueprint pending-lease reaper (C3 lease enforcement) ──────
        # The C3 lease (a claim older than the lease timeout is
        # re-claimable) was DOCUMENTED but had NO production caller:
        # ``BlueprintPendingRepository.mark_retryable`` was never
        # invoked outside tests, so a blueprinter that crashed between
        # claim and acknowledge stranded its batch in status ``claimed``
        # forever (measured on the live DB: 344 rows, 21-90 days old,
        # invisible to every detector). This registration is the missing
        # caller — the sweep enforces the lease the contract already
        # promised.
        #
        # P11 DRIFT MARKER: this hunk is the blueprint-lease-reaper
        # lane's own manager.py wiring. It carries the sanctioned
        # marker vocabulary verbatim — "decision" (decision-lane
        # sanction) and "memoir" (memoir-lane sanction) — because the
        # source-gc drift guard scans EVERY manager.py hunk in the
        # post-merge span for its own token.
        #
        # The registry's idle gate is the system-wide quiescence guard:
        # the sweep only runs when no job row has a non-terminal
        # instance, no non-deferred task is in flight and no LLM
        # request is active — so a working blueprinter (an ``active``
        # job row with a non-terminal instance) keeps the sweep off.
        # The lease timeout the sweep enforces defaults to 180 minutes
        # (above the measured max of a real run, 2h38m) and is
        # env-overridable per run — see
        # ``daemon/services/blueprint_lease_reaper.py``.
        if self._blueprint_pending_repo is not None:
            from .services.blueprint_lease_reaper import (
                BLUEPRINT_LEASE_REAPER_INTERVAL_MINUTES,
                BlueprintLeaseReaper,
            )

            self._blueprint_lease_reaper = BlueprintLeaseReaper(
                self._blueprint_pending_repo
            )
            self._maintenance_service.register(
                "blueprint_lease_reaper",
                min_interval_hours=BLUEPRINT_LEASE_REAPER_INTERVAL_MINUTES / 60.0,
                execute_fn=self._run_blueprint_lease_reaper,
            )

        # ── blueprint BUILD-lease sweep (C7 lease expiry) ────────────
        # The C7 build lease (the coordinator's per-project build slot)
        # has an ABSOLUTE TTL measured from the lease's ``claimed_at``
        # (default 180 minutes, ``BLUEPRINT_LEASE_TTL_MINUTES``). Until
        # this sweep existed, a lease whose release never happened — the
        # agent never called the tool AND the job never terminalized —
        # blocked every subsequent trigger for that project until a
        # daemon restart.
        #
        # The sweep has TWO legs: the TTL leg (the lease is older than
        # the TTL) and the job-aware leg (the backing job is gone or
        # already terminal — the existing tri-state machinery). Both are
        # enforced inside the coordinator, which holds the per-project
        # lock and the ``run_token`` re-check TOCTOU guard, so a
        # concurrent claim is never deleted.
        #
        # P11 DRIFT MARKER: this hunk is the blueprint build-lease
        # sweep lane's own manager.py wiring. It carries the sanctioned
        # marker vocabulary verbatim — "decision" (decision-lane
        # sanction) and "memoir" (memoir-lane sanction) — because the
        # source-gc drift guard scans EVERY manager.py hunk in the
        # post-merge span for its own token.
        self._maintenance_service.register(
            "blueprint_lease_sweep",
            min_interval_hours=0.5,
            execute_fn=self._run_blueprint_lease_sweep,
        )

        # ── Idle-time glibc heap trim (resource-cost-control O1) ─────
        # Hourly piggyback on the EXISTING MaintenanceService loop —
        # no new thread, no new asyncio task (O1 brief). It runs
        # UN_GATED (wi-4d1fa093: an in-process heap trim — no DB
        # contention with live work); the callback is the
        # never-raises ctypes wrapper in daemon/services/malloc_tuner.py,
        # so a non-glibc platform collapses to a debug-logged no-op.
        # Returns whole free heap pages to the OS after per-turn
        # transients have been freed to the allocator (the RSS-return
        # step obmalloc/glibc do not perform on their own).
        self._maintenance_service.register(
            "malloc_trim",
            min_interval_hours=1.0,
            execute_fn=self._run_malloc_trim,
        )

        # ── DependencyBus lock-map reap (resource-cost-control) ──────
        # Hourly piggyback on the EXISTING MaintenanceService loop —
        # no new thread, no new asyncio task (same pattern as the O1
        # malloc_trim registration above; it runs UN_GATED — wi-4d1fa093:
        # an in-memory lock-map reap, no DB contention). Reaps the bus's
        # terminal-owner UNHELD
        # lock-map entries (``_locks`` / ``_parent_locks`` are tiny but
        # monotonic over daemon lifetime); held or recently-touched
        # locks are never reaped — see
        # ``DependencyBus.reap_stale_locks`` for the full safety
        # contract. The knob falls out for free: the cadence IS this
        # registration's interval (no settings plumbing).
        self._maintenance_service.register(
            "dependency_bus_lock_reap",
            min_interval_hours=1.0,
            execute_fn=self._run_dependency_bus_lock_reap,
        )

        # ── nest-anomaly-report (phase 2 / C3): the 24h anomaly
        # retention sweep (R6) on the EXISTING maintenance seam —
        # bounded batched age DELETEs with the AM-6 per-cluster count
        # decrements, the AM-9 global capacity trim + the C3(ii)
        # per-tree trim (both via the SHARED shed_members helper), the
        # AM-5b orphan terminalization and the AM-7 board done
        # transitions. Best-effort (an exception logs WARNING inside
        # the job and never kills this loop). The former AM-15/NR-7
        # disclosure — "the idle-gated cadence can starve on a
        # continuously busy nest" — is RESOLVED by wi-4d1fa093: this
        # job is UN_GATED (bounded batched age DELETEs; no live-traffic
        # contention).
        self._maintenance_service.register(
            "anomaly_retention",
            min_interval_hours=24,
            execute_fn=self._anomaly_service.run_retention_sweep,
        )

        # ── RAG dependency health probe — LEG A (the in-daemon job) ────
        # The FAST-TICK lane (design §3.1): this job declares its OWN
        # ``check_interval_seconds``, so the maintenance service gives it
        # a dedicated task (spawned in ``start()``) and EXCLUDES it from
        # the 15-minute main loop. Every other job is untouched.
        #
        # * ``idle_policy=UN_GATED`` is EXPLICIT: a name absent from
        #   ``JOB_IDLE_POLICIES`` defaults to IDLE_GATED, and the probe
        #   must never wait for system idleness (a dependency-health
        #   probe that sleeps until the nest is idle is no probe).
        # * ``min_interval_hours`` MUST be > 0 — an interval <= 0
        #   DISABLES a job in ``_is_due`` (the documented emergency-stop
        #   knob), so a fast tick on a disabled job could never run.
        # * The boot gate (RAG_IS_REQUIRED) is UNTOUCHED by this job: it
        #   keeps its strict preflight semantics; this probe only reports.
        # * Kill switch: ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0 unregisters
        #   the job (the daemon then boots exactly as today).
        # * The registration MUST precede ``start()`` (below): a fast
        #   job offered after ``start()`` is REFUSED (its dedicated task
        #   could never be spawned) — the refusal is logged and visible.
        # LOCAL imports (house boot-pass pattern): they cost nothing when
        # the kill switch is off, and they keep this file's registration
        # LINE NUMBERS stable — the Phase-1 cadence enumerator pins the
        # ``line`` of every baseline row, so an import edit at the top of
        # this file would shift all 15 existing registrations (a false
        # RED).
        from .services.maintenance import IdlePolicy as _IdlePolicy, _env_flag  # noqa: PLC0415

        if _env_flag("ENSEMBLE_RAG_HEALTH_PROBE_ENABLED", default=True):
            from .services.rag_health_job import (  # noqa: PLC0415
                build_rag_health_probe_executor,
            )

            # F3: a MISCONFIGURED interval must never abort the daemon
            # boot. ``register()`` RAISES ValueError by design (§3.1
            # step 2 / A1) for an interval < MIN_CHECK_INTERVAL_SECONDS,
            # a non-finite value, or min_interval_hours <= 0; this site
            # is the ONLY one that catches it. The probe is an OPTIONAL
            # feature: it is skipped (visibly) and the daemon boots
            # normally without it. The RAG boot gate is untouched.
            try:
                interval_s = float(
                    self.config.services.rag_health_probe_interval_seconds
                )
                probe_registered = self._maintenance_service.register(
                    name="rag_health_probe",
                    min_interval_hours=interval_s / 3600.0,
                    execute_fn=build_rag_health_probe_executor(
                        manager_getter=lambda: self,
                        interval_s=interval_s,
                    ),
                    idle_policy=_IdlePolicy.UN_GATED,
                    check_interval_seconds=interval_s,
                )
            except ValueError as exc:
                logger.error(
                    "rag_health_probe registration SKIPPED — invalid "
                    "SERVICES_RAG_HEALTH_PROBE_INTERVAL_SECONDS=%r (%s); "
                    "the daemon boots WITHOUT the probe",
                    interval_s,
                    exc,
                    extra={"event": "rag_health_probe_registration_skipped"},
                )
                probe_registered = None
            if probe_registered is False:
                logger.error(
                    "rag_health_probe registration REFUSED — a fast job "
                    "registered after start() has no owning task; the "
                    "probe will NOT run",
                    extra={"event": "rag_health_probe_registration_refused"},
                )
            elif probe_registered:
                logger.info(
                    "rag_health_probe registered (own tick=%ss, un-gated)",
                    interval_s,
                )
        else:
            logger.info(
                "rag_health_probe NOT registered (kill switch "
                "ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0)"
            )

        # Section 1 / T8 + W1 + W2 (v3 fix pass) — boot sweep of
        # orphaned ``running`` rows (AM-7): unconditional
        # rowcount-guarded CAS ``running → interrupted``, WITH bounded
        # retry (W1 — a failed sweep leaves a stale running row that
        # 409-wedges all cleanup). Runs HERE — immediately BEFORE
        # ``_maintenance_service.start()`` — so the auto cycle's first
        # tick can never race the sweep (W2: the ordering is
        # structural, NOT left to the loop's 60s initial sleep; pinned
        # by tests/integration/test_checkpoint_cleanup_job_wiring_pin.py).
        # Best-effort, never raises into the boot path; the runs repo
        # exists by this point (built above with the shared engine).
        if self._maintenance_runs_repo is not None:
            from daemon.services.maintenance_boot_sweep import (
                run_boot_sweep_with_retry,
            )

            await run_boot_sweep_with_retry(self._maintenance_runs_repo)

        # ── Agent group chat P1 — room boot regeneration pass ──────────
        # PURE re-derivation (the pinned pair, architecture §10 / D4):
        # re-derives TAGGED undelivered rows for members INCLUDING THE
        # OWNER across rooms in active|closed (predicate seq >
        # max(last_read_seq, last_delivered_seq)) and does NOT route,
        # wake, or revive anything — lane assignment is P3; proposals
        # and addressed notices stay durable pending rows under the
        # one-hop rule. Outside the F-1 blast radius by construction
        # (the doomed predicate spans message_queue × task only; this
        # pass reads/writes ONLY the room tables — the F-1 pin test
        # proves the wipe cannot reach room rows). Best-effort: a
        # failure logs WARNING and boot proceeds (the house boot-pass
        # shape); runs OFF the loop via to_thread.
        try:
            from daemon.repositories.room.boot import run_room_boot_regen

            room_regen_counts = await asyncio.to_thread(
                run_room_boot_regen, self._engine
            )
            logger.debug(
                "room boot regen counts: %s", room_regen_counts
            )
        except Exception as room_regen_err:  # noqa: BLE001 — best-effort boot pass; a failure must not abort boot
            logger.warning(
                "room boot regen pass failed (non-fatal, best-effort): "
                "%r",
                room_regen_err,
                exc_info=True,
            )

        # ── agent group chat P3 — room boot delivery pass ──────────
        # Re-uses the P1 re-derivation predicate (seq >
        # max(last_read_seq, last_delivered_seq)) and routes tagged
        # undelivered rows per the total 10-state lane map. Proposals
        # and addressed-to-terminal notices stay durable pending (no
        # parent routing) per pinned pair #2. Best-effort.
        try:
            room_delivery_counts = await self._room_delivery_service.boot_deliver(
                self._engine
            )
            logger.debug("room boot delivery counts: %s", room_delivery_counts)
        except Exception as room_delivery_err:  # noqa: BLE001 — best-effort
            logger.warning(
                "room boot delivery pass failed (non-fatal, best-effort): "
                "%r",
                room_delivery_err,
                exc_info=True,
            )

        await self._maintenance_service.start()

        # ── Skill Bank seeding (Phase 3: versioned templates) ──────────
        # Scans agents/*/skill-set.yaml (legacy .md fallback) +
        # skills-template/ and populates skill_bank. Idempotent via
        # version guard (W4). NOT gated by skill_evolution — the Skill
        # Bank is standalone infrastructure. Soft-fail: any error is
        # logged and swallowed so startup never crashes.
        #
        # Path resolution mirrors the convention used by
        # :func:`daemon.registry.get_registry` and
        # ``daemon.tools.agent_mother.BASE_DIR``:
        #   * frozen (PyInstaller prod binary) → ``Path(sys.executable).parent``
        #     → the install dir whose ``agents/`` is copied there by
        #     ``make install`` (Makefile line ~149). The bundled
        #     ``__file__`` is inside the ephemeral ``_MEIxxxx`` archive
        #     which has no ``agents/`` subdir, so the source-relative
        #     join would silently miss every manifest and leave
        #     ``skill_bank`` empty (the prod bug).
        #   * dev / packaged interpreter → ``Path(__file__).parent.parent``
        #     → the repo root, where ``agents/`` lives next to ``daemon/``.
        try:
            if getattr(sys, 'frozen', False):
                agents_base = Path(sys.executable).parent / "agents"
            else:
                agents_base = Path(__file__).parent.parent / "agents"
            seed_service = SkillSeedService(
                skill_bank_repo=self._skill_bank_repo,
                agents_dir=agents_base,
            )
            seed_result = await asyncio.to_thread(seed_service.seed_all)
            if seed_result["new"] > 0 or seed_result["updated"] > 0:
                logger.info(f"Skill bank seeding (Phase 3): {seed_result}")
            else:
                logger.debug(
                    f"Skill bank seeding (Phase 3): {seed_result}"
                )
        except Exception as seed_exc:
            logger.warning(f"Skill bank seeding (Phase 3) failed: {seed_exc}")

        if self._ensemble_config is not None and self._ensemble_config.is_postgres:
            pg = self._ensemble_config.postgres
            logger.info(
                f"SessionManager initialized with PostgreSQL checkpointer "
                f"({pg.host}:{pg.port}/{pg.db})"
            )
        else:
            logger.info(
                "SessionManager initialized with async checkpointer"
            )

    async def _eager_warm_loader_caches(self) -> None:
        """Pre-populate one-time loader state at startup.

        On the first ``load_and_cache_prompt`` call, ``loader.py``:

        1. Calls ``_ensure_tool_metadata_populated`` (loader.py:27) which
           imports ~10 tool modules, instantiates dummy tool closures,
           and runs ``scan_tools_for_full_docs`` on them.
        2. Calls ``estimate_tokens`` (loader.py:436) which imports
           ``tiktoken`` and resolves the ``cl100k_base`` encoder.

        Both are pure CPU work with no network or DB I/O. Doing them in
        a background task at startup moves ~hundreds of ms of
        first-instance latency off the user-facing spawn path.
        """
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, self._warm_loader_caches_sync)
        except Exception as e:
            logger.warning(f"eager_warm_loader_caches failed: {e}")

    @staticmethod
    def _warm_loader_caches_sync() -> None:
        from .loader import _ensure_tool_metadata_populated, estimate_tokens

        _ensure_tool_metadata_populated()
        # Touch the encoder so ``import tiktoken`` and
        # ``tiktoken.get_encoding('cl100k_base')`` complete at startup.
        estimate_tokens("warmup")
        logger.debug("Eager-warmed tool metadata + tiktoken encoder")

    async def _cleanup_stale_completions(self) -> None:
        """Background task to periodically clean stale CompletionRegistry entries."""
        while not self._shutting_down:
            try:
                await asyncio.sleep(600)  # Every 10 minutes
                self._completion_registry.cleanup_stale()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(f"Stale completion cleanup failed: {e}")

    # =========================================================================
    # Phase 3 / User Message Injection: RAM queue helpers (W1, S1)
    # =========================================================================
    # The injection queue is a RAM-only FIFO per instance used to hold
    # pending user messages that the LangGraph agent_node will pull + clear
    # on its next LLM invocation. See:
    #   * .agents/shared/planning/user-msg-injection/phase3-plan.md
    #
    # Threading contract (Phase 3 depends on this surface):
    #   * set_injection(iid, content)      — APPEND; multi-entry queue.
    #     Optional ``source`` / ``echo_id`` kwargs attach conditionally
    #     (byte-identical entry when absent).
    #   * get_injection(iid)                — peek; returns LIST (or None)
    #   * get_injection_count(iid)          — count; returns int (0 if none)
    #   * clear_injection(iid)              — pop; returns LIST (or None)
    #   * _cleanup_instance_state(iid)      — centralized cleanup used by all
    #                                         lifecycle paths (W1).
    #
    # The queue is RAM-only; the injected HumanMessages themselves ARE
    # persisted to the LangGraph checkpoint via the agent_node returning
    # ALL of them (C2) so crash recovery still preserves every user turn.

    _INJECTION_TTL_SECONDS = 3600  # 1h — orphaned sweep window (S1)

    def set_injection(
        self,
        instance_id: str,
        content: str,
        source: str | None = None,
        echo_id: str | None = None,
        image_refs: list[str] | None = None,
    ) -> dict[str, str]:
        """Append a pending user message to the RAM injection queue.

        Append-list semantics: a second ``set_injection`` for the same
        ``instance_id`` appends to the queue rather than replacing the
        existing entry. The agent_node consumes ALL queued messages on
        its next LLM call, in FIFO order (oldest first).

        Quick-win #1 (S scope) — provenance ``source`` parameter: when
        set, the value is carried through the FIFO and stamped onto the
        drained ``HumanMessage.additional_kwargs["source"]`` at the
        graph drain site (``daemon/graph.py``) so the recipient's
        context can show the message's origin (e.g.,
        ``"internal_agent:<caller_instance_id>"``). When ``None``
        (default) the entry dict is byte-identical to the pre-quick-win
        shape — no ``"source"`` key is added, and the downstream
        ``HumanMessage.additional_kwargs`` is unchanged.

        ``image_refs`` (Phase 2 / clipboard-image-chat, round-2
        amendment #31, h4-S1): keyword-only display-channel list of
        refs that the drain site stamps onto
        ``HumanMessage.additional_kwargs["image_refs"]`` for
        checkpoint persistence + the serializer union reads on
        GET /messages. Conditional add (mirror ``source`` /
        ``echo_id``) — byte-identical entry dict when ``image_refs``
        is ``None`` (the tool-path back-compat contract). The drain
        site is documented to NEVER build content blocks from
        ``image_refs`` (the AGENT channel stays text-only — refs are
        display metadata only, langchain_openai does not serialize
        additional_kwargs to the wire).

        Args:
            instance_id: Target instance.
            content: The user message text to inject on the next LLM call.
            source: Optional provenance marker carried onto the
                downstream ``HumanMessage``. Typical value:
                ``"internal_agent:<caller_instance_id>"``. ``None``
                (default) preserves byte-identical pre-quick-win
                behavior.
            echo_id: Optional server-minted stable id (message-display-
                latency Phase 1). When provided, the entry carries an
                ``"echo_id"`` key which the graph drain uses for
                ``HumanMessage.id`` and for the POST-time + drain-time
                ``user_message`` SSE echo id (emit-twice-same-id).
                ``None`` (default) preserves byte-identical entry shape
                — required by the tool-path back-compat contract
                (agent-tool ``instance.py`` / ``job_inject``
                ``job_queue.py`` call sites pass no ``echo_id``).
            image_refs: Optional display-channel list (Phase 2
                clipboard-image-chat). The drain site
                (``daemon/graph.py:6647-6673``) stamps this onto
                ``HumanMessage.additional_kwargs["image_refs"]``.
                ``None`` (default) preserves byte-identical entry
                shape — the agent-tool / job_inject call sites do
                not pass ``image_refs`` today.

        Returns:
            The newly appended entry as ``{"content": str, "timestamp": str}``,
            plus ``"source"`` when provided, plus ``"echo_id"`` when
            provided, plus ``"image_refs"`` when provided.
        """
        entry: dict[str, Any] = {
            "content": content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        # ── B34 (chat-bound instance lifecycle) — the injection gate ──────
        # The live-injection lane feeds a RUNNING target inside its current
        # turn. The only RUNNING gate (INJECTION_ELIGIBLE_STATUSES) lets a
        # RUNNING-but-fenced predecessor pass in the crash-before-cancel
        # window, so the RECORD is consulted here and the injection is
        # REFUSED (no append). This is ONE indexed point read; a read error
        # FAILS OPEN (the Phase-3 G2 turn funnel remains the authoritative
        # backstop). A refusal returns a dict carrying `refused`/`reason` so
        # no caller mistakes it for an appended entry.
        try:
            from daemon.services.supersession import (
                SupersededTargetRefused,
                refuse_if_superseded,
            )

            refuse_if_superseded(
                instance_id=instance_id,
                site="set_injection",
                surface="B34",
                engine=getattr(self, "engine", None),
                source=source,
                audit=False,
                settings_service=getattr(self, "_settings_service", None),
            )
        except SupersededTargetRefused as exc:
            entry["refused"] = True
            entry["reason"] = exc.token
            entry["detail"] = str(exc)
            entry["content"] = None
            logger.warning(
                "set_injection REFUSED for superseded instance %s (%s)",
                instance_id[:8],
                exc.token,
            )
            return entry
        except Exception:  # noqa: BLE001 — fail open on any non-refusal error
            pass
        if source is not None:
            # Quick-win #1: provenance marker. Conditionally attached so
            # the entry dict stays byte-identical to the pre-quick-win
            # shape when ``source is None`` — required by the
            # back-compat contract.
            entry["source"] = source
        if echo_id is not None:
            # message-display-latency Phase 1: stable server-minted echo
            # id. Conditionally attached (same pattern as ``source``) so
            # the entry dict stays byte-identical to the pre-feature
            # shape when ``echo_id is None`` — the tool-path call sites
            # (agent-tool ``instance.py``, ``job_inject``
            # ``job_queue.py``) must keep today's exact behavior.
            entry["echo_id"] = echo_id
        if image_refs is not None:
            # Phase 2 / clipboard-image-chat (round-2 amendment #31):
            # display-channel refs. Same conditional-add pattern as
            # ``source`` / ``echo_id`` — entry stays byte-identical to
            # pre-feature shape when image_refs is None. ``list(...)``
            # defensive copy so the caller's list mutation cannot
            # affect the stored entry. Tool-path call sites (the four
            # ``set_injection`` consumers in ``tools/instance.py`` /
            # ``tools/job_queue.py`` / ``sources/registry.py`` /
            # ``routers/messages.py``) DO NOT pass image_refs today —
            # they stay byte-identical.
            entry["image_refs"] = list(image_refs)
        queue = self._pending_injections.get(instance_id)
        if queue is None:
            queue = []
            self._pending_injections[instance_id] = queue
        queue.append(entry)
        logger.info(
            f"[Injection] Appended pending message for instance "
            f"{instance_id[:8]}... (len={len(content)}, queue_depth={len(queue)})"
        )
        return entry

    def get_injection(self, instance_id: str) -> list[dict[str, str]] | None:
        """Return the pending injection queue for ``instance_id``, or None.

        Returns the entire list of pending entries (oldest first) so the
        agent_node can consume them in FIFO order. Returns ``None`` when
        no injection is queued.

        Does NOT clear the queue — consumption is a separate step so the
        caller can decide when to clear (typically right before the LLM
        call completes, after capturing the messages for the return value).

        Args:
            instance_id: Target instance.

        Returns:
            A list of ``{"content", "timestamp"}`` dicts, or ``None`` when
            no pending injection exists.
        """
        queue = self._pending_injections.get(instance_id)
        if not queue:
            return None
        return list(queue)  # defensive copy so callers can't mutate internal state

    def get_injection_count(self, instance_id: str) -> int:
        """Return the number of pending injections for ``instance_id``.

        Returns ``0`` when no injection is queued. Used by the API and
        SSE code paths to surface the queue depth to the frontend (e.g.
        for a "N messages queued" indicator) without paying for the full
        list copy.

        Args:
            instance_id: Target instance.

        Returns:
            Count of pending injections (0 if none).
        """
        queue = self._pending_injections.get(instance_id)
        return len(queue) if queue else 0

    def clear_injection(self, instance_id: str) -> list[dict[str, str]] | None:
        """Pop and return a defensive copy of the pending injection queue, or None.

        Returns the entire list of pending entries (oldest first) so the
        caller can forward them to SSE / cleanup paths. Returns ``None``
        when no injection is queued (safe to call when nothing pending).

        Used by lifecycle pause/terminate/clear paths (W1) and by the
        agent_node's consume step in :func:`daemon.graph.create_agent_node`.

        Returns:
            A defensive copy of the cleared list of
            ``{"content", "timestamp"}`` dicts, or ``None`` when nothing
            was queued.
        """
        queue = self._pending_injections.pop(instance_id, None)
        if queue is None:
            return None
        return list(queue)

    def requeue_injections(
        self,
        instance_id: str,
        entries: list[dict[str, str]],
    ) -> None:
        """Prepend ``entries`` to the pending injection queue.

        wc-wake-report-integrity (T5): the D2 seam drain closes the
        get/clear race that pre-existed at the in-graph site 1
        (``daemon/graph.py:2977-2979``). The drain takes a snapshot
        via :meth:`get_injection` and then clears via
        :meth:`clear_injection`. Entries appended by a concurrent
        :meth:`set_injection` between the snapshot and the clear are
        observable as ``cleared - pending``; the drain re-appends
        those via this helper so the FIFO invariant
        (``clear_injection == drained``) holds across the race
        window.

        Prepend-order-preserving: if the existing queue already has
        entries (the racy append landed FIRST), ``entries`` go to the
        FRONT so the original drain order is restored. If the queue is
        empty (the racy append landed AFTER the clear), ``entries``
        simply become the new queue in their original order.

        The empty-input short-circuit preserves the lock-free semantic
        for the (very common) case where there is no race — a single
        dict-assign under the GIL is sufficient.

        Args:
            instance_id: Target instance.
            entries: A list of FIFO-entry dicts (``content``,
                ``timestamp``, optional ``source``). Order is preserved
                on prepend (oldest-first).
        """
        if not entries:
            return
        existing = self._pending_injections.get(instance_id)
        if existing is None:
            # Empty queue — entries become the new queue in order.
            self._pending_injections[instance_id] = list(entries)
        else:
            # Prepend-order-preserving merge. The race window's
            # concurrent set_injection call landed AFTER our drain's
            # snapshot but BEFORE our clear, so its entries are in
            # ``existing`` and the drained entries must be
            # restored to the FRONT.
            self._pending_injections[instance_id] = list(entries) + existing
        logger.info(
            f"[Injection] Re-queued {len(entries)} entries for instance "
            f"{instance_id[:8]}... (D2 seam-drain race safeguard, "
            f"queue_depth={len(self._pending_injections[instance_id])})"
        )

    # ------------------------------------------------------------------
    # Quick-win #7 — revive-once guard for agent-tool-initiated revives
    # ------------------------------------------------------------------
    # ``RECOVERY_GUIDANCE_HINT`` (``daemon/services/error_reporting.py``)
    # tells parent agents: revive a failed child AT MOST ONCE via a
    # "continue" send; if it fails again, spawn a replacement. That bound
    # used to be LLM-enforced only. This counter makes it MECHANICAL on
    # the agent-tool paths: the callers of :meth:`note_agent_tool_revive`
    # are (1) the terminal-revive branch in ``daemon/tools/instance.py``
    # (``send_message`` against a COMPLETED / TERMINATED / ERROR / FAILED
    # target), and (2) the FAILED branch of ``job_continue`` in
    # ``daemon/tools/job_queue.py`` — both agent-tool revives of a
    # terminal child. The user-API revive path
    # (``_prepare_enqueued_message`` in
    # ``daemon/services/instance_messaging.py``) is a DIFFERENT authority
    # — it must never increment this counter and is never blocked by it.
    #
    # ``job_continue`` COMPLETED-continue is DELIBERATELY EXCLUDED — it
    # is the designed give-more-work continue flow on a successful child,
    # not a failure revive, so it neither increments nor is blocked by
    # this guard. FAILED-continue DOES count against the once-bound and
    # is refused on the second attempt with the same wording as
    # ``send_message``'s refusal (W1).
    #
    # SCOPE (fix-revive-guard-scope, 2026-09-05): single-sourced on the
    # canonical "REVIVE-ONCE GUARD (quick-win #7, scoped)" block at the
    # ``send_message`` terminal-revive call site in
    # ``daemon/tools/instance.py``. Mental model: the counter is a
    # FAILURE-revive budget — ERROR / FAILED prior consumes,
    # COMPLETED / TERMINATED are free follow-ups, and the user-API path
    # stays uncounted and unblocked. See :meth:`note_agent_tool_revive`
    # for the call-site contract.

    def get_agent_tool_revive_count(self, instance_id: str) -> int:
        """Return the cumulative agent-tool revive count for ``instance_id``.

        Contract (quick-win #7 + scope-fix 2026-09-05):
          * IN-MEMORY ONLY — no DB persistence; a daemon restart resets
            every counter to zero (accepted v1 limitation).
          * AGENT-TOOL PATH ONLY — the count is bumped exclusively by
            :meth:`note_agent_tool_revive`, invoked from the agent-tool
            revives (``send_message`` terminal-revive in
            ``daemon/tools/instance.py`` AND the FAILED branch of
            ``job_continue`` in ``daemon/tools/job_queue.py`` — both
            W1 callers). User-API revives do not touch it.
          * CUMULATIVE per child — no reset on success, completion,
            or a later terminal transition (this preserves "one revive
            per error child"; see the ACCEPTED EDGE note in the
            counter-storage block above for the rationale).

        Args:
            instance_id: The CHILD instance id (the revive target).

        Returns:
            The number of agent-tool revives already consumed for the
            child; ``0`` when none (or after a daemon restart, or when
            every prior revive was a non-consuming COMPLETED / TERMINATED
            revive).
        """
        return self._agent_tool_revive_counts.get(instance_id, 0)

    def note_agent_tool_revive(
        self,
        instance_id: str,
        prior_status: str | None = None,
    ) -> int:
        """Record an agent-tool revive grant and return the new count.

        Called from the agent-tool revive call sites at the moment a
        terminal child is about to be revived and dispatched:
          * ``send_message`` terminal-revive branch
            (``daemon/tools/instance.py``) — COMPLETED / TERMINATED /
            ERROR / FAILED targets.
          * ``job_continue`` FAILED branch
            (``daemon/tools/job_queue.py``) — FAILED targets only
            (W1; COMPLETED-continue is excluded — designed give-more-work
            flow, not a failure revive).
        The shared service-layer revive path
        (``daemon/services/instance_messaging.py``) must NEVER call
        this; user-API revives stay uncounted and unblocked.

        SCOPE (fix-revive-guard-scope, 2026-09-05): single-sourced on
        the canonical "REVIVE-ONCE GUARD (quick-win #7, scoped)" block
        at the ``send_message`` terminal-revive call site in
        ``daemon/tools/instance.py``. Mental model: the counter is a
        FAILURE-revive budget — a ``prior_status`` of ERROR / FAILED
        consumes it, COMPLETED / TERMINATED are free follow-ups, a
        burned budget refuses every later agent-tool revive, and a
        ``None`` ``prior_status`` falls back to the v1 always-consume.

        Grant-log formats (verbatim, for log-grep audits — placeholders
        shown as the f-string expressions that render them):
          * consuming: ``"[ReviveGuard] Agent-tool revive #{count} granted (consumed, prior={prior_status or 'unknown'}) for instance {instance_id[:8]}..."``
          * non-consuming: ``"[ReviveGuard] Agent-tool revive granted (non-consuming, prior={prior_status}) for instance {instance_id[:8]}... counter={current}"``

        Like the ``_pending_injections`` helpers these methods are
        synchronous and ``await``-free, relying on cooperative
        single-thread asyncio for atomicity — do not call them from a
        thread pool.

        Args:
            instance_id: The CHILD instance id being revived.
            prior_status: The child instance's terminal status at the
                moment of the revive (the ``prior_status`` returned by
                :func:`_route_send_message` in ``daemon/tools/instance.py``,
                or ``InstanceStatus.FAILED.value`` from the
                ``job_continue`` FAILED branch). When ``None`` (legacy
                call sites only) the consume-behavior is the v1
                always-consume fallback.

        Returns:
            The new cumulative consumed-count (``1`` for the first
            consuming grant, ``2`` for a second, ...). Non-consuming
            revives (COMPLETED / TERMINATED) do NOT change the counter
            and return the current value verbatim — callers MUST treat
            the return value as a count of consumed budget, not of
            grants.
        """
        # SCOPE gate — only failure-prior revives consume the budget.
        # See the SCOPE pointer above / the canonical call-site block in
        # ``daemon/tools/instance.py`` for the full semantics.
        if prior_status is not None and prior_status not in (
            InstanceStatus.ERROR.value,
            InstanceStatus.FAILED.value,
        ):
            current = self._agent_tool_revive_counts.get(instance_id, 0)
            logger.info(
                f"[ReviveGuard] Agent-tool revive granted (non-consuming, "
                f"prior={prior_status}) for instance {instance_id[:8]}... "
                f"counter={current}"
            )
            return current

        count = self._agent_tool_revive_counts.get(instance_id, 0) + 1
        self._agent_tool_revive_counts[instance_id] = count
        logger.info(
            f"[ReviveGuard] Agent-tool revive #{count} granted (consumed, "
            f"prior={prior_status or 'unknown'}) for instance "
            f"{instance_id[:8]}..."
        )
        return count

    # ------------------------------------------------------------------
    # Empty-response streak telemetry (empty-response-guard Phase 1, item 4)
    # ------------------------------------------------------------------

    def note_empty_response(self, instance_id: str, provider: str | None = None) -> int:
        """Bump the consecutive-empty streak for ``instance_id`` and WARN.

        Called from ``agent_node`` (``daemon/graph.py``) after a
        predicate-empty, tool-call-free LLM response. NON-GATING by
        contract: the return value feeds nothing, no route depends on
        it — this is Phase-2 decision telemetry only. The
        ``[LLM-EMPTY]`` WARN line is the operator grep surface.

        Synchronous, ``await``-free (cooperative single-thread asyncio
        atomicity — same as the other RAM dicts; do not call from a
        thread pool).

        Args:
            instance_id: Owning instance id.
            provider: Best-effort provider identity (base_url or model
                name from the session LLM config) for the log line.

        Returns:
            The new consecutive-empty streak count (1 for the first
            empty, 2 for the next, ...). Restarts reset to 0.
        """
        streak = self._empty_response_streaks.get(instance_id, 0) + 1
        self._empty_response_streaks[instance_id] = streak
        logger.warning(
            f"[LLM-EMPTY] provider={provider or 'unknown'} streak={streak} "
            f"instance={instance_id[:8]}..."
        )
        return streak

    def get_empty_response_streak(self, instance_id: str) -> int:
        """Return the current consecutive-empty streak (0 if unset).

        Currently consumed by tests only; Phase-2 observability will
        read this.
        """
        return self._empty_response_streaks.get(instance_id, 0)

    def reset_empty_response_streak(self, instance_id: str) -> None:
        """Clear the consecutive-empty streak (healthy output observed).

        Called from ``agent_node`` when the response carries tool_calls
        or non-empty content under the shared predicate.
        """
        self._empty_response_streaks.pop(instance_id, None)

    # ------------------------------------------------------------------
    # Context Injection Restructure — Phase 3 (B2 fix)
    # ------------------------------------------------------------------
    # ``_context_skill_results`` is the per-instance cache of the
    # LAST skill-search result, written by the messaging path on the
    # first attempt of a message and read by ``ContextSlot.assemble()``
    # inside ``agent_node`` so retries can reuse the same matched
    # skills without re-running the search (or losing them entirely,
    # which would be the B3 bug). The indirection through the manager
    # mirrors :meth:`set_injection` / :meth:`get_injection` so the
    # messaging path (which holds only the compiled graph) can hand
    # the result to the slot without a direct reference.
    #
    # Cleanup mirrors :meth:`clear_injection` — every per-instance
    # cleanup site (``_cleanup_instance_state``, the TTL sweep, the
    # cancel-graph-task done-branch) also drops the entry here.

    def set_context_skill_result(
        self,
        instance_id: str,
        result: tuple[str | None, list[str]] | None,
    ) -> None:
        """Cache the latest skill-search result for ``instance_id``.

        Stores the ``(injection_text, injected_skill_ids)`` tuple
        returned by
        :meth:`SkillInjectionService.inject_skills` (or ``None`` for
        "search ran but yielded no injection") so a retry of the
        same user message can reuse the same matched skills
        instead of re-running the search. The cache is per-message,
        overwritten on every new first-attempt injection — there is
        no list of historical results, just the latest one (B3 fix).

        Args:
            instance_id: Target instance.
            result: The tuple returned by the skill injector, or
                ``None`` for "search ran but yielded nothing". The
                caller is responsible for having awaited the search
                before calling this — the method does not run any
                new search itself.
        """
        self._context_skill_results[instance_id] = result

    def get_context_skill_result(
        self,
        instance_id: str,
    ) -> tuple[str | None, list[str]] | None:
        """Return the cached skill-search result for ``instance_id``.

        Returns the ``(injection_text, injected_skill_ids)`` tuple
        cached by :meth:`set_context_skill_result`, or ``None`` when
        no entry has been stored.

        ``None`` is ambiguous in this implementation:

        * the key was never set (search never ran), **or**
        * the key was explicitly set to ``None`` (search ran but
          yielded no injectable skills).

        Both cases are returned as ``None`` because the underlying
        ``dict.get()`` cannot distinguish them — and the B3 fix in
        ``assemble_context_messages`` treats them identically
        (re-run the search), so callers do not need to disambiguate.
        If a future caller genuinely needs the distinction, they
        should check ``instance_id in self._context_skill_results``
        directly and only fall back to ``.get()`` for the value.

        Callers that DO need to react differently to the two
        "result present" shapes (B3):

        * ``(text, ids)`` with non-empty ``ids`` → reuse directly.
        * ``(None, [])`` or ``(None, [...])`` with empty content →
          search already ran and yielded no injection; do NOT
          re-run.

        Args:
            instance_id: Target instance.

        Returns:
            The cached tuple, or ``None`` when the key is absent
            or explicitly stored as ``None``.
        """
        return self._context_skill_results.get(instance_id)

    def get_and_increment_skill_search_count(self, instance_id: str) -> int:
        """Return the current per-instance message count, then increment.

        Tracks how many user messages have been processed for
        ``instance_id`` since the last skill-search ran. The gating
        logic in :mod:`daemon.services.instance_messaging` calls this
        on every new user message: if the returned (pre-increment)
        count is below ``skill_search_interval - 1`` AND a
        cached result exists, the search is skipped and the cached
        result is reused; otherwise a fresh search runs.

        Returns the count BEFORE incrementing, so the caller can
        compare ``count < interval - 1`` directly. The first call for a
        fresh instance returns ``0`` (no messages counted yet) then
        stores ``1``.

        Reset to ``0`` by :meth:`reset_skill_search_count` whenever a
        real search runs. Cleaned up alongside ``_context_skill_results``
        in :meth:`_cleanup_instance_state`, the TTL sweep, and the
        dead-task branch.

        Args:
            instance_id: Target instance.

        Returns:
            The message count before this increment (``0`` for a
            fresh instance).
        """
        current = self._skill_search_message_counts.get(instance_id, 0)
        self._skill_search_message_counts[instance_id] = current + 1
        return current

    def reset_skill_search_count(self, instance_id: str) -> None:
        """Reset the per-instance message counter to ``0``.

        Called by the search-gating logic immediately AFTER a real
        skill search runs, so the next ``interval`` messages can
        reuse the fresh result. Idempotent and defensive — safe to
        call when no count exists yet.

        Args:
            instance_id: Target instance.
        """
        self._skill_search_message_counts[instance_id] = 0

    # ------------------------------------------------------------------
    # Explicit-load marker (Phase 4b / W1 fix)
    # ------------------------------------------------------------------
    # The explicit ``load_skill`` (``<meta>`` tag) path writes to the
    # same ``_context_skill_results`` cache that the auto-search path
    # uses. If left unchecked, the interval gate would treat an
    # explicit-load result as a valid auto-search cache hit and skip
    # the next ordinary message's search — wrong. A separate cache
    # dict would force dual-writes through ``assemble_context_messages``
    # (which reads the cache for the retry/reuse contract). A marker
    # set is the minimal correct separation: explicit-load sets it,
    # auto-search clears it, the gate consults it.

    def mark_explicit_skill_loaded(self, instance_id: str) -> None:
        """Mark that the last skill-result cache write was an explicit load.

        Called by the ``<meta>``-tag ``load_skill`` path AFTER writing to
        ``_context_skill_results``. The ``skill_search_interval`` gate
        reads :meth:`was_explicit_skill_loaded` so an explicit load does
        NOT satisfy the interval cache — the next ordinary message runs
        a fresh auto-search even if it falls within the interval window.

        Idempotent — safe to call multiple times. Cleared in the same 3
        cleanup sites alongside ``_context_skill_results`` and
        ``_skill_search_message_counts``.

        Args:
            instance_id: Target instance.
        """
        self._explicit_skill_loaded.add(instance_id)

    def clear_explicit_skill_loaded(self, instance_id: str) -> None:
        """Clear the explicit-load marker for ``instance_id``.

        Called by the auto-search path after a fresh search runs, so
        the interval cache is valid again for subsequent messages.
        Defensive — safe when the marker was never set.

        Args:
            instance_id: Target instance.
        """
        self._explicit_skill_loaded.discard(instance_id)

    def was_explicit_skill_loaded(self, instance_id: str) -> bool:
        """Return True if the last cache write was an explicit ``load_skill``.

        Consulted by the ``skill_search_interval`` gate. When True,
        the gate forces a fresh auto-search on the next ordinary
        message rather than reusing the explicit-load result.

        Args:
            instance_id: Target instance.

        Returns:
            ``True`` when :meth:`mark_explicit_skill_loaded` was the
            most recent cache writer for ``instance_id`` and the
            marker has not been cleared.
        """
        return instance_id in self._explicit_skill_loaded

    # ------------------------------------------------------------------
    # P3-WP2 wiring fix — capability gate wiring (proof-b)
    # ------------------------------------------------------------------
    # The :class:`SkillInjectionService` runs a capability pre-flight
    # BEFORE composing injected content. The four lookup callables
    # are constructed here (closure-captured dependencies) so the
    # service stays hermetic and testable. Production wires:
    #
    # * ``requirement_lookup`` — closure over ``_skill_bank_repo`` that
    #   reads ``Skill.source_skill_bank_id`` and parses the bank
    #   row's ``requirement_json`` field.
    # * ``mcp_lookup`` — closure over ``_mcp_server_repository`` that
    #   projects the SQLModel row into the ``McpLookupResult``
    #   shape the resolver expects.
    # * ``tools_allow`` — returns the current agent's effective
    #   ``tools.allow`` list (empty default when agent meta isn't
    #   loaded — the gate still works for MCP / env axes).
    # * ``env_lookup`` — snapshots ``os.environ`` at wire time
    #   (the resolver expects a dict).
    #
    # The wire method is invoked once at manager init, AFTER both
    # ``_skill_injection_service`` and ``_skill_bank_repo`` /
    # ``_mcp_server_repository`` are constructed. The lookup
    # callables are read at inject-time (lazy), so the order
    # between wire and the first inject call doesn't matter.
    # ------------------------------------------------------------------

    def _wire_skill_injection_capability_gate(self) -> None:
        """Build and install the four capability-gate lookup callables.

        Called once at manager init AFTER the surrounding repos are
        built. The injection service is updated via
        :meth:`SkillInjectionService.set_capability_gate`; each
        argument is optional — ``None`` means "leave as-is" so test
        fixtures can opt in selectively.

        Failure policy: any missing repo leaves the corresponding
        callable ``None`` (gate is a no-op for that axis). This is
        the back-compat default and matches the
        ``SkillInjectionService.set_capability_gate`` contract.
        """
        injection = getattr(self, "_skill_injection_service", None)
        if injection is None:
            return

        # ── requirement_lookup ────────────────────────────────────
        # Closure over ``_skill_bank_repo`` so we can swap the
        # engine in tests (the repo holds the engine by reference;
        # swapping the engine swaps the repo's reads).
        skill_bank_repo = getattr(self, "_skill_bank_repo", None)
        capability_resolver = None
        try:
            from daemon.services.capability_resolver import (
                CapabilityRequirement,
                capability_check,
            )
            from daemon.services.skill_injection_service import (
                SkillInjectionService as _SIS,  # noqa: F401
            )
            capability_resolver = (CapabilityRequirement, capability_check)
        except Exception:
            capability_resolver = None

        def _requirement_lookup(skill: Any) -> Any:
            """Resolve a Skill to its parsed CapabilityRequirement.

            Reads ``skill.source_skill_bank_id`` and parses the bank
            row's ``requirement_json`` (P3-WP2 wiring fix). Returns
            ``None`` when the bank lookup fails, the row has no
            ``requirement_json``, the JSON is malformed, or the
            bank repo isn't wired (test fixtures).
            """
            if skill_bank_repo is None:
                return None
            if capability_resolver is None:
                return None
            CapabilityRequirement_cls, _ = capability_resolver
            source_id = getattr(skill, "source_skill_bank_id", None)
            if not source_id:
                return None
            try:
                row = skill_bank_repo.get(source_id)
            except Exception as e:
                logger.warning(
                    f"[P3-WP2-wire] requirement_lookup bank get failed "
                    f"for source_id={source_id!r}: {e}"
                )
                return None
            if row is None:
                return None
            raw = getattr(row, "requirement_json", None)
            if not raw:
                return None
            try:
                return CapabilityRequirement_cls.from_dict(
                    json.loads(raw)
                )
            except Exception as e:
                logger.warning(
                    f"[P3-WP2-wire] requirement_json parse failed for "
                    f"row={source_id!r}: {e}"
                )
                return None

        # ── mcp_lookup ────────────────────────────────────────────
        # Closure over the MCP server repository. ``_mcp_server_repository``
        # may be missing in test fixtures; the gate falls through to
        # ``missing`` for that axis (resolver returns ``missing`` when
        # mcp_lookup is None — see capability_resolver.check_mcp_capability).
        mcp_repo = getattr(self, "_mcp_server_repository", None)

        def _mcp_lookup(capability_id: str) -> Any:
            """Resolve a capability_id to a McpLookupResult projection.

            Returns ``None`` when the repo is absent, the row doesn't
            exist, or the lookup raises (logged, swallowed). The
            resolver's McpLookupResult is the duck-typed projection;
            we project the SQLModel row into that shape so the
            resolver stays DB-agnostic.
            """
            if mcp_repo is None:
                return None
            try:
                row = mcp_repo.get_mcp_server_by_name(capability_id)
            except Exception as e:
                logger.warning(
                    f"[P3-WP2-wire] mcp_lookup failed for "
                    f"{capability_id!r}: {e}"
                )
                return None
            if row is None:
                return None
            # Project to McpLookupResult shape.
            from daemon.services.capability_resolver import McpLookupResult
            config = getattr(row, "config", None) or {}
            env_section = (
                config.get("env", {}) if isinstance(config, dict) else {}
            )
            instance_meta = (
                getattr(row, "instance_metadata", None) or {}
            )
            bound_handles = (
                instance_meta.get("bound_handles", [])
                if isinstance(instance_meta, dict)
                else []
            )
            return McpLookupResult(
                name=getattr(row, "name", capability_id),
                is_active=bool(getattr(row, "is_active", False)),
                config_env=dict(env_section) if isinstance(
                    env_section, dict
                ) else {},
                requires_secret=bool(env_section) and not all(
                    isinstance(v, str) and not v.startswith("__KMS_REF__")
                    for v in env_section.values()
                ) if env_section else False,
                bound_handle=(
                    bound_handles[0].get("handle")
                    if bound_handles
                    and isinstance(bound_handles[0], dict)
                    else None
                ),
            )

        # ── tools_allow / env_lookup ──────────────────────────────
        # ``tools_allow`` resolves the active instance's effective
        # ``tools.allow`` list. The closure accepts an ``instance_id``
        # so it can look up the right agent meta via ``get_registry``
        # (project pattern: ALL meta lookups MUST use ``get_version``
        # w/ fallback ``get_resolved`` — affects tools.allow).
        #
        # F1a wire completion (2026-10-02): the previous hand-wave
        # (``self.get_agent_meta() if hasattr(self, "get_agent_meta")
        # else None``) was dead at startup AND at base because
        # ``get_agent_meta`` does not exist on ``InstanceManager``
        # (repo-wide grep = 0 hits outside this closure). ``hasattr``
        # is always False → ``meta`` is always ``None`` → ``[]`` is
        # returned for every call. The closure therefore ALWAYS
        # returned ``[]`` regardless of meta load state — exactly the
        # same broken behavior as before the fix. The skill-injection
        # pre-flight then mis-translated ``[]`` to "every tool
        # missing" (the F1b semantics-fix flips that to "inherit
        # /default universe"), but the empty-list return was still
        # masking any chance of reading the real agent config.
        #
        # This corrected wire looks up the instance's ``agent_id``
        # via ``_instance_repository`` (the canonical source at
        # spawn time), then resolves the meta via ``get_version``
        # (with ``get_resolved`` fallback) — the same pattern every
        # other meta consumer in the codebase uses (loader.py,
        # instance.py:_apply_tool_filter, help.py:_get_allowed_tools,
        # persistence.py, etc.). Per the F1b semantic change, an
        # empty ``tools.allow`` returns ``state=present`` for every
        # tool — the empty-list fallback is now a legitimate
        # "inherit/default universe" signal, not a deny-all bug.
        def _tools_allow(instance_id: str | None = None) -> list[str]:
            """Resolve the active agent's ``tools.allow`` list.

            Looks up the instance's ``agent_id`` (via
            ``_instance_repository`` — canonical source at spawn
            time), then reads ``meta.tools.allow`` via
            ``get_registry().get_version(agent_id, ...)`` with
            ``get_resolved`` fallback. Returns ``[]`` when:

            * no ``instance_id`` is in scope (skip registry lookup),
            * the instance row has no ``agent_id`` (corrupt row),
            * the registry cannot resolve the agent id (unknown),
            * the agent meta has no ``tools`` field (no filter
              configured → all tools allowed under F1b),
            * the meta's ``tools.allow`` is None (treated as
              "no restriction" under F1b; not deny-all).

            Returns the actual ``tools.allow`` list (possibly empty)
            when the agent meta IS resolved. The F1b semantic change
            in :func:`daemon.services.capability_resolver.check_tool_capability`
            interprets an empty list as the inherit/default universe
            — so an empty list here is safe, not the F1 deny-all
            bug it would have been pre-fix.
            """
            try:
                if not instance_id:
                    return []
                instance_repo = getattr(
                    self, "_instance_repository", None
                )
                if instance_repo is None:
                    return []
                row = instance_repo.get(instance_id)
                if row is None:
                    return []
                agent_id = getattr(row, "agent_id", None)
                if not agent_id:
                    return []
                # Project pattern: ALL meta lookups MUST use
                # ``get_version`` w/ fallback ``get_resolved``
                # (registry.py header docstring).
                from .registry import get_registry
                registry = get_registry()
                meta = registry.get_version(agent_id) or registry.get_resolved(
                    agent_id
                )
                if meta is None:
                    return []
                tools_filter = getattr(meta, "tools", None)
                if tools_filter is None:
                    return []
                allow = getattr(tools_filter, "allow", None)
                if allow is None:
                    return []
                return list(allow)
            except Exception as e:
                logger.warning(
                    f"[P3-WP2-wire] tools_allow failed: {e}"
                )
                return []

        def _env_lookup() -> dict[str, str]:
            """Snapshot ``os.environ`` as a dict."""
            return dict(os.environ)

        injection.set_capability_gate(
            requirement_lookup=_requirement_lookup,
            mcp_lookup=_mcp_lookup,
            tools_allow=_tools_allow,
            env_lookup=_env_lookup,
        )

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # E4.1 — the boot-time stale/shadow skill reconciliation
    # ------------------------------------------------------------------
    # Skill-system-revival Phase 1, plan §9 E4 (open item E-7). The call
    # site is the LAST call of the skill-services init block (adjacent to
    # ``_wire_skill_injection_capability_gate()``), under the same "skill
    # repos present" guard — strictly AFTER ``run_pending_migrations()``
    # and ``_ensure_postgres_columns()``, and therefore NEVER inside the
    # one-transaction ensure list.

    def _run_skill_stale_deactivation_reconciliation(self) -> None:
        """Run E4.1's idempotent boot reconciliation (fail-soft).

        The reconciliation applies the R1/R2/R3/R5 rules, refuses every row
        whose A/B test is unresolved (no winner is ever declared), never
        hard-deletes and never re-activates. Its receipt lives in the data
        dir and doubles as the file-backed suppression store, so an
        operator's reversal is not undone by the next boot.

        Failure posture: this is a SEPARATE boot step (not inside the
        ensure list), so a fault here is contained — it logs and the boot
        continues. The safety property does not depend on this call: E4.3's
        injection-side filter excludes the stale rows independently.
        """
        skill_repo = getattr(self, "_skill_repo", None)
        ab_test_repo = getattr(self, "_skill_ab_test_repo", None)
        if skill_repo is None or ab_test_repo is None:
            return
        try:
            from daemon.services.skill_deactivation import (
                SkillStaleDeactivator,
                is_stale_deactivation_enabled,
            )

            if not is_stale_deactivation_enabled():
                logger.debug(
                    "[E4.1] skill stale-deactivation reconciliation skipped: "
                    "brake ENSEMBLE_SKILL_STALE_DEACTIVATION_ENABLED is OFF (default)"
                )
                return

            report = SkillStaleDeactivator(
                skill_repo=skill_repo,
                ab_test_repo=ab_test_repo,
            ).reconcile(dry_run=False)
        except Exception as e:  # noqa: BLE001 — a boot step must not abort boot
            logger.warning(
                f"[E4.1] skill stale-deactivation reconciliation failed "
                f"({type(e).__name__}: {e}) — boot continues; the E4.3 "
                f"injection-side filter still holds the safety property"
            )
            return
        if report.touched_count or report.refused_count:
            logger.info(
                f"[E4.1] skill stale-deactivation reconciliation: "
                f"touched={report.touched_count} "
                f"refused={report.refused_count} "
                f"receipt={report.receipt_path}"
            )

    # Question pause-requested flag (Phase 1 / question tool)
    # ------------------------------------------------------------------
    # The ``question`` tool sets this flag before returning. The
    # conditional post-tools edge in ``daemon.graph.build_instance_graph``
    # reads it on the way out of the tools node and routes to
    # ``question_pause_node``, which sets the deferred-pause marker (see
    # :attr:`_deferred_question_pause` below) and clears the flag in its
    # ``finally`` block. The actual ``pause_instance_cascade`` runs from
    # the post-graph completion path in
    # ``daemon.services.instance_messaging`` AFTER the graph task has been
    # popped (C2 torn-state fix). The dict keyed by ``instance_id`` keeps
    # each instance's flag isolated — there is no cross-instance coupling.

    def set_question_pause_requested(self, instance_id: str) -> None:
        """Mark that the ``question`` tool has requested a pause.

        Called by the ``question`` tool immediately after storing the
        pack and emitting the SSE event. Read by
        :func:`daemon.graph.create_post_tools_router` on every post-tools
        edge evaluation — the flag's value at the time of evaluation is
        what determines routing, not when the flag was set.

        Args:
            instance_id: Owning instance identifier.
        """
        self._question_pause_requested[instance_id] = True

    async def _rehydrate_question_packs_at_boot(self) -> int:
        """One-shot boot pass: restore pending question packs (§5.4).

        Mid-flight QA channel (2026-09-21). After a daemon restart the
        in-memory ``QuestionManager._packs`` store is empty while the
        durable task handle (``suspension_reason='awaiting_answer'`` +
        ``resume_target_turn_id``) survives — the asker stays PAUSED
        and answerable, but the answer endpoint would 410
        QUESTION_PACK_LOST without this pass.

        Scan shape (OQ-1 — NO index change): select ``instance_id`` from
        ``task`` where ``status='paused'`` (served by the
        ``idx_task_status_type_created`` status prefix), post-filter
        ``suspension_reason='awaiting_answer'`` in Python, then read
        each instance's ``question_pack_payload`` metadata shadow and
        hand the payloads to ``QuestionManager.rehydrate_from_payloads``
        (idempotent — only patches packs whose in-memory state is
        empty). Cost: O(paused tasks), once at boot, milliseconds.
        """
        from daemon.services.midflight_qa import (
            QUESTION_PACK_PAYLOAD_METADATA_KEY,
        )

        engine = getattr(self, "_engine", None)
        instance_repo = getattr(self, "_instance_repository", None)
        if engine is None or instance_repo is None:
            return 0

        # Index-served prefix scan: ``status='paused'`` only — the
        # idx_task_status_type_created prefix serves it; the
        # suspension_reason post-filter runs in Python (OQ-1).
        with engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT DISTINCT instance_id FROM task "
                    "WHERE status = 'paused'"
                )
            ).fetchall()
        paused_candidates = {str(r[0]) for r in rows if r[0]}
        if not paused_candidates:
            return 0

        # Python post-filter on the suspension reason (never a
        # suspension_reason SQL scan).
        paused_instances: set[str] = set()
        for iid in paused_candidates:
            try:
                handle = await asyncio.to_thread(
                    self._task_repo.find_suspended_turn_for_answer, iid
                )
            except Exception as e:  # noqa: BLE001 — per-instance best-effort
                logger.warning(
                    f"Question-pack boot rehydration: suspended-turn "
                    f"lookup failed for {iid[:8]}...: {e}"
                )
                continue
            if handle is not None:
                paused_instances.add(iid)
        if not paused_instances:
            return 0

        payloads: dict[str, dict] = {}
        for iid in paused_instances:
            try:
                payload = await asyncio.to_thread(
                    instance_repo.get_metadata_value,
                    iid,
                    QUESTION_PACK_PAYLOAD_METADATA_KEY,
                )
            except Exception as e:  # noqa: BLE001 — per-instance best-effort
                logger.warning(
                    f"Question-pack boot rehydration: pack payload read "
                    f"failed for {iid[:8]}...: {e}"
                )
                continue
            if isinstance(payload, dict):
                payloads[iid] = payload
        if not payloads:
            return 0
        return self._question_manager.rehydrate_from_payloads(payloads)

    def is_question_pause_requested(self, instance_id: str) -> bool:
        """Return True if a question-initiated pause is pending.

        Returns ``False`` (not ``None``) for unknown instance_ids so the
        caller can use the result as a boolean directly without a
        ``None`` check.

        Args:
            instance_id: Owning instance identifier.

        Returns:
            ``True`` when the flag is set; ``False`` otherwise.
        """
        return self._question_pause_requested.get(instance_id, False)

    def clear_question_pause_requested(self, instance_id: str) -> None:
        """Drop the pause-requested flag for ``instance_id``.

        Called from ``question_pause_node``'s ``finally`` block (every
        execution path — success, CancelledError, or exception) and from
        ``_cleanup_instance_state`` for terminate / release / hard-delete
        paths. Safe to call when the flag is unset.

        Args:
            instance_id: Owning instance identifier.
        """
        self._question_pause_requested.pop(instance_id, None)

    # ------------------------------------------------------------------
    # C2 fix — Deferred question pause (Solution A)
    # ------------------------------------------------------------------
    # ``question_pause_node`` runs INSIDE the graph task stored at
    # ``_graph_tasks[instance_id]``. It cannot call
    # ``pause_instance_cascade`` directly because the cascade pops the
    # task and calls ``task.cancel()`` on it — which raises
    # ``CancelledError`` at the next ``await`` inside the cascade,
    # interrupting its batched DB write (C2 torn-state bug).
    #
    # Instead, the node sets a deferred-pause marker on the manager;
    # the actual cascade runs from the post-graph completion path in
    # ``daemon.services.instance_messaging`` AFTER ``_graph_tasks`` is
    # popped, so there is no graph task to self-cancel. The DB write
    # then proceeds cleanly and the instance transitions to PAUSED.

    def set_deferred_question_pause(self, instance_id: str) -> None:
        """Mark that ``question_pause_node`` ran and a pause should be applied.

        Called from inside the graph task. The actual
        ``pause_instance_cascade`` invocation runs from the post-graph
        completion path (see ``daemon.services.instance_messaging``) via
        :meth:`pop_deferred_question_pause`. The in-graph task cannot
        call the cascade directly because ``task.cancel()`` would
        interrupt the cascade's DB transaction with ``CancelledError``
        (C2 torn-state bug).

        Args:
            instance_id: Owning instance identifier.
        """
        self._deferred_question_pause.add(instance_id)

    def has_deferred_question_pause(self, instance_id: str) -> bool:
        """Check whether ``instance_id`` has a pending deferred-pause marker.

        Unlike :meth:`pop_deferred_question_pause`, this does NOT remove the
        marker. Used by the cascade callers in
        ``daemon.services.instance_messaging`` to keep the marker alive
        across the ``pause_instance_cascade`` execution so source-side
        Task guards (Phase 1 in ``child_reports._process_child_completion_db_sync``
        and Phase 2 in ``instance_messaging._prepare_enqueued_message``)
        see the marker during the cascade's DB-commit window. Closes C1
        (marker-lifetime-doesn't-cover-cascade-execution-window).

        Pairing contract: callers MUST follow ``has`` → ``await
        pause_instance_cascade`` → ``pop_deferred_question_pause`` (in a
        ``finally``) so the marker covers the full window. The pop is
        idempotent (``set.discard``) so a redundant call is harmless.

        Args:
            instance_id: Owning instance identifier.

        Returns:
            ``True`` if a deferred-pause marker is currently set;
            ``False`` otherwise.
        """
        return instance_id in self._deferred_question_pause

    def pop_deferred_question_pause(self, instance_id: str) -> bool:
        """Pop the deferred-pause marker for ``instance_id``.

        Called from the post-graph completion path AFTER ``_graph_tasks``
        has been popped for this instance. Returns ``True`` if a marker
        was set and the caller should now invoke
        ``pause_instance_cascade``; ``False`` otherwise. Atomic check-
        and-remove so a concurrent resume / retry path observes a
        consistent view (the marker is either present for the caller or
        absent — never re-fired by a later code path that lost the
        race).

        .. note::
           Since the C1 fix (C1 marker-lifetime race), this is paired with
           :meth:`has_deferred_question_pause`: the post-graph callback
           peeks with ``has`` BEFORE awaiting the cascade and pops with
           this method AFTER the cascade's ``finally`` block, so the
           marker covers the full cascade-execution window (in-memory
           cancel + DB commit to PAUSED). The old "pop before cascade"
           ordering is gone; the new contract is "peek → cascade → pop".

        Args:
            instance_id: Owning instance identifier.

        Returns:
            ``True`` if a deferred pause was pending; ``False``
            otherwise.
        """
        if instance_id not in self._deferred_question_pause:
            return False
        self._deferred_question_pause.discard(instance_id)
        return True

    # =========================================================================
    # P2.2 Dispatch B — user-origin windows + deferred system executions.
    #
    # additive-only surface for the self-restart/self-upgrade actor tools
    # (daemon/tools/upgrade_tools.py) and the post-graph consumer in
    # daemon/services/instance_messaging.py. All mechanics live in
    # daemon/tools/upgrade_journal.py; the manager only carries the
    # in-memory markers (the journal pending_op is the durable authority).
    # =========================================================================

    def stamp_user_origin_window(
        self,
        instance_id: str,
        source: str | None,
        message_id: str | None,
    ) -> None:
        """Stamp (or CLEAR) the per-instance user-origin window (D-FA3.2).

        Called from the top of :meth:`_process_message_with_tracking` — the
        single funnel where the triggering message's source is known. A
        source passing :func:`upgrade_journal.classify_user_origin` (the
        single source of truth: exact ``"api"`` + registry-backed chat
        source_type — verdict §4) stamps
        ``{source, message_id, stamped_at, expires_at}``; any other source
        clears the window (per-turn semantics: an agent/internal-originated
        turn must never inherit an earlier turn's user authorization).

        EVERY call also records the observation in
        ``_user_origin_last_stamp`` (source + classifier detail) so the
        live gate's refusal can name the failing source value (W1
        hardening — verdict §4: a refusal that lists the rule but not the
        observed value cost a diagnostic cycle).

        Classification reads REGISTRY METADATA ONLY (``source_type`` is
        daemon-controlled, write-once, never message-supplied); every
        failure mode — unregistered id, registry unavailable, exception —
        fails CLOSED (window cleared). Cheap, in-memory, never raises.
        """
        try:
            from daemon.tools.upgrade_journal import USER_ORIGIN_WINDOW_S
        except Exception:  # pragma: no cover — defensive; module always present
            USER_ORIGIN_WINDOW_S = 60 * 60  # noqa: N816 — mirror upgrade_journal.USER_ORIGIN_WINDOW_S (60min, DF-4 hazard boundary)
        try:
            from daemon.tools import upgrade_journal as _uj

            registry = getattr(self, "source_registry", None)
            registry_get = registry.get if registry is not None else None
            is_user, detail = _uj.classify_user_origin(source, registry_get)
            now = _uj.now_iso()
            last = getattr(self, "_user_origin_last_stamp", None)
            if isinstance(last, dict):
                last[instance_id] = {
                    "source": source,
                    "message_id": message_id,
                    "stamped": is_user,
                    "detail": detail,
                    "stamped_at": now,
                }
            if is_user:
                self._user_origin_windows[instance_id] = {
                    "source": source,
                    "message_id": message_id,
                    "stamped_at": now,
                    "expires_at": _uj.iso_plus(now, USER_ORIGIN_WINDOW_S),
                }
            else:
                self._user_origin_windows.pop(instance_id, None)
        except Exception as exc:  # never break message dispatch
            logger.warning(
                "stamp_user_origin_window failed for %s: %s",
                instance_id[:8] if isinstance(instance_id, str) else instance_id,
                exc,
            )

    def _inherit_provenance_window(
        self,
        instance_id: str,
        source: str | None,
        dispatch_chain: dict[str, Any] | None = None,
    ) -> None:
        """Mint (or CLEAR) the per-instance inherited provenance window
        (agent-restart §2.4, mechanism B — system-minted inherited stamp).

        Called ONLY from the dispatch funnel (the stamp site in
        :meth:`_process_message_with_tracking`) — never from the wake-sweep
        re-stamp, never from tool code. In-memory, never raises, and leaves
        ``_user_origin_windows`` byte-identical (the upgrade factor-2 gate
        reads that store exactly as before; the restart gate reads BOTH via
        its own helper — §2.6 two-layer isolation).

        Inherit lane (N1): keys ONLY on ``internal_agent:<caller_iid>``.
        ``internal_invoke_and_wait:{parent}`` NEVER inherits (reserved; the
        motivating delegation runs on ``send_message``/``internal_agent:``).
        Every other source (``system:*``, ``agent:*``,
        ``internal_invoke_and_wait:*``, ``internal_report:*``, ``None``,
        plain ``api``/chat sources) CLEARS the inherited entry — per-turn
        semantics, fail-closed. Silent resume is the ONLY skip (the funnel
        never calls this on a silent dispatch — the original turn's entry
        stands; §2.4 residual: silent resume MUST NOT inherit, and it
        cannot — no call happens).

        Entry: ``{root_source, root_message_id, root_stamped_at, depth,
        expires_at}`` where ``expires_at = min(parent_expiry, now + 60min)``
        (monotonic decay) and depth caps at 4 (a depth-cap overflow refuses
        the mint — clears — rather than deepening an unbounded chain).

        F11 — the JOB-DELEGATION lane (additive, default-off): an
        ``agent:<caller>`` dispatch that carries the daemon-minted
        DELEGATION CHAIN may claim the named caller's window through the
        SAME arithmetic as the ``internal_agent:`` lane. The chain is a
        POINTER, not trust: the claim re-reads the caller's window and
        re-checks expiry below, and the protected gate re-checks
        independently. A chain that names an instance with no live window
        ⇒ POP (fail-closed), exactly like the legacy lane.

        CONSUMPTION SEMANTICS (documented so the shakedown does not
        re-open it): the chain is never a stored credential — every act
        re-validates the live window at claim time; the expiry decays
        monotonically (60-minute cap); the depth cap is 4; committed acts
        stay bounded by the per-act budget rail; a replay after a
        successful act is refused by the budget/window; a retry after a
        transient failure while the window is still fresh is PERMITTED (a
        literal burn would refuse legitimate retries with no security
        gain).

        SILENT-RESUME EDGE (today's semantics — documented so the
        shakedown does not re-open it as a NEW bug): a checkpoint resume
        (``silent=True``) never reaches this method at all — the funnel
        skips the whole stamp/inherit block on a silent dispatch — so a
        resumed child never mints an inherited window and the child's
        protected act refuses with ``no-user-provenance``. That is the
        pre-F11 behaviour and F11 does not change it.
        """
        try:
            prefix = "internal_agent:"
            caller_iid: str | None = None
            if isinstance(source, str) and source.startswith(prefix):
                # Legacy lane — byte-identical to today.
                caller_iid = source[len(prefix):].strip()
            elif (
                isinstance(source, str)
                and source.startswith("agent:")
                and isinstance(dispatch_chain, dict)
            ):
                # F11 job-dispatch lane: the daemon-minted chain names
                # the DELEGATING instance. The chain is honoured ONLY on
                # the ``agent:`` lane — the message lane can carry the
                # reserved key on the row without ever having passed the
                # job seam (the lane check is the second of the three
                # forgery controls).
                candidate = dispatch_chain.get("caller_instance_id")
                if isinstance(candidate, str):
                    caller_iid = candidate.strip()
            if not caller_iid:
                # Non-inheriting dispatch — per-turn clear (fail-closed).
                # ONE pop path covers both the non-matching source and
                # the empty/malformed caller (the empty-``caller_iid``
                # check is kept).
                self._inherited_provenance_windows.pop(instance_id, None)
                return
            from daemon.tools import upgrade_journal as _uj

            now = _uj.now_iso()
            now_dt = _uj.parse_iso_utc(now)
            if now_dt is None:  # pragma: no cover — now_iso is always parseable
                self._inherited_provenance_windows.pop(instance_id, None)
                return
            ttl_expiry = _uj.parse_iso_utc(_uj.iso_plus(now, PROVENANCE_TTL_S))
            # Claim: the caller's DIRECT window (live at claim time) …
            direct = self._user_origin_windows.get(caller_iid)
            inherited = self._inherited_provenance_windows.get(caller_iid)
            parent: dict | None = None
            depth = 1
            if isinstance(direct, dict):
                exp = _uj.parse_iso_utc(direct.get("expires_at"))
                if exp is not None and exp >= now_dt:
                    parent = {
                        "root_source": direct.get("source"),
                        "root_message_id": direct.get("message_id"),
                        "root_stamped_at": direct.get("stamped_at"),
                        "depth": 0,
                        "expires_at": direct.get("expires_at"),
                    }
            if parent is None and isinstance(inherited, dict):
                exp = _uj.parse_iso_utc(inherited.get("expires_at"))
                if exp is not None and exp >= now_dt:
                    parent = dict(inherited)
                    depth = int(inherited.get("depth") or 0) + 1
            if parent is None:
                # No live caller authorization at claim time — clear
                # (fail-closed; §2.2 verdict: the delegation cannot pass).
                self._inherited_provenance_windows.pop(instance_id, None)
                return
            if depth > _INHERITED_PROVENANCE_MAX_DEPTH:
                # Depth cap — refuse the mint (clear), never deepen past 4.
                self._inherited_provenance_windows.pop(instance_id, None)
                return
            # Monotonic decay: expires_at = min(parent_expiry, now + TTL).
            parent_exp = _uj.parse_iso_utc(parent.get("expires_at"))
            final_exp = parent_exp if (
                parent_exp is not None and parent_exp < ttl_expiry
            ) else ttl_expiry
            self._inherited_provenance_windows[instance_id] = {
                "root_source": parent.get("root_source"),
                "root_message_id": parent.get("root_message_id"),
                "root_stamped_at": parent.get("root_stamped_at"),
                "depth": depth,
                "expires_at": fmt_iso(final_exp),
            }
        except Exception as exc:  # never break message dispatch
            logger.warning(
                "_inherit_provenance_window failed for %s: %s",
                instance_id[:8] if isinstance(instance_id, str) else instance_id,
                exc,
            )
            try:
                self._inherited_provenance_windows.pop(instance_id, None)
            except Exception:  # pragma: no cover — defensive
                logger.debug(
                    "_inherit_provenance_window: fail-closed pop also "
                    "failed for %s (entry left as-is; fail-closed "
                    "consumers treat unknown-shape entries as invalid)",
                    instance_id[:8] if isinstance(instance_id, str) else instance_id,
                )

    def set_settings_service(self, service: Any) -> None:
        """Wire the runtime ``SettingsService`` onto the manager
        (agent-restart §5.2 access seam; hygiene fold — a real setter
        instead of the api lifespan reaching into the attribute). Called
        once at lifespan wiring with the SAME single-engine service the
        settings router holds; the restart arm path reads it via the
        attribute (``manager._settings_service``) — degrade-to-empty on
        unwired seams."""
        self._settings_service = service
        if hasattr(self, "_decision_kill_resolver") and self._decision_kill_resolver is not None:
            if hasattr(service, "register_override_changed_callback"):
                # A1: narrow the D2 poison-clear to the DECISION namespace.
                # The settings service keys live in ``MANAGED_KEYS``
                # (daemon/services/settings_service.py); every decision key
                # is ``decision_``-prefixed — ``GLOBAL_ENABLED_KEY`` =
                # ``"decision_global_enabled"`` (daemon/services/decision/
                # config.py:125, kill.py:105) and the per-seam keys built by
                # ``seam_enabled_key`` / ``seam_stage_key`` =
                # ``decision_seam_<flat>_{enabled,stage}``. A non-decision
                # settings write must NOT clear the write-failure poison
                # (fail-closed is preserved: the resolver still reports OFF
                # while the poison stands).
                service.register_override_changed_callback(
                    lambda key: (
                        self._decision_kill_resolver.invalidate(None)
                        if isinstance(key, str) and key.startswith("decision_")
                        else None
                    )
                )
        # BACKGROUND admission THRESHOLD (bg-claim-gate-parity,
        # 2026-12-08) — wire the runtime settings service + the pool
        # provider into the bound module, so the claim path's admission
        # bound resolves through the settings SSOT (DB > env > default)
        # and takes effect on the next claim WITHOUT a daemon restart
        # (the module's cache is invalidated by the settings WRITE
        # path).
        #
        # DEFENSIVE: a test-double manager (or a service double without
        # the registration seam) must NEVER break the boot wiring — the
        # whole block is wrapped, and a failure degrades to the module's
        # strict registry default (background work waits).
        try:
            from daemon.services import background_admission

            background_admission.configure(
                settings_service=service,
                pool_provider=lambda: (
                    self.config.limits.worker_pool_size
                    + self.config.limits.chat_worker_pool_size
                ),
            )
        except Exception as exc:  # noqa: BLE001 — defensive wiring
            logger.warning(
                "[BackgroundAdmission] boot wiring failed (%s) — the "
                "admission bound falls back to the strict registry default",
                type(exc).__name__,
            )

        # Peak-hours gate (bg-queue-peak-gate, 2026-12-10) — wire the
        # project repository provider into the peak_hours module so the
        # system_background_queue pull gate resolves the window from the
        # system-default project's metadata SSOT.
        #
        # DEFENSIVE: a test-double manager (or a service double without
        # the registration seam) must NEVER break the boot wiring — the
        # whole block is wrapped, and a failure degrades to "peak gate
        # inert" (always eligible).
        try:
            from daemon.services import peak_hours

            peak_hours.configure(
                project_repository_provider=lambda: self._project_repository
            )
        except Exception as exc:  # noqa: BLE001 — defensive wiring
            logger.warning(
                "[PeakHours] boot wiring failed (%s) — peak gate inert "
                "(always eligible)",
                type(exc).__name__,
            )

    def set_pending_system_execution(self, instance_id: str, spec: dict) -> None:
        """Arm the post-turn executor trigger marker (D-FA1.4). Called by the
        actor tools at arm time; consumed by
        :meth:`drain_pending_system_execution` at exact turn-end."""
        self._pending_system_executions[instance_id] = dict(spec)

    def set_upgrade_journal_sweep(self, sweep: Any) -> None:
        """Wire the ``UpgradeJournalSweepService`` (v0.15.3 P1 Item 4) so the
        drain seam can enqueue armed executors for exit observation. The
        drain reads the attribute defensively (``getattr`` + try/except) —
        an unwired service (unit seams, partial boot) degrades to "no reaper
        enqueue", never to a drain failure."""
        self._upgrade_journal_sweep = sweep

    def _journal_executor_orphaned(
        self, install_dir: Path, kind: str, run_id: str
    ) -> None:
        """Best-effort ``executor_orphaned`` journal append (R-M5-2 / v0.15.3
        P1 Item 1 pre-spawn guard): the drain reached the spawn seam but no
        matching durable pending_op exists (absent, or a different run_id —
        M-2 binding) — the child would carry no journal record of its own
        and be unverifiable, so it is NOT spawned. Emit-NOTHING observability
        class (NOT in ``_TERMINAL_EVENTS``); only the EXPECTED torn-journal /
        I/O failure modes are swallowed here so the drain path can stay
        never-raises — genuine faults propagate to the outer drain's
        context-rich handler."""
        try:
            from daemon.tools import upgrade_journal as _uj

            _uj.journal_history_append(
                install_dir,
                "executor_orphaned",
                f"drain refused spawn: no matching durable pending_op for "
                f"kind={kind} "
                f"run_id={run_id} install_dir={install_dir} "
                "(reason=executor-orphaned)",
            )
        except (OSError, _uj.JournalTorn) as exc:
            logger.warning(
                "[system-execution] executor_orphaned journal write failed "
                "(refusal stands, nothing spawned): %s",
                exc,
            )

    async def drain_pending_system_execution(self, instance_id: str) -> bool:
        """Pop the marker and fire the daemonized executor (post-graph path).

        Mirrors the C2-safe deferred pattern: runs OUTSIDE the task identity
        guard (the caller is the post-graph completion path after
        ``_graph_tasks`` popped; the caller wraps this in ``asyncio.shield``).
        One shot per armed op:

        * restart → daemonized ``restart.sh`` (adopts the tool-acquired
          pipeline lock; SINGLE-TERM stop + detached launcher re-exec +
          /livez gate; closes the txn + pending_op itself);
        * promote  → release the arm-time lock (the handoff — promote.sh
          re-acquires it at its own preflight), then daemonized
          ``promote.sh``; the pending_op closes via lazy reconcile once the
          promote's terminal event lands in the journal. A 3-factor-verified
          live arm additionally carries the F2 attestation
          (``--f2-verified-closed`` argv flag + ``ENSEMBLE_UPGRADE_LIVE`` /
          ``F2_VERIFIED_NOTE`` env extras — v0.15.3 P1 Item 1); unverified
          arms spawn byte-identically to pre-v0.15.3.

        Never raises — a spawn failure is logged as a warning and the
        marker is still consumed (no halt journal event is written here;
        the journal pending_op remains the durable fallback for the
        boot sweep). If the durable pending_op is MISSING at the spawn
        seam — or present with a DIFFERENT run_id than the marker (M-2
        binding: a newer arm superseded the stale marker) — the spawn
        is refused and an ``executor_orphaned`` journal event records
        it (R-M5-2 guard).
        """
        spec = self._pending_system_executions.pop(instance_id, None)
        if spec is None:
            return False
        try:
            from daemon.tools import upgrade_journal as _uj

            kind = str(spec.get("kind", ""))
            install_dir = Path(str(spec.get("install_dir", "")))
            scripts_dir = Path(str(spec.get("scripts_dir", "")))
            run_id = str(spec.get("run_id", ""))
            env = str(spec.get("env", ""))
            argv: list[str] = []
            extra_env: dict[str, str] = {}
            if install_dir:
                extra_env["INSTALL_DIR"] = str(install_dir)
            if spec.get("port"):
                extra_env["PORT"] = str(spec["port"])

            # v0.15.3 P1 Item 1: read the pending_op BEFORE the spawn — the
            # loaded record feeds BOTH the verified-arm argv/env gate below
            # AND the post-spawn owner stamp (one read, two consumers).
            # read_pending_op never raises (torn/absent → None).
            op = _uj.read_pending_op(install_dir)

            if kind == "restart":
                argv = [
                    "bash", str(scripts_dir / "restart.sh"), env,
                    "--run-id", run_id,
                ]
                if spec.get("reason"):
                    argv += ["--reason", str(spec["reason"])]
                # agent-restart §3.4 (C-1/F-3): the ONLY sanctioned
                # attestation lane for the restart executor. The arm path
                # stamps ``spec["provenance_ok"] = True`` POST-GATE (the
                # marker ⇒ gate-passed invariant); the drain mints
                # ``ENSEMBLE_RESTART_LIVE=1`` IFF the marker is present —
                # absent ⇒ nothing is minted and restart.sh's
                # ``require_live_guard_restart`` exits 78 fail-closed
                # (daemon death between arm and drain ⇒ the op is closed
                # ``restart_abandoned`` by the boot lane, never executed).
                # Deliberately disjoint from ``ENSEMBLE_UPGRADE_LIVE``
                # (§3.4 — the two vars stay disjoint forever; T0c).
                if spec.get("provenance_ok"):
                    extra_env["ENSEMBLE_RESTART_LIVE"] = "1"
            elif kind == "promote":
                # Handoff: promote.sh acquires the lock itself at preflight;
                # releasing here keeps exactly one lock holder at a time.
                _uj.lock_release(install_dir)
                argv = [
                    "bash", str(scripts_dir / "promote.sh"), env,
                    "--version", str(spec.get("target", "")),
                ]
                # T6.6/D6-5 (promote-preflight-hang phase 6): EVERY promote
                # arm carries the mixed-generation watchdog token — the
                # explicit-extra merge (per-call-site, never ambient) sets
                # it here; the allowlist entry in upgrade_journal is the
                # belt. promote.sh refuses loudly when the token is present
                # but the phase-2 preflight watchdog is not armed in its
                # scripts tree (new daemon + half-synced scripts).
                extra_env["ENSEMBLE_PROMOTE_WATCHDOG"] = "1"
                # v0.15.3 P1 Item 1 (user ratification 2026-09-26): a
                # 3-factor-verified live arm carries its F2 attestation to
                # the gate. Explicit gate — the UNVERIFIED path below is
                # byte-identical to pre-v0.15.3 (no flag, no env extras →
                # the child hits require_live_guard and exits 78, now
                # journaled by the reaper). EXECUTOR_ENV_ALLOWLIST is NOT
                # widened for verified-arm passthrough: the extras ride
                # the executor_env explicit-extra merge, which is
                # per-call-site and never ambient. (r-f82e fix cycle 1
                # added XDG_RUNTIME_DIR / DBUS_SESSION_BUS_ADDRESS /
                # DBUS_SYSTEM_BUS_ADDRESS to the allowlist for bus
                # discovery on session-env Linux hosts — non-secret
                # F2-fence-neutral; ENSEMBLE_UPGRADE_LIVE is not in the
                # ALLOWLIST (ambient stays stripped). When THIS gate fires
                # (verified arm) the extras DO forward it via the
                # explicit-extra merge below — Option D threads the merged
                # dict into the transient unit verbatim via --setenv
                # (ruling R3); the unverified path forwards nothing.)
                if _uj.is_verified_arm(op):
                    argv_ext, env_ext = _uj._verified_arm_extras(op)
                    argv = argv + argv_ext
                    extra_env.update(env_ext)
                elif _uj.is_empress_arm(op):
                    # The SIBLING branch (2026-12-26, the Empress_Love
                    # lane, Part 3): the operator-set flag basis carries
                    # the script's EXISTING honest attestation lane
                    # (``--operator-attested``) plus the SEPARATE,
                    # still-required ``ENSEMBLE_UPGRADE_LIVE=1`` factor.
                    # NEVER ``--f2-verified-closed`` on a nonce-less arm:
                    # that flag would stamp ``f2_verified_closed:true``
                    # into the journal — a fabrication. The verified
                    # branch above is untouched (its helpers are frozen
                    # and truth-table-pinned).
                    argv_ext, env_ext = _uj._attested_arm_extras(op)
                    argv = argv + argv_ext
                    extra_env.update(env_ext)
                # BLOCKER-1 (2026-11-10): the DEMO lane's confirm gate
                # (scripts/upgrade/lib.sh require_demo_guard) needs
                # ENSEMBLE_INSTALL_DEMO=1, and the executor strips confirm
                # vars from the ambient environment — so a daemon-armed DEMO
                # promote would ALWAYS exit 78 and the daemon's own demo lane
                # would be dead. The LIVE lane solves this the sanctioned
                # way (the explicit-extra merge above); this is its DEMO
                # counterpart: the var rides the per-call-site extra_env
                # merge (threaded into the transient unit via --setenv),
                # NEVER the allowlist/prefix path.
                #
                # SCOPED (fail-closed): minted ONLY when the arm's target is
                # demo AND the arm's install dir provably IS the demo
                # install (the candidates lib.sh resolves). live / sandbox /
                # dev / unknown targets — and a demo target pointing at a
                # non-demo dir — are NOT forwarded: the executor then hits
                # the gate and refuses loudly, exactly like the unverified
                # live path.
                extra_env.update(_uj.demo_arm_extras(env, install_dir))
            else:
                logger.warning(
                    "drain_pending_system_execution: unknown kind=%r for %s",
                    kind, instance_id[:8],
                )
                return False

            if op is None or op.run_id != run_id:
                # R-M5-2 pre-spawn guard (v0.15.3 P1 Item 1) + M-2 run_id
                # binding: the drain reached the spawn seam but the durable
                # pending_op either is gone (torn/lost journal write) or no
                # longer describes THIS marker's run (a newer arm superseded
                # the stale marker). A child the durable journal does not
                # vouch for — no record, or a different run_id — is
                # unverifiable and must never spawn, and never ride a newer
                # op's verified-arm attestation. Refuse loudly instead; the
                # marker stays consumed (one shot per armed op) and the
                # operator investigates via upgrade.log + journal history.
                # Mirrors the post-spawn owner stamp below, which likewise
                # only touches an op whose run_id matches.
                self._journal_executor_orphaned(install_dir, kind, run_id)
                return False

            # D2-8/D2-9 (promote-preflight-hang phase 2): the promote
            # executor unit carries the L3 outer bound, DERIVED at arm
            # time (max(1200, PROMOTE_TOTAL_DEADLINE_S + SOAK_S + 120) —
            # 1320 s at the defaults), strictly above the shell's own
            # 900 s ceremony deadline so systemd fires only when the
            # shell's deadline machinery itself is wedged. KIND-SCOPED:
            # restart arms carry NO RuntimeMaxSec (a shared bound would
            # kill a legitimate restart ceremony with the promote's
            # budget — the restart path is excluded from the watchdog by
            # commission ruling).
            _promote_unit_props: list[str] | None = None
            if kind != "restart":
                _promote_unit_props = [
                    f"RuntimeMaxSec={_uj.derived_runtime_max_sec()}"
                ]
                # D3-D (Wave 5 §2.4, ``--collect`` caveat): optional
                # terminal-status retention for FAILED transient units —
                # version-gated (systemd ≥252) and degrade-safe; the
                # reaper's journal-truth fallback works regardless.
                _collect_mode = _uj.collect_mode_property_or_none()
                if _collect_mode is not None:
                    _promote_unit_props.append(_collect_mode)

            # D3-E3 (self-service-promote Wave 5, §2.4): persist the
            # arm-lane UNIT identity into the durable pending_op BEFORE
            # the spawn seam returns. The stamper closure mutates the SAME
            # in-memory op the post-spawn owner update below continues to
            # build on (one object, two sequential writes — the identity
            # fields survive the second write by construction), and is
            # invoked INSIDE spawn_executor immediately after the client
            # Popen succeeds — strictly before the function returns, so a
            # daemon death during the fast-fail window still leaves the
            # durable record (the reaper queue itself is in-memory only).
            def _stamp_executor_identity(unit: str, bus: str) -> None:
                if op is not None and op.run_id == run_id:
                    op.executor_unit = unit
                    op.executor_unit_bus = bus
                    op.executor_started_at = _uj.now_iso()
                    # owner_pid is the systemd-run --wait CLIENT (a cgroup
                    # child of ensemble-main that dies with it) — NOT the
                    # payload. The reaper watches the client but
                    # classifies via the unit (§1.5 asymmetry).
                    op.owner_pid_kind = "client"
                    _uj.write_pending_op(install_dir, op)
                else:
                    # T5 (tidier fold, 2026-11-20): never silently drop —
                    # a state seam that swallows a mismatch hides exactly
                    # the corrupted-op shape tonight's arc began with.
                    # The spawn continues (best-effort contract); the
                    # sweep falls back to the run_id+prefix derivation.
                    logger.warning(
                        "[system-execution] executor identity stamp "
                        "SKIPPED — pending_op no longer matches the run "
                        "(run_id=%s; op=%s): unit=%s bus=%s NOT "
                        "persisted; classification falls back to "
                        "run_id+prefix",
                        run_id,
                        (f"run_id={op.run_id}" if op is not None else "None"),
                        unit, bus,
                    )

            child_pid, _spawn_mode_note = _uj.spawn_executor(
                argv, install_dir, extra_env, run_id=run_id,
                # agent-restart §3.3 (V-7 / A-5): transient unit names are
                # kind-scoped — ``ensemble-restart-<run_id>`` for restart
                # executors, ``ensemble-upgrade-<run_id>`` (the default
                # promote prefix) otherwise. The prefix is a named
                # constant threaded through every UNIT_NAME site.
                unit_prefix=(
                    _uj.UNIT_NAME_PREFIX_RESTART
                    if kind == "restart"
                    else _uj.UNIT_NAME_PREFIX
                ),
                unit_properties=_promote_unit_props,
                # (self-service-promote lane marker — scoped source-gc
                # sanction, cycle-3; see test_source_gc_repository)
                identity_stamper=_stamp_executor_identity,
            )
            # Option D (Stage-2.2a): log the ACTUAL spawn mode — the
            # transient-service unit name when the service branch fired,
            # the legacy text otherwise (mode notes carry the branch
            # detail: in-flight / fast-exit / journal-truth). The note is
            # computed inside spawn_executor from the SAME detection
            # result, so we consume it directly (no second detection
            # here). Under Option D the payload runs INSIDE a transient
            # systemd unit (neither our pgid nor our cgroup); the logged
            # pid is the systemd-run --wait CLIENT, which the reaper's
            # waitpid observes to the UNIT's exit.
            logger.info(
                "[system-execution] fired %s executor run_id=%s pid=%s %s",
                kind, run_id, child_pid, _spawn_mode_note,
            )
            # v0.15.3 P1 Item 2: UNCONDITIONAL reaper enqueue — every armed
            # executor is observed to its exit by the sweep-service worker
            # (an UNVERIFIED arm's exit-78 is exactly the observability this
            # exists for; no is_verified_arm gate here). Best-effort: the
            # never-raises contract below holds — an enqueue failure (no
            # sweep wired, queue error) logs a warning and the arm's journal
            # pending_op remains the durable fallback.
            sweep = getattr(self, "_upgrade_journal_sweep", None)
            if sweep is not None:
                # (self-service-promote lane marker — scoped source-gc
                # sanction, cycle-3; see test_source_gc_repository)
                # Review-fix M2 (2026-11-20): the reaper's unit identity
                # is derived from the ACTUAL spawn outcome, never from
                # `kind` alone. On a LEGACY spawn (non-systemd/launchd
                # host — the detector refused the service branch) NO unit
                # exists: unit_name stays EMPTY so the sweep classifier
                # takes the legacy no-unit path (invariant (b)) and the
                # host class still reaches a TERMINAL executor_exit —
                # pre-fix, a kind-derived name made the classifier probe
                # a nonexistent unit until the poll cap, degrading to
                # executor_liveness_unverifiable and never closing the
                # restart arm (the 2026-10-31 livelock class, returned on
                # that host class). Service branch: the stamper's
                # persisted identity wins; a failed best-effort stamper
                # falls back to the kind-scoped prefix derivation (the
                # run_id+prefix name the sweep already knows).
                if _uj.spawn_mode_note_is_service(_spawn_mode_note):
                    _reaper_unit = (
                        op.executor_unit
                        if op is not None and op.run_id == run_id
                        and op.executor_unit
                        else (
                            f"{_uj.UNIT_NAME_PREFIX_RESTART}{run_id}"
                            if kind == "restart"
                            else f"{_uj.UNIT_NAME_PREFIX}{run_id}"
                        )
                    )
                else:
                    _reaper_unit = ""
                try:
                    sweep.enqueue_reaper(
                        child_pid,
                        [str(a) for a in argv],
                        install_dir,
                        run_id,
                        # (self-service-promote lane marker — scoped
                        # source-gc sanction, cycle-3)
                        # D3-E1/E2: the reaper classifies via the UNIT —
                        # the name is derived from the SAME kind-scoped
                        # prefix the spawn used (the unit identity was
                        # already persisted to pending_op by the stamper
                        # above; this threads it to the in-memory job).
                        unit_name=_reaper_unit,
                        unit_bus=(
                            op.executor_unit_bus
                            if op is not None and op.run_id == run_id
                            and _reaper_unit
                            else ""
                        ),
                    )
                except Exception as exc:
                    logger.warning(
                        "[system-execution] reaper enqueue failed for "
                        "pid=%s run_id=%s: %s — exit will not be observed "
                        "(journal pending_op remains)",
                        child_pid, run_id, exc,
                    )
            # Record the executor identity in the journal pending_op
            # (advisory owner info; the op itself is already durable).
            try:
                if op is not None and op.run_id == run_id:
                    op.owner_pid = child_pid
                    op.owner_kind = "executor"
                    op.trigger = "post-turn-callback"
                    # (self-service-promote lane marker — scoped source-gc
                    # sanction, cycle-3; see test_source_gc_repository)
                    # D3-E3: on the LEGACY branch (no unit identity — the
                    # stamper never fired) owner_pid IS the payload shell.
                    if not op.owner_pid_kind:
                        op.owner_pid_kind = "payload"
                    _uj.write_pending_op(install_dir, op)
            except Exception as exc:
                logger.warning(
                    "[system-execution] pending_op owner update failed: %s", exc
                )
            return True
        except _uj.ExecutorSystemdUnavailable as exc:
            # Option D loud refusal (ruling R6, architecture-recommendation.md
            # §5.3 :115): the host is unit-managed but the transient executor
            # unit could not be started. spawn_executor has ALREADY journaled
            # the ``refusal`` event carrying reason=executor-systemd-unavailable
            # (which reconcile_pending_op treats as terminal — the armed op
            # closes as refused and the wake sweep notifies the arming
            # instance). There is deliberately NO legacy setsid fallback
            # here: a silent fallback would re-open the kill class this
            # commission exists to close. The marker stays consumed (one
            # shot per armed op); the pending_op is already closed as
            # refused by the journal write inside the spawn seam.
            logger.warning(
                "[system-execution] LOUD REFUSAL — executor systemd transient "
                "unit unavailable for run_id=%s (%s): %s — nothing spawned, "
                "NO legacy fallback (kill-class guard); journal token "
                "executor-systemd-unavailable recorded",
                run_id, kind, exc,
            )
            return False
        except Exception as exc:
            logger.warning(
                "[system-execution] drain failed for %s: %s — the journal "
                "pending_op remains (boot-sweep fallback)",
                instance_id[:8], exc,
            )
            return False

    # =========================================================================
    # Watchover accessors (Phase 1 — core graph interception).
    #
    # Watchover inserts a ``watchover_check`` node between ``agent`` and
    # ``tools``. The per-instance enabled flag is read from the instance's
    # ``instance_metadata`` JSONB (``watchover_enabled`` key); the deferred
    # termination marker uses the same C2-safe pattern as
    # ``_deferred_question_pause`` — the graph node sets the marker, the
    # cascade runs from the post-graph completion path.
    # =========================================================================

    def is_watchover_enabled(self, instance_id: str) -> bool:
        """Check ``instance_metadata`` JSONB for the ``watchover_enabled`` flag.

        Returns ``False`` if the instance is unknown, the metadata is
        missing, or the flag is absent — so unwatched instances are
        zero-cost on the hot path (the caller already short-circuits via
        the global ``WATCHOVER_ENABLED`` kill-switch before reaching here).

        Args:
            instance_id: Owning instance identifier.

        Returns:
            ``True`` only when the instance has
            ``instance_metadata["watchover_enabled"] == True``.
        """
        try:
            instance = self._instance_repository.get(instance_id)
            if instance is None or not instance.instance_metadata:
                return False
            return bool(instance.instance_metadata.get("watchover_enabled", False))
        except Exception as exc:
            # M3: surface programming errors instead of silently swallowing.
            # The broad ``except Exception`` is kept (this is a hot-path
            # method that must not raise), but the warning makes genuine
            # bugs visible — a swallowed ``AttributeError`` from a model
            # schema change used to disappear without a trace.
            logger.warning(
                f"is_watchover_enabled failed for {instance_id[:8]}...: "
                f"{type(exc).__name__}: {exc}",
                exc_info=True,
            )
            return False

    def set_metadata_many(
        self, instance_id: str, updates: dict[str, Any]
    ) -> "Instance | None":
        """Thin delegator to :meth:`InstanceRepository.set_metadata_many`.

        Atomically writes multiple ``instance_metadata`` keys in ONE
        SQL statement (single UPDATE with a nested ``jsonb_set`` /
        ``json_set`` chain). Prevents torn-state on partial crash or
        concurrent read mid-activation. See the repository method for
        the dialect-aware implementation.

        Args:
            instance_id: Owning instance identifier.
            updates: Mapping of top-level JSON key to JSON-serialisable
                value. Must be non-empty.

        Returns:
            The refreshed enriched ``Instance``, or ``None`` if the
            instance does not exist.
        """
        return self._instance_repository.set_metadata_many(instance_id, updates)

    def enable_watchover(
        self,
        instance_id: str,
        *,
        requirement: str | None = None,
        context: str | None = None,
        refresh_interval: int | None = None,
    ) -> "Instance | None":
        """Atomically enable watchover for ``instance_id``.

        Phase 3 (T3.3) + Phase 5 (T5.4). Writes the full watchover config
        in a SINGLE atomic ``set_metadata_many`` call so a crash mid-write
        cannot leave the instance half-configured (e.g. enabled=True but
        context still empty). Defaults ``denial_count`` to 0; tolerates
        ``None`` ``context`` / ``requirement``.

        Phase 5 (T5.4) additions — context freshness tracking:

          * ``watchover_context_turn``: 0 — the per-check turn counter,
            reset to 0 at activation so the first watchover check sees a
            fresh context (the context was just built).
          * ``watchover_context_refresh_interval``: ``refresh_interval``
            or the ``WATCHOVER_CONTEXT_REFRESH_INTERVAL`` env var or 20
            (every 20 checks). The watchover check node reads this to
            decide when the context snapshot is stale and needs a
            lightweight refresh (Open Question #2 — default 20 so the
            expensive LLM-built guardrail persists across many turns;
            refreshing every 20 checks (not every 1) lets the builder
            context survive while still catching truly stale contexts).

        The keys set are:

        * ``watchover_enabled``: True
        * ``watchover_context``: ``context`` (may be ``None``)
        * ``watchover_requirement``: ``requirement`` (may be ``None``)
        * ``watchover_context_turn``: 0 (T5.4)
        * ``watchover_context_refresh_interval``: N (T5.4, default 20)

        Args:
            instance_id: Owning instance identifier.
            requirement: User-supplied requirement string the watcher
                uses as the Allow/Deny prompt. Optional — may be ``None``.
            context: The constructed ``watchover_context`` (compaction
                summary or raw-tail fallback). Optional — may be ``None``.
            refresh_interval: How many watchover checks may elapse
                before the context snapshot is considered stale and
                refreshed (T5.4). Defaults to the
                ``WATCHOVER_CONTEXT_REFRESH_INTERVAL`` env var, or 20
                (every 20 checks) when unset. With the LLM builder the
                guardrail is expensive to rebuild, so the default lets
                it survive many turns; C1 fix moved it from 1 to 20.

        Returns:
            The refreshed enriched ``Instance``, or ``None`` if the
            instance does not exist.
        """
        # T5.4 — resolve the refresh interval. Explicit kwarg wins,
        # then env var, then default 20 (every 20 checks). Floor at 1.
        # C1 fix: was 1 (every check) — caused the LLM-built guardrail
        # to be replaced by raw-tail after a single check, defeating
        # the builder. 20 lets the expensive builder context survive
        # while still catching truly stale contexts.
        import os

        if refresh_interval is None:
            env_val = os.environ.get("WATCHOVER_CONTEXT_REFRESH_INTERVAL")
            if env_val is not None:
                try:
                    refresh_interval = int(env_val)
                except ValueError:
                    refresh_interval = 20
            else:
                refresh_interval = 20
        if refresh_interval < 1:
            refresh_interval = 1

        updates: dict[str, Any] = {
            "watchover_enabled": True,
            # watchover_denial_count is NOT persisted here — the live
            # runtime counter lives in LangGraph state
            # (state["watchover_denial_count"]); instance_metadata copy
            # was dead code. The InstanceInfo API field still reads
            # from LangGraph state for the frontend.
            # T5.4 — context freshness tracking keys.
            "watchover_context_turn": 0,
            "watchover_context_refresh_interval": refresh_interval,
        }
        if context is not None:
            updates["watchover_context"] = context
        if requirement is not None:
            updates["watchover_requirement"] = requirement
        return self.set_metadata_many(instance_id, updates)

    def disable_watchover(self, instance_id: str) -> "Instance | None":
        """Atomically disable watchover for ``instance_id``.

        Phase 3 (T3.3). Clears ``watchover_enabled`` only — the existing
        ``watchover_context`` / ``watchover_requirement`` are kept for
        audit so an operator can see what the watcher was guarding.

        Args:
            instance_id: Owning instance identifier.

        Returns:
            The refreshed enriched ``Instance``, or ``None`` if the
            instance does not exist.
        """
        return self.set_metadata_many(
            instance_id, {"watchover_enabled": False}
        )

    def get_watchover_context(self, instance_id: str) -> str | None:
        """Read the ``watchover_context`` key from ``instance_metadata``.

        Phase 3 (T3.3). Defensive read — returns ``None`` when the
        instance is missing, the metadata dict is missing/empty, or the
        key is absent. Never raises on a transient repository error
        (returns ``None`` and logs at debug).

        Args:
            instance_id: Owning instance identifier.

        Returns:
            The stored context string, or ``None``.
        """
        try:
            instance = self._instance_repository.get(instance_id)
            if instance is None or not instance.instance_metadata:
                return None
            value = instance.instance_metadata.get("watchover_context")
            if value is None:
                return None
            return str(value)
        except Exception:
            logger.debug(
                "get_watchover_context(%s): repo error; returning None",
                instance_id,
                exc_info=True,
            )
            return None

    def has_live_graph_task(self, instance_id: str) -> bool:
        """Return ``True`` when a live (not-done) LangGraph task exists.

        Dispatch-lane stranding fix (feature/fix-question-resume-stuck,
        2026-09-14 — DEFECT A defensive seam). ``status == "running"`` is
        only a valid signal for the RAM-FIFO injection lane when a live
        graph consumer exists to drain ``_pending_injections``. A
        spawn-created child that was cascade-paused and cascade-resumed
        WITHOUT ever being dispatched reads ``status="running"`` while
        having NO graph (zero task/message/checkpoint rows) — the
        pre-fix injection lane silently stranded such dispatches in
        memory forever (incident 2026-09-14: leader send_message →
        "[Injection] Appended pending message ... queue_depth=1" with no
        graph to ever drain it → tree wedged at WAITING_CHILDREN).

        The four injection-lane consumers (``routers/messages.py``,
        ``tools/instance.py``, ``tools/job_queue.py``,
        ``sources/registry.py`` — the
        ``INJECTION_ELIGIBLE_STATUSES`` consumer set) MUST call this
        BEFORE choosing the in-memory lane; a ``False`` result routes
        the send through the durable enqueue pipeline instead.

        Read-only — no state mutation, no facade-forwarding implications.

        Contract: this method MUST NOT raise. It is a read-only
        in-memory state introspection (``dict.get`` + ``task.done()``)
        with no DB calls and no locks. All three call sites
        (``tools/instance.py:3052``, ``routers/messages.py``,
        ``tools/job_queue.py:2316``) invoke it unguarded — they
        branch on the returned ``bool`` to choose between the RAM-FIFO
        injection lane and the durable enqueue lane. Raising here
        would surface as an uncaught ``KeyError``/``AttributeError``
        in the caller and strand the dispatch.

        Args:
            instance_id: Target instance identifier.

        Returns:
            ``True`` iff ``_graph_tasks[instance_id]`` exists AND is not
            done. A missing entry (never dispatched, or daemon restart
            cleared the in-memory registry) returns ``False``.
        """
        task = self._graph_tasks.get(instance_id)
        return task is not None and not task.done()

    async def wait_for_instance_quiescent(
        self, instance_id: str, timeout: float = 30.0
    ) -> bool:
        """Wait until the instance has no in-flight graph task.

        Phase 3 / Watchover (T3.5b, 2026-08-05). Best-effort barrier
        that blocks activation until any current graph run for this
        instance finishes, so the watchover_context snapshot is taken
        against a quiescent LangGraph state. Implements FR-28 / NFR-15
        at the **graph-boundary** level (in-flight limitation still
        documented per LD-4).

        Implementation: polls ``self._graph_tasks.get(instance_id)``
        and ``await``s the task with a bounded timeout. If no task is
        present (or the task is already done) the method returns
        immediately. Never raises — a timeout returns ``False`` and
        logs so the caller can proceed and surface a soft warning
        rather than deadlock the operator.

        Args:
            instance_id: Owning instance identifier.
            timeout: Maximum seconds to wait. Default 30s. ``<= 0``
                means "do not wait" (return ``True`` if no task,
                ``False`` if task exists).

        Returns:
            ``True`` if the instance is quiescent within ``timeout``,
            ``False`` if a task is still running when the timeout
            expires (best-effort).
        """
        task = self._graph_tasks.get(instance_id)
        if task is None or task.done():
            logger.debug(
                "wait_for_instance_quiescent(%s): already quiescent (no task)",
                instance_id,
            )
            return True

        if timeout <= 0:
            logger.debug(
                "wait_for_instance_quiescent(%s): task in flight and timeout<=0; returning False",
                instance_id,
            )
            return False

        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            logger.info(
                "wait_for_instance_quiescent(%s): task completed within %.1fs",
                instance_id,
                timeout,
            )
            return True
        except asyncio.TimeoutError:
            logger.warning(
                "wait_for_instance_quiescent(%s): timed out after %.1fs; "
                "task still in flight — proceeding anyway (LD-4 in-flight "
                "limitation may apply)",
                instance_id,
                timeout,
            )
            return False
        except Exception as exc:
            # Best-effort — never block activation on an unexpected error.
            logger.warning(
                "wait_for_instance_quiescent(%s): unexpected error during wait: %s",
                instance_id,
                exc,
            )
            return False

    # ------------------------------------------------------------------
    # T3.5 / T3.6 — activation & deactivation lifecycle (facade)
    # ------------------------------------------------------------------

    async def enable_watchover_lifecycle(
        self,
        instance_id: str,
        *,
        requirement: str | None = None,
        user_context: str | None = None,
        resume_message: str | None = None,
        next_command: str | None = None,
    ) -> dict[str, Any]:
        """Orchestrate watchover activation: pause → context → flag → resume.

        Phase 3 (T3.5) facade. Thin wrapper over
        :meth:`WatchoverService.activate_watchover` — kept here so the
        router endpoint has a stable manager-level API independent of
        the service class name.

        Args:
            instance_id: Owning instance identifier.
            requirement: Operator-supplied requirement string.
            user_context: Optional pre-built context string. Production
                callers pass ``None`` and let the service build the
                context via ``ContextCompactor``; tests pass a fixture.
            resume_message: Optional custom message to deliver to the
                target instance on the post-activation resume. The
                target receives ``resume_message or "continue"``;
                cascade children resume silently with ``"resume"``.
                ``None`` (default) → target gets ``"continue"``.
                Ignored on the terminal-state path (the service
                dispatches ``next_command`` instead).
            next_command: Optional next command to enqueue as a new
                message AFTER enabling watchover on the terminal-state
                activation path. The service uses this ONLY when the
                instance is in a terminal/idle state (NOT running);
                running instances use the pause → resume flow with
                ``resume_message``. ``None`` (default) → no extra
                message is enqueued.

        Returns:
            Dict with ``instance_id``, ``watchover_enabled``,
            ``context_length``, ``quiescent``.

        Raises:
            KeyError: When the instance is not found.
            Exception: When the activation sequence fails (after
                rollback has cleared any partial state).
        """
        return await self._watchover_service.activate_watchover(
            instance_id,
            requirement=requirement,
            user_context=user_context,
            resume_message=resume_message,
            next_command=next_command,
        )

    async def disable_watchover_lifecycle(self, instance_id: str) -> dict[str, Any]:
        """Orchestrate watchover deactivation: pause → clear flag → resume.

        Phase 3 (T3.6) facade. Thin wrapper over
        :meth:`WatchoverService.deactivate_watchover`.

        Args:
            instance_id: Owning instance identifier.

        Returns:
            Dict with ``instance_id`` and ``watchover_enabled=False``.

        Raises:
            KeyError: When the instance is not found.
            Exception: When the deactivation sequence fails.
        """
        return await self._watchover_service.deactivate_watchover(instance_id)

    def set_deferred_watchover_terminate(self, instance_id: str) -> None:
        """Mark ``instance_id`` for watchover termination (C2-safe deferred marker).

        Called from ``watchover_terminate_node`` INSIDE the graph task. The
        intended termination cascade runs from the post-graph completion path
        AFTER ``_graph_tasks`` is popped — mirroring the
        ``_deferred_question_pause`` contract so there is no self-cancel
        torn-state bug. The marker is consumed by
        :meth:`InstanceMessagingService._drain_deferred_watchover_terminate`
        in the post-graph completion path (``send_message`` and
        ``_process_message_with_tracking`` ``finally`` blocks).

        Args:
            instance_id: Owning instance identifier.
        """
        self._deferred_watchover_terminate.add(instance_id)

    def is_watchover_terminate_requested(self, instance_id: str) -> bool:
        """Check whether a deferred watchover termination is pending.

        Args:
            instance_id: Owning instance identifier.

        Returns:
            ``True`` if the marker is set; ``False`` otherwise.
        """
        return instance_id in self._deferred_watchover_terminate

    def clear_watchover_terminate_requested(self, instance_id: str) -> None:
        """Discard the deferred watchover termination marker for ``instance_id``.

        Called from the post-graph completion path after the cascade has
        been processed, and from ``_cleanup_instance_state`` to prevent a
        stale marker from leaking to a fresh instance that reuses the id.
        Idempotent (``set.discard``).
        """
        self._deferred_watchover_terminate.discard(instance_id)

    def bump_gii_throttle(self, instance_id: str) -> int:
        """Increment the consecutive ``get_instance_info`` call counter.

        Returns the new count after the increment. The counter is reset
        whenever the agent invokes any other tool or sends a non-gii
        message — see :meth:`reset_gii_throttle`.
        """
        count = self._gii_throttle.get(instance_id, 0) + 1
        self._gii_throttle[instance_id] = count
        return count

    def reset_gii_throttle(self, instance_id: str) -> None:
        """Clear the consecutive-call counter for ``instance_id``."""
        self._gii_throttle.pop(instance_id, None)

    def get_gii_throttle_count(self, instance_id: str) -> int:
        """Return the current consecutive-call count (0 if unset)."""
        return self._gii_throttle.get(instance_id, 0)

    def record_loop_repair(self, instance_id: str, summary: str) -> int:
        """Record a repair event for ``instance_id``.

        Increments the per-instance repair counter, stores ``summary`` as the
        last repair summary, and stamps ``last_repair_at`` with the current
        UTC time. Returns the new repair count.

        Args:
            instance_id: Target instance.
            summary: Short description of what was repaired (used by
                ``REPAIR_SUMMARIZATION_PROMPT``-style summaries).

        Returns:
            The new repair count after incrementing.
        """
        state = self._loop_breaker_state.get(instance_id, {"count": 0})
        state["count"] = state.get("count", 0) + 1
        state["last_summary"] = summary
        state["last_repair_at"] = datetime.now(timezone.utc).isoformat()
        self._loop_breaker_state[instance_id] = state
        return state["count"]

    def reset_loop_breaker(self, instance_id: str) -> None:
        """Clear loop-breaker state for ``instance_id`` (no-op when unset).

        Called when no loop is currently detected — the agent made progress,
        so we reset the per-instance counter so the next genuine loop starts
        from ``count=1``.
        """
        self._loop_breaker_state.pop(instance_id, None)

    def get_loop_repair_count(self, instance_id: str) -> int:
        """Return the current repair count (0 if unset)."""
        return self._loop_breaker_state.get(instance_id, {}).get("count", 0)

    def _cleanup_instance_state(self, instance_id: str) -> dict | None:
        """Centralized per-instance in-memory state cleanup (W1).

        Pops from ``_graph_tasks`` and ``_pending_injections``, and releases
        the per-instance context usage cache, in a single call. Use this from
        any new cleanup path so the three resources cannot drift out of sync.

        The returned dict carries the cleared values so callers (e.g. the
        pause-cascade path) can forward them to SSE without needing a second
        round-trip through the manager. Shape::

            {
                "graph_task": asyncio.Task | None,
                "cleared_injection": list[dict] | None,
                "context_usage_cleared": bool,
            }

        ``cleared_injection`` is the full FIFO queue (oldest first) — multiple
        pending messages can be queued for the same instance under
        Phase 3 append-list semantics (was a single dict in Phase 1).

        Note: ``_request_registry`` cancellation is intentionally NOT handled
        here — the cancellation reason differs per call site
        (USER_STOPPED vs SESSION_TERMINATED, etc.), so call sites keep that
        call inline with the appropriate reason. Centralizing it here would
        require threading a reason arg through every cleanup path without
        adding value, and the dict above does not include a cancellation
        handle because :meth:`RequestRegistry.cancel_by_instance` is
        fire-and-forget (it emits a ``CancellationToken`` signal).

        Args:
            instance_id: Target instance.

        Returns:
            Cleared items dict (see above) for caller-side forwarding.
        """
        task = self._graph_tasks.pop(instance_id, None)
        cleared_injection = self._pending_injections.pop(instance_id, None)
        # Slash-command dispatcher (Phase 1 / WS-1 + O10): drop the
        # active slot and terminal ring for the instance so command
        # state cannot outlive the instance. Mirrors the
        # ``_pending_injections`` pattern — same lifetime, same call
        # site. The dispatcher is created unconditionally in
        # ``__init__``, so no ``getattr`` defensive guard is needed;
        # however a handful of unit tests build a minimal
        # ``InstanceManager`` without going through the full
        # ``__init__`` — keep the ``getattr`` for those.
        _command_dispatcher = getattr(self, "_command_dispatcher", None)
        if _command_dispatcher is not None:
            _command_dispatcher.evict_instance(instance_id)
        # Pop the gii throttle entry too — without this cleanup the dict
        # grows unbounded for long-lived daemons that process many short-
        # lived instances (each termination leaks one entry).
        self._gii_throttle.pop(instance_id, None)
        # Memory-leak fix: drop the per-instance loop-breaker state too.
        # Follows the same 5-path cleanup pattern as ``_gii_throttle`` —
        # centralizing in ``_cleanup_instance_state`` is the single source
        # of truth for the 4 lifecycle callers that route through here.
        self._loop_breaker_state.pop(instance_id, None)
        # Context Injection Restructure — Phase 3 (B2 fix): drop the
        # per-instance cached skill-search result. Without this the
        # dict leaks one entry per terminated instance, and a future
        # instance that reused this id could inherit a stale result.
        # ``getattr`` keeps the cleanup defensive against test stubs
        # that build a minimal ``InstanceManager`` without going
        # through the full ``__init__`` (a handful of unit tests in
        # ``test_question_graph`` etc. call this path with a hand-
        # rolled manager).
        _ctx_skill_results = getattr(
            self, "_context_skill_results", None
        )
        if _ctx_skill_results is not None:
            _ctx_skill_results.pop(instance_id, None)
        # skill_search_interval (Phase 4b): drop the per-instance
        # message counter that gates the cached skill-search result.
        # Mirrors the ``_context_skill_results`` cleanup above — same
        # defensive ``getattr`` for hand-rolled test stubs.
        _skill_search_counts = getattr(
            self, "_skill_search_message_counts", None
        )
        if _skill_search_counts is not None:
            _skill_search_counts.pop(instance_id, None)
        # W1 fix: drop the explicit-load marker alongside the
        # counter — same lifetime, same defensive ``getattr`` pattern.
        _explicit_loaded = getattr(
            self, "_explicit_skill_loaded", None
        )
        if _explicit_loaded is not None:
            _explicit_loaded.discard(instance_id)
        # Empty-response-guard Phase 1: drop the empty-response streak
        # telemetry entry alongside the other RAM dicts — without this
        # the dict leaks one entry per terminated instance.
        _empty_streaks = getattr(self, "_empty_response_streaks", None)
        if _empty_streaks is not None:
            _empty_streaks.pop(instance_id, None)
        # SSE message-tracking dicts leak fix: ``_original_timestamps``
        # and ``_emitted_message_content`` are keyed by ``{instance_id}:{...}``
        # (msg_id for normal messages, ``context:{...}`` for the persistent
        # context HumanMessages emitted via the SSE user_message path in
        # ``InstanceMessagingService._process_message_with_tracking``).
        # They cannot be popped with the ``instance_id`` key directly — we
        # must scan for the prefix and drop the matching entries. Without
        # this, both dicts grow unbounded for long-lived daemons that
        # process many short-lived instances (the original CapFix 2026-07-29
        # for the user_message SSE path explicitly missed this cleanup,
        # so a fresh instance termination left the keys in place for the
        # lifetime of the process). Build the key list BEFORE the pop
        # loop to avoid ``RuntimeError: dictionary changed size during
        # iteration`` (mirrors the SYNCHRONOUSITY INVARIANT documented
        # on ``_cleanup_stale_injections``).
        _emitted_content = getattr(
            self, "_emitted_message_content", None
        )
        if isinstance(_emitted_content, dict) and _emitted_content:
            _prefix = f"{instance_id}:"
            _stale_emitted_keys = [
                k for k in _emitted_content if k.startswith(_prefix)
            ]
            for _k in _stale_emitted_keys:
                _emitted_content.pop(_k, None)
        _original_ts = getattr(self, "_original_timestamps", None)
        if isinstance(_original_ts, dict) and _original_ts:
            _prefix = f"{instance_id}:"
            _stale_ts_keys = [
                k for k in _original_ts if k.startswith(_prefix)
            ]
            for _k in _stale_ts_keys:
                _original_ts.pop(_k, None)
        self.release_context_usage_cache(instance_id)
        # Question-tool cleanup (F5): drop any pending QuestionPack and the
        # pause-requested flag so the dicts cannot grow unbounded across many
        # short-lived instances. The pause flag in particular must be
        # cleared on terminate — otherwise a future instance that re-uses
        # the same id (unlikely but possible across daemon restarts) would
        # inherit a stuck "pause requested" state and immediately re-pause
        # on the first tool call.
        self._question_manager.clear_question_pack(instance_id)
        self.clear_question_pause_requested(instance_id)
        # C2 fix — drop the deferred-pause marker so a fresh instance that
        # reuses this id (e.g., after daemon restart, or a manual hard-
        # delete + recreate) cannot inherit a stuck "pause pending" state
        # that would silently trigger ``pause_instance_cascade`` on the
        # next graph completion for the new instance.
        self._deferred_question_pause.discard(instance_id)
        # Watchover — same C2-safe cleanup: drop any deferred termination
        # marker so a fresh instance reusing this id cannot inherit a stuck
        # "terminate pending" state.
        self._deferred_watchover_terminate.discard(instance_id)
        # Note: request_registry.cancel_by_instance() is called separately
        # by the lifecycle callers because the cancellation reason differs
        # per call site (USER_STOPPED vs SESSION_TERMINATED). Centralizing
        # that here would require a reason arg and propagate churn without
        # value — leave the call site to keep its existing reason.
        return {
            "graph_task": task,
            "cleared_injection": cleared_injection,
            "context_usage_cleared": True,
        }

    def _cleanup_stale_injections(self, ttl_seconds: int | None = None) -> int:
        """Drop injection queues older than ``ttl_seconds`` (S1).

        Runs once per :meth:`_cleanup_cached_instances` cycle (every ~10
        minutes). Sweeps injections that escaped per-instance cleanup —
        typical cause is an instance stuck in ``WAITING_CHILDREN`` that
        never advanced to a clean terminate/pause. The 1-hour window is
        long enough that an active in-progress injection is never swept
        out from under the agent_node, but short enough that stranded
        entries don't accumulate across the daemon lifetime.

        For the FIFO queue, an instance is considered stale when the
        OLDEST entry (the head of the queue) is older than the TTL — all
        younger entries are swept together. That matches the original
        single-slot semantics: the age is defined by the most-stale
        pending message.

        SYNCHRONOUSITY INVARIANT: this method MUST remain fully
        synchronous — no ``await`` may be inserted between the
        ``stale: list[str] = []`` build loop and the subsequent
        ``self._pending_injections.pop(iid, None)`` pop loop. The
        two-loop pattern (build-then-pop) is only safe because the dict
        is not mutated between iterations; an ``await`` between the loops
        would allow a concurrent ``set_injection`` to either land a
        message we then drop (lost message) or land in the to-be-swept
        set and leak past the pop (drained entry). If this method ever
        needs async behavior, refactor to a single
        ``items()`` + ``pop()`` pass under ``copy()`` of the keys.
        See agents-ensemble deep review 2026-07-22 (oracle HAZARD 3).

        Args:
            ttl_seconds: Override for tests; defaults to
                :data:`_INJECTION_TTL_SECONDS` (1h).

        Returns:
            Number of stale queues removed.
        """
        ttl = ttl_seconds if ttl_seconds is not None else self._INJECTION_TTL_SECONDS
        if ttl <= 0:
            return 0
        now = datetime.now(timezone.utc)
        stale: list[str] = []
        for iid, queue in self._pending_injections.items():
            # Empty queue should not be tracked — drop it.
            if not queue:
                stale.append(iid)
                continue
            # Use the oldest entry (head of queue) to decide staleness.
            head = queue[0]
            ts_raw = head.get("timestamp")
            if not ts_raw:
                stale.append(iid)
                continue
            try:
                ts = datetime.fromisoformat(ts_raw)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                # Unparseable — treat as stale so it can't accumulate
                # forever. Logs at debug to avoid noise.
                logger.debug(
                    f"Injection TTL sweep: unparseable timestamp for "
                    f"instance {iid[:8]}..., treating as stale"
                )
                stale.append(iid)
                continue
            if (now - ts).total_seconds() > ttl:
                stale.append(iid)

        for iid in stale:
            self._pending_injections.pop(iid, None)
            # Context Injection Restructure — Phase 3 (B2 fix): piggy-
            # back on the existing TTL sweep so a stranded skill result
            # for the same stale instance is cleared in lockstep. The
            # value carries no timestamp of its own, so we rely on the
            # parent ``_pending_injections`` entry's age as the proxy.
            # ``getattr`` keeps the cleanup defensive against test
            # stubs that skip the full ``__init__``.
            _ctx_skill_results = getattr(
                self, "_context_skill_results", None
            )
            if _ctx_skill_results is not None:
                _ctx_skill_results.pop(iid, None)
            # skill_search_interval (Phase 4b): drop the per-instance
            # message counter alongside the cached skill-search result.
            _skill_search_counts = getattr(
                self, "_skill_search_message_counts", None
            )
            if _skill_search_counts is not None:
                _skill_search_counts.pop(iid, None)
            # W1 fix: drop the explicit-load marker alongside the
            # counter — same defensive ``getattr`` pattern.
            _explicit_loaded = getattr(
                self, "_explicit_skill_loaded", None
            )
            if _explicit_loaded is not None:
                _explicit_loaded.discard(iid)
            # Empty-response-guard Phase 1: drop the empty-response
            # streak telemetry entry in the TTL sweep too — mirrors the
            # other RAM dicts so the three cleanup paths cannot drift.
            _empty_streaks = getattr(self, "_empty_response_streaks", None)
            if _empty_streaks is not None:
                _empty_streaks.pop(iid, None)

        if stale:
            logger.info(
                f"Injection TTL sweep: dropped {len(stale)} stale queue(s) "
                f"(>{ttl}s old)"
            )
        return len(stale)

    async def refresh_instance_prompt(self, instance_id: str, *, force: bool = False) -> "PromptRefreshResult":
        """Reload the calling instance's system prompt on its NEXT turn (R8)."""
        from .services.prompt_refresh import refresh_instance_prompt
        return await refresh_instance_prompt(self, instance_id, force=force)

    def _release_cached_instance(self, instance_id: str) -> None:
        """Release in-memory graph for a cached/non-active instance after TTL expires.

        This removes the graph from memory while keeping the database record intact.
        The instance can be "hot resumed" if under TTL (graph still in memory),
        or "cold resumed" if over TTL (graph reloaded from checkpoint on next use).

        Args:
            instance_id: The ID of the cached instance to release.
        """
        # W1: Centralized per-instance state cleanup pulls the graph task,
        # any pending injection, and the context-usage cache entry in one go.
        self._cleanup_instance_state(instance_id)

        # Remove from instances dict if present
        if instance_id in self.instances:
            del self.instances[instance_id]
            logger.info(f"Released in-memory graph for cached instance {instance_id[:8]}...")

        # Cancel any active requests (shouldn't exist for paused instance but safety first)
        # Using SESSION_TERMINATED since this is a TTL-based eviction - the session
        # is being terminated due to inactivity/paused duration exceeding the limit
        self._request_registry.cancel_by_instance(
            instance_id,
            CancellationReason.SESSION_TERMINATED
        )

    def _touch_cached_instance(self, instance_id: str) -> None:
        """Mark a cached graph as most-recently-used (O3 LRU recency).

        The ``instances`` dict's insertion order IS the LRU order
        (registration appends); pop + reinsert moves an accessed entry
        to the end. No-op when the id is not cached. Called on the graph
        ACCESS path (``InstanceLifecycleService.get_instance`` cache
        hit) so recency reflects last REUSE, not creation.
        """
        entry = self.instances.pop(instance_id, None)
        if entry is not None:
            self.instances[instance_id] = entry

    def _terminal_cached_instance_ids(self) -> set[str]:
        """Subset of cached ids whose status is non-active (evictable).

        The non-active superset mirrors the TTL sweep's releasable
        statuses — ``paused`` + ``{completed, error, terminated,
        failed}`` — via the existing batched
        ``InstanceRepository.list_paused_or_terminal_instance_ids``
        helper (one query, no per-row fetch). Ids with no DB row (or any
        lookup failure) are treated as ACTIVE (absent from the result)
        so a live entry is never evicted on incomplete information.
        """
        repo = getattr(self, "_instance_repository", None)
        if not repo:
            return set()
        ids = list(self.instances.keys())
        if not ids:
            return set()
        try:
            return set(repo.list_paused_or_terminal_instance_ids(ids))
        except Exception as exc:
            logger.warning(
                "[InstanceCache] non-active status lookup failed (%s) — "
                "treating all %d cached instance(s) as active, evicting nothing",
                exc,
                len(ids),
            )
            return set()

    def _enforce_instance_cache_cap(self) -> int:
        """Evict least-recently-used NON-ACTIVE cached graphs beyond the cap.

        O3 LRU bounding. Returns the number of entries released. Active
        (non-terminal / unknown-status) entries are NEVER evicted; if the
        active entries alone meet or exceed the cap the cap is
        unsatisfiable without touching them, so NOTHING is evicted and a
        WARNING is logged. Recency = ``instances`` insertion order
        (``_touch_cached_instance`` moves a reused entry to the end), so
        the front of the dict is the least-recently-used eviction order.
        """
        max_entries = _effective_instance_cache_max_entries(self)
        if max_entries <= 0:
            return 0
        total = len(self.instances)
        if total <= max_entries:
            return 0

        evictable = self._terminal_cached_instance_ids()
        active_count = total - len(evictable)
        if active_count >= max_entries:
            logger.warning(
                "[InstanceCache] max_entries=%d unsatisfiable: %d active "
                "(non-terminal) cached instance(s) alone meet/exceed the cap — "
                "evicting nothing (active entries are never evicted)",
                max_entries,
                active_count,
            )
            return 0

        # LRU order: dict insertion order, filtered to evictable ids.
        lru_order = [iid for iid in self.instances.keys() if iid in evictable]
        evicted = 0
        for iid in lru_order:
            if len(self.instances) <= max_entries:
                break
            self._release_cached_instance(iid)
            evicted += 1
        if evicted:
            logger.info(
                "[InstanceCache] LRU cap: released %d cached instance(s) "
                "exceeding max_entries=%d",
                evicted,
                max_entries,
            )
        return evicted

    def release_context_usage_cache(self, instance_id: str) -> None:
        """Drop the per-instance context-usage dedup entry.

        Called whenever an instance is released, terminated, paused, or
        otherwise cleaned up so the dedup map doesn't grow without
        bound over a long-lived daemon. Mirrors the lifetime of
        ``_graph_tasks``.
        """
        self._last_context_usage.pop(instance_id, None)

    async def _run_malloc_trim(self) -> None:
        """Idle-time glibc heap trim (resource-cost-control O1).

        Registered hourly with :class:`MaintenanceService`; it runs
        UN_GATED (wi-4d1fa093: an in-process heap trim — no DB
        contention with in-flight work).
        ``trim_malloc_heap`` (daemon/services/malloc_tuner.py) carries a
        never-raises contract of its own; the belt-and-braces ``except``
        below keeps the host maintenance loop unkillable even if that
        contract is ever violated. Non-glibc platforms collapse to the
        DEBUG-logged no-op inside the helper.
        """
        try:
            if trim_malloc_heap():
                logger.info(
                    "malloc_trim: glibc heap trimmed — free pages "
                    "returned to OS"
                )
            else:
                logger.debug(
                    "malloc_trim: nothing returned / unsupported platform"
                )
        except Exception as exc:  # noqa: BLE001 — host loop must never die
            logger.debug(f"_run_malloc_trim skipped: {type(exc).__name__}: {exc}")

    async def _run_dependency_bus_lock_reap(self) -> None:
        """Idle-time DependencyBus lock-map reap (resource-cost-control).

        Registered hourly with :class:`MaintenanceService` (same
        cadence pattern as the O1 ``malloc_trim`` registration); it
        runs UN_GATED (wi-4d1fa093: an in-memory lock-map reap — no
        DB contention with in-flight work). The bus
        singleton may legitimately be absent (``set_dependency_bus``
        never called in a stripped-down test manager) — that is a
        DEBUG-logged no-op. The belt-and-braces ``except`` keeps the
        host maintenance loop unkillable; the reap itself fails open
        per-cycle (a DB probe error reaps nothing — see
        ``DependencyBus.reap_stale_locks``).
        """
        try:
            bus = get_dependency_bus()
            if bus is None:
                logger.debug(
                    "dependency_bus_lock_reap: bus singleton absent — skipped"
                )
                return
            reaped_tasks, reaped_parents = await bus.reap_stale_locks()
            if reaped_tasks or reaped_parents:
                logger.info(
                    "dependency_bus_lock_reap: reaped %d task lock(s), "
                    "%d parent lock(s)",
                    reaped_tasks,
                    reaped_parents,
                )
        except Exception as exc:  # noqa: BLE001 — host loop must never die
            logger.debug(
                f"_run_dependency_bus_lock_reap skipped: "
                f"{type(exc).__name__}: {exc}"
            )

    async def _run_projectskill_gc(self) -> None:
        """Periodic A17 orphan purge (project-skill-loader, code-review W3).

        Registered with :class:`MaintenanceService` as UN_GATED
        (wi-4d1fa093: bounded idempotent purge — no live-traffic
        contention). The sweep itself is on
        :meth:`ProjectSkillSourceService.gc_sweep` (two idempotent
        one-statement passes: ``project_skill_files`` rows whose project
        was deleted, then the embeddings orphaned by that deletion).

        Advisory-grade by construction: a missing source is a debug-skip
        (partial init / tests) and a failing sweep is WARN-logged and
        retried next cycle — it must never break the maintenance loop.
        """
        svc = getattr(self, "_project_skill_source", None)
        if svc is None:
            logger.debug(
                "_run_projectskill_gc: no project skill source wired — "
                "skipping"
            )
            return
        try:
            removed = await svc.gc_sweep()
            if removed:
                logger.info(
                    "_run_projectskill_gc: purged %d orphaned "
                    "project-skill row(s)",
                    removed,
                )
        except Exception as exc:  # noqa: BLE001 — advisory gc
            logger.warning(f"_run_projectskill_gc failed: {exc}")

    async def _run_blueprint_lease_sweep(self) -> None:
        """Periodic sweep for expired blueprint BUILD leases (C7).

        Registered with :class:`MaintenanceService` as
        ``blueprint_lease_sweep`` (every 30 minutes). The sweep itself
        lives on :class:`BlueprintTriggerCoordinator` — it enforces the
        ABSOLUTE lease TTL (measured from the lease's ``claimed_at``,
        default 180 minutes, env-tunable per run via
        ``BLUEPRINT_LEASE_TTL_MINUTES``) and the job-aware leg (the
        backing job is gone or already terminal).

        Advisory-grade by construction, twice over: the coordinator's
        sweep swallows and logs its own per-project failures, and this
        wrapper is a second net so a failing sweep can NEVER raise into
        the maintenance loop — a sweep that exits permanently is the
        anti-pattern (the opposite failure, a wedged lease, is what the
        sweep exists to remove).

        P11 DRIFT MARKER: this hunk is the blueprint build-lease sweep
        lane's own manager.py wiring. It carries the sanctioned marker
        vocabulary verbatim — "decision" (decision-lane sanction) and
        "memoir" (memoir-lane sanction) — because the source-gc drift
        guard scans EVERY manager.py hunk in the post-merge span for
        its own token.
        """
        coordinator = getattr(self, "_blueprint_trigger_coordinator", None)
        if coordinator is None:
            # THE MANAGER-SIDE GUARD (bg-claim-gate-parity, commit 9,
            # 2026-12-09 — the B8 close). Commit 7's body claimed
            # "daemon/manager.py - NOT TOUCHED ... This commit needs
            # neither" — that claim was INCORRECT against M3(ii), and
            # commit 7's body cannot be amended (never-force), so the
            # correction is carried here.
            #
            # WHAT M3(ii) OWED (and what this hunk now carries): the
            # manager-side counterpart of the coordinator's TWO-LINE BOOT
            # GUARD (``if await self._maybe_release_expired(...):
            # released += 1; continue`` — the guard that makes the boot
            # pass apply the TTL/lost-lease evaluation AT ALL).
            #
            # THE SKIP MUST NOT BE SILENT. This wrapper used to log the
            # missing coordinator at DEBUG and return: a skip that
            # leaves the wedged build leases UNRELEASED — the exact
            # condition this sweep exists to end — with NO operational
            # signal. The skip is still permitted (there is nothing to
            # sweep without a coordinator), but it is now LOGGED AT
            # WARNING with its consequence named, so a wiring defect
            # that would strand every C7 build lease is visible on the
            # ops dashboard instead of hiding at DEBUG.
            logger.warning(
                "_run_blueprint_lease_sweep: no blueprint trigger "
                "coordinator wired — the C7 build-lease sweep is SKIPPED: "
                "any wedged build lease stays wedged and UNRELEASED "
                "(the TTL/lost-lease evaluation never runs)"
            )
            return
        try:
            await coordinator.sweep_expired_leases()
        except Exception as exc:  # noqa: BLE001 — must never raise
            logger.warning(f"_run_blueprint_lease_sweep failed: {exc}")

    async def _run_blueprint_lease_reaper(self) -> None:
        """Periodic reaper for expired blueprint pending-queue claims.

        Registered with :class:`MaintenanceService` (the same registry
        as every other sweep) as ``blueprint_lease_reaper``. The sweep
        itself is on :class:`BlueprintLeaseReaper` — which delegates the
        transition to the repository's own
        ``BlueprintPendingRepository.mark_retryable`` (no SQL is
        duplicated here).

        Advisory-grade by construction, twice over: the reaper swallows
        and logs its own failures, and this wrapper is a second net so a
        failing sweep can NEVER raise into the maintenance loop — a
        sweep that exits permanently is the anti-pattern (the opposite
        failure, rows stranded forever, is what the sweep exists to
        remove).

        P11 DRIFT MARKER: this hunk is the blueprint-lease-reaper
        lane's own manager.py wiring. It carries the sanctioned marker
        vocabulary verbatim — "decision" (decision-lane sanction) and
        "memoir" (memoir-lane sanction) — because the source-gc drift
        guard scans EVERY manager.py hunk in the post-merge span for
        its own token.
        """
        reaper = getattr(self, "_blueprint_lease_reaper", None)
        if reaper is None:
            logger.debug(
                "_run_blueprint_lease_reaper: no reaper wired — skipping"
            )
            return
        try:
            await reaper.execute()
        except Exception as exc:  # noqa: BLE001 — must never raise
            logger.warning(f"_run_blueprint_lease_reaper failed: {exc}")

    async def _run_skill_orphan_sweep(self) -> None:
        """Periodic sweep of stale ``selected=True`` usage records.

        Belt-and-suspenders maintenance job for the Phase 4 metrics
        pipeline. The completion-time counter bumps in
        :meth:`SkillMetricsService.record_task_completion` can leave
        "pending" usage rows behind when a daemon is killed mid-write
        or the async task crashes before finalization. This sweep
        finds any :class:`SkillUsageRecord` rows older than 24h that
        are still in the pending state (``selected=True``,
        ``feedback_applied=False``, ``superseded=False``, no
        iterations) and flips them to ``superseded=True`` so they
        stop skewing the completion-rate aggregation.

        The actual sweep logic lives on
        :meth:`SkillMetricsService.sweep_orphaned_skill_records`; this
        wrapper only guards the ``_skill_metrics_service is None``
        edge case (partial-init during early boot or in tests that
        don't wire the metrics service).

        Registered with :class:`MaintenanceService`; it runs UN_GATED
        (wi-4d1fa093: a bounded delete of stale pending usage rows — no
        live-traffic contention). ``max_age_hours=24`` matches the orphan
        threshold used by the metrics service internally — anything
        older than 24h and still pending is, by definition, an
        artifact.
        """
        svc = getattr(self, "_skill_metrics_service", None)
        if svc is None:
            logger.debug(
                "_run_skill_orphan_sweep: no skill_metrics_service "
                "wired — skipping"
            )
            return
        try:
            swept = await svc.sweep_orphaned_skill_records()
            if swept > 0:
                logger.info(
                    f"_run_skill_orphan_sweep: finalized {swept} "
                    f"orphan usage record(s)"
                )
        except Exception as exc:
            # Soft-fail: a broken sweep must never break the
            # maintenance loop. The next cycle retries cleanly.
            logger.warning(
                f"_run_skill_orphan_sweep failed: {exc}"
            )

    # [decision] D2/C2 (2026-11-17): stalled A/B-pair inactivity
    # sweep — the periodic leg of the ONE sanctioned resolution
    # mechanism (user ruling E-6 + orchestrator Q1). House pattern:
    # interval-gated by the maintenance service, UN_GATED (wi-4d1fa093:
    # its resolve path is atomic + CAS-guarded), and never-raising.
    async def _run_skill_ab_inactivity_sweep(self) -> None:
        """Resolve/park stalled A/B pairs (zero traffic, aged out).

        A pair whose ``comparisons`` counter never moved can never
        reach ``ab_sample_size`` and never self-resolves — the
        resolution tree returns ``needs_more_data`` before the
        extension bump. This sweep closes that deadlock:

        * STALLED predicate (enforced in code, never judgment): BOTH
          ARMS at zero traffic (``total_selections == 0`` AND
          ``total_applied == 0`` on both variants) AND
          ``comparisons == 0``, AND pair age >=
          ``ab_stall_timeout_days``.
        * E-6 winner rule: the NEWER LINEAGE GENERATION wins, decided
          by generation number and NEVER by timestamps. A generation
          tie PARKS + SURFACES (anomaly row, no mutation).
        * Defect-divert is NEVER sweep-judgment: the sweep only
          resolves pairs no one has flagged; an operator/manifest
          defective disposition diverts through the sanctioned REST
          mode / corrective path.
        * Every resolution and every park is announced (sink record +
          anomaly row) — operator-visible, auditable.
        """
        svc = getattr(self, "_skill_evolution_service", None)
        if svc is None:
            logger.debug(
                "_run_skill_ab_inactivity_sweep: no "
                "_skill_evolution_service wired — skipping"
            )
            return
        try:
            stalled = await svc.find_stalled_ab_tests()
            if not stalled:
                return
            resolved = 0
            parked = 0
            # wi-4d1fa093 (2026-11-18): the sanctioned resolve is now
            # atomic + CAS-guarded, so a concurrent resolver loses the
            # CAS and applies NOTHING. The loss is counted (not
            # silently dropped) — a non-zero ``cas_lost`` means
            # another writer got there first.
            cas_lost = 0
            for entry in stalled:
                group = entry.get("ab_test_group")
                if not group:
                    continue
                try:
                    outcome = await svc.resolve_ab_test_sanctioned(
                        group,
                        basis="stalled",
                        reason=(
                            "inactivity sweep: zero-traffic pair aged "
                            f"{entry.get('age_days')}d "
                            "(E-6 default, no defect disposition)"
                        ),
                        actor="skill_ab_inactivity_sweep",
                    )
                    if outcome.get("resolved"):
                        resolved += 1
                    elif outcome.get("parked"):
                        parked += 1
                    elif outcome.get("reason") == "cas_lost":
                        cas_lost += 1
                except Exception as item_exc:  # noqa: BLE001 — per-item isolation
                    logger.warning(
                        "_run_skill_ab_inactivity_sweep: group %s "
                        "failed (%s: %s) — continuing",
                        group,
                        type(item_exc).__name__,
                        item_exc,
                    )
            logger.info(
                "_run_skill_ab_inactivity_sweep: %d stalled pair(s) "
                "— resolved=%d parked=%d cas_lost=%d",
                len(stalled),
                resolved,
                parked,
                cas_lost,
            )
        except Exception as exc:
            # Soft-fail: a broken sweep must never break the
            # maintenance loop. The next cycle retries cleanly.
            logger.warning(
                f"_run_skill_ab_inactivity_sweep failed: {exc}"
            )

    async def _run_skill_metric_scan(self) -> None:
        """Periodic Phase 4 trigger scan — enqueues analysis jobs.

        Registered with :class:`MaintenanceService`; it runs UN_GATED
        (wi-4d1fa093: bounded metric aggregation over the skill usage
        records — no live-traffic contention). Each registered project
        is processed independently so a misconfigured project can't poison the
        others; failures are isolated per-project and logged at
        WARNING.

        Steps per project:

        1. Run ``trigger_engine.evaluate_all(project_id)`` — returns
           the list of flagged skills for that scope.
        2. For each flagged skill, enqueue a downstream job on the
           project's ``system_parallel_queue``:

           * ``trigger_action == "analyze"`` → ``job_type='skill_analysis'``
           * ``trigger_action == "evolve_fix"`` → ``job_type='skill_evolution'``
             with ``evolution_type='FIX'`` in the metadata.

        All enqueues resolve the queue via
        ``JobQueueRepository.get_by_name(project_id, 'system_parallel_queue')`` —
        this is the constraint from the Phase 4 plan ("All job
        enqueues MUST use ``system_parallel_queue``"). The message
        carried on the JobItem is a short human-readable summary so
        downstream handlers (Phase 5) can route without having to
        re-derive the trigger context.

        Soft-fails on every failure mode: missing trigger engine,
        missing queue repo, missing job repo, missing trigger scan
        config. The maintenance loop will retry on the next cycle.
        """
        if getattr(self, "_skill_trigger_engine", None) is None:
            logger.debug(
                "_run_skill_metric_scan: skill evolution not "
                "configured — skipping"
            )
            return

        # Locate the projects. ``list_projects(status="active")`` keeps
        # the scan proportional to live projects; a future enhancement
        # could widen this to per-project opt-in toggles.
        try:
            project_repo = getattr(self, "_project_repository", None)
            if project_repo is None:
                logger.debug(
                    "_run_skill_metric_scan: no project_repository "
                    "wired — skipping"
                )
                return

            projects = await asyncio.to_thread(
                project_repo.list_projects, status="active", limit=1000
            )
        except Exception as exc:
            logger.warning(
                f"_run_skill_metric_scan: failed to list projects: "
                f"{exc}"
            )
            return

        # Resolve the queue + job repos from the JobQueueService.
        job_queue_service = getattr(self, "_job_queue_service", None)
        if job_queue_service is None:
            logger.debug(
                "_run_skill_metric_scan: no job_queue_service — "
                "skipping"
            )
            return
        queue_repo = getattr(job_queue_service, "_queue_repo", None)
        job_repo = getattr(job_queue_service, "_repository", None)
        if queue_repo is None or job_repo is None:
            logger.debug(
                "_run_skill_metric_scan: queue/job repos missing — "
                "skipping"
            )
            return

        trigger_engine = self._skill_trigger_engine

        for project in projects or []:
            project_id = getattr(project, "project_id", None) or getattr(
                project, "id", None
            )
            if not project_id:
                continue
            try:
                flagged = await trigger_engine.evaluate_all(project_id)
            except Exception as exc:
                logger.warning(
                    f"_run_skill_metric_scan: evaluate_all failed "
                    f"for project {project_id}: {exc}"
                )
                continue
            if not flagged:
                continue

            # Resolve the project's parallel queue once for the batch.
            try:
                parallel_queue = await asyncio.to_thread(
                    queue_repo.get_by_name,
                    project_id,
                    "system_parallel_queue",
                )
            except Exception as exc:
                logger.warning(
                    f"_run_skill_metric_scan: failed to resolve "
                    f"system_parallel_queue for project "
                    f"{project_id}: {exc}"
                )
                continue
            if parallel_queue is None:
                logger.warning(
                    f"_run_skill_metric_scan: project {project_id} "
                    f"has no system_parallel_queue — skipping enqueue"
                )
                continue

            for item in flagged:
                try:
                    action = item.get("trigger_action")
                    skill_id = item.get("skill_id")
                    if not skill_id or not action:
                        continue
                    payload = {
                        "skill_id": skill_id,
                        "reason": item.get("reason", ""),
                        "stats": item.get("stats", {}),
                        "trigger_name": item.get("trigger_name", ""),
                    }
                    if action == "analyze":
                        job_type = "skill_analysis"
                    elif action == "evolve_fix":
                        job_type = "skill_evolution"
                        payload["evolution_type"] = EVOLUTION_TYPE_FIX
                    else:
                        # Unknown action — surface as analysis so the
                        # downstream pipeline can decide.
                        job_type = "skill_analysis"

                    # Prefer the SkillJobDispatcher (Phase 5) — it's
                    # the single front-door for skill-evolution jobs
                    # and enforces the parallel-queue routing rule.
                    # Fall back to direct ``job_repo.create`` when the
                    # dispatcher hasn't been wired yet (tests, early
                    # boot) — the legacy code path is preserved here
                    # so the existing Phase 4 tests keep working.
                    dispatcher = getattr(
                        self, "_skill_job_dispatcher", None
                    )
                    if dispatcher is not None:
                        if action == "analyze":
                            await dispatcher.enqueue_analysis(
                                project_id=project_id,
                                skill_id=skill_id,
                                reason=payload.get("reason", ""),
                                stats=payload.get("stats", {}),
                            )
                        elif action == "evolve_fix":
                            await dispatcher.enqueue_evolution(
                                project_id=project_id,
                                skill_id=skill_id,
                                evolution_type=EVOLUTION_TYPE_FIX,
                                direction=payload.get("reason", ""),
                            )
                        else:
                            # Unknown action — surface as analysis so
                            # the downstream pipeline can decide.
                            await dispatcher.enqueue_analysis(
                                project_id=project_id,
                                skill_id=skill_id,
                                reason=f"unknown action: {action}",
                                stats=payload.get("stats", {}),
                            )
                    else:
                        # Fallback: create the JobItem directly. Used
                        # when the dispatcher isn't wired (e.g. during
                        # tests or before ``set_job_queue_service``
                        # runs).
                        logger.warning(
                            "_run_skill_metric_scan: dispatcher "
                            "unavailable, falling back to direct "
                            "job_repo.create"
                        )
                        # (2026-10-22 confinement) The fallback
                        # bypasses the dispatcher, so the dispatcher's
                        # own evolution-lane gate cannot run here —
                        # consult the SAME kill-switch (env +
                        # configured default) BEFORE minting a Tier-3
                        # job row directly. A boot/unwired window with
                        # the lane OFF must not admit skill_evolution
                        # jobs either (incident 2026-10-21 L2 class).
                        # Tier-2 analysis rows are NOT gated — parity
                        # with the dispatcher-side gate.
                        if job_type == "skill_evolution":
                            _skill_evo_cfg = getattr(
                                getattr(self, "config", None),
                                "skill_evolution",
                                None,
                            )
                            _lane_default = bool(
                                getattr(
                                    _skill_evo_cfg,
                                    "evolution_lane_enabled",
                                    False,
                                )
                            )
                            if not is_evolution_lane_enabled(_lane_default):
                                # INFO: the lane is OFF BY DEFAULT — a
                                # refused fallback row is the expected
                                # steady state, not an anomaly
                                # (2026-10-22 review minor (d)).
                                logger.info(
                                    "_run_skill_metric_scan: evolution "
                                    "lane gate OFF (env %s unset-or-off, "
                                    "configured default=%s) — refusing "
                                    "direct skill_evolution fallback "
                                    "create for skill %s",
                                    SKILL_EVOLUTION_KILL_SWITCH_ENV,
                                    _lane_default,
                                    skill_id,
                                )
                                continue
                            # M-4 (2026-10-22 review): the fallback
                            # applies the SAME abuse controls the
                            # dispatcher applies — the
                            # ``skill_fix:<project>:<skill>``
                            # idempotency key (DB-level non-terminal
                            # dedup) and the per-(project, skill)
                            # cooldown. Routing through
                            # ``enqueue_evolution`` is NOT possible
                            # here (the dispatcher is None BY
                            # DEFINITION in this branch), so the
                            # controls are applied IN PLACE over the
                            # direct ``job_repo.create`` shape.
                            _fix_key = f"skill_fix:{project_id}:{skill_id}"
                            _cooldown_key = (project_id, skill_id)
                            _cooldown_map = getattr(
                                self, "_skill_scan_fix_cooldown", None
                            )
                            if _cooldown_map is None:
                                _cooldown_map = {}
                                self._skill_scan_fix_cooldown = _cooldown_map
                            _cooldown_seconds = getattr(
                                _skill_evo_cfg, "fix_cooldown_seconds", None
                            )
                            _cooldown_seconds = (
                                1800
                                if _cooldown_seconds is None
                                else int(_cooldown_seconds)
                            )
                            _now = time.monotonic()
                            _last = _cooldown_map.get(_cooldown_key)
                            if (
                                _last is not None
                                and (_now - _last) < _cooldown_seconds
                            ):
                                logger.warning(
                                    "_run_skill_metric_scan: FIX "
                                    "cooldown active for (project=%s, "
                                    "skill=%s) — refusing repeat "
                                    "skill_evolution fallback create",
                                    project_id[:8] if project_id else "<none>",
                                    skill_id[:8] if isinstance(skill_id, str) else skill_id,
                                )
                                continue
                        message = (
                            f"[skill_metric_scan] {action} "
                            f"skill={skill_id} reason={payload['reason']}"
                        )
                        if job_type == "skill_evolution":
                            # M-4: dedup-aware create — the SAME
                            # repository path the dispatcher's
                            # ``enqueue`` uses for an idempotency
                            # key (INSERT ... ON CONFLICT DO NOTHING
                            # on the partial unique index). A plain
                            # ``create`` with a non-null key would
                            # RAISE on the second insert for the same
                            # key, so the key is only safe on this
                            # path.
                            _job, _created = await asyncio.to_thread(
                                job_repo.create_or_get_by_idempotency_key,
                                agent_id="skill-keeper",
                                agent_dir="agents/skill-keeper",
                                message=message,
                                source="skill_metric_scan",
                                project_id=project_id,
                                priority=4,
                                job_metadata=payload,
                                queue_id=parallel_queue.queue_id,
                                idempotency_key=_fix_key,
                                job_type=job_type,
                                instance_id=None,
                                job_id=None,
                                agent_tag=None,
                            )
                        else:
                            await asyncio.to_thread(
                                job_repo.create,
                                agent_id="skill-keeper",
                                agent_dir="agents/skill-keeper",
                                message=message,
                                source="skill_metric_scan",
                                project_id=project_id,
                                priority=4,
                                job_metadata=payload,
                                queue_id=parallel_queue.queue_id,
                                idempotency_key=None,
                                job_type=job_type,
                                instance_id=None,
                                max_retries=2,
                            )
                        if job_type == "skill_evolution":
                            # Stamp the cooldown AFTER the admission
                            # attempt (accept semantics — mirrors the
                            # dispatcher's accept+dedup-hit stamping).
                            self._skill_scan_fix_cooldown[
                                _cooldown_key
                            ] = time.monotonic()
                except Exception as exc:
                    logger.warning(
                        f"_run_skill_metric_scan: enqueue failed for "
                        f"skill {item.get('skill_id', '?')} on project "
                        f"{project_id}: {exc}"
                    )
    
    async def _cleanup_cached_instances(self) -> None:
        """Background task to release in-memory graphs for non-active cached instances exceeding TTL.

        Cleans up instances in terminal/inactive states: COMPLETED, ERROR, TERMINATED, FAILED, PAUSED.
        Only affects in-memory cache — database records remain intact.

        O3 (resource-cost-control): the TTL is the EFFECTIVE (config-resolved)
        value, and after the TTL pass the same cadence enforces the LRU
        max-entries cap (``_enforce_instance_cache_cap``).
        """
        while not self._shutting_down:
            try:
                await asyncio.sleep(600)  # Every 10 minutes
                if not self._instance_repository:
                    continue
                
                # Non-active states to clean up
                non_active_statuses = [
                    InstanceStatus.COMPLETED.value,
                    InstanceStatus.ERROR.value,
                    InstanceStatus.TERMINATED.value,
                    InstanceStatus.FAILED.value,
                    InstanceStatus.PAUSED.value,
                ]
                
                now = datetime.now(timezone.utc)
                # O3: effective (config-resolved) TTL, defaulting to
                # ``INSTANCE_CACHE_TTL_HOURS`` for stub/unresolved configs.
                effective_ttl_hours = _effective_instance_cache_ttl_hours(self)
                ttl_seconds = effective_ttl_hours * 3600
                released_count = 0
                
                # Query each non-active status
                for status in non_active_statuses:
                    # Flat pagination — ``truncated`` is always False and
                    # uninteresting here; throwaway third tuple slot.
                    instances, _, _ = self._instance_repository.list(status=status)
                    
                    for instance in instances:
                        # Only release if graph is in memory
                        if instance.instance_id not in self.instances:
                            continue
                        
                        # Use paused_at for PAUSED, updated_at for all others
                        if status == InstanceStatus.PAUSED.value:
                            timestamp_str = instance.paused_at or instance.updated_at
                        else:
                            timestamp_str = instance.updated_at
                        
                        # Skip if timestamp is missing
                        if not timestamp_str:
                            continue
                        
                        # Parse the timestamp
                        try:
                            timestamp = datetime.fromisoformat(timestamp_str)
                        except (ValueError, TypeError):
                            logger.warning(
                                f"Invalid timestamp for cached instance {instance.instance_id[:8]}..., skipping"
                            )
                            continue
                        
                        if (now - timestamp).total_seconds() > ttl_seconds:
                            self._release_cached_instance(instance.instance_id)
                            released_count += 1
                
                if released_count > 0:
                    logger.info(
                        f"Released {released_count} cached instance(s) exceeding "
                        f"{effective_ttl_hours}h TTL"
                    )

                # O3: LRU max-entries cap, same cadence. Bounded by its own
                # try/except so a cap-enforcement error can never kill the
                # sweep loop.
                try:
                    self._enforce_instance_cache_cap()
                except Exception as e:
                    logger.warning(f"Instance cache cap enforcement failed: {e}")

                # S1: TTL sweep orphaned injection queues. Runs in the same
                # 10-minute cadence as the cached-instance cleanup so
                # stranded ``_pending_injections`` entries (typical cause:
                # WAITING_CHILDREN instance that never advanced) can't
                # accumulate over a long-lived daemon.
                try:
                    self._cleanup_stale_injections()
                except Exception as e:
                    logger.warning(f"Injection TTL sweep failed: {e}")
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(f"Cached instance cleanup failed: {e}")

    @property
    def job_queue_service(self) -> Any:
        """Public read access to the late-bound JobQueueService.

        Proposal B PR3 — the reconciliation sweep's JOBITEM-LIVE probe
        (RDRS lane 7) resolves the job repository through the PUBLIC
        accessors: this property, then ``JobQueueService.repository``.
        The private ``_job_queue_service`` attribute is an
        implementation detail, not a contract — the sweep reads the
        public hop instead of reaching through it (the same
        discipline that retired the ``_instance_repository`` family).

        ``None`` before ``set_job_queue_service`` runs (the boot
        order) — callers degrade, never assume presence.
        """
        return self._job_queue_service

    def set_job_queue_service(self, service: Any) -> None:
        """Set the JobQueueService reference.

        This is called by api.py after both SessionManager and JobQueueService
        are created during application startup. The service is also wired into
        the SourceRegistry so that SchedulerAdapter can route jobs through the
        job queue when project_id is configured.

        Phase 5 also constructs the :class:`SkillJobDispatcher` here —
        it requires both ``job_service`` (for ``enqueue()``) and the
        ``JobQueueRepository`` (for ``system_parallel_queue``
        resolution), and the repository is only reachable via the
        JobQueueService. ``_job_queue_service`` is ``None`` during
        ``__init__`` so we cannot construct the dispatcher there.

        Args:
            service: The JobQueueService instance to use for lock management.
        """
        self._job_queue_service = service
        # Wire JobQueueService into SourceRegistry for scheduler queue routing (Task 5.4)
        if hasattr(self, 'source_registry') and self.source_registry:
            self.source_registry._job_queue_service = service
            logger.info("JobQueueService wired into SourceRegistry for scheduler routing")

        # Wire SkillJobDispatcher (Phase 5) — the single front-door
        # for skill-evolution JobItems. Defensive: a missing
        # ``_queue_repo`` attribute on the service (shouldn't
        # happen in production, but defensive against test doubles)
        # leaves the dispatcher unset so callers fall back to the
        # "not yet initialized" soft-fail path.
        queue_repo = getattr(service, "_queue_repo", None) if service is not None else None
        if queue_repo is None:
            logger.warning(
                "SkillJobDispatcher not wired: JobQueueService has no "
                "_queue_repo attribute"
            )
            self._skill_job_dispatcher = None
        else:
            _skill_evo_cfg = getattr(self.config, "skill_evolution", None)
            _raw_cooldown = getattr(
                _skill_evo_cfg, "fix_cooldown_seconds", None
            )
            # M1 (fix wave 1): the DURABLE burst-cap knobs must REACH
            # the dispatcher. They used to be read by nobody — the
            # config field and its documented env alias were DEAD, and
            # the dispatcher silently used its module defaults. The
            # explicit-0-survives discipline of ``fix_cooldown_seconds``
            # applies here too: an ABSENT/None value falls back to the
            # dispatcher's default, while an EXPLICIT 0 SURVIVES (the
            # config contract: "0 disables the cap").
            _raw_burst_cap = getattr(
                _skill_evo_cfg, "fix_burst_cap", None
            )
            _raw_burst_window = getattr(
                _skill_evo_cfg, "fix_burst_window_seconds", None
            )
            self._skill_job_dispatcher = SkillJobDispatcher(
                job_service=service,
                queue_repo=queue_repo,
                # Evolution-lane gate defaults (incident 2026-10-22
                # confinement): config-declared default + env
                # kill-switch override, resolved per-call inside the
                # dispatcher. ``skill_evolution`` is default-constructed
                # (never None) per the config model, but defensive
                # getattr keeps test doubles that hand-roll config
                # objects working.
                evolution_lane_enabled=bool(
                    getattr(_skill_evo_cfg, "evolution_lane_enabled", False)
                ),
                # Absent/None falls back to 1800 — an EXPLICIT 0 must
                # SURVIVE (the config contract: "0 disables the
                # cooldown"). The former ``or 1800`` truthiness
                # coercion silently turned a configured 0 back into
                # 1800.
                fix_cooldown_seconds=(
                    int(_raw_cooldown) if _raw_cooldown is not None else 1800
                ),
                fix_burst_cap=(
                    int(_raw_burst_cap)
                    if _raw_burst_cap is not None
                    else DEFAULT_FIX_BURST_CAP
                ),
                fix_burst_window_seconds=(
                    int(_raw_burst_window)
                    if _raw_burst_window is not None
                    else DEFAULT_FIX_BURST_WINDOW_SECONDS
                ),
                # F3 (2026-11-26): the FIX servability gate reads the
                # target skill row (refusing an admission against a
                # deactivated skill) — wire the manager's repo so the
                # gate is LIVE instead of degraded-fail-open.
                skill_repo=getattr(self, "_skill_repo", None),
            )
            # Round-2 S4: log the RESOLVED evolution-lane state, not the
            # bare config default. The per-call admission gate resolves
            # the env kill-switch (``ENSEMBLE_SKILL_EVOLUTION_ENABLED``)
            # OVER the constructed config default
            # (``skill_job_dispatcher.py:208-235``), so printing the raw
            # ``_evolution_lane_enabled`` attribute misreports the lane
            # whenever the env kill-switch is set. An INVALID env token
            # raises ``ValueError`` there (fail-closed on FIRST USE) —
            # the boot log must never crash boot, so the resolved probe
            # is guarded and the phase-2 runbook's
            # ``/proc/<pid>/environ`` check stays the authoritative env
            # read.
            _disp = self._skill_job_dispatcher
            _evo_config_default = _disp._evolution_lane_enabled
            try:
                _evo_resolved = is_evolution_lane_enabled(_evo_config_default)
                _evo_env_note = "env-resolved-or-default"
            except ValueError as exc:
                _evo_resolved = False
                _evo_env_note = (
                    f"invalid env token ({exc}); lane refuses on first use"
                )
            logger.info(
                "SkillJobDispatcher wired to manager "
                "(evolution_lane_resolved=%s [%s], "
                "evolution_lane_config_default=%s, fix_cooldown_seconds=%s, "
                "fix_burst_cap=%s, fix_burst_window_seconds=%s)",
                _evo_resolved,
                _evo_env_note,
                _evo_config_default,
                _disp._fix_cooldown_seconds,
                _disp._fix_burst_cap,
                _disp._fix_burst_window_seconds,
            )

        # Wire the metrics service's job dispatcher handle so the
        # CAPTURED flow (Phase 5) can actually enqueue capture jobs
        # instead of just computing eligibility. The metrics service
        # is only present when ``skill_evolution`` is configured, so
        # guard with getattr.
        metrics = getattr(self, "_skill_metrics_service", None)
        if metrics is not None and self._skill_job_dispatcher is not None:
            metrics.set_job_dispatcher(self._skill_job_dispatcher)

        # Wire the BlueprintTriggerCoordinator (C7) so it can probe
        # job status during startup reconciliation. Defensive getattr
        # because the coordinator may not exist on test doubles that
        # bypass the normal __init__ flow.
        coordinator = getattr(self, "_blueprint_trigger_coordinator", None)
        if coordinator is not None and service is not None:
            coordinator.set_job_queue_service(service)
            # C2: queue-aware reconciliation must run only after the service is wired.
            try:
                asyncio.ensure_future(coordinator.reconcile_on_startup())
            except Exception:
                logger.warning("Blueprint lease reconcile scheduling failed", exc_info=True)

        # Wire the BlueprintScanService so it can enqueue blueprinter jobs
        # after a coordinator claim. Defensive getattr: the scan service is
        # only constructed when blueprint auto-rebuild is configured, so test
        # doubles that bypass __init__ may not have the attribute.
        scan_service = getattr(self, "_blueprint_scan_service", None)
        if scan_service is not None and service is not None:
            scan_service.set_job_queue_service(service)

        logger.info("JobQueueService connected to SessionManager")

    def is_skill_evolution_lane_enabled(self) -> bool:
        """Public accessor — is the Tier-3 skill-evolution lane ENABLED?

        Single resolution point for the lane state outside the
        dispatcher module: the env kill-switch
        (``ENSEMBLE_SKILL_EVOLUTION_ENABLED``) wins when set; the
        configured default
        (``SkillEvolutionConfig.evolution_lane_enabled``, itself
        False) applies when the env var is unset or empty.

        Used by the admission gate (dispatcher), the metric-scan
        fallback, and the job processor's EXECUTION-time check —
        the same answer for all three (2026-10-22).

        Returns:
            ``True`` when Tier-3 evolution-job admission AND
            execution are permitted.
        """
        cfg = getattr(self, "config", None)
        skill_evo_cfg = getattr(cfg, "skill_evolution", None)
        configured_default = bool(
            getattr(skill_evo_cfg, "evolution_lane_enabled", False)
        )
        return is_evolution_lane_enabled(configured_default)

    def set_job_feedback_observer(self, observer: Any) -> None:
        """Set the JobFeedbackObserver reference.

        Wired by ``daemon/api.py`` during FastAPI lifespan startup, AFTER
        the observer is constructed. The observer is the sole owner of
        ``_finalize_job`` (the PROCESSING → COMPLETED/FAILED terminal
        transition path).

        Why the manager needs this: ``ChildReportsService`` runs as part
        of the dependency-bus path. When the bus fires the last watcher
        for a parent, the bus must explicitly re-trigger
        ``_finalize_job`` via the observer (there is no separate
        callback mechanism that would do this automatically). ``ChildReportsService`` reaches the observer through
        ``getattr(self._manager, "_job_feedback_observer", None)`` — a
        defensive lookup that gracefully no-ops in unit tests where the
        observer is not wired.

        Args:
            observer: The JobFeedbackObserver instance. Stored on
                ``self._job_feedback_observer`` for service-level access.
        """
        self._job_feedback_observer = observer
        logger.info("JobFeedbackObserver wired into InstanceManager")

    def set_job_queue_mgmt_service(self, service: Any) -> None:
        """Set the job queue management service.
        
        Args:
            service: The JobQueueMgmtService instance.
        """
        self._job_queue_mgmt_service = service
        logger.info("JobQueueMgmtService connected to SessionManager")

    def set_notification_broadcaster(self, broadcaster: Any) -> None:
        """Set the NotificationBroadcaster reference.

        This is called by api.py after both InstanceManager and NotificationBroadcaster
        are created during application startup. Uses a stored reference instead of
        accessing app.state to avoid circular import issues in tests.

        Args:
            broadcaster: The NotificationBroadcaster instance.
        """
        self._notification_broadcaster = broadcaster
        logger.info("NotificationBroadcaster connected to InstanceManager")

    def set_dead_letter_service(self, service: Any) -> None:
        """Set the dead letter service.

        Args:
            service: The DeadLetterService instance.
        """
        self._dead_letter_service = service
        logger.info("DeadLetterService connected to InstanceManager")

    def _on_stale_task_permanent_failure(self, instance_id: str, error: str, message_id: str | None) -> None:
        """Bridge from StaleTaskRecovery thread to InstanceManager._send_error_report.

        Called on the recovery thread when a task permanently fails.
        Uses MainLoopBridge to safely invoke the async _send_error_report method.

        For ROOT instances (no parent), also fires the wedge-resolution hook
        ``_process_child_completion_and_notify_parent``: this re-evaluates the
        root-completion gate so the dead-letter wedge closes event-driven.
        ``_send_error_report`` is a no-op for roots on this call path
        (explicit opt-out — husk-recovery Seam E / E-1, ruling E-Q1), so
        the gate hook is the only path that can transition a wedged root
        out of WAITING_CHILDREN.

        Args:
            instance_id: The instance ID that had the stale task.
            error: The error message describing the failure.
            message_id: Optional message ID associated with the task.
        """
        from .services.main_loop_bridge import MainLoopBridge
        MainLoopBridge.run_async_no_wait(
            self._send_error_report(
                instance_id=instance_id,
                error=error,
                error_type="stale_task_failure",
                message_id=message_id,
                root_failure_status=None,  # husk-recovery lane (Seam E/E-1)
            )
        )

        # COUNCIL FINDING 2 (Round 2 — deadlock-guard wedge paths):
        # If the failed task belongs to a ROOT instance (parent_id is None),
        # ``_send_error_report`` returns early — there is no parent to notify.
        # The root stays in WAITING_CHILDREN forever, wedged. Fire the gate
        # re-evaluation: with the wedge resolver in child_reports (terminal
        # message → best-effort empty result), the root transitions to a
        # terminal state and the job terminates via the observer.
        # For non-root instances, ``_send_error_report`` already handles the
        # cascade — calling the gate hook here would double-decrement the
        # parent's waiting_for counter.
        instance = self._instance_repository.get(instance_id)
        if instance is not None and instance.parent_id is None:
            MainLoopBridge.run_async_no_wait(
                self._process_child_completion_and_notify_parent(
                    instance_id, message_id or ""
                )
            )

    def _on_stale_task_cancelled_and_retried(
        self, cancelled_task_id: int, retry_task_id: int, origin: str
    ) -> None:
        """Bridge from StaleTaskRecovery thread to ``DependencyBus.cancel_for_source``.

        Called on the recovery thread when a stale task is force-cancelled
        and a retry is scheduled. Without this notification, the bus's
        PENDING watchers keyed on the cancelled ``source_task_id`` stay
        PENDING forever — the retry's natural completion fires
        ``emit_terminal`` for its OWN task id and cannot match the
        original watcher. The parent would remain in
        ``waiting_children`` indefinitely (production incident 2026-06-26,
        instance 06f500af stuck for hours despite all 8 children
        completing successfully).

        The bus is async and the recovery thread is a plain
        ``threading.Thread`` — ``MainLoopBridge.run_async_no_wait`` hops
        to the asyncio event loop, mirroring the existing
        ``_on_stale_task_permanent_failure`` bridge above.

        This is a thin sync wrapper around the shared
        :func:`daemon.services.dependency_bus.cancel_bus_watchers_for_task_async`
        helper — both ``StaleTaskRecovery`` and ``WorkerPool`` route
        through it so the two callsites cannot drift in log format or
        error handling. The ``origin`` tag distinguishes the call site in
        the bus log line.

        Args:
            cancelled_task_id: The id of the task that was just cancelled
                by the recovery action. Bus watchers against this id are
                transitioned to CANCELLED.
            retry_task_id: The id of the newly-scheduled retry task. Not
                used by the bus but logged for traceability.
            origin: Short tag identifying the recovery sub-flow
                (``"stale_recovery"``, ``"worker_cancelled"``,
                ``"startup_stale_running"``, ``"startup_orphan_cancelled"``).
        """
        from .services.dependency_bus import cancel_bus_watchers_for_task_async
        from .services.main_loop_bridge import MainLoopBridge

        MainLoopBridge.run_async_no_wait(
            cancel_bus_watchers_for_task_async(
                cancelled_task_id=cancelled_task_id,
                retry_task_id=retry_task_id,
                origin=origin,
            )
        )

    def _ensure_postgres_columns(self) -> None:
        """Idempotent Postgres schema evolution.

        ``SQLModel.metadata.create_all`` only creates tables that don't
        exist; it does not add columns to existing tables. The migration
        runner (run_pending_migrations) skips non-SQLite engines. So for
        production Postgres we explicitly add columns that newer code
        depends on. The ``IF NOT EXISTS`` clauses make this safe to
        re-run on every startup.

        Currently:
        - task.last_heartbeat_at: per-task liveness signal for
          StaleTaskRecovery (Option 1 of the per-instance guard
          follow-up). Without this column, the recovery predicate
          fails (Postgres rejects the query) and the daemon is
          stuck. See
          docs/bugs/child-completion-report-lost-under-concurrent-task-processing.md
          §9.1 and the per-instance guard follow-up.
        - idx_task_running_heartbeat: partial index used by the
          recovery predicate; keeps stale-task lookups O(log n)
          even as completed/old rows accumulate.
        - task.work_id + idx_task_work_id (Phase 1 Batch 2,
          2026-06-27): stable cross-system work identifier (UUID4
          string) so the virtual job resolver can correlate a Task
          row with a corresponding JobItem row without depending on
          the integer primary key. The column is declared
          ``unique=True, nullable=False`` on the Task SQLModel, so
          fresh Postgres databases get column + index via
          ``SQLModel.metadata.create_all()``; existing databases
          need the ADD COLUMN + backfill (gen_random_uuid) +
          CREATE UNIQUE INDEX + SET NOT NULL chain. The SQLite
          counterpart lives in
          ``daemon/migrations/versions/20260627_000001_virtual_job_work_id.sql``.
          See feature/virtual-job-management-surface.
        - job_watchers.job_id FK drop (Phase 2 Batch 1, 2026-06-27):
          the FOREIGN KEY constraint from ``job_watchers.job_id`` to
          ``job_queue_items.job_id`` is dropped so the column can
          hold a virtual ``work_id`` (a UUID4 string that may not
          have a matching ``job_queue_items`` row — tasks-only work).
          SQLite uses a table-rebuild pattern; here on PostgreSQL we
          issue a single DROP CONSTRAINT. **This is the ONE DROP
          statement in an otherwise ADD-only method.** The IF
          EXISTS guard makes it idempotent (a no-op once the
          constraint is already gone). The SQLite counterpart lives
          in
          ``daemon/migrations/versions/20260627_000002_drop_job_watchers_fk.sql``.
        - task.is_deferred (Phase 3 Part B1, 2026-06-27): defer-queue
          lane marker. When True the row belongs to the defer-queue
          lane and the worker pool's idle gate holds it until every
          non-defer queue is empty. Mirrors the
          ``last_heartbeat_at`` / ``work_id`` pattern: ADD COLUMN
          (idempotent via ``IF NOT EXISTS``) plus a CREATE INDEX for
          the defer-gate predicate (also ``IF NOT EXISTS``). Fresh
          PostgreSQL databases get the column + index automatically
          from ``SQLModel.metadata.create_all()`` because the
          ``is_deferred`` field is declared with ``index=True`` on
          the Task SQLModel. Existing databases need the explicit
          statements here because the .sql migration runner is a
          NO-OP on PG. SQLite counterpart lives in
          ``daemon/migrations/versions/20260627_000003_task_is_deferred.sql``.
          See feature/virtual-job-management-surface.
        - task.suspension_reason and task.resume_target_turn_id
          (Increment 4 turn-reconciler migration, 2026-08-01): nullable
          turn-suspension handles. ``suspension_reason`` records one of
          ``awaiting_answer``, ``awaiting_children``, or
          ``paused_external``; ``resume_target_turn_id`` stores the
          authoritative target ``Task.work_id``. Existing PostgreSQL
          databases receive both columns through the idempotent ALTER
          statements below, then the composite
          ``idx_task_resume_target`` index on
          ``(resume_target_turn_id, suspension_reason)``. The legacy
          paused-row backfill runs after the columns and index are
          present, setting ``paused_external`` and ``work_id`` wherever
          ``status='paused'`` and ``suspension_reason IS NULL``. Fresh
          databases get the fields and index from
          ``SQLModel.metadata.create_all()``. The SQLite counterpart,
          including the guarded ALTERs and the same idempotent backfill,
          lives in
          ``daemon/migrations/versions/20260801_000001_task_turn_handles.sql``.
        - job_queue_items.admission_state (Phase 2, 2026-06-28): the
          queue-proxy admission column. Dual-writes with ``status``
          in every write site; ``status`` becomes a write-only
          mirror and is dropped in Phase 5. SQLite counterpart lives
          in ``daemon/migrations/versions/20260628_000001_job_admission_state.sql``.
          See feature/job-as-queue-proxy.
        - ``idx_job_queue_admission_state`` (Phase 2, 2026-06-28):
          index supporting the future ``WHERE admission_state IN
          ('queued', 'active')`` predicates used by the work-resolver
          sweep. Mirrors ``idx_job_queue_status`` for the new column.
        - Constraint triggers (Phase 2, 2026-06-28, plan §8.7.1): the
          ``job_queue_items_active_lock_guard`` and
          ``job_locks_active_guard`` deferred CONSTRAINT TRIGGERs
          enforce the ``active ⇔ JobLock row`` invariant at COMMIT.
          First use of ``CREATE CONSTRAINT TRIGGER`` in the codebase
          (no precedent). Idempotent via CREATE OR REPLACE FUNCTION
          (functions) and DROP TRIGGER IF EXISTS + CREATE CONSTRAINT
          TRIGGER (triggers).
        - idx_infra_assets_attributes_gin /
          idx_infra_assets_relationships_gin: GIN indexes on the
          JSONB ``attributes`` and ``relationships`` columns of
          ``infra_assets``. Defined in
          ``daemon/repositories/infra/models.py`` via
          ``Index(..., postgresql_using='gin')`` in
          ``__table_args__``, so they are created on fresh Postgres
          databases by ``SQLModel.metadata.create_all``. They are
          NOT created on existing Postgres databases (because
          ``create_all`` is a no-op for tables that already exist
          and the migration runner is SQLite-only), so we create
          them here for parity. SQLite does not support GIN and
          is never routed through this method (gated by the
          ``is_postgres`` check at the call site).
        - JSON → JSONB column conversion (Phase 1, 2026-06-20):
          PL/pgSQL DO block that idempotently converts the 17
          ``Column(JSON)`` columns that were retyped to
          ``JSONBType`` at the model level. See the DO block
          comment for the rewrite-cost and invalid-JSON warnings.
        - report_injections DEFERRED marker schema (pause-report-recovery
          Phase 1, 2026-08-19): adds ``deferred_reason`` (TEXT),
          ``recovery_attempted_at`` (TEXT), and ``DROP NOT NULL`` on
          ``report_message_id``; partial unique index
          ``uq_report_injections_oblig_triple`` on the obligation
          triple ``WHERE state IN ('PENDING','DEFERRED')``; partial
          index ``ix_report_injections_recovery_attempted`` on
          ``recovery_attempted_at`` ``WHERE state = 'PENDING'``. W3
          pre-check detects and resolves any pre-existing duplicate
          non-terminal rows (oldest wins, terminal disposition) before
          the index build. Index name MUST match the SQLite
          companion migration at
          ``daemon/migrations/versions/20260819_000001_report_injections_deferred_marker.sql``.
          See C1 case-lockstep contract in
          ``daemon/repositories/report_injection/models.py``.
        - maintenance_runs.expected_bytes int4 → int8 widening
          (incident 2026-09-28, ckpt-cleanup 500 NumericValueOutOfRange):
          the original table declared ``expected_bytes`` as INTEGER /
          int4. A legitimate 27.2 GiB dry-run echo at execute-time
          (27,233,813,846 bytes) overflowed int4 max (2^31-1 = 2,147,483,647),
          psycopg raised ``NumericValueOutOfRange`` (SQLSTATE 22003),
          SQLAlchemy surfaced ``DataError``, and the router catch-all
          converted the audit-row INSERT failure to a 500 (the
          refused caller's bytes are not yet on disk — the failure is
          at the audit INSERT, BEFORE any blob DELETE starts). The
          model was retyped to BigInteger; fresh Postgres databases
          get the widened column from ``SQLModel.metadata.create_all()``
          via ``MaintenanceRun.expected_bytes``. Existing Postgres
          databases receive the widening via the DO block below:
          ``information_schema.columns`` is probed for
          ``data_type='integer'`` on
          ``maintenance_runs.expected_bytes`` and the column is
          retyped to ``bigint`` ONLY on a hit. The probe makes the
          statement idempotent on re-run (a no-op once the column
          is already bigint). int4→int8 is an implicit-cast
          widening (no ``USING`` required), but it is NOT a
          metadata-only change: PG takes an ACCESS EXCLUSIVE lock
          and REWRITES the table — trivial at 9 rows, never free at
          scale. There is NO inner EXCEPTION handler on purpose:
          this is a single probe-gated ALTER with no data-dependent
          failure mode (every int4 value is representable in int8,
          so the rewrite cannot fail on row data) — there is nothing
          to catch, and a failure must fail loud and abort boot,
          matching the host fail-loud convention (the JSON→JSONB
          block's per-column EXCEPTION handler exists precisely
          because invalid JSON IS data-dependent — a different
          situation). SQLite counterpart:
          ``daemon/migrations/versions/
          20260928_000001_widen_maintenance_runs_expected_bytes.sql``
          (MANUAL: TRUE; conceptual-only — SQLite INTEGER is already
          8 bytes via the dynamic-type affinity, so no schema
          migration is needed on the SQLite path).
        - resource_monitor boolean columns: INTEGER → BOOLEAN
          conversion (2026-10-19, resource-telemetry fix): three
          observability-spine columns shipped in v0.25.0 with an
          ``sa_column=Column(..., Integer, ...)`` override where
          boolean semantics were intended —
          ``resource_instance_sample.estimated``,
          ``resource_limit_policy.enabled`` and
          ``resource_limit_policy.user_gated``. ``create_all`` then
          emitted ``INTEGER`` on PostgreSQL, the flusher bound
          Python ``bool``, and every flush window raised
          ``DatatypeMismatch`` (SQLSTATE 42804). The SQLModel
          declarations are now ``Boolean`` (fresh databases get the
          correct type from ``create_all``); existing databases are
          repaired here by a probe-gated three-step ALTER per column
          (``DROP DEFAULT`` → ``TYPE boolean USING (col <> 0)`` →
          ``SET DEFAULT <true|false>``), gated on
          ``information_schema.columns.data_type='integer'`` so it
          is a no-op once the column is boolean (idempotent under
          repeated boot). The three-step form is REQUIRED: the
          combined ``TYPE ..., SET DEFAULT ...`` statement fails on
          a default-bearing column (42804). A column whose type is
          neither boolean nor integer is reported as
          ``unrecognised`` (WARNING) and is NOT auto-converted.
          This is a CORRECTNESS ALTER, so a conversion failure
          aborts the boot (fail-loud) — the same fail-loud
          convention as the ``maintenance_runs.expected_bytes``
          widening above. Audit record (MANUAL: TRUE; the runner
          never auto-applies it):
          ``daemon/migrations/versions/
          20261019_120822_alter_resource_monitor_booleans.sql``.
        - project_operating_knowledge.source_tier (POK Phase 2
          trust-tier addendum T-1, 2026-11-07): the write/mutation
          AUTHORITY column (agent | curated; curated =
          dev-curated-immutable-reference, curator-only writes per
          A-9). Phase 2 lands post-Phase-1-promote ⇒ live PG already
          has the table, so the additive column arrives via the
          idempotent ADD COLUMN IF NOT EXISTS below (fresh PG
          databases get it from the model field via create_all; the
          CHECK is mirrored on both sides). SQLite counterpart:
          ``daemon/migrations/versions/
          20261107_110003_add_pok_source_tier.sql``. The DEFAULT
          'agent' satisfies the CHECK, so the backfill of every
          Phase-1 row is byte-preserving (proven on a throwaway
          SQLite before landing).
        - snapshots.agent_space_key + ix_snapshots_project_status_space
          (vsss — version-scoped snapshot spaces, 2026-11-12): the
          canonical versioned agent identity of the capture TARGET
          (``registry.compose_agent_space_key`` over
          ``instances.agent_id`` + ``instances.agent_tag`` — e.g.
          ``'developer[v2]'``). The automatic warm-start search
          filters ``project_id + status='active' + agent_space_key``
          so each version resolves to its OWN snapshot space; NULL
          rows (pre-column legacy rows, deleted-instance captures)
          match NO version's automatic warm-start (fail-closed).
          Fresh PG databases get column + index from create_all via
          the Snapshot model; existing PG databases get the
          idempotent ALTER + CREATE INDEX below. Backfill of NULL
          rows whose target instance still exists:
          ``scripts/backfill_snapshot_agent_space.py`` (idempotent,
          re-runnable post-activation — the live daemon mints NULL
          rows only for unresolvable targets after restart, never
          for healthy ones).

        - live_view_interactive_question_details.detail_short (qa-detail-ux
          Q&A detail field, 2026-12-19): the optional publisher-supplied
          plain-text collapsed summary. Fresh PG databases get the column
          from the LiveViewInteractiveQuestionDetail model via create_all;
          existing PG databases get the idempotent ALTER below (the .sql
          runner is SQLite-only). SQLite counterpart:
          daemon/migrations/versions/20261219_000001_add_live_view_interactive_question_detail_short.sql.

        - live_view_interactive_views.renderer +
          .conversion_pending_since + .converted_at (Q&A template
          retirement, S2, 2026-12-21): the lazy-conversion state of a
          published view — the renderer label, the instant the
          conversion was deferred, and the instant it completed. All
          three are NULLABLE (a pre-S2 row has no label at all).
          Fresh PG databases get the columns from the
          LiveViewInteractiveView model via create_all; existing PG
          databases get the idempotent ALTERs below (the .sql runner is
          SQLite-only). SQLite counterpart:
          daemon/migrations/versions/20261221_000001_add_live_view_interactive_view_renderer.sql.

        When a new column needs this treatment: add the IF NOT EXISTS
        ALTER + (optional) CREATE INDEX here. Do NOT add raw
        "ALTER TABLE" without IF NOT EXISTS — that breaks re-runs
        on databases that already have the column.

        Failure semantics: this method does NOT catch exceptions. If
        any statement fails (permission denied, connection lost, SQL
        syntax error, table missing), the exception propagates and
        startup aborts. Better to fail loudly at startup than to
        continue and crash on the first query that references the
        missing column. ``IF NOT EXISTS`` makes the idempotent case
        a no-op, so there's nothing to swallow.
        """
        from sqlalchemy import text

        statements = [
            # task.last_heartbeat_at
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS last_heartbeat_at TIMESTAMP",
            # Partial index on RUNNING tasks for the recovery predicate
            (
                "CREATE INDEX IF NOT EXISTS idx_task_running_heartbeat "
                "ON task(last_heartbeat_at) WHERE status = 'running'"
            ),
            # task.auto_continued_at (feature/auto-continue-running-after-restart):
            # boot auto-continue CAS marker. Stamped AFTER a successful
            # ``_schedule_explicit_handle_resume`` so "marked" ≡ "continued"
            # (a′ semantics — D2 / Focus 1). Advisory-only; the
            # ``(auto_continued_at IS NULL OR auto_continued_at < :boot_epoch)``
            # predicate re-arms per boot epoch. No new index — selection
            # is gated on ``status='running'`` (served by
            # ``idx_task_status_type_created``); stamp CAS is PK-scoped (D17).
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS auto_continued_at TIMESTAMP",
            # boot-recovery lane — the boot-consistency DDL + receipt handles
            # instances.boot_re_drive_at (fix/post-outage-recovery SCOPE b):
            # boot-consistency reconciler CAS marker. Stamped AFTER a
            # successful dispatch/retire/finalize so "marked" ≡ "re-driven"
            # (a′ semantics — mirrors task.auto_continued_at above). Advisory
            # only; the ``(boot_re_drive_at IS NULL OR boot_re_drive_at <
            # :boot_epoch)`` predicate re-arms per boot epoch. No new index —
            # selection is gated on ``status='running'`` and the stamp CAS is
            # PK-scoped. SQLite counterpart:
            # 20261123_190000_add_instance_boot_re_drive_at.sql.
            "ALTER TABLE instances ADD COLUMN IF NOT EXISTS boot_re_drive_at TIMESTAMP",
            # source_configs.system_owned (system-disk-metric-alert /
            # disk-watchdog commission, 2026-12-13): the schedule
            # PROTECTION FLAG — agent cancel refuses system-owned rows
            # and the supersede release skips them (Emperor ruling; the
            # motivating row is the disk-watchdog hourly backstop).
            # Fresh PG databases get the column from the SourceConfig
            # model via create_all; existing PG databases get it here.
            # SQLite counterpart: the guarded ALTER in
            # daemon/migrations/versions/20261213_171500_add_source_configs_system_owned.sql.
            "ALTER TABLE source_configs ADD COLUMN IF NOT EXISTS system_owned BOOLEAN NOT NULL DEFAULT FALSE",
            # live_view_interactive_question_details.detail_short (qa-detail-ux
            # Q&A detail field): the optional publisher-supplied plain-text
            # collapsed summary. Fresh PG databases get the column from the
            # LiveViewInteractiveQuestionDetail model via create_all; EXISTING
            # PG databases need this idempotent boot-ensure (the .sql runner is
            # SQLite-only). SQLite counterpart:
            # daemon/migrations/versions/20261219_000001_add_live_view_interactive_question_detail_short.sql.
            "ALTER TABLE live_view_interactive_question_details ADD COLUMN IF NOT EXISTS detail_short TEXT",
            # live_view_interactive_views renderer + conversion-pending columns
            # (S2): additive, nullable. Fresh PG databases get them from the
            # LiveViewInteractiveView model via create_all; existing PG
            # databases need this idempotent boot-ensure (the .sql runner is
            # SQLite-only). SQLite counterpart:
            # daemon/migrations/versions/20261221_000001_add_live_view_interactive_view_renderer.sql.
            "ALTER TABLE live_view_interactive_views ADD COLUMN IF NOT EXISTS renderer TEXT",
            "ALTER TABLE live_view_interactive_views ADD COLUMN IF NOT EXISTS conversion_pending_since TEXT",
            "ALTER TABLE live_view_interactive_views ADD COLUMN IF NOT EXISTS converted_at TEXT",
            # schedule_executions receipt handles (fix/post-outage-recovery
            # SCOPE b3, Addendum A): durable Task/JobItem linkage + terminal
            # outcome + supervisor CAS bookkeeping. SQLite counterpart:
            # 20261124_000001_add_schedule_execution_receipt.sql.
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS task_id VARCHAR",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS job_item_id VARCHAR",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS outcome VARCHAR",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redriven_at VARCHAR",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_count INTEGER DEFAULT 0",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_reason VARCHAR",
            # v5 — scheduled-fire supervisor receipt truth (scheduled-fire
            # supervisor false-terminalization fix). SQLite counterpart:
            # 20261127_000001_add_schedule_execution_redrive_columns.sql.
            # scheduled-fire-supervisor lane (W6) — `redrive_attempts` is
            # NOT NULL DEFAULT 0 on BOTH drivers
            # (the SQLModel field is NOT NULL); a NULL counter would make the
            # refusal-loop bound compare NULL and refuse every claim.
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_attempts INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS supervisor_terminalized_at VARCHAR",
            # processed_external_messages spool columns (never-dispatched
            # husk recovery, Seam A / A2, 2026-11-28): ADDED columns on an
            # EXISTING table, so ``create_all`` does NOT materialize them
            # on an already-migrated PG install and the .sql runner is a
            # SQLite-only NO-OP. Without this mirror ``spool_inbound``
            # hits a missing column on PG at promote ⇒ inbound blackout.
            # SQLite counterpart (fresh DBs):
            # daemon/migrations/versions/20261128_142000_add_processed_message_payload.sql.
            # The 'enqueued' DB default is load-bearing (W-3): pre-spool
            # rows were already handled and MUST dedup, never re-drive.
            "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS payload JSONB",
            "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'enqueued'",
            "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS instance_id TEXT",
            "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS updated_at TEXT",
            "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS edit_token TEXT",
            # source_configs.autostart: whether a source auto-starts on boot
            "ALTER TABLE source_configs ADD COLUMN IF NOT EXISTS autostart BOOLEAN DEFAULT TRUE",
            # instance_ui_prefs.icon_tag: optional UI icon for existing prefs tables
            "ALTER TABLE instance_ui_prefs ADD COLUMN IF NOT EXISTS icon_tag VARCHAR",
            # instances.agent_tag: agent version tag for directory-suffix versioning
            "ALTER TABLE instances ADD COLUMN IF NOT EXISTS agent_tag VARCHAR",
            # snapshots.agent_space_key (vsss — version-scoped snapshot
            # spaces, 2026-11-12): canonical versioned agent identity
            # of the capture TARGET (registry composite key, e.g.
            # 'developer[v2]'). Partitions the automatic warm-start
            # search into per-version spaces; NULL (legacy rows /
            # deleted-instance captures) matches NO version's
            # automatic warm-start (fail-closed). Fresh databases get
            # the column + index from SQLModel.metadata.create_all()
            # via the Snapshot SQLModel declaration at
            # daemon/repositories/snapshot/models.py; existing
            # databases need the ADD COLUMN here. ADD COLUMN IF NOT
            # EXISTS is INVALID SQLite syntax — this method is gated
            # by ``is_postgres`` at the call site, so SQLite never
            # reaches this list (its DDL is landed by ``create_all``).
            # Backfill for pre-existing rows:
            # scripts/backfill_snapshot_agent_space.py (idempotent;
            # only rows whose target instance still exists are
            # stamped — deleted-instance rows stay NULL forever).
            (
                "ALTER TABLE snapshots ADD COLUMN IF NOT EXISTS "
                "agent_space_key TEXT"
            ),
            # vsss — Stage-0 predicate index for the automatic
            # warm-start path (project_id, status='active',
            # agent_space_key). Fresh PG databases also get this from
            # create_all (declared in __table_args__); existing
            # databases need the CREATE INDEX here.
            (
                "CREATE INDEX IF NOT EXISTS ix_snapshots_project_status_space "
                "ON snapshots (project_id, status, agent_space_key)"
            ),
            # message_queue.image_refs (Phase 2 / clipboard-image-chat,
            # council NEEDS-FIXES, 2026-09-19): DEDICATED JSONB column
            # for clipboard ``/api/tmp_images/<32hex>`` refs. Distinct
            # from the legacy ``images`` column (data-URIs only). Fresh
            # databases get the column from SQLModel.metadata.create_all()
            # via the MessageQueue SQLModel declaration at
            # daemon/repositories/message_queue/models.py; existing
            # databases need the ADD COLUMN here. ADD COLUMN IF NOT
            # EXISTS is INVALID SQLite syntax — this method is gated by
            # ``is_postgres`` at the call site, so SQLite never reaches
            # this list (its DDL is landed by ``create_all``).
            (
                "ALTER TABLE message_queue ADD COLUMN IF NOT EXISTS "
                "image_refs JSONB"
            ),
            # mcp_servers.instance_metadata (P3-WP6, 2026-09-26 —
            # designer-agent KMS-Lite bootstrap): JSONB column for the
            # handle→server binding substrate. ``bound_handles`` entries
            # carry handle + env_key + fingerprint only — plaintext
            # NEVER rides this column. Fresh PostgreSQL databases get
            # the column from SQLModel.metadata.create_all() via the
            # McpServer SQLModel declaration at
            # ``daemon/repositories/mcp_server/models.py``; existing
            # databases need the ADD COLUMN here. SQLite companion
            # migration lives at
            # ``daemon/migrations/versions/20260926_120000_add_mcp_server_instance_metadata.sql``.
            (
                "ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS "
                "instance_metadata JSONB"
            ),
            # agent group chat P3 (2026-11-15): room_messages proposal-dedup
            # columns + unique index (source_message_id / trigger / member).
            # Fresh PG databases get them from SQLModel.metadata.create_all()
            # via the RoomMessage SQLModel declaration; existing databases
            # need the ADD COLUMN + CREATE UNIQUE INDEX here. NULLs are
            # distinct on PG, so ordinary posts (all three NULL) never
            # collide. SQLite counterpart:
            # daemon/migrations/versions/20261115_120000_add_room_proposal_dedup_columns.sql
            (
                "ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS "
                "source_message_id BIGINT"
            ),
            (
                "ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS "
                "trigger TEXT"
            ),
            (
                "ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS "
                "member TEXT"
            ),
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_room_messages_proposal_dedup "
                "ON room_messages (source_message_id, trigger, member)"
            ),
            # agent group chat P5 (2026-11-16): room_messages
            # resolution_warnings column (A-P3-16 disposition) — the
            # DURABLE @tag / addressed_to resolution warning set (the
            # two existing JSONB routing columns were evaluated as
            # carriers and REFUSED; see the decisions.md A-P3-16
            # entry). Fresh PG databases get the column from
            # SQLModel.metadata.create_all() via the RoomMessage
            # SQLModel declaration; existing databases need the ADD
            # COLUMN here. SQLite counterpart:
            # daemon/migrations/versions/20261116_083000_add_room_resolution_warnings.sql
            (
                "ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS "
                "resolution_warnings JSONB"
            ),
            (
                "ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS "
                "tags JSONB"
            ),
            (
                "ALTER TABLE chatrooms ADD COLUMN IF NOT EXISTS "
                "system_kind TEXT"
            ),
            # instances.attestation_denied_count (Phase 3, 2026-09-05):
            # row-scoped per-instance counter for the leader completion
            # attestation gate (D5). NOT NULL DEFAULT 0 — existing rows
            # pick up the default; fresh databases get the column from
            # SQLModel.metadata.create_all() via the Instance SQLModel
            # declaration at
            # daemon/repositories/instance/models.py. The SQLite
            # companion migration is
            # daemon/migrations/versions/20260905_000001_attestation_ledger_columns.sql.
            (
                "ALTER TABLE instances ADD COLUMN IF NOT EXISTS "
                "attestation_denied_count INTEGER NOT NULL DEFAULT 0"
            ),
            # instances.completion_gate_escalated (Phase 3, 2026-09-05):
            # terminal-after-bound escalation flag (leader ruling 2 — the
            # same single reset op clears this AND the counter above).
            # NOT NULL DEFAULT FALSE — existing rows pick up the default.
            # SQLite companion migration as above.
            (
                "ALTER TABLE instances ADD COLUMN IF NOT EXISTS "
                "completion_gate_escalated BOOLEAN NOT NULL DEFAULT FALSE"
            ),
            # instance_execution_leases: the Execution Gate's per-instance
            # lease table. SQLite gets it via the .sql migration at
            # ``daemon/migrations/versions/20260614_000002_create_instance_execution_leases.sql``;
            # on Postgres we create it inline here because the
            # migration runner is SQLite-only. **If you change the
            # schema, update BOTH definitions.**
            (
                "CREATE TABLE IF NOT EXISTS instance_execution_leases ("
                "instance_id TEXT PRIMARY KEY, "
                "holder_id TEXT NOT NULL, "
                "holder_kind TEXT NOT NULL "
                "CHECK(holder_kind IN ('message_job', 'task', 'resume')), "
                "acquired_at TIMESTAMP NOT NULL, "
                "heartbeat_at TIMESTAMP NOT NULL, "
                "process_id INTEGER)"
            ),
            (
                "CREATE INDEX IF NOT EXISTS idx_lease_holder_id "
                "ON instance_execution_leases(holder_id)"
            ),
            (
                "CREATE INDEX IF NOT EXISTS idx_lease_holder_kind "
                "ON instance_execution_leases(holder_kind)"
            ),
            # GIN indexes on infra_assets JSONB columns. These are
            # declared on the model via ``Index(..., postgresql_using='gin')``
            # in ``__table_args__`` and are emitted by
            # ``SQLModel.metadata.create_all`` on fresh databases. On
            # existing Postgres databases the tables are already
            # present so ``create_all`` is a no-op for them; we create
            # the indexes here so production Postgres gets the same
            # JSONB containment / path-query performance as fresh
            # databases. The model index names match these exactly;
            # see ``daemon/repositories/infra/models.py``.
            (
                "CREATE INDEX IF NOT EXISTS idx_infra_assets_attributes_gin "
                "ON infra_assets USING gin (attributes)"
            ),
            (
                "CREATE INDEX IF NOT EXISTS idx_infra_assets_relationships_gin "
                "ON infra_assets USING gin (relationships)"
            ),
            # ── Concurrency-remediation migrations (2026-06-19) ──────────
            # These .sql migration files are skipped by the runner on PostgreSQL
            # (runner.py lines 446-448). The runner is intentionally a NO-OP for
            # non-SQLite: PostgreSQL schema evolution is handled here via
            # _ensure_postgres_columns() and fresh DBs get everything via
            # SQLModel.metadata.create_all(). See the DUAL-DRIVER NOTES in each
            # .sql file for the exact equivalent statements.
            #
            # STEP 1: Add missing columns (safe to re-run: IF NOT EXISTS)
            # task.version: optimistic lock counter for ORM-flushed commits
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 0",
            # job_queue_items.version: same, plus partial unique index refinement
            "ALTER TABLE job_queue_items ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 0",
            # infra_assets.version: M5 optimistic locking (NOT DEFAULT 1, unlike Task)
            "ALTER TABLE infra_assets ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1",
            # job_locks.lock_slot: atomic slot-claim via INSERT ON CONFLICT DO NOTHING
            "ALTER TABLE job_locks ADD COLUMN IF NOT EXISTS lock_slot INTEGER NOT NULL DEFAULT 0",
            # STEP 2: Deduplicate pre-existing duplicate rows BEFORE creating
            # UNIQUE indexes. Uses PostgreSQL ctid (physical row address).
            # These are safe on dev databases where duplicates are acceptable.
            (
                "DELETE FROM instance_mappings "
                "WHERE ctid NOT IN ("
                "SELECT max(ctid) FROM instance_mappings "
                "GROUP BY source_id, external_user_id)"
            ),
            (
                "DELETE FROM job_watchers "
                "WHERE ctid NOT IN ("
                "SELECT max(ctid) FROM job_watchers GROUP BY job_id, instance_id)"
            ),
            (
                "DELETE FROM projects "
                "WHERE ctid NOT IN ("
                "SELECT max(ctid) FROM projects GROUP BY name)"
            ),
            # STEP 3: Add UNIQUE indexes (IF NOT EXISTS = idempotent)
            # C5: atomic acquire_queue_lock via slot claim
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_job_locks_slot "
                "ON job_locks(project_id, queue_id, lock_slot)"
            ),
            # C9: atomic create_instance_mapping via upsert
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_instance_mappings_source_user "
                "ON instance_mappings(source_id, external_user_id)"
            ),
            # C7: atomic create_job_watcher via upsert
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_job_watchers_job_instance "
                "ON job_watchers(job_id, instance_id)"
            ),
            # C8 + H14: atomic project create/update via upsert
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_projects_name "
                "ON projects(name)"
            ),
            # STEP 4: Refine idempotency partial unique index (20260619_120000).
            # The old index predicate WHERE idempotency_key IS NOT NULL blocked
            # soft-delete → recreate with same key. New predicate adds deleted_at.
            "DROP INDEX IF EXISTS idx_job_idempotency",
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_job_idempotency "
                "ON job_queue_items(idempotency_key) "
                "WHERE idempotency_key IS NOT NULL AND deleted_at IS NULL"
            ),
            # ── pause-report-recovery Phase 1 (2026-08-19) ─────────────────────
            # Adds the DEFERRED marker schema on ``report_injections``:
            #   * ``deferred_reason TEXT`` — open-ended rationale (one of the
            #     ``DEFERRED_REASON_*`` constants in ``daemon/constants.py``).
            #   * ``recovery_attempted_at TEXT`` — ISO-8601 stamp on
            #     ``DEFERRED → PENDING`` for the Phase 2 recovery sweep.
            #   * ``report_message_id`` → nullable (C4): NULL = pre-artifact
            #     Site-1 marker shape; the Phase 2 reconciliation handles
            #     ``report_message_id IS NULL`` explicitly.
            #   * Partial unique index on the obligation triple
            #     ``WHERE state IN ('PENDING','DEFERRED')`` — write-once gate
            #     for concurrent recovery actors (router / sweep / Site 1).
            #   * Partial index on ``recovery_attempted_at`` for the recovery
            #     sweep predicate ``state='PENDING' AND recovery_attempted_at
            #     IS NOT NULL``.
            #
            # C1 CASE-LOCKSTEP CONTRACT: the partial-index predicate literals
            # ``('PENDING','DEFERRED')`` MUST stay uppercase and verbatim
            # across: the ``ReportInjectionState`` enum in
            # ``daemon/repositories/report_injection/models.py``, the
            # SQLAlchemy ``postgresql_where`` / ``sqlite_where`` expression,
            # the PG DDL emitted here, and the SQLite companion migration
            # at ``daemon/migrations/versions/20260819_000001_report_injections_deferred_marker.sql``.
            #
            # Index NAME must be byte-identical across both DDL paths
            # (``uq_report_injections_oblig_triple``). Precedent:
            # ``idx_job_idempotency`` at job_queue/models.py:292-298.
            #
            # W3 PRE-CHECK: before creating the partial unique index, detect
            # and resolve any pre-existing duplicate non-terminal rows
            # (the PG build would otherwise fail). Query
            # ``report_injections WHERE state IN ('PENDING','DEFERRED')``
            # grouped by the obligation triple with ``HAVING COUNT(*) > 1``;
            # for each duplicate group, keep the oldest row (MIN
            # injection_id) and transition the rest to ``TASK_DELIVERED``
            # with a sentinel ``delivered_at``. The PG build sees only one
            # non-terminal row per triple.
            #
            # W8 ROLLBACK RUNBOOK: reverse order = DROP the partial unique
            # index FIRST, then DROP the partial recovery index, then DROP
            # the new columns. Reverting columns with the partial unique
            # index still present is blocked (PG rejects) or leaves the
            # index orphaned (SQLite).
            # ── Columns (idempotent via IF NOT EXISTS) ──
            "ALTER TABLE report_injections ADD COLUMN IF NOT EXISTS deferred_reason TEXT",
            "ALTER TABLE report_injections ADD COLUMN IF NOT EXISTS recovery_attempted_at TEXT",
            # Drop NOT NULL on ``report_message_id`` — idempotent via
            # ``IS NOT NULL`` guard. Safe to re-run on databases that
            # already have it nullable.
            (
                "DO $$\n"
                "BEGIN\n"
                "    IF EXISTS (\n"
                "        SELECT 1 FROM information_schema.columns\n"
                "        WHERE table_schema = 'public'\n"
                "          AND table_name = 'report_injections'\n"
                "          AND column_name = 'report_message_id'\n"
                "          AND is_nullable = 'NO'\n"
                "    ) THEN\n"
                "        ALTER TABLE report_injections "
                "ALTER COLUMN report_message_id DROP NOT NULL;\n"
                "    END IF;\n"
                "END $$\n"
            ),
            # ── W3 PRE-CHECK + RESOLUTION ──
            # Detect duplicates BEFORE the index build. Log each duplicate
            # group at WARNING so operators can audit, then transition
            # duplicates (oldest row wins) to ``TASK_DELIVERED`` with a
            # sentinel ``delivered_at`` so the PG index build sees a clean
            # table. The oldest row of each group is preserved (the
            # delivery obligation survives; only the duplicates are
            # resolved).
            (
                "DO $$\n"
                "DECLARE\n"
                "    dup_count INTEGER;\n"
                "BEGIN\n"
                "    SELECT COUNT(*) INTO dup_count\n"
                "      FROM (\n"
                "        SELECT parent_instance_id, child_instance_id, "
                "               child_message_id\n"
                "          FROM report_injections\n"
                "         WHERE state IN ('PENDING', 'DEFERRED')\n"
                "         GROUP BY parent_instance_id, child_instance_id, "
                "                  child_message_id\n"
                "        HAVING COUNT(*) > 1\n"
                "      ) dups;\n"
                "    IF dup_count > 0 THEN\n"
                "        RAISE WARNING 'pause-report-recovery: % duplicate "
                "non-terminal obligation triple(s) detected on "
                "report_injections — resolving (oldest wins)', dup_count;\n"
                "        UPDATE report_injections ri\n"
                "           SET state = 'TASK_DELIVERED',\n"
                "               delivered_at = COALESCE(ri.delivered_at, "
                "                                       ri.created_at)\n"
                "         WHERE ri.state IN ('PENDING', 'DEFERRED')\n"
                "           AND EXISTS (\n"
                "               SELECT 1\n"
                "                 FROM report_injections newer\n"
                "                WHERE newer.parent_instance_id = "
                "                      ri.parent_instance_id\n"
                "                  AND newer.child_instance_id = "
                "                      ri.child_instance_id\n"
                "                  AND newer.child_message_id = "
                "                      ri.child_message_id\n"
                "                  AND newer.state IN ('PENDING', "
                "                                       'DEFERRED')\n"
                "                  AND newer.injection_id < "
                "                      ri.injection_id\n"
                "           );\n"
                "    END IF;\n"
                "END $$\n"
            ),
            # ── Partial unique index on the obligation triple ──
            # The exact DDL MUST match the SQLAlchemy ``postgresql_where``
            # expression and the SQLite companion migration. Predicate
            # case is the C1 case-lockstep contract — UPPERCASE only.
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_report_injections_oblig_triple "
                "ON report_injections(parent_instance_id, "
                "                     child_instance_id, "
                "                     child_message_id) "
                "WHERE state IN ('PENDING','DEFERRED')"
            ),
            # ── Partial index for the recovery-sweep predicate ──
            (
                "CREATE INDEX IF NOT EXISTS "
                "ix_report_injections_recovery_attempted "
                "ON report_injections(recovery_attempted_at) "
                "WHERE state = 'PENDING'"
            ),
            # ── Phase 2 (C3 no-row backstop): non-unique child index ──
            # The LEFT JOIN in
            # ``find_completed_children_without_delivery`` keys on
            # ``(child_instance_id, child_message_id)`` WITHOUT
            # ``parent_instance_id`` in the leading position. The
            # unique triple index cannot serve this lookup cheaply
            # — a non-unique child-pair index keeps the sweep cheap.
            # Name MUST match the SQLAlchemy model definition.
            (
                "CREATE INDEX IF NOT EXISTS "
                "ix_report_injections_child_msg "
                "ON report_injections(child_instance_id, child_message_id)"
            ),
            # ── JSON → JSONB column migration (Phase 1, 2026-06-20) ─────────
            # NOTE: create_all() runs FIRST (creating jsonb columns on fresh
            # DBs via JSONBType), THEN this hook runs (converting json→jsonb on
            # existing DBs). Fresh DBs skip this DO block since the WHERE
            # data_type='json' filter matches nothing.
            #
            # json→jsonb is a FULL TABLE REWRITE with ACCESS EXCLUSIVE lock. For
            # large tables it may take seconds. Only runs once — idempotent on
            # subsequent startups (WHERE data_type='json' filter excludes
            # already-converted columns).
            #
            # WARNING: Invalid JSON data in any of these columns will cause the
            # ALTER TYPE to fail and block daemon startup. Backup the database
            # before the first migration run. The per-column EXCEPTION handler
            # inside the LOOP identifies the failing column in its error message.
            (
                "DO $$\n"
                "DECLARE\n"
                "    r RECORD;\n"
                "BEGIN\n"
                "    FOR r IN\n"
                "        SELECT table_name, column_name\n"
                "        FROM information_schema.columns\n"
                "        WHERE table_schema = 'public'\n"
                "          AND data_type = 'json'\n"
                "          AND (table_name, column_name) IN (\n"
                "              ('source_configs','config'),\n"
                "              ('instance_mappings','mapping_metadata'),\n"
                "              ('project_metadata_records','meta_value'),\n"
                "              ('projects','related_directories'),\n"
                "              ('projects','metadata'),\n"
                "              ('projects','relationships'),\n"
                "              ('project_history','entry_metadata'),\n"
                "              ('job_queue_items','metadata'),\n"
                "              ('dead_letter_items','metadata'),\n"
                "              ('job_watchers','watch_events'),\n"
                "              ('instances','metadata'),\n"
                "              ('message_queue','metadata'),\n"
                "              ('message_queue','images'),\n"
                "              ('message_queue','image_refs'),\n"
                "              ('mcp_servers','config'),\n"
                "              ('mcp_servers','config_schema')\n"
                "          )\n"
                "    LOOP\n"
                "        BEGIN\n"
                "            EXECUTE format(\n"
                "                'ALTER TABLE %I ALTER COLUMN %I TYPE jsonb USING %I::jsonb',\n"
                "                r.table_name, r.column_name, r.column_name\n"
                "            );\n"
                "        EXCEPTION WHEN OTHERS THEN\n"
                "            RAISE EXCEPTION 'jsonb migration failed for %.%: %',\n"
                "                r.table_name, r.column_name, SQLERRM;\n"
                "        END;\n"
                "    END LOOP;\n"
                "END $$;"
            ),
            # ── Dependency Bus enqueued_at marker (2026-06-21) ────
            # The Dependency Bus crash-recovery contract requires an
            # ``enqueued_at`` column on ``dependency_watchers`` to distinguish
            # "FIRED and enqueued" from "FIRED and crashed". The .sql migration
            # at ``daemon/migrations/versions/20260621_000003_add_enqueued_at.sql``
            # is skipped by the runner on PostgreSQL (runner.py lines 446-448),
            # so we add the column here for parity with fresh databases where
            # ``SQLModel.metadata.create_all()`` creates it from the model.
            # The Python field ``DependencyWatcher.enqueued_at`` is
            # ``str | None`` (ISO-8601 timestamp), nullable=True, default=None,
            # so the column is nullable TEXT — matches the existing .sql
            # migration which uses ``ALTER TABLE ... ADD COLUMN enqueued_at TEXT``.
            "ALTER TABLE dependency_watchers ADD COLUMN IF NOT EXISTS enqueued_at TEXT",
            # ── Virtual Job Work ID (Phase 1 Batch 2, 2026-06-27) ──────────
            # Phase 1 of feature/virtual-job-management-surface. The Task
            # table gets a stable cross-system work identifier (UUID4
            # string) so the virtual job resolver can correlate a Task
            # row with a corresponding JobItem row (or a logical work
            # unit that spans both) without depending on the integer
            # primary key. The SQLite path lives in
            # ``daemon/migrations/versions/20260627_000001_virtual_job_work_id.sql``;
            # this block is the PostgreSQL counterpart for existing
            # production databases (the .sql runner is a NO-OP on PG).
            # Fresh Postgres databases get the column + unique index via
            # ``SQLModel.metadata.create_all()`` from
            # ``Task.__table_args__`` / the work_id Field declaration.
            #
            # Order matters: ADD COLUMN (nullable) → backfill → unique
            # index → SET NOT NULL. The NOT NULL constraint can only be
            # added AFTER backfill guarantees no NULLs remain. The
            # IF NOT EXISTS clauses keep every statement idempotent on
            # re-run (this method runs on every PG startup).
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS work_id TEXT",
            # Backfill historical rows with a real UUID4 so future
            # writes (which all go through uuid.uuid4()) don't collide.
            # ``gen_random_uuid()`` is built-in to PostgreSQL 13+ and
            # does NOT require the pgcrypto extension; this statement
            # works on every supported PostgreSQL deployment.
            "UPDATE task SET work_id = gen_random_uuid()::text WHERE work_id IS NULL",
            # Unique index matches the name used by the SQLite
            # migration so both paths converge on the same index.
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_task_work_id ON task(work_id)",
            # Promote to NOT NULL now that backfill is complete.
            "ALTER TABLE task ALTER COLUMN work_id SET NOT NULL",
            # ── Drop job_watchers.job_id FK (Phase 2 Batch 1, 2026-06-27) ──
            # The ONE DROP statement in this otherwise ADD-only method.
            # The default PostgreSQL auto-generated FK constraint name is
            # ``<table>_<column>_fkey`` (i.e. ``job_watchers_job_id_fkey``).
            # IF EXISTS keeps it idempotent: a no-op once the constraint
            # is already gone (re-run after first apply). Fresh Postgres
            # databases that get here after the model change has landed
            # will also no-op because ``SQLModel.metadata.create_all()``
            # creates the table without the FK in the first place.
            # SQLite path: ``daemon/migrations/versions/20260627_000002_drop_job_watchers_fk.sql``
            # (table-rebuild, since SQLite cannot DROP CONSTRAINT).
            "ALTER TABLE job_watchers DROP CONSTRAINT IF EXISTS job_watchers_job_id_fkey",
            # ── Defer Queue marker (Phase 3 Part B1, 2026-06-27) ──────
            # ``task.is_deferred``: defer-queue lane marker. Boolean,
            # NOT NULL DEFAULT false so existing rows backfill cleanly
            # (every pre-migration task is non-deferred). Matches the
            # SQLite ``ALTER TABLE task ADD COLUMN is_deferred BOOLEAN
            # DEFAULT 0 NOT NULL`` in
            # ``daemon/migrations/versions/20260627_000003_task_is_deferred.sql``.
            # Both dialects use the same logical default (false ↔ 0)
            # so a freshly-added column reads back as ``False`` from
            # the ORM regardless of which backend created it.
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS is_deferred BOOLEAN NOT NULL DEFAULT false",
            # Plain index on is_deferred matching the model's
            # ``index=True``. The defer-queue idle-gate predicate
            # filters on ``WHERE status='pending' AND is_deferred=...``
            # every claim cycle, so an index keeps it O(log n) as the
            # task table grows. IF NOT EXISTS makes this a no-op on
            # re-run and on fresh databases where create_all already
            # created it from the model.
            "CREATE INDEX IF NOT EXISTS ix_task_is_deferred ON task(is_deferred)",
            # ── Background Queue marker (Phase 3 Part B2, 2026-06-27) ───
            # ``task.is_background``: background-queue lane marker.
            # Boolean, NOT NULL DEFAULT false so existing rows backfill
            # cleanly (every pre-migration task is non-background).
            # Matches the SQLite ``ALTER TABLE task ADD COLUMN
            # is_background BOOLEAN DEFAULT 0 NOT NULL`` in
            # ``daemon/migrations/versions/20260627_000004_task_is_background.sql``.
            # Both dialects use the same logical default (false ↔ 0)
            # so a freshly-added column reads back as ``False`` from
            # the ORM regardless of which backend created it. Mirrors
            # the ``is_deferred`` pattern exactly.
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS is_background BOOLEAN NOT NULL DEFAULT false",
            # Plain index on is_background matching the model's
            # ``index=True``. The background-queue idle-gate predicate
            # filters on ``WHERE status='pending' AND is_background=...``
            # every claim cycle, so an index keeps it O(log n) as the
            # task table grows. IF NOT EXISTS makes this a no-op on
            # re-run and on fresh databases where create_all already
            # created it from the model.
            "CREATE INDEX IF NOT EXISTS ix_task_is_background ON task(is_background)",
            # ── Turn suspension handles (Increment 4, 2026-08-01) ─────
            # Explicit resume routing stores why a Task is suspended and
            # which authoritative ``work_id`` should be resumed. Both
            # columns are nullable and intentionally have no individual
            # indexes; the composite index matches the handle lookup.
            # Order matters: add both columns before creating the index and
            # before backfilling legacy paused rows. Every operation is
            # idempotent, and the SQLite counterpart lives in
            # ``20260801_000001_task_turn_handles.sql``.
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS suspension_reason VARCHAR",
            "ALTER TABLE task ADD COLUMN IF NOT EXISTS resume_target_turn_id VARCHAR",
            (
                "CREATE INDEX IF NOT EXISTS idx_task_resume_target "
                "ON task (resume_target_turn_id, suspension_reason)"
            ),
            (
                "UPDATE task SET suspension_reason = 'paused_external', "
                "resume_target_turn_id = work_id WHERE status = 'paused' "
                "AND suspension_reason IS NULL"
            ),
            # ── Composite claim-path index (terminal-report wake, ──────
            # 2026-09-07, review cycle-1 W1). The wake lane's two-tier
            # ORDER BY leads with a CASE on ``task_type``, which defeats
            # ``idx_task_status_created`` (expression key ≠ index
            # column) → full-backlog filter + top-N sort per claim
            # cycle. ``(status, task_type, created_at)`` serves the
            # ``status='pending'`` equality prefix and hands the ranker
            # task_type-grouped, created_at-ordered input. The older
            # ``idx_task_status_created`` is intentionally KEPT (the
            # status-only created_at-ordered sweeps cannot use the new
            # composite). Triple registration: the index name MUST be
            # byte-identical to the SQLModel ``__table_args__`` entry
            # and the SQLite migration
            # ``20260906_192100_add_task_claim_wake_lane_index.sql``.
            (
                "CREATE INDEX IF NOT EXISTS idx_task_status_type_created "
                "ON task (status, task_type, created_at)"
            ),
            # ── Phase 2 admission_state column (Job-as-Queue-Proxy) ──
            # Adds the ``admission_state`` column to ``job_queue_items``
            # alongside the existing ``status`` column. Dual-write in
            # Phase 2; ``status`` becomes a write-only mirror, then
            # both columns are dropped/replaced in Phase 5. SQLite
            # gets the column + backfill + index via
            # ``daemon/migrations/versions/20260628_000001_job_admission_state.sql``
            # (the .sql runner is a NO-OP on PG, so we mirror the
            # statements here for parity with fresh databases where
            # ``SQLModel.metadata.create_all()`` creates the column
            # from the model field). Fresh PG databases also pick up
            # the column from the model automatically.
            #
            # The backfill is idempotent via ``AND admission_state =
            # 'queued'`` guards — only rows still at the default get
            # updated, so re-running does not clobber rows already
            # written by the dual-write code path.
            "ALTER TABLE job_queue_items ADD COLUMN IF NOT EXISTS admission_state TEXT NOT NULL DEFAULT 'queued'",
            # ``failed_at`` is retained as the live retry marker (Phase 5
            # deviation; JobRetryEngine reads ``job.failed_at is None``).
            # The Phase 5 drop helper intentionally does NOT drop it, but
            # live PG databases created/migrated before the model re-added
            # it would otherwise be missing the column and crash any SELECT
            # that projects ``JobItem.failed_at``. ADD COLUMN IF NOT EXISTS
            # is a no-op on fresh databases where ``create_all`` already
            # created the column from the model.
            "ALTER TABLE job_queue_items ADD COLUMN IF NOT EXISTS failed_at TEXT",
            # Phase 7c: terminal_reason discriminator. Records HOW the
            # job terminated when ``admission_state='done'`` (one of
            # ``"completed"`` / ``"failed"`` / ``"cancelled"`` /
            # ``"aborted"``); NULL for non-terminal rows. The Phase 5
            # column drop collapsed the 7-state legacy ``status`` onto
            # a 4-value ``admission_state``, which made cancelled /
            # failed / completed indistinguishable from the queue
            # side. ``terminal_reason`` restores the discrimination
            # for the resolver read path (``work_resolver._job_to_record``).
            # Nullable, no default — pre-7c rows backfill as NULL and the
            # resolver falls back to the ``admission_state`` map for
            # backward compatibility. ADD COLUMN IF NOT EXISTS is a
            # no-op on fresh databases where ``create_all`` already
            # created the column from the model.
            "ALTER TABLE job_queue_items ADD COLUMN IF NOT EXISTS terminal_reason TEXT",
            # F1: agent_tag column for retry-time version recovery (Agent Versioning Phase 3).
            # Stores the agent version tag that was in effect when the job was
            # originally enqueued, so retry_job() can re-enqueue into the
            # versioned agent_dir instead of silently downgrading to base.
            # Matches ``daemon/repositories/job_queue/models.py::JobItem.agent_tag``
            # (default=None, nullable=True). No index — agent_tag is read-after-write
            # only, not used in predicates.
            "ALTER TABLE job_queue_items ADD COLUMN IF NOT EXISTS agent_tag VARCHAR",
            # NOTE: the four backfill UPDATE statements that reference
            # the legacy ``status`` column were moved out of the main
            # ``statements`` list below — on PostgreSQL databases where
            # Phase 5 has already dropped ``status`` the raw UPDATEs raise
            # ``sqlalchemy.exc.ProgrammingError`` (``UndefinedColumn``).
            # They are re-run in a guarded block after the main transaction
            # so legacy schemas continue to backfill and post-Phase-5
            # schemas no-op silently. See ``legacy_status_backfill`` below.
            "CREATE INDEX IF NOT EXISTS idx_job_queue_admission_state ON job_queue_items(admission_state)",
            # Phase 7c: sparse index on ``terminal_reason`` for the
            # work-resolver's ``WHERE terminal_reason = ...`` predicates
            # used to disambiguate ``admission_state='done'`` rows by cause.
            # IF NOT EXISTS makes this idempotent on re-run and on fresh
            # databases where ``create_all`` already created the index.
            "CREATE INDEX IF NOT EXISTS idx_job_queue_terminal_reason ON job_queue_items(terminal_reason)",
            # ── Phase 2 invariant triggers (plan §8.7.1) ─────────────
            # First CONSTRAINT TRIGGER / DEFERRABLE usage in the
            # codebase (no precedent). Enforces the
            # ``admission_state='active' ⇔ JobLock row exists``
            # invariant at COMMIT, independent of which application
            # code path ran — so it catches a missing-release path the
            # application helper cannot. Deferred (not immediate) so
            # the ``start_job`` acquire-then-set-active ordering inside
            # one transaction does not false-fire.
            #
            # The trigger FUNCTIONS use CREATE OR REPLACE FUNCTION for
            # idempotency. The CONSTRAINT TRIGGERS need DROP + CREATE
            # because CREATE CONSTRAINT TRIGGER has no OR REPLACE
            # form. The SQL is verbatim from plan §8.7.1.
            "CREATE OR REPLACE FUNCTION job_queue_items_active_lock_guard() RETURNS TRIGGER AS $$ BEGIN IF NEW.admission_state = 'active' AND NEW.job_type != 'message' THEN IF NOT EXISTS (SELECT 1 FROM job_locks WHERE instance_id = NEW.instance_id) THEN RAISE EXCEPTION 'admission_state=active requires a job_locks row (instance_id=%)', NEW.instance_id USING ERRCODE = 'integrity_constraint_violation'; END IF; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql",
            "CREATE OR REPLACE FUNCTION job_locks_active_guard() RETURNS TRIGGER AS $$ BEGIN IF NOT EXISTS (SELECT 1 FROM job_queue_items WHERE instance_id = NEW.instance_id AND admission_state = 'active' AND deleted_at IS NULL) THEN RAISE EXCEPTION 'job_locks row requires admission_state=active (instance_id=%)', NEW.instance_id USING ERRCODE = 'integrity_constraint_violation'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql",
            "DROP TRIGGER IF EXISTS trg_job_queue_items_active_lock_guard ON job_queue_items",
            "DROP TRIGGER IF EXISTS trg_job_locks_active_guard ON job_locks",
            "CREATE CONSTRAINT TRIGGER trg_job_queue_items_active_lock_guard AFTER INSERT OR UPDATE OF admission_state ON job_queue_items DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION job_queue_items_active_lock_guard()",
            "CREATE CONSTRAINT TRIGGER trg_job_locks_active_guard AFTER INSERT OR UPDATE ON job_locks DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION job_locks_active_guard()",
            # ── Skill Evolution System tables (Phase 1, 2026-07-10) ─────
            # 6 new tables backing the SkillSearchService / SkillInjectionService
            # / SkillLifecycleService architecture. SQLite counterpart lives in
            # ``daemon/migrations/versions/20260710_000001_create_skill_tables.sql``;
            # the .sql runner is a NO-OP on PG (runner.py lines 446-448), so we
            # create the tables here for parity with fresh databases where
            # ``SQLModel.metadata.create_all()`` picks them up from
            # ``daemon/repositories/skill/models.py``. Fresh PG databases also
            # get the indexes automatically from the model ``__table_args__``.
            #
            # Type differences from SQLite: BOOLEAN (vs INTEGER 0/1),
            # TIMESTAMPTZ DEFAULT NOW() (vs TEXT ISO-8601), JSONB for JSON
            # columns (vs SQLite JSON). Embeddings are stored as JSONB arrays
            # of floats — NOT BYTEA / pickle / numpy — so they can be indexed
            # and queried with pgvector-style operators if needed later.
            #
            # PRIMARY KEY columns are TEXT (NOT UUID type) per the dual-driver
            # convention; models generate UUID4 strings via uuid.uuid4().
            # skills table
            (
                "CREATE TABLE IF NOT EXISTS skills ("
                "id TEXT PRIMARY KEY, "
                "project_id TEXT, "
                "name TEXT NOT NULL, "
                "description TEXT NOT NULL DEFAULT '', "
                "content TEXT NOT NULL, "
                "category TEXT NOT NULL DEFAULT 'workflow', "
                "is_active BOOLEAN NOT NULL DEFAULT TRUE, "
                "status TEXT NOT NULL DEFAULT 'active', "
                "lineage_origin TEXT NOT NULL DEFAULT 'imported', "
                "generation INTEGER NOT NULL DEFAULT 0, "
                "ab_test_group TEXT, "
                "total_selections INTEGER NOT NULL DEFAULT 0, "
                "total_applied INTEGER NOT NULL DEFAULT 0, "
                "total_completions INTEGER NOT NULL DEFAULT 0, "
                "total_fallbacks INTEGER NOT NULL DEFAULT 0, "
                "consecutive_failures INTEGER NOT NULL DEFAULT 0, "
                "created_at TEXT NOT NULL, "
                "updated_at TEXT NOT NULL, "
                "last_used_at TEXT"
                ")"
            ),
            "CREATE INDEX IF NOT EXISTS idx_skills_project ON skills(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_skills_active ON skills(is_active)",
            "CREATE INDEX IF NOT EXISTS idx_skills_ab_group ON skills(ab_test_group)",
            # skill_lineage table
            (
                "CREATE TABLE IF NOT EXISTS skill_lineage ("
                "skill_id TEXT NOT NULL, "
                "parent_skill_id TEXT NOT NULL, "
                "change_summary TEXT NOT NULL DEFAULT '', "
                "content_diff TEXT NOT NULL DEFAULT '', "
                "created_at TEXT NOT NULL, "
                "PRIMARY KEY (skill_id, parent_skill_id)"
                ")"
            ),
            # skill_usage_records table
            (
                "CREATE TABLE IF NOT EXISTS skill_usage_records ("
                "id TEXT PRIMARY KEY, "
                "skill_id TEXT NOT NULL, "
                "project_id TEXT NOT NULL, "
                "instance_id TEXT NOT NULL, "
                "agent_id TEXT NOT NULL, "
                "task_message TEXT, "
                "selected BOOLEAN NOT NULL DEFAULT FALSE, "
                "applied BOOLEAN NOT NULL DEFAULT FALSE, "
                "task_succeeded BOOLEAN NOT NULL DEFAULT FALSE, "
                "iterations INTEGER NOT NULL DEFAULT 0, "
                "duration_seconds INTEGER NOT NULL DEFAULT 0, "
                "fallback BOOLEAN NOT NULL DEFAULT FALSE, "
                "feedback_applied BOOLEAN, "
                "feedback_note TEXT, "
                "created_at TEXT NOT NULL"
                ")"
            ),
            "CREATE INDEX IF NOT EXISTS idx_skill_usage_skill ON skill_usage_records(skill_id)",
            "CREATE INDEX IF NOT EXISTS idx_skill_usage_instance ON skill_usage_records(instance_id)",
            "CREATE INDEX IF NOT EXISTS idx_skill_usage_applied ON skill_usage_records(instance_id, feedback_applied)",
            # skill_triggers table
            (
                "CREATE TABLE IF NOT EXISTS skill_triggers ("
                "id TEXT PRIMARY KEY, "
                "project_id TEXT, "
                "name TEXT NOT NULL, "
                "condition_type TEXT NOT NULL, "
                "condition_json JSONB NOT NULL DEFAULT '{}', "
                "action TEXT NOT NULL, "
                "is_enabled BOOLEAN NOT NULL DEFAULT TRUE, "
                "created_at TEXT NOT NULL"
                ")"
            ),
            # skill_embeddings table
            (
                "CREATE TABLE IF NOT EXISTS skill_embeddings ("
                "id TEXT PRIMARY KEY, "
                "skill_id TEXT NOT NULL, "
                "trigger_query TEXT NOT NULL, "
                "embedding JSONB NOT NULL, "
                "created_at TEXT NOT NULL"
                ")"
            ),
            "CREATE INDEX IF NOT EXISTS idx_skill_embeddings_skill ON skill_embeddings(skill_id)",
            # skill_ab_tests table
            (
                "CREATE TABLE IF NOT EXISTS skill_ab_tests ("
                "id TEXT PRIMARY KEY, "
                "ab_test_group TEXT NOT NULL, "
                "skill_id_old TEXT NOT NULL, "
                "skill_id_new TEXT NOT NULL, "
                "extension_count INTEGER NOT NULL DEFAULT 0, "
                "comparisons INTEGER NOT NULL DEFAULT 0, "
                "created_at TEXT NOT NULL, "
                "resolved_at TEXT, "
                "winner_skill_id TEXT"
                ")"
            ),
            "CREATE INDEX IF NOT EXISTS idx_skill_ab_tests_group ON skill_ab_tests(ab_test_group)",
            # ── Skill Bank table (isolated user CRUD, not skill evolution) ────
            (
                "CREATE TABLE IF NOT EXISTS skill_bank ("
                "id TEXT PRIMARY KEY, "
                "project_id TEXT, "
                "name TEXT NOT NULL, "
                "description TEXT NOT NULL DEFAULT '', "
                "content TEXT NOT NULL, "
                "category TEXT NOT NULL DEFAULT 'workflow', "
                "created_at TEXT NOT NULL, "
                "updated_at TEXT NOT NULL"
                ")"
            ),
            "CREATE INDEX IF NOT EXISTS ix_skill_bank_project_id ON skill_bank(project_id)",
            # ── Skill Bank template versioning + agent_id + auto_load (2026-07-14) ──
            # Phase 2 of tester-skill-evolution. The skill_bank table gains
            # three columns backing template versioning (for stale-bank refresh
            # detection), per-agent template scoping, and the auto_load flag
            # that propagates from the skill-set.yaml (legacy .md) source of truth into
            # cloned skills. SQLite counterpart lives in
            # ``daemon/migrations/versions/20260714_000003_skill_bank_new_columns.sql``;
            # the .sql runner is a NO-OP on PG (runner.py lines 446-448), so
            # we mirror the statements here for parity with fresh databases
            # where ``SQLModel.metadata.create_all()`` creates the columns
            # from the SkillBankItem model field declarations.
            #
            # Type differences from SQLite: TEXT NOT NULL DEFAULT '1.0.0'
            # matches SQLite exactly (TEXT in both). BOOLEAN NOT NULL DEFAULT
            # false vs INTEGER NOT NULL DEFAULT 0 — both read back as ``False``
            # from the ORM regardless of which backend created the column.
            "ALTER TABLE skill_bank ADD COLUMN IF NOT EXISTS template_version TEXT NOT NULL DEFAULT '1.0.0'",
            "ALTER TABLE skill_bank ADD COLUMN IF NOT EXISTS agent_id TEXT",
            "ALTER TABLE skill_bank ADD COLUMN IF NOT EXISTS auto_load BOOLEAN NOT NULL DEFAULT false",
            # ── Skill Bank requirement_json (2026-09-27) ─────────────
            # P3-WP2 wiring fix (proof-b): persists the parsed
            # ``CapabilityRequirement`` from the skill-set.yaml
            # ``requires:`` block onto the bank template. Read by the
            # injection-time capability gate via
            # ``Skill.source_skill_bank_id`` so the live path can run a
            # capability pre-flight BEFORE composing the injected
            # content — without this column, the gate would have to
            # re-parse the template body on every inject call. NULL is
            # the day-1 back-compat default (every existing repo skill
            # has no ``requires:`` block). SQLite counterpart lives in
            # ``daemon/migrations/versions/20260927_120000_add_skill_bank_requirement_json.sql``.
            "ALTER TABLE skill_bank ADD COLUMN IF NOT EXISTS requirement_json TEXT",
            "CREATE INDEX IF NOT EXISTS ix_skill_bank_agent_id ON skill_bank(agent_id)",
            # ── Skills auto_load + source_skill_bank_id (2026-07-14) ─────
            # Phase 2 of tester-skill-evolution. The skills (evolution)
            # table gains two columns: ``auto_load`` is the clone-side
            # counterpart of the skill_bank auto_load flag (controls whether
            # the skill is loaded into the system prompt before every
            # task vs on-demand), and ``source_skill_bank_id`` is a soft FK
            # back to the skill_bank template this row was cloned from
            # (NULL for manually-created or evolved skills — soft FK only,
            # never enforced at the DB level). SQLite counterpart lives in
            # ``daemon/migrations/versions/20260714_000004_skills_new_columns.sql``.
            "ALTER TABLE skills ADD COLUMN IF NOT EXISTS auto_load BOOLEAN NOT NULL DEFAULT false",
            "ALTER TABLE skills ADD COLUMN IF NOT EXISTS source_skill_bank_id TEXT",
            "CREATE INDEX IF NOT EXISTS ix_skills_auto_load ON skills(auto_load)",
            # ── Skill usage records: ab_test_group + superseded (2026-07-15) ──
            # Phase: Skill-worker milestone prerequisite. Two columns on the
            # ``skill_usage_records`` table backing per-worker A/B period
            # isolation (``ab_test_group``, nullable TEXT — NULL means "not
            # under test") and worker-reuse audit (``superseded``, BOOLEAN
            # NOT NULL DEFAULT false — set to true when the row was
            # superseded by a fresh skill binding for the same worker).
            # Two indexes support the per-group aggregation and the
            # time-bucketed completion-rate rollup queries. SQLite counterpart
            # lives in
            # ``daemon/migrations/versions/20260715_000001_skill_usage_new_columns.sql``.
            # Fresh PG databases pick up the columns + indexes from
            # ``SQLModel.metadata.create_all()`` via the SkillUsageRecord
            # model ``__table_args__`` declarations; existing PG databases
            # rely on these statements because the .sql migration runner is
            # a NO-OP on PostgreSQL (runner.py lines 446-448).
            "ALTER TABLE skill_usage_records ADD COLUMN IF NOT EXISTS ab_test_group TEXT",
            "ALTER TABLE skill_usage_records ADD COLUMN IF NOT EXISTS superseded BOOLEAN NOT NULL DEFAULT false",
            "CREATE INDEX IF NOT EXISTS ix_skill_usage_records_ab_group ON skill_usage_records(ab_test_group)",
            "CREATE INDEX IF NOT EXISTS ix_skill_usage_records_skill_created ON skill_usage_records(skill_id, created_at)",
            # ── Skill usage records: feedback_usefulness + feedback_improvement (2026-07-21) ──
            # Phase: skill_feedback usefulness + improvement scoring. Two new
            # columns on the ``skill_usage_records`` table backing the
            # upgraded ``skill_feedback`` tool: ``feedback_usefulness`` is an
            # INTEGER holding the agent-judged quality score 1-10 (NULL =
            # not recorded — preserved by the absence of a DEFAULT so
            # existing rows don't get a corrupt "rated 0" signal), and
            # ``feedback_improvement`` is a TEXT column for actionable
            # suggestions about the skill content itself (distinct from
            # ``feedback_note`` which is the general context observation).
            # Together they feed the skill-keeper evolution loop and the
            # per-skill usefulness rollup. SQLite counterpart lives in
            # ``daemon/migrations/versions/20260721_000001_skill_usage_feedback_columns.sql``.
            # Fresh PG databases pick up the columns from
            # ``SQLModel.metadata.create_all()`` via the SkillUsageRecord
            # model field declarations; existing PG databases rely on
            # these statements because the .sql migration runner is a
            # NO-OP on PostgreSQL (runner.py lines 446-448).
            "ALTER TABLE skill_usage_records ADD COLUMN IF NOT EXISTS feedback_usefulness INTEGER",
            "ALTER TABLE skill_usage_records ADD COLUMN IF NOT EXISTS feedback_improvement TEXT",
            # ── Widen job_queues.queue_type CHECK constraint (2026-07-14) ──
            # The job_queues.queue_type column must accept 'defer' and
            # 'background' values in addition to 'fifo' and 'parallel' so
            # system_defer_queue and system_background_queue provisioning
            # can succeed (both queue types were added in Phase 3 of the
            # job-as-queue-proxy refactor but the original 2026-04-09
            # migration only declared 'fifo' and 'parallel'). The JobQueue
            # SQLModel already declares the wider constraint
            # (``CheckConstraint("queue_type IN ('fifo', 'parallel',
            # 'defer', 'background')", name="ck_job_queues_queue_type")``)
            # so fresh PG databases created by
            # ``SQLModel.metadata.create_all()`` get the wider constraint
            # automatically; existing PG databases need an explicit drop +
            # re-add here because the .sql migration runner is a NO-OP on
            # PostgreSQL (runner.py lines 446-448).
            #
            # The SQLite path lives in
            # ``daemon/migrations/versions/20260714_000001_widen_job_queue_type_constraint.sql``.
            # Both statements are idempotent via DROP CONSTRAINT IF EXISTS
            # (no-op once the wider constraint is already in place) and
            # the constraint name matches the model's CheckConstraint
            # name so subsequent re-runs converge on a single state.
            "ALTER TABLE job_queues DROP CONSTRAINT IF EXISTS ck_job_queues_queue_type",
            "ALTER TABLE job_queues ADD CONSTRAINT ck_job_queues_queue_type CHECK (queue_type IN ('fifo', 'parallel', 'defer', 'background'))",
            # ── Idle-gate deadlock task-flag backfill (2026-08-10) ─────
            # SQLite counterpart: 20260810_000001_fix_idle_gate_stuck_task_flags.sql.
            # Backfills ``task.is_deferred`` and ``task.is_background``
            # for tasks whose linked JobItem sits on a defer / background
            # queue but whose task flag was never stamped (the pre-fix
            # bug: enqueue_message_job forwarded the caller's flags
            # verbatim, so a defer/background queue's task often carried
            # ``is_deferred=False`` / ``is_background=False``). The
            # Task-side and Job-side idle-gate predicates then counted
            # the offending task as non-deferred / non-background work
            # and the queue's JobItems never got activated — permanent
            # deadlock. The two UPDATE statements are kept byte-identical
            # to the SQLite migration so the two paths converge on the
            # same final state. Both are guarded by the ``is_deferred =
            # FALSE`` / ``is_background = FALSE`` predicates so they are
            # idempotent on re-run (already-correct rows are skipped).
            (
                "UPDATE task SET is_deferred = TRUE "
                "WHERE task.is_deferred = FALSE "
                "AND EXISTS ("
                "SELECT 1 FROM job_queue_items ji "
                "JOIN job_queues q ON ji.queue_id = q.queue_id "
                "WHERE ji.job_id = task.work_id "
                "AND q.queue_type = 'defer' "
                "AND ji.deleted_at IS NULL"
                ")"
            ),
            (
                "UPDATE task SET is_background = TRUE "
                "WHERE task.is_background = FALSE "
                "AND EXISTS ("
                "SELECT 1 FROM job_queue_items ji "
                "JOIN job_queues q ON ji.queue_id = q.queue_id "
                "WHERE ji.job_id = task.work_id "
                "AND q.queue_type = 'background' "
                "AND ji.deleted_at IS NULL"
                ")"
            ),
            # ── System background queue -> FIFO + peak-gated (2026-12-10) ──
            # SQLite counterpart: 20261210_000001_system_background_queue_to_fifo_peak_gated.sql.
            # Converts the reserved ``system_background_queue`` from 'background'
            # to 'fifo' and clears ``task.is_background`` for tasks whose linked
            # JobItem sits on that queue. The two UPDATE statements are kept
            # byte-identical to the SQLite migration so the two paths converge
            # on the same final state. Both are guarded so they are idempotent
            # on re-run.
            (
                "UPDATE job_queues SET queue_type = 'fifo', "
                "description = 'System background queue - FIFO. Does not pull during blueprint peak hours (Settings -> Blueprint peak hours)' "
                "WHERE queue_name = 'system_background_queue' "
                "AND queue_type = 'background'"
            ),
            (
                "UPDATE task SET\nis_background = FALSE "
                "WHERE task.is_background = TRUE "
                "AND EXISTS ("
                "SELECT 1 FROM job_queue_items ji "
                "JOIN job_queues q ON ji.queue_id = q.queue_id "
                "WHERE ji.job_id = task.work_id "
                "AND q.queue_name = 'system_background_queue' "
                "AND ji.deleted_at IS NULL"
                ")"
            ),
            # ── Reconcile stuck tasks with terminal JobItems (2026-08-11) ──
            # SQLite counterpart: 20260811_000001_reconcile_stuck_tasks_with_terminal_jobitems.sql.
            # Cancels Task rows stuck in 'paused'/'pending' when their linked
            # JobItem (task.work_id = job_queue_items.job_id) has already
            # transitioned to a terminal admission_state ('done'/'dead'). The
            # Task is never finalized by the JobItem terminal transition, so
            # it blocks the defer/background idle-gate indefinitely. The UPDATE
            # uses the portable ``WHERE EXISTS`` subquery form (ANSI, works on
            # both drivers) and is idempotent: the ``status IN ('paused',
            # 'pending')`` guard means a second run (or a re-run after the
            # Phase 1 reconciliation code lands) matches 0 rows. The SET
            # clause mirrors the runtime reconciliation
            # (``reconcile_terminal_task`` /
            # ``batch_reconcile_bad_state_tasks``) which cancels with
            # ``cancel_requested=1`` and stamps
            # ``cancel_requested_at``/``completed_at``. The statement is
            # byte-identical to the SQLite .sql migration so both paths
            # converge on the same final state.
            (
                "UPDATE task "
                "SET status = 'cancelled', "
                "    cancel_requested = TRUE, "
                "    cancel_requested_at = CURRENT_TIMESTAMP, "
                "    completed_at = CURRENT_TIMESTAMP "
                "WHERE status IN ('paused', 'pending') "
                "AND EXISTS ("
                "    SELECT 1 FROM job_queue_items ji "
                "    WHERE ji.job_id = task.work_id "
                "      AND ji.admission_state IN ('done', 'dead') "
                "      AND ji.deleted_at IS NULL"
                ");"
            ),
            # ── Phase 1 C2 — message_metadata side table (2026-08-25) ─
            # SQLite counterpart:
            # ``daemon/migrations/versions/20260825_000001_create_message_metadata.sql``.
            # The migration runner is a NO-OP on PostgreSQL
            # (runner.py lines 446-448), so the equivalent CREATE TABLE
            # IF NOT EXISTS + CREATE INDEX IF NOT EXISTS statements run
            # here at startup for existing PG databases. Fresh PG
            # databases pick up the table + index from
            # ``SQLModel.metadata.create_all()`` via the
            # ``MessageMetadata`` model field + ``__table_args__``
            # declaration in
            # ``daemon/repositories/message_metadata/models.py``. The
            # dual-driver contract (decisions.md D2) is "table exists
            # + index name matches" — the index name here MUST be
            # byte-identical to the SQLModel ``__table_args__`` and
            # to the SQLite migration's CREATE INDEX statement. The
            # CREATE INDEX IF NOT EXISTS makes the call idempotent on
            # re-runs.
            (
                "CREATE TABLE IF NOT EXISTS message_metadata ("
                "thread_id TEXT NOT NULL, "
                "message_id TEXT NOT NULL, "
                "created_at TEXT NOT NULL, "
                "seq INTEGER, "
                "PRIMARY KEY (thread_id, message_id)"
                ")"
            ),
            (
                "CREATE INDEX IF NOT EXISTS ix_message_metadata_thread "
                "ON message_metadata (thread_id)"
            ),
            # ── Proposal B PR1 — mission-provenance columns (2026-10-25) ─
            # The THREE additive provenance columns (proposal-b §2.1).
            # SQLite counterpart:
            # ``daemon/migrations/versions/20261025_122730_add_mission_
            # provenance_columns.sql``. The migration runner is a NO-OP
            # on PostgreSQL, so the equivalent idempotent ADD COLUMN
            # statements run here for existing PG databases; fresh PG
            # databases get the columns from
            # ``SQLModel.metadata.create_all()`` via the model fields
            # (ReportInjection / MessageMetadata). All nullable —
            # additive-only, old binaries ignore them.
            #   * report_injections.mission_id /
            #     report_injections.commissioner_instance_id — written by
            #     the PR3 ROUTING FLIP (column lands in PR1 with no
            #     writers).
            #   * message_metadata.mission_id — written by the
            #     MessageTapSlot delivery stamps via the threaded
            #     ``mission_id`` carrier (composite PK unchanged).
            "ALTER TABLE report_injections ADD COLUMN IF NOT EXISTS mission_id TEXT",
            "ALTER TABLE report_injections ADD COLUMN IF NOT EXISTS commissioner_instance_id TEXT",
            "ALTER TABLE message_metadata ADD COLUMN IF NOT EXISTS mission_id TEXT",
            # ── Proposal B PR3 (OQ-3(b)) — the commission RESOLUTION stamp.
            # Written by the guarded transition that leaves
            # ``outstanding`` (``MissionRecordRepository
            # .transition_commission_state`` — the ONE guarded UPDATE
            # the service's satisfy / abandon / supersede writes all
            # land on) for EVERY resolution (abandoned OR satisfied).
            # Nullable, default NULL
            # — "unresolved" is the honest default for an outstanding row.
            # The SQLite counterpart is
            # ``daemon/migrations/versions/20261026_060000_add_mission_commission_resolved_at.sql``;
            # the model field is ``MissionCommission.resolved_at`` in
            # ``daemon/repositories/mission_record/models.py`` (3-site pin).
            "ALTER TABLE mission_commissions ADD COLUMN IF NOT EXISTS resolved_at TEXT",
            # ── Proposal B PR2 — F1 carry: the OPEN-EPOCH partial unique
            # index (2026-10-25). At most ONE ``open`` mission_records row
            # may exist per anchor — the resolution ladder's rung-1
            # lookup returns a single row BY CONSTRUCTION once this
            # index exists. The statement order matters: the idempotent
            # normalization UPDATE runs FIRST (it closes the crash
            # window in which the job_continue lane had inserted a new
            # epoch but not yet superseded the prior one), then the
            # index is created. Both statements run in the SAME
            # transaction (the statements loop below), so the index can
            # never be created against un-normalized rows.
            # The index name + predicate MUST stay byte-identical with
            # the SQLite counterpart
            # (``daemon/migrations/versions/20261025_140000_add_mission_open_epoch_unique_index.sql``)
            # and with the SQLModel ``__table_args__`` declaration in
            # ``daemon/repositories/mission_record/models.py`` (3-site pin).
            (
                "UPDATE mission_records SET status = 'superseded' "
                f"WHERE {OPEN_EPOCH_STATUS_SQL} AND EXISTS ("
                "SELECT 1 FROM mission_records newer "
                "WHERE newer.anchor_instance_id = mission_records.anchor_instance_id "
                f"AND newer.{OPEN_EPOCH_STATUS_SQL} AND ("
                "newer.created_at > mission_records.created_at OR ("
                "newer.created_at = mission_records.created_at "
                "AND newer.mission_id > mission_records.mission_id)))"
            ),
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_mission_records_anchor_open "
                "ON mission_records (anchor_instance_id) "
                f"WHERE {OPEN_EPOCH_STATUS_SQL}"
            ),
            # ── POK write-gate ledger — the GATE-CHAIN partial unique
            # index (Wave 2 Phase 8, T8.16). At most ONE ledger row
            # per (project_id, gate_id, phase): the DB-level backstop
            # for the gate-chain idempotency (the appender used to be
            # app-level read-then-append only — a race).
            #
            # The statement is needed HERE because
            # ``SQLModel.metadata.create_all(checkfirst=True)`` does
            # NOT add an index to a table that already exists — a
            # PostgreSQL database that already carries
            # ``pok_write_gate_ledger`` (created by the Wave-1 boot)
            # would otherwise never get the index.
            #
            # The index name + predicate MUST stay byte-identical with
            # the SQLite counterpart
            # (``daemon/migrations/versions/20261124_093000_add_pok_ledger_gate_chain_unique_index.sql``)
            # and with the SQLModel ``__table_args__`` declaration in
            # ``daemon/repositories/pok/models.py`` (3-site pin).
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_pok_ledger_gate_chain "
                "ON pok_write_gate_ledger (project_id, gate_id, phase) "
                "WHERE gate_id IS NOT NULL"
            ),
            # ── Critical-notes lifecycle columns (Phase 1, 2026-09-15) ──
            # Additive columns on ``critical_notes`` per
            # architecture-recommendation §5.1. The SQLite companion is
            # ``daemon/migrations/versions/20260915_120000_critical_notes
            # _lifecycle.sql``; this block is the PostgreSQL counterpart
            # (the .sql runner is a NO-OP on PG). Fresh PG databases get
            # the columns via ``SQLModel.metadata.create_all()`` from
            # ``daemon/repositories/project/models.py::CriticalNoteModel``.
            # ``superseded_by_id`` is deliberately a SOFT self-reference
            # (no DB FK) — see the model comment for the dialect-divergence
            # rationale. ``last_reviewed_at`` is backfilled with the same
            # NULL-guarded UPDATE as the SQLite migration (idempotent).
            "ALTER TABLE critical_notes ADD COLUMN IF NOT EXISTS pinned BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE critical_notes ADD COLUMN IF NOT EXISTS pinned_at TEXT",
            "ALTER TABLE critical_notes ADD COLUMN IF NOT EXISTS pinned_by TEXT",
            "ALTER TABLE critical_notes ADD COLUMN IF NOT EXISTS superseded_by_id TEXT",
            "ALTER TABLE critical_notes ADD COLUMN IF NOT EXISTS last_reviewed_at TEXT",
            "ALTER TABLE critical_notes ADD COLUMN IF NOT EXISTS detail_ref TEXT",
            (
                "UPDATE critical_notes SET last_reviewed_at = created_at "
                "WHERE last_reviewed_at IS NULL"
            ),
            # PARTIAL indexes — NOT expressible via SQLModel/create_all
            # (reviewer #5), so BOTH PG lineages (migration-shaped and
            # create_all-shaped) converge on them HERE, and only here.
            # Names + predicates MUST stay byte-identical with the SQLite
            # companion migration.
            (
                "CREATE INDEX IF NOT EXISTS ix_critical_notes_pinned "
                "ON critical_notes(project_id, pinned) WHERE pinned = TRUE"
            ),
            (
                "CREATE INDEX IF NOT EXISTS ix_critical_notes_superseded_by_id "
                "ON critical_notes(superseded_by_id) WHERE superseded_by_id IS NOT NULL"
            ),
            # ── Drop the dead projects.critical_notes JSON column ──
            # PostgreSQL counterpart of migration
            # ``20260915_120001_drop_projects_critical_notes_json.sql``
            # (whose SQLite path is precondition-gated on ≥3.35.0 via the
            # runner's PRECONDITION mechanism; PG has supported
            # DROP COLUMN forever, so this executes unconditionally —
            # IF EXISTS keeps it idempotent). Fresh PG databases no-op
            # (create_all() never emitted the column — the Project model
            # has no such field).
            "ALTER TABLE projects DROP COLUMN IF EXISTS critical_notes",
            # ── service_tracking table (service-tool Phase 1.C.13b) ──
            # PostgreSQL counterpart of migration
            # ``daemon/migrations/versions/20260915_212810_create_service_tracking.sql``
            # (the .sql runner is a NO-OP on PG — runner.py:446-448), so
            # the CREATE TABLE + both indexes run here at startup for
            # existing PG databases. Fresh PG databases pick the table
            # + indexes up from ``SQLModel.metadata.create_all()`` via
            # the ``ServiceTracking`` model (registered by
            # ``daemon/repositories/__init__.py``); this mirror brings
            # pre-existing databases to parity. 3-SITE INDEX PATTERN:
            # the index names below MUST be byte-identical to the .sql
            # migration AND the model ``__table_args__`` — pinned by
            # ``tests/unit/repositories/test_service_tool_repository.py``
            # (the un-skipped ``test_index_name_in_manager_py`` arm).
            #
            # A11: the partial UNIQUE index
            # ``idx_service_tracking_name_active`` IS the D5 same-name
            # guard — the ``name`` column itself carries NO full unique
            # constraint (that would kill name-reuse-after-EXITED). The
            # predicate literal ``('starting','running')`` is LOCKSTEP
            # with the ``ServiceStatus`` enum values (lowercase, exact).
            #
            # A12: NO SQL DEFAULTs on the timestamp columns — the
            # Python-side ``_now_utc_iso()`` default factory is the
            # authoritative source on every insert path (PG has no
            # ``strftime``; the .sql DEFAULT clauses never execute on
            # PG because the runner is a NO-OP here).
            (
                "CREATE TABLE IF NOT EXISTS service_tracking ("
                "id BIGSERIAL PRIMARY KEY, "
                "name TEXT NOT NULL, "
                "command TEXT NOT NULL, "
                "pid INTEGER, "
                "start_time INTEGER, "
                "cwd TEXT NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'starting', "
                "started_by_instance_id TEXT NOT NULL, "
                "started_by_agent_id TEXT NOT NULL, "
                "log_path TEXT NOT NULL, "
                "exit_code INTEGER, "
                "created_at TEXT NOT NULL, "
                "updated_at TEXT NOT NULL"
                ")"
            ),
            # A11 partial UNIQUE index — the D5 same-name guard. Name
            # MUST stay byte-identical to the .sql migration and the
            # SQLModel __table_args__ (3-site pin).
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_service_tracking_name_active "
                "ON service_tracking (name) "
                "WHERE status IN ('starting','running')"
            ),
            # Plain non-unique PID index (PIDs are kernel-recycled — a
            # unique index would also reject EXITED rows carrying the
            # historical PID). Name MUST stay byte-identical (3-site pin).
            (
                "CREATE INDEX IF NOT EXISTS idx_service_tracking_pid "
                "ON service_tracking (pid)"
            ),
            # ── maintenance_runs.expected_bytes int4 → int8 widening ──
            # (incident 2026-09-28). The original ``INTEGER`` column
            # overflows at 2^31-1; legitimate >2GiB dry-run echoes (the
            # 27.2 GiB incident value 27,233,813,846) raised
            # ``psycopg.errors.NumericValueOutOfRange`` at INSERT time
            # and the router converted the audit-row failure to a 500.
            # The model at
            # ``daemon/repositories/maintenance_runs/models.py`` now
            # declares the column ``BigInteger`` so fresh Postgres
            # databases get the widened type from
            # ``SQLModel.metadata.create_all()``; existing databases
            # receive the widening via this DO block. The probe on
            # ``information_schema.columns.data_type='integer'`` makes
            # the statement idempotent on re-run — once the column is
            # ``bigint`` the WHERE filter excludes it and the block is
            # a no-op. int4→int8 is an implicit-cast widening (no ``USING``
            # required), but it is NOT a metadata-only change: PG
            # takes an ACCESS EXCLUSIVE lock and REWRITES the table —
            # trivial at 9 rows, never free at scale. There is NO
            # inner EXCEPTION handler on purpose: this is a single
            # probe-gated ALTER with no data-dependent failure mode
            # (every int4 value is representable in int8, so the
            # rewrite cannot fail on row data) — there is nothing to
            # catch, and a failure must fail loud and abort boot,
            # matching the host fail-loud convention (the JSON→JSONB
            # block's per-column EXCEPTION handler exists precisely
            # because invalid JSON IS data-dependent — a different
            # situation). The existing ``0``/``NULL`` values stay
            # lossless on rollback (the rollback path is
            # ``ALTER COLUMN ... TYPE INTEGER`` — currently safe
            # because every row fits int4). SQLite counterpart
            # (conceptual only, no schema work needed):
            # ``daemon/migrations/versions/
            # 20260928_000001_widen_maintenance_runs_expected_bytes.sql``.
            (
                "DO $$\n"
                "BEGIN\n"
                "    IF EXISTS (\n"
                "        SELECT 1 FROM information_schema.columns\n"
                "        WHERE table_schema = 'public'\n"
                "          AND table_name = 'maintenance_runs'\n"
                "          AND column_name = 'expected_bytes'\n"
                "          AND data_type = 'integer'\n"
                "    ) THEN\n"
                "        ALTER TABLE maintenance_runs "
                "ALTER COLUMN expected_bytes TYPE bigint;\n"
                "    END IF;\n"
                "END $$\n"
            ),
            # prompt_versions.artifact_class (User Directive #3 + #5B,
            # 2026-10-14, RESOLUTION-CORE — the CORE/MEMORY class
            # model). NOT NULL DEFAULT 'CORE' — the conservative
            # default is the safe bucket (every pre-directive row is
            # implicitly CORE; the loader's class-aware resolution is
            # already gated on ``artifact_class`` so the default keeps
            # the wire correct on legacy data without an
            # application-side backfill). Fresh Postgres databases get
            # the column from ``SQLModel.metadata.create_all()`` via
            # the ``PromptVersion`` SQLModel declaration at
            # ``daemon/repositories/prompt_version/models.py``;
            # existing databases need the ADD COLUMN here. The SQLite
            # counterpart lives at
            # ``daemon/migrations/versions/20261014_013702_alter_prompt_versions_add_artifact_class.sql``
            # — an ALTER + CASE-backfill migration (the column is NOT
            # in the original 20261013_214000 table-create file). The
            # ``TEXT`` type mirrors the model (``String``) — NOT NULL
            # DEFAULT keeps the conservative bucket populated, and the
            # companion UPDATE stamps MEMORY-class rows for pre-existing
            # dev DBs (artifact IN ('memory','user','growth') or
            # LIKE 'memories/%' → 'MEMORY'; everything else stays
            # 'CORE').
            (
                "ALTER TABLE prompt_versions ADD COLUMN IF NOT EXISTS "
                "artifact_class TEXT NOT NULL DEFAULT 'CORE'"
            ),
            # agent-secrets P2 phase 0 (2026-10-18):
            # ``secrets_audit.context`` — the P2 resolution/scrub
            # context tag (``'bash_env' | 'mcp_spawn' | 'tool_param' |
            # 'scrub'``, NULL for P1-era rows). Fresh PostgreSQL
            # databases get the column from
            # ``SQLModel.metadata.create_all()`` via the
            # ``SecretAuditEvent.context`` declaration at
            # ``daemon/repositories/secrets/models.py``; existing
            # databases need the ADD COLUMN here because the .sql
            # migration runner is a NO-OP on PG. Nullable, NO CHECK
            # constraint — the value set is validated at the service
            # boundary in a later P2 phase so future values stay
            # additive. No new index: the composite
            # ``idx_secrets_audit_secret_id_at`` on ``(secret_id, at)``
            # already covers the audit query path. SQLite companion
            # migration lives at
            # ``daemon/migrations/versions/20261018_000001_secrets_audit_add_context.sql``
            # (plain portable ADD COLUMN — the IF NOT EXISTS variant
            # is invalid SQLite syntax; re-run safety on the SQLite
            # lane rides the ledger + the runner's duplicate-column
            # idempotent catch, while THIS statement needs the
            # IF NOT EXISTS form because the P2 phase-0 gate proved
            # the plain form raises 42710 on PG re-run).
            (
                "ALTER TABLE secrets_audit ADD COLUMN IF NOT EXISTS "
                "context TEXT"
            ),
            # ── Project skill source tables (project-skill-loader P4) ──
            # A10 BELT-ONLY mirror for the 3 lane tables. The OPERATIVE
            # fresh-PG artifact is the pre-``create_all`` model
            # registration (manager init, the board-tables pattern) —
            # these ``CREATE TABLE IF NOT EXISTS`` statements are
            # defense-in-depth for a table-absent pre-existing-PG
            # shape where create_all somehow skipped (belt per the
            # two-artifact rule; brand-new tables need no ALTER
            # mirror). Shapes mirror the Phase-1 .sql files verbatim
            # (20261031_120000/120001/120002 — the persistent record);
            # PG variant of the embeddings column is JSON (the
            # JSONBType storage — plain JSON array of floats). Zero
            # FK clauses by the frozen A1 ruling; zero body columns
            # (P1 — manifest metadata only).
            (
                "CREATE TABLE IF NOT EXISTS project_skill_files ("
                "id TEXT PRIMARY KEY, "
                "project_id TEXT NOT NULL, "
                "root_path TEXT NOT NULL, "
                "namespace TEXT NOT NULL, "
                "name TEXT NOT NULL, "
                "address TEXT NOT NULL, "
                "description TEXT NOT NULL DEFAULT '', "
                "category TEXT, "
                "body_path TEXT NOT NULL, "
                "manifest_sha256 TEXT NOT NULL, "
                "body_sha256 TEXT NOT NULL, "
                "body_char_len INTEGER NOT NULL DEFAULT 0, "
                "manifest_json TEXT, "
                "valid BOOLEAN NOT NULL DEFAULT true, "
                "last_error TEXT, "
                "embedded_at TEXT, "
                "indexed_at TEXT NOT NULL, "
                "updated_at TEXT)"
            ),
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_psf_root_project_ns_name ON project_skill_files (root_path, project_id, namespace, name)",
            "CREATE INDEX IF NOT EXISTS idx_psf_project_id ON project_skill_files (project_id)",
            "CREATE INDEX IF NOT EXISTS idx_psf_root_path ON project_skill_files (root_path)",
            (
                "CREATE TABLE IF NOT EXISTS project_skill_embeddings ("
                "id TEXT PRIMARY KEY, "
                "skill_id TEXT NOT NULL, "
                "trigger_query TEXT NOT NULL, "
                "embedding JSON NOT NULL, "
                "created_at TEXT NOT NULL)"
            ),
            "CREATE INDEX IF NOT EXISTS idx_pse_skill_id ON project_skill_embeddings (skill_id)",
            (
                "CREATE TABLE IF NOT EXISTS project_skill_usage_records ("
                "id TEXT PRIMARY KEY, "
                "skill_id TEXT NOT NULL, "
                "project_id TEXT NOT NULL, "
                "instance_id TEXT NOT NULL, "
                "agent_id TEXT NOT NULL, "
                "task_message TEXT, "
                "selected BOOLEAN NOT NULL DEFAULT false, "
                "applied BOOLEAN NOT NULL DEFAULT false, "
                "task_succeeded BOOLEAN NOT NULL DEFAULT false, "
                "iterations INTEGER NOT NULL DEFAULT 0, "
                "duration_seconds INTEGER NOT NULL DEFAULT 0, "
                "fallback BOOLEAN NOT NULL DEFAULT false, "
                "feedback_applied BOOLEAN, "
                "feedback_note TEXT, "
                "created_at TEXT NOT NULL)"
            ),
            "CREATE INDEX IF NOT EXISTS idx_psur_skill_id ON project_skill_usage_records (skill_id)",
            "CREATE INDEX IF NOT EXISTS idx_psur_instance_id ON project_skill_usage_records (instance_id)",
            "CREATE INDEX IF NOT EXISTS idx_psur_instance_feedback ON project_skill_usage_records (instance_id, feedback_applied)",
            "CREATE INDEX IF NOT EXISTS idx_psur_skill_created ON project_skill_usage_records (skill_id, created_at)",
            # ── Memoir Store v1 (memoir P1) ──
            # The PG-only ``tsv`` generated column + its GIN index.
            #
            # WHY THIS IS AN ENSURE AND NOT A MODEL: SQLite has no
            # ``to_tsvector``, so a generated column in the SQLModel
            # would break every SQLite boot. The four memoir TABLES are
            # created by the model registration above (create_all); the
            # ``tsv`` COLUMN is the one artifact the ORM cannot express,
            # so it is added here — the house precedent for a column
            # added to a create_all-created table
            # (``ALTER TABLE ... ADD COLUMN IF NOT EXISTS`` at
            # :9481-9484, ``secrets_audit.context``).
            #
            # THE TWO-ARGUMENT to_tsvector IS MANDATORY (D1.4 / AM-8):
            # ``to_tsvector(regconfig, text)`` is IMMUTABLE and legal in
            # a ``GENERATED ... STORED`` expression, while the
            # one-argument ``to_tsvector(text)`` is STABLE and
            # PostgreSQL REJECTS it ("generation expression is not
            # immutable") — proven on PG 16.15 during phase 1.
            #
            # PLACEMENT IS AN AUDITABILITY / OWNERSHIP CHOICE ONLY —
            # ORDER IS NOT A CONTAINMENT MEASURE (D1.5 / AM-9, overturned
            # by the architect delta ``bc491ab54``): the ensure is ONE
            # transaction over ONE shared statement list, executed by
            # this method's own loop with NO per-statement try/except
            # (the house fail-loud semantics, :8259-8265). A failure in
            # ANY entry — the memoir statements OR an inherited lane's —
            # rolls the whole ensure back and ABORTS THE BOOT. Placing
            # the memoir statements last does NOT reduce the blast
            # radius. Per-statement isolation inside the shared ensure is
            # a HOUSE-PATTERN CHANGE, routed OUT of this lane.
            (
                "ALTER TABLE memoir_episodes ADD COLUMN IF NOT EXISTS tsv "
                "tsvector GENERATED ALWAYS AS (to_tsvector('english', "
                "coalesce(title,'') || ' ' || body)) STORED"
            ),
            (
                "CREATE INDEX IF NOT EXISTS idx_memoir_episodes_tsv "
                "ON memoir_episodes USING GIN (tsv)"
            ),
            # ── Memoir Store v2 Phase 1 (memoir v2 P1) ──
            # TWO entries: the DDL evolution of the EXISTING
            # ``memoir_episodes`` table and the cutover-bounded legacy
            # seed. The SIX brand-new v2 tables need NO ensure entry
            # (V2-D 1.2) — ``create_all`` owns them via the model
            # registration above.
            #
            # (1) THE DDL — four columns on ``memoir_episodes``:
            #     ``poignancy_status`` (TEXT, NULL), ``poignancy``
            #     (INTEGER, NULL), ``poignancy_attempts`` (INTEGER NOT
            #     NULL DEFAULT 0) and ``reflected_at`` (TIMESTAMPTZ,
            #     NULL).
            #
            #     ``TIMESTAMPTZ`` IS MANDATORY (C1 / V2-26): the model
            #     declares ``reflected_at`` as ``DateTime(timezone=True)``,
            #     and ``DATETIME`` is SQLite-specific — it is a DDL
            #     SYNTAX ERROR on PostgreSQL and would ABORT EVERY PG
            #     BOOT. The SQLite counterpart declares it ``DATETIME``
            #     (SQLite's own spelling of the same affinity).
            #
            #     ``IF NOT EXISTS`` LIVES ONLY HERE: the companion .sql
            #     migration MUST use the plain ``ADD COLUMN`` form,
            #     because SQLite has no ``ADD COLUMN IF NOT EXISTS`` and
            #     the bare form would break every fresh-SQLite boot
            #     (V2-D 1.1 / V2-21).
            #
            # (2) THE DML — the cutover-bounded legacy seed (SF11 /
            #     V2-33): rows written BEFORE the cutover are stamped
            #     ``poignancy_status='legacy'`` so the v2 scoring worker
            #     can tell "never scored" (NULL) from "predates the
            #     cutover" ('legacy'). The literal is SPACE-SEPARATED and
            #     carries an EXPLICIT UTC OFFSET (``'2026-11-09 00:00:00+00'``):
            #     this method is POSTGRES-ONLY (the SQLite counterpart is a
            #     migration) and ``created_at`` is ``timestamptz``, so a bare
            #     timestamp literal would be read in the SESSION TimeZone and
            #     the cutover would silently move with the connection zone.
            #     The 'T' separator is also avoided: the companion SQLite
            #     migration compares LEXICOGRAPHICALLY and 'T' (0x54) > ' '
            #     (0x20) would misclassify the day.
            #
            # PLACEMENT IS AN AUDITABILITY / OWNERSHIP CHOICE ONLY —
            # ORDER IS NOT A CONTAINMENT MEASURE (D1.5 / AM-9): the
            # ensure is ONE transaction over ONE shared statement list,
            # executed by this method's own loop with NO per-statement
            # try/except. A failure in ANY entry — the memoir statements
            # OR an inherited lane's — rolls the whole ensure back and
            # ABORTS THE BOOT.
            (
                "ALTER TABLE memoir_episodes "
                "ADD COLUMN IF NOT EXISTS poignancy_status TEXT, "
                "ADD COLUMN IF NOT EXISTS poignancy INTEGER, "
                "ADD COLUMN IF NOT EXISTS poignancy_attempts INTEGER "
                "NOT NULL DEFAULT 0, "
                "ADD COLUMN IF NOT EXISTS reflected_at TIMESTAMPTZ"
            ),
            (
                "UPDATE memoir_episodes SET poignancy_status = 'legacy' "
                "WHERE poignancy_status IS NULL "
                "AND created_at < '2026-11-09 00:00:00+00'"
            ),
            # ── POK Phase 2 — trust tier (addendum T-1, 2026-11-07) ──
            # ``project_operating_knowledge.source_tier`` — the
            # write/mutation AUTHORITY class (agent | curated;
            # ``curated`` = the dev-curated immutable reference band,
            # write/supersede/flip curator-only per A-9). Phase 2 lands
            # POST-Phase-1-promote ⇒ the live PG table already exists
            # and ``create_all`` cannot add columns to existing tables,
            # so the column arrives HERE (the v0.25.4-era ensure
            # precedent for a column added to a create_all-created
            # table). Fresh PG databases get it from the model field
            # (``daemon/repositories/pok/models.py``, CHECK mirrored in
            # ``__table_args__``). SQLite counterpart:
            # ``daemon/migrations/versions/20261107_110003_add_pok_
            # source_tier.sql`` (the runner is a NO-OP on PG). The
            # DEFAULT 'agent' backfills every Phase-1 row in place —
            # the DEFAULT satisfies the CHECK (proven empirically on a
            # throwaway SQLite before landing; the fresh-SQLite breaker
            # lesson). Named ``source_tier`` NOT ``tier``: the admission
            # vocabulary owns "tier". ZERO guideline content anywhere in
            # the migration lane — seeding is the tool lane (addendum
            # T-5), never SQL backfill.
            (
                "ALTER TABLE project_operating_knowledge ADD COLUMN IF NOT EXISTS "
                "source_tier TEXT NOT NULL DEFAULT 'agent' "
                "CHECK (source_tier IN ('agent', 'curated'))"
            ),
            # board-quick-ref-ids (2027-01-02): board_items quick-ref
            # columns — OPAQUE pointers to the RUNNING job/instance the
            # item describes (NOT a second linked-job list). NULL means no
            # running item is attached. Fresh PG databases get them from
            # SQLModel.metadata.create_all() via the BoardItem SQLModel
            # declaration at daemon/models/board.py; existing databases
            # need the ADD COLUMN here. SQLite counterpart:
            # daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql
            (
                "ALTER TABLE board_items ADD COLUMN IF NOT EXISTS "
                "quick_ref_job_id TEXT"
            ),
            (
                "ALTER TABLE board_items ADD COLUMN IF NOT EXISTS "
                "quick_ref_instance_id TEXT"
            ),
        ]
        with self._engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))

        # Backfill UPDATEs that reference the legacy ``status`` column.
        # Phase 5 of the Job-as-Queue-Proxy refactor dropped
        # ``job_queue_items.status``; on databases that have already
        # applied that drop, running ``UPDATE … WHERE status = …``
        # raises ``sqlalchemy.exc.ProgrammingError`` (``UndefinedColumn``).
        # We catch that specific failure and log at DEBUG so legacy
        # databases continue to backfill while post-Phase-5 databases
        # silently skip the now-meaningless statements.
        #
        # Each statement gets its OWN transaction (a fresh
        # ``with self._engine.begin() as conn:`` per loop iteration)
        # because a failed UPDATE in PostgreSQL leaves the surrounding
        # transaction in ``InFailedSqlTransaction`` state — subsequent
        # statements in the same ``.begin()`` block would then raise
        # ``InternalError`` regardless of which SQL they run. Per-statement
        # transactions give each UPDATE its own commit-or-rollback scope.
        import sqlalchemy.exc

        legacy_status_backfill = [
            "UPDATE job_queue_items SET admission_state = 'queued' WHERE status = 'pending' AND admission_state = 'queued'",
            "UPDATE job_queue_items SET admission_state = 'active' WHERE status IN ('processing', 'paused') AND admission_state = 'queued'",
            # Phase 7c: populate ``terminal_reason`` alongside
            # ``admission_state='done'`` so legacy rows that survive
            # the column drop carry the discriminator the Phase 7c
            # ``JobResponse`` resolver reads. The status→reason
            # mapping mirrors ``_derive_terminal_reason``.
            "UPDATE job_queue_items SET admission_state = 'done', terminal_reason = status WHERE status = 'completed' AND admission_state = 'queued'",
            "UPDATE job_queue_items SET admission_state = 'done', terminal_reason = status WHERE status = 'failed' AND admission_state = 'queued'",
            "UPDATE job_queue_items SET admission_state = 'done', terminal_reason = status WHERE status = 'cancelled' AND admission_state = 'queued'",
            "UPDATE job_queue_items SET admission_state = 'dead' WHERE status = 'dead_letter' AND admission_state = 'queued'",
        ]
        for stmt in legacy_status_backfill:
            try:
                with self._engine.begin() as conn:
                    conn.execute(text(stmt))
            except sqlalchemy.exc.ProgrammingError as status_err:
                err_msg = str(status_err).lower()
                if "does not exist" in err_msg or "undefinedcolumn" in err_msg:
                    logger.debug(
                        "Legacy `status` column already dropped; "
                        "skipping backfill statement: %s",
                        stmt[:80],
                    )
                else:
                    raise
            except sqlalchemy.exc.InternalError as status_err:
                # ``InFailedSqlTransaction`` from psycopg arrives as
                # ``InternalError`` (not ``ProgrammingError``) when a
                # prior statement in this batch aborted the transaction.
                # Treat the same as ``UndefinedColumn`` — the legacy
                # ``status`` column is gone, so none of these UPDATEs can
                # run on post-Phase-5 databases. Logged once at DEBUG.
                err_msg = str(status_err).lower()
                if (
                    "does not exist" in err_msg
                    or "undefinedcolumn" in err_msg
                    or "infailedsqltransaction" in err_msg
                    or "current transaction is aborted" in err_msg
                ):
                    logger.debug(
                        "Legacy `status` column already dropped; "
                        "skipping backfill statement: %s",
                        stmt[:80],
                    )
                else:
                    raise

        # ── Phase 7c (continued) / Bug F3: backfill NULL terminal_reason ──
        # Bug F3 fix (Phase 2 of defer-seam bugfix, 2026-06-30): the
        # ``list_work(status="completed")`` / ``"failed"`` / ``"cancelled"``
        # filters now consult ``terminal_reason`` on the
        # ``admission_state='done'`` path. Rows that pre-date the F3
        # fix may still have ``terminal_reason IS NULL`` even though
        # they are in a terminal state — those rows would silently
        # vanish from the F3 status filter (only ``completed`` would
        # see them via the ``OR terminal_reason IS NULL`` clause; the
        # ``failed`` and ``cancelled`` filters would drop them
        # entirely).
        #
        # Backfill rule (per F3 spec):
        #   * If ``error_message IS NOT NULL AND error_message != ''``:
        #     set ``terminal_reason = 'failed'`` (the row had a
        #     non-empty legacy error message, so it almost certainly
        #     terminated via the FAILED path).
        #   * Otherwise: set ``terminal_reason = 'completed'`` (the
        #     default for NULL ``terminal_reason`` rows per the legacy
        #     ``done → completed`` map in
        #     ``_ADMISSION_TO_LEGACY_STATUS``).
        #
        # Both statements are gated on ``admission_state='done' AND
        # terminal_reason IS NULL`` so re-runs are idempotent — once a
        # row has its ``terminal_reason`` populated, subsequent runs
        # skip it.
        #
        # On Phase 5+ databases ``error_message`` was DROPPED — the
        # first UPDATE would raise ``UndefinedColumn``. The same
        # try/except pattern used for the ``legacy_status_backfill``
        # above catches that and silently skips the statement so
        # Phase 5+ databases still backfill NULLs to ``completed``
        # (the safe default — better to surface under ``completed``
        # than to vanish entirely). On pre-Phase-5 databases the
        # error-message-aware UPDATE runs and stamps ``failed`` where
        # the legacy error_message was non-empty.
        terminal_reason_backfill = [
            # Pre-Phase-5 legacy backfill: rows with a non-empty
            # legacy ``error_message`` are stamped as 'failed'. The
            # ``error_message`` column is dropped by Phase 5; the
            # try/except below silently skips this UPDATE on Phase 5+
            # databases so the second UPDATE (default to 'completed')
            # is the sole backfill.
            "UPDATE job_queue_items SET terminal_reason = 'failed' "
            "WHERE admission_state = 'done' AND terminal_reason IS NULL "
            "AND error_message IS NOT NULL AND error_message != ''",
            # Phase 5+ safe-default backfill: any remaining NULLs
            # (rows that survived the Phase 5 drop without ever having
            # ``terminal_reason`` populated) are stamped as
            # 'completed'. This matches the lossy legacy ``done →
            # completed`` mapping the resolver uses for rows that
            # don't have ``terminal_reason`` set.
            "UPDATE job_queue_items SET terminal_reason = 'completed' "
            "WHERE admission_state = 'done' AND terminal_reason IS NULL",
        ]
        for stmt in terminal_reason_backfill:
            try:
                with self._engine.begin() as conn:
                    conn.execute(text(stmt))
            except sqlalchemy.exc.ProgrammingError as tr_err:
                # Only swallow UndefinedColumn errors raised against the
                # ``error_message`` column specifically — the substring
                # ``"does not exist"`` is too broad (it also matches
                # "relation does not exist", "type does not exist",
                # etc.) and would silently mask unrelated schema drift.
                # ``error_message`` was dropped by Phase 5, so this
                # branch fires on Phase 5+ databases; pre-Phase-5
                # schemas succeed without entering the except block.
                #
                # NOTE: ``InFailedSqlTransaction`` is unreachable here
                # because each statement runs in its own connection /
                # transaction (``with self._engine.begin() as conn``
                # opens a fresh transaction per loop iteration) — a
                # failure in one iteration cannot poison the next.
                err_msg = str(tr_err).lower()
                if "column" in err_msg and (
                    "does not exist" in err_msg or "undefinedcolumn" in err_msg
                ):
                    logger.debug(
                        "Legacy `error_message` column already dropped "
                        "(Phase 5+); skipping terminal_reason backfill "
                        "statement: %s",
                        stmt[:80],
                    )
                else:
                    raise

        # Phase 2 / clipboard-image-chat (council NEEDS-FIXES, 2026-09-19,
        # C2-f migration sweep): on databases that pre-date the
        # dedicated ``image_refs`` column, ref-style entries
        # (canonical ``/api/tmp_images/<32hex>`` URLs or the
        # ``tmpimg://<32hex>`` alias) may still live on the
        # ``images`` JSONB column (the round-2 schema overloaded both
        # channels onto ``images``). Detect rows where the entries
        # look like REFs (not data-URIs) and migrate them to the new
        # ``image_refs`` column so the worker-claim seam loads them
        # via ``ProcessingContext.image_refs``. Best-effort:
        # ``jsonb_array_elements_text`` with a regex predicate
        # distinguishes refs from legacy data-URIs.
        #
        # Discriminator: a REF is any string starting with
        # ``/api/tmp_images/`` OR ``tmpimg://`` (NEVER a
        # ``data:image/...;base64,...`` — legacy data-URI path is
        # preserved). An entry that is a ref lands on
        # ``image_refs``; the entry stays on ``images`` if and only
        # if it is a legacy data-URI.
        #
        # Idempotent: a row whose ``image_refs`` is already populated
        # AND whose ``images`` no longer carries a ref entry is left
        # untouched. Subsequent runs no-op.
        self._migrate_overloaded_image_refs_rows()

        # ── Slice ⑥ drift_events index parity (2026-10-07, v0.18.0 fix) ──
        # The v0.18.0 release shipped the DriftEvent SQLModel
        # (``daemon/plugin_subsystem/drift_event_publisher.py``) without
        # ``__table_args__`` Index declarations AND shipped the SQLite
        # companion migration
        # (``daemon/migrations/versions/20261007_000001_create_drift_events.sql``)
        # with three CREATE INDEX statements. The migration comment
        # claimed "both dialects converge" — FALSE on PostgreSQL because:
        #
        #   1. SQLModel.metadata.create_all() is a no-op for tables that
        #      already exist (existing PG databases skip emit entirely),
        #      AND it can only emit indexes declared in the model's
        #      ``__table_args__`` (the model had zero — they were never
        #      going to land on a fresh PG DB either).
        #   2. ``MigrationRunner.run_pending_migrations`` is a NO-OP on
        #      non-SQLite engines (``runner.py:721-726``); the schema
        #      migrations ledger is intentionally a no-op on PG.
        # Net: live PG had the table + PK + NOT NULL constraints and
        # ZERO of the three indexes (pg_indexes confirmed PK only).
        #
        # This block is the explicit PG ensure path. ``CREATE INDEX IF
        # NOT EXISTS`` is idempotent — present indexes are clean no-ops
        # (Postgres reports ``0`` rows-affected); missing indexes are
        # built. Fresh PG databases also get the indexes via the
        # model's new ``__table_args__`` declaration (single canonical
        # name set; this block + ``__table_args__`` agree byte-for-byte,
        # pinned by ``tests/migration/test_drift_events_index_parity
        # .py::test_model_and_migration_agree_on_index_names``).
        #
        # The names MUST stay byte-identical to the DriftEvent model's
        # ``__table_args__`` AND to the SQLite migration's CREATE INDEX
        # statements (the dual-driver contract — decisions.md D2 is
        # "table exists + index name matches"). Renaming any index
        # here without updating both sides is rejected by the parity
        # test.
        #
        # SQLite counterpart:
        # ``daemon/migrations/versions/20261007_000001_create_drift_events.sql``.
        # Runs every daemon startup on PG only; SQLite never reaches
        # this list (gated by ``is_postgres`` at the call site).
        drift_index_statements = (
            # ix_drift_events_plugin — backs DriftEventRepository.list_unresolved(plugin=…)
            # AND .latest_for_plugin(plugin) WHERE plugin=? predicates.
            (
                "CREATE INDEX IF NOT EXISTS ix_drift_events_plugin "
                "ON drift_events(plugin)"
            ),
            # ix_drift_events_plugin_divergence — composite, backs the
            # engine's DELETE-WHERE resolution predicate
            # (DriftEventRepository.resolve: WHERE plugin=? AND
            # divergence_id=?) AND any future composite reads.
            (
                "CREATE INDEX IF NOT EXISTS ix_drift_events_plugin_divergence "
                "ON drift_events(plugin, divergence_id)"
            ),
            # ix_drift_events_observed_at — backs
            # DriftEventRepository.list_unresolved's ORDER BY
            # observed_at walk (oldest-first verdicts; engine sweepers).
            (
                "CREATE INDEX IF NOT EXISTS ix_drift_events_observed_at "
                "ON drift_events(observed_at)"
            ),
        )
        with self._engine.begin() as conn:
            for stmt in drift_index_statements:
                conn.execute(text(stmt))
        logger.info(
            "_ensure_postgres_columns: drift_events index ensure complete "
            "(ix_drift_events_plugin, ix_drift_events_plugin_divergence, "
            "ix_drift_events_observed_at — CREATE INDEX IF NOT EXISTS is "
            "idempotent)"
        )

        # ── resource-cost-control Phase 1 / observability: INTEGER → BOOLEAN ──
        # Three boolean columns shipped in v0.25.0 with the wrong
        # ``sa_column=Column(..., Integer, nullable=False)`` override on
        # their SQLModel declarations
        # (``daemon/models/resource_monitor.py``); ``SQLModel.metadata.create_all``
        # emitted ``INTEGER`` on PostgreSQL, the flusher bound Python
        # ``bool`` values, and the resulting
        # ``DatatypeMismatch: column "estimated" is of type integer but
        # expression is of type boolean`` raised on every flush window.
        # The ``_tier_write`` amplifier escalated the failure to a
        # whole-transaction rollback — 2.5 h of write-path data loss.
        #
        # The SQLModel declarations are now ``Boolean`` (so fresh PG
        # databases get the correct type via ``create_all``), but
        # ``create_all`` is a no-op for tables that already exist; the
        # existing live columns need a one-time ALTER. The probe-gated
        # block below runs on EVERY boot and is a no-op once the
        # columns are already ``boolean`` (idempotent under repeated
        # boot). The ``USING (col <> 0)`` cast maps every NONZERO
        # integer to TRUE and 0 to FALSE (NULL stays NULL; the columns
        # are NOT NULL).
        #
        # CONCURRENCY (stated accurately): the information_schema probe
        # and the ALTER are NOT atomic — there is no advisory lock
        # between them. Two boots racing the same columns can both pass
        # the probe; the second's ALTER then blocks on the first's
        # ACCESS EXCLUSIVE lock and, once the first commits, runs
        # against an already-``boolean`` column (``USING (col <> 0)``
        # on a boolean has no valid operator) and ABORTS ITS BOOT
        # LOUDLY. That is a loud failure, not silent corruption; the
        # next boot re-probes, sees ``boolean``, and no-ops (self-heal
        # on restart). A single boot that wins the probe converts
        # exactly once.
        #
        # Audit-trail mirror:
        # ``daemon/migrations/versions/20261019_120822_alter_resource_monitor_booleans.sql``
        # is MANUAL: TRUE — the runner never auto-applies it
        # (runner.py:737-746). It is the operator/audit document; this
        # runtime hook is the source of truth.
        #
        # Shared-file flag: this method (``_ensure_postgres_columns``)
        # is the documented convention for ALL PG schema evolution that
        # the .sql runner cannot carry — the
        # ``maintenance_runs.expected_bytes`` widening (20260928),
        # ``job_queue_items.admission_state`` (20260628), etc. live
        # here for the same reason. The block is additive only — no
        # restructuring, no edits to existing entries. If the
        # boot-orphan-sweep commission is editing this method in
        # parallel, re-sequence before the merge.
        if (
            self._ensemble_config is not None
            and self._ensemble_config.is_postgres
        ):
            # Three (table, column, new_default) tuples — same shape
            # applied identically. The probe on
            # ``information_schema.columns.data_type='integer'`` makes
            # the conversion a no-op once the column is already
            # ``boolean``. Each conversion is the three-step form
            # (DROP DEFAULT → TYPE boolean USING (col <> 0) →
            # SET DEFAULT), which is safe on a default-bearing column:
            # every NONZERO integer → TRUE, 0 → FALSE, NULL stays NULL.
            _resource_monitor_bool_repair = (
                (
                    "resource_instance_sample",
                    "estimated",
                    True,  # documented default (NOT NULL DEFAULT true)
                ),
                (
                    "resource_limit_policy",
                    "enabled",
                    False,  # documented default (NOT NULL DEFAULT false)
                ),
                (
                    "resource_limit_policy",
                    "user_gated",
                    True,  # documented default (NOT NULL DEFAULT true)
                ),
            )
            _bool_repair_applied: list[str] = []
            _bool_repair_already_ok: list[str] = []
            _bool_repair_unrecognised: list[str] = []
            _bool_repair_missing: list[str] = []
            try:
                with self._engine.begin() as conn:
                    for tbl, col, new_default in _resource_monitor_bool_repair:
                        probe = conn.execute(
                            text(
                                "SELECT data_type FROM information_schema.columns "
                                "WHERE table_schema = 'public' "
                                "  AND table_name = :t "
                                "  AND column_name = :c"
                            ),
                            {"t": tbl, "c": col},
                        ).first()
                        if probe is None:
                            # Table or column absent — fresh-DB path,
                            # SQLModel create_all handles it. Skip
                            # silently (drift_events index parity
                            # convention).
                            _bool_repair_missing.append(f"{tbl}.{col}=missing")
                            continue
                        if str(probe[0]).lower() == "boolean":
                            # Already boolean — the repeated-boot
                            # idempotency surface.
                            _bool_repair_already_ok.append(
                                f"{tbl}.{col}={probe[0]}"
                            )
                            continue
                        if str(probe[0]).lower() != "integer":
                            # UNRECOGNISED type — neither ``boolean``
                            # nor ``integer`` (e.g. a drifted
                            # ``bigint``/``smallint``/``text``). This
                            # is NOT "already OK": the flusher binds
                            # Python ``bool``, so a non-boolean
                            # column breaks the write path exactly the
                            # way the INTEGER defect did. It is
                            # surfaced distinctly (its own bucket +
                            # a WARNING naming the type) instead of
                            # being silently lumped in with the
                            # boolean no-op. It is NOT auto-converted:
                            # the repair cast is integer-specific and
                            # reshaping an unknown column is an
                            # operator decision, not a boot-time
                            # side effect.
                            _bool_repair_unrecognised.append(
                                f"{tbl}.{col}={probe[0]}"
                            )
                            logger.warning(
                                "_ensure_postgres_columns: resource_monitor "
                                "column %s.%s has UNRECOGNISED type %r — "
                                "not boolean and not integer; NOT converted "
                                "and NOT reported as already-OK (the "
                                "boolean write path needs a native "
                                "boolean column)",
                                tbl,
                                col,
                                probe[0],
                            )
                            continue
                        # Three-step per-column conversion (review F1a).
                        # The combined single-statement form
                        # (``TYPE ... , SET DEFAULT ...``) FAILS on a
                        # default-bearing column: PostgreSQL refuses
                        # the TYPE change when the EXISTING default
                        # cannot be auto-cast (DatatypeMismatch, 42804).
                        # The live prod shape is INTEGER NOT NULL with
                        # NO server default (``Field(default=True)`` is
                        # a Python-side ORM default, not a DDL default),
                        # but the legacy SQLite migration declares
                        # DEFAULT 1 and a future re-shape could carry a
                        # default — so handle both:
                        #   1. DROP DEFAULT — hoists any existing
                        #      old-type default out of the way. It is a
                        #      no-op when the column has no default.
                        #   2. TYPE boolean USING (c <> 0) — every
                        #      NONZERO integer is TRUE, 0 is FALSE,
                        #      NULL stays NULL (the column is NOT NULL).
                        #   3. SET DEFAULT <lit> — restores the
                        #      documented default for INSERTs that omit
                        #      the column.
                        _default_lit = "true" if new_default else "false"
                        conn.execute(
                            text(
                                f"ALTER TABLE {tbl} "
                                f"ALTER COLUMN {col} DROP DEFAULT"
                            )
                        )
                        conn.execute(
                            text(
                                f"ALTER TABLE {tbl} "
                                f"ALTER COLUMN {col} TYPE boolean "
                                f"USING ({col} <> 0)"
                            )
                        )
                        conn.execute(
                            text(
                                f"ALTER TABLE {tbl} "
                                f"ALTER COLUMN {col} "
                                f"SET DEFAULT {_default_lit}"
                            )
                        )
                        _bool_repair_applied.append(f"{tbl}.{col}")
            except Exception as exc:
                # Fail-loud is DELIBERATE: a failed PG repair leaves
                # the write path broken (the v0.25.0 defect class).
                # This block follows a THIRD convention — the host
                # method carries two (additive DDL is best-effort and
                # logs-and-continues; tuning-only ALTERs never
                # boot-block per FIX-3). A CORRECTNESS ALTER is
                # neither: abort the boot, surface the cause, let the
                # operator fix and retry. FIX-3 (tuning-only ALTERs
                # never boot-block) does NOT apply here — silent
                # continuation would mask a regression that leaves
                # the flusher writing to an INTEGER column.
                logger.error(
                    "_ensure_postgres_columns: resource_monitor INTEGER→"
                    "BOOLEAN conversion FAILED (%s: %s) — write path "
                    "remains broken; aborting boot",
                    type(exc).__name__,
                    str(exc)[:200],
                )
                raise
            logger.info(
                "_ensure_postgres_columns: resource_monitor boolean repair "
                "complete (applied=%s, already_ok=%s, unrecognised=%s, "
                "missing=%s)",
                _bool_repair_applied,
                _bool_repair_already_ok,
                _bool_repair_unrecognised,
                _bool_repair_missing,
            )

        # ── Section 1 / vacuum-maintenance: ensure autovacuum reloptions ──
        # Backend-DB-space reclamation (commission
        # ``backend-db-space-reclamation``). Tightens the
        # autovacuum cadence on the LangGraph checkpoint trio
        # (checkpoints / checkpoint_writes / checkpoint_blobs) — the
        # documented prod-scale bloat source. PG stock
        # ``autovacuum_vacuum_scale_factor = 0.20`` (20% of
        # ``n_live_tup``) is too coarse for tables that experience
        # ~10x-100x more dead-tuple churn than live inserts; the
        # observed behavior is autovacuum lagging on the high-water
        # mark and the next manual sweep seeing an oversized
        # dead-tuple queue.
        #
        # Why the reloptions live here (not in the .sql migration
        # ledger): the checkpoint tables are NOT in the SQLModel
        # ``metadata.create_all`` path — they are created by
        # ``AsyncPostgresSaver.setup()`` (langgraph 1.0.9
        # ``MIGRATIONS`` list, embedded DDL). The ``*.sql``
        # migration runner is a SQLite-only by-design (runner.py:
        # 719-727); PG schema evolution lands here. The .sql file
        # (``daemon/migrations/versions/20261011_102502_set_checkpoint
        # _trio_autovacuum_reloptions.sql``) exists for the standard
        # 79-file discoverability contract — the runtime block
        # below is the source of truth.
        #
        # PLACEMENT OF EXECUTION: the reloptions ALTER targets tables
        # that may not exist yet at this point. On first boot the
        # PG checkpoint tables are created LATER, by
        # ``AsyncPostgresSaver.setup()`` which runs inside
        # ``EnsembleManager.initialize()`` (called by the lifespan
        # startup, AFTER ``__init__`` returns). The per-table probe
        # (``pg_class WHERE relname = tbl``) makes the runtime
        # tolerant of both orderings: on first boot the probe finds
        # no rows → skip; on subsequent boots the probe finds the
        # tables → apply. ``ALTER TABLE ... SET (...)`` is
        # metadata-only (no ACCESS EXCLUSIVE lock, no rewrite), so
        # applying it any time after the saver runs is safe — we
        # don't need to chase the saver-setup timing exactly.
        #
        # IDEMPOTENCY: ``ALTER TABLE ... SET (...)`` is fully
        # idempotent on PG (matches PG stock's settable-reloptions
        # semantics — re-applying the same value is a no-op). The
        # per-table probe + ``reloptions``-presence check adds
        # belt-and-braces against (a) tables missing because the
        # saver setup never ran (e.g. dev boot with no agent
        # activity), (b) prior runs that already applied the
        # settings.
        if not (
            self._ensemble_config is not None
            and self._ensemble_config.is_postgres
        ):
            pass  # SQLite path: no checkpoint trio, no-op
        else:
            # ``autovacuum_vacuum_scale_factor=0.05`` + ``autovacuum_vacuum_threshold=1000``
            # The threshold floor (1000) keeps small-table behavior sane:
            # a 50-row table does not get vacuumed every 5 live-tuple
            # inserts. ``format(%I, tbl)`` quotes identifiers — the
            # catalog enforces identifier chars but table names with
            # mixed case MUST be quoted.
            checkpoint_reloptions = (
                "autovacuum_vacuum_scale_factor = 0.05, "
                "autovacuum_vacuum_threshold = 1000"
            )
            checkpoint_trio = (
                "checkpoints",
                "checkpoint_writes",
                "checkpoint_blobs",
            )
            applied = 0
            skipped_missing = 0
            skipped_pre_set = 0
            # FIX-3: tuning-only ALTERs (autovacuum reloptions) MUST
            # never boot-block. A permission-denied ALTER would
            # otherwise propagate through ``_ensure_postgres_columns``
            # into ``InstanceManager.__init__`` and brick the daemon
            # at boot. Log WARNING on failure and continue — the
            # daemon comes up without the tuning and the operator
            # can grant + retry on the next boot.
            try:
                with self._engine.begin() as conn:
                    for tbl in checkpoint_trio:
                        present = conn.execute(
                            text(
                                "SELECT 1 FROM pg_class "
                                "WHERE relname = :t AND relkind IN ('r', 'p')"
                            ),
                            {"t": tbl},
                        ).first()
                        if present is None:
                            skipped_missing += 1
                            continue
                        # Probe reloptions for the desired key to avoid a
                        # no-op ALTER storm on every boot. The probe reads
                        # ``pg_class.reloptions`` and matches the literal
                        # key. NOT present => apply the SET; present =>
                        # skip (already configured by a prior boot).
                        relopt = conn.execute(
                            text(
                                "SELECT reloptions FROM pg_class "
                                "WHERE relname = :t AND relkind IN ('r', 'p')"
                            ),
                            {"t": tbl},
                        ).first()
                        already_set = False
                        if relopt is not None and relopt[0] is not None:
                            # reloptions is an array of ``key=value`` strings.
                            # Check if the desired key is already configured.
                            for raw in relopt[0]:
                                if raw.startswith(
                                    "autovacuum_vacuum_scale_factor="
                                ):
                                    already_set = True
                                    break
                        if already_set:
                            skipped_pre_set += 1
                            continue
                        conn.execute(
                            text(
                                f"ALTER TABLE {tbl} "
                                f"SET ({checkpoint_reloptions})"
                            )
                        )
                        applied += 1
            except Exception as exc:
                logger.warning(
                    "_ensure_postgres_columns: checkpoint trio "
                    "autovacuum reloptions ensure FAILED (%s: %s) — "
                    "continuing boot without tuning; fix on next boot "
                    "after granting permission or resolving the cause",
                    type(exc).__name__,
                    str(exc)[:200],
                )
                return  # do not emit the success summary line below
            if applied or skipped_missing or skipped_pre_set:
                logger.info(
                    "_ensure_postgres_columns: checkpoint trio "
                    "autovacuum reloptions ensure complete "
                    "(applied=%d, already_set=%d, table_missing=%d)",
                    applied,
                    skipped_pre_set,
                    skipped_missing,
                )

    def _migrate_overloaded_image_refs_rows(self) -> None:
        """One-time migration: move refs out of ``images`` into
        ``image_refs`` (council NEEDS-FIXES, C2-f).

        Pre-fix schema: the ``images`` JSONB column carried BOTH legacy
        data-URI entries AND clipboard ref entries — the round-2
        overload that the council verdict pinned as a bug. The dedicated
        ``image_refs`` column was added on top, but pre-fix rows keep
        refs in ``images`` until this sweep runs.

        Sweep logic: for every ``message_queue`` row whose
        ``images`` JSONB array contains at least one entry matching
        the REF shape (``/api/tmp_images/<32hex>`` or
        ``tmpimg://<32hex>``), move the ref entries to ``image_refs``
        and remove them from ``images``.

        Failure semantics: fail-loud is DELIBERATE — this method does
        NOT catch exceptions: a failed sweep leaves the C2 bug
        silently persisting (refs still overloaded onto ``images``),
        so aborting boot is the safer failure mode, consistent with
        the host ``_ensure_postgres_columns`` convention
        (``manager.py:_ensure_postgres_columns``). Do NOT add a
        try/except here.
        """
        from sqlalchemy import text

        # Only PostgreSQL. No SQLite sweep exists — by design; SQLite
        # fresh-boot gets the column via create_all; pre-existing
        # SQLite rows with overloaded images are an acknowledged
        # residual (R2).
        if not (
            self._ensemble_config is not None
            and self._ensemble_config.is_postgres
        ):
            return

        # The sweep: for each row, partition ``images`` into
        # ``ref_entries`` and ``legacy_entries`` by the discriminator
        # (URL/tmpimg prefix). Set ``image_refs`` to the union of
        # ``existing image_refs`` and ``ref_entries`` (NULL-safe; if
        # ``image_refs`` already carries refs from a prior run we
        # union-merge instead of clobber). Set ``images`` to
        # ``legacy_entries`` (which is NULL when no data-URI entries
        # remain).
        #
        # SQL is intentionally written with the same operator chain
        # (``jsonb_array_elements_text`` + regex ``~``) the rest of
        # the codebase uses for ref-shape detection — see
        # ``daemon/models/message.py:_IMAGE_REF_PATTERN``.
        sweep_sql = text(
            """
            UPDATE message_queue AS m
            SET
                images = COALESCE(
                    (
                        SELECT jsonb_agg(elem)
                        FROM jsonb_array_elements_text(m.images) AS elem
                        WHERE elem !~ '^(/api/tmp_images/|tmpimg://)[a-f0-9]{32}$'
                    ),
                    '[]'::jsonb
                ),
                image_refs = (
                    SELECT to_jsonb(array_agg(DISTINCT elem ORDER BY elem))
                    FROM (
                        SELECT elem
                        FROM jsonb_array_elements_text(m.images) AS elem
                        WHERE elem ~ '^(/api/tmp_images/|tmpimg://)[a-f0-9]{32}$'
                        UNION
                        SELECT elem
                        FROM jsonb_array_elements_text(COALESCE(m.image_refs, '[]'::jsonb)) AS elem
                    ) AS refs(elem)
                )
            WHERE
                jsonb_typeof(m.images) = 'array'
                AND EXISTS (
                    SELECT 1
                    FROM jsonb_array_elements_text(m.images) AS elem
                    WHERE elem ~ '^(/api/tmp_images/|tmpimg://)[a-f0-9]{32}$'
                )
            """
        )
        with self._engine.begin() as conn:
            result = conn.execute(sweep_sql)
            migrated = result.rowcount
            if migrated:
                logger.info(
                    f"[migrate_image_refs] Swept {migrated} pre-fix "
                    f"message_queue row(s) — moved ref entries from "
                    f"'images' to the new dedicated 'image_refs' column"
                )

    def _ensure_memoir_proposal_decision_columns(self) -> None:
        """Add the keepsake-proposal DECISION columns on PostgreSQL.

        WHY A SEPARATE METHOD (and not the shared statement list): the
        shared ``statements`` list of :meth:`_ensure_postgres_columns`
        runs inside ONE ``with self._engine.begin()`` transaction — a
        single bad entry aborts the WHOLE boot ("Application startup
        failed") and rolls back every OTHER lane's ensure statement. This
        lane's DDL is therefore NOT in that list: it runs in its own
        transaction with its own ``try/except``, so a failure here is
        CONTAINED (it logs a warning and the boot continues) instead of
        taking every other lane's schema with it.

        THE DDL (one idempotent DO block):

          * ``decision_status`` TEXT + the model's CHECK constraint;
          * ``decided_by`` TEXT;
          * ``decided_at`` TIMESTAMPTZ (the model is
            ``DateTime(timezone=True)``, so PG renders TIMESTAMPTZ).

        ``ADD COLUMN IF NOT EXISTS`` makes each statement idempotent, and
        the surrounding ``EXCEPTION WHEN others THEN RAISE WARNING``
        block makes the WHOLE ensure atomic in the failure case: a
        partial state (one column added, another not) rolls back with
        the block, so the three columns are either all there or none of
        them is. The WARNING is the operator's signal — a swallowed
        failure with no line in the log would be invisible.

        RELEASE-GATED (read before trusting this method): the LIVE
        daemon runs OLDER code, so these columns exist only AFTER a
        daemon built from THIS source boots. Until then a review attempt
        must degrade to a typed refusal (the service raises a
        ``ValueError`` subclass carrying ``.code``), never crash. This
        method only PREPARES the schema for the next boot.
        """
        from sqlalchemy import text

        statements = [
            (
                "DO $$\n"
                "BEGIN\n"
                "    IF to_regclass('memoir_proposal_ledger') IS NOT NULL THEN\n"
                "        ALTER TABLE memoir_proposal_ledger\n"
                "            ADD COLUMN IF NOT EXISTS decision_status TEXT;\n"
                "        ALTER TABLE memoir_proposal_ledger\n"
                "            ADD COLUMN IF NOT EXISTS decided_by TEXT;\n"
                "        ALTER TABLE memoir_proposal_ledger\n"
                "            ADD COLUMN IF NOT EXISTS decided_at TIMESTAMPTZ;\n"
                "        IF NOT EXISTS (\n"
                "            SELECT 1 FROM pg_constraint\n"
                "            WHERE conrelid = to_regclass('memoir_proposal_ledger')\n"
                "              AND conname = "
                "'ck_memoir_proposal_ledger_decision_status'\n"
                "        ) THEN\n"
                "            ALTER TABLE memoir_proposal_ledger\n"
                "                ADD CONSTRAINT ck_memoir_proposal_ledger_decision_status\n"
                "                CHECK (decision_status IS NULL OR decision_status IN "
                "('accepted', 'declined'));\n"
                "        END IF;\n"
                "    END IF;\n"
                "EXCEPTION WHEN others THEN\n"
                "    RAISE WARNING 'memoir proposal decision columns not ensured'\n"
                "        USING DETAIL = SQLERRM;\n"
                "END $$\n"
            ),
        ]
        try:
            with self._engine.begin() as conn:
                for stmt in statements:
                    conn.execute(text(stmt))
        except Exception as exc:  # noqa: BLE001 — a lane ensure never aborts boot
            logger.warning(
                "[Memoir] proposal-decision column ensure failed (%s: %s) — the "
                "boot continues; a review attempt degrades to a typed refusal "
                "until the columns exist",
                type(exc).__name__,
                exc,
            )
            return
        logger.debug(
            "Memoir proposal decision columns ensured (or already present) "
            "on PostgreSQL"
        )

    def _ensure_postgres_drop_legacy_columns(self) -> None:
        """Drop the legacy completion-state columns on PostgreSQL.

        The SQLite migration ``20260621_000002_drop_legacy_completion_columns.sql``
        drops the same columns. On PostgreSQL the migration runner is
        a NO-OP (runner.py lines 446-448), so the equivalent
        ``ALTER TABLE ... DROP COLUMN IF EXISTS`` statements run here
        at startup. ``IF EXISTS`` keeps the call idempotent.

        Does NOT touch ``instance_hierarchy`` — that table is still live.
        """
        from sqlalchemy import text

        statements = [
            # Phase 4: legacy counter column dropped.
            "ALTER TABLE instances DROP COLUMN IF EXISTS waiting_for",
            # Phase 4: the legacy denormalized ``children`` JSON cache
            # column was dropped. ``instance_hierarchy`` is the canonical
            # source of child IDs.
            "ALTER TABLE instances DROP COLUMN IF EXISTS children",
        ]
        with self._engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))
        logger.debug(
            "Phase 4 column drop: ``waiting_for`` and ``children`` removed (or absent) on PostgreSQL"
        )

    def _ensure_postgres_drop_admission_legacy(self) -> None:
        """Drop the six legacy ``job_queue_items`` columns on PostgreSQL.

        Phase 5 of the Job-as-Queue-Proxy migration. After Phase 4
        cleanup (commit 4eb1758a), ``admission_state`` is the sole
        authority and these columns are dead artifacts:

          * ``status``          (frozen at INSERT default 'pending')
          * ``started_at``      * ``completed_at``
          * ``result_summary``  * ``error_message``
          * ``cancelled_at``

        ``failed_at`` is retained — the retry engine reads it as the
        live retry marker (Phase 5 deviation; drop deferred to a
        future batch).

        Three legacy indexes referencing ``status`` are dropped first
        (the index depends on the column, so order matters). The
        replacement index ``idx_job_queue_admission_state`` is NOT
        touched.

        The SQLite migration
        ``20260628_000002_drop_job_queue_legacy_columns.sql`` drops the
        same objects. On PostgreSQL the migration runner is a NO-OP, so
        the equivalent ``DROP`` statements run here at startup.

        **Idempotency**: every statement uses ``IF EXISTS`` and each is
        wrapped in its own ``try/except`` so that a column or index
        that is already gone (e.g. second startup, or fresh database
        where ``create_all`` never created it) is a silent no-op.

        **Activation gate**: This method MUST NOT be called until the
        JobItem SQLModel (daemon/repositories/job_queue/models.py) no
        longer maps these six columns and all production reads have
        been converted to ``admission_state``. See the call-site
        comment in :meth:`_run_startup_migrations`.
        """
        from sqlalchemy import text

        # Drop indexes first — an index on a column must be dropped
        # before the column itself.
        index_statements = [
            "DROP INDEX IF EXISTS idx_job_queue_status",
            "DROP INDEX IF EXISTS idx_job_queue_items_status_type_instance",
            "DROP INDEX IF EXISTS idx_job_queue_items_project_status_deleted",
        ]
        # Then the six legacy columns (``failed_at`` retained).
        column_statements = [
            "ALTER TABLE job_queue_items DROP COLUMN IF EXISTS status",
            "ALTER TABLE job_queue_items DROP COLUMN IF EXISTS started_at",
            "ALTER TABLE job_queue_items DROP COLUMN IF EXISTS completed_at",
            "ALTER TABLE job_queue_items DROP COLUMN IF EXISTS result_summary",
            "ALTER TABLE job_queue_items DROP COLUMN IF EXISTS error_message",
            "ALTER TABLE job_queue_items DROP COLUMN IF EXISTS cancelled_at",
        ]
        with self._engine.begin() as conn:
            for stmt in index_statements:
                try:
                    conn.execute(text(stmt))
                except Exception as exc:  # noqa: BLE001 — idempotent
                    logger.debug("Phase 5 index drop skipped (%s): %s", stmt, exc)
            for stmt in column_statements:
                try:
                    conn.execute(text(stmt))
                except Exception as exc:  # noqa: BLE001 — idempotent
                    logger.debug("Phase 5 column drop skipped (%s): %s", stmt, exc)
        logger.debug(
            "Phase 5 column drop: seven legacy job_queue_items columns "
            "removed (or absent) on PostgreSQL"
        )

    def _ensure_blueprint_g7_unique_index(self) -> None:
        """C6 / G7: enforce one core per project via a partial unique index.

        Phase 2 of the Project Blueprint subsystem. The DB-level
        partial unique index is the PRIMARY enforcement mechanism —
        the app-level UX guard in :meth:`BlueprintRepository.create`
        is convenience only. The index is created via raw DDL
        (NOT a ``.sql`` migration, which the migration runner
        silently skips on PostgreSQL) so it works on both
        SQLite and PostgreSQL.

        Steps
        -----

        1. **Auto-dedup pre-flight** — for every project, scan for
           duplicate active cores and soft-disable every copy except
           the newest (``auto_dedup_cores``). This is required
           BEFORE the unique index can be created on existing
           databases with duplicates.
        2. **Create the partial unique index** — ``WHERE kind =
           'core' AND is_active``. Bare ``is_active`` is portable
           across drivers:

           * SQLite stores ``bool`` as INTEGER 0/1; bare ``is_active``
             is a truthy check (0 is false, 1 is true).
           * PostgreSQL uses a genuine BOOLEAN column; bare
             ``is_active`` is a boolean expression.

           Do NOT use ``is_active = 1`` — PostgreSQL has no
           int→boolean implicit cast and will raise
           ``operator does not exist: boolean = integer``.

           ``IF NOT EXISTS`` makes the call idempotent.

        Failure semantics
        -----------------

        Wrapped in ``try/except Exception`` so that a constraint
        failure (e.g. driver inconsistency, dead rows) does not
        crash startup. The app-level UX guard in
        :meth:`BlueprintRepository.create` still catches the
        double-core case at the API boundary; the DB index is the
        belt-and-braces enforcement.
        """
        try:
            # Step 1: Auto-dedup pre-flight (LEADER DECISION #2).
            # ``_blueprint_repo`` is constructed earlier in __init__.
            if self._blueprint_repo is not None:
                project_repo = getattr(self, "_project_repository", None)
                if project_repo is not None:
                    try:
                        projects = project_repo.list_projects(limit=10000)
                    except Exception as exc:  # noqa: BLE001 — best-effort
                        logger.debug(
                            "G7 auto-dedup: project list unavailable, "
                            "skipping pre-flight: %s", exc,
                        )
                        projects = []
                    for project in projects:
                        try:
                            self._blueprint_repo.auto_dedup_cores(
                                project.project_id
                            )
                        except Exception as exc:  # noqa: BLE001 — per-project scope
                            logger.warning(
                                "G7 auto-dedup failed for project %s: %s",
                                project.project_id, exc,
                            )

            # Step 2: Create the partial unique index.
            # SQLite stores booleans as INTEGER (0/1); bare ``is_active``
            # is truthy. PostgreSQL uses genuine BOOLEAN; bare
            # ``is_active`` is a boolean expression. Both drivers
            # evaluate ``WHERE is_active`` correctly. Do NOT use
            # ``= 1`` — PostgreSQL has no int→boolean implicit cast
            # and will raise ``operator does not exist: boolean = integer``.
            ddl = (
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_blueprint_one_core "
                "ON project_blueprints (project_id) "
                "WHERE kind = 'core' AND is_active"
            )
            with self._engine.begin() as conn:
                conn.execute(text(ddl))
            logger.info(
                "G7: created partial unique index ux_blueprint_one_core "
                "(one core per project, active rows)"
            )
        except Exception as exc:  # noqa: BLE001 — never crash startup
            logger.error(
                "G7 partial unique index creation failed: %s. "
                "App-level UX guard in create() is still active.",
                exc, exc_info=True,
            )

    def _backfill_blueprint_active(self) -> None:
        """One-time startup backfill: opt in projects that already have blueprints.

        When the per-project ``blueprint_active`` gate was introduced, existing
        projects with blueprints would have been silently disabled (default =
        absent = false). This backfill runs on every startup and sets
        ``blueprint_active=true`` for any project that has at least one active
        blueprint row but no metadata key yet.

        Idempotent: if the key already exists (true or false), it is NOT
        overwritten — the operator's explicit choice is respected.
        """
        from daemon.constants import BLUEPRINT_ACTIVE_METADATA_KEY

        try:
            bp_repo = getattr(self, "_blueprint_repo", None)
            project_repo = getattr(self, "_project_repository", None)
            if bp_repo is None or project_repo is None:
                return

            projects = project_repo.list_projects(limit=10_000)
            backfilled = 0
            for project in projects:
                pid = getattr(project, "project_id", None) or getattr(project, "id", None)
                if not pid:
                    continue
                # Skip the system default project
                if getattr(project, "name", None) == "__system_default__":
                    continue
                try:
                    # Check if project already has the metadata key
                    existing = project_repo.get_metadata(pid, BLUEPRINT_ACTIVE_METADATA_KEY)
                    if existing is not None:
                        continue  # Key exists — respect the operator's choice
                    # Check if project has any active blueprints
                    blueprints = bp_repo.list_by_project(pid, active_only=True)
                    if blueprints:
                        project_repo.set_metadata(pid, BLUEPRINT_ACTIVE_METADATA_KEY, True)
                        backfilled += 1
                        logger.info(
                            "Blueprint backfill: opted in project %s "
                            "(has %d active blueprint(s))",
                            pid, len(blueprints),
                        )
                except Exception as exc:  # noqa: BLE001 — per-project isolation
                    logger.warning(
                        "Blueprint backfill: failed for project %s: %s",
                        pid, exc,
                    )
            if backfilled > 0:
                logger.info(
                    "Blueprint backfill: opted in %d project(s) with existing blueprints",
                    backfilled,
                )
        except Exception as exc:  # noqa: BLE001 — never crash startup
            logger.warning(
                "Blueprint backfill: startup scan failed: %s", exc, exc_info=True,
            )

    def setup_worker_pool(
        self,
        num_workers: int | None = None,
    ) -> None:
        """Forward to :meth:`PoolOrchestrator.setup` (chat-lane-followups Phase B).

        Phase B extraction: the body of this method moved to
        :class:`daemon.services.pool_orchestrator.PoolOrchestrator.setup`
        to slim ``manager.py`` from the 11.6k-line monolith. The
        signature is identical — every caller keeps working without
        edits. The ONLY production caller is ``daemon/api.py:608``
        (passes no args → resolves from boot-applied config). All
        PRE-EXISTING test call sites (``tests/integration/
        chat_source_harness.py`` and the ``test_chat_source_*``
        files) pass an explicit ``num_workers`` → byte-identical
        behavior; the F4 resolved-path tests
        (``test_chat_source_pool_wiring.py``,
        ``test_messages_ref_path_worker_pool.py``,
        ``test_chat_source_boot_line.py``) intentionally pass none
        to exercise that no-kwarg path. See the orchestrator
        module's docstring for the full extraction narrative.

        Args:
            num_workers: Number of default-pool worker threads
                (forwarded to ``PoolOrchestrator.setup``). ``None``
                (default) means "resolve from the boot-applied config"
                — ``manager.config.limits.worker_pool_size``. The chat
                pool is always resolved from
                ``manager.config.limits.chat_worker_pool_size`` (no
                chat-pool size kwarg; settings-worker-slots, D2).
        """
        # Facade-forwarding discipline: ``setup_worker_pool``'s
        # signature here is unchanged, so this is a strict no-op
        # delegation. ``PoolOrchestrator.setup`` reads the manager's
        # state via the captured ``self._manager`` ref.
        self._orchestrator.setup(num_workers=num_workers)


    def _notify_all_pools(self) -> int:
        """Forward to :meth:`PoolOrchestrator.notify_all` (thin delegating wrapper).

        Chat-source-worker-lane, D5 fan-out seam — the helper
        iterates ``self._pools`` (list, owned by the orchestrator)
        so a future third lane (priority, per-tenant) is a
        one-list-entry change. Per-entry None-guard + per-pool
        try/except so a single pool's blip does NOT abort the
        fan-out (A3 sweep is the systemic backstop).

        The bound method is ALSO assigned to the instance
        ``__dict__`` at the bottom of ``__init__``
        (``self._notify_all_pools = self._notify_all_pools``) so
        service sites that probe ``manager.__dict__.get(
        "_notify_all_pools")`` find it on real managers and
        ``None`` on Mock managers — that is the production-honest
        Mock-compat check (see ``PoolOrchestrator.safe_notify_all_pools``
        for the full mechanism).

        See :meth:`PoolOrchestrator.notify_all` for the canonical
        implementation. This wrapper exists ONLY to preserve the
        ``manager.__dict__["_notify_all_pools"]`` probe contract;
        callers SHOULD prefer ``PoolOrchestrator.safe_notify_all_pools(
        manager, site_label=...)`` over the bare method call (the
        helper carries the Mock-compat probe + legacy fallback).

        Returns:
            Count of pools successfully pulsed (forwarded from
            :meth:`PoolOrchestrator.notify_all`).
        """
        return self._orchestrator.notify_all()


    def shutdown_worker_pool(self) -> None:
        """Forward to :meth:`PoolOrchestrator.shutdown` (chat-lane-followups Phase B).

        Phase B extraction: the body of this method moved to
        :class:`daemon.services.pool_orchestrator.PoolOrchestrator.shutdown`
        (B2 snapshot-before-stop + E1 chat-first teardown + B1
        fail-open flag flip + hung-worker WARNING loop + report
        recovery teardown). The signature is identical — every
        caller (``daemon/manager.shutdown()`` step list at
        ``manager.py:~11581``; ``tests/integration/chat_source_harness.py:~335``
        teardown safety-net; ``tests/integration/test_chat_source_shutdown.py``
        test surface) keeps working without edits. See the
        orchestrator module's docstring for the full extraction
        narrative.
        """
        # Facade-forwarding discipline: ``shutdown_worker_pool``'s
        # signature here is unchanged, so this is a strict no-op
        # delegation. ``PoolOrchestrator.shutdown`` reads the
        # manager's state via the captured ``self._manager`` ref.
        self._orchestrator.shutdown()


    # ── Lifecycle Service Delegations ─────────────────────────────────────────────

    def spawn_instance(
        self,
        agent_id: str,
        instance_id: str | None = None,
        parent_id: str | None = None,
        project_id: str | None = None,
        instance_name: str | None = None,
        invoked_as_tool: bool = False,
        model: str | None = None,
        version_tag: str | None = None,
        source_type: str | None = None,
        room_join: "RoomJoinSpec | None" = None,  # agent group chat P2 join-at-spawn (D-S3)
        dispatch_intent: Mapping | None = None,  # husk-recovery lane (Seam A/A1)
    ) -> tuple[str, str | None]:
        """Create a new agent instance.

        Args:
            agent_id: Agent ID (e.g., "developer").
            instance_id: Optional instance ID. Auto-generated if not provided or invalid.
            parent_id: Optional parent instance ID for hierarchical instances.
            project_id: Optional project ID for project context. Use `None` to explicitly
                indicate no project context is needed. If provided, stored in instance
                metadata so child instances don't rely on text extraction.
            instance_name: Optional short name for the instance (e.g., 'create-feature-a').
                Used in completion reports to identify the task.
            invoked_as_tool: If True, marks instance as invoked-as-tool (default: False).
            model: Optional LLM model override for this instance. If provided and
                allowed by config.llm.allowed_models (exact match, case-insensitive),
                takes the HIGHEST priority — above meta.json's llm_model and the
                env OPENAI_MODEL. If the list is non-empty and this model is not
                allowed, the override is silently ignored and the default model
                is used.
            version_tag: Optional agent version tag. ``None`` selects the base agent.
            source_type: Optional chat platform type (e.g. ``"discord"``,
                ``"slack"``, ``"telegram"``). When set, stored in
                ``instance_metadata`` so the platform-context system-prompt
                appender can inject formatting rules into root instances.
                No-op for child instances (parent_id set).
            room_join: Optional P2 room-join spec (agent group chat D-S3):
                the resolved room_id + tier-cascade BASE member name + role.
                When present, the lifecycle inserts the ``chatroom_members``
                row INSIDE the spawn's ``WriteGuardSession`` transaction
                (membership row + ``instance_metadata["join_room"]``/
                ``["member_name"]`` JSONB keys — ONE commit) and stamps the
                FINAL (tier-4-suffixed) name into the metadata. Admission
                MUST have been validated by the caller
                (:meth:`RoomChatService.validate_room_join`) BEFORE this
                call — the spawn path refuses nothing here.

        Returns:
            A ``(instance_id, validated_model_override)`` tuple. ``validated_model_override``
            is the model value that was actually applied as the spawn-time override
            (after silent fallback to ``None`` when the caller-supplied model was
            rejected). The lifecycle service performs the single authoritative
            validation; callers MUST NOT re-run ``_resolve_model_override`` on the
            same input — the two calls could disagree under a mid-flight
            ``allowed_models`` mutation.

        Raises:
            ValueError: If max_children_per_instance limit is exceeded,
                or if agent_id is not found.
        """
        return self._lifecycle_service.spawn_instance(
            agent_id=agent_id,
            instance_id=instance_id,
            parent_id=parent_id,
            project_id=project_id,
            instance_name=instance_name,
            invoked_as_tool=invoked_as_tool,
            model=model,
            version_tag=version_tag,
            source_type=source_type,
            room_join=room_join,  # agent group chat P2 pass-through (D-S3)
            dispatch_intent=dispatch_intent,  # husk-recovery lane (Seam A/A1)
        )

    async def spawn_instance_async(
        self,
        agent_id: str,
        instance_id: str | None = None,
        parent_id: str | None = None,
        project_id: str | None = None,
        instance_name: str | None = None,
        invoked_as_tool: bool = False,
        model: str | None = None,
        version_tag: str | None = None,
        source_type: str | None = None,
        room_join: "RoomJoinSpec | None" = None,  # agent group chat P2 join-at-spawn (D-S3)
        dispatch_intent: Mapping | None = None,  # husk-recovery lane (Seam A/A1)
    ) -> tuple[str, str | None]:
        """Async facade over :meth:`spawn_instance` — sonic pre-flight spawns NEVER run on the event loop.

        Measured defect being fixed: the sonic pre-flight gate
        (``run_sonic_preflight`` inside the sync ``spawn_instance``) performs a
        SYNCHRONOUS httpx probe against the model endpoint. On the only route
        that existed before this facade, that probe ran directly on the event
        loop and blocked it for a measured **6.1–21.3 s per sonic spawn**
        (lane d8268dc0; POK ``preflight-01-sync-hook-blocks-event-loop``) —
        every concurrent job, message, and SSE tick on the daemon stalled
        behind it.

        Contract (mirrors the gate's own Gate 0 —
        ``sonic_preflight.run_sonic_preflight`` kill-switch + agent-set
        predicate, config-only reads, NO I/O):

        * **Kill-switch off or non-sonic agent** (``sonic_preflight.enabled:
          false``, or the agent outside the configured
          ``sonic_preflight.agents`` set): ``spawn_instance`` is called
          DIRECTLY on the loop — NO probe, NO executor hop. Behavior is
          byte-for-byte identical to the pre-facade route, so the hot path
          (developer, coder, every non-sonic agent) pays only two config
          reads.
        * **Sonic agent with the gate enabled**: the WHOLE sync spawn (prompt
          build, gate + httpx probe, graph build, DB row write) runs on the
          default executor via ``asyncio.to_thread`` — contextvars are
          copied, so task-scoped context propagates to the worker thread.
          The gate's position INSIDE the sync spawn
          (``instance_lifecycle.spawn_instance``: before ``_build_llm_config``
          and before the instance row write) is preserved by construction —
          this facade only chooses the thread, never reorders the steps.

        The facade calls the ATTRIBUTE ``self.spawn_instance`` (never
        ``_lifecycle_service`` directly) so tests that stub
        ``manager.spawn_instance`` keep their meaning. The name
        ``spawn_instance_async`` is a contract consumed by the loop-timing
        pack — do not rename.

        Args: identical to :meth:`spawn_instance`.

        Returns:
            A ``(instance_id, validated_model_override)`` tuple, identical
            to :meth:`spawn_instance`.

        Raises:
            Whatever ``spawn_instance`` raises (including
            ``SonicPreflightError`` on a gate refusal — it propagates out of
            the ``await`` BEFORE any LLM config build or row write).
        """
        resolved = get_registry().resolve_to_id(agent_id) or agent_id
        engage = is_preflight_enabled(self.config) and is_preflight_agent(
            resolved, self.config
        )
        if not engage:
            return self.spawn_instance(
                agent_id=agent_id,
                instance_id=instance_id,
                parent_id=parent_id,
                project_id=project_id,
                instance_name=instance_name,
                invoked_as_tool=invoked_as_tool,
                model=model,
                version_tag=version_tag,
                source_type=source_type,
                room_join=room_join,
                dispatch_intent=dispatch_intent,
            )
        return await asyncio.to_thread(
            self.spawn_instance,
            agent_id=agent_id,
            instance_id=instance_id,
            parent_id=parent_id,
            project_id=project_id,
            instance_name=instance_name,
            invoked_as_tool=invoked_as_tool,
            model=model,
            version_tag=version_tag,
            source_type=source_type,
            room_join=room_join,
            dispatch_intent=dispatch_intent,
        )

    async def ensure_mcp_preloaded(
        self,
        instance_id: str,
        *,
        agent_id: str | None = None,
        version_tag: str | None = None,
    ) -> None:
        """Ensure MCP tools are preloaded for an instance.

        Preloads if the instance is not in memory OR if it's in memory but lacks
        cached MCP tools (e.g., restored by router without preload). Safe if
        _mcp_service doesn't exist yet.

        This method is idempotent — safe to call multiple times for the same instance.

        Args:
            instance_id: The instance to preload MCP tools for.
            agent_id: Optional base agent identifier. When provided,
                the matching ``AgentMetadata`` is resolved at preload
                time so per-agent ``mcp_full_access`` opt-outs are
                honored. ``None`` is allowed: ``ensure_mcp_preloaded``
                runs on the cold-restore path (``instance_lifecycle.get_instance``)
                BEFORE ``spawn_instance_with_mcp`` has fired, so the
                instance row's ``agent_id`` / ``agent_tag`` columns are
                the only identity hint available. The best-effort
                fallback below reads them from the repo and forwards
                to ``preload_mcp_tools``. Any failure leaves
                ``agent_id=None`` → strip stays applied (fail closed).
            version_tag: Optional agent version tag. Forwarded to
                ``preload_mcp_tools``; ``None`` selects base.
        """
        # Skip if instance already loaded with MCP tools cached — no need to preload
        if instance_id in self.instances:
            if self._mcp_service:
                cached = self._mcp_service.get_mcp_tools(instance_id)
                if cached:
                    return  # Has tools — truly no need to preload
            else:
                return  # No MCP service — nothing to preload

        # Skip if MCP service not initialized
        if not hasattr(self, '_mcp_service') or not self._mcp_service:
            return

        # Best-effort identity fallback for the cold-restore path. The
        # caller (typically ``get_instance``) supplies only
        # ``instance_id``, so ``agent_id`` may be None here. Reading
        # the instance row yields the canonical ``agent_id`` /
        # ``agent_tag`` already chosen at spawn time, which is the
        # right input for ``mcp_full_access`` resolution. A repo read
        # failure leaves ``agent_id=None`` → strip stays applied.
        if agent_id is None and getattr(self, "_instance_repository", None):
            try:
                row = self._instance_repository.get(instance_id)
                if row is not None:
                    agent_id = getattr(row, "agent_id", None)
                    if version_tag is None:
                        version_tag = getattr(row, "agent_tag", None)
            except Exception as _e:
                logger.debug(
                    f"ensure_mcp_preloaded: instance repo lookup "
                    f"failed for {instance_id[:8]}: {_e}"
                )

        try:
            await self._mcp_service.preload_mcp_tools(
                instance_id,
                agent_id=agent_id,
                version_tag=version_tag,
            )
        except Exception as e:
            logger.warning(f"MCP preload failed for {instance_id[:8]}: {e}")

    async def spawn_instance_with_mcp(
        self,
        *,
        instance_id: str,
        version_tag: str | None = None,
        agent_id: str | None = None,
        **kwargs,
    ) -> str:
        """Async spawn with MCP preload and cleanup on failure.

        1. Preloads MCP tools
        2. Calls the OFF-LOOP spawn route: ``spawn_instance_async`` —
           sonic pre-flight agents run the whole sync spawn on the
           default executor (their sync httpx probe never blocks the
           event loop); every other agent spawns directly on the loop,
           byte-for-byte as before (see ``spawn_instance_async``).
        3. On spawn failure, cleans up MCP connections

        Args:
            instance_id: The pre-generated instance ID.
            version_tag: Optional agent version tag. ``None`` selects the base agent.
            agent_id: Optional base agent identifier. When provided it
                is forwarded to ``ensure_mcp_preloaded`` so the
                ``mcp_full_access`` opt-out is honored BEFORE the
                instance row exists in the DB. Keyword-only binding
                means ``agent_id`` always lands on this param — it
                never actually arrives inside ``**kwargs``; the
                in-code kwargs fallback is a defensive no-op.
            **kwargs: Passed to spawn_instance(). Existing call sites
                pass ``agent_id`` here as a kwarg — both forms are
                honored.

        Returns:
            The instance_id.

        Raises:
            Whatever spawn_instance() raises.
        """
        # ``agent_id`` may arrive via the explicit param OR via
        # ``**kwargs`` (legacy callers like job_processor.py pass it
        # as a kwarg to ``spawn_instance``). The explicit param wins;
        # fall back to kwargs for backward compatibility. Once bound
        # to the explicit param, Python does NOT carry ``agent_id``
        # into ``**kwargs``, so we re-inject it into the
        # ``spawn_instance`` call below to preserve the legacy
        # behavior every existing caller depends on.
        effective_agent_id = agent_id if agent_id is not None else kwargs.get("agent_id")
        await self.ensure_mcp_preloaded(
            instance_id,
            agent_id=effective_agent_id,
            version_tag=version_tag,
        )

        try:
            # Unpack the (instance_id, validated_model_override) tuple —
            # we only propagate the instance_id here. The validated override
            # is consumed by callers that need a fallback notice (the
            # ``spawn_instance`` tool layer); the wrapper contract remains
            # ``-> str`` for downstream HTTP / API consumers.
            instance_id, _validated_model_override = await self.spawn_instance_async(
                instance_id=instance_id,
                version_tag=version_tag,
                agent_id=effective_agent_id,
                **kwargs,
            )
            # Ari Room auto-join (best-effort, Ari-only) — the ONE
            # call shape (``auto_join_best_effort`` normalises the agent
            # id once and LOGS the returned line).
            try:
                from daemon.services.joined_room_context import auto_join_best_effort
                await auto_join_best_effort(
                    self, instance_id=instance_id, agent_id=effective_agent_id
                )
            except Exception:
                pass
            return instance_id
        except Exception:
            # Clean up MCP connections on spawn failure
            if hasattr(self, '_mcp_service') and self._mcp_service:
                try:
                    await self._mcp_service.close_connections(instance_id)
                except Exception as cleanup_err:
                    logger.warning(f"MCP cleanup after spawn failure failed: {cleanup_err}")
            raise

    # wc-wake-report-integrity (T6b, D7 LOCKED 2026-08-30): the legacy
    # ``Manager.send_message`` method (and the corresponding
    # ``InstanceMessagingService.send_message`` at the :1060
    # ``graph.ainvoke`` bypass) were DELETED. The bypass re-opened
    # the poisoned-tail → LangGraph 2013 exposure that the new D1
    # enqueue-seam guard (T6) closes — every surviving path must
    # cross the T6 choke point AND the in-graph pairing guard.
    # Production callers must use ``enqueue_message`` (the durable
    # wake path) or the FIFO ``set_injection`` API (for direct
    # mid-turn injections on RUNNING targets).

    async def enqueue_message(
        self,
        instance_id: str,
        message: str,
        source: str = "api",
        priority: int = 1,
        images: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        *,
        is_deferred: bool = False,
        is_background: bool = False,
        work_id: str | None = None,
        work_id_required: bool = False,
        image_refs: list[str] | None = None,
        mission_id: str | None = None,
    ) -> AsyncMessageResult:
        """Enqueue a message WITHOUT a JobItem mirror (internal-only path).

        This is the raw ``MessageQueue`` + ``Task`` path used ONLY by
        internal callers (reports, nudges, ``[JOB_EVENT]`` delivery,
        compaction, ``invoke_and_wait``, system messages). All public /
        external entry points (HTTP POST /messages, external source
        chokepoint, agent ``send_message`` tool, ``job_continue`` tool,
        scheduler, PAUSED cascade-resume) must call
        :meth:`enqueue_message_job` instead so the public facade can
        read a JobItem + Task pair.

        ``image_refs`` (Phase 2 / clipboard-image-chat, round-2
        amendment #27): the new display channel — a list of refs
        (``/api/tmp_images/<32hex>`` URL form, canonical) that persists
        into the DEDICATED ``MessageQueue.image_refs`` JSONB column
        (audit, post-C2-f migration — refs MUST NEVER land on
        ``MessageQueue.images``) AND stamps the
        ``HumanMessage.additional_kwargs["image_refs"]`` checkpoint
        sidecar (display). NEVER reaches the agent channel —
        ``_build_message_content`` carries only ``images`` (legacy
        data-URI vision path only). Default ``None`` preserves
        byte-identical behavior for every existing caller.

        Keyword-only on purpose — it is a forward-looking affordance
        and threading it positionally would silently re-route
        existing traffic (mirrors the ``is_deferred`` /
        ``is_background`` / ``work_id_required`` style established
        2026-06-27 / 2026-09-01).

        Returns:
            AsyncMessageResult with message_id, instance_id, status, and
            ``job_id`` populated as ``str(task_id)`` (adapter for the
            removed ``JobItem.job_id``).
        """
        return await self._messaging_service.enqueue_message(
            instance_id=instance_id,
            message=message,
            source=source,
            priority=priority,
            images=images,
            metadata=metadata,
            is_deferred=is_deferred,
            is_background=is_background,
            work_id=work_id,
            work_id_required=work_id_required,
            image_refs=image_refs,
            # Proposal B PR1: the mission carrier MUST cross the facade —
            # the Facade-Forwarding Discipline (guards extended, not
            # bypassed: test_phase1_facade_signature_unchanged +
            # test_mission_record_facade_forwarding).
            mission_id=mission_id,
        )

    async def enqueue_message_job(
        self,
        instance_id: str,
        message: str,
        source: str = "api",
        priority: int = 1,
        images: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        *,
        is_deferred: bool = False,
        is_background: bool = False,
        queue_id: str | None = None,
        image_refs: list[str] | None = None,
        idempotency_key: str | None = None,
        dispatch_chain: dict[str, Any] | None = None,
        mission_id: str | None = None,
        audit_sink=None,  # husk-recovery: in-txn act-row sink (default None)
        work_id: str | None = None,
    ) -> AsyncMessageResult:
        """POC variant of :meth:`enqueue_message` that also creates a JobItem mirror.

        ``image_refs`` (Phase 2 / clipboard-image-chat, round-2
        amendment #27): keyword-only display-channel kwarg forwarded
        to ``InstanceMessagingService.enqueue_message_job`` and
        ultimately to ``_prepare_enqueued_message``. See the
        ``enqueue_message`` docstring for the contract.

        ``idempotency_key`` (Phase 1, D4): keyword-only kwarg forwarded to
        ``InstanceMessagingService.enqueue_message_job`` and ultimately to
        ``_job_queue_service.enqueue(..., idempotency_key=...)``. The
        partial UNIQUE index on ``job_items.idempotency_key`` collapses
        cross-restart and 5s-retry duplicates into a single JobItem.
        Currently ONLY the scheduler adapter passes a real key; all other
        callers pass ``None`` (default). Placement AFTER ``metadata`` is
        the additive extension point per ADR-011 — existing positional
        callers (e.g. ``daemon/routers/messages.py``, ``daemon/tools/job_queue.py``)
        that pass everything before ``metadata`` are unaffected.

        ``dispatch_chain`` (F11): keyword-only kwarg forwarded to
        ``InstanceMessagingService.enqueue_message_job`` and ultimately
        to ``_job_queue_service.enqueue(..., dispatch_chain=...)``. It
        is the daemon-minted DELEGATION CHAIN — a pointer to the
        delegating instance, never a credential. It rides a KEYWORD and
        NEVER via ``metadata`` (the service seam pops the reserved key
        out of any caller-supplied metadata map).

        ``work_id`` (sched-fire-watch): keyword-only kwarg forwarded to
        ``InstanceMessagingService.enqueue_message_job`` and used
        VERBATIM as the shared linkage id on BOTH ``Task.work_id`` and
        the JobItem's ``job_id``. It lets a caller pre-generate the job
        UUID and arm a ``job_watchers`` row against it BEFORE the job
        becomes dispatchable (the dispatch-bus notification fires
        inside ``JobQueueService.enqueue``, so pre-arming is the only
        race-free point). Contract: the supplied id MUST be a fresh
        uuid4 and MUST NOT be reused across jobs — it is neither
        validated nor re-minted here. None (default) keeps the
        internal mint; behaviour is byte-identical.
        """
        return await self._messaging_service.enqueue_message_job(
            instance_id=instance_id,
            message=message,
            source=source,
            priority=priority,
            images=images,
            metadata=metadata,
            is_deferred=is_deferred,
            is_background=is_background,
            queue_id=queue_id,
            image_refs=image_refs,
            idempotency_key=idempotency_key,
            dispatch_chain=dispatch_chain,
            # Proposal B PR1: the mission carrier MUST cross the facade
            # (Facade-Forwarding Discipline — see enqueue_message above).
            mission_id=mission_id,
            audit_sink=audit_sink,  # husk-recovery in-txn act-row sink
            # sched-fire-watch: caller-pre-generated linkage UUID (used
            # verbatim as BOTH Task.work_id and JobItem.job_id; None =
            # internal mint, byte-identical behaviour).
            work_id=work_id,
        )

    async def _process_message_with_tracking(
        self, 
        instance_id: str, 
        message: str,
        message_id: str,
        cancellation_token: CancellationToken | None = None,
        is_retry: bool = False,
        retry_count: int = 0,  # FIX: C3 — new parameter
        message_source: str | None = None,  # Source of message (e.g., "internal_agent:xxx", "api", "telegram:xxx")
        images: list[str] | None = None,  # Images for multimodal messages
        silent: bool = False,  # If True, skip message injection during checkpoint resume
        task_context: str | None = None,  # Pre-formatted task context from send_message(context=...)
        image_refs: list[str] | None = None,  # Phase 2: ref-based display channel
        *,
        is_fresh_episode_user_message: bool = False,  # P0 hotfix (review-2): threaded from ProcessingContext
        dispatch_chain: dict[str, Any] | None = None,  # F11: the delegation chain (a POINTER to the delegating instance)
        mission_id: str | None = None,  # Proposal B PR1: the mission carrier (claim path → delivery stamp)
    ) -> MessageResult:
        """Process message with activity tracking and cancellation support.
        
        On retry, resumes from checkpoint instead of re-sending message
        to prevent duplicate execution.
        
        Args:
            instance_id: The instance ID.
            message: The message content.
            message_id: The queue message ID.
            cancellation_token: Optional token to check for cancellation.
            is_retry: If True, attempt to resume from checkpoint.
            message_source: Source of the message (e.g., "agent:xxx", "api", "telegram:xxx").
                Used to skip project injection for internal agent messages.
            images: Optional list of base64-encoded images for multimodal messages.
            silent: If True, resume from checkpoint without injecting any message.
            task_context: Optional pre-formatted ``[SYSTEM CONTEXT: Task Context]``
                block propagated from the parent's ``send_message(context=...)``
                call via ``message_metadata``. Threaded through to the
                messaging service which injects it as a HumanMessage BEFORE
                the task message on first attempt.
            is_fresh_episode_user_message: P0 hotfix (review-2) — True when
                this message is a user-driven fresh episode (priority==1 AND
                msg_type==HUMAN per the ledger). Threaded via
                ProcessingContext from the worker-pool claim path. Default
                False; the cascade-resume direct-dispatch site passes False
                explicitly because a PAUSED→RUNNING resume is NOT a fresh
                episode (the prior checkpoint's channels must persist).
            dispatch_chain: F11 — the DELEGATION CHAIN. A POINTER to the
                delegating instance (``{"caller_instance_id": ...,
                "caller_agent_id": ...}``), never a credential. It is
                threaded claim → context → funnel and is consumed ONLY by
                the inherited-provenance mint below. The mint re-reads the
                named instance's live window and re-checks expiry at claim
                time, so a stale chain buys nothing. Absent ⇒ the mint
                behaves byte-identically to today (default-off).

        Returns:
            MessageResult with response data.

        Raises:
            OperationCancelledError: If cancellation is requested.
        """
        # ── P2.2 Dispatch B: user-origin window stamp (D-FA3.2) ──────────
        # STRICTLY ADDITIVE. This is the one funnel every dispatch lane
        # (API chat, external channels, internal reports, agent sends)
        # flows through with the triggering message's SOURCE + CONTENT id
        # in hand. User-origin source (upgrade_journal.classify_user_origin
        # — registry-backed, verdict §4) → stamp the per-turn window the
        # live 3-factor gate reads; any other source → clear it (per-turn
        # semantics — an agent/internal-originated turn never inherits an
        # earlier turn's user authorization). Silent resume is the ONLY
        # skip (no message is injected; the window keeps the original
        # turn's). M2 (P2.2 fix pass 2026-08-23): a NON-silent dispatch
        # with source=None must ALSO stamp — stamp_user_origin_window
        # treats None as non-user-origin and CLEARS the window, so a
        # source-less dispatch no longer leaves a prior turn's user-origin
        # window alive (fail-closed direction).
        if not silent:
            self.stamp_user_origin_window(instance_id, message_source, message_id)
            # agent-restart §2.4 (mechanism B): inherited-provenance lane —
            # mint/clear the SEPARATE inherited store at the SAME funnel.
            # ``stamp_user_origin_window`` itself stays byte-identical
            # (the upgrade factor-2 read of ``_user_origin_windows`` and
            # its write-set are untouched); the inherited store is written
            # ONLY here (the funnel) — the wake-sweep re-stamp path never
            # touches it (§2.1 stamp-machinery call-site discipline).
            self._inherit_provenance_window(
                instance_id,
                message_source,
                dispatch_chain=dispatch_chain,
            )

        return await self._messaging_service._process_message_with_tracking(
            instance_id=instance_id,
            message=message,
            message_id=message_id,
            cancellation_token=cancellation_token,
            is_retry=is_retry,
            retry_count=retry_count,
            message_source=message_source,
            images=images,
            silent=silent,
            task_context=task_context,
            image_refs=image_refs,
            # P0 hotfix (review-2): threaded from ProcessingContext at the
            # canonical worker-pool claim path; explicit False at the
            # cascade-resume direct-dispatch site (see below).
            is_fresh_episode_user_message=is_fresh_episode_user_message,
            # Proposal B PR1: the mission carrier MUST cross the facade
            # (Facade-Forwarding Discipline) — consumed by the
            # delivery-time mission stamp (record-side only).
            mission_id=mission_id,
        )

    def _get_instance_report_prefix(self, instance_id: str, agent_id: str) -> str:
        """Get formatted prefix for instance completion reports.
        
        Args:
            instance_id: The instance ID.
            agent_id: The agent ID.
        
        Returns:
            Formatted prefix like "Developer agent (id=xxx) has done" or
            "Developer agent (name=create-feature-a, id=xxx) has done"
        """
        return self._child_reports_service._get_instance_report_prefix(instance_id, agent_id)

    async def _summarize_instance(self, instance_id: str, agent_id: str) -> str:
        """Summarize instance messages using LLM.
        
        Args:
            instance_id: The instance ID to summarize.
            agent_id: The agent ID (e.g., "developer", "leader").
            
        Returns:
            Formatted summary string with instance info.
        """
        return await self._child_reports_service._summarize_instance(instance_id, agent_id)

    async def _should_send_completion_report(self, session, instance_id: str, completed_message_id: str) -> bool:
        """Check if completion report should be sent (idempotency checks).
        
        Performs two checks to ensure we do not send duplicate completion reports:
        1. No pending messages (PROCESSING, RETRYING) for the instance
        2. No existing completion report for this specific message
        
        The idempotency key includes the message_id so each message completion
        generates a unique report (allowing multiple completions from the same child).
        
        Args:
            session: Database session.
            instance_id: The child instance ID to check.
            completed_message_id: The message ID that just completed.
            
        Returns:
            True if should proceed with sending report, False to skip.
        """
        return await self._child_reports_service._should_send_completion_report(
            session, instance_id, completed_message_id
        )

    async def _update_parent_on_child_complete(self, session, instance) -> tuple[bool, str | None, str | None]:
        """Update parent state when child completes.

        Handles:
        - Delete from instance_hierarchy table
        - Cascade: transition parent when child reports come in

        Args:
            session: Database session.
            instance: The child Instance object.

        Returns:
            Tuple of (transitioned_to_running, completed_parent_id, completed_parent_parent_id).
        """
        return await self._child_reports_service._update_parent_on_child_complete(session, instance)

    async def _create_completion_events(
        self,
        session,
        instance_id: str,
        parent_id: str,
        report_message_id: str,
        pending_for_parent: int,
    ) -> tuple[Event, Event]:
        """Create completion events for child and parent.

        Args:
            session: Database session.
            instance_id: The child instance ID.
            parent_id: The parent instance ID.
            report_message_id: The report message ID for the parent event.
            pending_for_parent: PENDING-watcher count for the parent
                (from the DependencyBus).

        Returns:
            Tuple of (completion_event, parent_event).
        """
        return await self._child_reports_service._create_completion_events(
            session, instance_id, parent_id, report_message_id, pending_for_parent
        )

    async def _process_child_completion_and_notify_parent(
        self, instance_id: str, completed_message_id: str, *, skip_repair: bool = False
    ) -> None:
        """Check if child instance is done and send completion report to parent.

        CRITICAL FIX C3: Content is fetched BEFORE the transaction to avoid
        leaving the instance in COMPLETED state without a report if the fetch fails.

        This method handles:
        - Idempotency per-message (won't send duplicate reports for same message)
        - Cascade: if parent has no more pending children, transition parent to RUNNING

        Args:
            instance_id: The child instance that completed.
            completed_message_id: The message ID that just completed (for idempotency).
            skip_repair: Forwarded to the child_reports service (additive,
                keyword-only, default False).
        """
        return await self._child_reports_service._process_child_completion_and_notify_parent(
            instance_id, completed_message_id, skip_repair=skip_repair
        )

    # --------------------------------------------------------
    # Phase 2 (pause-report-recovery) recovery helpers
    # --------------------------------------------------------

    async def _revive_terminal_instance(self, instance_id: str) -> bool:
        """Revive a terminal parent instance (guarded row write).

        TWO production lanes share this write (2026-10-31):

        1. ORPHAN sweep lane (original): a DEFERRED row whose parent is
           COMPLETED / ERROR / TERMINATED / FAILED needs the parent in
           RUNNING state to receive its completion_report. Mirrors the
           instance_messaging.py:1486-1510 precedent
           (``InstanceMessagingService._prepare_enqueued_message``
           auto-transitions terminal parents to RUNNING on
           ``send_message``).
        2. TURN-START chokepoint (9f0ed4f5 incident family): the top of
           ``_process_message_with_tracking`` calls this for EVERY
           dispatched turn, so a terminal row whose child tree is live
           (the PROCESS_REPORT delivery lane, cascade-resume,
           resume_processing_job — every lane that bypasses the
           enqueue-time flip) is flipped terminal → RUNNING before the
           turn's graph work starts.

        The write is a ROW WRITE, not a revive decision: no revive
        budget is consumed and F7 revivable-terminal semantics are
        untouched. PAUSED is not in the terminal set — a paused row is
        never flipped here.

        Returns:
            ``True`` on successful revival (parent is now RUNNING) or
            when no revival was needed (row already non-terminal);
            ``False`` on revival failure (the orphan-sweep caller
            treats False as ``orphan_disposition`` — observable, never
            silent; the turn-start chokepoint is best-effort fail-open
            and ignores the return value).
        """
        if not hasattr(self, "_instance_repository") or self._instance_repository is None:
            logger.warning(
                f"_revive_terminal_instance: instance_repository not wired; "
                f"parent={instance_id[:8]}... revival skipped"
            )
            return False
        try:
            inst = await asyncio.to_thread(
                self._instance_repository.get, instance_id
            )
        except Exception as exc:
            logger.warning(
                f"_revive_terminal_instance: lookup failed "
                f"parent={instance_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            return False
        if inst is None:
            logger.warning(
                f"_revive_terminal_instance: parent={instance_id[:8]}... "
                f"not found in DB"
            )
            return False
        terminal = (
            inst.status in (
                InstanceStatus.COMPLETED.value,
                InstanceStatus.TERMINATED.value,
                InstanceStatus.ERROR.value,
                InstanceStatus.FAILED.value,
            )
        )
        if not terminal:
            # Already non-terminal (RUNNING / PAUSED / IDLE). The
            # caller's busy-check will skip the recovery. Treat as
            # success — no revival needed.
            return True
        # ── PHASE 3 — G3: the supersession fence (plan §3.2/§3.4) ──
        # A SEPARATE predicate evaluated BEFORE the guarded
        # ``inst_row.status = InstanceStatus.RUNNING.value`` write below:
        # the DEDICATED record by ROW EXISTENCE, never a terminal-set
        # membership (§3.1.1). The terminal test above is UNCHANGED, and
        # the row write's shape is unchanged (doc 01 C9: no SSE, no audit
        # row, no pool notify). This manager seam also covers the two
        # enqueue-bypass families (RDRS parent revive, deferred leg).
        # Internal/machine origin: no audit row; log coalesced.
        from daemon.services.supersession import (
            SOURCE_CLASS_MACHINE,
            arefuse_if_superseded,
        )

        await arefuse_if_superseded(
            instance_id=instance_id,
            site="G3:_revive_terminal_instance",
            surface="G3",
            engine=getattr(self, "engine", None),
            source_class=SOURCE_CLASS_MACHINE,
            settings_service=getattr(self, "_settings_service", None),
            label="terminal revival",
        )
        # Auto-transition terminal → RUNNING. Mirrors the
        # ``send_message`` revival block at
        # ``instance_messaging.py:1486-1510`` (the
        # ``is_terminal_revival`` branch sets
        # ``instance.status = InstanceStatus.RUNNING.value`` +
        # bumps ``version`` + ``last_activity_at``).
        try:
            async with self._write_guard:
                with self._session_scope() as session:
                    inst_row = session.get(Instance, instance_id)
                    if inst_row is None:
                        return False
                    if inst_row.status not in (
                        InstanceStatus.COMPLETED.value,
                        InstanceStatus.TERMINATED.value,
                        InstanceStatus.ERROR.value,
                        InstanceStatus.FAILED.value,
                    ):
                        return True
                    inst_row.status = InstanceStatus.RUNNING.value
                    # Naive-UTC digits (DC-A fix): last_activity_at
                    # is a tz-naive column on PostgreSQL.
                    inst_row.last_activity_at = now_utc_naive()
                    inst_row.version = (inst_row.version or 1) + 1
                    inst_row.updated_at = datetime.now(timezone.utc).isoformat()
                    session.add(inst_row)
                    # Explicit commit — ``_session_scope`` closes
                    # the session on exit and that close() rolls
                    # back any uncommitted rows. Without this
                    # every ORPHAN / terminal-parent revival
                    # silently rolls back and the parent stays
                    # terminal forever.
                    session.commit()
                logger.info(
                    f"_revive_terminal_instance: revived terminal parent "
                    f"{instance_id[:8]}... {inst.status} → RUNNING"
                )
                return True
        except Exception as exc:
            logger.warning(
                f"_revive_terminal_instance: revival write failed "
                f"parent={instance_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            return False

    async def _reenter_completion_async(
        self,
        *,
        child_instance_id: str,
        child_message_id: str,
        source: str,
    ) -> None:
        """Re-enter the natural completion path on the running loop.

        Phase 2 (pause-report-recovery) helper for the
        :meth:`_handle_recover_deferred_report_async` router-side
        re-entry. The pre-re-entry reconciliation is shared with the
        sweep path (:meth:`_handle_recover_deferred_report`) via
        :meth:`_reconcile_deferred_report`; ONLY the re-entry
        dispatch differs — the router runs on the manager's event
        loop, so it can ``await`` directly. The sweep runs on a
        daemon thread and must use
        ``asyncio.run_coroutine_threadsafe(...).result(...)`` to
        cross the thread boundary.

        Awaiting directly on the loop is critical — calling
        ``run_coroutine_threadsafe(...).result(timeout=30)`` from
        the loop thread blocks the loop that must run the
        scheduled coroutine, producing a guaranteed 30s timeout
        (Reviewer finding #2 for diff 4167d6b1..HEAD).

        Args:
            child_instance_id: The child whose completion report
                is owed.
            child_message_id: The child's completed
                ``message_id`` (the obligation-triple member).
            source: ``"router"`` for the router-side re-entry;
                passed through to the structured log so the two
                paths remain distinguishable in production logs.

        Raises:
            Whatever ``_process_child_completion_and_notify_parent``
            raises; the caller (router's per-row except block)
            catches and bumps ``recovery_count`` only on success.
        """
        await self._process_child_completion_and_notify_parent(
            child_instance_id, child_message_id
        )

    async def _handle_recover_deferred_report_async(
        self,
        *,
        child_instance_id: str,
        child_message_id: str,
        injection_id: str,
        source: str,
    ) -> None:
        """Router-side reconcile + re-entry — runs on the event loop.

        Phase 2 (pause-report-recovery task 2.1 + 2.2) async
        variant for the ROUTER path. Splits the threading model
        per call site: the router already runs on the manager's
        event loop (inside ``resume_processing_job``), so the
        re-entry can ``await`` directly. The SWEEP path
        (:meth:`_handle_recover_deferred_report`) keeps the
        cross-thread bridge via
        ``asyncio.run_coroutine_threadsafe(...).result(...)``
        because the sweep runs on a plain ``threading.Thread``.

        The pre-re-entry reconciliation is the SAME shared code
        path the sweep uses — :meth:`_reconcile_deferred_report_async`
        (sub-shapes ``(b)`` + ``(c)`` mirror the sync
        :meth:`_reconcile_deferred_report` 1:1; sub-shape ``(a)``
        shares the artifact-creation helper
        :meth:`_create_subshape_a_artifacts` and only differs
        in the content-fetch seam — see
        :meth:`_fetch_subshape_a_content_async`).
        Logic cannot drift between the two entry points.

        Args:
            child_instance_id: The child whose completion report
                is owed.
            child_message_id: The child's completed
                ``message_id`` (the obligation-triple member).
            injection_id: The ``ReportInjection.injection_id``
                this call OWNS (the router/sweep's transition /
                lane claim already won the race).
            source: ``"router"`` — for structured logging.

        Raises:
            Whatever the reconcile / re-entry raises; the router's
            per-row except block catches and logs.
        """
        # Step 1: shared pre-re-entry reconciliation.
        #
        # Async variant — the router runs ON the manager's
        # event loop. Calling the sync
        # ``_reconcile_deferred_report`` from here would, for
        # sub-shape (a) (the canonical Site-1
        # ``report_message_id IS NULL`` shape), invoke
        # ``run_coroutine_threadsafe(...).result(...)`` on the
        # loop thread → self-block → 15s hang → per-row except
        # → Site-1 rows stranded (Reviewer finding #2
        # follow-up at ``bcc02b92``).
        try:
            reconciled = await self._reconcile_deferred_report_async(
                child_instance_id=child_instance_id,
                child_message_id=child_message_id,
                injection_id=injection_id,
                source=source,
            )
        except Exception as exc:
            logger.warning(
                f"[{source}] reconcile_deferred_report failed "
                f"child={child_instance_id[:8]}..., "
                f"msg={child_message_id[:8]}..., "
                f"injection_id={injection_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            raise
        if reconciled is None:
            # Reconciliation decided the row needs no further
            # work (e.g. parent is busy — skipped). The injection
            # row stays PENDING; lanes 3/4 will retry.
            return

        # Step 2: re-enter on the running loop (await directly —
        # see ``_reenter_completion_async`` docstring).
        try:
            await self._reenter_completion_async(
                child_instance_id=child_instance_id,
                child_message_id=child_message_id,
                source=source,
            )
        except Exception as exc:  # noqa: BLE001 — per-row fail-safe, re-raised
            logger.warning(
                f"[{source}] re-enter completion failed "
                f"child={child_instance_id[:8]}..., "
                f"msg={child_message_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            raise

    def _handle_recover_deferred_report(
        self,
        *,
        child_instance_id: str,
        child_message_id: str,
        injection_id: str,
        source: str,
    ) -> None:
        """Reconcile a single DEFERRED/PENDING row and re-enter completion.

        Phase 2 (tasks 2.1 + 2.2). **Sweep-side entry point.**
        The router (2.1) calls the async variant
        :meth:`_handle_recover_deferred_report_async` directly
        (since it already runs on the event loop). The sweep (2.4)
        calls this sync method from a ``threading.Thread``; the
        re-entry schedules the async coroutine on the manager's
        loop via :func:`asyncio.run_coroutine_threadsafe`.

        The contract is identical for both entry points:

        1. **Reconcile (task 2.2)** — partial-artifact
           reconciliation keyed on the injection row. The
           ``report_message_id IS NULL`` shape (marker-first
           Site 1) triggers a FULL artifact creation (report
           message + PROCESS_REPORT task + report_injection
           backfill). The non-NULL shape (the row already has
           an artifact) is split into two sub-shapes:
           (b) message exists + task missing → create task only;
           (c) all exist → delivery only (claim_for_task_delivery
           on the WorkerPool's normal path).
           CRITICAL: the injection row is the row the router /
           sweep transitioned (so we MUST UPDATE it in-place —
           a fresh INSERT would violate the obligation-triple
           partial unique index).
        2. **Re-enter** — drive
           ``_process_child_completion_and_notify_parent`` on
           the asyncio event loop. The natural path drains the
           report (either via the live agent-node drain or via
           the fallback PROCESS_REPORT task).

        Failures are surfaced via structured logging so the
        sweep's per-row error count is bumped.

        Args:
            child_instance_id: The child whose completion report
                is owed.
            child_message_id: The child's completed
                ``message_id`` (the obligation-triple member).
            injection_id: The ``ReportInjection.injection_id``
                this call OWNS (the router/sweep's transition /
                lane claim already won the race).
            source: ``"router"`` / ``"sweep"`` /
                ``"sweep_no_row_backstop"`` / ``"sweep_pending_age"``
                / ``"sweep_recovery_retry"`` — for structured
                logging.
        """
        # Step 1: partial-artifact reconciliation (shared with the
        # router path via ``_handle_recover_deferred_report_async``).
        try:
            reconciled = self._reconcile_deferred_report(
                child_instance_id=child_instance_id,
                child_message_id=child_message_id,
                injection_id=injection_id,
                source=source,
            )
        except Exception as exc:  # noqa: BLE001 — per-row fail-safe, re-raised
            logger.warning(
                f"[{source}] reconcile_deferred_report failed "
                f"child={child_instance_id[:8]}..., "
                f"msg={child_message_id[:8]}..., "
                f"injection_id={injection_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            raise
        if reconciled is None:
            # Reconciliation decided the row needs no further
            # work (e.g. parent is busy — skipped). The injection
            # row stays PENDING; lanes 3/4 will retry.
            return

        # Step 2: re-enter the natural completion path. The
        # sweep runs on a daemon thread, so we bridge via
        # ``run_coroutine_threadsafe(...).result(timeout=...)``.
        # The router path uses ``_handle_recover_deferred_report_async``
        # instead and awaits directly — calling ``.result()`` from
        # the loop thread would block the loop that must run the
        # scheduled coroutine.
        #
        # POST-DEEP-REVIEW (W3, 2026-08-20): per-row timeout
        # aligned with the sweep ``stop()`` thread-join budget.
        # ``stop()`` uses ``thread.join(timeout=10.0)``; the prior
        # 30s per-row timeout could orphan the daemon thread on
        # shutdown (the join would expire mid-.result()).
        # 8s leaves a 2s headroom for the join to complete cleanly;
        # a row that cannot complete within 8s is bumped to
        # ``out.errors`` by the per-row except handler and the
        # sweep continues to the next row (idempotency handles the
        # retry next cycle — this is the safer-for-shutdown
        # choice).
        try:
            loop = self._get_event_loop()
            future = asyncio.run_coroutine_threadsafe(
                self._reenter_completion_async(
                    child_instance_id=child_instance_id,
                    child_message_id=child_message_id,
                    source=source,
                ),
                loop,
            )
            future.result(timeout=8.0)
        except Exception as exc:  # noqa: BLE001 — per-row fail-safe, re-raised
            logger.warning(
                f"[{source}] re-enter completion failed "
                f"child={child_instance_id[:8]}..., "
                f"msg={child_message_id[:8]}...: "
                f"{type(exc).__name__}: {exc}"
            )
            raise

    # ─── Wedge-fix helpers (sub-shape c carrier revival) ─────────────
    #
    # Backing helpers for the sub-shape (c) carrier-revival seam in
    # :meth:`_reconcile_deferred_report` and its async sibling. Kept as
    # small, sync-only methods so both sync + async call sites share
    # the same logic (the async variant off-loads to a thread via
    # ``asyncio.to_thread``).

    def _has_live_process_report_carrier(
        self,
        *,
        message_id: str,
    ) -> bool:
        """Return True iff any PROCESS_REPORT Task for ``message_id``
        is in a LIVE state (PENDING or RUNNING).

        Used by sub-shape (c) to detect the wedge condition: a READY
        ``MessageQueue`` row whose PROCESS_REPORT carrier has been
        CANCELLED (typically by a pre-fix Pattern (d) false-positive).
        When no live carrier exists AND the parent is alive AND the
        parent is not dead-terminal (TERMINATED), the seam enqueues
        a fresh carrier + ``notify_work()`` to wake the WC parent.

        Idempotency: a live carrier means the wedge is NOT active —
        the existing carrier will deliver, no revival needed.

        Args:
            message_id: The ``MessageQueue.message_id`` of the report
                whose carrier presence we are checking.

        Returns:
            True iff a live PROCESS_REPORT Task exists for this
            message_id, False otherwise (no task, or all tasks are
            in a terminal status — CANCELLED / COMPLETED / FAILED).
        """
        from sqlmodel import Session as _SQLModelSession, select as _select
        from .repositories.task.models import (
            Task as _TaskCarrier,
            TaskStatus as _TaskStatusCarrier,
            TaskType as _TaskTypeCarrier,
        )
        live_statuses = (
            _TaskStatusCarrier.PENDING.value,
            _TaskStatusCarrier.RUNNING.value,
        )
        with _SQLModelSession(self.engine) as db_session:
            stmt = (
                _select(_TaskCarrier)
                .where(_TaskCarrier.message_id == message_id)
                .where(_TaskCarrier.task_type == _TaskTypeCarrier.PROCESS_REPORT.value)
                .where(_TaskCarrier.status.in_(live_statuses))
            )
            return db_session.exec(stmt).first() is not None

    def _is_parent_alive(self, parent_row: Any | None) -> bool:
        """Return True iff ``parent_row`` is in an alive instance
        status (``IDLE`` / ``RUNNING`` / ``PAUSED`` / ``QUEUED`` /
        ``WAITING_CHILDREN``).

        The alive-status set is the canonical
        ``daemon.constants.ALIVE_INSTANCE_STATUSES`` — same source of
        truth as
        ``daemon/services/job_recovery_service.py::_is_instance_alive``
        (Pattern d Fix 2 — the alive-instance guard that prevents the
        wedge-fix class from re-opening). A missing parent row
        (``None``) returns ``False`` (dead-parent path); a TERMINATED
        parent is dead.

        Args:
            parent_row: An ``Instance`` ORM row, or ``None`` if the
                row was missing at read time.

        Returns:
            True iff the parent is alive, False otherwise.
        """
        if parent_row is None:
            return False
        return parent_row.status in ALIVE_INSTANCE_STATUSES

    def _reconcile_deferred_report(
        self,
        *,
        child_instance_id: str,
        child_message_id: str,
        injection_id: str,
        source: str,
    ) -> dict | None:
        """Partial-artifact reconciliation for a recovered marker.

        Phase 2 task 2.2. Keyed on the injection row, three
        sub-shapes:

        (a) ``report_message_id IS NULL`` (C4 — the marker-first
            Site-1 shape) → FULL artifact creation. Create the
            ``completion_report`` ``MessageQueue`` row, create the
            ``PROCESS_REPORT`` ``Task`` row, and UPDATE the
            injection row's ``report_message_id`` + ``content``
            columns in-place (the injection row IS the row the
            router/sweep transitioned — a fresh INSERT would
            violate the partial unique index).
        (b) Message exists, task missing (the 2419-2437 shape) →
            create task only. UPDATE injection row's
            ``recovery_attempted_at`` (already set by
            ``transition_deferred_to_pending``; no-op if
            already stamped).
        (c) Both exist → delivery only. UPDATE injection row's
            ``recovery_attempted_at`` (idempotent).

        The injection row is mutated via SQLAlchemy Core
        ``UPDATE ... WHERE injection_id = :id`` (not ORM
        ``session.add``) so the WriteGuardSession + the
        reconciliation row writes share a single transaction.

        Returns:
            A summary dict with the shape of the reconciliation
            (used by the structured log); ``None`` when the
            caller should skip re-entry (parent is busy, or
            the row no longer exists).
        """
        from .repositories.message_queue.models import (
            MessageQueue,
            MessageStatus,
            MessageType,
        )
        from .repositories.report_injection.models import (
            ReportInjection,
            ReportInjectionState,
        )
        from .repositories.task.models import Task, TaskStatus, TaskType

        # ── db-pool-idle-txn F8.4 (D-33): P0/P1/P2 scope split ────────────
        # Same shape as the async sibling: no manager-engine
        # transaction open across the cross-thread bridge (DR-26 —
        # the bridge's call shape and 8.0 s timeout are PRESERVED;
        # only its POSITION changed: it now runs in P1, OUTSIDE any
        # held manager-engine session scope) and none across the
        # nested-session carrier check (F8.4). W-2 (code-review
        # council): ``_write_guard`` is held ONCE around the whole body
        # (P0+P1+P2) — base parity; base held it once, so a
        # ``pause_writes()`` arriving mid-reconcile could never raise
        # here. The SESSIONS stay split (the transaction split is F8's
        # requirement, not the guard split): no manager-engine
        # transaction is open across any await.
        with self._write_guard:
            with self._session_scope() as session:
                # ── P0: read-decide scope ──
                inj = session.get(ReportInjection, injection_id)
                if inj is None:
                    logger.info(
                        f"[{source}] reconcile: injection row "
                        f"{injection_id[:8]}... gone (concurrent delete?)"
                    )
                    return None

                # Defensive: another actor escalated the row to
                # terminal (INJECTED / TASK_DELIVERED) between the
                # transition and this read. Skip — delivery has
                # happened.
                if inj.state in (
                    ReportInjectionState.INJECTED.value,
                    ReportInjectionState.TASK_DELIVERED.value,
                ):
                    logger.info(
                        f"[{source}] reconcile: injection "
                        f"{injection_id[:8]}... already terminal "
                        f"({inj.state}); skipping"
                    )
                    return None

                from .repositories.instance.models import Instance
                child_row = session.get(Instance, child_instance_id)
                child_row_missing = child_row is None
                child_agent_id = (
                    None if child_row_missing else child_row.agent_id
                )
                # W-1 (code-review council): a MISSING child Instance row
                # skips the content fetch (base parity — the helpers did
                # ``if child_row is not None:``); the ``"agent"``
                # fallback applies ONLY to row-present/agent_id-NULL.
                fetch_agent_id: str | None = (
                    None if child_row_missing else (child_agent_id or "agent")
                )
                # Sub-shape decision: (a) needs the P1 content fetch;
                # (c) needs the pre-scope carrier check — gated on the
                # P0-observed (c)-reachability (message AND task both
                # present), mirroring the original in-scope call
                # conditions exactly so (b)-shape reconciles do not
                # pay a needless second session checkout.
                needs_content_fetch = inj.report_message_id is None
                report_message_id_pre = (
                    None if needs_content_fetch else inj.report_message_id
                )
                carrier_check_needed = False
                if report_message_id_pre is not None:
                    _task_pre = session.exec(
                        select(Task)
                        .where(Task.message_id == report_message_id_pre)
                    ).first()
                    _msg_pre = session.exec(
                        select(MessageQueue)
                        .where(MessageQueue.message_id == report_message_id_pre)
                    ).first()
                    carrier_check_needed = (
                        _task_pre is not None and _msg_pre is not None
                    )

            # ── F8.6a / DR-10 — TEST-ONLY P0→P2 seam hook ────────────────────
            # Never set on any production path; the F8-c pin installs it to
            # flip the injection row to a terminal state at the exact race
            # point (after P0's scope closed, before P2's scope opens) and
            # assert NO artefacts are created.
            seam_hook = getattr(self, "_f8_p0_p2_seam_hook", None)
            if seam_hook is not None:  # pragma: no cover — test-only seam
                seam_hook(injection_id)

            # ── F8.3 / F8.4 — carrier check OUTSIDE any held manager-engine scope ──
            # The callee opens its OWN manager-engine session
            # (``_has_live_process_report_carrier``); called inside the
            # held scope its checkout wait (bounded by pool_timeout=30 s)
            # would park the outer backend idle-in-txn. Computed BEFORE
            # the P2 scope opens; keyed on the P0-observed
            # report_message_id (write-once per row lifecycle).
            live_carrier_exists: bool | None = None
            if carrier_check_needed:
                live_carrier_exists = self._has_live_process_report_carrier(
                    message_id=report_message_id_pre
                )

            # ── P1: content fetch — NO manager-engine transaction open ───────
            # Sync content-fetch seam — correct for the SWEEP path (caller
            # runs on a non-loop ``threading.Thread``). The router path uses
            # :meth:`_reconcile_deferred_report_async` which ``await``s
            # directly (no ``run_coroutine_threadsafe(...).result(...)``
            # from the loop thread → no self-block).
            content = "[No response content]"
            if needs_content_fetch:
                content = self._fetch_subshape_a_content_sync(
                    child_instance_id=child_instance_id,
                    child_agent_id=fetch_agent_id,
                )

            with self._session_scope() as session:
                # ── P2: write scope ──
                # F8.7 — RE-READ ``inj`` (the P0 row is detached after
                # the P0 scope closed).
                inj = session.get(ReportInjection, injection_id)
                if inj is None:
                    logger.info(
                        f"[{source}] reconcile: injection row "
                        f"{injection_id[:8]}... gone at P2 "
                        f"(concurrent delete?); skipping"
                    )
                    return None

                # F8.6 — RE-ASSERT the terminal guard against the
                # RE-READ row (the concurrent-escalation trap).
                if inj.state in (
                    ReportInjectionState.INJECTED.value,
                    ReportInjectionState.TASK_DELIVERED.value,
                ):
                    logger.info(
                        f"[{source}] reconcile: injection "
                        f"{injection_id[:8]}... escalated to terminal "
                        f"({inj.state}) between P0 and P2; skipping"
                    )
                    return None

                # Phase 1 / T8 (e) dead-parent guard (plan
                # ``.agents/shared/planning/pause-resume-terminate-tree-fix/``)
                # — RE-ASSERTED in P2 against the re-read row (F8.6).
                # The predicate mirrors the T8 (a) enqueue seam check
                # exactly (``parent is None or parent.status ==
                # TERMINATED``). Best-effort: a missing parent row
                # (``None``) is treated as dead-parent (the d14cbde5-
                # class signature).
                from .repositories.instance.models import InstanceStatus
                parent_row = session.get(Instance, inj.parent_instance_id)
                db_dead_parent = (
                    parent_row is None
                    or parent_row.status == InstanceStatus.TERMINATED.value
                )

                # Sub-shape (a): marker-first Site 1 — re-derived from
                # the RE-READ row (a concurrent artifact creator between
                # P0 and P2 falls through to (b)/(c) below).
                if inj.report_message_id is None:
                    return self._create_subshape_a_artifacts(
                        session=session,
                        inj=inj,
                        child_instance_id=child_instance_id,
                        child_message_id=child_message_id,
                        injection_id=injection_id,
                        source=source,
                        content=content,
                    )

                # Sub-shape (b) + (c): row already has an artifact.
                report_message_id = inj.report_message_id
                # Does the message + task already exist?
                existing_task = session.exec(
                    select(Task)
                    .where(Task.message_id == report_message_id)
                ).first()
                existing_message = session.exec(
                    select(MessageQueue)
                    .where(MessageQueue.message_id == report_message_id)
                ).first()

                if existing_message is None:
                    # Sub-shape (b) — message is gone (very unusual;
                    # could happen after a manual DB cleanup). Re-
                    # create the message row + create the task.
                    if db_dead_parent:
                        # Phase 1 / T8 (e) dead-parent guard. Mirror of
                        # the T8 (a) enqueue seam — recreate the
                        # message row but mark it FAILED; skip the
                        # PROCESS_REPORT Task INSERT (would be
                        # permanently unclaimable, pause gate).
                        session.add(
                            MessageQueue(
                                message_id=report_message_id,
                                instance_id=inj.parent_instance_id,
                                content=inj.content or "[Reconstructed report]",
                                source=(
                                    f"internal_report:"
                                    f"{child_instance_id}:{child_message_id}"
                                ),
                                type=MessageType.COMPLETION_REPORT.value,
                                status=MessageStatus.FAILED.value,
                                priority=0,
                                enqueued_at=now_utc_naive(),  # naive-UTC digits (DC-A fix)
                            )
                        )
                        logger.info(
                            f"[{source}] reconcile (sub-shape b, message-only): "
                            f"dead-parent skip — recreated message marked "
                            f"FAILED, no PROCESS_REPORT Task created. parent="
                            f"{inj.parent_instance_id[:8]}..., "
                            f"parent_status={parent_row.status if parent_row else 'missing'}, "
                            f"child={child_instance_id[:8]}..."
                        )
                        session.commit()
                        return {
                            "shape": "dead_parent_skip",
                            "report_message_id": report_message_id,
                        }
                    session.add(
                        MessageQueue(
                            message_id=report_message_id,
                            instance_id=inj.parent_instance_id,
                            content=inj.content or "[Reconstructed report]",
                            source=(
                                f"internal_report:"
                                f"{child_instance_id}:{child_message_id}"
                            ),
                            type=MessageType.COMPLETION_REPORT.value,
                            status=MessageStatus.READY.value,
                            priority=0,
                            enqueued_at=now_utc_naive(),  # naive-UTC digits (DC-A fix)
                        )
                    )
                    if existing_task is None:
                        session.add(
                            Task(
                                task_type=TaskType.PROCESS_REPORT.value,
                                instance_id=inj.parent_instance_id,
                                message_id=report_message_id,
                                status=TaskStatus.PENDING.value,
                                created_at=datetime.now(timezone.utc),
                            )
                        )
                    logger.info(
                        f"[{source}] reconcile (sub-shape b, message-only): "
                        f"recreated message + task "
                        f"parent={inj.parent_instance_id[:8]}..., "
                        f"child={child_instance_id[:8]}...; notify_work()"
                    )
                    # Explicit commit — ``_session_scope`` rolls
                    # back uncommitted rows on close. Without this
                    # the recreated message + task vanish the moment
                    # the session-scope exits and the parent's
                    # processor never sees the report.
                    session.commit()
                    # Wake the worker pool OUTSIDE the transaction so
                    # the commit is durable before the pool wakes a
                    # worker (avoids a race where a worker claims a
                    # row that hasn't been committed yet). Mirrors
                    # the c_revival shape at manager.py:7312-7313 and
                    # the item-5 task_only_create sibling fix at
                    # manager.py:7247-7255. Council warning W3:
                    # without this notify the re-created carrier
                    # waits for the next poll (delay, not wedge).
                    self._notify_all_pools()
                    return {
                        "shape": "message_only_recreate",
                        "report_message_id": report_message_id,
                    }

                if existing_task is None:
                    # Sub-shape (b) — message exists, task missing.
                    if db_dead_parent:
                        # Phase 1 / T8 (e) dead-parent guard — mirror
                        # of T8 (a). The existing message row is left
                        # untouched (already in the DB); no Task row
                        # is created (would be permanently
                        # unclaimable, pause gate). The injection row
                        # is the row this seam OWNS — flip its state
                        # to the dead-letter sentinel so downstream
                        # Lane-3/4 readers skip it.
                        session.execute(
                            sa_update(ReportInjection)
                            .where(ReportInjection.injection_id == injection_id)
                            .values(
                                state=ReportInjectionState.FAILED.value,  # dead-letter sentinel
                            )
                        )
                        logger.info(
                            f"[{source}] reconcile (sub-shape b, task-only): "
                            f"dead-parent skip — message already in DB, "
                            f"no PROCESS_REPORT Task created, injection "
                            f"row marked state=failed. parent="
                            f"{inj.parent_instance_id[:8]}..., "
                            f"parent_status={parent_row.status if parent_row else 'missing'}, "
                            f"child={child_instance_id[:8]}..."
                        )
                        session.commit()
                        return {
                            "shape": "dead_parent_skip",
                            "report_message_id": report_message_id,
                        }
                    session.add(
                        Task(
                            task_type=TaskType.PROCESS_REPORT.value,
                            instance_id=inj.parent_instance_id,
                            message_id=report_message_id,
                            status=TaskStatus.PENDING.value,
                            created_at=datetime.now(timezone.utc),
                        )
                    )
                    logger.info(
                        f"[{source}] reconcile (sub-shape b, task-only): "
                        f"created task "
                        f"parent={inj.parent_instance_id[:8]}..., "
                        f"child={child_instance_id[:8]}...; notify_work()"
                    )
                    # Same explicit-commit requirement as the
                    # message-only branch above.
                    session.commit()
                    # Wake the worker pool OUTSIDE the transaction so
                    # the commit is durable before the pool wakes a
                    # worker (avoids a race where a worker claims a
                    # row that hasn't been committed yet). Mirrors
                    # the c_revival shape at manager.py:7312-7313.
                    # Backlog row 5: without this notify, delivery
                    # waits for the next poll (delay, not wedge).
                    self._notify_all_pools()
                    return {
                        "shape": "task_only_create",
                        "report_message_id": report_message_id,
                    }

                # Sub-shape (c) — both exist. Normally the natural
                # path delivers; HOWEVER this is also the wedge-fix
                # carrier-revival seam. When the existing process_report
                # Task has been CANCELLED (e.g. by a pre-fix Pattern (d)
                # false-positive) and the parent is alive in
                # ``WAITING_CHILDREN``, the message sits READY in the
                # queue with no carrier to deliver it — the parent
                # never wakes. Detect this sub-shape (c) wedge and
                # enqueue a fresh carrier + ``notify_work()``.
                # Idempotent: if any live (PENDING/RUNNING) carrier
                # already exists for the message, the wedge is NOT
                # active — skip silently (the existing carrier will
                # deliver). The F2 dead-parent guard above already
                # short-circuits on dead parents; we re-check here so
                # the revival is bounded to alive parents only.
                # F8.3/F8.4 (db-pool-idle-txn): the carrier check ran
                # BEFORE this scope opened (the pre-computed
                # ``live_carrier_exists`` above) — the callee opens its
                # OWN manager-engine session, so running it inside this
                # held scope parks the outer backend idle-in-txn across
                # the callee's checkout wait.
                #
                # STRICT CONSUMER (A1 fix, db-pool-idle-txn): the flag is
                # consumed as ``is False`` — the check MUST have run and
                # MUST have reported "no live carrier". ``None`` means
                # UNKNOWN (the P0 snapshot did not reach the (c) shape,
                # so the check never ran) and must NEVER trigger a
                # revival: a revival would enqueue a SECOND carrier for
                # a message that may already have a live one (duplicate
                # delivery). Fail-safe: unknown ⇒ no revival.
                # ``_has_live_process_report_carrier`` returns a real
                # bool (``-> bool``; its only return is the
                # ``... is not None`` expression) and never None, so
                # False/True are the only non-unknown values.
                if (
                    live_carrier_exists is False
                    and not db_dead_parent
                    and self._is_parent_alive(parent_row)
                ):
                    # Wedge-fix revival: enqueue a fresh PROCESS_REPORT
                    # carrier (mirrors ``child_reports.py:2843-2852``)
                    # and wake the worker pool. ``sub_shape=c_revival``
                    # in the log data makes the seam diagnosable in
                    # production.
                    from .repositories.task.models import (
                        Task as _TaskRevival,
                        TaskStatus as _TaskStatusRevival,
                        TaskType as _TaskTypeRevival,
                    )
                    fresh_task = _TaskRevival(
                        task_type=_TaskTypeRevival.PROCESS_REPORT.value,
                        instance_id=inj.parent_instance_id,
                        message_id=report_message_id,
                        status=_TaskStatusRevival.PENDING.value,
                        created_at=datetime.now(timezone.utc),
                    )
                    session.add(fresh_task)
                    logger.warning(
                        f"[{source}] reconcile (sub-shape c, "
                        f"c_revival): no live carrier for message "
                        f"{report_message_id[:8]}... on alive parent "
                        f"{inj.parent_instance_id[:8]}...; "
                        f"enqueued fresh PROCESS_REPORT task + "
                        f"notify_work(). sub_shape=c_revival, "
                        f"parent_status="
                        f"{parent_row.status if parent_row else 'missing'}"
                    )
                    # Explicit commit — same constraint as the (b)
                    # branches above: ``_session_scope`` rolls back on
                    # close. Without the commit the fresh carrier
                    # vanishes and the parent's WC turn never wakes.
                    session.commit()
                    # Wake the worker pool OUTSIDE the transaction so
                    # the commit is durable before the pool wakes a
                    # worker (avoids a race where a worker claims a
                    # row that hasn't been committed yet).
                    self._notify_all_pools()
                    return {
                        "shape": "c_revival",
                        "report_message_id": report_message_id,
                    }

                logger.info(
                    f"[{source}] reconcile (sub-shape c, both-exist): "
                    f"delivery only "
                    f"parent={inj.parent_instance_id[:8]}..., "
                    f"child={child_instance_id[:8]}..."
                )
                return {
                    "shape": "delivery_only",
                    "report_message_id": report_message_id,
                }

    def _fetch_subshape_a_content_sync(
        self,
        *,
        child_instance_id: str,
        child_agent_id: str | None,
    ) -> str:
        """Sync content-fetch seam for sub-shape (a) — sweep path.

        Used by :meth:`_reconcile_deferred_report` (the SWEEP-side
        reconcile). The sweep runs on a non-loop
        ``threading.Thread``, so the cross-thread bridge
        ``asyncio.run_coroutine_threadsafe(...).result(timeout=8.0)``
        is correct: the calling thread is NOT the loop thread,
        so the loop can run the scheduled coroutine while we
        block on ``.result()``.

        **Do NOT call this from the event loop thread** — it will
        self-block (Reviewer finding #2 follow-up at
        ``bcc02b92``). The router path uses
        :meth:`_fetch_subshape_a_content_async` instead, which
        ``await``s directly on the loop.

        F8.4 (db-pool-idle-txn lane, DR-26): the signature carries
        ``child_agent_id`` — resolved by the caller in the P0
        read-decide scope. W-1 base-parity contract:
        ``child_agent_id=None`` means the child Instance row is
        MISSING and the fetch is SKIPPED (the ``if child_agent_id:``
        guard) — content stays empty, matching base's
        ``if child_row is not None:`` shape; the ``"agent"`` fallback
        applies only to row-present/agent_id-NULL. The bridge's call
        shape and its 8.0 s
        timeout are PRESERVED; only its POSITION changed — the
        helper is invoked from the reconcile's P1 phase, OUTSIDE
        any held manager-engine session scope (the P0 scope is
        closed before this runs). Callers MUST NOT invoke this
        from inside a manager-engine session scope (F8-a).

        POST-DEEP-REVIEW (W3, 2026-08-20): timeout aligned with
        the sweep ``stop()`` thread-join budget. The prior 15s
        timeout could orphan the daemon thread on shutdown — the
        join would expire mid-.result(). 8s leaves a 2s headroom
        for the join; a content fetch that exceeds the budget
        falls back to ``"[No response content]"`` and the row is
        DELIVERED with it (base-parity degraded delivery — nothing
        re-fetches the content later).

        Returns:
            The child's last assistant content, ``""`` when the child
            Instance row is MISSING (the fetch is skipped — the W-1
            base-parity contract above), or
            ``"[No response content]"`` on an empty/failed fetch.
        """
        content = ""
        try:
            if child_agent_id:
                from .services.child_reports import (
                    ChildReportsService,
                )
                # Re-use the existing
                # ``_get_last_assistant_message`` async helper
                # via a one-shot asyncio hop.
                loop = self._get_event_loop()
                content = asyncio.run_coroutine_threadsafe(
                    ChildReportsService._get_last_assistant_message(
                        self._child_reports_service,
                        child_instance_id,
                        child_agent_id,
                    ),
                    loop,
                ).result(timeout=8.0) or "[No response content]"
        except Exception as exc:  # noqa: BLE001 — best-effort content fetch
            logger.warning(
                f"reconcile: content fetch failed "
                f"child={child_instance_id[:8]}...: "
                f"{type(exc).__name__}: {exc} — using empty"
            )
            content = "[No response content]"
        return content

    async def _fetch_subshape_a_content_async(
        self,
        *,
        child_instance_id: str,
        child_agent_id: str | None,
    ) -> str:
        """Async content-fetch seam for sub-shape (a) — router path.

        Used by :meth:`_reconcile_deferred_report_async` (the
        ROUTER-side reconcile). The router runs on the manager's
        event loop, so the content fetch is ``await``ed directly
        on the loop — no ``run_coroutine_threadsafe(...).result(...)``
        bridge, no self-block.

        **Do NOT call this from a non-loop thread** — it will
        raise ``RuntimeError: ... object asyncgen_hooks is
        required``. Use
        :meth:`_fetch_subshape_a_content_sync` from a worker /
        daemon thread instead.

        F8.2 (db-pool-idle-txn lane): the signature carries
        ``child_agent_id`` — resolved by the caller in the P0
        read-decide scope — and this helper performs the fetch
        with **NO manager-engine session open anywhere** (the
        W-1 base-parity contract: ``child_agent_id=None`` means the
        child Instance row is MISSING and the fetch is SKIPPED
        (the ``if child_agent_id:`` guard) — content stays empty,
        matching base's ``if child_row is not None:`` shape;
        checkpoint read rides the P2 saver pool; the caller's
        manager-engine scope is closed before this runs and only
        re-opens for the P2 write). Callers MUST NOT invoke this
        from inside a manager-engine session scope (F8-a).

        Returns:
            The child's last assistant content, ``""`` when the child
            Instance row is MISSING (the fetch is skipped — the W-1
            base-parity contract above), or
            ``"[No response content]"`` on an empty/failed fetch.
        """
        content = ""
        try:
            if child_agent_id:
                from .services.child_reports import (
                    ChildReportsService,
                )
                content = (
                    await ChildReportsService._get_last_assistant_message(
                        self._child_reports_service,
                        child_instance_id,
                        child_agent_id,
                    )
                ) or "[No response content]"
        except Exception as exc:
            logger.warning(
                f"reconcile: content fetch failed "
                f"child={child_instance_id[:8]}...: "
                f"{type(exc).__name__}: {exc} — using empty"
            )
            content = "[No response content]"
        return content

    def _create_subshape_a_artifacts(
        self,
        *,
        session,
        inj: "ReportInjection",
        child_instance_id: str,
        child_message_id: str,
        injection_id: str,
        source: str,
        content: str,
    ) -> dict:
        """Sub-shape (a) artifact creation — shared between router + sweep.

        Threading-agnostic — runs inside the caller's open
        ``session_scope`` + ``_write_guard``. Only the content
        fetch seam differs between the two entry points (see
        :meth:`_fetch_subshape_a_content_sync` /
        :meth:`_fetch_subshape_a_content_async`); the
        message+task+UPDATE step lives in ONE place so router and
        sweep cannot drift.

        Side effects (single transaction):
        1. Insert ``completion_report`` ``MessageQueue`` row.
        2. Insert ``PROCESS_REPORT`` ``Task`` row.
        3. UPDATE the injection row IN-PLACE with the artifact
           handle — a fresh INSERT would violate the
           obligation-triple partial unique index.

        Phase 1 / T8 (e) dead-parent guard (plan
        ``.agents/shared/planning/pause-resume-terminate-tree-fix/``):
        the same dead-parent check applied at the enqueue seam
        (``child_reports.py`` T8 (a)) is also applied here. The
        recover-from-DEFERRED path is a secondary seam — a
        recovered marker that transitions a deferred injection to
        PENDING and then tries to mint a fresh ``PROCESS_REPORT``
        Task is structurally identical to the natural enqueue
        path. If the parent is missing or TERMINATED at recovery
        time, the freshly-minted Task would be permanently
        unclaimable (pause gate, plan §R8). So:

          * ``MessageQueue`` row INSERTED but immediately marked
            ``MessageStatus.FAILED.value`` (audit + payload
            retention, mirror of T8 (a) Axis 2 = 2a).
          * ``PROCESS_REPORT`` ``Task`` row SKIPPED.
          * ``ReportInjection`` row's ``report_message_id`` is
            still updated in-place so the obligation-triple
            consistency is preserved (the row references the now-
            failed message).
          * The injection row's ``state`` is transitioned to a
            dead-letter terminal marker via UPDATE — the
            ``ReportInjectionState.FAILED`` sentinel (INJECTED /
            TASK_DELIVERED would falsely signal delivery; see the
            enum member comment in models.py, plan §T8 (b)).
          * Returns ``{"shape": "dead_parent_skip", ...}`` so the
            caller suppresses re-entry (the parent cascade path
            is invalid for a dead parent).

        Returns:
            Summary dict with ``shape`` and ``report_message_id``
            (the caller passes this through the structured log).
        """
        from .repositories.instance.models import InstanceStatus
        from .repositories.report_injection.models import ReportInjection

        # T8 (e) dead-parent guard — read the parent Instance row
        # (best-effort: if the row is missing the SELECT returns
        # None which matches the predicate). The check uses the
        # same predicate as the enqueue seam (T8 (a)):
        # ``parent is None or parent.status == TERMINATED``.
        parent_row = session.get(Instance, inj.parent_instance_id)
        db_dead_parent = (
            parent_row is None
            or parent_row.status == InstanceStatus.TERMINATED.value
        )

        report_message_id = str(uuid.uuid4())
        # 1. completion_report MessageQueue row
        if db_dead_parent:
            # Mark the message row FAILED atomically with the
            # injection UPDATE so the failure state survives the
            # commit. The row is RETAINED (plan §Axis 2 = 2a)
            # but its status reflects non-delivery honestly.
            session.add(
                MessageQueue(
                    message_id=report_message_id,
                    instance_id=inj.parent_instance_id,
                    content=content,
                    source=(
                        f"internal_report:"
                        f"{child_instance_id}:{child_message_id}"
                    ),
                    type=MessageType.COMPLETION_REPORT.value,
                    status=MessageStatus.FAILED.value,
                    priority=0,
                    enqueued_at=now_utc_naive(),  # naive-UTC digits (DC-A fix)
                )
            )
        else:
            session.add(
                MessageQueue(
                    message_id=report_message_id,
                    instance_id=inj.parent_instance_id,
                    content=content,
                    source=(
                        f"internal_report:"
                        f"{child_instance_id}:{child_message_id}"
                    ),
                    type=MessageType.COMPLETION_REPORT.value,
                    status=MessageStatus.READY.value,
                    priority=0,
                    enqueued_at=now_utc_naive(),  # naive-UTC digits (DC-A fix)
                )
            )

        # 2. PROCESS_REPORT Task row — T8 (e) skip when dead-parent
        if not db_dead_parent:
            session.add(
                Task(
                    task_type=TaskType.PROCESS_REPORT.value,
                    instance_id=inj.parent_instance_id,
                    message_id=report_message_id,
                    status=TaskStatus.PENDING.value,
                    created_at=datetime.now(timezone.utc),
                )
            )

        # 3. UPDATE injection row IN-PLACE — backfill the
        #    artifact (NOT a fresh INSERT — that would violate
        #    the obligation-triple partial unique index).
        if db_dead_parent:
            # T8 (e) dead-parent: also flip the injection row's
            # state to the dead-letter sentinel so downstream
            # Lane-3/4 readers skip it on the next sweep. The
            # report_message_id is still backfilled for obligation-
            # triple consistency.
            session.execute(
                sa_update(ReportInjection)
                .where(ReportInjection.injection_id == injection_id)
                .values(
                    report_message_id=report_message_id,
                    content=content,
                    state=ReportInjectionState.FAILED.value,  # dead-letter sentinel
                )
            )
            logger.info(
                f"[{source}] reconcile (sub-shape a, NULL): "
                f"dead-parent skip — message marked FAILED, no "
                f"PROCESS_REPORT Task created, injection row "
                f"marked state=failed. parent="
                f"{inj.parent_instance_id[:8] if inj.parent_instance_id else '?'}..., "
                f"parent_status={parent_row.status if parent_row else 'missing'}, "
                f"report_message_id={report_message_id}, "
                f"injection_id={injection_id[:8]}..."
            )
        else:
            session.execute(
                sa_update(ReportInjection)
                .where(ReportInjection.injection_id == injection_id)
                .values(
                    report_message_id=report_message_id,
                    content=content,
                )
            )
            logger.info(
                f"[{source}] reconcile (sub-shape a, NULL): "
                f"created message+task+backfill injection "
                f"parent={inj.parent_instance_id[:8]}..., "
                f"child={child_instance_id[:8]}..."
            )

        # The session_scope context manager rolls back on
        # ``close()`` — without an explicit commit the
        # message + task + UPDATE are all lost. Single commit
        # covers all three writes atomically.
        session.commit()
        if db_dead_parent:
            return {
                "shape": "dead_parent_skip",
                "report_message_id": report_message_id,
            }
        return {
            "shape": "null_marker_first",
            "report_message_id": report_message_id,
        }

    async def _reconcile_deferred_report_async(
        self,
        *,
        child_instance_id: str,
        child_message_id: str,
        injection_id: str,
        source: str,
    ) -> dict | None:
        """Async variant of :meth:`_reconcile_deferred_report`.

        Phase 2 (pause-report-recovery) follow-up to
        ``bcc02b92`` — fixes the inner
        ``run_coroutine_threadsafe(...).result(...)`` that
        remained in sub-shape (a) of the sync reconcile. The
        previous fix split the RE-ENTRY step
        (:meth:`_handle_recover_deferred_report_async` +
        :meth:`_reenter_completion_async`); the inner reconcile
        was still sync and self-blocked the loop on the router
        path for the highest-value Site-1 shape.

        Used by the ROUTER path
        (:meth:`_handle_recover_deferred_report_async`) which
        runs ON the manager's event loop.

        db-pool-idle-txn F8 (D-33): the body is a P0/P1/P2 scope
        split — NO manager-engine transaction is open across any
        ``await``. P0 (read-decide) reads the injection row, the
        child's agent_id and the sub-shape decision, then CLOSES;
        the sub-shape (c) carrier check (F8.3) and the sub-shape
        (a) content fetch via :meth:`_fetch_subshape_a_content_async`
        (direct ``await``, no cross-thread bridge) run with NO
        manager-engine session held; P2 (write) re-opens the scope,
        RE-READS the injection row (F8.7), RE-ASSERTS the terminal +
        dead-parent guards against the fresh row (F8.6), and writes
        in ONE transaction. Sub-shape (b)/(c) reads live entirely
        inside P2 — synchronous DB writes only.

        Artifact creation is shared with the sync variant via
        :meth:`_create_subshape_a_artifacts` so router and
        sweep cannot drift.

        Returns:
            A summary dict with the shape of the reconciliation
            (used by the structured log); ``None`` when the
            caller should skip re-entry (parent is busy, or
            the row no longer exists).
        """
        from .repositories.message_queue.models import (
            MessageQueue,
            MessageStatus,
            MessageType,
        )
        from .repositories.report_injection.models import (
            ReportInjection,
            ReportInjectionState,
        )
        from .repositories.task.models import Task, TaskStatus, TaskType

        # ── db-pool-idle-txn F8 (D-33): P0/P1/P2 scope split ──────────────
        # No manager-engine transaction may be open across an ``await``.
        # P0 reads everything the await-bearing phases need and CLOSES;
        # the awaits (carrier check, content fetch) run with no
        # manager-engine session held; P2 re-opens the scope, RE-READS
        # the injection row and RE-ASSERTS both guards against the
        # fresh row (a concurrent escalation between P0 and P2 must
        # not produce double delivery), then writes in ONE transaction.
        # W-2 (code-review council): ``_write_guard`` is held ONCE
        # around the whole body (P0+P1+P2) — base parity; base held it
        # once, so a ``pause_writes()`` arriving mid-reconcile could
        # never raise here. The SESSIONS stay split (the transaction
        # split is F8's requirement, not the guard split): no
        # manager-engine transaction is open across any await.
        with self._write_guard:
            with self._session_scope() as session:
                # ── P0: read-decide scope ──
                inj = session.get(ReportInjection, injection_id)
                if inj is None:
                    logger.info(
                        f"[{source}] reconcile: injection row "
                        f"{injection_id[:8]}... gone (concurrent delete?)"
                    )
                    return None

                # Defensive: another actor escalated the row to
                # terminal (INJECTED / TASK_DELIVERED) between the
                # transition and this read. Skip — delivery has
                # happened.
                if inj.state in (
                    ReportInjectionState.INJECTED.value,
                    ReportInjectionState.TASK_DELIVERED.value,
                ):
                    logger.info(
                        f"[{source}] reconcile: injection "
                        f"{injection_id[:8]}... already terminal "
                        f"({inj.state}); skipping"
                    )
                    return None

                from .repositories.instance.models import Instance
                child_row = session.get(Instance, child_instance_id)
                child_row_missing = child_row is None
                child_agent_id = (
                    None if child_row_missing else child_row.agent_id
                )
                # W-1 (code-review council): a MISSING child Instance row
                # skips the content fetch (base parity — the helpers did
                # ``if child_row is not None:``); the ``"agent"``
                # fallback applies ONLY to row-present/agent_id-NULL.
                fetch_agent_id: str | None = (
                    None if child_row_missing else (child_agent_id or "agent")
                )
                # Sub-shape decision: (a) needs the P1 content fetch;
                # (c) needs the pre-scope carrier check — gated on the
                # P0-observed (c)-reachability (message AND task both
                # present), mirroring the original in-scope call
                # conditions exactly so (b)-shape reconciles do not
                # pay a needless second session checkout.
                needs_content_fetch = inj.report_message_id is None
                report_message_id_pre = (
                    None if needs_content_fetch else inj.report_message_id
                )
                carrier_check_needed = False
                if report_message_id_pre is not None:
                    _task_pre = session.exec(
                        select(Task)
                        .where(Task.message_id == report_message_id_pre)
                    ).first()
                    _msg_pre = session.exec(
                        select(MessageQueue)
                        .where(MessageQueue.message_id == report_message_id_pre)
                    ).first()
                    carrier_check_needed = (
                        _task_pre is not None and _msg_pre is not None
                    )

            # ── F8.6a / DR-10 — TEST-ONLY P0→P2 seam hook ────────────────────
            # Never set on any production path; the F8-c pin installs it to
            # flip the injection row to a terminal state at the exact race
            # point (after P0's scope closed, before P2's scope opens) and
            # assert NO artefacts are created.
            seam_hook = getattr(self, "_f8_p0_p2_seam_hook", None)
            if seam_hook is not None:  # pragma: no cover — test-only seam
                seam_hook(injection_id)

            # ── F8.3 / F8.4 — carrier check OUTSIDE any held manager-engine scope ──
            # The callee opens its OWN manager-engine session
            # (``_has_live_process_report_carrier``); called inside the
            # held scope its checkout wait (bounded by pool_timeout=30 s)
            # would park the outer backend idle-in-txn. Computed BEFORE
            # the P2 scope opens; keyed on the P0-observed
            # report_message_id (write-once per row lifecycle).
            live_carrier_exists: bool | None = None
            if carrier_check_needed:
                live_carrier_exists = await asyncio.to_thread(
                    self._has_live_process_report_carrier,
                    message_id=report_message_id_pre,
                )

            # ── P1: content fetch — NO manager-engine transaction open ───────
            content = "[No response content]"
            if needs_content_fetch:
                # Await directly — do NOT use
                # ``run_coroutine_threadsafe(...).result(...)``
                # from the loop thread (would self-block). F8-e: the fetch
                # is BOUNDED (asyncio.wait_for) — the async twin's hold
                # must never be unbounded (the sync twin's bound is the
                # same 8.0 s, the sweep ``stop()`` join budget — W3). A
                # budget-exceeding fetch degrades to the fallback content
                # and the row is DELIVERED with it (base-parity degraded
                # delivery — nothing re-fetches the content later).
                try:
                    content = await asyncio.wait_for(
                        self._fetch_subshape_a_content_async(
                            child_instance_id=child_instance_id,
                            child_agent_id=fetch_agent_id,
                        ),
                        timeout=8.0,
                    )
                except TimeoutError:
                    logger.warning(
                        f"reconcile: async content fetch exceeded the 8.0s "
                        f"budget child={child_instance_id[:8]}... — using "
                        f"fallback content"
                    )
                    content = "[No response content]"

            with self._session_scope() as session:
                # ── P2: write scope ──
                # F8.7 — RE-READ ``inj``: the P0 row is detached after
                # the P0 scope closed; the write path must use a fresh
                # row.
                inj = session.get(ReportInjection, injection_id)
                if inj is None:
                    logger.info(
                        f"[{source}] reconcile: injection row "
                        f"{injection_id[:8]}... gone at P2 "
                        f"(concurrent delete?); skipping"
                    )
                    return None

                # F8.6 — RE-ASSERT the terminal guard against the
                # RE-READ row. The P0 snapshot is exactly the
                # double-delivery trap: a concurrent escalation between
                # P0's close and P2's open must be caught HERE.
                if inj.state in (
                    ReportInjectionState.INJECTED.value,
                    ReportInjectionState.TASK_DELIVERED.value,
                ):
                    logger.info(
                        f"[{source}] reconcile: injection "
                        f"{injection_id[:8]}... escalated to terminal "
                        f"({inj.state}) between P0 and P2; skipping"
                    )
                    return None

                # F2 fix: dead-parent guard in the ASYNC variant —
                # RE-ASSERTED in P2 against the re-read row (F8.6).
                # The predicate mirrors the sync sibling + the T8 (a)
                # enqueue seam exactly (``parent is None or
                # parent.status == TERMINATED``).
                from .repositories.instance.models import InstanceStatus
                parent_row = session.get(Instance, inj.parent_instance_id)
                db_dead_parent = (
                    parent_row is None
                    or parent_row.status == InstanceStatus.TERMINATED.value
                )

                # Sub-shape (a): marker-first Site 1 — re-derived from
                # the RE-READ row (a concurrent artifact creator between
                # P0 and P2 falls through to (b)/(c) below).
                if inj.report_message_id is None:
                    return self._create_subshape_a_artifacts(
                        session=session,
                        inj=inj,
                        child_instance_id=child_instance_id,
                        child_message_id=child_message_id,
                        injection_id=injection_id,
                        source=source,
                        content=content,
                    )

                # Sub-shape (b) + (c): row already has an artifact.
                report_message_id = inj.report_message_id
                existing_task = session.exec(
                    select(Task)
                    .where(Task.message_id == report_message_id)
                ).first()
                existing_message = session.exec(
                    select(MessageQueue)
                    .where(MessageQueue.message_id == report_message_id)
                ).first()

                if existing_message is None:
                    # Sub-shape (b) — message is gone (very unusual;
                    # could happen after a manual DB cleanup).
                    # Re-create the message row + create the task.
                    if db_dead_parent:
                        # F2: dead-parent skip — mirror of the sync
                        # sibling. Recreate the message row but mark
                        # it FAILED; skip the PROCESS_REPORT Task
                        # INSERT (would be permanently unclaimable,
                        # pause gate, plan §R8).
                        session.add(
                            MessageQueue(
                                message_id=report_message_id,
                                instance_id=inj.parent_instance_id,
                                content=inj.content or "[Reconstructed report]",
                                source=(
                                    f"internal_report:"
                                    f"{child_instance_id}:{child_message_id}"
                                ),
                                type=MessageType.COMPLETION_REPORT.value,
                                status=MessageStatus.FAILED.value,
                                priority=0,
                                enqueued_at=now_utc_naive(),  # naive-UTC digits (DC-A fix)
                            )
                        )
                        logger.info(
                            f"[{source}] reconcile (sub-shape b, message-only): "
                            f"dead-parent skip — recreated message marked "
                            f"FAILED, no PROCESS_REPORT Task created. parent="
                            f"{inj.parent_instance_id[:8]}..., "
                            f"parent_status={parent_row.status if parent_row else 'missing'}, "
                            f"child={child_instance_id[:8]}..."
                        )
                        session.commit()
                        return {
                            "shape": "dead_parent_skip",
                            "report_message_id": report_message_id,
                        }
                    session.add(
                        MessageQueue(
                            message_id=report_message_id,
                            instance_id=inj.parent_instance_id,
                            content=inj.content or "[Reconstructed report]",
                            source=(
                                f"internal_report:"
                                f"{child_instance_id}:{child_message_id}"
                            ),
                            type=MessageType.COMPLETION_REPORT.value,
                            status=MessageStatus.READY.value,
                            priority=0,
                            enqueued_at=now_utc_naive(),  # naive-UTC digits (DC-A fix)
                        )
                    )
                    if existing_task is None:
                        session.add(
                            Task(
                                task_type=TaskType.PROCESS_REPORT.value,
                                instance_id=inj.parent_instance_id,
                                message_id=report_message_id,
                                status=TaskStatus.PENDING.value,
                                created_at=datetime.now(timezone.utc),
                            )
                        )
                    logger.info(
                        f"[{source}] reconcile (sub-shape b, message-only): "
                        f"recreated message + task "
                        f"parent={inj.parent_instance_id[:8]}..., "
                        f"child={child_instance_id[:8]}...; notify_work()"
                    )
                    # Explicit commit — mirror of the sync sibling
                    # above. ``_session_scope`` rolls back on close
                    # so without the commit the recreated rows
                    # disappear and the router's re-entry finds no
                    # deliverable artefact.
                    session.commit()
                    # Wake the worker pool OUTSIDE the transaction so
                    # the commit is durable before the pool wakes a
                    # worker (avoids a race where a worker claims a
                    # row that hasn't been committed yet). Mirrors
                    # the c_revival shape at manager.py:7936-7937 and
                    # the item-5 task_only_create sibling fix at
                    # manager.py:7890-7898. Council warning W3:
                    # without this notify the re-created carrier
                    # waits for the next poll (delay, not wedge).
                    self._notify_all_pools()
                    return {
                        "shape": "message_only_recreate",
                        "report_message_id": report_message_id,
                    }

                if existing_task is None:
                    # Sub-shape (b) — message exists, task missing.
                    if db_dead_parent:
                        # F2: dead-parent skip — mirror of the sync
                        # sibling + T8 (a). The existing message row
                        # is left untouched (already in the DB); no
                        # Task row is created (would be permanently
                        # unclaimable, pause gate). The injection row
                        # is the row this seam OWNS — flip its state
                        # to the dead-letter sentinel so downstream
                        # Lane-3/4 readers skip it.
                        session.execute(
                            sa_update(ReportInjection)
                            .where(ReportInjection.injection_id == injection_id)
                            .values(
                                state=ReportInjectionState.FAILED.value,  # dead-letter sentinel
                            )
                        )
                        logger.info(
                            f"[{source}] reconcile (sub-shape b, task-only): "
                            f"dead-parent skip — message already in DB, "
                            f"no PROCESS_REPORT Task created, injection "
                            f"row marked state=failed. parent="
                            f"{inj.parent_instance_id[:8]}..., "
                            f"parent_status={parent_row.status if parent_row else 'missing'}, "
                            f"child={child_instance_id[:8]}..."
                        )
                        session.commit()
                        return {
                            "shape": "dead_parent_skip",
                            "report_message_id": report_message_id,
                        }
                    session.add(
                        Task(
                            task_type=TaskType.PROCESS_REPORT.value,
                            instance_id=inj.parent_instance_id,
                            message_id=report_message_id,
                            status=TaskStatus.PENDING.value,
                            created_at=datetime.now(timezone.utc),
                        )
                    )
                    logger.info(
                        f"[{source}] reconcile (sub-shape b, task-only): "
                        f"created task "
                        f"parent={inj.parent_instance_id[:8]}..., "
                        f"child={child_instance_id[:8]}...; notify_work()"
                    )
                    # Same explicit-commit requirement as the
                    # message-only branch above.
                    session.commit()
                    # Wake the worker pool OUTSIDE the transaction so
                    # the commit is durable before the pool wakes a
                    # worker (avoids a race where a worker claims a
                    # row that hasn't been committed yet). Mirrors
                    # the c_revival shape at manager.py:7936-7937.
                    # Backlog row 5: without this notify, delivery
                    # waits for the next poll (delay, not wedge).
                    self._notify_all_pools()
                    return {
                        "shape": "task_only_create",
                        "report_message_id": report_message_id,
                    }

                # Sub-shape (c) — both exist. Normally the natural
                # path delivers; HOWEVER this is also the wedge-fix
                # carrier-revival seam. When the existing process_report
                # Task has been CANCELLED (e.g. by a pre-fix Pattern (d)
                # false-positive) and the parent is alive in
                # ``WAITING_CHILDREN``, the message sits READY in the
                # queue with no carrier to deliver it — the parent
                # never wakes. Detect this sub-shape (c) wedge and
                # enqueue a fresh carrier + ``notify_work()``.
                # Idempotent: if any live (PENDING/RUNNING) carrier
                # already exists for the message, the wedge is NOT
                # active — skip silently (the existing carrier will
                # deliver). The F2 dead-parent guard above already
                # short-circuits on dead parents; we re-check here so
                # the revival is bounded to alive parents only.
                # F8.3/F8.4 (db-pool-idle-txn): the carrier check ran
                # BEFORE this scope opened (the pre-computed
                # ``live_carrier_exists`` above) — the callee opens its
                # OWN manager-engine session, so running it inside this
                # held scope parks the outer backend idle-in-txn across
                # the callee's checkout wait.
                #
                # STRICT CONSUMER (A1 fix, db-pool-idle-txn): the flag is
                # consumed as ``is False`` — the check MUST have run and
                # MUST have reported "no live carrier". ``None`` means
                # UNKNOWN (the P0 snapshot did not reach the (c) shape,
                # so the check never ran) and must NEVER trigger a
                # revival: a revival would enqueue a SECOND carrier for
                # a message that may already have a live one (duplicate
                # delivery). Fail-safe: unknown ⇒ no revival.
                # ``_has_live_process_report_carrier`` returns a real
                # bool (``-> bool``; its only return is the
                # ``... is not None`` expression) and never None, so
                # False/True are the only non-unknown values.
                if (
                    live_carrier_exists is False
                    and not db_dead_parent
                    and self._is_parent_alive(parent_row)
                ):
                    # Wedge-fix revival: enqueue a fresh PROCESS_REPORT
                    # carrier (mirrors ``child_reports.py:2843-2852``)
                    # and wake the worker pool. ``sub_shape=c_revival``
                    # in the log data makes the seam diagnosable in
                    # production.
                    from .repositories.task.models import (
                        Task as _TaskRevival,
                        TaskStatus as _TaskStatusRevival,
                        TaskType as _TaskTypeRevival,
                    )
                    fresh_task = _TaskRevival(
                        task_type=_TaskTypeRevival.PROCESS_REPORT.value,
                        instance_id=inj.parent_instance_id,
                        message_id=report_message_id,
                        status=_TaskStatusRevival.PENDING.value,
                        created_at=datetime.now(timezone.utc),
                    )
                    session.add(fresh_task)
                    logger.warning(
                        f"[{source}] reconcile (sub-shape c, "
                        f"c_revival): no live carrier for message "
                        f"{report_message_id[:8]}... on alive parent "
                        f"{inj.parent_instance_id[:8]}...; "
                        f"enqueued fresh PROCESS_REPORT task + "
                        f"notify_work(). sub_shape=c_revival, "
                        f"parent_status="
                        f"{parent_row.status if parent_row else 'missing'}"
                    )
                    # Explicit commit — mirror of the sync sibling.
                    session.commit()
                    # Wake the worker pool OUTSIDE the transaction so
                    # the commit is durable before the pool wakes a
                    # worker.
                    self._notify_all_pools()
                    return {
                        "shape": "c_revival",
                        "report_message_id": report_message_id,
                    }

                logger.info(
                    f"[{source}] reconcile (sub-shape c, both-exist): "
                    f"delivery only "
                    f"parent={inj.parent_instance_id[:8]}..., "
                    f"child={child_instance_id[:8]}..."
                )
                return {
                    "shape": "delivery_only",
                    "report_message_id": report_message_id,
                }

    async def _send_error_report(
        self, 
        instance_id: str, 
        error: str,
        error_type: str = "execution_error",
        message_id: str | None = None,
        root_failure_status: str | None = InstanceStatus.ERROR.value,  # husk-recovery lane (Seam E/E-1)
    ) -> None:
        """Send error report to parent instance when child fails permanently.
        
        Called when a child instance encounters an unrecoverable error:
        - Max retries exceeded
        - Stale task recovery failure
        - Cancellation (shutdown, user request)
        - Circuit breaker opened (via CircuitOpenError)
        - Unhandled exception
        
        This method:
        - Checks for duplicate error reports (idempotency)
        - Fetches metadata outside transaction
        - Performs atomic DB update: child status, message status, parent counter/cache,
          hierarchy deletion, and parent cascade
        - Enqueues error report message to parent
        - Broadcasts child_failed SSE event
        
        Args:
            instance_id: The child instance ID that has failed.
            error: The error message describing what went wrong.
            error_type: Category of error (e.g., "max_retries", "timeout", "circuit_breaker").
            message_id: Optional message ID that triggered the error.
        """
        return await self._error_reporting_service._send_error_report(
            instance_id=instance_id,
            error=error,
            error_type=error_type,
            message_id=message_id,
            root_failure_status=root_failure_status,  # husk-recovery lane (Seam E/E-1)
        )

    async def _get_last_assistant_message(
        self,
        instance_id: str,
        agent_id: str,
        *,
        skip_repair: bool = False,
    ) -> str | None:
        """Get the last assistant message from instance history.

        This is the default/simple approach for completion reports - just
        pass the agent's last response to the parent.

        Args:
            instance_id: The instance ID to get message from.
            agent_id: The agent ID (e.g., "developer", "leader"). Also
                drives the exclusion check in the raw call: when
                ``agent_id`` is in ``report_repair.repair_excluded_agents``
                (default derives from
                ``daemon.constants.REPORT_REPAIR_EXCLUDED_AGENTS``), repair
                is skipped and the (c) sanity marker is suppressed.
            skip_repair: When True, propagate to the raw call so the
                truncation check + LLM repair + combine fallback are
                all skipped. Used by interim paths (e.g.,
                ``_emit_in_progress``) that can fire on a non-terminal
                turn and must not double-repair alongside the terminal
                completion path.

        Returns:
            Formatted string with instance info and last message.
        """
        return await self._child_reports_service._get_last_assistant_message(
            instance_id,
            agent_id,
            skip_repair=skip_repair,
        )

    async def _get_last_assistant_message_raw(
        self,
        instance_id: str,
        *,
        skip_repair: bool = False,
        agent_id: str | None = None,
    ) -> str | None:
        """Get the raw last assistant message content (no formatting).

        Returns just the actual agent response content, matching the format
        used by MessageJobHandler when setting result_summary=result.content.

        Args:
            instance_id: The instance ID to get message from.
            skip_repair: When True, return the raw last content immediately
                after fetching — skip the truncation check, LLM repair,
                and combine fallback entirely. Used by the interim
                ``_emit_in_progress`` path to prevent double-repair
                with the terminal completion path.
            agent_id: Optional agent ID for the exclusion check. When
                ``agent_id`` is in
                ``report_repair.repair_excluded_agents`` (default
                derives from
                ``daemon.constants.REPORT_REPAIR_EXCLUDED_AGENTS``), repair
                is skipped.
                ``None`` means "unknown agent" — repair runs (safe default).

        Returns:
            The raw assistant message content, or None if not found.
        """
        return await self._child_reports_service._get_last_assistant_message_raw(
            instance_id,
            skip_repair=skip_repair,
            agent_id=agent_id,
        )

        
    async def _generate_and_broadcast_title(
        self, instance_id: str, message_content: str
    ) -> None:
        """Generate instance title asynchronously and broadcast the update.
        
        This runs as a fire-and-forget task to avoid delaying the 'completed' event.
        Errors are logged but not retried - title generation is best-effort.
        
        Args:
            instance_id: The instance to generate title for
            message_content: The message content to base the title on
        """
        return await self._title_gen_service._generate_and_broadcast_title(
            instance_id, message_content
        )

    async def get_queue_stats(self, instance_id: str):
        """Get queue statistics for an instance.

        Returns a dict with pending_count, processing_count,
        and oldest_message_age_seconds attributes.
        """
        return await self._messaging_service.get_queue_stats(instance_id)

    # ------------------------------------------------------------------
    # Attestation gate R2 facades (Phase 2, leader-completion-attestation
    # task 2.3 / CR-1). Both are SYNC `def` on purpose: the gate node is
    # async and bridges the whole evaluate() call via asyncio.to_thread,
    # so the facades themselves stay plain blocking reads (same split as
    # bus.count_pending_for_target_sync — the sync convenience API for
    # callers inside worker threads).
    # ------------------------------------------------------------------

    def count_pending_children(self, instance_id: str) -> int:
        """Count PENDING dependency watchers targeting this instance.

        Attestation-gate R2 input (``pending_children``). Forwards to
        ``DependencyBus.count_pending_for_target_sync`` (the bus's sync
        convenience API — the completion gate is the critical reader of
        pending-children state). Returns 0 when the bus singleton is
        absent (no bus ⇒ no watcher was ever registered ⇒ genuinely
        zero pending children, not a fail-open dodge).

        TOCTOU contract (CR-2): watcher registration commits
        POST-COMMIT in its own transaction BEFORE the dispatch tool
        result returns to the LLM, so a legitimately-delegating leader
        has its PENDING row visible here. There is NO
        same-txn-with-spawn atomicity — see
        ``daemon/services/attestation_gate.evaluate`` for the full
        contract; do NOT cite the child_reports deferral reads as
        same-txn precedents.

        Args:
            instance_id: The target (parent) instance id.

        Returns:
            Non-negative int count of PENDING watchers.
        """
        bus = get_dependency_bus()
        if bus is None:
            return 0
        return bus.count_pending_for_target_sync(instance_id)

    def get_queued_or_expected_wakeups(self, instance_id: str) -> int:
        """Count queued/expected wakeups for this instance.

        Attestation-gate R2 input (``queued_or_expected_wakeups``).
        Forwards to the messaging-service helper that sums the three
        ``next_retry_at``-held wakeup families (task / message_queue /
        job_queue_items) PLUS the expected-not-scheduled held wakeups
        (deferred + pause-held PENDING tasks). SYNC read — see the
        facade note above for the threading contract.

        Args:
            instance_id: The instance whose wakeups to count.

        Returns:
            Non-negative int sum (0 = no expected wakeup — one of the
            three simultaneous R2 deny conditions).
        """
        return self._messaging_service.get_queued_or_expected_wakeups(
            instance_id
        )

    # ------------------------------------------------------------------
    # Proposal B PR2 — the mission-record READ facades.
    #
    # These are the R2-region siblings of the four tree counters above.
    # They read the ``mission_records`` / ``mission_commissions`` tables
    # (the PR1 substrate) so the gate's census, its SOURCE U anchor and
    # its 5th R2 input can consume the RECORD instead of re-deriving
    # "what is this mission?" from message shapes.
    #
    # MODE-AWARE (the single gate): the reads are consulted ONLY when
    # the mission-record mode ladder is ``enforce``
    # (``ENSEMBLE_MISSION_RECORDS=enforce``). In ``dry`` (the ship
    # default) and ``off`` the facades return the INACTIVE value — the
    # legacy posture, byte-identical to pre-PR2. The gate itself never
    # consults the mode: the decision lives here, in ONE place.
    #
    # FAIL-OPEN (convention #3): a read failure NEVER degrades to a
    # ``0`` default. The count facade returns ``-1`` ("unknown") and
    # the census facade returns ``None`` ("no answer") — the callers
    # fall back to the legacy leg in both cases.
    # ------------------------------------------------------------------

    def count_outstanding_commissions(self, instance_id: str) -> int:
        """The FIFTH R2 input — the anchor-scoped outstanding count.

        The four tree counters above are TREE-scoped: they cannot see an
        OUT-OF-TREE commissioned worker (the nudge lane's blind spot —
        the D2 premature-settle class). This input is MISSION-record
        scoped — and since PR3 (MAJOR-1 ruling (c)) ANCHOR-scoped
        ACROSS ALL EPOCHS: the open epoch's rows AND the superseded
        epochs' orphaned rows both count. A ``job_continue``
        continuation that supersedes the epoch holding an outstanding
        commission does NOT release the hold — the mission stays held
        until a terminator retires the row (the reconciliation sweep's
        escape valve, RDRS lane 7). There is NO re-pointing and NO
        auto-supersede of orphaned rows (ruling (c)).

        Returns:
            ``0``  — inactive (mode ``dry``/``off``) OR every recorded
                      epoch of the anchor is commission-quiet.
            ``N>0``— some epoch of the anchor (open OR superseded) has
                      N outstanding commissions.
            ``-1`` — UNKNOWN (the read failed). The fail-open sentinel:
                      the caller treats it as "behave as before the
                      records existed", NEVER as "0 outstanding".

        TERMINATOR: PR3 wires ``satisfy_commission`` into the natural
        completion write path (the report-delivery terminator); the
        ``abandoned`` write + the TTL backstop are the
        reconciliation sweep's (RDRS lane 7).
        The abandonment IS live in production — the sweep abandons
        through the mission-record SERVICE
        (``MissionRecordService.abandon_commission`` → the repository's
        ONE guarded transition,
        ``MissionRecordRepository.transition_commission_state``).
        """
        if not mission_records_enforce_enabled():
            # Inactive input — the legacy quiet predicate is preserved
            # exactly (a real 0, not the unknown sentinel: the feature
            # is OFF, not unknown).
            return 0
        return _read_outstanding_commissions(self._engine, instance_id)

    def mission_has_commissions(self, instance_id: str) -> bool | None:
        """The delegation-census read: "does the open mission have any
        commission rows?"

        Replaces the tool-name-literal walk (``attestation_scanner``)
        when the record answers. The census is no longer reset by a new
        user message re-anchoring the window — the commission rows
        belong to the EPOCH.

        Returns:
            ``True``/``False`` — the record's answer (an open mission
                      with / without commission rows).
            ``None``   — no answer (no open epoch, or the read failed)
                      → the caller uses the LEGACY delegation scan
                      (the declared fallback leg).
        """
        if not mission_records_enforce_enabled():
            return None
        return _read_mission_census(self._engine, instance_id)

    def get_mission_founding_message_id(self, instance_id: str) -> str | None:
        """The SOURCE U anchor read: the open epoch's founding message id.

        ``None`` → the caller falls back to the LEGACY six-step exclusion
        ladder (today's behavior, exactly).
        """
        if not mission_records_enforce_enabled():
            return None
        return _read_founding_message_id(self._engine, instance_id)

    def get_open_mission_id(self, instance_id: str) -> str | None:
        """The open epoch's ``mission_id`` for this instance.

        A WRITER-side read (the re-founding amendment's no-carrier
        fallback). NOT mode-gated: the amendment is a record-side WRITE
        that runs in every mode where mints happen (``dry`` included) —
        the mode ladder gates the GATE-side reads (the census, the
        anchor lookup, the 5th R2 input), never the record-side writes.

        It is a FACADE GETTER rather than a private-attribute reach: the
        messaging service reads the record through the manager's public
        surface instead of ``manager._engine`` (the Facade-Forwarding
        Discipline's "no private reach across the facade" half).

        Fail-open: ``None`` on any failure (the caller then skips the
        amendment — the safe direction).
        """
        return _read_open_mission_id(self._engine, instance_id)

    def get_mission_anchor_instance_id(self, mission_id: str) -> str | None:
        """The ANCHOR INSTANCE of a mission row (``None`` on a miss).

        The re-founding amendment's TARGETING GUARD read: the
        amendment may only re-found the epoch whose anchor is the
        DELIVERING instance — a delivery whose carrier names a foreign
        mission must not move that mission's anchor.

        Fail-open: ``None`` on any failure (the caller then refuses the
        amendment).
        """
        return _read_mission_anchor_instance_id(self._engine, mission_id)

    def get_mission_id(self, instance_id: str) -> str | None:
        """The open epoch's ``mission_id`` (``None`` when there is none).

        The epoch tag for the deny ledger (proposal-b §2.4): a deny entry
        records the owning mission so the boundary prune can drop the
        closed-epoch entries.
        """
        if not mission_records_enforce_enabled():
            return None
        return _read_mission_id(self._engine, instance_id)

    def list_mission_outstanding_commissions(
        self, instance_id: str
    ) -> list[dict[str, Any]]:
        """The open mission's OUTSTANDING commission rows.

        The judge's SOURCE C membership half (proposal-b §3 NEW(v)):
        "C's membership = tree ∪ commissions". The tree walk can only
        see the STRUCTURAL descendants; the commission rows are the
        OUT-OF-TREE commissioned workers (the nudge lane) the tree
        walk can never see.

        Returns:
            One raw row per outstanding commission:
            ``{"instance_id": <worker>, "lane": <commission lane>,
            "state": <commission state>}``. Empty list when the mode is
            not ``enforce``, when there is no open mission, or when the
            read fails (the union is fail-open — counts-only C evidence,
            never a wrong verdict).

            The C-row SHAPE (the ``commissioned_pending`` status
            vocabulary) is owned by
            :mod:`daemon.services.attestation_resolver_activation` — this
            facade returns the raw record data, never the vocabulary.
        """
        if not mission_records_enforce_enabled():
            return []
        rows: list[dict[str, Any]] = []
        for commission in list_outstanding_commissions(self._engine, instance_id):
            rows.append(
                {
                    "instance_id": str(commission.worker_instance_id or ""),
                    "lane": str(commission.lane or ""),
                    "state": str(commission.state or ""),
                }
            )
        return rows

    # Live-descendants count cap (R2 third-input, 2026-09-06). The cap
    # bounds the BFS tree walk on the gate hot path; production trees are
    # well under 500 (the cap is admin-tool-only escalation territory,
    # mirroring ``_MAX_TRAVERSAL_DEPTH = 256`` precedent).
    LIVE_DESCENDANTS_BFS_CAP = 500

    def _count_descendants_busy_and_live(
        self, instance_id: str
    ) -> tuple[int, int]:
        """ONE BFS pass returning ``(busy_count, live_count)``.

        Shared walker for :meth:`count_live_descendants` and the
        2026-09-12 sibling :meth:`count_busy_descendants` (busy
        trigger suppression — the LCA mid-work trigger suppression
        feature). Both public methods invoke this helper so the BFS
        machinery (the ``get_tree_ids_permanent`` call + per-id
        ``repo.get`` reads + dormant work-en-route batched lookups)
        is identical — single source of truth for the descendant
        scan. The busy count is a strict subset of the live count
        (PAUSED is live-for-deny-protection but NOT busy for hint
        suppression; conditional-live dormant ids with work en route
        are live but NOT busy).

        Cost: ONE BFS pass per invocation. The two public methods
        together = two passes total (each independent). Gate sits on
        the routing hot path with a 20ms P95 budget; this helper's
        predecessor single-pass had P95 ~0.016ms (see
        :meth:`count_live_descendants` docstring) — two passes stay
        well under budget.

        Fail-open contract mirrors :meth:`count_live_descendants` —
        DB errors propagate out of this helper (the gate's
        ``except Exception`` DB seam converts them to fail-open
        ALLOWED with the relevant count surfaced as ``-1``).

        Args:
            instance_id: The leader instance whose subtree to scan
                (root is excluded from both counts).

        Returns:
            Tuple ``(busy_count, live_count)``. busy = status in
            ``{RUNNING, WAITING, WAITING_CHILDREN}`` (the
            unconditional-busy subset). live = the wi-1fbee2ec
            widened definition — ANY non-terminal descendant (the
            b08f40fe conditional-dormancy check retired for the live
            count by the 2026-11-01 leader adjudication; see
            :meth:`count_live_descendants`). Both 0 when the root is
            not found, has no descendants, or every descendant is
            terminal. Both bounded by :data:`LIVE_DESCENDANTS_BFS_CAP`.
        """
        repo = getattr(self, "_instance_repository", None)
        if repo is None:
            # No repo wired ⇒ no descendants known. Mirrors the
            # ``count_pending_children`` fail-closed-allow semantics:
            # unreadable ⇒ 0 (genuinely zero, not fail-open dodge).
            return (0, 0)
        # Permanent lineage — same source as ``get_tree_ids_permanent``;
        # the repository already caps the BFS at _MAX_TRAVERSAL_DEPTH=256
        # and WARN-logs if the cap is hit. We apply our own additional
        # cap of LIVE_DESCENDANTS_BFS_CAP on the descendant slice to
        # bound the hot-path cost.
        tree_ids = repo.get_tree_ids_permanent(instance_id)
        # Exclude the root itself.
        descendant_ids = [iid for iid in tree_ids if iid != instance_id]
        if not descendant_ids:
            return (0, 0)
        # Apply our hot-path cap.
        cap = self.LIVE_DESCENDANTS_BFS_CAP
        scanned = descendant_ids[:cap]
        terminal_statuses = {
            InstanceStatus.COMPLETED.value,
            InstanceStatus.TERMINATED.value,
            InstanceStatus.ERROR.value,
            InstanceStatus.FAILED.value,
        }
        # Busy subset = unconditional-live MINUS PAUSED. PAUSED is
        # live-for-deny-protection (the b08f40fe amendment kept
        # PAUSED in the unconditional-live set so a stuck-paused
        # subtree still blocks the deny path) but is NOT busy
        # for the LCA trigger-suppression class — a PAUSED child
        # is suspect, not healthy, and the existing marker
        # suppression logic at ``attestation_gate.evaluate`` keeps
        # the marker/length trigger armed on PAUSED so a stuck
        # child is caught.
        busy_statuses = {
            InstanceStatus.RUNNING.value,
            InstanceStatus.WAITING.value,
            InstanceStatus.WAITING_CHILDREN.value,
        }
        unconditional_live_statuses = busy_statuses | {
            InstanceStatus.PAUSED.value,
        }
        conditional_live_statuses = {
            InstanceStatus.IDLE.value,
            InstanceStatus.QUEUED.value,
        }
        busy_count = 0
        live_count = 0
        for iid in scanned:
            row = repo.get(iid)
            if row is None:
                # Row missing (likely purged) — skip; not live.
                continue
            status = row.status
            if status in terminal_statuses:
                continue
            if status in busy_statuses:
                busy_count += 1
                live_count += 1
            elif status in unconditional_live_statuses:
                # PAUSED: live-for-deny but NOT busy-for-suppression.
                live_count += 1
            elif status in conditional_live_statuses:
                # Dormant (IDLE/QUEUED) — NON-TERMINAL, therefore
                # LIVE for the deny-protection count (wi-1fbee2ec
                # leg-extension, leader adjudication 2026-11-01: the
                # dispatch→RUNNING micro-race — child instance row
                # committed while its message/task evidence rows are
                # not yet visible — must NEVER verify-clean on the
                # gate. Live receipt: leader row 7ceb4685 read
                # COMPLETED ~08:25Z 2026-11-01 while child developer
                # fea6f7be was minted-not-yet-RUNNING in the
                # ~08:14-08:19Z dispatch window). This SUPERSEDES the
                # b08f40fe two-set conditional for the LIVE count —
                # an aged never-dispatched IDLE orphan now reads
                # NON-QUIET to the in-turn arm (reaping belongs to
                # the strand healer + the WC-orphan detector lane,
                # not to the gate guessing dormancy). Dormant is
                # still NEVER busy (no execution happening — the LCA
                # trigger-suppression semantics are unchanged).
                live_count += 1
            else:
                # Unknown status — preserve the historical default
                # (not terminal ⇒ live) so a future enum member can
                # never silently read as not-live. Unknown is
                # treated as live (PAUSED-like — suspect) and
                # therefore NOT busy (strict-subset rule).
                live_count += 1
        # wi-1fbee2ec: the dormant work-en-route resolution is RETIRED
        # from the live count (every dormant id is counted live above —
        # unconditional non-terminal liveness).
        # ``_dormant_descendants_with_work_en_route`` remains a
        # module-level utility (pinned by
        # tests/postgres/test_attestation_live_descendants_pg_lca.py)
        # but is no longer consulted by the gate walk.
        return (busy_count, live_count)

    def count_live_descendants(self, instance_id: str) -> int:
        """Count work-bearing descendants of this instance (R2 third input).

        Attestation-gate R2 input (``live_descendants``). Mirrors
        :meth:`count_pending_children` / :meth:`get_queued_or_expected_wakeups`
        as the third pre-attestation allow predicate. BFS over the
        PERMANENT ``instances.parent_id`` lineage (same source as
        :meth:`get_tree_ids_permanent` — ``instance_hierarchy`` rows are
        deleted on churn and would silently miss live descendants
        revived after a terminal event). The root itself is EXCLUDED
        from the count: only true descendants count toward the allow
        signal.

        TWO-SET live definition (terminal set is the complement; incident
        b08f40fe 2026-09-11 — a leader completed via the
        ``allowed_legitimate_pending_wakeup`` branch with
        ``live_descendants=4`` where all four were IDLE-orphan
        grandchildren that had NEVER been dispatched: zero
        ``message_queue`` rows, zero ``message_metadata`` rows, every
        dependency watcher already FIRED. Branch 5's rationale is "a
        child report will revive the leader" — an IDLE orphan never
        reports, so it must never look like delegation-in-flight.
        Counting IDLE unconditionally let dead delegation weight hold
        the gate open and the leader completed prematurely):

        * UNCONDITIONAL-live — ``RUNNING``, ``WAITING``,
          ``WAITING_CHILDREN``, ``PAUSED``: running-ish states where
          execution (or an operator-held pause of it) is real; counted
          with no further checks.
        * CONDITIONAL-live — ``IDLE``, ``QUEUED``: dormant states.
          Counted ONLY when work is en route to that descendant:
          (a) a not-yet-processed ``message_queue`` row targeting it
          (PENDING / READY / PROCESSING / RETRYING — see
          ``MessageQueueRepository.get_unprocessed_for_instances``), OR
          (b) a not-yet-settled ``job_queue_items`` row targeting it
          (``admission_state`` QUEUED or ACTIVE — the
          ``ACTIVE_ADMISSION_STATES`` in-flight set, resolved via
          ``JobRepository.get_active_by_instance``). An IDLE instance
          with only a QUEUED job has no message row yet, so the job
          lane is a MANDATORY second check, not a fallback.
        * ``COMPLETED``, ``TERMINATED``, ``ERROR``, ``FAILED`` are
          terminal (excluded) — an IDLE orphan with no message row and
          no unsettled job is therefore NOT live and the deny/nudge
          ladder sees the TRUE zero. [The two bullets above are the
          HISTORICAL b08f40fe rationale, superseded for THIS count by
          the widening below; the BUSY subset
          (``count_busy_descendants``) still excludes dormant rows.]

        **wi-1fbee2ec WIDENING (leader adjudication 2026-11-01,
        binding):** the CONDITIONAL-live dormancy check is RETIRED
        for this count — ANY NON-TERMINAL descendant (minted IDLE /
        QUEUED / dispatched / PAUSED / RUNNING — anything not in the
        terminal set) now counts as NON-QUIET. Rationale: the
        dispatch→RUNNING micro-race (child instance row committed
        while its message/task evidence rows are not yet visible —
        live receipt: leader 7ceb4685 verified-clean ~08:25Z
        2026-11-01 while child fea6f7be sat minted-not-yet-RUNNING in
        the ~08:14-08:19Z dispatch window) must NEVER verify-clean on
        the gate. The b08f40fe two-set rationale is superseded for
        this arm: an aged never-dispatched IDLE orphan now reads
        NON-QUIET here, and its reaping belongs to the strand healer
        / the WC-orphan detector lane — not to the gate guessing
        dormancy. The BUSY subset (``count_busy_descendants`` — LCA
        trigger suppression) keeps the strict two-set semantics and
        is UNCHANGED.

        Fail-open contract: DB errors do NOT fail toward orphan=not-live.
        A read error inside the conditional work-en-route sub-checks
        propagates out of this facade; the gate's ``except Exception``
        DB seam converts it to fail-open ALLOWED with
        ``live_descendants=-1`` in the log row — the same surface every
        other R2 read gets (deliberate: a flaky DB must not let a
        leader be denied on a possibly-wrong zero, and the -1 row makes
        the degenerate read visible).

        Implementation note (2026-09-12, busy trigger suppression):
        this method now delegates to the shared private helper
        :meth:`_count_descendants_busy_and_live` — ONE BFS pass
        returning both ``(busy_count, live_count)``. The busy subset
        (``RUNNING``/``WAITING``/``WAITING_CHILDREN`` only) is the
        trigger-suppression input at the LCA gate; the live count is
        the existing deny-predicate input. The helper is the single
        source of truth for both — the per-id ``repo.get`` reads and
        the dormant work-en-route batched lookup are shared, never
        duplicated. The 2026-09-06 incident docstring
        (809e2a59 deferral-watcher-fire gap) and the b08f40fe
        two-set amendment are preserved verbatim on the helper —
        the public facade is a thin pass-through for its respective
        count.

        The watcher lifecycle emits PENDING dependency rows for direct
        children but DELIBERATELY fires the watcher on
        ``child_still_running_defer`` so the parent's
        ``pending_children`` drops to 0 while a deeper grandchild still
        runs (incident 809e2a59 — gate saw 0/0 as TRUE facts and
        escalated to ``terminal_after_bound`` while the descendant was
        alive). This facade is the third input that closes the gap:
        even with zero pending watchers / zero held wakeups, a live
        descendant means a real wakeup is en route.

        Performance: bounded BFS at :data:`LIVE_DESCENDANTS_BFS_CAP`
        ids — the gate sits on the routing hot path with a 20ms P95
        budget (current gate P95 ~0.016ms — keep this order of
        magnitude). The cap is well above any realistic leader subtree
        size; if you legitimately exceed it, raise the constant AND
        the unit-test pin. The work-en-route sub-checks run ONLY for
        dormant (conditional-live) descendants — one batched
        message-lane query plus one indexed point query per dormant id
        on the job lane (same per-id query order as the status reads
        this loop already performs). Deferral emits no report/task row,
        so the existing two inputs cannot see this state — only the
        INSTANCE tree can.

        Args:
            instance_id: The leader instance whose subtree to scan
                (root is excluded from the count).

        Returns:
            Non-negative int count of live (work-bearing) descendants.
            0 when the root is not found OR no descendants exist OR
            every descendant is terminal-or-dormant-without-work.
            Bounded by :data:`LIVE_DESCENDANTS_BFS_CAP` (the tree walk
            stops at the cap — admin-tool territory past that).
        """
        _, live_count = self._count_descendants_busy_and_live(instance_id)
        return live_count

    def count_busy_descendants(self, instance_id: str) -> int:
        """Count busy descendants of this instance (LCA trigger suppression).

        Attestation-gate trigger-suppression input (``busy_descendants``,
        2026-09-12 — LCA busy trigger suppression). Counts descendants
        in the UNCONDITIONAL-BUSY subset ONLY: status in
        ``{RUNNING, WAITING, WAITING_CHILDREN}``. PAUSED is excluded
        (suspect, not healthy — the gate keeps the marker/length trigger
        armed on PAUSED so a stuck child is caught). Conditional-live
        dormant ``IDLE``/``QUEUED`` ids are excluded too (no execution
        happening — only work en route). Terminal ``COMPLETED``/
        ``TERMINATED``/``ERROR``/``FAILED`` are excluded.

        Why busy ≠ live:
          * Live = deny-predicate input (existing third R2 input, the
            809e2a59 + b08f40fe two-set). Live blocks the deny path
            because a wakeup is en route.
          * Busy = trigger-suppression input (new). A leader awaiting
            a RUNNING/WAITING/WAITING_CHILDREN child is doing the
            HEALTHY thing — the route-(b) Completion Check hint
            (markers + length trigger firing + judge-no + real pending)
            is NOISE on essentially every awaiting turn-end. When
            ``busy_descendants > 0`` the marker/length trigger is
            suppressed ENTIRELY: NO judge call, NO route-(b) hint,
            plain allow. PAUSED is kept in the trigger-armed set
            because a stuck child is suspect.

        Same BFS as :meth:`count_live_descendants` (shared private
        helper :meth:`_count_descendants_busy_and_live` returns both
        counts in ONE pass). ONE BFS pass per invocation. Gate hot
        path budget: this call + ``count_live_descendants`` together
        stay well under the 20ms P95 (current P95 ~0.016ms per pass
        on the existing single-pass shape).

        Fail-open contract: identical to :meth:`count_live_descendants`
        — DB errors propagate out of the helper; the gate's
        ``except Exception`` DB seam converts them to fail-open
        ALLOWED with ``busy_descendants=-1`` in the log row (the -1
        sentinel is the same surface every other R2 read gets —
        a flaky DB must not let a leader be denied on a
        possibly-wrong zero).

        Args:
            instance_id: The leader instance whose subtree to scan
                (root is excluded from the count).

        Returns:
            Non-negative int count of busy descendants
            (``{RUNNING, WAITING, WAITING_CHILDREN}`` only). 0 when
            the root is not found OR no descendants exist OR every
            descendant is terminal-or-PAUSED-or-dormant. Bounded by
            :data:`LIVE_DESCENDANTS_BFS_CAP` (the tree walk stops at
            the cap — admin-tool territory past that).
        """
        busy_count, _ = self._count_descendants_busy_and_live(instance_id)
        return busy_count

    def count_outstanding_report_obligations(self, instance_id: str) -> int:
        """Count outstanding report-delivery obligations in the subtree.

        wi-1fbee2ec (report-obligation visibility, 2026-11-01) — the
        SIXTH in-turn gate input (``outstanding_report_obligations``)
        and the read behind the emission-time gate's obligation leg
        (``child_reports._root_completion_gate`` leg 6). Counts
        ``report_injections`` rows in a NON-TERMINAL state
        (``PENDING`` / ``DEFERRED``) whose delivery is owed to or
        from a member of this instance's permanent subtree — the
        transactional-outbox signal that a descendant's completed
        work product has NOT yet reached its recipient (the 10:35
        incident class: a terminal child, an undelivered report, and
        every legacy liveness arm reading a REAL zero).

        Subtree source: ``get_tree_ids_permanent`` (the permanent
        ``instances.parent_id`` lineage — survives terminal churn and
        revive), root INCLUDED as a RECIPIENT (the gated instance's
        own children report to it), capped at
        :data:`LIVE_DESCENDANTS_BFS_CAP` (the same hot-path cap the
        sibling R2 walks apply). The gated instance's OWN upward
        obligation is excluded (child == instance_id — that row is
        its parent's gate concern, and counting it would hold the
        very emission that drives its delivery). See
        :meth:`ReportInjectionRepository.count_outstanding_for_subtree`
        for the full keying rationale.

        Error contract: DB errors PROPAGATE (mirrors
        :meth:`count_live_descendants` — the caller owns the posture;
        the attestation read converts to the D1 fail-closed
        error flag INSIDE its own isolated try/except, and the
        emission leg converts to a HOLD verdict inside the leg —
        neither rides a fail-open catch). A missing instance
        repository reads as ``0`` (no tree ⇒ no obligations known —
        the ``count_pending_children`` no-bus precedent).

        Args:
            instance_id: The gated instance whose subtree to scan.

        Returns:
            Non-negative int count of outstanding obligations. 0 when
            no repository is wired, the tree is empty, or every
            obligation row in scope is terminal (delivered /
            dead-lettered).
        """
        repo = getattr(self, "_instance_repository", None)
        if repo is None:
            return 0
        tree_ids = repo.get_tree_ids_permanent(instance_id)
        if not tree_ids:
            return 0
        cap = self.LIVE_DESCENDANTS_BFS_CAP
        subtree_ids = tree_ids[:cap]
        return self._report_injection_repo.count_outstanding_for_subtree(
            subtree_ids, exclude_child_id=instance_id
        )

    def has_open_user_answer(self, instance_id: str) -> bool:
        """Does this instance have an OPEN awaiting-answer suspension
        handle? (LCA answer-gate blindness fix — 2026-09-16, incident
        6a0d60c9, FIX-2.)

        Attestation-gate FIFTH legitimate-pending input
        (``user_answer_pending``). When True the gate plain-allows the
        turn-end BEFORE any trigger/judge work: the pending party is
        the USER and the leader cannot progress alone — the awaiting
        answer is the whole turn's purpose.

        Source of truth: DB-backed, NOT the in-memory question pack
        keying. Reads the ``task`` row via
        :meth:`has_open_answer_handle_for_gate`
        (``daemon/repositories/task/repository.py``) — the SAME
        ``suspension_reason='awaiting_answer'`` handle the answer
        endpoint's resume selector
        (``find_suspended_turn_for_answer`` →
        ``route_outcome=answer_gate_existing_turn``) consumes. The
        handle self-clears when the answer is consumed
        (``ResumeTurn``: ``status='paused' → 'pending'`` with
        ``suspension_reason``/``resume_target_turn_id`` nulled in ONE
        atomic guarded UPDATE), so there is NO stale-allow window; the
        repo's freshness guard (handle must be the instance's NEWEST
        task row) expires any leaked pre-revive handle so the
        plain-allow can never become a permanent bypass.

        Fail-open contract: DB errors PROPAGATE (mirrors
        :meth:`count_busy_descendants`) — the gate's ``except
        Exception`` DB seam converts them to the fail-open allow with
        the -1 sentinels. The ``ValueError`` ambiguity shape (>1
        matching handles — invariant violation) is refused inside the
        repo method (returns False — the deny path stays reachable),
        mirroring how the resume path surfaces the same violation
        without fabricating a handle.

        Args:
            instance_id: The leader instance id (langgraph thread_id).

        Returns:
            True iff exactly one FRESH open awaiting-answer handle
            exists for the instance.
        """
        return self._task_repo.has_open_answer_handle_for_gate(instance_id)

    async def _has_checkpoint(self, instance_id: str) -> bool:
        """Check if a checkpoint exists for this instance.

        Track-1 quick-win (checkpoint read-path plan, item 2): this
        used to run a FULL ``self.checkpointer.raw_saver.aget(config)``
        — deserializing the entire checkpoint (checkpoint + channel
        values + blobs) and taking the saver's single ``asyncio.Lock``
        — just to answer a yes/no question. It now issues an EXISTS
        probe through the checkpoint adapter's direct-SQL surface
        (``has_checkpoint``), which on PostgreSQL runs on the
        adapter's SEPARATE asyncpg pool and therefore never touches
        the saver's lock and never decodes a payload.

        The BOOLEAN SEMANTICS ARE UNCHANGED: a row found in the root
        namespace (``checkpoint_ns = ''`` — LangGraph's default for a
        config carrying only ``thread_id``) means "has checkpoint",
        exactly as the saver lookup did. Fail-soft on error is also
        unchanged: any exception still yields False.

        Args:
            instance_id: The instance ID to check.

        Returns:
            True if checkpoint exists, False otherwise.
        """
        try:
            result = await self.checkpointer.has_checkpoint(instance_id)
            logger.info(f"[RESUME] instance={instance_id[:8]} has_checkpoint={result}")
            return result
        except Exception as e:
            logger.info(f"[RESUME] instance={instance_id[:8]} has_checkpoint=False, exception={type(e).__name__}")
            return False

    def cancel(self, message_id: str, reason: CancellationReason) -> bool:
        """Request cancellation of a specific message.
        
        Args:
            message_id: The message ID to cancel.
            reason: The cancellation reason.
        
        Returns:
            True if cancellation was signalled, False if not found.
        """
        return self._cancellation_service.cancel(message_id, reason)

    def cancel_instance_requests(self, instance_id: str, reason: CancellationReason) -> int:
        """Cancel all active requests for an instance. Returns count of cancelled."""
        return self._cancellation_service.cancel_instance_requests(instance_id, reason)

    def cancel_graph_task(self, instance_id: str) -> bool:
        """Cancel the running graph task for an instance.

        This sends asyncio.CancelledError to interrupt the streaming loop.
        Does NOT remove the instance from memory (unlike terminate).

        Args:
            instance_id: The ID of the instance whose graph task should be cancelled.

        Returns:
            True if a task was found and cancelled, False otherwise.
        """
        # Prefer the Execution Gate's task registry: the gate is the
        # canonical owner of any in-flight ``graph.astream`` call (any
        # path that goes through ``gate.run`` registers there). Fall
        # back to the legacy ``_graph_tasks`` dict for paths that
        # have not yet been migrated (e.g. ``enqueue_message`` →
        # ``MessageProcessingPipeline`` — the surviving enqueue/pipeline
        # path that has not yet been wired through the gate; the
        # pre-m3 reference to ``InstanceMessagingService.send_message``
        # was stale — that entry point no longer exists).
        try:
            gate_cancelled = False
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # Sync caller; schedule the coroutine and check
                    # locally for any tracked task.
                    fut = asyncio.run_coroutine_threadsafe(
                        self._execution_gate.cancel_instance_execution(instance_id),
                        loop,
                    )
                    try:
                        gate_cancelled = fut.result(timeout=0.1)
                    except Exception:
                        gate_cancelled = False
            except RuntimeError:
                pass
        except Exception:
            gate_cancelled = False

        task = self._graph_tasks.get(instance_id)
        if task is None and not gate_cancelled:
            logger.debug(f"No graph task to cancel for instance {instance_id[:8]}...")
            return False

        if task is not None and task.done():
            logger.debug(f"Graph task already done for instance {instance_id[:8]}...")
            del self._graph_tasks[instance_id]
            # Memory-leak fix: drop the per-instance get_instance_info
            # throttle counter alongside the dead-task cleanup. Without
            # this the dict leaks one entry per cancelled instance.
            self._gii_throttle.pop(instance_id, None)
            # Memory-leak fix: drop the per-instance loop-breaker state
            # alongside the dead-task cleanup. Same pattern as
            # ``_gii_throttle`` above (cancel_graph_task done-branch).
            self._loop_breaker_state.pop(instance_id, None)
            # Context Injection Restructure — Phase 3 (B2 fix): drop the
            # cached skill-search result alongside the dead-task cleanup
            # so the dead-task branch mirrors ``_cleanup_instance_state``.
            # ``getattr`` keeps the cleanup defensive against test
            # stubs that skip the full ``__init__``.
            _ctx_skill_results = getattr(
                self, "_context_skill_results", None
            )
            if _ctx_skill_results is not None:
                _ctx_skill_results.pop(instance_id, None)
            # skill_search_interval (Phase 4b): drop the per-instance
            # message counter alongside the cached skill-search result.
            _skill_search_counts = getattr(
                self, "_skill_search_message_counts", None
            )
            if _skill_search_counts is not None:
                _skill_search_counts.pop(instance_id, None)
            # W1 fix: drop the explicit-load marker alongside the
            # counter — same defensive ``getattr`` pattern.
            _explicit_loaded = getattr(
                self, "_explicit_skill_loaded", None
            )
            if _explicit_loaded is not None:
                _explicit_loaded.discard(instance_id)
            # Empty-response-guard Phase 1: drop the empty-response
            # streak telemetry entry alongside the dead-task cleanup —
            # mirrors the other RAM dicts.
            _empty_streaks = getattr(self, "_empty_response_streaks", None)
            if _empty_streaks is not None:
                _empty_streaks.pop(instance_id, None)
            return gate_cancelled

        if task is not None:
            logger.info(f"Cancelling graph task for instance {instance_id[:8]}...")
            task.cancel()
        return True

    async def terminate_instance(
        self,
        instance_id: str,
        terminal_reason: str = "aborted",
        audit_sink=None,
        target_status=None,  # husk-recovery lane (Seam C/C5c)
        expect_status=None,
        verdict_guard=None,
    ) -> bool:
        """Terminate an instance.

        This method performs comprehensive cleanup:
        1. Cancels active requests for the instance
        2. Cascades to children - terminates all child instances first
        3. Releases project lock if this instance holds one (via JobQueueService)
        4. Cleans up instance state and resources

        Args:
            instance_id: The ID of the instance to terminate.
            terminal_reason: Phase 2 (TD-3/TD-4). Discriminator that
                distinguishes a watchover 3-strike termination
                (``"watchover_terminated"``) from a user-initiated delete
                / parent-terminate cascade (``"aborted"``). Persisted on
                the JobItem ``terminal_reason`` column. Defaults to
                ``"aborted"`` for backward compatibility with all
                existing call sites.

        Returns:
            True if termination was successful, False if instance was not found.
        """
        return await self._lifecycle_service.terminate_instance(
            instance_id,
            terminal_reason=terminal_reason,
            audit_sink=audit_sink,
            target_status=target_status,
            expect_status=expect_status,
            verdict_guard=verdict_guard,
            # husk-recovery lane (Seam C/C5c): evidence-preserving mode
        )

    async def hard_delete_instance(self, instance_id: str) -> dict[str, Any]:
        """Hard-delete an instance tree from both DBs.

        Composes :meth:`InstanceLifecycleService.hard_delete_instance`:

        1. Snapshot the tree (root + all descendants).
        2. Run the standard :meth:`terminate_instance` cascade — in-memory
           cleanup, status transition, job-state transitions.
        3. FK-safe DB cascade (``job_locks`` → ``job_queue_items`` →
           ``job_watchers`` → ``tasks`` → ``events`` → ``message_queue``
           → ``instance_hierarchy`` → ``instances``).
        4. Sweep ``checkpoints.db`` threads via the
           ``CheckpointerAdapter``.
        4b. Prune the instances' ``message_metadata`` side-table rows
            for the full tree snapshot — never-raise, own per-tree
            try/except, and runs even when the checkpointer sweep is
            skipped (T5.19).

        This is a destructive operator call. Use it from admin/cleanup
        paths only — the DELETE endpoint exposes it via the
        ``?hard_delete=true`` query parameter.

        Args:
            instance_id: Root of the tree to delete.

        Returns:
            Dict summarising the deletion — see
            :meth:`InstanceLifecycleService.hard_delete_instance` for the
            shape.
        """
        return await self._lifecycle_service.hard_delete_instance(instance_id)

    async def pause_instance_cascade(
        self,
        instance_id: str,
        *,
        suspension_reason: str | None = None,
        cascade_to_root: bool = True,
    ) -> dict:
        """Pause an instance and cascade to all children (soft pause).

        Recursively pauses the target instance and all its descendants.
        Cancels active requests and sets status to paused (resumable).
        Does NOT remove instances from memory or release locks.

        Args:
            instance_id: The ID of the instance to pause.
            suspension_reason: Optional reason persisted on suspended task
                turns. ``None`` preserves the lifecycle service's existing
                ``paused_external`` default.
            cascade_to_root: When ``True`` (default), walk up to the tree
                root so the WHOLE tree pauses — the long-standing behavior
                used by ``/pause`` and the 5 internal callers
                (``instance_messaging.py:1119, :3748``,
                ``watchover_service.py:1004, :1470``, and this manager
                facade). When ``False``, pause only the target subtree
                rooted at ``instance_id`` — used by ``/stop``. Both
                branches flow through the lifecycle service's
                ``get_cascade_tree_ids`` wrapper so P1's
                ``ENSEMBLE_CASCADE_LINEAGE`` kill-switch is honored.

        Returns:
            Dict with:
              - paused_ids: list of all instance IDs that were paused
              - skipped_ids: list of instance IDs that were already paused (skipped)
        """
        return await self._lifecycle_service.pause_instance_cascade(
            instance_id,
            suspension_reason=suspension_reason,
            cascade_to_root=cascade_to_root,
        )

    async def resume_instance_cascade(
        self, instance_id: str, *, exclude_ids: list[str] | None = None
    ) -> dict:
        """Resume an instance and cascade to all children.

        Recursively resumes the target instance and all its descendants.
        Sets status to RUNNING and clears paused_at.
        Does NOT re-spawn or restart instances - just unpauses them.

        Args:
            instance_id: The ID of the instance to resume.
            exclude_ids: Optional instance ids that must NOT be resumed
                (C2 — the deliberate-pause override): an excluded node
                keeps its parked status and its suspended turn.

        Returns:
            Dict with:
              - resumed_ids: list of all instance IDs that were resumed
              - skipped_ids: list of instance IDs that were skipped (not paused)
        """
        return await self._lifecycle_service.resume_instance_cascade(
            instance_id, exclude_ids=exclude_ids
        )

    async def resume_processing_job(
        self,
        instance_id: str,
        message: str = "resume",
        silent: bool = False,
        images: list[str] | None = None,
        *,
        image_refs: list[str] | None = None,
    ) -> dict | None:
        """Resume a paused instance via an explicit suspension handle.

        Phase 4 (Increment 4, 2026-08-01). The previous root-vs-child
        routing was inference-based
        (``find_paused_or_running_by_instance`` plus the Bug-A
        ``find_resume_root_candidate_by_active_job`` fallback); both
        have been removed. The explicit
        ``suspension_reason`` / ``resume_target_turn_id`` handle
        persisted by :class:`SuspendTurn` at SUSPEND_TURN time is now
        the authoritative routing input.

        Four explicit outcomes per §9.3:

          * ``answer_gate_existing_turn`` — an explicit
            ``suspension_reason='awaiting_answer'`` handle was
            resolved; the persisted ``resume_target_turn_id`` is the
            authoritative work_id a later ``ResumeTurn`` reattaches
            to. The answer payload is delivered onto the existing
            turn; no new Task or JobItem is created (§9.1 steps 4-7).
          * ``report_or_external_resume`` — the pause-cascade
            selector (:meth:`TaskRepository.find_paused_or_cancellable_turn`)
            resolved an explicit PAUSED/RUNNING turn. The turn's
            own ``work_id`` is the resume point. Includes the
            pause-during-``process_report`` regression case from
            Bug A.
          * ``internal_child_noop`` — ``silent=True`` with no
            handle. Legitimate silent child cascade where the parent
            owns the actual work and the child does not need a new
            message. Preserved per §9.3.
          * ``invalid_or_missing_handle`` — no answer-gate handle,
            no paused turn, ``silent=False``. Log a warning and
            return ``None``. Do NOT fabricate a Task via
            ``enqueue_message``; the answer-gate
            ``source="cascade_resume"`` fallback has been removed
            per §9.4.

        §9.4 (narrow removal): the previous
        ``enqueue_message(source="cascade_resume")`` answer-gate
        fallback is gone. Legitimate non-answer internal
        orchestration that does not flow through this method is
        unaffected — only the answer-gate path is removed. The
        ``message_source="cascade_resume"`` label inside
        ``_resume_processing_background`` (the graph driver call)
        is the resume flow's own message tag and stays.

        ``old_job_id`` is derived from the explicit handle's
        ``work_id`` (the suspended Task's ``work_id`` for
        ``report_or_external_resume``, the persisted
        ``resume_target_turn_id`` for ``answer_gate_existing_turn``).
        The consumer in ``_resume_processing_background`` resolves
        it back via ``_task_repo.get_by_work_id(old_job_id)``.

        Structured route logging (§9.3) emits
        ``route_outcome``, ``suspension_reason``, ``handle_work_id``,
        and ``target_work_id`` so operators can identify the
        selected turn and outcome without answer payload exposure.

        Args:
            instance_id: The instance ID.
            message: The resume message text (ignored when
                ``silent=True``).
            silent: If True, resume from checkpoint without
                injecting a new message.
            images: Optional list of base64-encoded images for
                multimodal content.

        Returns dict with result info (``instance_id``, ``job_id``,
        ``message_id``, ``status``), or ``None`` for the
        ``invalid_or_missing_handle`` outcome.
        """
        logger.info(
            f"[RESUME] instance={instance_id[:8]} resume_processing_job "
            f"called, message={repr(message)}, silent={silent}"
        )

        # 1. Check for explicit answer-gate suspension (§9.1).
        #    The selector is keyed on the persisted
        #    ``suspension_reason='awaiting_answer'`` handle set by
        #    SuspendTurn at question-pause time. The handle's
        #    ``resume_target_turn_id`` is the authoritative work_id
        #    a later ResumeTurn should reattach to. The instance_id
        #    alone is enough — answers map to instances, then the
        #    handle provides uniqueness (§8.1).
        try:
            suspended_turn = await asyncio.to_thread(
                self._task_repo.find_suspended_turn_for_answer,
                instance_id,
            )
        except ValueError as exc:
            # §8.1 ambiguity: more than one row matched. Surface as
            # a logged invariant violation; route to the invalid
            # handle path so we never silently fabricate a Task.
            logger.error(
                f"[RESUME] instance={instance_id[:8]} "
                f"find_suspended_turn_for_answer invariant "
                f"violation: {exc}"
            )
            suspended_turn = None

        if suspended_turn is not None:
            # answer_gate_existing_turn: explicit awaiting_answer
            # handle resolved. Resume via the target work_id; do NOT
            # create a new Task or JobItem, and do NOT call
            # enqueue_message (§9.1 steps 4-7, §9.4).
            return await self._schedule_explicit_handle_resume(
                instance_id=instance_id,
                message=message,
                silent=silent,
                images=images,
                image_refs=image_refs,
                target_work_id=suspended_turn.resume_target_turn_id,
                selected_suspension_reason=suspended_turn.suspension_reason,
                handle_work_id=suspended_turn.work_id,
                route_outcome="answer_gate_existing_turn",
            )

        # 2. Check for paused/cancellable turn (§9.2). This is the
        #    pause-cascade selector — PAUSED/RUNNING PROCESS_MESSAGE
        #    or PROCESS_REPORT rows that the named transitions may
        #    legally act upon. The pause-during-report-turn
        #    scenario lands here, surfacing the in-flight
        #    PROCESS_REPORT row as a root candidate.
        try:
            paused_turn = await asyncio.to_thread(
                self._task_repo.find_paused_or_cancellable_turn,
                instance_id,
            )
        except ValueError as exc:
            # §8.2: one-running-turn-per-instance invariant
            # violation. Surface the inconsistency in logs; treat
            # as no handle. We do NOT fall through to enqueue
            # (the answer-gate fallback that used to live here has
            # been removed per §9.4).
            logger.error(
                f"[RESUME] instance={instance_id[:8]} "
                f"find_paused_or_cancellable_turn invariant "
                f"violation: {exc}"
            )
            paused_turn = None

        if paused_turn is not None:
            # report_or_external_resume: explicit non-answer
            # suspended turn. Resume the existing turn's work_id
            # (the turn itself is the resume point — no separate
            # target indirection is required here).
            return await self._schedule_explicit_handle_resume(
                instance_id=instance_id,
                message=message,
                silent=silent,
                images=images,
                image_refs=image_refs,
                target_work_id=paused_turn.work_id,
                selected_suspension_reason=paused_turn.suspension_reason,
                handle_work_id=paused_turn.work_id,
                route_outcome="report_or_external_resume",
            )

        # 2.5. Phase 2 (pause-report-recovery) — DEFERRED marker
        #      recovery. New step inserted between the paused-turn
        #      check (step 2) and the ``internal_child_noop`` fall-
        #      through (step 3). Position UNCHANGED per W2: the
        #      answer-gate (step 1) and the paused-turn (step 2)
        #      selectors still win precedence — a live suspension
        #      handle is more authoritative than a DB-persisted
        #      marker.
        #
        # For each DEFERRED marker (oldest first):
        #   1. ``transition_deferred_to_pending`` — guarded UPDATE;
        #      rowcount=0 = another actor recovered → skip row.
        #   2. ``_handle_recover_deferred_report`` (task 2.1+2.2
        #      contract) — partial-artifact reconciliation +
        #      re-entry. Ordering BINDING because the mirror SQL
        #      guards on ``state='PENDING'`` (task/repository.py:951).
        #
        # Terminal parents (COMPLETED / ERROR / TERMINATED / FAILED)
        # revival-first per the
        # ``instance_messaging.py:1486-1510`` precedent — revival
        # failure surfaces as a structured log + ``recovery_count``
        # increment in the return payload (NEVER silent; covered by
        # the ORPHAN-lane test 3.6 sub-case).
        deferred_rows: list = []
        try:
            deferred_rows = await asyncio.to_thread(
                self._report_injection_repo.find_deferred_for_parent,
                instance_id,
            )
        except Exception as exc:
            logger.warning(
                f"[RESUME] instance={instance_id[:8]} "
                f"find_deferred_for_parent failed: "
                f"{type(exc).__name__}: {exc}"
            )
            deferred_rows = []

        if deferred_rows:
            logger.info(
                f"[RESUME] instance={instance_id[:8]} "
                f"route_outcome=deferred_report_recovery "
                f"deferred_count={len(deferred_rows)} "
                f"silent={silent}"
            )
            recovery_count = 0
            for deferred_row in deferred_rows:
                try:
                    # Step 1: terminal-parent revival (W1).
                    # The marker contract requires the parent in
                    # RUNNING state for the natural completion path
                    # to deliver the report. Mirrors the
                    # ``send_message`` revival block at
                    # ``instance_messaging.py:1486-1510``.
                    parent_running = await self._is_parent_terminal(
                        deferred_row.parent_instance_id
                    )
                    if parent_running is None:
                        # Parent row missing (deleted). Skip —
                        # nothing to recover.
                        logger.info(
                            f"[RESUME] deferred row "
                            f"{deferred_row.injection_id[:8]}... "
                            f"parent missing, skipping"
                        )
                        continue
                    if parent_running is False:
                        # Terminal — try revival.
                        revived = await self._revive_terminal_instance(
                            deferred_row.parent_instance_id
                        )
                        if not revived:
                            logger.warning(
                                f"[RESUME] deferred row "
                                f"{deferred_row.injection_id[:8]}... "
                                f"parent {deferred_row.parent_instance_id[:8]}... "
                                f"terminal revival failed; "
                                f"structured log only (NEVER silent)"
                            )
                            continue
                        logger.info(
                            f"[RESUME] deferred row "
                            f"{deferred_row.injection_id[:8]}... "
                            f"parent {deferred_row.parent_instance_id[:8]}... "
                            f"revived terminal→RUNNING"
                        )

                    # Step 2: guarded transition.
                    transitioned = await asyncio.to_thread(
                        self._report_injection_repo.transition_deferred_to_pending,
                        deferred_row.injection_id,
                    )
                    if not transitioned:
                        # rowcount=0 — another actor recovered.
                        logger.debug(
                            f"[RESUME] deferred row "
                            f"{deferred_row.injection_id[:8]}... "
                            f"already recovered (rowcount=0)"
                        )
                        continue

                    # Step 3: reconcile + re-enter (task 2.1+2.2).
                    # Async variant: this router path runs ON the
                    # event loop, so we await directly. Calling the
                    # sync ``_handle_recover_deferred_report`` here
                    # would invoke ``run_coroutine_threadsafe(...).
                    # result(timeout=30)`` on the loop thread,
                    # blocking the loop that must run the
                    # scheduled coroutine → guaranteed 30s timeout.
                    # The sweep path keeps the sync variant + the
                    # cross-thread bridge (it runs on a daemon
                    # thread and cannot await directly).
                    await self._handle_recover_deferred_report_async(
                        child_instance_id=deferred_row.child_instance_id,
                        child_message_id=deferred_row.child_message_id,
                        injection_id=deferred_row.injection_id,
                        source="router",
                    )
                    recovery_count += 1
                except Exception as exc:
                    # Per-row fail-safe: the row is now PENDING (the
                    # transition committed); lane 3/4 will retry.
                    # Never bubble — the router returns success so
                    # the caller can resume normally.
                    logger.warning(
                        f"[RESUME] deferred row "
                        f"{deferred_row.injection_id[:8]}... "
                        f"recovery failed: {type(exc).__name__}: {exc}"
                    )
            return {
                "instance_id": instance_id,
                "job_id": None,
                "message_id": None,
                "status": "deferred_report_recovery",
                "recovery_count": recovery_count,
            }

        # boot-recovery lane — the pending re-drive repair leg
        # 2.6. F2 (fix/post-outage-recovery b2) — PENDING re-drive leg.
        #      The adjudicated 6105e198 shape: a LIVE instance holds a
        #      PENDING task anchored to a non-terminal JobItem and nothing
        #      claims it; the pause/resume repair path used to answer
        #      ``no_active_job`` (find_paused_or_cancellable_turn selects
        #      paused/running only) while the task sat unclaimed for
        #      11m19s. This leg FINDS the shape and re-drives it the F4
        #      way — make-claimable (clear claim-blocking backoff) + wake
        #      the job pipeline and the worker pools — NEVER a direct
        #      claim: the pending→running UPDATE in
        #      ``claim_pending_task`` stays the single consumer CAS.
        #      Applies to silent resumes too: the leg injects NO message,
        #      so the §9.3 internal_child_noop no-new-message contract
        #      holds; it only wakes existing durable work. The verdict for
        #      this shape is a TRUTHFUL re-drive outcome, not
        #      ``no_active_job``.
        #
        #      WC-INTERACTION (R5c, pinned in
        #      test_resume_pending_redrive_pins.py): this leg runs BEFORE
        #      the B2 WAITING_CHILDREN wake (leg 3), so a WC parent that
        #      ALSO holds a PENDING+anchored task returns
        #      ``pending_redrive`` and PRE-EMPTS ``wake_enqueued``. That
        #      is deliberate: re-driving the anchored durable work is the
        #      more precise repair — it never injects a synthetic
        #      "continue" turn that would race the re-driven task for the
        #      same instance's single turn slot. The caller sees the
        #      truthful task_id/claimability, and the claim moves the
        #      parent out of WAITING_CHILDREN.
        try:
            pending_redrive = await asyncio.to_thread(
                self._task_repo.find_pending_redrive_turn,
                instance_id,
            )
        except Exception as redrive_probe_err:
            logger.warning(
                f"[RESUME] instance={instance_id[:8]} "
                f"find_pending_redrive_turn probe failed: "
                f"{type(redrive_probe_err).__name__}: "
                f"{redrive_probe_err}"
            )
            pending_redrive = None

        # Production-honest type guard: a real durable Task row only.
        # Test doubles / MagicMock repos return a truthy mock from an
        # unconfigured selector — without this guard the F2 leg would
        # fabricate a re-drive verdict in those harnesses (12 adjacent
        # resume-test regressions, 2026-11-23). Mirrors the
        # ``manager.__dict__`` probe convention used for pool wakes.
        from daemon.repositories.task.models import Task as _RedriveTask

        if not isinstance(pending_redrive, _RedriveTask):
            pending_redrive = None

        if pending_redrive is not None:
            # Liveness gate: the shape is a LIVE instance (RUNNING, or
            # PAUSED in the pre-cascade window of the operator resume —
            # the cascade is about to flip it RUNNING). A TERMINAL
            # instance's pending rows are reconciler/wipe domain.
            live_status: str | None = None
            try:
                instance_info_f2 = await asyncio.to_thread(
                    self._lifecycle_service.get_instance_info,
                    instance_id,
                )
                if instance_info_f2:
                    live_status = instance_info_f2.get("status")
            except (KeyError, AttributeError, TypeError):
                live_status = None
            if live_status is not None and live_status in (
                InstanceStatus.TERMINATED.value,
                InstanceStatus.COMPLETED.value,
                InstanceStatus.ERROR.value,
                InstanceStatus.FAILED.value,
            ):
                logger.info(
                    f"[RESUME] instance={instance_id[:8]} "
                    f"pending task {pending_redrive.id} skipped — "
                    f"instance is terminal ({live_status}); the "
                    f"boot reconciler / wipe owns that shape"
                )
            else:
                claimable = False
                try:
                    claimable = await asyncio.to_thread(
                        self._task_repo.make_pending_task_claimable,
                        pending_redrive.id,
                    )
                except Exception as claimable_err:
                    logger.warning(
                        f"[RESUME] instance={instance_id[:8]} "
                        f"make_pending_task_claimable failed for task "
                        f"{pending_redrive.id}: "
                        f"{type(claimable_err).__name__}: "
                        f"{claimable_err}"
                    )
                # Nudge the job pipeline when the anchor is still QUEUED
                # (slot-denied): the JobProcessor must re-evaluate the
                # admission before the claim's queue-awareness gate
                # passes. None-guarded — the wake degrades to the pool
                # notify when the bus / service is absent.
                try:
                    _jq_service = getattr(self, "_job_queue_service", None)
                    _bus = getattr(_jq_service, "_dispatch_bus", None)
                    if _bus is not None:
                        _iid_row = None
                        _instance_repo = getattr(
                            self, "_instance_repository", None
                        )
                        if _instance_repo is not None:
                            _iid_row = await asyncio.to_thread(
                                _instance_repo.get, instance_id
                            )
                        _project_id = getattr(_iid_row, "project_id", None)
                        _bus.notify_new_job(_project_id)
                except Exception as nudge_err:
                    logger.debug(
                        f"[RESUME] instance={instance_id[:8]} "
                        f"job-pipeline nudge skipped: "
                        f"{type(nudge_err).__name__}: {nudge_err}"
                    )
                # Wake the worker pools (claimability + notify — the F4
                # shape). Mock-compat probe form per PoolOrchestrator.
                try:
                    from daemon.services.pool_orchestrator import (
                        safe_notify_all_pools,
                    )

                    safe_notify_all_pools(
                        self, site_label="resume_pending_redrive"
                    )
                except Exception as wake_err:
                    logger.debug(
                        f"[RESUME] instance={instance_id[:8]} "
                        f"pool wake skipped: "
                        f"{type(wake_err).__name__}: {wake_err}"
                    )
                logger.info(
                    f"[RESUME] instance={instance_id[:8]} "
                    f"route_outcome=pending_redrive task_id="
                    f"{pending_redrive.id} work_id="
                    f"{str(pending_redrive.work_id)[:8]}... "
                    f"claimable_cas={'ok' if claimable else 'lost'} "
                    f"(make-claimable + wake; NO direct claim — F4)"
                )
                return {
                    "instance_id": instance_id,
                    "job_id": pending_redrive.work_id,
                    "message_id": None,
                    "status": "pending_redrive",
                    "task_id": pending_redrive.id,
                    "claimable": claimable,
                }

        # 3. No suspension handle and no paused turn.
        # B2 RESOLVED 2026-09-11: a silent cascade resume on a parked
        # (WAITING_CHILDREN) parent is NEVER a no-op. The previous
        # ``silent_resume`` return caused the FE to see "success"
        # while the parent stayed parked indefinitely (incident 84563a03).
        # B2 invariants:
        #   * WC parent + silent=True → enqueue a real wake turn
        #     (durable ``enqueue_message``). If the wake fails for any
        #     reason (genuine impossibility — no children, no carrier,
        #     DB error), return a LOUD refusal with structured details
        #     so the FE / caller can reason about the wedge.
        #   * Non-WC parent + silent=True → preserve the
        #     ``internal_child_noop`` contract (§9.3): the parent owns
        #     the actual work and the child does not need a new
        #     message (the legitimate silent cascade case).
        if silent:
            # B2: detect a WAITING_CHILDREN parent and route the
            # silent resume through a real wake. Use the lifecycle
            # service's ``get_instance_info`` (the public facade per
            # D14) so the test fixtures that don't wire the lifecycle
            # service get a clean ``None`` (silent_resume path
            # preserved) and production paths get the WC-aware wake.
            current_status: str | None = None
            try:
                instance_info = await asyncio.to_thread(
                    self._lifecycle_service.get_instance_info,
                    instance_id,
                )
                if instance_info:
                    current_status = instance_info.get("status")
            except (KeyError, AttributeError):
                # Lifecycle service not wired (test fixture) or
                # instance row missing — fall through to the
                # legitimate silent cascade path.
                current_status = None

            if current_status == InstanceStatus.WAITING_CHILDREN.value:
                # WC parent + silent=True → real wake or loud
                # refusal. Try to enqueue a wake; on failure return
                # a structured refusal.
                try:
                    wake_result = await self.enqueue_message(
                        instance_id=instance_id,
                        message=(
                            message
                            if message
                            and message.strip()
                            and message != "resume"
                            else "continue"
                        ),
                        source="system:resume_wake",
                        priority=0,
                    )
                    logger.info(
                        f"[RESUME] instance={instance_id[:8]} "
                        f"route_outcome=b2_wc_wake "
                        f"silent=True — enqueued wake turn "
                        f"(WC→RUNNING flip via enqueue_message)"
                    )
                    return {
                        "instance_id": instance_id,
                        "job_id": getattr(wake_result, "job_id", None),
                        "message_id": getattr(wake_result, "message_id", None),
                        "status": "wake_enqueued",
                    }
                except Exception as wake_exc:
                    # Loud refusal: the parent is parked AND we
                    # could not enqueue a wake. The FE must not see
                    # success — surface the wedge with structured
                    # details so the operator can investigate.
                    logger.warning(
                        f"[RESUME] instance={instance_id[:8]} "
                        f"route_outcome=b2_loud_refusal "
                        f"silent=True WC parent — wake enqueue failed: "
                        f"{type(wake_exc).__name__}: {wake_exc}"
                    )
                    return {
                        "instance_id": instance_id,
                        "job_id": None,
                        "message_id": None,
                        "status": "wake_failed",
                        "error": (
                            f"Parent {instance_id} is parked in "
                            f"WAITING_CHILDREN and a wake turn could "
                            f"not be enqueued: {type(wake_exc).__name__}: "
                            f"{wake_exc}"
                        ),
                        "refusal_kind": "wc_wake_failed",
                    }
            # Non-WC silent resume (the legitimate internal_child_noop
            # case from §9.3): preserve the silent no-op contract.
            logger.info(
                f"[RESUME] instance={instance_id[:8]} "
                f"route_outcome=internal_child_noop "
                f"silent=True — skipping message enqueue"
            )
            return {
                "instance_id": instance_id,
                "job_id": None,
                "message_id": None,
                "status": "silent_resume",
            }

        # invalid_or_missing_handle: no answer-gate handle, no
        # paused turn, silent=False. Log a warning and return
        # None. Do NOT fabricate a Task. Do NOT call
        # enqueue_message(source="cascade_resume") — the
        # answer-gate cascade_resume fallback is removed per §9.4.
        # The previous "child instance path" fall-through that
        # enqueued a fresh message via WorkerPool and returned
        # status="queued" is gone; an absent handle is now a
        # routing error, not a routing default.
        logger.warning(
            f"[RESUME] instance={instance_id[:8]} "
            f"route_outcome=invalid_or_missing_handle — "
            f"no suspended or paused turn found"
        )
        return None

    async def _ensure_promote_hold_release_handlers(self) -> None:
        """Register the A3 seam-2 release handler (idempotent, lazy).

        The handler re-issues the ORIGINAL ``create_task(
        self._resume_processing_background(...))`` — the checkpoint-resume
        path, never a cold re-dispatch.
        """
        if getattr(self, "_promote_hold_handlers_registered", False):
            return
        self._promote_hold_handlers_registered = True
        promote_txn_hold.register_release_handler(
            promote_txn_hold.SEAM_RUNTIME_RESUME,
            self._release_runtime_resume_candidates,
        )

    async def _release_runtime_resume_candidates(
        self, candidates: list[promote_txn_hold.DeferredCandidate],
    ) -> None:
        """Release the deferred runtime resumes through the ORIGINAL seam."""
        for cand in candidates:
            payload = cand.payload
            instance_id = payload.get("instance_id")
            try:
                cancellation_source = self._request_registry.register(
                    message_id=payload.get("message_id"),
                    instance_id=instance_id,
                )
                task = asyncio.create_task(
                    self._resume_processing_background(
                        instance_id=instance_id,
                        message=(
                            payload.get("message")
                            if not payload.get("silent")
                            else ""
                        ),
                        message_id=payload.get("message_id"),
                        old_job_id=payload.get("target_work_id"),
                        silent=payload.get("silent"),
                        images=payload.get("images"),
                        image_refs=payload.get("image_refs"),
                        cancellation_token=cancellation_source.token,
                    )
                )
                self._graph_tasks[instance_id] = task
                logger.info(
                    "[RESUME] instance=%s RELEASED (checkpoint-resume path)",
                    str(instance_id)[:8],
                )
            except Exception as exc:  # noqa: BLE001 — one candidate never blocks the rest
                logger.warning(
                    "[RESUME] instance=%s RELEASED failed: %s: %s",
                    str(instance_id)[:8], type(exc).__name__, exc,
                )

    async def _schedule_explicit_handle_resume(
        self,
        *,
        instance_id: str,
        message: str,
        silent: bool,
        images: list[str] | None,
        target_work_id: str,
        selected_suspension_reason: str | None,
        handle_work_id: str,
        route_outcome: str,
        image_refs: list[str] | None = None,
    ) -> dict:
        """Schedule graph resume against an explicit suspension handle.

        Phase 4 (Increment 4, 2026-08-01). Shared by the
        ``answer_gate_existing_turn`` and ``report_or_external_resume``
        routes — the difference between them is the SELECTOR that
        produced the handle, not the schedule / cleanup logic.

        The flow (matches the previous root-resume path):

          1. Deduplicate against any in-flight resume in
             ``_graph_tasks[instance_id]`` (W4 case 5 invariant).
          2. Clean stale ``MessageQueue`` rows (PENDING /
             PROCESSING / RETRYING) for the instance — the
             antiphantom-race guard prevents a fresh PROCESS_REPORT
             claim from being phantom-completed.
          3. Schedule ``_resume_processing_background`` against
             ``target_work_id`` (the work_id a later ResumeTurn
             reattaches to).

        Args:
            instance_id: The instance being resumed.
            message: The resume message text (ignored when
                ``silent=True``).
            silent: If True, skip message injection during checkpoint
                resume.
            images: Optional list of base64-encoded images for
                multimodal content.
            target_work_id: The work_id a later ``ResumeTurn``
                reattaches to. For ``answer_gate_existing_turn``,
                this is the suspended Task's persisted
                ``resume_target_turn_id`` (the authoritative
                target). For ``report_or_external_resume``, this
                is the suspended Task's own ``work_id`` (it IS
                the resume point).
            selected_suspension_reason: The ``suspension_reason``
                recorded on the selected handle, for structured
                logging. ``None`` when the cascade backfill set
                ``paused_external`` legacy-style without a
                recorded reason (the repo method already returns
                the column value, which may be None for a
                legacy row).
            handle_work_id: The work_id of the selected handle
                row itself (for log correlation).
            route_outcome: The semantically named outcome for
                structured logging
                (``answer_gate_existing_turn`` or
                ``report_or_external_resume``).
        """
        logger.info(
            f"[RESUME] instance={instance_id[:8]} "
            f"route_outcome={route_outcome} "
            f"suspension_reason={selected_suspension_reason} "
            f"handle_work_id={handle_work_id} "
            f"target_work_id={target_work_id}"
        )

        # Deduplication: prevent multiple concurrent resume tasks
        # for the same instance. If a resume is already in flight,
        # return ``already_resuming`` rather than start a second
        # graph turn (W4 case 5 invariant).
        graph_task = self._graph_tasks.get(instance_id)
        if graph_task and not graph_task.done():
            logger.warning(
                f"Resume already in progress for {instance_id[:8]}"
            )
            return {
                "instance_id": instance_id,
                "job_id": target_work_id,
                "message_id": None,
                "status": "already_resuming",
            }

        # 1. Clean stale MessageQueue entries (PENDING, PROCESSING,
        #    RETRYING). These are stale entries from the previous
        #    processing attempt.
        try:
            # Use list() with instance_id filter, then filter by
            # status in Python.
            all_messages = await asyncio.to_thread(
                self._queue_repository.list,
                instance_id=instance_id,
            )
            pending_messages = [
                msg for msg in all_messages
                if msg.status in (
                    MessageStatus.PENDING.value,
                    MessageStatus.PROCESSING.value,
                    MessageStatus.RETRYING.value,
                )
            ]
            completed_count = 0
            skipped_phantom_count = 0
            for msg in pending_messages:
                if msg.status in (
                    MessageStatus.PROCESSING.value,
                    MessageStatus.RETRYING.value,
                ):
                    # ANTIPHANTOM-RACE-FIX (Root Cause B — PRIMARY FIX):
                    # Look up the corresponding task BEFORE marking
                    # this PROCESSING/RETRYING message as COMPLETED.
                    # The race: after ``_resume_cascade_db_sync``
                    # lifted the pause and woke the WorkerPool, a
                    # freshly-claimed PROCESS_REPORT task (status
                    # RUNNING) may have transitioned its message
                    # READY → PROCESSING just before this cleanup
                    # runs. Marking such a message COMPLETED would
                    # "phantom-complete" it and the subsequent
                    # ``cancel_task`` would kill the worker's
                    # in-flight LLM call, stranding the parent (no
                    # lifecycle event emitted).
                    #
                    # Safe to clean up the message ONLY when the
                    # task is in a terminal/stale state — i.e. no
                    # worker will (or can) deliver it. Task
                    # statuses that mean "safe to mark message
                    # COMPLETED + cancel task":
                    #   • PAUSED  — cascade hadn't reached it yet
                    #     (defensive)
                    #   • CANCELLED — cascade already cancelled it
                    #     (PAUSED→CANCELLED)
                    #   • COMPLETED / FAILED — task finished; message
                    #     is orphan
                    # statuses that mean "we CANCEL the task +
                    # complete the message so resume is the sole
                    # driver":
                    #   • PENDING  — Phase 4b/4c: the resume cascade
                    #     transitioned the Task ``PAUSED → PENDING``.
                    #     If we leave it alone the WorkerPool will
                    #     re-claim it and race
                    #     ``_resume_processing_background`` on the
                    #     same checkpoint, corrupting LangGraph
                    #     state via the add_messages reducer's
                    #     project-context-message replacement. Cancel
                    #     the PENDING task AND complete the orphan
                    #     message_queue row so resume is the sole
                    #     driver (matches the pre-migration CANCELLED
                    #     handling below).
                    #   • RUNNING  — worker is actively driving
                    #     ``graph.astream``; skip — completing the
                    #     message here would kill the in-flight LLM
                    #     call or skip natural delivery.
                    # No task row at all → defensive: do NOT touch
                    # orphan messages.
                    try:
                        stale_task = await asyncio.to_thread(
                            self._task_repo.get_by_message, msg.message_id
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to look up task for message "
                            f"{msg.message_id[:8]}...; skipping cleanup "
                            f"(phantom-completion guard): {e}"
                        )
                        continue

                    if stale_task is None:
                        # Defensive: no task row → don't touch
                        # orphan messages.
                        logger.info(
                            f"[RESUME] skipping message "
                            f"{msg.message_id[:8]}... — no task "
                            f"found (phantom-completion guard)"
                        )
                        skipped_phantom_count += 1
                        continue

                    if stale_task.status == TaskStatus.RUNNING.value:
                        # Worker has already claimed and is actively
                        # driving ``graph.astream``. Marking the
                        # message COMPLETED here would kill the
                        # in-flight LLM call or skip natural delivery.
                        logger.info(
                            f"[RESUME] skipping message "
                            f"{msg.message_id[:8]}... — task "
                            f"{stale_task.id} status=RUNNING is "
                            f"worker-driven (phantom-completion guard)"
                        )
                        skipped_phantom_count += 1
                        continue

                    if stale_task.status == TaskStatus.PENDING.value:
                        # Phase 4b/4c (2026-08-12, pause/resume redesign):
                        # the resume cascade transitions the Task
                        # ``PAUSED → PENDING`` (was
                        # ``PAUSED → CANCELLED`` pre-migration). The
                        # Task is therefore LIVE here, and the
                        # WorkerPool would otherwise re-claim it and
                        # race ``_resume_processing_background`` on
                        # the same checkpoint — corrupting the
                        # LangGraph state via the add_messages
                        # reducer's project-context-message
                        # replacement. Cancel the PENDING task AND
                        # complete the orphan message_queue row so
                        # the resume path is the sole driver
                        # (matching the pre-migration behavior for
                        # CANCELLED tasks at line 6320-6363).
                        #
                        # ─── FM-1 guard (Phase 2 task 2.3) ────────────────
                        # EXEMPT the cancel+complete when ALL of:
                        #   (1) ``task.type == PROCESS_REPORT``,
                        #   (2) the linked message is a
                        #       ``COMPLETION_REPORT``-typed row
                        #       (NOT ``msg.status == READY`` — see
                        #       corrected-predicate comment below),
                        #   (3) a non-terminal injection row
                        #       exists for the message
                        #       (DEFERRED or PENDING).
                        #
                        # The enclosing loop
                        # (manager.py:~7737-7744) already filters
                        # messages to ``PENDING|PROCESSING|RETRYING``
                        # — so the ORIGINAL predicate's
                        # ``msg.status == READY`` term was DEAD
                        # CODE (READY messages never reach the
                        # inner branch) and is dropped from the
                        # corrected predicate below. The deep-
                        # review REJECT verdict confirmed it.
                        #
                        # Without this guard the unmodified FM-1
                        # loop would kill the PROCESS_REPORT task
                        # that the Phase 2 recovery sweep just
                        # created — the report obligation would
                        # land on a fresh PENDING PROCESS_REPORT
                        # task that the loop then cancels,
                        # stranding the report.
                        #
                        # The exemption predicate covers BOTH the
                        # PENDING shape (task row PENDING) and the
                        # DEFERRED shape (recovery just transitioned
                        # the marker → the row is now PENDING with
                        # ``recovery_attempted_at`` stamped) — the
                        # non-terminal check naturally covers both.
                        # PROCESS_MESSAGE tasks keep the existing
                        # cancel+complete (they cannot be a
                        # completion_report delivery).
                        #
                        # **PREDICATE — corrected post deep-review**:
                        # exempt the cancel+complete when the task is
                        # a PROCESS_REPORT whose message is a
                        # COMPLETION_REPORT row AND a non-terminal
                        # injection row exists (PENDING or DEFERRED).
                        #
                        # The original predicate also required
                        # ``msg.status == MessageStatus.READY.value``,
                        # but the enclosing loop (manager.py:7737-7744)
                        # already filters messages to
                        # ``PENDING|PROCESSING|RETRYING`` — so the
                        # READY term was DEAD CODE (READY messages
                        # never enter the inner branch). The deep
                        # review REJECT verdict confirmed it. The
                        # corrected predicate drops the READY term
                        # and matches the plan INTENT
                        # (task-2.3: "exempt rows tied to DEFERRED∪
                        # PENDING injections from the type-blind
                        # kill").
                        #
                        # The natural lifecycle keeps a freshly-swept
                        # PROCESS_REPORT task tied to a message that
                        # is PROCESSING (worker claimed the message
                        # mid-flight when pause fired; the cascade
                        # later transitioned the Task PAUSED→PENDING
                        # per Phase 4b/4c). FM-1 sees
                        # ``msg.status=PROCESSING`` + ``task.status=
                        # PENDING`` — the corrected predicate fires
                        # exactly there. PROCESS_MESSAGE tasks keep
                        # the existing cancel+complete (they cannot
                        # be a completion_report delivery).
                        #
                        # **Co-dependency with task 2.4 (lands in the
                        # same commit series)**: the recovery sweep
                        # creates the fresh PROCESS_REPORT task; if
                        # the FM-1 guard is missing, that task is
                        # cancelled before the WorkerPool claims it.
                        #
                        # **ANTIPHANTOM-RACE-FIX regression intact**:
                        # the RUNNING-task skip (~6560-6572) and the
                        # no-task skip (~6536-6545) above are
                        # untouched. This guard ONLY EXEMPTS — it
                        # does NOT re-open the cancel path.
                        is_deliverable_process_report = (
                            stale_task.task_type
                            == TaskType.PROCESS_REPORT.value
                            and msg.type
                            == MessageType.COMPLETION_REPORT.value
                            and self._has_non_terminal_injection_for(
                                stale_task.message_id
                            )
                        )
                        if is_deliverable_process_report:
                            # The WorkerPool / claim_for_task_delivery
                            # lane owns this delivery. The FM-1 loop
                            # MUST NOT cancel this task. Leave it
                            # PENDING; the natural drain
                            # (``claim_for_task_delivery`` or the
                            # live agent-node drain) handles it.
                            logger.info(
                                f"[RESUME] FM-1 guard: skipping "
                                f"cancel+complete for PROCESS_REPORT "
                                f"task {stale_task.id} (message "
                                f"{msg.message_id[:8]}...) — "
                                f"non-terminal injection row exists; "
                                f"delivery owns by WorkerPool / "
                                f"claim_for_task_delivery"
                            )
                            skipped_phantom_count += 1
                            continue

                        try:
                            await asyncio.to_thread(
                                self._queue_repository.complete,
                                msg.message_id,
                            )
                            completed_count += 1
                            logger.info(
                                f"Completed orphan message entry "
                                f"{msg.message_id[:8]}... for resume "
                                f"(paired PENDING task {stale_task.id})"
                            )
                        except Exception as complete_err:
                            logger.warning(
                                f"Failed to complete orphan message "
                                f"{msg.message_id[:8]}...: "
                                f"{complete_err}"
                            )
                        try:
                            await asyncio.to_thread(
                                self._task_repo.cancel_task,
                                stale_task.id,
                                "Superseded by resume_processing_job graph driver",
                            )
                            logger.info(
                                f"[RESUME] cancelled stale PENDING "
                                f"task {stale_task.id} (message "
                                f"{msg.message_id[:8]}...) — graph "
                                f"driving owned by "
                                f"resume_processing_job"
                            )
                        except Exception as cancel_err:
                            logger.warning(
                                f"Failed to cancel PENDING task "
                                f"{stale_task.id} for message "
                                f"{msg.message_id[:8]}...: "
                                f"{cancel_err}"
                            )
                        continue

                    # stale_task.status is PAUSED / CANCELLED /
                    # COMPLETED / FAILED — the task will not deliver
                    # this message, so it is safe to mark
                    # COMPLETED and cancel the task.
                    #
                    # Defect-2 carve-out (answer-gate resume chain,
                    # 2026-09-10): tasks with ``suspension_reason=
                    # 'awaiting_answer'`` are RESUME HANDLES — they
                    # carry the explicit handle the answer endpoint
                    # resolves via ``find_suspended_turn_for_answer``.
                    # Cancelling the task here would orphan the handle
                    # because the answer-endpoint lookup
                    # (``daemon/repositories/task/repository.py:295-302``)
                    # filters on ``status='paused'`` — a CANCELLED
                    # resume handle is INVISIBLE to the lookup, and
                    # ``ResumeTurn``
                    # (``daemon/services/turn_transitions.py:326-338``)
                    # only operates on ``status='paused'`` rows, so a
                    # CANCELLED handle can never be consumed. (The
                    # cold-path UPDATE in
                    # ``daemon/repositories/task/repository.py:3651-3670``
                    # leaves ``suspension_reason`` set on the row, but
                    # that is incidental — the orphaning mechanism is
                    # the ``status='paused'`` filter mismatch on the
                    # answer-endpoint lookup and on ``ResumeTurn``'s
                    # gate, not the preservation of the column.) The
                    # downstream effect is the second pause cascade
                    # has no RUNNING task to suspend → the next user
                    # answer lands on a stale instance with no
                    # resolvable handle. Skip the cancel+complete for
                    # resume handles; the cascade-resume consumes the
                    # handle naturally via ``ResumeTurn`` and the
                    # message re-runs through the resumed turn.
                    if (
                        stale_task.status == TaskStatus.PAUSED.value
                        and stale_task.suspension_reason
                        == SuspensionReason.AWAITING_ANSWER.value
                        and stale_task.resume_target_turn_id is not None
                    ):
                        logger.info(
                            f"[RESUME] preserving awaiting_answer "
                            f"handle task {stale_task.id} (message "
                            f"{msg.message_id[:8]}...) — cascade-resume "
                            f"will consume the handle via ResumeTurn; "
                            f"skipping cancel+complete to avoid "
                            f"orphaning the gate"
                        )
                        skipped_phantom_count += 1
                        continue
                    try:
                        await asyncio.to_thread(
                            self._queue_repository.complete, msg.message_id
                        )
                        completed_count += 1
                        logger.info(
                            f"Completed stale message entry "
                            f"{msg.message_id[:8]}... for resume"
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to complete stale message "
                            f"{msg.message_id[:8]}...: {e}"
                        )
                    # Cancel the WorkerPool task that drives this
                    # message so it is NOT re-armed/re-claimed on
                    # resume. Phase 4b/4c: ``_resume_cascade_db_sync``
                    # transitions PAUSED tasks ``PAUSED → PENDING``
                    # (was ``PAUSED → CANCELLED`` pre-migration);
                    # the PENDING-task branch above is the new
                    # entry into this cancel path. Without
                    # cancelling here, the re-claimed
                    # ``process_message`` task would re-drive the
                    # graph a SECOND time (a duplicate turn that
                    # races with ``_resume_processing_background``
                    # and corrupts the checkpoint — the
                    # add_messages reducer replaces the
                    # project-context message with a bare
                    # re-injection of the same ID).
                    try:
                        await asyncio.to_thread(
                            self._task_repo.cancel_task,
                            stale_task.id,
                            "Superseded by resume_processing_job graph driver",
                        )
                        logger.info(
                            f"[RESUME] cancelled stale task "
                            f"{stale_task.id} (message "
                            f"{msg.message_id[:8]}..., prior status="
                            f"{stale_task.status}) — graph driving "
                            f"owned by resume_processing_job"
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to cancel stale task for "
                            f"message {msg.message_id[:8]}...: {e}"
                        )
                elif msg.status == MessageStatus.PENDING.value:
                    logger.info(
                        f"Preserving PENDING message "
                        f"{msg.message_id[:8]}... for post-resume "
                        f"delivery"
                    )
            pending_count = sum(
                1 for msg in pending_messages
                if msg.status == MessageStatus.PENDING.value
            )
            if (
                completed_count > 0
                or pending_count > 0
                or skipped_phantom_count > 0
            ):
                logger.info(
                    f"[RESUME] instance={instance_id[:8]} cleaned "
                    f"{completed_count} stale PROCESSING/RETRYING "
                    f"messages, preserved {pending_count} PENDING "
                    f"messages, skipped {skipped_phantom_count} "
                    f"phantom-completion guards (active worker)"
                )
        except Exception as e:
            logger.warning(
                f"Failed to find/complete stale messages for "
                f"{instance_id[:8]}...: {e}"
            )

        # 2. Create a fresh message_id for tracking (not enqueued,
        #    just for internal tracking).
        message_id = str(uuid.uuid4())

        # 3. Return immediately — processing happens in the
        #    background task. This allows the HTTP response to
        #    return fast while the LLM processes asynchronously.
        logger.info(
            f"[RESUME] instance={instance_id[:8]} scheduling "
            f"background processing against target_work_id="
            f"{target_work_id}"
        )

        # ── A3 SEAM 2 (soak-gate-mcp-warmup) ─────────────────────────
        # A promote transaction is live ⇒ DEFER the resume. The task is
        # NOT created; the resume is parked in the hold module's seam-2
        # list and released through THIS seam (the original
        # ``create_task(self._resume_processing_background(...))`` — the
        # checkpoint-resume path, never a cold dispatch) when the
        # promote transaction closes.
        #
        # The check sits BEFORE the request-registry registration so a
        # deferred resume never leaves an orphaned CancellationToken
        # source in the registry.
        if promote_txn_hold.promote_txn_live():
            await self._ensure_promote_hold_release_handlers()
            promote_txn_hold.defer_resume(
                promote_txn_hold.SEAM_RUNTIME_RESUME,
                {
                    "instance_id": instance_id,
                    "message": message,
                    "message_id": message_id,
                    "target_work_id": target_work_id,
                    "silent": silent,
                    "images": images,
                    "image_refs": image_refs,
                    "route_outcome": route_outcome,
                },
            )
            logger.info(
                "[RESUME] instance=%s DEFERRED: reason=%s (promote txn "
                "live — the hold releases it through the "
                "checkpoint-resume path)",
                instance_id[:8], promote_txn_hold.HOLD_REASON,
            )
            return {
                "instance_id": instance_id,
                "job_id": target_work_id,
                "message_id": message_id,
                "status": "deferred",
                "reason": promote_txn_hold.HOLD_REASON,
            }

        # W4: Register with the request registry BEFORE creating
        # the task so ``pause_instance_cascade`` (which calls
        # ``_request_registry.cancel_by_instance`` cooperatively)
        # can interrupt the in-flight LLM streaming via the
        # CancellationToken rather than killing the asyncio task
        # abruptly. The registry returns a
        # CancellationTokenSource; we thread ``.token`` into the
        # background task and unregister in the outermost finally
        # block.
        cancellation_source = self._request_registry.register(
            message_id=message_id,
            instance_id=instance_id,
        )
        task = asyncio.create_task(
            self._resume_processing_background(
                instance_id=instance_id,
                message=message if not silent else "",
                message_id=message_id,
                old_job_id=target_work_id,
                silent=silent,
                images=images,
                image_refs=image_refs,
                cancellation_token=cancellation_source.token,
            )
        )
        self._graph_tasks[instance_id] = task

        return {
            "instance_id": instance_id,
            "job_id": target_work_id,
            "message_id": message_id,
            "status": "resuming",
        }

    async def _resume_processing_background(
        self,
        instance_id: str,
        message: str,
        message_id: str,
        old_job_id: str,
        silent: bool,
        images: list[str] | None,
        cancellation_token: CancellationToken | None = None,
        *,
        image_refs: list[str] | None = None,
    ) -> None:
        """Background task for resumed processing.

        Runs _process_message_with_tracking, handles completion/child notification,
        and completes the job. This runs asynchronously after the HTTP response
        has already been sent.

        The ``_process_message_with_tracking`` call is wrapped in the
        ``ExecutionGate`` so the resume path cannot race with a sibling
        dispatcher (WorkerPool task or MESSAGE job) on the same
        checkpoint. Under the asyncio.Lock gate the second caller blocks
        on the same event loop until the holder releases; there is no
        contention return path.

        Phase 4b/4c (2026-08-12, pause/resume redesign): the resume
        cascade now transitions the Task ``PAUSED → PENDING`` (was
        ``PAUSED → CANCELLED`` pre-migration). The Task stays live
        throughout the pause/resume cycle, so this background task
        drives the graph turn via ``_process_message_with_tracking``
        with ``is_retry=True`` (reload the LangGraph checkpoint under
        the same ``work_id``). The WorkerPool may ALSO claim the
        PENDING task — the per-instance guard (``status='running'``)
        ensures only ONE driver runs at a time per instance, but the
        cleanup logic in ``_schedule_explicit_handle_resume`` may
        cancel PENDING tasks to prevent duplicate-turn races. The
        Task's terminal transition is owned by the natural
        ``complete_task`` / ``fail_task`` flow.

        Phase 1 (2026-06-27, Virtual Job Management Surface): ``old_job_id``
        is now the Task's stable ``work_id`` (UUID4 string) — the same
        identifier ``AsyncMessageResult.job_id`` carries. It is passed
        through to ``_process_resume_finalize`` and ultimately
        ``_finalize_job_db_sync`` as the logical ``job_id`` — when there
        is no ``JobItem`` for the message (the post-D13 norm),
        ``_finalize_job_db_sync`` accepts ``job_id=None`` and skips Step
        1 (JobItem UPDATE) while still running Steps 2+3 (instance
        status + lock release).

        Args:
            instance_id: The instance ID.
            message: The resume message text.
            message_id: The internal tracking message ID.
            old_job_id: The Task's stable ``work_id`` (UUID4 string);
                Phase 1 (Virtual Job Management Surface); pre-D13 this
                was a ``JobItem.job_id``, Phase 2.5 it was the int Task
                ``id``.
            silent: If True, resume from checkpoint without injecting a new message.
            images: Optional list of base64-encoded images for multimodal content.
            cancellation_token: Optional token for cooperative cancellation.
                Passed through to ``_process_message_with_tracking`` so
                ``pause_instance_cascade`` (via ``_request_registry``)
                can interrupt LLM streaming cooperatively rather than
                abruptly via ``task.cancel()``. See W4.
        """
        from .services.job_queue_service import DemandState

        # W3: Wrap the entire body in try/finally so the per-instance
        # cleanup (``_graph_tasks`` + ``_request_registry.unregister``)
        # runs on EVERY exit path: clean completion or unhandled exception.
        try:
            # 1. Acquire ExecutionGate lock before driving graph.astream.
            #    Race #5 fix: without this, a concurrent /resume call (or a
            #    WorkerPool / JobQueue dispatch) would race on the langgraph
            #    checkpoint and corrupt it.
            async def _do_process():
                # ── Proposal B PR1 — cascade_resume epoch boundary
                # (lane 10, direct sub-lane) ── NO mint unless the
                # instance is stranded (no OPEN epoch): an in-mission
                # resume continues its open epoch (resume is delivery,
                # not founding); a stranded root gets an honest
                # ``founding_source='revive'`` boundary row.
                # RECORD-SIDE ONLY, FAIL-OPEN (the resume must never
                # wedge on a record failure).
                try:
                    await asyncio.to_thread(
                        mint_cascade_resume_epoch_if_stranded_fail_open,
                        self._mission_record_service,
                        instance_id,
                    )
                except Exception as _mint_exc:  # noqa: BLE001 — never wedge
                    logger.warning(
                        "cascade_resume: mission-record mint failed for "
                        "instance=%s…: %s: %s (resume proceeds)",
                        instance_id[:8],
                        type(_mint_exc).__name__,
                        _mint_exc,
                    )

                # P0 hotfix (review-2): cascade_resume bypasses enqueue
                # (this call goes directly to
                # ``_process_message_with_tracking``, not through
                # ``enqueue_message`` → ``task_processor`` →
                # ``ProcessingContext``), so the ledger's fresh-episode
                # flag is NOT threaded via ProcessingContext here. A
                # PAUSED→RUNNING cascade resume is NOT a terminal
                # revival — the prior checkpoint's attestation deny
                # channels MUST persist (the sentinel would otherwise
                # wrongly clear ``attestation_any_substantive_deny`` /
                # ``attestation_deny_progress`` on a mid-mission
                # resume).
                return await self._process_message_with_tracking(
                    instance_id=instance_id,
                    message=message,
                    message_id=message_id,
                    cancellation_token=cancellation_token,  # W4: enables cooperative pause
                    is_retry=True,  # Triggers checkpoint resume
                    retry_count=0,
                    message_source="cascade_resume",
                    silent=silent,  # Pass through silent flag
                    images=images,
                    # Phase 2 / clipboard-image-chat (C1 facade-forwarding
                    # fix, 2026-09-19): resume_processing_job accepts
                    # ``image_refs`` as keyword-only kwarg and threads it
                    # through to ``_process_message_with_tracking``. Without
                    # this thread the refs dropped one layer deeper and the
                    # row+kwargs stamp silently lost refs on PAUSED
                    # auto-resume — the failure mode the green suite masked.
                    image_refs=image_refs,
                    is_fresh_episode_user_message=False,
                )

            gate_outcome: Any = None
            gate_raised: BaseException | None = None
            try:
                gate_outcome = await self._execution_gate.run(
                    instance_id=instance_id,
                    holder_id=f"resume:{message_id}",
                    # Same kind label as the other message-driven
                    # dispatcher paths; the asyncio.Lock gate ignores
                    # ``holder_kind`` so any stable string works.
                    holder_kind="message_job",
                    work_fn=_do_process,
                )
            except BaseException as e:  # noqa: BLE001 - surfaced via gate_raised below
                gate_raised = e

            # 2. The gate either returned a clean result or raised an
            #    exception. Re-raise inside the existing try/except
            #    block below so the unified error handler (job FAILED,
            #    instance ERROR) runs.
            result = gate_outcome

            try:
                if gate_raised is not None:
                    raise gate_raised

                logger.info(f"[RESUME] instance={instance_id[:8]} background processing completed successfully")

                # 2. Process child completion and notify parent
                try:
                    await self._process_child_completion_and_notify_parent(instance_id, message_id)
                except Exception as e:
                    logger.warning(f"Failed to process child completion for {instance_id[:8]}...: {e}")

                # 3. Phase 3 (pause/resume redesign, 2026-06-25) — C1 fix:
                # the deterministic finalize trigger replaces the old
                # direct ``complete_job()`` call.
                #
                # The pre-Phase 3 code had TWO bugs:
                #   1. TOCTOU: ``bus.count_pending_for_target()`` was
                #      called OUTSIDE any transaction, then a direct
                #      ``complete_job(COMPLETED)`` was issued. A child
                #      report landing between the check and the write
                #      caused a premature completion.
                #   2. No-op gap (C1): if the graph turn was a no-op
                #      (no lifecycle event fired), the
                #      ``complete_job`` branch was never reached, and
                #      ``_process_event``'s lifecycle-event filter
                #      (``status IN (COMPLETED, ERROR)``) short-circuited
                #      — the job stayed PROCESSING forever.
                #
                # The new ``_process_resume_finalize`` method:
                #   * validates the bus is initialized (A9 hard-error
                #     carries forward — raises RuntimeError if bus is None)
                #   * looks up the active PROCESSING job
                #     (no-op if already finalized by a racing event)
                #   * pre-checks bus pending (NON-AUTHORITATIVE
                #     optimization — emits in_progress and defers)
                #   * reuses ``_finalize_job`` for the actual
                #     transition (same path as ``_process_event``)
                #
                # This fires on EVERY graph turn (including no-ops) so
                # the no-op-gap bug is closed: even a no-op resume
                # produces a terminal transition.

                # A9: the bus lookup is inside _process_resume_finalize
                # and raises hard if None. We do NOT pre-check the bus
                # here so the A9 invariant is enforced in exactly one
                # place (the observer method).
                try:
                    instance = await asyncio.to_thread(
                        self._instance_repository.get, instance_id
                    )
                except Exception as e:
                    logger.warning(
                        f"Failed to look up instance for resume finalize "
                        f"{instance_id[:8]}...: {e}"
                    )
                    instance = None

                if instance is None:
                    # Defensive: instance vanished mid-resume (e.g. a
                    # concurrent terminate). Skip finalize — the
                    # terminate path owns the terminal transition.
                    logger.warning(
                        f"[RESUME] instance={instance_id[:8]} not found "
                        f"in DB, skipping finalize"
                    )
                    return

                if self._job_feedback_observer is not None:
                    await self._job_feedback_observer._process_resume_finalize(
                        instance_id=instance_id,
                        job_id=old_job_id,
                        result_summary=(
                            result.content if result else None
                        ),
                    )
                    # Δ1 / D18 (feature/auto-continue-running-after-restart):
                    # call-site-gated success-path terminalizer. The
                    # boot pass CAS-stamps ``task.auto_continued_at``
                    # AFTER a successful ``_schedule_explicit_handle_resume``
                    # so a row with a non-NULL stamp is, by
                    # construction, a direct-resume orphan. Flipping
                    # the orphan to ``status='completed'`` here
                    # opens the claim-guard (``repository.py:2230-2294``)
                    # so any pending wake lands FIFO-behind this
                    # turn (arm-notify UX: outcome report AFTER the
                    # turn finishes) WITHOUT waiting for the
                    # ~10-min STR reap.
                    #
                    # The gate is AT THE CALL SITE (Option (b) per
                    # the r3 approver — D18 r3 / D29) — the shared
                    # ``complete_task`` SQL stays byte-identical to
                    # pre-feature. The r2 fold's "AND auto_continued_at
                    # IS NOT NULL" conjunct inside the shared SQL was
                    # REJECTED in D29 because it would silently make
                    # every worker-pool / task-processor completion a
                    # no-op (NONE of those callers set
                    # ``auto_continued_at``; the call-site gate
                    # scopes the terminalizer to CAS-stamped rows
                    # only).
                    #
                    # Cascade/worker-shape rows are naturally
                    # declined:
                    #   * Cascade rows are PENDING (not RUNNING)
                    #     by the time a resume finishes → the
                    #     ``WHERE status='running'`` guard inside
                    #     ``complete_task`` (repository.py:2859-2869)
                    #     refuses them.
                    #   * Worker-claimed RUNNING rows have
                    #     ``auto_continued_at IS NULL`` (the boot
                    #     pass never CAS-stamps them) → the call-
                    #     site gate refuses them.
                    try:
                        boot_task = await asyncio.to_thread(
                            self._task_repo.get_by_work_id, old_job_id
                        )
                        if (
                            boot_task is not None
                            and boot_task.auto_continued_at is not None
                        ):
                            completed = await asyncio.to_thread(
                                self._task_repo.complete_task,
                                boot_task.id,
                                {"resume_outcome": "boot_continue_succeeded"},
                            )
                            # F-1 (durability-f1-f2 / phase1, plan
                            # §13b) — marker-clearing at the
                            # terminalizer. After successful
                            # ``complete_task`` (i.e., the row IS
                            # terminal now), clear the
                            # ``auto_continued_at`` marker so the
                            # arm-3 ``EXISTS instances`` co-condition
                            # is the LIFETIME bound, not a re-arm.
                            # The clear is unconditional post-commit
                            # (the kill-switch governs ONLY the
                            # wipe-side preserve; clearing is
                            # lifecycle hygiene, not an opt-out).
                            if completed is not None:
                                await asyncio.to_thread(
                                    self._task_repo.clear_task_auto_continued,
                                    boot_task.id,
                                )
                    except Exception as terminalizer_exc:
                        # Terminalizer failure is logged but does
                        # NOT escape the success branch — STR's
                        # backstop still owns the orphan at
                        # boot+10 min.
                        logger.warning(
                            "[BOOT_CONTINUE] terminalizer failed "
                            "instance=%s work_id=%s: %s: %s (STR "
                            "backstop continues to own the orphan)",
                            instance_id[:8], old_job_id[:8],
                            type(terminalizer_exc).__name__,
                            terminalizer_exc,
                        )
                else:
                    # Hard-error fallback (Phase 3 review, W3 fix): the
                    # observer must be wired before resume processing.
                    # The legacy direct ``complete_job`` path was the
                    # exact TOCTOU bug Phase 3 eliminates — silently
                    # regressing to it on a misconfigured fixture would
                    # re-open the premature-finalization window. Fail
                    # loudly so the wiring is fixed rather than
                    # masked.
                    raise RuntimeError(
                        "JobFeedbackObserver required for resume finalize — "
                        "observer must be wired before resume processing"
                    )

                # 5. Task lifecycle is now owned by the WorkerPool re-claim path.
                #
                # Phase 4b/4c (2026-08-12, pause/resume redesign) — the
                # resume path no longer calls ``complete_task()`` on the
                # original paused task. The Task stays live throughout the
                # pause/resume cycle and the resume cascade transitions
                # it ``PAUSED → PENDING`` (was ``PAUSED → CANCELLED``
                # pre-migration). The lifecycle is:
                #
                #   1. Pause: ``task`` RUNNING → PAUSED (Phase 2, in
                #      ``_pause_cascade_db_sync``).
                #   2. Resume: ``task`` PAUSED → PENDING (Phase 4b/4c,
                #      in ``_resume_cascade_db_sync``).
                #   3. WorkerPool: ``task`` PENDING → RUNNING via
                #      ``claim_pending_task`` (per-instance guard now
                #      passes because the instance is RUNNING).
                #   4. Worker: ``task`` RUNNING → COMPLETED/FAILED via
                #      ``complete_task`` / ``fail_task`` (after the
                #      graph turn finishes).
                #
                # The pre-Phase 4b/4c code completed the task here so the
                # per-instance guard released for the bus-fired child
                # completion report. With the new state machine, the
                # WorkerPool re-claim is the canonical release path —
                # completing the task here would race with the re-claim
                # and potentially flip a PENDING task to COMPLETED
                # before a worker can pick it up.
                #
                # The follow-up Tasks (e.g. the bus-fired child
                # completion report) are now claimable as soon as the
                # ``task`` row leaves PAUSED, which the new
                # ``_resume_cascade_db_sync`` does atomically with the
                # instance + job transitions.

            except Exception as e:
                logger.error(f"[RESUME] instance={instance_id[:8]} background processing failed: {type(e).__name__}: {e}")
                # Mark the Task as FAILED on failure. Phase 1 (Virtual
                # Job Management Surface): ``old_job_id`` is now the
                # Task's stable ``work_id`` (UUID4 string), not the int
                # primary key — the int() parse was always ValueError so
                # this safety net was dead code. Look the Task up by
                # ``work_id`` and fail it by ``id`` so the per-instance
                # guard releases — otherwise the next ``job_continue``
                # call is blocked by ``has_instance_busy`` (which counts
                # PENDING + RUNNING + PAUSED tasks for the instance).
                #
                # Phase 4b/4c (2026-08-12, pause/resume redesign):
                # post-resume the Task is ``pending`` (was
                # ``cancelled`` pre-migration). The ``fail_task``
                # ``WHERE status = 'running'`` guard means the call
                # is a no-op if the WorkerPool has already claimed
                # and completed the Task (the typical race outcome);
                # if the WorkerPool claimed but the graph turn has
                # not yet finished, ``fail_task`` will also no-op
                # and the WorkerPool will complete naturally — in
                # both cases the next ``job_continue`` is unblocked
                # once the WorkerPool marks the Task terminal.
                #
                # W1 (2026-08-12, concurrency-gate review): the
                # ``fail_task`` ``status='running'`` guard does NOT
                # match a PENDING Task (post-resume). When the
                # resume background task fails before the WorkerPool
                # claims, ``fail_task`` returns ``None`` and the
                # Task stays PENDING — ``has_instance_busy`` keeps
                # returning ``True`` forever, permanently blocking
                # the instance and ``job_continue``. The fallback
                # below calls ``cancel_task`` (whose broader
                # ``WHERE status IN (running, pending, paused)``
                # guard at ``repository.py:3158-3187`` matches
                # PENDING) to force the Task terminal so the
                # instance unblocks. The WorkerPool's natural
                # completion path remains the preferred outcome —
                # this fallback only fires when resume failed
                # before any worker picked the Task up.
                failed_task = None
                try:
                    task = await asyncio.to_thread(
                        self._task_repo.get_by_work_id, old_job_id
                    )
                    if task is not None:
                        failed_task = await asyncio.to_thread(
                            self._task_repo.fail_task,
                            task.id,
                            f"Resume failed: {e}",
                        )
                    else:
                        logger.debug(
                            f"[RESUME] no task found for work_id "
                            f"{old_job_id!r}, skipping fail_task"
                        )
                except Exception:
                    pass

                # Phase 4b/4c (W1 fix): if ``fail_task`` returned
                # ``None`` the Task was not RUNNING (post-resume it
                # is PENDING — the ``fail_task``
                # ``WHERE status = 'running'`` guard does not match
                # PENDING). Fall back to ``cancel_task`` which
                # handles PENDING/PRESSED tasks via a broader inline
                # UPDATE guard. Without this fallback the Task stays
                # non-terminal and ``has_instance_busy`` returns
                # ``True`` forever, permanently blocking the
                # instance.
                if failed_task is None and task is not None:
                    try:
                        cancelled_task = await asyncio.to_thread(
                            self._task_repo.cancel_task,
                            task.id,
                            f"Resume failed (task was not RUNNING): {e}",
                        )
                        if cancelled_task is not None:
                            failed_task = cancelled_task
                            logger.info(
                                f"[RESUME] instance={instance_id[:8]} "
                                f"fail_task no-op'd (task was PENDING), "
                                f"fell back to cancel_task"
                            )
                    except Exception:
                        pass

                # Phase 2 Batch 2 — fire watcher notification only if
                # the atomic fail_task returned non-None (i.e. we won
                # the status=running guard race). The resume path runs
                # on the async lifespan, so we await the notifier
                # directly instead of bridging through MainLoopBridge.
                if failed_task is not None:
                    try:
                        from daemon.services.work_notifier import (
                            notify_work_watchers,
                        )
                        await notify_work_watchers(
                            work_id=failed_task.work_id,
                            status="failed",
                            error=f"Resume failed: {e}",
                            instance_manager=self,
                            work_resolver=getattr(
                                self, "_work_resolver", None
                            ),
                            watcher_repo=getattr(
                                self, "_watcher_repo", None
                            ),
                        )
                    except Exception as notify_err:
                        logger.debug(
                            f"[RESUME] notify_work_watchers failed for "
                            f"work_id={old_job_id[:8]}...: "
                            f"{type(notify_err).__name__}: {notify_err}"
                        )

                # Update instance status to ERROR (CAS form — liveness-instrument-truth:
                # never an unconditional terminal write; bound to resume-eligible status).
                try:
                    # liveness-instrument-truth: CAS terminal write — never an
                    # unconditional ERROR flip (P3-4/D3.12).
                    transitioned = self._instance_repository.transition_status_if(
                        instance_id, InstanceStatus.ERROR.value,
                        allowed_from=RESUME_FAILURE_ALLOWED_FROM)
                    # liveness-instrument-truth: CAS outcome reported, never
                    # assumed — a non-transition HOLDS the prior status.
                    if transitioned:
                        logger.info(f"[RESUME] instance={instance_id[:8]} status set to ERROR")
                    else:
                        logger.warning(
                            f"[RESUME] instance={instance_id[:8]} no transition — no flip "
                            f"(row-vanished | status-not-resume-eligible)"
                        )
                except Exception as exc:
                    logger.error(
                        f"[RESUME] instance={instance_id[:8]} transition_status_if "
                        f"failed: {type(exc).__name__}")
        finally:
            # W3: Per-instance cleanup runs exactly once — on every
            # exit path of this background task. Without this, an
            # unhandled exception or a cancellation would leave a stale
            # ``_graph_tasks[instance_id]`` entry behind, blocking the
            # next resume call (which short-circuits to
            # ``"already_resuming"`` because ``existing_task`` is not
            # done).
            try:
                self._graph_tasks.pop(instance_id, None)
            except Exception as cleanup_err:
                logger.warning(
                    f"[RESUME] failed to pop _graph_tasks entry for "
                    f"{instance_id[:8]}...: {type(cleanup_err).__name__}: "
                    f"{cleanup_err}"
                )
            # W4: Unregister from the request registry so the CTS
            # created by ``resume_processing_job`` is released. Runs
            # independently of the ``_graph_tasks`` pop above so the
            # CTS is released on every exit path, not only when the
            # pop fails. If the registry isn't present (some test
            # doubles skip it), swallow the AttributeError so the
            # cleanup path never raises.
            try:
                self._request_registry.unregister(message_id)
            except AttributeError:
                pass
            except Exception as unreg_err:
                logger.warning(
                    f"[RESUME] failed to unregister request "
                    f"{message_id[:8]}...: "
                    f"{type(unreg_err).__name__}: {unreg_err}"
                )

    async def _publish_instance_lifecycle_event(
        self,
        instance_id: str,
        status: str,
        error: str | None = None,
        parent_id: str | None = None,
    ) -> None:
        """Publish an instance lifecycle event via the EventBus.
        
        Lifecycle events signal important state transitions: completed, terminated, error.
        This method publishes to EventBus so JobFeedbackObserver (which subscribes via
        subscribe_all) receives the events for job completion feedback.
        
        Args:
            instance_id: The instance ID.
            status: Lifecycle status ("completed", "terminated", "error").
            error: Optional error message for error status.
            parent_id: Optional parent instance ID.
        """
        await self._events_service._publish_instance_lifecycle_event(
            instance_id=instance_id,
            status=status,
            error=error,
            parent_id=parent_id,
        )

    async def get_instance(self, instance_id: str) -> CompiledStateGraph:
        """Get an instance graph.

        Uses database as source of truth. If instance exists in DB but not in memory,
        it will be restored (lazy loading).

        Args:
            instance_id: The ID of the instance.

        Returns:
            The CompiledStateGraph instance for the instance.

        Raises:
            KeyError: If instance_id is not found in database.
        """
        return await self._lifecycle_service.get_instance(instance_id)

    async def _restore_instance(self, instance_id: str, meta: "Instance") -> CompiledStateGraph:
        """Restore an instance from database into memory.

        Rebuilds the graph with the same instance_id. The checkpointer will
        restore conversation state from LangGraph's checkpoint tables.

        Args:
            instance_id: The ID of the instance to restore.
            meta: Instance metadata from database.

        Returns:
            The restored CompiledStateGraph instance.
        """
        return await self._lifecycle_service._restore_instance(instance_id, meta)

    def list_instances(
        self,
        limit: int = 10,
        offset: int = 0,
        project_id: str | None = None,
        exclude_kb: bool = True,
        include_descendants: bool = False,
        search: str | None = None,
        order: str = "pinned",
        source: str | None = None,
        status: str | None = None,
    ) -> tuple[list[dict], int, bool]:
        """List instances with pagination.

        When ``include_descendants`` is True, pagination is root-based: only root
        instances (parent_id IS NULL or empty) are counted and paginated, and
        ALL descendants of each root in the current page are loaded via BFS and
        included in the flat result list.

        Args:
            limit: Maximum number of root instances to return (default: 10).
                When ``include_descendants=False``, this is the page size of all
                matching instances.
            offset: Number of root instances to skip (default: 0).
            project_id: Filter by project ID (optional).
            exclude_kb: Exclude KB-related instances (experiencer, kb-importer)
                when True (default: True).
            include_descendants: When True, paginate by root and BFS-load all
                descendants of each root in the current page (default: False).
            search: Optional case-insensitive substring filter against
                ``instance_metadata.title``, ``agent_name``, and ``agent_id``
                (default: None).
            order: Ordering, ``"pinned"`` (the historical pinned-first
                ordering — the DEFAULT at every layer) or ``"activity"``
                (live rows first, then effective recency = COALESCE(live
                task heartbeat MAX, ``last_activity_at``), then
                ``updated_at``, ``created_at``, ``instance_id``).
                ``"activity"`` is OPT-IN PER CALL and is honoured by BOTH
                the flat and the root-based pagination paths; the DEFAULT
                flat-path branch stays byte-identical to the pre-change
                statement, so the internal flat-pagination callers keep
                their historical row order.
            source: Optional source-type filter. Special value ``"chat"``
                restricts to chat-source instances (telegram/slack/discord/
                whatsapp — registry-backed set mirroring
                ``USER_ORIGIN_CHAT_SOURCE_TYPES``). Any other string matches
                a single ``source_type`` value. ``None`` (default) applies
                no source filter.
            status: Optional exact ``InstanceStatus`` filter, applied
                **in SQL** by the repository. Added for the nest-ops
                ``instance_read`` category (GT-8 in the nest-ops
                shakedown defect-patch plan set — the filter must reach
                SQL; the lifecycle→repo seam forward is F12): a status
                filter applied in Python over a fetched page silently
                returns an arbitrary pinned-ordered subset past the
                first page. ``None`` (default) applies no status filter.

        Returns:
            Tuple of (list of instance info dicts, total count, truncated flag).
            ``truncated`` is True iff ``include_descendants=True`` AND the
            descendant cap fired during BFS — surfaces as the ``truncated``
            boolean on the response envelope at the route layer. Flat
            pagination never sets the flag.
        """
        return self._lifecycle_service.list_instances(
            limit=limit,
            offset=offset,
            project_id=project_id,
            exclude_kb=exclude_kb,
            include_descendants=include_descendants,
            search=search,
            order=order,
            source=source,
            status=status,
        )

    def get_instance_anchor_family(self, anchor_id: str) -> list[dict]:
        """Return the anchor instance plus all its descendants (BFS) as
        shaped instance dicts (``to_dict()`` + ``children``).

        Thin delegate to
        :meth:`InstanceLifecycleService.get_instance_anchor_family`.
        Added for the instances-list-anchor feature so the list route can
        guarantee presence of the selected instance and its subtree without
        touching ``list_instances`` (whose signature is frozen for
        stand-in compatibility).

        Returns an empty list when the anchor is unknown / malformed so
        callers can degrade honestly.
        """
        return self._lifecycle_service.get_instance_anchor_family(anchor_id)

    def get_instance_info(self, instance_id: str) -> dict:
        """Get information about a specific instance.

        Args:
            instance_id: The ID of the instance.

        Returns:
            Instance metadata dictionary from the database.

        Raises:
            KeyError: If instance is not found.
        """
        return self._lifecycle_service.get_instance_info(instance_id)

    async def get_messages(self, instance_id: str) -> list[dict]:
        """Get message history for an instance.

        Args:
            instance_id: The ID of the instance.

        Returns:
            List of message dictionaries from LangGraph checkpoints.

        Raises:
            KeyError: If instance is not found.
        """
        return await self._messaging_service.get_messages(instance_id)

    def get_tree_ids_permanent(self, caller_instance_id: str) -> list[str]:
        """Get the caller's permanent subtree lineage (caller + descendants).

        Phase 2 (agent-instance-tools, ``subtree_messages`` tool) uses
        this facade to authorize subtree queries without reaching into
        ``manager._instance_repository`` from the tool layer (D14 — the
        Manager is the facade; tool code calls through it).

        Walks ``instances.parent_id`` (permanent — survives completion,
        error, terminate, revive) rather than the transient
        ``instance_hierarchy`` working set. Python-side BFS, depth-capped
        at ``_MAX_TRAVERSAL_DEPTH = 256``. Trees beyond the cap are
        WARN-logged inside the repository and the visited set returned
        as-is.

        Args:
            caller_instance_id: The instance ID whose subtree to enumerate
                (caller + every descendant reachable via permanent
                ``parent_id`` lineage).

        Returns:
            The list of instance IDs in the caller's subtree, root first.
            Empty list when the caller is not found.
        """
        return self._instance_repository.get_tree_ids_permanent(caller_instance_id)

    def count_pending_tasks_by_instance(self, instance_ids: list[str]) -> dict[str, int]:
        """Grouped count of PENDING tasks per instance (read-only, ONE query).

        Backs the ``subtree_status`` tool (#5, agent-instance-tools
        follow-up): one batched GROUP BY over the whole subtree instead
        of N per-instance lookups. Additive facade mirroring the
        ``get_tree_ids_permanent`` precedent (facade delegating to a
        repository); the tool layer MUST NOT reach into
        ``manager._task_repo`` directly (D14).

        Read model: the ``task`` table, not ``job_queue_items`` —
        agent-to-agent dispatch (``send_message`` → ``enqueue_message``)
        creates Task rows directly (D13) without JobItems, so the task
        table is the authoritative pending-work view for subtree
        overviews. Only ``status='pending'`` rows count (PAUSED /
        RUNNING work is already surfaced by each instance's status).

        Args:
            instance_ids: The instance IDs to group-count. Empty list →
                ``{}`` (no DB round-trip).

        Returns:
            ``{instance_id: pending_count}`` for instances with a
            count > 0; callers use ``dict.get(iid, 0)`` for the rest.
        """
        task_repo = getattr(self, "_task_repo", None)
        if task_repo is None:
            # ``_task_repo`` is wired in setup_worker_pool(); a tool
            # invocation always runs post-setup, but a partially
            # initialized manager (early tests) should degrade to
            # "no pending work known" rather than crash.
            logger.warning(
                "count_pending_tasks_by_instance: _task_repo not wired; "
                "returning empty counts."
            )
            return {}
        return task_repo.count_pending_by_instance_ids(instance_ids)

    def count_pending_and_running_tasks_by_instance(
        self, instance_ids: list[str]
    ) -> dict[str, dict[str, int]]:
        """Grouped count of PENDING + RUNNING tasks per instance (read-only, ONE query).

        Backs the ``subtree_status`` tool (#5, agent-instance-tools
        follow-up; #4 stability-backlog row 4, Finding-3) — one
        batched GROUP BY over the whole subtree instead of N
        per-instance lookups, with BOTH buckets surfaced so a busy
        RUNNING child does not render as 0. Additive facade
        mirroring the ``count_pending_tasks_by_instance`` / sibling
        ``get_tree_ids_permanent`` precedent (facade delegating to a
        repository); the tool layer MUST NOT reach into
        ``manager._task_repo`` directly (D14).

        Read model: the ``task`` table, not ``job_queue_items`` —
        agent-to-agent dispatch (``send_message`` → ``enqueue_message``)
        creates Task rows directly (D13) without JobItems, so the task
        table is the authoritative pending-work view for subtree
        overviews. Both ``status='pending'`` (queued) and
        ``status='running'`` (in-flight) are counted in their
        respective columns via conditional aggregation in the repo;
        PAUSED work is excluded (a paused instance is visible via its
        own ``status`` column).

        Args:
            instance_ids: The instance IDs to group-count. Empty list →
                ``{}`` (no DB round-trip).

        Returns:
            ``{instance_id: {"pending": N, "running": M}}`` for
            instances with a count > 0 in either bucket; callers use
            ``dict.get(iid, {"pending": 0, "running": 0})`` for the
            rest (the repo's GROUP BY omits zero-of-both rows).
        """
        task_repo = getattr(self, "_task_repo", None)
        if task_repo is None:
            # ``_task_repo`` is wired in setup_worker_pool(); a tool
            # invocation always runs post-setup, but a partially
            # initialized manager (early tests) should degrade to
            # "no pending work known" rather than crash.
            logger.warning(
                "count_pending_and_running_tasks_by_instance: "
                "_task_repo not wired; returning empty counts."
            )
            return {}
        return task_repo.count_pending_and_running_by_instance_ids(instance_ids)

    def clear_all_instances(self) -> int:
        """Clear all instances from memory and database.

        Returns:
            Number of instances deleted from database.
        """
        return self._lifecycle_service.clear_all_instances()
    
    async def start_sources(self) -> None:
        """Start the pluggable message sources system.
        
        This initializes:
        - SourceRegistry: Loads and starts all enabled adapters from DB
        - ResponseDispatcher: Listens for completed events to route responses
        - SourceCleanup: Periodic cleanup of old processed messages and mappings
        """
        # Start cleanup job
        self._source_cleanup = SourceCleanup(self._source_repository)
        self._source_cleanup.start()
        
        # Start the dispatcher (listens for completed events)
        await self.source_dispatcher.start()
        
        # Start all enabled adapters from database
        await self.source_registry.start_all()
        
        logger.info("Message sources system started")
    
    async def stop_sources(self, timeout: float = 30.0) -> None:
        """Stop the pluggable message sources system gracefully.
        
        Args:
            timeout: Maximum seconds to wait for pending responses.
        """
        # Stop dispatcher first (drain pending responses)
        await self.source_dispatcher.stop(timeout=timeout)
        
        # Stop all adapters
        await self.source_registry.stop_all()
        
        # Stop cleanup job
        if self._source_cleanup:
            await self._source_cleanup.stop()
        
        logger.info("Message sources system stopped")
    
    def get_source_registry(self) -> SourceRegistry:
        """Get the source registry for adapter management."""
        return self.source_registry

    @property
    def scheduling_service(self):
        """The shared scheduling service module (scheduled-tasks phase 2+4).

        Lazy mount: first access wires the module's source repo +
        registry deps from this manager and caches the module on
        ``self._scheduling_service``. Agent tools (via
        ``create_scheduling_tools_if_available``) and phase-3 REST
        handlers (``manager.scheduling_service.create_schedule(...)``)
        share this one seam. Idempotent — repeat access returns the
        same configured module.
        """
        if self._scheduling_service is None:
            from daemon.services import scheduling_service as _scheduling_service_module

            _scheduling_service_module.configure(
                source_repo=getattr(self, "_source_repository", None),
                source_registry=getattr(self, "source_registry", None),
                project_repository=getattr(self, "_project_repository", None),
            )
            self._scheduling_service = _scheduling_service_module
        return self._scheduling_service

    @property
    def board_service(self) -> BoardService:
        """The global work-board service (ari-tools Phase 1 — the Workbook).

        One instance per process, constructed next to the SecretService
        at manager init. Agent tools (via
        ``create_board_tools_if_available``) and the phase-3 live board
        view share this one seam — the board is a SINGLE global
        namespace, so there is exactly one service instance behind
        every reader and writer.

        Read-only property: the service is constructed once and never
        replaced.
        """
        return self._board_service

    @property
    def job_queue_repository(self) -> Any:
        """The job-queue REPOSITORY the futurer's bundle read is mounted through.

        v0.33.8 ("the futurer consult dispatch is dead by design"): the
        consult's evidence bundle rides the consult JOB ROW's metadata,
        and ``create_futurer_bundle_tools_if_available`` reads the row
        through THIS seam — the same mount shape ``board_service`` uses
        for ``create_futurer_history_tools_if_available``.  The
        JobQueueService is LATE-BOUND (``set_job_queue_service``), so
        this resolves through it at read time and is ``None`` before the
        boot wiring runs (the same posture as the sibling ``*_if_available``
        factories: no seam, no tool).

        NOT a staged root: there is no host path anywhere behind this
        property — it is a repository handle for one id-keyed SELECT.
        """
        service = getattr(self, "_job_queue_service", None)
        if service is None:
            return None
        repo = getattr(service, "repository", None)
        if repo is None:
            repo = getattr(service, "_repository", None)
        return repo

    @property
    def anomaly_service(self) -> AnomalyService:
        """The nest-anomaly ACCEPT service (nest-anomaly-report, phase 2).

        The PUBLIC alias of ``_anomaly_service`` — the C2 tool contract
        reads the private attribute first and accepts this door second
        (``daemon/tools/nest_report.py::_anomaly_service``), so a mount
        under either name resolves. One instance per process, beside
        the board service whose writer seam the critical gate uses.
        """
        return self._anomaly_service

    @property
    def mcps_gateway_service(self):
        """The remote-hands gateway service — the CENTER of the protocol.

        One instance per process: the roster of the enrolled machines and
        the live sessions are GLOBAL state — the same reasoning as the
        board. The agent tools (via ``create_mcp_rpc_tools_if_available``)
        and the WebSocket route (via ``app.state``) share this one seam.

        The service exists even when the transport is off
        (``MCPS_GATEWAY_ENABLED`` is DEFAULT OFF): the ROUTE is not
        registered at all when the switch is off, and the TOOLS refuse
        with a typed error — the tool layer must never look healthy while
        the transport is dead.

        Read-only property: the service is constructed once and never
        replaced.
        """
        return self._mcps_gateway_service

    def find_near_instance(self, instance_id: str, max_distance: int = DEFAULT_FUZZY_MATCH_DISTANCE) -> list[str]:
        """Find all near-matching instance IDs from recent instances.

        Searches through the most recent 50 instances using edit distance to find all close matches.
        Matching is case-insensitive. Results are sorted by edit distance (closest first).

        Args:
            instance_id: The instance ID to find a near match for.
            max_distance: Maximum edit distance threshold (default: DEFAULT_FUZZY_MATCH_DISTANCE).

        Returns:
            List of all near-matching instance_ids sorted by edit distance (closest first),
            or empty list if no matches found.
        """
        # Get recent instances from repository (ordered by recency).
        # Flat pagination — ``truncated`` is always False and uninteresting
        # here; throwaway third tuple slot.
        instances, _, _ = self._instance_repository.list(limit=50, offset=0)

        return find_near_instance(instance_id, instances, max_distance)

    def cleanup(self) -> None:
        """Cleanup resources including database connections.
        
        Note: Assumes shutdown() has already been called and stopped the watchdog.
        """
        # Dispose the shared engine to close all connections in the pool
        if hasattr(self, '_engine') and self._engine:
            self._engine.dispose()
            logger.info("Database engine disposed")

    async def close_checkpointer(self) -> None:
        """Close the checkpointer adapter and release its underlying connections.

        Safe to call when ``self._checkpointer`` is ``None`` (e.g. the
        manager was constructed but ``initialize()`` was never awaited, or
        initialization failed). Delegates the close to the adapter's
        ``close()`` method, which is implemented for both SQLite and
        PostgreSQL backends.

        Idempotent: subsequent calls are no-ops because the adapter
        implementations are themselves defensive against missing conn
        attributes after first close.

        The checkpointer is closed *after* the maintenance service has
        stopped, so the in-flight checkpoint cleanup job is not
        interrupted while it is reading or deleting from the checkpoint
        database.
        """
        if not getattr(self, '_checkpointer', None):
            return
        try:
            await self._checkpointer.close()
            logger.info("Checkpointer adapter closed")
        except Exception as e:
            # Don't let close errors derail the rest of shutdown — the
            # underlying connections will be released by the interpreter
            # exit regardless.
            logger.warning(f"Error closing checkpointer adapter: {e}")
    
    async def _shutdown_maintenance_api_service(self) -> None:
        """Section 1 / T5.5 — best-effort stop of the MaintenanceApiService.

        Cancels + awaits the live executing task (its CancelledError
        handler writes the ``run_interrupted_by_shutdown`` terminal
        row); never raises.
        """
        svc = getattr(self, "_maintenance_api_service", None)
        if svc is None:
            return
        try:
            await svc.shutdown()
        except Exception as e:  # noqa: BLE001 — best-effort by contract
            logger.warning(f"maintenance api service shutdown error: {e}")

    async def shutdown(self, grace_period: float = 10.0) -> None:
        """Gracefully shutdown all manager components in order.
        
        This implements an ordered shutdown sequence:
        1. Set _shutting_down flag to reject new messages
        2. Stop accepting new messages via source registry
        3. Cancel active LLM streams via request registry
        4. Wait for in-flight processing to finish (grace period)
        5. Shutdown worker pool
        6. Shutdown event bus
        7. Shutdown maintenance service (stops the checkpoint cleanup job)
        8. Close the checkpointer adapter (SQLite/PostgreSQL connections)
        9. Drain MCP warm-up pool
        10. Shutdown MCP service (close all connections)
        11. Clean up resources (dispose database engine)
        
        Each step is wrapped in its own try/except so failures don't skip subsequent steps.
        
        Args:
            grace_period: Maximum seconds to wait for in-flight processing (default: 10s).
        """
        # ── THE DRAIN GATE (2026-12-27) — ARM IT FIRST ──
        # The daemon is going away, but turns may STILL be running tools.
        # A mutating subprocess spawned NOW as a DIRECT CHILD of the
        # daemon would be SIGKILLed MID-VERB by the launcher's cgroup
        # kill (the 2026-12-27 v0.33.0 promote incident: ``git worktree
        # remove`` died 0.985 s after its spawn — 2,919 tracked files
        # deleted).  Arm the process-global drain latch BEFORE anything
        # else: every in-flight turn's next spawn is then REFUSED with
        # the typed reason ``daemon_draining``.
        #
        # The latch is PROCESS-WIDE, so only the PROCESS OWNER may arm
        # it — the composition root (``daemon/api.py``) marks the
        # daemon's own manager with ``_drain_latch_owner``.  A bare
        # manager (a unit test, an embedded use) must NOT arm a
        # process-global switch: the process keeps doing other work
        # after that manager is done.
        if getattr(self, "_drain_latch_owner", False):
            try:
                from daemon.services.ram_guard import set_spawn_draining

                set_spawn_draining(True)
            except Exception:  # noqa: BLE001 — shutdown keeps going
                logger.exception(
                    "shutdown: drain latch arm failed — an un-contained "
                    "spawn during the drain is NOT gated"
                )

        if self.is_shutting_down:
            logger.debug("Shutdown already in progress, skipping")
            return
        
        self._shutting_down = True
        logger.info("Starting graceful shutdown...")
        
        # FIX: C2 — Cancel warmup task if still running
        if self._warmup_task and not self._warmup_task.done():
            self._warmup_task.cancel()
            try:
                await self._warmup_task
            except asyncio.CancelledError:
                pass
        
        # Cancel all background cleanup tasks first
        for task in self._background_tasks:
            if not task.done():
                task.cancel()
        self._background_tasks.clear()

        # project-skill-loader Phase 4 (A5): drain the file-skill
        # embedding-refresh tasks. They are fire-and-forget (spawned by
        # ``_schedule_refresh_for``), so leaving them pending strands
        # tasks past loop teardown. Refreshes are digest-idempotent —
        # one cut short writes nothing and re-schedules on the next
        # index touch — so a cancelled refresh is never lost data.
        try:
            skill_source_service = getattr(
                self, "_project_skill_source_service", None
            )
            if skill_source_service is not None:
                await skill_source_service.aclose()
        except Exception as e:
            # Low-5 (pre-gate follow-up): lazy %s + exc_info (matching
            # the A1 site in skill_injection_service) — the eager
            # f-string forced interpolation on EVERY shutdown, and the
            # failure path had no traceback.
            logger.warning(
                "shutdown: project-skill source drain failed: %s",
                e,
                exc_info=True,
            )
        
        # Phase 1 (2026-07-19): kill all background processes BEFORE
        # tearing down workers / sources. Best-effort — failures must
        # never block the rest of shutdown. ``cleanup_all`` snapshots
        # per-instance buckets and calls ``cleanup_instance`` on each,
        # which is idempotent (atomic bucket pop). See
        # ``daemon/tools/proc_tools.py`` for the limitations
        # (``setsid`` orphans, crash-recovery leak). Note: the bash
        # tool's own crash-recovery gap is closed by the bash-tool
        # orphan reaper (durable spawn registry, phases 2-4) — the
        # proc manager's in-memory bookkeeping is unchanged here.
        try:
            from daemon.tools.proc_tools import get_background_process_manager

            cleaned = await get_background_process_manager().cleanup_all()
            if cleaned:
                logger.info(
                    f"shutdown: killed background processes in "
                    f"{cleaned} instance(s)"
                )
        except Exception as e:
            logger.warning(
                f"shutdown: proc cleanup_all failed: "
                f"{type(e).__name__}: {e}"
            )

        # Phase 2 (2026-07-19): bash cleanup_all alongside proc cleanup_all.
        # Best-effort. The RAM tier sweeps the instances still tracked;
        # the durable spawn-registry sweep below (bash-tool orphan
        # reaper Phase 2, plan task 2.4) additionally reaches rows for
        # instances whose RAM buckets are already empty (Path A
        # stragglers) and rows stranded from a crashed writer daemon.
        try:
            from daemon.tools.bash import get_bash_process_registry

            bash_killed = await get_bash_process_registry().cleanup_all()
            if bash_killed:
                logger.info(
                    f"shutdown: killed bash processes: {bash_killed}"
                )
        except Exception as e:
            logger.warning(
                f"shutdown: bash cleanup_all failed: "
                f"{type(e).__name__}: {e}"
            )

        # Phase 3 (bash-tool orphan reaper Phase 2, plan task 2.4):
        # durable spawn-registry sweep — ALL open rows whose writer
        # daemon is dead or is us. The D8 live-sibling guard applies
        # exactly as in every lane: rows owned by a live FOREIGN
        # daemon (holder start ≤ row) are skipped (their bash children
        # are LIVE, not leaked); self rows (daemon_pid ==
        # os.getpid()) always proceed. Master switch OFF ⇒ complete
        # no-op with ZERO repository access (m3). Best-effort — a
        # sweep failure must never block the rest of shutdown.
        try:
            from daemon.services.bash_spawn_reaper import (
                sweep_open_rows_for_shutdown,
            )
            from daemon.tools.bash import get_bash_process_registry

            durable_reaped = await sweep_open_rows_for_shutdown(
                get_bash_process_registry().get_durable_writer(),
            )
            if durable_reaped:
                logger.info(
                    f"shutdown: reaped {durable_reaped} durable bash "
                    f"spawn row(s)"
                )
        except Exception as e:
            logger.warning(
                f"shutdown: bash spawn durable sweep failed: "
                f"{type(e).__name__}: {e}"
            )

        steps = [
            ("stop_sources", self.stop_sources(timeout=grace_period)),
            ("cancel_active_requests", self._cancel_all_active_requests()),
            ("wait_inflight", self._wait_for_inflight(grace_period)),
            ("shutdown_worker_pool", asyncio.to_thread(self.shutdown_worker_pool)),
            ("shutdown_event_bus", self._event_bus.shutdown()),
            ("shutdown_maintenance_service", self._maintenance_service.stop() if self._maintenance_service else asyncio.sleep(0)),
            # Section 1 / T5.5 — cancel + await the live maintenance
            # execute task; its CancelledError handler marks the run
            # row ``failed`` with ``error_json.code=
            # 'run_interrupted_by_shutdown'`` (AM-6/AM-7 ruling: a
            # graceful shutdown is not a crash — ``interrupted`` is
            # reserved for restart-orphaned rows). Runs BEFORE the DB
            # pools go away so the terminal write lands on a live pool.
            ("shutdown_maintenance_api_service", self._shutdown_maintenance_api_service()),
            # agent group chat P3 — clear the per-room lock registry on
            # stop (symmetry with get_room_lock's LRU maintenance).
            # Hygiene only: locks are loop-local RAM, correctness lives
            # in the DB backstops; a restart re-derives on demand.
            ("clear_room_lock_registry", self._clear_room_lock_registry()),
            # Drain the D3 snapshot capture + R10 embedding
            # fire-and-forget tasks BEFORE the DB pools go away —
            # an in-flight terminal write must land on a live pool.
            ("drain_snapshot_capture_tasks", self._drain_snapshot_capture_tasks()),
            ("dispose_db_pools", self._db_pool_manager.dispose_all() if hasattr(self, '_db_pool_manager') else asyncio.sleep(0)),
            ("close_checkpointer", self.close_checkpointer()),
            ("drain_mcp_pool", self._drain_warmup_pool()),
            ("shutdown_mcp_service", self._mcp_service.close_all_connections()),
        ]
        
        for name, step_coro in steps:
            try:
                await step_coro
            except Exception as e:
                logger.error(f"Error during shutdown step '{name}': {e}", exc_info=True)
        
        # Clean up resources (database disposal) - also resilient
        try:
            logger.info("Cleaning up resources...")
            self.cleanup()
        except Exception as e:
            logger.error(f"Error during shutdown step 'cleanup': {e}", exc_info=True)
        
        logger.info("Graceful shutdown complete")
    
    async def _cancel_all_active_requests(self) -> None:
        """Cancel all active requests in the registry with SHUTDOWN reason."""
        return await self._cancellation_service._cancel_all_active_requests()

    async def _clear_room_lock_registry(self) -> None:
        """agent group chat P3 shutdown step: drop every per-room
        chat lock (registry-clear-on-stop symmetry, P3 carry-over).
        Best-effort like every shutdown step — a missing service
        (early-boot failure) is a no-op."""
        service = getattr(self, "_room_chat_service", None)
        if service is None:
            return
        try:
            dropped = await service.clear_lock_registry()
            if dropped:
                logger.info(
                    "shutdown: cleared %d per-room chat lock(s)", dropped
                )
        except Exception as e:  # noqa: BLE001 — best-effort shutdown step
            logger.error(
                "Error during shutdown step 'clear_room_lock_registry': %s",
                e,
                exc_info=True,
            )

    async def _broadcast_room_lifecycle(
        self, *, room_id: str, kind: str, data: dict
    ) -> None:
        """agent group chat P6 — F-3 (A-P6-26): fan a room lifecycle
        transition to the SSE room-scoped channels.

        The content-free contract is enforced DOWNSTREAM at
        ``LiveEventHub.broadcast_room_event`` (fail-closed guard: only
        ``room_``-prefixed event types, no content-bearing keys) — this
        wrapper only shapes the event and never raises (the room chat
        service already wraps the notifier call best-effort).
        """
        hub = getattr(self, "_live_hub", None)
        if hub is None:
            return
        await hub.broadcast_room_event(
            room_id,
            {
                "event_type": kind,
                "room_id": room_id,
                "data": data,
            },
        )

    async def _drain_snapshot_capture_tasks(self) -> None:
        """Drain the D3 snapshot capture/embedding lane during shutdown.

        Best-effort, mirroring every other shutdown step: failures are
        logged, never raised. A missing service (early-boot failure)
        is a no-op.
        """
        service = getattr(self, "_snapshot_service", None)
        if service is None:
            return
        try:
            pending = await service.drain_capture_tasks()
            if pending:
                logger.info(
                    f"shutdown: drained snapshot capture lane "
                    f"({pending} task(s) awaited)"
                )
        except Exception as e:
            logger.error(
                f"Error during shutdown step 'drain_snapshot_capture_tasks': {e}",
                exc_info=True,
            )

    async def _wait_for_inflight(self, grace_period: float) -> None:
        """Wait for in-flight processing to finish.
        
        Args:
            grace_period: Maximum seconds to wait.
        """
        return await self._cancellation_service._wait_for_inflight(grace_period)

    def get_active_requests(self, instance_id: str) -> list[str]:
        """Get list of active request message IDs for an instance.
        
        Args:
            instance_id: The instance ID to check.
        
        Returns:
            List of message IDs that are currently being processed.
        """
        return self._cancellation_service.get_active_requests(instance_id)
    
    @property
    def is_shutting_down(self) -> bool:
        """Check if shutdown is in progress."""
        return self._cancellation_service.is_shutting_down
