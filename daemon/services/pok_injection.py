"""POK per-view injection admission (Phase 1 T6 — ER-1 / §4.5.1).

The AUDIENCE-DIMENSIONED admission pipeline behind
``build_pok_context_message``. Everything here operates PER VIEW —
an agent's view is selected from ITS visible entry set, and the
8-entry / 2,900-char budget never sums across audiences (the
audience filter PRECEDES admission, so the project-wide worst case
bounds every view without re-derivation — §4.5 bounded arithmetic).

Pipeline (order is load-bearing):

1. **AUDIENCE FILTER FIRST** (ER-1.2): visible set = ACTIVE rows
   whose effective audience includes the viewer's factory-captured
   ``agent_id``. Defaults (design-time constants in code, plan §8):
   operation → {ari, leader, devops, sonic-leader, sonic-developer};
   implementation → {leader, developer, sonic-developer}; both → every
   agent on the project. A curator-set ``audience_agents`` REPLACES the
   default set when present.
2. **Exclusions within the visible set** (F3 extended): disputed
   rows are excluded-for-view (suppress injection, stay readable);
   an audience-INVISIBLE member is an excluded row FOR THAT VIEW.
   Phase 2 (trust-tier addendum T-2/T-4): an audience-invisible
   CURATED row is likewise an excluded row FOR THAT VIEW — no
   curated drag, no cross-view leakage.
3. **Pinned tier first** (≤2 pins, PER PROJECT): a pinned member
   carries its whole visible family adjacent in slug order at the
   pinned position; a doubly-pinned family is counted ONCE on rows
   AND chars; a pinned-member exclusion CANCELS the drag.
4. **CURATED BAND** (Phase 2 — trust-tier addendum T-2): curated
   rows of the visible set in slug order, cap 2 PER VIEW, NO family
   drag (each curated row is its own unit — a curated member does
   NOT pull its family; the family's other members stay ranked
   candidates), all INSIDE the shared 8-entry / 2,900c budget (no
   separate slice). Non-fitting curated units are skipped
   (pinned-tier precedent). No ranking boost (rejected Option A —
   B5/A-12 prohibit POK-invented weights): band placement, not a
   tier multiplier. NO in-block [CURATED] marker in v1 (conservative
   default — band position signals status; the 332c entry ceiling
   stays exact).
5. **Ranked actives**: the remaining visible rows in selector-fusion
   rank (B5 reuse — zero POK-invented weights; the turn-1 user
   query drives the fusion, the ari seam passes the empty query and
   the selector's floor supplies the deterministic baseline), with
   the 30-day decay rank-down (``[stale Nd]`` — ranks down, never
   drops). A family containing an already-band-admitted member
   renders its REMAINING visible members as one ranked unit (the
   band admits single rows only).
6. **F5 rider**: stop where rendered chars would exceed
   ``POK_BLOCK_MAX_CHARS`` (2,900, FULL block wrapper-inclusive) or
   entries would exceed ``POK_BLOCK_MAX_ENTRIES`` (8); the tail
   counts the remainder. Families atomic throughout the ranked scan
   — a family is admitted whole (visible members contiguous in slug
   order) or not at all; zero visible survivors → the family does
   not render in that view.

NEVER-RAISE contract (§4.9): every public entry returns a result
object; all store failures degrade to "no block" + WARNING (the
``:5083`` swallow family) — the injection path must never break the
turn. The once-per-instance flag is NEVER WRITTEN here —
``assemble_context_messages`` BUILDS ONLY; the consumer
(``instance_messaging.py``) writes it after the persistent half is
CONFIRMED to carry the block (AM-22 discipline, memoir precedent).
"""

from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from daemon.repositories.pok.models import (
    POK_FAMILY_SLUG_PATTERN,
    ProjectOperatingKnowledge,
)
# ── §4.7 sizing constants (imported from the service module's single
#    source so the render arithmetic measures the same bytes the tools
#    enforce) ──────────────────────────────────────────────────────────
from daemon.services.pok_service import (
    POK_BLOCK_MAX_CHARS,
    POK_BLOCK_MAX_ENTRIES,
    POK_CURATED_CAP_PER_VIEW,
    POK_PIN_CAP_PER_PROJECT,
    POK_VERIFY_WINDOW_DAYS,
)

__all__ = [
    "AdmissionResult",
    "DEFAULT_AUDIENCE_SETS",
    "OmissionReceipt",
    "POK_BLOCK_TITLE",
    "POK_ENTRY_TEMPLATE",
    "POK_FAMILY_RE",
    "POK_HEADER_LINE",
    "POK_INJECTION_FLAG",
    "POK_OMISSION_RECEIPT_MAX_ENTRIES",
    "POK_RETRIEVAL_OMISSION_REASONS",
    "POK_TAIL_TEMPLATE",
    "RETRIEVAL_APPEND_DROP_APPEND_FAILED",
    "RETRIEVAL_APPEND_DROP_RECEIPT_UNBUILDABLE",
    "StaleMark",
    "ViewEntry",
    "admit_view",
    "effective_audience_agents",
    "make_retrieval_recorder",
    "pok_block_present",
    "render_pok_block",
    "retrieval_append_drop_modes",
    "retrieval_append_drops",
    "row_is_visible",
    "stale_days",
]

