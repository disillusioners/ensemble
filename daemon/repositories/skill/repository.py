"""SQLModel-based repositories for the Skill Evolution System.

Six repositories, one per table defined in :mod:`.models`:

* :class:`SkillRepository` — CRUD on :class:`Skill` plus
  atomic counter increments and BM25 full-text search.
* :class:`SkillLineageRepository` — DAG queries
  (:meth:`~SkillLineageRepository.get_parents`,
  :meth:`~SkillLineageRepository.get_children`).
* :class:`SkillUsageRepository` — usage-event inserts and
  per-skill stats aggregation.
* :class:`SkillTriggerRepository` — CRUD on trigger rules.
* :class:`SkillEmbeddingRepository` — embedding cache CRUD and
  bulk project lookup.
* :class:`SkillABTestRepository` — A/B test lifecycle (create,
  increment counters, resolve).

Design highlights
----------------
* **Engine sharing.** Constructor takes a SQLAlchemy ``Engine``
  only — the shared engine is created once at the
  ``InstanceManager`` level (see
  :func:`daemon.repositories.factory.create_engine_from_config`)
  and passed to every repository to avoid DB lock contention.

* **Atomic counters.** :meth:`SkillRepository.increment_counter`
  and the two ``increment_*`` methods on
  :class:`SkillABTestRepository` use raw-SQL ``UPDATE col = col + 1``
  to avoid the read-modify-write race under concurrent workers.
  The column name is whitelisted (Python set lookup) to prevent
  SQL injection on the interpolated column identifier.

* **Sync calls.** All methods are synchronous; callers bridge to
  async via ``asyncio.to_thread`` (the project's standard pattern)
  or invoke from inside the worker thread pool.

* **Cross-driver JSON.** All JSON columns are typed via
  :class:`~daemon.repositories.infra.types.JSONBType` so the same
  schema works on both SQLite and PostgreSQL. Embeddings are
  stored as plain JSON arrays of floats (NOT BYTEA, NOT pickle,
  NOT numpy) — the project standard for JSON-shaped columns.

Size rationale (3224 lines): six repositories share one table module,
and the raw-SQL hot paths (atomic counters, BM25 full-text search,
bulk embedding lookup) live alongside the CRUD. The file has crossed
3,000 lines and is flagged for refactor under the file-size policy.
The separable seams are :class:`SkillABTestRepository` and the
raw-SQL counter helpers — both named refactor candidates. Splitting
per repository would scatter the shared engine/JSONB conventions;
keep together until those seams are extracted.

The S1 lane added the module-level SERVABLE predicate
(:func:`is_servable_skill` + :data:`SERVING_STATUSES`) and the
name-resolution read (:meth:`SkillRepository.list_by_name`) — both
column-semantics helpers that belong beside the column definitions,
not in a service.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import datetime, timezone
from math import log
from typing import Any, Optional

from sqlalchemy import case, func, text, update
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from .models import (
    Skill,
    SkillABTest,
    SkillEmbedding,
    SkillLineage,
    SkillTrigger,
    SkillUsageRecord,
)

logger = logging.getLogger(__name__)

import re as _re


def _skill_version_from_content(content: Any) -> str:
    """Derive a version string from a skill row's content front-matter.

    Looks for a ``version: X.Y.Z`` line among the first few lines of
    the content (YAML-ish front-matter style). Returns ``'unknown'``
    when no such line is present.
    """
    text = content if isinstance(content, str) else (str(content) if content is not None else "")
    for line in text.splitlines()[:20]:
        m = _re.match(r"^\s*version\s*:\s*(\S+)", line)
        if m:
            return m.group(1)
    return "unknown"

class ActiveSkillConflictError(ValueError):
    """Raised when an operation would leave more than one serving head
    (``status='active'`` + ``is_active=True``) for a single
    ``(name, project_id)`` family.

    Scoped per ``(name, project_id)``: different projects (and global
    vs. project rows) legitimately carry same-named rows (bank clones),
    so a conflict is only raised when the SAME project scope would end
    up with two active rows.

    ``status='ab_testing'`` arms are the bounded transition state and
    are intentionally tolerated (zero, one or two arms may carry
    ``is_active=True`` during a test); the invariant only constrains
    ``status='active'`` rows.

    ``conflicts`` carries the STRUCTURED list of the offending rows
    (``id`` / ``version`` / ``generation`` / ``status``) so a REST
    caller can answer 409 with the conflicting row ids instead of a
    flat string.
    """

    def __init__(
        self,
        message: str,
        conflicts: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        super().__init__(message)
        self.conflicts: list[dict[str, Any]] = list(conflicts or [])

    @property
    def conflict_ids(self) -> list[str]:
        """The ids of the conflicting rows (REST 409 payload)."""
        return [
            str(row.get("id"))
            for row in self.conflicts
            if row.get("id")
        ]


def _conflict_rows(
    rows: Any, role: Optional[str] = None
) -> list[dict[str, Any]]:
    """Describe conflicting rows for the refusal payload.

    Each entry carries ``id`` / ``version`` (parsed from the content
    front-matter) / ``generation`` / ``status`` — the identity triple
    an operator needs to pick the row to retire.

    ``role`` is an optional tag (``'winner'`` / ``'incumbent'``) added
    to every entry when the refusal involves BOTH sides of a promotion:
    the row being promoted and the row(s) already holding the head.
    Omitted when ``None``, so incumbent-only payloads stay unchanged.
    """
    described: list[dict[str, Any]] = []
    for row in rows or []:
        entry: dict[str, Any] = {
            "id": getattr(row, "id", None),
            "version": _skill_version_from_content(
                getattr(row, "content", "")
            ),
            "generation": getattr(row, "generation", None),
            "status": getattr(row, "status", None),
            "name": getattr(row, "name", None),
            "project_id": getattr(row, "project_id", None),
        }
        if role is not None:
            entry["role"] = role
        described.append(entry)
    return described


# Module-level ISO-timestamp helper, mirrors infra's
# ``_now_iso``. Model ``default_factory`` lambdas use the
# in-models module's ``_now_iso``; this one is for repository
# code paths (updates, atomic-counter increments need an
# explicit stamp).
def _now_iso() -> str:
    """Return current UTC time as ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def _empty_stats() -> dict[str, Any]:
    """Return the zeroed stats dict used by skill-usage aggregation.

    Centralizes the shape returned when an aggregate query has no
    matching rows (empty table, zero-count filter, etc.). Keeps the
    return contract of :meth:`SkillUsageRepository.get_stats_filtered`
    — callers can rely on every key being present with a numeric
    default (``0`` / ``0.0``).
    """
    return {
        "total": 0,
        "selected": 0,
        "applied": 0,
        "completions": 0,
        "fallbacks": 0,
        "completion_rate": 0.0,
        "fallback_rate": 0.0,
        "applied_rate": 0.0,
        "avg_iterations": 0.0,
        "avg_duration": 0.0,
    }


# Whitelisted counter columns for
# :meth:`SkillRepository.increment_counter`. Validated against
# this set before being interpolated into the raw-SQL UPDATE
# string — anything else is rejected with ``ValueError`` to
# prevent SQL injection on the column identifier (the amount
# parameter is bound, so only the column name is at risk).
_SKILL_COUNTER_COLUMNS: frozenset[str] = frozenset(
    {
        "total_selections",
        "total_applied",
        "total_completions",
        "total_fallbacks",
        "consecutive_failures",
    }
)

# Stopwords for :meth:`SkillRepository.search_bm25`. English-only
# at this layer — the skill search corpus is mostly English at
# the project level, and keeping the stopword list inline avoids
# pulling in a ``nltk`` download for the daemon. A future
# per-locale tokenization layer can swap this for a configurable
# list without changing the call sites.
_BM25_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "is", "are", "was",
        "were", "be", "been", "being", "have", "has", "had", "do",
        "does", "did", "will", "would", "should", "could", "may",
        "might", "must", "to", "of", "in", "for", "on", "with",
        "at", "by", "from", "as", "into", "through", "during",
        "before", "after", "above", "below", "between", "out",
        "off", "over", "under", "again", "further", "then", "once",
    }
)

# BM25 hyperparameters — standard values from the literature.
_BM25_K1: float = 1.5
_BM25_B: float = 0.75


# ============================================================
# THE SERVABLE PREDICATE (one definition, shared by every
# serving path)
# ============================================================

#: The status values a skill row may carry while it is still SERVABLE.
#:
#: ``ab_testing`` IS a serving status: an A/B ARM is a live candidate
#: — the deterministic A/B router (``SkillInjectionService.
#: _select_ab_variant``) allocates between the arms, so an arm must
#: stay servable. ``inactive`` — and every other non-serving status —
#: is NEVER served, whatever ``is_active`` says.
SERVING_STATUSES: frozenset[str] = frozenset({"active", "ab_testing"})

#: Sentinel for "the attribute is not present at all" — used for the
#: duck-typed candidates (a file-backed project skill, a test
#: fixture) that carry no ``is_active`` / ``status`` column.
_ABSENT: Any = object()


def is_servable_skill(candidate: Any) -> bool:
    """True iff *candidate* may be SERVED (its body rendered to an agent).

    THE ONE explicit SERVABLE predicate — every serving path (the
    auto-search filter, the explicit ``<meta>``-skill path, the
    low-match name advertiser, the clone-on-miss name resolution)
    consults THIS function, so the rule cannot drift per path.

    The rule:

    * ``is_active`` explicitly falsy (``False`` / ``0``) → NOT
      servable. This is the deactivated-row case (a retired A/B
      loser, an E4-deactivated stale copy).
    * ``status`` present, a STRING, and NOT in :data:`SERVING_STATUSES`
      → NOT servable — REGARDLESS of ``is_active``.
      ``status='inactive'`` is never served; neither is any other
      non-serving status. A NON-STRING status (a mock/fixture that
      auto-creates the attribute) is NOT a column value the predicate
      can read ⇒ it is treated as UNKNOWN (servable), exactly like a
      missing attribute: the check must never silence a corpus it
      cannot see.
    * ``is_active=True`` + ``status='ab_testing'`` → SERVABLE (an A/B
      ARM — it must stay servable).
    * A duck-typed candidate that carries NO ``is_active`` attribute
      (a file-backed project skill, a test fixture) is NOT treated as
      deactivated: the check must never silence a corpus it cannot
      see. The same holds for a missing ``status``.

    Args:
        candidate: A :class:`Skill` row, or any duck-typed object
            exposing ``is_active`` / ``status``.

    Returns:
        ``True`` when the candidate may be served.
    """
    if candidate is None:
        return False
    is_active = getattr(candidate, "is_active", _ABSENT)
    if (
        is_active is not _ABSENT
        and is_active is not None
        and not bool(is_active)
    ):
        # An EXPLICITLY deactivated row. Absent / ``None`` means
        # "unknown" (a duck-typed candidate) and is NOT deactivated.
        return False
    status = getattr(candidate, "status", None)
    if isinstance(status, str) and status not in SERVING_STATUSES:
        # A non-serving status ('inactive', 'archived', ...) — never
        # served, whatever ``is_active`` says. A NON-STRING status is
        # not a column value this predicate can read ⇒ UNKNOWN
        # (servable), exactly like a missing attribute.
        return False
    return True


# ============================================================
# SkillRepository
# ============================================================


