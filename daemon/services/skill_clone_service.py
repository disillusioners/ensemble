"""Clone-on-miss service: bridges Skill Bank → Skills Evolution.

Phase 4 of the Skill Evolution System (see
``.agents/shared/planning/tester-skill-evolution/phase4-plan.md``).

When a skill is requested but doesn't exist in the project-scoped
``skills`` table, this service clones the template from
``skill_bank`` into ``skills`` with ``lineage_origin='bank_clone'``
and ``source_skill_bank_id`` set to the template's ID.

The ``auto_load`` flag propagates from the bank template to the
cloned skill — NOT hardcoded. This is the C2 fix called out in
the Phase 4 plan: the source-of-truth is the template, which in
turn was seeded from ``skill-set.yaml`` (legacy ``.md``) by the Phase 3 seeding
pipeline.

Embedding computation (W3) — design note
----------------------------------------

The Phase 4 plan referenced an ``embedding_service.refresh_embeddings_sync()``
method that does NOT exist on :class:`SkillEmbeddingService`.
That service only exposes an async ``update_skill_embeddings()``,
which is LLM-bound (it asks the chat model to generate 3-10
trigger queries, then embeds each).

The clone service therefore **does not** compute embeddings
synchronously. Cloned skills remain BM25-searchable immediately
after clone — Stage 1 of the search pipeline (:class:`SkillSearchService`)
runs on the raw ``name + description + content`` text and does
NOT require cached embeddings. Stage 2 (cosine re-rank) and
Stage 3 (LLM re-rank) gracefully degrade to "BM25-only" when
``skill_embeddings`` rows are missing — the search pipeline's
own contract.

The ``embedding_service`` constructor parameter is retained so
the architecture stays forward-compatible: a future commit can
add a sync ``refresh_embeddings_sync()`` and wire it here
without touching call sites. For now it is unused by design.

Async / sync surface
--------------------

* **Sync methods** — used by the synchronous prompt-loader path
  (auto-load delivery via ``_build_auto_load_block`` inside
  ``assemble_context_messages``) and by ad-hoc CLI / migration
  scripts. Operate directly on the (synchronous) repositories.
* **Async methods** — thin ``asyncio.to_thread`` wrappers around
  their ``_sync`` counterparts. Used by the async injection
  pipeline (``instance_messaging.py``) so a blocking DB round
  trip doesn't stall the event loop.

Repositories are synchronous; that's the existing Phase 1
contract. Wrapping them in ``to_thread`` is the project's
standard pattern.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy.exc import IntegrityError

from ..repositories.skill.repository import ActiveSkillConflictError

from ..repositories.skill.repository import is_servable_skill
from .skill_head_selection import (
    ACTION_REFUSE,
    HeadResolution,
    resolve_for_serving,
    resolution_envelope,
)
from .skill_injection_metrics import record_deactivated_refused

if TYPE_CHECKING:
    from ..repositories.skill.models import Skill, SkillBankItem
    from ..repositories.skill.repository import SkillRepository
    from ..repositories.skill.skill_bank_repository import SkillBankRepository

logger = logging.getLogger(__name__)


# Lineage origin tag written onto every skill cloned from the
# bank. Distinct from ``'imported'`` (raw import) and
# ``'evolved'`` (mutation pipeline descendants) so analytics can
# distinguish bank-clones from manual imports from evolutions.
_LINEAGE_ORIGIN_BANK_CLONE: str = "bank_clone"

# Default status stamped onto freshly-cloned skills. Mirrors the
# repository default but written explicitly here so the clone
# path doesn't depend on repository-level default changes.
_DEFAULT_CLONE_STATUS: str = "active"


#: The refusal token for "the row carrying this name is NOT servable
#: and no servable sibling exists".  It is the SAME token the
#: ``record_deactivated_refused`` count carries, so the operator log
#: and the counter can never disagree.
REASON_CLONE_ON_MISS_NON_SERVABLE: str = "clone_on_miss_non_servable"

#: The fallback token for a refusal whose TYPED reason was not
#: reported (a clone service that predates
#: :meth:`SkillCloneService.clone_on_miss_sync_with_refusal`).  It
#: names the SITE, never a cause it cannot prove — and it is NEVER
#: ``SKILL_STALE_DESTRUCTIVE_HEAD``: that token belongs to the GUARD
#: half, which returns an ENVELOPE and therefore can never reach the
#: clone path's refusal branch at all.
REASON_CLONE_REFUSED_UNREPORTED: str = "clone_on_miss_refused"


@dataclass(frozen=True)
class SkillCloneRefusal:
    """WHY the clone path delivered NOTHING — the typed token + the cause.

    A value object, not an exception: the clone path NEVER raises on a
    refusal (it delivers nothing and reports the reason), so the
    reason has to be CARRIED OUT to the caller.

    Attributes:
        reason: The stable token a caller / a counter matches on.  It
            is the SAME token the matching counter recorded:
            ``destructive_head_unavailable`` /
            ``destructive_head_scope_isolation_break`` for a resolver
            refusal (the S1 ``record_refused`` count), or
            ``clone_on_miss_non_servable`` for a non-servable row with
            no servable sibling (the
            ``record_deactivated_refused`` count).
        detail: The human-readable cause — the refusal's own envelope
            for a resolver refusal, the row's lifecycle state for a
            non-servable row.  It NEVER calls the body "stale": on
            these paths the body is not stale, it is either refused by
            the head selection or not servable at all.
    """

    reason: str
    detail: str


def _refusal_from_resolution(resolution: HeadResolution) -> SkillCloneRefusal:
    """The typed refusal a REFUSING resolution carries.

    The resolver's own token (``resolution.refusal.reason``) is the
    stable one — it is exactly what the S1 ``record_refused`` count
    recorded — and the resolver's own detail is the cause.  The
    fallbacks exist only so a malformed resolution still yields a
    truthful (and never fabricated) token.
    """
    refusal = getattr(resolution, "refusal", None)
    reason = (
        getattr(refusal, "reason", "")
        or getattr(resolution, "reason", "")
        or REASON_CLONE_REFUSED_UNREPORTED
    )
    detail = (
        getattr(refusal, "detail", "")
        or (resolution_envelope(resolution) or "")
        or reason
    )
    return SkillCloneRefusal(reason=reason, detail=detail)


class SkillCloneService:
    """Bridges ``skill_bank`` templates to project-scoped skills.

    Provides both sync and async methods.

    * Sync methods — for the prompt loader / instance lifecycle
      context (the synchronous call chain that builds system
      prompts before the agent runs).
    * Async methods — for the async injection pipeline; wrap the
      sync methods in ``asyncio.to_thread`` so a blocking DB
      round trip doesn't stall the event loop.

    Repositories are synchronous (Phase 1 contract); the async
    wrappers bridge the gap.

    Attributes:
        _skill_repo: :class:`SkillRepository` — read / write
            the project-scoped ``skills`` table.
        _skill_bank_repo: :class:`SkillBankRepository` — read
            the ``skill_bank`` table for templates.
        _embedding_service: Reserved for future use. NOT
            invoked by the current sync clone path — see the
            module-level docstring's "Embedding computation"
            section for why.
        _ab_test_repo: The ``SkillABTestRepository`` — OPTIONAL
            (``None`` by default).  It enables the P5 open-A/B belt
            in the shared head election; ``None`` means the belt is
            SKIPPED (never fabricated).
    """

    def __init__(
        self,
        skill_repo: SkillRepository,
        skill_bank_repo: SkillBankRepository,
        embedding_service: Optional[Any] = None,  # SkillEmbeddingService (reserved)
        *,
        ab_test_repo: Any = None,
    ) -> None:
        """Store the repositories and the reserved embedding service.

        Args:
            skill_repo: :class:`SkillRepository` instance bound
                to the project's SQLAlchemy engine.
            skill_bank_repo: :class:`SkillBankRepository`
                instance bound to the same engine.
            embedding_service: Reserved for future use. The
                Phase 4 plan called for sync embedding
                generation via this object, but the existing
                :class:`SkillEmbeddingService` only exposes an
                async, LLM-bound ``update_skill_embeddings()``.
                Embeddings are therefore NOT computed during
                sync clone — see the module-level docstring's
                "Embedding computation" section for the design
                rationale and the BM25-only fallback contract.
            ab_test_repo: The ``SkillABTestRepository`` — OPTIONAL
                (default ``None``).  It enables the P5 open-A/B belt
                in the SHARED head election (F1): the belt needs BOTH
                repositories, so ``None`` means the belt is SKIPPED —
                the pre-F1 behaviour, byte-for-byte.  Every existing
                construction site and every test double keeps working
                unchanged; the production wiring (the manager) is the
                one place that hands the repository over.
        """
        self._skill_repo = skill_repo
        self._skill_bank_repo = skill_bank_repo
        self._embedding_service = embedding_service
        self._ab_test_repo = ab_test_repo

    # ================================================================
    # SYNC METHODS (prompt loader / instance lifecycle)
    # ================================================================

    # Reserved for future single-skill lookups
    def clone_on_miss_sync(
        self,
        name: str,
        agent_id: str,
        project_id: str,
    ) -> Optional[Skill]:
        """Sync clone-on-miss: existing → refresh+return; miss → clone.

        THE THIN HALF.  The resolution itself lives in
        :meth:`clone_on_miss_sync_with_refusal` — this method keeps
        its exact signature and return type (the async wrapper at
        :meth:`clone_on_miss_async` is the other caller) and simply
        drops the refusal half of the answer.

        Lookup order:

        1. ``skills`` table at ``(project_id, name, generation=0)``
           — if present AND SERVABLE, refresh its content from the
           bank template (when one exists and content differs) and
           return it. The refresh propagates include-merged bank
           updates, template-version bumps, and any other bank-side
           edits into already-cloned project skills without requiring
           a daemon restart + new instance spawn cycle.
        2. ``skills`` table at ``(project_id, name)`` — any
           generation — when the ``generation=0`` row is NOT
           servable (deactivated / retired). The freshest SERVABLE
           sibling is returned: the caller asked for the skill by
           NAME, so it gets the LIVE body, not a retired one.
        3. ``skill_bank`` table at ``(name, agent_id)`` (with
           cross-agent fallback) — if present, clone into the
           project scope.
        4. Otherwise return ``None`` — the template isn't in the
           bank either, so the caller (prompt loader / search)
           simply has nothing to inject for this name.

        THE SERVABLE PREDICATE (watch #16 root)
        -----------------------------------------

        ``get_by_name`` is LIFECYCLE-BLIND: it returns the
        ``generation=0`` row whatever its state, so a RETIRED row
        (deactivated by an A/B resolution or by the E4
        deactivation lane) used to be handed straight to the caller
        and rendered to an agent. This service therefore never
        RETURNS a non-servable row:

        * a servable ``generation=0`` row → returned (unchanged);
        * a non-servable ``generation=0`` row → the freshest servable
          sibling of the same name is returned instead;
        * no servable row at all → ``None``. The row is NOT
          re-cloned: cloning the bank template over a retired row
          would RESURRECT a skill the project retired, which is a
          far bigger change than the hazard this closes.

        Args:
            name: Skill name (the lookup key in both tables).
            agent_id: Agent ID (used to disambiguate the
                template lookup — multiple agents can own
                templates with the same name).
            project_id: Owning project for the cloned skill.
                Must be a non-None, non-empty string.

        Returns:
            The existing (refreshed) or newly-cloned :class:`Skill`
            row, or ``None`` when no template exists in the bank or
            every row carrying the name is non-servable.
        """
        skill, _refusal = self.clone_on_miss_sync_with_refusal(
            name, agent_id, project_id
        )
        return skill

    def clone_on_miss_sync_with_refusal(
        self,
        name: str,
        agent_id: str,
        project_id: str,
    ) -> tuple[Optional[Skill], Optional[SkillCloneRefusal]]:
        """THE RESOLUTION AND THE REFUSAL — the reason delivered NOTHING.

        THE SAME RESOLUTION AS :meth:`clone_on_miss_sync`, PLUS THE
        TYPED REASON it refused (when it refused).  The refusal is a
        VALUE (:class:`SkillCloneRefusal`), never an exception: the
        clone path never raises on a refusal, it delivers nothing and
        says why.

        WHY THE REASON IS CARRIED OUT
        -----------------------------
        ``None`` alone cannot say WHY nothing was delivered.  There
        are TWO distinct refusals on this path and they are NOT the
        same event:

        * the HEAD-PREFERRED selection (S1) REFUSED the delivery —
          the resolver's own typed token
          (``destructive_head_unavailable`` /
          ``destructive_head_scope_isolation_break``), which is
          exactly what the S1 ``record_refused`` count recorded;
        * the resolved row is NOT servable and no servable sibling
          exists — the token ``clone_on_miss_non_servable``, exactly
          what the ``record_deactivated_refused`` count recorded.

        The caller (the injection service) logs the token it is
        handed, so the operator log and the counters can never
        disagree — and neither of them is the GUARD half's
        ``SKILL_STALE_DESTRUCTIVE_HEAD`` (that token belongs to a
        DIFFERENT seam, which returns an envelope instead of
        ``None`` and therefore can never reach this path).

        Args:
            name: Skill name (the lookup key in both tables).
            agent_id: Agent ID (used to disambiguate the bank
                template lookup).
            project_id: Owning project for the cloned skill.

        Returns:
            ``(row, refusal)`` — the row to deliver (``None`` when
            nothing was delivered) and the typed refusal (``None``
            when nothing was refused, e.g. a plain miss).
        """
        # Step 1: check if skill already exists in project scope.
        existing = self._skill_repo.get_by_name(
            project_id=project_id,
            name=name,
            generation=0,
        )

        # Step 2: find template in skill_bank. First an exact
        # ``(name, agent_id)`` lookup — the agent_id is the OWNING
        # agent of the template. When this misses it usually means
        # the skill was requested by a dispatcher that is NOT the
        # template owner (e.g. tester dispatches load_skill="unit-test"
        # to a worker; the worker's agent_id is "worker" but
        # "unit-test" is owned by "tester"). Skill names are
        # conventionally unique across the bank, so a name-only
        # fallback resolves the template the dispatcher intended.
        template = self._skill_bank_repo.get_by_name_and_agent(
            name, agent_id
        )
        if template is None:
            template = self._skill_bank_repo.get_by_name_any_agent(name)

        if existing is not None:
            if is_servable_skill(existing):
                # Refresh path — propagate bank updates (include
                # resolution, version bumps, manual edits) into the
                # already-cloned project skill. No-op when content is
                # already in sync (the common case). Skipped for
                # non-bank-clone lineages (evolved / imported skills
                # have their own content lifecycle).
                if template is not None:
                    existing = self._refresh_from_template_sync(
                        existing, template
                    )
                # S1 — the HEAD-PREFERRED selection.  This is the row
                # the explicit path would deliver (the ``generation=0``
                # clone); when it is BEHIND the ACTIVE head of the same
                # name, the head is delivered instead.  ONE resolver
                # (``daemon/services/skill_head_selection.py``), THREE
                # serving call sites.
                return self._head_preferred_row(name, project_id, existing)
            # NOT servable — never hand a retired row to the caller.
            #
            # COUNT OWNERSHIP: this site OWNS the refusal count for the
            # LIVE explicit path (``manager.py:3012`` wires this service
            # into the injection service, so ``clone_on_miss_sync`` is
            # where the retired row is actually met). The injection
            # service's own gate never sees a retired row on this
            # path — it only sees the row the clone service RETURNED
            # (a servable sibling, or ``None``) — so there is exactly
            # ONE count per event. Reason tokens:
            # ``clone_on_miss_non_servable`` = the retired row was
            # refused outright; ``sibling_substituted`` = a servable
            # sibling took its place.
            replacement = self._servable_sibling_sync(project_id, name)
            if replacement is not None:
                logger.info(
                    "[SkillClone] name=%s resolved to a NON-SERVABLE row "
                    "(id=%s is_active=%s status=%s) — serving the servable "
                    "sibling id=%s instead",
                    name,
                    getattr(existing, "id", None),
                    getattr(existing, "is_active", None),
                    getattr(existing, "status", None),
                    getattr(replacement, "id", None),
                )
                record_deactivated_refused(
                    skill_id=getattr(existing, "id", None),
                    skill_name=name,
                    reason="sibling_substituted",
                )
                # The template refresh is NOT applied here on purpose:
                # it belongs to the canonical ``generation=0`` clone
                # (the row the bank template seeds), and a servable
                # sibling is by construction a LATER row — an evolved
                # body whose content must never be overwritten from the
                # bank template.
                # S1 — the SAME head-preferred selection as the servable
                # branch above: when the sibling is BEHIND the ACTIVE
                # head, the head is delivered instead.
                return self._head_preferred_row(name, project_id, replacement)
            logger.warning(
                "[SkillClone] name=%s resolves to a NON-SERVABLE row "
                "(id=%s is_active=%s status=%s) and no servable sibling "
                "exists — refusing to serve it (and NOT re-cloning: "
                "cloning over a retired row would resurrect it)",
                name,
                getattr(existing, "id", None),
                getattr(existing, "is_active", None),
                getattr(existing, "status", None),
            )
            record_deactivated_refused(
                skill_id=getattr(existing, "id", None),
                skill_name=name,
                reason=REASON_CLONE_ON_MISS_NON_SERVABLE,
            )
            # THE TYPED REFUSAL — the SAME token the count above
            # recorded, and a cause that matches it: the row is NOT
            # servable and there is no servable sibling.  The body is
            # NOT stale — it is simply not servable, and nothing was
            # served in its place.
            return (
                None,
                SkillCloneRefusal(
                    reason=REASON_CLONE_ON_MISS_NON_SERVABLE,
                    detail=(
                        "the row carrying this name is not servable "
                        f"(id={getattr(existing, 'id', None)} "
                        f"is_active={getattr(existing, 'is_active', None)} "
                        f"status={getattr(existing, 'status', None)}) and no "
                        "servable sibling exists — nothing was served"
                    ),
                ),
            )

        if template is None:
            logger.debug(
                f"No skill template for clone: name={name}, "
                f"agent={agent_id}"
            )
            # NOT a refusal — the name simply does not exist anywhere.
            return (None, None)

        # Step 3: clone — auto_load comes from the template, NOT
        # from a hardcoded value (C2 fix).
        return (self._clone_template_sync(template, project_id), None)

    def _head_preferred_row(
        self,
        name: str,
        project_id: str,
        served: Optional[Skill],
    ) -> tuple[Optional[Skill], Optional[SkillCloneRefusal]]:
        """The row to DELIVER: the ACTIVE HEAD when the served row is behind it.

        THE S1 SELECTION (P1 of the three serving call sites).  This
        method is the ADAPTER — it owns no selection logic: the ONE
        resolver (:func:`daemon.services.skill_head_selection.
        resolve_for_serving`) owns the algorithm, the class registry
        and the typed refusals.

        * the resolver says ``SERVE_HEAD`` -> the head is delivered;
        * the resolver REFUSES (a typed refusal) -> ``None`` is
          delivered (the caller serves nothing), the envelope is
          logged, and the TYPED REFUSAL is carried out to the caller;
        * anything else -> the row the caller had is delivered
          unchanged.

        THE REFUSAL IS CARRIED OUT (not swallowed): the caller has to
        be able to say WHICH token the refusal carried — the same one
        the S1 ``record_refused`` count recorded — instead of
        inventing one.

        The resolver NEVER raises out of a serving path: this adapter
        also wraps it, so a fault in the selection layer degrades to
        "serve what we had" rather than breaking the prompt load.

        THE P5 BELT IS THREADED HERE (F1): ``self._ab_test_repo`` is
        handed to the resolver so the resolver's half of the SHARED
        head election applies the same open-A/B belt the guard half
        applies.  ``None`` (the default) means the belt is SKIPPED —
        the pre-F1 behaviour, never a fabricated repository.
        """
        try:
            resolution = resolve_for_serving(
                name,
                project_id,
                self._skill_repo,
                served=served,
                ab_test_repo=self._ab_test_repo,
            )
        except Exception as e:  # noqa: BLE001 — the seam degrades
            logger.warning(
                "[SkillClone] the head-preferred selection for '%s' "
                "failed (%s) — serving the row we had (fail-soft).",
                name,
                e,
            )
            return (served, None)
        if resolution is None:
            return (served, None)
        if resolution.action == ACTION_REFUSE:
            logger.warning(
                "[SkillClone] REFUSING to deliver '%s': %s",
                name,
                resolution_envelope(resolution) or "-",
            )
            # THE TYPED REFUSAL, carried out to the caller: the
            # resolver's own token and cause — never a token invented
            # here, and NEVER the guard half's
            # ``SKILL_STALE_DESTRUCTIVE_HEAD`` (a different seam).
            return (None, _refusal_from_resolution(resolution))
        if resolution.row is not None:
            return (resolution.row, None)
        return (served, None)

    def _servable_sibling_sync(
        self,
        project_id: str,
        name: str,
    ) -> Optional[Skill]:
        """The freshest SERVABLE row for ``name`` — ``None`` when there is none.

        The name-resolution companion of
        :func:`daemon.repositories.skill.repository.is_servable_skill`:
        when the ``generation=0`` row of a name is retired, the LIVE
        body of that name (a newer generation) is served instead.

        Duck-typed on the repository method: a repository that does
        not expose ``list_by_name`` (an older/duck-typed double)
        yields ``None`` — "unknown", which the caller treats as "no
        servable sibling".
        """
        lister = getattr(self._skill_repo, "list_by_name", None)
        if not callable(lister):
            return None
        try:
            rows = lister(project_id, name) or []
            rows = list(rows)
        except Exception as e:  # noqa: BLE001 — never break the caller
            logger.warning(
                "[SkillClone] sibling lookup failed for name=%s (%s).",
                name,
                e,
            )
            return None
        for row in rows:
            if is_servable_skill(row):
                return row
        return None

    def ensure_auto_load_skills_sync(
        self,
        agent_id: str,
        project_id: str,
    ) -> list[Skill]:
        """Sync: ensure all ``auto_load=True`` skills exist for the agent.

        Queries ``skill_bank`` for ``auto_load=True`` templates
        belonging to ``agent_id``, then for each one either
        returns the existing project-scoped row (idempotent
        contract) or clones it via :meth:`_clone_template_sync`.

        This is the Phase 5 hook point for the prompt loader:
        before every system-prompt build, the loader calls this
        to materialize the foundational skill set into project
        scope. On-demand (``auto_load=False``) templates are
        intentionally excluded — they land in a project only
        when explicitly requested.

        Args:
            agent_id: Agent ID whose auto-load templates should
                be materialized.
            project_id: Owning project for the cloned skills.

        Returns:
            List of :class:`Skill` instances — either existing
            or freshly-cloned. Order matches the bank-repo
            query order. May be empty when no ``auto_load=True``
            templates exist for the agent.
        """
        templates = self._skill_bank_repo.get_auto_load_by_agent(agent_id)
        # ``count_refusals=True`` — this path SERVES: the rows it
        # returns are rendered into the ``[SYSTEM CONTEXT: Auto-Load
        # Skills]`` block, so a retired row it refuses is a real
        # refusal and must be counted.
        return self._clone_missing_templates_sync(
            templates, project_id, count_refusals=True
        )

    def ensure_all_skills_sync(
        self,
        agent_id: str,
        project_id: str,
    ) -> list[Skill]:
        """Sync: ensure ALL skills (auto_load + on-demand) exist for the agent.

        Used by the injection pipeline (see ``instance_messaging.py``)
        to guarantee every agent skill is materialized in project
        scope BEFORE the BM25 search runs. Cloning is idempotent
        — existing rows are returned, not re-cloned.

        Trade-off vs :meth:`ensure_auto_load_skills_sync`: this
        may clone a larger batch on the first call (including
        on-demand skills that may never be selected in the
        current task). The injection path prefers correctness
        over sparseness — better to have every skill visible to
        BM25 than to discover a missing template only after a
        search miss.

        Args:
            agent_id: Agent ID whose templates should be
                materialized.
            project_id: Owning project for the cloned skills.

        Returns:
            List of :class:`Skill` instances — either existing
            or freshly-cloned. Order matches the bank-repo
            query order.
        """
        templates = self._skill_bank_repo.list_by_agent(agent_id)
        # ``count_refusals=False`` — this path MATERIALIZES (the rows
        # it returns are discarded by the caller; the search reads the
        # ``skills`` table directly). Nothing is SERVED here, and this
        # call runs on every message — counting here would inflate the
        # refusal counter with a non-event per message.
        return self._clone_missing_templates_sync(
            templates, project_id, count_refusals=False
        )

    def _clone_missing_templates_sync(
        self,
        templates: list[SkillBankItem],
        project_id: str,
        count_refusals: bool = True,
    ) -> list[Skill]:
        """Clone or refresh templates into project-scoped skills.

        For each template:

        * Existing SERVABLE project skill →
          :meth:`_refresh_from_template_sync` propagates bank-side
          updates (include resolution, version bumps) into the
          already-cloned row. No-op when content already matches.
        * Existing NON-SERVABLE project skill (retired: deactivated,
          or carrying a non-serving status) → the freshest SERVABLE
          sibling of the same name is served instead. When there is
          no servable sibling the template is SKIPPED: a retired row
          is never served, and the template is NOT re-cloned (that
          would resurrect a skill the project retired).
        * Missing project skill → clone via
          :meth:`_clone_template_sync`.

        Order of the returned list matches the input template order.

        Args:
            templates: Bank templates to materialize into project
                scope (already filtered by the caller — e.g.
                auto-load only, or all).
            project_id: Owning project for the cloned skills.
            count_refusals: Count a retired row's refusal in
                ``skill_injection_deactivated_refused_total``. ``True``
                on a SERVING path (the auto-load block renders the
                returned rows); ``False`` on a MATERIALIZATION-only
                path (``ensure_all_skills_sync`` — its rows are
                discarded and the call runs per message, so counting
                there would inflate the counter with non-events).

        Returns:
            List of :class:`Skill` instances — either existing
            (possibly refreshed) or freshly-cloned.
        """
        results: list[Skill] = []

        for template in templates:
            # Look up existing first.
            existing = self._skill_repo.get_by_name(
                project_id=project_id,
                name=template.name,
                generation=0,
            )
            if existing is not None:
                if not is_servable_skill(existing):
                    # NOT servable — never serve a retired body.
                    replacement = self._servable_sibling_sync(
                        project_id, template.name
                    )
                    if replacement is not None:
                        logger.info(
                            "[SkillClone] auto-load name=%s resolved to a "
                            "NON-SERVABLE row (id=%s is_active=%s status=%s) "
                            "— serving the servable sibling id=%s instead",
                            template.name,
                            getattr(existing, "id", None),
                            getattr(existing, "is_active", None),
                            getattr(existing, "status", None),
                            getattr(replacement, "id", None),
                        )
                        if count_refusals:
                            record_deactivated_refused(
                                skill_id=getattr(existing, "id", None),
                                skill_name=template.name,
                                reason="sibling_substituted",
                            )
                        results.append(replacement)
                        continue
                    logger.warning(
                        "[SkillClone] auto-load name=%s resolves to a "
                        "NON-SERVABLE row (id=%s is_active=%s status=%s) and "
                        "no servable sibling exists — skipping the template "
                        "(not re-cloning: that would resurrect a retired row)",
                        template.name,
                        getattr(existing, "id", None),
                        getattr(existing, "is_active", None),
                        getattr(existing, "status", None),
                    )
                    if count_refusals:
                        record_deactivated_refused(
                            skill_id=getattr(existing, "id", None),
                            skill_name=template.name,
                            reason="auto_load_non_servable_skipped",
                        )
                    continue
                # Refresh path — propagate bank updates into the
                # already-cloned project skill. Returns the
                # (possibly updated) row; no-op when content is
                # already in sync.
                refreshed = self._refresh_from_template_sync(
                    existing, template
                )
                results.append(refreshed)
                continue

            cloned = self._clone_template_sync(template, project_id)
            if cloned is not None:
                results.append(cloned)

        return results

    def _refresh_from_template_sync(
        self,
        skill: Skill,
        template: SkillBankItem,
    ) -> Skill:
        """Refresh a project skill's content from its bank template.

        Propagates bank-side updates (include resolution, version
        bumps, manual edits) into already-cloned project skills.
        This is the propagation path for the seed-time include
        feature: when ``skill-set.yaml`` is re-seeded with new
        ``include:`` directives, the bank's ``content`` is
        re-rendered, and this method carries the new content into
        every project that already cloned the skill — without
        requiring a daemon restart + fresh instance spawn.

        Refresh scope: only template-derived fields are touched
        (``content``, ``description``, ``category``, ``auto_load``).
        Metrics counters (``total_selections``, ``total_applied``,
        ``total_completions``, ``total_fallbacks``,
        ``consecutive_failures``), status, lineage, generation,
        and A/B test group are preserved — they belong to the
        project-scoped skill's own lifecycle, not the template.

        Lineage guard: only ``bank_clone`` skills are refreshable.
        ``evolved`` and ``imported`` lineages have their own content
        lifecycle (the skill-keeper agent may have evolved them, or
        a user may have imported a custom body) — overwriting them
        would silently destroy that work.

        The refresh is a no-op when content + description + category
        + auto_load all already match the template (the common case
        on every lookup after the first refresh). This keeps the
        per-lookup cost at one DB read (the bank fetch the caller
        already did) plus one DB write only when content actually
        changed.

        Args:
            skill: The existing project-scoped skill row.
            template: The bank template to refresh from.

        Returns:
            The refreshed :class:`Skill` (re-fetched from the DB
            after the update so the caller sees the new state).
            When the lineage guard rejects the refresh, the
            original ``skill`` is returned unchanged.
        """
        # Lineage guard — only bank-cloned skills are refreshable.
        # Evolved/imported skills have their own content lifecycle.
        if getattr(skill, "lineage_origin", "") != _LINEAGE_ORIGIN_BANK_CLONE:
            return skill

        # Common-case short-circuit — skip the write when nothing
        # changed. ``content`` is the dominant signal; the others
        # are cheap to also check inline.
        if (
            getattr(skill, "content", None) == template.content
            and getattr(skill, "description", None) == template.description
            and getattr(skill, "category", None) == template.category
            and bool(getattr(skill, "auto_load", False))
            == bool(template.auto_load)
        ):
            return skill

        logger.info(
            f"Refreshing project skill from bank: "
            f"name={template.name}, "
            f"project={skill.project_id[:8] if skill.project_id else '?'}, "
            f"reason=content_changed"
        )
        updated = self._skill_repo.update(
            skill.id,
            content=template.content,
            description=template.description,
            category=template.category,
            auto_load=bool(template.auto_load),
        )
        # Fall back to the in-memory ``skill`` if the update lost
        # the row race (extremely rare — concurrent delete between
        # our get_by_name and update). The caller still gets a
        # usable object even if it's the pre-refresh state.
        return updated if updated is not None else skill

    def _clone_template_sync(
        self,
        template: SkillBankItem,
        project_id: str,
    ) -> Skill:
        """Clone a ``SkillBankItem`` into a project-scoped ``Skill``.

        ``auto_load`` is read from ``template.auto_load`` — NOT
        hardcoded (C2 fix; the source-of-truth is the bank
        template, which was seeded from ``skill-set.yaml`` (legacy ``.md``) by the
        Phase 3 pipeline).

        ``source_skill_bank_id`` is set to the template's ID
        so the cloned row links back to its origin. The
        ``source_skill_bank_id`` column is declared as a *soft*
        FK (no DB-level constraint) so this works regardless of
        whether the template row is later mutated or deleted.

        Embeddings are NOT computed here — sync clones stay
        BM25-searchable. See the module docstring's "Embedding
        computation" section for the design rationale.
        """
        try:
            cloned = self._skill_repo.create(
                name=template.name,
                description=template.description,
                content=template.content,
                project_id=project_id,
                category=template.category,
                lineage_origin=_LINEAGE_ORIGIN_BANK_CLONE,
                generation=0,
                status=_DEFAULT_CLONE_STATUS,
                is_active=True,
                # C2 fix: auto_load is propagated from the template,
                # NOT hardcoded. Phase 3 seeded this from
                # ``skill-set.yaml`` (legacy ``.md``) ``auto_load:`` field.
                auto_load=template.auto_load,
                source_skill_bank_id=template.id,
            )
            logger.info(
                f"Cloned skill from bank: name={template.name}, "
                f"project={project_id[:8]}..., auto_load={template.auto_load}, "
                f"source_skill_bank_id={template.id}"
            )
        except (IntegrityError, ActiveSkillConflictError):
            # Race loser or pre-existing active row of the same name
            # (Step 2 invariant) — re-query for the winning row and
            # return it; expected under concurrent spawns / evolution.
            logger.debug(
                f"Clone race/conflict lost for {template.name}, re-querying existing skill"
            )
            existing = self._skill_repo.get_by_name(
                project_id=project_id,
                name=template.name,
                generation=0,
            )
            if existing is None:
                # Not a race — re-raise so the caller sees the real error.
                raise
            return existing

        # Embeddings computed lazily by async path; sync clones
        # are BM25-searchable. SkillSearchService gracefully
        # degrades to BM25-only when embeddings are missing —
        # Stage 1 (BM25) does not require embeddings.
        return cloned

    # ================================================================
    # ASYNC METHODS (injection pipeline + lifecycle)
    # ================================================================

    async def ensure_all_skills_async(
        self,
        agent_id: str,
        project_id: str,
    ) -> list[Skill]:
        """Async wrapper for :meth:`ensure_all_skills_sync`.

        Used by the injection pipeline (``instance_messaging.py``)
        which runs in the async event loop. The underlying repo
        calls are synchronous so we hop to the worker pool via
        ``asyncio.to_thread``.

        Args:
            agent_id: Agent ID.
            project_id: Owning project.

        Returns:
            List of project-scoped :class:`Skill` rows
            (existing or freshly-cloned).
        """
        return await asyncio.to_thread(
            self.ensure_all_skills_sync, agent_id, project_id
        )

    async def clone_on_miss_async(
        self,
        name: str,
        agent_id: str,
        project_id: str,
    ) -> Optional[Skill]:
        """Async wrapper for :meth:`clone_on_miss_sync`.

        Args:
            name: Skill name.
            agent_id: Agent ID for the bank-template lookup.
            project_id: Owning project for the cloned row.

        Returns:
            The existing or newly-cloned :class:`Skill`, or
            ``None`` when no template exists.
        """
        return await asyncio.to_thread(
            self.clone_on_miss_sync, name, agent_id, project_id
        )

    async def ensure_auto_load_skills_async(
        self,
        agent_id: str,
        project_id: str,
    ) -> list[Skill]:
        """Async wrapper for :meth:`ensure_auto_load_skills_sync`.

        Provided so the Phase 5 prompt-loader hook can be called
        from an async context (e.g. a hook point inside an async
        lifecycle method) without forcing that hook to live in
        the sync prompt-build chain.

        Args:
            agent_id: Agent ID.
            project_id: Owning project.

        Returns:
            List of auto-load :class:`Skill` rows (existing or
            freshly-cloned).
        """
        return await asyncio.to_thread(
            self.ensure_auto_load_skills_sync, agent_id, project_id
        )