logger = logging.getLogger(__name__)

#: The once-per-instance metadata key. Written by the CONSUMER
#: (``instance_messaging.py``, the AM-22 discipline), read fresh by
#: the seam every assembly (revive-safe). The builder NEVER writes it.
POK_INJECTION_FLAG = "pok_injected"

#: ── RETRIEVAL-OMISSION REASON TOKENS (learning-engine Phase 4, T4.2) ──
#:
#: ONE LABEL, ONE POPULATION: these tokens name WHAT THE VIEW LEFT
#: OUT — the units a per-view admission did not render. They are a
#: DIFFERENT population from the WRITE-GATE refusal lexemes
#: (``daemon/services/learning_engine/signals.py`` —
#: ``PUBLISHED_REFUSAL_REASON_LEXEMES``: ``pok_gate_reject``,
#: ``pok_active_cap``, ``pok_family_full``, ``pok_dispute_laundering``,
#: ``pok_slug_conflict``), which name WHY A WRITE WAS REFUSED. The two
#: vocabularies are DISJOINT by construction and a test pins that.
#:
#: The meanings, one line each:
#:
#: * ``pok_view_unit_over_budget`` — the unit that did NOT FIT the
#:   block budget (the entry cap or the char cap); it is the FIRST
#:   unit the budget rejected.
#: * ``pok_view_tail_after_cut`` — the units AFTER the cut: the ranked
#:   scan had already stopped (``stop`` was already True), so this
#:   unit was never even measured against the budget.
#: * ``pok_view_family_remainder`` — the family members that never
#:   rendered (the family was not reached by the ranked scan).
#:
#: ── UNREACHABILITY OF THE THIRD TOKEN (reported, not fixed) ──────
#: ``pok_view_family_remainder`` is CORRECT but CANNOT FIRE today: the
#: family-remainder site counts a family only when the ranked scan
#: never reached it, which requires every one of its members to be in
#: ``consumed_ids`` — and every CONSUMED member is also ADMITTED (the
#: pinned drag admits the whole block; the curated band admits the
#: single row it consumes). So the site's count is always 0. The token
#: and its mint site are kept CORRECT (a future admission change can
#: reach them); no fixture pretends to reach them.
POK_RETRIEVAL_OMISSION_REASONS: tuple[str, ...] = (
    "pok_view_unit_over_budget",
    "pok_view_tail_after_cut",
    "pok_view_family_remainder",
)

#: The CAP on the omission receipt's NAMED list (learning-engine Phase
#: 4, T4.2 — the cap is T4.2's to fix).
#:
#: WHY THE ARRAY IS BOUNDED: the receipt rides the SHARED INJECTION
#: PATH — every agent's every turn. An unbounded slug array there is a
#: DEFECT (G4.5): the omission count is unbounded (a view can hold
#: hundreds of visible rows against an 8-entry budget), so an
#: unbounded array would put an arbitrarily large object on the hot
#: path.
#:
#: WHY THIS VALUE: twice the block's own entry cap
#: (``POK_BLOCK_MAX_ENTRIES`` = 8) — a single-block overflow is
#: ALWAYS fully named, and the array stays a small, FIXED size on the
#: shared path. The units beyond the cap are NOT dropped: the exact
#: count stays in ``AdmissionResult.omitted`` and the remainder count
#: in ``AdmissionResult.omissions_remaining`` (the reader renders
#: "and N more").
POK_OMISSION_RECEIPT_MAX_ENTRIES = 16

#: ── the counted-drop counter (learning-engine Phase 4, G4.12) ──
#:
#: PROCESS-LOCAL and NON-DURABLE: an in-process integer, guarded by a
#: lock, incremented ONLY inside the injection-side receipt path's
#: never-raise containment. It is NOT a ledger row — the T4.1 ALTER
#: costs zero new rows and zero new commits, and this counter adds
#: none either. It exists so "the retrieval metric was lost" is
#: COUNTABLE without a durable write.
#:
#: ONE POPULATION: the INJECTION-side receipt path only. The
#: query-side recorder (``daemon/services/pok_service.py``) is a
#: DIFFERENT population and stays LOG-ONLY — the asymmetry is
#: deliberate and reported, not an oversight.
#:
#: ONE COUNTER, TWO MODES — the MODE says WHICH containment fired:
#:
#: * ``append_failed`` — the ledger append raised (the recorder's
#:   except branch);
#: * ``receipt_unbuildable`` — the omission receipt could not be
#:   BUILT or SERIALISED (the receipt build's own containment).
#:
#: There is NO second counter: the modes are metadata about the SAME
#: drops, not a second population (one label, one population).
RETRIEVAL_APPEND_DROP_APPEND_FAILED = "append_failed"
RETRIEVAL_APPEND_DROP_RECEIPT_UNBUILDABLE = "receipt_unbuildable"

_retrieval_append_drops = 0
_retrieval_append_drop_modes: list[str] = []
_retrieval_append_drops_lock = threading.Lock()


