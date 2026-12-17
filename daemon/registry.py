"""Centralized agent registry for discovering and managing agent metadata.

Size rationale (~1827 lines, refreshed 2026-12-09): this file is the ONE
registry unit — directory discovery (versioned ``base[tag]`` parsing +
custom-agent merge) and the resolution surface layered on top of it
(``get`` / ``get_resolved`` / ``get_version`` / ``resolve_to_id``), plus
the two mirrored per-agent budget resolvers (``resolve_recursion_limit``
and ``resolve_turn_step_budget``) and the single composite-key derivation
(``compose_agent_space_key``). The resolvers are DELIBERATELY mirror
implementations of one another (a per-agent ceiling on a graph-level
budget) — splitting them into separate modules would let their precedence
tables drift, which is the exact trap the mirror exists to prevent. The
composite key must stay beside discovery because it IS discovery's key
format (``_parse_agent_dir_name``), and every ``agent_space_key`` seam
depends on that one derivation. The turn-step-budget lane grew this file
~222 lines into the 1000-3000 band; a future split would have to keep the
two resolvers' parity and the single composite-key derivation together.
"""

import json
import logging
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

# Directories to skip during agent discovery.
# Underscore-prefixed directories are shared scaffolding / templates and are
# not standalone agents (no meta.json). Adding them here silences the
# "No meta.json found for agent directory" warning at startup and avoids
# pointless work in ``discover()``.
SKIP_DIRS: frozenset[str] = frozenset({
    "_trash",
    "_baby_template",
    "_prompt_system",
    "_inner_soul",
})

# Directory-name suffix parser for tagged agent versions.
# A directory named "developer[v2]" is parsed as base "developer" + tag "v2".
# The tag must contain only letters, digits, underscores, or hyphens (no
# path chars, no nested brackets). Names like "dev[[v2]]" or "dev[../etc]"
# do NOT match and are treated as plain agent ids.
_TAG_PATTERN = re.compile(r'^([^\[\]]+)\[([A-Za-z0-9_-]+)\]$')


def compose_agent_space_key(
    base_agent_id: str | None,
    version_tag: str | None,
) -> str | None:
    """Canonical snapshot-space key for a versioned agent identity (vsss).

    THE single derivation every ``agent_space_key`` seam uses (capture
    stamping, warm-start search, backfill). Mirrors the registry's own
    composite key format exactly (:meth:`AgentRegistry.get_version` /
    discovery at ``_register_discovered``):

    * tagged definition   → ``f"{base_agent_id}[{version_tag}]"``
      (e.g. ``'developer[v2]'``);
    * untagged definition → bare ``base_agent_id`` (e.g.
      ``'developer'``, ``'tester'``).

    NEVER derived from meta.json ``version`` (both ``developer`` and
    ``developer[v2]`` carry ``"version": "2.0.0"`` — that field
    collides across the versioned directories and is a display
    version, not an identity). Identity comes from the DIRECTORY
    suffix only (``_parse_agent_dir_name``), as persisted on
    ``instances.agent_id`` + ``instances.agent_tag``.

    Returns ``None`` when ``base_agent_id`` is missing/blank — the
    caller stamps no space (row stays NULL ⇒ matches NO version's
    automatic warm-start: fail-closed, version-unattributable).

    Args:
        base_agent_id: Base agent identifier (never a composite key).
        version_tag: Directory-name tag (e.g. ``"v2"``) or ``None``.

    Returns:
        The canonical space key string, or ``None`` when unresolvable.
    """
    if base_agent_id is None:
        return None
    base = str(base_agent_id).strip()
    if not base:
        return None
    tag = str(version_tag).strip() if version_tag else ""
    if tag:
        return f"{base}[{tag}]"
    return base


def _parse_agent_dir_name(dir_name: str) -> tuple[str, str | None]:
    """Parse a directory name, extracting optional [tag] suffix.

    Examples:
        "developer" → ("developer", None)
        "developer[v2]" → ("developer", "v2")
        "developer[test_version]" → ("developer", "test_version")
        "dev[[v2]]" → ("dev[[v2]]", None)  # no match, inner brackets
        "dev[../etc]" → ("dev[../etc]", None)  # no match, path chars

    Returns:
        Tuple of (base_agent_id, version_tag or None)
    """
    match = _TAG_PATTERN.match(dir_name)
    if match:
        return match.group(1), match.group(2)
    return dir_name, None

# Backward-compatibility aliases for renamed agent IDs.
# Maps old agent_id -> new canonical agent_id. Used by ``resolve_pure_id``
# and (transitively) by ``resolve_path_to_id`` and ``exists`` so that
# persisted references to the old ID continue to resolve after a rename.
#
# NOTE: 'coder' was removed from this map because agents/coder/ now exists
# as a separate, canonical agent (direct hands-on implementer, distinct
# from developer). Stale DB rows with agent_id='coder' will load
# agents/coder/'s metadata directly.
AGENT_ID_ALIASES: dict[str, str] = {}


class ToolFilter(BaseModel):
    """Tool filtering configuration for an agent.

    Controls which tools an agent can access.
    - allow: If present, ONLY these tools/categories are included
    - deny: Tools/categories to exclude from the agent's callable tools.
      deny wins over allow. Also strips the category's backing agent(s)
      from the auto-derived ``team_members`` set (see
      :data:`daemon.tools._auth.TOOL_REQUIRED_AGENTS`).
    - deny_spawn: Tool categories whose backing agents are blocked from
      the auto-derived ``team_members`` set. Unlike ``deny``, this does
      NOT remove the category from the agent's callable tools — the
      agent can still call the tools, just cannot auto-spawn the backing
      agent directly. Use when an agent needs a tool (e.g. ``chart``)
      but must not spawn its backing agent (e.g. ``charter``).
    - Both empty/missing: All tools allowed (backward compatible)
    """

    allow: Annotated[list[str] | None, Field(
        default=None,
        description="List of tool categories or individual tool names to allow. "
                    "If present, only these tools are included."
    )] = None

    deny: Annotated[list[str] | None, Field(
        default=None,
        description="List of tool categories or individual tool names to deny. "
                    "These are excluded even if in allow. A denied category "
                    "also strips its backing agent(s) from the implied "
                    "team_members set used by the spawn-authorization gate."
    )] = None

    deny_spawn: Annotated[list[str] | None, Field(
        default=None,
        description="List of tool categories whose backing agents are blocked "
                    "from the auto-derived team_members set. Unlike ``deny``, "
                    "this does NOT remove the tools from the agent's callable "
                    "set — the agent keeps tool access but cannot spawn the "
                    "backing agent directly. Use for agents that need a tool "
                    "(e.g. ``chart``) but must not spawn its backing agent "
                    "(e.g. ``charter``)."
    )] = None

    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "example": {
                "allow": ["bash", "filesystem", "instance", "help"],
                "deny": ["write_file", "edit_file"],
                "deny_spawn": ["chart", "image"]
            }
        }
    )


class ContextInjectionConfig(BaseModel):
    """Structured per-agent context-injection configuration.

    Attributes:
        heuristic_match_shared_md_files: When ``True``, the heuristic
            ``.md`` file matching from the filesystem runs and produces
            ``[SYSTEM CONTEXT: Shared Context]`` messages. When ``False``
            (the default), this feature is skipped. Defaults to ``False``
            so agents without an explicit opt-in do not pay the RAG cost.
    """
    heuristic_match_shared_md_files: bool = Field(
        default=False,
        description=(
            "When true, the heuristic .md file matching from the "
            "filesystem runs and produces [SYSTEM CONTEXT: Shared "
            "Context] messages. Default false."
        ),
    )
    model_config = ConfigDict(extra="ignore")


