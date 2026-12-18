"""Full-history tool-call pairing validator and healer.

Module-level helper module for the 2013-bricking bug class
(incident 03d7657f). The pre-existing helpers
:func:`daemon.graph._ensure_tool_result_pairing` (in-graph tail guard)
and :func:`daemon.services.instance_messaging._heal_poisoned_checkpoint_tail`
(enqueue-seam guard) BOTH short-circuit on the O(1) tail-only happy path
when the last message is not ``AIMessage(tool_calls=[...])``. The
forensic scenario in incident 03d7657f minted an
interrupted-mid-tool defect the tail-only helpers could not see:

  * Unanswered tool call — an ``AIMessage(tool_calls)`` whose
    ``ToolMessage`` never arrived (stream died after committing the
    AIMessage, before the tool result was written). The forensic
    id was ``call_8ed9e1771dca`` (1c/0r — one call site, zero
    results, mid-history).

FORENSIC FACT (commission correction 2026-10-08): the
incident's ONLY real defect was the unanswered call above.
The originally-cited "duplicate tool_call_id (2 call-sites /
2 results)" was a 12-char-prefix grouping false positive — the
two calls shared only their first 12 hex chars, not their full
ids. The duplicate-tc_id class is NOT a brick-class defect; it is
a strict-gateway ACCEPTED shape (each AIMessage with its own
adjacent block) and is NOT what this helper mints a fix for.
See the W1(c) NOTE below for the full count-vs-adjacency
distinction and the producer-side guard that handles dup-id
prevention at the COMMIT boundary.

LESSON LOAD-BEARING for W1 — IMMEDIACY, not count-pairing:
    Strict OpenAI-compatible gateways reject requests with the
    shape ``AIMessage(tool_calls) → [non-ToolMessage]`` before the
    matching ``ToolMessage`` arrives — even when the matching
    ``ToolMessage`` exists SOMEWHERE ELSE in the history. The
    count-pairing scan ("every tc_id has SOME ToolMessage
    somewhere") is INSUFFICIENT.

    Concrete failure shape (live repair evidence):
    ``[AI-issuer][AI-other][TM-synth][TM-other]`` — count-pairing
    is valid (every tc_id has a partner), but the gateway STILL
    rejects with 2013 because ``AI-other`` is between
    ``AI-issuer`` and its required immediate ``ToolMessage``
    answer. The order-valid form is
    ``[AI-issuer][TM-synth][AI-other][TM-other]``.

    Therefore this helper's primary check is an
    **adjacency / immediacy** rule: every ``AIMessage(tool_calls)``
    must be answered by the IMMEDIATELY-adjacent contiguous
    ``ToolMessage`` block — no intervening non-ToolMessage between
    call and answer.

HEAL OPS:

  * (a) Unanswered tool_calls → synthesize placeholder
    ``ToolMessage`` at the END of the adjacent block (just
    before the first non-ToolMessage), so the synthesized
    placeholder sits IMMEDIATELY after the issuing
    ``AIMessage``. Id format: ``partner-synth-{tc_id}``;
    content "Tool execution interrupted…".
  * (b) Orphaned ``ToolMessage`` (no matching call anywhere
    in the resulting history) → remove. This catches
    TMs that were stranded by a synthesis (e.g. a TM
    originally intended for a now-synthesized-partnered
    ``AIMessage``).

NOTE (W1(c) — non-action, NOT a heal op): count-duplicates of
``tool_call_id`` across two DIFFERENT ``AIMessage``s are NOT a
gateway violation as long as each AIMessage has its own
adjacent block. The pre-existing count-based duplicate detector
was over-aggressive; this helper does NOT remove duplicates
unless they create an order violation. The producer-side guard
:func:`daemon.graph._ensure_full_history_pairing`'s caller
(graph.py, W4) handles dup-id prevention at the COMMIT
boundary via :func:`dedupe_incoming_tool_call_ids`.

Performance gating (W1 design rationale):
    The full scan is wired ONLY at the LLM dispatch boundary
    (``graph.py`` ``current_llm.invoke(full_messages)`` and the
    enqueue-seam tail-guard). The hot-path cost is bounded by:

      * Always run the cheap O(n) ``has_pairing_violations`` probe
        (O(n) time, O(n) auxiliary memory in a ROLLING prefix set
        of issued tool_call_ids + the precomputed
        ``_build_next_non_tool_after`` array — the set is NOT
        precomputed in a separate pass; it grows as the left-to-
        right walk encounters each AIMessage and resets to empty
        when a non-AIMessage, non-ToolMessage (e.g. HumanMessage)
        bounds the block-ownership region. Per ToolMessage the
        orphan check is a single O(1) set lookup; per AIMessage
        the adjacency check scans the immediately-adjacent
        ToolMessage block). On healthy histories the cost is the
        probe alone.
      * ONLY when the probe returns ``True`` (a real violation
        is present) does the full ``validate_and_heal_messages``
        run. The full scan mutates in place and returns a report
        the caller threads into the C2 return so the heal is
        persisted on the next checkpoint superstep.

DESIGN CONSTRAINTS:
  * Stateless helper: takes a messages list, returns a new
    report (synthesized list + removed_message_ids + summary
    counts) + mutates the input list in place.
  * Mirrors :func:`daemon.graph._ensure_tool_result_pairing`'s
    R1 deterministic id format (``pairing-synth-{tc_id}`` is the
    in-graph format; this helper uses ``partner-synth-{tc_id}``
    to mark a distinct production lane but ``_is_partner_synth``
    recognizes both — re-heal idempotency across the helper
    chain stays intact).
  * No import-cycle exposure: the helpers do not import graph.py
    or services — they take a plain message list. Callers that
    need graph-state lookups do them BEFORE calling these
    helpers.

For a deeper code map of the bricked incident and the verification
chain that proved the helpers do not catch this case, see the
``auto-loaded skills``-pinned knowledge notes on the
``gotcha-agents-ensemble-the-tool-pairing-guard-lattice-cannot`` topic.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass, field
from typing import Iterable, NamedTuple

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

logger = logging.getLogger(__name__)


# Mirrors ``daemon.graph._TOOL_PAIRING_PLACEHOLDER_TEXT`` so the
# full-history helper produces placeholders the in-graph guard would
# produce (idempotent re-heal across the helper chain). The text is
# honest about the cause — never fabricated output, never empty.
PARTNER_SYNTH_TEXT = (
    "[Tool execution interrupted (daemon restart/crash) — result "
    "unavailable. Re-issue the tool call if still needed.]"
)

# ROUND-2 ADDITION — distinct placeholder text for tc_ids sourced from
# ``AIMessage.invalid_tool_calls``. The OpenAI wire carries these
# ids alongside ``tool_calls`` (they ARE emitted by the LLM but the
# gateway marks the call malformed — typically a JSON-args parse error
# or a schema-mismatched name). Strict gateways still require every
# emitted ``tool_call_id`` to be paired with a ``ToolMessage`` answer
# in the IMMEDIATELY-adjacent block — so the synth lands here. The
# wording is HONEST about the cause (the call was rejected before
# execution, so "result unavailable" would be misleading — no result
# was ever attempted) and distinct enough to forensic-trace which
# placeholder was minted against an invalid-call id vs a well-formed
# call id. Sharing the same ``partner-synth-{tc_id}`` id format keeps
# re-heal idempotent across the helper chain and lets
# ``_is_partner_synth`` recognize both uniformly (W-D belt — exempt
# synth ids answering untracked ids from block-ownership removal).
PARTNER_SYNTH_INVALID_TEXT = (
    "[Tool execution interrupted — invalid call rejected before "
    "execution (malformed args / schema mismatch). Re-issue the "
    "tool call with valid arguments if still needed.]"
)


@dataclass
class ToolPairingHealReport:
    """Operational record of one ``validate_and_heal_messages`` invocation.

    Carries the synthesized placeholders and the ids of removed
    orphans so callers can persist via the C2 return
    (synthesized ``ToolMessage``s + ``RemoveMessage`` sentinels for
    removals). The in-place mutation of ``messages`` is the
    LLM-bound-state fix; the report fields let callers persist the
    same heals to the LangGraph checkpoint.

    Attributes:
        synthesized: Placeholder ``ToolMessage``s inserted into the
            messages list (in left-to-right order). Empty when the
            history was already valid.
        removed_orphan_indices: Indices in the REBUILT list of
            ``ToolMessage``s removed because they had no matching
            ``AIMessage(tool_calls=...)`` call-site anywhere in the
            history. Empty on the happy path.
        removed_duplicate_indices: Indices in the REBUILT list of
            (call-site, ToolMessage) pairs removed because a prior
            ``AIMessage`` with the SAME ``tool_call_id`` already
            existed in the history. The dedup path is defensive
            (cheap, no-judgment); strict gateways tolerate the
            count-duplicate as long as each AIMessage has its own
            adjacent block, so the dedup runs AFTER the adjacency
            fix and only fires when the duplicate creates an
            actual adjacent-block violation (i.e. the later
            AIMessage's adjacent block contains the duplicate TM,
            which would re-trigger 2013 after the block fix).
        removed_message_ids: ``id`` attributes of every message that
            was removed by the heal, in removal order. Callers thread
            these into ``RemoveMessage(id=...)`` sentinels for the C2
            return so the LangGraph ``add_messages`` reducer drops them
            from the checkpoint in the same superstep. Empty when no
            removals were needed.
        scanned_count: Total messages inspected. Useful for logging
            and for hot-path cost estimation.

    Empty-id hardening report fields (lane ``feature/tool-pairing-empty-id``;
    all keyword-only with empty defaults — existing positional construction,
    ``asdict``/``eq``/``repr`` behaviour is unchanged):

        rewritten_messages: ``AIMessage`` objects whose
            ``tool_calls``/``invalid_tool_calls`` were re-id'd in place
            this pass (S1 pre-step). Callers thread them into the C2
            return so LangGraph's ``add_messages`` reducer upserts them
            by ``.id`` — the SAME object, position preserved, so the
            persisted declaration is fixed in one dispatch. A message
            that only had its ``.id`` minted (a healthy ``None``-id
            message) never appears here.
        reid_branch_tool_messages: the REAL ``ToolMessage`` objects
            re-id'd (or moved) by the (i)/(x) answer-resolution branches
            — the sibling field of ``rewritten_messages`` (D44). Their
            own message ``.id`` is unchanged (a carried TM with
            ``.id is None`` gets a uuid4), which is exactly what the
            caller's C2 upsert keys on, so the persisted TM is upserted
            in place instead of appended again.
        moved_ids: the ``tool_call_id``s of existing answers MOVED into
            the adjacent block instead of minting a second one
            (move-not-mint, D39). A move-only heal records an entry here
            so the caller's no-healable predicate stays honest — a moved
            answer IS a heal.
        dropped_stray_ids: ``id`` attributes of stray ``ToolMessage``s
            carrying a falsy ``tool_call_id`` that were DROPPED from the
            payload because no unanswered re-id-provenance id existed to
            pair them with (the (y) branch). PAYLOAD-ONLY: these are
            NEVER threaded into ``removed_message_ids`` / persisted
            ``RemoveMessage`` sentinels — the drop is a perpetual
            re-heal (W1), not a checkpoint mutation.
    """

    synthesized: list[ToolMessage] = field(default_factory=list)
    removed_orphan_indices: list[int] = field(default_factory=list)
    removed_duplicate_indices: list[int] = field(default_factory=list)
    removed_message_ids: list[str] = field(default_factory=list)
    scanned_count: int = 0
    rewritten_messages: list[AIMessage] = field(
        default_factory=list, kw_only=True
    )
    reid_branch_tool_messages: list[ToolMessage] = field(
        default_factory=list, kw_only=True
    )
    moved_ids: list[str] = field(default_factory=list, kw_only=True)
    dropped_stray_ids: list[str] = field(default_factory=list, kw_only=True)



def _tc_id_from_entry(entry) -> str | None:
    """Extract the ``tool_call_id`` from one ``tool_calls`` or
    ``invalid_tool_calls`` entry, defending against malformed shapes.

    Both fields on ``AIMessage`` carry entries of the same shape
    (``{"id": str, "name": str, "args": Any, "type": str}`` —
    ``type`` is ``"tool_call"`` for well-formed calls and
    ``"invalid_tool_call"`` for malformed ones). A malformed entry
    (no ``id``, or a non-dict / non-object payload) returns ``None``
    so the caller can continue. The helper is deliberately defensive:
    ``invalid_tool_calls`` entries may carry malformed ``args``
    (e.g. a raw string from a parse failure) but the ``id`` is what
    pairs with the gateway, so extracting it is always safe.
    """
    if isinstance(entry, dict):
        tc_id = entry.get("id")
        return tc_id if tc_id else None
    tc_id = getattr(entry, "id", None)
    return tc_id if tc_id else None


# ---------------------------------------------------------------------------
# Empty-id hardening primitives (lane feature/tool-pairing-empty-id)
# ---------------------------------------------------------------------------
#
# TERMINOLOGY — "falsy id" means exactly ``""`` or ``None``. A
# whitespace-only id (``" "``) is TRUTHY and therefore OUT of this lane's
# scope: it passes ``_tc_id_from_entry`` unchanged and no leg flags it.

#: Marker key carrying the FINAL synthetic ids the pre-step minted for an
#: ``AIMessage`` (persisted with the message's ``additional_kwargs``, so the
#: NEXT dispatch's heal can read the re-id provenance and MOVE an existing
#: answer instead of minting a second one — move-not-mint across passes,
#: D39). Wire-inert: ``additional_kwargs`` never reaches the outgoing tool
#: call array.
TOOL_PAIRING_REID_MARKER = "tool_pairing_reid"


def _entry_id(entry) -> str | None:
    """Raw ``id`` of one tool-call entry (dict or object), no truthiness
    filter — ``""``/``None`` are returned as-is so callers can tell a falsy
    id from a well-formed one. Unlike :func:`_tc_id_from_entry`, this helper
    is the VISIBILITY primitive (D4): the truthiness contract of
    ``_tc_id_from_entry`` and its consumers is untouched.
    """
    if isinstance(entry, dict):
        return entry.get("id")
    return getattr(entry, "id", None)


def _is_falsy_tc_id(tc_id) -> bool:
    """True iff ``tc_id`` is a falsy tool-call id (``""`` or ``None``).

    Whitespace-only ids are truthy and deliberately NOT falsy here.
    """
    return tc_id is None or tc_id == ""


def _iter_falsy_id_entries(msg: BaseMessage):
    """Yield ``(entry, field, ordinal)`` for every falsy-id entry of ``msg``.

    Walks ``tool_calls`` first, then ``invalid_tool_calls`` (OpenAI wire
    emission order) and yields each entry whose id is falsy (``""`` or
    ``None`` — see :func:`_is_falsy_tc_id`). Both entry shapes are handled:
    a plain dict (the langchain ``ToolCall`` TypedDict — the shape
    ``langchain_openai`` produces) and an object with an ``id`` attribute.

    ``ordinal`` is the entry's position in the COMBINED wire-order sequence
    of both fields (well-formed entries included), which is what makes the
    derived synthetic id stable across passes and distinct for two
    empty-id siblings in one message (ordinals 0 and 1).

    Non-``AIMessage`` inputs yield nothing. The helper never mutates.
    """
    if not isinstance(msg, AIMessage):
        return
    ordinal = 0
    for field_name in ("tool_calls", "invalid_tool_calls"):
        for entry in (getattr(msg, field_name, None) or []):
            if _is_falsy_tc_id(_entry_id(entry)):
                yield entry, field_name, ordinal
            ordinal += 1


def _synthetic_tc_id(message_id: str, ordinal: int, *, salt: int = 0) -> str:
    """Provider-shaped deterministic synthetic tool-call id (D3).

    Exactly ``call_`` + the first 24 lowercase hex chars of
    ``sha256(f"{message_id}|{ordinal}")`` (``salt=0`` — the pinned form).
    ``salt > 0`` appends ``|{k}`` to the hashed input, which is the
    deterministic collision bump: recomputing on the same input yields the
    SAME id, so an unpersisted heal does not mint a second synthetic.
    """
    anchor = (
        f"{message_id}|{ordinal}" if not salt else f"{message_id}|{ordinal}|{salt}"
    )
    return "call_" + hashlib.sha256(anchor.encode("utf-8")).hexdigest()[:24]


def _entry_with_id(entry, new_id: str):
    """Return a copy of one tool-call entry carrying ``new_id``.

    Dict entries (the only shape ``langchain_openai`` emits — the
    ``ToolCall`` TypedDict) become a NEW dict — ``{**entry, "id": new_id}`` —
    so the rebuilt field is a list of new dicts (D9).

    Object entries are shallow-copied and re-stamped. NOTE (D9): the
    "never ``model_copy``" rule is about the ``AIMessage`` — copying the
    MESSAGE breaks the identity-based removal (``:719-727``) and the Phase-1
    substitution; copying an ENTRY is exactly what the W4 producer guard
    already does. The object branch is defensive only (entries are dicts on
    the OpenAI wire) and falls back to the original entry if the copy fails
    — N2: that fall-back logs a WARNING, because the returned entry still
    carries its FALSY id (the re-id did not land).
    """
    if isinstance(entry, dict):
        return {**entry, "id": new_id}
    import copy as _copy

    try:
        clone = _copy.copy(entry)
        setattr(clone, "id", new_id)
        return clone
    except Exception:  # pragma: no cover - defensive, dicts are the norm
        try:
            from dataclasses import replace as _dc_replace

            return _dc_replace(entry, id=new_id)
        except Exception:  # pragma: no cover - defensive
            # N2 — the copy AND the dataclass replace both failed: the
            # ORIGINAL entry is returned, so the re-id did NOT land and
            # the entry still carries its FALSY id. Say so out loud
            # (the W1 full-history heal picks it up at the next
            # dispatch) — a silent fall-back would hide a real
            # degradation.
            logger.warning(
                "[ToolPairing:FULL] could not clone an entry to re-id it "
                "(non-dict, copy + dataclass-replace both failed) — the "
                "ORIGINAL entry ships with its falsy id unchanged; "
                "relying on the W1 full-history heal at the next dispatch"
            )
            return entry


def _is_synth_stub_answering(tm: BaseMessage, tc_id: str) -> bool:
    """True iff ``tm`` is a partner-synth placeholder answering ``tc_id``.

    A placeholder's message id embeds the id it answers
    (``partner-synth-{tc_id}`` / ``pairing-synth-{tc_id}``), so this is an
    unambiguous "a prior pass already minted ``tc_id`` for this entry"
    signal — used by the collision loop to keep a re-heal IDEMPOTENT
    instead of bumping the salt and orphaning the placeholder the first
    pass minted (A-M6 / D39).
    """
    if not isinstance(tm, ToolMessage):
        return False
    if getattr(tm, "tool_call_id", None) != tc_id:
        return False
    msg_id = getattr(tm, "id", None) or ""
    return msg_id.startswith(f"partner-synth-{tc_id}") or msg_id.startswith(
        f"pairing-synth-{tc_id}"
    )


def _enable_empty_id_healing() -> bool:
    """True iff SW1 (``ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS``) is ON.

    The config getter is the ONLY access path (boot-time resolution, cached
    no-arg getter). Imported lazily from the config module object so a test
    that monkeypatches the cached getter takes effect immediately, and so
    this module never participates in the ``config`` import cycle.
    """
    from . import config as _config

    return _config.get_tool_pairing_reid_empty_ids_enabled()


def _extract_tool_call_ids(
    msg: BaseMessage, *, sw1_on: bool | None = None
) -> list[str]:
    """Return the ``tool_call_id``s carried by ``msg`` as a list of str.

    For ``AIMessage``: the union of ids from BOTH ``msg.tool_calls``
    AND ``msg.invalid_tool_calls`` — first-class citizens of pairing
    semantics on the OpenAI wire. Two-tier evidence basis for the
    union: ROLE-level (corpus-pinned — the strict-gateway
    ``SIGNATURES`` corpus in
    ``daemon.llm_error_classifier.ToolPairingInvalidError`` pins
    that any ``role='tool'`` must answer a preceding message
    carrying ``tool_calls``); ID-level (EMPIRICAL OpenAI-wire
    assumption, NOT corpus-pinned — every emitted id, well-formed
    OR invalid, requires its own answer in the IMMEDIATELY-
    adjacent block; position within the block is flexible — see
    the mixed-call test docstrings). Emitting both fields under
    one id set keeps probe / heal / ownership-tracking symmetric
    so any consumer of this helper sees the full pairing surface.
    Tool_calls are emitted first (order-of-emission; no semantic
    overlap — a single id is never in both fields).

    ``sw1_on`` (N1): callers that already resolved the SW1 switch ONCE
    per scan (``validate_and_heal_messages`` / ``has_pairing_violations``)
    thread the resolved value here so the H2 gate below does not
    re-resolve the cached getter per ``AIMessage``. ``None`` (the
    default) resolves per call — the standalone-helper contract, and
    what the direct unit-test calls rely on.

    For ``ToolMessage``: ``[msg.tool_call_id]`` when present.
    For every other message type: empty list.

    Defensive against malformed entries (non-dict / object rows):
    a malformed entry contributes no id, the caller continues.

    ROUND-2 — the previous iteration only read ``msg.tool_calls``,
    leaving ``invalid_tool_calls`` entries invisible to the
    ownership tracking set. A ``ToolMessage`` answering an
    invalid-only ``AIMessage`` (the live bug shape, incident
    03d7657f round 2 — ``call_8ed9e1771dca42348dfa7ca0`` lived
    ONLY in ``invalid_tool_calls``) was misclassified as
    block-ownership-orphan and STRIPPED from the payload, so the
    next dispatch re-shipped the unanswered invalid call and the
    strict gateway 2013-rejected again — the failure arc never
    resolved.
    """
    if isinstance(msg, AIMessage):
        ids: list[str] = []
        # Well-formed calls first (order matches OpenAI wire emission).
        for tc in (getattr(msg, "tool_calls", None) or []):
            tc_id = _tc_id_from_entry(tc)
            if tc_id:
                ids.append(tc_id)
        # Then malformed calls (the round-2 addition). Same id-extraction
        # contract — a single malformed entry with no id contributes
        # nothing and the walk continues.
        for itc in (getattr(msg, "invalid_tool_calls", None) or []):
            tc_id = _tc_id_from_entry(itc)
            if tc_id:
                ids.append(tc_id)
        # H2 (GATED by SW1): order-preserving dedupe of the union. Closes
        # the Shape-B double-STUB cascade at the source (the same non-empty
        # id declared in BOTH fields must not be answered twice). The
        # falsy-id skip above is UNCHANGED — the
        # ``test_extract_tool_call_ids_skips_malformed_invalid_entry`` pin
        # (the extractor's truthiness contract) stays GREEN.
        # N1 — the caller-threaded SW1 resolution wins when provided;
        # standalone callers resolve per call (unchanged contract).
        if (sw1_on if sw1_on is not None else _enable_empty_id_healing()):
            return list(dict.fromkeys(ids))
        return ids
    if isinstance(msg, ToolMessage):
        tc_id = getattr(msg, "tool_call_id", None)
        return [tc_id] if tc_id else []
    return []


def _extract_invalid_only_ids(msg: BaseMessage) -> set[str]:
    """Return the set of ``tool_call_id``s sourced from
    ``AIMessage.invalid_tool_calls`` ONLY (excludes
    ``msg.tool_calls``).

    Used by the synthesizer (Phase 1 in
    :func:`validate_and_heal_messages`) to choose the right
    placeholder text for a missing tc_id: a tc_id that was
    emitted ONLY as invalid (the gateway rejected it before
    execution) needs the distinct PARTNER_SYNTH_INVALID_TEXT
    wording; a tc_id from ``tool_calls`` (the gateway accepted
    it but the result was never delivered) uses the standard
    PARTNER_SYNTH_TEXT.

    Defensive against malformed entries (same contract as
    :func:`_tc_id_from_entry`).
    """
    if not isinstance(msg, AIMessage):
        return set()
    ids: set[str] = set()
    for itc in (getattr(msg, "invalid_tool_calls", None) or []):
        tc_id = _tc_id_from_entry(itc)
        if tc_id:
            ids.add(tc_id)
    return ids


def _make_synth_tool_message(
    tc_id: str,
    tc_name: str = "",
    *,
    text: str = PARTNER_SYNTH_TEXT,
) -> ToolMessage:
    """Build a placeholder ``ToolMessage`` for an unanswered tc_id.

    Deterministic id format (``partner-synth-{tc_id}``) so a re-heal
    on a history that already has the placeholder uses the SAME id,
    and ``add_messages`` reducer dedups. ``_is_partner_synth``
    recognizes both this module's ``partner-synth-`` and the
    in-graph guard's ``pairing-synth-`` formats — re-heal across
    the helper chain stays idempotent.

    The ``text`` keyword-only argument picks the placeholder body.
    Default is :data:`PARTNER_SYNTH_TEXT` (the standard "result
    unavailable" wording for a well-formed call whose result never
    arrived). The synthesizer passes :data:`PARTNER_SYNTH_INVALID_TEXT`
    when the missing tc_id was sourced from
    ``AIMessage.invalid_tool_calls`` — the call was rejected before
    execution, so the standard wording would mislabel the cause.
    Callers that mint placeholders for well-formed calls should
    omit ``text`` to preserve round-1 behavior.
    """
    return ToolMessage(
        content=text,
        tool_call_id=tc_id,
        name=tc_name,
        id=f"partner-synth-{tc_id}",
    )


def _is_partner_synth(msg: BaseMessage) -> bool:
    """True iff ``msg`` is a placeholder ``ToolMessage`` minted by
    :func:`daemon.graph._ensure_tool_result_pairing` or
    :func:`_make_synth_tool_message`.

    Used by the validator to recognize placeholders and exclude them
    from orphan / duplicate detection — they are intentionally
    synthetic and may legitimately carry a ``tool_call_id`` whose
    parent AIMessage was removed by a prior repair surgery.
    """
    if not isinstance(msg, ToolMessage):
        return False
    msg_id = getattr(msg, "id", None) or ""
    return msg_id.startswith("partner-synth-") or msg_id.startswith("pairing-synth-")


def _build_next_non_tool_after(messages: list[BaseMessage]) -> list[int]:
    """Pre-compute for each index ``i`` the position of the first
    non-``ToolMessage`` at index > ``i`` (or ``len(messages)`` if
    no such position exists).

    Used by :func:`validate_and_heal_messages` to determine, for
    each ``AIMessage(tool_calls)`` at index ``i``, where the
    contiguous ``ToolMessage`` block immediately following it ends.
    Strict gateways require the matching ``ToolMessage``s to be in
    this block — anywhere later is the 2013 poison shape.
    """
    n = len(messages)
    result = [n] * n
    last_non_tool = n
    for i in range(n - 1, -1, -1):
        result[i] = last_non_tool
        if not isinstance(messages[i], ToolMessage):
            last_non_tool = i
    return result


def _read_reid_marker_ids(msg: AIMessage) -> list[str]:
    """Return the FINAL synthetic ids a prior pass minted for ``msg``.

    Read from the D3 forensic marker
    ``additional_kwargs["tool_pairing_reid"]`` (see
    :data:`TOOL_PAIRING_REID_MARKER`). The marker persists with the message,
    which is what makes move-not-mint work ACROSS passes: a later dispatch
    reads the re-id provenance and moves the existing answer instead of
    minting a second one (D39). Malformed / absent markers yield ``[]``.
    """
    kwargs = getattr(msg, "additional_kwargs", None)
    if not isinstance(kwargs, dict):
        return []
    raw = kwargs.get(TOOL_PAIRING_REID_MARKER)
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str) and item and item not in out:
            out.append(item)
    return out


def _write_reid_marker_ids(msg: AIMessage, ids: list[str]) -> None:
    """Record the FINAL minted ids on the D3 forensic marker (in place)."""
    kwargs = getattr(msg, "additional_kwargs", None)
    if not isinstance(kwargs, dict):  # pragma: no cover - defensive
        return
    kwargs[TOOL_PAIRING_REID_MARKER] = list(ids)


@dataclass
class _ReidMove:
    """One planned move-not-mint relocation (applied by the Phase-1 rebuild).

    ``source_index`` is the position of an existing ``ToolMessage`` answering
    ``tc_id``; ``new_list`` appends that same object at the END of
    ``target_index``'s adjacent block and SUPPRESSES it at its original
    position, so the payload carries exactly one ``ToolMessage`` per id.
    """

    tc_id: str
    source_index: int
    target_index: int


@dataclass
class _EmptyIdPrestepPlan:
    """What the SW1 pre-step decided; the Phase-1 rebuild applies it."""

    moves: list[_ReidMove] = field(default_factory=list)
    suppressed: set[int] = field(default_factory=set)
    dropped: set[int] = field(default_factory=set)

    def moves_for(self, target_index: int) -> list[_ReidMove]:
        return [mv for mv in self.moves if mv.target_index == target_index]


class _PayloadPairingIndex(NamedTuple):
    """One-pass pairing index of the payload (the S1 pre-step's input).

    ``declared_ids``: every non-falsy tool-call id declared by an
    ``AIMessage`` (both fields — the same union ``_extract_tool_call_ids``
    reads). ``tm_index_by_id``: FIRST payload index per answered
    ``tool_call_id``. ``falsy_tm_indices``: payload indices of
    ``ToolMessage``s whose ``tool_call_id`` is falsy and which are not
    ``partner-synth`` stubs — the (x)/(y) stray-rule candidates.
    """

    declared_ids: set[str]
    tm_index_by_id: dict[str, int]
    falsy_tm_indices: list[int]


def _build_payload_pairing_index(
    messages: list[BaseMessage],
) -> _PayloadPairingIndex:
    """Index the payload in ONE O(n) pass for the S1 pre-step.

    ``declared_ids`` collects every non-falsy entry id an ``AIMessage``
    declares (both fields); ``tm_index_by_id`` maps each answered
    ``tool_call_id`` to its FIRST carrier index (``setdefault``); a
    ``ToolMessage`` with a falsy ``tool_call_id`` that is not a
    ``partner-synth`` stub lands in ``falsy_tm_indices`` for the stray
    rule. Read-only on ``messages`` — the pre-step itself mutates.
    """
    declared_ids: set[str] = set()
    tm_index_by_id: dict[str, int] = {}
    falsy_tm_indices: list[int] = []
    for idx, m in enumerate(messages):
        if isinstance(m, AIMessage):
            for entry in (getattr(m, "tool_calls", None) or []):
                tc_id = _entry_id(entry)
                if tc_id:
                    declared_ids.add(tc_id)
            for entry in (getattr(m, "invalid_tool_calls", None) or []):
                tc_id = _entry_id(entry)
                if tc_id:
                    declared_ids.add(tc_id)
        elif isinstance(m, ToolMessage):
            tc_id = getattr(m, "tool_call_id", None)
            if tc_id:
                tm_index_by_id.setdefault(tc_id, idx)
            elif not _is_partner_synth(m):
                falsy_tm_indices.append(idx)
    return _PayloadPairingIndex(declared_ids, tm_index_by_id, falsy_tm_indices)


def _ensure_message_id(message: BaseMessage, detail: str) -> None:
    """Give a message without an ``id`` a uuid4 (best-effort, in place).

    Three pre-step legs mint a missing message id so ``add_messages``
    UPSERTS the mutated object instead of appending a second copy: the
    re-id'd ``AIMessage``, the (i)/(x)-branch re-id'd ``ToolMessage`` and
    the stray ``ToolMessage``. Assignment never aborts the heal — a
    failure logs (with the caller's ``detail`` phrase) and continues.
    """
    try:
        message.id = str(uuid.uuid4())
    except Exception:  # pragma: no cover - defensive
        logger.warning(
            f"[ToolPairing:FULL] could not assign {detail} (heal continues)"
        )


def _mint_ids_for_falsy_entries(
    msg: AIMessage,
    *,
    declared_ids: set[str],
    tm_index_by_id: dict[str, int],
    messages: list[BaseMessage],
    prior_marker_ids: list[str],
    report: ToolPairingHealReport,
) -> list[str]:
    """Pre-step leg (1) — re-id ``msg``'s falsy entries IN PLACE.

    Mints a deterministic synthetic id per falsy entry (the collision
    loop bumps the salt; a prior pass's id for the same entry is REUSED),
    rebuilds BOTH entry lists as new lists of new entries and reassigns
    the fields on the SAME ``AIMessage`` object (D9 — never
    ``model_copy``), writes the D3 forensic marker with the FINAL minted
    ids and appends the message to ``report.rewritten_messages``. Minted
    ids join ``declared_ids`` — shared across the whole pre-step pass, so
    a mint for one message also blocks the same candidate for a later one.

    Returns the minted ids in wire order.
    """
    # The synthetic id is anchored on the message id, so a None id
    # must be minted FIRST. Confined to this branch: a healthy
    # None-id message never acquires an id (it never gets here).
    if not getattr(msg, "id", None):
        _ensure_message_id(msg, "a message id for an empty-id re-id")
    anchor = getattr(msg, "id", None) or ""
    minted: list[str] = []
    own: set[str] = set(prior_marker_ids)
    ordinal = 0
    rebuilt: dict[str, list] = {
        "tool_calls": [],
        "invalid_tool_calls": [],
    }
    for field_name in ("tool_calls", "invalid_tool_calls"):
        for entry in (getattr(msg, field_name, None) or []):
            if _is_falsy_tc_id(_entry_id(entry)):
                # Collision loop (deterministic): a candidate is
                # free when no AIMessage declares it and no TM
                # carries it, EXCLUDING ids derived from this same
                # message (its prior mints and this pass's mints) —
                # that exclusion is what keeps a re-heal idempotent
                # instead of bumping the salt and orphaning the
                # answer the first pass minted.
                salt = 0
                new_id = ""
                while True:
                    cand = _synthetic_tc_id(anchor, ordinal, salt=salt)
                    if cand in own:
                        # A prior pass minted exactly this id for
                        # this entry — REUSE it (idempotence).
                        new_id = cand
                        break
                    carrier = tm_index_by_id.get(cand)
                    if cand not in declared_ids and (
                        carrier is None
                        or _is_synth_stub_answering(messages[carrier], cand)
                    ):
                        new_id = cand
                        break
                    salt += 1
                own.add(new_id)
                minted.append(new_id)
                declared_ids.add(new_id)
                rebuilt[field_name].append(_entry_with_id(entry, new_id))
            else:
                rebuilt[field_name].append(entry)
            ordinal += 1
    # Same-object reassignment (D9): NEVER model_copy. The rebuild of the
    # earlier-identity-based removal path and the Phase-1 substitution
    # both key on THIS object.
    msg.tool_calls = rebuilt["tool_calls"]
    msg.invalid_tool_calls = rebuilt["invalid_tool_calls"]
    # D3 — the marker records the FINAL minted ids (the collision
    # salt may have bumped them), so the NEXT pass reads exactly
    # what is on the wire.
    _write_reid_marker_ids(
        msg, list(dict.fromkeys(list(prior_marker_ids) + minted))
    )
    report.rewritten_messages.append(msg)
    return minted


def _resolve_answers_for_message(
    messages: list[BaseMessage],
    issuer_index: int,
    targets: list[str],
    *,
    next_non_tool_after: list[int],
    tm_index_by_id: dict[str, int],
    plan: _EmptyIdPrestepPlan,
    reid_tm_objects: set[int],
    unanswered: list[tuple[str, int]],
    report: ToolPairingHealReport,
) -> None:
    """Pre-step leg (2) — ordered answer resolution for one issuer.

    ``targets`` are the re-id-provenance ids of the ``AIMessage`` at
    ``issuer_index`` (this pass's mints + prior passes' marker ids).
    The answer for each id, in order:

      (i)  the adjacent block holds a REAL ``ToolMessage`` with a falsy
           ``tool_call_id`` ⇒ re-id that TM to the synthetic (recorded in
           ``report.reid_branch_tool_messages``);
      (ii) else an existing ``ToolMessage`` ANYWHERE in the payload
           carries the id ⇒ MOVE it into the adjacent block (a
           ``_ReidMove`` + ``plan.suppressed`` at the source);
      (iii) else the id stays UNANSWERED — appended to ``unanswered`` so
           the Phase-1 missing-computation mints the ``partner-synth``
           stub and a stray TM can absorb it (x).

    ``reid_tm_objects`` and ``unanswered`` are shared across the whole
    pre-step pass (they outlive one issuer); ``plan`` is the returned
    plan the Phase-1 rebuild applies.
    """
    block_end = next_non_tool_after[issuer_index]
    block_tm_indices = [
        k for k in range(issuer_index + 1, block_end)
        if isinstance(messages[k], ToolMessage)
    ]
    answered = {
        getattr(messages[k], "tool_call_id", None) for k in block_tm_indices
    }
    # (i) pair an adjacent REAL TM carrying a falsy tool_call_id.
    pending = [s for s in targets if s not in answered]
    for k in block_tm_indices:
        if not pending:
            break
        tm = messages[k]
        if id(tm) in reid_tm_objects or _is_partner_synth(tm):
            continue
        if getattr(tm, "tool_call_id", None):
            continue
        synthetic = pending.pop(0)
        # Same-object rule for the TM too (AC1.4): reassign the field on
        # the SAME ToolMessage; its message ``.id`` is unchanged (a None
        # id gets a uuid4 so add_messages UPSERTS instead of appending).
        tm.tool_call_id = synthetic
        if not getattr(tm, "id", None):
            _ensure_message_id(tm, "an id to a re-id'd ToolMessage")
        reid_tm_objects.add(id(tm))
        answered.add(synthetic)
        report.reid_branch_tool_messages.append(tm)
    # (ii) an existing answer ANYWHERE ⇒ MOVE it into the block.
    for synthetic in pending:
        src = tm_index_by_id.get(synthetic)
        if src is None or src in plan.suppressed:
            continue
        if issuer_index < src < block_end:
            continue  # already inside the block
        plan.moves.append(_ReidMove(synthetic, src, issuer_index))
        plan.suppressed.add(src)
        answered.add(synthetic)
    # (iii) still unanswered ⇒ the Phase-1 missing-computation mints the
    # partner-synth stub; remember it so a stray TM can absorb it (x).
    for synthetic in targets:
        if synthetic not in answered:
            unanswered.append((synthetic, issuer_index))


def _attach_or_drop_stray_tms(
    messages: list[BaseMessage],
    *,
    falsy_tm_indices: list[int],
    next_non_tool_after: list[int],
    tm_index_by_id: dict[str, int],
    plan: _EmptyIdPrestepPlan,
    reid_tm_objects: set[int],
    unanswered: list[tuple[str, int]],
    report: ToolPairingHealReport,
) -> None:
    """Pre-step leg (3) — the stray-TM rule (x)/(y).

    A ``ToolMessage`` with a falsy ``tool_call_id`` anywhere in the
    payload is (x) re-id'd to an UNANSWERED re-id-provenance id and moved
    adjacent (or left in place when it already sits in that block) when
    such an id exists, else (y) DROPPED from the payload (payload-only:
    ``report.dropped_stray_ids``, no ``RemoveMessage`` — W1).
    """
    for idx in falsy_tm_indices:
        if idx in plan.suppressed:
            continue
        tm = messages[idx]
        if id(tm) in reid_tm_objects:
            continue
        attached = False
        while unanswered:
            synthetic, target_index = unanswered.pop(0)
            src = tm_index_by_id.get(synthetic)
            target_block_end = next_non_tool_after[target_index]
            if src is not None and src not in plan.suppressed:
                continue  # an answer elsewhere already covers it
            # (x) this stray IS the answer: re-id it and place it adjacent.
            tm.tool_call_id = synthetic
            if not getattr(tm, "id", None):
                _ensure_message_id(tm, "an id to a stray ToolMessage")
            reid_tm_objects.add(id(tm))
            report.reid_branch_tool_messages.append(tm)
            if not (target_index < idx < target_block_end):
                plan.moves.append(_ReidMove(synthetic, idx, target_index))
                plan.suppressed.add(idx)
            attached = True
            break
        if attached:
            continue
        # (y) nothing can absorb it ⇒ drop from the payload, payload-only.
        plan.dropped.add(idx)
        plan.suppressed.add(idx)
        report.dropped_stray_ids.append(getattr(tm, "id", None) or "")


def _apply_empty_id_prestep(
    messages: list[BaseMessage],
    next_non_tool_after: list[int],
    report: ToolPairingHealReport,
) -> _EmptyIdPrestepPlan:
    """S1 pre-step — give every falsy tool-call id an answerable identity.

    Runs BEFORE the Phase-1 walk and AFTER ``n`` / ``next_non_tool_after``
    were computed on the ORIGINAL list (F1): this function never adds or
    removes a message, it only

      * re-ids falsy-id entries IN PLACE on the SAME ``AIMessage`` object
        (new lists of new entry dicts, fields reassigned — never
        ``model_copy``; an entry never moves between fields, D9),
      * pairs an adjacent REAL ``ToolMessage`` whose ``tool_call_id`` is
        falsy (the crash-resume shape) onto the synthetic id,
      * records a MOVE for an existing answer found anywhere else,
      * records (x) re-id-and-move / (y) drop decisions for stray falsy-id
        ``ToolMessage``s,

    and returns the plan the Phase-1 rebuild applies.

    Answer resolution per synthetic id, in order:

      (i)  the adjacent block holds a REAL ``ToolMessage`` with a falsy
           ``tool_call_id`` ⇒ re-id that TM to the synthetic (a real result
           is preserved, never replaced by a stub), recorded in
           ``report.reid_branch_tool_messages``;
      (ii) else an existing ``ToolMessage`` ANYWHERE in the payload carries
           ``tool_call_id == synthetic`` ⇒ MOVE it into the adjacent block
           (move-not-mint — the wire invariant is exactly one result per
           declared id), recorded in ``report.moved_ids``;
      (iii) else nothing — the EXISTING missing-computation mints the
           existing ``partner-synth`` stub.

    (ii) applies to every id the pre-step has EVER minted for the message
    (this pass's mints + the prior passes' ids read from the D3 marker) —
    re-id-provenance ids ONLY; a non-empty id reused across messages stays
    legitimate and is never touched.

    Stray-TM rule: a ``ToolMessage`` with a falsy ``tool_call_id`` anywhere
    in the payload is (x) re-id'd to an UNANSWERED re-id-provenance id and
    moved adjacent (or left in place when it already sits in that block)
    when such an id exists, else (y) DROPPED from the payload (payload-only:
    ``report.dropped_stray_ids``, no ``RemoveMessage`` — W1).
    """
    plan = _EmptyIdPrestepPlan()
    index = _build_payload_pairing_index(messages)

    reid_tm_objects: set[int] = set()
    unanswered: list[tuple[str, int]] = []

    for i, msg in enumerate(messages):
        if not isinstance(msg, AIMessage):
            continue
        prior_marker = _read_reid_marker_ids(msg)
        has_falsy = any(True for _ in _iter_falsy_id_entries(msg))
        if not has_falsy and not prior_marker:
            continue

        # ---- (1) re-id the falsy entries (mint, deterministic) ----
        minted: list[str] = []
        if has_falsy:
            minted = _mint_ids_for_falsy_entries(
                msg,
                declared_ids=index.declared_ids,
                tm_index_by_id=index.tm_index_by_id,
                messages=messages,
                prior_marker_ids=prior_marker,
                report=report,
            )

        targets = list(dict.fromkeys(list(prior_marker) + minted))
        if not targets:
            continue

        # ---- (2) ordered answer resolution ----
        _resolve_answers_for_message(
            messages,
            i,
            targets,
            next_non_tool_after=next_non_tool_after,
            tm_index_by_id=index.tm_index_by_id,
            plan=plan,
            reid_tm_objects=reid_tm_objects,
            unanswered=unanswered,
            report=report,
        )

    # ---- (3) stray-TM rule (x)/(y) ----
    _attach_or_drop_stray_tms(
        messages,
        falsy_tm_indices=index.falsy_tm_indices,
        next_non_tool_after=next_non_tool_after,
        tm_index_by_id=index.tm_index_by_id,
        plan=plan,
        reid_tm_objects=reid_tm_objects,
        unanswered=unanswered,
        report=report,
    )

    return plan


def validate_and_heal_messages(
    messages: list[BaseMessage],
    *,
    instance_short: str = "",
) -> ToolPairingHealReport:
    """Validate ``messages`` end-to-end and heal any pairing violation.

    PRIMARY CHECK — adjacency / immediacy (the load-bearing rule):

        For every ``AIMessage(tool_calls=[...])`` at index ``i``, the
        IMMEDIATELY following contiguous ``ToolMessage`` block
        (extending from index ``i+1`` up to the first non-ToolMessage
        or end of list) must collectively carry ``ToolMessage``s whose
        ``tool_call_id``s cover every entry in the AIMessage's
        ``tool_calls``. If any ``tool_call_id`` is missing from the
        adjacent block, the gateway rejects with 2013.

    HEAL OPS:

      (a) Unanswered tool_calls → synthesize a placeholder
         ``ToolMessage`` for each missing ``tool_call_id`` at the
         END of the adjacent block (just before the first
         non-ToolMessage, or at the list tail if there is no
         non-ToolMessage after the AIMessage). This places the
         placeholder IMMEDIATELY after any existing adjacent
         ``ToolMessage``s, preserving the AI(tc) → TM block
         adjacency the gateway requires.

      (b) Orphaned ``ToolMessage`` (no matching call anywhere in
         the resulting history) → remove. This catches TMs that
         were stranded by a synthesis (a TM that was originally
         paired with an AIMessage, but the synthesized partner
         earlier in the history now satisfies the AIMessage and
         the original TM has no remaining AIMessage to pair with).

    NOTE on duplicate ``tool_call_id`` (W1(c) clarification):
    Strict gateways accept count-duplicates as long as each
    ``AIMessage`` has its own IMMEDIATELY-adjacent ``ToolMessage``
    block. The pre-existing count-based duplicate detector was
    over-aggressive. THIS VALIDATOR DOES NOT REMOVE DUPLICATES.
    The producer-side guard
    :func:`daemon.graph._ensure_full_history_pairing`'s caller
    (graph.py, W4) handles dup-id prevention at the COMMIT
    boundary via :func:`dedupe_incoming_tool_call_ids`, which is
    the canonical cheap defensive path per the W1(c) clarification.

    The function mutates ``messages`` IN PLACE — synthesized
    placeholders are inserted at the correct positions and orphans
    are removed. The returned report carries the operational
    summary.

    Caller responsibilities:
      * Persist the healed messages (e.g. via the in-graph node
        return + ``add_messages`` reducer, or a follow-up
        ``graph.aupdate_state``). This helper has no I/O.
      * Surface the report in WARNING logs when ``synthesized`` or
        ``removed_orphan_indices`` is non-empty — the caller has
        the ``instance_short`` label and access to the broader log
        namespace.

    Args:
        messages: LLM-bound ``full_messages`` list (or any other
            list carrying the conversation history). Caller passes
            ownership; this function mutates it in place.
        instance_short: Short instance id for log lines. Empty
            string accepted (used by unit tests).

    Returns:
        A :class:`ToolPairingHealReport` summarising the operations
        performed. On the happy path, ``synthesized`` and
        ``removed_orphan_indices`` are both empty.
    """
    if not messages:
        return ToolPairingHealReport(scanned_count=0)

    n = len(messages)
    report = ToolPairingHealReport(scanned_count=n)

    # Pre-compute next_non_tool_after for the adjacency scan.
    next_non_tool_after = _build_next_non_tool_after(messages)

    # S1 pre-step (SW1-gated) — give every falsy tool-call id a
    # provider-shaped deterministic identity and resolve its answer (pair an
    # adjacent real ToolMessage / MOVE an existing answer / leave it to the
    # missing-computation below). Placement is load-bearing: ``n`` above and
    # ``next_non_tool_after`` here are computed on the ORIGINAL list, so the
    # pre-step mutates message ATTRIBUTES only and RECORDS the moves/drops
    # that the Phase-1 rebuild applies below (the payload never carries two
    # ToolMessages for one id). With SW1 OFF the plan is empty and this
    # function behaves exactly as it does today.
    #
    # W5 — the pre-step is ALSO skipped when the payload is ALL-STRAY:
    # every message a ``ToolMessage`` with a falsy ``tool_call_id``. An
    # all-ToolMessage payload has no pairing semantics to heal: no
    # AIMessage means no declared id and no re-id provenance, so the
    # pre-step's only possible action there is the (y) stray-drop — and
    # when EVERY TM is a stray falsy-id TM, the drop empties the payload
    # entirely (``messages.clear()`` ⇒ the caller's
    # ``current_llm.invoke([])``). A NEW reach since L1b routes an
    # all-TM payload into the heal. Skipping the pre-step keeps every
    # message: the orphan-removal leg below already carries the same
    # no-AIMessage guard (``has_any_aimessage``) and preserves the
    # at-least-one-message contract. The switch is resolved ONCE per scan
    # here (N1) and threaded into the per-AIMessage extractor calls.
    #
    # Y3 — the guard was BROADER than the ruling: skipping the WHOLE
    # pre-step for EVERY AIMessage-free payload also skipped the (y)
    # stray-drop in the MIXED case (``[System, TM(real), TM(stray,'')]``)
    # — the stray falsy-id TM then SHIPPED, a live pairing violation on
    # the wire. The guard is now narrowed to the ONE shape whose (y)
    # drop would empty the payload (ALL-STRAY); every other
    # AIMessage-free payload keeps the pre-step, so its stray is dropped
    # while the payload stays non-empty.
    sw1_on = _enable_empty_id_healing()
    payload_has_aimessage = any(isinstance(m, AIMessage) for m in messages)
    payload_all_stray = not payload_has_aimessage and all(
        isinstance(m, ToolMessage) and not getattr(m, "tool_call_id", None)
        for m in messages
    )
    plan = _EmptyIdPrestepPlan()
    if sw1_on and (payload_has_aimessage or not payload_all_stray):
        plan = _apply_empty_id_prestep(messages, next_non_tool_after, report)

    # Phase 1: walk left-to-right; for each AIMessage(tc), build the
    # adjacent block. Existing TMs in the adjacent block are kept in
    # their original positions; missing tc_ids are synthesized at the
    # END of the adjacent block (just before the first non-ToolMessage,
    # or at the list tail). This places the synthesized placeholder
    # IMMEDIATELY after any existing adjacent TMs, preserving the
    # AI(tc) → TM block adjacency the gateway requires.
    new_list: list[BaseMessage] = []
    i = 0
    while i < n:
        msg = messages[i]
        # A moved source TM / a dropped stray TM is suppressed at its
        # ORIGINAL position: the moved object is re-appended at the target
        # block and the dropped one is payload-only removed (F1 / W1).
        if i in plan.suppressed:
            i += 1
            continue
        new_list.append(msg)

        if isinstance(msg, AIMessage):
            ai_tc_ids = _extract_tool_call_ids(msg, sw1_on=sw1_on)
            if ai_tc_ids:
                block_end = next_non_tool_after[i]
                # Copy any existing TMs in the adjacent block into the
                # new list in their original positions. Track their
                # tc_ids so we know which are missing.
                block_tc_ids: set[str] = set()
                for k in range(i + 1, block_end):
                    if k in plan.suppressed:
                        continue
                    tm = messages[k]
                    if isinstance(tm, ToolMessage):
                        tc_id = getattr(tm, "tool_call_id", None)
                        if tc_id:
                            block_tc_ids.add(tc_id)
                        new_list.append(tm)

                # Move-not-mint (D39): an existing answer for one of this
                # message's re-id-provenance ids is MOVED to the end of the
                # adjacent block instead of a second result being minted —
                # the source position was suppressed above, so the payload
                # carries exactly one ToolMessage for the id.
                for mv in plan.moves_for(i):
                    source = messages[mv.source_index]
                    if i < mv.source_index < block_end:
                        continue  # already inside the block
                    new_list.append(source)
                    block_tc_ids.add(mv.tc_id)
                    report.moved_ids.append(mv.tc_id)

                # Synthesize placeholders for missing tc_ids at the
                # END of the adjacent block.
                #
                # ROUND-2 — the name lookup and synth text selection
                # must walk BOTH ``tool_calls`` and
                # ``invalid_tool_calls`` for full pairing coverage.
                # An id sourced from ``invalid_tool_calls`` is
                # rejected by the gateway before execution (malformed
                # args / schema mismatch) but is still a first-class
                # emitted id on the wire and needs its own
                # ``ToolMessage`` answer in the adjacent block.
                tc_name_by_id: dict[str, str] = {}
                for tc in (msg.tool_calls or []):
                    if isinstance(tc, dict):
                        tc_name_by_id[tc.get("id", "")] = (
                            tc.get("name", "") or ""
                        )
                    else:
                        tc_name_by_id[getattr(tc, "id", "") or ""] = (
                            getattr(tc, "name", "") or ""
                        )
                # Same shape contract for invalid_tool_calls; a
                # malformed entry (no id) contributes nothing, the
                # walk continues. Names may be empty (the gateway
                # sometimes cannot extract a name from a malformed
                # payload) — the placeholder's ``name`` field stays
                # ``""`` in that case, matching the well-formed
                # empty-name case above.
                invalid_ids = _extract_invalid_only_ids(msg)
                for itc in (msg.invalid_tool_calls or []):
                    tc_id = _tc_id_from_entry(itc)
                    if tc_id:
                        # Only overwrite if not already set by
                        # ``tool_calls`` (defensive — a single id is
                        # never in both fields per OpenAI wire
                        # semantics, but the duplicate-key overwrite
                        # keeps the dict well-formed even if some
                        # future serializer ever produces overlap).
                        if not tc_name_by_id.get(tc_id):
                            if isinstance(itc, dict):
                                tc_name_by_id[tc_id] = (
                                    itc.get("name", "") or ""
                                )
                            else:
                                tc_name_by_id[tc_id] = (
                                    getattr(itc, "name", "") or ""
                                )
                missing = [
                    tc_id for tc_id in ai_tc_ids
                    if tc_id not in block_tc_ids
                ]
                if missing:
                    new_placeholders: list[ToolMessage] = []
                    for tc_id in missing:
                        # Pick the synth text by id provenance —
                        # ids from ``invalid_tool_calls`` get the
                        # distinct PARTNER_SYNTH_INVALID_TEXT
                        # wording (honest about the cause: the call
                        # was rejected before execution, not
                        # interrupted mid-execution); ids from
                        # ``tool_calls`` use the standard
                        # PARTNER_SYNTH_TEXT wording. This is
                        # forensic-traceable in logs and round-1
                        # callers see no behavior change because
                        # the union is structural — every consumer
                        # reads the same helper, so text selection
                        # is per-id at synthesis, not a per-site
                        # toggle.
                        synth_text = (
                            PARTNER_SYNTH_INVALID_TEXT
                            if tc_id in invalid_ids
                            else PARTNER_SYNTH_TEXT
                        )
                        ph = _make_synth_tool_message(
                            tc_id,
                            tc_name_by_id.get(tc_id, ""),
                            text=synth_text,
                        )
                        new_placeholders.append(ph)
                        new_list.append(ph)
                    report.synthesized.extend(new_placeholders)

                # Skip past the original adjacent block.
                i = block_end
                continue
        i += 1

    # Phase 2: orphan removal — TMs whose nearest preceding NON-TOOL
    # message did NOT issue their tc_id (the "block-ownership rule").
    # A TM belongs to the adjacent ToolMessage block of the AIMessage
    # that issued its tc_id; if some other AIMessage (or a Human/System
    # message) is the nearest preceding non-Tool, the TM is in the
    # wrong block and must be removed — strict gateways enforce
    # immediacy (TM immediately after its issuer's adjacent block),
    # and a misplaced TM is a 2013 brick-class violation.
    #
    # Earlier formulations tried:
    #   (a) global issued-set (rejected by the review: a later
    #       AIMessage in the list issuing the same tc_id kept the TM
    #       as "issued" even though the TM was in the wrong block)
    #   (b) prefix issued-set (round-1 FIX 3: TM-before-issuer shape
    #       is caught but the misplacement-after-other-AI shape
    #       ``[AI(X)][AI(Y)][TM(X)][TM(Y)]`` still survives — TM(X)
    #       has an earlier issuer so the prefix rule keeps it, but
    #       it's in AI(Y)'s block, so the gateway 2013-rejects)
    #   (c) nearest preceding AIMessage (the review's literal
    #       phrasing): still masks ``[AI(X)][Human][TM(X)]`` — the
    #       nearest preceding AI IS the issuer, so the stranded TM
    #       after the Human would survive and the probe would stay
    #       clean, recreating the same masking class. The non-Tool
    #       formulation subsumes both shapes and matches the
    #       anthropic corpus signature ("messages with role 'tool'
    #       must be a response to a preceeding message with
    #       'tool_calls'").
    #
    # Guard: if the list has NO ``AIMessage``s at all (every
    # message is a ``ToolMessage``), there are no pairing semantics
    # to enforce — every TM is "orphan" by definition. Skip
    # orphan removal in that case to preserve the at-least-one-
    # message contract callers (notably ``emergency_truncate``) rely
    # on when collapsing a long tool-result-only history.
    has_any_aimessage = any(
        isinstance(m, AIMessage) for m in new_list
    )

    final_list: list[BaseMessage] = []
    if has_any_aimessage:
        # ``last_non_tool_tc_ids`` carries the tc_ids of the nearest
        # preceding non-Tool message WHEN that message is an
        # ``AIMessage`` with ``tool_calls``. When the nearest
        # preceding non-Tool is a HumanMessage / SystemMessage /
        # AIMessage without tool_calls, the set is empty (a TM
        # following any of those is stranded → REMOVED).
        last_non_tool_tc_ids: set[str] = set()
        for m in new_list:
            if isinstance(m, ToolMessage):
                if _is_partner_synth(m):
                    # Partner-synth placeholders are intentionally
                    # placed by Phase 1 immediately after the
                    # AIMessage that issued their tc_id — the
                    # block-ownership rule naturally keeps them.
                    final_list.append(m)
                    continue
                tc_id = getattr(m, "tool_call_id", None)
                if tc_id and tc_id not in last_non_tool_tc_ids:
                    # Block-ownership miss: the nearest preceding
                    # non-Tool message did NOT issue this tc_id.
                    # The TM is stranded in the wrong adjacent
                    # block — remove it. Sentinel threading picks
                    # up the id below (id-less case documented in
                    # the rationale block above
                    # ``removed_ids: list[str] = []``).
                    report.removed_orphan_indices.append(len(final_list))
                    continue
                final_list.append(m)
            elif isinstance(m, AIMessage):
                # New nearest preceding non-Tool message — refresh
                # the tracking set with this AIMessage's tc_ids.
                last_non_tool_tc_ids = {
                    tc_id for tc_id in _extract_tool_call_ids(m, sw1_on=sw1_on)
                    if tc_id
                }
                final_list.append(m)
            else:
                # HumanMessage / SystemMessage / RemoveMessage /
                # etc. — also a non-Tool message, so it bounds the
                # block-ownership region. An empty set means any
                # subsequent TM (until the next AIMessage) is
                # stranded.
                last_non_tool_tc_ids = set()
                final_list.append(m)
    else:
        # All-ToolMessages history — keep as-is, no pairing semantics.
        final_list = list(new_list)

    # Capture removed message ids BEFORE mutating the input list, so
    # the caller can thread them into ``RemoveMessage`` sentinels for
    # C2-return persistence. We compare the FINAL list against the
    # ORIGINAL list by identity and surface the ids of anything
    # dropped during Phase 2.
    final_ids_by_obj: set[int] = set()
    for m in final_list:
        final_ids_by_obj.add(id(m))

    # ROUND-2 DOCUMENTATION — id-less orphan TMs are removed
    # payload-only with NO ``RemoveMessage`` sentinel. LangGraph's
    # ``RemoveMessage`` API requires a message ``id`` to thread a
    # removal sentinel into the C2 return (the ``add_messages``
    # reducer matches sentinels by id; no id, no drop on the next
    # checkpoint). For id-less TMs we collect no sentinel, so the
    # removed message is gone from the LLM-bound payload
    # (``full_messages``) for THIS dispatch — the gateway sees the
    # healed history and accepts — but on the next dispatch, the
    # checkpoint still carries the id-less TM (the previous
    # sentinel never landed), so the W1 probe flags it again and
    # the W1 heal removes it again. PERPETUAL RE-HEAL.
    #
    # Why we don't mint synthetic ids: the in-process ``messages``
    # list is the W1/W2 caller's working copy, but the checkpoint
    # row was committed by an earlier node and carries a different
    # (or null) id. Mismatching ids would either be no-ops (the
    # checkpoint reducer can't match them) or, worse, accidentally
    # drop an UNRELATED committed message that happens to share the
    # synthetic id. The risk of cross-message id collision
    # outweighs the perpetual-re-heal cost, which is bounded (a
    # few µs per dispatch per orphan) and self-resolving on the
    # NEXT turn once the LLM produces an AIMessage whose commit
    # replaces the orphaned tool-result-only segment.
    #
    # Mitigations already in place: (a) LangChain's default TM
    # construction in this codebase always sets an id (the
    # in-process helpers at ``daemon/loader.py`` and the
    # ``add_messages`` reducer default), so id-less TMs are a
    # corner case (mostly partner-synth placeholders minted by
    # Phase 1, which carry the ``partner-synth-{tc_id}`` id); (b)
    # the perpetual re-heal is O(n) and bounded by the conversation
    # length, so the cost is sub-millisecond on realistic
    # histories. The right long-term fix is a LangGraph API
    # addition (``RemoveMessage(index=N)`` or remove-by-content)
    # which is out of scope for this branch — see the related
    # discussion under the ``03d7657f`` incident in
    # CHANGELOG.md and the W1(c) NOTE above for the count-vs-
    # adjacency distinction that the LangGraph ``add_messages``
    # reducer enforces.
    removed_ids: list[str] = []
    dropped_objects = {
        id(messages[idx]) for idx in plan.dropped if idx < len(messages)
    }
    for m in messages:
        if id(m) in final_ids_by_obj:
            continue
        if id(m) in dropped_objects:
            # (y) stray-TM drop: PAYLOAD-ONLY. Never thread a
            # ``RemoveMessage`` sentinel for it (W1) — the drop re-heals on
            # every dispatch by design; ``report.dropped_stray_ids`` is the
            # payload-only record.
            continue
        mid = getattr(m, "id", None)
        if mid:
            removed_ids.append(mid)
        # else: id-less orphan — payload-only removal (no
        # sentinel). See the rationale block above.

    # Mutate in place.
    messages.clear()
    messages.extend(final_list)

    report.removed_message_ids = removed_ids

    if (
        report.synthesized
        or report.removed_orphan_indices
        or report.rewritten_messages
        or report.moved_ids
        or report.dropped_stray_ids
    ):
        logger.warning(
            f"[ToolPairing:FULL] instance={instance_short or '?'} "
            f"scanned={report.scanned_count} "
            f"synthesized={len(report.synthesized)} "
            f"orphans_removed={len(report.removed_orphan_indices)} "
            f"reid={len(report.rewritten_messages)} "
            f"reid_tm={len(report.reid_branch_tool_messages)} "
            f"moved={len(report.moved_ids)} "
            f"stray_dropped={len(report.dropped_stray_ids)} "
            f"— 2013 brick-class full-history heal (adjacency fix)"
        )

    return report


def has_pairing_violations(messages: Iterable[BaseMessage]) -> bool:
    """Cheap pre-flight check: does the history contain any pairing
    violation detectable from the current message set?

    Returns ``True`` iff ANY of:
      * **L1 (gated by SW1 — empty-id hardening):** any ``AIMessage``
        entry in ``tool_calls`` OR ``invalid_tool_calls`` carries a falsy
        id (``""``/``None``) — a real wire-declared call with no
        answerable identity. L1 is evaluated FIRST (before the adjacency
        leg) so a phantom-only history — whose falsy entries are invisible
        to ``_extract_tool_call_ids`` and therefore produce no adjacency
        signal at all — is still flagged and reaches the heal;
      * **L1b (gated by SW1, ordered AFTER L1):** any ``ToolMessage``
        whose ``tool_call_id`` is falsy (``""``/``None``) anywhere in the
        payload — a stray answer with no declared identity, invisible to
        both the adjacency leg (falsy ids never join a block set) and the
        block-ownership leg (which skips falsy ids). Its heal action is
        the (x)/(y) stray-TM rule: re-id-and-move onto an unanswered
        re-id-provenance id when one exists, else drop from the payload;
      * any ``AIMessage(tool_calls=[...])`` carries a
        ``tool_call_id`` not satisfied by an IMMEDIATELY-adjacent
        ``ToolMessage`` (the load-bearing strict-gateway rule);
      * any non-partner-synth ``ToolMessage``'s nearest preceding
        NON-TOOL message did NOT issue its ``tool_call_id`` (the
        block-ownership rule). The nearest preceding non-Tool is
        the last message walking back that is not a
        ``ToolMessage`` — typically the most recent ``AIMessage``
        (an earlier ``HumanMessage``/``SystemMessage`` also
        qualifies as "non-Tool", in which case the tracking set
        is empty and ANY following ``ToolMessage`` is flagged as
        stranded). This subsumes the misplacement-after-other-AI
        shape ``[AI(X)][AI(Y)][TM(X)][TM(Y)]`` (TM(X)'s nearest
        preceding non-Tool is AI(Y), which did not issue X) AND
        the Human-interleave shape ``[AI(X)][Human][TM(X)]`` (the
        Human is the nearest preceding non-Tool and does not
        issue any tc_id).

    NOTE: count-duplicates are NOT reported here (per W1(c)
    clarification — strict gateways accept them as long as each
    AIMessage has its own adjacent block). The producer-side
    guard ``dedupe_incoming_tool_call_ids`` handles dup-id
    prevention at the COMMIT boundary.

    This is a non-mutating validator — it does not heal, only
    signals. Use it as a fast probe BEFORE running the full
    validator when the caller wants to skip the full scan on
    healthy histories.

    Args:
        messages: Read-only iterable over the conversation history.

    Returns:
        ``True`` if any violation is detected; ``False`` if the
        history is structurally valid for the gateway.
    """
    # We need indexing to compute adjacency, so materialize the
    # iterable into a list (caller typically already passes a list).
    msgs_list = list(messages) if not isinstance(messages, list) else messages
    n = len(msgs_list)
    if n == 0:
        return False

    next_non_tool_after = _build_next_non_tool_after(msgs_list)

    # Single left-to-right pass with two violation checks in the
    # same loop. The adjacency check (AIMessage(tc) → all tc_ids in
    # the IMMEDIATELY-adjacent ToolMessage block) is the load-bearing
    # strict-gateway rule; the block-ownership check (TM(tc) → its
    # nearest preceding NON-TOOL message issued the tc_id) is the
    # misplacement/stranded-TM detector. Both checks share the same
    # "nearest preceding non-Tool" tracking set that the healer's
    # Phase 2 maintains.
    #
    # ROUND-2 BLOCKER — the previous prefix issued-set caught only
    # TM-before-issuer (TM(X) with no earlier issuer). The misplace-
    # ment-after-other-AI shape ``[AI(X)][AI(Y)][TM(X)][TM(Y)]``
    # survived the prefix rule (TM(X) HAS an earlier issuer — AI(X)
    # at index 0) but is in AI(Y)'s adjacent block, so the gateway
    # 2013-rejects and the probe reported CLEAN (the W2 retry was
    # a no-op, the reraise bricked the instance). The nearest
    # preceding NON-TOOL formulation subsumes both shapes AND the
    # Human-interleave shape ``[AI(X)][Human][TM(X)]``: the Human
    # is a non-Tool, so the tracking set becomes empty, and TM(X)
    # is flagged as stranded.
    last_non_tool_tc_ids: set[str] = set()

    # SW1 (boot-time kill-switch) — resolved ONCE per probe call. OFF ⇒
    # neither L1 nor L1b exists: today's single-pass behaviour, byte for
    # byte (a phantom-only history probes CLEAN and the stray TM stays
    # invisible, exactly like HEAD).
    reid_empty_ids = _enable_empty_id_healing()

    for i, msg in enumerate(msgs_list):
        if isinstance(msg, AIMessage):
            # L1 (SW1) — any falsy id in EITHER field is a violation. This
            # runs BEFORE the adjacency leg because a message whose only
            # entries are falsy yields ``ai_tc_ids == []`` and would skip
            # the adjacency check entirely (the phantom-only shape).
            if reid_empty_ids:
                for _entry, _field, _ordinal in _iter_falsy_id_entries(msg):
                    return True
            ai_tc_ids = _extract_tool_call_ids(msg, sw1_on=reid_empty_ids)
            if ai_tc_ids:
                block_end = next_non_tool_after[i]
                block_tc_ids: set[str] = set()
                for k in range(i + 1, block_end):
                    tm = msgs_list[k]
                    if isinstance(tm, ToolMessage):
                        tc_id = getattr(tm, "tool_call_id", None)
                        if tc_id:
                            block_tc_ids.add(tc_id)
                # Adjacency check: every tc_id in the AIMessage must
                # appear in the IMMEDIATELY-adjacent ToolMessage block.
                for tc_id in ai_tc_ids:
                    if tc_id not in block_tc_ids:
                        return True
            # Update the nearest preceding non-Tool tracking set
            # with this AIMessage's tc_ids. Done AFTER the adjacency
            # check; the adjacency check is independent of the
            # tracking set (it reads the next block, not the prefix).
            last_non_tool_tc_ids = {
                tc_id for tc_id in ai_tc_ids if tc_id
            }
        elif isinstance(msg, ToolMessage):
            if _is_partner_synth(msg):
                continue
            tc_id = getattr(msg, "tool_call_id", None)
            if not tc_id:
                # L1b (SW1) — a stray answer with no declared identity.
                # Today this shape is probe-INVISIBLE (both the adjacency
                # and the block-ownership legs skip falsy ids) and ships on
                # every dispatch. OFF ⇒ keep today's skip.
                if reid_empty_ids:
                    return True
                continue
            # Block-ownership check: TM's nearest preceding
            # non-Tool message must have issued its tc_id. If the
            # nearest preceding non-Tool is a HumanMessage /
            # SystemMessage / AIMessage-without-tool_calls, the
            # tracking set is empty and ANY TM is stranded.
            if tc_id not in last_non_tool_tc_ids:
                return True
        else:
            # HumanMessage / SystemMessage / RemoveMessage / etc. —
            # bounds the block-ownership region. An empty set
            # means any subsequent TM (until the next AIMessage)
            # is stranded.
            last_non_tool_tc_ids = set()
    return False


def collect_existing_tool_call_ids(messages: Iterable[BaseMessage]) -> set[str]:
    """Return the set of ``tool_call_id``s already represented in the
    committed history (real ``ToolMessage``s only — partner-synth
    placeholders are excluded because they are intentionally
    orphaned when their parent AIMessage was removed).

    Used by the producer-side guard (W4) to detect a duplicate
    ``tool_call_id`` at the moment a new AIMessage is about to be
    committed. The W4 caller compares the new AIMessage's tc_ids
    against this set; collisions trigger deterministic re-ids.
    """
    ids: set[str] = set()
    for msg in messages:
        if isinstance(msg, ToolMessage) and not _is_partner_synth(msg):
            tc_id = getattr(msg, "tool_call_id", None)
            if tc_id:
                ids.add(tc_id)
    return ids


def dedupe_incoming_tool_call_ids(
    new_ai_message: AIMessage,
    committed_messages: Iterable[BaseMessage],
    *,
    instance_short: str = "",
) -> tuple[AIMessage, int]:
    """Producer-side guard for duplicate ``tool_call_id`` prevention.

    Defensive path per the W1(c) clarification. The 03d7657f forensic
    shape was actually an unanswered-mid-history defect
    (1c/0r — one AIMessage(tc), zero matching ToolMessages, mid-
    history); the "duplicate" was a 12-char-prefix grouping false
    positive. No proven re-mint path exists, but the count-based
    duplicate guard is kept here as a cheap defensive measure: if
    an LLM REGENERATION / RETRY / REPLAY ever re-mints an
    already-answered ``tool_call_id`` (rare but possible if the
    provider loses determinism), this guard re-ids the colliding
    entries at the commit boundary so the gateway never sees a
    count-duplicate.

    Strategy: at the agent_node commit boundary, scan the
    ``new_ai_message``'s ``tool_calls`` and re-id any entry whose
    ``tool_call_id`` already exists in ``committed_messages``. The
    re-id is deterministic (``{original}__dup{N}`` where ``N`` is
    the collision index, starting at 1) so repeated guards on the
    same message produce the SAME new id — idempotent across
    reruns.

    Re-id safety: the model's behavior is unchanged because the
    renamed id is unique within the conversation history, so the
    gateway accepts the history on the next dispatch. The model's
    tool-binding layer uses the renamed id for the next ToolNode
    invocation; the resulting ``ToolMessage`` carries the same
    renamed id.

    Args:
        new_ai_message: The AIMessage the LLM just produced. The
            helper mutates its ``tool_calls`` IN PLACE — the SAME
            object that rides the C2 return carries the renamed
            ids.
        committed_messages: The ``state['messages']`` snapshot read
            at agent_node entry (the local ``messages`` variable).
            Iterated to collect already-committed ``tool_call_id``s.
        instance_short: Short instance id for log lines. Empty
            string accepted.

    Returns:
        ``(new_ai_message, reid_count)`` — the same ``AIMessage``
        (mutated in place) and the number of ids renamed. The
        caller may ignore the returned ``AIMessage`` (it is the
        same object).

    Empty-id hardening (P2, gated by SW1
    ``ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS``): the same guard also
    gives every FALSY (``""``/``None``) entry id an answerable
    identity at the commit boundary — the SAME provider-shaped
    scheme as the S1 pre-step (``call_`` + 24 hex from
    ``sha256(f"{msg.id}|{ordinal}")``, ordinal counted across BOTH
    fields in wire order), anchored on the fresh response's
    ``.id`` (a ``None`` message id gets a uuid4 only when a falsy
    entry exists). Kept ids join the collision set so a second
    same-id entry in ONE message becomes ``__dup{N}``. The sweep
    walks ``tool_calls`` AND ``invalid_tool_calls``, and each
    rebuilt list is written back to the SAME field it came from.
    The FINAL minted ids are recorded on the D3 forensic marker
    (``additional_kwargs["tool_pairing_reid"]``) after a successful
    write-back — the fresh-path half of the cross-pass move-not-mint
    provenance (the S1 pre-step writes the same marker for history
    mints). With SW1 OFF every gated branch is inert and the duplicate
    re-id below behaves exactly as it did before this lane.
    """
    if not isinstance(new_ai_message, AIMessage):
        return new_ai_message, 0
    sw1_on = _enable_empty_id_healing()
    tool_calls = getattr(new_ai_message, "tool_calls", None)
    invalid_calls = getattr(new_ai_message, "invalid_tool_calls", None)
    # F7(d) early return (SW1-gated): today's shape returns on empty
    # ``tool_calls``. With SW1 ON a response whose only entries live in
    # ``invalid_tool_calls`` (Shape A) is admitted so the sweep below can
    # reach it; with SW1 OFF today's early return stands untouched.
    if not tool_calls and not (sw1_on and invalid_calls):
        return new_ai_message, 0

    existing_ids = collect_existing_tool_call_ids(committed_messages)

    # F7(a) pre-scan (SW1 ON only): does this response carry ANY falsy-id
    # entry? The uuid4 message-id mint and the wider mint-collision set
    # are built only when minting will actually happen, so the happy path
    # (and the SW1-OFF path) pays nothing extra.
    falsy_present = False
    if sw1_on:
        for _field_entries in (tool_calls, invalid_calls):
            for entry in (_field_entries or []):
                if _is_falsy_tc_id(_entry_id(entry)):
                    falsy_present = True
                    break
            if falsy_present:
                break
    reid_block: set[str] = set()
    anchor_id = ""
    if falsy_present:
        # D11 — the synthetic id is anchored on the fresh response's
        # ``.id`` (the SAME provider-shaped scheme as the S1 pre-step), so
        # a ``None`` message id must be minted FIRST — confined to this
        # branch: a healthy ``None``-id response never acquires an id.
        if not getattr(new_ai_message, "id", None):
            try:
                new_ai_message.id = str(uuid.uuid4())
            except Exception:  # pragma: no cover - defensive
                logger.warning(
                    "[ToolPairing:FULL] W4 could not assign a message id "
                    "for an empty-id re-id (guard continues)"
                )
        anchor_id = getattr(new_ai_message, "id", None) or ""
        # Mint-collision source (the S1 rule adapted to the commit
        # boundary): a candidate is free when NO committed AIMessage
        # declares it, NO committed real ToolMessage carries it, and it
        # does not equal an id this response already carries (kept ids)
        # or an id minted earlier in this pass. S1's prior-marker reuse
        # branch is vacuous here — a fresh response carries no D3 marker
        # — and within-pass mints MUST block so two entries of one
        # message never share an id.
        reid_block = set(existing_ids)
        for _m in committed_messages:
            if isinstance(_m, AIMessage):
                for entry in (getattr(_m, "tool_calls", None) or []):
                    _id = _entry_id(entry)
                    if _id:
                        reid_block.add(_id)
                for entry in (getattr(_m, "invalid_tool_calls", None) or []):
                    _id = _entry_id(entry)
                    if _id:
                        reid_block.add(_id)
        for _field_entries in (tool_calls, invalid_calls):
            for entry in (_field_entries or []):
                _id = _entry_id(entry)
                if _id:
                    reid_block.add(_id)

    reid_count = 0
    collision_index = 0
    minted_ids: list[str] = []
    new_tool_calls: list | None = None
    new_invalid_calls: list | None = None
    # F7(c): the sweep walks BOTH fields in OpenAI wire emission order
    # (tool_calls first, then invalid_tool_calls). ``ordinal`` counts
    # entries across the COMBINED sequence (well-formed entries
    # included), matching the S1 pre-step's anchor convention exactly.
    ordinal = 0
    for field_name in ("tool_calls", "invalid_tool_calls"):
        entries = tool_calls if field_name == "tool_calls" else invalid_calls
        if not entries:
            continue
        if field_name == "invalid_tool_calls" and not sw1_on:
            # W1 — the invalid-field sweep extension is SW1-gated (§6.1
            # row F7(c) claims gated): with SW1 OFF the walk is the BASE
            # ``tool_calls``-only walk, so a committed id riding
            # ``invalid_tool_calls`` ships unchanged — no ``__dup{N}``
            # rename, no write-back, nothing counted. The duplicate
            # re-id at the commit boundary stays ``tool_calls``-only
            # when the switch is off, exactly as it did before this
            # lane (M14 clause 4 OFF semantics).
            continue
        rebuilt: list = []
        changed = False
        for tc in entries:
            if isinstance(tc, dict):
                tc_id = tc.get("id")
            else:
                tc_id = getattr(tc, "id", None)
            if _is_falsy_tc_id(tc_id) and sw1_on:
                # F7(a) — deterministic provider-shaped re-id (the SAME
                # scheme as the S1 pre-step), anchored on the fresh
                # response's ``.id``; the collision loop bumps the salt
                # deterministically.
                salt = 0
                while True:
                    candidate = _synthetic_tc_id(anchor_id, ordinal, salt=salt)
                    if candidate not in reid_block:
                        new_id = candidate
                        break
                    salt += 1
                reid_block.add(new_id)
                existing_ids.add(new_id)
                # W4 (D3 on the fresh path) — collect the FINAL minted id
                # (post-salt); the marker below records exactly these so
                # the next pass's move-not-mint reads real provenance.
                minted_ids.append(new_id)
                rebuilt.append(_entry_with_id(tc, new_id))
                changed = True
                reid_count += 1
            elif not tc_id:
                # SW1 OFF: today's pass-through — the falsy id ships
                # unchanged (M14 clause 4 pins this exact behaviour).
                rebuilt.append(tc)
            elif tc_id not in existing_ids:
                rebuilt.append(tc)
                if sw1_on:
                    # F7(b) — kept ids join the collision set so a second
                    # same-id entry in ONE message becomes ``__dup{N}``
                    # instead of passing through (W1(c)-accepted today).
                    existing_ids.add(tc_id)
            else:
                collision_index += 1
                new_id = f"{tc_id}__dup{collision_index}"
                while new_id in existing_ids:
                    collision_index += 1
                    new_id = f"{tc_id}__dup{collision_index}"
                if isinstance(tc, dict):
                    new_tc = {**tc, "id": new_id}
                else:
                    try:
                        new_tc = tc.model_copy(update={"id": new_id})  # type: ignore[attr-defined]
                    except AttributeError:
                        try:
                            from dataclasses import replace as _dc_replace

                            new_tc = _dc_replace(tc, id=new_id)
                        except Exception:  # pragma: no cover - defensive
                            new_tc = tc
                rebuilt.append(new_tc)
                existing_ids.add(new_id)
                changed = True
                reid_count += 1
            ordinal += 1
        if changed:
            if field_name == "tool_calls":
                new_tool_calls = rebuilt
            else:
                new_invalid_calls = rebuilt

    if reid_count > 0:
        try:
            # F11 — SAME-FIELD write-back: each rebuilt list is assigned
            # back to the field it came from (today's code assigns
            # ``tool_calls`` only, so an entry re-id'd in
            # ``invalid_tool_calls`` would be re-id'd but never reach
            # the wire).
            if new_tool_calls is not None:
                new_ai_message.tool_calls = new_tool_calls  # type: ignore[assignment]
            if new_invalid_calls is not None:
                new_ai_message.invalid_tool_calls = new_invalid_calls  # type: ignore[assignment]
        except Exception:  # pragma: no cover - defensive
            logger.warning(
                f"[ToolPairing:FULL] W4 producer guard could not "
                f"set tool_calls on AIMessage for {instance_short or '?'} "
                f"— relying on W1 full-history heal at next dispatch"
            )
            return new_ai_message, 0
        if minted_ids:
            # W4 (D3 on the fresh path) — record the FINAL minted ids on
            # the D3 forensic marker (the SAME contract as the S1
            # pre-step's marker write). Written ONLY after the write-back
            # succeeded: the marker must record ids that actually reached
            # the wire, so the next pass's cross-pass move-not-mint
            # (D39) reads real provenance instead of minting a second
            # answer. SW1 OFF ⇒ no mints ⇒ no marker write.
            _write_reid_marker_ids(
                new_ai_message, list(dict.fromkeys(minted_ids))
            )
        logger.warning(
            f"[ToolPairing:FULL] W4 producer guard re-id "
            f"{reid_count} duplicate tool_call_id(s) for "
            f"{instance_short or '?'} — defensive (W1(c) clarification)"
        )

    return new_ai_message, reid_count