def _count_retrieval_append_drop(mode: str) -> None:
    """Count ONE dropped retrieval event, with its MODE.

    Process-local and non-durable (see the module-level note). The
    caller MUST already be inside a never-raise containment — this
    function never raises.
    """
    global _retrieval_append_drops
    with _retrieval_append_drops_lock:
        _retrieval_append_drops += 1
        _retrieval_append_drop_modes.append(mode)


def retrieval_append_drops() -> int:
    """How many INJECTION-side retrieval events have been dropped.

    PROCESS-LOCAL, NON-DURABLE counter (see the module-level note).
    There is deliberately NO reset function: a test reads the DELTA
    (before/after), so a reset would be a foot-gun that could hide a
    real drop.

    Returns:
        The process-local count of dropped injection-side events.
    """
    with _retrieval_append_drops_lock:
        return _retrieval_append_drops


def retrieval_append_drop_modes() -> tuple[str, ...]:
    """The MODE of each counted drop, in the order they happened.

    The reader of a counter that says "one drop" needs to know WHICH
    containment fired — ``append_failed`` (the ledger append raised)
    or ``receipt_unbuildable`` (the receipt could not be built or
    serialised).

    Returns:
        The tuple of drop modes, oldest first.
    """
    with _retrieval_append_drops_lock:
        return tuple(_retrieval_append_drop_modes)

#: The block title — ``_make_context_message`` renders the canonical
#: ``[SYSTEM CONTEXT: <title>]`` wrapper around it (47 chars:
#: CONTEXT_PREFIX 17 + title 27 + CONTEXT_SUFFIX 3 — §4.5 wrapper).
POK_BLOCK_TITLE = "Project Operating Knowledge"

#: The fixed list-item template (the content fence): the ONLY variable
#: slots are slug/domain/audience/stale-mark/escaped-body — the body
#: is escaped + newline-flattened before insertion, so no structural
#: token survives (A-29 render side). Overhead per entry (template
#: without body) = 2 + 44 + 3 + 11 + 1 + 14 + 10 + 2 ≤ 87 ≤ 92
#: (the §4.5 per-entry overhead bound: 332 ceiling = 240 escaped body
#: + 92 overhead).
POK_ENTRY_TEMPLATE = "- {slug} [{domain}|{audience}{stale}]: {body}"

#: The tail line (counts the remainder — F5 rider).
POK_TAIL_TEMPLATE = (
    "({n} more entr{'y' if n == 1 else 'ies'} not shown — use pok_query "
    "for the full view)"
)

#: The header line rendered inside the block content.
POK_HEADER_LINE = f"## {POK_BLOCK_TITLE}"

#: Slug-family regex (single-sourced from the models module).
POK_FAMILY_RE = re.compile(POK_FAMILY_SLUG_PATTERN)

#: Default audiences for ACTIVE injection (§4.5.1 — design-time
#: constants in code; ER-1 ruling: leader INCLUDED in operation —
#: it runs the ops lanes). v0.30.5 sonic-routing amendment (user
#: ruling 2026-11-14): the sonic team is the DEFAULT project-work lane,
#: so sonic-leader + sonic-developer join `operation` and sonic-developer
#: joins `implementation` — ops + implementation knowledge reaches the
#: speed lane too.
DEFAULT_AUDIENCE_SETS: dict[str, frozenset[str]] = {
    "operation": frozenset({"ari", "leader", "devops", "sonic-leader", "sonic-developer"}),
    "implementation": frozenset({"leader", "developer", "sonic-developer"}),
    # "both" is universal — modeled as None (no set membership test).
}


# CANONICAL: models.py::POK_FAMILY_SLUG_PATTERN + pok_service.py::_slug_family — do not drift
def _slug_family(slug: str) -> str | None:
    m = POK_FAMILY_RE.match(slug)
    return m.group(1) if m else None


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def stale_days(row: ProjectOperatingKnowledge, *, now: datetime | None = None) -> int | None:
    """Days since ``last_verified`` past the 30-day window (AC5), or
    ``None`` when the row is fresh / never verified (an
    unverified-but-new row is NOT stale — only an old verification
    stamp decays)."""
    verified = _parse_iso(row.last_verified)
    if verified is None:
        return None
    now_dt = now or datetime.now(timezone.utc)
    if verified.tzinfo is None:
        verified = verified.replace(tzinfo=timezone.utc)
    days = (now_dt - verified).days
    if days > POK_VERIFY_WINDOW_DAYS:
        return days
    return None


def _deterministic_rank(
    rows: list[ProjectOperatingKnowledge], *, now: datetime | None = None
) -> list[ProjectOperatingKnowledge]:
    """The §4.4 deterministic admission ordering: decay ranks down
    (fresh first, stale after — AC5, never drops); observed provenance
    ranks before declared; then access mass (access_count, then
    verify_count, both DESC); then slug ASC for total determinism.
    Pure + stable — the same rows always produce the same order."""
    def _key(row: ProjectOperatingKnowledge):
        return (
            1 if stale_days(row, now=now) is not None else 0,
            0 if row.provenance == "observed" else 1,
            -(row.access_count or 0),
            -(row.verify_count or 0),
            row.slug,
        )

    return sorted(rows, key=_key)