class LLMModelWeight(BaseModel):
    """One entry of meta.json ``llm_models`` — a model name and its selection weight.

    Strict validation happens at Pydantic load time here:
      - ``model``: stripped of whitespace; empty/whitespace-only rejected.
      - ``weight``: bool rejected; float truncated to int; numeric string
        coerced; values < 1 rejected.

    Weight clamping to ``[1, 100]`` still happens at selection time in
    :func:`daemon.services.llm_load_balancer._select_weighted_model`
    (belt-and-suspenders for directly-constructed objects). Pydantic
    ``ValidationError`` (structural or per-entry) is caught by
    :meth:`AgentRegistry.discover` which retries without ``llm_models``.

    Architectural note: ``LLMModelWeight`` is defined here (not in
    ``daemon/services/llm_load_balancer.py``) to avoid a circular import —
    ``daemon/services/__init__.py`` eagerly imports modules that depend on
    ``daemon.registry``, so the registry must be the leaf of the dependency
    graph. The algorithm module imports this class from here.
    """

    model_config = ConfigDict(extra="ignore")

    model: str = Field(
        ...,
        min_length=1,
        description="The LLM model identifier (e.g., 'gpt-4o', 'claude-sonnet-4'). Must be non-empty.",
    )
    weight: int | float = Field(
        default=1,
        description=(
            "Selection weight, clamped to [1, 100] at selection time. "
            "Accepts int or float; floats are truncated (50.5 → 50)."
        ),
    )

    @field_validator("model", mode="before")
    @classmethod
    def _validate_model_name(cls, value: Any) -> Any:
        """Strip whitespace; reject empty/whitespace-only model names.

        W4 fix: ``min_length=1`` above passes ``"   "`` because the string
        has length > 0. This validator strips and rejects whitespace-only
        values, so the discover() retry path drops the whole ``llm_models``
        list instead of silently producing a broken selection. Returns the
        stripped value so downstream code (algorithm, persistence) gets the
        clean name.
        """
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("model name must not be empty or whitespace-only")
            return stripped
        return value

    @field_validator("weight", mode="before")
    @classmethod
    def _validate_weight(cls, value: Any) -> Any:
        """Validate weight — reject bool, accept float (truncate) and numeric strings.

        Per the per-entry type contract (Phase 2 / Issue #7):

        - ``bool`` → REJECTED (``True``/``False`` would otherwise be coerced
          to ``1``/``0`` because ``isinstance(True, int)`` is True in Python
          and Pydantic auto-coerces).
        - ``float`` with fractional part → COERCED to ``int`` via ``int()``
          (truncates 50.7 → 50, matches the plan's spec).
        - ``int`` → accepted as-is.
        - ``str`` → coerced to ``int`` if numeric (``"50"`` → 50,
          ``"50.5"`` → 50); rejected if non-numeric.
        - ``None`` → defaults to ``1``.
        - Anything else → rejected.

        W3 fix: weight must be ``>= 1``. Negative or zero weights are
        rejected at Pydantic load time. The discover() retry path catches
        the resulting ``ValidationError`` and drops the whole ``llm_models``
        list — making bad configs visible at load time instead of silently
        producing broken selections. Selection-time clamping in
        ``_select_weighted_model`` is belt-and-suspenders for directly-
        constructed objects and is NOT changed by this.
        """
        if isinstance(value, bool):
            raise ValueError(
                "weight must be a numeric value, not a bool "
                "(isinstance(True, int) is True but booleans are semantically invalid)"
            )
        if value is None:
            coerced = 1
        elif isinstance(value, int):
            coerced = value
        elif isinstance(value, float):
            # Truncate: int(50.7) == 50, int(-0.5) == 0 (then rejected below).
            coerced = int(value)
        elif isinstance(value, str):
            s = value.strip()
            if not s:
                coerced = 1
            else:
                try:
                    coerced = int(s)
                except ValueError:
                    try:
                        coerced = int(float(s))
                    except (TypeError, ValueError):
                        raise ValueError(
                            f"weight string {value!r} is not a numeric value"
                        )
        else:
            raise ValueError(
                f"weight must be int, float, or numeric string; got {type(value).__name__}"
            )
        if coerced < 1:
            raise ValueError(
                f"weight must be >= 1 (got {coerced})"
            )
        return coerced


