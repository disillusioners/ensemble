"""Category-gate resolution — the SINGLE place that answers
"does this agent hold <category>?".

WHY: token-cost work gates the injection of large context blocks (the
``## Knowledge Base`` block, the ambient Shared-Meta-KV block) on whether
the agent can actually USE the category's tools. To stay honest about
capability (no tool is added or removed by this work), the question is
answered through the tool layer's OWN resolution chain — never a second
allow-list parser — so the gate can never drift from what
``_apply_tool_filter`` actually grants at instance build time.

The tool registry may be UNSCANNED at prompt-compose time (the prompt is
composed before an instance's tools are built). The tool layer's own filter
always runs against a warm registry, so this helper warms the metadata
registry (idempotent, guarded by ``_WARM_SCAN_POPULATED_MIN_ENTRIES``) before
resolving — making the answer identical whether the registry was populated or
empty at entry. The resolution itself is still performed ONLY through
``expand_allow_for_innate_skills`` and ``resolve_tool_filter``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def _extract_allow_deny_innate(agent_meta: Any) -> tuple[Any, Any, Any]:
    """Pull ``(allow, deny, innate_skills)`` from an object or a plain dict.

    Mirrors the duck-typing of ``_apply_tool_filter``'s metadata read:
    ``agent_meta`` may be a registry ``AgentMeta`` (``.tools`` /
    ``.innate_skills``), a ``SimpleNamespace``, or a plain dict of the shape
    ``{"tools": {"allow": [...], "deny": [...]}, "innate_skills": [...]}``.
    """
    if isinstance(agent_meta, dict):
        tools = agent_meta.get("tools")
        innate_skills = agent_meta.get("innate_skills")
    else:
        tools = getattr(agent_meta, "tools", None)
        innate_skills = getattr(agent_meta, "innate_skills", None)

    if isinstance(tools, dict):
        allow = tools.get("allow")
        deny = tools.get("deny")
    elif tools is None:
        allow = None
        deny = None
    else:
        allow = getattr(tools, "allow", None)
        deny = getattr(tools, "deny", None)
    return allow, deny, innate_skills


def _ensure_tool_metadata_warm() -> None:
    """Warm the tool metadata registry (idempotent, guarded).

    The tool layer's own filter always runs against a warm registry at
    instance build time. Warming here keeps the category surface resolvable
    identically whether the registry was populated or empty at entry — so
    the helper's answer never depends on scan timing. The warm-up lives in
    the loader (the prompt layer's own warm scan) and is imported lazily to
    keep this module free of import-time cycles.
    """
    try:
        from daemon.loader import _ensure_tool_metadata_populated
    except Exception:  # pragma: no cover — defensive
        return
    try:
        _ensure_tool_metadata_populated()
    except Exception:  # pragma: no cover — defensive
        pass


def agent_holds_tool_category(agent_meta: Any, category: str) -> bool:
    """Does ``agent_meta`` hold the tools of ``category``?

    Resolves through the tool layer's OWN chain and ONLY that chain:

      expand_allow_for_innate_skills(allow, innate_skills)
      resolve_tool_filter(allow=, deny=, all_tool_names=None)

    mirroring ``_apply_tool_filter`` (daemon/tools/instance.py) semantics:

      * ``agent_meta`` None              -> HOLDER (fail open)
      * tools config None               -> HOLDER (empty-allow inherit universe)
      * allow empty + deny empty        -> HOLDER (resolve returns None = all tools)
      * deny wins over allow
      * unreadable allow shape           -> HOLDER (fail open)
      * resolver exception               -> HOLDER + WARNING naming the exc type

    The category's own surface is resolved through the SAME resolver (so the
    answer is consistent across registry scan states):

      cat_surface = resolve_tool_filter(allow=[category], deny=None,
                                       all_tool_names=None)

    and a HOLDER is decided by the intersection of ``cat_surface`` with the
    agent's resolved allow-set (plus the literal category name, which is
    what the resolver keeps when the registry is unscanned).

    Args:
        agent_meta: duck-typed agent metadata carrying ``tools``
            (``ToolFilter``-like with ``.allow``/``.deny``, or a dict with
            ``"allow"``/``"deny"``) and ``innate_skills``; may also be a
            plain dict ``{"tools": {...}, "innate_skills": [...]}``.
        category: the tool-category key (e.g. ``"knowledge"``,
            ``"shared_meta_kv"``).

    Returns:
        ``True`` when the effective allow-list admits at least one tool of
        ``category`` (or the filter is unrestricted). Fail-open on any
        ambiguity.
    """
    if agent_meta is None:
        return True

    allow, deny, innate_skills = _extract_allow_deny_innate(agent_meta)

    # Unreadable allow shape -> fail open (never under-inject).
    if allow is not None and not isinstance(allow, (list, tuple, set, frozenset)):
        return True

    # Warm the registry so the category surface resolves identically whether
    # the registry was populated or empty at entry (the tool layer's own
    # filter always runs against a warm registry at instance build time).
    _ensure_tool_metadata_warm()

    # Lazy import: services -> tools is import-time circular (the tool tree
    # imports this module lazily in turn); inside the function the cycle is
    # resolved.
    from daemon.tools.instance import (
        expand_allow_for_innate_skills,
        resolve_tool_filter,
    )

    try:
        effective_allow = expand_allow_for_innate_skills(allow, innate_skills)
        allowed = resolve_tool_filter(
            allow=effective_allow, deny=deny, all_tool_names=None,
        )
    except Exception as exc:  # noqa: BLE001 — fail OPEN (never under-inject)
        logger.warning(
            "[CategoryGate] tool-category resolution failed (%s) — "
            "treating the agent as a holder",
            type(exc).__name__,
        )
        return True

    # Unrestricted universe (allow empty + deny empty, or no config) -> holder.
    if allowed is None:
        return True

    try:
        cat_surface = resolve_tool_filter(
            allow=[category], deny=None, all_tool_names=None,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[CategoryGate] tool-category resolution failed (%s) — "
            "treating the agent as a holder",
            type(exc).__name__,
        )
        return True
    if not cat_surface:
        return True

    # Intersection of the category's own surface with the agent's resolved
    # allow-set, plus the literal category name (the unscanned-registry
    # shape keeps the category as a literal string).
    if cat_surface & allowed:
        return True
    if category in allowed:
        return True
    return False