def effective_audience_agents(row: ProjectOperatingKnowledge) -> set[str] | None:
    """The effective audience set for ACTIVE injection.

    Returns ``None`` for the universal case (``both`` without a
    curator override — every agent on the project sees the entry);
    otherwise the set of agent ids (a curator ``audience_agents``
    override REPLACES the default set when present).
    """
    if row.audience_agents:
        try:
            parsed = json.loads(row.audience_agents)
            if isinstance(parsed, list):
                return {str(a) for a in parsed if str(a).strip()}
            logger.warning(
                "[POK:Degraded] non-list audience_agents on %s — "
                "falling back to the default set",
                row.slug,
            )
        except (ValueError, TypeError):
            logger.warning(
                "[POK:Degraded] malformed audience_agents on %s — "
                "falling back to the default set",
                row.slug,
            )
    if row.audience == "both":
        return None
    return set(DEFAULT_AUDIENCE_SETS.get(row.audience, set()))


def row_is_visible(row: ProjectOperatingKnowledge, agent_id: str | None) -> bool:
    """The audience filter for ONE row (ER-1.2). ``agent_id`` is the
    FACTORY-CAPTURED id — mapping by agent_id is the proven in-body
    pattern."""
    effective = effective_audience_agents(row)
    if effective is None:
        return True
    return (agent_id or "") in effective


# ── result shapes ─────────────────────────────────────────────────────────


@dataclass
class StaleMark:
    """AC5: the ``[stale Nd]`` decoration — ranks down, never drops."""

    days: int

    def render(self) -> str:
        return f" [stale {self.days}d]"


@dataclass
class ViewEntry:
    """One admitted row plus its per-view decorations."""

    row: ProjectOperatingKnowledge
    stale: StaleMark | None = None
    # "pinned" | "curated" (Phase 2 curated band) | "ranked" — the
    # band position carries the curated status in-block (addendum
    # T-4: NO in-block [CURATED] marker in v1).
    tier: str = "ranked"

    def render(self) -> str:
        # Content fence (A-29 render side): flatten newlines FIRST,
        # then escape_for_context_block (lazy import — cycle-neutral:
        # context_messages imports THIS module for the builder). The
        # fixed template carries no slot a structural token survives.
        from daemon.services.context_messages import (  # noqa: PLC0415
            escape_for_context_block,
        )

        body = (self.row.body or "").replace("\r", " ").replace("\n", " ").strip()
        body = escape_for_context_block(body)
        # A2 (council fold, 2026-11-07): slug-slot defense-in-depth
        # at RENDER time (the minimal choice — no schema CHECK, so no
        # dev-vs-live PG schema drift; the write fence already
        # validates [a-z0-9-], but legacy/pre-bound rows are flattened
        # here so a forged slug cannot carry structure). Flattening is
        # a no-op for any tool-written slug.
        slug = (self.row.slug or "").replace("\r", "").replace("\n", "").strip()
        mark = self.stale.render() if self.stale is not None else ""
        return POK_ENTRY_TEMPLATE.format(
            slug=slug,
            domain=self.row.domain,
            audience=self.row.audience,
            stale=mark,
            body=body,
        )


@dataclass(frozen=True)
class OmissionReceipt:
    """ONE omitted unit — the identity of what a view left out.

    The receipt is a RETURN VALUE, NOT a durable row: there is NO
    ledger row, NO table, NO phase token and NO write behind it. It
    rides the :class:`AdmissionResult` and dies with it.

    A receipt names the omitted row's SLUG (the identity an operator
    reads), the REASON TOKEN (which of
    :data:`POK_RETRIEVAL_OMISSION_REASONS` applied) and, when it is
    cheap, the entry id (the row's own identity, so a caller can
    resolve the omitted row without a second lookup).

    FROZEN: a receipt is a fact about one admission, not a mutable
    accumulator.
    """

    slug: str
    reason: str
    entry_id: str | None = None


@dataclass
class AdmissionResult:
    """The per-view admission outcome (render-ready, ordered).

    ``entries`` is the FINAL ordered list (pinned tier first, then
    ranked actives — families contiguous in slug order within each
    tier). ``omitted`` counts the tail remainder. ``agent_id`` is the
    view key (stable id ``pok:{project_id}`` is minted by the
    builder, per project — the audience dimension is per-view state,
    not per-block identity).

    ``omissions`` is the RECEIPT for those omissions (learning-engine
    Phase 4, T4.2): up to
    :data:`POK_OMISSION_RECEIPT_MAX_ENTRIES` named
    :class:`OmissionReceipt` entries — the omitted units' SLUGS, not
    merely a count — plus ``omissions_remaining``, the number of
    omitted units the receipt did NOT name (the reader renders "and N
    more").

    THE INVARIANT (G4.5, amended): ``len(omissions) <=
    POK_OMISSION_RECEIPT_MAX_ENTRIES`` AND ``len(omissions) +
    omissions_remaining == omitted``. The receipt carries the SAME
    population the counter counts — the units the in-band count
    covers. The populations the counter does NOT cover (non-active
    rows, audience-invisible rows, disputed rows) stay OUT of the
    receipt: they are REPORTED as an accounting gap, never invented.
    """

    entries: list[ViewEntry] = field(default_factory=list)
    omitted: int = 0
    visible_total: int = 0
    agent_id: str | None = None
    degraded: bool = False
    omissions: list[OmissionReceipt] = field(default_factory=list)
    omissions_remaining: int = 0