class AgentMetadata(BaseModel):
    """Complete agent metadata."""

    id: str = Field(..., description="Unique agent identifier (e.g., 'developer')")
    name: str = Field(..., description="Display name")
    description: str = Field(default="", description="Agent description")
    icon: str = Field(default="🤖", description="Emoji icon")
    color: str = Field(default="accent-blue", description="Color theme")
    version: str | None = Field(default=None, description="Agent version")
    path: Path = Field(..., description="Resolved absolute path to agent directory")
    # Phase C — User Directive #5A (R-A2 lifecycle ruling).
    # Custom agents are DB-born; the on-disk ``agents/<dir>/``
    # form does NOT exist for them. The hybrid registry
    # surfaces customs as ``AgentMetadata`` instances with
    # ``is_custom=True``; ``path`` carries a sentinel that
    # ``Path.exists()`` returns False for (``<custom-agent>/<id>``
    # — POSIX-invalid characters guarantee no real dir is ever
    # matched). Loaders / spawn paths thread ``is_custom`` to
    # decide whether the resolution hook (``resolve_prompts_from_db``)
    # runs with the empty-state flip (R-A2 hook at
    # ``daemon/loader.py:resolve_prompts_from_db``).
    is_custom: bool = Field(
        default=False,
        description=(
            "True when this metadata was synthesized from a "
            "custom_agent_configs row (User Directive #5A, "
            "DB-born; no on-disk file)."
        ),
    )
    # Phase C — tombstone marker for soft-deleted customs. The
    # hybrid registry's discover() sweep sets this on the
    # in-memory AgentMetadata so caller-side filters can hide
    # deleted rows from operator-facing listings WITHOUT an
    # extra DB roundtrip. NOT serialized into
    # ``custom_agent_configs`` directly; rebuilt from the
    # ``deleted_at`` column at discovery time.
    is_custom_deleted: bool = Field(
        default=False,
        description=(
            "True for soft-deleted customs (R-A2 lifecycle trash; "
            "custom_agent_configs.deleted_at IS NOT NULL). Hidden "
            "from active listings; visible to the audit surface."
        ),
    )
    system: bool = Field(default=False, description="Whether this is a system agent")
    capabilities: list[str] = Field(default_factory=list, description="Agent capabilities")
    tags: list[str] = Field(default_factory=list, description="Agent tags")
    innate_skills: list[str] = Field(default_factory=list, description="Innate skills from shared registry")
    tools: ToolFilter | None = Field(
        default=None,
        description="Tool filtering configuration. None means all tools allowed."
    )
    llm_model: str | None = Field(default=None, description="Override the global LLM model for this agent")
    llm_models: list[LLMModelWeight] | None = Field(
        default=None,
        description=(
            "Weighted random selection of LLM models at instance creation. "
            "When present and non-empty, ONE model is picked at instance creation "
            "(proportional to weights, clamped to [1, 100]) and frozen for the "
            "instance's lifetime. Higher priority than ``llm_model`` but lower than "
            "spawn-time model override. Models not in ``config.llm.allowed_models`` "
            "are filtered out (silent skip). Empty array = backward-compatible."
        ),
    )
    team_members: list[str] = Field(
        default_factory=list,
        description=(
            "Canonical agent_ids that THIS agent is allowed to spawn via "
            "spawn_instance. Empty/missing means deny-by-default — the agent "
            "cannot spawn any other agents. Enforced by the spawn_instance "
            "tool layer before any DB transaction. Aliases are resolved to "
            "canonical ids via the registry."
        ),
    )
    skill_injection: bool = Field(
        default=False,
        description="Whether this agent should have dynamic skills injected into conversations.",
    )
    snapshot_enabled: bool = Field(
        default=False,
        description=(
            "Opt-in gate for snapshot warm-start consumption via the "
            "spawn_instance tool (unify-spawn-tools, 2026-10-05): when "
            "true on the TARGET (being-spawned) agent, callers may pass "
            "snapshot_id / tags / verify / allow_cross_project to "
            "spawn_instance and the tool warm-starts the child from the "
            "best matching snapshot (cold fallback on any miss — R14 "
            "fail-soft). Default False (absent/false) = plain cold "
            "spawn: no snapshot search, no snapshot output. This gates "
            "CONSUMPTION only — snapshot_create (capture, R15-gated) "
            "and snapshot_search (read-only) are separate per-tool "
            "grants and are NOT affected."
        ),
    )
    skill_search_interval: int = Field(
        default=1,
        ge=1,
        description=(
            "How many user messages to cache skill-search results for "
            "before re-searching. 1 (default) = search every message "
            "(current behavior). N > 1 = search every Nth message, reuse "
            "the cached result in between. The first message ALWAYS "
            "searches (no cache yet). Per-agent config; only consulted "
            "when ``skill_injection`` is true. The expensive 3-stage "
            "search (BM25 → embedding → LLM, ~200-2000ms) runs on the "
            "first message of each window and is skipped on the next "
            "``N-1`` messages."
        ),
    )
    blueprint_inactive: bool = Field(
        default=False,
        description=(
            "Opt-out flag for Project Blueprint injection. When True, "
            "the agent receives NO blueprint messages on first turn. "
            "Default False (active) — blueprint is opt-OUT, not opt-in. "
            "Utility agents (kb-writer, blueprinter) set this to True."
        ),
    )
    context_injection: ContextInjectionConfig = Field(
        default_factory=ContextInjectionConfig,
        description=(
            "Per-agent context-injection configuration. Set to an object "
            "like '{\"heuristic_match_shared_md_files\": true}' to "
            "opt in to heuristic .md file matching. Default "
            "heuristic_match_shared_md_files=False."
        ),
    )
    lifecycle_hooks: dict[str, list[str]] = Field(
        default_factory=dict,
        description=(
            "Maps lifecycle event names (e.g. 'on_complete') to a list of hook "
            "function names registered in the dispatcher. Empty dict (default) "
            "= no hooks. The value is a list so multiple hook functions can be "
            "configured per event. Example: {\"on_complete\": [\"add_to_shared_context_md_files\"]}"
        ),
    )
    default_queue: str | None = Field(
        default=None,
        description=(
            "Default job queue for this agent's ``job_create`` calls when no "
            "``queue_id`` is supplied. Accepts either a system-queue reference "
            "(canonical name like ``system_parallel_queue`` OR short alias "
            "like ``parallel`` — short aliases ALWAYS mean the system queue, "
            "case-insensitive; a user queue literally named ``parallel`` can "
            "never shadow the alias) or a plain project-queue name (e.g. a "
            "team-specific user queue). The tool layer resolves it per-project "
            "at call time; an alias key is canonicalized to the full system "
            "name before lookup. None (default) = no agent-level default — "
            "the service default applies (system_fifo_queue for "
            "job_type=task). Normalized at discovery: whitespace-stripped, "
            "empty → None."
        ),
    )
    mcp_full_access: list[str] = Field(
        default_factory=list,
        description=(
            "Per-agent opt-out from the built-in MCP server read-only "
            "filter (CR-3). Names the built-in MCP servers (e.g. "
            "'plane') for which THIS agent receives the FULL tool "
            "surface — write tools are NOT stripped. Empty list "
            "(default) = no opt-out, read-only strip applies as the "
            "global fail-closed default. Entries are validated against "
            "the built-in server registry in ``validate_tool_configs``; "
            "unknown entries emit a WARNING and the strip stays applied "
            "(fail closed). Resolved at pre-load time via "
            "``get_version`` then ``get_resolved`` — any identity "
            "lookup failure falls back to \"no opt-out\" so the agent "
            "boots read-only rather than write-open."
        ),
    )
    inject_allowed_models: bool = Field(
        default=False,
        description="When true, inject the allowed-models list into this agent's system prompt at spawn time.",
    )
    council_models: list[str] | None = Field(
        default=None,
        description=(
            "Per-agent override for the injected allowed-models list. "
            "When non-empty AND inject_allowed_models is True, the "
            "appender uses THIS list instead of the global "
            "config.llm.allowed_models. Subset semantics: entries "
            "should still be members of the global allowlist — "
            "spawn_councilor validates against the GLOBAL list and "
            "raises otherwise, so a stale override that drifts out of "
            "the global list will surface as a councilor-spawn error. "
            "None (default) means no override; the global allowlist is "
            "used. Lets the Governor pin its council seat count while "
            "the global allowlist grows for weighted llm_models pools "
            "on worker/coder."
        ),
    )
    version_tag: str | None = Field(
        default=None,
        description="Directory-name derived version tag (e.g., 'v2' for 'developer[v2]'). None = base.",
    )
    caller_model_overrides: dict[str, str | None] = Field(
        default_factory=dict,
        description=(
            "Per-caller model override map keyed by the caller's "
            "agent_id. Used by agent-backed tools (e.g. explore) to "
            "switch the spawned instance's model based on who is "
            "calling. Values: a model name string forces that model; "
            "None means fall back to the system default model. "
            "Missing/empty map = no overrides, default llm_model always wins."
        ),
    )
    recursion_limit_multiplier: float = Field(
        default=1.0,
        description=(
            "Multiplier applied to the global "
            "``limits.graph_recursion_limit`` for this agent. Useful "
            "for long-running working agents (e.g. worker, coder) that "
            "need more LangGraph steps than the global default. "
            "Example: ``5`` yields 5x the base quota. Ignored when "
            "``recursion_limit`` is set. Non-positive / invalid values "
            "are treated as ``1.0`` (no change) at resolution time. "
            "Default 1.0."
        ),
    )
    recursion_limit: int | None = Field(
        default=None,
        description=(
            "Absolute LangGraph recursion_limit override for this "
            "agent. When set to a positive integer it takes priority "
            "over ``recursion_limit_multiplier``. ``None`` (default) "
            "means defer to the multiplier (and ultimately the global "
            "``limits.graph_recursion_limit``)."
        ),
    )
    turn_step_budget_multiplier: float = Field(
        default=1.0,
        description=(
            "Multiplier applied to the global "
            "``limits.turn_step_budget`` for this agent. The turn-step "
            "budget is the guard that ends a long turn LOUDLY (the "
            "[LOOP TERMINATION] terminal) instead of letting it die on "
            "LangGraph's recursion ceiling. Ignored when "
            "``turn_step_budget`` is set. Non-positive / invalid values "
            "are treated as ``1.0`` (no change) at resolution time. "
            "Default 1.0. LIVE at the dispatch site "
            "(InstanceMessagingService._process_message_with_tracking via "
            "_resolve_turn_step_budget_for_meta): the per-agent resolver "
            "(daemon.registry.resolve_turn_step_budget) is called there, "
            "so this multiplier has effect. The class table "
            "(limits.turn_step_budget_by_agent) sits between the absolute "
            "knob and the multiplier in precedence."
        ),
    )
    turn_step_budget: int | None = Field(
        default=None,
        description=(
            "Absolute per-turn graph-step budget override for this "
            "agent. When set to a positive integer it takes priority "
            "over ``turn_step_budget_multiplier``. ``None`` (default) "
            "means defer to the multiplier (and ultimately the global "
            "``limits.turn_step_budget``). LIVE at the dispatch site "
            "(InstanceMessagingService._process_message_with_tracking via "
            "_resolve_turn_step_budget_for_meta); the class table "
            "(limits.turn_step_budget_by_agent) sits between this "
            "absolute knob and the multiplier."
        ),
    )

    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "example": {
                "id": "developer",
                "name": "Developer",
                "description": "Specializes in code generation and debugging",
                "icon": "💻",
                "color": "accent-cyan",
                "version": "1.0.0",
                "path": "/path/to/agents/developer",
                "system": False,
                "capabilities": ["code_generation", "debugging"],
                "tags": ["coding", "development"],
                "tools": {
                    "allow": ["bash", "filesystem", "instance", "help"],
                    "deny": ["write_file", "edit_file"]
                }
            }
        }
    )

    @field_validator("path", mode="before")
    @classmethod
    def resolve_path(cls, v: Any) -> Path:
        """Ensure path is a Path object."""
        if isinstance(v, Path):
            return v
        return Path(v)


def resolve_recursion_limit(base_limit: int, agent_meta: "AgentMetadata | None") -> int:
    """Return the effective LangGraph ``recursion_limit`` for an agent.

    Applies the per-agent override / multiplier declared in ``meta.json``
    on top of the global ``limits.graph_recursion_limit`` base value so
    long-running working agents (e.g. worker, coder) can be granted a
    larger step quota without raising the global ceiling.

    Precedence (first match wins):
        1. ``agent_meta.recursion_limit`` — a positive absolute override.
        2. ``base_limit * agent_meta.recursion_limit_multiplier`` — the
           multiplier path (default multiplier is ``1.0``).
        3. ``base_limit`` unchanged — when ``agent_meta`` is ``None`` or
           every per-agent knob is unset / invalid.

    Defensive against duck-typed / partial metadata objects and bad
    config values: any non-positive multiplier, non-int absolute, or
    missing attribute falls through to ``base_limit`` so a malformed
    ``meta.json`` can never zero-out the recursion guard.

    Args:
        base_limit: The global ``limits.graph_recursion_limit`` value.
        agent_meta: The agent's :class:`AgentMetadata` (or a duck-typed
            object exposing the optional ``recursion_limit`` /
            ``recursion_limit_multiplier`` attributes). ``None`` is
            treated as "no per-agent override".

    Returns:
        The effective recursion limit as a positive ``int``.
    """
    if agent_meta is None:
        return base_limit

    absolute = getattr(agent_meta, "recursion_limit", None)
    if isinstance(absolute, int) and not isinstance(absolute, bool) and absolute > 0:
        return absolute

    multiplier = getattr(agent_meta, "recursion_limit_multiplier", 1.0)
    if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or multiplier <= 0:
        return base_limit

    return max(1, int(base_limit * multiplier))


