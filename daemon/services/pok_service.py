"""The POK service — write-path policy, query, and curate (Phase 1 T2).

Policy layer over :class:`daemon.repositories.pok.repository.POKRepository`
(mechanics) — this module owns:

* the §4.7 SIZING CONSTANTS (verbatim; per-view by the ER-1 ruling);
* the WRITE-TIME FENCE (``pok_body_structural_token``: newline /
  leading ``#`` at body start / ``[SYSTEM CONTEXT:`` / triple-backtick
  — A-29; render-side defense lives in the injection builder's fixed
  template + :func:`escape_for_context_block` + newline flattening);
* the ESCAPE-AWARE BUDGET (``len(escape_for_context_block(body))
  ≤ POK_BODY_MAX_CHARS`` — W5: measure AFTER escaping, the
  ``&``/``<``/``>`` expansion can inflate);
* the SCOPE PREDICATE (A-5): ``project_id ==
  SYSTEM_DEFAULT_PROJECT_ID`` (read at CALL time — the constant is
  ``None`` until startup wires it) → typed refusal BOTH directions
  (write and read; AC10), name-based fallback for unit-test contexts;
* EXACT-DUP no-op echo; the NORMALIZED-HASH dispute-laundering guard
  (a disputed body cannot re-enter under a new slug); the SUPERSEDE
  transaction; ADMISSION (active-entry refuse-never-evict at
  ``POK_ACTIVE_CAP_PER_PROJECT`` with the
  named cure; family at/over ``limits.pok_family_max`` active →
  ``pok_family_full``);
* ``pok_curate`` policy: pin cap 2 PER PROJECT (ER-1 consistency
  note — pins are project-level facts), archived forward-only,
  audience/audience_agents validation;
* the QUERY path (B5 selector reuse — ``critical_notes_selector``
  fusion with ITS configurable weights, zero POK-invented weights;
  pinned bypass is the selector's own D2 rule; family chains in slug
  order; embedding lag surfaced, never fatal; UNIVERSAL READ — the
  audience dimension NEVER filters a read, ER-1.4).

Attribution ≠ authorization: every write carries the
factory-captured ``agent_id`` as ``created_by_agent``; the
leader/PM-only gates (supersede-of-pinned, curate) are enforced
IN-BODY here from that same captured id — never from a
caller-supplied key.

Never-raise discipline: query-path failures degrade (typed error
result objects / BM25-only) rather than raising into the tool
surface; the injection path has its own swallow contract in
``daemon/services/pok_injection.py``.

THE CLASS BOUNDARY — what belongs in POK, what belongs in the KB
(pok-write-gate Phase 5, T5.4; the routing contract the operational
agents carry in their ``tools_note.md``):

* **POK holds OPERATIONAL RULES** — how to operate this project: the
  trap, the convention, the "do it THIS way" an operator must not
  rediscover. One fact per row, and the ``reason`` (the caller's
  OPERATIONAL CLAIM — REQUIRED since Phase 3) says WHICH lesson the
  row carries.
* **The KNOWLEDGE BASE (RAG) holds KNOWLEDGE** — what something IS:
  reference facts, prior art, domain background, recalled on demand.
  A knowledge-shaped fact is NOT a POK row; the write path below
  serves the operational class only.
* **A RAG TWIN IS NOT REDUNDANCY.** A rule that also exists in the KB
  still belongs in POK: the two surfaces answer different questions —
  POK is INJECTED as operating rules, the KB is RECALLED on demand.
  The write gate judges the BOUNDARY (operational how-to vs knowledge),
  never store exclusivity.
* **NEVER age, NEVER access_count alone.** Retrieval is not use, and a
  row's age is not a verdict; only a curator retires a row, and only on
  a ruled basis (covered-by-surviving-row · relocated-to-routed-home ·
  NOW-FALSE · gate-rejection).
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from daemon import constants as _constants
from daemon.constants import SYSTEM_DEFAULT_PROJECT_NAME
from daemon.repositories.pok.models import (
    POK_AUDIENCES,
    POK_DEFAULT_AUDIENCE,
    POK_DEFAULT_SOURCE_TIER,
    POK_DOMAINS,
    POK_FAMILY_SLUG_PATTERN,
    POK_PROVENANCE_VALUES, pok_family_key,
    POK_SOURCE_TIERS,
    POK_STATUSES,
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
)
from daemon.repositories.pok.repository import POKRepository, UNSET, _utc_now_iso

__all__ = [
    "CURATOR_AGENT_IDS",
    "POKError",
    "POKService",
    "POK_ACTIVE_CAP_PER_PROJECT",
    "POK_BLOCK_MAX_CHARS",
    "POK_BLOCK_MAX_ENTRIES",
    "POK_BODY_MAX_CHARS",
    "POK_CURATED_CAP_PER_VIEW",
    "POK_ENTRY_RENDER_MAX_CHARS",
    "POK_FAMILY_MAX",
    "POK_FAMILY_RE",
    "POK_PIN_CAP_PER_PROJECT",
    "POK_SLUG_MAX_CHARS",
    "POK_SLUG_PATTERN",
    "POK_VERIFY_WINDOW_DAYS",
    "QueryOutcome",
    "R0_FENCE_LABEL",
    "RESLUG_REASON_PREFIX",
    "AskUpsertOutcome",
    "UpsertOutcome",
    "content_hash",
    "fence_check",
    "is_curator",
    "is_default_project",
    "normalize_body",
]

logger = logging.getLogger(__name__)

# ── §4.7 sizing constants (unchanged by the ruling — PER-VIEW) ────────────

#: escaped body budget at write (``pok_body_oversize``).
POK_BODY_MAX_CHARS = 240
#: slug bound (``pok_slug_oversize``).
POK_SLUG_MAX_CHARS = 44
#: derived per-entry render ceiling (§4.5 bounded arithmetic).
POK_ENTRY_RENDER_MAX_CHARS = 332
#: refuse-never-evict active cap — PER PROJECT, not per audience.
#: Raised to 1024 by the 2026-11-23 board commission wi-1921ba17
#: (sonic lane); raised to 2048 by the 2026-11-30 records-capacity
#: commission. As of that commission this is ALSO the default tier of
#: the boot-applied managed setting ``limits.pok_active_cap_per_project``
#: (registry + ``LimitsConfig`` field mirror it; DB > env
#: ``LIMITS_POK_ACTIVE_CAP_PER_PROJECT`` > yaml > this default). The
#: live admission value is carried per-service via ``POKService(
#: active_cap=...)`` — this module global is the DEFAULT the
#: constructor falls back to, never a live re-read.
POK_ACTIVE_CAP_PER_PROJECT = 2048
#: pin admission cap — PER PROJECT (pins render in every audience view
#: that can see the entry).
POK_PIN_CAP_PER_PROJECT = 2
#: curated-band admission cap — PER VIEW (trust-tier addendum T-2):
#: at most 2 curated rows admitted into the curated band of one
#: agent's view, INSIDE the shared 8-entry / 2,900c budget (no
#: separate slice). Named worst case 6 pinned-family + 2 curated
#: = 8 rows → 2,811 ≤ 2,900 — identical to the standing §4.5:110
#: derivation (the bound is a function of admitted count × entry
#: ceiling, not of which band supplied the entries).
POK_CURATED_CAP_PER_VIEW = 2
#: family admission bound. As of the pok-store-tooling commission this
#: is ALSO the default tier of the boot-applied managed setting
#: ``limits.pok_family_max`` (registry + ``LimitsConfig`` field mirror
#: it; DB > env ``LIMITS_POK_FAMILY_MAX`` > yaml > this default). The
#: live admission value is carried per-service via ``POKService(
#: family_max=...)`` — this module global is the constructor fallback,
#: never a live re-read. Raised 4 → 6 on 2026-12-19 (front-door ruling,
#: ADJ 1 — the family cap default moves in LOCKSTEP with
#: ``LimitsConfig.pok_family_max`` and the ``limits.pok_family_max``
#: ManagedKeySpec; tests/test_settings_resolution.py pins the trio).
POK_FAMILY_MAX = 6
#: FULL rendered block incl. wrapper — PER-VIEW (audience filter
#: precedes admission, so the project-wide worst case bounds every view).
POK_BLOCK_MAX_CHARS = 2_900
#: per-view entry cap.
POK_BLOCK_MAX_ENTRIES = 8
#: decay window (``[stale Nd]`` marks; ranks down, never drops).
POK_VERIFY_WINDOW_DAYS = 30

#: slug charset (``[a-z0-9-]``) + family regex (single-sourced from
#: the models module).
POK_SLUG_PATTERN = re.compile(r"^[a-z0-9-]+$")
POK_FAMILY_RE = re.compile(POK_FAMILY_SLUG_PATTERN)

#: The RESLUG audit-note marker (pok_reslug, 2026-12-19 front-door
#: ruling ADJ 2). The rename is recorded as an APPEND-ONLY
#: ``POKWriteGateLedger`` row whose ``phase`` is an EXISTING vocabulary
#: member (``EXECUTION`` — the ledger CHECK forbids new phase names, and
#: no migration is allowed) and whose ``reason`` STARTS with this
#: marker. The pair (``target_slug``, ``candidate_slug``) is the
#: authoritative old→new wire; the marker identifies the note KIND, so
#: the old-slug POINTER lookup can never mistake a gate verdict row for
#: a rename note.
RESLUG_REASON_PREFIX = "RESLUG "


# ── typed error taxonomy ──────────────────────────────────────────────────


class POKError(Exception):
    """A typed POK refusal. ``code`` is the stable taxonomy token the
    tool surfaces render verbatim; ``detail`` carries the cure hint."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, **self.details}


def _slug_family(slug: str) -> str | None:
    """The family key for a family-ordered slug, else ``None``."""
    # Delegates to models.pok_family_key — the single canonical derivation.
    return pok_family_key(slug)