def _attach_omission_receipt(
    result: AdmissionResult,
    omitted_units: list[tuple[str, str, str | None]],
) -> None:
    """Build and CAP the omission receipt onto the admission result.

    NEVER-RAISE (Fence 7): the receipt sits on the shared injection
    path, so a receipt that CANNOT BE BUILT OR SERIALISED must cost a
    counted drop — never the POK block, never an exception into the
    caller. The posture is EXACTLY the recorder's: the block still
    renders, the count is still exact, and the drop is counted with
    the ``receipt_unbuildable`` MODE.

    The NAMED list is capped at
    :data:`POK_OMISSION_RECEIPT_MAX_ENTRIES`; the units beyond the
    cap are not dropped — they are counted in ``omissions_remaining``
    (the reader renders "and N more"), and the exact total stays in
    ``omitted``.

    The invariant, in BOTH the success and the failure path:
    ``len(result.omissions) + result.omissions_remaining ==
    result.omitted``.
    """
    try:
        receipts = [
            OmissionReceipt(slug=slug, reason=reason, entry_id=entry_id)
            for slug, reason, entry_id in omitted_units
        ]
    except Exception as exc:  # noqa: BLE001 — Fence 7 never-raise
        # The receipt could not be built or serialised: the exact
        # count survives, the named list is empty, and ONE drop is
        # counted with its mode.
        _count_retrieval_append_drop(
            RETRIEVAL_APPEND_DROP_RECEIPT_UNBUILDABLE
        )
        logger.warning(
            "[POK:Degraded] omission receipt could not be built (%s) — "
            "%d omitted unit(s) stay uncounted by name; the POK block "
            "is unaffected",
            exc,
            len(omitted_units),
        )
        result.omissions = []
        result.omissions_remaining = len(omitted_units)
        return
    capped = receipts[:POK_OMISSION_RECEIPT_MAX_ENTRIES]
    result.omissions = capped
    result.omissions_remaining = len(receipts) - len(capped)