def resolve_turn_step_budget(
    base_budget: int,
    agent_meta: "AgentMetadata | None" = None,
    *,
    ceiling: int | None = None,
    class_budgets: Mapping[str, int] | None = None,
    agent_class: str | None = None,
) -> int:
    """Return the effective per-turn graph-step budget for an agent.

    Applies the per-agent override / multiplier / class table declared
    in ``meta.json`` and the operator's per-class table on top of the
    global ``limits.turn_step_budget`` base value, so a long-running
    working agent (e.g. worker, coder) can be granted a larger per-turn
    step quota without raising the global budget.

    The shape and the precedence MIRROR :func:`resolve_recursion_limit`
    exactly — the two guards are the same kind of knob (a per-agent
    ceiling on a graph-level budget), and one resolver that reads
    differently from the other would be a trap.

    Precedence (first match wins):
        1. ``agent_meta.turn_step_budget`` — a positive absolute
           override (meta.json knob).
        2. ``class_budgets[label]`` — a positive int from the
           operator's per-class table (the measured-band override; this
           is where developer=1008 comes from since meta.json is
           off-limits). Label = ``agent_class`` if given, else derived
           from ``agent_meta`` (id + version_tag via
           ``compose_agent_space_key``), else None (no class-table
           lookup).
        3. ``base_budget * agent_meta.turn_step_budget_multiplier`` —
           the multiplier path (default multiplier is ``1.0``).
           Non-positive / invalid → fall through.
        4. ``base_budget``.

    CLAMP: when ``ceiling`` is an int > 0 and the resolved budget is
    >= ceiling, return ``ceiling - 1`` (0 if ceiling == 1) and emit
    ONE ``logger.warning`` mirroring graph.py's
    ``_warn_turn_step_budget_unreachable`` message family (prefix
    ``[TURN-BUDGET] budget unreachable`` and the "recursion limit
    stops the run FIRST" semantics) extended with
    ``agent=<label or ?>``, ``budget=<b>``, ``ceiling=<c>``,
    ``clamped_to=<c-1>``. The clamp applies to the FINAL value on
    every path (including the base path, where it fires when the
    configured base itself is >= the ceiling — the same
    misconfiguration the boot WARN flags). No resolved budget can be
    unreachable.

    KILL-SWITCH: a zero-valued base (``0`` or ``0.0``) returns ``0``
    for EVERY agent and overrides the absolute tier, the class table
    AND the multiplier tier — so ``LimitsConfig.turn_step_budget``'s
    contract "0 = the guard is fully OFF … kill-switched" holds for
    per-agent knobs too: no per-agent budget can resurrect the guard
    once the base is 0.

    Production caller:
    ``InstanceMessagingService._process_message_with_tracking`` via
    ``_resolve_turn_step_budget_for_meta`` (sets
    ``config["configurable"]["turn_step_budget"]`` per run).

    The base (240) is a provisional MEASUREMENT threshold chosen to
    sit below every current ceiling, not a claim about any class's
    band; classes with no measured band fall through to the base —
    they get measured, not guessed.

    Defensive against duck-typed / partial metadata objects and bad
    config values: any non-positive multiplier, non-int absolute, or
    missing attribute falls through to ``base_budget`` so a malformed
    ``meta.json`` can never zero-out the guard.

    Args:
        base_budget: The global ``limits.turn_step_budget`` value.
        agent_meta: The agent's :class:`AgentMetadata` (or a
            duck-typed object exposing the optional
            ``turn_step_budget`` / ``turn_step_budget_multiplier`` /
            ``id`` / ``version_tag`` attributes). ``None`` is treated
            as "no per-agent override".
        ceiling: The effective recursion limit for this run; when an
            int > 0 the resolved budget is clamped below it. ``None``
            or <= 0 disables the clamp.
        class_budgets: Optional mapping from agent-class label to a
            per-class budget (the operator's measured-band override).
        agent_class: Optional explicit agent-class label (registry
            composite key, e.g. ``"developer[v2]"``). When omitted it
            is derived from ``agent_meta``.

    Returns:
        The effective per-turn step budget as a non-negative ``int``.
        ``0`` means the guard is OFF for that agent.
    """
    # KILL-SWITCH (FIRST check): a zero-valued base is a GLOBAL OFF for
    # every agent — it overrides the absolute tier, the class table AND
    # the multiplier tier, so "0 = the guard is fully OFF" holds for
    # per-agent knobs too. ``base_budget == 0`` covers both ``0`` and
    # ``0.0``; a non-numeric base falls through to the base path below
    # (which resolves to 0 defensively).
    if base_budget == 0:
        return 0

    # Resolve the class label first (used for the class table and the
    # clamp WARN).
    label = agent_class
    if not label and agent_meta is not None:
        label = compose_agent_space_key(
            getattr(agent_meta, "id", None),
            getattr(agent_meta, "version_tag", None),
        )

    resolved = None

    # 1. absolute override (meta.json knob)
    if agent_meta is not None:
        absolute = getattr(agent_meta, "turn_step_budget", None)
        if isinstance(absolute, int) and not isinstance(absolute, bool) and absolute > 0:
            resolved = absolute

    # 2. class table (operator's measured-band override)
    if resolved is None and label is not None and class_budgets:
        try:
            val = (
                class_budgets.get(label)
                if hasattr(class_budgets, "get")
                else class_budgets[label]
            )
        except Exception:
            val = None
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            resolved = val

    # 3. multiplier path
    if resolved is None and agent_meta is not None:
        multiplier = getattr(agent_meta, "turn_step_budget_multiplier", 1.0)
        if not (
            isinstance(multiplier, bool)
            or not isinstance(multiplier, (int, float))
            or multiplier <= 0
        ):
            try:
                resolved = max(0, int(base_budget * multiplier))
            except (TypeError, ValueError):
                resolved = None

    # 4. base
    if resolved is None:
        try:
            resolved = max(0, int(base_budget))
        except (TypeError, ValueError):
            resolved = 0

    # Clamp: no resolved budget may be unreachable relative to the
    # recursion ceiling.
    if isinstance(ceiling, int) and not isinstance(ceiling, bool) and ceiling > 0:
        if resolved >= ceiling:
            clamped = ceiling - 1 if ceiling > 1 else 0
            logger.warning(
                "[TURN-BUDGET] budget unreachable: turn_step_budget=%d is at "
                "or above the graph recursion ceiling=%d — the recursion "
                "limit stops the run FIRST, so the budget guard can never "
                "fire. agent=%s, budget=%d, ceiling=%d, clamped_to=%d. "
                "Raise limits.graph_recursion_limit above the budget.",
                resolved,
                ceiling,
                label if label else "?",
                resolved,
                ceiling,
                clamped,
            )
            resolved = clamped

    return resolved if resolved is not None else 0