class SkillRepository:
    """SQLModel-based repository for the ``skills`` table.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread`` (the project's standard pattern).
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or
                PostgreSQL database. The same engine should be
                shared across all repositories to avoid lock
                contention — see
                :func:`daemon.repositories.factory.create_engine_from_config`.
        """
        self.engine = engine

    # --------------------------------------------------------
    # CREATE
    # --------------------------------------------------------

    def create(
        self,
        name: str,
        description: str,
        content: str,
        project_id: Optional[str] = None,
        category: str = "workflow",
        lineage_origin: str = "imported",
        generation: int = 0,
        **kwargs: Any,
    ) -> Skill:
        """Create a new skill row.

        Extra columns (``ab_test_group``, ``status``, …) can be
        passed via ``**kwargs`` — they're forwarded to the
        :class:`Skill` constructor after the named arguments.

        Args:
            name: Human-readable skill name.
            description: One-line summary.
            content: The skill body (markdown / instructions).
            project_id: Owning project ID, or ``None`` for a
                global skill.
            category: Free-form category string.
            lineage_origin: ``'imported'`` for new imports;
                ``'evolved'`` / ``'feedback'`` for descendants.
            generation: ``0`` for new imports; bumped by the
                evolution pipeline.
            **kwargs: Additional column values forwarded to
                :class:`Skill` (e.g. ``ab_test_group``).

        Returns:
            The newly created :class:`Skill` instance.
        """
        now = _now_iso()
        # Step 2 invariant: at most one (status='active', is_active=True)
        # row per (name, project_id). Refuse a second active insert.
        new_status = kwargs.get("status", "active")
        new_is_active = kwargs.get("is_active", True)
        if new_status == "active" and bool(new_is_active):
            with Session(self.engine) as session:
                stmt = (
                    select(Skill)
                    .where(Skill.project_id == project_id)
                    .where(Skill.name == name)
                    .where(Skill.status == "active")
                    .where(Skill.is_active == True)  # noqa: E712
                )
                existing = list(session.exec(stmt))
                if existing:
                    rows_desc = ", ".join(
                        f"id={r.id} version={_skill_version_from_content(r.content)} "
                        f"gen={r.generation}" for r in existing
                    )
                    incoming_version = _skill_version_from_content(content)
                    raise ActiveSkillConflictError(
                        f"Active skill conflict for name={name!r} "
                        f"project_id={project_id!r}: inserting a new "
                        f"active row would leave two serving heads. "
                        f"Conflicting existing rows: {rows_desc}. "
                        f"Incoming row (not yet persisted — no id): "
                        f"version={incoming_version} gen={generation}",
                        conflicts=_conflict_rows(existing),
                    )
        skill = Skill(
            name=name,
            description=description,
            content=content,
            project_id=project_id,
            category=category,
            lineage_origin=lineage_origin,
            generation=generation,
            created_at=now,
            updated_at=now,
            **kwargs,
        )
        with Session(self.engine) as session:
            session.add(skill)
            session.commit()
            session.refresh(skill)
            logger.info(
                f"Created skill: id={skill.id}, name={name}, "
                f"project_id={project_id}, generation={generation}"
            )
            return skill

    # --------------------------------------------------------
    # SANCTIONED BYPASS + ATOMIC FAMILY HEAD
    # --------------------------------------------------------

    def write_pair_unchecked(
        self,
        skill_id: str,
        *,
        is_active: bool,
        status: str,
        **extra: Any,
    ) -> Skill | None:
        """Write BOTH columns, EXPLICITLY bypassing the one-head guard.

        The ONE sanctioned bypass of the one-active-head invariant
        (:meth:`update` / :meth:`create` refuse it). It exists for
        exactly ONE caller shape: the E4 deactivation mechanism's
        REVERSAL (``--reactivate``), whose whole contract is to
        restore the RECORDED PRIOR pair of a row — a prior state
        that, on a legacy family, legitimately carried two active
        rows. The reversal is receipt-driven (the receipt records
        the prior pair), so the bypass is auditable, not silent.

        Every other caller goes through :meth:`update` (guarded).

        Args:
            skill_id: The row to write.
            is_active: The new ``is_active`` value.
            status: The new ``status`` value.
            **extra: Additional column values to write.

        Returns:
            The updated row, or ``None`` when no row matched.
        """
        with Session(self.engine) as session:
            row = session.get(Skill, skill_id)
            if row is None:
                logger.warning(
                    "Skill A/B unchecked pair write: skill not found: "
                    "id=%s",
                    skill_id,
                )
                return None
            row.is_active = bool(is_active)
            row.status = str(status)
            for key, value in extra.items():
                if not hasattr(row, key):
                    raise AttributeError(
                        f"Skill has no field {key!r}"
                    )
                setattr(row, key, value)
            row.updated_at = _now_iso()
            session.add(row)
            session.commit()
            session.refresh(row)
            logger.warning(
                "Wrote skill pair (GUARD BYPASS — E4 reversal only): "
                "id=%s is_active=%s status=%s — sanctioned E4 reversal, "
                "receipted via reactivated_at",
                skill_id,
                row.is_active,
                row.status,
            )
            return row

    def promote_family_head(
        self,
        skill_id: str,
        *,
        demote_ids: Optional[list[str]] = None,
        status: str = "active",
        is_active: bool = True,
        clear_ab_test_group: bool = True,
    ) -> Skill | None:
        """Promote ONE row to the family's serving head, ATOMICALLY.

        ONE session / ONE transaction: the named siblings are
        demoted (``is_active=False``, ``status='inactive'``) and the
        head is promoted (``status='active'``, ``is_active=True``)
        together — a failure rolls EVERYTHING back, so the family
        can never be observed with zero serving heads.

        Family scoping: every demoted id must belong to the SAME
        ``(name, project_id)`` family as the promoted row; a foreign
        id is REFUSED (nothing applied) and the offending id is
        named.

        Args:
            skill_id: The row to promote.
            demote_ids: Sibling ids to demote in the same
                transaction.
            status: The promoted row's new ``status``.
            is_active: The promoted row's new ``is_active``.
            clear_ab_test_group: Clear the promoted row's
                ``ab_test_group`` (the A/B resolution contract).

        Returns:
            The promoted row, or ``None`` when no row matched.

        Raises:
            ActiveSkillConflictError: a demote id is not in the
                winner's family, or another active row would survive
                the promotion. Nothing is applied.
        """
        now = _now_iso()
        with Session(self.engine) as session:
            winner = session.get(Skill, skill_id)
            if winner is None:
                logger.warning(
                    "Family head promotion: winner skill not found: "
                    "id=%s",
                    skill_id,
                )
                return None

            demoted: list[Skill] = []
            for extra_id in demote_ids or []:
                if not extra_id or extra_id == skill_id:
                    continue
                extra_row = session.get(Skill, extra_id)
                if extra_row is None:
                    continue
                if (
                    extra_row.name != winner.name
                    or extra_row.project_id != winner.project_id
                ):
                    raise ActiveSkillConflictError(
                        f"Active skill conflict: demote id={extra_id} is "
                        f"not in the same family as the winner "
                        f"(name={winner.name!r}, "
                        f"project_id={winner.project_id!r}); foreign row "
                        f"name={extra_row.name!r}, "
                        f"project_id={extra_row.project_id!r}",
                        conflicts=_conflict_rows([extra_row]),
                    )
                extra_row.is_active = False
                extra_row.status = "inactive"
                extra_row.updated_at = now
                session.add(extra_row)
                demoted.append(extra_row)

            # The two-heads check: after the demotions, no OTHER
            # active row may remain in the family.
            stmt = (
                select(Skill)
                .where(Skill.project_id == winner.project_id)
                .where(Skill.name == winner.name)
                .where(Skill.status == "active")
                .where(Skill.is_active == True)  # noqa: E712
                .where(Skill.id != winner.id)
            )
            others = list(session.exec(stmt))
            if others:
                rows_desc = ", ".join(
                    f"id={r.id} "
                    f"version={_skill_version_from_content(r.content)} "
                    f"gen={r.generation}" for r in others
                )
                raise ActiveSkillConflictError(
                    f"Active skill conflict for name={winner.name!r} "
                    f"project_id={winner.project_id!r}: promoting the "
                    f"head would leave two serving heads. "
                    f"Conflicting rows: {rows_desc}",
                    conflicts=_conflict_rows(others),
                )

            if clear_ab_test_group:
                winner.ab_test_group = None
            winner.status = status
            winner.is_active = bool(is_active)
            winner.updated_at = now
            session.add(winner)
            session.commit()
            session.refresh(winner)
            logger.info(
                "Promoted family head (atomic): id=%s name=%r "
                "project_id=%r demoted=%s",
                winner.id,
                winner.name,
                winner.project_id,
                [r.id for r in demoted],
            )
            return winner

    # --------------------------------------------------------
    # READ
    # --------------------------------------------------------

    def get(self, skill_id: str) -> Skill | None:
        """Fetch a single skill by its primary key.

        Args:
            skill_id: The skill's UUID4 ID.

        Returns:
            The :class:`Skill` instance, or ``None`` if no row
            matches.
        """
        with Session(self.engine) as session:
            return session.get(Skill, skill_id)

    def get_by_name(
        self,
        project_id: Optional[str],
        name: str,
        generation: int = 0,
    ) -> Skill | None:
        """Fetch a skill by ``(project_id, name, generation)``.

        The match mirrors the ``UNIQUE(project_id, name,
        generation)`` constraint, so the query returns at most
        one row.

        Args:
            project_id: Owning project ID (``None`` for global).
            name: Skill name.
            generation: Generation number (default ``0``).

        Returns:
            The matching :class:`Skill` or ``None``.
        """
        with Session(self.engine) as session:
            stmt = (
                select(Skill)
                .where(Skill.project_id == project_id)
                .where(Skill.name == name)
                .where(Skill.generation == generation)
            )
            return session.exec(stmt).first()

    def list_by_name(
        self,
        project_id: Optional[str],
        name: str,
    ) -> list[Skill]:
        """Return EVERY row for ``(project_id, name)`` — any generation, any status.

        The name-resolution read for the SERVABLE predicate: a name can
        carry SEVERAL rows (the seeded ``generation=0`` clone plus the
        evolved generations), and only ONE of them is servable. The
        lookup helpers that filter on ``is_active`` alone
        (:meth:`get_by_name`, :meth:`get_active_variant`) cannot
        distinguish "this name has no row" from "every row of this name
        is deactivated" — which is exactly the question a serving path
        has to answer before it advertises or renders a name.

        ``search_bm25`` semantics are NOT touched — this is a NEW
        method for the injection lane only.

        Args:
            project_id: Owning project ID (``None`` matches the
                global rows, mirroring :meth:`get_active_variant`).
            name: Skill name.

        Returns:
            The matching :class:`Skill` rows, ordered FRESHEST FIRST
            (``generation`` DESC, ``created_at`` DESC, ``id`` ASC) so
            a caller that wants "the current body of this name" gets a
            deterministic answer. Empty list when the name has no row.
        """
        with Session(self.engine) as session:
            stmt = (
                select(Skill)
                .where(Skill.project_id == project_id)
                .where(Skill.name == name)
                .order_by(
                    col(Skill.generation).desc(),
                    col(Skill.created_at).desc(),
                    col(Skill.id).asc(),
                )
            )
            rows = list(session.exec(stmt))
        # W-9 read-time census (2026-12-19): surface families that
        # carry MORE THAN ONE SERVING HEAD, or THREE-OR-MORE servable
        # rows. A family with a single ``status='active'`` head plus
        # its A/B arms is the NORMAL shape and must stay quiet — the
        # census fires only on the shape that has no single head (the
        # two-heads condition the Step-2 guard refuses) or on the
        # shadow-accumulation shape (3+ servable rows).
        heads = [
            r for r in rows
            if getattr(r, "status", None) == "active"
            and bool(getattr(r, "is_active", False))
        ]
        servable = [
            r for r in rows
            if isinstance(getattr(r, "status", ""), str)
            and getattr(r, "status", "") in SERVING_STATUSES
            and bool(getattr(r, "is_active", False))
        ]
        if len(heads) > 1 or len(servable) >= 3:
            logger.warning(
                "Skill family census: %s serving head(s) / %s servable "
                "row(s) for name=%r project_id=%r: %s",
                len(heads),
                len(servable),
                name,
                project_id,
                ", ".join(
                    f"id={r.id} status={r.status} gen={r.generation}"
                    for r in servable
                ),
            )
        return rows

    def list_by_name_all_scopes(
        self,
        name: str,
    ) -> list[Skill]:
        """Return EVERY row for ``name`` — across ALL project scopes.

        The CROSS-SCOPE name lister. The lineage head of a skill name
        can live in a DIFFERENT project scope than the row an
        auto-load lane actually injects: the evolution pipeline writes
        its generations into the ``__system_default__`` scope while the
        serving path materializes the ``generation=0`` row inside the
        project being talked to. A project-scoped read
        (:meth:`list_by_name`) therefore CANNOT see the head — which is
        exactly how a stale body reaches an agent unnoticed.

        The filter is on ``name`` ONLY. No ``project_id``, no ``status``,
        no ``is_active`` filter: a candidate is EXCLUDED from head
        candidacy by its VERSION (see
        :mod:`daemon.services.skill_lineage_head`), not by its
        lifecycle flags — a deactivated row can still carry the newest
        body of a name, and ignoring it would hide a stale injection.

        Args:
            name: Skill name.

        Returns:
            The matching :class:`Skill` rows across every project
            scope, ordered FRESHEST FIRST (``generation`` DESC,
            ``created_at`` DESC, ``id`` ASC). Empty list when the name
            has no row anywhere.
        """
        with Session(self.engine) as session:
            stmt = (
                select(Skill)
                .where(Skill.name == name)
                .order_by(
                    col(Skill.generation).desc(),
                    col(Skill.created_at).desc(),
                    col(Skill.id).asc(),
                )
            )
            return list(session.exec(stmt))

    def next_generation(
        self,
        project_id: Optional[str],
        name: str,
    ) -> int:
        """The next FREE generation slot for ``(project_id, name)``.

        Allocates strictly ABOVE the highest generation the family
        already holds, so a caller minting a new generation of a name
        can never collide with the UNIQUE constraint
        ``uq_skills_project_name_gen`` =
        ``UNIQUE(project_id, name, generation)``
        (``daemon/repositories/skill/models.py:149-154``).

        Scope — EXACTLY the constraint's tuple
        --------------------------------------
        The read is ``Skill.project_id == project_id AND
        Skill.name == name``: one family, one project. A same-NAME
        family in a DIFFERENT project is INVISIBLE here and can never
        collide with this one — the constraint carries ``project_id``,
        so generations are allocated per project. A caller that
        assumes "generation 3 of name X" is globally unique is wrong;
        it is unique only inside its project.

        ``project_id=None``
        -------------------
        SQLAlchemy renders ``project_id == None`` as ``IS NULL`` (the
        same semantics :meth:`list_by_name` documents for its "None
        matches the global rows"). Note that NULLs are DISTINCT in a
        UNIQUE index (see the model docstring, ``models.py:44-49``):
        for ``project_id IS NULL`` the database does NOT enforce the
        constraint at all, so several global rows may share a
        generation. The helper still allocates strictly above the
        observed max, which is safe (collision-free) there too — it
        simply is not the only safe allocation.

        Any status, any ``is_active``
        -----------------------------
        The aggregate counts EVERY row of the family — active,
        ``ab_testing``, and deactivated/superseded alike. A retired
        row still HOLDS its generation slot: the UNIQUE constraint
        does not care about ``is_active``, so filtering it out here
        would hand back a generation that is already taken.

        Args:
            project_id: Owning project ID, or ``None`` for the global
                family (see above).
            name: Skill name.

        Returns:
            ``max(generation) + 1`` over the family's rows; ``0`` when
            the family has NO rows (the ``generation=0`` start, which
            is what the DERIVED and CAPTURED creation sites write for
            a brand-new name).
        """
        with Session(self.engine) as session:
            stmt = (
                select(func.max(col(Skill.generation)))
                .select_from(Skill)
                .where(Skill.project_id == project_id)
                .where(Skill.name == name)
            )
            observed = session.exec(stmt).one()
        if observed is None:
            # Empty family — the first row of a name starts at 0.
            return 0
        return int(observed) + 1

    def list(
        self,
        project_id: Optional[str] = None,
        active_only: bool = True,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Skill], int]:
        """List skills for a project, with optional filters.

        Args:
            project_id: Owning project ID (``None`` to list
                global skills only — skills with
                ``project_id IS NULL``).
            active_only: If ``True`` (default), filter to rows
                with ``is_active=True``.
            limit: Maximum number of rows to return.
            offset: Number of rows to skip.

        Returns:
            ``(items, total)`` — a list of :class:`Skill`
            instances ordered by ``created_at`` descending plus
            the total row count matching the filters (ignoring
            ``limit`` / ``offset``).
        """
        with Session(self.engine) as session:
            stmt = select(Skill).where(Skill.project_id == project_id)
            if active_only:
                stmt = stmt.where(Skill.is_active == True)  # noqa: E712
            count_stmt = (
                select(func.count()).select_from(stmt.subquery())
            )
            total = int(session.scalar(count_stmt) or 0)
            stmt = (
                stmt.order_by(col(Skill.created_at).desc())
                .offset(offset)
                .limit(limit)
            )
            items = list(session.exec(stmt))
            return items, total

    def update(
        self,
        skill_id: str,
        **fields: Any,
    ) -> Skill | None:
        """Update fields on an existing skill.

        Protected keys (``id``, ``created_at``) are silently
        dropped. ``updated_at`` is owned by the repository and
        bumped to the current time before commit.

        Args:
            skill_id: The skill to update.
            **fields: Column values to overwrite. Any unknown
                key that isn't a column on :class:`Skill`
                raises ``AttributeError``.

        Returns:
            The updated :class:`Skill` instance, or ``None`` if
            no row with that ID exists.
        """
        protected = {"id", "created_at"}
        with Session(self.engine) as session:
            skill = session.get(Skill, skill_id)
            if skill is None:
                logger.warning(
                    f"Skill not found for update: id={skill_id}"
                )
                return None
            # Step 2 invariant: becoming the serving head (active) must
            # not collide with an existing active row in the same family.
            # The ONLY bypass is :meth:`write_pair_unchecked` — a named,
            # documented, audited, single-door bypass for the sanctioned
            # E4 reversal. The public update() is ALWAYS guarded.
            resulting_status = fields.get("status", skill.status)
            resulting_is_active = fields.get("is_active", skill.is_active)
            resulting_name = fields.get("name", skill.name)
            resulting_project = fields.get("project_id", skill.project_id)
            already_active = (
                skill.status == "active" and bool(skill.is_active)
                and skill.name == resulting_name
                and skill.project_id == resulting_project
            )
            if (
                resulting_status == "active"
                and bool(resulting_is_active)
                and not already_active
            ):
                stmt = (
                    select(Skill)
                    .where(Skill.project_id == resulting_project)
                    .where(Skill.name == resulting_name)
                    .where(Skill.status == "active")
                    .where(Skill.is_active == True)  # noqa: E712
                    .where(Skill.id != skill_id)
                )
                others = list(session.exec(stmt))
                if others:
                    rows_desc = ", ".join(
                        f"id={r.id} "
                        f"version={_skill_version_from_content(r.content)} "
                        f"gen={r.generation}" for r in others
                    )
                    raise ActiveSkillConflictError(
                        f"Active skill conflict for name={resulting_name!r} "
                        f"project_id={resulting_project!r}: updating to "
                        f"active would leave two serving heads. "
                        f"Conflicting rows: {rows_desc}",
                        conflicts=_conflict_rows(others),
                    )
            for key, value in fields.items():
                if key in protected:
                    logger.warning(
                        f"Ignoring protected field in skill update: "
                        f"id={skill_id}, field={key}"
                    )
                    continue
                if not hasattr(skill, key):
                    raise AttributeError(
                        f"Skill has no field {key!r}"
                    )
                setattr(skill, key, value)
            skill.updated_at = _now_iso()
            session.commit()
            session.refresh(skill)
            logger.info(f"Updated skill: id={skill_id}")
            return skill

    def delete(self, skill_id: str) -> bool:
        """Hard-delete a skill row.

        Cascades through the FK constraints: ``skill_lineage``
        edges and ``skill_embeddings`` rows pointing at this
        skill are deleted automatically. ``skill_usage_records``
        and ``skill_ab_tests`` cascade too (their FKs declare
        ``ON DELETE CASCADE`` — see the model docstrings).

        Args:
            skill_id: The skill to delete.

        Returns:
            ``True`` if a row was deleted, ``False`` if no row
            with that ID existed.
        """
        with Session(self.engine) as session:
            skill = session.get(Skill, skill_id)
            if skill is None:
                logger.warning(
                    f"Skill not found for delete: id={skill_id}"
                )
                return False
            session.delete(skill)
            session.commit()
            logger.info(f"Deleted skill: id={skill_id}")
            return True

    def deactivate(self, skill_id: str) -> Skill | None:
        """Soft-deactivate a skill.

        Sets ``is_active=False`` and ``status='inactive'``. The
        row is preserved so usage history remains queryable.

        Args:
            skill_id: The skill to deactivate.

        Returns:
            The updated :class:`Skill` instance, or ``None`` if
            no row with that ID exists.
        """
        return self.update(skill_id, is_active=False, status="inactive")

    # --------------------------------------------------------
    # COUNTERS (atomic)
    # --------------------------------------------------------

    def _validate_counter(self, counter: str) -> None:
        """Validate a counter name against the whitelist.

        Used by :meth:`increment_counter`, :meth:`reset_counter`,
        and :meth:`touch_last_target` (the latter not using this,
        but kept for symmetry). Splits the validation out so the
        three public methods stay short and consistent.

        Args:
            counter: Counter column name to validate.

        Raises:
            ValueError: If ``counter`` is not a known skill
                counter column.
        """
        if counter not in _SKILL_COUNTER_COLUMNS:
            raise ValueError(
                f"Unknown skill counter column: {counter!r}. "
                f"Allowed: {sorted(_SKILL_COUNTER_COLUMNS)}"
            )

    def increment_counter(
        self,
        skill_id: str,
        counter: str,
        amount: int = 1,
    ) -> None:
        """Atomically bump a counter column on a skill row.

        Uses raw SQL ``UPDATE col = col + :amount`` so concurrent
        workers can't lose increments to a read-modify-write
        race. The column name is whitelisted against
        :data:`_SKILL_COUNTER_COLUMNS` before interpolation —
        ``ValueError`` is raised for any other name to prevent
        SQL injection on the column identifier.

        Args:
            skill_id: The skill row to update.
            counter: Counter column name. Must be one of
                ``total_selections``, ``total_applied``,
                ``total_completions``, ``total_fallbacks``,
                ``consecutive_failures``.
            amount: Increment value (default ``1``). Negative
                values are allowed and produce a decrement —
                used by the evolution pipeline to reset
                ``consecutive_failures``.

        Raises:
            ValueError: If ``counter`` is not a known skill
                counter column.
        """
        self._validate_counter(counter)
        # The column name is whitelisted above; only the amount
        # and id are bound parameters, so the interpolation is
        # safe.
        stmt = text(
            f"UPDATE skills SET {counter} = {counter} + :amount "
            "WHERE id = :id"
        )
        with Session(self.engine) as session:
            session.execute(
                stmt, {"amount": amount, "id": skill_id}
            )
            session.commit()
            logger.debug(
                f"Incremented skill counter: id={skill_id}, "
                f"counter={counter}, amount={amount}"
            )

    def reset_counter(
        self,
        skill_id: str,
        counter: str,
        value: int = 0,
    ) -> None:
        """Set a counter column to an absolute value.

        Uses raw SQL ``UPDATE col = :value`` so the reset is
        atomic and skips the read-modify-write race. The
        column name is whitelisted against
        :data:`_SKILL_COUNTER_COLUMNS` — ``ValueError`` is
        raised for any other name.

        Args:
            skill_id: The skill row to update.
            counter: Counter column name. Same whitelist as
                :meth:`increment_counter`.
            value: Absolute value to write (default ``0``).

        Raises:
            ValueError: If ``counter`` is not a known skill
                counter column.
        """
        self._validate_counter(counter)
        stmt = text(
            f"UPDATE skills SET {counter} = :value WHERE id = :id"
        )
        with Session(self.engine) as session:
            session.execute(
                stmt, {"value": value, "id": skill_id}
            )
            session.commit()
            logger.debug(
                f"Reset skill counter: id={skill_id}, "
                f"counter={counter}, value={value}"
            )

    def touch_last_used(self, skill_id: str) -> None:
        """Stamp ``last_used_at`` on a skill row.

        Uses raw SQL so the timestamp is set without a
        read-modify-write round-trip. The ``skill_id`` is
        bound, so there's no SQL injection risk.

        Args:
            skill_id: The skill row to update.
        """
        stmt = text(
            "UPDATE skills SET last_used_at = :now WHERE id = :id"
        )
        with Session(self.engine) as session:
            session.execute(
                stmt,
                {"now": _now_iso(), "id": skill_id},
            )
            session.commit()
            logger.debug(f"Touched skill last_used_at: id={skill_id}")

    # --------------------------------------------------------
    # A/B TEST QUERIES
    # --------------------------------------------------------

    def get_ab_variants(self, ab_test_group: str) -> list[Skill]:
        """List all skills in a given A/B test group.

        Args:
            ab_test_group: The shared UUID grouping old + new
                variants.

        Returns:
            List of :class:`Skill` rows whose
            ``ab_test_group`` matches. Typically 2 rows (old +
            new); may be 1 if one variant has been deactivated
            and the other is still running.
        """
        with Session(self.engine) as session:
            stmt = select(Skill).where(Skill.ab_test_group == ab_test_group)
            return list(session.exec(stmt))

    def get_arm_traffic(self, skill_id: str) -> dict[str, int | str] | None:
        """Read ONE A/B arm's serving-TRAFFIC counters (F5).

        READ-ONLY. Returns the skill row's live traffic counters —
        ``total_selections`` and ``total_applied`` — the two columns
        the serving/feedback paths bump through
        :meth:`increment_counter` / :meth:`reset_counter`. This is a
        DEDICATED COUNTER READ SURFACE for the stall predicate (there
        was no aggregate/SUM reader over these columns anywhere in
        ``daemon/``).

        SINGLE SOURCE OF TRUTH: the method reads the ``skills`` ROW
        directly on every call — no cache, no denormalized copy, no
        second write path — so it can never drift from the columns the
        writers bump. (``SkillRepository.get_ab_variants`` also carries
        these columns, but it is a GROUP reader; the stall predicate
        needs a declared, per-arm counter read.)

        Args:
            skill_id: The arm's skill id.

        Returns:
            ``{"skill_id", "total_selections", "total_applied"}`` when
            the row exists, or ``None`` when it does not — a MISSING
            row is "traffic UNKNOWN", deliberately distinct from
            "zero traffic" (a non-existent default of 0 would let the
            stall rule resolve a pair it cannot actually verify).
            ``NULL`` counters on a present row are coerced to 0: the
            schema declares both columns ``INTEGER NOT NULL DEFAULT 0``
            (migration ``20260710_000001_create_skill_tables.sql``), so
            a NULL is a schema-level impossibility, not a traffic
            signal.
        """
        with Session(self.engine) as session:
            row = session.get(Skill, skill_id)
            if row is None:
                return None
            return {
                "skill_id": skill_id,
                "total_selections": int(
                    getattr(row, "total_selections", None) or 0
                ),
                "total_applied": int(
                    getattr(row, "total_applied", None) or 0
                ),
            }

    def get_active_variant(
        self,
        project_id: Optional[str],
        name: str,
    ) -> Skill | None:
        """Fetch the currently-active skill for a name.

        "Active" here means ``is_active=True``. Note that this
        does NOT consult ``ab_test_group`` — if two active rows
        share a name (which shouldn't happen, but is technically
        possible across non-overlapping generations), the
        newest one wins by virtue of ``.first()`` ordering.

        Args:
            project_id: Owning project ID (``None`` for
                global).
            name: Skill name.

        Returns:
            The active :class:`Skill` matching the name, or
            ``None`` if none is active.
        """
        with Session(self.engine) as session:
            stmt = (
                select(Skill)
                .where(Skill.project_id == project_id)
                .where(Skill.name == name)
                .where(Skill.is_active == True)  # noqa: E712
            )
            return session.exec(stmt).first()

    def list_all_active(
            self,
            limit: int = 1000,
            offset: int = 0,
        ) -> list[Skill]:
        """List every active skill across all projects.

        Used by the trigger engine (Phase 4) to evaluate every
        enabled rule against every candidate skill in the
        system. Unlike :meth:`list` which scopes to one
        ``project_id``, this method returns the union of all
        active rows (project-specific and ``project_id IS
        NULL`` globals).

        The hard ``limit`` is bounded at ``1000`` by default
        because the trigger engine evaluates conditions in
        Python and unbounded result sets would balloon
        latency. For skill corpora above this ceiling, add a
        paged iteration loop at the call site.

        Args:
            limit: Maximum number of rows to return (default
                ``1000``).
            offset: Number of rows to skip.

        Returns:
            List of active :class:`Skill` instances ordered
            by ``created_at`` descending.
        """
        with Session(self.engine) as session:
            stmt = (
                select(Skill)
                .where(Skill.is_active == True)  # noqa: E712
                .order_by(col(Skill.created_at).desc())
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def get_auto_load_skills(
        self,
        project_id: str,
    ) -> list[Skill]:
        """Fetch all active ``auto_load=True`` skills for a project.

        Used by the system-prompt composer (Phase 5 of
        tester-skill-evolution) to materialize the auto-load
        section of the prompt before every task. Filters on
        both ``is_active=True`` (deactivated skills must not
        leak into the prompt) and ``auto_load=True`` (only the
        eager-loaded subset).

        Args:
            project_id: Owning project ID. Unlike
                :meth:`list` which accepts ``None`` for global
                skills, the auto-load surface is project-scoped
                only — the agent always operates in a project
                context, and global auto-loads are explicitly
                out of scope (they would be cloned per-project
                during Phase 4 seeding instead).

        Returns:
            List of active :class:`Skill` rows for the project
            with ``auto_load=True``. Empty list when no skills
            match.
        """
        with Session(self.engine) as session:
            stmt = (
                select(Skill)
                .where(Skill.project_id == project_id)
                .where(Skill.is_active == True)  # noqa: E712
                .where(Skill.auto_load == True)  # noqa: E712
            )
            return list(session.exec(stmt))

    # --------------------------------------------------------
    # FULL-TEXT SEARCH (BM25)
    # --------------------------------------------------------

    @staticmethod
    def _tokenize(text_str: str) -> list[str]:
        """Lowercase + split on non-alphanumeric characters.

        Strips stopwords. Used by
        :meth:`SkillRepository.search_bm25` for both query and
        document tokenization.

        Args:
            text_str: Input string.

        Returns:
            List of lowercased tokens with stopwords removed.
            Empty list for empty / stopword-only input.
        """
        # ``re.split`` on non-alphanumeric + lowercase.
        tokens = re.split(r"[^a-z0-9]+", text_str.lower())
        return [t for t in tokens if t and t not in _BM25_STOPWORDS]

    def search_bm25(
        self,
        project_id: Optional[str],
        query: str,
        limit: int = 10,
    ) -> list[Skill]:
        """BM25-ranked full-text search over skill documents.

        Loads all skills for the given project (matching
        ``project_id`` or with ``project_id IS NULL`` so global
        skills are included too), tokenizes the query and each
        document (concatenation of ``name``, ``description``,
        and ``content``), and returns the top ``limit`` rows
        ranked by BM25 score.

        Implementation:

        * Tokenize: lowercase + split on non-alphanumeric.
          Stopwords (English) are stripped — see
          :data:`_BM25_STOPWORDS`.
        * BM25 params: ``k1=1.5``, ``b=0.75`` — standard values
          from the literature.
        * IDF: ``log((N - df + 0.5) / (df + 0.5) + 1)`` where
          ``N`` is the total document count and ``df`` is the
          document frequency for the term.
        * Document length (``dl``) is the number of tokens in
          ``name + ' ' + description + ' ' + content``.

        Suitable for the small-to-medium skill corpora that the
        daemon operates on (hundreds of skills per project). For
        larger corpora, switch to a vector-search path via
        :class:`SkillEmbeddingRepository`.

        Args:
            project_id: Owning project ID (``None`` to search
                global skills only — skills with
                ``project_id IS NULL``).
            query: Search query string.
            limit: Maximum number of rows to return (default
                ``10``).

        Returns:
            List of :class:`Skill` instances sorted by BM25
            score descending. Empty list when no skill scores
            above zero.
        """
        query_tokens = self._tokenize(query)
        if not query_tokens:
            return []

        with Session(self.engine) as session:
            # Match either the project's skills OR global
            # (project_id IS NULL) skills so a search within a
            # project also considers the global library.
            stmt = select(Skill).where(
                (Skill.project_id == project_id)
                | (Skill.project_id.is_(None))
            )
            skills = list(session.exec(stmt))

        # Tokenize every document once. Pre-tokenization avoids
        # re-splitting on each query term.
        tokenized_docs: list[tuple[Skill, list[str]]] = []
        doc_term_freqs: list[Counter] = []
        for skill in skills:
            doc_text = f"{skill.name} {skill.description} {skill.content}"
            tokens = self._tokenize(doc_text)
            tokenized_docs.append((skill, tokens))
            doc_term_freqs.append(Counter(tokens))

        # Document frequency per term — how many docs contain
        # each query term. Computed across the tokenized
        # documents above.
        df: Counter = Counter()
        for tokens in (toks for _, toks in tokenized_docs):
            unique_terms = set(tokens)
            for term in query_tokens:
                if term in unique_terms:
                    df[term] += 1

        n_docs = len(tokenized_docs)
        if n_docs == 0:
            return []

        # Average document length over the tokenized docs.
        # Used by BM25's length-normalization term.
        total_tokens = sum(len(toks) for _, toks in tokenized_docs)
        avgdl = total_tokens / n_docs if n_docs else 1.0

        scored: list[tuple[float, Skill]] = []
        for (skill, tokens), term_freq in zip(tokenized_docs, doc_term_freqs):
            dl = len(tokens)
            if dl == 0:
                continue
            score = 0.0
            for term in query_tokens:
                f = term_freq.get(term, 0)
                if f == 0:
                    continue
                # Smoothed IDF: log((N - df + 0.5) / (df + 0.5) + 1).
                # The ``+1`` keeps the score positive when ``df > N``
                # is impossible by construction, but the smoothing
                # is the standard BM25+ formulation that gracefully
                # handles very common terms (large ``df``).
                df_term = df[term]
                idf = log((n_docs - df_term + 0.5) / (df_term + 0.5) + 1)
                # BM25 term-frequency contribution with length
                # normalization.
                denom = f + _BM25_K1 * (
                    1 - _BM25_B + _BM25_B * (dl / avgdl)
                )
                score += idf * (f * (_BM25_K1 + 1)) / denom
            if score > 0:
                scored.append((score, skill))

        # Sort by score descending, take top ``limit``.
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [skill for _, skill in scored[:limit]]

    # ------------------------------------------------------------------
    # the within-identity-key divergence gauge (A4 — the REDEFINED gauge)
    # ------------------------------------------------------------------

    def within_identity_key_divergence(
        self,
        *,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Measure divergence WITHIN one identity key — never across names.

        THE GAUGE AND WHY IT WAS REDEFINED.  ``skills.name`` is
        INTENTIONALLY non-unique: every project gets its own
        ``bank_clone`` generation-0 row, so one name spans many
        ``project_id`` values BY DESIGN.  The retired gauge counted
        *names with diverging content* over *all skills* — which makes
        a NON-DEFECT (per-project clones) look like drift, and can never
        be driven to zero without destroying the per-project clone model.
        This gauge measures the thing that IS a defect: two or more rows
        that share an identity key ``(name, project_id)`` but disagree on
        ``content``.

        The identity key is ``(name, project_id)``; the measure is
        ``count(DISTINCT content) > 1`` per key — the reproduction recipe
        of the Phase-1 census (plan §16.1 C-5).  Because the census runs
        over ALL ``skills`` rows (no ``is_active`` filter), a key with one
        ACTIVE row plus older INACTIVE generations of differing content
        also counts.  That is deliberate: it is the same population the
        baseline was measured on.

        Dialect safety: pure ORM (``GROUP BY`` + ``func.count``), no raw
        SQL — PostgreSQL is primary, SQLite stays supported, and the
        grouping is identical on both (``NULL`` ``project_id`` forms its
        own group).

        Args:
            limit: How many divergent keys to enumerate (the COUNTS are
                always over every key; only the ``keys`` sample is
                bounded so a broken registry cannot produce an unbounded
                payload).

        Returns:
            Dict with keys:

            * ``diverging_keys`` — the GAUGE: number of
              ``(name, project_id)`` keys with more than one distinct
              content.  This is the number the Phase-1 census reports as
              **32** on production (630 rows) and **0** on dev (15 rows).

              RECONCILIATION (32 vs the 27-pair backlog).  The 27
              stranded A/B pairs are 27 multi-active
              ``(name, project_id)`` families (54 active rows, 26
              distinct names) — but **2 of them carry IDENTICAL
              content**, so the multi-active backlog can explain at most
              **25** of the 32 divergent keys.  The **residual 7** keys
              are NOT produced by a multi-active family: this gauge's
              population is ALL 630 rows, so a key whose SINGLE active
              row coexists with a differing INACTIVE generation (the
              loser of a RESOLVED A/B group — the census records 32
              resolved groups — or an older superseded generation) also
              diverges.  The plan's census does not enumerate those 7
              keys; this method's ``keys`` field does, when it is run
              against production.  The residual is therefore stated, not
              invented.

              The **0 target is BLOCKED-ON the A/B resolution decision**
              (Ruling E) — do NOT read this gauge's non-zero value as a
              Phase-1 regression, and do NOT plan name-level dedupe:
              global-name divergence is a NON-DEFECT by construction
              (per-project ``bank_clone`` clones make one name span many
              projects).
            * ``rows_in_diverging_groups`` — how many rows sit in those
              keys (the census's second figure).
            * ``total_skills`` — the population the gauge scanned.
            * ``keys`` — up to ``limit`` divergent keys as
              ``{"name", "project_id", "distinct_contents", "rows"}``,
              widest divergence first.
            * ``truncated`` — whether ``keys`` was cut by ``limit``.
        """
        distinct_contents = func.count(func.distinct(Skill.content))
        rows_in_key = func.count()
        stmt = (
            select(
                Skill.name,
                Skill.project_id,
                distinct_contents.label("distinct_contents"),
                rows_in_key.label("rows_in_key"),
            )
            .group_by(Skill.name, Skill.project_id)
            .order_by(distinct_contents.desc(), col(Skill.name))
        )
        with Session(self.engine) as session:
            rows = list(session.exec(stmt))

        total_skills = sum(int(row[3] or 0) for row in rows)
        diverging = [row for row in rows if int(row[2] or 0) > 1]
        enumerated = [
            {
                "name": str(row[0]),
                "project_id": row[1],
                "distinct_contents": int(row[2] or 0),
                "rows": int(row[3] or 0),
            }
            for row in diverging[: max(0, int(limit))]
        ]
        return {
            "diverging_keys": len(diverging),
            "rows_in_diverging_groups": sum(
                int(row[3] or 0) for row in diverging
            ),
            "total_skills": total_skills,
            "keys": enumerated,
            "truncated": len(diverging) > len(enumerated),
        }


# ============================================================
# SkillLineageRepository
# ============================================================


class SkillLineageRepository:
    """SQLModel-based repository for the ``skill_lineage`` table.

    The lineage graph is a DAG: a skill's parents are the
    previous-generation rows that produced it, and a skill's
    children are the next-generation rows it produced.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread``.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or
                PostgreSQL database.
        """
        self.engine = engine

    def create(
        self,
        skill_id: str,
        parent_skill_id: str,
        change_summary: str = "",
        content_diff: str = "",
    ) -> SkillLineage:
        """Record a parent/child lineage edge.

        Args:
            skill_id: The descendant skill (new generation).
            parent_skill_id: The ancestor skill (previous
                generation).
            change_summary: One-line description of the change.
            content_diff: Unified diff of the content body.

        Returns:
            The newly created :class:`SkillLineage` instance.
        """
        edge = SkillLineage(
            skill_id=skill_id,
            parent_skill_id=parent_skill_id,
            change_summary=change_summary,
            content_diff=content_diff,
            created_at=_now_iso(),
        )
        with Session(self.engine) as session:
            session.add(edge)
            session.commit()
            session.refresh(edge)
            logger.info(
                f"Recorded skill lineage: skill_id={skill_id}, "
                f"parent_skill_id={parent_skill_id}"
            )
            return edge

    def get_parents(self, skill_id: str) -> list[SkillLineage]:
        """Return the lineage edges where ``skill_id`` is the descendant.

        Args:
            skill_id: The skill whose parents to fetch.

        Returns:
            List of :class:`SkillLineage` edges pointing into
            the skill (one per ancestor). Empty for a
            root-imported skill.
        """
        with Session(self.engine) as session:
            stmt = select(SkillLineage).where(SkillLineage.skill_id == skill_id)
            return list(session.exec(stmt))

    def get_children(self, parent_skill_id: str) -> list[SkillLineage]:
        """Return the lineage edges where ``parent_skill_id`` is the ancestor.

        Args:
            parent_skill_id: The skill whose children to
                fetch.

        Returns:
            List of :class:`SkillLineage` edges pointing out of
            the skill (one per descendant). Empty for a
            leaf skill that has not been evolved yet.
        """
        with Session(self.engine) as session:
            stmt = select(SkillLineage).where(
                SkillLineage.parent_skill_id == parent_skill_id
            )
            return list(session.exec(stmt))


# ============================================================
# SkillUsageRepository
# ============================================================


class SkillUsageRepository:
    """SQLModel-based repository for the ``skill_usage_records`` table.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread``.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or
                PostgreSQL database.
        """
        self.engine = engine

    def create(
        self,
        skill_id: str,
        project_id: str,
        instance_id: str,
        agent_id: str,
        task_message: Optional[str] = None,
        selected: bool = False,
        applied: bool = False,
        task_succeeded: bool = False,
        iterations: int = 0,
        duration_seconds: int = 0,
        fallback: bool = False,
        ab_test_group: Optional[str] = None,
        superseded: bool = False,
    ) -> SkillUsageRecord:
        """Insert a new usage record.

        Typical call-site pattern: insert once when the skill
        is selected (``selected=True``) and update via
        :meth:`update_feedback` once the task completes.

        Args:
            skill_id: The skill that was used.
            project_id: Owning project.
            instance_id: The instance that triggered the skill.
            agent_id: The agent that consumed the skill.
            task_message: Optional snapshot of the triggering
                task message.
            selected: Whether the trigger resolver selected
                this skill.
            applied: Whether the skill was actually loaded
                into the prompt and used.
            task_succeeded: Whether the task that used this
                skill ultimately succeeded.
            iterations: Graph iterations the task took while
                this skill was active.
            duration_seconds: Wall-clock seconds the task
                spent while this skill was active.
            fallback: Whether the skill execution fell back to
                a different path.
            ab_test_group: A/B test period isolation UUID. ``None``
                means the row was not collected under an active A/B
                test (and therefore is excluded from A/B-scoped
                queries). When set, must match the
                ``skills.ab_test_group`` of the skill that produced
                this row.
            superseded: Whether this usage record has been
                superseded by a worker-reuse event (the same worker
                was rebound to a new skill). Superseded rows stay in
                the table for audit but are excluded from the
                standard completion-rate aggregation.

        Returns:
            The newly created :class:`SkillUsageRecord`
            instance.
        """
        record = SkillUsageRecord(
            skill_id=skill_id,
            project_id=project_id,
            instance_id=instance_id,
            agent_id=agent_id,
            task_message=task_message,
            selected=selected,
            applied=applied,
            task_succeeded=task_succeeded,
            iterations=iterations,
            duration_seconds=duration_seconds,
            fallback=fallback,
            ab_test_group=ab_test_group,
            superseded=superseded,
        )
        with Session(self.engine) as session:
            session.add(record)
            session.commit()
            session.refresh(record)
            logger.debug(
                f"Created skill usage record: id={record.id}, "
                f"skill_id={skill_id}, instance_id={instance_id}"
            )
            return record

    def get_by_skill(
        self,
        skill_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SkillUsageRecord], int]:
        """List usage records for a skill.

        Args:
            skill_id: The skill whose history to fetch.
            limit: Maximum number of rows to return.
            offset: Number of rows to skip.

        Returns:
            ``(items, total)`` — a list of
            :class:`SkillUsageRecord` instances plus the total
            row count matching the skill filter (ignoring
            ``limit`` / ``offset``).
        """
        with Session(self.engine) as session:
            stmt = select(SkillUsageRecord).where(
                SkillUsageRecord.skill_id == skill_id
            )
            count_stmt = (
                select(func.count()).select_from(stmt.subquery())
            )
            total = int(session.scalar(count_stmt) or 0)
            stmt = (
                stmt.order_by(col(SkillUsageRecord.created_at).desc())
                .offset(offset)
                .limit(limit)
            )
            items = list(session.exec(stmt))
            return items, total

    def get_stats(self, skill_id: str) -> dict[str, Any]:
        """Compute aggregate stats for a skill.

        Loads every usage record for the skill and counts the
        boolean signals. Cheap for typical per-skill record
        counts (tens to hundreds); for skills with millions of
        records, switch to a SQL-side aggregation. This is
        consistent with the project's "small daemon-side
        workloads" expectation.

        Args:
            skill_id: The skill whose stats to compute.

        Returns:
            Dict with keys:

            * ``total`` — total record count
            * ``selected`` — count of ``selected=True``
            * ``applied`` — count of ``applied=True``
            * ``completions`` — count of ``task_succeeded=True``
            * ``fallbacks`` — count of ``fallback=True``
            * ``completion_rate`` — ``completions / total``
              (``0.0`` if ``total == 0``)
            * ``fallback_rate`` — ``fallbacks / total``
              (``0.0`` if ``total == 0``)
        """
        with Session(self.engine) as session:
            stmt = select(SkillUsageRecord).where(
                SkillUsageRecord.skill_id == skill_id
            )
            records = list(session.exec(stmt))

        total = len(records)
        if total == 0:
            return {
                "total": 0,
                "selected": 0,
                "applied": 0,
                "completions": 0,
                "fallbacks": 0,
                "completion_rate": 0.0,
                "fallback_rate": 0.0,
            }

        selected = sum(1 for r in records if r.selected)
        applied = sum(1 for r in records if r.applied)
        completions = sum(1 for r in records if r.task_succeeded)
        fallbacks = sum(1 for r in records if r.fallback)
        return {
            "total": total,
            "selected": selected,
            "applied": applied,
            "completions": completions,
            "fallbacks": fallbacks,
            "completion_rate": completions / total,
            "fallback_rate": fallbacks / total,
        }

    def get_stats_filtered(
        self,
        skill_id: str,
        ab_test_group: str | None = None,
    ) -> dict[str, Any]:
        """Compute aggregated stats via SQL aggregation.

        When ``ab_test_group`` is provided (not ``None``), filters to
        ONLY records tagged with that group — enabling A/B test-period
        isolation (W6).

        C2: ALWAYS excludes superseded records (``WHERE superseded =
        FALSE``). Superseded records are neutral outcomes from worker
        reuse and must not pollute the completion-rate signal.

        When ``ab_test_group`` is ``None``, includes ALL non-superseded
        records (general stats). When ``ab_test_group`` is a specific
        value, includes ONLY records tagged with that group.

        Args:
            skill_id: The skill whose stats to compute.
            ab_test_group: Optional A/B test period isolation UUID.
                ``None`` (default) returns stats across all
                non-superseded records; a specific UUID returns
                stats scoped to that A/B window only.

        Returns:
            Dict with keys: ``total``, ``selected``, ``applied``,
            ``completions``, ``fallbacks``, ``avg_iterations``,
            ``avg_duration``, ``completion_rate``, ``applied_rate``,
            ``fallback_rate``. All counts and rates default to ``0``
            / ``0.0`` when no rows match.
        """
        stmt = select(
            func.count(),
            func.sum(case((SkillUsageRecord.selected == True, 1), else_=0)),
            func.sum(case((SkillUsageRecord.applied == True, 1), else_=0)),
            func.sum(case((SkillUsageRecord.task_succeeded == True, 1), else_=0)),
            func.sum(case((SkillUsageRecord.fallback == True, 1), else_=0)),
            func.avg(SkillUsageRecord.iterations),
            func.avg(SkillUsageRecord.duration_seconds),
        ).where(
            SkillUsageRecord.skill_id == skill_id,
            SkillUsageRecord.superseded == False,  # noqa: E712
        )
        if ab_test_group is not None:
            stmt = stmt.where(
                SkillUsageRecord.ab_test_group == ab_test_group
            )
        with Session(self.engine) as session:
            row = session.exec(stmt).first()
        # `select(...)` with no GROUP BY always yields one aggregate row,
        # even when the underlying table is empty (all aggregates are
        # NULL/0). The minimal `row is None` guard below is purely
        # defensive — kept only for unexpected empty-result edge cases.
        if row is None:
            return _empty_stats()
        total, selected, applied, completions, fallbacks, avg_it, avg_dur = row
        total = int(total or 0)
        if total == 0:
            return _empty_stats()
        selected = int(selected or 0)
        applied = int(applied or 0)
        completions = int(completions or 0)
        fallbacks = int(fallbacks or 0)
        return {
            "total": total,
            "selected": selected,
            "applied": applied,
            "completions": completions,
            "fallbacks": fallbacks,
            "avg_iterations": float(avg_it) if avg_it is not None else 0.0,
            "avg_duration": float(avg_dur) if avg_dur is not None else 0.0,
            "completion_rate": completions / total,
            "applied_rate": applied / total,
            "fallback_rate": fallbacks / total,
        }

    def get_avg_usefulness(
        self,
        skill_id: str,
        min_samples: int = 5,
    ) -> Optional[tuple[float, int]]:
        """Return ``(avg_usefulness, sample_count)`` for a skill.

        Aggregates non-null ``feedback_usefulness`` scores over
        non-superseded usage records for ``skill_id``. Powers the
        ``low_usefulness`` trigger condition (Phase 5,
        2026-07-21) — agent-judged quality scores let the
        evolution pipeline catch skills that complete tasks
        successfully but are still subjectively unhelpful.

        Excludes SUPERSEDED rows (same convention as
        :meth:`get_stats_filtered` — they're neutral worker-reuse
        markers and must not pollute the signal).

        Only counts records where ``feedback_usefulness IS NOT
        NULL`` (the agent-judged score is optional). The
        ``min_samples`` parameter is a soft floor for callers —
        it does NOT filter the query, it just lets the caller
        distinguish "below the noise floor" from
        "above the noise floor" without re-issuing the count
        query. Return ``(0.0, 0)`` semantics are deliberately
        NOT used — when no scored records exist, returns
        ``None`` so callers can treat "no signal" separately
        from "average is zero".

        Args:
            skill_id: The skill to aggregate over.
            min_samples: Reserved for caller's noise floor
                handling. Not enforced server-side — kept on
                the signature so the trigger engine can pass
                its configured floor and rely on the count in
                the returned tuple.

        Returns:
            Tuple of ``(avg_usefulness: float,
            sample_count: int)`` when at least one scored
            record exists. ``None`` when no non-null
            ``feedback_usefulness`` rows are present (caller
            should treat as "no signal, don't fire").
        """
        del min_samples  # See docstring — noise floor lives at the caller.
        avg_expr = func.avg(SkillUsageRecord.feedback_usefulness)
        # Mirror the ``== True`` pattern used by
        # :meth:`get_stats_filtered` so the type checker sees a
        # ``ColumnElement[bool]`` predicate on the ``case`` overload
        # rather than the raw bool returned by ``.is_not(None)``.
        count_expr = func.sum(
            case(
                (
                    SkillUsageRecord.feedback_usefulness != None,  # noqa: E711
                    1,
                ),
                else_=0,
            )
        )
        stmt = select(avg_expr, count_expr).where(
            SkillUsageRecord.skill_id == skill_id,
            SkillUsageRecord.superseded == False,  # noqa: E712
        )
        with Session(self.engine) as session:
            row = session.exec(stmt).first()
        if row is None:
            return None
        avg_val, count_val = row
        count = int(count_val or 0)
        if count == 0:
            return None
        # ``avg`` may be Decimal under SQLAlchemy + SQLite/Postgres;
        # coerce to float for the engine's threshold comparison.
        return (float(avg_val) if avg_val is not None else 0.0, count)

    def get_global_averages(self) -> dict[str, float]:
        """Compute global avg iterations + duration across all records.

        Used as normalization baseline for composite score
        efficiency/speed. Excludes superseded rows (C2).

        Returns:
            Dict with ``avg_iterations`` and ``avg_duration`` floats.
            Both default to ``0.0`` when no non-superseded records
            exist (e.g. fresh database before any usage events).
        """
        stmt = select(
            func.avg(SkillUsageRecord.iterations),
            func.avg(SkillUsageRecord.duration_seconds),
        ).where(SkillUsageRecord.superseded == False)  # noqa: E712
        with Session(self.engine) as session:
            row = session.exec(stmt).one_or_none()
        if row is None:
            return {"avg_iterations": 0.0, "avg_duration": 0.0}
        avg_it, avg_dur = row
        return {
            "avg_iterations": float(avg_it) if avg_it is not None else 0.0,
            "avg_duration": float(avg_dur) if avg_dur is not None else 0.0,
        }

    def update_feedback(
        self,
        record_id: str,
        applied: bool,
        note: str,
        fallback: bool | None = None,
        usefulness: int | None = None,
        improvement_note: str | None = None,
    ) -> SkillUsageRecord | None:
        """Stamp feedback onto an existing usage record.

        Args:
            record_id: The record to update.
            applied: Whether the feedback was applied (``True``)
                or recorded-but-not-applied (``False``).
            note: Free-form note attached to the feedback.
            fallback: When provided (not None), sets the fallback flag
                based on worker judgment (Option C). None = no change.
            usefulness: Optional agent-judged quality score 1-10.
                ``None`` (default) = no change. Out-of-range values
                are clamped / rejected at the service layer; this
                method trusts the caller.
            improvement_note: Optional actionable suggestion text
                for improving the skill content. ``None`` (default)
                = no change. Empty string is treated as "explicit
                clear" (overwrites the column with ``""``); callers
                that want to preserve the existing value must pass
                ``None``.

        Returns:
            The updated SkillUsageRecord, or None if not found.
        """
        with Session(self.engine) as session:
            record = session.get(SkillUsageRecord, record_id)
            if record is None:
                logger.warning(
                    f"Skill usage record not found for feedback: id={record_id}"
                )
                return None
            record.feedback_applied = applied
            record.feedback_note = note
            # Mirror feedback_applied=True onto the ``applied`` column so
            # ``get_stats_filtered`` (which aggregates ``applied``) computes
            # ``applied_rate`` correctly. The record is created with
            # ``applied=False`` at insertion time (we don't know yet if the
            # skill was actually used); worker feedback is the confirmation
            # signal. Monotonic — never reset to False on later updates.
            if applied:
                record.applied = True
            if fallback is not None:
                record.fallback = fallback
            # New skill_feedback usefulness + improvement scoring columns
            # (2026-07-21). ``None`` = no change so callers can update one
            # without clobbering the other; explicit values (including 0
            # for usefulness or "" for improvement_note) overwrite the
            # stored value.
            if usefulness is not None:
                record.feedback_usefulness = usefulness
            if improvement_note is not None:
                record.feedback_improvement = improvement_note
            session.commit()
            session.refresh(record)
            logger.debug(
                f"Updated skill usage feedback: id={record_id}, "
                f"applied={applied}, fallback={fallback}, "
                f"usefulness={usefulness}, improvement_provided="
                f"{improvement_note is not None}"
            )
            return record

    def update_completion(
        self,
        record_id: str,
        task_succeeded: bool,
        iterations: int,
        duration_seconds: int,
        task_message: Optional[str] = None,
    ) -> SkillUsageRecord | None:
        """Stamp task-outcome signals onto an existing usage record.

        Companion to :meth:`update_feedback`. Used by the
        ``record_task_completion`` path when a usage record was
        already inserted by the feedback path (worker called
        ``skill_feedback`` before the completion hook ran, or the
        skill got injected via ``<meta>`` onto a child instance whose
        task pipeline is ``process_message`` and therefore never hits
        the job-queue metrics hook at all).

        Updates only the task-outcome columns — never touches
        ``feedback_applied`` / ``feedback_note`` so the agent's
        feedback signal is preserved verbatim. When the existing row
        is a SUPERSEDED marker (``superseded=True``), the method
        returns the row WITHOUT mutating it: a SUPERSEDED row
        represents "this skill was selected but immediately replaced
        — we don't actually know the task outcome", and a downstream
        completion event has no legitimate authority to flip it to
        ``task_succeeded=True``. Mutating the row would corrupt the
        audit trail (the row's meaning changes retroactively) while
        ``get_stats_filtered`` already excludes superseded rows from
        headline aggregation, so the headline metric is unaffected.

        ``task_message`` plumbing (CAPTURED fix): when the feedback
        path inserts a usage row on-miss (``skill_feedback`` landed
        before the completion hook), it can't know what the user
        asked — only the completion hook has that context. So we
        forward ``task_message`` here too. Both ``None`` (default)
        and the empty string ``""`` are no-ops: the column is left
        untouched. Only truthy values overwrite the column. This
        mirrors the INSERT path in :meth:`create`, where callers
        in ``skill_metrics_service`` coerce ``""`` → ``None``
        before insertion so the column stays ``NULL`` — the UPDATE
        path must be symmetric to avoid producing a row whose
        ``task_message`` is an empty string while a freshly
        inserted sibling would be ``NULL``.

        Args:
            record_id: The record to update.
            task_succeeded: True iff the task ended ``completed``.
            iterations: LLM iterations consumed. OVERWRITES the
                existing value — the completion hook is the only
                legitimate source of this signal.
            duration_seconds: Wall-clock duration. OVERWRITES.
            task_message: User-asked snapshot to forward to the
                CAPTURED flow. ``None`` (default) is a no-op so
                feedback-first paths that never learn the user's
                task don't get a clobbered NULL. Empty string
                (``""``) is also a no-op — it mirrors the INSERT
                path's ``""`` → ``NULL`` coercion in
                ``skill_metrics_service``, so both paths produce
                identical column state. Truthy values OVERWRITE
                the existing column.

        Returns:
            The updated :class:`SkillUsageRecord`, or ``None`` if
            no row with ``record_id`` exists.
        """
        with Session(self.engine) as session:
            record = session.get(SkillUsageRecord, record_id)
            if record is None:
                logger.warning(
                    f"Skill usage record not found for completion: "
                    f"id={record_id}"
                )
                return None
            if getattr(record, "superseded", False):
                # SUPERSEDED audit marker — leave untouched. See
                # docstring for the rationale. Return the row so
                # the caller's idempotency guard treats it as a
                # successful UPDATE (no INSERT, no double-count),
                # but no columns change.
                logger.debug(
                    f"update_completion: skipping SUPERSEDED row "
                    f"id={record_id} (preserving audit marker)"
                )
                session.refresh(record)
                return record
            record.task_succeeded = task_succeeded
            record.iterations = iterations
            record.duration_seconds = duration_seconds
            # task_message: only mutate when caller provided a
            # truthy value. ``None`` AND empty string ``""`` are
            # both no-ops — leave the existing column value alone.
            # The INSERT path in :meth:`create` (via the
            # ``skill_metrics_service`` callers) coerces ``""``
            # to ``None`` so the column stays ``NULL``; the UPDATE
            # path here must mirror that to keep both paths in
            # sync. The feedback path commonly inserts rows before
            # the completion hook has loaded ``task_message``, so
            # a None passthrough is essential there.
            if task_message:
                record.task_message = task_message
            session.commit()
            session.refresh(record)
            logger.debug(
                f"Updated skill usage completion: id={record_id}, "
                f"task_succeeded={task_succeeded}, iterations={iterations}"
            )
            return record

    def count_comparisons(self, ab_test_group: str) -> dict[str, int]:
        """Count usage records per skill in an A/B test group.

        Used by the A/B test winner-selection pipeline to
        compute the per-variant sample size for statistical
        comparison.

        Args:
            ab_test_group: The shared UUID grouping old + new
                variants.

        Returns:
            Dict mapping ``skill_id`` to usage record count.
            Empty dict when no skills belong to the group
            (caller should treat as "no test in progress").
        """
        with Session(self.engine) as session:
            # First get the skill IDs that belong to this group.
            id_stmt = select(Skill.id).where(Skill.ab_test_group == ab_test_group)
            skill_ids = list(session.exec(id_stmt))
            if not skill_ids:
                return {}
            # Then count usage records per skill_id in one
            # GROUP BY query. SQLModel's ``select(...).where(...).group_by(...)``
            # doesn't directly expose ``func.count(*)`` with
            # grouping in a portable way, so the implementation
            # uses raw SQL with bound parameters for the IN list.
            # Bound parameters make the IN list safe from SQL
            # injection — only the skill IDs we just queried
            # can appear here.
            placeholders = ", ".join(f":sid{i}" for i in range(len(skill_ids)))
            params: dict[str, Any] = {
                f"sid{i}": sid for i, sid in enumerate(skill_ids)
            }
            count_sql = text(
                f"SELECT skill_id, COUNT(*) FROM skill_usage_records "
                f"WHERE skill_id IN ({placeholders}) "
                f"GROUP BY skill_id"
            )
            result = session.execute(count_sql, params)
            rows = result.fetchall()
            session.commit()
            return {str(skill_id): int(count) for skill_id, count in rows}

    def get_applied_for_instance(
        self,
        instance_id: str,
    ) -> list[SkillUsageRecord]:
        """Return usage records for an instance with feedback applied.

        Used by the feedback rollup service to decide which
        skills on a given instance received actionable user
        feedback.

        Args:
            instance_id: The instance ID.

        Returns:
            List of :class:`SkillUsageRecord` rows for this
            instance with ``feedback_applied=True``. Empty list
            when no such record exists.
        """
        with Session(self.engine) as session:
            stmt = (
                select(SkillUsageRecord)
                .where(SkillUsageRecord.instance_id == instance_id)
                .where(SkillUsageRecord.feedback_applied == True)  # noqa: E712
            )
            return list(session.exec(stmt))

    def get_latest_for_skill_instance(
        self,
        skill_id: str,
        instance_id: str,
    ) -> SkillUsageRecord | None:
        """Fetch the most recent usage record for a skill + instance.

        Used by :class:`~daemon.services.skill_metrics_service.SkillMetricsService`
        ``record_feedback`` to locate the usage record to stamp
        the ``feedback_applied`` / ``feedback_note`` columns onto.
        The record is the most recent by ``created_at``; ties are
        broken by ``.first()`` (insertion order).

        Args:
            skill_id: The skill that was used.
            instance_id: The instance that triggered the skill.

        Returns:
            The most recent :class:`SkillUsageRecord` for the
            ``(skill_id, instance_id)`` pair, or ``None`` when no
            record exists yet.
        """
        with Session(self.engine) as session:
            stmt = (
                select(SkillUsageRecord)
                .where(SkillUsageRecord.skill_id == skill_id)
                .where(SkillUsageRecord.instance_id == instance_id)
                .order_by(col(SkillUsageRecord.created_at).desc())
                .limit(1)
            )
            return session.exec(stmt).first()

    def has_applied_for_instance(self, instance_id: str) -> bool:
        """Check whether any usage record for an instance has feedback applied.

        Cheaper alternative to
        :meth:`get_applied_for_instance` when the caller only
        needs a yes/no answer.

        .. note::
            **FEEDBACK-BASED; NOT A CAPTURE-GATE PREDICATE.**  This
            answers *"did a human/agent file feedback for this
            instance"* — it says nothing about whether the skill was
            genuinely evolved.  Capture attribution uses
            :meth:`has_genuinely_evolved_for_instance` (the
            three-conjunct OUTCOME-FIELDS predicate).  Kept intact for
            its existing feedback-rollup consumers.

        Args:
            instance_id: The instance ID.

        Returns:
            ``True`` iff at least one :class:`SkillUsageRecord`
            row exists for this instance with
            ``feedback_applied=True``.
        """
        with Session(self.engine) as session:
            stmt = (
                select(1)
                .select_from(SkillUsageRecord)
                .where(SkillUsageRecord.instance_id == instance_id)
                .where(SkillUsageRecord.feedback_applied == True)  # noqa: E712
                .limit(1)
            )
            return session.exec(stmt).first() is not None

    def has_genuinely_evolved_for_instance(self, instance_id: str) -> bool:
        """Whether a skill was GENUINELY EVOLVED on this instance.

        THE CAPTURE-GATE PREDICATE (LEADER RULING Q1 — the
        OUTCOME-FIELDS form).  A skill counts as genuinely evolved only
        when at least one of its usage records for this instance
        satisfies ALL THREE conjuncts::

            selected = TRUE AND task_succeeded = TRUE
            AND feedback_applied IS NOT NULL

        Why each conjunct is there:

        * ``selected`` — the record must be a real selection event;
        * ``task_succeeded`` — attribution may only ride a successful
          task (a failure teaches the opposite lesson);
        * ``feedback_applied IS NOT NULL`` — feedback EVIDENCE must
          exist (``NULL`` = never recorded).  Without this conjunct the
          measured false-eligible population is 3,457 rows (the 2026-11-09
          census window: ``selected AND task_succeeded AND
          feedback_applied IS NULL``); with it, the delta is 0 by
          construction.

        ``applied`` is deliberately NOT a conjunct: its only writer is
        the one-way latch in :meth:`update_feedback`, and
        :meth:`update_completion` never sets it, so it is a projection
        (and a stale one), not a signal.

        NOTE (population caveat, load-bearing for any count derived
        from this predicate): the population this predicate can ever
        see is *"succeeded instances that had >=1 selected/injected
        usage row"* — ``SkillMetricsService.record_task_completion``
        early-returns before the capture gate when no skill was
        injected.  A row count is therefore an UPPER BOUND on capture
        candidates, never a capture forecast.

        The separate ``feedback_applied = FALSE`` band (470 rows at the
        same census) is an HONEST NEGATIVE — feedback was evaluated and
        found not applicable.  It is ``IS NOT NULL``, so it counts as
        feedback evidence here; it is never conflated with the 3,457-row
        no-evidence window.

        Args:
            instance_id: The instance ID.

        Returns:
            ``True`` iff at least one usage record for this instance
            carries all three conjuncts.
        """
        with Session(self.engine) as session:
            stmt = (
                select(1)
                .select_from(SkillUsageRecord)
                .where(SkillUsageRecord.instance_id == instance_id)
                .where(SkillUsageRecord.selected == True)  # noqa: E712
                .where(SkillUsageRecord.task_succeeded == True)  # noqa: E712
                .where(SkillUsageRecord.feedback_applied.is_not(None))
                .limit(1)
            )
            return session.exec(stmt).first() is not None

    def find_stale_pending(self, threshold_iso: str) -> list[SkillUsageRecord]:
        """Return pending usage records older than the threshold.

        "Pending" = rows that look like they escaped finalization:
        ``task_succeeded=False``, ``applied=False``, ``iterations=0``,
        ``superseded=False``. The ``created_at`` string is ISO-8601 so
        lexicographic comparison against ``threshold_iso`` is correct
        provided both use UTC tz-aware ISO format.

        Args:
            threshold_iso: ISO-8601 cutoff string. Rows with
                ``created_at < threshold_iso`` are returned.

        Returns:
            List of :class:`SkillUsageRecord` rows matching the
            stale-pending filter. Empty when none match.
        """
        with Session(self.engine) as session:
            stmt = (
                select(SkillUsageRecord)
                .where(SkillUsageRecord.created_at < threshold_iso)
                .where(SkillUsageRecord.task_succeeded == False)  # noqa: E712
                .where(SkillUsageRecord.applied == False)  # noqa: E712
                .where(SkillUsageRecord.iterations == 0)
                .where(SkillUsageRecord.superseded == False)  # noqa: E712
            )
            return list(session.exec(stmt))

    def update_superseded(self, record_id: str) -> SkillUsageRecord | None:
        """Mark a usage record as superseded.

        Used by the orphan sweep to finalize stale pending rows
        that escaped the normal completion-hook flow. The
        ``superseded=True`` flag excludes the row from
        completion-rate aggregation but keeps it queryable for
        audit.

        Args:
            record_id: The usage record's UUID4 ID.

        Returns:
            The updated :class:`SkillUsageRecord`, or ``None`` if
            no row with that ID exists.
        """
        with Session(self.engine) as session:
            record = session.get(SkillUsageRecord, record_id)
            if record is None:
                logger.warning(
                    f"Skill usage record not found for superseded "
                    f"update: id={record_id}"
                )
                return None
            record.superseded = True
            session.commit()
            session.refresh(record)
            logger.debug(
                f"Marked skill usage record superseded: id={record_id}"
            )
            return record


# ============================================================
# SkillTriggerRepository
# ============================================================


class SkillTriggerRepository:
    """SQLModel-based repository for the ``skill_triggers`` table.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread``.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or
                PostgreSQL database.
        """
        self.engine = engine

    def create(
        self,
        name: str,
        condition_type: str,
        condition_json: dict[str, Any],
        action: str,
        project_id: Optional[str] = None,
    ) -> SkillTrigger:
        """Insert a new trigger rule.

        Args:
            name: Human-readable name.
            condition_type: Discriminator for ``condition_json``
                shape (``"keyword"``, ``"regex"``,
                ``"embedding_match"``, …).
            condition_json: Rule body. Type-specific.
            action: Free-form action string
                (``"select_skill:workflow-debug"``, …).
            project_id: Owning project (``None`` for a global
                trigger).

        Returns:
            The newly created :class:`SkillTrigger` instance.
        """
        trigger = SkillTrigger(
            name=name,
            condition_type=condition_type,
            condition_json=condition_json,
            action=action,
            project_id=project_id,
            created_at=_now_iso(),
        )
        with Session(self.engine) as session:
            session.add(trigger)
            session.commit()
            session.refresh(trigger)
            logger.info(
                f"Created skill trigger: id={trigger.id}, "
                f"name={name}, project_id={project_id}"
            )
            return trigger

    def get(self, trigger_id: str) -> SkillTrigger | None:
        """Fetch a trigger by its primary key.

        Args:
            trigger_id: The trigger's UUID4 ID.

        Returns:
            The :class:`SkillTrigger` instance, or ``None``.
        """
        with Session(self.engine) as session:
            return session.get(SkillTrigger, trigger_id)

    def list(
        self,
        project_id: Optional[str] = None,
        enabled_only: bool = True,
    ) -> list[SkillTrigger]:
        """List triggers.

        Args:
            project_id: Project filter. Per the spec, passing
                ``None`` here means "list global triggers"
                (where ``project_id IS NULL``); pass a string
                to scope to a specific project.
            enabled_only: If ``True`` (default), filter to
                ``is_enabled=True`` rows.

        Returns:
            List of :class:`SkillTrigger` instances. Empty
            when none match.
        """
        with Session(self.engine) as session:
            if project_id is None:
                stmt = select(SkillTrigger).where(
                    SkillTrigger.project_id.is_(None)
                )
            else:
                stmt = select(SkillTrigger).where(
                    SkillTrigger.project_id == project_id
                )
            if enabled_only:
                stmt = stmt.where(SkillTrigger.is_enabled == True)  # noqa: E712
            return list(session.exec(stmt))

    def update(
        self,
        trigger_id: str,
        **fields: Any,
    ) -> SkillTrigger | None:
        """Update fields on an existing trigger.

        Protected keys (``id``, ``created_at``) are silently
        dropped.

        Args:
            trigger_id: The trigger to update.
            **fields: Column values to overwrite.

        Returns:
            The updated :class:`SkillTrigger`, or ``None`` if
            no row with that ID exists.
        """
        protected = {"id", "created_at"}
        with Session(self.engine) as session:
            trigger = session.get(SkillTrigger, trigger_id)
            if trigger is None:
                logger.warning(
                    f"Skill trigger not found for update: id={trigger_id}"
                )
                return None
            for key, value in fields.items():
                if key in protected:
                    logger.warning(
                        f"Ignoring protected field in trigger update: "
                        f"id={trigger_id}, field={key}"
                    )
                    continue
                if not hasattr(trigger, key):
                    raise AttributeError(
                        f"SkillTrigger has no field {key!r}"
                    )
                setattr(trigger, key, value)
            session.commit()
            session.refresh(trigger)
            logger.info(f"Updated skill trigger: id={trigger_id}")
            return trigger

    def delete(self, trigger_id: str) -> bool:
        """Delete a trigger row.

        Args:
            trigger_id: The trigger to delete.

        Returns:
            ``True`` if a row was deleted, ``False`` if no row
            with that ID existed.
        """
        with Session(self.engine) as session:
            trigger = session.get(SkillTrigger, trigger_id)
            if trigger is None:
                logger.warning(
                    f"Skill trigger not found for delete: id={trigger_id}"
                )
                return False
            session.delete(trigger)
            session.commit()
            logger.info(f"Deleted skill trigger: id={trigger_id}")
            return True


# ============================================================
# SkillEmbeddingRepository
# ============================================================


class SkillEmbeddingRepository:
    """SQLModel-based repository for the ``skill_embeddings`` table.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread``.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or
                PostgreSQL database.
        """
        self.engine = engine

    def create(
        self,
        skill_id: str,
        trigger_query: str,
        embedding: list[float],
    ) -> SkillEmbedding:
        """Insert a new cached embedding.

        Args:
            skill_id: The skill this embedding is for.
            trigger_query: The source query text.
            embedding: Vector as a list of floats. Stored as a
                JSON array via
                :class:`~daemon.repositories.infra.types.JSONBType`
                — NOT BYTEA, NOT pickle.

        Returns:
            The newly created :class:`SkillEmbedding` instance.
        """
        row = SkillEmbedding(
            skill_id=skill_id,
            trigger_query=trigger_query,
            embedding=list(embedding),
            created_at=_now_iso(),
        )
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            logger.debug(
                f"Created skill embedding: id={row.id}, "
                f"skill_id={skill_id}"
            )
            return row

    def get_by_skill(self, skill_id: str) -> list[SkillEmbedding]:
        """List cached embeddings for a skill.

        Args:
            skill_id: The skill whose embeddings to fetch.

        Returns:
            List of :class:`SkillEmbedding` rows for the
            skill. Empty when none exist.
        """
        with Session(self.engine) as session:
            stmt = select(SkillEmbedding).where(
                SkillEmbedding.skill_id == skill_id
            )
            return list(session.exec(stmt))

    def delete_by_skill(self, skill_id: str) -> int:
        """Delete every cached embedding for a skill.

        Uses raw SQL via ``session.execute(text(...))`` because
        SQLModel's ``delete()`` constructor is awkward for
        batched deletes. The skill_id is bound as a parameter,
        so there's no SQL injection risk.

        Args:
            skill_id: The skill whose embeddings to clear.

        Returns:
            Number of rows deleted (``result.rowcount``).
        """
        with Session(self.engine) as session:
            stmt = text(
                "DELETE FROM skill_embeddings WHERE skill_id = :sid"
            )
            result = session.execute(stmt, {"sid": skill_id})
            session.commit()
            deleted = int(result.rowcount or 0)
            logger.debug(
                f"Deleted skill embeddings: skill_id={skill_id}, "
                f"count={deleted}"
            )
            return deleted

    def get_all_for_project(
        self,
        project_id: Optional[str],
    ) -> list[tuple[SkillEmbedding, str]]:
        """Bulk-load embeddings for a project's skills.

        Implementation: loads every embedding, then bulk-fetches
        their owning skills to filter by ``project_id``. This
        is acceptable for the daemon's small embedding table
        (hundreds of rows typical) and avoids per-row N+1
        queries.

        For ``project_id=None``, returns all embeddings across
        every skill (no filter applied).

        Args:
            project_id: Project ID to scope to, or ``None``
                for "no project filter" (load every
                embedding across every skill).

        Returns:
            List of ``(SkillEmbedding, skill_id)`` tuples
            matching the filter.
        """
        with Session(self.engine) as session:
            all_embeddings = list(session.exec(select(SkillEmbedding)))
            if not all_embeddings:
                return []
            skill_ids = list({emb.skill_id for emb in all_embeddings})
            skill_stmt = select(Skill).where(Skill.id.in_(skill_ids))
            skills = list(session.exec(skill_stmt))
            skills_by_id = {s.id: s for s in skills}

            if project_id is None:
                # No project filter — return every embedding.
                return [(emb, emb.skill_id) for emb in all_embeddings]

            # Filter to embeddings whose owning skill belongs
            # to the requested project. Skills with
            # ``project_id IS NULL`` are excluded by the
            # strict-equality check below — call sites that
            # want "global skills included" should pass
            # ``project_id=None``.
            return [
                (emb, emb.skill_id)
                for emb in all_embeddings
                if skills_by_id.get(emb.skill_id) is not None
                and skills_by_id[emb.skill_id].project_id == project_id
            ]


# ============================================================
# SkillABTestRepository
# ============================================================


class SkillABTestRepository:
    """SQLModel-based repository for the ``skill_ab_tests`` table.

    The A/B test lifecycle:

    1. :meth:`create_ab_test` registers a new test group with
       ``comparisons=0``, ``extension_count=0``, and an unset
       ``resolved_at``.
    2. Each feedback event for either variant bumps
       ``comparisons`` via
       :meth:`increment_comparison`.
    3. The test can be extended via
       :meth:`increment_extension` to gather more data when
       statistical significance isn't reached at the planned
       deadline.
    4. :meth:`resolve` sets ``resolved_at`` and
       ``winner_skill_id`` when a winner is chosen.

    Both ``increment_*`` methods use raw SQL UPDATE to avoid the
    read-modify-write race under concurrent feedback ingestion.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread``.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or
                PostgreSQL database.
        """
        self.engine = engine

    def create_ab_test(
        self,
        ab_test_group: str,
        skill_id_old: str,
        skill_id_new: str,
    ) -> SkillABTest:
        """Register a new A/B test.

        Args:
            ab_test_group: Shared UUID grouping old + new
                variants.
            skill_id_old: The incumbent (baseline) skill.
            skill_id_new: The candidate (new) skill.

        Returns:
            The newly created :class:`SkillABTest` instance.
        """
        test = SkillABTest(
            ab_test_group=ab_test_group,
            skill_id_old=skill_id_old,
            skill_id_new=skill_id_new,
            extension_count=0,
            comparisons=0,
            created_at=_now_iso(),
        )
        with Session(self.engine) as session:
            session.add(test)
            session.commit()
            session.refresh(test)
            logger.info(
                f"Created skill A/B test: id={test.id}, "
                f"ab_test_group={ab_test_group}, "
                f"old={skill_id_old}, new={skill_id_new}"
            )
            return test

    def get_by_group(self, ab_test_group: str) -> SkillABTest | None:
        """Fetch a test by its group UUID.

        Note: there should be exactly one row per
        ``ab_test_group`` (created by
        :meth:`create_ab_test`). The query uses ``.first()`` so
        it tolerates accidental duplicates gracefully.

        Args:
            ab_test_group: The shared UUID grouping old + new
                variants.

        Returns:
            The :class:`SkillABTest` instance, or ``None`` if
            no row matches.
        """
        with Session(self.engine) as session:
            stmt = select(SkillABTest).where(
                SkillABTest.ab_test_group == ab_test_group
            )
            return session.exec(stmt).first()

    def increment_comparison(self, ab_test_group: str) -> None:
        """Atomically bump ``comparisons`` for a test group.

        Uses raw SQL ``UPDATE comparisons = comparisons + 1`` so
        concurrent feedback events can't lose increments to a
        read-modify-write race. The ``ab_test_group`` value is
        bound, so there's no SQL injection risk.

        Args:
            ab_test_group: The shared UUID of the test.
        """
        with Session(self.engine) as session:
            session.execute(
                text(
                    "UPDATE skill_ab_tests "
                    "SET comparisons = comparisons + 1 "
                    "WHERE ab_test_group = :g"
                ),
                {"g": ab_test_group},
            )
            session.commit()
            logger.debug(
                f"Incremented skill A/B test comparison: "
                f"ab_test_group={ab_test_group}"
            )

    def increment_extension(self, ab_test_group: str) -> None:
        """Atomically bump ``extension_count`` for a test group.

        Uses raw SQL ``UPDATE extension_count = extension_count
        + 1`` so concurrent extension requests can't lose
        increments to a read-modify-write race.

        Args:
            ab_test_group: The shared UUID of the test.
        """
        with Session(self.engine) as session:
            session.execute(
                text(
                    "UPDATE skill_ab_tests "
                    "SET extension_count = extension_count + 1 "
                    "WHERE ab_test_group = :g"
                ),
                {"g": ab_test_group},
            )
            session.commit()
            logger.debug(
                f"Incremented skill A/B test extension: "
                f"ab_test_group={ab_test_group}"
            )

    def resolve(
        self,
        ab_test_group: str,
        winner_skill_id: str,
    ) -> SkillABTest | None:
        """Mark a test as resolved with a winning variant.

        Sets ``resolved_at`` to the current time and
        ``winner_skill_id`` to the chosen variant. The caller
        is responsible for ensuring ``winner_skill_id`` is one
        of ``skill_id_old`` / ``skill_id_new`` — the repository
        does not validate that constraint.

        Args:
            ab_test_group: The shared UUID of the test.
            winner_skill_id: The skill ID of the winning
                variant.

        Returns:
            The updated :class:`SkillABTest`, or ``None`` if
            no test with that group exists.
        """
        with Session(self.engine) as session:
            test = session.exec(
                select(SkillABTest).where(
                    SkillABTest.ab_test_group == ab_test_group
                )
            ).first()
            if test is None:
                logger.warning(
                    f"Skill A/B test not found for resolve: "
                    f"ab_test_group={ab_test_group}"
                )
                return None
            test.resolved_at = _now_iso()
            test.winner_skill_id = winner_skill_id
            session.commit()
            session.refresh(test)
            logger.info(
                f"Resolved skill A/B test: ab_test_group={ab_test_group}, "
                f"winner_skill_id={winner_skill_id}"
            )
            return test

    def resolve_atomic(
        self,
        ab_test_group: str,
        winner_skill_id: str,
        loser_skill_id: str,
        *,
        require_zero_comparisons: bool = False,
        extra_deactivate_ids: list[str] | None = None,
    ) -> bool:
        """CAS-guarded, SINGLE-TRANSACTION A/B resolution.

        The three terminal mutations of a resolution —

        1. the pair row (``resolved_at`` + ``winner_skill_id``),
        2. the loser skill (``is_active=False``, ``status='inactive'``,
           ``ab_test_group`` RETAINED),
        3. the winner skill (``ab_test_group`` cleared,
           ``status='active'``, ``is_active=True`` — F2: the winner is
           explicitly RE-SERVABLE; the loser write deactivates so the
           winner write must re-activate) —

        are applied inside ONE session / ONE transaction. The pair
        row is claimed with a compare-and-set UPDATE whose predicate
        is ``resolved_at IS NULL`` (plus ``comparisons = 0`` when
        ``require_zero_comparisons`` is set). A CAS loser applies
        NOTHING: the transaction is rolled back and ``False`` is
        returned (exactly-once resolution).

        Why this shape (the pre-fix service ran the three mutations
        as three independent ``asyncio.gather`` transactions): a
        mid-flight failure left the pair HALF resolved — the pair row
        written while the winner stayed bound to the group, or the
        loser deactivated while the winner was never re-activated.

        Args:
            ab_test_group: The shared UUID of the test.
            winner_skill_id: The winning variant's skill id.
            loser_skill_id: The losing variant's skill id.
            require_zero_comparisons: When True the CAS predicate also
                requires ``comparisons = 0`` — the zero-traffic guard.
                A pair whose counter moved since it was read loses the
                CAS and is NEVER resolved on traffic.

        Returns:
            ``True`` when this caller won the CAS (mutations
            committed), ``False`` when the CAS was lost (zero
            mutations applied).

        Raises:
            Exception: any DB error propagates — the session context
                manager rolls the transaction back, so a mid-transaction
                failure leaves ZERO partial mutations.
        """
        now = _now_iso()
        with Session(self.engine) as session:
            stmt = (
                update(SkillABTest)
                .where(SkillABTest.ab_test_group == ab_test_group)
                .where(SkillABTest.resolved_at.is_(None))
            )
            if require_zero_comparisons:
                stmt = stmt.where(SkillABTest.comparisons == 0)
            stmt = stmt.values(
                resolved_at=now, winner_skill_id=winner_skill_id,
            )
            result = session.execute(stmt)
            if result.rowcount != 1:
                # CAS lost — the pair was resolved concurrently (or its
                # counter moved). NOTHING is mutated.
                session.rollback()
                logger.info(
                    "Skill A/B CAS lost: ab_test_group=%s (rowcount=%s) "
                    "— no mutation performed",
                    ab_test_group,
                    result.rowcount,
                )
                return False

            loser = session.get(Skill, loser_skill_id)
            if loser is None:
                logger.warning(
                    "Skill A/B resolve: loser skill not found: id=%s "
                    "(pair still resolved)",
                    loser_skill_id,
                )
            else:
                loser.is_active = False
                loser.status = "inactive"
                loser.updated_at = now

            winner = session.get(Skill, winner_skill_id)
            if winner is None:
                logger.warning(
                    "Skill A/B resolve: winner skill not found: id=%s "
                    "(pair still resolved)",
                    winner_skill_id,
                )
            else:
                # Step 2 invariant: promoting the winner to active must
                # not leave a second serving head in the same family.
                stmt = (
                    select(Skill)
                    .where(Skill.project_id == winner.project_id)
                    .where(Skill.name == winner.name)
                    .where(Skill.status == "active")
                    .where(Skill.is_active == True)  # noqa: E712
                    .where(Skill.id != winner.id)
                )
                others = [
                    r for r in session.exec(stmt)
                    if r.id not in (extra_deactivate_ids or [])
                ]
                if others:
                    rows_desc = ", ".join(
                        f"id={r.id} version={_skill_version_from_content(r.content)} "
                        f"gen={r.generation}" for r in others
                    )
                    winner_desc = (
                        f"id={winner.id} "
                        f"version={_skill_version_from_content(winner.content)} "
                        f"gen={winner.generation}"
                    )
                    raise ActiveSkillConflictError(
                        f"Active skill conflict for name={winner.name!r} "
                        f"project_id={winner.project_id!r}: resolving to "
                        f"active would leave two serving heads. "
                        f"Conflicting rows: {rows_desc}. "
                        f"Winner being promoted: {winner_desc}",
                        conflicts=(
                            _conflict_rows(others, role="incumbent")
                            + _conflict_rows([winner], role="winner")
                        ),
                    )
                winner.ab_test_group = None
                winner.status = "active"
                # F2 (2026-11-26): the winner write MUST also restore
                # servability. The loser write below sets
                # ``is_active=False``; the winner side historically
                # wrote ONLY ``ab_test_group``/``status`` — leaving the
                # crowned variant ``is_active`` as-is (``False`` for a
                # challenger that entered the pair via the deactivate-
                # heavy promotion flow) and the resolution terminal
                # state asymmetric. Same transaction, same commit.
                winner.is_active = True
                winner.updated_at = now

            # Extra deactivations (e.g. the stale control arm in the
            # corrective flow) run in the SAME transaction so a failure
            # rolls everything back instead of leaving a duplicate.
            #
            # W-1 (2026-12-19): the extra ids are validated against
            # the PAIR's own arms — a caller may not deactivate an
            # arbitrary family row, only an arm of THIS test group.
            # The corrective flow's stale control IS the pair's other
            # arm, so the arm rule covers it; the explicitly named
            # corrective sibling is accepted as well (it is the pair's
            # remaining arm by construction).
            pair_row = session.exec(
                select(SkillABTest).where(
                    SkillABTest.ab_test_group == ab_test_group
                )
            ).first()
            pair_arms = {
                str(getattr(pair_row, "skill_id_old", "") or ""),
                str(getattr(pair_row, "skill_id_new", "") or ""),
            } if pair_row is not None else set()
            pair_arms.discard("")
            for extra_id in (extra_deactivate_ids or []):
                if not extra_id or extra_id == winner_skill_id:
                    continue
                extra_row = session.get(Skill, extra_id)
                if extra_row is None:
                    continue
                # Family scoping: an extra id must belong to the same
                # (name, project_id) family as the winner. Refuse a
                # foreign id so a caller cannot deactivate an arbitrary
                # (possibly other-project) row through this path.
                if (
                    extra_row.name != winner.name
                    or extra_row.project_id != winner.project_id
                ):
                    raise ActiveSkillConflictError(
                        f"Active skill conflict: extra_deactivate id="
                        f"{extra_id} is not in the same family as winner "
                        f"(name={winner.name!r}, "
                        f"project_id={winner.project_id!r}); "
                        f"foreign row name={extra_row.name!r}, "
                        f"project_id={extra_row.project_id!r}",
                        conflicts=_conflict_rows([extra_row]),
                    )
                # W-1 arm rule: the id must be one of THIS pair's two
                # arms (the explicitly named corrective sibling is the
                # pair's other arm, so it is covered).
                if pair_arms and extra_id not in pair_arms:
                    raise ActiveSkillConflictError(
                        f"Active skill conflict: extra_deactivate id="
                        f"{extra_id} is not an arm of ab_test_group="
                        f"{ab_test_group!r} (arms: "
                        f"{sorted(pair_arms)})",
                        conflicts=_conflict_rows([extra_row]),
                    )
                extra_row.is_active = False
                extra_row.status = "inactive"
                extra_row.updated_at = now

            session.commit()
            logger.info(
                "Resolved skill A/B test (atomic CAS): ab_test_group=%s, "
                "winner_skill_id=%s, loser_skill_id=%s",
                ab_test_group,
                winner_skill_id,
                loser_skill_id,
            )
            return True

    def get_active_tests(
        self,
        project_id: Optional[str] = None,
    ) -> list[SkillABTest]:
        """List unresolved tests.

        Per the spec, the ``project_id`` arg is reserved for
        future use — the ``skill_ab_tests`` table has no
        ``project_id`` column. The current implementation only
        filters by ``resolved_at IS NULL``.

        Args:
            project_id: Reserved for future use (no-op at
                the table layer today).

        Returns:
            List of :class:`SkillABTest` rows with
            ``resolved_at IS NULL``. Empty when no test is
            running.
        """
        del project_id  # Reserved for future use; see docstring.
        with Session(self.engine) as session:
            stmt = select(SkillABTest).where(
                SkillABTest.resolved_at.is_(None)
            )
            return list(session.exec(stmt))