def admit_view(
    rows: list[ProjectOperatingKnowledge],
    *,
    agent_id: str | None,
    query: str = "",
    query_embedding: list[float] | None = None,
    rank_fn: Callable[..., Any] | None = None,
    now: datetime | None = None,
    project_id: str | None = None,
    embeddings_map: dict[str, list[float]] | None = None,
    on_retrieval: Callable[[list["ViewEntry"]], None] | None = None,
) -> AdmissionResult:
    """THE per-view admission (audience filter FIRST — ER-1.2).

    ``rank_fn`` is the B5 selector hook: ``callable(rows, query,
    query_embedding, embeddings_map) -> ordered rows``. The caller
    (the context seam / the ari seam) supplies the
    ``POKService._rank_with_selector``-shaped function; ``None``
    degrades to slug order (the deterministic fallback — the pin
    tier and F5 arithmetic are unaffected).

    ``on_retrieval`` is the RETRIEVAL-EVENT CAPTURE HOOK
    (pok-write-gate Phase 1, T1.5): it is called with the
    :class:`ViewEntry` list that was actually ADMITTED to this view,
    so the caller can record a ledger RETRIEVAL event per injected
    row (each entry carries its ``row``). The ledger's retrieval
    counts SUPERSEDE ``access_count`` for the librarian — they
    disambiguate query-vs-injection, which ``access_count`` alone
    cannot (design-amendments-v2 §13.2 fork J, amendment 1). The hook
    is OPTIONAL and NEVER raises into the admission path: a failed
    capture degrades to a WARNING, never to a missing POK block
    (§4.9 never-raise discipline).

    ── RETRIEVAL EVENTS: BOTH sides are WIRED ──────────────────────
    Both live ``admit_view`` call sites (the context-block seam and
    the ari seam) pass ``on_retrieval=make_retrieval_recorder(...)``
    (pok-write-gate Phase 10, T10.13 — the W-1 close), so an injected
    row lands a ledger RETRIEVAL row with ``source="injection"``. The
    READ side is wired too (pok-write-gate Phase 12):
    :meth:`POKService.query
    <daemon.services.pok_service.POKService.query>` appends one
    ``source="query"`` RETRIEVAL row per returned row — the ``source``
    column is the query-vs-injection disambiguator the librarian's
    J-metric chain reads.

    NEVER RAISES (§4.9): any failure degrades to an empty result
    with ``degraded=True`` (no block this turn; the once-flag stays
    unwritten and the next turn retries).
    """
    result = AdmissionResult(agent_id=agent_id)
    try:
        # 0. ACTIVE only (F3 status exclusions — the invariant floor).
        active = [r for r in rows if r.status == "active"]
        # 1. AUDIENCE FILTER FIRST (ER-1.2).
        visible = [r for r in active if row_is_visible(r, agent_id)]
        result.visible_total = len(visible)
        # 2. Disputed excluded-for-view (suppress injection; readable
        #    via pok_query — ER-1.4 untouched). The visible candidate
        #    set drives EVERY tier below — excluded rows never render.
        candidates = [r for r in visible if not r.disputed]

        # Family partition over the candidates (visible survivors only;
        # slug order within each family — the atomic, contiguous block).
        families: dict[str, list[ProjectOperatingKnowledge]] = {}
        for row in candidates:
            fam = _slug_family(row.slug)
            if fam is not None:
                families.setdefault(fam, []).append(row)
        for fam_rows in families.values():
            fam_rows.sort(key=lambda r: r.slug)

        def _mark(row: ProjectOperatingKnowledge) -> StaleMark | None:
            d = stale_days(row, now=now)
            return StaleMark(days=d) if d is not None else None

        def _unit_cost(members: list[ProjectOperatingKnowledge]) -> tuple[int, int]:
            """(rows, chars) for one unit — entry renders + newlines."""
            chars = 0
            for m in members:
                ve = ViewEntry(row=m, stale=_mark(m))
                chars += len(ve.render()) + 1
            return len(members), chars

        # Reserve the header + the eventual tail line inside the
        # wrapper-inclusive budget (the builder measures the FULL
        # block; this reservation is the admission-side mirror).
        used_rows = 0
        used_chars = len(POK_HEADER_LINE) + 1 + len(
            "(999 more entries not shown — use pok_query for the full view)"
        )

        def _fits(n_rows: int, n_chars: int) -> bool:
            return (
                used_rows + n_rows <= POK_BLOCK_MAX_ENTRIES
                and used_chars + n_chars <= POK_BLOCK_MAX_CHARS
            )

        def _admit(members: list[ProjectOperatingKnowledge], tier: str) -> None:
            nonlocal used_rows, used_chars
            for m in members:
                admitted.append(
                    ViewEntry(row=m, stale=_mark(m), tier=tier)
                )
                used_rows += 1
            _, c = _unit_cost(members)
            used_chars += c

        admitted: list[ViewEntry] = []
        #: The omitted units, collected as PLAIN tuples first — the
        #: receipt OBJECTS are built later, in one contained step (see
        #: :func:`_attach_omission_receipt`), so a receipt that cannot
        #: be built costs a counted drop and never the POK block.
        omitted_units: list[tuple[str, str, str | None]] = []
        consumed_ids: set[str] = set()
        consumed_fams: set[str] = set()

        # 3. PINNED TIER FIRST (≤2 pins per project — enforced at
        #    write/curate; capped defensively here). Pinned order:
        #    slug. A pinned member DRAGS its whole visible family as a
        #    contiguous block at the pinned position; a doubly-pinned
        #    family is consumed ONCE; a pinned-member exclusion never
        #    reaches `candidates`, so the drag carries visible
        #    survivors only — and if the pinned member itself is
        #    excluded, no drag happens (exclusion cancels the drag).
        pinned_rows = sorted(
            (r for r in candidates if r.pinned), key=lambda r: r.slug
        )[:POK_PIN_CAP_PER_PROJECT]
        pinned_family_ids: set[str] = set()
        for prow in pinned_rows:
            fam = _slug_family(prow.slug)
            if fam is not None:
                if fam in pinned_family_ids:
                    continue  # doubly-pinned family — counted once
                block = families.get(fam, [prow])
                pinned_family_ids.add(fam)
            else:
                block = [prow]
            n, c = _unit_cost(block)
            if not _fits(n, c):
                continue
            _admit(block, tier="pinned")
            consumed_ids.update(m.id for m in block)
            if fam is not None:
                consumed_fams.add(fam)

        # 3.5 CURATED BAND (Phase 2 — trust-tier addendum T-2):
        #     curated rows of the visible set, slug order, cap 2 PER
        #     VIEW, NO family drag, SHARED budget. Rows already
        #     admitted by the pinned drag (a pinned family may carry
        #     a curated member — the drag consumes it) are skipped.
        #     Non-fitting units are skipped (pinned-tier precedent —
        #     the band keeps trying later rows until the cap or the
        #     pool is exhausted). The band admits SINGLE rows: a
        #     curated member does NOT pull its family (no curated
        #     drag — the family's other members remain ranked
        #     candidates, consumed-aware below).
        curated_pool = sorted(
            (
                r
                for r in candidates
                if r.source_tier == "curated" and r.id not in consumed_ids
            ),
            key=lambda r: r.slug,
        )
        curated_admitted = 0
        for crow in curated_pool:
            if curated_admitted >= POK_CURATED_CAP_PER_VIEW:
                break
            n, c = _unit_cost([crow])
            if not _fits(n, c):
                continue
            _admit([crow], tier="curated")
            consumed_ids.add(crow.id)
            curated_admitted += 1

        # 4. RANKED ACTIVES — BUDGET-BOUND DETERMINISTIC (leader
        #    ruling 2026-11-08, option (a); gate FAIL L1 fix). The
        #    design's admission text (arch §4.5: "pinned tier first
        #    ... -> ranked actives (disputed excluded) -> F5 rider";
        #    §4.4: "ranking = decay x observed x access" — a
        #    DETERMINISTIC formula) does NOT mandate a fusion
        #    threshold here: the fusion selector is the RETRIEVAL
        #    mechanism (§4.6 / readiness constraint 6, pok_query),
        #    and §4.5's own worst-case arithmetic presumes the block
        #    FILLS to 8 entries. Therefore: order the ranked pool by
        #    the §4.4 deterministic key (decay rank-down, then
        #    observed-before-declared, then access/verify mass, then
        #    slug for total determinism) and FILL TO BUDGET. The
        #    fusion rank_fn arbitrates ONLY when the visible set
        #    EXCEEDS the entry budget (overflow/tie-break) — it never
        #    gates a set that fits. (AC5: decay still ranks down,
        #    never drops.)
        ranked_pool = [r for r in candidates if r.id not in consumed_ids]
        overflow = len(ranked_pool) + used_rows > POK_BLOCK_MAX_ENTRIES
        fusion_rank: list[ProjectOperatingKnowledge] | None = None
        if overflow and rank_fn is not None:
            try:
                fusion_rank = list(
                    rank_fn(ranked_pool, query, query_embedding, embeddings_map or {})
                )
            except Exception as exc:  # noqa: BLE001 — §4.9 never-raise
                logger.warning(
                    "[POK:Degraded] rank_fn failed (%s) — falling back "
                    "to the deterministic order",
                    exc,
                )
                fusion_rank = None
        ranked = _deterministic_rank(ranked_pool, now=now)
        if fusion_rank is not None:
            # deterministic order, fusion-reordered WITHIN the
            # equivalent decay class (the fusion list's relative order
            # rides on top; the stale rank-down partition still holds)
            fusion_pos = {r.id: i for i, r in enumerate(fusion_rank)}
            fresh = [r for r in ranked if stale_days(r, now=now) is None]
            stale = [r for r in ranked if stale_days(r, now=now) is not None]
            fresh.sort(key=lambda r: fusion_pos.get(r.id, len(fusion_rank)))
            stale.sort(key=lambda r: fusion_pos.get(r.id, len(fusion_rank)))
            ranked = fresh + stale

        # 5. F5 ADMISSION over UNITS: each ranked row expands to its
        #    unit (a family's FIRST-ranked member carries the whole
        #    family; later members of an already-consumed family are
        #    no-ops). Units are admitted whole (families atomic) or
        #    skipped; on the first non-fitting unit the scan stops and
        #    the remainder is counted (F5 rider — the tail counts).
        emitted_fams: set[str] = set()
        stop = False
        for idx, row in enumerate(ranked):
            fam = _slug_family(row.slug)
            if fam is not None:
                if fam in consumed_fams or fam in emitted_fams:
                    continue
                members = [
                    m for m in families.get(fam, [row]) if m.id not in consumed_ids
                ]
                if not members:
                    # Every visible member already admitted by a band
                    # (curated single-row admissions) — nothing left
                    # to emit for this family.
                    emitted_fams.add(fam)
                    continue
                emitted_fams.add(fam)
            else:
                if row.id in consumed_ids:
                    continue
                members = [row]
            n, c = _unit_cost(members)
            # The PRIOR value of ``stop`` decides the reason token:
            # ``stop`` False ⇒ this is the unit the budget REJECTED;
            # ``stop`` already True ⇒ this unit came after the cut
            # and was never measured against the budget.
            was_stopped = stop
            if stop or not _fits(n, c):
                # F5 rider: this unit (and everything after it in the
                # ranked scan) is the omitted tail.
                stop = True
                result.omitted += len(members)
                reason = (
                    "pok_view_tail_after_cut"
                    if was_stopped
                    else "pok_view_unit_over_budget"
                )
                for m in members:
                    omitted_units.append((m.slug, reason, m.id))
                continue
            _admit(members, tier="ranked")
            consumed_ids.update(m.id for m in members)
            if fam is not None:
                consumed_fams.add(fam)

        # family remainder: visible members of families that never
        # rendered (unreached by the ranked scan — e.g. ranked pool
        # exhausted early or a pinned-only family partially admitted).
        admitted_ids = {v.row.id for v in admitted}
        counted_fams = consumed_fams | emitted_fams
        for fam, members in families.items():
            if fam in counted_fams:
                continue
            remainder = [m for m in members if m.id not in admitted_ids]
            result.omitted += len(remainder)
            for m in remainder:
                omitted_units.append(
                    (m.slug, "pok_view_family_remainder", m.id)
                )

        # ── the omission receipt (T4.2, G4.5) ──
        # Built and CAPPED in one contained step, after the admission
        # is settled: the block's content does not depend on the
        # receipt, so a receipt that cannot be built costs a counted
        # drop and nothing else (Fence 7).
        _attach_omission_receipt(result, omitted_units)

        result.entries = admitted
        # RETRIEVAL-EVENT CAPTURE (T1.5): the rows that were actually
        # admitted to THIS view. The capture is best-effort and NEVER
        # raises into the admission path (§4.9) — a failed capture
        # costs a metric, not the POK block.
        if on_retrieval is not None and admitted:
            try:
                on_retrieval(admitted)
            except Exception as exc:  # noqa: BLE001 — §4.9 never-raise
                logger.warning(
                    "[POK:Degraded] retrieval capture failed (%s) — the "
                    "ledger event is lost; the POK block is unaffected",
                    exc,
                )
        return result
    except Exception as exc:  # noqa: BLE001 — §4.9 never-raise (the :5083 swallow family)
        logger.warning(
            "[POK:Degraded] admission failed (%s) — no POK block this "
            "turn; the once-flag stays unwritten and the next turn "
            "retries",
            exc,
        )
        return AdmissionResult(
            entries=[], omitted=0, visible_total=0, agent_id=agent_id, degraded=True
        )