def normalize_body(body: str) -> str:
    """The dispute-laundering/dedup normalization: lowercase +
    whitespace-collapsed (the critical-notes collision semantics —
    NO token-overlap matching, 2026-09-10 hijack lesson)."""
    return " ".join((body or "").lower().split())


def content_hash(body: str) -> str:
    """SHA-256 over the VERBATIM body (the stored digest)."""
    return hashlib.sha256((body or "").encode("utf-8")).hexdigest()


# ── the intentional-supersede (fold) guard ────────────────────────────────
#
# The loss site this closes (anomaly 90dd8f71): on a SUPERSET fold the
# judge's rewrite used to win over the curator's body, and the judge's
# proposal could drop target facts. The marker + the carries contract make
# the fold deterministic: every declared clause of the TARGET row's body
# must survive verbatim (whitespace-normalized, case-insensitive) into the
# CANDIDATE body. Matching is a plain substring test on normalized text —
# no fuzzy matching, no tokenization, no LLM.


def fold_normalize(text: str) -> str:
    """The fold-matching normalization: whitespace-collapsed + casefolded."""
    return " ".join((text or "").split()).casefold()


def check_fold_lossless(
    target_body: str, candidate_body: str, carries: list[str]
) -> None:
    """Assert an intentional supersede is LOSSLESS, or raise the typed
    refusal.

    Precedence: ``pok_fold_carry_not_in_target`` (a carry must really be a
    clause of the target row — otherwise it would pass vacuously) before
    ``pok_fold_fact_loss`` (the candidate dropped a declared clause). The
    FIRST failing clause is reported.
    """
    normalized_target = fold_normalize(target_body)
    normalized_candidate = fold_normalize(candidate_body)
    for clause in carries:
        if fold_normalize(clause) not in normalized_target:
            raise POKError(
                "pok_fold_carry_not_in_target",
                "intentional_supersede carry clause is not a substring of "
                f"the target row's body: {clause!r}",
            )
    missing = [
        clause for clause in carries if fold_normalize(clause) not in normalized_candidate
    ]
    if missing:
        raise POKError(
            "pok_fold_fact_loss",
            "intentional_supersede would lose declared fact(s) — missing "
            f"from the candidate body: {missing!r}",
        )

# ── scope predicate (A-5) ─────────────────────────────────────────────────


def is_default_project(project_id: str | None, project_name: str | None = None) -> bool:
    """True when the target is the system-default project.

    ``SYSTEM_DEFAULT_PROJECT_ID`` is ``None`` until startup wires it,
    so the id check reads the constant at CALL time; the name check
    is the unit-test/robustness fallback (the
    ``context_messages.py`` is_system_default pattern, mirrored).
    """
    if project_id is not None and project_id == _constants.SYSTEM_DEFAULT_PROJECT_ID:
        return True
    return bool(
        project_name is not None and project_name == SYSTEM_DEFAULT_PROJECT_NAME
    )


# ── write-time fence (A-29) ───────────────────────────────────────────────

_FENCE_TOKENS = ("[SYSTEM CONTEXT:", "```")

#: The canonical R0 label carried on every content-fence refusal so the
#: mechanical rule NAMES itself (Phase 3 T3.4 — "R0 named fence").
R0_FENCE_LABEL = "R0 content fence"


def fence_check(body: str) -> POKError | None:
    """The write-time structural fence. Returns the typed refusal or
    ``None`` when the body is fence-clean.

    Every refusal NAMES R0 (the mechanical content fence). Refused
    tokens: any NEWLINE (bodies are single-paragraph), a leading ``#``
    at body start (forged-header), ``[SYSTEM CONTEXT:``
    (block-boundary forgery), triple-backtick (data-fence escape).
    """
    if not body or not body.strip():
        return POKError(
            "pok_body_empty",
            f"body is empty — write the fact, not a blank row ({R0_FENCE_LABEL})",
        )
    if "\n" in body or "\r" in body:
        return POKError(
            "pok_body_structural_token",
            "body contains a newline — POK bodies are single-paragraph "
            f"fenced-verbatim facts ({R0_FENCE_LABEL})",
        )
    if body.startswith("#"):
        return POKError(
            "pok_body_structural_token",
            "body starts with '#' — forged headers are refused at write "
            f"({R0_FENCE_LABEL})",
        )
    for token in _FENCE_TOKENS:
        if token in body:
            return POKError(
                "pok_body_structural_token",
                f"body contains the structural token {token!r} — refused "
                f"at write (AC17 forged-header leg, {R0_FENCE_LABEL})",
            )
    return None


# ── role gate (authorization from the FACTORY-CAPTURED agent id) ──────────

CURATOR_AGENT_IDS: frozenset[str] = frozenset({"leader", "project-manager"})


def is_curator(agent_id: str | None) -> bool:
    """leader / project-manager (§4.3 authorization matrix)."""
    return (agent_id or "") in CURATOR_AGENT_IDS


# ── result shapes ─────────────────────────────────────────────────────────


@dataclass
class UpsertOutcome:
    """Structured pok_upsert result (the tool layer renders it)."""

    action: str  # "created" | "superseded" | "no-op"
    entry: ProjectOperatingKnowledge
    superseded_id: str | None = None


@dataclass
class AskUpsertOutcome:
    """The ASK VARIANT of the upsert outcome (pok-write-gate T7.14).

    ``UpsertOutcome.entry`` is NON-OPTIONAL in the current shape, so
    the ASK outcome — which has NO written row (the gate refused to
    write pending the caller's confirmation) — cannot be one. This
    sibling carries the gate verdict + the question instead.

    ``action`` is ``"ask"`` for a plain ASK round-trip and ``"merge"``
    for a MERGE verdict the TOOL must execute (the authority split:
    the gate returns the verdict, the tool executes).
    """

    action: str = "ask"  # "ask" | "merge"
    gate_id: str = ""
    question: str = ""
    verdict: Any = None
    entry: ProjectOperatingKnowledge | None = None
    superseded_id: str | None = None
    #: The merge target's FULL body (F2: the ASK payload carries the
    #: FULL target body, not the 80-char digest slice) so the caller
    #: can check coverage before confirming.
    merge_target_body: str | None = None
    merge_target_slug: str | None = None
    #: The mint-time target body captured from the SAME ``prior`` row the
    #: fold guard validated. Threaded onto the pending gate so the answer
    #: path can detect a target that changed (grown or shrunk) between
    #: mint and answer (C1 TOCTOU fix).
    fold_target_body: str | None = None
    merge_kind: str | None = None
    proposed_body: str | None = None
    candidate_body: str | None = None
    #: The slug the caller asked for (the pending entry writes HERE
    #: unless an R-RET rename proposal moved it).
    candidate_slug: str | None = None


@dataclass
class QueryOutcome:
    """Structured pok_query result (universal read; lag surfaced)."""

    entries: list[ProjectOperatingKnowledge] = field(default_factory=list)
    lineage: dict[str, list[ProjectOperatingKnowledge]] = field(default_factory=dict)
    embedding_lag_entries: list[str] = field(default_factory=list)
    bm25_only: bool = False


# ── the service ───────────────────────────────────────────────────────────


def _is_slug_unique_violation(exc: BaseException) -> bool:
    """D-1/H2 (council micro-fold, 2026-11-07): narrow the
    ``uq_pok_active_slug`` race discriminator. ONLY a unique
    violation on the slug-partial index counts as ``pok_slug_conflict``;
    everything else (NOT NULL, FK, CHECK, generic) is RE-RAISED so it
    is never mislabeled.

    * PostgreSQL: pgcode 23505 (unique_violation) AND the constraint
      name ``uq_pok_active_slug`` in the message (or the word "slug").
    * SQLite / generic: a UNIQUE message that names "slug" (the house
      message is "UNIQUE constraint failed: …slug"), OR the literal
      index name. A NOT NULL / CHECK violation never contains "slug"
      and is therefore rejected here.
    """
    msg = str(exc).upper()
    orig = getattr(exc, "orig", None)
    pgcode = getattr(orig, "pgcode", None)
    if pgcode == "23505":
        # unique_violation — but only the slug index qualifies
        if "UQ_POK_ACTIVE_SLUG" in msg or "SLUG" in msg:
            return True
        return False
    if "UQ_POK_ACTIVE_SLUG" in msg:
        return True
    if "UNIQUE" in msg and "SLUG" in msg:
        return True
    return False


