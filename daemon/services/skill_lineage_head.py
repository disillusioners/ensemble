"""Lineage-head resolution for a skill NAME + the STALE-INJECTION guard.

THE TRAP THIS MODULE EXISTS TO CATCH
-------------------------------------
A skill NAME can carry SEVERAL ``skills`` rows, spread over SEVERAL
project scopes, each with its own ``generation`` and its own body. The
auto-load injection seam (``daemon/services/context_messages.py`` ->
``_build_auto_load_block``) serves ONE of them — the project-scoped
``generation=0`` row that ``SkillCloneService`` materializes for the
project being talked to.

The trap: the row that gets INJECTED is not necessarily the row that
carries the NEWEST body of that skill name. The lineage head can live
in ANOTHER project scope (the ``__system_default__`` scope the
evolution pipeline writes into) at a HIGHER generation with a HIGHER
``version:`` in its frontmatter. The injected body is then a stale
revision and NOTHING in the serving path says so — the agent reads an
out-of-date policy as if it were current.

THE RESOLUTION RULE (fixed, not configurable)
---------------------------------------------
The LINEAGE HEAD for a skill NAME is the candidate with the MAXIMUM
VERSION among:

* (a) EVERY ``skills`` row with that name, ACROSS ALL project scopes
      (:meth:`SkillRepository.list_by_name_all_scopes` — name ONLY, no
      ``project_id`` / ``status`` / ``is_active`` filter), and
* (b) the ``skill_bank`` template row for that name, when one exists.

``version`` is the ``version:`` value in the row's CONTENT FRONTMATTER.
There is NO version column on ``skills``. A row whose frontmatter has
NO parseable version is EXCLUDED from candidacy — unknown is never
"newer", so an unparseable row can never become the head and can never
raise.

Tie-break: ``generation`` DESC, then ``created_at`` DESC, then ``id``
ASC — a deterministic answer for a name with several equal-version
rows.

MAX-VERSION, NOT MAX-GENERATION
-------------------------------
The head is the newest VERSION, not the biggest generation number. A
newer revision seeded into ``generation=0`` IS the head even when a
higher generation still carries an older version. Generation only
breaks ties between rows that carry the SAME version.

THE GUARD (loud, additive, non-fatal)
-------------------------------------
When the version of the row being SERVED is STRICTLY LESS than the
head's version, the injection seam does all three:

1. logs at ERROR level,
2. increments a counter, and
3. renders a VISIBLE MARKER line into the auto-load block.

The marker is ADDITIVE: it never removes, truncates, replaces or
blocks the skill body.

HARD FENCES
-----------
* The RESOLVER (``resolve_head_for_name``) raises ``HeadResolutionError``
  when the lookup cannot run or fails; it returns ``None`` ONLY for a
  lookup that ran with zero candidates. Never log-and-return-None.
* The GUARD (``check_injected_skill_staleness``) NEVER raises out of
  the injection seam.
* A guard failure (DB error, unparseable content, a repository that
  does not expose the cross-scope lister) degrades to a WARNING log
  and NO marker — never a crash, never a blocked message assembly.
* The failure path logs no traceback.

THE COUNTER
-----------
``skill_injection_stale_version_served_total`` follows the house
pattern of ``daemon/services/skill_injection_metrics.py`` — a
lock-guarded module total, a never-raising ``record_*``, and
``get_*`` / ``reset_*`` readers. It is deliberately NOT folded into
that module: that file is owned by another lane, and the counter name
has a different meaning (a stale body was SERVED — not a deactivated
body, not a declared-disposition exclusion).
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional

import yaml

logger = logging.getLogger(__name__)

#: The greppable, STABLE marker prefix. Operators grep for this exact
#: literal; it is pinned by a literal-string assertion in the unit
#: tests (never a loose regex).
STALE_SKILL_VERSION_MARKER = "[STALE SKILL VERSION]"

#: The counter name — a stale (behind-the-head) body was SERVED at the
#: injection seam.
SKILL_INJECTION_STALE_VERSION_SERVED_TOTAL: str = (
    "skill_injection_stale_version_served_total"
)

# ================================================================
# Head resolution failure — closed typed exception (URGENT #6-REPAIR)
# ================================================================
#
# ``resolve_head_for_name`` raises this when the lookup cannot run or
# fails. It returns ``None`` ONLY when the lookup ran and found zero
# candidates. The GUARD (``check_injected_skill_staleness``) still
# never raises — it catches this and degrades to ``guard_failure``.

#: Reason code: there is no skill repository to read from.
NO_REPOSITORY = "no_repository"
REASON_NO_REPOSITORY = NO_REPOSITORY
HEAD_RESOLUTION_NO_REPOSITORY = NO_REPOSITORY

#: Reason code: the repository does not expose the cross-scope lister
#: that the head rule requires.
NO_CROSS_SCOPE_LISTER = "no_cross_scope_lister"
REASON_NO_CROSS_SCOPE_LISTER = NO_CROSS_SCOPE_LISTER
HEAD_RESOLUTION_NO_CROSS_SCOPE_LISTER = NO_CROSS_SCOPE_LISTER

#: Reason code: the read itself failed (lister raised, bank getter
#: raised, or rows were non-iterable).
READ_FAILED = "read_failed"
REASON_READ_FAILED = READ_FAILED
HEAD_RESOLUTION_READ_FAILED = READ_FAILED


class HeadResolutionError(RuntimeError):
    """Raised when a head lookup cannot run or fails.

    Carries a closed ``reason`` code (one of :data:`NO_REPOSITORY`,
    :data:`NO_CROSS_SCOPE_LISTER`, :data:`READ_FAILED`). ``None`` is
    returned by :func:`resolve_head_for_name` ONLY when the lookup ran
    and found zero candidates.
    """

    def __init__(self, reason=None, message=None, *, reason_code=None):
        if reason_code is not None:
            reason = reason_code
        if reason is None:
            reason = READ_FAILED
        self.reason = reason
        super().__init__(message if message is not None else reason)


#: YAML frontmatter block at the very start of a skill body.
_FRONTMATTER_RE = re.compile(
    r"^---\s*\n(?P<yaml>.*?)\n---\s*\n",
    re.DOTALL,
)

#: A TOP-LEVEL ``version:`` line inside the frontmatter block.
_VERSION_LINE_RE = re.compile(
    r"^version\s*:\s*(?P<value>.+?)\s*$",
    re.MULTILINE,
)

#: A USABLE version — digits and dots, optionally prefixed with ``v``
#: and optionally carrying a pre-release / build suffix. A value that
#: does not match (e.g. ``[unclosed`` from a malformed frontmatter, or
#: ``draft``) is NOT a version: the row is EXCLUDED from candidacy
#: rather than allowed to win the head slot with garbage.
_VERSION_SHAPE_RE = re.compile(
    r"^v?\d+(?:\.\d+)*(?:[-+][0-9A-Za-z][0-9A-Za-z.+-]*)?$"
)


# ================================================================
# The counter — house pattern (lock-guarded total, never raises)
# ================================================================

_total_stale_version_served: int = 0
_lock = threading.Lock()


def record_stale_version_served(
    *,
    skill_id: Optional[str] = None,
    skill_name: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    """Record one stale (behind-the-head) body served at the seam.

    Mirrors ``skill_injection_metrics.record_deactivated_refused``: one
    lock-guarded bump, one structured log line, never raises.

    Returns:
        The new total (``0`` when the bump itself failed).
    """
    global _total_stale_version_served
    try:
        with _lock:
            _total_stale_version_served += 1
            new_total = _total_stale_version_served
        logger.info(
            "%s=%d skill_id=%s skill_name=%s reason=%s",
            SKILL_INJECTION_STALE_VERSION_SERVED_TOTAL,
            new_total,
            (skill_id or "-")[:8],
            skill_name or "-",
            reason or "-",
        )
        return new_total
    except Exception as exc:  # pragma: no cover — observability only
        logger.debug(
            "skill-lineage-head counter failed (non-fatal): %s", exc
        )
        return 0


def get_stale_version_served_total() -> int:
    """Current total (test / observability read)."""
    with _lock:
        return _total_stale_version_served


def reset_stale_version_served_total() -> None:
    """Zero the counter. Test-scoped helper — not for production use."""
    global _total_stale_version_served
    with _lock:
        _total_stale_version_served = 0


# ================================================================
# Version parsing
# ================================================================


def _clean_version_literal(raw: str) -> Optional[str]:
    """Normalize a raw ``version:`` value. Never raises."""
    value = (raw or "").strip()
    if not value:
        return None
    # Strip an inline YAML comment (``1.1.0  # note``).
    hash_at = value.find(" #")
    if hash_at != -1:
        value = value[:hash_at].strip()
    # Strip symmetric quotes.
    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in ("'", '"')
    ):
        value = value[1:-1].strip()
    return value or None


def parse_frontmatter_version(content: Any) -> Optional[str]:
    """Extract the ``version:`` value from a skill body's frontmatter.

    Args:
        content: The raw skill body (markdown + optional YAML
            frontmatter).

    Returns:
        The version string, or ``None`` when the body has no
        frontmatter, no ``version:`` key, or an unusable value. NEVER
        raises — an unparseable body is EXCLUDED from candidacy, not an
        error.
    """
    if not isinstance(content, str) or not content:
        return None
    match = _FRONTMATTER_RE.match(content)
    if match is None:
        return None
    block = match.group("yaml")

    # The literal text of the ``version:`` line — the source of truth
    # for a version that YAML would coerce to a number (``1.10`` would
    # otherwise become the float ``1.1``).
    literal: Optional[str] = None
    line = _VERSION_LINE_RE.search(block)
    if line is not None:
        literal = _clean_version_literal(line.group("value"))

    try:
        parsed = yaml.safe_load(block)
    except Exception:
        parsed = None

    if isinstance(parsed, dict) and "version" in parsed:
        value = parsed["version"]
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned and _VERSION_SHAPE_RE.match(cleaned):
                return cleaned
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            # YAML coerced a numeric-looking version — keep the literal.
            if literal and _VERSION_SHAPE_RE.match(literal):
                return literal
    # Final fallback: the raw version line (covers malformed YAML blocks).
    if literal and _VERSION_SHAPE_RE.match(literal):
        return literal
    return None


def version_sort_key(version: Any) -> tuple[int, ...]:
    """A comparable key for a version string. Higher == newer.

    Dotted numeric components compare NUMERICALLY (``1.10`` > ``1.9``),
    a missing component is ``0`` (``1.2`` == ``1.2.0``), and a
    non-numeric component sorts BELOW a numeric one (so ``1.1.0-rc1``
    sorts before ``1.1.0``).
    """
    text = str(version or "").strip()
    if text[:1] in ("v", "V"):
        text = text[1:]
    parts: list[int] = []
    for chunk in text.split("."):
        chunk = chunk.strip()
        if chunk.isdigit():
            parts.append(int(chunk))
        else:
            parts.append(-1)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts)


def compare_versions(left: Any, right: Any) -> int:
    """Compare two versions.

    Returns:
        ``-1`` when ``left`` is OLDER than ``right``, ``0`` when they
        are equal, ``+1`` when ``left`` is NEWER.
    """
    left_key = version_sort_key(left)
    right_key = version_sort_key(right)
    if left_key < right_key:
        return -1
    if left_key > right_key:
        return 1
    return 0


# ================================================================
# Candidates + the PURE resolver
# ================================================================


@dataclass(frozen=True)
class HeadCandidate:
    """One candidate for the lineage head of a skill NAME.

    Attributes:
        version: The ``version:`` value parsed from the row's content
            frontmatter. Never empty.
        skill_id: The row's primary key (``None`` when unknown).
        generation: The row's generation number (``0`` for rows that
            carry no generation, e.g. a bank template).
        created_at: The row's creation timestamp (ISO-8601 string).
        source: ``"skill"`` for a ``skills`` row, ``"skill_bank"`` for a
            bank template.
    """

    version: str
    skill_id: Optional[str] = None
    generation: int = 0
    created_at: str = ""
    source: str = "skill"


def build_candidate(row: Any, source: str = "skill") -> Optional[HeadCandidate]:
    """Build a :class:`HeadCandidate` from a row.

    Args:
        row: Any object exposing ``content`` (and optionally ``id``,
            ``generation``, ``created_at``) — a :class:`Skill` or a
            :class:`SkillBankItem`.
        source: Label for the candidate's origin.

    Returns:
        The candidate, or ``None`` when the row carries NO parseable
        version — such a row is EXCLUDED from candidacy, never an
        error.
    """
    version = parse_frontmatter_version(getattr(row, "content", None))
    if not version:
        return None
    try:
        generation = int(getattr(row, "generation", 0) or 0)
    except (TypeError, ValueError):
        generation = 0
    return HeadCandidate(
        version=version,
        skill_id=getattr(row, "id", None),
        generation=generation,
        created_at=str(getattr(row, "created_at", "") or ""),
        source=source,
    )


def _candidate_beats(candidate: HeadCandidate, incumbent: HeadCandidate) -> bool:
    """True when ``candidate`` outranks ``incumbent``.

    Primary: MAX VERSION. Ties: ``generation`` DESC, ``created_at``
    DESC, ``id`` ASC.
    """
    version_cmp = compare_versions(candidate.version, incumbent.version)
    if version_cmp != 0:
        return version_cmp > 0
    if candidate.generation != incumbent.generation:
        return candidate.generation > incumbent.generation
    if candidate.created_at != incumbent.created_at:
        return candidate.created_at > incumbent.created_at
    # Final tie-break: the SMALLEST id wins (id ASC).
    return (candidate.skill_id or "") < (incumbent.skill_id or "")


def resolve_lineage_head(
    candidates: Sequence[HeadCandidate],
) -> Optional[HeadCandidate]:
    """Resolve the lineage head of a skill NAME. PURE.

    Args:
        candidates: The candidates for ONE skill name — every
            ``skills`` row with that name across all project scopes,
            plus the bank template row when one exists.

    Returns:
        The head candidate, or ``None`` when there is no candidate at
        all.
    """
    head: Optional[HeadCandidate] = None
    for candidate in candidates or ():
        if candidate is None:
            continue
        if head is None or _candidate_beats(candidate, head):
            head = candidate
    return head


# ================================================================
# The guard
# ================================================================


@dataclass(frozen=True)
class StaleCheck:
    """The outcome of one stale-injection check.

    Attributes:
        stale: True iff the served row is STRICTLY behind the head.
        skill_name: The skill name that was checked.
        injected_version: The version of the row being served
            (``None`` when it could not be parsed).
        head_version: The head's version (``None`` when there is no
            head).
        head_skill_id: The head's row id (``None`` when unknown).
        reason: Why the check reached its verdict — a stable token.
    """

    stale: bool
    skill_name: str = ""
    injected_version: Optional[str] = None
    head_version: Optional[str] = None
    head_skill_id: Optional[str] = None
    reason: str = ""


def resolve_head_for_name(
    name: str,
    *,
    skill_repo: Any,
    skill_bank_repo: Any = None,
) -> Optional[HeadCandidate]:
    """Resolve the lineage head for a skill NAME from the repositories.

    Reads (a) every ``skills`` row with that name ACROSS ALL project
    scopes and (b) the ``skill_bank`` template row for that name.

    Raises :class:`HeadResolutionError` when the lookup cannot run or
    fails (no repository, no cross-scope lister, or a read error).
    Returns ``None`` ONLY when the lookup ran and found zero
    candidates.
    """
    if skill_repo is None:
        raise HeadResolutionError(
            NO_REPOSITORY,
            "skill-lineage-head: no skill repository — head resolution "
            "cannot run for name=%s" % name,
        )
    try:
        lister = getattr(skill_repo, "list_by_name_all_scopes", None)
        if lister is None:
            raise HeadResolutionError(
                NO_CROSS_SCOPE_LISTER,
                "skill-lineage-head: skill repository does not expose "
                "list_by_name_all_scopes — head resolution cannot run for "
                "name=%s" % name,
            )

        candidates: list[HeadCandidate] = []
        for row in lister(name) or ():
            candidate = build_candidate(row, source="skill")
            if candidate is not None:
                candidates.append(candidate)

        if skill_bank_repo is not None:
            getter = getattr(
                skill_bank_repo, "get_by_name_any_agent", None
            )
            if getter is not None:
                bank_row = getter(name)
                if bank_row is not None:
                    bank_candidate = build_candidate(
                        bank_row, source="skill_bank"
                    )
                    if bank_candidate is not None:
                        candidates.append(bank_candidate)

        return resolve_lineage_head(candidates)
    except HeadResolutionError:
        raise
    except Exception as exc:
        raise HeadResolutionError(
            READ_FAILED,
            "skill-lineage-head: head resolution failed for name=%s: %s"
            % (name, exc),
        ) from exc


def check_injected_skill_staleness(
    *,
    skill: Any,
    skill_repo: Any,
    skill_bank_repo: Any = None,
) -> StaleCheck:
    """Check whether the row being SERVED is behind the lineage head.

    NEVER raises. On any internal failure the returned check is
    ``stale=False`` (no marker) and a WARNING is logged.

    Args:
        skill: The row being served (the injected revision).
        skill_repo: The ``skills`` repository.
        skill_bank_repo: The ``skill_bank`` repository (optional — the
            bank template is a candidate when it exists).
    """
    name = str(getattr(skill, "name", "") or "")
    injected_version = parse_frontmatter_version(
        getattr(skill, "content", None)
    )
    try:
        head = resolve_head_for_name(
            name,
            skill_repo=skill_repo,
            skill_bank_repo=skill_bank_repo,
        )
    except Exception as exc:  # belt and braces — guard never raises
        logger.warning(
            "skill-lineage-head: staleness check failed for name=%s: %s",
            name,
            exc,
        )
        return StaleCheck(
            stale=False,
            skill_name=name,
            injected_version=injected_version,
            reason="guard_failure",
        )

    if head is None:
        # No candidate at all → the head IS the injected row → SILENT.
        return StaleCheck(
            stale=False,
            skill_name=name,
            injected_version=injected_version,
            reason="no_head",
        )

    if injected_version is None:
        # Unknown version is never "behind" → SILENT.
        return StaleCheck(
            stale=False,
            skill_name=name,
            head_version=head.version,
            head_skill_id=head.skill_id,
            reason="injected_version_unknown",
        )

    if compare_versions(injected_version, head.version) >= 0:
        # Equal to the head, or AHEAD of it — not stale.
        return StaleCheck(
            stale=False,
            skill_name=name,
            injected_version=injected_version,
            head_version=head.version,
            head_skill_id=head.skill_id,
            reason="not_behind_head",
        )

    # STALE — the served body is behind the lineage head.
    record_stale_version_served(
        skill_id=getattr(skill, "id", None),
        skill_name=name,
        reason="injected_behind_head",
    )
    logger.error(
        "%s name=%s injected=%s head=%s head_skill_id=%s — this body is "
        "BEHIND the lineage head; treat it as OUT OF DATE.",
        STALE_SKILL_VERSION_MARKER,
        name,
        injected_version,
        head.version,
        head.skill_id,
    )
    return StaleCheck(
        stale=True,
        skill_name=name,
        injected_version=injected_version,
        head_version=head.version,
        head_skill_id=head.skill_id,
        reason="injected_behind_head",
    )


def render_stale_version_marker(check: StaleCheck) -> str:
    """Render the VISIBLE marker line for a stale injection.

    The text is greppable and stable — pinned by a literal-string
    assertion in the unit tests.
    """
    return (
        f"{STALE_SKILL_VERSION_MARKER} name={check.skill_name} "
        f"injected={check.injected_version} head={check.head_version} "
        f"head_skill_id={check.head_skill_id} — this body is BEHIND the "
        f"lineage head; treat it as OUT OF DATE."
    )


__all__ = [
    "HeadCandidate",
    "HeadResolutionError",
    "NO_REPOSITORY",
    "NO_CROSS_SCOPE_LISTER",
    "READ_FAILED",
    "REASON_NO_REPOSITORY",
    "REASON_NO_CROSS_SCOPE_LISTER",
    "REASON_READ_FAILED",
    "HEAD_RESOLUTION_NO_REPOSITORY",
    "HEAD_RESOLUTION_NO_CROSS_SCOPE_LISTER",
    "HEAD_RESOLUTION_READ_FAILED",
    "SKILL_INJECTION_STALE_VERSION_SERVED_TOTAL",
    "STALE_SKILL_VERSION_MARKER",
    "StaleCheck",
    "build_candidate",
    "check_injected_skill_staleness",
    "compare_versions",
    "get_stale_version_served_total",
    "parse_frontmatter_version",
    "record_stale_version_served",
    "render_stale_version_marker",
    "reset_stale_version_served_total",
    "resolve_head_for_name",
    "resolve_lineage_head",
    "version_sort_key",
]