def render_pok_block(result: AdmissionResult) -> str | None:
    """Render the block CONTENT (the builder wraps it via
    ``_make_context_message``). ``None`` = nothing to render (no
    admitted entries — no empty-host noise, the shared_meta_kv
    precedent). The caller owns the final escape check: bodies are
    newline-flattened here and ESCAPED by the builder
    (``escape_for_context_block``) — the fixed template carries no
    slot a structural token can survive (A-29 render side)."""
    if not result.entries:
        return None
    lines = [POK_HEADER_LINE]
    for entry in result.entries:
        lines.append(entry.render())
    if result.omitted > 0:
        n = result.omitted
        lines.append(
            f"({n} more entr{'y' if n == 1 else 'ies'} not shown — use "
            "pok_query for the full view)"
        )
    return "\n".join(lines)


def pok_block_present(messages: list[Any]) -> bool:
    """True when the persistent half carries the POK block (stable-id
    ``pok:{project_id}`` or ``context_kind == 'pok'`` match). The
    landing site calls this BEFORE writing the once-flag (the AM-22
    discipline — the flag write site is the CONSUMER)."""
    for msg in messages or []:
        kwargs = getattr(msg, "additional_kwargs", None) or {}
        if kwargs.get("context_kind") == "pok":
            return True
        msg_id = getattr(msg, "id", None) or ""
        if isinstance(msg_id, str) and msg_id.startswith("pok:"):
            return True
    return False