class POKService:
    """Write/query/curate policy over one engine-passed repository.

    ``active_cap`` — the EFFECTIVE per-project ACTIVE-entry admission
    cap (the boot-applied managed setting
    ``limits.pok_active_cap_per_project``). ``None`` (every legacy
    construction site) falls back to the module default
    ``POK_ACTIVE_CAP_PER_PROJECT``, read at CONSTRUCTION time — never
    as a def-time default — so a test (or the injection pack) may
    monkeypatch the module global and construct afterwards.

    ``family_max`` — the EFFECTIVE per-family admission bound (the
    boot-applied managed setting ``limits.pok_family_max``). ``None``
    falls back to the module default ``POK_FAMILY_MAX``, read at
    CONSTRUCTION time (same never-a-def-time-default rule).
    """

    def __init__(
        self,
        engine: Any,
        active_cap: int | None = None,
        family_max: int | None = None,
    ) -> None:
        # VALIDATE BEFORE COERCE: ``int(active_cap)`` would SILENTLY
        # accept ``True`` (→ 1), ``1.5`` (→ 1) and ``"12"`` (→ 12), so
        # a mistyped managed-setting value would become a silent cap
        # change instead of a loud refusal. ``bool`` is rejected too
        # (it IS an ``int`` subclass, so the type check must precede the
        # range check). Only then is the range checked, and the guard
        # stays BEFORE ``POKRepository(engine)`` — an invalid cap never
        # touches the repository. ``None`` still falls back to the
        # module constant, read at CONSTRUCTION time.
        if active_cap is not None:
            if isinstance(active_cap, bool) or not isinstance(active_cap, int):
                raise ValueError(
                    f"active_cap must be an int (got {active_cap!r}); "
                    "managed setting limits.pok_active_cap_per_project"
                )
            if active_cap < 1:
                raise ValueError(
                    f"active_cap must be >= 1 (got {active_cap!r}); "
                    "managed setting limits.pok_active_cap_per_project"
                )
        # The family bound mirrors the active-cap guard EXACTLY: same
        # validate-before-coerce order (``int(True)`` is 1 and
        # ``int(1.5)`` is 1, so a mistyped managed-setting value must
        # refuse loudly, never silently move the bound), same
        # bool-first type check, same named setting.
        if family_max is not None:
            if isinstance(family_max, bool) or not isinstance(family_max, int):
                raise ValueError(
                    f"family_max must be an int (got {family_max!r}); "
                    "managed setting limits.pok_family_max"
                )
            if family_max < 1:
                raise ValueError(
                    f"family_max must be >= 1 (got {family_max!r}); "
                    "managed setting limits.pok_family_max"
                )
        self._repo = POKRepository(engine)
        self._active_cap = (
            POK_ACTIVE_CAP_PER_PROJECT if active_cap is None else int(active_cap)
        )
        self._family_max = POK_FAMILY_MAX if family_max is None else int(family_max)

    # ── pok_upsert (§4.2) ────────────────────────────────────────────────

    def upsert(
        self,
        *,
        project_id: str,
        slug: str,
        body: str,
        reason: str | None = None,
        gate_fn: Callable | None = None,
        execution_audit: dict[str, Any] | None = None,
        domain: str = POK_DOMAINS[-1],
        provenance: str = "observed",
        audience: str = POK_DEFAULT_AUDIENCE,
        source_tier: str | None = None,
        agent_id: str,
        project_name: str | None = None,
        escape_fn: Callable[[str], str] | None = None,
        prior_slug: str | None = None,
        intentional_supersede: bool = False,
        carries: list[str] | None = None,
        expected_target_body: str | None = None,
    ) -> UpsertOutcome:
        """The write path: fence → budgets → scope → dedup/launder →
        admission → supersede-or-insert.

        ``escape_fn`` is :func:`escape_for_context_block` passed by the
        tool layer (lazy-import discipline keeps this module
        cycle-neutral with ``context_messages``).

        ``reason`` (the caller's OPERATIONAL CLAIM) and ``gate_fn``
        (the injected gate callable) are the Wave-2 gate seam. BOTH
        are consulted here: ``reason`` is the gate's PRIMARY input
        (the judge's first question is "what operational claim does
        this fact protect?") and ``gate_fn`` is called at the gate
        slot (strictly between the no-op echo and the supersede).
        Phase 3 enforces ``reason`` presence at the TOOL layer and
        this service stays LLM-free — the gate callable is INJECTED,
        never built here. Both default to ``None`` so every direct
        ``svc.upsert(...)`` call site is byte-unchanged (``gate_fn=
        None`` is the TRUSTED BYPASS: the gate slot is skipped
        entirely and the write proceeds unjudged — the answer path
        re-runs the write that way).

        ``prior_slug`` (Wave-2 code review C-1, fixed in the Phase-12
        addendum round) is the R-RET rename carrier: when a confirmed
        rename executes, the write lands under the RENAMED slug while
        the prior is resolved under the PRE-RENAME slug, so the
        confirming answer takes the COUNT-PRESERVING supersede leg
        (``supersede_and_insert``) instead of the new-write leg —
        T8.15 count-neutrality. ``None`` (the default) resolves the
        prior under the write slug — byte-unchanged behavior for
        every other caller.

        ``execution_audit`` (Wave 2 Phase 8, T8.14) is the LEDGER
        CONTEXT for the EXECUTION row of a write the gate did not judge
        at this call — the ANSWER path's ``ASK_EXECUTED`` row (the
        answer re-runs the write with ``gate_fn=None``, so there is no
        verdict to derive the row from). Its keys override the row's
        ``phase`` / ``gate_id`` / ``verdict`` /
        ``judge_explanation`` / ``confidence`` / ``target_slug`` /
        ``merge_kind``. ``None`` → the row is derived from the gate
        verdict (or no row is written at all).

        ``source_tier`` (Phase 2 — trust-tier addendum T-1) is the
        OPTIONAL trust-tier statement at capture: omit (``None``) →
        ``'agent'``; a curator may pass ``'curated'`` (the ≤2-call
        capture — one pok_upsert seeds a guideline). A NON-curator
        passing ``'curated'`` is refused (``pok_tier_requires_
        curator``). The tier never changes via a no-op dup echo —
        tier-flip is a ``pok_curate`` parameter, never a pok_upsert
        verb (addendum T-3).
        """
        # 1. scope predicate (A-5) — typed refusal, write direction.
        if is_default_project(project_id, project_name):
            raise POKError(
                "pok_default_project",
                "project_operating_knowledge is scoped to non-default "
                "projects — the system-default project accepts no POK "
                "writes (AC10)",
            )
        # 2. slug validation.
        slug = (slug or "").strip()
        if not slug or not POK_SLUG_PATTERN.match(slug):
            raise POKError(
                "pok_slug_invalid",
                "slug must match [a-z0-9-]+ (kebab-case, lowercase)",
            )
        if len(slug) > POK_SLUG_MAX_CHARS:
            raise POKError(
                "pok_slug_oversize",
                f"slug is {len(slug)} chars — bound is "
                f"{POK_SLUG_MAX_CHARS} (POK_SLUG_MAX_CHARS)",
            )
        if domain not in POK_DOMAINS:
            raise POKError(
                "pok_domain_invalid",
                f"domain must be one of {POK_DOMAINS}",
            )
        if provenance not in POK_PROVENANCE_VALUES:
            raise POKError(
                "pok_provenance_invalid",
                f"provenance must be one of {POK_PROVENANCE_VALUES}",
            )
        if audience not in POK_AUDIENCES:
            raise POKError(
                "pok_audience_invalid",
                "audience must be one of "
                f"{POK_AUDIENCES} (stated at capture, default "
                f"{POK_DEFAULT_AUDIENCE!r} — user ruling ER-1)",
            )
        # 2.5 trust-tier statement (Phase 2 — addendum T-1): vocabulary
        # check, then the AUTHORITY gate. The gate fires BEFORE any
        # content/dedup check — the refusal is about authority, not
        # effect (a non-curator is refused even when the write would
        # have been a no-op dup). Omitted → 'agent' (the Phase-1
        # default; every Phase-1 caller is byte-unchanged).
        if source_tier is None:
            effective_tier = POK_DEFAULT_SOURCE_TIER
        else:
            if source_tier not in POK_SOURCE_TIERS:
                raise POKError(
                    "pok_source_tier_invalid",
                    "source_tier must be one of "
                    f"{POK_SOURCE_TIERS} (omitted → "
                    f"{POK_DEFAULT_SOURCE_TIER!r} — trust-tier addendum "
                    "T-1)",
                )
            if source_tier == "curated" and not is_curator(agent_id):
                raise POKError(
                    "pok_tier_requires_curator",
                    "source_tier='curated' requires a curator (leader / "
                    "project-manager) — attribution "
                    f"{agent_id!r} is not a curator (attribution ≠ "
                    "authorization)",
                )
            effective_tier = source_tier
        # 2.6 fold guard (a) — intentional-supersede requires a non-empty
        # carries list of non-blank strings.
        if intentional_supersede:
            if not isinstance(carries, list) or not carries or any(
                not isinstance(c, str) or not c.strip() for c in carries
            ):
                raise POKError(
                    "pok_fold_carries_required",
                    "intentional_supersede requires a non-empty 'carries' "
                    "list of non-blank strings — the clauses of the target "
                    "row's body the successor must still contain",
                )
        # 3. strip FIRST, then the write-time fence (M8, council
        # micro-fold 2026-11-07): what is stored is what was
        # refusal-checked. Previously the fence ran on the raw body and
        # a leading-whitespace bypass (e.g. "  #foo") slipped through.
        body = body.strip()
        fence = fence_check(body)
        if fence is not None:
            raise fence
        # 4. escape-aware budget (W5): measure AFTER escaping.
        if escape_fn is None:
            from daemon.services.context_messages import (
                escape_for_context_block as escape_fn,  # noqa: PLC0415
            )
        escaped_len = len(escape_fn(body))
        if escaped_len > POK_BODY_MAX_CHARS:
            raise POKError(
                "pok_body_oversize",
                f"escaped body is {escaped_len} chars — budget is "
                f"{POK_BODY_MAX_CHARS} (POK_BODY_MAX_CHARS, measured "
                "post-escape per W5)",
            )
        # 5. exact-dup / supersede / laundering on the active slug.
        # The write path's prior is the ACTIVE row ONLY (scope
        # "active"): an ARCHIVED row is terminal (archived is
        # forward-only — superseding it would resurrect it) and a
        # SUPERSEDED row is an ancestor. Same resolver as the curation
        # path, one explicit scope apart.
        #
        # R-RET COUNT-NEUTRALITY (Wave-2 code review C-1): when a
        # confirmed rename executes, ``prior_slug`` names the
        # PRE-RENAME slug — the prior is resolved under IT, so the
        # successor (built under the renamed slug below) SUPERSEDES
        # the mis-slugged active row instead of leaving it behind
        # while a second row is inserted (+1 active per write). The
        # null default resolves under the write slug (byte-unchanged).
        prior = self._repo.resolve_slug_row(
            project_id, prior_slug or slug, scope="active"
        )
        if intentional_supersede and prior is None:
            raise POKError(
                "pok_fold_no_target",
                "intentional_supersede requires an ACTIVE row to fold from "
                "— no active row exists for this slug",
            )
        if prior is not None:
            if normalize_body(prior.body) == normalize_body(body):
                # Exact-dup no-op echo (Phase-1 behavior): the tier
                # never changes here — authority reclassification is
                # curation (pok_curate source_tier), never a write
                # verb (addendum T-3). Frozen A-8 (W3): the no-op echo
                # REFRESHES last_verified (the staleness clock restarts
                # on a re-stated fact), so [stale Nd] decay is
                # reachable naturally — a row goes stale only if it is
                # never re-echoed for POK_VERIFY_WINDOW_DAYS.
                prior.last_verified = _utc_now_iso()
                prior.updated_at = _utc_now_iso()
                # persist the stamp via the repo's session-free helper
                self._repo.stamp_last_verified(prior.id)
                # A PURE NO-OP SHORT-CIRCUITS BEFORE THE GATE (D5): no
                # cache lookup, no audit, no judge call — nothing was
                # written, so there is nothing to judge.
                return UpsertOutcome(action="no-op", entry=prior)
            # Fold guard (c): lossless intentional-supersede. It runs on
            # BOTH the ask-mint path and the answer path (the answer
            # calls upsert with gate_fn=None) and OUTSIDE the gate slot:
            # re-running it at answer time is deliberate — the target may
            # have changed between mint and answer, so it fails closed.
            # The carries checks (check_fold_lossless) alone catch only a
            # SHRUNK target (a declared carry that disappeared); a GROWN
            # target (a new fact added while every declared carry
            # survives) passes them. The divergence check below (LAST in
            # the precedence order) compares the CURRENT prior body
            # against the mint-time body captured from this same ``prior``
            # row, so the re-run catches a target that changed in ANY way
            # (grown or shrunk) — not just a shrunk one.
            if intentional_supersede:
                check_fold_lossless(prior.body, body, carries or [])
                # C1 TOCTOU: the target may have changed between mint and
                # answer. The carries checks above only catch a SHRUNK
                # target (a declared carry that disappeared); a GROWN
                # target (a new fact added) passes them, so compare the
                # CURRENT prior body against the mint-time body captured
                # from the same ``prior`` row the guard validated. Any
                # divergence (grown or shrunk) refuses. The comparison
                # uses the store's own ``normalize_body`` predicate (the
                # same one the no-op echo uses) so the divergence notion
                # matches the store's. This check runs LAST, after
                # pok_fold_carries_required / pok_fold_no_target /
                # pok_fold_carry_not_in_target / pok_fold_fact_loss.
                if (
                    expected_target_body is not None
                    and normalize_body(prior.body)
                    != normalize_body(expected_target_body)
                ):
                    raise POKError(
                        "pok_fold_target_changed",
                        "intentional_supersede target row changed between "
                        "mint and answer — the pending gate is spent; a "
                        "fresh pok_upsert re-mints a new gate",
                    )
            # ── THE GATE SLOT (T8.9) — strictly BETWEEN the no-op echo
            # above and the supersede below.
            #
            # A SUPERSEDE MUST BE JUDGED: the digest carries the prior
            # row, so the MERGE detection works (the judge can see that
            # an ACTIVE row already carries the fact). The gate NEVER
            # writes — it returns a verdict and the TOOL executes.
            gate_outcome, gate_verdict = self._consult_gate(
                gate_fn=gate_fn,
                project_id=project_id,
                slug=slug,
                body=body,
                reason=reason,
                prior=prior,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                agent_id=agent_id,
            )
            if gate_outcome is not None:
                # C1: surface the mint-time validated prior body so the
                # answer path can detect a target that changed between
                # mint and answer.
                if (
                    intentional_supersede
                    and prior is not None
                    and hasattr(gate_outcome, "fold_target_body")
                ):
                    gate_outcome.fold_target_body = prior.body
                return gate_outcome
            return self._supersede(
                prior=prior,
                project_id=project_id,
                slug=slug,
                body=body,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                agent_id=agent_id,
                gate_verdict=gate_verdict,
                reason=reason,
                execution_audit=execution_audit,
            )
        # 6. dispute-laundering guard: the same normalized body cannot
        # re-enter under a NEW slug while a disputed row holds it.
        laundered = self._find_disputed_launder(project_id, body)
        if laundered is not None:
            raise POKError(
                "pok_dispute_laundering",
                "this body's normalized form matches the DISPUTED entry "
                f"{laundered.slug!r} ({laundered.id[:8]}…) — resolve the "
                "dispute via pok_curate instead of re-adding the content "
                "under a new slug",
                disputed_slug=laundered.slug,
            )
        # 7. admission — active-entry refuse-never-evict (per PROJECT).
        # The cap is the CONSTRUCTION-TIME effective value
        # (``self._active_cap`` — the boot-applied managed setting),
        # not the module global: a DB/env override applies at factory
        # time and the refusal prose must name the value actually
        # enforced.
        active_count = self._repo.count_active(project_id)
        if active_count >= self._active_cap:
            cure = self._repo.oldest_least_verified_active(project_id)
            cure_slug = cure.slug if cure is not None else None
            raise POKError(
                "pok_active_cap",
                f"project holds {active_count} active POK entries — the "
                f"{self._active_cap}-cap refuses rather than evicts "
                "(the lockout is CURABLE: archive the named ACTIVE entry "
                f"{cure_slug!r} via pok_curate, by slug — the slug "
                "resolves to that ACTIVE row)",
                oldest_least_verified=cure_slug,
            )
        # 8. family admission (§4.5; the bound is the construction-time
        # ``self._family_max`` — the boot-applied managed setting
        # ``limits.pok_family_max``, default 6). The refusal itself is
        # built by ``_family_admission_error`` — the SINGLE source shared
        # with ``pok_reslug``'s target-family check.
        family = _slug_family(slug)
        if family is not None:
            family_error = self._family_admission_error(project_id, family)
            if family_error is not None:
                raise family_error
        # ── THE GATE SLOT (T8.9) — the NEW-write leg.
        #
        # Same slot, same contract: the gate NEVER writes; it returns a
        # verdict and the TOOL executes. It sits AFTER the mechanical
        # refusals above (the cheap checks run first) and IMMEDIATELY
        # BEFORE the insert, so a judged write is a write that was
        # otherwise admissible.
        gate_outcome, gate_verdict = self._consult_gate(
            gate_fn=gate_fn,
            project_id=project_id,
            slug=slug,
            body=body,
            reason=reason,
            prior=None,
            domain=domain,
            provenance=provenance,
            audience=audience,
            source_tier=source_tier,
            agent_id=agent_id,
        )
        if gate_outcome is not None:
            return gate_outcome
        entry = ProjectOperatingKnowledge(
            project_id=project_id,
            slug=slug,
            domain=domain,
            audience=audience,
            audience_agents=None,
            body=body,
            provenance=provenance,
            status="active",
            disputed=False,
            superseded_by_id=None,
            content_sha256=content_hash(body),
            created_by_agent=agent_id or "unknown",
            source_tier=effective_tier,
            last_verified=_utc_now_iso(),
        )
        # The EXECUTION ledger row rides the SAME TRANSACTION as the
        # write it records (design-amendments-v2 §13.10: "EXECUTION rows
        # are written SAME-TRANSACTION as the write they record" — the
        # ledger must not be able to claim an execution the store did
        # not commit).
        execution_row = self._execution_ledger_row(
            project_id=project_id,
            slug=slug,
            entry=entry,
            verdict=gate_verdict,
            agent_id=agent_id,
            reason=reason,
            audit=execution_audit,
        )
        try:
            if execution_row is None:
                # The UNJUDGED path keeps the byte-unchanged call shape
                # (every direct ``svc.upsert`` call site + every test
                # double that patches ``insert``).
                self._repo.insert(entry)
            else:
                self._repo.insert(entry, ledger_row=execution_row)
        except Exception as exc:  # noqa: BLE001 — integrity race → typed
            if not _is_slug_unique_violation(exc):
                raise  # re-raise: NOT a slug conflict (D-1/H2)
            raise POKError(
                "pok_slug_conflict",
                "a concurrent write landed the same active slug — "
                "re-read via pok_query and retry (the unique partial "
                "index uq_pok_active_slug guards dual-active)",
                slug=slug,
            ) from exc
        return UpsertOutcome(action="created", entry=entry)

    # ── family admission (§4.5) — the SINGLE refusal source ───────────────

    def _family_admission_error(
        self,
        project_id: str,
        family: str,
        *,
        renamed_from: str | None = None,
    ) -> POKError | None:
        """The ``pok_family_full`` refusal for ``family``, or ``None``
        when the family has room.

        SINGLE SOURCE for the family refusal: the write path's
        NEW-write leg AND ``pok_reslug``'s target-family check call
        this, so the prose an operator reads can never diverge between
        the two admission sites. The bound named is the
        CONSTRUCTION-CARRIED ``self._family_max`` (the boot-applied
        managed setting ``limits.pok_family_max``), never the module
        constant.

        ``renamed_from`` (the reslug caller) appends the operation
        context: the refusal is not about a NEW row but about a RENAME
        that would land in an already-full family.
        """
        family_active = self._repo.count_active_in_family(project_id, family)
        if family_active < self._family_max:
            return None
        # STRICT MEMBERSHIP (was a prefix superset): the rows listed
        # below are the family's OWN members — each row's canonical
        # family key must EQUAL ``family``. A LONGER family (e.g.
        # ``skill-e6-*``) never counts toward ``skill``; an UNNUMBERED
        # slug has no family at all.
        members = sorted(
            r.slug
            for r in self._repo.list_entries(project_id, statuses=("active",))
            if _slug_family(r.slug) == family
        )
        # COUNT-AWARE CURE (fix iteration 2, CRITICAL 1): the archive
        # count is DERIVED from the LIVE count, never echoed from the
        # bound. Archiving ONE member frees a slot ONLY when the family
        # is exactly AT the bound — when the family is OVER the bound,
        # archiving one still leaves it at/over the bound and the retry
        # is STILL refused, so the cure must name the real count.
        archive_needed = family_active - self._family_max + 1
        over_by = family_active - self._family_max
        if over_by > 0:
            head = (
                f"family {family!r} is over the bound by {over_by} "
                f"— it holds {family_active} active entries "
                f"against the bound of {self._family_max} "
                "(limits.pok_family_max)"
            )
            cure = (
                f"cure: archive (at least) {archive_needed} "
                "members via pok_curate to free slots (archiving "
                f"one alone would still leave {family_active - 1} "
                f"active entries — still at the bound of "
                f"{self._family_max}, so the retry would still be "
                "refused), or supersede one via same-slug upsert "
                "to fold the new fact into it (family size "
                "UNCHANGED — it does NOT free a slot)"
            )
        else:
            head = (
                f"family {family!r} already holds {family_active} "
                f"active entries — the bound is {self._family_max} "
                "(limits.pok_family_max)"
            )
            cure = (
                "cure: archive one via pok_curate to free a slot "
                f"for a new row (archive count: {archive_needed}), "
                "or supersede one via same-slug upsert to fold the "
                "new fact into it (family size UNCHANGED — it does "
                "NOT free a slot)"
            )
        message = (
            f"{head}; active family members: {', '.join(members)}; {cure}"
        )
        details: dict[str, Any] = {
            "family": family,
            "active_count": family_active,
            "members": members,
            "archive_needed": archive_needed,
        }
        if renamed_from is not None:
            details["operation"] = "reslug"
            details["renamed_from"] = renamed_from
            message += (
                " — the reslug would land the renamed row in this full "
                "family, so it is refused (a rename must not breach "
                "admission)"
            )
        return POKError("pok_family_full", message, **details)

    # ── the gate slot (T8.9) ──────────────────────────────────────────────

    def _consult_gate(
        self,
        *,
        gate_fn: Callable | None,
        project_id: str,
        slug: str,
        body: str,
        reason: str | None,
        prior: ProjectOperatingKnowledge | None,
        domain: str,
        provenance: str,
        audience: str,
        source_tier: str | None,
        agent_id: str,
    ) -> tuple[UpsertOutcome | AskUpsertOutcome | None, Any]:
        """Call the injected gate and apply its verdict (T8.9).

        Returns ``(outcome, verdict)``:

        * ``outcome`` is ``None`` when the write may PROCEED (the gate
          accepted, or the verdict is ADVISORY — the SHADOW posture
          never refuses a write);
        * ``outcome`` is an :class:`AskUpsertOutcome` when the gate
          ASKED (the caller must confirm) or returned a MERGE (the
          TOOL executes it);
        * a REJECT raises :class:`POKError` (``pok_gate_reject``) — the
          refusal carries the alternative home so the caller can route
          the fact.

        ``gate_fn=None`` is the TRUSTED BYPASS (D7): the gate slot is
        skipped entirely and the write proceeds unjudged.
        """
        if gate_fn is None:
            return (None, None)
        verdict = gate_fn(
            project_id=project_id,
            slug=slug,
            body=body,
            reason=reason,
            prior=prior,
            domain=domain,
            provenance=provenance,
            audience=audience,
            source_tier=source_tier,
            agent_id=agent_id,
        )
        if verdict is None:
            return (None, None)
        token = getattr(verdict, "verdict", None)
        if token is None:
            return (None, None)
        if getattr(verdict, "advisory", False):
            # SHADOW (T8.8): the verdict is ADVISORY — it never refuses
            # a write, and a shadow ASK mints no pending state.
            return (None, verdict)
        if token == "REJECT":
            raise POKError(
                "pok_gate_reject",
                str(getattr(verdict, "explanation", "") or "")
                or "the write gate rejected this fact",
                family=getattr(verdict, "family", None),
                alternative=getattr(verdict, "alternative", None),
                gate_id=getattr(verdict, "gate_id", None),
            )
        if token == "ASK":
            return (
                AskUpsertOutcome(
                    action="ask",
                    gate_id=str(getattr(verdict, "gate_id", "") or ""),
                    question=str(getattr(verdict, "question", "") or ""),
                    verdict=verdict,
                    candidate_body=body,
                    candidate_slug=slug,
                    # NOTE: no ``proposed_body`` here. A plain ASK carries
                    # no merged body — the field is body-typed and a slug
                    # would be a type lie (the R-RET rename proposal
                    # travels on ``verdict.proposed_slug``, which the
                    # tool reads directly).
                ),
                verdict,
            )
        if token == "MERGE":
            target_slug = getattr(verdict, "target_slug", None)
            target_body = None
            if target_slug:
                target = self._repo.resolve_slug_row(
                    project_id, target_slug, scope="active"
                )
                if target is not None:
                    target_body = target.body
            return (
                AskUpsertOutcome(
                    action="merge",
                    gate_id=str(getattr(verdict, "gate_id", "") or ""),
                    question=str(getattr(verdict, "question", "") or ""),
                    verdict=verdict,
                    candidate_body=body,
                    candidate_slug=slug,
                    merge_target_slug=target_slug,
                    merge_target_body=target_body,
                    merge_kind=getattr(verdict, "merge_kind", None),
                    proposed_body=getattr(verdict, "proposed_body", None),
                ),
                verdict,
            )
        # ACCEPT — the write proceeds.
        return (None, verdict)

    def _execution_ledger_row(
        self,
        *,
        project_id: str,
        slug: str,
        entry: ProjectOperatingKnowledge,
        verdict: Any,
        agent_id: str,
        reason: str | None,
        audit: dict[str, Any] | None = None,
    ) -> POKWriteGateLedger | None:
        """Build the EXECUTION ledger row for a judged write.

        ``None`` when there was no verdict (the unjudged write path
        writes no ledger row — the ledger records GATE events, and a
        bypassed gate is not one).

        The row is written SAME-TRANSACTION as the write (design-
        amendments-v2 §13.10), so the caller passes it into the
        repository's write method.
        """
        context = audit or {}
        if verdict is None and not context:
            return None
        gate_id = context.get("gate_id") or str(getattr(verdict, "gate_id", "") or "")
        return POKWriteGateLedger(
            project_id=project_id,
            gate_id=gate_id or None,
            phase=str(context.get("phase") or "EXECUTION"),
            entry_id=entry.id,
            candidate_slug=slug,
            verdict=(
                str(context["verdict"])
                if context.get("verdict")
                else (
                    str(getattr(verdict, "verdict", "") or "") or None
                    if getattr(verdict, "verdict", None)
                    else None
                )
            ),
            reason=(reason or "")[:200] or None,
            judge_explanation=(
                context.get("judge_explanation")
                or getattr(verdict, "explanation", None)
            ),
            confidence=(
                context.get("confidence")
                if context.get("confidence") is not None
                else getattr(verdict, "confidence", None)
            ),
            executed=True,
            executed_by=agent_id or "unknown",
            target_slug=(
                context.get("target_slug")
                or getattr(verdict, "target_slug", None)
            ),
            merge_kind=(
                context.get("merge_kind")
                or getattr(verdict, "merge_kind", None)
            ),
            proposed_body_sha256=getattr(verdict, "proposed_body_sha256", None),
            target_body_sha256=getattr(verdict, "target_body_sha256", None),
            executed_body_sha256=content_hash(entry.body),
            agent_id=agent_id or "unknown",
        )

    def _supersede(
        self,
        *,
        prior: ProjectOperatingKnowledge,
        project_id: str,
        slug: str,
        body: str,
        domain: str,
        provenance: str,
        audience: str,
        source_tier: str | None,
        agent_id: str,
        gate_verdict: Any = None,
        reason: str | None = None,
        execution_audit: dict[str, Any] | None = None,
    ) -> UpsertOutcome:
        """The supersede leg of the write path.

        SUPERSEDE-OF-PINNED → leader/PM only (``pok_pinned_requires_
        curator``). Phase 2 (trust-tier addendum T-3) WIDENS the guard
        predicate: ``prior.pinned OR prior.source_tier == 'curated'``
        is curator-only — a CURATED target refuses with
        ``pok_curated_requires_curator`` (naming mirrors the pinned
        refusal; a pinned echo stays byte-identical with Phase 1).
        The successor starts unpinned (re-pin is an explicit curator
        act). TIER INHERITANCE: an omitted ``source_tier`` INHERITS
        the target's tier — content refresh never demotes/promotes
        accidentally; an explicit curator param overrides.
        Family admission counts the successor against the family
        bound; the prior row leaves ``active`` in the SAME transaction
        it enters ``superseded``.

        CROSS-SLUG (the R-RET rename execution, Wave-2 code review
        C-1): when the write arrives through ``prior_slug``, the
        successor carries the RENAMED slug while the prior carries the
        pre-rename one — the ACTIVE COUNT stays neutral (the T8.15
        contract: one row leaves ``active``, one enters it) and the
        counter lineage carries over exactly as on the same-slug
        path. The FAMILY MIX may move (the prior's family loses a
        member, the successor's gains one); the family bound remains
        owned by the NEW-slug admission path, unchanged.
        """
        if prior.pinned and not is_curator(agent_id):
            raise POKError(
                "pok_pinned_requires_curator",
                f"entry {slug!r} is PINNED — superseding it requires a "
                "curator (leader / project-manager); attribution "
                f"{agent_id!r} is not a curator (attribution ≠ "
                "authorization)",
            )
        if prior.source_tier == "curated" and not is_curator(agent_id):
            raise POKError(
                "pok_curated_requires_curator",
                f"entry {slug!r} is CURATED (the dev-curated immutable "
                "reference) — superseding it requires a curator "
                "(leader / project-manager); attribution "
                f"{agent_id!r} is not a curator (attribution ≠ "
                "authorization)",
            )
        # Family bound (§4.5): a supersede swap is COUNT-PRESERVING by
        # construction — the prior active row leaves ``active`` in the
        # same transaction the successor enters it, and both carry the
        # same slug (hence the same family). The family count cannot
        # move here, so no pok_family_full refusal exists on this
        # path; the NEW-slug admission path above owns that refusal.
        prior_id = prior.id
        # TIER INHERITANCE (addendum T-3): omitted → inherit the
        # target's tier; an explicit curator-validated param overrides
        # (the curator gate already ran in ``upsert`` for 'curated').
        effective_tier = source_tier if source_tier is not None else prior.source_tier
        successor = ProjectOperatingKnowledge(
            project_id=project_id,
            slug=slug,
            domain=domain,
            audience=audience,
            audience_agents=None,
            body=body,
            provenance=provenance,
            status="active",
            disputed=False,
            superseded_by_id=None,
            content_sha256=content_hash(body),
            created_by_agent=agent_id or "unknown",
            source_tier=effective_tier,
        )
        # The EXECUTION ledger row rides the SAME TRANSACTION as the
        # supersede it records (design-amendments-v2 §13.10).
        execution_row = self._execution_ledger_row(
            project_id=project_id,
            slug=slug,
            entry=successor,
            verdict=gate_verdict,
            agent_id=agent_id,
            reason=reason,
            audit=execution_audit,
        )
        try:
            if execution_row is None:
                self._repo.supersede_and_insert(prior, successor)
            else:
                self._repo.supersede_and_insert(
                    prior, successor, ledger_row=execution_row
                )
        except Exception as exc:  # noqa: BLE001 — integrity race → typed
            if not _is_slug_unique_violation(exc):
                raise  # re-raise: NOT a slug conflict (D-1/H2)
            raise POKError(
                "pok_slug_conflict",
                "a concurrent supersede landed on the same active "
                "slug — re-read via pok_query and retry",
                slug=slug,
            ) from exc
        return UpsertOutcome(
            action="superseded", entry=successor, superseded_id=prior_id
        )

    def _find_disputed_launder(
        self, project_id: str, body: str
    ) -> ProjectOperatingKnowledge | None:
        """Any row of the project (any status) whose normalized body
        equals ``body``'s AND is disputed. Exact-dup on the SAME slug
        was already handled (no-op echo), so a hit here is a NEW-slug
        laundering attempt by construction."""
        target = normalize_body(body)
        rows = self._repo.list_entries(
            project_id, statuses=tuple(POK_STATUSES), include_superseded_of=True
        )
        for row in rows:
            if row.disputed and normalize_body(row.body) == target:
                return row
        return None

    # ── pok_query (§4.6 — UNIVERSAL READ, ER-1.4) ────────────────────────

    def query(
        self,
        *,
        project_id: str,
        query: str = "",
        domain: str | None = None,
        agent_id: str,
        project_name: str | None = None,
        query_embedding: list[float] | None = None,
    ) -> QueryOutcome:
        """One step, project-scoped, selector-reuse retrieval.

        UNIVERSAL READ INVARIANT (ER-1.4): NO audience filter exists
        on this path — any agent on the project reads every entry.
        (``agent_id`` participates ONLY in access bookkeeping.)

        Pinned rows bypass the fusion threshold (the selector's D2
        rule). Family chains render in slug order. Embedding lag is
        SURFACED (``bm25_only`` / ``embedding_lag_entries``), never
        fatal (AC14). Superseded lineages ride along per entry slug.
        """
        if is_default_project(project_id, project_name):
            raise POKError(
                "pok_default_project",
                "project_operating_knowledge is scoped to non-default "
                "projects — the system-default project holds no POK "
                "rows (AC10)",
            )
        if domain is not None and domain not in POK_DOMAINS:
            raise POKError(
                "pok_domain_invalid", f"domain must be one of {POK_DOMAINS}"
            )
        # F3 exclusions: ACTIVE rows only (lineage walk per entry below).
        rows = self._repo.list_entries(project_id, statuses=("active",))
        if domain is not None:
            rows = [r for r in rows if r.domain == domain]
        outcome = QueryOutcome()
        if rows:
            ranked = self._rank_with_selector(
                rows,
                query=query,
                query_embedding=query_embedding,
            )
        else:
            ranked = []
        # family chains in slug order: group ranked survivors by family
        # and order within each family by slug; unordered slugs keep
        # their ranked position relative to each other.
        outcome.entries = self._order_families_slugwise(ranked)
        for entry in outcome.entries:
            chain = [
                r
                for r in self._repo.lineage(entry.id)
                if r.id != entry.id
            ]
            if chain:
                outcome.lineage[entry.slug] = chain
        outcome.embedding_lag_entries = [
            e.slug
            for e in outcome.entries
            if e.id not in self._lag_aware_embedding_ids(project_id, outcome.entries)
        ]
        outcome.bm25_only = query_embedding is None
        # access bookkeeping (best-effort; never blocks the read).
        # ``access_count`` is the LEGACY corroborator (query-only
        # semantics — its sole increment is this site); the ledger
        # RETRIEVAL row below is the DURABLE record (design-
        # amendments-v2 §13.2 fork J, amendment 1: ledger retrieval
        # counts SUPERSEDE ``access_count`` because they disambiguate
        # query-vs-injection). The two signals coexist by design —
        # this is NOT a double count: ``access_count`` counts reads,
        # the ledger row records WHERE a row was surfaced from.
        try:
            self._repo.bump_access([e.id for e in outcome.entries])
        except Exception as exc:  # pragma: no cover - defensive
            logger.info("[POK:Degraded] access bookkeeping failed: %s", exc)
        # The READ-side retrieval capture (pok-write-gate Phase 12,
        # the last unwired retrieval leg): one ledger RETRIEVAL row
        # per row this query RETURNED, ``source="query"`` — never-
        # raise (§4.9: a failed capture costs a metric, never the
        # read). Failure containment is double: this try/except and
        # the per-row containment in ``_record_query_retrievals``.
        try:
            self._record_query_retrievals(
                outcome.entries, project_id=project_id, agent_id=agent_id
            )
        except Exception as exc:  # noqa: BLE001 — §4.9 never-raise
            logger.warning(
                "[POK:Degraded] query retrieval ledger capture failed: %s "
                "— the retrieval metric is lost; the read is unaffected",
                exc,
            )
        return outcome

    def _record_query_retrievals(
        self,
        entries: list[ProjectOperatingKnowledge],
        *,
        project_id: str,
        agent_id: str,
    ) -> None:
        """Append one ``source="query"`` RETRIEVAL ledger row per row.

        The query-side sibling of the injection-side recorder
        (``make_retrieval_recorder`` in ``pok_injection.py``): the
        READ path records what it returned with ``source="query"``,
        the INJECTION path records what it admitted with
        ``source="injection"`` — the ``source`` column is the
        query-vs-injection disambiguator the librarian's J-metric
        chain reads (design-amendments-v2 §13.2 fork J, amendment 1).

        Per-row containment (§4.9 double containment): one bad row
        costs one metric, never the read and never the other rows.
        ``agent_id`` participates in bookkeeping only — the read
        itself is universal (ER-1.4).
        """
        for row in entries:
            try:
                self._repo.append_ledger(
                    POKWriteGateLedger(
                        project_id=project_id,
                        phase="RETRIEVAL",
                        entry_id=row.id,
                        candidate_slug=row.slug,
                        source="query",
                        agent_id=agent_id,
                    )
                )
            except Exception as exc:  # noqa: BLE001 — §4.9 never-raise
                logger.warning(
                    "[POK:Degraded] retrieval ledger append failed for "
                    "%s (%s) — the retrieval metric is lost; the read is "
                    "unaffected",
                    row.slug,
                    exc,
                )

    def _lag_aware_embedding_ids(
        self, project_id: str, entries: list[ProjectOperatingKnowledge]
    ) -> set[str]:
        try:
            return set(self._repo.embeddings_map(project_id).keys())
        except Exception:  # pragma: no cover - defensive
            return {e.id for e in entries}

    # B5 selector reuse — ZERO POK-invented weights. Maps POK rows
    # onto the selector's note-dict shape (``category=domain``,
    # ``summary=body``, ``reference=slug``, ``priority='high'`` so the
    # pinned/floor ordering is deterministic), runs
    # :func:`select_critical_notes_for_injection` with its DEFAULT
    # :class:`SelectionConfig` (the configurable fusion
    # weights/threshold surface — boot-installed overrides flow through
    # the same install seam), then maps the survivors back. Pinned
    # bypass is the selector's own D2 rule.
    def rank_for_view(
        self,
        rows: list[ProjectOperatingKnowledge],
        query: str,
        query_embedding: list[float] | None,
        embeddings_map: dict[str, list[float]] | None = None,
    ) -> list[ProjectOperatingKnowledge]:
        """The :func:`~daemon.services.pok_injection.admit_view`
        ``rank_fn`` adapter (positional rows/query/embedding/map — the
        map is optional; ``_rank_with_selector`` self-supplies it from
        the repo when absent)."""
        return self._rank_with_selector(
            rows, query=query, query_embedding=query_embedding
        )

    def _rank_with_selector(
        self,
        rows: list[ProjectOperatingKnowledge],
        *,
        query: str,
        query_embedding: list[float] | None,
    ) -> list[ProjectOperatingKnowledge]:
        """B5 selector reuse — ZERO POK-invented weights.

        Maps POK rows onto the selector's note-dict shape
        (``category=domain``, ``summary=body``, ``reference=slug``,
        ``priority='high'`` so the pinned/floor ordering is
        deterministic), runs
        :func:`select_critical_notes_for_injection` with its DEFAULT
        :class:`SelectionConfig` (the configurable fusion
        weights/threshold surface — boot-installed overrides flow
        through the same install seam), then maps the survivors back.
        Pinned bypass is the selector's own D2 rule.
        """
        from daemon.services.critical_notes_selector import (  # noqa: PLC0415
            select_critical_notes_for_injection,
        )

        note_rows = [self._to_note_dict(r) for r in rows]
        embeddings_map: dict[str, list[float]] = {}
        try:
            embeddings_map = self._repo.embeddings_map(rows[0].project_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.info("[POK:Degraded] embeddings map unavailable: %s", exc)
        result = select_critical_notes_for_injection(
            note_rows,
            query or "",
            embeddings_map,
            query_embedding,
        )
        by_id = {r.id: r for r in rows}
        ordered_ids = [n["id"] for n in result.pinned] + [
            n["id"] for n in result.tail
        ]
        seen: set[str] = set()
        out: list[ProjectOperatingKnowledge] = []
        for rid in ordered_ids:
            if rid in seen:
                continue
            seen.add(rid)
            row = by_id.get(rid)
            if row is not None:
                out.append(row)
        return out

    @staticmethod
    def _to_note_dict(row: ProjectOperatingKnowledge) -> dict[str, Any]:
        return {
            "id": row.id,
            "category": row.domain,
            "summary": row.body,
            "reference": row.slug,
            "priority": "high",
            "pinned": bool(row.pinned),
            "created_at": row.created_at,
            "disputed": bool(row.disputed),
        }

    @staticmethod
    def _order_families_slugwise(
        ranked: list[ProjectOperatingKnowledge],
    ) -> list[ProjectOperatingKnowledge]:
        """Family chains in slug order: consecutive members of the same
        family are re-ordered slugwise as a block (the chain never
        splits); unordered slugs keep their ranked relative order."""
        out: list[ProjectOperatingKnowledge] = []
        i = 0
        while i < len(ranked):
            family = _slug_family(ranked[i].slug)
            if family is None:
                out.append(ranked[i])
                i += 1
                continue
            j = i
            block: list[ProjectOperatingKnowledge] = []
            while j < len(ranked) and _slug_family(ranked[j].slug) == family:
                block.append(ranked[j])
                j += 1
            block.sort(key=lambda r: r.slug)
            out.extend(block)
            i = j
        return out

    # ── pok_curate (§4.3) ────────────────────────────────────────────────

    def curate(
        self,
        *,
        project_id: str,
        slug: str,
        agent_id: str,
        pinned: bool | None = None,
        disputed: bool | None = None,
        archived: bool | None = None,
        audience: str | None = None,
        audience_agents: list[str] | None = None,
        source_tier: str | None = None,
        project_name: str | None = None,
    ) -> ProjectOperatingKnowledge:
        """Curator flips. The leader/PM gate is enforced HERE from the
        factory-captured ``agent_id`` (attribution ≠ authorization).

        Pin cap 2 PER PROJECT (``pok_pin_cap``). Archived is
        forward-only (``pok_already_archived`` / ``pok_unarchive_``).
        ``audience_agents=[]`` clears back to the default set.

        ``source_tier`` (Phase 2 — trust-tier addendum T-3): curator-only
        tier flip, both directions (agent↔curated). Omitted (``None``)
        leaves the tier unchanged. Non-curator flips are refused at the
        gate above (``pok_curator_required``) — authority
        reclassification is curation, the established in-place pattern.
        """
        if is_default_project(project_id, project_name):
            raise POKError(
                "pok_default_project",
                "project_operating_knowledge is scoped to non-default "
                "projects (AC10)",
            )
        if not is_curator(agent_id):
            raise POKError(
                "pok_curator_required",
                "pok_curate is leader / project-manager only — "
                f"attribution {agent_id!r} is not a curator "
                "(attribution ≠ authorization)",
            )
        if audience is not None and audience not in POK_AUDIENCES:
            raise POKError(
                "pok_audience_invalid",
                f"audience must be one of {POK_AUDIENCES}",
            )
        if audience_agents is not None:
            bad = [a for a in audience_agents if not isinstance(a, str) or not a.strip()]
            if bad:
                raise POKError(
                    "pok_audience_agents_invalid",
                    f"audience_agents must be agent-id strings; bad: {bad}",
                )
        if source_tier is not None and source_tier not in POK_SOURCE_TIERS:
            raise POKError(
                "pok_source_tier_invalid",
                f"source_tier must be one of {POK_SOURCE_TIERS} "
                "(omitted leaves the tier unchanged — trust-tier "
                "addendum T-3)",
            )
        # THE row that OWNS this slug (deterministic, plan-independent).
        # The lookup this replaces was an UNFILTERED single-row fetch
        # whose row was chosen by the DATABASE PLAN: with a lineage
        # present (a superseded ancestor and its active successor share
        # one slug) PostgreSQL returned the ROOT ancestor, whose status
        # is 'superseded' → the refusal below fired on EVERY
        # successor-generation row ("pok_not_found" on rows that
        # pok_query reports as active). The resolver picks the owner by
        # status precedence (active > archived > superseded).
        row = self._repo.resolve_slug_row(project_id, slug, scope="owner")
        if row is None:
            # TYPED OLD-SLUG POINTER (pok_reslug, ADJ 2): a slug that a
            # curator RENAMED carries no row — refuse with
            # ``pok_slug_renamed`` naming the new slug instead of a bare
            # ``pok_not_found`` (fallback kept when no rename note
            # exists).
            pointer = self._renamed_slug_error(project_id, slug)
            if pointer is not None:
                raise pointer
            raise POKError(
                "pok_not_found",
                f"no entry {slug!r} on this project",
            )
        if row.status == "superseded":
            # Every superseded row has a successor by construction, so
            # this is only reachable when the head of the chain is
            # gone — the dead ancestor is never curated directly.
            raise POKError(
                "pok_not_found",
                f"no active/archived entry {slug!r} on this project "
                "(superseded rows are curated through their successor)",
            )
        if archived is True and row.status == "archived":
            raise POKError(
                "pok_already_archived", f"entry {slug!r} is already archived"
            )
        if archived is False:
            raise POKError(
                "pok_unarchive_forward_only",
                "archived is FORWARD-ONLY — an archived entry cannot "
                "return (write a successor via pok_upsert instead)",
            )
        if pinned is True and not row.pinned:
            pinned_count = self._count_pinned(project_id)
            if pinned_count >= POK_PIN_CAP_PER_PROJECT:
                pinned_slugs = [
                    r.slug
                    for r in self._repo.list_entries(
                        project_id, statuses=("active",)
                    )
                    if r.pinned
                ]
                raise POKError(
                    "pok_pin_cap",
                    f"project already holds {pinned_count} pinned entries "
                    f"— the cap is {POK_PIN_CAP_PER_PROJECT} "
                    "(POK_PIN_CAP_PER_PROJECT, per project); unpin one "
                    f"of: {pinned_slugs}",
                )
        return self._repo.curate(
            row.id,
            pinned=pinned,
            disputed=disputed,
            archived=archived,
            audience=audience,
            audience_agents=(
                audience_agents if audience_agents is not None else UNSET
            ),
            source_tier=source_tier if source_tier is not None else UNSET,
        )

    # ── pok_reslug (§4.3 extension — curator rename IN PLACE) ────────────

    def reslug(
        self,
        project_id: str,
        old_slug: str,
        new_slug: str,
        reason: str,
        agent_id: str,
        project_name: str | None = None,
    ) -> ProjectOperatingKnowledge:
        """Curator rename of an ACTIVE row's slug — IN PLACE, ONE
        transaction, audited.

        WHAT MOVES AND WHAT DOES NOT: the rename rewrites ``slug`` (and
        ``updated_at``) and NOTHING else — ``id``, ``body``,
        ``content_sha256``, ``status``, ``source_tier``, ``pinned``,
        ``superseded_by_id`` and the lineage counters
        (``verify_count`` / ``access_count`` / ``last_verified``) are
        untouched. The row keeps its identity; only its address changes.
        Every OTHER row of the same lineage (the supersede ancestors,
        which share the pre-rename slug) moves with it: ``lineage()``
        resolves the chain by slug equality, so a head-only rename would
        both orphan the ancestors under the OLD slug and break the
        lineage walk. Moving the whole chain keeps the one-slug-per-
        lineage invariant intact.

        AUTHORITY: leader / project-manager only
        (``pok_curator_required`` — attribution ≠ authorization, the
        same in-body gate ``pok_curate`` uses), enforced from the
        FACTORY-CAPTURED ``agent_id``. A ``reason`` is REQUIRED
        (``pok_reason_required``): the rename carries the operational
        claim that justifies it into the audit note.

        REFUSALS (typed, in evaluation order):
        * ``pok_default_project`` — the default project holds no POK rows;
        * ``pok_curator_required`` — not a curator;
        * ``pok_reason_required`` — empty/whitespace reason;
        * ``pok_slug_invalid`` / ``pok_slug_oversize`` — new_slug grammar
          (``[a-z0-9-]+``) / length (``POK_SLUG_MAX_CHARS``);
        * ``pok_reslug_noop`` — new_slug == old_slug;
        * ``pok_slug_renamed`` — no row carries old_slug but a RESLUG
          audit note says it was renamed (the TYPED POINTER, see below);
        * ``pok_not_found`` — no row and no rename note;
        * ``pok_reslug_not_active`` — the owner row is archived /
          superseded (archived is forward-only and a superseded row is a
          dead ancestor: neither address may be rewritten);
        * ``pok_slug_collision`` — new_slug is carried by ANOTHER row,
          ACTIVE or not (see the collision policy below);
        * ``pok_family_full`` — new_slug's family differs from old_slug's
          and that family is at/over ``limits.pok_family_max``.

        COLLISION POLICY (decided + documented): the rename refuses when
        ANY row of the project — active, archived or superseded —
        already carries ``new_slug``. Rationale: ``resolve_slug_row``
        picks ONE owner per slug by status precedence, so two lineages
        sharing a slug would make the owner (and therefore every
        curation/supersede target) ambiguous. The old slug, by contrast,
        becomes FREE for reuse: once no row carries it, a later
        ``pok_upsert`` on it creates a FRESH active row (a new lineage,
        not a continuation of the renamed one).

        OLD-SLUG BEHAVIOR (implemented): after a successful rename the
        row is findable by ``new_slug`` and NEVER by ``old_slug``
        (``resolve_slug_row`` returns ``None`` for both the active and
        the owner scope, because the whole lineage moved). A curator
        lookup (``pok_curate`` / ``pok_reslug``) on a slug with NO row
        consults the ledger's latest RESLUG note whose ``target_slug``
        is that slug and raises ``pok_slug_renamed`` naming the new slug
        (following a rename CHAIN up to 10 hops when the target was
        itself renamed later) instead of a bare ``pok_not_found``;
        ``pok_not_found`` remains the fallback when no rename note
        exists.

        AUDIT: ONE append-only ``POKWriteGateLedger`` row, written in
        the SAME transaction as the rename (the §13.10 same-transaction
        rule the EXECUTION rows follow): ``phase="EXECUTION"`` (the
        ledger's closed phase vocabulary has no RESLUG member and no
        migration is permitted), ``gate_id=None`` (an unjudged curator
        act belongs to no gate chain — and the
        ``uq_pok_ledger_gate_chain`` partial index constrains only
        non-NULL gate ids), ``entry_id`` = the renamed row,
        ``candidate_slug`` = new, ``target_slug`` = old, ``reason`` =
        ``"RESLUG old=<old> -> new=<new> :: <reason>"`` truncated to the
        200-char column, ``judge_explanation`` = the full reason,
        ``executed=True``, ``executed_by``/``agent_id`` = the curator,
        ``executed_body_sha256`` = the row's content hash (the body did
        not change — the digest PROVES it).
        """
        if is_default_project(project_id, project_name):
            raise POKError(
                "pok_default_project",
                "project_operating_knowledge is scoped to non-default "
                "projects (AC10)",
            )
        if not is_curator(agent_id):
            raise POKError(
                "pok_curator_required",
                "pok_reslug is leader / project-manager only — "
                f"attribution {agent_id!r} is not a curator "
                "(attribution ≠ authorization)",
            )
        reason_text = (reason or "").strip()
        if not reason_text:
            raise POKError(
                "pok_reason_required",
                "a reason (the operational claim) is required — state "
                "why this slug is being renamed",
            )
        old_slug = (old_slug or "").strip()
        new_slug = (new_slug or "").strip()
        if not new_slug or not POK_SLUG_PATTERN.match(new_slug):
            raise POKError(
                "pok_slug_invalid",
                "new_slug must match [a-z0-9-]+ (kebab-case, lowercase)",
                slug=new_slug,
            )
        if len(new_slug) > POK_SLUG_MAX_CHARS:
            raise POKError(
                "pok_slug_oversize",
                f"new_slug is {len(new_slug)} chars — bound is "
                f"{POK_SLUG_MAX_CHARS} (POK_SLUG_MAX_CHARS)",
                slug=new_slug,
            )
        if old_slug == new_slug:
            raise POKError(
                "pok_reslug_noop",
                f"old_slug and new_slug are the same ({old_slug!r}) — "
                "there is nothing to rename",
                slug=old_slug,
            )
        row = self._repo.resolve_slug_row(project_id, old_slug, scope="owner")
        if row is None:
            pointer = self._renamed_slug_error(project_id, old_slug)
            if pointer is not None:
                raise pointer
            raise POKError(
                "pok_not_found",
                f"no entry {old_slug!r} on this project",
                slug=old_slug,
            )
        if row.status != "active":
            raise POKError(
                "pok_reslug_not_active",
                f"entry {old_slug!r} is {row.status} — only an ACTIVE row "
                "may be re-slugged (archived is forward-only, and a "
                "superseded row is a dead ancestor curated through its "
                "successor)",
                slug=old_slug,
                status=row.status,
            )
        colliding = self._repo.resolve_slug_row(project_id, new_slug, scope="owner")
        if colliding is not None:
            raise POKError(
                "pok_slug_collision",
                f"slug {new_slug!r} is already held by a "
                f"{colliding.status} row — the rename would put two "
                "lineages under one slug and make the owner ambiguous; "
                "pick a free slug (the old slug, once released, is free "
                "for reuse)",
                new_slug=new_slug,
                colliding_slug=new_slug,
                colliding_status=colliding.status,
                colliding_id=colliding.id,
            )
        # FAMILY ADMISSION: a rename INTO a different family must not
        # breach that family's bound (the rename is not a new row, but
        # it does add a member to the target family). Same-family
        # renames move nothing — the count is unchanged by construction.
        family = _slug_family(new_slug)
        if family is not None and family != _slug_family(old_slug):
            family_error = self._family_admission_error(
                project_id, family, renamed_from=old_slug
            )
            if family_error is not None:
                raise family_error
        ledger_row = POKWriteGateLedger(
            project_id=project_id,
            # The ledger phase vocabulary is CLOSED (no RESLUG member)
            # and no migration is allowed — the note rides EXECUTION
            # with a NULL gate id (unjudged curator act, no chain).
            phase="EXECUTION",
            gate_id=None,
            entry_id=row.id,
            candidate_slug=new_slug,
            target_slug=old_slug,
            reason=(
                f"{RESLUG_REASON_PREFIX}old={old_slug} -> "
                f"new={new_slug} :: {reason_text}"
            )[:200],
            judge_explanation=reason_text,
            executed=True,
            executed_by=agent_id or "unknown",
            agent_id=agent_id or "unknown",
            executed_body_sha256=content_hash(row.body),
        )
        try:
            renamed = self._repo.reslug(row.id, new_slug, ledger_row=ledger_row)
        except Exception as exc:  # noqa: BLE001 — integrity race → typed
            if not _is_slug_unique_violation(exc):
                raise  # re-raise: NOT a slug conflict (D-1/H2)
            raise POKError(
                "pok_slug_collision",
                "a concurrent write landed the same active slug — "
                "re-read and retry the rename with a free slug",
                new_slug=new_slug,
                colliding_slug=new_slug,
            ) from exc
        if renamed is None:
            raise POKError(
                "pok_not_found",
                f"entry {old_slug!r} vanished during the reslug",
                slug=old_slug,
            )
        return renamed

    def _latest_reslug_note(
        self, project_id: str, slug: str
    ) -> POKWriteGateLedger | None:
        """The LATEST rename note whose ``target_slug`` is ``slug``.

        Only RESLUG-marker rows count (the marker is what distinguishes
        a rename note from a gate verdict / execution row that happens
        to carry a ``target_slug``): the ledger's ``phase`` vocabulary
        is shared, so the discriminator lives in ``reason``.
        ``query_ledger`` returns oldest-first, so the walk is reversed.

        NEVER-RAISE: the lookup is a READ on a refusal path — a store
        failure degrades to "no note" (the caller keeps its own
        ``pok_not_found``) instead of raising into the tool surface.
        """
        try:
            rows = self._repo.query_ledger(project_id, phase="EXECUTION", limit=None)
        except Exception as exc:  # noqa: BLE001 — degrade, never raise
            logger.info("[POK:Degraded] reslug pointer lookup failed: %s", exc)
            return None
        for note in reversed(rows):
            if (note.target_slug or "") != slug:
                continue
            if not (note.reason or "").startswith(RESLUG_REASON_PREFIX):
                continue
            return note
        return None

    def _renamed_slug_error(
        self, project_id: str, slug: str
    ) -> POKError | None:
        """The TYPED OLD-SLUG POINTER: ``pok_slug_renamed`` or ``None``.

        A curator lookup on a slug that carries NO row consults the
        ledger's rename notes. When the latest note for the slug names a
        new slug that RESOLVES to a row, the refusal is
        ``pok_slug_renamed`` (naming old → new) instead of a bare
        ``pok_not_found``. A CHAIN (a → b → c) is followed up to 10
        hops, so the pointer always names a slug that exists today.
        ``None`` means "no rename note" — the caller keeps its own
        ``pok_not_found`` refusal.
        """
        current = slug
        seen: set[str] = set()
        last_target: str | None = None
        while current not in seen and len(seen) < 10:
            seen.add(current)
            note = self._latest_reslug_note(project_id, current)
            if note is None:
                break
            nxt = (note.candidate_slug or "").strip()
            if not nxt:
                break
            last_target = nxt
            if self._repo.resolve_slug_row(project_id, nxt, scope="owner") is not None:
                break
            current = nxt
        if last_target is None:
            return None
        return POKError(
            "pok_slug_renamed",
            f"slug {slug!r} was renamed to {last_target!r} — the old slug "
            "carries no row (a curator re-slugged it); use the new slug. "
            "The old slug is FREE for reuse: a write under it would "
            "create a FRESH row, not revive the renamed one",
            old_slug=slug,
            new_slug=last_target,
        )

    def _count_pinned(self, project_id: str) -> int:
        return sum(
            1
            for r in self._repo.list_entries(project_id, statuses=("active",))
            if r.pinned
        )

    # ── embeddings companion (lazy-mint hook) ────────────────────────────

    # WIRED-BUT-DORMANT (M10, council micro-fold 2026-11-07):
    # the embedding hook is design-required (schema + service
    # presence) but no caller invokes it yet — the lazy-mint path
    # lands in a later phase. Drift-risk mitigation: this comment
    # marks the dormancy so a future reader does not assume the
    # hook is live. upsert_embedding (the sync primitive) is the
    # real entry point; ensure_embedding wraps it with never-raise.
    async def ensure_embedding(self, entry_id: str) -> bool:
        """Best-effort single-entry embedding mint (the write-path
        hook). ``False`` = lag (the entry reads BM25-only until the
        next mint attempt) — never raises (AC14 posture)."""
        row = self._repo.get(entry_id)
        if row is None:
            return False
        try:
            from daemon.services.critical_notes_embedding import (  # noqa: PLC0415
                embed_critical_note_text,
            )

            vector = await embed_critical_note_text(
                f"{row.domain} {row.body} {row.slug}"
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.info("[POK:Degraded] embed mint failed: %s", exc)
            return False
        if not vector:
            return False
        self._repo.upsert_embedding(entry_id, vector)
        return True