class AgentRegistry:
    """Centralized registry mapping agent_id to AgentMetadata."""

    _agents: dict[str, AgentMetadata]
    # Phase C — User Directive #5A (R-A2 lifecycle ruling).
    # Custom agents are DB-born and live in
    # ``custom_agent_configs``; the registry discovers them at
    # ``discover()`` time and merges them into ``_agents`` with
    # ``is_custom=True``. ``_custom_agents`` is the source-of-
    # truth subscript for customs only (lets us re-discover the
    # DB rows without rebuilding the file-scan side). The two
    # dicts share the ``agent_id`` keyspace; the collision rule
    # is documented at :meth:`_register_custom_agent`.
    _custom_agents: dict[str, AgentMetadata]
    _agents_dir: Path

    def __init__(self, agents_dir: Path) -> None:
        """Initialize the registry with an agents directory.

        Args:
            agents_dir: Path to the agents directory to scan
        """
        self._agents_dir = agents_dir
        self._agents = {}
        # Tagged agent versions, keyed by composite "base[tag]" string.
        # Plain (untagged) agents live in ``_agents`` only; tagged agents
        # live in ``_versioned_agents`` only. The two dicts never overlap.
        self._versioned_agents: dict[str, AgentMetadata] = {}
        # Per-base-agent view of available versions. Each list contains
        # ``None`` (for the base) and/or one or more tag strings, preserving
        # discovery order without duplicates.
        self._versions: dict[str, list[str | None]] = {}
        # Phase C — custom-agent namespace (DB-born; User Directive
        # #5A / R-A2 ruling). Populated by ``discover_custom_agents``
        # which the daemon lifespan calls AFTER the file-scan
        # ``discover()`` so file-defined rows always shadow a
        # same-named custom row (the collision rule documented at
        # ``_register_custom_agent``).
        self._custom_agents: dict[str, AgentMetadata] = {}

    def discover(self) -> None:
        """Scan agents directory and populate registry."""
        if not self._agents_dir.exists():
            logger.warning(f"Agents directory does not exist: {self._agents_dir}")
            return

        for agent_path in sorted(self._agents_dir.iterdir()):
            # Skip non-directories
            if not agent_path.is_dir():
                continue

            # Skip symlinks for security
            if agent_path.is_symlink():
                logger.warning(f"Skipping symlink directory: {agent_path}")
                continue

            # Skip hidden directories (starting with .)
            if agent_path.name.startswith("."):
                continue

            # Skip special internal directories
            if agent_path.name in SKIP_DIRS:
                continue

            # Load and parse meta.json
            meta_path = agent_path / "meta.json"
            if not meta_path.exists():
                logger.warning(f"No meta.json found for agent directory: {agent_path.name}")
                continue

            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except json.JSONDecodeError as e:
                logger.warning(f"Failed to parse meta.json for {agent_path.name}: {e}")
                continue

            # Extract agent ID (use directory name as fallback)
            # NOTE: Skip rules above already validated agent_path.name.
            # Parse the directory name for an optional [tag] suffix BEFORE
            # falling back to it as the agent id, so that a directory named
            # "developer[v2]" registers as base="developer" with tag="v2"
            # rather than id="developer[v2]".
            base_agent_id, version_tag = _parse_agent_dir_name(agent_path.name)
            meta_id = meta.get("id")
            if meta_id and meta_id != base_agent_id:
                logger.warning(
                    f"Agent '{base_agent_id}' meta.json has id='{meta_id}' which differs "
                    "from directory name. Directory name takes precedence for versioning."
                )
            agent_id = meta.get("id", base_agent_id)

            # Build AgentMetadata with defaults for missing fields
            tools_config = meta.get("tools")
            tools_filter = None
            if tools_config is not None:
                try:
                    tools_filter = ToolFilter.model_validate(tools_config)
                except Exception as e:
                    logger.warning(f"Failed to parse tools config for {agent_path.name}: {e}")

            # ``context_injection`` must be a dict/ContextInjectionConfig;
            # legacy booleans are no longer accepted and will raise a
            # Pydantic validation error. Missing/None falls back to the
            # ``default_factory`` on the field.
            ci_raw = meta.get("context_injection")
            context_injection_arg = (
                ci_raw if ci_raw is not None else ContextInjectionConfig()
            )

            try:
                agent_meta = AgentMetadata(
                    id=agent_id,
                    name=meta.get("name", agent_id.title()),
                    description=meta.get("description", ""),
                    icon=meta.get("icon", "🤖"),
                    color=meta.get("color", "accent-blue"),
                    version=meta.get("version"),
                    path=agent_path,
                    system=meta.get("system", False),
                    capabilities=meta.get("capabilities", []),
                    tags=meta.get("tags", []),
                    tools=tools_filter,
                    innate_skills=meta.get("innate_skills", []),
                    llm_model=meta.get("llm_model"),
                    llm_models=meta.get("llm_models"),
                    team_members=meta.get("team_members", []) or [],
                    skill_injection=meta.get("skill_injection", False),
                    snapshot_enabled=meta.get("snapshot_enabled", False),
                    skill_search_interval=meta.get("skill_search_interval", 1),
                    blueprint_inactive=meta.get("blueprint_inactive", False),  # NEW
                    context_injection=context_injection_arg,
                    inject_allowed_models=meta.get("inject_allowed_models", False),
                    council_models=meta.get("council_models"),
                    version_tag=version_tag,
                    caller_model_overrides=(
                        meta.get("caller_model_overrides")
                        if isinstance(meta.get("caller_model_overrides"), dict)
                        else {}
                    ),
                    recursion_limit_multiplier=meta.get("recursion_limit_multiplier", 1.0),
                    recursion_limit=meta.get("recursion_limit"),
                    # The turn-step budget (release 1) — the per-agent
                    # override / multiplier for the guard that ends a
                    # long turn LOUDLY. Mapped here for the same reason
                    # as the recursion pair: a field that is not mapped
                    # at discovery never leaves its default.
                    turn_step_budget_multiplier=meta.get(
                        "turn_step_budget_multiplier", 1.0
                    ),
                    turn_step_budget=meta.get("turn_step_budget"),
                    # ``mcp_full_access`` (Approach B): per-agent opt-out
                    # from the CR-3 read-only strip. Missing/None means
                    # no opt-out (empty list); unknown entries are
                    # validated in ``validate_tool_configs`` with a
                    # fail-closed WARN.
                    mcp_full_access=meta.get("mcp_full_access", []) or [],
                    # ``default_queue``: normalize at discovery — strip
                    # whitespace, empty → None. Unlike the
                    # ``lifecycle_hooks`` precedent (field-without-
                    # mapping that silently stays default), this field
                    # MUST be mapped here or it would never leave its
                    # default.
                    default_queue=(
                        (meta.get("default_queue").strip() or None)
                        if isinstance(meta.get("default_queue"), str)
                        else None
                    ),
                )
            except ValidationError as e:
                # C6 / LLM-models pattern: don't crash discovery. Any
                # ``ValidationError`` from ``AgentMetadata`` construction —
                # whether structural (e.g., ``llm_models: "not a list"``) or
                # per-entry (e.g., bool weight, negative weight, whitespace-
                # only model name rejected by ``LLMModelWeight`` validators) —
                # triggers this retry. We retry WITHOUT ``llm_models`` so the
                # rest of the agent metadata still loads.
                logger.warning(
                    f"Failed to create AgentMetadata for {agent_path.name}: {e}. "
                    "Retrying without llm_models (if it was the cause).",
                    exc_info=True,
                )
                try:
                    # Retry without the llm_models key — pass ``llm_models=None``
                    # explicitly so the Pydantic field uses its default
                    # (and any other malformed keys are still loaded).
                    agent_meta = AgentMetadata(
                        id=agent_id,
                        name=meta.get("name", agent_id.title()),
                        description=meta.get("description", ""),
                        icon=meta.get("icon", "🤖"),
                        color=meta.get("color", "accent-blue"),
                        version=meta.get("version"),
                        path=agent_path,
                        system=meta.get("system", False),
                        capabilities=meta.get("capabilities", []),
                        tags=meta.get("tags", []),
                        tools=tools_filter,
                        innate_skills=meta.get("innate_skills", []),
                        llm_model=meta.get("llm_model"),
                        llm_models=None,
                        team_members=meta.get("team_members", []) or [],
                        skill_injection=meta.get("skill_injection", False),
                        snapshot_enabled=meta.get("snapshot_enabled", False),
                        skill_search_interval=meta.get("skill_search_interval", 1),
                        blueprint_inactive=meta.get("blueprint_inactive", False),  # NEW
                        context_injection=context_injection_arg,
                        inject_allowed_models=meta.get("inject_allowed_models", False),
                        council_models=meta.get("council_models"),
                        version_tag=version_tag,
                        caller_model_overrides=(
                            meta.get("caller_model_overrides")
                            if isinstance(meta.get("caller_model_overrides"), dict)
                            else {}
                        ),
                        recursion_limit_multiplier=meta.get("recursion_limit_multiplier", 1.0),
                        recursion_limit=meta.get("recursion_limit"),
                        turn_step_budget_multiplier=meta.get(
                            "turn_step_budget_multiplier", 1.0
                        ),
                        turn_step_budget=meta.get("turn_step_budget"),
                        mcp_full_access=meta.get("mcp_full_access", []) or [],
                    )
                except Exception as e2:
                    logger.warning(
                        f"Failed to create AgentMetadata for {agent_path.name} "
                        f"even without llm_models: {e2}. Skipping agent.",
                        exc_info=True,
                    )
                    continue

            # Split storage: untagged → _agents, tagged → _versioned_agents.
            # _agents keys are NEVER composite keys.
            if version_tag is None:
                self._agents[base_agent_id] = agent_meta
            else:
                composite_key = f"{base_agent_id}[{version_tag}]"
                self._versioned_agents[composite_key] = agent_meta
            # Record this version under its base id (dedup, preserve order)
            self._versions.setdefault(base_agent_id, [])
            if version_tag not in self._versions[base_agent_id]:
                self._versions[base_agent_id].append(version_tag)

    def get(self, agent_id: str) -> AgentMetadata | None:
        """Get agent metadata by ID.

        Hybrid resolution: returns file-defined rows first;
        falls through to custom-agent rows (R-A2). File-defined
        wins — a same-named custom agent is shadowed by the
        file-defined one. The reverse (file-defined shadowed by
        a same-named custom) is FORBIDDEN by
        ``_register_custom_agent`` at insert time, so the
        shadowing here is one-directional by construction.

        Args:
            agent_id: The agent identifier

        Returns:
            AgentMetadata if found, None otherwise
        """
        meta = self._agents.get(agent_id)
        if meta is not None:
            return meta
        return self._custom_agents.get(agent_id)

    def get_resolved(
        self,
        agent_id: str,
        *,
        validate_path: bool = False,
    ) -> AgentMetadata | None:
        """Get agent metadata, resolving aliases first.

        Use this when ``agent_id`` may come from an external source (DB row,
        API param, persisted metadata) that could contain a legacy alias.
        Returns ``None`` if the ID is unknown even after alias resolution.

        With ``AGENT_ID_ALIASES`` empty (current state), this method is
        functionally equivalent to :meth:`get` — it is retained as the
        canonical entry point so future renames can be supported by
        re-populating the alias map without touching call sites.

        Args:
            agent_id: The agent identifier (may be an alias).
            validate_path: When ``True`` (opt-in), verify the resolved
                agent's directory still exists on disk. If the cached
                meta's ``path`` is missing, log a warning and return
                ``None`` instead of returning stale metadata. Defaults
                to ``False`` to preserve existing call-site behavior.

        Returns:
            AgentMetadata for the canonical agent if found, else ``None``.
        """
        resolved = self.resolve_pure_id(agent_id)
        if resolved is None:
            return None
        meta = self._agents.get(resolved)
        if meta is None:
            # Phase C custom namespace: the SAME fallback ``get`` applies.
            # ``resolve_pure_id`` above accepts custom ids, so this lookup
            # must too — otherwise a registered custom agent resolves to
            # its id and then vanishes. ``validate_path`` never applies to
            # them: a custom agent's path is a ``<custom-agent>/<id>``
            # sentinel that does not exist on disk.
            return self._custom_agents.get(resolved)
        if meta is not None and validate_path:
            if not Path(meta.path).exists():
                logger.warning(
                    f"Agent path does not exist on disk: {meta.path} for {agent_id}"
                )
                return None
        return meta

    def resolve_to_id(self, agent_dir_or_id: str) -> str | None:
        """Resolve agent_dir or agent_id to canonical agent_id.

        Handles various path formats:
          - "developer" → "developer"
          - "./agents/developer" → "developer"
          - "agents/developer" → "developer"
          - "/absolute/path/to/agents/developer" → "developer"

        Args:
            agent_dir_or_id: Agent ID or path to agent directory

        Returns:
            Canonical agent_id if found, None otherwise
        """
        if not agent_dir_or_id:
            return None

        # Already just an ID - check if it exists
        if agent_id := self.resolve_pure_id(agent_dir_or_id):
            return agent_id

        # Try resolving as path
        return self.resolve_path_to_id(agent_dir_or_id)

    def resolve_pure_id(self, agent_id: str) -> str | None:
        """Check if a string is a valid agent ID (with alias support).

        Hybrid resolution: file-defined first, then custom-agent
        rows. The two namespaces are disjoint at the wire form
        (``custom:<name>`` for customs vs. plain dir-derived ids
        for file-defined; the helper ``is_custom_agent_id``
        discriminates) so no real collision exists — but the
        ordering is "file-defined wins" defensively so a
        same-named custom row never shadows a real file agent.

        Args:
            agent_id: The string to check

        Returns:
            The canonical agent_id if valid (resolving aliases), None otherwise
        """
        # Check for alias first (backward compat for renamed agents)
        canonical = AGENT_ID_ALIASES.get(agent_id, agent_id)
        if canonical in self._agents:
            return canonical
        # Also check the original in case alias maps to something not yet loaded
        if agent_id in self._agents:
            return agent_id
        # Phase C — custom-agent namespace fallback. The wire form
        # ``"custom:foo"`` cannot collide with a real dir-derived
        # id; ``is_custom_agent_id`` is the namespace guard. The
        # file-defined-wins precedence is preserved (above) so a
        # future reserved ``custom:foo`` couldn't shadow a
        # file-defined ``developer`` etc.
        if agent_id in self._custom_agents:
            return agent_id
        return None

    def resolve_path_to_id(self, path_str: str) -> str | None:
        """Resolve a path string to an agent ID.

        Args:
            path_str: Path string (relative or absolute)

        Returns:
            Canonical agent_id if the path points to a valid agent, None otherwise
        """
        # Normalize path - remove leading ./ or ./
        normalized = path_str
        if normalized.startswith("./"):
            normalized = normalized[2:]
        elif normalized.startswith(".\\"):
            normalized = normalized[2:]

        # Try to extract agent_id from various path formats
        parts = normalized.replace("\\", "/").split("/")

        # Handle: agents/developer, ./agents/developer, agents/developer/
        # We need to find 'agents' segment and take the next one
        agent_parts_idx = -1
        for i, part in enumerate(parts):
            if part == "agents" and i + 1 < len(parts):
                agent_parts_idx = i + 1
                break

        if agent_parts_idx >= 0:
            potential_id = parts[agent_parts_idx]
            resolved = self.resolve_pure_id(potential_id)
            if resolved is not None:
                return resolved

        # Try treating the last part as an agent_id
        if parts[-1]:
            resolved = self.resolve_pure_id(parts[-1])
            if resolved is not None:
                return resolved

        # Try treating full path as absolute path
        if Path(path_str).is_absolute():
            try:
                abs_path = Path(path_str).resolve()
                # Reject symlinks for security
                if abs_path.is_symlink():
                    return None
                # CRITICAL: Verify path is within agents directory
                try:
                    abs_path.relative_to(self._agents_dir)
                except ValueError:
                    return None  # Path traversal attempt - path outside agents dir
                if abs_path.parent == self._agents_dir:
                    resolved = self.resolve_pure_id(abs_path.name)
                    if resolved is not None:
                        return resolved
            except (OSError, ValueError):
                pass

        return None

    def list_all(self) -> list[AgentMetadata]:
        """List all registered agents (file-defined ∪ custom).

        Phase C — surfaces BOTH file-defined (``_agents``) and
        custom-agent (``_custom_agents``) entries. The returned
        list is sorted by ID (the agent's wire identity) so
        callers get a stable ordering regardless of discovery
        source. Soft-deleted customs (``is_custom_deleted=True``)
        are EXCLUDED here — the operator-facing list hides them;
        the audit / graveyard surface uses
        :meth:`list_all_custom` directly.

        Returns:
            List of all AgentMetadata objects (file-defined +
            custom) sorted by ID.
        """
        combined = list(self._agents.values())
        combined.extend(
            m for m in self._custom_agents.values()
            if not getattr(m, "is_custom_deleted", False)
        )
        return sorted(combined, key=lambda a: a.id)

    def list_all_custom(
        self,
        *,
        include_deleted: bool = False,
    ) -> list[AgentMetadata]:
        """List the custom-agent subset only.

        Phase C — narrow surface for the audit / graveyard;
        the operator-facing API uses :meth:`list_all` which
        applies the soft-delete filter.

        Args:
            include_deleted: When ``True``, also return rows
                whose ``is_custom_deleted=True`` (the
                soft-deleted rows from the audit / trash
                surface).

        Returns:
            List of custom-agent AgentMetadata sorted by ID.
        """
        rows = list(self._custom_agents.values())
        if not include_deleted:
            rows = [
                m for m in rows
                if not getattr(m, "is_custom_deleted", False)
            ]
        return sorted(rows, key=lambda a: a.id)

    def get_version(
        self,
        agent_id: str,
        version_tag: str | None = None,
        *,
        validate_path: bool = False,
    ) -> AgentMetadata | None:
        """Resolve an agent by id and optional version tag.

        Resolution order:
          1. If ``version_tag`` is provided, look up the composite key
             ``"{agent_id}[{version_tag}]"`` in ``_versioned_agents``.
          2. Otherwise, return the base (untagged) version if present.
          3. If only tagged versions exist (no base), return the
             lexicographically smallest tagged version as a fallback.

        Args:
            agent_id: Base agent identifier (never a composite key).
            version_tag: Optional directory-name tag (e.g., ``"v2"``).
            validate_path: When ``True`` (opt-in), verify the resolved
                agent's directory still exists on disk. If the cached
                meta's ``path`` is missing, log a warning and return
                ``None`` instead of returning stale metadata. Defaults
                to ``False`` to preserve existing call-site behavior.

        Returns:
            The matching ``AgentMetadata``, or ``None`` if unknown.
        """
        if version_tag is not None:
            composite_key = f"{agent_id}[{version_tag}]"
            meta = self._versioned_agents.get(composite_key)
        else:
            base_meta = self._agents.get(agent_id)
            if base_meta is not None:
                meta = base_meta
            else:
                versions = self._versions.get(agent_id, [])
                tagged_versions = sorted([v for v in versions if v is not None])
                if tagged_versions:
                    composite_key = f"{agent_id}[{tagged_versions[0]}]"
                    meta = self._versioned_agents.get(composite_key)
                else:
                    meta = None
        if meta is not None and validate_path:
            if not Path(meta.path).exists():
                logger.warning(
                    f"Agent path does not exist on disk: {meta.path} for "
                    f"{agent_id}[{version_tag}]"
                )
                return None
        return meta

    def list_versions(self, agent_id: str) -> list[str | None]:
        """Return the known versions for a base agent id.

        The first element is typically ``None`` (the untagged base) when
        both base and tagged variants exist; ordering matches discovery.
        Returns an empty list when the agent_id is unknown.

        Args:
            agent_id: Base agent identifier (never a composite key).

        Returns:
            List of version tags (``None`` for the base) preserving
            discovery order with no duplicates.
        """
        return self._versions.get(agent_id, [])

    def list_all_grouped(self) -> dict[str, list[AgentMetadata]]:
        """List all agents grouped by base id (base + tagged versions).

        Returns:
            Dict mapping base agent_id to a list of ``AgentMetadata``
            objects containing the base (if present) and all tagged
            variants. Order within each group is unspecified.
        """
        grouped: dict[str, list[AgentMetadata]] = {}
        for agent_id, meta in self._agents.items():
            grouped.setdefault(agent_id, []).append(meta)
        for composite_key, meta in self._versioned_agents.items():
            base_id, _ = _parse_agent_dir_name(composite_key)
            grouped.setdefault(base_id, []).append(meta)
        return grouped

    def _agent_has_skill(
        self,
        metadata: AgentMetadata,
        skill_name: str,
        innate_exists: bool,
    ) -> bool:
        """Return True when the given agent has ``skill_name``.

        Two sources are checked:
          - The centralized innate-skills registry, when present at
            ``<agents_dir>/_prompt_system/innate-skills/<skill>/skill.md``
            AND the agent's ``innate_skills`` list includes the name.
          - The legacy per-agent ``skills/<skill>/skill.md`` file.

        Args:
            metadata: The agent metadata to inspect.
            skill_name: Skill name to look up (already validated).
            innate_exists: Whether the innate skill file exists on disk.

        Returns:
            ``True`` if the agent has the skill by either criterion.
        """
        if innate_exists and metadata.innate_skills and skill_name in metadata.innate_skills:
            return True
        skill_path = metadata.path / "skills" / skill_name / "skill.md"
        return skill_path.exists()

    def find_skill(self, skill_name: str) -> list[str]:
        """Find all agents that have a specific skill.

        Checks both the centralized innate-skills registry (via AgentMetadata.innate_skills)
        and legacy per-agent skills/ directories (agents/<agent_id>/skills/<skill_name>/skill.md).

        Tagged agent versions report their BASE id (no composite keys) and
        are deduplicated against any base agent with the same id.

        Args:
            skill_name: The skill name to search for.

        Returns:
            List of agent_ids that have this skill.
        """
        if '/' in skill_name or '\\' in skill_name or '..' in skill_name:
            return []
        agents_with_skill = []
        innate_skill_path = self._agents_dir / "_prompt_system" / "innate-skills" / skill_name / "skill.md"
        innate_exists = innate_skill_path.exists()
        # Check base agents (untagged): report full agent_id.
        for agent_id, metadata in self._agents.items():
            if self._agent_has_skill(metadata, skill_name, innate_exists):
                agents_with_skill.append(agent_id)
        # Check tagged versions: report BASE id only, dedup against base.
        for composite_key, metadata in self._versioned_agents.items():
            if self._agent_has_skill(metadata, skill_name, innate_exists):
                base_id = _parse_agent_dir_name(composite_key)[0]
                if base_id not in agents_with_skill:
                    agents_with_skill.append(base_id)
        return agents_with_skill

    # ========================================================================
    # Phase C — User Directive #5A (R-A2 lifecycle): custom-agent discovery
    # ========================================================================

    def discover_custom_agents(
        self,
        config_rows,
        config_repo_factory=None,
    ) -> int:
        """Discover custom-agent rows from the DB and merge them.

        Phase C (User Directive #5A, 2026-10-14, R-A2 ruling) —
        hybrid discovery sweep. The daemon's ``api.py`` lifespan
        calls this AFTER ``discover()`` (the file-scan side)
        completes, passing a ``CustomAgentConfigRepository``
        instance OR a pre-fetched row iterable.

        Hybrid collision rule (file-defined wins):

        1. A custom agent's wire identity is
           ``"custom:<user-chosen-name>"`` (the
           :data:`CUSTOM_AGENT_ID_PREFIX` prefix). The
           tag regex (``_TAG_PATTERN``) only restricts
           the charset INSIDE the ``[version_tag]``
           brackets, so a plain dir named e.g.
           ``custom:foo/`` would actually pass the
           parser as-is (base id ``custom:foo``, no
           tag). The provably disjoint guarantee comes
           from the defense-in-depth collision check
           below at step 2 (file-defined wins) — not
           from the tag regex.
        2. As defense-in-depth — and because the prefix could
           theoretically collide with a hypothetical reserved
           ``agents/custom:<name>/`` dir — the merger ALSO
           checks ``agent_id`` against the file-defined
           ``_agents`` dict; a real file-defined id wins
           (the custom row's metadata is dropped with a
           WARN log).
        3. Soft-deleted customs (``deleted_at IS NOT NULL``)
           carry ``is_custom_deleted=True`` on the synthesized
           AgentMetadata so the operator-facing
           :meth:`list_all` can hide them; the audit /
           graveyard surface uses :meth:`list_all_custom`
           with ``include_deleted=True``.

        Args:
            config_rows: Iterable of
                :class:`CustomAgentConfig` rows (typically
                ``config_repo.list_active()``); the helper
                accepts the rows themselves rather than a
                repo so the manager-driven lifespan path can
                pre-fetch once and reuse the result.
            config_repo_factory: Optional factory function
                ``() -> CustomAgentConfigRepository``. When
                ``config_rows`` is ``None``, the helper uses
                the factory to load the active rows itself.

        Returns:
            Number of custom-agent rows successfully
            registered (post-collision-filter).
        """
        if config_rows is None:
            if config_repo_factory is None:
                raise ValueError(
                    "discover_custom_agents requires either "
                    "config_rows or config_repo_factory"
                )
            config_repo = config_repo_factory()
            config_rows = config_repo.list_active()
        else:
            # Allow callers that lazy-pass ``None`` from
            # ``config_repo.list_active()`` (no-op on a
            # missing repo) — treat as a no-op discover.
            try:
                config_rows = list(config_rows)
            except TypeError:
                return 0

        # Lazy import to keep registry importable when the
        # custom-agent package isn't yet on the path (e.g.,
        # a partial registry test fixture).
        from .repositories.custom_agent_configs import (
            CustomAgentConfigRepository,
            is_custom_agent_id,
        )

        registered = 0
        for row in config_rows:
            agent_id = row.agent_id
            if not is_custom_agent_id(agent_id):
                logger.warning(
                    f"custom_agent_configs row agent_id={agent_id!r} "
                    f"is not in the custom namespace; skipping"
                )
                continue
            if agent_id in self._agents:
                # File-defined wins (collisions are FORBIDDEN
                # at the router boundary, but the helper still
                # defends in case a future prefix-shift slipped
                # through).
                logger.warning(
                    f"custom_agent id {agent_id!r} collides with "
                    f"a file-defined agent; file-defined wins; "
                    f"skipping custom row"
                )
                continue
            try:
                meta_dict = (
                    CustomAgentConfigRepository.to_metadata_shape(row)
                )
                # Convert to AgentMetadata — use the
                # ``is_custom_deleted`` from the row's
                # ``deleted_at`` column.
                meta_dict["path"] = Path(
                    f"<custom-agent>/{agent_id}"
                )
                meta_dict["is_custom_deleted"] = (
                    row.deleted_at is not None
                )
                meta = AgentMetadata(**meta_dict)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    f"discover_custom_agents: failed to "
                    f"synthesize AgentMetadata for "
                    f"agent_id={agent_id!r} ({type(exc).__name__}): "
                    f"{exc}; skipping"
                )
                continue

            self._custom_agents[agent_id] = meta
            registered += 1

        logger.info(
            f"AgentRegistry.discover_custom_agents: registered "
            f"{registered} custom agent(s)"
        )
        return registered

    def clear_custom_agents(self) -> None:
        """Clear all registered custom-agent rows.

        Companion to :meth:`discover_custom_agents` — useful
        for test fixtures + admins that mutate the
        ``custom_agent_configs`` table out-of-band and need
        the registry to re-discover on the next sweep.
        Idempotent; no-op when no customs are registered.
        """
        self._custom_agents.clear()

    def validate_tool_configs(self) -> list[str]:
        """Validate all agents' tool configs. Returns list of warning messages.
        
        Checks for:
        - Unknown categories/tools in allow/deny lists
        - Configurations that result in zero available tools
        """
        warnings: list[str] = []
        
        # Import here to avoid circular imports
        from daemon.tools._tool_registry import (
            list_tools_by_category,
            scan_tools_for_full_docs,
            _tool_metadata,
            CATEGORY_MODULES,
            DYNAMIC_TOOL_NAMES,
            DYNAMIC_TOOL_PREFIXES,
            discover_all_tool_names,
        )
        from daemon.tools.instance import resolve_tool_filter
        
        # Always scan the core first-party tools so validation knows their
        # names. We cannot rely on an empty ``_tool_metadata`` as the trigger
        # because some tools register themselves at import time via the
        # ``@register_tool`` decorator (e.g. ``language_skip_check``), which
        # leaves the registry partially populated before an instance is built.
        # ``scan_tools_for_full_docs`` is idempotent, so this is safe to re-run.
        from daemon.tools import (
            bash,
            list_directory, read_file, glob_files, write_file, grep_files, edit_file,
            time,
        )
        scan_tools_for_full_docs([
            bash,
            list_directory, read_file, glob_files, write_file, grep_files, edit_file,
            time,
        ])
        
        # Get available categories and tools
        available_categories = list_tools_by_category()  # {category_name: [tool_names]}
        all_tool_names: set[str] = set()
        for tools in available_categories.values():
            all_tool_names.update(tools)
        all_tool_names.update(DYNAMIC_TOOL_NAMES)
        # Statically discover all @tool function names across category modules.
        # Factory-created tools (e.g. create_project_tools) use @tool inside the
        # factory body, so they never register in _tool_metadata at import time.
        all_tool_names.update(discover_all_tool_names())
        
        # Known categories come from CATEGORY_MODULES (includes categories that may not have
        # tools registered yet, e.g., dynamically created tools)
        known_categories: set[str] = set(CATEGORY_MODULES.keys())

        # Iterate both base agents and tagged versions. Every entry is
        # validated independently — a tagged version is a distinct
        # configuration even when it shares the same meta.id as the
        # base (it may carry a different tools block in its own meta.json).
        for _iter_dict in (self._agents, self._versioned_agents):
            for _iter_key, agent_meta in _iter_dict.items():
                if agent_meta.tools is None:
                    continue

                tools_filter = agent_meta.tools
                # Display uses meta.id for both base and tagged variants
                # so logs consistently reflect the canonical identifier.
                display_id = agent_meta.id

                # Check allow entries (entry is valid if it's a known category or tool name)
                if tools_filter.allow:
                    for entry in tools_filter.allow:
                        if (
                            entry not in known_categories
                            and entry not in all_tool_names
                            and not any(entry.startswith(prefix) for prefix in DYNAMIC_TOOL_PREFIXES)
                        ):
                            warnings.append(
                                f"Agent '{display_id}': allow entry '{entry}' is neither a known category nor a known tool"
                            )

                # Check deny entries
                if tools_filter.deny:
                    for entry in tools_filter.deny:
                        if (
                            entry not in known_categories
                            and entry not in all_tool_names
                            and not any(entry.startswith(prefix) for prefix in DYNAMIC_TOOL_PREFIXES)
                        ):
                            warnings.append(
                                f"Agent '{display_id}': deny entry '{entry}' is neither a known category nor a known tool"
                            )

                # Check that agent ends up with at least 1 tool
                allowed = resolve_tool_filter(
                    tools_filter.allow,
                    tools_filter.deny,
                    tool_categories=available_categories,
                )
                if allowed is not None and len(allowed) == 0:
                    warnings.append(
                        f"Agent '{display_id}': tool config results in ZERO available tools"
                    )

                # ``mcp_full_access`` opt-out validation (Approach B).
                # Each entry must reference a KNOWN built-in MCP server;
                # unknown entries are a fail-closed WARN — the strip
                # stays applied at preload time, so a typo never grants
                # unintended write access (the global read-only default
                # is preserved). Import is function-local with a guard:
                # the built-in registry may import before the daemon's
                # module graph is fully wired (cold-start ordering is
                # an open question), so an ImportError here must NOT
                # crash registry construction — skip the validation
                # with a debug log and let the runtime log the failure
                # again at preload time.
                if agent_meta.mcp_full_access:
                    try:
                        from daemon.mcp.builtin_servers import (
                            get_registry as _get_mcp_registry,
                        )
                        _mcp_registry = _get_mcp_registry()
                    except Exception as _mcp_import_err:
                        logger.debug(
                            f"validate_tool_configs: cannot import "
                            f"built-in MCP registry to validate "
                            f"mcp_full_access for '{display_id}': "
                            f"{_mcp_import_err}"
                        )
                    else:
                        for entry in agent_meta.mcp_full_access:
                            if not isinstance(entry, str) or not entry:
                                warnings.append(
                                    f"Agent '{display_id}': mcp_full_access "
                                    f"entry {entry!r} is not a non-empty string"
                                )
                                continue
                            if _mcp_registry.get_by_name(entry) is None:
                                warnings.append(
                                    f"Agent '{display_id}': mcp_full_access "
                                    f"entry '{entry}' is not a known built-in "
                                    f"MCP server"
                                )

        return warnings

    def agents_referencing_builtin_mcp(self, server_name: str) -> list[str]:
        """Agent IDs whose ``mcp_full_access`` names ``server_name``.

        Phase-3 support (lane ``plane-pm-issue-tools``, W-7/lean #3): the
        manager's loud-skip WARNING and the registry-vs-row cross-check
        need the agents that EXPECT a given built-in MCP server, so a
        skipped server is attributed to the agents it costs tools to.

        READ-ONLY; no change to the ``mcp_full_access`` validation
        semantics (NR5) — this enumerates the same field
        :meth:`validate_tool_configs` checks.

        Args:
            server_name: A built-in MCP server name (e.g. ``"plane"``).

        Returns:
            Sorted agent IDs (file-defined + non-deleted custom agents).
        """
        referencing = [
            meta.id
            for meta in self.list_all()
            if server_name in (getattr(meta, "mcp_full_access", None) or [])
        ]
        return sorted(referencing)

    def agents_by_mcp_full_access(self) -> dict[str, list[str]]:
        """Agent IDs per declared ``mcp_full_access`` entry — the BULK form.

        The counterpart of :meth:`agents_referencing_builtin_mcp`: the
        manager's registry-vs-row cross-check needs EVERY declaration at
        once (not one server name at a time), so the enumeration lives
        HERE — one implementation, one field, one contract.

        READ-ONLY; the same field :meth:`validate_tool_configs` checks.
        Only a NON-EMPTY STRING entry counts — a malformed entry is
        skipped, never keyed (the per-name helper keys on an exact
        match instead; both read the same field).

        Returns:
            ``{server_name: [agent_id, ...]}`` — the agent IDs in
            declaration order (the caller sorts them).
        """
        declarations: dict[str, list[str]] = {}
        for meta in self.list_all():
            for entry in getattr(meta, "mcp_full_access", None) or []:
                if isinstance(entry, str) and entry:
                    declarations.setdefault(entry, []).append(meta.id)
        return declarations

    def exists(self, agent_id: str) -> bool:
        """Check if agent exists (with alias support).

        Args:
            agent_id: The agent identifier

        Returns:
            True if agent exists (directly or via alias), False otherwise
        """
        return self.resolve_pure_id(agent_id) is not None


# Global registry instance
_registry: AgentRegistry | None = None


def get_registry() -> AgentRegistry:
    """Get or create the global registry instance.

    Returns:
        The global AgentRegistry instance
    """
    global _registry
    if _registry is None:
        # Handle PyInstaller frozen state - use executable parent for prod
        if getattr(sys, 'frozen', False):
            base_dir = Path(sys.executable).parent
        else:
            base_dir = Path(__file__).parent.parent
        _registry = AgentRegistry(base_dir / "agents")
        _registry.discover()
        # Validate tool configs and log warnings
        warnings = _registry.validate_tool_configs()
        for w in warnings:
            logger.warning(f"Tool config validation: {w}")
    return _registry