def make_retrieval_recorder(
    repo: Any,
    project_id: str,
    *,
    agent_id: str | None = None,
    source: str = "injection",
    instance_id: str | None = None,
) -> Callable[[list["ViewEntry"]], None]:
    """Build the ``on_retrieval`` callback that RECORDS the retrieval.

    The retrieval-event capture hook (pok-write-gate Phase 1, T1.5).
    It appends ONE ledger row per retrieved row with
    ``phase = "RETRIEVAL"`` and ``source = <source>``.

    WHY THE LEDGER AND NOT ``access_count``: the ledger's retrieval
    counts SUPERSEDE ``access_count`` for the librarian because they
    DISAMBIGUATE query-vs-injection — ``access_count`` cannot say
    whether a row was read by a search or injected into a context
    block, and the two demand opposite treatments (design-amendments-v2
    §13.2 fork J, amendment 1).

    ``instance_id`` (learning-engine Phase 4, T4.1/T4.2) is the
    RECEIVING instance, PASSED IN by the caller that owns it (AMD-4:
    the value is threaded, NEVER derived here — no second wrapper, no
    derivation inside the writer). ``None`` means "the caller had no
    instance in scope"; the row is still written, with a NULL
    ``instance_id`` — the column is nullable and is NEVER invented.

    The recorder is deliberately LAZY about failures: it never raises
    into the admission path (§4.9 never-raise) — a capture that fails
    logs a WARNING and costs a metric, never a POK block. The
    ``admit_view`` hook site also guards the call, so a raising
    recorder is contained twice over.

    ── RETRIEVAL EVENTS: the INJECTION side is WIRED ───────────────
    Both live ``admit_view`` call sites (the context-block seam and
    the ari seam) pass this recorder (pok-write-gate Phase 10, T10.13
    — the W-1 close), so an injected row lands a ledger RETRIEVAL row
    with ``source="injection"``. The READ side is wired by
    :meth:`POKService.query
    <daemon.services.pok_service.POKService.query>` (pok-write-gate
    Phase 12): one ``source="query"`` RETRIEVAL row per returned row,
    appended through ``POKService._record_query_retrievals`` with the
    same never-raise posture.
    """
    from daemon.repositories.pok.models import (  # noqa: PLC0415 — cycle-neutral
        POKWriteGateLedger,
    )

    def _record(entries: list["ViewEntry"]) -> None:
        for entry in entries:
            row = entry.row
            try:
                repo.append_ledger(
                    POKWriteGateLedger(
                        project_id=project_id,
                        phase="RETRIEVAL",
                        entry_id=row.id,
                        candidate_slug=row.slug,
                        source=source,
                        agent_id=agent_id,
                        instance_id=instance_id,
                    )
                )
            except Exception as exc:  # noqa: BLE001 — §4.9 never-raise
                # THE COUNTED DROP (learning-engine Phase 4, G4.12):
                # the EXISTING except branch is the only place the
                # injection-side append failure is counted. The
                # counter is PROCESS-LOCAL and NON-DURABLE (it is NOT
                # a ledger row — the T4.1 ALTER costs zero new rows
                # and zero new commits) and it carries the MODE
                # ``append_failed``.
                _count_retrieval_append_drop(
                    RETRIEVAL_APPEND_DROP_APPEND_FAILED
                )
                logger.warning(
                    "[POK:Degraded] retrieval ledger append failed for "
                    "%s (%s) — the retrieval metric is lost; the POK "
                    "block is unaffected",
                    row.slug,
                    exc,
                )

    return _record
