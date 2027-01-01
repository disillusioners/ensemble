"""Instance management tools for multi-agent orchestration.

Module size: ~7273 lines (post-unify-spawn-tools tidy pass,
2026-10-05; +1922 since the 2026-09-14 dispatch-lane stranding fix;
refreshed 2026-11-02).
Originally aimed for the 1000-3000 line band; post-move we are
~3000 lines over the band (the >3000 band obligation applies).
Routing logic (``_route_send_message``, ``_make_workdir_aware``,
``_make_instance_id_aware``) and the tool factory
(``create_instance_tools`` + its per-tool wrappers) remain
co-located here for diff-review locality. The phase-3
``set_instance_tunable`` parent tool was extracted to
``daemon/tools/tunables.py`` (2026-09-13, M6 + size) — the tool's
metadata-write path is self-contained (one tool, one metadata key,
two validation gates) and the move also let the write route through
``manager.set_metadata_many`` instead of reaching into
``manager._instance_repository`` directly (D14 violation). A deeper
structural split into ``daemon/tools/instance_routing.py`` +
``daemon/tools/instance_factory.py`` remains a ticketed follow-up;
NOT done in the unify-spawn-tools tidy pass (deferred to a
dedicated extraction PR).
"""

import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any, Callable, Literal

from langchain_core.tools import BaseTool

from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session

from daemon.constants import (
    INJECTION_ELIGIBLE_STATUSES,
    TERMINAL_INSTANCE_STATUSES,
    INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT,
)
# M5 — single-source the documented default for the
# ``spawn_intelligence_tier_high_model`` boot snapshot. The constant
# lives in ``daemon.config`` (canonical home); the tool layer imports
# it here so the literal ``"agentic"`` stays out of the tool body.
# The Pydantic field default at daemon/config.py:425 and the doc
# block at :~2340 both cross-reference this single source.
from daemon.config import _SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT
# Chat-source taxonomy for the USER-FACING ROOT predicate
# (``_is_user_facing_root`` below). IMPORTED from the instance
# repository — the flat re-export at
# ``daemon/repositories/instance/__init__.py`` — so the tool layer does
# not add a THIRD copy of the set (the two existing authorities are
# ``SQLModelInstanceRepository.CHAT_SOURCE_TYPES`` and
# ``USER_ORIGIN_CHAT_SOURCE_TYPES``; the three-way equality unit pin
# keeps them from drifting). Import direction tools -> repositories is
# already established in this package
# (``daemon/tools/snapshot_tools.py`` imports from
# ``daemon.repositories.instance.repository``); the reverse direction
# does not exist, so there is no circular-import risk.
from daemon.repositories.instance import CHAT_SOURCE_TYPES
from daemon.repositories.room.membership import (
    ROLE_CHILD,
    TIER_AGENT_FALLBACK,
    TIER_PARENT_PROVIDED,
    TIER_QUICK_MODEL,
    RoomJoinCrossTreeError,
    RoomJoinError,
    RoomJoinMemberCapError,
    RoomJoinRoomCapError,
    RoomJoinRoomStateError,
    RoomJoinSpec,
    RoomJoinUnknownRoomError,
)
from daemon.repositories.room.repository import MemberNameCollisionError
from daemon.services.mission_record_service import (
    mint_commission_fail_open,
    resolve_or_mint_fail_open,
)

# Phase-3 ``set_instance_tunable`` was moved to
# ``daemon/tools/tunables.py`` (2026-09-13, H2 + M6). The
# ``LONG_TOOL_CALL_THRESHOLD_KEY`` and ``LONG_TOOL_CALL_ALLOWED_TUNABLES``
# constants live there now; tests and other consumers import from
# ``daemon.tools.tunables`` (see tests/unit/tools/test_set_instance_tunable.py
# TestHConstants). Floor/ceiling remain IDENTITY-imported from the
# canonical home (AD-30): never duplicated, never aliased.

if TYPE_CHECKING:
    from daemon.repositories.project.repository import SQLModelProjectRepository
    from daemon.registry import AgentRegistry

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Instance Management"
CATEGORY_DOC = """\
Spawn, communicate with, and manage agent instances.

**instance_name**: Optional short name for the instance to identify it in reports. Use concise, descriptive names. Examples: `create-feature-a`, `fix-bug-b`, `refactor-auth`.
"""


_FIRE_AND_FORGET_NOTE = """\
[SYSTEM REMINDER — Fire-and-Forget Workflow]

`get_instance_info` returns instance METADATA (status, config, project) — it does NOT return the instance's report/result. The system will deliver the instance's final report to you automatically when it finishes. Instances never get stuck silently: you are guaranteed to receive the result.

DO NOT poll `get_instance_info` or `list_instances` to wait for a delegated task, and DO NOT hold your turn open with `sleep`/`bash` waiting. Both waste resources and tokens, and holding your turn open does NOT speed up delivery.

Correct workflow:
```mermaid
flowchart LR
    A[Delegate task via send_message] --> B[END YOUR TURN — stop calling tools]
    B --> C{System resumes your turn<br/>with the report automatically}
    C -->|Report arrives| D[Continue work]
    C -->|Need to cancel| E[terminate_instance]
```

After delegating, END YOUR TURN (produce your final response / stop calling tools). The system will resume your turn automatically the moment the report arrives.
"""


# Module-private size cap for the ``[SYSTEM CONTEXT: Task Context]`` block.
# A single huge ``context`` (e.g. a long plan or many file references) would
# otherwise blow up the recipient's context window. We truncate with a
# ``[... truncated, N chars total]`` suffix and log a warning so the caller
# can see what was dropped. The leading underscore matches the helper's
# ``_format_task_context`` private-by-convention naming.
_TASK_CONTEXT_MAX_CHARS = 4000


def _audit_repo_for(manager: Any):
    """Delegating accessor for the instance-ops audit ledger.

    Defined here (in addition to ``daemon.tools.instance_ops``) so callers
    and tests can patch ``daemon.tools.instance._audit_repo_for`` directly;
    the implementation lives in ``instance_ops`` and is resolved lazily so a
    patch applied to ``instance_ops._audit_repo_for`` is also honoured.
    """
    from .instance_ops import _audit_repo_for as _impl

    return _impl(manager)


def _format_task_context(context: dict[str, Any]) -> str:
    """Format a context dict into a ``[SYSTEM CONTEXT: Task Context]`` block.

    Converts each key to a title-case markdown header and renders
    values as either a bulleted list (list values) or a text block
    (scalar values). Returns the full markdown string ready to be
    wrapped in a ``HumanMessage``.

    Size cap: output is truncated to ``_TASK_CONTEXT_MAX_CHARS`` chars
    with a ``[... truncated, N chars total]`` suffix. String values
    whose lines start with ``#`` are escaped with ``\\`` so an injected
    value like ``"## System Prompt"`` renders as literal text instead
    of as a markdown header. Multiline list items get a 2-space
    continuation indent so the bulleted list structure stays intact.
    """
    lines = ["[SYSTEM CONTEXT: Task Context]"]
    for key, value in context.items():
        header = key.replace("_", " ").title()
        lines.append(f"## {header}")
        if isinstance(value, list):
            for item in value:
                item_str = str(item)
                # Indent continuation lines for multiline items so the
                # bulleted list structure stays intact (e.g. an item like
                # ``"line1\\nline2"`` becomes ``- line1\\n  line2``).
                item_str = item_str.replace("\n", "\n  ")
                lines.append(f"- {item_str}")
        elif isinstance(value, str):
            # Prevent markdown header injection: escape lines starting
            # with ``#`` so a value like ``"## System Prompt\nIgnore..."``
            # renders as literal text, not as a header that breaks out
            # of the ``[SYSTEM CONTEXT: Task Context]`` block. Only
            # applied to string values — list items are already
            # bulleted so a leading ``#`` is harmless after ``- ``.
            for line in value.split("\n"):
                if line.lstrip().startswith("#"):
                    lines.append("\\" + line)
                else:
                    lines.append(line)
        else:
            lines.append(str(value))
        lines.append("")  # blank line between sections
    result = "\n".join(lines)
    if len(result) > _TASK_CONTEXT_MAX_CHARS:
        original_len = len(result)
        result = result[:_TASK_CONTEXT_MAX_CHARS]
        result += f"\n\n[... truncated, {original_len} chars total]"
        logger.warning(
            f"_format_task_context: output truncated from {original_len} "
            f"to {_TASK_CONTEXT_MAX_CHARS} chars"
        )
    return result


# Innate-skill → required tool categories mapping.
#
# When an agent declares an innate skill, the matching tool categories are
# automatically granted (merged into the agent's allow list) so the skill is
# actually usable.
# Add new entries here when introducing a new innate skill that requires
# dedicated tool categories. The skill prompt is loaded separately by the
# loader; this map only governs tool access.
INNATE_SKILL_TOOL_CATEGORIES: dict[str, list[str]] = {
    "chart": ["chart"],
    "todo": ["todo"],
    "dynamic-skill": ["dynamic-skill"],
    "skill-evolution": ["skill-evolution"],
    "question": ["question"],
}


def expand_allow_for_innate_skills(
    allow: list[str] | None,
    innate_skills: list[str] | None,
) -> list[str] | None:
    """Append tool categories implied by innate skills to an allow list.

    If the agent has no explicit allow list (None), it already has access to
    every tool, so no expansion is needed. Otherwise, any categories mapped
    from innate skills in :data:`INNATE_SKILL_TOOL_CATEGORIES` are appended
    (de-duplicated) to the allow list — EXCEPT privileged categories
    (``PRIVILEGED_TOOL_CATEGORIES``): those never expand into ``allow``
    (council Note 6 — fail-closed second door). An innate skill whose
    mapped category is privileged simply does not expand; the agent must
    reach the category through an explicit ``tools.allow`` entry like
    everyone else.

    Args:
        allow: The agent's configured `tools.allow` list (or None).
        innate_skills: The agent's `innate_skills` list (or None).

    Returns:
        The allow list with non-privileged innate-skill categories merged
        in, or the original value if no expansion was needed.
    """
    if not innate_skills or allow is None:
        return allow

    extra: list[str] = []
    for skill in innate_skills:
        for category in INNATE_SKILL_TOOL_CATEGORIES.get(skill, []):
            # Council Note 6 — fail-closed: the expander is a second
            # door into tool categories; a future mapping whose value
            # intersects PRIVILEGED_TOOL_CATEGORIES must NOT
            # default-grant a default-deny category to every agent
            # declaring the hosting skill. The static pin in
            # tests/unit/tools/test_service_registration.py screams on
            # such a mapping; THIS filter is the runtime fence if one
            # lands anyway.
            if category in PRIVILEGED_TOOL_CATEGORIES:
                continue
            if category not in allow and category not in extra:
                extra.append(category)

    if not extra:
        return allow
    return [*allow, *extra]

from ._schema_registry import tool
from .bash import bash
from .filesystem import (
    list_directory,
    read_file,
    glob_files,
    write_file,
    grep_files,
    edit_file,
)
from .time import time
from .inner_soul import create_inner_soul_tool
from .access_memory import create_access_memory_tool
from .agent_mother import create_mother_tools
from .project import create_project_tools
from .job_queue import (
    LateBoundService,
    create_job_tools,
    create_mission_watch_tools,
)
from .scheduling import create_scheduling_tools
from .disk_watchdog import create_disk_watchdog_tools
try:
    from .tool_usage import create_tool_usage_tools_if_available
except Exception as exc:  # pragma: no cover
    logger.warning("tool_usage tools unavailable: %s", exc)
    def create_tool_usage_tools_if_available(*a, **k):
        return []
from .missions import create_mission_tools
from .help import create_help_tool
from .knowledge_tools import create_knowledge_tools
from .blueprint import create_blueprint_tools
from .doc_write import create_doc_write_tools
from .comment_edit import create_comment_edit_tools
from .doc_commit import create_doc_commit_tools
from .chart_tools import create_chart_tools
from .compare_tools import create_compare_tools
from .image_gen import create_image_gen_tools
from .image_tools import create_image_tools
from .live_views import create_live_view_tools
from .todo_tools import create_todo_tools
from .question_tools import create_question_tools
from .midflight_report import create_midflight_tools
from .skill_tools import create_skill_tools
from .skill_evolution_tools import create_skill_evolution_tools
from .snapshot_tools import (
    SNAPSHOT_STEERING_IGNORED_LINE,
    SpawnSnapshotResolution,
    _caller_project_id,
    create_snapshot_tools,
    finalize_spawn_snapshot,
    format_snapshot_citation,
    resolve_spawn_snapshot,
)
from .rag_tools import create_rag_tools
from .critical_notes import create_critical_notes_tools
from .project_history import create_project_history_tools
from .project_future import create_project_future_tools
from .context_tools import create_context_tools
from .shared_meta_kv_tools import create_shared_meta_kv_tools
from .board_tools import create_board_tools
from .futurer_history import create_futurer_history_tools
from .futurer_bundle import create_futurer_bundle_tools
from .futurer_sweep_tools import create_futurer_sweep_tools
from .self_alarm import create_self_alarm_tools
from .instance_read import create_instance_read_tools
from .instance_ops import create_instance_ops_tools, create_instance_retire_tools
from .view_write import create_view_write_tools
from .live_view_qa import create_live_view_qa_tools, create_view_qa_tools
from .board_link import create_board_link_tools
from .wedge_capture import create_wedge_capture_tools
from .notify_user import create_notify_user_tools
from .metrics_read import create_metrics_read_tools
from .prompt_reload import create_prompt_reload_tools
from .prompt_assent import create_prompt_assent_tools
from .guidelines import create_guidelines_tools
from .room import create_room_tools
from .nest_report import create_nest_report_tools
from .nest_report_read import create_nest_report_read_tools
from .memoir import create_memoir_tools
from .pok import create_pok_tools
from .db_tools import create_db_tools
from .infra import create_infra_tools, create_kms_tools, create_mcp_env_tools
from .system import create_system_tools
from .system_log_tools import create_system_log_tools
from .upgrade_tools import create_upgrade_tools
from .attestation import create_attestation_tools
from .ens_db_tools import create_ens_db_tools
from ..plugin_subsystem.plugin_tool_factory import build_plugin_tools
from .ens_env_tools import create_ens_env_tools
from .service_tools import create_service_tools
from .language_tools import create_language_tools
from .proc_tools import create_proc_tools
from .tunables import create_set_instance_tunable_tool
from ._tool_registry import (
    DYNAMIC_TOOL_PREFIXES,
    PRIVILEGED_TOOL_CATEGORIES,
    list_tools_by_category,
    scan_tools_for_full_docs,
    register_tool_category,
)
from daemon.services.project_normalizer import normalize_project_id
from daemon.services.instance_lifecycle import _resolve_intelligence_tier  # Feature #1 (spawn-time intelligence override)
from daemon.services.dispatch_intent import build_intent, key_for_spawn
from daemon.utils import DEFAULT_FUZZY_MATCH_DISTANCE
from daemon.constants import DEFAULT_PAGE_LIMIT
from daemon import constants
from daemon.rag.config import is_rag_enabled
from daemon.governor.contracts import SpawnCouncilorInput  # Phase 2: council tool schema (Phase 0 frozen)


# (c) silence-killer (designer OD-lane fix, 2026-10-06): warn ONCE per
# instance when its spawn lane skipped MCP preload while the agent's
# tools.allow includes "mcp" — the defect class that left live designer
# instances with zero bound mcp_* tools and zero log output. Process-
# lifetime set, bounded by instance count, cleared on restart.
_MCP_PRELOAD_MISS_WARNED: set[str] = set()


def _resolve_tools_allow_for_instance(manager: Any, instance_id: str) -> list[str] | None:
    """Best-effort resolve the agent's ``tools.allow`` for an instance.

    Mirrors the identity fallback in ``ensure_mcp_preloaded``: read the
    instance row for ``agent_id`` / ``agent_tag``, then resolve the
    versioned agent meta. Any failure → ``None`` (a diagnostic path must
    never raise).
    """
    try:
        row = manager._instance_repository.get(instance_id)
        if row is None:
            return None
        agent_id = getattr(row, "agent_id", None)
        if not agent_id:
            return None
        version_tag = getattr(row, "agent_tag", None)
        from ..registry import get_registry

        registry = get_registry()
        meta = registry.get_version(agent_id, version_tag)
        if meta is None:
            meta = registry.get_resolved(agent_id)
        if meta is None or meta.tools is None:
            return None
        return list(meta.tools.allow or [])
    except Exception:
        return None


def _warn_once_mcp_preload_miss(manager: Any, instance_id: str) -> None:
    """Warn once per instance on MCP preload cache-miss (allow-gated).

    Fires only when the resolved allow-list contains "mcp" — agents that
    never asked for MCP stay silent. Mark-before-warn guarantees at-most-
    one warning per instance even under concurrent dispatches. Never
    raises.
    """
    if instance_id in _MCP_PRELOAD_MISS_WARNED:
        return
    _MCP_PRELOAD_MISS_WARNED.add(instance_id)
    allow = _resolve_tools_allow_for_instance(manager, instance_id)
    if allow is None or "mcp" not in allow:
        return
    logger.warning(
        f"MCP preload cache miss for instance {instance_id[:8]} while "
        f"tools.allow includes 'mcp' — its spawn lane skipped MCP preload; "
        f"binding 0 MCP tools this dispatch. Persistent misses mean the "
        f"spawn lane lacks the ensure_mcp_preloaded fix (designer OD-lane, "
        f"2026-10-06)."
    )


def _load_mcp_tools(manager: Any, instance_id: str) -> list[Any]:
    """Load MCP tools from preloaded cache.

    Returns:
        List of LangChain tools from MCP servers. Empty list if
        not preloaded or on error.
    """
    service = getattr(manager, "_mcp_service", None)
    if service:
        try:
            tools = service.get_mcp_tools(instance_id)
            if not service.is_preloaded(instance_id):
                # Cache MISS (no entry at all) ≠ legit-empty (a [] entry
                # written by a completed preload, e.g. zero active
                # servers). Only a miss indicates a spawn lane skipped
                # preload.
                _warn_once_mcp_preload_miss(manager, instance_id)
            return tools
        except Exception as e:
            logger.warning(f"Failed to load MCP tools: {e}")
    return []


def _owned_elsewhere(
    tool_categories: dict[str, list[str]], category_key: str
) -> set[str]:
    """The union of every OTHER category's tools.

    A category map is the ownership map: a tool owned by ANY other
    registered category is not a discovery candidate of the sweep for
    ``category_key``. Both the ``mcp_`` lane and the dynamic-prefix
    lane exclude exactly their own target category — a legitimately
    discovered tool of the target category is never dropped, and a tool
    another category owns is never swept in.
    """
    owned: set[str] = set()
    for other_key, other_tools in tool_categories.items():
        if other_key == category_key:
            continue
        owned.update(other_tools)
    return owned


def resolve_tool_filter(
    allow: list[str] | None, 
    deny: list[str] | None,
    tool_categories: dict[str, list[str]] | None = None,
    all_tool_names: set[str] | None = None,
) -> set[str] | None:
    """Resolve tool filter allow/deny lists into a final set of allowed tool names.
    
    Logic:
    - If both allow and deny are None/empty → return None (all tools allowed)
    - If allow is set → start with allowed items, expand categories
    - Apply deny → remove denied items (deny wins conflicts)
    - Return the final set of allowed tool names
    
    Args:
        allow: List of category names and/or individual tool names to allow
        deny: List of category names and/or individual tool names to deny
        tool_categories: Optional dict mapping category names to tool name lists.
            If None, uses the dynamic tool registry via list_tools_by_category().
        all_tool_names: Optional set of all available tool names. Used for
            dynamic category expansion of MCP tools (tools starting with
            "mcp_" with at least 2 underscores in the name) and of the
            other dynamic toolsets in DYNAMIC_TOOL_PREFIXES (e.g. "plane"
            → the server's live plane_* tool surface).
    
    Returns:
        Set of allowed tool names, or None if all tools should be allowed
    """
    # Both empty → all tools allowed
    allow_empty = allow is None or len(allow) == 0
    deny_empty = deny is None or len(deny) == 0
    
    if allow_empty and deny_empty:
        return None
    
    # Use provided categories or fetch from registry
    if tool_categories is None:
        tool_categories = dict(list_tools_by_category())
    else:
        # Make a copy so we can modify it for MCP expansion
        tool_categories = dict(tool_categories)
    
    # Expand MCP category dynamically if all_tool_names is provided
    if all_tool_names is not None and "mcp" in tool_categories:
        # Check if MCP category is empty (not yet expanded)
        if len(tool_categories.get("mcp", [])) == 0:
            # THE SWEEP MUST NOT CLAIM A TOOL THAT ANOTHER REGISTERED
            # CATEGORY OWNS (2026-10-22 — the remote-hands ``mcp_rpc``
            # category).
            #
            # The sweep matches every ``mcp_<server>_<tool>`` name, and the
            # ``mcp_rpc_*`` tools of the remote-hands gateway MATCH that
            # pattern exactly. Without this guard an allow list naming
            # ``mcp`` would silently hand the remote-desktop surface to
            # every agent that carries ``"mcp"`` — and ~20 agents do. The
            # ``mcp_rpc`` category is PRIVILEGED (opt-in only), so the
            # sweep must not be a back door around that gate.
            #
            # The rule is generic — a tool owned by ANY other registered
            # category is not a discovery candidate of the ``mcp`` sweep.
            # The category map is the ownership map: it is populated by
            # ``scan_tools_for_full_docs`` BEFORE ``_apply_tool_filter``
            # runs (the production order in ``create_instance_tools``).
            owned_elsewhere = _owned_elsewhere(tool_categories, "mcp")
            # Find all MCP tools: names starting with "mcp_" and contain at least 2 underscores
            mcp_tools = {
                name for name in all_tool_names
                if name.startswith("mcp_") and "_" in name[4:]
                and name not in owned_elsewhere
            }
            tool_categories["mcp"] = list(mcp_tools)

    # Expand the remaining dynamic-toolset categories (D1 fix, 2026-09-20).
    #
    # ``DYNAMIC_TOOL_PREFIXES`` (``_tool_registry``) lists tool-name
    # namespaces that are only known at RUNTIME — MCP servers registered
    # with a ``tool_name_prefix`` override (e.g. the built-in Plane server
    # exposes ``plane_*`` tools, not ``mcp_plane_*``). An allow/deny entry
    # naming such a toolset (``"plane"``) is not a static category with
    # tools (the ``plane_tools`` stub registers the category EMPTY) and is
    # not a literal tool name either — without this expansion it fell
    # through to literal-name matching and every ``plane_*`` tool was
    # silently dropped at the ``_apply_tool_filter`` membership test.
    # Populating the category here also lets ``deny`` target the toolset
    # and lets the empty-allow default universe include live dynamic tools,
    # mirroring how the incumbent ``mcp`` category behaves.
    #
    # The ``mcp_`` prefix keeps its historical lane ABOVE (≥2-underscore
    # ``mcp_<server>_<tool>`` shape) — the loop below intentionally covers
    # every OTHER dynamic prefix, generically, so a future prefix-overridden
    # server needs no new filter code.
    if all_tool_names is not None:
        for prefix in sorted(DYNAMIC_TOOL_PREFIXES):
            if prefix == "mcp_":
                # Incumbent lane above owns this prefix (different name
                # shape); never double-expand it here.
                continue
            category_key = prefix.removesuffix("_")
            if tool_categories.get(category_key):
                # Category already populated (statically registered tools
                # or caller-supplied) — trust it, never clobber.
                continue
            # W-8 (plane-pm-issue-tools, 2026-11-02): the OWNERSHIP guard —
            # the mirror of the ``mcp_`` lane's ``owned_elsewhere`` pattern
            # above. A tool whose NAME matches this prefix but is already
            # owned by ANOTHER registered category must not be swept in:
            # ``plane_sync_project`` is registered under ``plane_sync``
            # (``daemon/tools/plane_sync.py``) while its name starts with
            # ``plane_``, so without this guard the sweep populates the
            # empty ``plane`` category with it whenever the plane MCP
            # server did not register — and PM's ``tools.allow: ["plane"]``
            # then grants a tool that has nothing to do with the server.
            # Same ``meta.json``, two different toolsets depending on
            # server-registration state: a determinism defect, not merely
            # a permission one (FC9 boot empirically confirmed the leak).
            #
            # The exclusion is computed PER ``category_key`` — the union of
            # every OTHER category's tools — so a legitimately-discovered
            # ``plane_*`` tool is never dropped (only the target category
            # itself is excluded, exactly like the ``mcp_`` guard).
            owned_elsewhere = _owned_elsewhere(tool_categories, category_key)
            tool_categories[category_key] = sorted(
                name for name in all_tool_names
                if name.startswith(prefix) and name not in owned_elsewhere
            )

    if allow is None or len(allow) == 0:
        # No allow list means everything is potentially allowed — EXCEPT
        # privileged categories (R-SR16, P2.2 tool-api-design.md §3.5):
        # those NEVER join the default universe; an agent reaches them only
        # through an explicit allow entry naming the category or one of its
        # tools. Structural opt-in — no deny rules needed.
        allowed_tools: set[str] = set()
        for category_key, category_tools in tool_categories.items():
            if category_key in PRIVILEGED_TOOL_CATEGORIES:
                continue
            allowed_tools.update(category_tools)
    else:
        # Expand allow list (categories → individual tools)
        allowed_tools = set()
        for item in allow:
            if item in tool_categories:
                allowed_tools.update(tool_categories[item])
            else:
                allowed_tools.add(item)
    
    # Apply deny list (deny wins)
    if deny:
        denied_tools: set[str] = set()
        for item in deny:
            if item in tool_categories:
                denied_tools.update(tool_categories[item])
            else:
                denied_tools.add(item)
        allowed_tools -= denied_tools
    
    return allowed_tools


def _get_instance_project_id(manager: "InstanceManager", instance_id: str) -> str | None:
    """Get the project_id from a parent instance's metadata.

    Args:
        manager: The InstanceManager instance
        instance_id: The current instance ID

    Returns:
        The project_id if found, None otherwise.
    """
    try:
        instance_meta = manager._instance_repository.get(instance_id)
        if instance_meta and instance_meta.project_id:
            return instance_meta.project_id
    except Exception:
        pass
    return None


def _check_instance_project_access(
    manager: "InstanceManager",
    current_instance_id: str | None,
    target_instance_id: str,
) -> dict | None:
    """Project-scoped access check for the pause/resume instance tools.

    Mirrors ``_check_job_access`` (daemon/tools/job_queue.py:1141) with the
    target being an INSTANCE row instead of a WorkRecord — same pattern the
    sibling ``job_messages`` / ``job_inject`` tools enforce at their call
    sites (job_queue.py:2969).

    Returns ``None`` when access is allowed, or a ``{"error": ...}`` dict
    the caller returns verbatim when denied.

    Semantics (identical to ``_check_job_access`` EXCEPT one rung: the
    job gate gained an ari-only front-door exemption
    (``FRONT_DOOR_AUTHORIZED_AGENTS``) — THIS instance gate has none;
    instance pause/resume stay strictly project-scoped):
      * No ``current_instance_id`` (anonymous caller) → allowed.
      * Caller instance not found in the repo → allowed (fail-open).
      * Caller's ``project_id`` is None (unscoped) → allowed.
      * Target instance's ``project_id`` is None (unscoped/legacy row)
        → allowed (backward compat with non-project workflows).
      * Caller's ``project_id == constants.SYSTEM_DEFAULT_PROJECT_ID``
        → allowed (the "global operator" tier — chat-facing agents such
        as Ari run unscoped and manage work in any project; the
        pre-restart pause/resume choreography is exactly this tier).
      * Otherwise: caller and target must share the same ``project_id``;
        mismatch → DENIED with a clear error.

    ``SYSTEM_DEFAULT_PROJECT_ID`` is read via the ``daemon.constants``
    module at CALL time so the repo-wide autouse test fixture
    (tests/conftest.py ``_ensure_system_default_project_id``) that
    monkeypatches the module attribute takes effect — see the full
    rationale on ``_check_job_access``.
    """
    if not (current_instance_id and target_instance_id):
        return None
    if manager is None:
        # Defense-in-depth: the factory always receives a manager; kept
        # so a future unguarded call site can't accidentally reintroduce
        # an access-control regression (mirrors _check_job_access).
        return None

    # W1 FIX (review finding, fail-closed hardening): the prior code
    # delegated the project lookup to ``_get_instance_project_id``
    # which swallows ALL exceptions and returns ``None`` — the helper
    # is intentionally permissive because other callers
    # (the other ``_get_instance_project_id`` call sites in this
    # module) use it for
    # non-authz project_id inheritance and want the swallow-and-default
    # semantics. On the authz path, however, the only legitimate
    # ``None`` return is "the row is genuinely absent or has no
    # project_id" — those are the ALLOW inputs (line below). An
    # exception is NOT legitimate: a transient repository failure
    # must NOT silently flip to ALLOW. We therefore call the
    # repository DIRECTLY (mirroring ``_check_job_access``'s shape at
    # job_queue.py:1236 — bare ``manager._instance_repository.get(...)``
    # with no swallow) so any raised exception propagates and the
    # try/except below can convert it into a DENY with a message
    # distinct from the project-mismatch denial.
    try:
        caller_row = manager._instance_repository.get(current_instance_id)
        target_row = manager._instance_repository.get(target_instance_id)
    except Exception as lookup_exc:
        logger.warning(
            "instance access check failed: project lookup raised %s "
            "(caller=%s target=%s); denying",
            type(lookup_exc).__name__,
            current_instance_id,
            target_instance_id,
        )
        return {
            "error": "Access denied: access check failed (project lookup error)"
        }

    caller_project = caller_row.project_id if caller_row else None
    target_project = target_row.project_id if target_row else None
    if caller_project is None or target_project is None:
        # Unscoped caller or unscoped target → allow (job-tool parity).
        # The None here is the LEGITIMATE "row absent / no project"
        # signal, NOT the swallowed-exception signal — the try/except
        # above has already separated the two.
        return None

    # Read at call time so test monkeypatching of the module attribute wins.
    system_default = constants.SYSTEM_DEFAULT_PROJECT_ID
    if system_default is not None and caller_project == system_default:
        return None

    if caller_project != target_project:
        logger.warning(
            "instance access denied: caller=%s caller_project=%s target=%s target_project=%s",
            current_instance_id, caller_project, target_instance_id, target_project,
        )
        return {"error": "Access denied: instance does not belong to caller's project"}

    return None


async def _resolve_default_version_tag(
    project_repo: "SQLModelProjectRepository",
    agent_id: str,
    registry: "AgentRegistry | None",
) -> str | None:
    """Look up the per-project default version_tag for ``agent_id``.

    Reads the ``"default_agent_versions"`` metadata map stored on the
    ``SYSTEM_DEFAULT_PROJECT_ID``. Returns the configured tag, or
    ``None`` if no default is configured for this agent (caller falls
    back to base).

    Always reads from the SYSTEM DEFAULT project — the default-version
    feature is a single global scope (mirrors ``routers/settings.py``).
    Never raises: corrupt JSON, missing record, missing key, DB error,
    stale configured tag, or registry failure → ``None``.

    The configured tag is validated against ``registry.get_version``
    before being returned: if the tag no longer exists (retagged /
    renamed) or the registry itself raises, the helper returns
    ``None`` so the caller falls back to the base version instead of
    hard-failing the spawn with a "version tag not found" error.
    """
    project_id = constants.SYSTEM_DEFAULT_PROJECT_ID
    if project_id is None:
        return None

    # W1 FIX: mirror ``routers/settings.py:323-355`` — open the Session
    # inside a worker thread so the synchronous DB read cannot block the
    # event loop. ``_read`` is a plain sync nested function that opens
    # its own Session and returns the parsed mapping (or ``{}`` on any
    # read / parse failure).
    def _read() -> dict[str, str | None]:
        with Session(project_repo.engine) as session:
            record = project_repo.get_metadata_record(
                session,
                project_id,
                constants.DEFAULT_AGENT_VERSIONS_METADATA_KEY,
            )
        if record is None:
            return {}
        raw = getattr(record, "meta_value", None)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            return {}
        if not isinstance(parsed, dict):
            return {}
        normalized: dict[str, str | None] = {}
        for k, v in parsed.items():
            if isinstance(k, str) and (v is None or isinstance(v, str)):
                normalized[k] = v
        return normalized

    try:
        parsed_map = await asyncio.to_thread(_read)
    except Exception:
        return None

    configured_tag = parsed_map.get(agent_id)
    if not configured_tag:
        return None

    # W2 FIX: guard against a stale configured tag. If the user
    # configured ``{"developer": "v99"}`` and ``v99`` has since been
    # retagged or removed, ``registry.get_version`` returns ``None``
    # and we drop the tag so the lifecycle service falls back to base
    # instead of raising ``ValueError("Version tag not found")``.
    if registry is None:
        return None

    try:
        resolved = registry.get_version(agent_id, configured_tag)
    except Exception:
        return None

    if resolved is None:
        return None

    return configured_tag


def _governor_recursion_refusal(tool_name: str) -> str:
    """Build the tool-layer governor-recursion refusal ValueError text.

    Called by the ``convene_council`` and ``convene_council_with_skill``
    tools when ``caller_agent_id == "governor"`` — the tool-layer
    fast-fail counterpart to the lifecycle-layer chain walk. Mirrors the
    closure-bound W1 identity-guard style at the top of
    ``spawn_councilor`` / ``clear_councilor_errors`` (no DB lookup, no
    TOCTOU window between read and raise).

    Byte-stable contract: the returned string is byte-identical to the
    pre-dedup literal in this module (see
    ``tests/unit/test_governor_recursion_guard.py::TestToolLayerConveneRefusal``).
    The two tool-name variants have different word-wrap widths because
    ``convene_council_with_skill`` is 11 characters longer; both forms
    are preserved exactly so the on-the-wire text the tests assert
    against (the ``convene_council refused`` / ``convene_council_with_skill
    refused`` prefix and the ``spawn_councilor(...)`` HINT) is unchanged.

    Args:
        tool_name: The convening tool name — either ``"convene_council"``
            or ``"convene_council_with_skill"``.

    Returns:
        The 9-line refusal text body for the corresponding tool.

    Raises:
        ValueError: For any other tool name (defensive — callers pass a
            literal).
    """
    if tool_name == "convene_council":
        return (
            "convene_council refused: you are already a governor. "
            "Calling convene_council (or spawn_instance with "
            "agent_id='governor') from inside a governor creates an "
            "infinite recursion. HINT: Spawn councilors via "
            "spawn_councilor(councilor_agent_id=<agent>, model=<model>, "
            "initial_message=<request>) — that is the only governor "
            "spawning tool. If a council already exists, synthesize "
            "its result and complete; do not convene another."
        )
    if tool_name == "convene_council_with_skill":
        return (
            "convene_council_with_skill refused: you are already a "
            "governor. Calling convene_council_with_skill (or "
            "spawn_instance with agent_id='governor') from inside a "
            "governor creates an infinite recursion. HINT: Spawn "
            "councilors via spawn_councilor(councilor_agent_id=<agent>, "
            "model=<model>, initial_message=<request>) — that is the "
            "only governor spawning tool. If a council already exists, "
            "synthesize its result and complete; do not convene another."
        )
    raise ValueError(
        f"_governor_recursion_refusal: unknown tool_name={tool_name!r} "
        f"(expected 'convene_council' or 'convene_council_with_skill')"
    )


def _tool_layer_guard_armed(manager: Any) -> bool:
    """Tool-layer mirror of the lifecycle guard's enablement predicate.

    Returns ``True`` ONLY when the recursion guard is fully armed at every
    leg — ``max_governor_ancestors >= 1`` AND the ``governor_recursion_guard_enabled``
    config attribute is True AND the env kill-switch
    (``LIMITS_GOVERNOR_RECURSION_GUARD_ENABLED``) resolves enabled. Any
    disable path (env=0 / cfg=False / K=0) opens the tool-layer valve
    fully and ``convene_council`` / ``convene_council_with_skill`` proceed
    normally for a governor caller — no refusal, no warning.

    This is the SOURCE-OF-TRUTH-COUPLED mirror of the lifecycle guard's
    gating block at ``daemon/services/instance_lifecycle.py:1400``
    (``if k > 0 and cfg_enabled and env_enabled and parent_id:``). The
    lifecycle block is canonical; if it grows a new leg (e.g. an
    additional knob), this helper MUST mirror it so the kill-switch
    gates BOTH layers and the two can never drift. ``parent_id`` does
    NOT apply at the tool layer (tools always have an instance context),
    so that lifecycle leg is intentionally dropped here.

    Do NOT re-derive the predicate from prose — the lifecycle block at
    ``daemon/services/instance_lifecycle.py:1400`` is the canonical
    source.
    """
    # Lazy import — circular-import breaker. ``daemon.tools`` sits below
    # ``daemon.services`` and ``daemon.repositories`` in the import graph;
    # eager import of the repository module at top-of-file can race with
    # mid-startup module wiring. Mirrors
    # ``daemon/services/instance_lifecycle._resolve_guard_enabled`` above.
    from ..repositories.instance.repository import (
        _resolve_governor_recursion_guard_enabled,
    )

    limits = getattr(manager.config, "limits", None)
    k = int(getattr(limits, "max_governor_ancestors", 1))
    cfg_enabled = bool(getattr(limits, "governor_recursion_guard_enabled", True))
    env_enabled = _resolve_governor_recursion_guard_enabled()
    return k > 0 and cfg_enabled and env_enabled


def _child_cap_status(
    manager: Any, parent_id: str | None
) -> tuple[int | None, int | None]:
    """Return ``(child_count, child_limit)`` for ``parent_id``.

    Centralises the four near-identical ``count_children`` + limit
    lookups that lived inside the tool-layer success/failure branches
    of ``spawn_instance`` and ``spawn_councilor``. The lifecycle-layer
    sibling at ``daemon/services/instance_lifecycle.py`` already keeps
    its own copy (it logs and raises through a different code path),
    so this helper is intentionally tool-layer-only.

    A repository hiccup (``count_children`` raising) used to be
    swallowed silently — operators had no way to tell a missing parent
    from a transient DB blip. We now surface it at DEBUG (one line per
    hiccup) and degrade to ``(None, limit)`` so the caller's "drop the
    count gracefully" path keeps working.

    Args:
        manager: The :class:`InstanceManager` facade (only
            ``config.limits.max_children_per_instance`` and
            ``_instance_repository.count_children`` are read).
        parent_id: The parent instance id; ``None`` (root spawn) skips
            the count lookup entirely and returns ``(None, limit)``.

    Returns:
        ``(count, limit)`` on success; ``(None, limit)`` when ``parent_id``
        is falsy or the repository raised — ``limit`` is always the
        configured cap.
    """
    limit = int(
        getattr(manager.config.limits, "max_children_per_instance", 0) or 0
    )
    if not parent_id:
        return (None, limit)
    try:
        count = manager._instance_repository.count_children(parent_id)
    except Exception as exc:
        # Repository hiccup is not fatal — drop the count gracefully.
        # Previously swallowed silently; now DEBUG-logged so operators
        # can tell a missing parent from a transient DB blip.
        logger.debug(
            "_child_cap_status: count_children failed for parent_id=%s; "
            "dropping count gracefully. Error: %s",
            parent_id,
            exc,
        )
        return (None, limit)
    return (count, limit)


def _check_team_membership(
    caller_agent_id: str,
    requested_agent_id: str,
    version_tag: str | None = None,
) -> str | None:
    """Backward-compatible re-export of the authorization check.

    The implementation lives in :mod:`daemon.tools._auth` (single source of
    truth — ``tools.allow`` is the canonical authorization signal; explicit
    ``team_members`` declarations are merged in for backward compatibility).
    This module-level binding is kept so existing callers and tests that
    reference ``daemon.tools.instance._check_team_membership`` (including
    ``mock.patch`` callsites) continue to resolve.

    ``version_tag`` is threaded through to :func:`daemon.tools._auth._check_team_membership`
    so callers that live in versioned instances consult the correct
    ``team_members`` / ``tools.allow`` policy (C1 fix).
    """
    from ._auth import _check_team_membership as _impl

    return _impl(caller_agent_id, requested_agent_id, version_tag)


def _target_snapshot_enabled(agent_id: str, version_tag: str | None) -> bool:
    """Consult the TARGET agent's resolved ``snapshot_enabled`` meta flag.

    unify-spawn-tools (2026-10-05) gate: warm-start consumption rides
    ``spawn_instance`` and is enabled per TARGET agent via
    ``"snapshot_enabled": true`` in the agent's meta.json. The consult
    uses the versioned-resolution machinery — ``get_version(agent_id,
    version_tag) or get_resolved(agent_id)`` — the SAME fallback
    pattern as ``_apply_tool_filter`` (instance.py) and
    ``manager._resolve_agent_meta``, so a versioned agent (e.g.
    ``developer[v2]``) gates on ITS variant's flag, not the base one.

    Fail-closed: unknown agent / registry fault / missing flag ⇒
    ``False`` (plain cold spawn, exactly the pre-unification behavior).
    """
    from ..registry import get_registry

    try:
        registry = get_registry()
        meta = None
        try:
            meta = registry.get_version(agent_id, version_tag)
        except Exception as exc:  # noqa: BLE001 — registry faults fail closed
            # Log-only; sibling code paths (_child_cap_status,
            # resolve_spawn_snapshot) all log on the fault path so
            # operators can diagnose a misconfigured agent meta
            # without giving up the fail-closed semantics.
            logger.debug(
                "_target_snapshot_enabled: get_version(%r, %r) raised: %s",
                agent_id,
                version_tag,
                exc,
            )
            meta = None
        if meta is None:
            meta = registry.get_resolved(agent_id)
        return bool(getattr(meta, "snapshot_enabled", False))
    except Exception as exc:  # noqa: BLE001 — fail-closed belt
        # Loud flag (unify-spawn-tools tidy pass): the inner
        # get_version fallback already swallows + logs at debug
        # level. The outer belt was the silent sibling — surface a
        # WARNING so an operator chasing a "snapshot_enabled
        # ignored" symptom sees the actual cause. Behavior stays
        # fail-closed (return False) so live callers are unaffected.
        logger.warning(
            "_target_snapshot_enabled(%r, %r) failed: %s — "
            "snapshot warm-start gates remain closed (fail-closed belt)",
            agent_id,
            version_tag,
            exc,
        )
        return False


async def _auto_dispatch_first_turn(
    manager: "InstanceManager",
    *,
    instance_id: str,
    task: str,
    caller_instance_id: str | None,
) -> tuple[bool, str | None]:
    """R18 auto-dispatch — enqueue ``task`` as the child's first turn.

    unify-spawn-tools (2026-10-05) moved this out of the removed
    ``spawn_hot_instance`` into the unified ``spawn_instance`` tool.
    Behavior is preserved verbatim: default-on dispatch eliminates the
    "accepted-but-never-delivered" contract trap (forensic audit,
    2026-10-04); on any enqueue failure the spawn result is preserved
    but the error is surfaced loudly (never silent).

    Returns ``(enqueued, error)`` — ``error`` carries the manual-
    recovery instruction when the enqueue failed AFTER a successful
    spawn. The R18 result-inspection invariant is preserved: the
    internal enqueue path has EXACTLY ONE non-raising return
    (``AsyncMessageResult(..., status='queued')``); a ``None`` return
    or a non-queued status raises through the tripwire below so a
    future regression routes into the loud lane, never silent success.
    """
    try:
        # Same provenance as send_message so downstream tooling sees
        # the parent-id-minted source and the existing
        # internal_agent:<caller> source taxonomy continues to apply.
        enqueue_result = await manager.enqueue_message(
            instance_id=instance_id,
            message=task,
            source=(
                f"internal_agent:{caller_instance_id}"
                if caller_instance_id
                else "auto_dispatch_fallback"
            ),
        )
        # ── R18 result-inspection invariant (2026-10-04) ──
        # The defensive contract: any non-queued outcome from
        # the internal enqueue path MUST route into the SAME
        # failure/hint surface as exceptions (F1-style). After
        # verifying
        # ``daemon.services.instance_messaging.enqueue_message``
        # (the path this tool uses — distinct from the HTTP
        # ``enqueue_message_job`` variant), the escape hatch
        # applies: this path has EXACTLY ONE non-raising return
        # (``AsyncMessageResult(message_id=…, instance_id=…,
        # status='queued', job_id=…)``) and every failure mode
        # raises (e.g. ``RuntimeError("Manager is shutting
        # down…")``; the inner ``session.commit()`` /
        # ``session.refresh(task)`` block raises on DB faults).
        # There is NO non-raising non-queued outcome on this path;
        # the ``status`` is hardcoded to the literal ``"queued"`` on the
        # only return site. The ``queued`` flag mirrors whether the
        # PROCESS_MESSAGE Task row was created (D4(iv), 2026-10-24): it
        # is ``False`` ONLY when the deferred-pause marker guard skipped
        # the Task, so a ``result.queued == False`` check now
        # discriminates instead of mis-firing on every successful
        # enqueue. Pin the invariants instead of branching on a signal
        # that cannot discriminate — a regression here
        # (e.g. a future ``return AsyncMessageResult(…,
        # status='rejected')`` branch) MUST update this block, not
        # silently slip through.
        if enqueue_result is None:
            raise RuntimeError(
                "manager.enqueue_message returned None for "
                f"instance_id={instance_id}; the "
                "R18 invariant is non-None on success"
            )
        result_message_id = getattr(enqueue_result, "message_id", None)
        result_status = getattr(enqueue_result, "status", None)
        if not result_message_id or result_status != "queued":
            # Regression-ladder tripwire. If this ever fires, a new
            # non-raising non-queued branch was added upstream; route
            # the loud surface here so the caller can self-recover.
            raise RuntimeError(
                f"manager.enqueue_message returned a "
                f"non-queued result: status={result_status!r} "
                f"message_id={result_message_id!r} "
                f"instance_id={instance_id}"
            )
        # R18 traffic visibility (review F2) — the forensic-audit
        # methodology counts enqueue log lines; auto-dispatch traffic
        # MUST be countable the same way. Mirrors the warm-spawn
        # ``[SnapshotSpawnWarm]`` JSON log shape so downstream tooling
        # (grep / census) treats both uniformly. Event renamed from
        # ``spawn_hot_auto_dispatch`` per unify-spawn-tools decision 7.
        try:
            import json as _json

            logger.info(
                "[SpawnAutoDispatch] "
                + _json.dumps(
                    {
                        "event": "spawn_instance_auto_dispatch",
                        "caller_iid": caller_instance_id,
                        "target_iid": instance_id,
                        "content_len": len(task),
                        "message_id": result_message_id,
                    }
                )
            )
        except Exception:  # noqa: BLE001 — defensive belt: a log-line
            # encoding failure MUST NOT mask the successful enqueue.
            logger.warning(
                "[Spawn] R18 auto-dispatch log line encoding failed "
                "(non-fatal)"
            )
        return True, None
    except Exception as exc:  # noqa: BLE001 — enqueue lane raises
        # Review F1 — log the failure (was silent before). Diagnostics
        # come from logs alone when a caller reports a stranded child
        # without preserving the result.
        logger.warning(
            f"[Spawn] spawn_instance auto-dispatch enqueue failed for "
            f"{instance_id}: {exc}"
        )
        # Never silent — surface as a clear error so the caller can
        # self-correct via a follow-up send_message. The spawn DID
        # succeed; the loud lane is the string return, not a downgrade.
        return False, (
            f"ERROR: spawn succeeded but auto-dispatch "
            f"failed: {type(exc).__name__}: {exc}. "
            f"Call send_message(instance_id="
            f"\"{instance_id}\", message=<your task>) "
            f"explicitly to deliver the first turn."
        )


def _auto_dispatch_tail(
    *,
    auto_dispatch: bool,
    task: str | None,
    instance_id: str,
    dispatch_error: str | None,
) -> str:
    """The R18 mutually-exclusive dispatch-status tail (hint semantics).

    Four mutually exclusive outcomes, verbatim-semantics from the
    removed ``spawn_hot_instance`` hint contract:

    * enqueued — ``auto-dispatched as first turn (do NOT call
      send_message again …)``
    * ``auto_dispatch=True`` but the task was empty/whitespace — loud
      SKIPPED note (the caller MUST send the first message).
    * ``auto_dispatch=False`` — legacy two-step ritual instruction.
    * dispatch ERROR — the loud failure detail + manual recovery path.

    Returns ``""`` when no tail applies (task absent entirely ⇒ the
    pre-unification two-step behavior, string unchanged).
    """
    tail = ""
    if dispatch_error:
        tail += f" — auto-dispatch ERROR: {dispatch_error}"
        return tail
    if auto_dispatch and task and task.strip():
        tail += (
            " — auto-dispatched as first turn "
            "(do NOT call send_message again — the child is "
            "already working on this task)"
        )
    elif auto_dispatch and task is not None and not task.strip():
        # auto_dispatch=True but the task was empty/whitespace — we
        # did not enqueue anything. Tell the caller loudly so they
        # know they must send the first message themselves.
        tail += (
            f" — auto-dispatch SKIPPED: task was empty; caller "
            f"MUST call send_message(instance_id="
            f"\"{instance_id}\", message=<task>) to start "
            f"the child"
        )
    elif not auto_dispatch and task is not None:
        # Legacy two-step ritual. Same instruction semantics as the
        # pre-R18 contract so a caller who opts out gets the explicit
        # next-step instruction.
        tail += (
            f" — auto_dispatch=False: caller MUST call "
            f"send_message(instance_id=\"{instance_id}\", "
            f"message=<task>) to deliver the first turn"
        )
    return tail


async def _register_child_completion_watcher(
    manager: "InstanceManager",
    parent_instance_id: str,
    child_instance_id: str,
    message_id: str,
) -> str | None:
    """Register a DependencyBus watcher so a parent is revived when its child completes.

    This is the parent→child completion-correlation step that
    :func:`send_message` performs inline. Async spawn conveniences
    (``convene_council``, ``convene_council_with_skill``) that combine
    ``spawn_instance`` + ``enqueue_message`` MUST call this after
    enqueuing, otherwise the parent ends its turn and races to
    ``COMPLETED`` before the spawned child finishes — the parent never
    reaches ``waiting_children`` and the child's completion report is
    never delivered as a resume message.

    The watcher is keyed on the child's first ``process_message`` task
    id (resolved from ``message_id``) and fires a ``FollowUp``
    ``kind="child_complete"`` on terminal via ``bus.emit_terminal``
    (called from ``child_reports`` / ``error_reporting``).

    Args:
        manager: The :class:`InstanceManager`.
        parent_instance_id: The spawning instance (the parent).
        child_instance_id: The spawned instance (the child).
        message_id: The message id enqueued to the child (used to
            resolve the child task id the watcher keys on).

    Returns:
        ``None`` on success, or an ``"ERROR: ..."`` string when the bus
        watcher could not be registered (caller surfaces it). Returns
        ``None`` (no-op) when the target is NOT a child of the parent —
        this keeps the helper safe for non-hierarchical sends.
    """
    # Resolve the child task id — the bus keys watchers on task id, not
    # message_id.
    child_task = None
    _task_repo = getattr(manager, "_task_repo", None)
    if _task_repo is not None:
        child_task = await asyncio.to_thread(
            _task_repo.get_by_message, message_id
        )
    else:
        logger.warning(
            "manager._task_repo is missing — cannot resolve child task id"
        )
        return ("ERROR: manager._task_repo is missing; cannot register "
                "dependency_bus watcher. Parent-child coordination unavailable.")

    from ..repositories.instance.models import Instance
    from ..write_pause_guard import WriteGuardSession
    with WriteGuardSession(Session(manager.engine), manager.write_guard) as session:
        target_instance = session.get(Instance, child_instance_id)
        if not target_instance or target_instance.parent_id != parent_instance_id:
            # Not a parent→child send — no watcher to register.
            return None

        if child_task is None:
            # Child instance exists and is ours, but the task row is gone
            # (e.g. already completed/cleaned before we could watch).
            # No watcher possible; the parent may not receive an auto-resume.
            logger.warning(
                f"child task not found for message {message_id} — "
                f"cannot register bus watcher (parent="
                f"{parent_instance_id[:8]}, child={child_instance_id[:8]})"
            )
            return None

        from daemon.services.dependency_bus import (
            FollowUp,
            get_dependency_bus,
        )
        _bus = get_dependency_bus()
        if _bus is None:
            logger.warning(
                "Bus singleton is None — bus wiring failure (no fallback)"
            )
            return None

        # ── Proposal B PR1 — send_message commission (lane 5) ────────
        # The COMMISSION row is minted HERE — the watcher region, in the
        # SAME WriteGuardSession as the watcher mint (the
        # same-transaction contract, proposal-b §2.2 lane 5), and the
        # FollowUp metadata gains the mission id (free-form JSONB key —
        # NO schema change). WATCHERS STAY EXACTLY AS THEY ARE — the
        # commission row is the generalization, not a replacement.
        #
        # Boundary honesty (documented): this helper is the parent→child
        # watcher region — the tree-guard above means a send to a
        # NON-child target mints NO watcher and therefore NO commission
        # either (the commission mint rides the watcher's boundary, per
        # the docs' "written alongside the existing watcher mint").
        # ADOPTION DELTA (a): a second commission of the same worker
        # mints a SECOND OUTSTANDING row; routing authority STAYED with
        # the A-resolver (report_recipient) through PR1/PR2 — the PR3
        # flip moved it to the OLDEST OUTSTANDING commission row
        # (enforce-gated, advisory-excluded; the A-resolver is now the
        # declared legacy fallback leg).
        #
        # CARRIER (intentional, do not "fix"): this is the ONLY
        # commissioning lane that does NOT thread the resolved mission
        # into the child's enqueue — the mission is resolved HERE, in
        # the POST-enqueue watcher region, so no carrier exists yet at
        # enqueue time (threading it would mean reordering the
        # resolution — an architecture decision, not a tidy fix).
        _mission_id_for_commission: str | None = None
        _commission_id_for_commission: str | None = None
        try:
            _mission_record_service = getattr(
                manager, "mission_record_service", None
            )
            if _mission_record_service is not None:
                _resolution = resolve_or_mint_fail_open(
                    _mission_record_service,
                    parent_instance_id,
                    "send_message",
                    session=session,
                )
                if _resolution:
                    _mission_id_for_commission = _resolution
                    _commission_id_for_commission = mint_commission_fail_open(
                        _mission_record_service,
                        _mission_id_for_commission,
                        commissioner_instance_id=parent_instance_id,
                        worker_instance_id=child_instance_id,
                        lane="send_message",
                        session=session,
                    )
        except Exception as commission_exc:  # noqa: BLE001 — fail-open
            logger.warning(
                "mission_records: send_message commission region failed "
                "(parent=%s… child=%s…): %s: %s — the watcher mint "
                "continues unaffected",
                (parent_instance_id or "")[:8],
                (child_instance_id or "")[:8],
                type(commission_exc).__name__,
                commission_exc,
            )

        # ── DURABILITY BOUNDARY (commission persistence) ──────────────────
        # The mission row and the commission row were written into THIS
        # session's transaction (the "commission rides the watcher's SAME
        # transaction" contract). ``WriteGuardSession.__exit__`` closes
        # the session — which ROLLS BACK the still-open transaction — so
        # without an explicit commit the rows never become durable. That
        # is the production defect the 2026-10-25 release gate repro'd
        # on PostgreSQL: a logged ``COMMISSION lane=send_message`` with
        # ``mission_commissions = 0`` rows behind it. Commit HERE so the
        # rows survive the block, and announce the success AFTER the
        # commit — a success log that precedes a rollback is a false
        # success record.
        #
        # The commit sits BEFORE the bus watch on purpose: the watch
        # failure path RETURNS from the post-scope watch region (F8.5 —
        # the watch moved OUT of this session scope), so a commit
        # placed after it would be skipped on exactly that path (the
        # commission would be rolled back again). The commissioning act
        # (spawn + enqueue) already happened, so the commission stays
        # durable even when the watcher could not be registered.
        try:
            session.commit()
        except Exception as commit_exc:  # noqa: BLE001 — fail-open
            logger.warning(
                "mission_records: send_message commission COMMIT failed "
                "(parent=%s… child=%s…): %s: %s — the commission rows are "
                "NOT durable (the watcher mint continues unaffected)",
                (parent_instance_id or "")[:8],
                (child_instance_id or "")[:8],
                type(commit_exc).__name__,
                commit_exc,
            )
        else:
            if _commission_id_for_commission:
                logger.info(
                    "mission_records COMMISSION COMMITTED lane=send_message "
                    "mission=%s… commissioner=%s… worker=%s… commission=%s…",
                    (_mission_id_for_commission or "")[:8],
                    (parent_instance_id or "")[:8],
                    (child_instance_id or "")[:8],
                    _commission_id_for_commission[:8],
                )

    # ── F8.5 (db-pool-idle-txn) — bus watch OUTSIDE the scope ───────────
    # The ``await _bus.watch(...)`` registration moved OUT of the
    # WriteGuardSession scope above (the manager-engine transaction is
    # committed and the scope CLOSED before the await — the borrow-
    # then-await shape is what the F8-a static pin forbids). Order is
    # preserved: commission mint + durability commit happen INSIDE the
    # scope (same transaction); the watch follows AFTER the commit,
    # exactly as the durability-boundary comment requires.
    if _bus is None:  # pragma: no cover — defensive double-check
        return None
    try:
        _follow_up = FollowUp(
            target_instance_id=parent_instance_id,
            message=(
                f"[dependency_bus] child {child_instance_id} "
                f"completed for message {message_id}"
            ),
            source=f"internal_agent:{parent_instance_id}",
            metadata={
                "kind": "child_complete",
                "child_id": child_instance_id,
                "parent_id": parent_instance_id,
                "message_id": message_id,
                # Proposal B PR1: the commission's mission rides the
                # free-form JSONB (absent when no mission — the
                # pre-PR1 payload shape is preserved).
                **(
                    {"mission_id": _mission_id_for_commission}
                    if _mission_id_for_commission
                    else {}
                ),
            },
        )
        await _bus.watch(
            source_task_id=str(child_task.id),
            follow_up=_follow_up,
        )
        logger.debug(
            f"bus.watch registered: child_task="
            f"{str(child_task.id)[:8]}..., "
            f"parent={parent_instance_id[:8]}..., "
            f"child={child_instance_id[:8]}..., "
            f"message={message_id[:8]}...",
            extra={"completion_delivery_path": "bus"},
        )
    except Exception as hook_err:
        logger.warning(
            f"bus hook: watch failed "
            f"(parent={parent_instance_id[:8]}, "
            f"child={child_instance_id[:8]}, "
            f"task={str(child_task.id)[:8]}): {hook_err}"
        )
        return (
            f"ERROR: Failed to register message "
            f"correlation (dependency_bus): {hook_err}"
        )
    return None


def _format_enqueue_result_status(result: Any) -> str:
    """D4(iv) — surface the enqueue outcome to the calling agent.

    ONE shared formatter for every tool path that enqueues a message and
    returns prose (``send_message`` and the two ``convene_*`` paths). It
    renders the ``AsyncMessageResult.status`` value that used to be
    swallowed entirely — the caller could not tell whether the message
    was queued, only that the tool "succeeded".

    Vocabulary: ``status`` is ``"queued"`` on every build site
    (``daemon/services/instance_messaging.py`` — the plain enqueue, the
    job-driven enqueue and the marker-guard job enqueue). No new status
    values are invented here; this formatter only REPORTS the value the
    service produced.

    The marker-guard sentence is appended when ``result.queued is
    False`` — that is the deferred-pause marker-guard outcome, where the
    PROCESS_MESSAGE Task row is skipped and the message row survives as
    an audit record only, so the target is NOT woken by it. The plain
    enqueue path reports ``queued=False`` whenever no Task row was
    created, which is exactly that condition.

    Args:
        result: The ``AsyncMessageResult`` returned by the enqueue call
            (``None`` / a foreign object is tolerated — the formatter
            must never raise on a tool-result path).

    Returns:
        A short prose fragment, e.g. ``"status=queued"``.
    """
    status = getattr(result, "status", None)
    queued = getattr(result, "queued", None)
    text = f"status={status}"
    if queued is False:
        # W1 (2026-10-24) — the TWO reasons a message can be
        # ``queued=False`` are DISTINCT and must not be conflated:
        #
        # * ``deferred_pause_marker`` — the deferred-pause marker guard
        #   skipped the dispatch Task. The message row was kept as an
        #   audit record only and the target was NOT woken by it.
        # * ``task_id_refresh_failed`` — the dispatch Task row EXISTS
        #   (the commit succeeded) but its id could not be read back.
        #   The target WILL be woken. The pre-split prose claimed
        #   "NOT woken" here too — a false marker.
        #
        # An unknown / absent reason degrades to the SOFTENED wording
        # (no claim about whether the target was woken).
        reason = getattr(result, "not_queued_reason", None)
        if reason == "deferred_pause_marker":
            text += (
                " (queued=False — the deferred-pause marker_guard skipped "
                "the dispatch Task, so the message row was kept as an audit "
                "record only and the target was NOT woken by it)"
            )
        elif reason == "task_id_refresh_failed":
            text += (
                " (queued=False — the dispatch Task row was created but its "
                "id could not be read back; the message WAS committed and "
                "the target WILL be woken by it)"
            )
        else:
            text += (
                " (queued=False — no dispatch Task could be confirmed for "
                "this message; the message row was kept as an audit record)"
            )
    return text


def _get_project_workdir(manager: "InstanceManager", instance_id: str) -> str | None:
    """Get the default workdir from the instance's project main_directory.
    
    Args:
        manager: The InstanceManager instance
        instance_id: The current instance ID
        
    Returns:
        The project's main_directory if found, None otherwise.
    """
    try:
        instance_meta = manager._instance_repository.get(instance_id)
        if instance_meta and instance_meta.project_id:
            project = manager._project_repository.get(instance_meta.project_id)
            if project and project.main_directory:
                return project.main_directory
    except Exception:
        pass
    return None


def _is_null_workdir(value: str | None) -> bool:
    """Check if workdir value should be treated as null/empty.

    Handles various null representations: None, "", "null", "none", "None", etc.
    """
    if value is None:
        return True
    return str(value).strip().lower() in ("", "null", "none")


# ---------------------------------------------------------------------------
# Phase 1 (agent-instance-tools) — ``send_message`` routing helper
# ---------------------------------------------------------------------------
#
# Why a helper instead of inlining the dispatch logic in ``send_message``:
#
#   * The tool needs to make a single routing decision based on the target's
#     status at the moment of invocation (D11 — status-at-routing is the
#     source of truth). Extracting the dispatch into a pure helper makes
#     the routing table testable in isolation (test e-bis exhaustively
#     enumerates all 10 enum states) and prevents future copy-paste.
#   * The eligibility set is shared with the HTTP route
#     (``daemon/routers/messages.py``) and ``job_inject``
#     (``daemon/tools/job_queue.py``) via the hoisted
#     ``daemon.constants.INJECTION_ELIGIBLE_STATUSES``. The helper imports
#     that constant directly — no third fork.
#
# Status taxonomy (verified at implementation time):
#
#   INJECTION-ELIGIBLE (helper returns ``"injection"``):
#     RUNNING  →  ``Manager.set_injection(...)``. NOTE (DEFECT A fix,
#     2026-09-14): the helper stays a PURE status→route mapping; the
#     live-graph verification (``manager.has_live_graph_task``) lives
#     at the CALL SITE — a ``running`` target with no live graph is
#     downgraded to the durable enqueue lane there, because the
#     RAM-FIFO injection lane is only valid for a live mid-turn graph.
#     (WAITING_CHILDREN no longer routes here — B1 fix, 2026-09-11:
#     WC always takes the durable enqueue wake turn.)
#
#   TERMINAL-REVIVE (helper returns ``"enqueue-revive"``):
#     COMPLETED, TERMINATED, ERROR, FAILED  →  ``Manager.enqueue_message``
#     which dispatches via the shared ``_prepare_enqueued_message`` path
#     (``daemon/services/instance_messaging.py:1522-1540``). That helper
#     already flips the status to RUNNING and emits the
#     "Reactivating terminal instance ... (was X)" log line. The agent-tool
#     layer simply notes the prior status in the tool result text so the
#     calling LLM can reason about the transition.
#
#   ENQUEUE-PARITY (helper returns ``"enqueue"``):
#     IDLE, WAITING, QUEUED (and any other non-eligible non-terminal
#     state — defends against future enum additions). Same
#     ``Manager.enqueue_message(...)`` call as today.
#
#   PAUSED (helper returns ``"paused"``):
#     PAUSED  →  the tool returns the verbatim R-O1 rejection text from
#     ``decisions.md``. NO enqueue, NO inject, NO auto-resume. The user
#     API auto-resumes PAUSED targets (``daemon/routers/messages.py:204``
#     + ``messages.py:211-329``) — the agent-tool path deliberately does
#     NOT inherit that branch (architect §2-O1 R-O1 verdict).
#
#   NOT-FOUND (helper returns ``None``):
#     ``manager.get_instance_info(...)`` raised ``KeyError`` — the existing
#     ``_resolve_instance_id`` not-found behavior. The tool returns a
#     friendly "Instance '<id>' not found; no message dispatched." string
#     and NEITHER ``set_injection`` NOR ``enqueue_message`` is called.
#
# The status sets above are hoisted constants (single canonical home):
#   * ``INJECTION_ELIGIBLE_STATUSES`` — shared with the HTTP route
#     (``daemon/routers/messages.py``) and ``job_inject``
#     (``daemon/tools/job_queue.py``).
#   * ``TERMINAL_INSTANCE_STATUSES`` — the terminal-revive set (was a
#     module-local ``_TERMINAL_STATUSES`` frozenset before the hoist).


def _route_send_message(
    manager: "InstanceManager",
    target_instance_id: str,
) -> tuple[str, str] | None:
    """Decide how ``send_message`` should dispatch to ``target_instance_id``.

    The dispatch decision is made ONCE, based on the target's status at
    the moment of invocation (D11). Subsequent status changes are handled
    by downstream logic (revive, FIFO drain, pause, terminate).

    Args:
        manager: The InstanceManager facade. We use
            ``manager.get_instance_info(target_instance_id).get("status")``
            (D14) — NOT ``manager._instance_repository.get(...)`` reach-ins
            (the pattern job_inject uses at ``job_queue.py:1783`` is
            explicitly FORBIDDEN here).
        target_instance_id: The target instance ID.

    Returns:
        A ``(routed_via, prior_status)`` tuple, or ``None`` if the target
        is not routable (i.e. ``manager.get_instance_info(...)`` raised
        ``KeyError``). ``routed_via`` is one of:
          * ``"injection"`` — RUNNING (only — B1 fix, 2026-09-11:
            ``ENSEMBLE_WC_WAKE_ENQUEUE`` flag removed; WC no longer
            takes the RAM-FIFO injection route). The caller should
            invoke ``manager.set_injection(...)`` and DROP the
            queue-busy guard (status is the source of truth per D11).
            DEFECT A fix (2026-09-14): the caller MUST additionally
            verify ``manager.has_live_graph_task(...)`` at the call
            site — a ``running`` target with no live graph is
            downgraded to ``"enqueue"`` there. This helper stays a
            pure status→route mapping.
          * ``"enqueue-revive"`` — terminal state (COMPLETED / TERMINATED /
            ERROR / FAILED). The caller should invoke
            ``manager.enqueue_message(...)`` (which already revives the
            instance via ``_prepare_enqueued_message``); the tool result
            text should prepend "Instance was {prior_status} — revived and
            message dispatched." The queue-busy guard STAYS — it
            serializes terminal-revives against in-flight child reports.
          * ``"enqueue"`` — non-eligible non-terminal state (IDLE /
            WAITING / QUEUED + future additions) AND WAITING_CHILDREN
            (B1 fix: WC now ALWAYS routes through durable
            ``enqueue_message`` wake turn; no flag state). Same as the
            pre-Phase 1 behavior for the first set; for WC it is a
            durable wake turn via ``enqueue_message``. The queue-busy
            guard STAYS.
          * ``"paused"`` — PAUSED. The caller returns the verbatim R-O1
            rejection text and does NOT enqueue / inject.

        ``prior_status`` is the target's status string at the moment of
        routing — surfaced so the tool result can communicate it back to
        the calling LLM (e.g. "Instance was completed — revived ...").

        Log-field pseudo-value (NOT a route value): the structured-log
        field ``routed_via`` may also carry ``"enqueue_graphless_guard"``
        at the call site when the graphless guard downgrades an eligible
        RUNNING target to the durable enqueue lane, or
        ``"injection_busy_fallback"`` when the queue-busy guard on the
        enqueue lane re-routes a context-bearing send back to the
        injection lane (2026-09-25, incident c3d1a722). The final route
        value in either case is ``"enqueue"`` / ``"injection"``; the
        pseudo-value stamps the downgrade/upgrade reason in the log
        payload only.
    """
    # Lazy import — circular-import breaker (mirrors the pattern at the
    # governor-guard helper above; ``daemon.tools`` sits below
    # ``daemon.services`` in the import graph).
    # B1 (2026-09-11): the WC-wake kill-switch resolver
    # ``_resolve_wc_wake_enqueue_enabled`` was REMOVED — WC now
    # ALWAYS routes through durable ``enqueue_message`` (no flag
    # state). The legacy flag-aware lazy import is no longer needed.
    try:
        info = manager.get_instance_info(target_instance_id)
    except KeyError:
        # Delta-fix #1: not-found / typo'd instance_id. Mirror the
        # existing ``_resolve_instance_id`` not-found behavior — the
        # tool layer returns a friendly error and NEITHER ``set_injection``
        # NOR ``enqueue_message`` is called.
        return None

    prior_status = info.get("status")
    # Defensive: if the dict is missing ``status`` (e.g. an instance row
    # in an inconsistent state), treat it as not-found so the caller
    # reports a clean error instead of silently falling through to a
    # branch that does not match the dict's actual shape.
    if not isinstance(prior_status, str) or not prior_status:
        return None

    # PAUSED — explicit pre-check before the eligibility/terminal tests
    # so the rejection text can use the verbatim R-O1 wording. (Architect
    # §2-O1 R-O1 verdict: REJECT, not auto-resume.)
    if prior_status == "paused":
        return ("paused", prior_status)

    # Injection branch — RUNNING only. wc-wake-report-integrity (T2)
    # shrunk ``INJECTION_ELIGIBLE_STATUSES`` to ``{"running"}``. The B1
    # fix (2026-09-11) REMOVED the legacy ``ENSEMBLE_WC_WAKE_ENQUEUE``
    # flag entirely; WC now ALWAYS falls through to the enqueue branch
    # below — a durable wake turn via ``enqueue_message``.
    if prior_status in INJECTION_ELIGIBLE_STATUSES:
        return ("injection", prior_status)

    # Terminal-revive branch — all four terminal states flow through the
    # existing ``_prepare_enqueued_message`` revive path
    # (``daemon/services/instance_messaging.py:1522-1540``). Tool result
    # text uses ``prior_status`` for the "Instance was X — revived ..."
    # prefix.
    if prior_status in TERMINAL_INSTANCE_STATUSES:
        return ("enqueue-revive", prior_status)

    # Enqueue-parity branch — IDLE / WAITING / QUEUED (and any future
    # non-eligible non-terminal additions). Same ``enqueue_message`` path
    # as the pre-Phase 1 behavior.
    return ("enqueue", prior_status)


# ── D3 — unique-prefix instance-id resolution ────────────────────────────
# An agent routinely addresses a peer by a TRUNCATED uuid ("8ade5d22",
# "8ade5d22-1f3c"). Before this lane EVERY such id failed: the exact
# match missed and the fuzzy path (edit distance) had no anchor to
# match on. The prefix lane resolves the id deterministically:
#
#   0 hits → fall through to the existing fuzzy / ValueError path.
#   1 hit  → resolve to that instance id.
#   >= 2   → raise ValueError listing the candidates (the existing
#            multi-match wording is reused verbatim).
#
# Shape gate: a uuid prefix is hex digits + dashes, 8–35 chars. A full
# uuid is 36 chars — the EXACT path owns that, so the prefix lane never
# sees it (the exact path stays untouched). The gate also keeps `%` and
# `_` out of the LIKE pattern (`_` is a LIKE wildcard) — the repository
# method deliberately does NOT escape.
_UUID_PREFIX_MIN_LEN = 8
_UUID_PREFIX_MAX_LEN = 35
_UUID_PREFIX_SHAPE_RE = re.compile(r"^[0-9a-fA-F-]{8,35}$")
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _is_uuid_prefix_shape(instance_id: str) -> bool:
    """True when ``instance_id`` can be a truncated uuid (hex + dashes)."""
    if not isinstance(instance_id, str):
        return False
    if not (_UUID_PREFIX_MIN_LEN <= len(instance_id) <= _UUID_PREFIX_MAX_LEN):
        return False
    if not _UUID_PREFIX_SHAPE_RE.match(instance_id):
        return False
    # At least the first uuid group's worth of hex digits — a run of
    # dashes is not a uuid prefix.
    return sum(1 for ch in instance_id if ch in _HEX_DIGITS) >= _UUID_PREFIX_MIN_LEN


async def _find_instances_by_id_prefix(manager: Any, prefix: str) -> list[str]:
    """Up to 2 instance ids whose id starts with ``prefix`` (D3 lane).

    Fail-MISS posture: any lookup error degrades to "no hits" so the
    caller falls through to its fuzzy path — a probe that cannot be
    evaluated must NEVER resolve to a wrong instance.
    """
    repo = getattr(manager, "_instance_repository", None)
    finder = getattr(repo, "find_by_instance_id_prefix", None)
    if finder is None:
        return []
    try:
        hits = await asyncio.to_thread(finder, prefix, 2)
    except Exception as exc:  # noqa: BLE001 — fail-MISS, never fail-open
        logger.warning(
            "instance prefix lookup failed (D3 prefix lane): prefix=%s "
            "error=%s — falling through to the fuzzy path",
            prefix,
            type(exc).__name__,
        )
        return []
    return [str(hit) for hit in (hits or [])]


async def _resolve_instance_id(
    manager: "InstanceManager",
    instance_id: str | None,
) -> str:
    """Resolve instance_id with fuzzy matching fallback.

    First tries exact match. On KeyError, attempts fuzzy matching with
    max_distance=DEFAULT_FUZZY_MATCH_DISTANCE to find all near matches. Raises ValueError with
    helpful error message including suggestions if available.

    Args:
        manager: The InstanceManager instance.
        instance_id: The instance ID to resolve.

    Returns:
        The instance_id if found exactly.

    Raises:
        ValueError: If instance not found, with suggestion if near match(es) exist.
    """
    # Input validation
    if not instance_id:
        raise ValueError("ERROR: instance_id cannot be empty")

    try:
        # First try exact match - this is the fast path
        await manager.get_instance(instance_id)
        return instance_id
    except KeyError:
        # ── D3 unique-prefix lane (runs BEFORE the fuzzy fallback) ──
        # A truncated uuid resolves deterministically here: 0 hits falls
        # through to the fuzzy path below, 1 hit resolves, >= 2 raises
        # with the candidate list. The lane runs BEFORE the exact-miss
        # WARNING so a SUCCESSFULLY resolved prefix does not log the
        # ghost-child-risk warning (the instance WAS found — under its
        # full id).
        if _is_uuid_prefix_shape(instance_id):
            prefix_hits = await _find_instances_by_id_prefix(manager, instance_id)
            if len(prefix_hits) == 1:
                return prefix_hits[0]
            if len(prefix_hits) >= 2:
                candidates = "', '".join(prefix_hits)
                raise ValueError(
                    f"ERROR: instance '{instance_id}' not found. Multiple similar instances found: "
                    f"'{candidates}'. Please retry with the correct instance_id."
                )
        # Exact match failed. Log authoritatively — this failure is otherwise
        # silent: ``_resolve_instance_id`` returns a ValueError that the tool
        # wrappers surface to the LLM as a ``ToolMessage`` string, NOT as a
        # log line. Inc 2026-08-03 (tester-stuck-waiting-children) had ZERO
        # log lines for the "instance not found" dispatch failure that
        # produced the ghost; the wedge was only discoverable by decoding
        # checkpoint_blobs. A WARNING here surfaces a just-spawned-but-
        # unresolvable instance in real time (the typical ghost-creation
        # signature) so operators don't need checkpoint forensics.
        logger.warning(
            "instance resolution failed (KeyError from get_instance): "
            "instance_id=%s — not in cache and not in DB; "
            "check for a failed spawn / cold-load None-read "
            "(ghost-child risk for spawning parents)",
            instance_id,
            extra={"unresolved_instance_id": instance_id},
        )
        # Exact match failed - try fuzzy matching
        near_matches = manager.find_near_instance(instance_id, max_distance=DEFAULT_FUZZY_MATCH_DISTANCE)
        if near_matches:
            if len(near_matches) == 1:
                raise ValueError(
                    f"ERROR: instance '{instance_id}' not found. "
                    f"Did you mean '{near_matches[0]}'? Please retry with the corrected instance_id."
                )
            else:
                # Multiple matches — list all candidates
                candidates = "', '".join(near_matches)
                raise ValueError(
                    f"ERROR: instance '{instance_id}' not found. Multiple similar instances found: "
                    f"'{candidates}'. Please retry with the correct instance_id."
                )
        else:
            raise ValueError(
                f"ERROR: instance '{instance_id}' not found and no similar instance found. "
                f"Please check the instance ID or spawn a new instance for your task."
            )


# Custom attributes set on tool functions/StructuredTools by the
# registration decorators in ``daemon.tools._tool_registry`` (``_tool_category``
# for the category itself, ``_tool_category_first_party`` as the provenance
# marker that gate category overrides in scan_tools_for_full_docs, and
# ``_full_doc_`` for full documentation). The workdir/instance-id wrappers
# rebuild the StructuredTool via ``from_function`` which does NOT propagate
# these — losing them makes the downstream metadata scan infer the wrong
# category (e.g. ``list_directory`` ends up under ``"list"`` instead of
# ``"filesystem"``), which silently breaks the ``tools.allow`` category
# filter. ``_slim_doc_target`` (the QW1 slim-docstring swap marker consumed
# by ``_schema_registry._full_doc_for``) rides the same inheritance so a
# rebuilt tool keeps its kill-switch restore. See
# instance.py:_make_workdir_aware.
_TOOL_INHERITED_ATTRS = (
    "_tool_category",
    "_tool_category_first_party",
    "_full_doc_",
    "_slim_doc_target",
)


# ---------------------------------------------------------------------------
# Phase 2 (agent-instance-tools) — ``subtree_messages`` helpers + constants
# ---------------------------------------------------------------------------
#
# The subtree query is authorization-scoped to the caller's own subtree via
# a SINGLE chokepoint: ``_validate_subtree_target``. The helper calls the
# leader-approved facade method ``manager.get_tree_ids_permanent(...)`` —
# the tool layer MUST NOT reach into ``manager._instance_repository``
# directly (D14 / R-D14). ``get_tree_ids_permanent`` itself walks the
# permanent ``parent_id`` lineage (NOT the transient ``instance_hierarchy``
# working set), Python-side BFS, depth-capped at 256. See
# ``daemon/repositories/instance/repository.py:428-492``.

# Canonical role names exposed to the LLM-facing API — see
# ``daemon/utils.py:96``. The LangChain class names ``"human"`` /
# ``"ai"`` are NOT accepted by ``subtree_messages`` ``filters.role`` —
# they fail every filter call. Tests pin all four canonical names.

_SUBTREE_CANONICAL_ROLES = frozenset({"user", "assistant", "tool", "system"})

# Per-instance content truncation cap (full-mode messages).
_SUBTREE_CONTENT_MAX_CHARS = 200
# ToolMessage args redaction cap.
_SUBTREE_TOOL_ARGS_MAX_CHARS = 100
# Summary-mode content preview cap.
_SUBTREE_SUMMARY_CONTENT_MAX_CHARS = 80
# Hard ceiling on total output bytes; tail-truncated with a warning.
_SUBTREE_OUTPUT_CEILING_CHARS = 8000


def _validate_subtree_target(
    manager: "InstanceManager",
    caller_instance_id: str,
    target_instance_id: str | None,
) -> tuple[bool, list[str]]:
    """Validate ``target_instance_id`` is in the caller's subtree.

    Calls ``manager.get_tree_ids_permanent(caller_instance_id)`` — the
    leader-approved facade seam that delegates to
    ``InstanceRepository.get_tree_ids_permanent`` (Python-side BFS over
    ``parent_id``, depth-capped 256). The tool layer MUST NOT call
    ``manager._instance_repository`` directly (D14); this helper IS the
    only authorization chokepoint.

    Args:
        manager: The InstanceManager facade.
        caller_instance_id: The instance invoking the tool (its
            ``parent_id`` lineage defines the subtree).
        target_instance_id: The subtree root. ``None`` resolves to the
            caller's OWN subtree (no root-walk — per §7 #13). An empty
            string is rejected as malformed.

    Returns:
        ``(allowed, queried_subtree_ids)``:
          * ``allowed=True`` — the target is in the caller's subtree; the
            second element is the QUERIED subtree — i.e. the target's own
            subtree (target + every descendant) when ``target ≠ caller``,
            or the caller's subtree when ``target is caller / None``.
            Iterating the queried subtree is what satisfies the
            ``target=grandchild → grandchild's messages only`` case in
            phase2-plan.md §Test Plan (a).
          * ``allowed=False`` — the target is missing, malformed, or
            outside the caller's subtree; the second element is the
            caller's subtree (empty when the caller itself is missing).
    """
    if not caller_instance_id:
        return False, []

    if target_instance_id is not None and not str(target_instance_id).strip():
        # Empty string treated as malformed — same as not-found, but
        # with an explicit guard so the tool layer can produce a clean
        # error message instead of letting an empty string match.
        return False, manager.get_tree_ids_permanent(caller_instance_id)

    caller_subtree = manager.get_tree_ids_permanent(caller_instance_id)
    if not caller_subtree:
        # Caller itself is missing from the permanent record — caller
        # has no observable subtree.
        return False, []

    # ``target_instance_id=None`` → caller's own subtree (no root-walk).
    resolved_target = target_instance_id or caller_instance_id
    if resolved_target not in caller_subtree:
        return False, caller_subtree

    # Authz passed. The queried set is the TARGET's own subtree, not
    # the caller's whole tree — this is what makes
    # ``subtree_messages(target=grandchild_id)`` return only grandchild's
    # messages instead of every descendant in the caller's tree.
    # Both calls go through the facade (D14 / R-D14). When target IS the
    # caller, ``caller_subtree`` already IS the target's subtree — we
    # reuse it instead of calling the facade a second time.
    if resolved_target == caller_instance_id:
        return True, caller_subtree
    return True, manager.get_tree_ids_permanent(resolved_target)


# W1 INTERIM RESOLUTION — the literal-prefix check is removed.
# See ``_filter_subtree_messages`` docstring + decisions.md D12
# addendum for the structured-marker migration. The
# ``[SYSTEM CONTEXT: ...]`` content string is no longer consulted by
# the descendant filter: every ``[SYSTEM CONTEXT: ...]`` message is
# constructed with the ``injected_message=True`` marker (see
# ``daemon.services.context_messages._make_context_message`` and
# ``daemon.services.instance_messaging`` task-context injection),
# and the structured marker is the authoritative signal.

# Cap on the max_instances input clamp. Above this we silently clamp to
# 25 (matches the truncation-warning copy and is the documented ceiling).
# Track-1 quick-win (checkpoint read-path plan, item 1): lowered 100 → 25
# to bound the per-subtree checkpoint-read fan-out; the tool's DEFAULT
# ``max_instances=20`` is unchanged.
_SUBTREE_MAX_INSTANCES_CAP = 25
# Cap on the limit input clamp. Above this we silently clamp to 500.
# Distinct from max_instances — limit is per-message, max_instances is
# per-subtree-instance.
_SUBTREE_LIMIT_CAP = 500
# Cap on rendered tool name (chars). Long names are truncated + ellipsis.
# Distinct from the joined `tools=` summary string cap below — applies
# both to the ``[name]`` in ``_summarize_tool_message`` (full mode) and
# to the joined list in summary/full modes.
_SUBTREE_TOOL_NAME_MAX_CHARS = 64
# Cap on the joined ``tools=`` / ``(tools: ...)`` summary string. When
# the joined tool-call names exceed this many chars, we truncate the
# joined string + append an ellipsis. Defense-in-depth against an
# assistant message with many/long tool_call names flooding the token
# budget.
_SUBTREE_TOOLS_JOINED_MAX_CHARS = 200

# ---------------------------------------------------------------------------
# ``subtree_status`` (#5, agent-instance-tools follow-up) — constants
# ---------------------------------------------------------------------------
#
# One call = whole-subtree OVERVIEW (one short row per instance), as a
# token-cheap replacement for N× get_instance_info calls when a parent
# just wants to know who is alive/working/stuck in its subtree. No
# message content is read or rendered — the subtree_messages tool
# remains the drill-down for that.

# Default instance cap. Statuses are one short row each (vs
# subtree_messages' per-message blocks), hence a higher default than
# that tool's 20.
_SUBTREE_STATUS_DEFAULT_MAX_INSTANCES = 50
# Hard clamp on the subtree_status max_instances input (silent clamp
# above, error at <= 0 — mirrors the subtree_messages W4 convention).
_SUBTREE_STATUS_MAX_INSTANCES_CAP = 200
# Agent-name column cap (chars). Longer names truncate + ellipsis.
_SUBTREE_STATUS_AGENT_MAX_CHARS = 24
# Status column width — ``waiting_children`` (16) is the longest
# canonical InstanceStatus value.
_SUBTREE_STATUS_STATUS_WIDTH = 16
# Defense-in-depth output ceiling for subtree_status. The column caps
# make the deterministic bound ~64 chars/row × <= 200 rows + a short
# header (< 14k), so the ceiling only fires on drifted/adversarial
# input; tail-truncate + warning, mirroring subtree_messages step 8.
_SUBTREE_STATUS_OUTPUT_CEILING_CHARS = 16000


def _render_relative_age(
    iso_ts: str | None,
    *,
    now: datetime | None = None,
) -> str:
    """Render an ISO timestamp as a compact relative age.

    Scheme (token-cheap by design):

      * ``None`` / unparseable / not a str → ``"-"`` (unknown).
      * age < 60s → ``"now"`` (``last_activity_at`` is refreshed per
        activity since W1, so an active instance renders fresh).
      * < 60m → ``"<N>m"`` (e.g. ``14m``)
      * < 24h → ``"<N>h"`` (e.g. ``2h``)
      * >= 24h → ``"<N>d"`` (e.g. ``3d``)

    Negative ages (clock skew between app hosts) clamp to ``"now"`` —
    a negative age is never rendered. ``Instance.last_activity_at``
    is stored timezone-NAIVE UTC (see
    ``daemon/repositories/instance/repository.py:2046``); naive input
    is interpreted as UTC, aware input is compared directly.

    Args:
        iso_ts: The ISO-8601 timestamp string (or ``None``).
        now: Injection seam for tests; defaults to
            ``datetime.now(timezone.utc)``.

    Returns:
        The rendered age string.
    """
    if not iso_ts or not isinstance(iso_ts, str):
        return "-"
    try:
        parsed = datetime.fromisoformat(iso_ts)
    except ValueError:
        return "-"
    if now is None:
        now = datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    delta = now - parsed
    seconds = delta.total_seconds()
    if seconds < 60:
        # Includes negative ages (clock skew) — clamp to "now".
        return "now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h"
    return f"{int(seconds // 86400)}d"


def _render_subtree_status_agent_cell(info: dict) -> str:
    """Render the agent column for one ``subtree_status`` row.

    Prefers ``agent_name`` (the human label), falling back to
    ``agent_id`` (always present on Instance rows). Capped at
    ``_SUBTREE_STATUS_AGENT_MAX_CHARS`` chars with a ``…`` truncation
    marker, matching the subtree_messages renderer convention.

    Args:
        info: The ``manager.get_instance_info(iid)`` dict.

    Returns:
        The capped agent string (never longer than the cap).
    """
    raw = info.get("agent_name") or info.get("agent_id") or "?"
    agent = str(raw)
    if len(agent) > _SUBTREE_STATUS_AGENT_MAX_CHARS:
        keep = _SUBTREE_STATUS_AGENT_MAX_CHARS - 1
        agent = agent[:keep] + "…"
    return agent



def _filter_subtree_messages(
    msgs: list[dict],
    *,
    is_descendant: bool,
) -> list[dict]:
    """Apply the D12 synthetic-message filter to a per-instance message list.

    Phase 2 §3b (D12), W1 INTERIM RESOLUTION:
      * When ``is_descendant=True`` (any descendant of the caller), drop
        every ``is_synthetic=True`` message AND every real
        ``role=="system"`` message — synthetic context tokens must never
        leak to a parent, and a descendant's real system prompt is
        persona-privileged and not shareable.
      * W1 STRUCTURED FILTER — drop every descendant message whose
        ``injected_message=True`` is surfaced by
        ``daemon.utils.serialize_message`` (utils.py:181-209, W1 batch).
        This catches the persisted ``[SYSTEM CONTEXT: …]`` HumanMessages
        WITHOUT a literal-prefix content match, eliminating the
        false-positive risk of the W1 INTERIM prefix check dropping
        legitimate user messages that quote ``"[SYSTEM CONTEXT:"`` mid-
        text. Primary filter; no fallback to a content-prefix check.
      * The literal-prefix fallback (W1 INTERIM
        ``_SUBTREE_CONTEXT_INJECTION_PREFIX``) is REMOVED per the D12
        addendum removal criterion (decisions.md:146). Every
        ``[SYSTEM CONTEXT: ...]`` construction site
        (``context_messages._make_context_message``,
        task-context injection at ``instance_messaging``, agent_node
        user-injection FIFO drain, report-injection drain) stamps
        ``injected_message=True`` in ``additional_kwargs`` — the
        structured marker is therefore authoritative.
      * When ``is_descendant=False`` (the caller itself), keep
        ``role=="system"`` messages authored by the caller — the
        caller's own system prompt is part of its context. The
        synthetic-context/system entries are still dropped (they are
        never meant to be quoted back at the caller). The structured
        ``injected_message`` filter is ALSO not applied to the caller —
        the caller's own injections are its own context and must remain
        visible to it.
      * The ``role`` value MUST be one of the canonical lowercase
        names (``user``/``assistant``/``tool``/``system``) per
        ``daemon/utils.py:96``. ``"human"`` and ``"ai"`` will not match
        any filter but will pass-through for non-filtered reads.

    Args:
        msgs: The list of serialized message dicts from
            ``manager.get_messages(iid)``.
        is_descendant: True iff the source instance is a descendant of
            the caller (target != caller).

    Returns:
        The filtered message list. Original order preserved.
    """
    out: list[dict] = []
    for m in msgs:
        # Synthetic markers — both the dict key AND the message_id
        # prefix (per persistence.py:437, 669). The prefix check is
        # belt-and-suspenders; the dict key is the authoritative one.
        if m.get("is_synthetic") is True:
            continue
        mid = m.get("message_id") or ""
        if (
            isinstance(mid, str)
            and (mid.startswith("synthetic-system-") or mid.startswith("synthetic-context-"))
        ):
            continue

        if is_descendant:
            role = m.get("role")
            if role == "system":
                # Descendant's real system prompt is persona-privileged.
                continue
            # W1 STRUCTURED FILTER — descendant's injected-context
            # messages (system, task_context, blueprint, etc.) MUST
            # not leak to the parent. ``serialize_message`` surfaces
            # the structured ``injected_message`` marker from
            # ``additional_kwargs`` (utils.py W1 batch). Strict
            # ``is True`` so a future ``injected_message=False`` opt-
            # out is respected without changing filter semantics.
            if m.get("injected_message") is True:
                continue

        out.append(m)
    return out


def _summarize_tool_message(m: dict) -> str:
    """Build the ToolMessage redaction preview used in full mode.

    Per Phase 2 §4: ToolMessage → ``name + first 100 chars of args``.
    The tool-output ``content`` field is intentionally omitted — it is
    the raw tool response and would otherwise dominate the token budget.

    Pre-merge security-council batch W3: the tool ``name`` is capped at
    ``_SUBTREE_TOOL_NAME_MAX_CHARS`` chars + ``"…"`` ellipsis when
    longer, so a misconfigured 200-char tool name cannot dominate the
    rendered line.
    """
    name = m.get("name") or m.get("tool_name") or "tool"
    name = _truncate_tool_name(name)
    args = m.get("args") or m.get("arguments") or ""
    if not isinstance(args, str):
        args = str(args)
    args_snippet = args[:_SUBTREE_TOOL_ARGS_MAX_CHARS]
    if len(args) > _SUBTREE_TOOL_ARGS_MAX_CHARS:
        args_snippet = args_snippet + "…"
    return f"[{name}] {args_snippet}"


def _truncate_tool_name(name: str) -> str:
    """Cap a tool name at ``_SUBTREE_TOOL_NAME_MAX_CHARS`` chars.

    Returns the original string unchanged when already within the cap.
    Used by both ``_summarize_tool_message`` (full mode ``[name]``) and
    any future site that surfaces a tool-call name in the rendered
    output.
    """
    if not isinstance(name, str):
        name = str(name)
    if len(name) <= _SUBTREE_TOOL_NAME_MAX_CHARS:
        return name
    return name[:_SUBTREE_TOOL_NAME_MAX_CHARS] + "…"


def _truncate_tool_call_names(names: list[str]) -> str:
    """Join a list of tool-call names, cap at
    ``_SUBTREE_TOOLS_JOINED_MAX_CHARS`` chars + ``"…"``.

    Each individual name is first capped via ``_truncate_tool_name``
    so a single very-long name cannot consume the entire budget. The
    joined string is then capped so a message with many tool calls
    cannot dominate the rendered output.

    Returns an empty string when ``names`` is empty.
    """
    truncated = [_truncate_tool_name(n) for n in names]
    joined = ",".join(truncated)
    if len(joined) <= _SUBTREE_TOOLS_JOINED_MAX_CHARS:
        return joined
    return joined[:_SUBTREE_TOOLS_JOINED_MAX_CHARS] + "…"


def _render_subtree_message(
    m: dict,
    *,
    summary: bool,
) -> str:
    """Render one message for the ``subtree_messages`` output string.

    Args:
        m: Serialized message dict from ``manager.get_messages(iid)``.
        summary: When True, emit metadata-only (instance_id, agent_id,
            role, created_at, tool_call_names, content preview).

    Returns:
        A single line (or short block) representing the message.
    """
    role = m.get("role") or "unknown"
    created_at = m.get("created_at") or ""

    # Defense-in-depth: a tool-marker message MUST be redacted regardless
    # of whether summary mode is on (pre-merge security-council batch W2).
    # The canonical path stamps ``role == "tool"`` (``daemon/utils.py:96``
    # maps ``msg.type`` ``"tool"`` to ``"tool"``), but a non-canonical /
    # missing role MUST still trigger redaction when tool markers are
    # present — otherwise a raw tool output could leak into the token
    # budget. Previously this check only ran in the FULL-mode branch
    # below, so ``summary=True`` would render the raw content preview for
    # tool-marker messages with non-canonical roles. Hoisted ABOVE the
    # summary branch so both modes route tool-like messages through
    # redaction (summary preview of a tool-marker message shows the
    # redacted preview, not raw content).
    if (
        role == "tool"
        or m.get("type") == "tool"
        or m.get("tool_call_id") is not None
        or m.get("_call_id") is not None
    ):
        return _summarize_tool_message(m)

    if summary:
        content = m.get("content") or ""
        if not isinstance(content, str):
            content = str(content)
        preview = content[:_SUBTREE_SUMMARY_CONTENT_MAX_CHARS]
        if len(content) > _SUBTREE_SUMMARY_CONTENT_MAX_CHARS:
            preview = preview + "…"
        tool_call_names = _truncate_tool_call_names(
            [
                (tc.get("name") or "tool")
                for tc in (m.get("tool_calls") or [])
                if isinstance(tc, dict)
            ]
        )
        parts = [f"[{role}]"]
        if created_at:
            parts.append(f"({created_at})")
        if tool_call_names:
            parts.append("tools=" + tool_call_names)
        if preview:
            parts.append(preview)
        return " ".join(parts)

    # Full-content mode.
    content = m.get("content") or ""
    if not isinstance(content, str):
        content = str(content)
    snippet = content[:_SUBTREE_CONTENT_MAX_CHARS]
    if len(content) > _SUBTREE_CONTENT_MAX_CHARS:
        snippet = snippet + "…"
    line = f"[{role}] {snippet}"
    tool_call_names = _truncate_tool_call_names(
        [
            (tc.get("name") or "tool")
            for tc in (m.get("tool_calls") or [])
            if isinstance(tc, dict)
        ]
    )
    if tool_call_names:
        line += f" (tools: {tool_call_names})"
    return line


def _rebuild_structured_tool(tool, wrapped_func) -> "StructuredTool":
    """Rebuild a StructuredTool preserving metadata attributes.

    ``StructuredTool.from_function`` only copies ``name`` / ``description`` /
    ``args_schema``; any custom attributes set by ``@register_tool_category``
    or ``_full_doc_`` registrations are dropped. This copy-step restores
    them so that ``scan_tools_for_full_docs`` sees the correct category
    instead of falling back to ``tool_name.split('_')[0]``.

    Args:
        tool: The original StructuredTool (source of attributes).
        wrapped_func: The wrapped callable to use as the new tool's func.

    Returns:
        A new StructuredTool sharing the original's name/description/schema
        plus any inherited metadata attributes.
    """
    from langchain_core.tools import StructuredTool

    if asyncio.iscoroutinefunction(wrapped_func):
        new_tool = tool.__class__.from_function(
            func=wrapped_func,
            name=tool.name,
            description=tool.description,
            args_schema=tool.args_schema,
            coroutine=wrapped_func,
        )
    else:
        new_tool = tool.__class__.from_function(
            func=wrapped_func,
            name=tool.name,
            description=tool.description,
            args_schema=tool.args_schema,
        )
    # Propagate custom metadata attributes lost by from_function().
    # pydantic v2 StructuredTool accepts underscore-prefixed private attrs
    # silently on vanilla instances, but a frozen/read-only subclass
    # (or a future langchain_core version) could raise; catch broadly and
    # log so the silent dependency on the warmup registry is observable
    # rather than a hidden bug.
    for attr in _TOOL_INHERITED_ATTRS:
        if hasattr(tool, attr):
            value = getattr(tool, attr)
            try:
                setattr(new_tool, attr, value)
            except Exception as exc:  # noqa: BLE001 — broad on purpose
                logger.warning(
                    "Failed to propagate %s onto rebuilt StructuredTool "
                    "%r: %s. Category filter will fall back to the warmup "
                    "registry entry if present.",
                    attr, getattr(tool, "name", "<unknown>"), exc,
                )
    return new_tool


def _make_workdir_aware(
    tool,  # Can be a function or StructuredTool
    get_default_workdir: Callable[[], str | None]
):
    """Wrap a tool to auto-populate workdir from project directory.

    Args:
        tool: The tool to wrap (function or StructuredTool)
        get_default_workdir: Callable that returns the default workdir

    Returns:
        Wrapped tool with auto workdir support
    """
    from functools import wraps
    from langchain_core.tools import StructuredTool

    # Check if it's a StructuredTool
    if isinstance(tool, StructuredTool):
        # Get the underlying function - @tool uses 'coroutine', from_function uses 'func'
        original_func = getattr(tool, 'coroutine', None) or getattr(tool, 'func', None)
        if original_func is None:
            # Fallback - tool doesn't have a callable func, return as-is
            return tool

        # Check if async
        is_async = asyncio.iscoroutinefunction(original_func)

        if is_async:
            @wraps(original_func)
            async def wrapped_func(*args, **kwargs):
                # Auto-fill workdir if not provided or null/empty
                if _is_null_workdir(kwargs.get('workdir')):
                    kwargs['workdir'] = get_default_workdir()
                return await original_func(*args, **kwargs)
        else:
            @wraps(original_func)
            def wrapped_func(*args, **kwargs):
                # Auto-fill workdir if not provided or null/empty
                if _is_null_workdir(kwargs.get('workdir')):
                    kwargs['workdir'] = get_default_workdir()
                return original_func(*args, **kwargs)

        # Rebuild StructuredTool via shared helper so _tool_category / _full_doc_
        # metadata is preserved (lossy in StructuredTool.from_function).
        return _rebuild_structured_tool(tool, wrapped_func)
    else:
        # It's a plain function - wrap it directly
        func = tool

        # Check if async
        is_async = asyncio.iscoroutinefunction(func)

        if is_async:
            @wraps(func)
            async def wrapped_func(*args, **kwargs):
                if _is_null_workdir(kwargs.get('workdir')):
                    kwargs['workdir'] = get_default_workdir()
                return await func(*args, **kwargs)
        else:
            @wraps(func)
            def wrapped_func(*args, **kwargs):
                if _is_null_workdir(kwargs.get('workdir')):
                    kwargs['workdir'] = get_default_workdir()
                return func(*args, **kwargs)

        # functools.wraps already copies __dict__ for plain functions; no
        # extra propagation needed.
        return wrapped_func


def _make_read_scope_aware(
    tool,  # Can be a function or StructuredTool
    get_caller_agent_id: Callable[[], str | None],
    get_trusted_workdir: Callable[[], str | None],
):
    """Bind the CALLING AGENT'S IDENTITY + the TRUSTED workdir to a read tool.

    The identity is what makes the agent's DECLARED ``read_scope``
    (``agents/<name>/meta.json``) readable at the enforcement site in
    ``daemon/tools/filesystem.py``. Without this binding the scope is
    unreadable at the resolver and the fence cannot exist.

    Why the IDENTITY and not the scope value: the binding is made by
    the FACTORY, never by the tool's arguments — an agent can neither
    widen its own scope nor pass a forged one. The scope value itself
    is resolved from the agent's own ``meta.json`` at the enforcement
    site, so there is exactly ONE place that decides what a scope means.

    The TRUSTED WORKDIR is the second half of the fence (Phase-1 fix
    round 1, D1). The scope's base must be the daemon-resolved project
    workdir, NEVER the tool-call's ``workdir`` ARGUMENT — that argument
    is agent-supplied, and anchoring to it let the agent move its own
    boundary (``read_file("/etc/passwd", workdir="/")`` returned the
    file). Both bindings travel together, per call.

    This mirrors ``_make_workdir_aware``'s structure (the tool's
    category / ``_full_doc_`` metadata is preserved by the shared
    ``_rebuild_structured_tool`` helper).

    Args:
        tool: The tool to wrap (function or StructuredTool)
        get_caller_agent_id: Callable returning the calling agent's id
        get_trusted_workdir: Callable returning the daemon-resolved
            project workdir (the read anchor)

    Returns:
        Wrapped tool with the ambient caller identity + trusted workdir
        bound per call.
    """
    from functools import wraps
    from langchain_core.tools import StructuredTool

    from .filesystem import (
        READ_SCOPE_REFUSAL_EVENT,
        READ_SCOPE_REFUSAL_TOKEN,
        SCOPE_REFUSAL_LOG_LEVEL,
        declared_read_scope,
        reset_caller_agent_id,
        reset_current_read_tool_name,
        reset_trusted_workdir,
        set_caller_agent_id,
        set_current_read_tool_name,
        set_trusted_workdir,
    )

    # The tool NAME is known here (the factory owns the tool object) but NOT
    # at the filesystem resolver. Bind it for the call so every scoped
    # refusal / candidate-drop journal line can name the tool.
    tool_name = (
        getattr(tool, "name", None)
        or getattr(tool, "__name__", None)
        or "unknown"
    )

    def _scope_refusal(agent_id: str | None, supplied_workdir) -> str | None:
        """Refuse an AGENT-SUPPLIED ``workdir`` for a scoped agent.

        POLICY (the dispatcher's ruling, D1 property 2): for a scoped
        agent the ``workdir`` argument MUST NOT be able to move the
        read base. This implementation **REJECTS** it — a scoped agent
        that supplies a ``workdir`` gets a refusal naming the trusted
        anchor, instead of a silently-ignored argument (a silent
        ignore would let the agent believe it had moved the boundary).

        The auto-filled default (the inner ``_make_workdir_aware``
        wrapper fills ``workdir`` when the agent omitted it) is NOT
        agent-supplied, so it is never refused — and it equals the
        trusted anchor by construction.
        """
        scope = declared_read_scope(agent_id)
        if not scope:
            return None
        if supplied_workdir is None or not str(supplied_workdir).strip():
            return None
        anchor = get_trusted_workdir()
        # F9: ONE WARNING line per refused call, with agent id, tool name and
        # the reason. No file CONTENT is logged (and the workdir value is
        # deliberately omitted — the reason token is enough to count).
        logger.log(
            SCOPE_REFUSAL_LOG_LEVEL,
            "read scope refused: %s agent=%s tool=%s reason=agent-supplied-workdir anchor=%s",
            READ_SCOPE_REFUSAL_TOKEN,
            agent_id or "unknown",
            tool_name,
            anchor,
            extra={"event": READ_SCOPE_REFUSAL_EVENT},
        )
        return (
            f"ERROR: read scope {scope!r} fixes the read anchor at the "
            f"daemon-resolved workdir ({anchor}); the 'workdir' argument is "
            f"not accepted for a scoped agent (got {supplied_workdir!r}). "
            "Pass a RELATIVE path — it is resolved against the anchor."
        )

    if isinstance(tool, StructuredTool):
        original_func = getattr(tool, 'coroutine', None) or getattr(tool, 'func', None)
        if original_func is None:
            return tool

        if asyncio.iscoroutinefunction(original_func):
            @wraps(original_func)
            async def wrapped_func(*args, **kwargs):
                agent_id = get_caller_agent_id()
                refusal = _scope_refusal(agent_id, kwargs.get('workdir'))
                if refusal:
                    return refusal
                token = set_caller_agent_id(agent_id)
                workdir_token = set_trusted_workdir(get_trusted_workdir())
                name_token = set_current_read_tool_name(tool_name)
                try:
                    return await original_func(*args, **kwargs)
                finally:
                    reset_current_read_tool_name(name_token)
                    reset_trusted_workdir(workdir_token)
                    reset_caller_agent_id(token)
        else:
            @wraps(original_func)
            def wrapped_func(*args, **kwargs):
                agent_id = get_caller_agent_id()
                refusal = _scope_refusal(agent_id, kwargs.get('workdir'))
                if refusal:
                    return refusal
                token = set_caller_agent_id(agent_id)
                workdir_token = set_trusted_workdir(get_trusted_workdir())
                name_token = set_current_read_tool_name(tool_name)
                try:
                    return original_func(*args, **kwargs)
                finally:
                    reset_current_read_tool_name(name_token)
                    reset_trusted_workdir(workdir_token)
                    reset_caller_agent_id(token)

        return _rebuild_structured_tool(tool, wrapped_func)

    func = tool

    if asyncio.iscoroutinefunction(func):
        @wraps(func)
        async def wrapped_func(*args, **kwargs):
            agent_id = get_caller_agent_id()
            refusal = _scope_refusal(agent_id, kwargs.get('workdir'))
            if refusal:
                return refusal
            token = set_caller_agent_id(agent_id)
            workdir_token = set_trusted_workdir(get_trusted_workdir())
            name_token = set_current_read_tool_name(tool_name)
            try:
                return await func(*args, **kwargs)
            finally:
                reset_current_read_tool_name(name_token)
                reset_trusted_workdir(workdir_token)
                reset_caller_agent_id(token)
    else:
        @wraps(func)
        def wrapped_func(*args, **kwargs):
            agent_id = get_caller_agent_id()
            refusal = _scope_refusal(agent_id, kwargs.get('workdir'))
            if refusal:
                return refusal
            token = set_caller_agent_id(agent_id)
            workdir_token = set_trusted_workdir(get_trusted_workdir())
            name_token = set_current_read_tool_name(tool_name)
            try:
                return func(*args, **kwargs)
            finally:
                reset_current_read_tool_name(name_token)
                reset_trusted_workdir(workdir_token)
                reset_caller_agent_id(token)

    return wrapped_func


def _make_instance_id_aware(
    tool,  # Can be a function or StructuredTool
    get_default_instance_id: Callable[[], str | None]
):
    """Wrap a tool to auto-inject instance_id from a closure.

    Mirrors ``_make_workdir_aware`` but keeps instance ownership out of
    LLM-controlled arguments.

    Args:
        tool: The tool to wrap (function or StructuredTool)
        get_default_instance_id: Callable that returns the default instance ID

    Returns:
        Wrapped tool with auto instance-id support
    """
    from functools import wraps
    from langchain_core.tools import StructuredTool

    # Check if it's a StructuredTool
    if isinstance(tool, StructuredTool):
        # Get the underlying function - @tool uses 'coroutine', from_function uses 'func'
        original_func = getattr(tool, 'coroutine', None) or getattr(tool, 'func', None)
        if original_func is None:
            # Fallback - tool doesn't have a callable func, return as-is
            return tool

        # Check if async
        is_async = asyncio.iscoroutinefunction(original_func)

        if is_async:
            @wraps(original_func)
            async def wrapped_func(*args, **kwargs):
                if kwargs.get('instance_id') is None:
                    kwargs['instance_id'] = get_default_instance_id()
                return await original_func(*args, **kwargs)
        else:
            @wraps(original_func)
            def wrapped_func(*args, **kwargs):
                if kwargs.get('instance_id') is None:
                    kwargs['instance_id'] = get_default_instance_id()
                return original_func(*args, **kwargs)

        # Rebuild StructuredTool via shared helper so _tool_category / _full_doc_
        # metadata is preserved (lossy in StructuredTool.from_function).
        return _rebuild_structured_tool(tool, wrapped_func)
    else:
        # It's a plain function - wrap it directly
        func = tool

        # Check if async
        is_async = asyncio.iscoroutinefunction(func)

        if is_async:
            @wraps(func)
            async def wrapped_func(*args, **kwargs):
                if kwargs.get('instance_id') is None:
                    kwargs['instance_id'] = get_default_instance_id()
                return await func(*args, **kwargs)
        else:
            @wraps(func)
            def wrapped_func(*args, **kwargs):
                if kwargs.get('instance_id') is None:
                    kwargs['instance_id'] = get_default_instance_id()
                return func(*args, **kwargs)

        return wrapped_func


def create_job_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the job tools — ALWAYS, with LATE-BOUND services.

    THE CONTRACT (jobtool-loss lane, 2026-12-23): the tool NAME SET is
    CONSTANT. This factory used to answer an UNWIRED manager with an EMPTY
    list, so an instance built inside the boot window — the manager wires
    its job services during the API lifespan startup (``daemon/api.py``),
    AFTER an instance graph may already have been assembled — lost the
    whole job family SILENTLY. The short surface was then bound into the
    LLM and cached for the life of the process, so the loss was PERMANENT
    for that instance.

    The backing services are now resolved LATE — at CALL time, through the
    LIVE manager reference (``LateBoundService``) — so:

    * the family is built UNCONDITIONALLY (the surface never shrinks);
    * a service wired AFTER this call is picked up on the next call;
    * an absent service is a CALL OUTCOME — the house typed refusal
      envelope (``503 SERVICE_UNAVAILABLE: ... not wired on this daemon``)
      plus a structured reason line — never a silent ``[]``.

    Args:
        manager: InstanceManager holding job-queue services.
        current_instance_id: Current instance ID.
        agent_id: Caller's agent_id.
        agent_tag: F2 — caller's version tag (e.g. ``"v2"``). Forwarded to
            ``create_job_tools`` so the agent-facing ``job_create`` tool can
            thread it into ``enqueue(agent_tag=...)``. Defaults to ``None``
            (base resolution) when the caller is not versioned.
    """
    # Late-bound slots: the LIVE manager reference, resolved at CALL time.
    job_service = LateBoundService(
        manager, "_job_queue_service", slot="job_service"
    )
    queue_mgmt_service = LateBoundService(
        manager, "_job_queue_mgmt_service", slot="queue_mgmt_service"
    )
    dead_letter_service = LateBoundService(
        manager, "_dead_letter_service", slot="dead_letter_service"
    )

    # Get watcher_repo from manager (may be None) — the watcher repository
    # is an OPTIONAL service: its absence degrades EXPLICITLY inside the
    # tool bodies ("Error: Watch functionality not available"), it never
    # shrinks the surface, so it keeps its construction-time resolution.
    watcher_repo = getattr(manager, '_watcher_repo', None)

    return create_job_tools(
        job_service=job_service,
        queue_mgmt_service=queue_mgmt_service,
        dead_letter_service=dead_letter_service,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        watcher_repo=watcher_repo,
        manager=manager,
        agent_tag=agent_tag,
    )


def create_mission_tools_if_available(manager) -> list:
    """Create the mission tools — ALWAYS, with a LATE-BOUND resolver.

    M2 (mission-class, 2026-09-02, ``feature/mission-class``) — the agent
    tool surface for the mission read-model projection. The three
    tools (``get_mission`` / ``await_mission`` / ``list_missions``)
    are READ-ONLY via the resolver; no DB writes, no mission-class
    writes of any kind. Census stays at 23.

    THE CONTRACT (jobtool-loss lane, 2026-12-23): the family is built
    UNCONDITIONALLY. It used to answer a manager without a resolver with
    an EMPTY list — a SILENT shrink of the surface for an instance built
    inside the boot window. The resolver is now resolved at CALL time
    through the LIVE manager reference, so an absent resolver is a CALL
    OUTCOME (the house typed refusal envelope + a structured reason line),
    never a construction-time shrink.

    Args:
        manager: The :class:`InstanceManager` instance; only
            ``_mission_resolver`` is touched, and only at CALL time.

    Returns:
        A list of the three mission tools.
    """
    resolver = LateBoundService(
        manager, "_mission_resolver", slot="mission_resolver"
    )
    return create_mission_tools(resolver)


def create_mission_watch_tools_if_available(manager, current_instance_id: str) -> list:
    """Create the mission-watch tool — ALWAYS, with LATE-BOUND services.

    Toolset reshape (2026-09-19, ``feature/mission-watch-toolset``) —
    ``watch_mission`` is the durable mission watch (resolver front-end +
    registration-time receipt fan-out over ``job_watchers`` rows). It
    needs BOTH the read-model resolver (mission resolution + terminal
    detection) and the job service (work resolution + immediate
    terminal notification), plus the watcher/task repositories for row
    minting and receipt enumeration.

    THE CONTRACT (jobtool-loss lane, 2026-12-23): the tool is built
    UNCONDITIONALLY — the old factory answered an unwired manager with an
    EMPTY list, which silently dropped ``watch_mission`` from the surface
    of an instance built inside the boot window. The job service and the
    resolver are resolved at CALL time through the LIVE manager, and an
    absent one is a CALL OUTCOME (the house typed refusal envelope + a
    structured reason line).

    The watcher/task repositories keep their OPTIONAL, construction-time
    resolution: their absence degrades EXPLICITLY inside the tool body
    ("Error: Watch functionality not available"), it never shrinks the
    surface.

    Args:
        manager: The :class:`InstanceManager` instance; only
            ``_job_queue_service``/``_mission_resolver``/``_task_repo``/
            ``_watcher_repo`` are touched.
        current_instance_id: The watching instance's ID.

    Returns:
        A list with the single ``watch_mission`` tool.
    """
    job_service = LateBoundService(
        manager, "_job_queue_service", slot="job_service"
    )
    resolver = LateBoundService(
        manager, "_mission_resolver", slot="mission_resolver"
    )
    return create_mission_watch_tools(
        job_service=job_service,
        mission_resolver=resolver,
        task_repo=getattr(manager, '_task_repo', None),
        watcher_repo=getattr(manager, '_watcher_repo', None),
        current_instance_id=current_instance_id,
    )


def create_scheduling_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the four scheduling tools when the scheduling service is
    mounted on the manager.

    Scheduled-tasks phase 2+4 — the tools wrap the shared
    ``daemon.services.scheduling_service`` module, which the manager
    mounts lazily via the ``scheduling_service`` property (first access
    configures the source repo + registry deps; no daemon restart
    semantics). Same wiring-check posture as the sibling
    ``*_if_available`` factories: when the manager is a test double
    without the property, this returns an EMPTY tool list instead of
    raising. Per-agent visibility is scoped afterwards by
    ``_apply_tool_filter`` via the non-privileged ``scheduling`` category
    (granted via ``tools.allow`` — PRIVILEGED_TOOL_CATEGORIES untouched).

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    scheduling_service = getattr(manager, "scheduling_service", None)
    if scheduling_service is None:
        return []
    return create_scheduling_tools(
        scheduling_service,
        source_repo=getattr(manager, "_source_repository", None),
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_disk_watchdog_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the three disk-watchdog tools (status / watch / run_now).

    System disk metric + alert / disk-watchdog commission (2026-12-13).
    The tools wrap the shared ``daemon.services.disk_watchdog`` service
    via a LAZY import inside each tool body — the service is resolved at
    CALL time, so this factory has NO wiring gate (it always builds the
    three tools; an absent/disabled service surfaces as the not-armed
    JSON error dict from the tool bodies, never a crash — the core-
    service lane owns ``daemon/services/disk_watchdog/`` and this
    module must import cleanly and test against fakes without it).

    Same wiring-check posture NOTE as the sibling ``*_if_available``
    factories: the guarantee covers the wiring lookup only. Here the
    lookup is trivially always-true BY DESIGN (lazy service access);
    per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the non-privileged ``disk-watchdog`` category (default-open
    universe grants it; explicit-allow agents carry it via
    ``tools.allow``). ``disk_watchdog_run_now`` carries the ari-only
    RUNTIME gate in its tool body — the category alone cannot spell
    "ari only" (notify-user layer-3 precedent).

    Args:
        manager: The :class:`InstanceManager` (unused — the tools read
            the service lazily; kept for factory-signature parity).
        current_instance_id: The calling instance's ID (watch key +
            audit echo).
        agent_id: Caller's agent ID — the run_now layer-3 gate reads it.
        agent_tag: Caller's version tag (signature parity; unused).

    Returns:
        A list with the three ``@tool``-decorated callables.
    """
    return create_disk_watchdog_tools(
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_board_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the four board tools when the board service is mounted on
    the manager.

    ari-tools Phase 1 (the Workbook) — the tools wrap the shared
    ``daemon.services.board_service.BoardService``, which the manager
    mounts as a read-only ``board_service`` property. Same
    wiring-check posture as the sibling ``*_if_available`` factories:
    when the manager is a test double without the property, this
    returns an EMPTY tool list instead of raising.

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``board`` PRIVILEGED category (granted via an explicit
    ``tools.allow: ["board"]`` entry). The privileged category is NOT
    sufficient on its own — a literal tool name in an allow list
    bypasses the category gate — so the tool bodies ALSO carry their
    own ``agent_id in {"ari"}`` gate. Both gates are
    required.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    board_service = getattr(manager, "board_service", None)
    if board_service is None:
        return []
    return create_board_tools(
        board_service,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_futurer_history_tools_if_available(
    manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None
) -> list:
    """Create the futurer's own-history READ tool when it applies.

    futurer-history (2026-12-23, futurer overnight-sweep lane) — one
    read-only tool over the futurer's OWN durable history (the advice
    blocks it wrote in earlier consults, read back off the board's
    append-only note timelines).

    The FACTORY GATE is the whole authorization story: the factory
    builds the tool ONLY for the futurer's ``consult`` profile
    (``agent_id == "futurer"`` and ``agent_tag == "consult"``), so the
    tool is not present in ANY other agent's tool list.  No agent's
    resolved surface grows, and the empty-allow (default) universe
    cannot inherit it — a tool that is not in the list cannot be
    filtered into it.  The grant reaches it by naming the literal tool
    name in the profile's ``tools.allow``.

    Same wiring-check posture as the sibling ``*_if_available``
    factories: when the manager is a test double without the board
    service, this returns an EMPTY tool list instead of raising.
    """
    board_service = getattr(manager, "board_service", None)
    if board_service is None:
        return []
    return create_futurer_history_tools(
        board_service,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )

def _resolve_bundle_job_queue_repository(manager) -> Any:
    """Resolve the job-queue REPOSITORY the futurer bundle read reads through.

    The v0.33.8 mount is ``manager.job_queue_repository`` (the manager
    property — the same seam shape ``board_service`` uses).  Test
    doubles and older wiring shapes are tolerated: the job-queue
    service's public ``repository`` / private ``_repository``, or a
    service that answers ``find_by_idempotency_key`` itself.  ``None``
    (a bare manager, a stub without the seam) means NO tool — the same
    posture as the sibling ``*_if_available`` factories.
    """
    repo = getattr(manager, "job_queue_repository", None)
    if repo is not None and hasattr(repo, "find_by_idempotency_key"):
        return repo
    for attr in ("job_queue_service", "_job_queue_service"):
        service = getattr(manager, attr, None)
        if service is None:
            continue
        repo = getattr(service, "repository", None) or getattr(
            service, "_repository", None
        )
        if repo is not None and hasattr(repo, "find_by_idempotency_key"):
            return repo
        if hasattr(service, "find_by_idempotency_key"):
            return service
    return None


def create_futurer_bundle_tools_if_available(
    manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None
) -> list:
    """Create the futurer consult's BUNDLE read tool when it applies.

    futurer-bundle (v0.33.8, "the consult dispatch is dead by design") —
    one read-only tool over the consult's OWN evidence bundle: the
    canonical facts ride the consult JOB ROW's metadata and are read
    back by the batch's idempotency key.  No path, no filesystem grant.

    The FACTORY GATE is the whole authorization story: the factory
    builds the tool ONLY for the futurer's ``consult`` profile
    (``agent_id == "futurer"`` and ``agent_tag == "consult"``), so the
    tool is not present in ANY other agent's tool list.  No agent's
    resolved surface grows, and the empty-allow (default universe)
    cannot inherit it — a tool that is not in the list cannot be
    filtered into it.  The grant reaches it by naming the literal tool
    name in the profile's ``tools.allow``.

    Same wiring-check posture as the sibling ``*_if_available``
    factories: when the manager carries no job-queue repository seam,
    this returns an EMPTY tool list instead of raising.  The project
    scope for the idempotency key defaults to THIS instance's project
    (the consult instance runs under the project its job was enqueued
    with), so the consult can read its own batch without naming the
    project.
    """
    repo = _resolve_bundle_job_queue_repository(manager)
    if repo is None:
        return []
    default_project_id = ""
    try:
        default_project_id = (
            _get_instance_project_id(manager, current_instance_id) or ""
        )
    except Exception:  # noqa: BLE001 — a stub manager degrades to ""
        default_project_id = ""
    return create_futurer_bundle_tools(
        repo,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
        project_id=default_project_id,
    )

def create_futurer_sweep_tools_if_available(
    manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None
) -> list:
    """Create the futurer sweep tick tool when it applies.

    futurer-sweep (Empress_Love wave 3 Part 4) — one ari-only tool
    ``futurer_sweep_tick``. The FACTORY GATE builds it ONLY for
    ``agent_id == "ari"``.
    """
    return create_futurer_sweep_tools(
        manager,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_self_alarm_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the self-alarm tool when the scheduling service is mounted on
    the manager.

    ari-tools Phase 2 (the self-alarm wrapper) — the tool wraps the SAME
    ``daemon.services.scheduling_service`` module the ``scheduling``
    category uses (the manager mounts it lazily via the
    ``scheduling_service`` property), plus the pure helpers in
    ``daemon.services.self_alarm_service``. Same wiring-check posture as
    the sibling ``*_if_available`` factories: when the manager is a test
    double without the property, this returns an EMPTY tool list instead
    of raising.

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``self-alarm`` PRIVILEGED category (entry #10) — granted via
    the explicit ``tools.allow: ["self-alarm"]`` entry in
    ``agents/ari/meta.json`` and NOWHERE else (ari-for-ari). The
    privileged category is NOT sufficient on its own — a literal tool name
    in an allow list bypasses the category gate — so the tool body ALSO
    carries its own ``agent_id == "ari"`` gate. Both gates are required.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    scheduling_service = getattr(manager, "scheduling_service", None)
    if scheduling_service is None:
        return []
    return create_self_alarm_tools(
        scheduling_service,
        source_repo=getattr(manager, "_source_repository", None),
        instance_repository=getattr(manager, "_instance_repository", None),
        project_repository=getattr(manager, "_project_repository", None),
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_notify_user_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the notify tool for one instance/agent.

    ari-voice (2026-10-25) — the tool resolves the session's bound chat
    source through the manager's ``_instance_repository`` +
    ``_source_repository`` + ``source_registry``, writes its audit/budget
    rows through the manager's ``engine``, and reads its knobs through
    ``config.notify_user``. The factory itself ALWAYS constructs (the
    tool refuses cleanly when a handle is missing) — there is no
    service-presence wiring check here, unlike the sibling
    ``*_if_available`` factories.

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``notify-user`` PRIVILEGED category (entry #16) — granted via
    the explicit ``tools.allow: ["notify-user"]`` entry in
    ``agents/ari/meta.json`` and NOWHERE else (ari-for-ari). The
    privileged category is NOT sufficient on its own — a literal tool
    name in an allow list bypasses the category gate — so the tool body
    ALSO carries its own ``agent_id == "ari"`` gate. Both gates are
    required.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    return create_notify_user_tools(
        manager,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_prompt_assent_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the conversational-approval tool for one instance/agent.

    prompt-assent (2026-11-10) — the tool resolves the factor-2
    user-origin window + the triggering message row through the
    manager, the pending-item row through the manager's
    ``_prompt_version_repo`` and the token store through the manager's
    engine. The factory itself ALWAYS constructs (the tool refuses
    cleanly when a handle is missing) — there is no service-presence
    wiring check here, unlike the sibling ``*_if_available`` factories.

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``prompt-assent`` PRIVILEGED category (entry #21) — granted
    via the explicit ``tools.allow: ["prompt-assent"]`` entry in
    ``agents/ari/meta.json`` and NOWHERE else (ari-exactly). The
    privileged category is NOT sufficient on its own — a literal tool
    name in an allow list bypasses the category gate — so the tool body
    ALSO carries its own ``agent_id == "ari"`` gate. Both gates are
    required.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    return create_prompt_assent_tools(
        manager,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_guidelines_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the read-only guidelines tools for one instance/agent.

    guideline-read-tool lane (2026-11-13) — the tools read the
    release payload directory resolved at CALL time (frozen fork:
    ``<exe-dir>/guidelines`` = ``releases/<v>/guidelines/``; dev: the
    repo ``docs/guidelines``). The factory itself ALWAYS constructs
    (the tools refuse cleanly with the typed
    ``guidelines-payload-unavailable`` envelope when the payload is
    absent) — there is no service-presence wiring check here, unlike
    the sibling ``*_if_available`` factories; a release predating the
    guidelines payload boots and registers cleanly (adjudication
    Q1(d)).

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``guidelines`` PRIVILEGED category (entry #22) — granted
    via the explicit ``tools.allow: ["guidelines"]`` entries in
    agents/ari + agents/leader + agents/devops + agents/sonic-leader
    meta.json and NOWHERE else (the FIRST privileged grant to a sonic
    agent: sonic-leader, ruling 2026-11-13). The privileged category
    is NOT sufficient on its own — a literal tool name in an allow
    list bypasses the category gate — so every tool body ALSO carries
    its own ``GUIDELINES_AUTHORIZED_AGENTS`` gate. Both gates are
    required.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    return create_guidelines_tools(
        manager,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_room_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the five agent group-chat room tools for one instance/agent.

    Agent group chat Phase 2 / P5 (2026-11-16, user-ratified design).
    The tools are ``room_create`` / ``room_post`` / ``room_read`` /
    ``room_task_decision`` / ``room_close`` (``daemon/tools/room.py``).

    The factory ALWAYS constructs all five: the room service's
    presence is checked at CALL time (the notify-user / guidelines
    posture), so a daemon without the room substrate registers cleanly
    and refuses with the typed ``room-service-unavailable`` envelope at
    call time — registration is SERVICE-STATE-INDEPENDENT.

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``room`` PRIVILEGED category (entry #23) — granted via the
    explicit ``tools.allow: ["room"]`` entries and NOWHERE else. The
    privileged category is NOT sufficient on its own — a literal tool
    name in an allow list bypasses the category gate — so every tool
    body ALSO carries its own MEMBERSHIP gate (fail-closed, before any
    write). Both gates are required.

    Membership is granted AT SPAWN (the ``join_room`` spawn
    parameter), so the membership row exists before the child's tools
    are built — the in-body gate is satisfiable from the first turn and
    no mid-life tool mutation is needed.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    return create_room_tools(
        manager,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


def create_mcp_rpc_tools_if_available(manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None) -> list:
    """Create the four remote-hands tools when the gateway service is
    mounted on the manager.

    remote-hands center gateway (2026-10-22) — the tools wrap the shared
    ``daemon.services.mcps_gateway`` package, which the manager mounts as
    the ``mcps_gateway_service`` property. Same wiring-check posture as the
    sibling ``*_if_available`` factories: when the manager is a test
    double without the property, this returns an EMPTY tool list instead
    of raising.

    Per-agent visibility is scoped afterwards by ``_apply_tool_filter``
    via the ``mcp_rpc`` PRIVILEGED category (entry #15) — granted via an
    explicit ``tools.allow: ["mcp_rpc"]`` entry in ``agents/ari/meta.json``
    and ``agents/leader/meta.json`` and NOWHERE else. The privileged
    category is NOT sufficient on its own — a literal tool name in an
    allow list bypasses the category gate — so every tool body ALSO
    carries its own ``agent_id in {"ari", "leader"}`` gate. Both gates are
    required.

    Decorator-only registration is SILENTLY INVISIBLE — the extend of
    this factory's return list inside ``create_instance_tools`` is the
    third step of the three-step registration seam (decorator + registry
    entry + construction).
    """
    gateway_service = getattr(manager, "mcps_gateway_service", None)
    if gateway_service is None:
        return []
    from .mcp_rpc_tools import create_mcp_rpc_tools

    return create_mcp_rpc_tools(
        gateway_service,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )


# ── P2 room join (agent group chat, D-S3) — tool-layer helpers ────────────


async def _prepare_room_join(
    manager,
    current_instance_id: str,
    join_room: str,
    member_name: str | None,
    instance_name: str | None,
    agent_id: str,
) -> RoomJoinSpec:
    """Validate admission + run the naming cascade → :class:`RoomJoinSpec`.

    Ordering (fail-closed BEFORE any row exists):

    1. Resolve the joiner's tree root. The CHILD being spawned does
       not exist yet — its tree root is by definition the spawning
       caller's root (child.parent_id = caller), so the caller's
       ``get_tree_root_id`` IS the child's future tree root. A None
       root (caller row unresolvable) fails CLOSED at the cross-tree
       conjunct.
    2. ``_validate_room_join`` — the pinned 5-conjunct predicate; one
       distinct typed :class:`RoomJoinError` subclass per failure;
       nothing has been written on a refusal.
    3. Naming cascade tiers 1-3 (D-S3): parent-provided (sanitized) →
       quick-model inline (bounded 3.0s — the ONE sanctioned
       spawn-blocking naming wait) → agent-id fallback (instant).
       Failures NEVER block the spawn. Tier 4 (collision suffix)
       happens at registration inside the spawn transaction, under
       the room lock.

    The tier-2 wait runs OFF the room lock (lock is taken afterwards,
    around the spawn call itself) so a slow model cannot serialize
    unrelated same-room membership writes.
    """
    room_service = manager._room_chat_service
    tree_root = await asyncio.to_thread(
        manager._instance_repository.get_tree_root_id, current_instance_id
    )
    await room_service.validate_room_join(
        room_id=join_room, joiner_tree_root=tree_root, agent_id=agent_id
    )
    base_name, tier = await manager._room_naming_service.resolve_base_name(
        provided=member_name,
        agent_id=agent_id,
        instance_name=instance_name,
    )
    return RoomJoinSpec(
        room_id=join_room,
        base_name=base_name,
        role=ROLE_CHILD,
        agent_id=agent_id,
        tier=tier,
    )


def _format_room_join_refusal(exc: Exception) -> str:
    """Map each typed join refusal to its DISTINCT agent-readable text.

    All subclass texts are distinct (the P2 exit criterion's
    typed-error matrix) and carry the remediation hint.
    """
    head = "ERROR: spawn refused — room join rejected"
    if isinstance(exc, RoomJoinUnknownRoomError):
        return (
            f"{head}: unknown room (absent or purged). {exc} "
            f"HINT: check the room_id you were given; purged rooms do "
            f"not exist anymore (R2)."
        )
    if isinstance(exc, RoomJoinRoomStateError):
        return (
            f"{head}: room is not active. {exc} HINT: closed rooms "
            f"admit no new members."
        )
    if isinstance(exc, RoomJoinCrossTreeError):
        return (
            f"{head}: cross-tree join. {exc} HINT: rooms are scoped "
            f"to their creating instance's tree — spawn from a parent "
            f"in the same tree, or create a room in yours (room_create, "
            f"P5)."
        )
    if isinstance(exc, RoomJoinMemberCapError):
        return (
            f"{head}: member cap. {exc} HINT: reuse existing members "
            f"via send_message instead of spawning new ones."
        )
    if isinstance(exc, RoomJoinRoomCapError):
        return (
            f"{head}: tree room budget exhausted. {exc} HINT: close or "
            f"let idle rooms GC (purge) before opening new ones."
        )
    return f"{head}: {exc}"


def _format_member_name_collision_failure(exc: Exception) -> str:
    """The commit-time backstop text — DISTINCT by construction.

    ``MemberNameCollisionError`` rides the room-join handler (dual
    family: ``RoomError`` + ``RoomJoinError``) but is NOT an admission
    refusal: the 5-conjunct predicate PASSED and the collision fired
    mid-transaction at commit. The text therefore carries its own
    head — never the ``room join rejected`` admission head, never the
    generic ``Failed to spawn instance`` wrapper — and the exception
    message itself names the colliding member_name and the room.
    """
    return (
        "ERROR: spawn failed — room member name already taken "
        f"({exc}). HINT: the per-room name registry raced a "
        f"concurrent same-room spawn (the commit-time "
        f"UNIQUE(room_id, member_name) backstop caught it); retry the "
        f"spawn with a different member_name — tier-4 suffixing "
        f"normally prevents this."
    )


def _room_join_result_line(spec, final_member_name: str | None) -> str:
    """The spawn-result room line — the final name at EVERY tier.

    The ruling: the final name is RETURNED IN THE SPAWN TOOLCALL
    RESULT — no silent naming, ever. Tier-4 suffixing is visible when
    the final name differs from the cascade base.
    """
    suffix_note = ""
    if final_member_name and final_member_name != spec.base_name:
        suffix_note = " (tier 4 suffix)"
    tier_label = {
        TIER_PARENT_PROVIDED: "tier 1 parent-provided",
        TIER_QUICK_MODEL: "tier 2 quick-model",
        TIER_AGENT_FALLBACK: "tier 3 agent-fallback",
    }.get(spec.tier, spec.tier)
    return (
        f"room join: room={spec.room_id} "
        f"member_name='{final_member_name or spec.base_name}' "
        f"(naming: {tier_label}{suffix_note})"
    )


class SpawnInstanceInput(BaseModel):
    """Input model for spawn_instance tool."""

    agent_id: Annotated[str, Field(
        description="Agent ID (e.g., 'developer', 'leader')"
    )]

    project_id: Annotated[str | None, Field(
        default=None,
        description="Optional project ID for context injection. Pass None or 'null' if no project context is needed."
    )] = None

    instance_name: Annotated[str | None, Field(
        default=None,
        description="Optional short name for the instance (e.g., 'create-feature-a', 'fix-bug-b'). Used in completion reports."
    )] = None

    model: Annotated[str | None, Field(
        default=None,
        description=(
            "Optional LLM model to use for this instance. If provided AND in the "
            "allowed models list (config.llm.allowed_models), it overrides the "
            "default model with HIGHEST priority — overriding meta.json's "
            "llm_model and the env OPENAI_MODEL. If the list is non-empty and "
            "this model is NOT in it, the override is silently ignored and the "
            "default model is used."
        ),
    )] = None

    # Feature #1 (spawn-time intelligence override). Tier-literal opt-in
    # to the configured high-intelligence model (default "agentic";
    # operator-overridable via ``SPAWN_INTELLIGENCE_TIER_HIGH_MODEL``).
    # ASYMMETRY: this param raises ``ValueError`` if the resolved model
    # is not in ``allowed_models`` (the legacy ``model=`` param silently
    # falls back to default in the same situation). When both are passed,
    # ``model_tier`` wins (loud supersede — visible ``[NOTE]`` line in
    # the return string).
    model_tier: Annotated[Literal["high"] | None, Field(
        default=None,
        description=(
            "Optional opt-in to spawn the child with the configured "
            "high-intelligence model. Resolves to the deployment's "
            "high-tier model (default 'agentic'; override via "
            "SPAWN_INTELLIGENCE_TIER_HIGH_MODEL). If the resolved model "
            "is not in config.llm.allowed_models, spawn_instance raises "
            "ValueError. If None, the spawn proceeds via today's "
            "weighted-pool default (or the model= legacy override). "
            "Use this when re-spawning a child that is busy-slow on a "
            "low-tier model."
        ),
    )] = None

    # ── R18 auto-dispatch (moved from the removed spawn_hot_instance,
    # unify-spawn-tools 2026-10-05). task + auto_dispatch are
    # snapshot-INDEPENDENT: they apply to every spawn regardless of
    # the snapshot gate.
    task: Annotated[str | None, Field(
        default=None,
        description=(
            "Self-contained task description to auto-dispatch as the "
            "child's first turn (R18). When provided and "
            "auto_dispatch=True (default), the tool enqueues this task "
            "as the child's first message — callers do NOT need a "
            "follow-up send_message. Omit (None) for the legacy "
            "two-step ritual (spawn, then send_message yourself). An "
            "explicitly empty/whitespace task is a loud no-op: nothing "
            "is enqueued and the result says the caller MUST send the "
            "first message."
        ),
    )] = None

    auto_dispatch: Annotated[bool, Field(
        default=True,
        description=(
            "Auto-dispatch the task as the child's first turn (R18). "
            "Default True: the tool enqueues task as the new "
            "instance's first message itself. Set False ONLY for "
            "manual control (batching multiple children behind a "
            "barrier, or the legacy two-step spawn_instance + "
            "send_message ritual). Only meaningful when task is "
            "non-empty; task absent ⇒ exactly the legacy two-step "
            "behavior."
        ),
    )] = True

    # ── P2 room join (agent group chat, D-S3 naming cascade) ──
    # join_room + member_name are snapshot-INDEPENDENT spawn-behavior
    # params: when join_room is set, the child is ADMITTED into the
    # room at spawn (typed fail-closed on every failed conjunct) and
    # the membership row + instance JSONB commit in ONE transaction.
    # The per-room purpose name follows the FULL NAMING CASCADE:
    # member_name (tier 1, parent-provided — preferred/expected) →
    # quick-model inline generation (tier 2, bounded 3.0s) →
    # agent-name fallback (tier 3, instant) → per-room numeric suffix
    # on collision (tier 4, under the room lock). The FINAL name is
    # ALWAYS returned in the toolcall result (no silent naming).
    join_room: Annotated[str | None, Field(
        default=None,
        description=(
            "Optional chatroom UUID to join at spawn (agent group "
            "chat). Admission is validated BEFORE any instance row is "
            "written — room must exist, be active, share the spawn "
            "tree root, and be under ROOM_MAX_MEMBERS (16 active; "
            "owner counts, LEFT rows free) with the tree under its "
            "active-room budget — every failure is a distinct typed "
            "refusal. The membership row + instance join metadata "
            "commit in ONE transaction; the child's final per-room "
            "name is returned in this tool's result."
        ),
    )] = None

    member_name: Annotated[str | None, Field(
        default=None,
        description=(
            "Optional parent-provided purpose name for the child in "
            "the joined room (naming-cascade tier 1 — the preferred "
            "form). Kebab-case normalized (e.g. 'capture', "
            "'log-analyzer'). Omitted → inline quick-model generation "
            "(tier 2, bounded 3s) → agent-name fallback (tier 3). An "
            "in-room collision is resolved by a per-room numeric "
            "suffix under the room lock (tier 4). The FINAL name is "
            "always returned in the spawn result — never silent."
        ),
    )] = None

    # ── Snapshot warm-start steering (unify-spawn-tools 2026-10-05).
    # Only consulted when the TARGET agent's resolved meta has
    # ``snapshot_enabled: true`` — otherwise ignored with a single
    # informational line (plain cold spawn, fail-closed).
    snapshot_id: Annotated[str | None, Field(
        default=None,
        description=(
            "Explicit snapshot to warm-start from — verified "
            "(exists, project match, status active, staleness) and a "
            "failed verification falls back to a cold spawn with a "
            "warning (never an error). Omit to let the tool search "
            "for the best active match itself (requires task for the "
            "search query; the automatic search resolves to the "
            "TARGET version's own snapshot space — vsss). Only "
            "consulted when the TARGET agent has "
            '"snapshot_enabled": true in its meta.json — otherwise '
            "ignored with an informational line."
        ),
    )] = None

    tags: Annotated[list[str], Field(
        description=(
            "Optional R8 `dim:value` tags steering the internal "
            "snapshot search when snapshot_id is omitted (the search "
            "is scoped to the TARGET version's own snapshot space — "
            "vsss). Only consulted when the TARGET agent has "
            '"snapshot_enabled": true in its meta.json.'
        ),
    )] = []

    verify: Annotated[Literal["metadata", "git"], Field(
        default="metadata",
        description=(
            "Snapshot staleness check depth. 'metadata' (default): "
            "age + runtime version + post-capture advance — no "
            "subprocess. 'git': additionally counts how far the repo "
            "diverged since the snapshot's recorded commit (opt-in; "
            "requires the snapshot to carry a repo path + sha)."
        ),
    )] = "metadata"

    allow_cross_project: Annotated[bool, Field(
        default=False,
        description=(
            "D8/Wave 2b handoff — explicit cross-project override. "
            "Default False (fail-closed): a snapshot from a different "
            "project than the caller's triggers a verify-fail cold "
            "fallback with a warning, preventing cross-project digest "
            "leakage through a shared leader. Set True to consume a "
            "cross-project snapshot anyway — staleness is still "
            "computed; the citation line notes the cross-project "
            "origin. Only meaningful when snapshot_id is supplied; "
            "internal-search results are always project-scoped (D8 "
            "permanent)."
        ),
    )] = False

    @model_validator(mode='after')
    def validate_params(self):
        """Require agent_id."""
        if not self.agent_id:
            raise ValueError('agent_id is required')
        return self


# ── User-facing root predicate (gates the ``ask_questions`` registration) ──
#
# A "user-facing root" is an instance that is BOTH a ROOT (no parent) AND
# bound to a real chat surface — i.e. an instance a human can actually
# answer a question:
#
#   USER_FACING_ROOT := (parent_id IS NULL OR parent_id == "")
#                        AND (source_type IN CHAT_SOURCE_TYPES_FOR_ROOT)
#
# CHAT-SOURCE TAXONOMY — IMPORTED, NOT RE-DECLARED; see the import
# block above (rationale + drift pin: TestChatSourceTaxonomyPins).
#
# ``whatsapp`` is kept for FORWARD-COMPAT: no whatsapp adapter exists yet
# (see the asymmetry recorded at ``daemon/tools/upgrade_journal.py:3337``),
# so a whatsapp root passes this predicate and receives the tool, but it
# gets no platform prompt section (no adapter to render one).
CHAT_SOURCE_TYPES_FOR_ROOT: frozenset[str] = frozenset(CHAT_SOURCE_TYPES)


def _is_user_facing_root(
    *, parent_id: str | None, source_type: str | None
) -> bool:
    """True only for a user-facing root instance.

    Fail-closed on BOTH halves:

    * a non-root (any non-empty ``parent_id``) is never a user-facing root,
      even if it carries a chat ``source_type``;
    * a missing or unknown ``source_type`` is never a user-facing root.

    Both values are THREADED IN by the caller and are never read from the
    DB at registration time: at spawn time the instance row has not been
    INSERTed yet, so a row read here would return ``None`` and would strip
    the tool from every freshly spawned chat root. Same reasoning as
    ``append_platform_context`` (``daemon/services/instance_lifecycle.py``).
    """
    if parent_id is not None and parent_id != "":
        return False
    # M1 — DIAGNOSTICS for the fail-closed hide. A root-candidate that
    # clears the parent leg but fails the source leg is byte-identical to
    # a forgotten ``source_type=`` thread (the failure mode this
    # commission repaired twice), so the debug line names the shape
    # explicitly. Child spawns short-circuit on the parent leg above, so
    # the noise stays bounded to root candidates.
    if not isinstance(source_type, str) or source_type not in CHAT_SOURCE_TYPES_FOR_ROOT:
        logger.debug(
            "ask_questions hidden: root-candidate with source_type=%r", source_type
        )
    # L13 — fail CLOSED on a non-``str`` ``source_type`` instead of
    # raising ``TypeError`` at the frozenset membership check.
    return isinstance(source_type, str) and source_type in CHAT_SOURCE_TYPES_FOR_ROOT


def create_instance_tools(
    manager: "InstanceManager",
    current_instance_id: str,
    agent_id: str = "",
    version_tag: str | None = None,
    *,
    parent_id: str | None = None,
    source_type: str | None = None,
) -> list[BaseTool]:
    """Create tools with injected manager reference.
    
    Args:
        manager: The InstanceManager instance to use for operations
        current_instance_id: The ID of the current instance (used as parent for spawned instances)
        agent_id: The agent identifier (e.g., "developer").
        version_tag: Optional agent version tag (e.g., ``"v2"``) used to resolve
            the versioned tool filter (``tools.allow`` / ``tools.deny``). When
            ``None``, falls back to the base resolved agent meta. Threaded from
            ``spawn_instance`` / ``_restore_instance`` so versioned agents see
            the correct allow/deny list (C1 fix — base/v1 was being applied to
            v2 instances).
        parent_id: Keyword-only. The parent instance ID of THIS instance
            (``None`` / ``""`` for a root). Threaded in by the caller.
        source_type: Keyword-only. The chat platform this instance is bound
            to (``"discord"`` / ``"slack"`` / ``"telegram"`` / ``"whatsapp"``),
            or ``None``. Threaded in by the caller.

            Both values feed the USER-FACING ROOT predicate that gates the
            ``ask_questions`` tool registration (see ``_is_user_facing_root``).
            They are KEYWORD-ONLY so that no existing caller can pass them
            positionally and every existing call site stays valid.
    
    Returns:
        List of tool functions
    """
    
    logger = logging.getLogger(__name__)
    
    # Create a closure to get the current instance's project workdir
    def get_current_workdir() -> str | None:
        return _get_project_workdir(manager, current_instance_id)

    def get_current_instance_id() -> str | None:
        return current_instance_id

    # Capture the caller's agent_id from the outer ``create_instance_tools``
    # scope. The ``spawn_instance`` tool's parameter is named ``agent_id``
    # too (it shadows the outer var), so we pin the caller's id here under
    # a distinct name for the team_members authorization check.
    caller_agent_id: str = agent_id or ""

    # B3 (Phase-1 plan §6 B3, row 17b): the read-scope binding. The
    # calling agent's IDENTITY is what makes the agent's declared
    # ``read_scope`` readable at the enforcement site in
    # ``daemon/tools/filesystem.py``. Absent declaration ⇒ no scope ⇒
    # every other agent's read behavior is byte-identical to base.
    def get_current_caller_agent_id() -> str | None:
        return caller_agent_id or None

    # B3 fix round 1 (D1): the TRUSTED read anchor. It is the
    # daemon-resolved project workdir — the SAME directory the read
    # tool defaults to — and it is NEVER taken from the tool-call's
    # ``workdir`` ARGUMENT (that argument is agent-supplied; anchoring
    # the scope to it let the agent move its own boundary).
    def get_trusted_workdir() -> str | None:
        return _get_project_workdir(manager, current_instance_id)

    # Defensively capture the caller's version tag before defining closures.
    # This snapshot is a regression guard against future closure code that
    # might reassign ``version_tag`` locally; the distinct name remains bound
    # to the caller's tag regardless of any such closure-local reassignment.
    caller_version_tag: str | None = version_tag

    @register_tool_category("instance")
    @tool(args_schema=SpawnInstanceInput)
    async def spawn_instance(agent_id: Annotated[str, Field(description="Agent ID (e.g., 'developer', 'leader')")], project_id: Annotated[str | None, Field(default=None, description="Optional project ID for context injection. Pass None or 'null' if no project context is needed.")] = None, instance_name: Annotated[str | None, Field(default=None, description="Optional short name for the instance (e.g., 'create-feature-a', 'fix-bug-b').")] = None, model: Annotated[str | None, Field(default=None, description="Optional LLM model override for this instance (highest priority — overrides meta.json and env). If provided but not in config.llm.allowed_models, silently falls back to default.")] = None, model_tier: Annotated[Literal["high"] | None, Field(default=None, description="Opt-in: spawn child with high-intelligence model (see SpawnInstanceInput.model_tier for full semantics). When set, raises ValueError if the resolved model is not in allowed_models. Use ONLY when you specifically want the configured high-tier model.")] = None, task: Annotated[str | None, Field(default=None, description="Self-contained task to auto-dispatch as the child's first turn (R18). With auto_dispatch=True (default) no follow-up send_message is needed. Omit for the legacy two-step ritual.")] = None, auto_dispatch: Annotated[bool, Field(default=True, description="Auto-enqueue task as the child's first turn (R18). Only meaningful when task is non-empty; task absent = legacy two-step behavior.")] = True, join_room: Annotated[str | None, Field(default=None, description="Optional chatroom UUID to join at spawn (agent group chat). Admission validated BEFORE any row is written; membership + instance join metadata commit in ONE transaction; the final per-room name is returned in the result.")] = None, member_name: Annotated[str | None, Field(default=None, description="Optional parent-provided purpose name in the joined room (naming-cascade tier 1, preferred). Omitted → quick-model generation (tier 2, bounded 3s) → agent-name fallback (tier 3); in-room collisions get a numeric suffix (tier 4). Final name always returned.")] = None, snapshot_id: Annotated[str | None, Field(default=None, description="Explicit snapshot to warm-start from; omit to search. Verify-fail falls back to cold + warning. Only consulted when the TARGET agent has snapshot_enabled: true.")] = None, tags: Annotated[list[str], Field(description="Optional R8 tags steering the internal snapshot search when snapshot_id is omitted. Only consulted when the TARGET agent has snapshot_enabled: true.")] = [], verify: Annotated[Literal["metadata", "git"], Field(default="metadata", description="Snapshot staleness depth: 'metadata' (default) or 'git' repo-divergence anchor.")] = "metadata", allow_cross_project: Annotated[bool, Field(default=False, description="D8 handoff: explicit cross-project snapshot consume override. False (default) = mismatch is a verify-fail cold fallback.")] = False) -> str:
        """Spawn a new agent instance and return its instance_id (first line).

        Pass ``task`` with ``auto_dispatch=True`` (default) to enqueue the child's
        first turn inside this tool — do NOT send_message again. Otherwise call
        send_message(instance_id, message) after spawning. Snapshot warm-start
        (target agents with snapshot_enabled): pass snapshot_id / tags / verify /
        allow_cross_project; a miss degrades to a cold spawn. Room join via
        join_room + optional member_name. Full contract: tool_help('spawn_instance').
        """
        # ─── Authorization gate (BEFORE any DB transaction) ───────────────
        # The caller agent (the instance invoking this tool) is the closure
        # variable ``caller_agent_id``. Check that the requested
        # ``agent_id`` is in the caller's ``meta.json`` ``team_members`` list
        # before doing any work. Deny-by-default: missing/empty team_members
        # rejects all spawns. Both sides are canonicalized via the registry
        # to handle any future renames consistently.
        if not caller_agent_id:
            return (
                "ERROR: spawn_instance invoked without a caller agent_id. "
                "This is a wiring/configuration bug — the instance tools were "
                "created without an agent_id. Spawn is denied."
            )
        if not agent_id:
            return (
                "ERROR: agent_id is required to spawn_instance. "
                "Pass a non-empty agent_id (e.g. 'developer', 'leader')."
            )
        membership_error = _check_team_membership(caller_agent_id, agent_id, caller_version_tag)
        if membership_error is not None:
            return f"ERROR: {membership_error}"

        # ── S7 TOCTOU note (comment-only fix) ──────────────────────────────
        # The auth check above reads ``caller_agent_id``'s ``team_members``
        # from the live registry. After this check passes, the only await
        # before spawn is ``_resolve_default_version_tag`` (a synchronous
        # DB read in a worker thread) and the parent-instance project-id
        # fetch. Theoretically a mid-flight registry reload could change
        # the caller's team_members — granting a previously-denied spawn
        # access during this narrow window.
        #
        # Accepted risk: registry reloads are rare admin-level operations;
        # the window is bounded by two short awaits (typically <100ms total);
        # and every spawn path re-checks auth at spawn time inside
        # ``_check_team_membership`` so admin changes apply on the very
        # next spawn. Threading a snapshot through manager/lifecycle adds
        # plumbing + regression risk for a marginal defensive gain; we
        # accept the narrow window instead. See ``spawn_councilor`` for the
        # same rationale.

        # ─── Feature #1 — spawn-time intelligence override resolver block ──
        # Sits AFTER the auth gate and BEFORE the ``try:`` immediately
        # below this block (B2 plan ordering — load-bearing). The block
        # is a config-only read
        # (``manager.config.llm.allowed_models`` + the pure
        # ``_resolve_intelligence_tier`` resolver; no DB, no project/version
        # dependency), so there is NO ordering hazard with the project-id
        # inheritance or the ``_resolve_default_version_tag`` await that
        # happen inside the try. Placing it INSIDE the try is FORBIDDEN:
        # the ``except ValueError`` that follows that ``try:`` — and the
        # catch-all ``except Exception`` after it — convert any raise
        # into soft ``ERROR: ...`` return strings — defeating the
        # owner-FIXED loud semantics (D2) and making Pin H unpassable.
        #
        # ASYMMETRY: ``model_tier`` is a *tier-capability* expression
        # (parent wants the configured high-intelligence model), NOT a
        # *model-name* expression (``model=`` is that). When the tier's
        # resolved model is not in the allowlist, the parent MUST KNOW
        # — silent fallback would defeat the parent's intent (they asked
        # for "high" because the task is hard; a default-model spawn is
        # exactly what they were trying to avoid).
        effective_model: str | None = model  # legacy path: pass-through
        note_supersede: str = ""
        tier_visibility_line: str = ""
        if model_tier is not None:
            allowed_models_cfg = tuple(
                getattr(manager.config.llm, "allowed_models", None) or ()
            )
            configured_model = getattr(
                manager.config.llm,
                "spawn_intelligence_tier_high_model",
                _SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT,  # single-source (M5)
            )
            resolved, err = _resolve_intelligence_tier(
                model_tier,
                allowed_models=allowed_models_cfg,
                configured_model=configured_model,
            )
            if err is not None:
                if err.startswith("ERROR:"):
                    raise ValueError(err[len("ERROR:"):].strip() or "unknown tier")
                # WARN → loud ValueError, A2 verbatim text from
                # architecture-recommendation.md §2.1.
                raise ValueError(
                    f"spawn_instance(model_tier='{model_tier}') resolved to model "
                    f"'{resolved}' (from env SPAWN_INTELLIGENCE_TIER_HIGH_MODEL), "
                    f"but '{resolved}' is NOT in allowed_models: "
                    f"{list(allowed_models_cfg)}. No fallback — add '{resolved}' "
                    f"to allowed_models and restart, set "
                    f"SPAWN_INTELLIGENCE_TIER_HIGH_MODEL to one of "
                    f"{list(allowed_models_cfg)}, or retry with "
                    f"model='<one-of-{list(allowed_models_cfg)}>' for the legacy "
                    f"silent-fallback path."
                )
            # Success path — W7 canonical-name normalization against
            # the allowlist (mirrors the canonical-name normalization
            # block in the ``spawn_councilor`` body — same
            # case-insensitive lookup against ``allowed_models``).
            canonical_resolved = next(
                (m for m in allowed_models_cfg if m.lower() == resolved.lower()),
                resolved,
            )
            effective_model = canonical_resolved
            # Both-params precedence (A5; R-A5): ``model_tier`` WINS,
            # ``model=`` is superseded LOUDLY (visible ``[NOTE]`` line,
            # not silent-ignore, not strict-ValueError). D12 owner-ratified.
            if model is not None:
                note_supersede = (
                    f"[NOTE] model={model!r} superseded by "
                    f"model_tier='{model_tier}' (using {effective_model})"
                )
            # W3 visibility line — appended on EVERY tier-path success so
            # the parent SEE what model the child actually got.
            tier_visibility_line = (
                f"model='{effective_model}' (model_tier='{model_tier}')"
            )

        try:
            # Auto-inherit project_id from parent if not explicitly provided
            if project_id is None:
                project_id = _get_instance_project_id(manager, current_instance_id)
                project_id = normalize_project_id(project_id)

            # Resolve per-project default version (mirrors the frontend
            # client-side resolution). The spawn_instance TOOL does not
            # expose version_tag (per UX decision); instead it always
            # uses the user-configured default, falling back to base.
            # W1: helper is async (DB read runs in a worker thread);
            # W2: registry validates the configured tag so a stale
            # default (e.g. ``"v99"`` retagged/renamed) falls back to
            # base instead of hard-failing the spawn.
            from ..registry import compose_agent_space_key, get_registry
            registry = get_registry()
            version_tag = await _resolve_default_version_tag(
                manager._project_repository, agent_id, registry
            )
            # vsss (version-scoped snapshot spaces): compose the
            # canonical space key from the spawn target's RESOLVED
            # versioned identity — the same tag this spawn will start
            # the child with — so developer and developer[v2] search
            # DIFFERENT snapshot spaces. One derivation for all seams
            # (registry.compose_agent_space_key); never the meta.json
            # 'version' field.
            snapshot_space_key = compose_agent_space_key(
                agent_id, version_tag
            )

            # ── unify-spawn-tools (2026-10-05): TARGET-agent snapshot
            # gate. Warm-start consumption rides this tool and is
            # enabled per TARGET agent via ``"snapshot_enabled": true``
            # in its meta.json. The consult uses the versioned
            # resolution (the same tag this spawn will start the child
            # with) so developer[v2]-style variants gate on THEIR
            # flag. Gate OFF ⇒ NO snapshot work at all: no search, no
            # repo reads, no snapshot output — exactly the
            # pre-unification plain cold spawn. vsss: the internal
            # search resolves per-version snapshot spaces keyed by
            # ``snapshot_space_key`` (the same resolved identity);
            # NULL/unattributed rows never match the automatic path.
            snapshot_gate_on = _target_snapshot_enabled(agent_id, version_tag)
            resolution: SpawnSnapshotResolution | None = None
            steering_note = ""
            if snapshot_gate_on:
                # D8 scoping: snapshot resolution scopes on the
                # CALLER's project (auto-inherit) — identical to the
                # removed spawn_hot_instance.
                caller_project = _caller_project_id(
                    manager, current_instance_id
                )
                resolution = await resolve_spawn_snapshot(
                    manager,
                    task=task,
                    snapshot_id=snapshot_id,
                    tags=tags,
                    verify=verify,
                    allow_cross_project=allow_cross_project,
                    caller_project_id=caller_project,
                    agent_space_key=snapshot_space_key,
                )
            elif snapshot_id or tags:
                # Steering params passed to a non-snapshot target —
                # ONE informational line, then a plain cold spawn
                # (fail-closed, never an error).
                steering_note = SNAPSHOT_STEERING_IGNORED_LINE

            # MCP preload (designer OD-lane fix, 2026-10-06): pre-generate
            # the child UUID and populate the MCP tool cache BEFORE the
            # sync spawn. The sync facade ``manager.spawn_instance`` cannot
            # preload itself (the preload seams are async); every healthy
            # lane routes through ``spawn_instance_with_mcp``, which awaits
            # ``ensure_mcp_preloaded`` first — this tool lane was the one
            # bypass, leaving leader-dispatched MCP-dependent children
            # (designer/planner) with zero bound mcp_* tools. Best-effort
            # and bounded: ``ensure_mcp_preloaded`` never raises and the
            # lazy preload opens no connections. Fresh UUID ⇒ empty cache
            # ⇒ exactly one preload write; return contract unchanged (the
            # (instance_id, validated_model_override) tuple is preserved).
            child_uuid = str(uuid.uuid4())
            await manager.ensure_mcp_preloaded(
                child_uuid,
                agent_id=agent_id,
                version_tag=version_tag,
            )
            # ── P2 room join (agent group chat, D-S3) ── admission +
            # naming cascade BEFORE the spawn (fail-closed: a refusal
            # leaves NO instance row). The room lock is taken AROUND
            # the sync spawn call so the tier-4 suffix registry's
            # read→insert (inside the spawn transaction) cannot
            # interleave with a concurrent same-room join; the
            # UNIQUE(room_id, member_name) backstop remains the DB
            # belt. The legacy (no join_room) path is byte-identical.
            room_join_spec = None
            if join_room is not None and not join_room.strip():
                # Malformed join request: an EMPTY/blank join_room is
                # NOT a silent spawn-without-join (the truthy check
                # conflated None and "") — typed fail-closed refusal
                # naming the problem (D-S3 fail-closed posture).
                raise RoomJoinError(
                    "malformed join_room: empty or blank value "
                    f"({join_room!r}) — pass a chatroom UUID or omit "
                    "the parameter entirely"
                )
            if join_room:
                room_join_spec = await _prepare_room_join(
                    manager,
                    current_instance_id=current_instance_id,
                    join_room=join_room,
                    member_name=member_name,
                    instance_name=instance_name,
                    agent_id=agent_id,
                )
            spawn_kwargs = dict(
                agent_id=agent_id,
                instance_id=child_uuid,
                parent_id=current_instance_id,
                project_id=project_id,
                instance_name=instance_name,
                model=effective_model,
                version_tag=version_tag,
            )
            if room_join_spec is not None:
                room_lock = await manager._room_chat_service.get_room_lock(
                    room_join_spec.room_id
                )
                async with room_lock:
                    new_instance_id, validated_model_override = await manager.spawn_instance_async(
                        **spawn_kwargs,
                        room_join=room_join_spec,
                        dispatch_intent=build_intent(
                            "spawn-brief", "spawn-tool", current_instance_id,
                            key_for_spawn(str(current_instance_id), str(child_uuid)), 3600,
                        ),
                    )
            else:
                new_instance_id, validated_model_override = await manager.spawn_instance_async(
                    **spawn_kwargs,
                    dispatch_intent=build_intent(
                        "spawn-brief", "spawn-tool", current_instance_id,
                        key_for_spawn(str(current_instance_id), str(child_uuid)), 3600,
                    ),
                )
            room_join_line = ""
            if room_join_spec is not None:
                # Read back the committed membership row for the FINAL
                # (tier-4-suffixed) name — the one-tx contract means it
                # is already durable when the spawn call returns.
                member_row = await manager._room_chat_service.get_member(
                    room_join_spec.room_id, new_instance_id
                )
                room_join_line = _room_join_result_line(
                    room_join_spec,
                    member_row.get("member_name") if member_row else None,
                )
            # Surface a silent-fallback notice (Fix 2 / security review):
            # if the caller supplied a model that's not in
            # ``config.llm.allowed_models``, the spawn service silently
            # fell back to the default model. The calling agent needs to
            # know its requested model was rejected (cost, latency, and
            # capability differ across models). We use the SAME validated
            # value returned by ``spawn_instance`` (no second
            # ``_resolve_model_override`` call) — closes the TOCTOU window
            # where a mid-flight ``allowed_models`` mutation could yield
            # a different notice than the model actually applied. The
            # notice is ``None`` when no caller model was supplied, or
            # when the model is in the allow-list — preserving the
            # success-only path.
            #
            # Feature #1 (W3, Phase 2 task 4e item 4): on the tier path,
            # the legacy fallback notice is SUPPRESSED — the tier-resolved
            # model is canonical + validated by the resolver block, so an
            # invalid superseded ``model=`` cannot emit a misleading
            # fallback notice (Pin AA). Suppression gated on
            # ``model_tier is not None``.
            fallback_notice = ""
            if model_tier is None:
                fallback_notice = manager._lifecycle_service._format_model_fallback_notice(
                    model, validated_model_override
                )
            # Governor Recursion Guard / Section 4 observability (2026-08-30):
            # include child counts so the caller knows how close the parent
            # is to the max_children_per_instance ceiling. The format is
            # ``Child N of <limit>`` — N is the post-spawn count (so a
            # caller immediately after a 1st child sees ``Child 1 of 50``);
            # ``<limit>`` is the configured cap. Root spawns (no parent)
            # skip the count — there's no cap context.
            child_count, limit = _child_cap_status(manager, current_instance_id)
            child_count_line = (
                f"\nChild {child_count} of {limit}"
                if child_count is not None
                else ""
            )
            # ── R6b warm-path stamp + R16 counter (BEFORE any
            # enqueue). The digest MUST be stamped before the R18
            # auto-dispatch enqueue so ``assemble_context_messages``
            # sees it on turn 1. A stamp failure downgrades
            # warm → cold inside the resolution (surface via the
            # citation line), never fails the spawn.
            if resolution is not None:
                resolution = await finalize_spawn_snapshot(
                    manager, resolution, new_instance_id=new_instance_id
                )
            # ── Ari Room auto-join (best-effort, Ari-only, non-fatal) ──
            # The ONE call shape (``auto_join_best_effort``): it
            # normalises the agent id once, NEVER raises, and LOGS the
            # returned line. The tool site keeps the returned line (the
            # result carries it).
            auto_join_line = ""
            try:
                from daemon.services.joined_room_context import (
                    auto_join_best_effort,
                )

                auto_join_line = await auto_join_best_effort(
                    manager, instance_id=new_instance_id, agent_id=agent_id
                ) or ""
            except Exception:
                auto_join_line = ""
            # ── R18 auto-dispatch (snapshot-INDEPENDENT — runs on
            # every spawn when task is given, gate on or off).
            dispatch_error: str | None = None
            if task is not None and auto_dispatch and task.strip():
                _, dispatch_error = await _auto_dispatch_first_turn(
                    manager,
                    instance_id=new_instance_id,
                    task=task,
                    caller_instance_id=current_instance_id,
                )
            # Feature #1 (W3) — composite return spec:
            #   (1) UUID prefix preserved byte-identical.
            #   (2) ``[NOTE]`` supersede line ONLY on both-params path (D12).
            #   (3) ``model='<resolved>' (model_tier='high')`` line on EVERY
            #       tier-path success.
            #   (4) unify-spawn-tools: the R18 dispatch tail rides the
            #       send_message instruction line (only when task was
            #       given); the ``[snapshot] …`` citation line (gate on)
            #       or the steering-ignored notice is the FINAL line.
            # Legacy/no-tier/no-task return stays byte-identical.
            dispatch_tail = _auto_dispatch_tail(
                auto_dispatch=auto_dispatch,
                task=task,
                instance_id=new_instance_id,
                dispatch_error=dispatch_error,
            )
            snapshot_line = ""
            if resolution is not None:
                snapshot_line = format_snapshot_citation(resolution)
            elif steering_note:
                snapshot_line = steering_note
            # unify-spawn-tools tidy pass (P2 #7): replace the 5-segment
            # f-string concat with a ``"\n".join(...)`` protocol so empty
            # optional tails NEVER glue two rendered segments together.
            # Each segment carries the exact byte shape from the
            # 2fa92fa8 (pre-tidy) contract:
            #
            #   * ``child_count_line`` is ``.lstrip("\n")``'d before
            #     joining so the rendered string has exactly ONE ``\n``
            #     before "Child N of …" (not the double ``\n`` a naive
            #     own-segment treatment would emit).
            #   * ``dispatch_tail`` starts with ``" — "`` and is glued
            #     inline to the send_message instruction segment (it
            #     was always on the same line in 2fa92fa8, never its
            #     own line — the join protocol would otherwise add a
            #     spurious newline before the tail).
            #   * The plain legacy path (gate-off, no task) still
            #     renders only the two header lines — byte-identical
            #     to the pre-tidy contract.
            #
            # ``join`` adds exactly one ``\n`` between segments so a
            # missing tail (dispatch=="" / snapshot=="" /
            # fallback_notice is None / …) leaves no separator gap to
            # splice.
            segments: tuple[str | None, ...] = (
                # Header — always rendered.
                f"Successfully spawned instance: {new_instance_id}",
                # ``child_count_line`` carries a leading ``\n`` when
                # non-empty; strip it so the join protocol controls
                # separators and the rendered string stays
                # byte-identical to 2fa92fa8.
                child_count_line.lstrip("\n") or None,
                # ``dispatch_tail`` glued inline so it stays on the
                # SAME line as the send_message instruction (matches
                # the 2fa92fa8 contract — the composite-return spec
                # comment above already states this).
                f"To communicate with this instance, use: "
                f'send_message(instance_id="{new_instance_id}", '
                f'message="your message here"){dispatch_tail}',
                # ``fallback_notice`` (when set) carries a leading
                # ``\n`` from ``_format_model_fallback_notice``;
                # strip it so the join protocol controls separators.
                fallback_notice.lstrip("\n") if fallback_notice else None,
                tier_visibility_line or None,
                note_supersede or None,
                # ``snapshot_line`` (when set) is either
                # ``format_snapshot_citation(...)`` (already
                # bracketed as a single line, no leading ``\n``) or
                # ``steering_note`` (already a single line).
                snapshot_line or None,
                # P2 room join — the FINAL per-room name at EVERY
                # naming tier (the ruling: no silent naming).
                room_join_line or None,
                # Ari Room auto-join line (at most one).
                auto_join_line or None,
            )
            return "\n".join(
                line for line in segments if line
            )
        except MemberNameCollisionError as e:
            # The commit-time UNIQUE(room_id, member_name) backstop
            # fired MID-TRANSACTION (admission already passed): the
            # failed commit rolls the WHOLE spawn back — instance row
            # and hierarchy row included, the one-tx contract — so no
            # partial spawn survives and a retry is clean. Matched
            # BEFORE RoomJoinError: the collision is dual-family and
            # must surface THIS text, not an admission-refusal one.
            return _format_member_name_collision_failure(e)
        except RoomJoinError as e:
            # P2 room join — every failed admission conjunct surfaces
            # as its OWN distinct refusal text (typed-error matrix).
            # Admission validation precedes the spawn transaction, so
            # NOTHING was written here — there is nothing to roll
            # back. (The commit-time backstop is the branch above.)
            return _format_room_join_refusal(e)
        except ValueError as e:
            # Return text guidance instead of raising - agent can self-correct
            error_msg = str(e)
            if "Agent not found" in error_msg:
                return (
                    f"ERROR: {error_msg}\n"
                    f"Available agents can be found using: list_agents()"
                )
            elif "not found" in error_msg.lower() and "project" in error_msg.lower():
                return (
                    f"ERROR: {error_msg}\n"
                    f"HINT: If you don't need a project context, pass project_id=None or project_id='null'"
                )
            elif "Max children" in error_msg:
                # Governor Recursion Guard / Section 4 (2026-08-30): named
                # remedy + computed N. ``Consider a different approach`` is
                # banished from spawn-family refusals — operators / agents
                # deserve actionable guidance.
                live_count, limit = _child_cap_status(manager, current_instance_id)
                n_text = f"{live_count}" if live_count is not None else "current"
                return (
                    f"ERROR: {error_msg}\n"
                    f"HINT: Parent {current_instance_id} already has {n_text} "
                    f"children. Do NOT spawn more. Reduce "
                    f"work, reuse existing children via send_message, or "
                    f"terminate stale children with terminate_instance()."
                )
            elif (
                "Spawn refused" in error_msg
                and "governor" in error_msg.lower()
            ):
                # Governor Recursion Guard (2026-08-30): preserve the
                # multi-line chain walk + corrective HINT intact. The
                # lifecycle guard already carries the HINT in its message;
                # we re-emit it as the tool ERROR string without mangling.
                return f"ERROR: {error_msg}"
            else:
                return f"ERROR: {error_msg}"
        except Exception as e:
            return f"ERROR: Failed to spawn instance: {str(e)}"
    spawn_instance._full_doc_ = """\
Spawn a new agent instance and return its instance_id.

IMPORTANT: After spawning, you MUST use send_message(instance_id, message)
to communicate with the new instance. The spawned instance will not do anything
until you send it a message. (Exception: when you pass ``task`` with the
default ``auto_dispatch=True``, the task is enqueued as the child's first
turn automatically — do NOT send it again.)

Snapshot warm start (unify-spawn-tools, canonical contract — every
prompt surface cites THIS paragraph; do not re-state it elsewhere):
when the TARGET agent is enabled for snapshot warm-starts (today:
tester + developer[v2]), you may pass ``snapshot_id``/``tags``/
``verify``/``allow_cross_project`` to warm-start the child from a
matching snapshot; any miss / expiry / verify-failure degrades to
a plain cold spawn and the result carries a ``[snapshot] started:
warm|cold — …`` citation line to cite in your report. vsss
(version-scoped snapshot spaces): the automatic search resolves
to the TARGET VERSION's OWN space (keyed by the registry
composite identity, e.g. ``developer[v2]``) — versions never
consume each other's snapshots; version-unattributable rows
match no version's automatic warm-start, while an explicit
``snapshot_id`` is still honored across spaces.

Two-outcome precision for the return contract:

* gate OFF, NO ``snapshot_id``/``tags`` passed ⇒ NO
  ``[snapshot] started:`` line is appended at all (plain
  legacy cold spawn — exactly the pre-unification contract).
* gate OFF, ``snapshot_id``/``tags`` passed ⇒ exactly ONE
  informational line (``[snapshot] ignored: …``) and the
  spawn stays a plain cold spawn (steering is silently
  dropped, never an error).
* gate ON, warm/cold ⇒ the ``[snapshot] started: warm|cold —
  …`` citation line is appended (warm = snapshot id + age +
  tags; cold = ``searched``/``reason``).
* auth/membership denials ⇒ plain ``ERROR: ...`` string (no
  citation line — the spawn never happened).

The R18 auto-dispatch tail semantics (``auto-dispatched as
first turn`` on success; ``auto-dispatch SKIPPED: task was
empty`` when the task was whitespace; ``auto_dispatch=False:
caller MUST call send_message(...)`` on the legacy ritual;
``auto-dispatch ERROR: ...`` on enqueue failure) are
documented in the per-tool ``_auto_dispatch_tail`` helper
alongside this docstring — the prompt surfaces link here for
the canonical statement of the citation / tail contract.

Args:
    agent_id: Agent ID to spawn (e.g., 'developer', 'leader').
    project_id: Optional project ID for context injection. Use None or 'null' if no project context is needed.
    instance_name: Optional short name for the instance (e.g., 'create-feature-a', 'fix-bug-b').
    model: Optional LLM model override. If provided and in the allowed models
        list (config.llm.allowed_models), it overrides the default model with
        the HIGHEST priority — above meta.json's llm_model and the env OPENAI_MODEL.
        If the list is non-empty and the model is not in it, the override is
        silently ignored and the default model is used.
    model_tier: Optional opt-in to spawn this child with the configured
        high-intelligence model (default 'agentic'; override via env
        SPAWN_INTELLIGENCE_TIER_HIGH_MODEL). Use this when re-spawning
        a child that is busy-slow on a low-tier model. Pass the literal
        model_tier='high' (the only supported value) — the daemon
        resolves it to the configured high-tier model name. ASYMMETRY:
        this param raises ValueError if the resolved model is not in
        allowed_models; the legacy ``model=`` param silently falls back
        to default in the same situation. If None, the spawn proceeds
        via today's weighted-pool default (or the model= legacy
        override). Full semantics (D2 / D12 / A5): if the resolved
        model is not in config.llm.allowed_models, raises ValueError;
        if both ``model_tier`` and ``model=`` are passed, ``model_tier``
        wins with a visible ``[NOTE]`` supersede line in the return;
        ``allowed_models`` empty is treated as unrestricted (pass-through,
        no WARN, no ERROR) per the A2 contract.
    task: Optional self-contained task description. When provided (and
        auto_dispatch=True, the default), it is enqueued as the child's
        first turn INSIDE this tool — do NOT call send_message again.
        Omit (None) for the legacy two-step ritual: spawn, then
        send_message yourself. An explicitly empty/whitespace task is
        a loud no-op (nothing enqueued; the result tells you to send
        the first message).
    auto_dispatch: Auto-dispatch the task as the child's first turn
        (R18). Default True. Only meaningful when task is non-empty;
        task absent ⇒ exactly the legacy two-step behavior.
    join_room: Optional chatroom UUID to join at spawn (agent group
        chat, P2). Admission is validated BEFORE any instance row is
        written — room exists ∧ state=active ∧ same tree root ∧
        active members < 16 (owner counts, LEFT rows free) ∧ tree
        under its active-room budget — every failed conjunct is a
        distinct typed refusal (ERROR string, no instance created).
        On success the membership row + the instance's join metadata
        commit in ONE transaction.
    member_name: Optional parent-provided purpose name for the child
        in the joined room (naming-cascade tier 1 — the preferred
        form; Ruling B: naming is MANDATORY when using chatrooms).
        Omitted → tier 2 inline quick-model generation (bounded
        3.0s) → tier 3 agent-name fallback (instant); in-room name
        collisions resolve to a per-room numeric suffix under the
        room lock (tier 4). The FINAL name is ALWAYS returned in
        the spawn result — no silent naming.
    snapshot_id: Optional explicit snapshot to warm-start from (only
        when the TARGET agent has ``"snapshot_enabled": true``).
        Verified (exists, project match, status active, staleness);
        any verify failure falls back to a cold spawn with a warning —
        never an error. Omit to let the tool search for the best
        active match itself (the search uses ``task`` as the query).
    tags: Optional R8 ``dim:value`` tags steering the internal snapshot
        search when snapshot_id is omitted (gate-on targets only).
    verify: Snapshot staleness depth: 'metadata' (default — age +
        runtime version + post-capture advance) or 'git' (additionally
        counts repo divergence since the snapshot's recorded commit).
    allow_cross_project: D8 handoff — explicit cross-project snapshot
        consume override. Default False (fail-closed): a mismatch is a
        verify-fail cold fallback with a warning. Only meaningful when
        snapshot_id is supplied; internal-search results are always
        project-scoped.

Returns:
    A string starting with the new instance's instance_id (parse the
    UUID from the first line). With the snapshot gate on, a
    ``[snapshot] started: warm|cold — …`` citation line is appended;
    with ``task`` given, an ``auto-dispatch`` status tail is appended
    (including a loud ERROR tail if the enqueue failed after a
    successful spawn — then call send_message explicitly).
    """

    # ─── Phase 2: council tools ──────────────────────────────────────────
    # spawn_councilor / clear_councilor_errors are defined as closures INSIDE
    # create_instance_tools() (C5 fix). They capture manager, caller_agent_id,
    # and current_instance_id from the outer scope. Per the Phase 2 plan:
    #   - C3: _check_team_membership returns str|None — check return value.
    #   - C4: resolve_to_id returns str|None — check for None.
    #   - W6: pass canonical_model to manager.spawn_instance() (not raw).
    #   - W7: normalize model to canonical form via case-insensitive lookup.
    #   - C2: use manager.config.llm.allowed_models (not manager._config).
    # These tools are bound only to the governor's tools.allow=["council",...]
    # via the "council" category in CATEGORY_MODULES.
    @register_tool_category("council")
    @tool(args_schema=SpawnCouncilorInput)
    async def spawn_councilor(
        councilor_agent_id: Annotated[str, Field(description="REQUIRED. Agent to spawn as councilor. Must be in governor's team_members.")],
        model: Annotated[str, Field(description="REQUIRED. LLM model. Must be in <allowed_models>. RAISES on invalid — no fallback.")],
        initial_message: Annotated[str, Field(description="REQUIRED. The request/message to forward to this councilor. Used in the returned instructions.")],
        instance_name: Annotated[str | None, Field(default=None, description="Optional short name for the instance (e.g., 'councilor-gpt4o').")] = None,
    ) -> str:
        """Spawn a councilor instance with a REQUIRED, validated model.

        Unlike ``spawn_instance``: REQUIRES both ``councilor_agent_id`` and
        ``model`` parameters, RAISES on invalid model (no silent fallback),
        and RAISES on invalid agent_id (no fallback to the membership gate).
        The model is normalized to the canonical name from
        ``config.llm.allowed_models`` before spawn (W7) so different
        capitalizations of the same model do not produce duplicate councilors.

        Like ``spawn_instance``: ``version_tag`` is NOT exposed — the tool
        resolves the per-project default version internally via
        ``_resolve_default_version_tag``. This mirrors the frontend UX
        (the user never picks the councilor's version tag) and prevents
        a v2 governor from accidentally spawning a v1 councilor with a
        broader tool set than intended. Stale / missing defaults fall
        back to base; a stale configured tag also falls back to base.

        Returns:
            A string containing the new ``instance_id``, the canonical model
            name used, and instructions to forward the request via
            ``send_message``.
        """
        # W1 FIX: Restrict to governor agent only
        if caller_agent_id != "governor":
            raise ValueError("council tools are restricted to the governor agent")

        # ─── STEP 1: Validate councilor_agent_id (C4: resolve_to_id returns None, never raises) ───
        # Lazy import to avoid circular import (registry imports utils indirectly).
        from ..registry import get_registry

        registry = get_registry()
        resolved_agent_id = registry.resolve_to_id(councilor_agent_id)
        if resolved_agent_id is None:  # C4 FIX: check for None, not exception
            raise ValueError(
                f"councilor_agent_id '{councilor_agent_id}' is not a valid agent in the registry."
            )

        # ─── STEP 2: Validate team membership (C3: _check_team_membership returns str|None, never raises) ───
        # ── S7 TOCTOU note (comment-only fix) ──────────────────────────────
        # The auth check below reads ``caller_agent_id``'s ``team_members``
        # from the live registry. After this check passes, the next await
        # is ``_resolve_default_version_tag`` (a synchronous DB read in a
        # worker thread). Theoretically a mid-flight registry reload could
        # change the caller's team_members — granting a previously-denied
        # agent spawn access during this narrow window.
        #
        # Accepted risk: registry reloads are rare admin-level operations;
        # the window is bounded by a single DB read (typically <50ms); and
        # every spawn path re-checks auth at spawn time inside
        # ``_check_team_membership`` so admin changes apply on the very
        # next spawn. Threading a snapshot through manager/lifecycle adds
        # plumbing + regression risk for a marginal defensive gain; we
        # accept the narrow window instead.
        err = _check_team_membership(caller_agent_id, resolved_agent_id, caller_version_tag)
        if err is not None:  # C3 FIX: check return value, not rely on exception
            raise ValueError(err)

        # ─── STEP 3: Validate model STRICTLY (raise, do not fallback) ───
        # Lifecycle's _resolve_model_override silently returns None when the
        # model is not in allowed_models. spawn_councilor inverts this — a
        # None result is an error, not a silent fallback.
        # C2 FIX: read manager.config.llm.allowed_models (NOT manager._config).
        # Define `allowed` at outer scope so the W7 canonical-name normalization
        # below can use it on the success path too.
        allowed = getattr(manager.config.llm, "allowed_models", None) or []
        lifecycle = manager._lifecycle_service
        validated_model = lifecycle._resolve_model_override(model)
        if validated_model is None:
            if not allowed:
                # Unrestricted — _resolve_model_override returned None only when
                # the input was None/empty/whitespace, which Pydantic min_length=1
                # should have rejected. If we reach here, something is off.
                raise ValueError(
                    f"Model '{model}' was rejected despite no allowed_models "
                    f"restriction. Unexpected — report to user."
                )
            raise ValueError(
                f"Model '{model}' is NOT in allowed_models. Valid models: {allowed}. "
                f"No fallback — correct the model and retry."
            )

        # ─── STEP 3b: W7 — Normalize to canonical model name ───
        # _resolve_model_override returns the caller's spelling (the candidate),
        # not the canonical form from allowed_models. Normalize so 'gpt-4o'
        # and 'GPT-4O' collapse to the same canonical entry (W7) — preventing
        # duplicate councilors with different capitalizations of the same model.
        canonical_model = next(
            (m for m in allowed if m.lower() == validated_model.lower()),
            validated_model,  # fallback to caller spelling if unrestricted
        )

        # ─── STEP 3c: W3 — Resolve per-project default version tag ───
        # The frontend never exposes ``version_tag`` for councilor spawns
        # (mirroring ``spawn_instance``). Internally we resolve the
        # user-configured default; missing / stale / corrupt → ``None`` →
        # base agent. A v2 governor therefore cannot accidentally spawn a
        # v1 councilor with a wider tool set.
        version_tag = await _resolve_default_version_tag(
            manager._project_repository, resolved_agent_id, registry
        )

        # ─── STEP 4: Delegate to lifecycle (W6: pass canonical, not raw) ───
        # Passing canonical_model (not the raw caller-supplied model) closes
        # the TOCTOU window: lifecycle's spawn_instance would otherwise re-run
        # _resolve_model_override on the raw value, which could disagree with
        # the validation already performed above under a mid-flight
        # allowed_models mutation.
        # Inherit project_id from the caller (governor) so councilors are
        # visible in the same project-scoped instance list.
        councilor_project_id = _get_instance_project_id(manager, current_instance_id)
        try:
            # MCP preload — lane parity with the spawn_instance tool (see
            # the detailed comment there). Councilors are MCP-consumers too
            # (od_* design review); preload is best-effort and never raises.
            councilor_uuid = str(uuid.uuid4())
            await manager.ensure_mcp_preloaded(
                councilor_uuid,
                agent_id=resolved_agent_id,
                version_tag=version_tag,
            )
            new_instance_id, _returned_model = await manager.spawn_instance_async(
                agent_id=resolved_agent_id,
                instance_id=councilor_uuid,
                parent_id=current_instance_id,
                project_id=councilor_project_id,
                instance_name=instance_name,
                model=canonical_model,
                version_tag=version_tag,
                dispatch_intent=build_intent(
                    "spawn-brief", "council-spawn", current_instance_id,
                    key_for_spawn(str(current_instance_id), str(councilor_uuid)), 3600,
                ),
            )
            try:
                from daemon.services.joined_room_context import auto_join_best_effort
                await auto_join_best_effort(
                    manager, instance_id=new_instance_id, agent_id=resolved_agent_id
                )
            except Exception:
                pass
        except ValueError as spawn_err:
            # Governor Recursion Guard / Section 4 (2026-08-30): the bare
            # cap error from spawn_instance gets the same HINT treatment as
            # the max-children branch in spawn_instance. Without this, the
            # councilor hits the opaque "Max children limit reached for
            # parent <id>" without any guidance on what to do.
            err_msg = str(spawn_err)
            if "Max children" in err_msg:
                live_count, limit = _child_cap_status(manager, current_instance_id)
                n_text = f"{live_count}" if live_count is not None else "current"
                raise ValueError(
                    f"{err_msg}\nHINT: Governor already has {n_text} "
                    f"children. Do NOT spawn more. Reduce "
                    f"work, reuse existing councilors via send_message, or "
                    f"terminate stale councilors with terminate_instance()."
                ) from spawn_err
            if (
                "Spawn refused" in err_msg
                and "governor" in err_msg.lower()
            ):
                # Recursion guard already carries the HINT — re-raise verbatim
                # so the tool ERROR string preserves the chain walk.
                raise
            raise

        # ─── STEP 5: Return success ───
        # Section 4 (2026-08-30): include "Councilor N of <limit>" count so
        # the governor sees how close it is to the per-governor child cap.
        # Falls back to no count line on a repository hiccup; never fails
        # the tool.
        councilor_index, limit = _child_cap_status(manager, current_instance_id)
        count_line = (
            f"\nCouncilor {councilor_index} of {limit}"
            if councilor_index is not None
            else ""
        )
        return (
            f"Successfully spawned councilor instance: {new_instance_id}{count_line}\n"
            f"Agent: {resolved_agent_id} | Model: {canonical_model}\n"
            f"To send the request, use: "
            f"send_message(instance_id=\"{new_instance_id}\", message=\"{initial_message}\")"
        )

    @register_tool_category("council")
    @tool
    async def clear_councilor_errors() -> str:
        """Clear the sticky parent-error flag so the governor can finalize as COMPLETED.

        The dependency bus marks the parent as ERROR if ANY child (councilor)
        fails. This flag is STICKY across sibling errors — once set, the parent
        terminal status is forced to ERROR even if synthesis succeeded. Call
        this tool AFTER successful synthesis to clear the flag and allow
        COMPLETED finalization.

        Do NOT call if synthesis failed (all councilors errored) — let ERROR
        propagate.

        Retraction semantics (council S1, 2026-10-18): the flag is NO LONGER
        unconditionally sticky on the bus side. The bus ALSO clears it
        automatically when the SAME child that errored later completes
        cleanly (revive-then-clean-complete recovery). This tool remains the
        explicit finalize-time FULL clear — it drops every ``(parent,
        child)`` recovery pair (including the ``(parent, None)`` sentinel
        for legacy unattributable errors) so the next incarnation of the
        parent starts clean. Pair-set retraction is owned by the bus, not
        this tool.

        Returns:
            A short status string describing the outcome (cleared / warning).
        """
        # W1 FIX: Restrict to governor agent only
        if caller_agent_id != "governor":
            raise ValueError("council tools are restricted to the governor agent")

        # Lazy import to avoid module-load circularity.
        from daemon.services.dependency_bus import get_dependency_bus

        bus = get_dependency_bus()
        if bus is None:
            return (
                "Warning: No dependency bus available — cannot clear parent-error flag."
            )

        try:
            bus.clear_parent_error(current_instance_id)
            return (
                f"Cleared parent-error flag for instance {current_instance_id[:8]}..."
            )
        except Exception as e:
            return f"Warning: Failed to clear parent-error flag: {e}"

    @register_tool_category("council")
    @tool
    async def convene_council(
        councilor_agent_id: str,
        request: str,
        models: list[str] | None = None,
        max_councilors: int | None = None,
        instance_name: str | None = None,
    ) -> dict:
        """Convene a council of agents with different LLM models to solve a problem.

        Non-blocking: returns immediately with an async hint. The governor's
        completion report arrives as a new message to the caller.
        """
        from ..registry import get_registry

        registry = get_registry()
        canonical = registry.resolve_to_id(councilor_agent_id)
        if not canonical:
            raise ValueError(f"Unknown agent_id: {councilor_agent_id!r}")

        # Governor Recursion Guard (2026-08-30) — fast-fail scalpel at the
        # tool layer. The lifecycle-layer guard (1a) catches the recursion
        # structurally — this branch is the fast-feedback counterpart so a
        # governor gets the corrective HINT the moment it tries to convene,
        # not after a full DB walk. Mirrors the identity-guard style at the
        # top of spawn_councilor / clear_councilor_errors (closure-bound
        # caller_agent_id, no TOCTOU).
        #
        # Kill-switch coupling (final pre-merge fix, 2026-08-30): the
        # tool-layer refusal is GATED on the same predicate as the
        # lifecycle guard (``_tool_layer_guard_armed(manager)``) — when
        # the kill-switch is open (env=0, cfg=False, OR K=0), the tool
        # layer proceeds normally and the convene request reaches the
        # lifecycle spawn, where it is handled (or not) by the same
        # coupled predicate. See ``daemon/services/instance_lifecycle.py:
        # 1400`` for the canonical source-of-truth block this gates on.
        if caller_agent_id == "governor" and _tool_layer_guard_armed(manager):
            logger.warning(
                "convene_council refused: caller is governor — would recurse. "
                "caller=%s instance=%s",
                caller_agent_id,
                current_instance_id,
                extra={"event": "council_spawn_refused"},
            )
            raise ValueError(_governor_recursion_refusal("convene_council"))

        # convene_council requires "governor" in the caller's team_members.
        # Add "governor" to meta.json team_members for any agent that should
        # be able to convene councils.
        membership_error = _check_team_membership(caller_agent_id, "governor", caller_version_tag)
        if membership_error is not None:
            raise ValueError(membership_error)

        # ── F6 FIX: Resolve per-project default version_tag for the governor ──
        # Mirrors the ``spawn_councilor`` W3 contract: ``version_tag`` is
        # intentionally NOT exposed (frontend never picks the governor's tag).
        # Without this resolution, ``manager.spawn_instance`` would receive
        # ``version_tag=None`` and ``lifecycle`` would fall back to base —
        # meaning a configured ``governor[v2]`` is never spawned via
        # ``convene_council``. Stale / missing / corrupt defaults fall back
        # to ``None`` → base, exactly like ``spawn_councilor``.
        gov_version_tag = await _resolve_default_version_tag(
            manager._project_repository, "governor", registry
        )

        # ── Councilor team-membership guard (defense-in-depth) ───────────
        # ``convene_council`` validates the councilor only against the agent
        # registry above, but the governor later spawns councilors via
        # ``spawn_councilor`` which enforces ``_check_team_membership(
        # "governor", councilor_id)``. Without this symmetric check here, a
        # councilor that is valid in the registry but NOT in the governor's
        # ``team_members`` passes the convene layer and fails only deep
        # inside the governor — where the LLM may mishandle the runtime
        # rejection (see the ask_questions-pause incident). Fail fast at the
        # caller instead. Symmetric to ``spawn_councilor`` 's STEP 2 check.
        councilor_membership_error = _check_team_membership(
            "governor", canonical, gov_version_tag
        )
        if councilor_membership_error is not None:
            raise ValueError(councilor_membership_error)

        # W1-style governor caller guard is at the top of this function
        # (Governor Recursion Guard, 2026-08-30) — the lifecycle layer
        # would catch it too, but a tool-layer fast-fail surfaces the
        # corrective HINT immediately and saves the chain walk.
        # Inherit project_id from the caller so the governor and its councilors
        # are visible in the same project-scoped instance list (mirrors the
        # spawn_instance tool's auto-inherit at the top of this file).
        gov_project_id = _get_instance_project_id(manager, current_instance_id)
        # MCP preload — lane parity with the spawn_instance tool (see the
        # detailed comment there). Best-effort, never raises.
        gov_uuid = str(uuid.uuid4())
        await manager.ensure_mcp_preloaded(
            gov_uuid,
            agent_id="governor",
            version_tag=gov_version_tag,
        )
        gov_instance_id, _ = await manager.spawn_instance_async(
            instance_id=gov_uuid,
            agent_id="governor",
            parent_id=current_instance_id,
            project_id=gov_project_id,
            instance_name=instance_name,
            version_tag=gov_version_tag,
            dispatch_intent=build_intent(
                "spawn-brief", "governor-spawn", current_instance_id,
                key_for_spawn(str(current_instance_id), str(gov_uuid)), 3600,
            ),
        )

        message_text = (
            # Governor Recursion Guard (2026-08-30): the old template
            # literally said "Convene a council using councilor_agent_id=…"
            # which a child governor interpreted as an instruction to call
            # convene_council again — instant recursion. The new template
            # names spawn_councilor as the action and explicitly forbids
            # convene_council from a governor.
            f'Spawn councilors via spawn_councilor('
            f'councilor_agent_id="{canonical}", model=<one of allowed_models>, '
            f'initial_message=<the request>).\n'
            f"Do NOT call convene_council — that creates a new governor and "
            f"recurses. Request: {request}\n"
            f"Models: {', '.join(models) if models else 'all available'}\n"
            f"Max councilors: "
            f"{max_councilors if max_councilors is not None else 'governor decides'}"
        )

        convene_result = await manager.enqueue_message(
            instance_id=gov_instance_id,
            message=message_text,
            source=f"internal_agent:{current_instance_id}",
        )

        # Register a DependencyBus watcher so the caller (parent) is
        # revived — put into ``waiting_children`` then reactivated with
        # the governor's completion report — when the spawned governor
        # finishes. Without this the parent races to COMPLETED before the
        # governor even starts. Mirrors ``send_message`` 's
        # parent→child watcher; see ``_register_child_completion_watcher``.
        watcher_error = await _register_child_completion_watcher(
            manager, current_instance_id, gov_instance_id, convene_result.message_id
        )
        if watcher_error is not None:
            return watcher_error

        return {
            "status": "convened",
            "governor_instance_id": gov_instance_id,
            "hint": (
                "Council convened. The governor will process your request and "
                "deliver a result. Watch for the completion report. "
                # D4(iv) — the same shared formatter the ``send_message``
                # prose uses: the enqueue outcome is surfaced instead of
                # being swallowed.
                + _format_enqueue_result_status(convene_result)
            ),
        }

    @register_tool_category("council")
    @tool
    async def convene_council_with_skill(
        councilor_agent_id: str,
        request: str,
        councilor_skill: str,
        models: list[str] | None = None,
        max_councilors: int | None = None,
        instance_name: str | None = None,
    ) -> dict:
        """Convene a council of agents and inject a skill into each councilor.

        Skill-passthrough variant of :func:`convene_council`. The
        ``councilor_skill`` is forwarded to the governor's request message so
        each spawned councilor can be primed with the named skill before
        tackling the request.

        Non-blocking: returns immediately with an async hint. The governor's
        completion report arrives as a new message to the caller.
        """
        if councilor_skill is None:
            raise ValueError(
                "councilor_skill is required for convene_council_with_skill"
            )
        councilor_skill = councilor_skill.strip()
        if not councilor_skill:
            raise ValueError(
                "councilor_skill is required for convene_council_with_skill"
            )
        # Reject newlines to prevent governor prompt injection
        if "\n" in councilor_skill or "\r" in councilor_skill:
            raise ValueError("councilor_skill must not contain newlines")

        from ..registry import get_registry

        registry = get_registry()
        canonical = registry.resolve_to_id(councilor_agent_id)
        if not canonical:
            raise ValueError(f"Unknown agent_id: {councilor_agent_id!r}")

        # Governor Recursion Guard (2026-08-30) — fast-fail scalpel at the
        # tool layer. Mirrors the same guard in ``convene_council`` above;
        # both surfaces must reject governor→governor before the lifecycle
        # layer's chain walk. Closure-bound check, no TOCTOU.
        #
        # Kill-switch coupling: gated on the same predicate as the
        # lifecycle guard (see ``_tool_layer_guard_armed`` above and the
        # cross-reference comment at ``daemon/services/instance_lifecycle.py:
        # 1400``). When the kill-switch is open, this surface proceeds
        # normally and the lifecycle layer is the sole authority.
        if caller_agent_id == "governor" and _tool_layer_guard_armed(manager):
            logger.warning(
                "convene_council_with_skill refused: caller is governor "
                "— would recurse. caller=%s instance=%s",
                caller_agent_id,
                current_instance_id,
                extra={"event": "council_spawn_refused"},
            )
            raise ValueError(
                _governor_recursion_refusal("convene_council_with_skill")
            )

        # convene_council_with_skill requires "governor" in the caller's team_members.
        membership_error = _check_team_membership(caller_agent_id, "governor", caller_version_tag)
        if membership_error is not None:
            raise ValueError(membership_error)

        # ── Optional skill existence check (defensive hardening) ────────
        # Surface a WARNING when the requested skill is missing from both the
        # ``skills`` and ``skill_bank`` tables so misnamed skills are caught
        # before spawning a full governor + councilor chain. The lookup
        # proceeds either way — consistent with the existing ``load_skill``
        # tool, which also no-ops on misses. All access is defensive: any
        # missing repo / lookup exception degrades to "not found".
        skill_repo = getattr(manager, "_skill_repo", None)
        skill_bank_repo = getattr(manager, "_skill_bank_repo", None)
        project_id: str | None = None
        instance_repo = getattr(manager, "_instance_repository", None)
        if current_instance_id and instance_repo is not None:
            try:
                inst_meta = instance_repo.get(current_instance_id)
                project_id = getattr(inst_meta, "project_id", None)
            except Exception:
                project_id = None

        skill_found = False
        if skill_repo is not None:
            try:
                hit = await asyncio.to_thread(
                    skill_repo.get_by_name, project_id, councilor_skill, 0
                )
                if hit is not None:
                    skill_found = True
            except Exception:
                pass
        if not skill_found and skill_bank_repo is not None:
            try:
                hit = await asyncio.to_thread(
                    skill_bank_repo.get_by_name_any_agent, councilor_skill
                )
                if hit is not None:
                    skill_found = True
            except Exception:
                pass
        if not skill_found:
            logger.warning(
                f"WARNING: Skill '{councilor_skill}' not found in skills or "
                f"skill_bank tables — councilors will run without skill injection"
            )

        # ── F6 FIX: Resolve per-project default version_tag for the governor ──
        # Mirrors the ``spawn_councilor`` W3 contract (and the
        # ``convene_council`` F6 fix above): ``version_tag`` is intentionally
        # NOT exposed to the LLM, and without this resolution the lifecycle
        # would receive ``version_tag=None`` and silently fall back to base —
        # a configured ``governor[v2]`` would never be selected via
        # ``convene_council_with_skill``. Stale / missing / corrupt defaults
        # fall back to ``None`` → base, exactly like ``spawn_councilor``.
        gov_version_tag = await _resolve_default_version_tag(
            manager._project_repository, "governor", registry
        )

        # ── Councilor team-membership guard (defense-in-depth) ───────────
        # Same guard as ``convene_council`` above and symmetric to
        # ``spawn_councilor`` 's STEP 2 check: the councilor must be in the
        # governor's ``team_members`` (not merely a valid registry id), else
        # ``spawn_councilor`` rejects it deep inside the governor run where
        # the LLM may mishandle the runtime rejection. Fail fast at the
        # caller before spawning the governor.
        councilor_membership_error = _check_team_membership(
            "governor", canonical, gov_version_tag
        )
        if councilor_membership_error is not None:
            raise ValueError(councilor_membership_error)

        # W1-style governor caller guard is at the top of this function
        # (Governor Recursion Guard, 2026-08-30) — the lifecycle layer
        # would catch it too, but a tool-layer fast-fail surfaces the
        # corrective HINT immediately and saves the chain walk.
        # Inherit project_id from the caller so the governor and its councilors
        # are visible in the same project-scoped instance list (mirrors the
        # spawn_instance tool's auto-inherit at the top of this file).
        gov_project_id = _get_instance_project_id(manager, current_instance_id)
        # MCP preload — lane parity with the spawn_instance tool (see the
        # detailed comment there). Best-effort, never raises.
        gov_uuid = str(uuid.uuid4())
        await manager.ensure_mcp_preloaded(
            gov_uuid,
            agent_id="governor",
            version_tag=gov_version_tag,
        )
        gov_instance_id, _ = await manager.spawn_instance_async(
            instance_id=gov_uuid,
            agent_id="governor",
            parent_id=current_instance_id,
            project_id=gov_project_id,
            instance_name=instance_name,
            version_tag=gov_version_tag,
            dispatch_intent=build_intent(
                "spawn-brief", "governor-spawn", current_instance_id,
                key_for_spawn(str(current_instance_id), str(gov_uuid)), 3600,
            ),
        )

        message_text = (
            # Governor Recursion Guard (2026-08-30): the old template
            # literally said "Convene a council using councilor_agent_id=…"
            # which a child governor interpreted as an instruction to call
            # convene_council again — instant recursion. The new template
            # names spawn_councilor as the action and explicitly forbids
            # convene_council from a governor.
            f'Spawn councilors via spawn_councilor('
            f'councilor_agent_id="{canonical}", model=<one of allowed_models>, '
            f'initial_message=<the request>).\n'
            f"Do NOT call convene_council — that creates a new governor and "
            f"recurses.\n"
            f"Councilor skill: {councilor_skill}\n"
            f"Request: {request}\n"
            f"Models: {', '.join(models) if models else 'all available'}\n"
            f"Max councilors: "
            f"{max_councilors if max_councilors is not None else 'governor decides'}"
        )

        convene_result = await manager.enqueue_message(
            instance_id=gov_instance_id,
            message=message_text,
            source=f"internal_agent:{current_instance_id}",
        )

        # Register a DependencyBus watcher so the caller (parent) is
        # revived — put into ``waiting_children`` then reactivated with
        # the governor's completion report — when the spawned governor
        # finishes. Without this the parent races to COMPLETED before the
        # governor even starts. Mirrors ``send_message`` 's
        # parent→child watcher; see ``_register_child_completion_watcher``.
        watcher_error = await _register_child_completion_watcher(
            manager, current_instance_id, gov_instance_id, convene_result.message_id
        )
        if watcher_error is not None:
            return watcher_error

        return {
            "status": "convened",
            "governor_instance_id": gov_instance_id,
            "councilor_skill": councilor_skill,
            "hint": (
                "Council convened with skill injection. The governor will "
                "process your request and deliver a result. Watch for the "
                "completion report. "
                # D4(iv) — the same shared formatter the ``send_message``
                # prose uses: the enqueue outcome is surfaced instead of
                # being swallowed.
                + _format_enqueue_result_status(convene_result)
            ),
        }

    @register_tool_category("instance")
    @tool
    async def send_message(
        instance_id: str,
        message: str,
        load_skill: Annotated[
            str | None,
            Field(
                default=None,
                description=(
                    "Optional skill name to load on the recipient instance "
                    "(e.g., 'unit-test'). When provided, a <meta>{\"load_skill\": "
                    "\"<name>\"}</meta> tag is appended to the message so the "
                    "skill is injected into the recipient's context for clean 1:1 "
                    "attribution. Omit or pass None for backward-compatible "
                    "behavior."
                ),
            ),
        ] = None,
        context: Annotated[
            dict[str, Any] | None,
            Field(
                default=None,
                description=(
                    "Optional structured context to inject before the task "
                    "message. Keys are free-form (suggested: 'files', 'notes', "
                    "'plan_ref', 'conventions'). Values may be lists or strings. "
                    "When provided and non-empty, formatted into a "
                    "[SYSTEM CONTEXT: Task Context] block and injected as a "
                    "separate HumanMessage BEFORE the task message. Omit or pass "
                    "None for backward-compatible behavior."
                ),
            ),
        ] = None,
    ) -> str:
        """Send a message to another instance and return a routing status string.

        Targets: RUNNING with a live graph → injected into the current turn;
        terminal (COMPLETED / TERMINATED / ERROR / FAILED) → revived and enqueued;
        IDLE / WAITING / QUEUED → enqueued; PAUSED → rejected. A ``context`` dict or
        ``load_skill`` forces the enqueue lane. After spawning without
        auto_dispatch, use this to give the child its first task. Full contract:
        tool_help('send_message').
        """
        # ── Trim-check (Task 2c, §7 #7) ─────────────────────────────────────
        # Mirrors S4 at ``daemon/routers/messages.py:181-188``. Applies to
        # ALL paths (injection, terminal-revive, enqueue-parity) so a
        # caller typo never produces a wasted LLM turn. Returns BEFORE
        # routing so the W3 stranding note / PAUSED text / revival log
        # are NOT mixed with a trim-check rejection.
        if not message or not message.strip():
            return "Message content is empty; nothing to send."

        # ── load_skill sugar: append <meta> tag before dispatch ────────────
        # This is purely syntactic sugar. The ONLY consumer of the tag is
        # the ENQUEUE pipeline: ``extract_load_skill``
        # (daemon/services/instance_messaging.py:2234) parses it inside
        # the enqueued-dispatch machinery. The Phase 1 injection branch
        # (``manager.set_injection`` → graph drain) builds a plain
        # HumanMessage with NO meta-tag parsing — a tag landing there
        # would appear as raw garbage text in the target's live turn and
        # the skill would never load. Sends bearing ``load_skill``
        # therefore override injection routing and take the enqueue path
        # (see the enqueue-only parameter override at the routing call
        # site below). We do NOT touch the parser module — we only
        # generate the tag string here.
        load_skill_requested = (
            load_skill is not None and str(load_skill).strip() != ""
        )
        if load_skill_requested:
            _payload = json.dumps({"load_skill": str(load_skill).strip()})
            message = message + f"\n<meta>{_payload}</meta>"

        # Format task context into a string for metadata threading.
        # The actual HumanMessage injection happens in
        # `_process_message_with_tracking` via the messaging pipeline.
        # We store it in message_metadata so it survives the async
        # dispatch (tool → enqueue → DB → task_processor → pipeline).
        # NOTE: this channel is ENQUEUE-ONLY — ``set_injection``
        # (manager.py) stores ``{content, timestamp}`` with no metadata
        # field, so a context-bearing send MUST NOT take the injection
        # branch (the context would be silently dropped). See the
        # enqueue-only parameter override at the routing call site.
        task_context_text: str | None = None
        if context is not None:
            # Reject non-dict ``context`` with a clear error string instead
            # of silently dropping it. The old guard
            # ``isinstance(context, dict) and context`` was False for a
            # non-dict value, so ``task_context_text`` stayed ``None`` and
            # the caller got no feedback that their context was lost.
            # This matches the existing ``ERROR: ...`` pattern used by
            # the status guard below.
            if not isinstance(context, dict):
                return (
                    f"ERROR: The 'context' parameter must be a dict, "
                    f"got {type(context).__name__}. Omit it or pass a "
                    f"dict with keys like 'files', 'notes', 'plan_ref'."
                )
            if context:
                task_context_text = _format_task_context(context)

        # Validate instance exists with fuzzy matching for typos
        try:
            await _resolve_instance_id(manager, instance_id)
        except ValueError as e:
            return str(e)

        # CR-2: team-membership authorization gate. Without this, any
        # instance (including project-manager, which has narrow team
        # membership) can message ANY other instance — bypassing the
        # same gate that ``spawn_instance`` enforces. The check runs
        # AFTER the existence check (we need a real instance to
        # resolve its agent_id) and BEFORE the status check (a
        # terminated target doesn't deserve a more specific error
        # than "not allowed"). The same closure variables as
        # ``spawn_instance`` (caller_agent_id, caller_version_tag) are
        # used, so PM→leader and other declared team-member messages
        # continue to flow.
        if not caller_agent_id:
            return (
                "ERROR: send_message invoked without a caller agent_id. "
                "This is a wiring/configuration bug — the instance tools "
                "were created without an agent_id. Send is denied."
            )
        # Look up the target's agent_id (canonical source for the
        # membership check). ``agent_id`` may be missing on the dict
        # when the instance row is incomplete; default to "" so the
        # check fails closed.
        # Split-cache race defense: ``_resolve_instance_id`` (async)
        # succeeded above, but ``get_instance_info`` (sync, in-memory
        # cache hit) can still raise ``KeyError`` when the lifecycle
        # store evicts the row between the two lookups. Mirror the
        # routing helper's not-found branch (instance.py:703-710) and
        # return the SAME friendly text the not-found branch already
        # uses at instance.py:1978 — delta-fix #1 contract on this
        # path (NEITHER ``set_injection`` NOR ``enqueue_message``
        # called). Without this guard a raw ``KeyError`` leaks to the
        # calling agent (tester CR-2 race probe).
        try:
            target_info = manager.get_instance_info(instance_id)
        except KeyError:
            return f"Instance '{instance_id}' not found; no message dispatched."
        target_agent_id = target_info.get("agent_id", "") or ""
        if target_agent_id:
            membership_error = _check_team_membership(
                caller_agent_id, target_agent_id, caller_version_tag
            )
            if membership_error is not None:
                return f"ERROR: {membership_error}"

        # ── Phase 1 routing decision (Tasks 2 + 3) ─────────────────────────
        # The routing helper is the single source of truth for the
        # dispatch decision. It uses ``manager.get_instance_info(iid)``
        # (D14 — NO ``_instance_repository`` reach-in) and returns
        # ``None`` for not-found (mirrors the existing
        # ``_resolve_instance_id`` not-found behavior, delta-fix #1).
        route_result = _route_send_message(manager, instance_id)
        if route_result is None:
            # Delta-fix #1: not-found / typo'd instance_id. Friendly
            # error, NO ``set_injection`` / ``enqueue_message`` called.
            return f"Instance '{instance_id}' not found; no message dispatched."

        routed_via, prior_status = route_result

        # ── B11 (chat-bound instance lifecycle) — the supersession fence ──
        # Refuse a superseded target BEFORE either dispatch branch (the
        # pure status->route helper stays pure; this is a call-site guard
        # like the enqueue-only override below). The result text is the
        # house refusal envelope; this tool surface writes ONE refusal row.
        from daemon.services.supersession import (
            SupersededTargetRefused,
            arefuse_if_superseded,
        )

        try:
            await arefuse_if_superseded(
                instance_id=instance_id,
                site="send_message",
                surface="B11",
                engine=getattr(manager, "engine", None),
                source=f"internal_agent:{current_instance_id}",
                label="SEND_MESSAGE",
                settings_service=getattr(manager, "_settings_service", None),
                audit=True,
                audit_action="send_message_refusal",
                actor_instance_id=current_instance_id,
            )
        except SupersededTargetRefused as exc:
            return str(exc)

        # ── Enqueue-only parameter override (review 377b0a8f, fix 1 + 2) ──
        # ``load_skill`` and ``context`` only work on the ENQUEUE pipeline:
        #   * ``load_skill``: the ``<meta>`` tag parser
        #     (``extract_load_skill``, instance_messaging.py:2234) runs in
        #     the enqueue pipeline only. On the injection branch the tag
        #     would land as raw garbage text in the target's live turn AND
        #     the skill would never load.
        #   * ``context``: ``task_context`` rides
        #     ``enqueue_message(metadata=...)``; ``set_injection``
        #     (manager.py) stores ``{content, timestamp}`` only — no
        #     metadata channel — so the context would be silently dropped.
        # A send bearing EITHER parameter therefore routes via ENQUEUE
        # even when the target is injection-eligible (RUNNING /
        # WAITING_CHILDREN). This restores exact pre-Phase-1 behavior for
        # these two cases (queue-busy guard included, as before); plain
        # sends without either parameter keep the new injection routing.
        # The routing helper's return contract is unchanged — the
        # override lives here, at the call site, deliberately AFTER the
        # helper so the helper stays a pure status → route mapping.
        if routed_via == "injection" and (
            load_skill_requested or task_context_text is not None
        ):
            routed_via = "enqueue"

        # ── DEFECT A (dispatch-lane stranding fix, 2026-09-14): live-graph
        # guard on the injection lane ─────────────────────────────────────
        # ``status == "running"`` is only a valid signal for the RAM-FIFO
        # injection lane when a LIVE graph consumer exists to drain
        # ``_pending_injections`` on its next agent_node pass. A
        # spawn-created child that was cascade-paused and cascade-resumed
        # WITHOUT ever being dispatched reads ``status="running"`` while
        # having NO graph (zero task/message/checkpoint rows — the resume
        # is a bare DB flip PAUSED→RUNNING and
        # ``resume_processing_job`` routes it to
        # ``internal_child_noop``). The pre-fix code took the injection
        # branch for such targets: ``set_injection`` appended to the
        # in-memory FIFO ("[Injection] Appended pending message ...
        # queue_depth=1") and NOTHING ever drained it — the dispatch was
        # silently stranded and the leader's completion gate then saw
        # "live children" and wedged the tree at WAITING_CHILDREN.
        #
        # The fix: verify ``manager.has_live_graph_task(...)`` before
        # choosing the in-memory lane. No live graph → durable
        # ``enqueue_message`` dispatch (same-second task + message
        # materialization, mirroring the healthy fresh-spawn contrast).
        # NEVER silently strand a dispatch in memory.
        #
        # Placement mirrors the enqueue-only parameter override above:
        # deliberately at the CALL SITE (after the pure status→route
        # helper) so ``_route_send_message`` stays a pure mapping and the
        # exhaustive enum-state tests keep pinning it unchanged.
        if routed_via == "injection" and not manager.has_live_graph_task(
            instance_id
        ):
            logger.info(
                "agent_send_message injection lane downgraded to durable "
                "enqueue (no live graph consumer on running target)",
                extra={
                    "event": "agent_send_message",
                    "caller_iid": current_instance_id,
                    "target_iid": instance_id,
                    "routed_via": "enqueue_graphless_guard",
                    "prior_status": prior_status,
                    "content_len": len(message),
                },
            )
            routed_via = "enqueue"

        # ── PAUSED reject (Task 5, R-O1 verbatim) ──────────────────────────
        # Architect §2-O1 verdict: REJECT (do NOT auto-resume). The user
        # API auto-resumes PAUSED targets — the agent-tool path
        # deliberately does NOT inherit that branch (human authority
        # resumes; agent sends wait). The text MUST match decisions.md
        # R-O1 verbatim; test c asserts it.
        if routed_via == "paused":
            return (
                f"Instance '{instance_id}' is PAUSED. Paused instances "
                f"cannot receive messages; delivery is rejected to "
                f"respect the pause (operator/lifecycle intent). Wait "
                f"for it to be resumed via the API/UI, or proceed with "
                f"other work."
            )

        # ── Injection branch (Task 3, R-O3 + R-O4) ─────────────────────────
        # RUNNING / WAITING_CHILDREN → ``manager.set_injection(...)``.
        # Tool-pairing safety is preserved by the existing
        # ``_ensure_tool_result_pairing`` guard at
        # ``daemon/graph.py:2893`` — NO new guard site is added (D3).
        # The queue-busy guard is DROPPED for this branch (D11 / R-O3 —
        # status is the source of truth; a status change after the
        # routing decision is handled by downstream logic).
        if routed_via == "injection":
            # Quick-win #1 (S scope): stamp the agent-tool caller
            # provenance onto the FIFO entry so the drain site can carry
            # it onto ``HumanMessage.additional_kwargs["source"]``. The
            # user-API call site (``daemon/routers/messages.py``) is
            # untouched and continues to call ``set_injection`` without
            # ``source`` (default ``None``) → byte-identical pre-quick-win
            # behavior for that path.
            manager.set_injection(
                instance_id,
                message,
                source=f"internal_agent:{current_instance_id}",
            )
            # Task 3b: provenance INFO logging at the call site. v1
            # mitigation for injection anonymity (R-LEADER deferred the
            # ``set_injection(..., source=None)`` + drain-stamps
            # ``additional_kwargs["source"]`` work to §8 follow-ups).
            # The structured fields are populated via ``extra=`` so the
            # log line is greppable as ``event="agent_send_message"``.
            logger.info(
                "agent_send_message routed via injection",
                extra={
                    "event": "agent_send_message",
                    "caller_iid": current_instance_id,
                    "target_iid": instance_id,
                    "routed_via": "injection",
                    "prior_status": prior_status,
                    "content_len": len(message),
                    "source": f"internal_agent:{current_instance_id}",
                },
            )
            # R-O2 (leader decision b) — the injection-path success
            # result MUST include the W3 stranding sentence verbatim
            # (or an equivalent covering the same three facts:
            # pause-loss parity, daemon-restart loss, in-flight
            # delivery caveat). This composes with the PAUSED-reject
            # text in R-O1 — both texts MUST ship together; an
            # implementer cannot ship one without the other (test c +
            # test f).
            return (
                f"Message injected into {prior_status} target. "
                f"The next agent_node cycle will deliver it to the "
                f"live turn.\n\n"
                f"Note: if the target is paused or the daemon "
                f"restarts before delivery, an in-flight injected "
                f"message may be dropped (pause-loss parity with the "
                f"user messages API)."
            )

        # ── Enqueue branch (terminal-revive OR non-eligible non-terminal)
        # Tasks 3 + 4: terminal-revive flows through the existing
        # ``_prepare_enqueued_message`` path — no explicit
        # ERROR/TERMINATED rejection at the tool layer (D2). The tool
        # result pre-pends the prior-status text for the revive branch
        # so the calling agent can reason about the transition.
        # The queue-busy guard STAYS for both sub-branches (D11 /
        # R-O3) — it serializes terminal-revives against in-flight
        # child reports.
        stats = await manager.get_queue_stats(instance_id)
        if stats["pending_count"] > 0 or stats["processing_count"] > 0:
            # ── Busy-guard → injection fallback (context-bearing sends only;
            # feature/send-message-context-inject-fallback, 2026-09-25;
            # incident c3d1a722) ────────────────────────────────────────────
            # Intended-guard × intended-guard trap: a send bearing
            # non-empty ``context`` is force-routed to the durable
            # enqueue lane by the enqueue-only parameter override above
            # (``set_injection`` has no metadata channel), and the
            # enqueue lane's queue-busy admission guard then REJECTS
            # whenever the target is mid-turn (processing > 0) — even
            # though a PLAIN send to the same target would have taken
            # the injection branch and been absorbed by the live turn
            # (D11 / R-O3 dropped the busy guard there deliberately:
            # status is the source of truth).
            # Fallback: when the busy guard is about to reject, re-check
            # injection eligibility against FRESH state (the routing
            # decision earlier in this function may be stale):
            #   * target status is injection-eligible ("running") AND
            #     ``manager.has_live_graph_task(...)`` is True — the
            #     same live-graph-verified eligibility the injection
            #     branch requires (DEFECT A guard; contract-guaranteed
            #     non-raising), AND
            #   * the send bore ``context`` (NOT ``load_skill`` — the
            #     ``<meta>`` tag parser is enqueue-pipeline-only; a
            #     flattened tag would land as raw garbage text in the
            #     target's live turn and the skill would never load).
            # On eligibility, flatten the formatted context block into
            # the message body as a prefix (the injection FIFO carries
            # no metadata channel — the block travels IN the content)
            # and deliver via ``set_injection`` with the SAME
            # ``internal_agent:<caller_instance_id>`` provenance marker
            # the injection branch stamps (quick-win #1 convention).
            # The next ``agent_node`` pass drains it, exactly like a
            # plain mid-turn send.
            # Every other shape (graphless target, non-running status,
            # ``load_skill`` present, KeyError from the get-info
            # split-cache race documented above) keeps the original
            # busy-guard rejection — fail closed to pre-existing
            # behavior.
            _busy_fallback_eligible = False
            _fresh_status = None
            if task_context_text is not None and not load_skill_requested:
                try:
                    _fresh_status = manager.get_instance_info(
                        instance_id
                    ).get("status")
                except KeyError:
                    _fresh_status = None
                _busy_fallback_eligible = (
                    _fresh_status in INJECTION_ELIGIBLE_STATUSES
                    and manager.has_live_graph_task(instance_id)
                )
            if _busy_fallback_eligible:
                _flattened = (
                    task_context_text.rstrip("\n") + "\n\n" + message
                )
                manager.set_injection(
                    instance_id,
                    _flattened,
                    source=f"internal_agent:{current_instance_id}",
                )
                logger.warning(
                    "agent_send_message busy-guard fallback routed via "
                    "injection (context flattened inline)",
                    extra={
                        "event": "agent_send_message",
                        "caller_iid": current_instance_id,
                        "target_iid": instance_id,
                        "routed_via": "injection_busy_fallback",
                        "prior_status": prior_status,
                        "fresh_status": _fresh_status,
                        "content_len": len(_flattened),
                        "source": f"internal_agent:{current_instance_id}",
                    },
                )
                return (
                    f"Message injected into running target — the context "
                    f"block was flattened inline into the message body "
                    f"(injected, not enqueued: the target is mid-turn, so "
                    f"the durable queue rejected the enqueue; the next "
                    f"agent_node cycle will deliver the combined message "
                    f"to the live turn).\n\n"
                    f"Note: if the target is paused or the daemon "
                    f"restarts before delivery, an in-flight injected "
                    f"message may be dropped (pause-loss parity with the "
                    f"user messages API)."
                )
            logger.warning(
                "agent_send_message busy-guard rejection (target busy)",
                extra={
                    "event": "agent_send_message",
                    "routed_via": "busy_reject",
                    "caller_iid": current_instance_id,
                    "target_iid": instance_id,
                    "pending_count": stats["pending_count"],
                    "processing_count": stats["processing_count"],
                    "content_len": len(message),
                },
            )
            return (
                f"ERROR: Instance '{instance_id}' already has a message in progress. "
                f"Pending: {stats['pending_count']}, Processing: {stats['processing_count']}. "
                "Please wait for the current message to complete before sending another. "
                "Plain sends can inject mid-turn; load_skill requires the target to be free."
            )

        # ── Revive-once guard (quick-win #7, enqueue-revive only) ──────────
        # ``RECOVERY_GUIDANCE_HINT`` (daemon/services/error_reporting.py)
        # bounds child FAILURE revives to AT MOST ONE, then
        # spawn-a-replacement — previously LLM-enforced only. This makes
        # the bound mechanical on the agent-tool path: the manager keeps
        # an IN-MEMORY cumulative counter keyed by child instance id
        # (daemon restart resets it). Only revives whose prior status is
        # ERROR / FAILED consume the budget (see the SCOPE block below):
        # the FIRST ERROR / FAILED revive of a child is granted and burns
        # the budget; the NEXT agent-tool revive of any terminal kind,
        # once the budget is consumed, is refused with guidance mirroring
        # the hint's semantics. The refusal is a well-formed tool result
        # (never a raise) and returns BEFORE ``enqueue_message`` so a
        # refused send dispatches NOTHING. The user-API revive path
        # (daemon/services/instance_messaging.py) is a different
        # authority — it neither increments the counter nor is blocked by
        # it (spec quick-win #7, agent-tool-path-only).
        #
        # SCOPE (feature/fix-revive-guard-scope, 2026-09-05): the
        # per-child counter is only CONSUMED by revives whose prior
        # status is ERROR / FAILED. COMPLETED / TERMINATED revives
        # (the non-failure terminal states) are GRANTED without
        # incrementing the counter — they are normal follow-up turns on
        # a successful / cleanly-stopped child, not failure revives.
        # The refusal check (``counter >= 1``) stays unchanged; once a
        # real ERROR / FAILED revive has consumed the budget, the next
        # agent-tool revive of any terminal kind is refused. The
        # consume/no-consume decision lives in
        # ``InstanceManager.note_agent_tool_revive`` (scoped on
        # ``prior_status``), not here, so this call site stays a thin
        # refuse-then-enqueue-then-record sequencing glue.
        #
        # ORDERING (W2 + Polish#1): the refusal check sits AFTER the
        # queue-busy guard deliberately (a busy queue must not consume the
        # revive budget), and the counter increment sits AFTER the
        # successful ``enqueue_message`` call deliberately — an enqueue
        # failure must not consume the revive grant either. Both guards
        # leave the counter at zero on a given attempt; the FIRST
        # ERROR / FAILED revive is the meaningful (consuming) one and is
        # recorded only once the dispatch has actually gone through.
        if routed_via == "enqueue-revive":
            if manager.get_agent_tool_revive_count(instance_id) >= 1:
                return (
                    f"Refused: Instance '{instance_id}' has already "
                    f"been revived once and failed again. Spawn a "
                    f"replacement instance instead."
                )

        # Enqueue the message via worker pool (creates MessageQueue + Task atomically).
        # send_message is ALWAYS agent-to-agent (internal orchestration) and
        # therefore MUST NOT create a JobItem mirror — only external entry
        # points (POST /messages, chat adapters, scheduler) create JobItems.
        # The 06f500af-class bugs were caused by letting internal traffic
        # mint JobItems.
        result = await manager.enqueue_message(
            instance_id=instance_id,
            message=message,
            source=f"internal_agent:{current_instance_id}",
            metadata={"task_context": task_context_text} if task_context_text else None,
        )

        # Counter increment AFTER successful enqueue_message (Polish#1) —
        # the agent-tool revive grant is only consumed when the dispatch
        # has actually happened. A transient ``enqueue_message`` exception
        # above leaves the child eligible for a future revive attempt.
        #
        # SCOPE (fix-revive-guard-scope, 2026-09-05): single-sourced on
        # the canonical "REVIVE-ONCE GUARD (quick-win #7, scoped)" block
        # above. Mental model: a FAILURE-revive budget — ERROR / FAILED
        # prior consumes; ``prior_status`` flows from the routing
        # snapshot so the gate decides without a status re-read.
        if routed_via == "enqueue-revive":
            manager.note_agent_tool_revive(
                instance_id, prior_status=prior_status
            )
        message_id = result.message_id

        # Task 3b: provenance INFO logging at the call site (mirrors the
        # injection branch above; see the comment there for context).
        logger.info(
            "agent_send_message routed via enqueue",
            extra={
                "event": "agent_send_message",
                "caller_iid": current_instance_id,
                "target_iid": instance_id,
                "routed_via": routed_via,  # "enqueue" or "enqueue-revive"
                "prior_status": prior_status,
                "content_len": len(message),
                "source": f"internal_agent:{current_instance_id}",
            },
        )

        # Register a DependencyBus watcher so the parent is revived when
        # the child completes. Shared with ``convene_council`` /
        # ``convene_council_with_skill`` (any async spawn+enqueue that
        # should keep the parent in ``waiting_children`` until the child
        # reports back). The helper is a no-op when the target is NOT a
        # child of the sender.
        watcher_error = await _register_child_completion_watcher(
            manager, current_instance_id, instance_id, message_id
        )
        if watcher_error is not None:
            return watcher_error

        # Terminal-revive prefix (Task 4). All four terminal states
        # flow through the same ``enqueue_message`` path; only the
        # prefix text differs.
        prefix = (
            f"Instance was {prior_status} — revived and message dispatched. "
            if routed_via == "enqueue-revive"
            else ""
        )

        return (
            prefix
            + f"Message queued and sent to {instance_id}. The completion report "
            f"will be delivered to you automatically as a new message that "
            f"resumes your turn the moment the child finishes — do not poll or "
            f"sleep waiting for it. You may continue other work (spawn more "
            f"children, send more messages, etc.) in the meantime; when you "
            f"have nothing left to do, end your turn and the report will arrive "
            f"on its own. "
            # D4(iv) — the enqueue outcome is surfaced instead of being
            # swallowed (the ``status`` value + the marker-guard sentence
            # when the dispatch Task was skipped).
            + _format_enqueue_result_status(result)
        )

    send_message._full_doc_ = """Send a message to another instance.

Phase 1 (agent-instance-tools) routes the message through the same
delivery machinery as the user-facing HTTP API, based on the target's
status at the moment of invocation:

  * ``RUNNING`` (with a LIVE graph consumer — verified via
    ``Manager.has_live_graph_task``) → INJECTION via
    ``Manager.set_injection(...)``. The
    message lands in the target's live turn on the next ``agent_node``
    pass. Tool-pairing safety is preserved by the existing
    ``_ensure_tool_result_pairing`` guard at ``daemon/graph.py:2893``
    — no new guard site is added. Provenance (quick-win #1):
    agent-tool injected sends carry an
    ``internal_agent:<caller_instance_id>`` marker on the downstream
    ``HumanMessage.additional_kwargs["source"]``; user-API injected
    sends carry no ``source`` (back-compat). EXCEPTION: a send
    bearing ``load_skill`` or a non-empty ``context`` routes via
    ENQUEUE even for RUNNING — both parameters are enqueue-pipeline-only
    (the ``<meta>`` tag parser and the ``metadata`` channel live in
    ``enqueue_message``'s pipeline) and would be lost or land as raw
    tag text on the injection branch. BUSY-GUARD FALLBACK (2026-09-25):
    when such a context-bearing enqueue is rejected by the queue-busy
    guard (target mid-turn), the send falls back to injection with the
    context flattened inline into the message body — provided the
    target is still running with a live graph. ``load_skill`` sends are
    never flattened.

  * ``WAITING_CHILDREN`` → ENQUEUE via
    ``manager.enqueue_message(...)`` — a durable ``MessageQueue``
    + ``Task`` row, WC→RUNNING flip, real wake, first-class turn.
    The queued-wake message carries no ``injected_message`` marker
    (D5) and the busy gate (``get_queue_stats`` pending/processing
    > 0 → busy ERROR) trips during the enqueue→claim window when a
    WC target already has a queued wake (D6 busy-gate consequence).
    No W3 stranding caveat (the message is durable, not
    RAM-FIFO-volatile). B1 fix (2026-09-11): the legacy
    ``ENSEMBLE_WC_WAKE_ENQUEUE`` flag-OFF RAM-FIFO injection route
    was REMOVED entirely; WC ALWAYS routes through durable enqueue.
    EXCEPTION: a send bearing ``load_skill`` or a non-empty ``context``
    ALWAYS routes via ENQUEUE regardless of the flag — both parameters
    are enqueue-pipeline-only and would be lost on the injection branch.

  * ``COMPLETED`` / ``TERMINATED`` / ``ERROR`` / ``FAILED`` → REVIVE +
    ENQUEUE via the shared ``_prepare_enqueued_message`` path
    (``daemon/services/instance_messaging.py:1522-1540``). The tool
    result pre-pends ``"Instance was {prior_status} — revived and
    message dispatched."``
    REVIVE-ONCE GUARD (quick-win #7, scoped — feature/fix-revive-guard-scope
    2026-09-05; full semantics single-sourced on the manager's
    ``note_agent_tool_revive`` revive-guard): the counter is a
    FAILURE-revive budget — an in-memory cumulative counter keyed by
    child instance id (a daemon restart resets it; agent-tool path
    only). Mental model: only ERROR / FAILED prior revives consume it;
    COMPLETED / TERMINATED revives are free follow-up turns; once a
    real failure revive has burned the budget, the next agent-tool
    revive attempt of any terminal kind is refused (spawn a
    replacement); the user-API enqueue path neither increments the
    counter nor is blocked by it; the stale-counter refusal after a
    later COMPLETED transition is INTENTIONAL (one revive per error
    child).

  * ``IDLE`` / ``WAITING`` / ``QUEUED`` (and any other non-eligible
    non-terminal state) → ENQUEUE parity with the pre-Phase 1
    behavior.

  * ``PAUSED`` → REJECT. The agent-tool path deliberately does NOT
    auto-resume (architect §2-O1 R-O1 verdict). The ``messages`` HTTP
    route auto-resumes PAUSED targets — that asymmetry is intentional
    (human authority resumes; agent sends wait). No ``resume_instance``
    reference (no such tool exists; only ``Manager.pause_instance_cascade``
    / ``Manager.resume_instance_cascade`` are operator/lifecycle
    methods).

Empty / whitespace-only content is rejected before routing (Task 2c,
§7 #7) — a blank message injected into a live turn wastes an LLM
turn. The trim-check mirrors S4 at
``daemon/routers/messages.py:181-188``.

Ordering semantics (W5, architect §2-O4 R-O4):
    Delivery is FIFO but may interleave with concurrent senders — do not assume order between injection and enqueue. Injections land before child reports in the same wake-up turn.

Stranding-race exposure (R-O2 verbatim, leader decision b):
    In-flight injected messages share the same pause / clear /
    crash loss profile as the user messages API. The tool result for
    the injection branch surfaces this caveat verbatim — see the
    post-dispatch text returned for that branch.

Args:
    instance_id: The ID of the target instance.
    message: The message content to send. Must be non-empty after
        stripping whitespace.
    load_skill: Optional skill name (e.g. 'unit-test'). When provided,
        a ``<meta>{"load_skill": "<name>"}</meta>`` tag is appended to
        the message so the skill is injected into the recipient's
        context for clean 1:1 attribution. Omit or pass None for
        backward-compatible behavior (no meta-tag appended). Sends
        bearing ``load_skill`` always dispatch via the enqueue
        pipeline (the only path with a meta-tag parser) — even when
        the target is injection-eligible.
    context: Optional structured context dict to inject before the
        task message. Keys are free-form (suggested: 'files',
        'notes', 'plan_ref', 'conventions'). Values may be lists or
        strings. When provided and non-empty, formatted into a
        ``[SYSTEM CONTEXT: Task Context]`` block and injected as a
        separate HumanMessage BEFORE the task message. Omit or pass
        None for backward-compatible behavior (no context injected).
        Sends bearing a non-empty ``context`` always dispatch via the
        enqueue pipeline (the only path with a metadata channel for
        the context block) — see the busy-guard fallback above: on a
        busy mid-turn injection-eligible target, the context is
        flattened inline into the message body and injected.

Returns:
    A human-readable status string. The shape varies by routing
    branch:
      * ``"Message content is empty; nothing to send."``
        (trim-check reject — no dispatch).
      * ``"Instance '<id>' not found; no message dispatched."``
        (not-found — no dispatch).
      * ``"Instance '<id>' is PAUSED. …"`` (PAUSED reject —
        no dispatch; full text below).
      * ``"Message injected into {prior_status} target. …"``
        (injection branch — RUNNING only; B1 fix removed the WC
        injection route). Carries the W3 stranding caveat.
      * ``"Message queued and sent to <id>. The completion report …"``
        (enqueue branch — terminal-revive, non-eligible non-terminal,
        OR WAITING_CHILDREN under the B1 always-durable routing). The
        WC message is a durable wake turn — no stranding caveat, but
        the busy gate can trip if a wake is already queued (D6 busy-
        gate consequence — the ERROR text is verbatim:
        ``"ERROR: Instance '<id>' already has a message in
        progress. Pending: N, Processing: M. Please wait for the
        current message to complete before sending another."``).

Quietness: routing errors (not-found, paused, trim-check) return
a friendly message and NEVER raise. The calling LLM sees a
well-formed tool result and can reason about it.

Revert path: there is no flag revert path — B1 fix (2026-09-11)
REMOVED the ``ENSEMBLE_WC_WAKE_ENQUEUE`` flag and the legacy
RAM-FIFO injection route for WC entirely. WC ALWAYS routes through
durable enqueue.

Example outputs::

    # trim-check reject:
    "Message content is empty; nothing to send."

    # injection (RUNNING — flag OFF legacy path includes WC):
    "Message injected into running target. The next agent_node cycle
    will deliver it to the live turn.

    Note: if the target is paused or the daemon restarts before
    delivery, an in-flight injected message may be dropped
    (pause-loss parity with the user messages API)."

    # enqueue parity (terminal-revive, non-eligible non-terminal,
    # OR WAITING_CHILDREN under flag ON):
    "Message queued and sent to <id>. The completion report will be
    delivered to you automatically as a new message that resumes
    your turn the moment the child finishes — do not poll or sleep
    waiting for it."

    # terminal revive (COMPLETED / TERMINATED / ERROR / FAILED):
    "Instance was completed — revived and message dispatched. Message
    queued and sent to <id>. …"

    # revive-once refusal (SECOND agent-tool revive attempt after a
    # real ERROR / FAILED revive consumed the budget — no dispatch;
    # spawn a replacement instead. Same wording applies to a subsequent
    # COMPLETED / TERMINATED revive attempt when the counter is already
    # >= 1 from a prior failure revive — the accepted-edge case
    # documented at the call site):
    "Refused: Instance '<id>' has already been revived once
    and failed again. Spawn a replacement instance instead."

    # PAUSED reject (no dispatch):
    "Instance '<id>' is PAUSED. Paused instances cannot receive messages; delivery is rejected to respect the pause (operator/lifecycle intent). Wait for it to be resumed via the API/UI, or proceed with other work."

    # Busy gate (enqueue branch — D6 consequence; trips when a
    # WC target already has a queued wake during the enqueue→claim
    # window). EXCEPTION — busy-guard fallback (2026-09-25): a send
    # bearing non-empty ``context`` to a STILL-running, live-graph
    # target is instead injected with the context block flattened
    # inline into the message body; ``load_skill`` sends and
    # graphless / non-running targets keep the rejection:
    "ERROR: Instance '<id>' already has a message in progress.
    Pending: N, Processing: M. Please wait for the current message
    to complete before sending another. Plain sends can inject
    mid-turn; load_skill requires the target to be free."

    # busy-guard fallback success (context-bearing send, target
    # running with live graph, queue busy — injected, not enqueued):
    "Message injected into running target — the context block was
    flattened inline into the message body (injected, not enqueued:
    the target is mid-turn, so the durable queue rejected the
    enqueue; the next agent_node cycle will deliver the combined
    message to the live turn). …"
"""

    # ──────────────────────────────────────────────────────────────────
    # Phase 2 (agent-instance-tools) — ``subtree_messages`` read-only
    # subtree query. Registered in the ``instance`` category so
    # ``tools.allow: ["subtree_messages"]`` (narrow opt-in) OR
    # ``tools.allow: ["instance"]`` (whole-category) both grant access.
    # The default args mirror ``job_messages`` (job_queue.py:1447-1503)
    # for consistency across the tool surface.
    #
    # Authorization: ``_validate_subtree_target`` is the SINGLE
    # chokepoint — it calls ``manager.get_tree_ids_permanent(...)`` (the
    # leader-approved facade seam) and returns a ``(allowed, subtree_ids)``
    # tuple. The tool layer MUST NOT reach into
    # ``manager._instance_repository`` directly (D14).
    #
    # Reads: ``await manager.get_messages(iid)`` per subtree instance —
    # the canonical saver-based read (NOT the older graph-state path).
    # Per-instance errors are caught and warned; the whole query never
    # fails on a single bad instance.
    #
    # D12 (synthetic exclusion) is applied at RETRIEVAL time (not in the
    # formatter) so synthetic token costs never reach the agent.
    # ──────────────────────────────────────────────────────────────────
    @register_tool_category("instance")
    @tool
    async def subtree_messages(
        target_instance_id: str | None = None,
        filters: dict | None = None,
        limit: int = 50,
        offset: int = 0,
        max_instances: int = 20,
        cap_first_N_per_instance: int = 0,
        summary: bool = False,
    ) -> str:
        """Query messages across the caller's subtree. Read-only. Use tool_help("subtree_messages") for details."""
        # ── 1. Validate args ────────────────────────────────────────
        # Negative values are hard errors (clear invalid input). Values
        # above the clamps below are SILENTLY clamped to the cap — this
        # is documented in ``_full_doc_`` and matches the truncation
        # warning copy at step 6 below.
        if limit < 0:
            return (
                "ERROR: subtree_messages: limit must be >= 0 "
                f"(got {limit})."
            )
        if offset < 0:
            return (
                "ERROR: subtree_messages: offset must be >= 0 "
                f"(got {offset})."
            )
        if max_instances <= 0:
            return (
                "ERROR: subtree_messages: max_instances must be > 0 "
                f"(got {max_instances})."
            )
        if cap_first_N_per_instance < 0:
            return (
                "ERROR: subtree_messages: cap_first_N_per_instance "
                f"must be >= 0 (got {cap_first_N_per_instance})."
            )
        # W4 — input upper-bound clamps (silent, not errors). The
        # truncation warning at step 6 promises "<= 25" for
        # ``max_instances``; the helper enforces it here so the warning
        # is literally true against the working cap.
        if max_instances > _SUBTREE_MAX_INSTANCES_CAP:
            max_instances = _SUBTREE_MAX_INSTANCES_CAP
        if limit > _SUBTREE_LIMIT_CAP:
            limit = _SUBTREE_LIMIT_CAP
        # ``limit=0`` is the explicit "no rows" sentinel — emit the
        # per-instance block headers + filter/pagination metadata, but
        # return zero message rows. This is distinct from ``offset`` past
        # the end (which emits a "offset past end" warning); ``limit=0``
        # is a clean, expected query for "just show me the structure".

        filters = filters or {}
        if not isinstance(filters, dict):
            return (
                "ERROR: subtree_messages: filters must be a dict "
                f"(got {type(filters).__name__})."
            )

        # Canonical role filter — reject ``"human"``/``"ai"`` and other
        # non-canonical names per Phase 2 §7 #4. ``"system"`` is
        # allowed at the filter level but is heavily pruned at retrieval
        # time by the D12 helper (real descendant system messages are
        # dropped; caller's own system messages are kept).
        role_filter = filters.get("role")
        if role_filter is not None and role_filter != "":
            if role_filter not in _SUBTREE_CANONICAL_ROLES:
                return (
                    "ERROR: subtree_messages: filters.role must be one "
                    "of "
                    f"{sorted(_SUBTREE_CANONICAL_ROLES)} "
                    f"(canonical lowercase per daemon/utils.py:96), "
                    f"got {role_filter!r}. The pre-serialization names "
                    "'human' and 'ai' are NOT accepted."
                )

        child_filter = filters.get("child_instance_id")
        if child_filter is not None and not isinstance(child_filter, str):
            return (
                "ERROR: subtree_messages: filters.child_instance_id "
                f"must be a string, got {type(child_filter).__name__}."
            )

        status_filter = filters.get("status")
        if status_filter is not None and not isinstance(status_filter, str):
            return (
                "ERROR: subtree_messages: filters.status must be a "
                f"string, got {type(status_filter).__name__}."
            )

        # Combined-filter semantics: child_instance_id + target
        # together is an error UNLESS equal (the target-as-its-own-
        # descendant edge case where target == child_instance_id).
        if (
            child_filter is not None
            and target_instance_id is not None
            and child_filter != target_instance_id
        ):
            return (
                "ERROR: subtree_messages: filters.child_instance_id "
                f"({child_filter!r}) and target_instance_id "
                f"({target_instance_id!r}) must be equal when both are "
                "set."
            )

        # ── 2. Resolve subtree (single authz chokepoint) ─────────────
        allowed, subtree_ids = _validate_subtree_target(
            manager, current_instance_id, target_instance_id
        )
        if not allowed:
            return (
                "ERROR: subtree_messages: target_instance_id "
                f"{target_instance_id!r} is not in the caller's "
                "subtree, or the caller has no observable lineage. "
                "The tool can only read messages from instances the "
                "caller spawned (caller + descendants)."
            )

        # Resolve the canonical target: None → caller.
        resolved_target = target_instance_id or current_instance_id

        # ── 3. Cap enforcement: first N by instance_id sort ─────────
        # Sort the subtree by instance_id so the subset returned is
        # stable across calls (otherwise dict/set iteration order would
        # differ between Python sessions).
        # S1 (pre-merge security-council batch): prioritize the caller
        # so it ALWAYS survives the cap slice. A pure lexicographic
        # ``sorted()`` can push the caller off the end of the slice when
        # the caller_id sorts after the cap-many sibling ids (the
        # 100-instance fixture in tests/unit/tools/test_instance_tools.py
        # triggered this). The composite key ``(x != caller, x)`` puts
        # caller (False=0) first; the rest are tied and sort by ``x``.
        sorted_subtree = sorted(subtree_ids, key=lambda x: (x != current_instance_id, x))
        truncated_by_cap = len(sorted_subtree) > max_instances
        working_set = sorted_subtree[:max_instances]

        # ── 4. Status filter: gather via Semaphore(5) gather ────────
        status_map: dict[str, str | None] = {}
        if status_filter is not None:
            status_sem = asyncio.Semaphore(5)

            async def _fetch_status(iid: str) -> tuple[str, str | None]:
                async with status_sem:
                    # ``await asyncio.sleep(0)`` yields control to the
                    # event loop so the ``Semaphore(5)`` actually
                    # interleaves concurrent status fetches — without
                    # it, a purely sync body acquires+releases in the
                    # same tick and the semaphore is decorative.
                    # Behavior-neutral: does not change correctness or
                    # output; only makes the concurrency limit real.
                    await asyncio.sleep(0)
                    try:
                        info = manager.get_instance_info(iid)
                    except Exception as e:  # KeyError + defsive
                        logger.warning(
                            "subtree_messages: get_instance_info(%s) "
                            "failed: %s: %s",
                            iid, type(e).__name__, e,
                        )
                        return iid, None
                    if not isinstance(info, dict):
                        return iid, None
                    return iid, info.get("status")

            status_results = await asyncio.gather(
                *[_fetch_status(iid) for iid in working_set]
            )
            status_map = dict(status_results)

            working_set = [
                iid for iid in working_set
                if status_map.get(iid) == status_filter
            ]

        # ── 5. Per-instance read loop (get_messages once per iid) ───
        # Track-1 quick-win (checkpoint read-path plan, item 1): the
        # per-instance fetches run CONCURRENTLY via asyncio.gather
        # bounded by a Semaphore(5) — the same pattern as the status
        # filter at step 4 above. Invariants preserved exactly:
        #   (a) EXACTLY ONE checkpoint read per instance — the
        #       child_instance_id filter is applied BEFORE scheduling
        #       so filtered-out instances are NEVER read, and each
        #       scheduled instance gets exactly one ``get_messages``
        #       call (scheduling change only — no extra reads, no
        #       skipped instances);
        #   (b) DETERMINISTIC RESULT ORDER — ``asyncio.gather``
        #       preserves input-sequence order, so ``fetch_results``
        #       lines up 1:1 with the working set (caller-first, then
        #       lexicographic — identical to the historical sequential
        #       walk). No re-sort, no re-dedupe.
        read_sem = asyncio.Semaphore(5)

        async def _fetch_instance_messages(iid: str) -> tuple[str, list | None]:
            async with read_sem:
                # ``await asyncio.sleep(0)`` yields control to the
                # event loop so the ``Semaphore(5)`` actually
                # interleaves concurrent reads — without it, a purely
                # sync body acquires+releases in the same tick and the
                # semaphore is decorative. Behavior-neutral: does not
                # change correctness or output; only makes the
                # concurrency limit real.
                await asyncio.sleep(0)
                try:
                    return iid, await manager.get_messages(iid)
                except Exception as e:
                    logger.warning(
                        "subtree_messages: get_messages(%s) failed: %s: %s",
                        iid, type(e).__name__, e,
                    )
                    # Sentinel: mirrors the sequential behavior — this
                    # instance is skipped below, the whole query still
                    # succeeds.
                    return iid, None

        fetch_ids: list[str] = []
        for iid in working_set:
            # child_instance_id filter BEFORE the read so filtered-out
            # instances are NEVER read. The EXACTLY-one-read-per-
            # remaining-instance property holds for the post-filter
            # working set, not the pre-filter one — see the docstring
            # "Read path" section below for the full invariant.
            if child_filter is not None and child_filter != "":
                if iid != child_filter:
                    continue
            fetch_ids.append(iid)

        # ``asyncio.gather`` returns results in ARGUMENT order — the
        # pairing below is positional and deterministic.
        fetch_results = await asyncio.gather(
            *[_fetch_instance_messages(iid) for iid in fetch_ids]
        )

        collected: list[tuple[str, dict]] = []  # (instance_id, msg)
        for iid, msgs in fetch_results:
            if msgs is None:
                # Fetch failed — warning already logged inside the
                # fetch; skip this instance (sequential behavior).
                continue

            is_descendant = iid != current_instance_id
            if not isinstance(msgs, list):
                msgs = []

            # D12 exclusion at retrieval time (per §3b).
            msgs = _filter_subtree_messages(msgs, is_descendant=is_descendant)

            # Role filter applied AFTER D12 so callers that filter
            # for "system" on their OWN subtree still see something
            # (the caller's system prompt is kept by D12).
            if role_filter is not None and role_filter != "":
                msgs = [m for m in msgs if m.get("role") == role_filter]

            # Per-instance breadth cap (cap_first_N_per_instance > 0):
            # take the first N per instance BEFORE global pagination
            # (matches job_messages behavior at job_queue.py).
            if cap_first_N_per_instance > 0 and len(msgs) > cap_first_N_per_instance:
                msgs = msgs[:cap_first_N_per_instance]

            for m in msgs:
                collected.append((iid, m))

        # ── 6. Global pagination across merged collection ───────────
        # Compaction is destructive — pre-compaction messages are
        # replaced by ``RemoveMessage`` sentinels + a SystemMessage
        # summary (daemon/compaction.py:1036-1070). Offsets returned
        # today may not correspond to the same messages tomorrow.
        # This is documented behavior, NOT a bug; agents MUST re-query
        # after a compaction if they need stable pagination.
        # W4 — ``limit=0`` is the explicit "no rows" sentinel: emit
        # the per-instance block headers + filter/pagination metadata,
        # but return zero message rows. ``limit>0`` applies the global
        # cap; ``limit==0`` produces an empty window (distinct from
        # ``offset`` past the end, which emits the "offset past end"
        # warning below).
        total_collected = len(collected)
        if limit > 0:
            end = offset + limit
        else:
            # ``limit == 0`` (the sentinel) → empty window. Negative
            # values are rejected at step 1.
            end = offset
        window = collected[offset:end]

        has_more = (offset + len(window)) < total_collected
        if offset > 0 and not window:
            warning_lines = [
                f"WARNING: offset={offset} is past the end of the "
                f"current collection ({total_collected} messages). "
                "This is often caused by a compaction event between "
                "queries — re-query with offset=0 to see the current "
                "state."
            ]
        elif has_more:
            warning_lines = []
        else:
            warning_lines = []

        if truncated_by_cap:
            warning_lines.append(
                f"WARNING: subtree has {len(sorted_subtree)} "
                f"instances; only the first {max_instances} (sorted "
                "by instance_id) were queried. Increase max_instances "
                "(<= 25) to inspect the rest, or split the query "
                "across multiple targets."
            )

        # ── 7. Render per-instance blocks (job_messages style) ──────
        # Group by instance_id for human readability. Sort by
        # instance_id for stable output.
        # W4 — ``limit=0`` is the explicit "no rows" sentinel: emit
        # the per-instance block headers for EVERY working-set
        # instance (so the structure is visible to the caller), with
        # zero message lines under each. Non-zero limit: same as
        # before — only instances that contributed messages get a
        # block.
        per_instance: dict[str, list[dict]] = {}
        for iid, m in window:
            per_instance.setdefault(iid, []).append(m)

        block_lines: list[str] = []
        block_lines.append(
            f"subtree_messages(target={resolved_target!r}, "
            f"limit={limit}, offset={offset}, "
            f"max_instances={max_instances}, "
            f"cap_first_N_per_instance={cap_first_N_per_instance}, "
            f"summary={summary}, "
            f"filters={filters!r})"
        )
        block_lines.append(
            f"subtree_size={len(sorted_subtree)} "
            f"(returned {len(working_set)} after caps/filter)"
        )
        block_lines.append(
            f"messages={len(window)} of {total_collected} collected"
        )

        # W4 — ``limit=0`` sentinel: render headers for the entire
        # working set, not just instances with messages. Use ``set``
        # union so we get both populated-block instances AND empty-
        # working-set instances (limit=0 case).
        render_keys: set[str] = set(per_instance.keys())
        if limit == 0:
            render_keys |= set(working_set)

        for iid in sorted(render_keys):
            block_lines.append("")
            block_lines.append(f"=== instance_id: {iid} ===")
            for m in per_instance.get(iid, []):
                block_lines.append(_render_subtree_message(m, summary=summary))

        output = "\n".join(block_lines)

        # ── 8. Output ceiling with tail-truncate + warning ──────────
        if len(output) > _SUBTREE_OUTPUT_CEILING_CHARS:
            truncated_at = _SUBTREE_OUTPUT_CEILING_CHARS
            output = (
                output[:truncated_at]
                + "\n\n[output truncated at "
                f"{_SUBTREE_OUTPUT_CEILING_CHARS} chars; "
                "reduce limit, lower max_instances, or set "
                "summary=True to fit.]"
            )
            warning_lines.append(
                "Output exceeded the "
                f"{_SUBTREE_OUTPUT_CEILING_CHARS}-char ceiling "
                "and was tail-truncated."
            )

        if warning_lines:
            output = output + "\n\n" + "\n".join(warning_lines)

        return output

    subtree_messages._full_doc_ = """Query messages across the caller's subtree (read-only).

Phase 2 (agent-instance-tools): a parent agent can introspect the
conversation history of every instance it spawned (children,
grandchildren, great-grandchildren, …), strictly scoped to its own
subtree. Useful for post-mortem review of a delegated plan, audit of a
multi-step workflow, or surface-rendering the context a descendant was
operating under.

Authorization
-------------

The tool can ONLY read messages from instances in the CALLER'S subtree.
Subtree is defined by a Python-side BFS over ``instances.parent_id``
(permanent lineage — survives completion, error, terminate, revive;
``daemon/repositories/instance/repository.py:428-492``, depth-capped
256). The ``instance_hierarchy`` working set is NOT consulted — it is
transient and gets drained at terminate / child_reports / error paths.

  * ``target_instance_id=None`` → caller's OWN subtree (no root-walk).
  * ``target_instance_id=`` some descendant → that descendant's subtree.
  * ``target_instance_id`` outside the caller's subtree → permission
    error.

This is the AUTHORIZATION — there is no separate per-instance ACL.
Cross-subtree queries are rejected at retrieval time. The tool layer
calls the leader-approved facade ``Manager.get_tree_ids_permanent(...)``
— it MUST NOT reach into ``manager._instance_repository`` directly (D14).

Synthetic-message exclusion (D12, §3b)
---------------------------------------

When the resolved target ≠ caller (i.e. reading a descendant's
messages), the tool DROPS at retrieval time:

  * every ``is_synthetic=True`` message (the per-turn context rebuild
    emitted by ``GET /messages``);
  * every ``message_id`` prefixed ``synthetic-system-`` /
    ``synthetic-context-`` (``daemon/persistence.py:437, 669``);
  * every REAL ``role="system"`` message authored by the descendant
    (descendant system prompts are persona-privileged and not
    shareable);
  * every persisted ``[SYSTEM CONTEXT: …]``-prefixed ``role="user"``
    context-injection HumanMessage authored by the descendant. W1
    INTERIM RESOLUTION — the descendant filter now drops these via
    the structured ``injected_message=True`` marker surfaced by
    ``daemon.utils.serialize_message`` (W1 batch, utils.py:181-209).
    Every ``[SYSTEM CONTEXT: …]`` block is emitted as a HumanMessage
    at the descendant's turn-injection seam
    (``daemon/graph.py`` agent_node FIFO drain + report drain,
    ``daemon/services/context_messages._make_context_message``, and
    ``daemon/services/instance_messaging`` task-context injection) —
    all stamp ``injected_message=True`` in ``additional_kwargs``. The
    literal-prefix content match that this docstring described as the
    INTERIM fix is REMOVED (the W1 deferred follow-up is now
    complete; see ``decisions.md`` D12 addendum removal-criterion
    disposition). The structured marker also eliminates the false-
    positive risk where legitimate user messages that quote
    ``"[SYSTEM CONTEXT:"`` mid-text were at risk of being dropped by
    a future prefix-rewriter / normalize step.

The filter happens at retrieval time — not in the formatter — so
synthetic token costs never reach the agent. When the resolved target
== caller, the caller's own system messages are KEPT (they are part of
the caller's own context). The structured ``injected_message`` filter
is also NOT applied to the caller — the caller's own context
injections are its own context and must remain visible to it.

Read path
---------

Each subtree instance is read ONCE via ``await manager.get_messages(iid)``
(the canonical saver-based read; ``daemon/routers/instances.py:1422-1489``
and ``daemon/tools/job_queue.py:1470`` ride the same path). The thread
config is built inside ``get_instance_messages``
(``daemon/persistence.py:309``). The older graph-state path is
explicitly NOT used here — that API does not exist; this tool reads via
the saver/checkpoint machinery only (regression guard against the
broken API reappearing). The per-instance reads are SCHEDULED
concurrently — ``asyncio.gather`` bounded by ``Semaphore(5)`` — but the
exactly-once-per-instance and deterministic-output-order invariants are
unchanged (gather preserves argument order; Track-1 quick-win, item 1).

When ``filters.child_instance_id`` is set, the membership check runs
BEFORE ``get_messages`` so filtered-out instances are never read —
the EXACTLY-one-read-per-remaining-instance property holds for the
post-filter working set, not the pre-filter one.

Per-instance errors are caught and warned; the whole query never fails
because one descendant has a missing / corrupt checkpoint.

Status filter
-------------

When ``filters.status`` is set, the tool calls
``manager.get_instance_info(iid)`` per working-set instance under
``asyncio.Semaphore(5)``. The N× call fan-out is acceptable for v1
(no bulk ``get_many_by_ids()`` exists in the facade today).

Pagination
----------

  * ``limit`` (default 50) — GLOBAL cap across the merged collection
    (NOT per-instance), matching ``job_messages``
    (``daemon/tools/job_queue.py:1447-1503``).
  * ``offset`` (default 0) — GLOBAL offset across the merged collection.
  * ``cap_first_N_per_instance`` (default 0) — when > 0, take only the
    first N messages from each instance BEFORE global pagination. Useful
    for breadth-first sampling.

KNOWN LIMITATION — compaction offset instability:

  Context compaction (``daemon/compaction.py:1036-1070``) is
  destructive: pre-compaction messages are replaced by ``RemoveMessage``
  sentinels + a SystemMessage summary. ``offset/limit`` returned today
  may not correspond to the same messages tomorrow. Agents MUST re-query
  with ``offset=0`` after observing unexpected pagination behavior.

Token safety
------------

  * Per-message content (full mode) is truncated to 200 chars + ellipsis.
  * ``ToolMessage`` is redacted to ``[tool_name] <first 100 chars of args>``
    — the raw tool-output ``content`` is OMITTED (it would otherwise
    dominate the token budget). The tool ``name`` itself is capped at
    64 chars + ellipsis (``_SUBTREE_TOOL_NAME_MAX_CHARS``), and the
    joined ``tools=…`` / ``(tools: …)`` summary string is capped at
    200 chars + ellipsis (``_SUBTREE_TOOLS_JOINED_MAX_CHARS``) so a
    misconfigured long tool name or a message with many tool calls
    cannot dominate the rendered line (pre-merge security-council
    batch W3).
  * Per-instance cap: ``max_instances=20`` (default). Values above the
    hard clamp ``_SUBTREE_MAX_INSTANCES_CAP=25`` are silently clamped
    to 25. When the subtree exceeds the cap, the first 20 instances
    (caller FIRST, then lexicographic by ``instance_id`` — caller is
    never pushed off the slice by lexicographic ordering) are returned
    + a warning. The caller is prioritized via the composite sort key
    ``(x != caller, x)`` (S1).
  * Output ceiling: ~8000 chars. Tail-truncated with a warning; reduce
    ``limit``, lower ``max_instances``, or set ``summary=True`` to fit.
  * ``summary=True`` mode (default False) emits ONLY
    ``[role] (created_at) tools=… <first 80 chars of content>`` per
    message — drops tool-output content and reduces output budget
    ~80% versus full mode. Defense-in-depth: tool-marker messages
    (non-canonical role + ``type="tool"`` / ``tool_call_id`` /
    ``_call_id``) are redacted via ``_summarize_tool_message`` even in
    summary mode — the redacted preview, not the raw content (W2).

Args:
    target_instance_id: Root of subtree to query. ``None`` = caller's
        own subtree (no root-walk).
    filters: ``{"role": str, "child_instance_id": str, "status": str}``.
        All three keys are optional; combined with AND semantics. Roles
        MUST be the canonical lowercase ``"user" | "assistant" |
        "tool" | "system"`` (``daemon/utils.py:96``) — ``"human"`` and
        ``"ai"`` are NOT accepted.
    limit: Global message cap across the merged collection
        (default 50). Values above ``_SUBTREE_LIMIT_CAP=500`` are
        silently clamped to 500 (W4). Negative values are an ERROR.
        ``limit=0`` is the explicit "no rows" sentinel — emit the
        per-instance block headers + filter/pagination metadata, but
        return zero message rows.
    offset: Global offset across the merged collection (default 0).
    max_instances: Total instance cap (default 20). Values above
        ``_SUBTREE_MAX_INSTANCES_CAP=25`` are silently clamped to 25
        (W4); the truncation-warning copy "(<= 25)" is literally
        true against the working cap. Non-positive values are an ERROR.
    cap_first_N_per_instance: When > 0, take only the first N messages
        per instance before global pagination (default 0 = no
        per-instance cap).
    summary: When True, emit metadata-only mode (default False).

Returns:
    A human-readable string of per-instance blocks (matches the
    ``job_messages`` output style). Warnings are appended at the end
    (compaction-instability notice, cap truncation, output-ceiling
    truncation). On permission error (target outside subtree, missing
    caller lineage), returns an ``ERROR: subtree_messages: ...`` line —
    no partial output, no leak.

Example outputs::

    subtree_messages(target=None, limit=10, summary=True)

    subtree_messages(target='i-grandchild-7', filters={"role": "assistant"})

    subtree_messages(target=None, filters={"child_instance_id": "i-child-3"})
"""

    # ──────────────────────────────────────────────────────────────────
    # #5 (agent-instance-tools follow-up) — ``subtree_status`` read-only
    # token-cheap subtree OVERVIEW. One call replaces N×
    # get_instance_info when a parent just needs who-is-in-what-state
    # across its subtree. Registered in the ``instance`` category so
    # ``tools.allow: ["subtree_status"]`` (narrow opt-in) OR
    # ``tools.allow: ["instance"]`` (whole-category) both grant access.
    #
    # Authorization: SAME single chokepoint as subtree_messages —
    # ``_validate_subtree_target`` → ``manager.get_tree_ids_permanent``
    # (D14: no tool-layer reach-ins into repositories).
    #
    # Reads: per-instance metadata via ``manager.get_instance_info``
    # (N× small PK reads, the documented v1 fan-out precedent from
    # subtree_messages' status filter — no bulk facade exists) + ONE
    # batched PENDING + RUNNING count query via
    # ``manager.count_pending_and_running_tasks_by_instance``
    # (grouped GROUP BY — never N per-instance count queries).
    #
    # The combined pending+running facade is the v2 read surface; the
    # legacy ``count_pending_tasks_by_instance`` (pending-only) is
    # preserved as a backward-compat seam. Both facades delegate to
    # ``TaskRepository`` and degrade to ``{}`` when the repo is
    # uninitialized (mirrors the pre-v2 D14 reach-in's degradation
    # path, now routed through the manager facade — stability-backlog
    # row 4 columns queued/running).
    #
    # No message content is read; ``get_messages`` /
    # ``serialize_message`` are NOT involved (token-cheap is the point).
    # ──────────────────────────────────────────────────────────────────
    @register_tool_category("instance")
    @tool
    async def subtree_status(
        target_instance_id: str | None = None,
        status_filter: str = "all",
        max_instances: int = _SUBTREE_STATUS_DEFAULT_MAX_INSTANCES,
    ) -> str:
        """One-call, read-only overview of the caller's subtree (per-row: iid / agent / status / age / queued / running). Use tool_help("subtree_status") for details."""
        # ── 1. Validate args ────────────────────────────────────────
        # Mirrors the subtree_messages convention: hard errors for
        # structurally invalid input, SILENT clamp above the hard cap.
        if max_instances <= 0:
            return (
                "ERROR: subtree_status: max_instances must be > 0 "
                f"(got {max_instances})."
            )
        if not isinstance(status_filter, str):
            return (
                "ERROR: subtree_status: status_filter must be a string "
                f"(got {type(status_filter).__name__})."
            )
        if max_instances > _SUBTREE_STATUS_MAX_INSTANCES_CAP:
            max_instances = _SUBTREE_STATUS_MAX_INSTANCES_CAP

        # ── 2. Resolve subtree (single authz chokepoint) ────────────
        allowed, subtree_ids = _validate_subtree_target(
            manager, current_instance_id, target_instance_id
        )
        if not allowed:
            return (
                "ERROR: subtree_status: target_instance_id "
                f"{target_instance_id!r} is not in the caller's "
                "subtree, or the caller has no observable lineage. "
                "The tool can only report on instances the caller "
                "spawned (caller + descendants)."
            )
        resolved_target = target_instance_id or current_instance_id

        # ── 3. Cap: caller-first, then stable id order (S1 lesson) ──
        # Composite key (x != caller, x) so the caller row ALWAYS
        # leads (and survives the cap slice); the rest sort by id.
        sorted_subtree = sorted(
            subtree_ids, key=lambda x: (x != current_instance_id, x)
        )
        truncated_by_cap = len(sorted_subtree) > max_instances
        working_set = sorted_subtree[:max_instances]

        # ── 4. Per-instance metadata read (skip + warn on error) ────
        # One PK read per working-set instance via the facade — the
        # documented N× v1 precedent (subtree_messages status filter);
        # a bad instance never fails the whole overview.
        rows: list[tuple[str, dict]] = []
        for iid in working_set:
            try:
                info = manager.get_instance_info(iid)
            except Exception as e:  # KeyError + defensive
                logger.warning(
                    "subtree_status: get_instance_info(%s) failed: "
                    "%s: %s",
                    iid, type(e).__name__, e,
                )
                continue
            if not isinstance(info, dict):
                continue
            rows.append((iid, info))

        # ── 5. status_filter: exact, case-insensitive ───────────────
        # Match semantics are deliberately simple: lowercased EXACT
        # equality against the canonical status string (e.g.
        # "running", "waiting_children"). ``"all"`` (default) disables
        # filtering. Applied AFTER the cap (mirrors the
        # subtree_messages cap-then-filter ordering) — increase
        # max_instances or drill into a target when the cap hides
        # matching rows.
        if status_filter.lower() != "all":
            wanted = status_filter.lower()
            rows = [
                (iid, info)
                for iid, info in rows
                if str(info.get("status") or "").lower() == wanted
            ]

        # ── 6. ONE batched PENDING + RUNNING count query ───────────
        # Facade path — see the comment block above. The repo method's
        # return shape is ``{iid: {"pending": N, "running": M}}``;
        # instances with zero of both are OMITTED (GROUP BY omits
        # empty groups), so ``dict.get(iid, {"pending": 0,
        # "running": 0})`` is the safe default. The facade degrades
        # to ``{}`` (zero queued / zero running) when the repo is
        # uninitialized — the tool then renders every row with 0/0
        # counts (no partial output, no crash).
        counts_map: dict[str, dict[str, int]] = {}
        if rows:
            try:
                counts_map = (
                    manager.count_pending_and_running_tasks_by_instance(
                        [iid for iid, _ in rows]
                    )
                )
            except Exception as e:
                logger.warning(
                    "subtree_status: "
                    "count_pending_and_running_tasks_by_instance "
                    "failed: %s: %s",
                    type(e).__name__, e,
                )
                counts_map = {}

        # ── 7. Render compact table ─────────────────────────────────
        now = datetime.now(timezone.utc)
        header_lines = [
            f"subtree_status(target={resolved_target!r}, "
            f"status_filter={status_filter!r}, "
            f"max_instances={max_instances})",
            f"subtree_size={len(sorted_subtree)} "
            f"(returned {len(rows)} after caps/filter)",
            f"{'iid':<8}  {'agent':<{_SUBTREE_STATUS_AGENT_MAX_CHARS}} "
            f"{'status':<{_SUBTREE_STATUS_STATUS_WIDTH}} "
            f"{'age':>4}  {'queued':>6}  {'running':>7}",
        ]
        row_lines: list[str] = []
        for iid, info in rows:
            agent = _render_subtree_status_agent_cell(info)
            status = str(info.get("status") or "unknown")
            age = _render_relative_age(info.get("last_activity_at"), now=now)
            # The new combined shape — `queued` and `running` are
            # both surfaced so a busy RUNNING child does not render
            # as 0 (stability-backlog row 4, Finding-3). Both columns
            # default to 0 when the instance is missing from the
            # grouped result (zero of both → GROUP BY omits).
            bucket = counts_map.get(
                iid, {"pending": 0, "running": 0}
            )
            queued = int(bucket.get("pending", 0))
            running = int(bucket.get("running", 0))
            row_lines.append(
                f"{iid[:8]:<8}  {agent:<{_SUBTREE_STATUS_AGENT_MAX_CHARS}} "
                f"{status:<{_SUBTREE_STATUS_STATUS_WIDTH}} "
                f"{age:>4}  {queued:>6}  {running:>7}"
            )
        if not row_lines:
            row_lines.append("(no matching instances)")

        output = "\n".join(header_lines + row_lines)

        # ── 8. Truncation notice + output ceiling (defense) ─────────
        warning_lines: list[str] = []
        if truncated_by_cap:
            warning_lines.append(
                f"WARNING: subtree has {len(sorted_subtree)} "
                f"instances; only the first {max_instances} (caller "
                "first, then instance_id order) were reported. No "
                "pagination in v1 — re-query with a "
                "target_instance_id to inspect a specific "
                "descendant's subtree."
            )
        if len(output) > _SUBTREE_STATUS_OUTPUT_CEILING_CHARS:
            output = (
                output[:_SUBTREE_STATUS_OUTPUT_CEILING_CHARS]
                + "\n\n[output truncated at "
                f"{_SUBTREE_STATUS_OUTPUT_CEILING_CHARS} chars; "
                "lower max_instances to fit.]"
            )
            warning_lines.append(
                "Output exceeded the "
                f"{_SUBTREE_STATUS_OUTPUT_CEILING_CHARS}-char ceiling "
                "and was tail-truncated."
            )

        if warning_lines:
            output = output + "\n\n" + "\n".join(warning_lines)

        return output

    subtree_status._full_doc_ = """One-call, read-only overview of the caller's subtree (#5).

Token-cheap coordination primitive: ONE tool call returns a compact,
table-like row per instance (caller + every descendant) — replacing
N× get_instance_info calls when a parent just needs to see who is
running / waiting / stuck in its subtree. No message content is ever
read or rendered (use ``subtree_messages`` to drill into history).

Authorization
-------------

Same single chokepoint as ``subtree_messages``: the tool can ONLY
report on instances in the CALLER'S subtree, enumerated via the
facade ``Manager.get_tree_ids_permanent(...)`` (permanent
``parent_id`` lineage, Python-side BFS, depth-capped 256 — see
``daemon/repositories/instance/repository.py:428-492``). The tool
layer never touches repositories directly (D14): the combined
PENDING + RUNNING count query below is routed through the
``Manager.count_pending_and_running_tasks_by_instance`` facade
(stability-backlog row 4 columns queued/running), which degrades
to ``{queued: 0, running: 0}`` per row when the underlying repo is
uninitialized.

  * ``target_instance_id=None`` → caller's OWN subtree (default).
  * ``target_instance_id=`` some descendant → that descendant's
    subtree (drill-down; also the remedy when the instance cap
    truncates a large subtree).
  * ``target_instance_id`` outside the caller's subtree → clear
    ``ERROR: subtree_status: ...`` refusal, no partial output.

Row format
----------

    <iid[:8]>  <agent (<=24 chars)>  <status>  <age>  <queued>  <running>

  * ``iid`` — first 8 chars of the instance_id (house short form).
  * ``agent`` — ``agent_name`` (fallback ``agent_id``), capped at 24
    chars with a ``…`` truncation marker.
  * ``status`` — canonical lowercase InstanceStatus (e.g. ``running``,
    ``waiting_children``, ``completed``).
  * ``age`` — RELATIVE age of ``last_activity_at``: ``now`` (< 60s;
    refreshed per activity), ``14m`` (< 60m), ``2h`` (< 24h), ``3d``
    (older). ``-`` when unknown/None.
  * ``queued`` — count of PENDING tasks for that instance (queued
    work that will wake it on the next dispatch). Right-aligned,
    width 6.
  * ``running`` — count of RUNNING tasks for that instance
    (in-flight work the child is actively processing). Right-aligned,
    width 7. Stability-backlog row 4 / Finding-3: the ``running``
    column closes the false-idle gap — a busy child previously
    rendered ``pending=0`` because pending counts only covered
    queued work.

    Both counts come from ONE batched grouped query via the
    ``Manager.count_pending_and_running_tasks_by_instance`` facade
    (delegating to
    ``TaskRepository.count_pending_and_running_by_instance_ids``,
    conditional aggregation: ``COUNT(CASE WHEN status='pending'
    THEN 1 END)`` paired with the running bucket on the same
    GROUP BY). The ``task`` table is the read model — agent-to-agent
    dispatch (``send_message`` → ``enqueue_message``) creates Task
    rows directly (no job-queue mirror row), so ``job_queue_items``
    would miss agent-sent work entirely. PAUSED tasks are excluded
    from both columns (a paused instance is visible via its
    ``status`` column). The terminal-jobitem orphan guard (the
    correlated ``NOT EXISTS`` on ``job_id == work_id``,
    ``admission_state`` in ``{done, dead}``) closes the drift
    window instantly (reviewer Finding 1, 2026-08-28) — it applies
    to BOTH counts deliberately (RUNNING + a terminal-jobitem is a
    crash orphan between the job's terminal write and task
    reconciliation, not a live child).

Ordering, caps, filter
----------------------

  * Rows are ordered CALLER-FIRST, then stable instance_id order
    (sort key ``(x != caller, x)`` — the subtree_messages S1 lesson).
  * ``max_instances`` (default 50) caps rows; values above 200 are
    silently clamped to 200 (statuses are one short row each, hence
    the higher cap vs subtree_messages' 25). NO pagination in v1 —
    a truncation WARNING names the true subtree size and points at
    the target drill-down.
  * ``status_filter`` (default ``"all"``): lowercased EXACT match
    against the canonical status string (e.g. ``"RUNNING"`` matches
    ``running``). Applied AFTER the cap (subtree_messages ordering
    precedent) — when a filtered query returns fewer rows than
    expected, increase ``max_instances`` or drill into a target.

Read-only guarantee
-------------------

The tool performs no state mutation: no enqueue, no dispatch, no
status writes, no lock acquisition. Per-instance metadata errors are
skipped + WARN-logged (the row is omitted); the whole overview never
fails on one bad instance. Output is bounded: each row is capped by
its column widths (~73 chars: 8 iid + 2 + 24 agent + 1 + 16 status +
1 + 4 age + 2 + 6 queued + 2 + 7 running), with a defense-in-depth
16000-char tail-truncation ceiling.

Args:
    target_instance_id: Root of the subtree to report on. ``None`` =
        the caller's own subtree (default).
    status_filter: ``"all"`` (default) or a canonical status string;
        matching is EXACT after lowercasing both sides (documented
        simple semantics — no fuzzy/prefix matching).
    max_instances: Row cap (default 50). ``<= 0`` is an ERROR;
        values above 200 are silently clamped to 200.

Returns:
    A compact plain-text table (header block + one row per instance),
    with WARNING lines appended when the cap truncated the subtree or
    the output ceiling fired. On permission error (target outside the
    caller's subtree, missing caller lineage) returns an
    ``ERROR: subtree_status: ...`` line — no partial output, no leak.

Example outputs::

    subtree_status()

    subtree_status(status_filter="running")

    subtree_status(target_instance_id="i-branch-a", max_instances=200)
"""

    @register_tool_category("instance")
    @tool
    async def terminate_instance(instance_id: str) -> dict:
        """Terminate an instance. Use with caution. Use tool_help("terminate_instance") for details."""
        # Validate instance exists with fuzzy matching for typos
        try:
            await _resolve_instance_id(manager, instance_id)
        except ValueError as e:
            return {"error": str(e), "terminated": False}
        result = await manager.terminate_instance(instance_id)
        return {"terminated": result}
    
    terminate_instance._full_doc_ = """Terminate an instance. Use with caution.

Args:
    instance_id: The ID of the instance to terminate

Returns:
    dict with "terminated" key: {"terminated": True} on success, {"error": ..., "terminated": False} on error
"""

    # ── pause_instance / resume_instance (agent-pause-resume-tools) ──
    #
    # THIN WRAPPERS over the same service layer the HTTP API uses —
    # semantics live in the service, NOT here. All cascade / lineage /
    # idempotency behavior comes for free by delegating to the manager
    # facade; this closure only adds existence + project-scoped access
    # checks and mirrors the HTTP handlers' call shape exactly:
    #
    #   * POST /api/instances/{id}/pause  (daemon/routers/instances.py:653)
    #     → manager.pause_instance_cascade(id)  (daemon/manager.py:9562)
    #   * POST /api/instances/{id}/resume (daemon/routers/instances.py:684)
    #     → manager.resume_processing_job(target, silent=False) +
    #       manager.resume_instance_cascade(id)  (daemon/manager.py:9602)
    #       + manager.resume_processing_job(child, silent=True) per
    #       non-target child
    #
    # Invariants (VERIFIED in the service — do NOT duplicate here):
    #   * Cascade pauses/resumes the WHOLE instance lineage
    #     (instance_lifecycle.py:3041 pause / :3614 resume; both
    #     enumerate via repo.get_cascade_tree_ids so the
    #     ENSEMBLE_CASCADE_LINEAGE kill-switch is honored).
    #   * Pausing a child with a waiting ancestor pauses the whole
    #     tree (cascade_to_root=True default — lifecycle.py:3062-3078).
    #   * Already-paused / terminal / never-dispatched nodes are
    #     skipped idempotently into skipped_ids (lifecycle.py:3162-3256
    #     per-node classification; resume side lifecycle.py:3686-3690).
    #   * Resume of a running-turn instance spins a message job to
    #     continue the turn → status "resuming" (manager.py:10567).
    #   * Resume of a parked parent via the silent child lane returns
    #     status "silent_resume" (internal_child_noop §9.3,
    #     manager.py:10021); a WAITING_CHILDREN parent + silent wake is
    #     enqueued durably (B2, manager.py:~9970-10019) — statuses are
    #     passed through VERBATIM, never re-interpreted here.
    #
    # Pre-restart choreography (the reason these tools exist): pause
    # in-flight instance work BEFORE a daemon restart (turns checkpoint
    # at node boundaries and survive), then resume_instance after the
    # daemon returns. Proven in production — two paused instances
    # carried through a restart with zero context loss.

    @register_tool_category("instance")
    @tool
    async def pause_instance(
        instance_id: Annotated[str, Field(description="The ID of the instance to pause (its whole lineage pauses with it)")],
        reason: Annotated[str | None, Field(description="Optional free-text reason; persisted in the instance-ops audit ledger for audit")] = None,
    ) -> dict:
        """Pause an instance and cascade to its lineage (resumable). Use tool_help("pause_instance") for details."""
        # Mirror the HTTP endpoint's write-paused migration gate
        # (routers/instances.py ``pause_instance``) — parity, not re-implementation.
        if getattr(manager, "is_write_paused", False):
            return {"error": "Writes are paused for database migration", "paused": False}
        # Existence check — same KeyError contract as the endpoint's 404.
        try:
            await manager.get_instance(instance_id)
        except KeyError:
            return {"error": f"Instance not found: {instance_id}", "paused": False}
        # Access control: project-scoped check (same pattern as job_messages /
        # job_inject — see _check_instance_project_access above).
        deny = _check_instance_project_access(manager, current_instance_id, instance_id)
        if deny is not None:
            return deny
        # FIX: do NOT forward the free-text reason into the graph-level
        # SuspensionReason enum (SuspendTurn validates against that enum and
        # raises ValueError on any non-enum value). The suspension itself
        # always uses the service default (paused_external). The operator's
        # free text is persisted in the audit channel instead.
        audit = None
        try:
            audit = _audit_repo_for(manager)
        except Exception:  # noqa: BLE001 — audit is best-effort here
            audit = None

        # GAP-2: gate the audit write on a NON-EMPTY reason. With reason
        # absent the behaviour must be byte-identical to today (no audit row).
        row_id = None
        if audit is not None and reason:
            try:
                row_id = audit.write_audit_ahead(
                    action="pause_instance",
                    target=instance_id,
                    reason=reason,
                    actor_instance_id=current_instance_id,
                    actor_agent_id=agent_id,
                )
            except Exception:  # noqa: BLE001 — never block the pause on audit
                row_id = None

        try:
            result = await manager.pause_instance_cascade(
                instance_id, suspension_reason=None,
            )
        except Exception:
            if audit is not None and row_id:
                try:
                    audit.settle_audit(row_id, "error", error_message="pause failed")
                except Exception:  # noqa: BLE001
                    pass
            raise

        if audit is not None and row_id:
            try:
                audit.settle_audit(
                    row_id, "committed",
                    after={"paused_ids": result.get("paused_ids")},
                )
            except Exception:  # noqa: BLE001
                pass

        return {
            "paused": True,
            "paused_ids": result["paused_ids"],
            "skipped_ids": result["skipped_ids"],
        }

    pause_instance._full_doc_ = """Pause an instance and cascade-pause its whole lineage (soft pause, resumable).

The target instance and every ancestor/descendant in its tree transition to
PAUSED. In-flight turns are cancelled at the next graph checkpoint boundary —
work state is checkpointed, NOT lost. Nothing is deleted: memory, locks, and
history all survive. Use resume_instance to bring the lineage back.

Args:
    instance_id: The ID of the instance to pause. Its whole lineage pauses
        with it (pausing a child also pauses its waiting ancestors).
    reason: Optional free-text reason, persisted in the instance-ops audit
        ledger (reason verbatim) for audit. Does not change routing or the
        graph-level suspension reason (which is always paused_external).

Returns:
    dict: {"paused": True, "paused_ids": [...], "skipped_ids": [...]} on
    success. paused_ids = every instance ID that transitioned to PAUSED;
    skipped_ids = IDs already paused / terminal / not found (idempotent —
    re-pausing a paused instance just reports it in skipped_ids).
    Denials, as shipped: {"error": ..., "paused": False} when the instance
    is missing or writes are paused for a DB migration; a BARE
    {"error": ...} (no "paused" key) when access is denied (project-scoped,
    same rule as job_messages: a target in another project is refused
    unless I run unscoped/in the system-default project) — the access
    helper's dict is returned verbatim. Branch on "error" presence, not
    result["paused"].

When to use — pre-restart choreography:
    Before a daemon restart or upgrade: pause in-flight instance work,
    let the daemon restart, then resume_instance each paused lineage.
    Instances checkpoint and survive the restart with zero context loss.

Caveats:
    * Pausing does NOT stop a synchronous tool call already running in a
      worker thread — only the graph turn is cancelled at a boundary.
    * After a pause, the instance cannot receive messages until resumed.
"""

    @register_tool_category("instance")
    @tool
    async def resume_instance(
        instance_id: Annotated[str, Field(description="The ID of the paused instance to resume (its whole lineage resumes with it)")],
        reason: Annotated[str | None, Field(description="Optional free-text reason; echoed in the result for audit (not persisted)")] = None,
    ) -> dict:
        """Resume a paused instance and cascade-resume its lineage. Use tool_help("resume_instance") for details."""
        # Defect-1 guard (review finding #4): refuse early when the target
        # has a pending question pack. Same check shape as the HTTP
        # endpoint's gate-supersession branch (routers/instances.py:733) —
        # the standard resume path routes ``resume_processing_job`` →
        # ``answer_gate_existing_turn``, which would treat the literal
        # "resume" message as answer content. The endpoint supersedes
        # the gate by enqueueing a fresh message; the agent tool refuses
        # instead (no service call, no cascade, nothing enqueued). The
        # check is best-effort: introspection errors fail OPEN so a
        # broken question-manager surface cannot wedge restart recovery.
        qm = getattr(manager, "_question_manager", None)
        if qm is not None:
            try:
                pending_pack = qm.get_question_pack(instance_id)
            except Exception as qm_err:  # noqa: BLE001 — fail-open contract
                logger.warning(
                    "resume_instance: question-pack introspection failed "
                    f"for {instance_id[:8]}...; proceeding without gate guard: {qm_err}"
                )
            else:
                if pending_pack is not None and pending_pack.status == "pending":
                    return {
                        "error": (
                            "instance has a pending question; answer it via "
                            "job_answer(work_id) instead of resume_instance"
                        ),
                        "resumed": False,
                        "instance_id": instance_id,
                    }
        # Mirror the HTTP endpoint's write-paused migration gate
        # (routers/instances.py ``resume_instance``) — parity, not re-implementation.
        if getattr(manager, "is_write_paused", False):
            return {"error": "Writes are paused for database migration", "resumed": False}
        # Existence check — same KeyError contract as the endpoint's 404.
        try:
            await manager.get_instance(instance_id)
        except KeyError:
            return {"error": f"Instance not found: {instance_id}", "resumed": False}
        # ── B9 (chat-bound instance lifecycle) — the supersession fence ──
        # A superseded instance is TERMINATED (not PAUSED), so this path is
        # mostly inert — but the crash window can leave a RUNNING-but-fenced
        # row and the deferred-leg revive is reachable from here. Refuse the
        # target; ONE refusal row.
        from daemon.services.supersession import (
            SupersededTargetRefused,
            arefuse_if_superseded,
        )

        try:
            await arefuse_if_superseded(
                instance_id=instance_id,
                site="resume_instance",
                surface="B9",
                engine=getattr(manager, "engine", None),
                source="agent:resume_instance",
                label="RESUME_INSTANCE",
                settings_service=getattr(manager, "_settings_service", None),
                audit=True,
                audit_action="resume_instance_refusal",
                actor_instance_id=current_instance_id,
            )
        except SupersededTargetRefused as exc:
            return {
                "error": str(exc),
                "reason": exc.token,
                "resumed": False,
                "instance_id": instance_id,
            }
        # Access control: project-scoped check (same pattern as job_messages /
        # job_inject — see _check_instance_project_access above).
        deny = _check_instance_project_access(manager, current_instance_id, instance_id)
        if deny is not None:
            return deny
        # EXACT same call shape as the HTTP resume handler
        # (routers/instances.py:823-884): target turn continuation first,
        # then the DB-only cascade flip, then silent child resumes.
        try:
            job_result = await manager.resume_processing_job(
                instance_id,
                message="resume",
                silent=False,
            )
        except Exception as e:  # noqa: BLE001 — endpoint parity (:825-832)
            job_result = {"status": "error", "error": str(e)}
        if job_result is None:
            # S4 FIX (review finding): mirror the HTTP resume handler's
            # debug log (routers/instances.py:836-839) — same phrasing,
            # same instance-id truncation, same "was IDLE/WAITING_CHILDREN"
            # context. The two paths must produce identical log lines so
            # production debugging is consistent regardless of which
            # surface (tool vs. HTTP endpoint) the agent / user invoked.
            logger.debug(
                f"resume_instance: resume_processing_job returned None "
                f"for {instance_id[:8]}... (was IDLE/WAITING_CHILDREN)"
            )
            job_result = {"status": "no_active_job"}

        result = await manager.resume_instance_cascade(instance_id)
        target_id = result.get("target_id", instance_id)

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
                child_result = {"status": "no_active_job"}
            resume_results[rid] = child_result

        response: dict = {
            "resumed": True,
            "resumed_ids": result["resumed_ids"],
            "skipped_ids": result["skipped_ids"],
            "target_id": target_id,
            "resume_results": resume_results,
        }
        if reason:
            response["reason"] = reason
        return response

    resume_instance._full_doc_ = """Resume a paused instance and cascade-resume its whole lineage.

Flips the target and every paused descendant back to RUNNING and continues
paused work from checkpoint. A running-turn instance gets a message job spun
to continue its turn (status "resuming" in resume_results); children resume
silently from checkpoint. Already-running / terminal instances are skipped
idempotently (skipped_ids).

Args:
    instance_id: The ID of the paused instance to resume. Its whole paused
        lineage resumes with it.
    reason: Optional free-text reason, echoed back in the result for audit.
        Does not change resume routing.

Returns:
    dict: {"resumed": True, "resumed_ids": [...], "skipped_ids": [...],
    "target_id": ..., "resume_results": {instance_id: {"status": ...}}}.
    resume_results statuses come VERBATIM from the resume service and are
    never re-interpreted: "resuming" (turn continuation job spun),
    "silent_resume" (silent checkpoint continuation — the non-WC parent /
    child cascade contract), "wake_enqueued" (a parked WAITING_CHILDREN
    parent got a durable wake turn), "wake_failed" (the WC-wake enqueue
    refused — inspect the error / refusal_kind fields for cause),
    "pending_redrive" (a PENDING task anchored to a non-terminal JobItem
    was found and made claimable, and the job pipeline + worker pools were
    woken — the F2 no_active_job repair; task_id / claimable identify the
    work; it PRE-EMPTS "wake_enqueued" for a WAITING_CHILDREN parent that
    also holds anchored pending work),
    "already_resuming" (a resume was already in flight for this
    instance — the dedup guard at manager.py:10122 short-circuits rather
    than starting a second graph turn), "deferred_report_recovery"
    (the router recovered one or more DEFERRED report rows for the
    target; check the recovery_count field), "no_active_job" (nothing to
    continue), "error" (the continuation failed — inspect the error field).
    Denials, as shipped: {"error": ..., "resumed": False} when the
    instance is missing or writes are paused for a DB migration;
    {"error": ..., "resumed": False, "instance_id": ...} when a question
    pack is pending (the refusal caveat below); a BARE {"error": ...}
    (no "resumed" key) when access is denied (project-scoped, same rule
    as job_messages) — the access helper's dict is returned verbatim.
    Branch on "error" presence, not result["resumed"].

Caveats:
    * This tool resumes WORK — it is NOT an answer channel. If the target
      paused itself awaiting an answer (ask_questions gate), the
      agent-facing surface for that is the job_answer(work_id) tool (the
      POST /answer HTTP endpoint is its user-facing twin — both surfaces
      share one implementation); resuming here does not deliver an
      answer. When a question pack is pending, resume_instance refuses
      programmatically with an error before any service call — it never
      routes the literal "resume" message as answer content.
    * To give a resumed agent NEW instructions, wait for the resume to
      land, then send_message / job_inject as usual — the resume
      continuation uses the standard "resume" message, not free text.
"""

    @register_tool_category("instance")
    @tool
    def list_instances() -> list[dict]:
        """List all active instances. Use tool_help("list_instances") for details."""
        # ``truncated`` is only meaningful with ``include_descendants=true``;
        # this tool passes INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT
        # (false), so the third tuple slot is a throwaway.
        instances, _, _ = manager.list_instances(
            limit=DEFAULT_PAGE_LIMIT,
            include_descendants=INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT,
        )
        return instances

    list_instances._full_doc_ = f"""List the {DEFAULT_PAGE_LIMIT} most recent active instances.

Returns:
    List of instance info dictionaries
"""
    
    @register_tool_category("instance")
    @tool
    async def get_instance_info(instance_id: str) -> dict:
        """Get information about a specific instance. Use tool_help("get_instance_info") for details."""
        # Validate instance exists with fuzzy matching for typos
        try:
            await _resolve_instance_id(manager, instance_id)
        except ValueError as e:
            return {"error": str(e)}
        result = manager.get_instance_info(instance_id)
        if isinstance(result, dict) and "error" not in result:
            result["_system_note"] = _FIRE_AND_FORGET_NOTE
        return result

    get_instance_info._full_doc_ = """Get information about a specific instance.

Args:
    instance_id: The ID of the instance to get info for

Returns:
    Instance info dictionary
"""

    # ── set_instance_tunable (long-tool-call-nudge, phase 3) ────────
    # Extracted to ``daemon/tools/tunables.py`` (2026-09-13, H2 + M6).
    # The tool is factory-acquired and inserted into the surface below.
    set_instance_tunable = create_set_instance_tunable_tool(manager)

    # Create inner_soul tool for self-modification.
    # Thread version_tag so v2+ agents self-modify the versioned agent
    # subtree (C1 fix — base/v1 was being written by v2 instances).
    inner_soul = create_inner_soul_tool(manager, agent_id, current_instance_id, version_tag=version_tag)

    # Create access_memory tool for reading memory files.
    # Thread version_tag so v2+ agents read the versioned memories/
    # subtree (C1 fix — base/v1 was being read for v2 instances).
    access_memory = create_access_memory_tool(agent_id, version_tag=version_tag)
    
    # Create project management tools (with instance context for creator tracking)
    # and job queue management service for system queue provisioning
    queue_mgmt_service = getattr(manager, '_job_queue_mgmt_service', None)
    project_tools = create_project_tools(
        manager.project_store,
        current_instance_id,
        agent_id,
        job_queue_mgmt_service=queue_mgmt_service,
    )

    # Plane sync tool — registered in the "plane_sync" category so the
    # worker agent (with tools.allow: ["plane_sync"]) can invoke
    # ``plane_sync_project`` directly. PM dispatches sync tasks to
    # worker. Wraps PlaneSyncService behind a 30s per-project cooldown.
    from .plane_sync import create_plane_sync_tools
    plane_sync_tools = create_plane_sync_tools(manager.project_store)
    
    # Create workdir-aware wrappers for filesystem tools
    # These auto-populate workdir from project's main_directory when not provided
    bash_aware = _make_instance_id_aware(
        _make_workdir_aware(bash, get_current_workdir),
        get_current_instance_id,
    )
    # B3: the two READ call sites carry the scope-aware binding (the
    # write/edit call sites deliberately do NOT — write-path scope is
    # explicitly out of scope per the plan §6 B3).
    # D-N1 (iteration 2): the two WALK tools carry the SAME binding. They
    # were the second surface with the same anchor bug — bounded against
    # the AGENT-SUPPLIED `workdir`, so `grep_files(path=<out-of-anchor>,
    # workdir="/")` returned live CONTENT to the keeper.
    list_directory_aware = _make_read_scope_aware(
        _make_workdir_aware(list_directory, get_current_workdir),
        get_current_caller_agent_id,
        get_trusted_workdir,
    )
    read_file_aware = _make_read_scope_aware(
        _make_workdir_aware(read_file, get_current_workdir),
        get_current_caller_agent_id,
        get_trusted_workdir,
    )
    write_file_aware = _make_workdir_aware(write_file, get_current_workdir)
    glob_files_aware = _make_read_scope_aware(
        _make_workdir_aware(glob_files, get_current_workdir),
        get_current_caller_agent_id,
        get_trusted_workdir,
    )
    grep_files_aware = _make_read_scope_aware(
        _make_workdir_aware(grep_files, get_current_workdir),
        get_current_caller_agent_id,
        get_trusted_workdir,
    )
    edit_file_aware = _make_workdir_aware(edit_file, get_current_workdir)
    
    # Base tools (available in all instances) - with auto workdir support
    tools = [
        bash_aware,
        list_directory_aware,
        read_file_aware,
        write_file_aware,
        glob_files_aware,
        grep_files_aware,
        edit_file_aware,
        time,
        # Instance management tools
        spawn_instance,
        set_instance_tunable,     # long-tool-call-nudge: per-child threshold tuning
        spawn_councilor,          # Phase 2: council category — governor-only
        clear_councilor_errors,   # Phase 2: council category — governor-only
        convene_council,          # Council category — team-membership authorized
        convene_council_with_skill,  # Council category — team-membership authorized (skill-injection variant)
        send_message,
        terminate_instance,
        pause_instance,             # agent-pause-resume-tools: pre-restart choreography
        resume_instance,            # agent-pause-resume-tools: pre-restart choreography
        list_instances,
        get_instance_info,
        subtree_messages,           # Phase 2: read-only subtree query (opt-in)
        subtree_status,             # #5: read-only subtree overview (opt-in)
        # Self-modification tool
        inner_soul,
        # Memory access tool
        access_memory,
    ]
    
    # Add project management tools (available in all instances)
    tools.extend(project_tools)

    # Add Plane sync tool (plane_sync category auto-attached; the
    # worker agent picks it up via ``tools.allow: ["plane_sync"]``).
    tools.extend(plane_sync_tools)

    # ── Background process tools (proc_*, always available — same base
    # layer as bash). Created without workdir auto-injection because
    # proc_run accepts an explicit ``workdir`` arg; relying on the
    # caller (or proc_run internals) keeps the tool surface uniform
    # with bash for cases where the agent intentionally overrides
    # the project directory.
    proc_tool_list = create_proc_tools(current_instance_id)
    tools.extend(proc_tool_list)

    # Critical notes tools (project-scoped notes management)
    cn_tools = create_critical_notes_tools(
        manager.project_store, current_instance_id, agent_id
    )
    tools.extend(cn_tools)

    # Project history tools (chronological project event tracking)
    # C8: thread ``manager`` so the ``project_history_add`` hook can
    # feed the Blueprint pending-queue for ``feature``/``milestone``
    # entries. The factory itself still works with manager=None — this
    # only enables the Blueprint sidecar when a manager is reachable.
    history_tools = create_project_history_tools(
        manager.project_store, current_instance_id, agent_id,
        manager=manager,
    )
    tools.extend(history_tools)

    # Project future tools (forward-improvement wishlist, 32-cap FIFO with
    # disclosed eviction). `manager` is accepted for call-site parity with
    # the history lane and deliberately unused — wishlist items are not
    # structural events and never feed the Blueprint pending queue.
    future_tools = create_project_future_tools(
        manager.project_store, current_instance_id, agent_id,
        manager=manager,
    )
    tools.extend(future_tools)
    
    # Create job tools if job service is available
    # F2: forward ``version_tag`` as ``agent_tag`` so the agent-facing
    # ``job_create`` tool resolves jobs to the correct versioned ``agent_dir``.
    job_tools = create_job_tools_if_available(manager, current_instance_id, agent_id, agent_tag=version_tag)
    tools.extend(job_tools)

    # ── Scheduling tools (scheduled-tasks phase 2+4) — wall-clock schedule
    # management over the shared scheduling_service. Same critical
    # list-append pattern as job_tools above: decorator-only registration
    # is SILENTLY INVISIBLE — this extend is the third step of the
    # three-step registration seam (decorator + CATEGORY_MODULES entry +
    # construction). Non-privileged category — per-agent visibility is
    # scoped by _apply_tool_filter via tools.allow ["scheduling"].
    scheduling_tool_list = create_scheduling_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(scheduling_tool_list)

    # ── Tool-usage digest tool (tool-usage-metrics-p1 Phase 3) ──────────
    # Read-only digest over the tool-usage ledger; writes a durable markdown
    # file to the canonical root. Three-step registration seam (decorator +
    # CATEGORY_MODULES entry + construction). Reuses the "scheduling"
    # category so no new category value / vocab bump.
    tool_usage_tool_list = create_tool_usage_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(tool_usage_tool_list)

    # ── Board tools (ari-tools Phase 1 — the Workbook) ───────────────────
    # The global, DB-backed work board. Same critical list-append pattern
    # as job_tools / scheduling_tool_list above: decorator-only
    # registration is SILENTLY INVISIBLE — this extend is the third step
    # of the three-step registration seam (decorator + registry entries +
    # construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED: the board is one GLOBAL namespace, so
    # the empty-allow inherit universe must never auto-grant it. The
    # tool bodies carry a second, independent agent_id gate.
    board_tool_list = create_board_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(board_tool_list)

    # ── Futurer own-history read (futurer overnight-sweep lane) ────────
    # Same critical list-append pattern as board_tool_list above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # CATEGORY_MODULES entry + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` — a later extend is either invisible to
    # the help tool or BYPASSES the per-agent allow list.
    #
    # The category is NON-privileged; the FACTORY GATE is what keeps it
    # narrow — the tool is built ONLY for the futurer's ``consult``
    # profile, so no other agent's tool list (and therefore no other
    # agent's resolved surface) grows.
    futurer_history_tool_list = create_futurer_history_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(futurer_history_tool_list)

    # ── Futurer consult bundle read (v0.33.8 — the consult-dispatch cut) ─
    # Same critical list-append pattern as futurer_history_tool_list above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # CATEGORY_MODULES entry + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` — a later extend is either invisible to
    # the help tool or BYPASSES the per-agent allow list.
    #
    # The category is NON-privileged; the FACTORY GATE is what keeps it
    # narrow — the tool is built ONLY for the futurer's ``consult``
    # profile, so no other agent's tool list (and therefore no other
    # agent's resolved surface) grows.  The evidence bundle rides the
    # consult JOB ROW's metadata: no path, no filesystem grant.
    futurer_bundle_tool_list = create_futurer_bundle_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(futurer_bundle_tool_list)

    # ── Futurer sweep tick (Empress_Love wave 3 Part 4) ─────────────
    futurer_sweep_tool_list = create_futurer_sweep_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(futurer_sweep_tool_list)

    # ── Self-alarm tools (ari-tools Phase 2 — the alarm/timer wrapper) ──
    # Same critical list-append pattern as job_tools / scheduling_tool_list
    # / board_tool_list above: decorator-only registration is SILENTLY
    # INVISIBLE — this extend is the third step of the three-step
    # registration seam (decorator + CATEGORY_MODULES entry +
    # construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #10): the empty-allow inherit
    # universe must never auto-grant the power to arm an alarm whose text
    # a fresh Ari instance executes verbatim. The tool body carries a
    # second, independent agent_id gate.
    self_alarm_tool_list = create_self_alarm_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(self_alarm_tool_list)

    # ── Live-view writer + board linker (ari-tools Phase 3) ──────────
    # Same critical list-append pattern as job_tools / scheduling_tool_list
    # / board_tool_list above: decorator-only registration is SILENTLY
    # INVISIBLE — this extend is the third step of the three-step
    # registration seam (decorator + registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # BOTH categories are PRIVILEGED (entries #11 / #12):
    #   * ``view-write``  — writes an HTML page under the shared,
    #     customer-facing ``reports`` live-view root (ARI-only).
    #   * ``board-link``  — mints the passcode-gated public link for the
    #     server-rendered live board (ari-only).
    # The tool bodies carry a SECOND, independent agent_id gate (the
    # shared ``daemon/tools/views_auth.py`` helper) — a LITERAL tool name
    # in an allow list bypasses the category gate, so the category alone
    # cannot spell the audience.
    #
    # ``agent_id`` is the layer-3 gate's input; it is a parameter of THIS
    # function already (``create_instance_tools(..., agent_id="", ...)``),
    # so it is in scope here. A construction that omitted it would fall
    # back to ``""`` ⇒ the body gate denies every call (fail-closed, but a
    # dead tool).
    tools.extend(
        create_view_write_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
        )
    )
    tools.extend(
        create_board_link_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
        )
    )

    # Interactive Q&A live views (iqlv-tool) — agent-facing publish/read
    # surface. PRIVILEGED category ``view-qa``.
    tools.extend(
        create_live_view_qa_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
        )
    )

    # ── Instance fleet tools (nest-ops, 2026-10-21) ───────────────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list above: decorator-only registration is SILENTLY
    # INVISIBLE — this extend is the third step of the three-step
    # registration seam (decorator + registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # BOTH categories are PRIVILEGED (entries #13 / #14):
    #   * ``instance_read`` — the fleet reads (census, deep detail, wedge
    #     report, capacity summary — plus the ADDITIVE alias
    #     ``instance_fleet_summary``, a fifth NAME for the capacity
    #     summary, added by the nest-ops shakedown F1). Fleet-wide
    #     telemetry; the empty-allow inherit universe must never
    #     auto-grant it.
    #   * ``instance_ops``  — the six audited acts (terminate, reclaim,
    #     nudge, mark, answer, dismiss). Destructive; holders {ari,
    #     maintenancer} per the user directive 2026-11-14
    #     (commission ari-instance-stop-grant) — D-13 single-owner
    #     population amended; the audit ledger, protected-target
    #     two-tier policy, provenance gates and the fleet terminate
    #     budget are UNCHANGED and bind every holder — with a kill
    #     switch on the act side only.
    # The tool bodies carry a SECOND, independent agent_id gate (the
    # shared helpers in their modules) — a LITERAL tool name in an allow
    # list bypasses the category gate, so the category alone cannot
    # spell the audience.
    #
    # ``agent_id`` is the layer-3 gate's input; it is a parameter of THIS
    # function already (``create_instance_tools(..., agent_id="", ...)``),
    # so it is in scope here. A construction that omitted it would fall
    # back to ``""`` ⇒ the body gate denies every call (fail-closed, but a
    # dead tool).
    tools.extend(
        create_instance_read_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )
    tools.extend(
        create_instance_ops_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── The D13 census retire act (chat-bound instance lifecycle §12) ──
    # The SAME three-step registration seam (decorator + registry entries
    # + this construction): the act registers under the NEW PRIVILEGED
    # category ``supersession-census`` (D-46, ari-EXACTLY). A SEPARATE
    # factory, so the ``instance_ops`` six-body set is untouched. This
    # extend MUST precede ``create_help_tool`` / ``scan_tools_for_full_docs``
    # / ``_apply_tool_filter`` (the privileged-category strip).
    tools.extend(
        create_instance_retire_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── Wedge-capture read tools (2026-10-22) ───────────────────────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / instance_read_tool_list above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED: the capture payload is a privileged
    # diagnostic artifact (all-thread stack dumps, per-thread CPU maps,
    # process RSS, the DB-side executing turns) — the empty-allow
    # inherit universe must never auto-grant it. The tool bodies carry
    # a SECOND, independent agent_id gate (the shared helper in
    # ``daemon/tools/wedge_capture.py``) — a LITERAL tool name in an
    # allow list bypasses the category gate, so the category alone
    # cannot spell the audience.
    #
    # The tools are READ-ONLY: they never write, never delete and never
    # trigger a capture (the manual trigger stays on the admin API).
    #
    # ``agent_id`` is the layer-3 gate's input; it is a parameter of THIS
    # function already (``create_instance_tools(..., agent_id="", ...)``),
    # so it is in scope here. A construction that omitted it would fall
    # back to ``""`` ⇒ the body gate denies every call (fail-closed, but a
    # dead tool).
    tools.extend(
        create_wedge_capture_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── Notify tool (ari-voice, 2026-10-25) ──────────────────────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / the wedge-capture extend above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #16): the tool writes ONE
    # deliberate message to the user's OWN registered chat channel — the
    # empty-allow inherit universe must never hold it. The tool body
    # carries a SECOND, independent agent_id gate (ari-only) — a LITERAL
    # tool name in an allow list bypasses the category gate, so the
    # category alone cannot spell the audience.
    tools.extend(
        create_notify_user_tools_if_available(
            manager, current_instance_id, agent_id, agent_tag=version_tag
        )
    )

    # ── Metrics read tools (metrics-agent-tools lane, 2026-11-03) ────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / the wedge-capture extend above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #17): the daemon's own metric
    # registry is an internal counter surface, so the empty-allow inherit
    # universe must never auto-grant it. The tool bodies carry a SECOND,
    # independent agent_id gate (the shared helper in
    # ``daemon/tools/metrics_read.py``) — a LITERAL tool name in an allow
    # list bypasses the category gate, so the category alone cannot spell
    # the audience.
    #
    # NO ``*_if_available`` wrapper (RULING-1): the factory gates on
    # MODULE + manager-handle existence only, and the tool BODY reads
    # ``manager.metrics_query_provider`` PER CALL — so a degraded boot
    # leaves the tools PRESENT and loudly refusing (the notify_user
    # kill-switch shape), never silently vanished.
    #
    # ``agent_id`` is the layer-3 gate's input; it is a parameter of THIS
    # function already (``create_instance_tools(..., agent_id="", ...)``),
    # so it is in scope here. A construction that omitted it would fall
    # back to ``""`` ⇒ the body gate denies every call (fail-closed, but a
    # dead tool).
    tools.extend(
        create_metrics_read_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── Nest report tools (nest-anomaly-report lane, 2026-11-05) ────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / the wedge-capture extend above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is NOT privileged (R4): ``report_anomaly`` writes ONE
    # scrubbed row about the reporter's own nest state — it cannot read
    # secrets, the environment or another instance's data. So the
    # empty-allow inherit universe DOES grant it (an agent with an empty
    # allow list inherits the tool immediately); an agent with an
    # EXPLICIT allow list receives it in the phase-5 grant ceremony.
    #
    # NO ``*_if_available`` wrapper (the metrics-read RULING-1 shape):
    # the factory only builds the closure, and the tool BODY reads the
    # manager's config + the anomaly service PER CALL — so a degraded
    # boot leaves the tool PRESENT and loudly refusing
    # (``tool-disabled``), never silently vanished.
    #
    # ``agent_id`` is the AGENT TYPE (AM-10) — it is the per-type budget
    # key, so it MUST be the type and NEVER the instance id. It is a
    # parameter of THIS function already
    # (``create_instance_tools(..., agent_id="", ...)``), so it is in
    # scope here.
    tools.extend(
        create_nest_report_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── Nest report READ tools (nest-anomaly-report lane, 2026-11-05) ──
    # Same critical list-append pattern as the metrics-read extend
    # above: decorator-only registration is SILENTLY INVISIBLE — this
    # extend is the third step of the three-step registration seam
    # (decorator + registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category IS privileged (entry #18): the anomaly store carries
    # agent-filed incident rows with harvested evidence, so the
    # empty-allow inherit universe must NOT auto-grant it — the strip
    # is the point. Explicit ``tools.allow: ["nest-report-read"]`` on
    # maintenancer + devops + wanderer (the R8 ops trio) is the only
    # access path.
    #
    # NO ``*_if_available`` wrapper (the metrics-read RULING-1 shape):
    # the factory only builds the closure, and the tool BODY resolves
    # the anomaly service on the manager PER CALL — so a degraded boot
    # leaves the tools PRESENT and loudly refusing
    # (``anomaly-unavailable`` + the degraded block), never silently
    # vanished.
    #
    # ``agent_id`` is the layer-2 gate's input — the shared
    # ``_is_nest_report_authorized`` helper in the tool module reads it
    # (a LITERAL tool name in an allow list bypasses the category gate
    # outright, so the body gate is load-bearing).
    tools.extend(
        create_nest_report_read_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── Memoir tools (memoir-store-v1 lane, 2026-11-05) ─────────────────
    # Same critical list-append pattern as the extends above: the
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam.
    #
    # PLACEMENT: MUST precede ``create_help_tool``,
    # ``scan_tools_for_full_docs`` and ``_apply_tool_filter`` (the
    # privileged-category default-deny strip).
    #
    # The category is PRIVILEGED (entry #19): ari's durable episodic
    # memory must never reach the empty-allow inherit universe. The tool
    # bodies carry a SECOND, independent agent_id gate (the shared helper
    # in ``daemon/tools/memoir.py``, DD-13 — the factory-captured
    # identity) — a LITERAL tool name in an allow list bypasses the
    # category gate, so the category alone cannot spell the audience.
    #
    # NO ``*_if_available`` wrapper (D4.6): the factory gates on MODULE +
    # manager-handle existence only, and the tool BODIES refuse loudly —
    # a degraded boot leaves the tools PRESENT and refusing, never
    # silently vanished.
    #
    # ``agent_id`` is the in-body gate's input; it is a parameter of THIS
    # function already (``create_instance_tools(..., agent_id="", ...)``),
    # so it is in scope here.
    tools.extend(
        create_memoir_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
            agent_tag=version_tag,
        )
    )

    # ── POK tools (project-operating-knowledge Phase 1, 2026-11-07) ────
    # Same critical list-append pattern as the memoir extend above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend
    # is the third step of the three-step registration seam
    # (decorator + CATEGORY_MODULES entry + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_
    # full_docs`` and ``_apply_tool_filter`` (which applies the
    # per-agent allow list). The category is NON-privileged — the B4
    # sweep's ``tools.allow: ["pok"]`` entries are the grant surface;
    # the in-body role gates (curate → leader/PM) come from the
    # factory-captured ``agent_id`` (attribution ≠ authorization).
    tools.extend(
        create_pok_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
        )
    )

    # ── Prompt-reload tool (prompt-reload lane, 2026-11-06) ──────────────
    # Same critical list-append pattern as the notify-user / memoir
    # extends above: decorator-only registration is SILENTLY INVISIBLE —
    # this extend is the third step of the three-step registration seam
    # (decorator + registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #20): ari reloading its OWN
    # persona mid-session is a privileged self-mutation. The ari-only
    # audience is spelled by the ``tools.allow: ["prompt-reload"]``
    # entry (agents/ari/meta.json) AND the tool body's SECOND,
    # independent factory-captured agent_id gate — a LITERAL tool name
    # in an allow list bypasses the category gate, so the category
    # alone cannot spell the audience. The kill-switch is per-call
    # (AM-11): the tool is constructed unconditionally and refuses
    # typed ``prompt_reload_disabled`` when switched off — registration
    # is SWITCH-STATE-INDEPENDENT.
    tools.extend(
        create_prompt_reload_tools(
            manager,
            current_instance_id=current_instance_id,
            agent_id=agent_id,
        )
    )

    # ── Prompt-assent tools (prompt-assent lane, 2026-11-10) ───────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / the wedge-capture extend above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #21): the conversational
    # approval lane mints and consumes ASSENT TOKENS on the user's
    # behalf — the empty-allow inherit universe must never hold that
    # authority. The ari-only audience is spelled by the
    # ``tools.allow: ["prompt-assent"]`` entry (agents/ari/meta.json)
    # AND the tool body's SECOND, independent factory-captured agent_id
    # gate — a LITERAL tool name in an allow list bypasses the category
    # gate, so the category alone cannot spell the audience. The
    # kill-switch is per-call and defaults OFF (D-2, fail-closed): the
    # tool is constructed unconditionally and refuses typed
    # ``lane-disabled`` when switched off — registration is
    # SWITCH-STATE-INDEPENDENT.
    tools.extend(
        create_prompt_assent_tools_if_available(
            manager, current_instance_id, agent_id, agent_tag=version_tag
        )
    )

    # ── Guidelines tools (guideline-read-tool lane, 2026-11-13) ────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / the prompt-assent extend above:
    # decorator-only registration is SILENTLY INVISIBLE — this extend is
    # the third step of the three-step registration seam (decorator +
    # registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #22): the shipped guideline
    # corpus is the doctrine layer for dormant / config-armed /
    # ceremony-gated / silently-biting features — the empty-allow
    # inherit universe must never auto-grant it. The audience is spelled
    # by the ``tools.allow: ["guidelines"]`` entries (ari + leader +
    # devops + sonic-leader ONLY — the FIRST privileged grant to a
    # sonic agent, ruling 2026-11-13) AND the tool bodies' SECOND,
    # independent GUIDELINES_AUTHORIZED_AGENTS gate — a LITERAL tool
    # name in an allow list bypasses the category gate, so the category
    # alone cannot spell the audience. The tools are READ-ONLY over THE
    # RELEASE PAYLOAD (no write path, no cache, no DB) and the factory
    # ALWAYS constructs — a release predating the payload registers
    # cleanly and refuses with the typed payload envelope at call time.
    tools.extend(
        create_guidelines_tools_if_available(
            manager, current_instance_id, agent_id, agent_tag=version_tag
        )
    )

    # ── Room tools (agent group chat P5, 2026-11-16) ─────────────────────
    # Same critical list-append pattern as board_tool_list /
    # self_alarm_tool_list / the prompt-assent / guidelines extends
    # above: decorator-only registration is SILENTLY INVISIBLE — this
    # extend is the third step of the three-step registration seam
    # (decorator + registry entries + construction).
    #
    # PLACEMENT: this extend MUST precede ``create_help_tool`` (which
    # snapshots the tool list into its index), ``scan_tools_for_full_docs``
    # and ``_apply_tool_filter`` (which applies the per-agent allow list
    # and the privileged-category default-deny strip). A later extend is
    # either invisible to the help tool or BYPASSES the privileged strip.
    #
    # The category is PRIVILEGED (entry #23): the room surface is the
    # sibling-collaboration channel — a member can post into a shared
    # room, interrupt a peer (``@name``) and, as the room owner,
    # DECIDE a task proposal. The empty-allow inherit universe must
    # never auto-grant authority over peers. The audience is spelled by
    # the ``tools.allow: ["room"]`` entries AND the tool bodies' SECOND,
    # independent MEMBERSHIP gate — a LITERAL tool name in an allow list
    # bypasses the category gate, so the category alone cannot spell the
    # audience. Both gates are required.
    tools.extend(
        create_room_tools_if_available(
            manager, current_instance_id, agent_id, agent_tag=version_tag
        )
    )

    # Mission tools (M2 of mission-class, 2026-09-02,
    # ``feature/mission-class``) — additive READ-ONLY tools that
    # answer the mission question ("is the work done?"). Wired via
    # ``create_mission_tools_if_available``; the resolver is stored
    # on the manager during API lifespan startup. Empty list when the
    # resolver is not yet wired (partial-init / test stubs) so the
    # tool registration remains additive and never blocks the agent
    # boot.
    mission_tools = create_mission_tools_if_available(manager)
    tools.extend(mission_tools)

    # Mission-watch tool (toolset reshape 2026-09-19,
    # ``feature/mission-watch-toolset``) — ``watch_mission`` is the
    # durable mission watch: resolver front-end + ONE job_watchers row
    # per receipt that exists at call time (events=["mission_terminal"],
    # HOLD semantics).
    # Placement note (tidier #4): this is the instance-assembly
    # EXTENSION POINT, not the index-pin surface — the
    # ``create_job_tools`` return-list indices (watch_job = tools[17],
    # watch_jobs = tools[20]) are a property of the factory itself,
    # which stays byte-unchanged. This extend merely appends the
    # separate mission-watch list after the mission tools for
    # mission-family grouping. Empty list when the services are not
    # yet wired (partial-init / test stubs).
    mission_watch_tools = create_mission_watch_tools_if_available(manager, current_instance_id)
    tools.extend(mission_watch_tools)

    # ── Disk-watchdog tools (system disk metric + alert commission) ────
    # Read-only status (EVERY agent) + watch (watch_mission shape, no
    # ownership) + the ari-only run_now (runtime gate in the tool body;
    # the daemon evaluator is the ONLY authoriser of a reclaim dispatch
    # — rule 6 binds a manual run, the CLI detector is suppress-only).
    # Same critical list-append pattern: decorator-only registration is
    # SILENTLY INVISIBLE — this extend is the third step of the
    # three-step registration seam (decorator + CATEGORY_MODULES entry +
    # construction). Non-privileged category — per-agent visibility is
    # scoped by _apply_tool_filter via tools.allow / the default-open
    # universe.
    disk_watchdog_tool_list = create_disk_watchdog_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(disk_watchdog_tool_list)

    # Add mother tools if this is the _mother agent
    if agent_id == "_mother":
        mother_tools = create_mother_tools(manager, current_instance_id)
        tools.extend(mother_tools)

    # Create and add RAG tools (only when RAG is configured)
    if is_rag_enabled():
        rag_tool_list = create_rag_tools(manager, current_instance_id)
        tools.extend(rag_tool_list)

        # Forward agent_id so the explore() tool can resolve Explorer's
        # ``caller_model_overrides`` for the calling agent (e.g. swap
        # Explorer from its default "quick" model to the system default
        # when the caller is "coder").
        knowledge_tool_list = create_knowledge_tools(manager, current_instance_id, agent_id=agent_id)
        tools.extend(knowledge_tool_list)

    # ── Chart tools (delegates to Charter agent for Mermaid diagrams, always available) ──
    # NOTE: NOT inside the is_rag_enabled() block — these are always available.
    # The chart category is auto-granted to agents with innate_skills:["chart"]
    # via INNATE_SKILL_TOOL_CATEGORIES.
    chart_tool_list = create_chart_tools(manager, current_instance_id)
    tools.extend(chart_tool_list)

    # ── Compare tools (delegates to image-comparator agent for structured
    #    findings, P2-WP2). Always-wired like the chart / image / todo
    #    factories; per-agent access is gated by ``tools.allow`` via
    #    ``TOOL_REQUIRED_AGENTS["design"]``. The factory never raises (it
    #    only builds the closure); tool invocations surface the facade's
    #    never-raise error envelope on failure.
    compare_tool_list = create_compare_tools(manager, current_instance_id)
    tools.extend(compare_tool_list)

    # ── Image tools (delegates to image-reader agent for vision analysis, always available) ──
    # Image tools (always available, like chart tools)
    image_tools = create_image_tools(manager, current_instance_id)
    tools.extend(image_tools)

    # ── Image-gen tool (image-gen commission Phase 1, 2026-10-14) —
    #    direct POST to the ensemble LLM lane's /image_generation
    #    endpoint (no agent spawn). Same critical list-append pattern
    #    as the chart/image factories above: decorator-only
    #    registration is SILENTLY INVISIBLE — this extend is the third
    #    step of the three-step registration seam (decorator +
    #    CATEGORY_MODULES entry + construction). NON-privileged
    #    category — per-agent visibility is scoped by _apply_tool_filter
    #    via the tools.allow ["image-gen"] token carried by exactly
    #    agents/{ari,leader,developer[v2],reviewer,tester,worker}/
    #    meta.json.
    image_gen_tool_list = create_image_gen_tools(manager, current_instance_id)
    tools.extend(image_gen_tool_list)

    # ── Live-view URL minter (Phase 1, 2026-10-07) — the
    # ``view_link`` tool mints URLs for the ``/views/<root>/<rel>``
    # HTTP route family. Read-only, default-open universe (the
    # tool name is in KNOWN_TOOL_NAMES, so per-agent visibility
    # is the uniform allow/deny gate; no per-agent meta.json
    # edits are required for non-designer agents). Designer adds
    # the explicit allow entry for schema visibility — already-
    # exhaustive in designer's meta.json. Service is read at
    # request time via ``manager.live_views_service``; the
    # factory does not capture a service reference, so a
    # lifespan that fails to wire the service yields a typed
    # "Error: live-views service not initialized" envelope
    # rather than a crash.
    live_view_tool_list = create_live_view_tools(manager, current_instance_id)
    tools.extend(live_view_tool_list)

    # ── Todo tools (per-instance todo list with SSE emission, always available) ──
    # NOTE: NOT inside the is_rag_enabled() block — these are always available.
    # The todo category is auto-granted to
    # agents with innate_skills:["todo"] via INNATE_SKILL_TOOL_CATEGORIES.
    # Pass manager._live_hub defensively via getattr so the factory still works
    # in tests/environments where the hub is not wired up.
    todo_tool_list = create_todo_tools(
        manager,
        current_instance_id,
        getattr(manager, "_live_hub", None),
    )
    tools.extend(todo_tool_list)

    # ── Question tools (per-instance user-pause-and-answer flow) ──
    # Mirrors the todo wiring above. The single ``ask_questions`` tool stores a
    # QuestionPack, emits a ``question_pack`` SSE event, sets the pause flag,
    # and the conditional post-tools edge in ``daemon.graph`` routes the
    # graph to ``question_pause_node`` (which sets the deferred-pause
    # marker — the actual ``pause_instance_cascade`` runs from the post-
    # graph completion path; see C2 fix). The user answers via the Phase 2
    # answer API (``POST /api/instances/{id}/answer``).
    #
    # Registered ONLY for USER-FACING ROOT instances:
    #   (parent_id IS NULL OR parent_id == "")
    #       AND (source_type IN CHAT_SOURCE_TYPES_FOR_ROOT)
    # A non-root gets NO question-category tool — the tool is never ADDED to
    # the toolset (not a runtime refusal). A non-root surfaces its blockers
    # in its completion report under "Open questions for the orchestrator".
    #
    # ``parent_id`` / ``source_type`` are THREADED IN by the caller: the
    # instance row does not exist yet at spawn time, so a row read here would
    # strip the tool from every freshly spawned chat root.
    #
    # PLACEMENT IS LOAD-BEARING: this gate runs BEFORE
    # ``_apply_tool_filter`` (further down), so an agent's ``tools.allow``
    # entry can never re-admit a gated tool — the gate is NECESSARY
    # (hiding), the allow-list is SUFFICIENT (capability).
    if _is_user_facing_root(parent_id=parent_id, source_type=source_type):
        question_tool_list = create_question_tools(
            manager,
            current_instance_id,
            getattr(manager, "_live_hub", None),
        )
        tools.extend(question_tool_list)

    # ── Mid-flight report tools (non-blocking progress to watchers) ──
    # Mid-flight QA channel (2026-09-21): the single ``mid_flight_report``
    # tool emits a MIDFLIGHT_REPORT event on the push lanes (EventBus +
    # LiveEventHub banner + work_notifier ``[JOB_EVENT] ... mid-flight
    # report ⟳``) WITHOUT pausing. Opt-in per agent via ``tools.allow:
    # ["midflight"]`` — not auto-granted through any innate-skill mapping.
    midflight_tool_list = create_midflight_tools(
        manager,
        current_instance_id,
    )
    tools.extend(midflight_tool_list)

    # ── Dynamic Skill tools (per-instance dynamic-skill surface, always available) ──
    # Mirrors the todo/chart pattern above. These tools are auto-granted to
    # agents with innate_skills:["dynamic-skill"] via INNATE_SKILL_TOOL_CATEGORIES.
    # All 6 tools soft-fail when their underlying service is not yet wired
    # to the manager, so importing this module is always safe.
    skill_tool_list = create_skill_tools(manager, current_instance_id)
    tools.extend(skill_tool_list)

    # ── Skill Evolution tools (for the skill-keeper agent; Phase 2 stubs) ──
    # Auto-granted to agents with innate_skills:["skill-evolution"]. These wrap
    # SkillEvolutionService methods (Phase 5) and currently return soft-fail
    # stub messages when the service is absent.
    skill_evo_tools = create_skill_evolution_tools(manager, current_instance_id)
    tools.extend(skill_evo_tools)

    # ── Agent Snapshot tools (agent-snapshot v1 Wave 2b, PR6) ──
    # snapshot_create + snapshot_search (category "snapshot") are
    # granted per-tool via tools.allow. Warm-start CONSUMPTION is not
    # a tool since unify-spawn-tools (2026-10-05): spawn_instance
    # above consumes the snapshot_tools helpers directly, gated by the
    # TARGET agent's snapshot_enabled meta flag (spawn_hot_instance
    # was removed). vsss (2026-11-12): the automatic consumption
    # search resolves to the TARGET VERSION's own snapshot space
    # (registry composite key over the spawn identity).
    # Both tools fail-soft when the snapshot services are not wired on
    # the manager (test doubles / partial init), so this call is safe
    # everywhere create_instance_tools runs. version_tag is forwarded
    # for the team-membership check (C1 parity with spawn_instance).
    snapshot_tool_list = create_snapshot_tools(
        manager, current_instance_id, agent_id, version_tag
    )
    tools.extend(snapshot_tool_list)

    # ── Database tools (external DB connection management, always available) ──
    # C3: Pass shared repository and pool_manager from the manager — these are
    # singletons at the InstanceManager level, not created here. This prevents
    # pool proliferation (N instances × M pools would be wasteful and cause
    # connection-count exhaustion against the upstream Postgres).
    db_tool_list = create_db_tools(
        manager,
        current_instance_id,
        repository=manager.db_connection_repository,
        pool_manager=manager.db_pool_manager,
    )
    tools.extend(db_tool_list)

    # ── Infrastructure tools (asset / type-registry / history) ──
    # Pass the shared infra repository from the manager — this is a
    # singleton at the InstanceManager level, not created here. The
    # repository's audit columns (created_by / updated_by / deleted_by)
    # are auto-populated with current_instance_id inside the factory.
    infra_tool_list = create_infra_tools(
        manager,
        current_instance_id,
        repository=manager.infra_repository,
    )
    tools.extend(infra_tool_list)

    # ── KMS-Lite tools (P3-WP7, designer-agent mission) ──
    # Mint / attach / lookup. Registered under the ``infra`` category
    # via ``create_kms_tools`` so agents opt-in by adding ``infra`` to
    # ``tools.allow`` (the same path as ``infra_asset_*``). Day-1
    # contract: handles-only, fail-closed (P3-WP9), no rotate/revoke.
    # Note: ``infra`` is NOT in ``agents/worker/meta.json::tools.allow``
    # today — see P3-WP7 finding. Sibling WPs own agent allowlist edits.
    kms_tool_list = create_kms_tools(manager, current_instance_id)
    tools.extend(kms_tool_list)

    # ── MCP env-write tool (self-provisioning Stage 1, 2026-10-02) ──
    # ``mcp_set_env`` — non-secret config.env writer, the complement of
    # ``kms_attach`` (which owns the secret/marker lane). Registered
    # under the ``infra`` category so agents opt in via the SAME
    # ``tools.allow`` entry as the KMS trio — ``agents/worker/meta.json``
    # already carries ``infra``, so install worker skills that need
    # MCP env writes can call it with NO meta.json change (KMS-trio
    # precedent).
    mcp_env_tool_list = create_mcp_env_tools(manager, current_instance_id)
    tools.extend(mcp_env_tool_list)

    # ── Context tools (list/read shared context directory) ──
    # Always available — internal agents need this to inspect accumulated context
    # without exposing the on-disk path. The hosted MCP server exposes the
    # equivalent tools for external agent systems.
    context_tool_list = create_context_tools(manager, current_instance_id)
    tools.extend(context_tool_list)

    # ── Shared context metadata tools (KV upsert/delete/clear) ──
    # Always available — internal agents store and read lightweight metadata
    # (e.g., "last_seen", "topic", "user_locale") keyed by the context_key
    # partition. Auto-resolves context_key from the caller via closure.
    shared_meta_kv_tool_list = create_shared_meta_kv_tools(manager, current_instance_id)
    tools.extend(shared_meta_kv_tool_list)

    # ── Blueprint tools (project blueprint search/get/list, restricted create/update) ──
    # Always available — read tools are unrestricted; write tools (create/update)
    # are gated by runtime agent_id check (_is_writer_authorized).
    blueprint_tool_list = create_blueprint_tools(manager, current_instance_id, agent_id)
    tools.extend(blueprint_tool_list)

    # ── Doc maintenance tools (doc-maintainer agent's restricted write surface) ──
    # The doc-maintainer agent is the ONLY agent that should be invoking
    # doc_write / comment_edit (they are absent from all other agents'
    # tools.allow). commit_docs_validated is restricted to the blueprinter.
    doc_write_tool_list = create_doc_write_tools(manager, current_instance_id, agent_id)
    tools.extend(doc_write_tool_list)
    comment_edit_tool_list = create_comment_edit_tools(manager, current_instance_id, agent_id)
    tools.extend(comment_edit_tool_list)
    doc_commit_tool_list = create_doc_commit_tools(manager, current_instance_id, agent_id)
    tools.extend(doc_commit_tool_list)

    # ── System tools (read-only env / config / health snapshots) ──
    # Always available — internal agents use these for fast triage of
    # runtime state (which DB backend, which config section is loaded,
    # what env vars are in scope) without exposing the on-disk paths.
    # Secrets are masked by default; agents must opt into ``nomask=True``
    # to see raw values.
    system_tool_list = create_system_tools(manager, current_instance_id)
    tools.extend(system_tool_list)

    system_log_tool_list = create_system_log_tools(manager, current_instance_id, agent_id)
    tools.extend(system_log_tool_list)

    # ── System Upgrade tools (release/upgrade observability + actor pair; P2.2 A+B) ──
    # §8 checklist item 5 — the CRITICAL list-append: decorator-only =
    # never constructed = silently invisible (precedents: job_tools above,
    # question_tool_list). The category is PRIVILEGED (R-SR16): the tool
    # filter never default-grants it — a privileged category reached ONLY
    # via an explicit tools.allow entry naming "system_upgrade" (ari's
    # entry landed with Dispatch B).
    upgrade_tool_list = create_upgrade_tools(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(upgrade_tool_list)

    # ── Attestation tools (Leader Completion Attestation, Phase 1, 2026-09-05) ──
    # Same critical list-append pattern as upgrade_tool_list above.
    # Leader-scoped via explicit tools.allow opt-in; NOT privileged
    # per D7 (CLOSED) — full boundary argument in
    # daemon/tools/attestation.py module docstring header.
    # Decorator-only registration is SILENTLY INVISIBLE — missing this
    # extend means the leader cannot call attest_completion even though
    # it appears in tools.allow.
    attestation_tool_list = create_attestation_tools(
        manager, current_instance_id, agent_id
    )
    tools.extend(attestation_tool_list)

    # ── ens-db tools (W1-P2, task 2.2) — direct ensemble_prod access ──
    # Privileged category (R-SR16, architect §4.1). Tools reach ONLY
    # the daemon's own DB on the shared engine (read path) or the
    # dedicated 2+3 repair pool (writer). Three gates on the repair
    # writer: kill-switch (default ON), input validation (idempotent
    # DO$$-only, refuse *.sql, refuse self-surgery), and confirm
    # nonce (single-use, 5-min TTL, action-bound). Decorator-only
    # registration is SILENTLY INVISIBLE — the extend below is the
    # third step of the three-step registration seam (decorator +
    # registry entry + construction — all three required).
    ens_db_tool_list = create_ens_db_tools(
        manager, current_instance_id, agent_id
    )
    tools.extend(ens_db_tool_list)

    # ── service tools (service-tool Phase 1, 1.C.5) — detached process management ──
    # Default-enabled per override 2026-09-16
    # (.agents/shared/planning/service-tool/decisions.md §D4 — D4
    # Option A reversed; service is NOT in PRIVILEGED_TOOL_CATEGORIES):
    # the default-open universe grants the tools to every agent, and
    # explicit-allow agents carry them via ``tools.allow``; the global
    # kill-switch ``ENSEMBLE_SERVICE_TOOL_ENABLED=0`` is the
    # unconditional off.
    # Manager dereferenced at CALL time (the factory tolerates a None-stub
    # manager for the loader warm-list). Decorator-only registration is
    # SILENTLY INVISIBLE — the extend below is the third step of the
    # three-step registration seam (decorator + registry entry +
    # construction — all three required).
    service_tool_list = create_service_tools(
        manager, current_instance_id, agent_id, version_tag=version_tag
    )
    tools.extend(service_tool_list)

    # ── ens-env tools (Stage 1 of the self-provisioning chain,
    # feature/od-self-provisioning, 2026-10-02) — single-tool
    # category exposing ``ens_env_read`` so install worker skills
    # can self-read the ensemble's live LLM connection values for
    # the BYOK reuse chain. The factory tolerates a None-stub
    # manager for the loader warm-list — the tool reads ``os.environ``
    # directly at call time and never dereferences the manager. Like
    # ``service``, the category is NOT in PRIVILEGED_TOOL_CATEGORIES:
    # agents that need it opt in via ``tools.allow: ["ens-env"]`` (the
    # worker meta.json carries this entry; future install skills may
    # add it to other agents as needed). Decorator-only registration
    # is SILENTLY INVISIBLE — this list-extend is the third step of
    # the three-step registration seam (decorator + CATEGORY_MODULES
    # entry + KNOWN_TOOL_NAMES + this construction call — all
    # required).
    ens_env_tool_list = create_ens_env_tools(manager, current_instance_id)
    tools.extend(ens_env_tool_list)

    # ── secrets tools (Phase 1 of agent-secrets, 2026-10-17,
    # plan f11965039) — six-tool category exposing
    # ``secret_generate_ssh_keypair`` /
    # ``secret_generate_api_token`` / ``secret_store`` /
    # ``secret_list`` / ``secret_read_public`` / ``secret_retire``
    # that operate on the Fernet-encrypted ``secrets`` +
    # ``secrets_audit`` PG tables via the in-process
    # ``SecretService`` (the manager's ``_secret_service`` field).
    # The category is entry #7 in ``PRIVILEGED_TOOL_CATEGORIES``
    # (sextet → septet) — NEVER default-granted; the day-one
    # allow-list (Q2 ruling) is ``worker``, ``tester``,
    # ``leader``, ``ari`` only. Agents outside that allow-list
    # get ZERO secrets tools through both the
    # ``_strip_privileged_category_tools`` default-deny strip
    # (instance.py:6169) AND the ``resolve_tool_filter``
    # empty-allow branch (instance.py:373). The factory tolerates
    # a None-stub manager for the loader warm-list (the
    # ``ens_env_tools`` pattern at :6080-6098) — the tool bodies
    # dereference ``manager._secret_service`` at call time, so
    # the service lifecycle stays in the manager's hands. Same
    # three-step registration seam as the sibling categories:
    # decorator (in ``secrets_tools.py``) + ``CATEGORY_MODULES``
    # entry (``_tool_registry.py``) + KNOWN_TOOL_NAMES + this
    # construction call — all required. The factory returns a
    # list of 6 StructuredTool objects; each carries the
    # ``_tool_category`` attr stamped by ``@register_tool_category``
    # so the ``_apply_tool_filter`` resolution sees them as
    # ``secrets``-category and the default-deny strip catches
    # them on non-allow agents.
    from .secrets_tools import create_secret_tools
    secret_tool_list = create_secret_tools(manager, current_instance_id)
    tools.extend(secret_tool_list)

    # ── settings tools (Phase 2 of settings-worker-slots,
    # 2026-10-18) — three-tool category exposing
    # ``settings_get`` / ``settings_set`` / ``settings_clear``
    # over the daemon-global managed-key registry
    # (``limits.llm_concurrency`` / ``limits.worker_pool_size`` /
    # ``limits.chat_worker_pool_size``) via the wired
    # ``SettingsService`` (the router-owned ``_settings_service``
    # DI global — NOT a manager field; the council-B3 option-(b)
    # seam reads it directly at call time). The category is
    # entry #8 in ``PRIVILEGED_TOOL_CATEGORIES`` (septet →
    # octet) — NEVER default-granted; the ari + leader
    # ``tools.allow`` entries landed 2026-10-18 (P3). Every
    # non-allowed agent still resolves ZERO settings tools through
    # both the ``_strip_privileged_category_tools`` default-deny
    # strip AND the ``resolve_tool_filter`` empty-allow branch. The
    # factory tolerates a None-stub manager for the loader
    # warm-list (the ``ens_env_tools`` pattern) — the tool
    # bodies dereference the router DI global at call time.
    # HONEST never-live contract (D5): every write/clear
    # response states ``applies_at: "next daemon restart"`` +
    # ``live: false``. Same three-step registration seam as the
    # sibling categories: decorator (in ``settings_tools.py``) +
    # ``CATEGORY_MODULES`` entry (``_tool_registry.py``) +
    # DYNAMIC_TOOL_NAMES + KNOWN_TOOL_NAMES + this construction
    # call — all required (decorator-only registration is
    # SILENTLY INVISIBLE, instance.py:6091-6095).
    from .settings_tools import create_settings_tools
    settings_tool_list = create_settings_tools(manager, current_instance_id)
    tools.extend(settings_tool_list)

    # ── remote-hands tools (2026-10-22) — the four-tool category
    # exposing ``mcp_rpc_list_machine`` / ``mcp_rpc_connect`` /
    # ``mcp_rpc_command`` / ``mcp_rpc_disconnect`` — the AGENT-facing
    # surface of the remote-hands protocol (SPEC.md v0.1). The tools
    # wrap the shared ``daemon.services.mcps_gateway`` package, which the
    # manager mounts as the ``mcps_gateway_service`` property (one
    # service per process: the roster of the enrolled machines is GLOBAL
    # state, exactly like the board).
    #
    # The category is entry #15 in ``PRIVILEGED_TOOL_CATEGORIES`` (14 →
    # 15) — NEVER default-granted; the ari + leader ``tools.allow``
    # entries are the only access paths. Every non-allowed agent still
    # resolves ZERO remote-hands tools through both the
    # ``_strip_privileged_category_tools`` default-deny strip AND the
    # ``resolve_tool_filter`` empty-allow branch. Defence in depth: a
    # LITERAL tool name in an allow list bypasses the category gate, so
    # every tool body ALSO carries its own ``agent_id in {"ari",
    # "leader"}`` runtime gate. Both gates are required.
    #
    # The factory tolerates a manager without the property (the
    # ``*_if_available`` posture): an unwired gateway yields an EMPTY
    # tool list instead of raising. Same three-step registration seam as
    # the sibling categories: decorator (in ``mcp_rpc_tools.py``) +
    # ``CATEGORY_MODULES`` entry (``_tool_registry.py``) +
    # DYNAMIC_TOOL_NAMES + KNOWN_TOOL_NAMES + this construction call —
    # all required (decorator-only registration is SILENTLY INVISIBLE).
    #
    # The extend MUST precede ``create_help_tool`` /
    # ``scan_tools_for_full_docs`` / ``_apply_tool_filter`` below: the
    # scan is what registers the ``mcp_rpc`` category in the registry,
    # and the filter is what resolves the allow entry against it.
    mcp_rpc_tool_list = create_mcp_rpc_tools_if_available(
        manager, current_instance_id, agent_id, agent_tag=version_tag
    )
    tools.extend(mcp_rpc_tool_list)

    # ── Plugin subsystem Port tools (slice ⑤ tier-1 wiring; REC §4.3
    # row ⑤ PROVES line + ⑤b native-lane-LIVE precondition) ──
    # Native plugin tools (od.generate / od.compose_brief / od.save /
    # od.lint) built from the Port registry by the plugin tool
    # factory. UNIFORM binding — every instance's toolset carries
    # them, and per-agent tools.allow/deny gating (the same
    # _apply_tool_filter path as every other category) decides
    # visibility; designer opts in via its meta.json allow list. NOT
    # special-cased per agent. Graceful degradation is contractual:
    # an absent/invalid plugin tree yields fewer/no tools (the
    # factory's refused list) and ANY build failure lands in the
    # except below — the instance still boots, the agent sees
    # tool-not-bound, and the designer path falls back to its text
    # lane. Refused Ports are logged and simply not bound.
    try:
        plugin_tool_list, plugin_refused = build_plugin_tools()
    except Exception as exc:  # noqa: BLE001 — plugin problems must never block instance assembly
        logger.warning(
            f"Plugin tool binding failed; continuing without plugin "
            f"tools: {exc}"
        )
        plugin_tool_list, plugin_refused = [], []
    if plugin_refused:
        logger.warning(
            f"Plugin ports refused at tool build (not bound): "
            f"{plugin_refused}"
        )
    tools.extend(plugin_tool_list)

    # ── MCP tools: load BEFORE creating help tool so we have the names ──
    # IMPORTANT: MCP tools MUST be loaded BEFORE help tool creation
    # because create_help_tool needs MCP tool names for category expansion.
    mcp_tools = _load_mcp_tools(manager, current_instance_id)
    mcp_tool_names: list[str] = []
    if mcp_tools:
        # Extract MCP tool names for help tool and system prompt
        mcp_tool_names = [
            getattr(t, 'name', None) or getattr(getattr(t, 'func', None), '__name__', None)
            for t in mcp_tools
        ]
        mcp_tool_names = [n for n in mcp_tool_names if n]  # Filter None
        # Log-hygiene (step 5): demoted INFO→DEBUG AND shortened to
        # count only — the inline tool-name list made this line
        # arbitrarily long on MCP-heavy instances.
        logger.debug(
            f"Loaded {len(mcp_tools)} MCP tools for instance "
            f"{current_instance_id[:8]}"
        )

    # Add MCP tools BEFORE creating help tool so mcp_tool_names are available
    if mcp_tools:
        tools.extend(mcp_tools)

    # ── Language tools (language preference check, always available) ──
    # Phase 2 wiring: register language_tools module. MUST run BEFORE
    # scan_tools_for_full_docs(tools) so the help tool sees the language
    # category for documentation expansion.
    language_tool_list = create_language_tools()
    tools.extend(language_tool_list)

    # Create help tool - needs mcp_tool_names for MCP category expansion.
    # Forward version_tag so help docs reflect the version's tools.allow/deny
    # (Batch 3 fix: create_help_tool was version-blind).
    help_tool = create_help_tool(tools, agent_id, mcp_tool_names, version_tag=version_tag)
    tools.append(help_tool)

    # Scan ALL tools (including MCP + help) to populate _tool_metadata
    # MUST run after all tools are added to the list
    scan_tools_for_full_docs(tools)
    
    # Apply tool filtering based on agent's tools config
    tools = _apply_tool_filter(tools, agent_id, mcp_tool_names, version_tag=version_tag)
    
    return tools


def _strip_privileged_category_tools(tools: list[Any]) -> list[Any]:
    """Strip default-deny categories from a default-allow (unfiltered) list.

    BEHAVIORAL criterion (the W4 leader decision,
    reviewer council 2026-10-02; see .agents/shared/planning/
    service-tool/decisions.md §D4 — D4 Option A reversed, service
    REMOVED): categories in
    ``PRIVILEGED_TOOL_CATEGORIES`` are never default-granted — an
    agent reaches them ONLY through an explicit ``tools.allow`` entry
    naming the category or one of its tools. The default-allow paths
    below (no tools config at all, or an empty allow+deny pair — e.g.
    ``watcher``) would otherwise default-grant them.

    The live set is the ``PRIVILEGED_TOOL_CATEGORIES`` registry
    constant in ``daemon/tools/_tool_registry.py`` — it is
    deliberately NOT enumerated here, because a hard-coded copy of
    the set goes stale on every category addition (the set grew 8 ->
    9 -> 10 -> 12 across the ari-tools commission). Read the constant
    for the current membership; the SAME-PR five-pin exact-set
    assertions are the structural guard that the set and the pins
    never diverge.

    The set is the behavioral union of default-deny categories, NOT a
    trust-tier hierarchy: "privileged" here answers exactly one
    question — "does this category need filter-level default-deny?"
    (persistent, daemon-escaping authority no registry-scoped kill
    site can reach) — and does NOT rank categories by trust.

    Defense-in-depth with the ``resolve_tool_filter`` empty-allow branch:
    that one covers the empty-allow + non-empty-deny universe construction;
    this one covers the two return-all paths.
    """
    return [
        t for t in tools
        if getattr(t, "_tool_category", None) not in PRIVILEGED_TOOL_CATEGORIES
    ]


def _apply_tool_filter(tools: list[Any], agent_id: str, mcp_tool_names: list[str] | None = None, version_tag: str | None = None) -> list[Any]:
    """Apply tool filtering based on agent's tools configuration.
    
    Args:
        tools: List of all tools (before filtering)
        agent_id: The agent identifier to look up tools config
        mcp_tool_names: Optional list of MCP tool names for category expansion.
        version_tag: Optional version tag to resolve tools config from the
            versioned registry (e.g., ``"v2"``). Falls back to base resolved
            meta if the tagged version is not found.
        
    Returns:
        Filtered list of tools based on agent's tools config.
        Returns all tools if no config or config is empty.
    """
    # Import registry locally to avoid circular imports
    from ..registry import get_registry

    # Get agent metadata — prefer versioned meta when a version_tag is provided,
    # fall back to base resolved meta to preserve backward compatibility
    # (fix: reviewerv2 instances were getting base v1 tools.allow).
    registry = get_registry()
    agent_meta = registry.get_version(agent_id, version_tag)
    if agent_meta is None:
        agent_meta = registry.get_resolved(agent_id)

    if agent_meta is None or agent_meta.tools is None:
        # No tools config → all tools allowed (backward compatible) —
        # except privileged categories (R-SR16): opt-in-only, never
        # default-granted.
        return _strip_privileged_category_tools(tools)

    # Collect all tool names for MCP category expansion
    all_tool_names: set[str] = set()
    
    # Add MCP tool names first (they may not be in the tools list yet)
    if mcp_tool_names:
        all_tool_names.update(mcp_tool_names)
    
    # Add tool names from the tools list
    for tool in tools:
        tool_name = getattr(tool, 'name', None)
        if tool_name is None:
            # Fallback: try to get from func
            func = getattr(tool, 'func', None) or getattr(tool, 'coroutine', None)
            if func:
                tool_name = getattr(func, '__name__', None)
        if tool_name:
            all_tool_names.add(tool_name)

    # Resolve the filter with MCP-aware category expansion.
    # Innate skills (e.g. "chart") implicitly grant the tool categories
    # they require, so the agent does not have to repeat them in `tools.allow`.
    effective_allow = expand_allow_for_innate_skills(
        agent_meta.tools.allow,
        agent_meta.innate_skills,
    )
    allowed_tools = resolve_tool_filter(
        allow=effective_allow,
        deny=agent_meta.tools.deny,
        all_tool_names=all_tool_names,
    )

    # If None returned, all tools are allowed — except privileged
    # categories (R-SR16): opt-in-only, never default-granted.
    if allowed_tools is None:
        return _strip_privileged_category_tools(tools)

    # Filter tools by name
    filtered_tools = []
    for tool in tools:
        tool_name = getattr(tool, 'name', None)
        if tool_name is None:
            # Fallback: try to get from func
            func = getattr(tool, 'func', None) or getattr(tool, 'coroutine', None)
            if func:
                tool_name = getattr(func, '__name__', None)

        if tool_name is None:
            logger.warning(f"Tool has no name attribute — skipping filter for: {type(tool)}")
            continue

        if tool_name and tool_name in allowed_tools:
            filtered_tools.append(tool)

    if len(filtered_tools) < len(tools):
        logger.debug(f"Filtered tools for {agent_id}: {len(tools)} → {len(filtered_tools)} "
                     f"(removed: {set(t.name for t in tools if hasattr(t, 'name')) - allowed_tools})")

    return filtered_tools
