r"""Skill injection service — Phase 3 of the Skill Evolution System.

Given an incoming user message, this service decides which skills
should be prepended to the prompt as ``HumanMessage`` content so the
agent sees its relevant skills before its first response. The
service is the bridge between :class:`SkillSearchService` (which
finds which skills are relevant) and the message-processing
pipeline in :mod:`daemon.services.instance_messaging` (which
actually inserts them into the LangGraph state).

Pipeline
--------

1. **Relevance search.** Delegates to
   :meth:`SkillSearchService.search` with ``max_results`` from
   :attr:`SkillEvolutionConfig.max_inject_skills`. Search returns
   ``{"injected": [...], "low_match": [...]}``.
2. **A/B variant selection.** For each injected skill with
   ``ab_test_group`` set and ``status='ab_testing'``, fetch all
   variants via
   :meth:`SkillRepository.get_ab_variants`, filter to the active
   set (``status IN ('active', 'ab_testing')``), and pick one
   **deterministically** via::

       hash_val = int(md5(f"{instance_id}:{message_id}:{ab_test_group}").hexdigest(), 16)
       chosen = variants[hash_val % len(variants)]

   The hash-based allocation is intentional — the team found that
   ``random.choice()`` produced unstable results across retries
   (same instance + same message landed on different variants on
   resume), which made the A/B comparison statistics noisy.
   Hashing by ``(instance_id, message_id, ab_test_group)`` is
   stable across retries and across re-emissions of the same
   user message.

   After selecting a variant, the service calls
   :meth:`SkillABTestRepository.increment_comparison` so the A/B
   pipeline gets a per-feedback event counter. This MUST happen
   even when the same variant was chosen on the previous attempt —
   the comparison counter is total feedback events, not distinct
   variants. The Phase 4 metrics service reads this counter to
   decide when the test has enough data to resolve.

   If only one active variant exists (or none), no variant
   selection happens — the original skill is used as-is. This
   matches the A/B test resolve path which soft-deactivates the
   loser before the test is officially resolved.
3. **Formatting.** Renders the search results into a
   ``[System Inject]`` block with full markdown content for the
   injected skills and a one-liner list of low-match candidates.
4. **Tracking.** Stores ``{instance_id: {message_id: [skill_ids]}}``
   in memory so the Phase 4 metrics service can attribute a
   future feedback signal back to the skills that were offered
   for the task. The in-memory dict is intentionally lightweight
   — Phase 4 will refresh it from the ``skills.last_injected``
   metadata key when persisting.

Gating
------

The service itself does NOT gate on agent flags or message type
— the call site in
:meth:`daemon.services.instance_messaging.InstanceMessagingService._process_message_with_tracking`
checks ``agent_meta.skill_injection`` and the
``is_completion_report`` flag. This service is purely the
formatter + A/B router.

The SERVABLE predicate
----------------------

ONE explicit predicate decides whether a skill body may be
served: :func:`daemon.repositories.skill.repository.is_servable_skill`
(``SERVING_STATUSES`` = ``{"active", "ab_testing"}``).

    SERVABLE  ⇔  NOT(is_active is False)  AND  status ∈ SERVING_STATUSES

* ``is_active=True`` + ``status='ab_testing'`` → SERVABLE. An A/B
  ARM is a live candidate — the deterministic A/B router allocates
  between the arms — so it must stay servable.
* ``status='inactive'`` — and every other non-serving status — is
  NEVER served, whatever ``is_active`` says.
* A duck-typed candidate with NO ``is_active`` attribute (a
  file-backed project skill, a test fixture) is NOT treated as
  deactivated: the check must never silence a corpus it cannot see.

It is enforced at EVERY serving path:

* the auto-search filter (:meth:`_filter_stale_candidates` →
  :meth:`_is_servable_skill`);
* the explicit ``<meta>``-skill path (:meth:`inject_explicit_skill`
  → :meth:`_gate_explicit_servability`) — the name resolution is
  lifecycle-blind, so the gate refuses a retired row and falls back
  to a servable sibling of the same name;
* the low-match name advertiser (:meth:`_is_servable_name`) — a
  name whose rows are ALL retired is not advertised;
* the serve/render boundary (:meth:`_format_injection`) — the
  fail-closed last resort that arms the tripwire.

Observability
-------------

``daemon/services/skill_injection_metrics.py`` carries the two
counters:

* ``skill_injection_deactivated_refused_total`` — a non-servable
  candidate was refused at a serving path;
* ``skill_injection_deactivated_served_total`` — THE TRIPWIRE: a
  non-servable candidate REACHED the serve/render boundary. Post-fix
  it MUST read 0.

Error handling
--------------

* Search failures are propagated to the call site, which catches
  and logs. We do not swallow search errors here — the caller
  decides whether to fall back.
* A/B variant selection failures (DB error on
  ``get_ab_variants`` or ``increment_comparison``) are caught
  and logged so a transient DB issue doesn't blow up the user
  message. The original skill is used as-is in the failure case.

Design notes
------------

* **No I/O at construction.** The constructor takes duck-typed
  dependencies; nothing is loaded eagerly. The first
  :meth:`inject_skills` call is when the DB / search service
  get touched.
* **Async-only.** All public methods are ``async``; sync DB /
  repository calls go through ``asyncio.to_thread`` (the project
  pattern, established in Phase 2).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Any, Callable, Optional

from daemon.repositories.skill.repository import (
    SERVING_STATUSES,
    is_servable_skill,
)
from daemon.services.project_skill_source.model import (
    ADDRESS_PREFIX,
    SOURCE_PROJECT_FILE,
    ProjectFileSkill,
    is_pf_address,
)
from daemon.services.project_skill_source.service import (
    ProjectSkillBodyUnavailable,
)
from daemon.services.skill_deactivation import is_open_ab_shadowed
from daemon.services.skill_deactivation_manifest import (
    is_excluded_from_injection,
)
from daemon.services.skill_clone_service import (
    REASON_CLONE_REFUSED_UNREPORTED,
)
from daemon.services.skill_injection_metrics import (
    record_deactivated_refused,
    record_deactivated_served,
    record_declaration_excluded,
)
from daemon.services.skill_load_head_guard import (
    LOAD_CLASS_DB_ROW,
    LOAD_CLASS_FILE_SOURCE,
    LOAD_CLASS_PF_FILE_CANON,
    SKILL_STALE_DESTRUCTIVE_HEAD,
    HeadGuardReport,
    check_explicit_load_head,
)
from daemon.services.skill_head_selection import (
    ACTION_REFUSE,
    resolve_for_serving,
    resolution_envelope,
)

logger = logging.getLogger(__name__)


def _is_project_file_skill(skill: Any) -> bool:
    """True iff *skill* came from the file-backed project source.

    MIRRORS the sanctioned helper
    ``skill_search_service._is_project_file_skill`` — the SAME two-step
    semantics: the ``pf:`` address prefix FIRST (a DB row can never
    carry one), then the duck-typed ``source`` tag fallback.

    Replicated LOCALLY on purpose: importing the canonical helper would
    pull the search service (and with it ``openai``) into this
    service's import graph (approver note N6). The ``source`` LITERAL is
    NOT duplicated — ``SOURCE_PROJECT_FILE`` is imported from
    ``project_skill_source.model`` (the single definition, council W2
    fold), so a one-sided edit cannot re-introduce this lane's defect on
    one path only. DRIFT-PIN: the BEHAVIOR is pinned by the 4-shape
    equality battery in
    ``tests/tools/test_skill_id_verbatim_contract.py`` (constant
    equality alone is insufficient — both helpers could diverge in
    PREDICATE order while the constant stays equal).
    """
    address = getattr(skill, "address", None)
    if isinstance(address, str) and address.startswith(ADDRESS_PREFIX):
        return True
    return getattr(skill, "source", None) == SOURCE_PROJECT_FILE


# Status values that mean "this variant can still be picked by A/B
# selection". ``inactive`` / ``archived`` variants are filtered out
# so the picker only sees live candidates.
#
# ALIASED to the canonical serving set — NOT re-literalised: the A/B
# picker's routable set and the SERVABLE predicate must never
# disagree, and one literal in two files is exactly how they would.
_ACTIVE_AB_STATUSES: frozenset[str] = SERVING_STATUSES


# Type alias for the injectable capability-resolution callables.
# The production caller (manager.py) wires these to thin closures
# over ``McpServerRepository``, the agent's effective ``tools.allow``
# set, and a ``dict(environ)`` snapshot — see the call site for
# details. Tests inject in-memory fakes so the surface stays
# hermetic.
RequirementLookupFn = Callable[[Any], "object | None"]
# ^ ``object`` is ``CapabilityRequirement | None`` from
# ``daemon.services.capability_resolver``. Typed loosely here to
# avoid an import cycle (capability_resolver does NOT depend on this
# module; this module depends on it lazily).
McpLookupFn = Callable[[str], "object | None"]
ToolsAllowFn = Callable[[str | None], list[str]]
EnvLookupFn = Callable[[], dict[str, str]]


# ============================================================
# SkillInjectionService
# ============================================================


class SkillInjectionService:
    r"""Render and A/B-route the skill-search results into an injectable text block.

    Phase 3 of the Skill Evolution System. Built on top of
    :class:`SkillSearchService` (Phase 2) and the A/B repos
    (Phase 1). The service is constructed once at the
    :class:`InstanceManager` level and held on the manager
    facade as ``self._skill_injection_service``.

    Attributes:
        _search_service: Duck-typed
            :class:`~daemon.services.skill_search_service.SkillSearchService`.
            Expected method: ``async search(user_message,
            project_id, max_results) -> {"injected": [...],
            "low_match": [...]}``.
        _config: Duck-typed
            :class:`~daemon.config.SkillEvolutionConfig`. Reads
            ``max_inject_skills`` to cap the search results.
        _ab_test_repo: Duck-typed
            :class:`~daemon.repositories.skill.repository.SkillABTestRepository`.
            Expected method:
            ``increment_comparison(ab_test_group) -> None``
            (synchronous; the service wraps it in
            ``asyncio.to_thread``).
        _skill_repo: Duck-typed
            :class:`~daemon.repositories.skill.repository.SkillRepository`.
            Expected method: ``get_ab_variants(ab_test_group)
            -> list[Skill]`` (synchronous; wrapped in
            ``asyncio.to_thread``).
        _clone_service: Duck-typed
            :class:`~daemon.services.skill_clone_service.SkillCloneService`
            or ``None``. Wired in AFTER construction via
            :meth:`set_clone_service` to avoid the manager-init
            chicken-and-egg (clone service needs the embedding
            service, which itself depends on Phase 2 wiring that
            the injection service also needs). When ``None``,
            explicit-skill injection falls back to a direct
            repository lookup.
        _injected_skills: In-memory
            ``{instance_id: {message_id: [skill_ids]}}`` cache
            for Phase 4 metrics attribution. Not persisted — a
            daemon restart drops the cache (Phase 4 reads from
            per-instance metadata instead, which is the
            long-term source of truth).
    """

    def __init__(
        self,
        search_service: Any,
        config: Any,  # SkillEvolutionConfig
        ab_test_repo: Any,
        skill_repo: Any,
        requirement_lookup: RequirementLookupFn | None = None,
        mcp_lookup: McpLookupFn | None = None,
        tools_allow: ToolsAllowFn | None = None,
        env_lookup: EnvLookupFn | None = None,
    ) -> None:
        """Store the search service, config, and A/B repositories.

        Args:
            search_service: See :attr:`_search_service`.
            config: See :attr:`_config`.
            ab_test_repo: See :attr:`_ab_test_repo`.
            skill_repo: See :attr:`_skill_repo`.
            requirement_lookup: P3-WP2 wiring fix — callable that
                resolves a :class:`Skill` to its parsed
                :class:`CapabilityRequirement` (or ``None`` when the
                skill carries no ``requires:`` block). Production
                wires this to a closure over ``SkillBankRepository``
                that reads ``Skill.source_skill_bank_id`` and parses
                the bank row's ``requirement_json``. When ``None`` the
                gate is a no-op (zero behavior change — every existing
                skill has empty requirement; the resolve path is
                skipped entirely).
            mcp_lookup: Injectable MCP-server lookup forwarded to
                ``capability_check``. ``None`` falls through to
                ``missing`` (no MCP ever installed).
            tools_allow: Injectable accessor for the agent's effective
                ``tools.allow`` list.
            env_lookup: Injectable accessor for the merged environment
                mapping.
        """
        self._search_service = search_service
        self._config = config
        self._ab_test_repo = ab_test_repo
        self._skill_repo = skill_repo
        # Injected post-construction via ``set_clone_service`` —
        # the manager builds the clone service after this service
        # (it depends on the embedding service that the injection
        # service itself doesn't need at init time). Keeping this
        # ``None`` here means explicit-skill injection falls back
        # to a direct ``get_by_name`` lookup when the clone path
        # hasn't been wired yet (e.g. older test fixtures).
        self._clone_service: Any = None
        # Phase-3 project-skill-loader: the file-backed project skill
        # source (STEP-0 of ``inject_explicit_skill``). Injected
        # post-construction via ``set_file_source`` — Phase-4 manager
        # wiring constructs ``ProjectSkillSourceService`` and hands it
        # here. ``None`` (the default / knob OFF / pre-Phase-4) means
        # STEP-0 is SKIPPED entirely (approver N8) and the DB path
        # runs byte-identically.
        self._file_source: Any = None
        # Per-instance, per-message — the Phase 4 metrics service
        # queries this to attribute a feedback signal back to
        # the skills that were offered for the task.
        self._injected_skills: dict[str, dict[str, list[str]]] = {}
        # P3-WP2 wiring fix — capability gate (proof-b). All four
        # are optional; when ANY is missing the gate is a no-op
        # (the requirement lookup runs but produces no envelope
        # because we can't check the requirement). The full set is
        # wired by ``EnsembleManager`` so day-1 production runs the
        # gate; tests / fixtures can opt in selectively.
        self._requirement_lookup: RequirementLookupFn | None = (
            requirement_lookup
        )
        self._mcp_lookup: McpLookupFn | None = mcp_lookup
        self._tools_allow: ToolsAllowFn | None = tools_allow
        self._env_lookup: EnvLookupFn | None = env_lookup

    # --------------------------------------------------------
    # Construction-time setters (avoid init-order chicken-and-egg)
    # --------------------------------------------------------

    def set_clone_service(self, clone_service: Any) -> None:
        """Inject the ``SkillCloneService`` after construction (W1 fix).

        Called by :class:`EnsembleManager` once the clone service
        exists. Avoids the chicken-and-egg where the injection
        service would need the clone service at construction
        time but the clone service is built later in the manager
        init sequence (it depends on the embedding service which
        is itself constructed between the two).

        Args:
            clone_service: :class:`SkillCloneService` instance.
                Typically ``self._skill_clone_service`` on the
                manager.
        """
        self._clone_service = clone_service

    def set_file_source(self, file_source: Any) -> None:
        """Inject the file-backed project skill source after
        construction (Phase-3 STEP-0 seam).

        Mirrors :meth:`set_clone_service`. Phase-4 manager wiring
        (task 2, site 2) constructs
        :class:`~daemon.services.project_skill_source.service.ProjectSkillSourceService`
        and calls this when the knob is ON; knob OFF / construction
        not yet landed leaves the slot ``None``, which SKIPS STEP-0
        entirely (approver N8, 2026-10-31) — no file lookup is
        attempted and the DB path proceeds unchanged.

        Args:
            file_source: Duck-typed
                ``ProjectSkillSourceService`` — must expose
                ``resolve_active_project(instance_id=…,
                explicit_project_id=…)``, ``ensure_index(root,
                project_id)`` and ``lookup_explicit(name_or_address,
                project_id)``.
        """
        self._file_source = file_source

    def set_capability_gate(
        self,
        *,
        requirement_lookup: RequirementLookupFn | None = None,
        mcp_lookup: McpLookupFn | None = None,
        tools_allow: ToolsAllowFn | None = None,
        env_lookup: EnvLookupFn | None = None,
    ) -> None:
        """Wire the P3-WP2 capability gate after construction.

        Mirrors the :meth:`set_clone_service` pattern — the lookup
        callables aren't available until the manager has fully built
        the surrounding services (MCP server repository, agent meta,
        env). Each argument is optional; passing ``None`` leaves the
        existing wiring untouched. Passing a callable REPLACES the
        existing wiring for that slot (idempotent re-wiring for
        test fixtures).

        Args:
            requirement_lookup: Callable that resolves a ``Skill`` →
                ``CapabilityRequirement | None``. Production wires a
                closure over ``SkillBankRepository`` that reads
                ``source_skill_bank_id`` and parses
                ``requirement_json``.
            mcp_lookup: Callable that resolves a capability_id → MCP
                row projection (``McpLookupResult | None``). Forwarded
                to ``capability_check``.
            tools_allow: Callable returning the agent's effective
                ``tools.allow`` list. Forwarded to ``capability_check``.
            env_lookup: Callable returning the merged env mapping.
                Forwarded to ``capability_check``.
        """
        if requirement_lookup is not None:
            self._requirement_lookup = requirement_lookup
        if mcp_lookup is not None:
            self._mcp_lookup = mcp_lookup
        if tools_allow is not None:
            self._tools_allow = tools_allow
        if env_lookup is not None:
            self._env_lookup = env_lookup

    # --------------------------------------------------------
    # Public API
    # --------------------------------------------------------

    async def inject_skills(
        self,
        user_message: str,
        project_id: str | None,
        instance_id: str,
        message_id: str,
        agent_id: str | None = None,
    ) -> tuple[str | None, list[str]]:
        """Resolve relevant skills and render an injection text block.

        Runs the three-stage search, applies A/B variant selection
        per skill, then formats the result as a ``[System Inject]``
        block. Returns ``(None, [])`` when the search yields no
        injected skills and no low-match candidates (the caller
        can skip injection entirely).

        Args:
            user_message: The raw user message text.
            project_id: The project scoping the search (``None``
                for a global-only search).
            instance_id: The receiving instance. Used as part of
                the deterministic A/B hash key — see class
                docstring.
            message_id: The queue message ID. Used alongside
                ``instance_id`` for A/B determinism.
            agent_id: The receiving instance's ``agent_id``.
                Forwarded to :meth:`SkillSearchService.search` so
                bank-cloned skills owned by a DIFFERENT agent are
                excluded (agent-ownership leak fix, 2026-10-21).
                ``None`` disables the filter (legacy behavior).

        Returns:
            Tuple ``(injection_text, injected_skill_ids)``:

            * ``injection_text`` — formatted string, or ``None``
              when the search yielded nothing injectable.
            * ``injected_skill_ids`` — list of skill IDs that
              were selected (after A/B routing). Empty when no
              skills were injected.
        """
        # Stage 1 — run the three-stage search. Failures
        # propagate; the call site decides whether to swallow.
        max_results = getattr(self._config, "max_inject_skills", 2)
        results = await self._search_service.search(
            user_message,
            project_id=project_id,
            max_results=max_results,
            agent_id=agent_id,
            # PHASE-4 ACTIVATION (project-skill-loader): threading the
            # method's own ``instance_id`` turns file-skill
            # AUTO-INJECTION from dark to live — the search service's
            # sanctioned scope resolver (A6/A13) derives the caller's
            # project from it, fusing the file corpus into the
            # auto-injection candidates exactly as the explicit
            # ``skill_search`` tool already does. ``instance_id`` was
            # already a required parameter here (A/B hash key) — only
            # the forwarding was missing. With ``file_source=None``
            # (knob OFF / pre-Phase-4 wiring) the search is
            # byte-identical (the resolver short-circuits).
            instance_id=instance_id,
        )

        injected = list(results.get("injected") or [])
        low_match = list(results.get("low_match") or [])

        # Stage 1.5 — E4.3 (the injection-side defence / "the belt").
        # The stale/shadow rows are excluded HERE, so nothing stale can be
        # injected even when the boot-time reconciliation (E4.1) has not run
        # yet. See :meth:`_filter_stale_candidates` for the exact predicate.
        injected, low_match = await self._filter_stale_candidates(
            injected, low_match, project_id
        )

        # Empty result → nothing to inject. Caller treats this
        # as "skip the skill message entirely".
        if not injected and not low_match:
            return (None, [])

        # Stage 2 — A/B variant selection per injected skill.
        # Best-effort: any failure falls back to the original
        # skill so a transient DB issue doesn't blow up the user
        # message.
        routed_injected: list[dict[str, Any]] = []
        for item in injected:
            skill = item.get("skill") if isinstance(item, dict) else None
            score = item.get("score", 0.0) if isinstance(item, dict) else 0.0
            if skill is None:
                continue
            selected = await self._select_ab_variant(
                skill, instance_id, message_id
            )
            # Stage 2.5 — capability pre-flight (P3-WP2 wiring fix,
            # proof-b). For each routed skill carrying a non-empty
            # requirement, run ``capability_check`` BEFORE composing
            # the injected content. Missing/unconfigured → prepend a
            # capability pre-flight block (per skill convention: the
            # first thing the agent sees is a clearly-marked
            # escalation envelope + the action required of it). The
            # skill body still renders after the block so a present
            # capability does not lose context. Failure of the check
            # itself (resolver error) → inject the skill WITHOUT the
            # block and log a warning; never block injection on a
            # resolver fault.
            preflight_block = await self._capability_preflight_block(
                selected, instance_id=instance_id
            )
            routed_injected.append({
                "skill": selected,
                "score": score,
                "preflight_block": preflight_block,
            })

        # Stage 3 — format. Empty routed_injected + non-empty
        # low_match still renders — the "other available skills"
        # section is independently useful even if the top-tier
        # list is empty (e.g. all variants were inactive).
        final_results: dict[str, list[dict[str, Any]]] = {
            "injected": routed_injected,
            "low_match": low_match,
        }
        injection_text = self._format_injection(final_results)

        # Collect injected skill IDs for Phase 4 tracking. Use
        # ``getattr(... , "id")`` so a mock skill without an id
        # attribute (test fixture) doesn't crash the injector.
        skill_ids: list[str] = [
            str(item["skill"].id)
            for item in routed_injected
            if item.get("skill") is not None
            and getattr(item["skill"], "id", None) is not None
        ]

        return (injection_text, skill_ids)

    # --------------------------------------------------------
    # E4.3 — the injection-side defence (the BELT)
    # --------------------------------------------------------

    async def _filter_stale_candidates(
        self,
        injected: list[dict[str, Any]],
        low_match: list[dict[str, Any]],
        project_id: str | None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Drop every stale/shadow candidate before it can be served.

        E4.3 (skill-system-revival Phase 1, plan §9): the search/injection
        path excludes the stale/shadow rows so **nothing stale can be
        injected even if the boot-time reconciliation (E4.1) has not run
        yet**. The safety property is therefore independent of the boot
        timing (DS-24).

        The predicate, per candidate row (delegated to
        :meth:`_is_servable_skill`):

        1. **Not SERVABLE** — the ONE explicit predicate
           (:func:`daemon.repositories.skill.repository.is_servable_skill`):
           ``NOT(is_active is False) AND status ∈
           {"active", "ab_testing"}``. A deactivated row is never
           served; so is a row carrying a NON-SERVING status
           (``status='inactive'``, ``'archived'``, …) EVEN WHEN
           ``is_active`` is true — the old belt consulted ``is_active``
           ONLY and let a retired-status row through. An A/B ARM
           (``is_active=True`` + ``status='ab_testing'``) stays
           servable. This also covers the census' desync proof
           (``is_active=False`` + ``status='ab_testing'``).
        2. **Declared disposition** — a row carrying a declared
           disposition (the plan-verifier tooling artifact) is never
           served. Enforced in CODE, not merely documented.
        3. **R1-shaped row** — a row that shadows an active same-name
           sibling inside an UNRESOLVED A/B group is never served (the
           group is unresolved ⇒ any selection would silently pick a
           winner).

        ``low_match`` entries (name-only) are checked by
        :meth:`_is_servable_name`: a name whose DB rows are ALL
        non-servable is not advertised. A name with NO DB row is still
        advertised (it may be a file-backed project skill or an
        un-cloned bank template — never silence a corpus we cannot
        see).

        Failure posture: predicates 1 and 2 are pure attribute reads and
        are always enforced. Predicate 3 needs the database; a transient
        DB error degrades to KEEPING the candidate (fail-open) with a
        warning — a database outage is not a stale-row scenario, and
        suppressing every injection on a hiccup would be a far larger
        behaviour change than the hazard this belt closes.

        Args:
            injected: The search's ``injected`` entries.
            low_match: The search's ``low_match`` entries (name-only).
            project_id: The active project scope.

        Returns:
            The filtered ``(injected, low_match)`` pair.
        """
        if not injected and not low_match:
            return (injected, low_match)

        kept_injected: list[dict[str, Any]] = []
        for item in injected:
            skill = item.get("skill") if isinstance(item, dict) else None
            if skill is None:
                continue
            if not await self._is_servable_skill(skill):
                continue
            kept_injected.append(item)

        kept_low: list[dict[str, Any]] = []
        for item in low_match:
            name = str((item or {}).get("name") or "")
            if name and await self._is_servable_name(name, project_id):
                kept_low.append(item)
            elif not name:
                kept_low.append(item)

        return (kept_injected, kept_low)

    async def _is_servable_skill(self, skill: Any) -> bool:
        """True iff *skill* may be served (see :meth:`_filter_stale_candidates`).

        THE SERVABLE PREDICATE lives in
        :func:`daemon.repositories.skill.repository.is_servable_skill` —
        ONE definition, shared by every serving path, so the rule
        cannot drift per path. In short: a row is servable iff it is
        NOT explicitly deactivated (``is_active`` falsy) AND its
        ``status`` is a serving status (``active`` / ``ab_testing`` —
        an A/B ARM stays servable).

        The two EXTRA rules below are NOT part of the servability
        predicate — they are the E4.3 belt and apply to the
        auto-search path only:

        1. **Declared disposition** — a row carrying a declared
           disposition (the plan-verifier tooling artifact) is never
           served. Enforced in CODE, not merely documented.
        2. **R1-shaped row** — a row that shadows an active same-name
           sibling inside an UNRESOLVED A/B group is never served (the
           group is unresolved ⇒ any selection would silently pick a
           winner).
        """
        # 1 — the ONE explicit SERVABLE predicate (is_active + status).
        #    A deactivated row — or a row carrying a non-serving status
        #    ('inactive', 'archived', ...) — is never served. A
        #    duck-typed candidate that carries NEITHER attribute (a
        #    file-backed project skill, a test fixture) is NOT treated
        #    as deactivated: the check must never silence a corpus it
        #    cannot see.
        if not is_servable_skill(skill):
            logger.info(
                "[SkillInjection] refusing a non-servable row: id=%s "
                "name=%s is_active=%s status=%s",
                getattr(skill, "id", None),
                getattr(skill, "name", None),
                getattr(skill, "is_active", None),
                getattr(skill, "status", None),
            )
            record_deactivated_refused(
                skill_id=getattr(skill, "id", None),
                skill_name=getattr(skill, "name", None),
                reason="not_servable",
            )
            return False
        # 2 — declared disposition (a tooling artifact is not a skill).
        if is_excluded_from_injection(skill):
            logger.info(
                "[SkillInjection] E4.3 — skipping a declared-disposition row: "
                "id=%s name=%s",
                getattr(skill, "id", None),
                getattr(skill, "name", None),
            )
            return False
        # 3 — R1-shaped row (same-name active shadowing, unresolved A/B).
        try:
            shadowed, blocking_test_id = await asyncio.to_thread(
                is_open_ab_shadowed, skill, self._skill_repo, self._ab_test_repo
            )
        except Exception as e:  # noqa: BLE001 — never break the user message
            logger.warning(
                "[SkillInjection] E4.3 — R1 check failed for skill "
                "id=%s (%s). Keeping the candidate.",
                getattr(skill, "id", None),
                e,
            )
            return True
        if shadowed:
            logger.info(
                "[SkillInjection] E4.3 — skipping an R1-shaped row: id=%s "
                "name=%s blocking_test=%s",
                getattr(skill, "id", None),
                getattr(skill, "name", None),
                blocking_test_id,
            )
            return False
        return True

    async def _rows_for_name(
        self, name: str, project_id: str | None
    ) -> list[Any] | None:
        """All DB rows for ``(project_id, name)`` — ``None`` when UNKNOWN.

        Duck-typed on purpose: the production
        :class:`~daemon.repositories.skill.repository.SkillRepository`
        exposes ``list_by_name`` (every generation, every status); a
        narrower/older repository (or a test double) that only exposes
        ``get_active_variant`` falls back to that single row, and a
        repository that exposes NEITHER yields ``None`` — "unknown",
        which every caller treats leniently (keep the entry) rather
        than silencing a corpus it cannot see.
        """
        lister = getattr(self._skill_repo, "list_by_name", None)
        if callable(lister):
            rows = await asyncio.to_thread(lister, project_id, name)
        else:
            getter = getattr(self._skill_repo, "get_active_variant", None)
            if not callable(getter):
                return None
            rows = await asyncio.to_thread(getter, project_id, name)
        if rows is None:
            return []
        if hasattr(rows, "__iter__"):
            try:
                return list(rows)
            except TypeError:
                # A non-iterable stand-in (a mock) — treat as unknown.
                return None
        # A single row (a narrower repository that answers with one
        # object rather than a collection).
        return [rows]

    async def _rows_for_name_all_scopes(
        self, name: str, project_id: str | None
    ) -> list[Any] | None:
        """All DB rows for ``name`` — across EVERY project scope.

        The head guard needs the ``__system_default__`` scope rows for
        the name: the evolution pipeline writes a name's newer
        generations THERE, while the serving path materializes the
        ``generation=0`` row inside the project being talked to. A
        scope-local lister therefore CANNOT see the head, and the
        guard would report ``head_unresolvable`` for a body that is
        genuinely stale.

        The cross-scope lister is
        :meth:`SkillRepository.list_by_name_all_scopes` (name ONLY —
        no ``project_id`` / ``status`` / ``is_active`` filter; the
        guard's own servable predicate does the filtering). A narrower
        repository (or a test double) that does not expose it falls
        back to the scope-local lister — the guard then degrades to the
        scope-local comparison, which is the OLD behaviour, never an
        error.

        Args:
            name: The bare family key.
            project_id: The caller's scope (unused by the cross-scope
                lister; kept for the fallback and for the guard's
                call signature).

        Returns:
            The rows, or ``None`` when UNKNOWN (the repository cannot
            answer at all).
        """
        lister = getattr(self._skill_repo, "list_by_name_all_scopes", None)
        if not callable(lister):
            return await self._rows_for_name(name, project_id)
        try:
            rows = await asyncio.to_thread(lister, name)
        except Exception as e:  # noqa: BLE001 — the guard degrades
            logger.warning(
                "[SkillInjection] the cross-scope row lookup failed for "
                "name=%s (%s). Falling back to the scope-local rows.",
                name,
                e,
            )
            return await self._rows_for_name(name, project_id)
        if rows is None:
            return []
        if hasattr(rows, "__iter__"):
            try:
                return list(rows)
            except TypeError:
                # A non-iterable stand-in (a mock) — treat as unknown.
                return None
        # A single row (a narrower repository that answers with one
        # object rather than a collection).
        return [rows]

    async def _is_servable_name(self, name: str, project_id: str | None) -> bool:
        """True iff a NAME (a ``low_match`` entry) may be advertised.

        A name may be advertised iff AT LEAST ONE of its DB rows is
        servable. The old behaviour advertised a name whose ONLY rows
        were deactivated: ``get_active_variant`` filters on
        ``is_active`` alone, so a fully-deactivated name resolved to
        ``None`` and the ``None`` was read as "no row — advertise it".

        Three outcomes:

        * no DB row at all for the name → advertise (the name may be a
          file-backed project skill or an un-cloned bank template —
          the corpus we cannot see must not be silenced);
        * at least one servable row → advertise;
        * every row is deactivated / non-serving → REFUSE (and count
          the refusal).
        """
        try:
            rows = await self._rows_for_name(name, project_id)
        except Exception as e:  # noqa: BLE001 — never break the user message
            logger.warning(
                "[SkillInjection] low-match lookup failed for name=%s "
                "(%s). Keeping the entry.",
                name,
                e,
            )
            return True
        if rows is None:
            # UNKNOWN (the repository cannot answer) — keep the entry.
            return True
        if not rows:
            # No DB row for this name — advertise (lenient).
            return True
        for row in rows:
            if await self._is_servable_skill(row):
                return True
        logger.info(
            "[SkillInjection] refusing to advertise a name whose rows are "
            "all non-servable: name=%s",
            name,
        )
        # NOTE: the per-row refusals were already counted by
        # ``_is_servable_skill`` above — no second, name-level bump
        # (that would double-count one refusal).
        return False

    async def _observe_explicit_body(
        self,
        *,
        served: Any,
        skill_name: str,
        project_id: str | None,
        load_class: str,
        pre_selection_body: Any = None,
    ) -> HeadGuardReport | None:
        """Observe an explicit load against its servable head.

        SEAM 2 — the EXPLICIT-LOAD STALE-BODY GUARD. This method
        observes and REPORTS; it never writes to the store and never
        mutates the observed row. A failure inside the guard degrades
        to a logged note (the guard itself never raises into the load
        path) and to ``None``.

        IT RETURNS THE REPORT so the caller can act on the ONE case
        that is an action: the TYPED REFUSAL
        (:data:`SKILL_STALE_DESTRUCTIVE_HEAD`). Every other verdict is
        WARN-only — the load continues exactly as it would without the
        guard.

        WHY IT IS CALLED FROM EVERY EXPLICIT-LOAD CLASS
        -------------------------------------------------
        ``inject_explicit_skill`` has THREE ways to produce a body, and
        TWO of them return BEFORE the DB resolution:

        * ``pf:<ns>:<name>`` → :meth:`_step0_pf_address` (the file
          canon — the A15 fail-closed branch);
        * a bare name that resolves in the file source → the
          ``_render_file_skill`` early return;
        * a bare name → the DB row (clone-on-miss → the servability
          gate → A/B routing).

        A guard placed after the file-canon branches would never see
        the first two classes, and its receipt would read as complete
        while two thirds of the explicit-load surface was unguarded.
        Hence one call site per class — all three funnel into THIS
        method, so the semantics cannot drift per class.

        Args:
            served: The body actually served (a ``Skill`` row or a
                ``ProjectFileSkill``).
            skill_name: The name the caller asked for.
            project_id: The scope the load happened in.
            load_class: Which explicit-load shape was observed.

        Returns:
            The guard's report, or ``None`` when the guard itself
            failed (the load is then unaffected).
        """
        try:
            return await check_explicit_load_head(
                served=served,
                skill_name=skill_name,
                project_id=project_id,
                load_class=load_class,
                rows_provider=self._rows_for_name_all_scopes,
                skill_repo=self._skill_repo,
                ab_test_repo=self._ab_test_repo,
                pre_selection_body=pre_selection_body,
            )
        except Exception as e:  # noqa: BLE001 — never break the load
            logger.warning(
                "[SkillInjection] the explicit-load head guard failed for "
                "'%s' (the load is unaffected): %s",
                skill_name,
                e,
            )
            return None

    @staticmethod
    def _stale_destructive_refusal_envelope(report: HeadGuardReport) -> str:
        """The agent-visible REFUSAL envelope for a stale destructive body.

        The envelope carries the STABLE refusal token verbatim, so the
        caller (and the agent) can tell a refusal from a silent miss:
        a silent miss returns no text at all, this returns a typed
        refusal. The stale body is NOT injected.
        """
        return (
            "ERROR: skill load refused: the explicit load would serve a "
            "STALE body for a destructive-capability skill "
            f"(reason={SKILL_STALE_DESTRUCTIVE_HEAD}; "
            f"skill={report.skill_name}; "
            f"served_id={report.served_skill_id}; "
            f"served_generation={report.served_generation}; "
            f"head_id={report.head_skill_id}; "
            f"head_generation={report.head_generation}; "
            f"head_scope={report.head_project_id}; "
            f"head_scope_class={report.head_scope_class or '-'}; "
            f"destructive={report.destructive_classification or '-'}; "
            f"class_keys={','.join(report.class_keys) or '-'}). "
            "The stale body was NOT injected (fail-closed). Load the "
            "current body explicitly, or ask the skill's owner to "
            "re-point the scope."
        )

    async def inject_explicit_skill(
        self,
        skill_name: str,
        project_id: str | None,
        instance_id: str,
        message_id: str,
        agent_id: str,
    ) -> tuple[str | None, list[str]]:
        """Bypass search; directly inject a named skill via clone-on-miss.

        Resolves the skill through :class:`SkillCloneService`
        (preferred — clone-on-miss from the bank) or a direct
        repository lookup as a fallback. Then runs the same A/B
        routing + formatting pipeline as :meth:`inject_skills`,
        but skips the BM25→embedding→LLM search and forces a
        score of ``1.0`` (the caller asked for this skill by
        name, so relevance is presumed).

        Used when an agent (or the manager) needs to surface a
        specific skill without paying the search cost — e.g.
        forcing ``dynamic-skill`` at the start of a session, or
        auto-loading a skill the prompt composition pipeline
        flagged as required for this agent+project pair.

        Args:
            skill_name: The skill name to inject (lookup key in
                both the ``skills`` and ``skill_bank`` tables).
            project_id: Project scope. ``None`` or empty
                short-circuits to ``(None, [])`` — explicit
                injection always needs a project scope.
            instance_id: The receiving instance. Used as part
                of the deterministic A/B hash.
            message_id: Queue message ID. Paired with
                ``instance_id`` for A/B determinism.
            agent_id: Owning agent — used by
                :meth:`SkillCloneService.clone_on_miss_sync` to
                disambiguate the bank-template lookup (multiple
                agents can own templates with the same name).

        Returns:
            Tuple ``(injection_text, injected_skill_ids)``.
            ``(None, [])`` when ``skill_name``/``project_id`` is
            empty or the skill cannot be resolved from the
            project scope or skill bank.
        """
        # ------------------------------------------------------------
        # STEP 0 — file-canon interception (Phase-3,
        # project-skill-loader). Precedence chain (architect A15,
        # one sentence): file (STEP 0) → ``clone_on_miss_sync``
        # (project row → bank template) → repo fallback.
        #
        # A15 (MUST): ``pf:``-shaped inputs BYPASS/PRECEDE the silent
        # early-exit below and FAIL CLOSED with an explicit envelope —
        # a ``pf:`` address can never name a DB skill, so falling
        # through to the clone path would be a silent miss. Bare
        # names keep today's silent-miss semantics.
        #
        # N8: ``file_source is None`` ⇒ STEP-0 is skipped entirely —
        # no file lookup is attempted; the DB path proceeds unchanged
        # (None-tolerance by construction).
        # ------------------------------------------------------------
        if is_pf_address(skill_name or ""):
            return await self._step0_pf_address(
                skill_name, project_id, instance_id
            )

        # Early-exit — explicit injection always needs a
        # project scope and a name to look up. Keeping the
        # rest of the method focused on the happy path.
        if not project_id or not skill_name:
            return (None, [])

        if self._file_source is not None:
            # STEP-0 (bare-name shape): a file skill with this name in
            # the caller's project scope wins over the DB clone path.
            # A8 STEP-0 guard (MUST, CRITICAL): ANY exception from the
            # file source — including a missing/unreadable body — is
            # treated as a MISS (WARNING + fall through): a broken file
            # source must never break explicit injection of DB skills.
            try:
                file_skill = await self._step0_resolve(
                    skill_name, project_id, instance_id
                )
            except Exception as e:  # noqa: BLE001 — A8 STEP-0 guard
                logger.warning(
                    f"[SkillInjection] STEP-0 file lookup failed for "
                    f"'{skill_name}' (treated as miss; DB path "
                    f"proceeds): {e}"
                )
                file_skill = None
            if file_skill is not None:
                # SEAM 2 — the explicit-load head guard. Observed here
                # because this branch RETURNS before the DB resolution:
                # a guard placed further down would never see a
                # file-sourced explicit load.
                report = await self._observe_explicit_body(
                    served=file_skill,
                    skill_name=skill_name,
                    project_id=project_id,
                    load_class=LOAD_CLASS_FILE_SOURCE,
                )
                if report is not None and report.refusal:
                    # TYPED REFUSAL — the stale body is NOT injected
                    # and the caller sees the refusal envelope.
                    return (
                        self._stale_destructive_refusal_envelope(report),
                        [],
                    )
                return (
                    self._render_file_skill(file_skill),
                    [str(file_skill.id)],
                )

        # Stage 1 — resolve the skill. Prefer the clone
        # service so a miss in the project scope gets
        # materialized from the bank automatically; fall back
        # to a direct lookup when the clone service hasn't
        # been wired (older manager init paths, test fixtures,
        # or pre-Phase 4 deployments).
        # F2: capture the PRE-selection (stale) body BEFORE clone-on-miss
        # / S1 resolution substitutes it. The generation=0 clone row is
        # what the name resolution starts from; when the resolver
        # upgrades it to the real head, this captured body is what the
        # guard observes as the stale pre-selection.
        pre_selection_body: Any = None
        try:
            pre_selection_body = await asyncio.to_thread(
                self._skill_repo.get_by_name, project_id, skill_name, 0
            )
        except Exception:  # noqa: BLE001 — never break the load
            pre_selection_body = None

        # The clone path is asked for the REFUSAL as well as the row:
        # ``None`` alone cannot say WHY nothing was delivered, and the
        # reason has to be the TYPED one the resolver / the counters
        # recorded (see the "found but REFUSED" branch below).
        refusal: Any = None
        try:
            if self._clone_service is not None:
                clone_with_refusal = getattr(
                    self._clone_service,
                    "clone_on_miss_sync_with_refusal",
                    None,
                )
                if callable(clone_with_refusal):
                    skill, refusal = await asyncio.to_thread(
                        clone_with_refusal, skill_name, agent_id, project_id,
                    )
                else:
                    # A clone service that predates the refusal-aware
                    # surface — the row is still delivered, only the
                    # typed reason is unavailable.
                    skill = await asyncio.to_thread(
                        self._clone_service.clone_on_miss_sync,
                        skill_name, agent_id, project_id,
                    )
            else:
                skill = await asyncio.to_thread(
                    self._skill_repo.get_by_name,
                    project_id, skill_name, 0,
                )
        except Exception as e:
            if self._clone_service is not None:
                logger.warning(
                    f"[SkillInjection] clone-on-miss failed for "
                    f"'{skill_name}' (agent={agent_id}): {e}"
                )
            else:
                logger.warning(
                    f"[SkillInjection] skill lookup failed for "
                    f"'{skill_name}': {e}"
                )
            return (None, [])

        if skill is None:
            # Distinguish "not found" from "found but REFUSED" (F4).
            # clone_on_miss_sync returns None both when no row exists
            # AND when the clone path refused delivery. The bare "not
            # found" message is FALSE in the latter case, so check
            # whether a row actually exists before claiming absence.
            _found_row = None
            try:
                _found_row = await asyncio.to_thread(
                    self._skill_repo.get_by_name, project_id, skill_name, 0
                )
            except Exception:  # noqa: BLE001 — never break the load
                _found_row = None
            if _found_row is not None:
                # THE TYPED REASON — the one the clone path refused
                # with, which is the SAME token the matching counter
                # recorded:
                #
                # * the HEAD-PREFERRED selection refused the delivery
                #   -> the resolver's own token
                #   (``destructive_head_unavailable`` /
                #   ``destructive_head_scope_isolation_break``), the
                #   token the S1 ``record_refused`` count carried;
                # * the resolved row is NOT servable and no servable
                #   sibling exists -> ``clone_on_miss_non_servable``,
                #   the token the ``record_deactivated_refused`` count
                #   carried.
                #
                # It is NEVER ``SKILL_STALE_DESTRUCTIVE_HEAD``: that
                # token belongs to the GUARD half, which returns an
                # ENVELOPE (never ``None``) and therefore can never
                # reach this branch.  The body is not "stale" on this
                # path either — it was refused by the head selection,
                # or it is not servable at all.
                if refusal is not None:
                    _token = getattr(refusal, "reason", "") or ""
                    _cause = getattr(refusal, "detail", "") or ""
                else:
                    _token = REASON_CLONE_REFUSED_UNREPORTED
                    _cause = (
                        "the clone path refused delivery and reported no "
                        "typed reason"
                    )
                if not _token:
                    _token = REASON_CLONE_REFUSED_UNREPORTED
                if not _cause:
                    _cause = _token
                logger.warning(
                    "[SkillInjection] Skill '%s' was found in project "
                    "%s... but REFUSED (not injected): typed token=%s; "
                    "reason=%s",
                    skill_name,
                    project_id[:8],
                    _token,
                    _cause,
                )
            else:
                logger.warning(
                    f"[SkillInjection] Skill '{skill_name}' not "
                    f"found in project {project_id[:8]}... or "
                    f"skill bank"
                )
            return (None, [])

        # Stage 1.5 — THE SERVABLE GATE (the belt for the explicit
        # path). The name resolution ignores ``is_active`` (watch #16
        # root): ``get_by_name(project_id, name, 0)`` returns the
        # ``generation=0`` row whatever its lifecycle state, so a
        # RETIRED row (deactivated / non-serving status) was resolved
        # and rendered. The gate refuses it and falls back to a
        # SERVABLE sibling of the same name (the live generation),
        # so the caller still gets the skill — just not a retired
        # body. When no servable row exists for the name, the
        # injection is REFUSED (the caller gets no text) and the
        # refusal is counted.
        skill = await self._gate_explicit_servability(
            skill, skill_name, project_id
        )
        if skill is None:
            return (None, [])

        # Stage 2 — A/B variant routing. Same pattern as
        # ``inject_skills``: deterministic per-(instance,
        # message) pick with best-effort fallback to the
        # original skill. A ``selected`` that resolves back to
        # ``skill`` (no A/B active, or DB error) is fine — the
        # formatter and ID collection both handle that.
        selected = await self._select_ab_variant(
            skill, instance_id, message_id
        )

        # SEAM 2 — the explicit-load head guard. Observed on
        # ``selected`` — the body that is ACTUALLY rendered — so the
        # verdict is about what the agent reads, not about the row the
        # resolver happened to return. WARN-only, EXCEPT for the ONE
        # case that is an action: a STALE destructive-capability body
        # is REFUSED with a typed token instead of being injected.
        report = await self._observe_explicit_body(
            served=selected,
            skill_name=skill_name,
            project_id=project_id,
            load_class=LOAD_CLASS_DB_ROW,
            pre_selection_body=pre_selection_body,
        )
        if report is not None and report.refusal:
            # TYPED REFUSAL (D1) — the stale body is NOT injected and
            # the caller sees the refusal envelope.
            return (self._stale_destructive_refusal_envelope(report), [])

        # Stage 2.5 — capability pre-flight (P3-WP2 wiring fix,
        # proof-b). Same semantics as ``inject_skills``: a skill
        # carrying a non-empty requirement runs ``capability_check``
        # BEFORE the formatter; missing/unconfigured → prepend the
        # pre-flight block; resolver failure → log + inject without
        # the block (never block injection on a resolver fault).
        preflight_block = await self._capability_preflight_block(
            selected, instance_id=instance_id
        )

        # Stage 3 — format. Explicit injection forces a 1.0
        # score since relevance is presumed (caller asked by
        # name); ``low_match`` is empty because we did not run
        # the search pipeline.
        injection_text = self._format_injection(
            {
                "injected": [
                    {
                        "skill": selected,
                        "score": 1.0,
                        "preflight_block": preflight_block,
                    }
                ],
                "low_match": [],
            }
        )

        # ``getattr`` on ``id`` so a mock skill without an id
        # attribute (test fixture) doesn't crash the injector —
        # matches the defensive pattern in ``inject_skills``.
        selected_id = getattr(selected, "id", None)
        skill_ids: list[str] = (
            [str(selected_id)] if selected_id is not None else []
        )

        return (injection_text, skill_ids)

    # --------------------------------------------------------
    # THE SERVABLE GATE — the explicit path's belt
    # --------------------------------------------------------

    async def _gate_explicit_servability(
        self,
        skill: Any,
        skill_name: str,
        project_id: str | None,
    ) -> Any | None:
        """Return a SERVABLE row for the explicit path — or ``None`` to refuse.

        The name resolution is lifecycle-blind: both
        :meth:`SkillCloneService.clone_on_miss_sync` and
        :meth:`SkillRepository.get_by_name` return the
        ``generation=0`` row whatever its state, so a RETIRED row
        (deactivated, or carrying a non-serving status) used to be
        rendered to the agent. This gate closes that at the injection
        boundary — the resolution helpers keep their own semantics
        (they are shared with the prompt loader and the metrics
        lane).

        Resolution order:

        1. the resolved row IS servable → serve it (unchanged path);
        2. the resolved row is NOT servable (deactivated, or carrying a
           non-serving status) → look for a SERVABLE sibling of the
           same name (the live generation) and serve that — the caller
           asked for the skill BY NAME, so it still gets the skill,
           just not a retired body;
        3. the resolved row carries a DECLARED DISPOSITION (the
           plan-verifier tooling artifact) → refuse it. This is NOT a
           deactivation: the row can be perfectly ACTIVE, so it is
           counted in its own counter
           (``skill_injection_declaration_excluded_total``) — never
           as "deactivated";
        4. no servable sibling → REFUSE (no text, no ids) and count
           the refusal.

        COUNT OWNERSHIP: on the LIVE explicit path the retired row is
        met FIRST inside :meth:`SkillCloneService.clone_on_miss_sync`
        (the clone service is wired into this service at
        ``manager.py:3012``), and THAT site owns the count — it either
        substitutes a servable sibling or returns ``None``. The gate
        below therefore sees either a servable row or ``None`` on the
        live path, and its own count only fires when the clone service
        is ABSENT (pre-Phase-4 wiring, test fixtures) or when it is
        the one refusing. Exactly ONE count per event.

        The sibling search deliberately does NOT apply the R1
        same-name-shadow rule: the explicit path's selection is
        DETERMINISTIC (the A/B router allocates between the arms of
        an unresolved group by a stable hash), and refusing the arms
        here would starve the live A/B tests of their explicit
        traffic — the auto-search path is where R1 belongs.
        """
        if not is_servable_skill(skill):
            # A RETIRED row — deactivated, or carrying a non-serving
            # status. Never served.
            logger.info(
                "[SkillInjection] refusing a non-servable explicit skill: "
                "name=%s id=%s is_active=%s status=%s",
                skill_name,
                getattr(skill, "id", None),
                getattr(skill, "is_active", None),
                getattr(skill, "status", None),
            )
            record_deactivated_refused(
                skill_id=getattr(skill, "id", None),
                skill_name=skill_name,
                reason="explicit_non_servable",
            )
            replacement = await self._resolve_servable_sibling(
                skill_name, project_id
            )
            if replacement is not None:
                logger.info(
                    "[SkillInjection] serving the servable sibling of a "
                    "non-servable explicit skill: name=%s id=%s",
                    skill_name,
                    getattr(replacement, "id", None),
                )
                return replacement
            logger.warning(
                "[SkillInjection] REFUSING the explicit injection of '%s' — "
                "no servable row carries this name (the resolved row is "
                "retired).",
                skill_name,
            )
            return None
        if is_excluded_from_injection(skill):
            # A DECLARED DISPOSITION — the row may be ACTIVE; it is
            # simply not a skill. Its own counter, never the
            # "deactivated" one (F3: never label an active row as
            # deactivated).
            logger.info(
                "[SkillInjection] refusing an explicit skill carrying a "
                "declared disposition: name=%s id=%s",
                skill_name,
                getattr(skill, "id", None),
            )
            record_declaration_excluded(
                skill_id=getattr(skill, "id", None),
                skill_name=skill_name,
                reason="explicit_excluded_by_declaration",
            )
            replacement = await self._resolve_servable_sibling(
                skill_name, project_id
            )
            if replacement is not None:
                logger.info(
                    "[SkillInjection] serving the servable sibling of a "
                    "declared-disposition skill: name=%s id=%s",
                    skill_name,
                    getattr(replacement, "id", None),
                )
                return replacement
            logger.warning(
                "[SkillInjection] REFUSING the explicit injection of '%s' — "
                "the row carries a declared disposition and no servable "
                "sibling exists.",
                skill_name,
            )
            return None
        return skill

    async def _resolve_servable_sibling(
        self, name: str, project_id: str | None
    ) -> Any | None:
        """The freshest SERVABLE row for ``name`` — ``None`` when there is none.

        S1 (P2 of the three serving call sites): the row this method
        would deliver is handed to the ONE resolver
        (:func:`daemon.services.skill_head_selection.resolve_for_serving`),
        which prefers the ACTIVE HEAD when the served row is BEHIND it.
        This method owns NO selection logic — it is the async adapter.

        THE P5 BELT IS THREADED HERE (F1): ``self._ab_test_repo`` is
        handed to the resolver so the resolver's half of the SHARED
        head election applies the same open-A/B belt the guard half
        applies (the belt needs BOTH repositories; with the A/B
        repository absent it is SKIPPED, never fabricated).
        """
        try:
            rows = await self._rows_for_name(name, project_id)
        except Exception as e:  # noqa: BLE001 — never break the user message
            logger.warning(
                "[SkillInjection] sibling lookup failed for name=%s (%s).",
                name,
                e,
            )
            return None
        if not rows:
            return None
        served: Any | None = None
        for row in rows:
            if is_servable_skill(row) and not is_excluded_from_injection(row):
                served = row
                break
        if served is None:
            return None
        # S1 — the head-preferred selection.
        try:
            resolution = await asyncio.to_thread(
                resolve_for_serving,
                name,
                project_id,
                self._skill_repo,
                served=served,
                # The A/B repository is read DEFENSIVELY: a service
                # instance built WITHOUT ``__init__`` (the ``__new__``
                # pattern some fixtures use) carries no such attribute,
                # and a missing attribute must degrade to "the belt is
                # SKIPPED" — never to a broken load.
                ab_test_repo=getattr(self, "_ab_test_repo", None),
            )
        except Exception as e:  # noqa: BLE001 — the seam degrades
            logger.warning(
                "[SkillInjection] the head-preferred selection for '%s' "
                "failed (%s) — serving the row we had (fail-soft).",
                name,
                e,
            )
            return served
        if resolution is None:
            return served
        if resolution.action == ACTION_REFUSE:
            logger.warning(
                "[SkillInjection] REFUSING to deliver '%s': %s",
                name,
                resolution_envelope(resolution) or "-",
            )
            return None
        if resolution.row is not None:
            return resolution.row
        return served

    # --------------------------------------------------------
    # STEP-0 helpers (Phase-3 project-skill-loader)
    # --------------------------------------------------------

    async def _step0_pf_address(
        self,
        skill_name: str,
        project_id: str | None,
        instance_id: str,
    ) -> tuple[str | None, list[str]]:
        """A15 fail-closed branch for ``pf:``-shaped inputs.

        A ``pf:`` address can never name a DB skill, so this shape
        NEVER falls through to the clone path — every miss is an
        explicit error envelope (FR-P3-3 / FR-LP §4.2-4.3), never a
        silent ``(None, [])``.
        """
        if not project_id:
            return (
                "ERROR: skill load failed: a `pf:` address requires a "
                f"resolvable project scope, and none was resolved for "
                f"'{skill_name}'. File skills are invisible without "
                "project context (fail-closed; no DB fallback for "
                "`pf:` addresses).",
                [],
            )
        if self._file_source is None:
            return (
                "ERROR: skill load failed: the file skill source is "
                "not available on this deployment, so the file-backed "
                f"skill '{skill_name}' cannot be loaded (fail-closed; "
                "no DB fallback for `pf:` addresses).",
                [],
            )
        try:
            file_skill = await self._step0_resolve(
                skill_name, project_id, instance_id
            )
        except ProjectSkillBodyUnavailable as exc:
            # Task 9 fail-closed: body deleted/corrupt between index
            # and load — never serve a stale body, never inject empty.
            return (
                f"ERROR: skill load failed: body unreadable for "
                f"'{skill_name}': {exc.reason}; re-index scheduled. "
                "(fail-closed; no DB fallback for `pf:` addresses).",
                [],
            )
        except Exception as e:  # noqa: BLE001 — A8 STEP-0 guard
            # A1 lane site: the raw exception text goes to the LOG ONLY.
            # The agent-visible envelope carries a STABLE reason token —
            # an exception string is provider/FS text an agent must not
            # have to parse (and must not be able to mistake for
            # guidance). This is the lane's own site: 13 pre-existing
            # sites lane-wide — 12 in skill_tools.py (:530…:1510) +
            # skill_evolution_tools.py:149 — are ROUTED OUT of this
            # lane (see the routed {e}-envelope sweep; a 14th
            # raw-exception path via an intermediate variable at
            # skill_tools.py:1247→:1304 is recorded in the same sweep).
            logger.warning(
                "[SkillInjection] STEP-0 file lookup failed for '%s' "
                "(fail-closed envelope, reason=resolve_failed)",
                skill_name,
                exc_info=True,
            )
            return (
                f"ERROR: skill load failed: the file skill source "
                f"could not resolve '{skill_name}' (reason=resolve_failed; "
                "fail-closed; no DB fallback for `pf:` addresses).",
                [],
            )
        if file_skill is None:
            return (
                f"ERROR: skill load failed: no file skill with "
                f"address '{skill_name}' in the caller's project "
                "scope. `pf:` addresses never fall through to the DB "
                "skill path (fail-closed).",
                [],
            )
        # SEAM 2 — the explicit-load head guard. Observed here because
        # the ``pf:`` branch RETURNS BEFORE the DB resolution: a guard
        # placed after it would never see a file-canon explicit load,
        # and its receipt would read as complete while the file class
        # was unguarded. WARN-only, EXCEPT for the ONE case that is an
        # action: a STALE destructive-capability body is REFUSED with a
        # typed token instead of being injected.
        report = await self._observe_explicit_body(
            served=file_skill,
            skill_name=skill_name,
            project_id=project_id,
            load_class=LOAD_CLASS_PF_FILE_CANON,
        )
        if report is not None and report.refusal:
            return (self._stale_destructive_refusal_envelope(report), [])
        return (self._render_file_skill(file_skill), [str(file_skill.id)])

    async def _step0_resolve(
        self,
        skill_name: str,
        project_id: str,
        instance_id: str,
    ) -> Optional[ProjectFileSkill]:
        """Resolve a bare name or ``pf:`` address through the file
        source against the CALLER's project scope.

        FROZEN DESIGN NOTE (phase3 task 1): ``lookup_explicit``
        searches ONLY already-indexed roots — STEP-0 must
        ``ensure_index`` via the resolver roots FIRST. Scope comes
        from the sanctioned resolver (A6/A13): the caller-supplied
        ``project_id`` may only CONFIRM the instance-derived project;
        a refusal (conflict) or an unresolvable scope yields no file
        skills (``None``) — the DB path stands.

        Raises whatever the file source raises (e.g.
        :class:`ProjectSkillBodyUnavailable`); the two A8-guarded
        call sites above decide how a raise is treated per shape.
        """
        resolution = await self._file_source.resolve_active_project(
            instance_id=instance_id,
            explicit_project_id=project_id,
        )
        scope_pid = getattr(resolution, "project_id", None)
        roots = [r for r in (getattr(resolution, "roots", None) or []) if r]
        if not scope_pid or getattr(resolution, "refused", False) or not roots:
            return None
        for root in roots:
            try:
                await self._file_source.ensure_index(root, scope_pid)
            except Exception as exc:  # per-root resilience
                logger.warning(
                    "[SkillInjection] STEP-0 ensure_index failed for "
                    "root=%s: %s — continuing with remaining roots",
                    root,
                    exc,
                )
        return await self._file_source.lookup_explicit(skill_name, scope_pid)

    def _render_file_skill(self, file_skill: Any) -> str:
        """Render a file skill through the UNCHANGED formatter with the
        S5 provenance header prepended.

        The header carries ``project_id`` + ``root_path`` so a
        wrong-scope injection becomes self-evident to the receiving
        agent. FR-P5-3: the body renders FULL — no cap (the formatter
        never truncates). File skills never enter A/B routing or the
        capability pre-flight (P7: manifests carry no ``requires:``
        block in v1) — both are DB-skill machinery.
        """
        body = self._format_injection(
            {
                "injected": [{"skill": file_skill, "score": 1.0}],
                "low_match": [],
            }
        )
        header = (
            f"[Project-File Skill] {getattr(file_skill, 'address', '')} "
            f"(project_id={getattr(file_skill, 'project_id', '')}, "
            f"root={getattr(file_skill, 'root_path', '')}) — "
            "file-backed canon; evolves via git PR against "
            "`.agents/<ns>/skills/` (skill_fix does not apply, P7)"
        )
        return f"{header}\n{body}"

    def track_injection(
        self,
        instance_id: str,
        message_id: str,
        skill_ids: list[str],
    ) -> None:
        """Record which skills were offered for an (instance, message) pair.

        Populates the in-memory ``_injected_skills`` dict so the
        Phase 4 metrics service can attribute a future feedback
        signal back to the skills that were selected. Safe to
        call with ``skill_ids=[]`` — stores an empty list, which
        is a valid "nothing was injected" record.

        Args:
            instance_id: The receiving instance.
            message_id: The user message ID.
            skill_ids: Skill IDs selected by
                :meth:`inject_skills` (post-A/B routing).
        """
        if instance_id not in self._injected_skills:
            self._injected_skills[instance_id] = {}
        self._injected_skills[instance_id][message_id] = list(skill_ids)

    def get_injected_skill_ids(
        self,
        instance_id: str,
        message_id: str,
    ) -> list[str]:
        """Look up which skills were injected for a (instance, message).

        Args:
            instance_id: The receiving instance.
            message_id: The user message ID.

        Returns:
            List of skill IDs, or ``[]`` when none are recorded
            (no injection ran, the daemon restarted since the
            injection, or the message ID isn't yet known).
        """
        return list(
            self._injected_skills.get(instance_id, {}).get(message_id, [])
        )

    # --------------------------------------------------------
    # A/B variant selection
    # --------------------------------------------------------

    async def _select_ab_variant(
        self,
        skill: Any,
        instance_id: str,
        message_id: str,
    ) -> Any:
        """Pick the deterministic A/B variant for this skill.

        Looks up sibling variants by ``ab_test_group``, filters
        to the active set, and assigns one via a stable hash of
        ``(instance_id, message_id, ab_test_group)``.

        Critical contract:

        * After selecting a variant, MUST call
          :meth:`SkillABTestRepository.increment_comparison`. The
          approver explicitly flagged this as a blocking issue
          in the Phase 3 review — without the bump, the A/B
          comparison stats never accumulate and the test never
          resolves.
        * If ``skill`` has no ``ab_test_group`` or its status is
          not ``'ab_testing'``, return it unchanged.
        * If the variant lookup fails (DB error) or returns
          fewer than 2 active variants, return the original
          skill as-is. We do NOT fall back to first-encountered
          arbitrarily — the original skill is the safer choice.

        Args:
            skill: The skill returned by the search service.
            instance_id: Used as part of the hash key.
            message_id: Used as part of the hash key.

        Returns:
            The selected skill (possibly ``skill`` itself when
            A/B selection doesn't apply or fails).
        """
        ab_group = getattr(skill, "ab_test_group", None)
        status = getattr(skill, "status", "")

        # Fast path — not in an A/B test, no routing needed.
        if not ab_group or status != "ab_testing":
            return skill

        try:
            all_variants = await asyncio.to_thread(
                self._skill_repo.get_ab_variants, ab_group
            )
        except Exception as e:
            logger.warning(
                f"[SkillInjection] A/B variant fetch failed for "
                f"group={ab_group}: {e}. Using original skill."
            )
            return skill

        # Filter to active variants only. Sorting by ``id`` makes
        # the hash-based selection stable across retries — even
        # if the DB returns variants in a different order, the
        # same modulo picks the same skill.
        #
        # E4.3 (2026-11-09): the filter consults ``is_active`` as
        # well as ``status``. It used to consult ``status`` ONLY —
        # so a DESYNCED row (``is_active=False`` + ``status='ab_testing'``,
        # the census' desync proof) was selectable and an INACTIVE
        # skill could be served. The two columns are the lever; both
        # are consulted here.
        active_variants = sorted(
            [
                v
                for v in (all_variants or [])
                if getattr(v, "status", "") in _ACTIVE_AB_STATUSES
                and bool(getattr(v, "is_active", False))
            ],
            key=lambda v: str(getattr(v, "id", "")),
        )

        # Fewer than 2 active variants → A/B is effectively
        # single-armed. Use the original skill and skip the
        # comparison bump so the stats don't get skewed by
        # no-op selections.
        if len(active_variants) < 2:
            return skill

        # Deterministic pick. md5 → int → modulo. The instance +
        # message pair is enough for uniqueness, but adding
        # ``ab_group`` future-proofs against per-group hashing
        # if we ever want to do per-group routing.
        hash_input = f"{instance_id}:{message_id}:{ab_group}".encode()
        hash_val = int(hashlib.md5(hash_input).hexdigest(), 16)
        chosen = active_variants[hash_val % len(active_variants)]

        # CRITICAL — bump the comparison counter. Must run AFTER
        # the variant is chosen so we only count the variant
        # that actually gets used (not the no-A/B fast path
        # above). Failure is logged but doesn't block injection.
        try:
            await asyncio.to_thread(
                self._ab_test_repo.increment_comparison, ab_group
            )
        except Exception as e:
            logger.warning(
                f"[SkillInjection] Failed to increment A/B "
                f"comparison for group={ab_group}: {e}"
            )

        return chosen

    # --------------------------------------------------------
    # Formatting
    # --------------------------------------------------------

    # ──────────────────────────────────────────────────────────────
    # P3-WP2 wiring fix — capability pre-flight (proof-b)
    # ──────────────────────────────────────────────────────────────
    # Per skill convention: a skill body declaring ``requires:``
    # MUST begin with ``capability_check(...)``; the result of the
    # check is what tells the agent how to proceed (present → run
    # the body; missing/unconfigured → escalate to install).
    #
    # The injector runs the check BEFORE composing the injected
    # content and, when the result is not ``present``, prepends a
    # clearly-marked block carrying the escalation envelope. The
    # block is the load-bearing mechanism that lets a live agent
    # avoid the failure mode observed on proof (b) run 2 (worker
    # instance 498ca5b2 on :8081): the agent guessed at a missing
    # tool inventory, invented a non-schema envelope kind, and
    # skipped the install step entirely.
    #
    # Failure policy: resolver errors are caught, logged, and the
    # skill is injected WITHOUT the block (never block injection on
    # a resolver fault — the skill is still usable, just without the
    # gate).
    # ──────────────────────────────────────────────────────────────

    async def _capability_preflight_block(
        self,
        skill: Any,
        instance_id: str | None = None,
    ) -> str:
        """Run ``capability_check`` for a skill's declared requirements.

        Returns a clearly-marked markdown block to prepend before
        the skill body when at least one capability is not
        ``present``. Returns ``""`` when the gate is a no-op (no
        requirement, capability is present, lookup not wired, or
        resolver error).

        The block is rendered from the existing
        :class:`EscalationEnvelope` + :func:`format_envelope_message`
        helpers — the wire format (``Result: <json>`` with the seven
        §7.2 fields) is the contract the consumer side already
        parses.

        Args:
            skill: The skill being injected (post A/B routing).

        Returns:
            Markdown text to prepend before ``skill.content`` in
            the injection block. Empty string when no block is
            needed (gate is a no-op OR the check returns
            ``present``).
        """
        # Fast path — no wiring → gate is a no-op. This is the
        # back-compat default for tests / fixtures / pre-Phase-3
        # deployments that don't supply the lookups. Zero behavior
        # change: the skill injects as today.
        if (
            self._requirement_lookup is None
            or self._mcp_lookup is None
            or self._tools_allow is None
            or self._env_lookup is None
        ):
            return ""

        # Resolve the requirement for this skill. The production
        # closure reads ``Skill.source_skill_bank_id`` and parses
        # the bank row's ``requirement_json``. None / empty →
        # back-compat (every existing repo skill lands here; the
        # gate is a no-op).
        try:
            requirement = self._requirement_lookup(skill)
        except Exception as e:
            logger.warning(
                f"[SkillInjection] requirement_lookup raised for skill "
                f"{getattr(skill, 'name', '?')!r}: {e}; injecting "
                f"without pre-flight block."
            )
            return ""

        if requirement is None:
            return ""
        # Defensive: the lookup may return anything callable-shaped
        # in tests; we only care about the recognized interface.
        is_empty = getattr(requirement, "is_empty", None)
        if callable(is_empty) and is_empty():
            return ""

        # Lazy import to keep the module surface lightweight and
        # to avoid a circular dep at module load time.
        from .capability_resolver import (
            CapabilityCheckResult,
            EscalationEnvelope,
            capability_check,
            format_envelope_message,
        )

        skill_name = getattr(skill, "name", "?") or "?"
        # Run capability_check across every declared capability on
        # every axis (mcp, tools, env). First non-present result
        # wins (most informative evidence) and becomes the
        # envelope. The check is a DB read — no LLM, no
        # subprocess, fast (p95 < 50ms per WP2 contract).
        checks: list[CapabilityCheckResult] = []
        mcp_ids = list(getattr(requirement, "mcp", []) or [])
        tool_ids = list(getattr(requirement, "tools", []) or [])
        env_ids = list(getattr(requirement, "env", []) or [])
        for mcp_id in mcp_ids:
            try:
                result = capability_check(
                    mcp_id,
                    mcp_lookup=self._mcp_lookup,
                    tools_allow=self._tools_allow,
                    env_lookup=self._env_lookup,
                    capability_kind="mcp",
                    instance_id=instance_id,
                )
            except Exception as e:
                logger.warning(
                    f"[SkillInjection] capability_check raised for "
                    f"mcp={mcp_id!r} (skill={skill_name!r}): {e}; "
                    f"injecting without pre-flight block."
                )
                return ""
            checks.append(result)
        for tool_id in tool_ids:
            try:
                result = capability_check(
                    tool_id,
                    mcp_lookup=self._mcp_lookup,
                    tools_allow=self._tools_allow,
                    env_lookup=self._env_lookup,
                    capability_kind="tools",
                    instance_id=instance_id,
                )
            except Exception as e:
                logger.warning(
                    f"[SkillInjection] capability_check raised for "
                    f"tools={tool_id!r} (skill={skill_name!r}): {e}; "
                    f"injecting without pre-flight block."
                )
                return ""
            checks.append(result)
        for env_id in env_ids:
            try:
                result = capability_check(
                    env_id,
                    mcp_lookup=self._mcp_lookup,
                    tools_allow=self._tools_allow,
                    env_lookup=self._env_lookup,
                    capability_kind="env",
                    instance_id=instance_id,
                )
            except Exception as e:
                logger.warning(
                    f"[SkillInjection] capability_check raised for "
                    f"env={env_id!r} (skill={skill_name!r}): {e}; "
                    f"injecting without pre-flight block."
                )
                return ""
            checks.append(result)

        # First non-present check wins. ``present`` everywhere →
        # no block (the gate confirms the capability is live; the
        # skill body renders as today).
        non_present = next(
            (c for c in checks if c.state != "present"), None
        )
        if non_present is None:
            return ""

        # Build the envelope. ``installer_skill`` is advisory —
        # the resolver doesn't know the install path; we use the
        # capability_id itself as the default installer lookup
        # hint. The escalation protocol's consumer (designer
        # agent) owns the registry of installer_skill mappings.
        try:
            envelope = EscalationEnvelope.from_check(
                non_present,
                installer_skill=non_present.capability_id,
                blocker_scope="this_task",
                resume_hint="step_after_install",
            )
        except Exception as e:
            logger.warning(
                f"[SkillInjection] envelope construction failed for "
                f"{non_present.capability_id!r} (skill={skill_name!r}): "
                f"{e}; injecting without pre-flight block."
            )
            return ""
        envelope_text = format_envelope_message(envelope).rstrip("\n")
        state_label = non_present.state  # "missing" or "unconfigured"
        # Compose the clearly-marked block. The header is fixed so
        # downstream consumers (the agent, the report verifier)
        # can identify it without parsing the body. ``REQUIRED
        # ACTION`` is the single-line directive the agent must
        # honor (per the proof-b convention: emit exactly one
        # ``Result: <json>`` envelope then STOP — do not attempt
        # the skill body).
        missing_subkeys = list(
            getattr(non_present, "missing_subkeys", []) or []
        )
        subkey_line = (
            f"missing_subkeys: {missing_subkeys}\n"
            if missing_subkeys
            else ""
        )
        block = (
            f"[Capability Pre-flight: {non_present.capability_id} "
            f"= {state_label}]\n"
            f"detection_evidence: {non_present.detection_evidence}\n"
            f"{subkey_line}"
            f"REQUIRED ACTION (skill convention): your FIRST report "
            f"must be the escalation envelope — emit exactly "
            f"`Result: <single-line JSON>` with the "
            f"EscalationEnvelope schema (kind="
            f"{('capability_missing' if state_label == 'missing' else 'installed_but_unconfigured')};"
            f" capability={non_present.capability_id}; "
            f"installer_skill={envelope.installer_skill}; "
            f"detection_evidence={envelope.detection_evidence}; "
            f"blocker_scope=this_task; "
            f"resume_hint=step_after_install; "
            f"policy_denied_reason=null; ts={envelope.ts}) — then "
            f"STOP; do not attempt the skill body.\n"
            f"{envelope_text}\n"
        )
        return block

    def _format_injection(
        self,
        results: dict[str, list[dict[str, Any]]],
    ) -> str:
        """Render the search results as a markdown injection block.

        Format::

            [System Inject] Relevant skills loaded:

            📋 **Skill: {name}** (id: {rendered_id}, match score: {score:.2f})
            ────────────────────────────
            {full_markdown_content}

            📋 **Other available skills** (low match):
            • {name2} ({id2}, score: {score2:.2f}) — {description2}

            Use `skill_search` tool to find more skills.

        Each skill's id is rendered inline alongside the
        name and score so the consuming agent can pass it directly
        into ``skill_feedback(skill_id=...)`` /
        ``skill_fix(skill_id=...)`` /
        ``skill_view(skill_id=...)`` without paying for an extra
        ``skill_search`` round-trip just to resolve the name back to
        its id. The id is the FULL stored uuid4 for a DB skill and the
        ``pf:<ns>:<name>`` ADDRESS for a project-file skill — in both
        cases an id ``skill_view`` accepts VERBATIM (the file skill's
        ``pf-<sha16>`` pseudo-id is the INTERNAL key and is refused).
        Low-match candidates get the same ``id`` exposure
        so they remain one tool-call away if the agent decides to
        promote a low-match skill.

        Notes:

        * When ``injected`` is empty (only ``low_match`` matches),
          the heading is still emitted so the reader knows the
          section is "available skills" not "nothing found".
          The block lists the low-match candidates directly.
        * When ``low_match`` is empty, the
          "Other available skills" section is omitted entirely
          — don't render an empty header.
        * The separator line is the unicode box-drawing char
          ``─`` (``U+2500``) repeated 30 times — matches the
          spec exactly. This is NOT an em-dash or hyphen-minus.
        * The closing "Use ``skill_search`` tool..." line is
          always emitted, even when both lists are empty (the
          service never reaches here for both-empty, but the
          formatter is defensive).
        * Skill IDs are read via ``getattr(skill, "id", None)``
          so missing-id fixtures (test mocks) don't crash the
          formatter — the ``(id: …)`` segment is omitted when
          the id is falsy.
        * When an injected item carries a non-empty
          ``preflight_block`` (P3-WP2 wiring fix), the block is
          rendered BEFORE the skill body so the agent sees the
          capability gate as the first thing in that skill's
          section. The block is clearly-marked (``[Capability
          Pre-flight: …]``) and ends with a ``REQUIRED ACTION``
          line so the agent can identify it without parsing.
        * THE SERVE/RENDER BOUNDARY (fail-closed + tripwire). A
          candidate that is NOT servable (deactivated, or carrying a
          non-serving status) is never rendered: the formatter bumps
          ``skill_injection_deactivated_served_total`` — the tripwire
          — and skips the body. In a healthy tree the upstream
          serving paths drop such a candidate first, so the tripwire
          stays at 0; a non-zero value means an upstream filter
          regressed. A duck-typed candidate with NO ``is_active``
          attribute (a file-backed project skill) is servable and is
          rendered unchanged.

        Args:
            results: Dict with ``injected`` and ``low_match``
                lists. See :meth:`SkillSearchService.search` for
                per-item shape. Injected items MAY carry a
                ``preflight_block`` key (string) added by
                :meth:`_capability_preflight_block` — when truthy,
                the formatter prepends it to the skill body.

        Returns:
            The formatted injection text.
        """
        injected = results.get("injected") or []
        low_match = results.get("low_match") or []

        lines: list[str] = []
        lines.append("[System Inject] Relevant skills loaded:")
        lines.append("")

        # Top-tier skills — full markdown body for each.
        for item in injected:
            if not isinstance(item, dict):
                continue
            skill = item.get("skill")
            if skill is None:
                continue
            # ── THE SERVE/RENDER BOUNDARY (the tripwire) ──────────
            # This is the ONE choke point where a skill body becomes
            # text the agent reads. Every upstream serving path
            # (the auto-search filter, the explicit ``<meta>`` path,
            # the low-match advertiser) drops a non-servable candidate
            # BEFORE it gets here, so the check below must never fire
            # in a healthy tree: when it fires, an upstream filter
            # regressed.
            #
            # The counter (``skill_injection_deactivated_served_total``)
            # is bumped at the moment the body WOULD have been served;
            # the body itself is then REFUSED (fail-closed) — a retired
            # body is never delivered, and the regression is loud.
            if not is_servable_skill(skill):
                logger.warning(
                    "[SkillInjection] TRIPWIRE — a non-servable body reached "
                    "the render boundary and was refused: id=%s name=%s "
                    "is_active=%s status=%s",
                    getattr(skill, "id", None),
                    getattr(skill, "name", None),
                    getattr(skill, "is_active", None),
                    getattr(skill, "status", None),
                )
                record_deactivated_served(
                    skill_id=getattr(skill, "id", None),
                    skill_name=getattr(skill, "name", None),
                    reason="render_boundary",
                )
                continue
            name = getattr(skill, "name", "") or "(unnamed)"
            score = item.get("score", 0.0)
            try:
                score_val = float(score)
            except (TypeError, ValueError):
                score_val = 0.0
            content = getattr(skill, "content", "") or ""
            skill_id = getattr(skill, "id", None)
            if _is_project_file_skill(skill):
                # wi-76d89e11: a file skill's ``id`` attribute is the
                # INTERNAL pseudo-id (``pf-<sha16>``) — no
                # id-consuming tool can route it. Render the ADDRESS
                # instead so the segment stays verbatim-consumable.
                # DB rows carry neither an address nor the
                # ``project-file`` tag ⇒ their segment is unchanged.
                skill_id = getattr(skill, "address", None) or skill_id
            preflight_block = item.get("preflight_block") or ""
            # Inline the skill ID next to the name + score so the
            # consuming agent has every signal it needs to call
            # ``skill_feedback`` / ``skill_fix`` / ``skill_view``
            # in ONE tool call — doesn't have to resolve the
            # name→UUID via ``skill_search``. When the id is
            # missing (test fixtures, legacy rows), the segment is
            # omitted entirely so the layout stays legible.
            if skill_id:
                lines.append(
                    f"📋 **Skill: {name}** "
                    f"(id: {skill_id}, match score: {score_val:.2f})"
                )
            else:
                lines.append(
                    f"📋 **Skill: {name}** (match score: {score_val:.2f})"
                )
            lines.append("─" * 30)
            # P3-WP2 wiring fix — capability pre-flight block. When
            # a skill's requirement returned ``missing`` /
            # ``unconfigured``, the block is prepended to the body
            # so the agent sees the escalation envelope BEFORE the
            # skill instructions (the skill's first-line directive
            # is the capability_check call, which would otherwise
            # be the first thing the agent reads; the block makes
            # the gate state explicit and unambiguous).
            if preflight_block:
                lines.append(preflight_block)
            lines.append(content)
            lines.append("")

        # Low-match section — only render when we actually have
        # candidates to show. The spec is explicit: "If no
        # low_match items, skip that section entirely".
        if low_match:
            lines.append("📋 **Other available skills** (low match):")
            for item in low_match:
                if not isinstance(item, dict):
                    continue
                name = item.get("name") or "(unnamed)"
                score = item.get("score", 0.0)
                try:
                    score_val = float(score)
                except (TypeError, ValueError):
                    score_val = 0.0
                description = item.get("description") or ""
                # Surface the low-match skill's id too so a
                # promotion decision emits ``skill_view`` /
                # ``skill_feedback`` with the id in one call rather
                # than re-running ``skill_search`` just to look it
                # up. ``item.get("id")`` matches the dict shape
                # used by the search service for low-match rows;
                # missing or falsy → omit gracefully.
                item_id = item.get("id")
                if item_id:
                    lines.append(
                        f"• {name} ({item_id}, score: {score_val:.2f})"
                        f" — {description}"
                    )
                else:
                    lines.append(
                        f"• {name} ({score_val:.2f}) — {description}"
                    )
            lines.append("")

        # Closing hint — always present so the agent knows it
        # can expand the search with the dedicated tool.
        lines.append("Use `skill_search` tool to find more skills.")

        return "\n".join(lines)
