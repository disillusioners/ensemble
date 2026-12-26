"""POK tools — project operating knowledge write/read/curate (Phase 1 T4).

Six tools (arch v3.4 §4.2 / §4.3 / §4.6; category ``pok``,
NON-privileged — grants flow through the per-agent ``tools.allow``
entries landed by the B4 sweep; authorization differences are
IN-BODY role gates from the FACTORY-CAPTURED ``agent_id``
(attribution ≠ authorization — the two-layer gate)):

* :func:`pok_upsert` — any agent on a non-default project writes;
  the writer STATES the audience classification at capture
  (default ``operation`` — the channel's genre) and MAY state the
  trust tier (Phase 2, addendum T-1: ``source_tier`` default
  ``agent``; ``curated`` is leader/PM-only). Write-time fence +
  escape-aware budget + exact-dup echo + dispute-laundering guard +
  supersede transaction + admission caps (active-entry
  refuse-never-evict; family bound = ``limits.pok_family_max``).
  Supersede-of-PINNED or -of-CURATED is leader/PM-only (the guard
  predicate widened in Phase 2, addendum T-3; an omitted tier on
  supersede INHERITS the target's tier).
* :func:`pok_query` — ONE step, project-scoped, selector-reuse.
  UNIVERSAL READ INVARIANT (ER-1.4, generalized by addendum T-4):
  NO audience filter and NO tier filter — every agent on the
  project reads every entry; audience and source_tier gate ACTIVE
  injection only. Family chains in slug order; pinned bypass;
  typed errors; embedding lag surfaced; ``[CURATED]`` renders in
  the lineage surface only (no in-block marker in v1).
* :func:`pok_curate` — leader/PM only (pinned | disputed | archived
  | audience | audience_agents | source_tier | basis — the tier flip is
  Phase 2, both directions, addendum T-3). Pin cap 2 PER PROJECT;
  disputed suppresses injection but stays readable; archived
  forward-only AND requires a RULED BASIS (pok-write-gate Phase 1,
  T1.6) — consolidation happens only under a ruled basis, never on
  age and never on access counts alone. The archive basis is
  LEDGERED (pok-write-gate Phase 8, T8.17).
* :func:`pok_gate_answer` — the G1 answer path (pok-write-gate Phase
  8, T8.5): a dedicated tool that answers a pending write-gate ASK.
  The answer carries NO body — the pending entry stores the
  adjudicated stripped body + all the upsert inputs, and the answer
  re-runs the write with the gate bypassed so the scope/fence/
  budget/no-op/caps checks re-run at answer time.
* :func:`pok_census` — the census READ surface (pok-write-gate
  Phase 9, T9.1): leader / project-manager only. It returns the
  per-store metrics the POK librarian maintains the store from (the
  shape, the families, the authors, the tiers, the retrieval legs the
  librarian TRUSTS, the never-retrieved / never-verified
  populations) plus the derived soft max and its drift. Read-only.
* :func:`pok_reslug` — the curator RE-SLUG verb (pok-store-tooling,
  2026-12-19 front-door ruling ADJ 2): leader / project-manager only.
  Renames ONE ACTIVE entry's slug IN PLACE — identity, body, digest,
  status and lineage counters untouched — in one transaction with an
  append-only ``EXECUTION`` ledger note (old → new + the reason). The
  whole supersede lineage moves with the head, so the old slug is
  released COMPLETELY: it resolves to no row, and a later curator
  lookup on it is answered by the typed ``pok_slug_renamed`` pointer.

WRITE GATE (pok-write-gate Wave 2, Phase 7/8): the tool layer is the
EXECUTOR — the gate NEVER writes (design-amendments-v2 §8, authority
split, BINDING). The tool builds the ``gate_fn`` the service calls at
its gate slot, applies the verdict (write / supersede / no-write /
ask), and the audit records BOTH the verdict and the execution.

PROJECT SCOPING (server-side): every tool resolves the CALLING
instance's project from the instance row (the
``self_alarm._resolve_project_id`` precedent). An OPTIONAL explicit
``project_id`` tool argument lets a NON-SCOPED caller (the front
door) target a named, existing, non-default project; a project-linked
instance naming a DIFFERENT project is refused (pok_scope_conflict).
The default project is refused with typed errors BOTH directions
(A-5, AC10).

Recording surface: typed echo + ``[POK]`` logger lines (the daemon
log is what ``ens_system_log`` reads).

Engine discipline (memoir): the factory reads ONLY
``manager._engine`` and ``manager._instance_repository``, both
defensively — a test double without them yields typed refusals,
never raises. The service/repository never build an engine.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Mapping, Sequence

from .. import constants


from ._schema_registry import tool
from ..repositories.pok.models import POK_ARCHIVE_BASES, POKWriteGateLedger
from ..repositories.pok.repository import POKRepository
from ..services.pok_gate import (
    DEFAULT_MERGE_POLICY,
    MERGE_POLICIES,
    ActiveRow,
    GateVerdict,
    PendingGate,
    PendingGateStore,
    POKGateUnavailable,
    VerdictCache,
    classify_answer,
    family_template,
    judge_pok_write,
)
from ..services.boot_subprocess_sweep import is_prod_lane
from ..services.pok_service import (
    POKError,
    POK_ACTIVE_CAP_PER_PROJECT,
    POK_FAMILY_MAX,
    POK_SLUG_MAX_CHARS,
    POK_SLUG_PATTERN,
    POKService,
    AskUpsertOutcome,
    fence_check,
    is_default_project,
    is_curator,
    POK_FOLD_GATE_SPENT_SUFFIX,
)
from ._tool_registry import register_tool_category

__all__ = ["CATEGORY_DOC", "CATEGORY_NAME", "create_pok_tools"]

logger = logging.getLogger(__name__)

CATEGORY_NAME = "pok"

#: The two SIBLING enforcement switches (design-amendments-v2 §13.3
#: item 5). Both are DB-backed settings keys on the ``settings:write``
#: surface — NOT env (an env flip is a live config change at deploy +
#: restart) — and BOTH default OFF at build.
POK_GATE_SEMANTIC_ENFORCEMENT_KEY = "pok_gate.semantic_enforcement"
POK_GATE_SOFTMAX_TIGHTENING_KEY = "pok_gate.softmax_tightening"
#: The F2 merge dial — the SAME switch family as the two enforcement
#: switches (the architecture places it "on the same switch family as
#: enforcement" so the P1 ceremony moves the dial, not a rebuild).
POK_GATE_MERGE_POLICY_KEY = "pok_gate.merge_policy"

#: The process-wide verdict cache (bounded LRU — T7.8). Process-local
#: and NOT persisted: the ledger is the durable record.
_GATE_CACHE = VerdictCache()

#: The process-wide PENDING-ASK store (T8.6 — in-process, owner-scoped,
#: TTL-bounded; NO live-store writes for the pending state).
_PENDING_GATES = PendingGateStore()

#: THE PART C ADMISSION MARKER (ADD-only). It names the DECISION PATH
#: that admitted a write — the deterministic fallback — and NOTHING
#: else. It is NOT an unavailable reason: the four D2 reasons
#: (timeout | truncated | unparsable | llm_error) keep their own tokens
#: and their own meaning in the tool error envelope and the shadow
#: ledger. A fallback admission must NEVER read like an LLM acceptance,
#: so the marker travels on the success envelope and rides the ledger's
#: ``judge_explanation`` prefix.
POK_GATE_HEURISTIC_FALLBACK_MARKER = "heuristic-fallback"

#: The four D2 unavailable reasons — the discriminator set of
#: :class:`POKGateUnavailable`. Named here so the fallback's counter
#: keys and the audit line share ONE vocabulary; the fallback NEVER
#: renames or re-maps them.
POK_GATE_UNAVAILABLE_REASONS: tuple[str, ...] = (
    "timeout",
    "truncated",
    "unparsable",
    "llm_error",
)

#: The PROCESS-LOCAL counter of heuristic-fallback admissions, keyed by
#: the unavailable reason. Process-local BY DESIGN: the durable record
#: is the ledger (the ``[heuristic-fallback]`` marker on the ADMISSION
#: and EXECUTION rows); this counter is the cheap in-process metrics
#: surface (and the tests' assertion seam).
HEURISTIC_FALLBACK_COUNTER: dict[str, int] = {}

#: The six typed refusals of the answer path (T8.7) — the message each
#: one carries. A refusal NEVER writes and NEVER defaults to accept.
_ANSWER_REFUSAL_MESSAGES: dict[str, str] = {
    "pok_gate_unknown": (
        "no pending gate with that id — it was never minted, it already "
        "completed, or the daemon restarted (the pending state is "
        "in-process only)"
    ),
    "pok_gate_expired": (
        "the pending gate expired — nothing was written; re-issue the "
        "write"
    ),
    "pok_gate_already_answered": (
        "the pending gate was already answered — nothing was written"
    ),
    "pok_gate_not_owner": (
        "the pending gate belongs to another agent — only the agent "
        "that made the pending write may answer it"
    ),
    "pok_gate_answer_required": (
        "an answer is required — pass the answer in plain words"
    ),
    "pok_gate_answer_unrecognized": (
        "the answer could not be classified — answer in plain words"
    ),
}
CATEGORY_DOC = (
    "Project operating knowledge (POK) — ordered operating procedures "
    "per project. pok_upsert writes a fenced single-paragraph fact "
    "(stating its audience: operation | implementation | both; "
    "optionally source_tier: agent | curated — curated is leader / "
    "project-manager only); pok_query reads ALL entries of the "
    "project (universal read — audience and tier never filter a "
    "read); pok_curate (leader / project-manager only) pins, "
    "disputes, archives, reclassifies audience, or flips the trust "
    "tier; pok_gate_answer answers a pending write-gate confirmation; "
    "an optional project_id lets a non-scoped caller target a named "
    "project."
)


def _resolve_project_id(instance_repository: Any, current_instance_id: str) -> str | None:
    """Resolve the caller's project from the instance row (the
    ``self_alarm._resolve_project_id`` precedent, mirrored)."""
    if instance_repository is None or not current_instance_id:
        return None
    try:
        instance = instance_repository.get(current_instance_id)
    except Exception as exc:  # noqa: BLE001 — degraded read REFUSES, never scopes wrong
        logger.warning(
            "pok: cannot resolve project_id for instance %s: %s",
            current_instance_id,
            exc,
        )
        return None
    if instance is None:
        return None
    project_id = getattr(instance, "project_id", None)
    return str(project_id) if project_id else None


def _project_name(source: Any, project_id: str | None) -> str | None:
    """The project's name (the is_system_default name fallback needs it).

    ``source`` may be the manager (which holds ``_project_repository``),
    an instance repository (which does not), or the project repository
    itself. The lookup is wired to the object that actually holds the
    project repository; a missing repository yields None (degraded).
    """
    if source is None or not project_id:
        return None
    project_repo = getattr(source, "_project_repository", None)
    if project_repo is None and hasattr(source, "get"):
        project_repo = source
    if project_repo is None:
        return None
    try:
        project = project_repo.get(project_id)
    except Exception:  # noqa: BLE001 — defensive
        return None
    return getattr(project, "name", None) if project is not None else None


def _err(code: str, message: str, **details: Any) -> dict:
    payload = {"error": message, "code": code}
    payload.update({k: v for k, v in details.items() if v is not None})
    return payload


# ── the write-gate helpers (pok-write-gate Phase 7/8) ─────────────────────


def _as_bool(value: Any) -> bool:
    """A tolerant truthiness read for a settings override."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


def read_gate_switches(engine: Any) -> tuple[bool, bool]:
    """Read the two SIBLING gate switches (T8.11).

    Returns ``(semantic_enforcement, softmax_tightening)``. Both are
    DB-backed settings keys (the ``settings:write`` surface — NOT env:
    an env flip is a live config change at deploy + restart) and BOTH
    default OFF at build.

    A degraded read (no engine, a missing table, a settings service
    that cannot start) reads as OFF — the fail-open direction is the
    SHADOW direction, and shadow never refuses a write.
    """
    if engine is None:
        return (False, False)
    try:
        from ..services.settings_service import SettingsService  # noqa: PLC0415

        overrides = SettingsService(engine=engine).get_overrides()
    except Exception as exc:  # noqa: BLE001 — degraded read ⇒ OFF
        logger.warning(
            "[POK] gate switch read failed (%s) — the gate stays in SHADOW",
            type(exc).__name__,
        )
        return (False, False)
    return (
        _as_bool(overrides.get(POK_GATE_SEMANTIC_ENFORCEMENT_KEY)),
        _as_bool(overrides.get(POK_GATE_SOFTMAX_TIGHTENING_KEY)),
    )


# ── the PART C deterministic fallback (the Emperor's ruling) ───────────────
#
# When the LLM adjudication FAILS (timeout | truncated | unparsable |
# llm_error) the write must NOT fail closed: the Emperor ruled that the
# write is decided by DETERMINISTIC CODE LOGIC, auditable and
# distinguishable from an LLM acceptance.
#
# The fallback replaces ONLY the LLM's SEMANTIC judgement. Every
# structural check lives in the service and runs BEFORE the gate slot
# (and the ones inside ``_supersede`` run after it), so the service
# stays BYTE-UNCHANGED — the whole decision path is the TOOL layer.
#
# THE MARKER PAYLOAD (the per-write audit carrier). The ledger has NO
# columns for the decision path, the family, the route or the store, so
# the ``[heuristic-fallback]`` PREFIX payload carries them: the model
# alias, the rule that was applied, the reason the judge was
# unavailable, the FAMILY TAKEN FROM THE WRITE (the slug's own family
# key — NEVER a hard-coded one), the ROUTE the family maps to, whether
# that route FIRED, and the STORE the fact actually landed in ("pok" |
# "board" | "park"). The ledger row ALONE must distinguish a
# correctly-routed admission from a mis-routed one.
#
# THE CURATOR LEDGER QUERY (how a curator finds every fallback
# admission in the durable record — the ledger has NO model_alias /
# rule_applied / unavailable_reason columns and gains NONE):
#
#   SELECT project_id, candidate_slug, verdict, judge_explanation,
#          confidence, created_at
#     FROM pok_write_gate_ledger
#    WHERE judge_explanation LIKE '[heuristic-fallback]%'
#    ORDER BY created_at DESC;
#
# THE discriminator is the ``[heuristic-fallback]`` PREFIX on
# ``judge_explanation`` (together with ``rule_applied = "heuristic-
# fallback"``) — match those, not the NULL. ``confidence IS NULL`` is
# CORROBORATION ONLY: a judge payload that omits ``confidence`` also
# parses to None, so a NULL confidence alone is NOT proof of a
# heuristic admission.


#: The typed codes of the heuristic-fallback BYPASS guard. The bypass
#: is the deterministic path that decides a write the LLM judge could
#: not; these codes name WHAT IT DID WITH THE WRITE — and each one is
#: a refusal or a control signal that reaches the caller verbatim.
#:
#: * ``pok_gate_bypass_no_family`` — the slug carries NO family (no
#:   ``-NN-`` ordinal), so the fact's home is undetermined (T2).
#: * ``pok_gate_bypass_family_unmapped`` — the slug's family is not one
#:   of the gate's ROUTED families, so no route names its home (T3).
#: * ``pok_gate_bypass_route`` — the ROUTE FIRED: the control signal
#:   that hands the write to the TOOL, which lands it on the board (or
#:   in the park receipt). It is NOT a refusal — the write was routed,
#:   and it NEVER lands in POK.
#: * ``pok_gate_bypass_route_unsupported`` — the route names a
#:   destination with NO daemon-side landing path from this tool (the
#:   knowledge base / RAG), so the write is refused with the route, the
#:   destination and the instruction in the envelope.
POK_GATE_BYPASS_NO_FAMILY = "pok_gate_bypass_no_family"
POK_GATE_BYPASS_FAMILY_UNMAPPED = "pok_gate_bypass_family_unmapped"
POK_GATE_BYPASS_ROUTE = "pok_gate_bypass_route"
POK_GATE_BYPASS_ROUTE_UNSUPPORTED = "pok_gate_bypass_route_unsupported"

#: The refusal codes that mean "the bypass GUARD refused the write"
#: (as opposed to a structural refusal — a bad slug, a fenced body, a
#: missing reason — which the fallback never sees).
POK_GATE_BYPASS_REFUSAL_CODES: frozenset[str] = frozenset({
    POK_GATE_BYPASS_NO_FAMILY,
    POK_GATE_BYPASS_FAMILY_UNMAPPED,
    POK_GATE_BYPASS_ROUTE_UNSUPPORTED,
})


#: The five refusal codes raised by the fold-lossless guard. Centralised
#: here so a new code is added in ONE place (see A1).
_FOLD_REFUSAL_CODES: frozenset[str] = frozenset({
    "pok_fold_carries_required",
    "pok_fold_no_target",
    "pok_fold_carry_not_in_target",
    "pok_fold_fact_loss",
    "pok_fold_target_changed",
})

#: Codes among ``_FOLD_REFUSAL_CODES`` that do NOT already carry the
#: "gate is spent" suffix from the service layer — those get the
#: tool-layer suffix so the caller sees it EXACTLY ONCE.
_FOLD_SPENT_SUFFIX_CODES: frozenset[str] = _FOLD_REFUSAL_CODES - {
    "pok_fold_target_changed",
}

assert _FOLD_REFUSAL_CODES, "_FOLD_REFUSAL_CODES must be non-empty"
assert _FOLD_SPENT_SUFFIX_CODES, "_FOLD_SPENT_SUFFIX_CODES must be non-empty"
assert len(_FOLD_REFUSAL_CODES - _FOLD_SPENT_SUFFIX_CODES) == 1, (
    "the difference between _FOLD_REFUSAL_CODES and "
    "_FOLD_SPENT_SUFFIX_CODES must be exactly one element"
)

#: Suffix appended to the verdict row on a no-delta merge (the verify
#: stamp side effect must be visible in the ledger). The joiner in
#: ``_append_verdict_row`` adds the leading " - ".
_NO_DELTA_VERIFY_STAMP_SUFFIX = (
    "the target's verify_count was stamped by this merge "
    "(gate corroboration, amendments section 6)"
)


def _heuristic_fallback_marker(
    *,
    unavailable_reason: str,
    family: str | None,
    route: str | None,
    route_fired: bool,
    store: str,
) -> str:
    """The ``[heuristic-fallback]`` MARKER PAYLOAD (the audit carrier).

    It names the DECISION PATH (the deterministic fallback — never an
    LLM acceptance), the reason the judge was unavailable, the FAMILY
    TAKEN FROM THE WRITE, the ROUTE that family maps to, whether that
    route FIRED, and the STORE the fact actually landed in.

    The ledger row ALONE must distinguish a correctly-routed admission
    from a mis-routed one: ``store="pok"`` + ``route_fired=false`` is a
    POK admission, ``store="board"`` / ``store="park"`` +
    ``route_fired=true`` is a routed admission.
    """
    return (
        "[%s] unavailable_reason=%s; model_alias=heuristic; "
        "rule_applied=heuristic-fallback; family=%s; route=%s; "
        "route_fired=%s; store=%s; the LLM judge was unavailable — "
        "the write was decided by the deterministic admissibility checks; "
        "confidence is NULL by design"
        % (
            POK_GATE_HEURISTIC_FALLBACK_MARKER,
            unavailable_reason,
            family or "none",
            route or "none",
            "true" if route_fired else "false",
            store,
        )
    )


def build_heuristic_fallback_verdict(
    *,
    slug: str,
    body: str,
    reason: str,
    unavailable_reason: str,
    enforcement_on: bool,
) -> GateVerdict:
    """Build the PART C verdict for an UNJUDGEABLE write.

    THE BIAS — this function ADMITS when the write is ADMISSIBLE. The
    fallback is deliberately ONE-SIDED: an unavailable judge must never
    turn a legitimate write into a lost one, so the decision falls to
    the deterministic admissibility checks instead of dying. The bias is
    BOUNDED by the defensive re-verification below: the fallback never
    admits a write the mechanical fences would refuse.

    THE FAMILY IS TAKEN FROM THE WRITE — the slug's OWN family key
    (:func:`_slug_family_of`), NEVER a hard-coded one. The family
    decides WHERE the fact belongs, and a mis-routed fact is worse than
    a refused one:

    * a family on the DERIVED allow-list
      (:data:`POK_BYPASS_ADMISSIBLE_FAMILIES`) → the POK admission
      (the marker records ``family`` / ``route`` /
      ``route_fired=false`` / ``store="pok"``);
    * a family whose route is the board / the KV → the ROUTE FIRES:
      the write raises the typed control code
      ``pok_gate_bypass_route`` and the TOOL lands it there — it NEVER
      lands in POK;
    * a family whose route has NO daemon-side landing path (the
      knowledge base / RAG) → the typed refusal
      ``pok_gate_bypass_route_unsupported``;
    * a family that is NOT one of the gate's routed families → the
      typed refusal ``pok_gate_bypass_family_unmapped``;
    * NO family at all (a slug without the ``-NN-`` ordinal) → the
      typed refusal ``pok_gate_bypass_no_family``.

    SHADOW stays ADVISORY: it never refuses a write and never routes
    one — the write lands in POK and the audit records that honestly
    (``route_fired=false`` / ``store="pok"``).

    WHY IT IS SAFE — every structural check has ALREADY run before the
    gate slot: the scope predicate (default project / scope conflict),
    the slug shape + size, the domain / provenance / audience
    vocabulary, the trust-tier authority (``curated`` ⇒ curator), the
    content fence (R0), the escape-aware body budget, the exact-dup
    no-op echo, the dispute-laundering guard, the active-entry
    admission cap and the family bound. The checks that live INSIDE
    ``_supersede`` (a PINNED / CURATED target ⇒ curator) still run
    AFTER this verdict. What the LLM would have judged — the SEMANTIC
    question ("is this fact worth keeping, does it duplicate an
    existing one?") — is the ONE thing the fallback does not decide; it
    is recorded as unavailable instead of being guessed at.

    The re-verification RE-CHECKS the cheap structural facts (slug
    shape, slug size, content fence, reason presence) and raises the
    TYPED refusal when one of them fails — the fallback NEVER admits a
    broken write.

    PURE: it reads no store, writes no ledger row and mutates no global
    state. The caller owns the audit line and the counter.
    """
    if unavailable_reason not in POK_GATE_UNAVAILABLE_REASONS:
        raise POKError(
            "pok_gate_unavailable_reason_invalid",
            f"unavailable_reason {unavailable_reason!r} is not one of the "
            f"four D2 tokens {POK_GATE_UNAVAILABLE_REASONS!r}",
        )
    slug_value = (slug or "").strip()
    if not slug_value or not POK_SLUG_PATTERN.match(slug_value):
        raise POKError(
            "pok_slug_invalid",
            "slug must match [a-z0-9-]+ (kebab-case, lowercase)",
        )
    if len(slug_value) > POK_SLUG_MAX_CHARS:
        raise POKError(
            "pok_slug_oversize",
            f"slug is {len(slug_value)} chars — bound is "
            f"{POK_SLUG_MAX_CHARS} (POK_SLUG_MAX_CHARS)",
        )
    fence = fence_check((body or "").strip())
    if fence is not None:
        raise fence
    if not reason or not reason.strip():
        raise POKError(
            "pok_reason_required",
            "a reason (the operational claim) is required — state "
            "why this fact belongs in POK",
        )
    # The marker PREFIX encodes the facts the ledger has no columns
    # for: the model alias, the rule that was applied, the reason the
    # judge was unavailable, the FAMILY TAKEN FROM THE WRITE, the ROUTE
    # that family maps to, whether the route fired, and the STORE the
    # fact landed in. The confidence stays NULL — the judge had no
    # opinion, and a fabricated number would be a lie.
    family = _slug_family_of(slug_value)
    gate_id = str(uuid.uuid4())
    decision = bypass_decision(family, enforcement_on=enforcement_on)
    if decision["decision"] == "refuse":
        # The GUARD refused the write: NOTHING is written to POK and no
        # admission is recorded. The envelope carries the family, the
        # route, the destination and the instruction.
        raise POKError(
            decision["code"],
            decision["message"],
            family=family or "none",
            route=decision["route"],
            content_class=decision["content_class"],
            destination=decision["destination"],
            instruction=decision["instruction"],
        )
    if decision["decision"] == "route":
        # THE ROUTE FIRES: the gate NEVER writes — it signals the TOOL
        # with this typed control code, and the TOOL lands the fact on
        # the route's destination (the board / the KV) or in the park
        # receipt. NOTHING is written to POK.
        raise POKError(
            decision["code"],
            decision["message"],
            family=family or "none",
            route=decision["route"],
            content_class=decision["content_class"],
            destination=decision["destination"],
            instruction=decision["instruction"],
            categories=decision["categories"],
            unavailable_reason=unavailable_reason,
            gate_id=gate_id,
        )
    explanation = _heuristic_fallback_marker(
        unavailable_reason=unavailable_reason,
        family=family,
        route=decision["route"],
        route_fired=False,
        store="pok",
    )
    return GateVerdict(
        verdict="ACCEPT",
        family=family or "none",
        explanation=explanation,
        confidence=None,
        model_alias="heuristic",
        rule_applied="heuristic-fallback",
        unavailable_reason=unavailable_reason,
        # A FRESH id: the fallback is its own gate event, never a
        # replay of the judge's (absent) answer.
        gate_id=gate_id,
        # SHADOW stays advisory: the shadow posture never refuses a
        # write, and the fallback's verdict only RECORDS what the
        # deterministic checks would have decided.
        advisory=not enforcement_on,
    )


def record_heuristic_fallback_decision(
    *,
    project_id: str,
    slug: str,
    unavailable_reason: str,
    mode: str,
    family: str | None = None,
    route: str | None = None,
    route_fired: bool = False,
    store: str | None = None,
) -> int:
    """Audit ONE heuristic-fallback DECISION (gate time).

    The structured WARNING line is the operator-visible trace (the
    daemon log is what ``ens_system_log`` reads). It fires at the
    gate slot, even when a later guard (e.g. a pinned/curated
    supersede) refuses the write — so the decision is visible
    independently of whether the write committed.

    The ADDITIVE fields name WHAT the fallback did with the write: the
    FAMILY it took from the write, the ROUTE that family maps to,
    whether the route FIRED, and the STORE the fact landed in ("pok" |
    "board" | "park" | "none" — a refusal lands nowhere).

    The COUNTER is NOT incremented here: the increment moved to
    COMMIT (in ``pok_upsert``, after the write actually succeeds),
    keyed by the same ``unavailable_reason``. A refused write leaves
    the counter UNMOVED while this decision line still appears.
    """
    if unavailable_reason not in POK_GATE_UNAVAILABLE_REASONS:
        raise POKError(
            "pok_gate_unavailable_reason_invalid",
            f"unavailable_reason {unavailable_reason!r} is not one of the "
            f"four D2 tokens {POK_GATE_UNAVAILABLE_REASONS!r}",
        )
    logger.warning(
        "[pok_gate] heuristic-fallback decision: unavailable_reason=%s "
        "project=%s slug=%s mode=%s family=%s route=%s route_fired=%s "
        "store=%s",
        unavailable_reason,
        project_id,
        slug,
        mode,
        family or "none",
        route or "none",
        "true" if route_fired else "false",
        store or "none",
    )
    # Return the (unchanged) counter value for this reason — the
    # increment happens at commit time.
    return HEURISTIC_FALLBACK_COUNTER.get(unavailable_reason, 0)




def increment_heuristic_fallback_counter(unavailable_reason: str) -> int:
    """Increment the process-local fallback counter at COMMIT time.

    Called by ``pok_upsert`` only after the write actually succeeded,
    keyed by the same ``unavailable_reason`` the fallback recorded at
    the gate slot. A refused write (e.g. a pinned/curated supersede
    refused after the fallback decided) never reaches this call, so
    the counter stays UNMOVED while the decision line still appears.
    """
    if unavailable_reason not in POK_GATE_UNAVAILABLE_REASONS:
        raise POKError(
            "pok_gate_unavailable_reason_invalid",
            f"unavailable_reason {unavailable_reason!r} is not one of the "
            f"four D2 tokens {POK_GATE_UNAVAILABLE_REASONS!r}",
        )
    count = HEURISTIC_FALLBACK_COUNTER.get(unavailable_reason, 0) + 1
    HEURISTIC_FALLBACK_COUNTER[unavailable_reason] = count
    return count


def heuristic_fallback_counts() -> dict[str, int]:
    """A COPY of the process-local fallback counter (metrics / tests)."""
    return dict(HEURISTIC_FALLBACK_COUNTER)


# ── the refusal ROUTE TABLE (pok-write-gate Phase 9, T9.2/T9.3) ───────────
#
# The per-lane refusal TRANSITION MAP: what class of content a refusal
# names, WHERE that content belongs instead, and the tool CATEGORY
# that provides the destination (the grant-check inputs). Every
# rejection carries its route, so the caller is never left with a
# refusal and no home (R5: "a rejection with no home is itself a
# defect").
#
# The map is the guideline's per-class routing table (its §4 table)
# expressed in the gate's own vocabulary: knowledge → RAG, operational
# → POK, episode → the board / the KV.
#
# THREE classes, not four (the functional-gate I1 fix, 2026-11-24):
# the doctrine's fourth routing class — governance (a curated project
# contract → the critical notes / the board) — is a ROUTING home in
# the guideline's doctrine, NOT a gate-rejection class. The gate's
# CLOSED five-family vocabulary (boundary / reason / durability /
# redundancy / scope) produces knowledge / operational / episode only
# (the measured family map), and every reassignment of an existing
# family onto governance would break that family's own proven route
# (boundary → knowledge IS the Emperor's canonical RAG trace). A class
# the gate can never emit was dead code in the product route table —
# dropped, and the reachability pin (every CONTENT_CLASS_ROUTES class
# is produced by ≥1 family via route_for_family()) now guards the
# invariant.
CONTENT_CLASS_ROUTES: dict[str, dict[str, Any]] = {
    "knowledge": {
        "route": "rag",
        "destination": "the knowledge base (RAG)",
        "categories": ("rag",),
        "instruction": (
            "capture it with the knowledge-base tool (rag_insert_text) — "
            "POK holds this project's operating how-to, not general "
            "knowledge"
        ),
    },
    "operational": {
        "route": "pok",
        "destination": "POK (this project)",
        "categories": ("pok",),
        "instruction": (
            "state the operational invariant the fact protects, then write "
            "it again"
        ),
    },
    "episode": {
        "route": "board_or_kv",
        # BOTH routed homes per the guideline §4 (pok-store-tooling FIX 2):
        # snapshot / release-inventory state → the RELEASE MACHINERY (the
        # tree cannot lie about itself); episode / lane state → the board
        # (a human-facing ledger) or the shared KV.
        "destination": (
            "the release machinery (release dirs, tags, releases/state.json) "
            "for snapshot/release-inventory state, or the board (a "
            "human-facing ledger) / the shared KV for episode/lane state"
        ),
        "categories": ("board", "shared_meta_kv"),
        "instruction": (
            "a snapshot, an inventory or an episode does not belong in a "
            "durable store — release/staging inventory and 'current "
            "version' claims go to the release machinery (release dirs, "
            "tags, releases/state.json), episode/lane state goes to the "
            "board (or the shared KV), and only the invariant stays here"
        ),
    },
}

#: The per-FAMILY map: which content class the family's rejection
#: names. The route + the destination + the grant categories come from
#: :data:`CONTENT_CLASS_ROUTES`.
REFUSAL_FAMILY_CLASSES: dict[str, str] = {
    "boundary": "knowledge",
    "reason": "operational",
    "durability": "episode",
    "redundancy": "operational",
    "scope": "operational",
}

#: The family-specific instruction (the route's own instruction is the
#: class-level default).
_REFUSAL_FAMILY_INSTRUCTIONS: dict[str, str] = {
    "reason": (
        "rewrite the reason so it names the operational invariant the fact "
        "protects, then write it again"
    ),
    "redundancy": (
        "supersede the named ACTIVE row with the better body instead of "
        "adding a second row for one fact"
    ),
    "scope": "write it to the project it belongs to, not to this one",
}


def route_for_family(family: str | None) -> dict[str, Any]:
    """The route a refusal family names (T9.2/T9.3).

    The route is the CONTENT CLASS's route (the transition map) plus
    the family's own instruction. A family outside the closed set
    falls back to the operational route — the envelope is never empty.
    """
    content_class = REFUSAL_FAMILY_CLASSES.get(family or "", "operational")
    base = CONTENT_CLASS_ROUTES[content_class]
    return {
        "content_class": content_class,
        "route": base["route"],
        "destination": base["destination"],
        "categories": base["categories"],
        "instruction": _REFUSAL_FAMILY_INSTRUCTIONS.get(
            family or "", base["instruction"]
        ),
    }


#: THE BYPASS ALLOW-LIST — the families whose CONTENT CLASS routes back
#: to POK. DERIVED from the route table (never hand-typed), so a change
#: to the table moves the allow-list with it: a family whose class
#: routes to the board / the KV is NOT admissible into POK under the
#: heuristic-fallback bypass — its route fires instead.
POK_BYPASS_ADMISSIBLE_FAMILIES: frozenset[str] = frozenset(
    family
    for family, content_class in REFUSAL_FAMILY_CLASSES.items()
    if CONTENT_CLASS_ROUTES[content_class]["route"] == "pok"
)

#: The store tokens the marker payload records — WHERE a fact landed.
POK_STORE_POK = "pok"
POK_STORE_BOARD = "board"
POK_STORE_PARK = "park"
POK_STORE_NONE = "none"


def bypass_decision(family: str | None, *, enforcement_on: bool) -> dict[str, Any]:
    """The BYPASS decision for ONE slug family (the guard).

    THE FAMILY IS TAKEN FROM THE WRITE — the slug's own family key. The
    decision is one of:

    * ``"admit"`` — the family is on the DERIVED allow-list
      (:data:`POK_BYPASS_ADMISSIBLE_FAMILIES`): the fact is an
      operating invariant and belongs in POK;
    * ``"route"`` — the family's class routes to the board / the KV
      (an episode, not an invariant): the ROUTE FIRES and the fact
      NEVER lands in POK;
    * ``"refuse"`` — the family is unmapped (no route names its home),
      the slug carries no family at all, or the route names a
      destination with no daemon-side landing path (the knowledge base
      / RAG).

    SHADOW is ADVISORY: it never refuses and never routes — the write
    lands in POK and the audit records that honestly.

    PURE: it reads no store and mutates no global state.
    """
    content_class = REFUSAL_FAMILY_CLASSES.get(family or "")
    if content_class is None:
        # An UNMAPPED family has no class and no route of its own. In
        # SHADOW the write still lands in POK (the audit says so); in
        # ENFORCE it is refused (a mis-routed fact is worse than a
        # refused one).
        base = CONTENT_CLASS_ROUTES["operational"]
        common: dict[str, Any] = {
            "family": family,
            "content_class": None,
            "route": None,  # F7: unmapped family has no route of its own
            "destination": None,
            "instruction": (
                "name the fact's family in the slug (<family>-NN-<tail>) "
                "using one of the routed families (%s), then write it "
                "again" % ", ".join(sorted(REFUSAL_FAMILY_CLASSES))
            ),
            "categories": (),
        }
    else:
        base = CONTENT_CLASS_ROUTES[content_class]
        common = {
            "family": family,
            "content_class": content_class,
            "route": base["route"],
            "destination": base["destination"],
            "instruction": _REFUSAL_FAMILY_INSTRUCTIONS.get(
                family or "", base["instruction"]
            ),
            "categories": base["categories"],
        }
    if not enforcement_on:
        # SHADOW: ADVISORY — the write proceeds into POK.
        return {**common, "decision": "admit", "code": None, "message": None}
    if family is None:
        return {
            **common,
            # NO route names this write's home — the envelope says so
            # instead of naming the operational route it never got.
            "route": None,
            "destination": None,
            "decision": "refuse",
            "code": POK_GATE_BYPASS_NO_FAMILY,
            "message": (
                "the write gate's deterministic fallback cannot route this "
                "fact: the slug carries NO family (no '-NN-' ordinal), so "
                "the fact's home is undetermined — rename the slug to a "
                "family-ordered slug (<family>-NN-<tail>) and write it "
                "again; nothing was written"
            ),
        }
    if content_class is None:
        return {
            **common,
            # NO route names this write's home (the family is unmapped).
            "route": None,
            "destination": None,
            "decision": "refuse",
            "code": POK_GATE_BYPASS_FAMILY_UNMAPPED,
            "message": (
                "the write gate's deterministic fallback cannot route this "
                "fact: the slug's family %r is not one of the gate's routed "
                "families (%s) — rename the slug to a routed family or state "
                "the invariant under one of them; nothing was written"
                % (family, ", ".join(sorted(REFUSAL_FAMILY_CLASSES)))
            ),
        }
    route_name = common["route"]
    if route_name == "pok":
        return {**common, "decision": "admit", "code": None, "message": None}
    if route_name == "board_or_kv":
        return {
            **common,
            "decision": "route",
            "code": POK_GATE_BYPASS_ROUTE,
            "message": (
                "the write gate's deterministic fallback ROUTED this fact to "
                "%s (an episode, not an operating invariant) — it is NOT "
                "admitted to POK" % common["destination"]
            ),
        }
    # "rag" — the knowledge base has NO daemon-side landing path from
    # this tool, so the write is refused with the route named.
    return {
        **common,
        "decision": "refuse",
        "code": POK_GATE_BYPASS_ROUTE_UNSUPPORTED,
        "message": (
            "the write gate's deterministic fallback routed this fact to %s, "
            "which has no daemon-side landing path from this tool — %s; "
            "nothing was written to POK"
            % (common["destination"], common["instruction"])
        ),
    }


def _routed_board_body(
    body: str,
    reason: str,
    *,
    family: str,
    route: str,
    unavailable_reason: str,
) -> str:
    """The board body of a ROUTED fact (the content + its provenance).

    The board item carries the fact, the caller's operational claim and
    a one-line provenance stamp — a human reading the board must be
    able to see that this item was ROUTED by the write gate (not
    written by an agent directly).
    """
    return (
        "%s\n\n%s\n\n(routed by the POK write gate: family=%s, route=%s, "
        "the LLM judge was unavailable: %s)"
        % (body or "", reason or "", family or "none", route or "none",
           unavailable_reason or "unknown")
    )


def _agent_tool_grants(agent_id: str) -> list[str] | None:
    """The agent's ``tools.allow`` list — ``None`` means UNRESTRICTED.

    The registry pattern (ALL meta lookups use ``get_version`` with a
    ``get_resolved`` fallback). An empty/absent allow list means the
    agent inherits the whole universe (the F1b semantics), so it
    resolves to ``None`` here — "everything is reachable".
    """
    if not agent_id:
        return None
    try:
        from ..registry import get_registry  # noqa: PLC0415 — cycle-neutral

        registry = get_registry()
        meta = registry.get_version(agent_id) or registry.get_resolved(agent_id)
        if meta is None:
            return None
        tools = getattr(meta, "tools", None)
        allow = getattr(tools, "allow", None) if tools is not None else None
        if not allow:
            return None
        return [str(entry) for entry in allow]
    except Exception as exc:  # noqa: BLE001 — a degraded read ⇒ unrestricted
        logger.warning(
            "[POK] grant read failed for %r (%s) — the destination check "
            "falls back to 'available'",
            agent_id,
            type(exc).__name__,
        )
        return None


def destination_available(agent_id: str, categories: Any) -> bool:
    """Is the named destination REACHABLE by this agent? (T9.3)

    The board category is PRIVILEGED and opt-in-only: a ``shared_meta_kv``
    grant (or an unrestricted/empty allow list) must NEVER authorize a
    BOARD write. When ``"board"`` is among the requested categories the
    check requires BOTH an explicit ``"board"`` entry in the agent's
    ``tools.allow`` list AND board authority (``_is_board_authorized``).
    """
    if not categories:
        return True
    wanted = [str(c) for c in categories]
    if "board" in wanted:
        # Function-local import per the fence (do not re-implement the
        # agent set).
        from .board_tools import _is_board_authorized

        allow = _agent_tool_grants(agent_id)
        # The empty-allow inherit universe (None) must NOT auto-grant
        # the board — explicit ``board`` grant is the only path.
        if allow is None:
            return False
        if "board" not in allow:
            return False
        return _is_board_authorized(agent_id)
    allow = _agent_tool_grants(agent_id)
    if allow is None:
        return True
    return any(category in allow for category in wanted)

# ── the near-soft-max TIGHTENING read (pok-write-gate Phase 10, T10.6) ────


def _tightening_payload(
    engine: Any, project_id: str, *, enabled: bool
) -> dict[str, Any] | None:
    """Read the tightening decision for ONE write (T10.6).

    The soft max is read at WRITE TIME by one unique-index SELECT
    (the I1 placement) — NEVER memoised in-process (a memo would
    serve a stale ceiling to the admission path). The active count
    comes from the same store the upsert already reads.

    ``enabled=False`` (the ``pok_gate.softmax_tightening`` switch is
    OFF — the build default) short-circuits: no read, no tightening.
    """
    if not enabled or engine is None:
        return None
    try:
        from ..services.pok_librarian import (  # noqa: PLC0415 — cycle-neutral
            read_soft_max,
            tightening_decision,
        )

        state = read_soft_max(engine, project_id)
        if state is None:
            return None
        active_count = POKRepository(engine).count_active(project_id)
        return tightening_decision(
            active_count=active_count, soft_max=state.value
        ).to_payload()
    except Exception as exc:  # noqa: BLE001 — a degraded read ⇒ no tightening
        logger.warning(
            "[POK] tightening read failed for project %s (%s) — the write "
            "is not tightened",
            project_id,
            type(exc).__name__,
        )
        return None


# ── the PARKING seam (pok-write-gate Phase 9, T9.4) ───────────────────────#
# ZERO SILENT DROPS: at enforcement a refused write whose destination
# the caller cannot reach would vanish. The parking seam RETAINS it:
# a ledger receipt with the ``park:`` gate-id prefix carries the
# content + the reason, so the fact is never lost and the curator can
# route it later. The seam is P1-READY (the surface exists and is
# exercised); the ENFORCEMENT flip is the Emperor's ceremony.
PARKING_GATE_ID_PREFIX = "park:"
PARKING_BODY_LIMIT = 900


def parking_id(project_id: str, slug: str, body: str, reason: str) -> str:
    """The stable id of a parked write (idempotent per content)."""
    import hashlib

    digest = hashlib.sha256(
        f"{project_id}\x00{slug}\x00{body}\x00{reason}".encode("utf-8")
    ).hexdigest()
    return f"{PARKING_GATE_ID_PREFIX}{digest[:24]}"


def park_rejected_write(
    engine: Any,
    *,
    project_id: str,
    slug: str,
    body: str,
    reason: str,
    family: str | None,
    route: Mapping[str, Any],
    agent_id: str,
    routed: bool = False,
) -> str | None:
    """PARK a write whose destination is unreachable (T9.4).

    Appends the parking receipt to the ledger (the only mutator on
    that surface). Idempotent: the ``park:`` id is derived from the
    content, and the DB-level gate-chain unique index makes a replay
    a no-op (the duplicate error is swallowed — the receipt is
    already there).

    ``routed=True`` is the ADDITIVE opt-in for the heuristic-fallback
    ROUTE: the write was not REFUSED, it was ROUTED (to the board /
    the KV) and the route's destination was unreachable — so the
    receipt says so instead of mislabelling a routed admission as a
    rejection. The VERDICT token stays ``REJECT``: the fact was NOT
    admitted to POK. This is the SAME parking path, never a parallel
    one.

    Returns the parking id, or ``None`` when the receipt could not be
    written (the envelope then says the write was NOT retained — the
    caller must be told the truth).
    """
    if engine is None:
        return None
    pid = parking_id(project_id, slug, body, reason)
    excerpt = (body or "")[:PARKING_BODY_LIMIT]
    if routed:
        explanation = (
            "ROUTED + PARKED — the write gate ROUTED this fact (family=%s) "
            "to %s, but that destination is not available to this agent, so "
            "the content is retained here instead of being dropped: %s"
            % (family or "unknown", route.get("destination", "unknown"), excerpt)
        )
    else:
        explanation = (
            "PARKED — the write gate refused this fact (family=%s) and its "
            "destination (%s) is not available to this agent, so the content "
            "is retained here instead of being dropped: %s"
            % (family or "unknown", route.get("destination", "unknown"), excerpt)
        )
    try:
        POKRepository(engine).append_ledger(
            POKWriteGateLedger(
                project_id=project_id,
                gate_id=pid,
                phase="ADMISSION",
                candidate_slug=slug,
                verdict="REJECT",
                reason=(reason or "")[:200] or None,
                judge_explanation=explanation,
                basis="gate-rejection",
                executed=False,
                agent_id=agent_id or "unknown",
            )
        )
        return pid
    except Exception as exc:  # noqa: BLE001 — best-effort, never raises
        if "UQ_POK_LEDGER_GATE_CHAIN" in str(exc).upper() or "GATE_ID" in str(exc).upper():
            # Already parked (the content is retained) — idempotent.
            return pid
        logger.warning(
            "[POK] parking receipt failed for %r (%s) — the refused write "
            "is NOT retained",
            slug,
            type(exc).__name__,
        )
        return None


def active_rows_for_digest(engine: Any, project_id: str) -> list[ActiveRow]:
    """The project's ACTIVE rows, projected for the judge digest.

    The judge NEVER sees a live store — it sees this bounded
    projection (T7.9).
    """
    if engine is None:
        return []
    try:
        rows = POKRepository(engine).list_entries(project_id, statuses=("active",))
    except Exception as exc:  # noqa: BLE001 — a degraded digest ⇒ empty
        logger.warning(
            "[POK] digest read failed (%s) — the judge sees an empty digest",
            type(exc).__name__,
        )
        return []
    return [
        ActiveRow(
            slug=row.slug,
            body=row.body,
            family=_slug_family_of(row.slug),
            pinned=bool(row.pinned),
            source_tier=row.source_tier or "agent",
            verify_count=int(row.verify_count or 0),
            last_verified=row.last_verified,
        )
        for row in rows
    ]


def merge_policy_override(engine: Any = None) -> str:
    """The F2 merge-policy dial — the EFFECTIVE policy (Wave-2 code
    review W-1, fixed in the Phase-12 addendum round).

    The dial lives on the same DB-backed switch family as the
    enforcement switches (``pok_gate.merge_policy``); the row is read
    PER CALL through the settings-read seam the sibling switches use
    (``SettingsService.get_overrides()`` — a fresh session each call,
    NEVER cached across a settings write), so a P1 ceremony write is
    visible to the very next call.

    Fail-safe direction (the same posture as ``read_gate_switches``):
    an absent row, a missing engine, an invalid value or a degraded
    read all resolve to the DEFAULT (``ASK_WITH_PROPOSAL``) — the
    caller-confirmation direction. The value is validated against
    :data:`MERGE_POLICIES` before use.
    """
    from ..services.settings_service import (  # noqa: PLC0415
        MANAGED_KEYS,
        SettingsService,
    )

    spec = MANAGED_KEYS.get(POK_GATE_MERGE_POLICY_KEY)
    default = spec.default if spec is not None else DEFAULT_MERGE_POLICY
    if engine is None:
        return default
    try:
        overrides = SettingsService(engine=engine).get_overrides()
    except Exception as exc:  # noqa: BLE001 — degraded read ⇒ default
        logger.warning(
            "[POK] merge-policy dial read failed (%s) — the policy "
            "stays at the default %s (fail-safe: caller confirmation)",
            type(exc).__name__,
            default,
        )
        return default
    value = overrides.get(POK_GATE_MERGE_POLICY_KEY)
    if value in MERGE_POLICIES:
        return value
    return default


def _resolve_active_row(engine: Any, project_id: str, slug: str) -> Any:
    """The ACTIVE row that owns a slug (``None`` when there is none)."""
    if engine is None or not slug:
        return None
    try:
        return POKRepository(engine).resolve_slug_row(
            project_id, slug, scope="active"
        )
    except Exception:  # noqa: BLE001 — defensive
        return None


def _stamp_target_verification(
    engine: Any, project_id: str, slug: str
) -> bool:
    """Stamp the merge TARGET's verification (the no-delta merge).

    This is the FIRST REAL WRITER of ``verify_count`` (design-
    amendments-v2 §6 / §9 "close the loop"): the gate's own activity
    stamps the metric the librarian's next pass reads. The target row
    is the one that carries the fact — the stamp says "this row was
    re-verified by the gate".
    """
    row = _resolve_active_row(engine, project_id, slug)
    if row is None:
        return False
    try:
        return POKRepository(engine).record_verification(row.id)
    except Exception as exc:  # noqa: BLE001 — best-effort stamp
        logger.warning(
            "[POK] verify stamp on %r failed (%s) — the merge verdict "
            "is unaffected",
            slug,
            type(exc).__name__,
        )
        return False


def _gate_envelope(verdict: Any) -> dict:
    """The tool-result envelope's ``gate`` block (technical-analysis
    "Audit Trail": verdict + family + explanation + alternative +
    model_alias + latency_ms + cache_hit)."""
    if verdict is None:
        return {}
    return {
        "verdict": getattr(verdict, "verdict", None),
        "family": getattr(verdict, "family", None),
        "explanation": getattr(verdict, "explanation", None),
        "alternative": getattr(verdict, "alternative", None),
        "model_alias": getattr(verdict, "model_alias", None),
        "latency_ms": getattr(verdict, "latency_ms", None),
        "cache_hit": getattr(verdict, "cache_hit", None),
        "gate_id": getattr(verdict, "gate_id", None),
    }


def _llm_config(manager: Any) -> dict[str, Any]:
    """The raw LLM connection config for the judge call.

    The gate sends a PURPOSE-BOUND ALIAS (never ``config.llm.model``
    and never ``config.llm.model_quick`` — the latter is silently
    rewritten to the global model by ``set_title_model_fallback``);
    the proxy resolves the alias.
    """
    config = getattr(manager, "config", None)
    llm = getattr(config, "llm", None)
    if llm is None:
        return {}
    return {
        "base_url": getattr(llm, "base_url", None),
        "base_url_backup": getattr(llm, "base_url_backup", None),
        "api_key": getattr(llm, "api_key", None),
    }


def _slug_family_of(slug: str) -> str | None:
    """The family of a slug (the store's own rule, mirrored locally)."""
    from ..repositories.pok.models import pok_family_key  # noqa: PLC0415

    try:
        return pok_family_key(slug)
    except Exception:  # noqa: BLE001 — defensive
        return None


def _record_standing_defects_best_effort(engine: Any, project_id: str) -> bool:
    """Record the standing-defect RESIDUAL rows on the gate path.

    The Q-2 ruling: NO boot-time seed, no live-write path without
    sanction — the residual rows (the dispositions of the two
    standing defects of the write-gate subsystem) are written by the
    GATE PATH, the first time the gate judges for a project. The
    write is idempotent per defect (the ledger rows are keyed by
    their defect) and it NEVER changes the write verdict.
    """
    if engine is None:
        return False
    try:
        POKRepository(engine).record_standing_defects(project_id)
        return True
    except Exception as exc:  # noqa: BLE001 — best-effort by contract
        logger.warning(
            "[POK] standing-defect residual write failed for project %s "
            "(%s) — the write verdict is unchanged",
            project_id,
            type(exc).__name__,
        )
        return False


def append_ledger_row_best_effort(engine: Any, row: POKWriteGateLedger) -> bool:
    """Append a ledger row, NEVER raising (best-effort audit).

    A VERDICT row is advisory telemetry: an append failure must NEVER
    change the write verdict (design-amendments-v2 §13.10 — "VERDICT
    rows are post-commit best-effort never-raise"). The failure is
    logged at WARNING with the exception TYPE only.
    """
    if engine is None:
        return False
    try:
        POKRepository(engine).append_ledger(row)
        return True
    except Exception as exc:  # noqa: BLE001 — best-effort by contract
        logger.warning(
            "[POK] ledger append failed (%s) — the audit row was lost, "
            "the write verdict is unchanged",
            type(exc).__name__,
        )
        return False


def create_pok_tools(
    manager: Any,
    *,
    current_instance_id: str = "",
    agent_id: str = "",
) -> list[Any]:
    """Build the three POK tools for one instance/agent.

    ``agent_id`` is the FACTORY-CAPTURED attribution + the in-body
    role gate's input (``create_instance_tools(..., agent_id=...)``
    parameter — never a caller-supplied key at call time).
    """
    engine = getattr(manager, "_engine", None)
    instance_repository = getattr(manager, "_instance_repository", None)
    # records-capacity: the EFFECTIVE POK active cap (the boot-applied
    # managed setting ``limits.pok_active_cap_per_project``), resolved
    # ONCE at factory time and carried into every POKService this
    # factory builds + the docstring substitution. A missing config
    # (test/stub managers) falls back to the module constant read HERE,
    # inside the factory body — never a def-time default, so the
    # fallback still follows a monkeypatched module global.
    _config = getattr(manager, "config", None)
    _limits_cfg = getattr(_config, "limits", None)
    active_cap = getattr(_limits_cfg, "pok_active_cap_per_project", None)
    if active_cap is None:
        active_cap = POK_ACTIVE_CAP_PER_PROJECT
    active_cap = int(active_cap)
    # The FAMILY bound rides the same rule (pok-store-tooling): resolved
    # ONCE here from ``limits.pok_family_max`` and carried into every
    # POKService this factory builds; a missing config falls back to the
    # module constant read INSIDE this factory body (never a def-time
    # default, so it still follows a monkeypatched module global).
    family_max = getattr(_limits_cfg, "pok_family_max", None)
    if family_max is None:
        family_max = POK_FAMILY_MAX
    family_max = int(family_max)
    # Captured agent id (factory param first — the proven in-body
    # pattern; the instance row's agent_id is the fallback so a
    # test/spawn path that omitted the param still attributes
    # honestly).
    captured_agent_id = agent_id or ""
    if not captured_agent_id and instance_repository is not None and current_instance_id:
        try:
            row = instance_repository.get(current_instance_id)
            captured_agent_id = getattr(row, "agent_id", "") or ""
        except Exception:  # noqa: BLE001 — defensive
            captured_agent_id = ""

    def _service() -> POKService | None:
        if engine is None:
            return None
        return POKService(engine, active_cap=active_cap, family_max=family_max)

    def _scope(
        explicit_project_id: str | None = None,
        tool_name: str = "",
    ) -> tuple[str | None, str | None, dict | None]:
        """(project_id, project_name, refusal-dict-or-None).

        Implements the explicit-scope resolution order (pok-explicit-scope):
        the implicit path is byte-identical to the pre-existing behaviour;
        an explicit target is verified against the project repository.

        ``tool_name`` is the CALLING TOOL's name — passed EXPLICITLY by
        every one of the five tools, never derived from the call stack: a
        wrapper refactor must not silently degrade the audit label. An
        empty name renders ``tool=unknown`` (loudly unnamed) rather than
        stamping another tool's name.
        """
        implicit_id = _resolve_project_id(instance_repository, current_instance_id)
        implicit_name = _project_name(manager, implicit_id) if implicit_id else None
        implicit_usable = bool(implicit_id) and not is_default_project(
            implicit_id, implicit_name
        )

        # 2. NO explicit value -> current behaviour verbatim.
        if explicit_project_id is None or (
            isinstance(explicit_project_id, str)
            and not explicit_project_id.strip()
        ):
            if not implicit_id:
                return None, None, _err(
                    "pok_no_project",
                    "this instance is not linked to a project — "
                    "project_operating_knowledge is project-scoped",
                )
            name = implicit_name
            if is_default_project(implicit_id, name):
                return None, name, _err(
                    "pok_default_project",
                    "project_operating_knowledge is scoped to non-default "
                    "projects — the system-default project accepts no POK "
                    "calls (AC10)",
                )
            return implicit_id, name, None

        explicit = explicit_project_id.strip()

        # 3a. system-default id / name -> pok_default_project (+detail).
        if explicit == constants.SYSTEM_DEFAULT_PROJECT_ID or explicit == (
            constants.SYSTEM_DEFAULT_PROJECT_NAME
        ):
            return None, None, _err(
                "pok_default_project",
                "project_operating_knowledge is scoped to non-default "
                "projects — the system-default project accepts no POK "
                "calls (AC10)",
                project_id=explicit,
            )

        # 3b. resolve via the project repository.
        project_repo = getattr(manager, "_project_repository", None)
        if project_repo is None or not hasattr(project_repo, "get"):
            return None, None, _err(
                "pok_project_lookup_unavailable",
                "the project repository is unavailable — the explicit "
                "target cannot be verified; refusing rather than scoping "
                "blind",
            )
        try:
            project = project_repo.get(explicit)
        except Exception:  # noqa: BLE001 — degraded read REFUSES, never scopes blind
            return None, None, _err(
                "pok_project_lookup_unavailable",
                "the project repository is unavailable — the explicit "
                "target cannot be verified; refusing rather than scoping "
                "blind",
            )
        if project is None:
            return None, None, _err(
                "pok_project_not_found",
                f"no project with id {explicit} — the explicit target "
                "must be an existing, non-default project",
            )

        # 3c. default by name.
        name = getattr(project, "name", None)
        if is_default_project(explicit, name):
            return None, None, _err(
                "pok_default_project",
                "project_operating_knowledge is scoped to non-default "
                "projects — the system-default project accepts no POK "
                "calls (AC10)",
            )

        # 3d. scope conflict.
        if implicit_usable and explicit != implicit_id:
            return None, None, _err(
                "pok_scope_conflict",
                "this instance is linked to another project; the POK "
                "scope of a project-linked instance is its own project — "
                "dispatch a lane on the target project instead",
            )

        # 3e. honour the explicit target.
        # AUDIT line.
        caller_name = tool_name or "unknown"
        level = (
            logging.INFO
            if caller_name
            in {"pok_upsert", "pok_curate", "pok_gate_answer", "pok_reslug"}
            else logging.DEBUG
        )
        logger.log(
            level,
            "[POK] scope=explicit tool=%s project_id=%s "
            "caller_instance=%s caller_project=%s by=%s",
            caller_name,
            explicit,
            current_instance_id,
            implicit_id,
            captured_agent_id or "unknown",
        )
        return explicit, name, None

    # ── the write gate closures (Phase 7/8) ───────────────────────────────

    def _build_gate_fn(
        *,
        manager: Any,
        engine: Any,
        project_id: str,
        project_name: str | None,
        enforcement_on: bool,
        gate_state: dict[str, Any],
        tightening_on: bool = False,
    ) -> Any:
        """Build the gate callable the SERVICE calls at its gate slot.

        The gate NEVER writes — it returns a typed verdict and the TOOL
        executes (design-amendments-v2 §8, authority split, BINDING).

        SHADOW is the default (both sibling switches are OFF at build):
        the verdict is ADVISORY — it is logged and it refuses no write.
        An unavailable judge (PART C) is decided by the DETERMINISTIC
        fallback in BOTH modes: the write proceeds and the decision is
        audited as a heuristic-fallback admission — never as an LLM
        acceptance.

        THE TIGHTENING (T10.6): when the ``pok_gate.softmax_tightening``
        switch is ON and the store has reached its soft max, the gate
        is told to tighten (more ASK rounds, MERGE preferred over a
        new row). The soft max is read at WRITE TIME by one
        unique-index SELECT (the I1 placement) — NEVER memoised.
        """

        def _gate_fn(**kwargs: Any) -> GateVerdict | None:
            try:
                verdict = judge_pok_write(
                    project_id=kwargs.get("project_id") or project_id,
                    project_name=project_name,
                    slug=kwargs.get("slug") or "",
                    body=kwargs.get("body") or "",
                    reason=kwargs.get("reason") or "",
                    rows=active_rows_for_digest(engine, project_id),
                    llm_config=_llm_config(manager),
                    merge_policy=DEFAULT_MERGE_POLICY,
                    cache=_GATE_CACHE,
                    is_production=is_prod_lane(),
                    shadow=not enforcement_on,
                    tightening=_tightening_payload(
                        engine, project_id, enabled=tightening_on
                    ),
                )
            except POKGateUnavailable as exc:
                # ── PART C: the DETERMINISTIC fallback ─────────────────
                # The Emperor's ruling: an unavailable judge (timeout |
                # truncated | unparsable | llm_error) must NOT fail the
                # write closed. The write is decided by CODE — the
                # deterministic admissibility checks that already ran
                # BEFORE this slot — and the decision is AUDITED as a
                # heuristic-fallback admission, distinguishable from an
                # LLM acceptance by the ``[heuristic-fallback]`` marker
                # on the ledger rows and by the success envelope.
                #
                # This REPLACES the D2 fail-closed ``raise`` (enforce)
                # and the verdict=None gap row (shadow). In SHADOW the
                # write already proceeded; what changes is that the
                # ledger now records WHAT the deterministic checks
                # would have decided, instead of a null-verdict gap row.
                #
                # THE FAMILY IS TAKEN FROM THE WRITE (the slug's own
                # family key). The BYPASS GUARD then decides WHERE the
                # fact belongs: the allow-listed families are admitted
                # into POK, the board/KV families are ROUTED (the fact
                # NEVER lands in POK — the TOOL lands it), and an
                # unmapped / family-less slug is REFUSED with a typed
                # code. A mis-routed fact is worse than a refused one.
                gate_state["unavailable"] = exc.reason
                slug_value = kwargs.get("slug") or ""
                family = _slug_family_of(slug_value)
                decision = bypass_decision(family, enforcement_on=enforcement_on)
                try:
                    fallback_verdict = build_heuristic_fallback_verdict(
                        slug=slug_value,
                        body=kwargs.get("body") or "",
                        reason=kwargs.get("reason") or "",
                        unavailable_reason=exc.reason,
                        enforcement_on=enforcement_on,
                    )
                except POKError as refusal:
                    if refusal.code == POK_GATE_BYPASS_ROUTE:
                        # THE ROUTE FIRES: the gate NEVER writes — it
                        # signals the TOOL, which lands the fact on the
                        # route's destination (or in the park receipt)
                        # and records the FINAL marker payload. The
                        # decision line rides that execution.
                        raise
                    if refusal.code in POK_GATE_BYPASS_REFUSAL_CODES:
                        # A GUARD refusal: the decision is AUDITED
                        # before it refuses (nothing was written).
                        record_heuristic_fallback_decision(
                            project_id=project_id,
                            slug=slug_value,
                            unavailable_reason=exc.reason,
                            mode="enforce" if enforcement_on else "shadow",
                            family=family or "none",
                            route=refusal.details.get("route"),
                            route_fired=False,
                            store=POK_STORE_NONE,
                        )
                    raise
                gate_state["verdict"] = fallback_verdict
                gate_state["bypass"] = {
                    "family": family or "none",
                    "route": decision["route"],
                    "route_fired": False,
                    "store": POK_STORE_POK,
                }
                record_heuristic_fallback_decision(
                    project_id=project_id,
                    slug=slug_value,
                    unavailable_reason=exc.reason,
                    mode="enforce" if enforcement_on else "shadow",
                    family=family or "none",
                    route=decision["route"],
                    route_fired=False,
                    store=POK_STORE_POK,
                )
                return fallback_verdict
            gate_state["verdict"] = verdict
            # The STANDING-DEFECT RESIDUAL rows (pok-write-gate Phase 5,
            # T5.6 — the FIRST REAL WRITER of the dispositions). The
            # Q-2 ruling: NO boot-time seed and no unwired write path
            # — the residual rows are recorded ON THE GATE PATH, the
            # first time the gate judges for this project. The write
            # is idempotent per defect (the ledger is append-only and
            # the residual rows are keyed by their defect) and it is
            # best-effort: a failure NEVER changes the write verdict.
            _record_standing_defects_best_effort(engine, project_id)
            return verdict

        return _gate_fn

    def _verdict_phase(verdict: Any) -> str:
        """The audit phase for a verdict row.

        A plain ACCEPT/MERGE/REJECT is an ``ADMISSION`` row; an ASK is
        ``ASK_MINTED`` (enforce) or ``ASK_SHADOW`` (the advisory-only
        shadow ASK — no pending mint, no "confirmation required"
        payload).
        """
        if verdict is None:
            return "ADMISSION"
        token = getattr(verdict, "verdict", None)
        if token == "ASK":
            return "ASK_SHADOW" if getattr(verdict, "advisory", False) else "ASK_MINTED"
        return "ADMISSION"

    def _append_verdict_row(
        engine: Any,
        *,
        project_id: str,
        verdict: Any,
        reason: str | None,
        slug: str | None = None,
        phase: str | None = None,
        explanation_suffix: str | None = None,
    ) -> bool:
        """Append the gate's VERDICT row (post-commit, best-effort).

        The verdict row is ADVISORY telemetry (design-amendments-v2
        §13.10): it never shares the write's transaction and its
        failure NEVER changes the write verdict.
        """
        if verdict is None and phase is None:
            return False
        gate_id = getattr(verdict, "gate_id", None) or f"gate-{uuid.uuid4()}"
        # The judge's explanation, optionally EXTENDED by a caller-supplied
        # suffix (the no-delta verify-stamp basis — the side effect must be
        # VISIBLE in the ledger, not just in the store). Without a suffix
        # the explanation rides the row BYTE-UNCHANGED.
        _explanation = getattr(verdict, "explanation", None)
        if explanation_suffix:
            _explanation = (
                f"{_explanation} - {explanation_suffix}"
                if _explanation
                else explanation_suffix
            )
        row = POKWriteGateLedger(
            project_id=project_id,
            gate_id=gate_id,
            phase=phase or _verdict_phase(verdict),
            candidate_slug=slug,
            verdict=getattr(verdict, "verdict", None),
            reason=(reason or "")[:200] or None,
            judge_explanation=_explanation,
            confidence=getattr(verdict, "confidence", None),
            executed=False,
            target_slug=getattr(verdict, "target_slug", None),
            merge_kind=getattr(verdict, "merge_kind", None),
            proposed_body_sha256=getattr(verdict, "proposed_body_sha256", None),
            target_body_sha256=getattr(verdict, "target_body_sha256", None),
            agent_id=captured_agent_id or "unknown",
        )
        return append_ledger_row_best_effort(engine, row)

    def _execute_bypass_route(
        *,
        project_id: str,
        slug: str,
        body: str,
        reason: str,
        family: str,
        route: str,
        content_class: str,
        destination: str,
        categories: Any,
        unavailable_reason: str,
        gate_id: str,
    ) -> dict:
        """EXECUTE the ROUTED admission (the fact NEVER lands in POK).

        The gate NEVER writes — it signals the TOOL, and the TOOL
        lands the fact on the route's destination:

        * the destination is REACHABLE (``destination_available`` reads
          the agent's ``tools.allow`` grant list) → a board item is
          created through the BoardService (``manager.board_service`` —
          the SERVICE, never the LangChain tool) and the store is
          "board";
        * the destination is UNREACHABLE, or the board service is
          unavailable → the content is PARKED (the same parking path
          the refusal route uses) and the store is "park".

        NEVER a silent drop and NEVER a POK fallback: the fact lands on
        the board, or in the park receipt, or nowhere — and the audit
        row says which.
        """
        reachable = destination_available(captured_agent_id, categories)
        store = POK_STORE_PARK
        board_item_id: str | None = None
        parked_id: str | None = None
        if reachable:
            board_service = getattr(manager, "board_service", None)
            if board_service is None:
                logger.warning(
                    "[POK] the board service is unavailable — the routed "
                    "fact (slug=%s) is parked instead",
                    slug,
                )
            else:
                try:
                    item = board_service.create_item(
                        title=slug,
                        body_md=_routed_board_body(
                            body,
                            reason,
                            family=family,
                            route=route,
                            unavailable_reason=unavailable_reason,
                        ),
                        project_id=project_id,
                        tags=["pok-route", "pok-heuristic-fallback", family],
                        created_by_instance=(
                            current_instance_id
                            if current_instance_id
                            else "daemon:pok-write-gate"
                        ),
                    )
                    board_item_id = str((item or {}).get("id") or "") or None
                    store = POK_STORE_BOARD
                except Exception as exc:  # noqa: BLE001 — never a silent drop
                    logger.warning(
                        "[POK] the board write failed for %r (%s) — the "
                        "routed fact is parked instead",
                        slug,
                        type(exc).__name__,
                    )
        if store != POK_STORE_BOARD:
            parked_id = park_rejected_write(
                engine,
                project_id=project_id,
                slug=slug,
                body=body,
                reason=reason,
                family=family,
                route={
                    "route": route,
                    "content_class": content_class,
                    "destination": destination,
                },
                agent_id=captured_agent_id,
                routed=True,
            )
            store = POK_STORE_PARK
        # The AUDIT row (ADMISSION / ACCEPT / confidence NULL) carries
        # the FINAL marker payload — the ledger row ALONE must
        # distinguish a correctly-routed admission from a mis-routed
        # one.
        routed_verdict = GateVerdict(
            verdict="ACCEPT",
            family=family,
            explanation=_heuristic_fallback_marker(
                unavailable_reason=unavailable_reason,
                family=family,
                route=route,
                route_fired=True,
                store=store,
            ),
            confidence=None,
            model_alias="heuristic",
            rule_applied="heuristic-fallback",
            unavailable_reason=unavailable_reason,
            gate_id=gate_id,
            advisory=False,
        )
        _append_verdict_row(
            engine,
            project_id=project_id,
            verdict=routed_verdict,
            reason=reason,
            slug=slug,
            phase="ADMISSION",
        )
        increment_heuristic_fallback_counter(unavailable_reason)
        record_heuristic_fallback_decision(
            project_id=project_id,
            slug=slug,
            unavailable_reason=unavailable_reason,
            mode="enforce",
            family=family,
            route=route,
            route_fired=True,
            store=store,
        )
        logger.info(
            "[POK] routed (heuristic fallback) slug=%s family=%s route=%s "
            "store=%s project=%s by=%s",
            slug,
            family,
            route,
            store,
            project_id,
            captured_agent_id or "unknown",
        )
        return {
            "action": "routed",
            "admission": POK_GATE_HEURISTIC_FALLBACK_MARKER,
            "unavailable_reason": unavailable_reason,
            "family": family,
            "route": route,
            "content_class": content_class,
            "destination": destination,
            "route_fired": True,
            "store": store,
            "destination_available": reachable,
            "board_authorized": reachable,
            "board_item_id": board_item_id,
            "parking_id": parked_id,
            # NEVER a silent drop: the content is on the board or in the
            # park receipt. ``retained=False`` means the park receipt
            # itself could not be written — the caller is told.
            "retained": bool(board_item_id or parked_id),
            "gate_id": gate_id,
            "note": (
                "this fact was ROUTED by the write gate's deterministic "
                "fallback — it was NOT written to POK"
            ),
        }

    def _mint_pending(
        *,
        project_id: str,
        verdict: Any,
        slug: str,
        body: str,
        reason: str,
        domain: str,
        provenance: str,
        audience: str,
        source_tier: str | None,
        question: str,
        merge_target_slug: str | None = None,
        merge_target_body: str | None = None,
        merge_kind: str | None = None,
        proposed_body: str | None = None,
        effective_slug: str | None = None,
        prior_slug: str | None = None,
        routed_to_curator: bool = False,
        intentional_supersede: bool = False,
        fold_carries: list[str] | None = None,
        fold_target_body: str | None = None,
    ) -> PendingGate:
        """Mint the IN-PROCESS pending ASK state (T8.6).

        The entry stores the ADJUDICATED STRIPPED body + every upsert
        input, so the answer path can re-run the write with the gate
        bypassed (the scope/fence/budget/no-op/caps checks re-run at
        answer time). NO live-store writes: the pending state is
        process memory only.

        ``prior_slug`` (Wave-2 code review C-1) carries the PRE-RENAME
        slug of an R-RET rename — the count-neutrality carrier the
        confirming answer routes on (see :class:`PendingGate`).
        """
        ttl = _PENDING_GATES.ttl_s
        now = time.monotonic()
        pending = PendingGate(
            gate_id=str(getattr(verdict, "gate_id", "") or uuid.uuid4()),
            project_id=project_id,
            owner_agent_id=captured_agent_id,
            owner_instance_id=current_instance_id,
            slug=effective_slug or slug,
            body=body.strip(),
            reason=reason,
            domain=domain,
            provenance=provenance,
            audience=audience,
            source_tier=source_tier,
            question=question,
            verdict=verdict,
            created_at=now,
            expires_at=now + ttl,
            merge_target_slug=merge_target_slug,
            merge_target_body=merge_target_body,
            merge_kind=merge_kind,
            proposed_body=proposed_body,
            prior_slug=prior_slug,
            intentional_supersede=intentional_supersede,
            fold_carries=tuple(fold_carries or ()),
            fold_target_body=fold_target_body,
        )
        pending.routed_to_curator = routed_to_curator
        _PENDING_GATES.mint(pending)
        return pending

    def _handle_gate_ask(
        *,
        engine: Any,
        project_id: str,
        project_name: str | None,
        outcome: AskUpsertOutcome,
        reason: str,
        domain: str,
        provenance: str,
        audience: str,
        source_tier: str | None,
        agent_id: str,
        instance_id: str,
        gate_state: dict[str, Any],
        intentional_supersede: bool = False,
        carries: list[str] | None = None,
    ) -> dict:
        """Apply a gate ASK / MERGE verdict (T8.2, T8.4, T8.12, T8.15).

        * a plain ASK → the pending state is minted and the structured
          "confirmation required" payload is returned (nothing was
          written);
        * a MERGE with ``merge_kind="no_delta"`` → NO WRITE: the
          verdict row + a ``record_verification`` stamp on the target
          (the fact is already carried — a second row would be
          duplication);
        * a MERGE with ``merge_kind="delta"`` → the merge POLICY
          decides: ``AUTO`` executes the count-preserving supersede,
          ``ASK_WITH_PROPOSAL`` / ``ASK_NO_PROPOSAL`` mint the pending
          state and ask (F2 — the caller confirms; the payload carries
          the FULL target body + the candidate body + the proposal);
        * an R-RET rename proposal → the effective slug is the
          PROPOSED one (the body is preserved — the remedy is the
          slug, never the content).
        """
        verdict = outcome.verdict
        token = getattr(verdict, "verdict", None)
        if token == "MERGE":
            return _handle_merge_verdict(
                engine=engine,
                project_id=project_id,
                project_name=project_name,
                outcome=outcome,
                reason=reason,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                agent_id=agent_id,
                instance_id=instance_id,
                intentional_supersede=intentional_supersede,
                carries=carries,
            )
        # ── A plain ASK ──
        question = outcome.question or "the write gate needs your confirmation"
        proposed_slug = getattr(verdict, "proposed_slug", None)
        candidate_slug = outcome.candidate_slug or ""
        pending = _mint_pending(
            project_id=project_id,
            verdict=verdict,
            slug=candidate_slug,
            body=outcome.candidate_body or "",
            reason=reason,
            domain=domain,
            provenance=provenance,
            audience=audience,
            source_tier=source_tier,
            question=question,
            # C4: under intentional_supersede the candidate's OWN slug
            # is ALWAYS the write slug — the judge's R-RET rename
            # proposal is ADVISORY only and must never become the write
            # slug on a marker gate. Count-neutral: the candidate's own
            # ACTIVE row is superseded (prior_slug = candidate_slug).
            effective_slug=(
                None if intentional_supersede else proposed_slug
            ),
            prior_slug=(
                candidate_slug
                if intentional_supersede
                else (
                    candidate_slug
                    if (proposed_slug and proposed_slug != candidate_slug)
                    else None
                )
            ),
            intentional_supersede=intentional_supersede,
            fold_carries=carries,
            fold_target_body=outcome.fold_target_body,
        )
        _append_verdict_row(
            engine,
            project_id=project_id,
            verdict=verdict,
            reason=reason,
            phase="ASK_MINTED",
        )
        logger.info(
            "[POK] gate ASK gate_id=%s slug=%s by=%s (confirmation required)",
            pending.gate_id,
            pending.slug,
            agent_id or "unknown",
        )
        return {
            "action": "confirmation_required",
            "gate_id": pending.gate_id,
            "question": question,
            "expires_in_s": int(_PENDING_GATES.ttl_s),
            "family": getattr(verdict, "family", None),
            "alternative": getattr(verdict, "alternative", None),
            "proposed_slug": proposed_slug,
            # The marker fields ride the payload ONLY for a marker gate —
            # an ordinary ASK payload stays byte-unchanged.
            **(
                {
                    "intentional_supersede": True,
                    "carries": carries or [],
                }
                if intentional_supersede
                else {}
            ),
            "answer_with": "pok_gate_answer(gate_id, answer)",
        }

    def _handle_merge_verdict(
        *,
        engine: Any,
        project_id: str,
        project_name: str | None,
        outcome: AskUpsertOutcome,
        reason: str,
        domain: str,
        provenance: str,
        audience: str,
        source_tier: str | None,
        agent_id: str,
        instance_id: str,
        intentional_supersede: bool = False,
        carries: list[str] | None = None,
    ) -> dict:
        """Execute (or ask about) a MERGE verdict (T8.2 / T8.12 / T8.15).

        The merge is COUNT-PRESERVING: the target row leaves ``active``
        and the successor enters it in ONE transaction (the store's own
        supersede machinery), so the project never holds two rows for
        one fact.
        """
        verdict = outcome.verdict
        target_slug = outcome.merge_target_slug or getattr(verdict, "target_slug", None)
        merge_kind = outcome.merge_kind or getattr(verdict, "merge_kind", None) or "no_delta"
        target_body = outcome.merge_target_body
        candidate_body = outcome.candidate_body or ""
        candidate_slug = outcome.candidate_slug or ""
        proposal = outcome.proposed_body or getattr(verdict, "proposed_body", None)
        # Intentional-supersede (fold) marker: the merge is forced onto
        # the candidate's OWN slug with a delta merge_kind. The judge's
        # named target is ADVISORY only.
        judge_target_slug = None
        if intentional_supersede:
            if not candidate_slug:
                return _err(
                    "pok_fold_no_target",
                    "intentional_supersede requires a non-empty candidate slug "
                    "(the candidate's own ACTIVE row is the fold source)",
                )
            judge_target_slug = target_slug
            target_slug = candidate_slug
            # The fold-from row IS the candidate's own ACTIVE row —
            # the target body in the payload must be THAT row's body
            # (the judge's target body is advisory only).
            fold_row = _resolve_active_row(engine, project_id, candidate_slug)
            if fold_row is not None:
                target_body = fold_row.body
            merge_kind = "delta"
            proposal = None  # the judge's proposal never rides a marker pending
        if not target_slug:
            # A merge without a target is not executable — ASK.
            question = "the judge named no merge target — which ACTIVE row carries this fact?"
            pending = _mint_pending(
                project_id=project_id,
                verdict=verdict,
                slug="",
                body=candidate_body,
                reason=reason,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                question=question,
                intentional_supersede=intentional_supersede,
                fold_carries=carries,
                fold_target_body=outcome.fold_target_body,
                prior_slug=(candidate_slug if intentional_supersede else None),
            )
            _append_verdict_row(
                engine, project_id=project_id, verdict=verdict, reason=reason, phase="ASK_MINTED"
            )
            return {
                "action": "confirmation_required",
                "gate_id": pending.gate_id,
                "question": question,
                "expires_in_s": int(_PENDING_GATES.ttl_s),
                "answer_with": "pok_gate_answer(gate_id, answer)",
            }

        # ── NO-DELTA MERGE = NO WRITE (F2) ──
        if merge_kind == "no_delta":
            # The fact is already fully carried by the target: the
            # verdict row + a verification stamp on the target, and NO
            # new row (a second row would be the duplication the gate
            # exists to prevent).
            stamped = _stamp_target_verification(engine, project_id, target_slug)
            _append_verdict_row(
                engine, project_id=project_id, verdict=verdict, reason=reason, phase="ADMISSION",
                explanation_suffix=_NO_DELTA_VERIFY_STAMP_SUFFIX,
            )
            logger.info(
                "[POK] gate MERGE (no-delta) target=%s — no write, verify stamp=%s",
                target_slug,
                stamped,
            )
            return {
                "action": "merged",
                "executed": False,
                "merge_kind": "no_delta",
                "target_slug": target_slug,
                "slug": target_slug,
                "note": (
                    "the active row already carries this fact — no new "
                    "row was written and the target's verify_count was "
                    "stamped"
                ),
                "gate": _gate_envelope(verdict),
            }

        # ── TIER PRE-CHECK (T8.12) ──
        # A pinned / curated target is CURATOR-ONLY: the judge cannot
        # see the tier from the digest, so the TOOL pre-checks it. An
        # untouchable target is NEVER auto-merged — the ASK is routed
        # to the curator (leader / project-manager).
        target_row = _resolve_active_row(engine, project_id, target_slug)
        untouchable = bool(
            target_row is not None
            and (target_row.pinned or (target_row.source_tier or "agent") == "curated")
        )
        if untouchable and not is_curator(agent_id):
            question = (
                "the merge target %r is PINNED/CURATED — only a curator "
                "(leader / project-manager) may merge into it; this "
                "confirmation is routed to the curator" % target_slug
            )
            pending = _mint_pending(
                project_id=project_id,
                verdict=verdict,
                slug=target_slug,
                body=candidate_body,
                reason=reason,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                question=question,
                merge_target_slug=target_slug,
                merge_target_body=target_body,
                merge_kind=merge_kind,
                proposed_body=proposal,
                intentional_supersede=intentional_supersede,
                fold_carries=carries,
                fold_target_body=outcome.fold_target_body,
                prior_slug=(candidate_slug if intentional_supersede else None),
                routed_to_curator=True,
            )
            _append_verdict_row(
                engine, project_id=project_id, verdict=verdict, reason=reason, phase="ASK_MINTED"
            )
            return {
                "action": "confirmation_required",
                "gate_id": pending.gate_id,
                "question": question,
                "expires_in_s": int(_PENDING_GATES.ttl_s),
                "routed_to": "curator",
                "curator_agents": ["leader", "project-manager"],
                "target_slug": target_slug,
                "answer_with": "pok_gate_answer(gate_id, answer)",
            }

        # ── THE DELTA MERGE — the policy decides (F2) ──
        # The dial is READ HERE, per call, from the DB-backed settings
        # row (W-1: the P1 ceremony must actually be able to move it).
        policy = merge_policy_override(engine)
        if policy == "AUTO":
            merged_body = proposal or candidate_body
            svc = POKService(engine, active_cap=active_cap, family_max=family_max)
            try:
                merged = svc.upsert(
                    project_id=project_id,
                    slug=target_slug,
                    body=merged_body,
                    reason=reason,
                    domain=domain,
                    provenance=provenance,
                    audience=audience,
                    source_tier=source_tier,
                    agent_id=agent_id,
                    project_name=project_name,
                    gate_fn=None,
                    intentional_supersede=intentional_supersede,
                    carries=carries,
                    expected_target_body=outcome.fold_target_body,
                )
            except POKError as exc:
                return _err(exc.code, exc.message, **exc.details)
            _append_verdict_row(
                engine, project_id=project_id, verdict=verdict, reason=reason, phase="ADMISSION"
            )
            entry = merged.entry
            return {
                "action": "merged",
                "executed": True,
                "merge_kind": merge_kind,
                "target_slug": target_slug,
                "slug": entry.slug if entry is not None else target_slug,
                "id": entry.id if entry is not None else None,
                "gate": _gate_envelope(verdict),
            }

        # ASK_WITH_PROPOSAL (the DEFAULT) / ASK_NO_PROPOSAL — the
        # caller confirms; the payload carries the FULL target body
        # (not the 80-char digest slice) + the candidate body so the
        # caller can check coverage (F2).
        question = (
            "the active row %r already carries this fact — confirm the "
            "merge (the merged body below is the judge's proposal; the "
            "answer cannot carry a body). body_choice=\"proposed\" uses "
            "the judge's proposal; body_choice=\"candidate\" writes "
            "your own body instead of the judge's proposal. Any other "
            "body means a plain pok_upsert." % target_slug
        )
        pending = _mint_pending(
            project_id=project_id,
            verdict=verdict,
            slug=target_slug,
            body=candidate_body,
            reason=reason,
            domain=domain,
            provenance=provenance,
            audience=audience,
            source_tier=source_tier,
            question=question,
            merge_target_slug=target_slug,
            merge_target_body=target_body,
            merge_kind=merge_kind,
            proposed_body=proposal,
            intentional_supersede=intentional_supersede,
            fold_carries=carries,
            fold_target_body=outcome.fold_target_body,
            prior_slug=(candidate_slug if intentional_supersede else None),
        )
        _append_verdict_row(
            engine, project_id=project_id, verdict=verdict, reason=reason, phase="ASK_MINTED"
        )
        return {
            "action": "confirmation_required",
            "gate_id": pending.gate_id,
            "question": question,
            "expires_in_s": int(_PENDING_GATES.ttl_s),
            "merge_kind": merge_kind,
            "target_slug": target_slug,
            "target_body": target_body,
            "candidate_body": candidate_body,
            "proposed_body": (
                None
                if intentional_supersede
                else (proposal if policy == "ASK_WITH_PROPOSAL" else None)
            ),
            # The marker fields ride the payload ONLY for a marker gate —
            # an ordinary merge ASK payload stays byte-unchanged.
            **(
                {
                    "intentional_supersede": True,
                    "carries": carries or [],
                    "judge_target_slug": (
                        judge_target_slug
                        if (judge_target_slug and judge_target_slug != target_slug)
                        else None
                    ),
                }
                if intentional_supersede
                else {}
            ),
            "answer_with": "pok_gate_answer(gate_id, answer)",
        }

    def _substitute_active_cap(fn: Any) -> Any:
        """Substitute the LIVE admission cap into the docstring BEFORE
        ``@tool`` bakes it into the tool description (and any
        ``args_schema`` doc).

        This runs on the PLAIN function object — a pure string op on
        our own ``__doc__``, never a post-construction attribute write
        on the tool object (an upstream ``frozen=True`` on ``BaseTool``
        would otherwise break every instance spawn, since
        ``create_pok_tools`` runs bare in the spawn path).

        Load-bearing: the value comes from the FACTORY-RESOLVED
        ``active_cap`` closure variable (manager config at create time,
        module-constant fallback also read at create time). It must NOT
        be captured as a default argument of THIS function — a default
        binds at ``def`` time and would freeze the value across
        ``create_pok_tools`` calls, defeating the discriminating tests
        (config-value leg and the monkeypatched-module-global leg).
        """
        if fn.__doc__:
            fn.__doc__ = fn.__doc__.replace("<active_cap>", str(active_cap))
        return fn

    @register_tool_category(CATEGORY_NAME)
    @tool
    @_substitute_active_cap
    def pok_upsert(
        slug: str,
        body: str,
        reason: str,
        domain: str = "other",
        provenance: str = "observed",
        audience: str = "operation",
        source_tier: str | None = None,
        intentional_supersede: bool = False,
        carries: list[str] | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Write one operating-knowledge fact for THIS project.

        Use tool_help() for details. ``slug``: kebab-case [a-z0-9-], <=44 chars; ``body``: ONE paragraph, <=240 chars after escaping -- newlines, leading '#', '[SYSTEM CONTEXT:' and triple-backticks are REFUSED (content fence); ``reason``: REQUIRED operational claim (empty refuses, ``pok_reason_required``); ``domain`` (default other) / ``provenance`` (default observed); ``audience``: operation | implementation | both (default operation); ``source_tier``: agent | curated ('curated' is LEADER / PROJECT-MANAGER ONLY, non-curators refused; an omitted tier on supersede INHERITS the target's); ``intentional_supersede`` + ``carries``: opt-in lossless fold -- each declared carry MUST survive into ``body`` (full semantics in tool_help); ``project_id``: optional TARGET project for a NON-SCOPED caller -- omit when project-linked (a DIFFERENT project refuses ``pok_scope_conflict``, the system-default ``pok_default_project``).

        Same slug + same content = no-op echo; changed content = SUPERSEDE (a PINNED / CURATED supersede is leader / project-manager only). The WRITE GATE may ask: confirmation_required + ``gate_id``, NOTHING written -- answer with pok_gate_answer(gate_id, answer); an unclassifiable answer never defaults to accept. An UNAVAILABLE judge decides deterministically instead (heuristic-fallback, never an LLM acceptance): operating families are admitted, board/KV families are ROUTED to the board (or parked) and never stored in POK, unmapped families are refused. Admission is refuse-never-evict: at <active_cap> active entries the call refuses naming the archive cure; a family beyond ``limits.pok_family_max`` refuses (pok_family_full).
        """
        svc = _service()
        if svc is None:
            return _err(
                "pok_store_unavailable",
                "the POK store is unavailable on this boot — the tool "
                "refuses rather than writing blind",
            )
        project_id, project_name, refusal = _scope(
            project_id, tool_name="pok_upsert"
        )
        if refusal is not None:
            return refusal
        # Reason (the OPERATIONAL CLAIM) is the gate's primary input.
        # Precedence is load-bearing: store → scope → REASON →
        # fence/budget/family. This check sits AFTER the store and
        # scope guards above and BEFORE svc.upsert (where the fence,
        # budget and family checks live), so a degraded store or a
        # bad scope always wins over a missing reason.
        if not reason or not reason.strip():
            return _err(
                "pok_reason_required",
                "a reason (the operational claim) is required — state "
                "why this fact belongs in POK",
            )
        try:
            from ..services.context_messages import (  # noqa: PLC0415
                escape_for_context_block,
            )

            # ── THE WRITE GATE (Phase 7/8) ─────────────────────────────
            # The gate NEVER writes; the TOOL executes (the authority
            # split). The tool builds the ``gate_fn`` the SERVICE calls
            # at its gate slot (strictly between the no-op echo and the
            # supersede) and applies the verdict here.
            #
            # SHADOW by default: the two sibling switches are DB-backed
            # settings keys, both OFF at build, so the judge is
            # ADVISORY — it logs its verdict and refuses no write.
            enforcement_on, _softmax_tightening = read_gate_switches(engine)
            gate_state: dict[str, Any] = {}
            gate_fn = _build_gate_fn(
                manager=manager,
                engine=engine,
                project_id=project_id,
                project_name=project_name,
                enforcement_on=enforcement_on,
                gate_state=gate_state,
                tightening_on=_softmax_tightening,
            )

            outcome = svc.upsert(
                project_id=project_id,
                slug=slug,
                body=body,
                reason=reason,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                agent_id=captured_agent_id,
                project_name=project_name,
                escape_fn=escape_for_context_block,
                gate_fn=gate_fn,
                intentional_supersede=intentional_supersede,
                carries=carries,
            )
        except POKError as exc:
            if exc.code == "pok_gate_reject":
                # The REJECT verdict row is ADVISORY telemetry: written
                # after the (never-committed) decision, best-effort,
                # never raising (design-amendments-v2 §13.10).
                _append_verdict_row(
                    engine,
                    project_id=project_id,
                    verdict=gate_state.get("verdict"),
                    reason=reason,
                )
                # ── the ROUTE + the zero-silent-drop parking seam ──────
                # A refusal must NAME a home (R5) and the caller must
                # be able to REACH it (T9.3). When the home is out of
                # the caller's reach, the content would vanish — so it
                # is PARKED (T9.4) and the envelope says so.
                family = exc.details.get("family")
                route = route_for_family(family)
                reachable = destination_available(
                    captured_agent_id, route.get("categories")
                )
                parked_id: str | None = None
                if not reachable:
                    parked_id = park_rejected_write(
                        engine,
                        project_id=project_id,
                        slug=slug,
                        body=body,
                        reason=reason,
                        family=family,
                        route=route,
                        agent_id=captured_agent_id,
                    )
                return _err(
                    exc.code,
                    exc.message,
                    family=family,
                    alternative=exc.details.get("alternative"),
                    gate_id=exc.details.get("gate_id"),
                    route=route.get("route"),
                    destination=route.get("destination"),
                    content_class=route.get("content_class"),
                    instruction=route.get("instruction"),
                    destination_available=reachable,
                    parked=bool(parked_id),
                    parking_id=parked_id,
                )
            if exc.code == POK_GATE_BYPASS_ROUTE:
                # ── THE ROUTE FIRES (the heuristic-fallback bypass) ────
                # The gate NEVER writes: it signalled the TOOL, and the
                # TOOL lands the fact on the route's destination (the
                # board) or in the park receipt. NOTHING was written to
                # POK — the write was ROUTED, not admitted.
                return _execute_bypass_route(
                    project_id=project_id,
                    slug=slug,
                    body=body,
                    reason=reason,
                    family=exc.details.get("family") or "none",
                    route=exc.details.get("route") or "none",
                    content_class=exc.details.get("content_class") or "",
                    destination=exc.details.get("destination") or "",
                    categories=exc.details.get("categories") or (),
                    unavailable_reason=exc.details.get("unavailable_reason") or "",
                    gate_id=exc.details.get("gate_id") or f"gate-{uuid.uuid4()}",
                )
            if exc.code in _FOLD_REFUSAL_CODES:
                append_ledger_row_best_effort(
                    engine,
                    POKWriteGateLedger(
                        project_id=project_id,
                        gate_id=f"fold-{uuid.uuid4().hex[:8]}",
                        phase="ADMISSION",
                        candidate_slug=slug,
                        target_slug=slug,
                        verdict="REJECT",
                        reason=(reason or "")[:200] or None,
                        judge_explanation=(
                            "the write was refused (%s) - nothing was "
                            "written: %s" % (exc.code, exc.message)
                        ),
                        executed=False,
                        agent_id=captured_agent_id or "unknown",
                    ),
                )
            return _err(exc.code, exc.message, **exc.details)
        except POKGateUnavailable as exc:
            # SAFETY NET (it should no longer fire from the gate seam:
            # the PART C fallback decides the unavailable case by code).
            # Kept so an unavailable judge raised ANYWHERE else still
            # surfaces as the typed refusal — with its reason token
            # intact (timeout | truncated | unparsable | llm_error).
            return _err(exc.code, exc.message, reason=exc.reason)
        except Exception as exc:  # noqa: BLE001 — M13
            logger.exception("pok_upsert store error")
            return _err("pok_store_error", f"POK store error: {type(exc).__name__}")
        if isinstance(outcome, AskUpsertOutcome):
            # The gate ASKED (or returned a MERGE the tool must
            # execute): nothing was written. The tool mints the pending
            # state + the ASK_MINTED audit row and returns the
            # structured "confirmation required" payload.
            return _handle_gate_ask(
                engine=engine,
                project_id=project_id,
                project_name=project_name,
                outcome=outcome,
                reason=reason,
                domain=domain,
                provenance=provenance,
                audience=audience,
                source_tier=source_tier,
                agent_id=captured_agent_id,
                instance_id=current_instance_id,
                gate_state=gate_state,
                intentional_supersede=intentional_supersede,
                carries=carries,
            )
        # The write HAPPENED. The VERDICT row is post-commit
        # best-effort (design-amendments-v2 §13.10): it is advisory
        # telemetry and its failure NEVER changes the write. The PHASE
        # is derived from the verdict (an ASK — shadow or enforce — is
        # an ASK row, not an ADMISSION row).
        _append_verdict_row(
            engine,
            project_id=project_id,
            verdict=gate_state.get("verdict"),
            reason=reason,
        )
        entry = outcome.entry
        logger.info(
            "[POK] upsert action=%s slug=%s project=%s by=%s audience=%s "
            "tier=%s",
            outcome.action,
            entry.slug,
            project_id,
            captured_agent_id or "unknown",
            entry.audience,
            entry.source_tier,
        )
        # The PART C admission marker (ADD-only): a write admitted by
        # the deterministic fallback must NEVER read like an LLM
        # acceptance, so the envelope names the decision path and the
        # reason the judge was unavailable.
        fallback_reason = gate_state.get("unavailable")
        # The BYPASS FACTS (family / route / route_fired / store) — the
        # per-write audit carrier of the POK admission. A POK admission
        # is ``route_fired=false`` / ``store="pok"``: the fact's family
        # is on the allow-list, so the route (POK) did not fire.
        bypass_facts = gate_state.get("bypass") or {}
        # The COUNTER moves to COMMIT: only a write that actually
        # succeeded is counted, keyed by the same unavailable_reason
        # the fallback recorded at the gate slot. A refused write
        # (e.g. a pinned/curated supersede refused AFTER the fallback
        # decided) never reaches here, so the counter stays UNMOVED
        # while the decision line still appears.
        if fallback_reason:
            increment_heuristic_fallback_counter(fallback_reason)
        return {
            "action": outcome.action,
            "id": entry.id,
            "slug": entry.slug,
            "domain": entry.domain,
            "audience": entry.audience,
            "source_tier": entry.source_tier,
            "status": entry.status,
            "created_by_agent": entry.created_by_agent,
            **(
                {"superseded_id": outcome.superseded_id}
                if outcome.superseded_id
                else {}
            ),
            **(
                {
                    "admission": POK_GATE_HEURISTIC_FALLBACK_MARKER,
                    "unavailable_reason": fallback_reason,
                    "family": bypass_facts.get("family"),
                    "route": bypass_facts.get("route"),
                    "content_class": bypass_facts.get("content_class"),
                    "route_fired": bool(bypass_facts.get("route_fired", False)),
                    "store": bypass_facts.get("store", POK_STORE_POK),
                }
                if fallback_reason
                else {}
            ),
            **(
                {
                    "note": "exact duplicate of the active entry — no "
                    "new row written"
                }
                if outcome.action == "no-op"
                else {}
            ),
        }
    pok_upsert._full_doc_ = """Write one operating-knowledge fact for THIS project.

Use tool_help() for details. Behavior:
- ``slug``: kebab-case [a-z0-9-], <=44 chars. Family-ordered
  slugs follow ``<family>-<NN>-<tail>`` (e.g.
  ``pipeline-01-merge-master`` or ``prompt-assent-01-x``); the
  family head may be multi-token (e.g. ``prompt-assent``); members
  of a family render adjacently.
- ``body``: ONE paragraph, <=240 chars measured AFTER
  escaping. Newlines, leading '#', '[SYSTEM CONTEXT:' and
  triple-backticks are REFUSED at write (the content fence, R0).
- ``reason``: REQUIRED field (the tool schema enforces presence).
  The OPERATIONAL CLAIM — why this fact belongs in POK (the
  gate's primary input). Empty/whitespace is refused
  (``pok_reason_required``). Be specific: state the operational
  invariant, not "because" or boilerplate.
- ``audience`` (stated at capture, default 'operation'):
  operation → {ari, leader, devops, sonic-leader,
  sonic-developer, adaptive-developer}; implementation → {leader, developer,
  sonic-developer, adaptive-developer}; both → every agent on the project.
  Curator-narrow override is pok_curate's ``audience_agents``.
- ``source_tier`` (default 'agent'): omit for agent-captured
  facts. ``'curated'`` marks a dev-curated immutable
  reference (a guideline) and is LEADER / PROJECT-MANAGER
  ONLY — one call captures a curated guideline. Non-curators
  passing 'curated' are refused (pok_tier_requires_curator).
  On a supersede, an omitted tier INHERITS the target's tier
  (content refresh never reclassifies authority); tier flips
  on a live row are pok_curate's ``source_tier``.
- Superseding a PINNED or CURATED entry requires leader /
  project-manager.
- Same slug + same content = no-op echo. Same slug + changed content = SUPERSEDE (the prior row flips superseded with its lineage wire; the successor starts unpinned). (Byte-for-byte comparison is STRIP-SENSITIVE: the tool strips the body before the call and the service strips again — both strips are compensating; changing either breaks the byte-for-byte no-op outcome.)
- ``intentional_supersede`` (default False) + ``carries``: the
  LOSSLESS FOLD marker for a same-slug supersede. ``carries`` is
  a non-empty list of clauses of the TARGET row's body
  (verbatim substrings) that the successor MUST still contain.
  The guard is deterministic: both sides are whitespace-
  normalized and casefolded, then a plain substring test runs
  (no fuzzy matching, no tokenization, no LLM). Matching is a
  whitespace-normalized, case-insensitive SUBSTRING test with NO
  word-boundary check: a carry token can match inside a larger
  word (e.g. "app" matches "appends"), so a curator attests that
  each carry is a clause of the target row.
  Note: a prefix-only carry is vacuous - substring survival is not meaning survival.
  The guard is LOSS-ONLY: it refuses only a declared carry that
  disappears from the candidate body. A candidate that ADDS clauses
  (a superset of the target) is NOT refused.
  Precedence:
  ``pok_fold_carries_required`` (marker without a non-empty
  carries list of non-blank strings) → ``pok_fold_no_target``
  (no ACTIVE row to fold from) → ``pok_fold_carry_not_in_target``
  (a carry is not a clause of the target row — it would pass
  vacuously) → ``pok_fold_fact_loss`` (the candidate body dropped
  a declared clause). The guard re-runs when the pending ASK is
  answered. The marker DOES NOT bypass the gate (the judge may
  still REJECT or ASK) and relaxes NOTHING but body
  substitution: on a marker MERGE the merge target is the
  candidate's OWN slug (a judge-named different slug is
  ADVISORY only, surfaced as ``judge_target_slug``), merge_kind
  is ALWAYS 'delta', and the judge's proposed body NEVER rides
  the pending entry ON THE FOLD PATH ONLY. An ordinary (non-marker)
  merge keeps the legacy default: Disclosure 1 = YES, the judge's
  proposal persists on the pending entry. A marker fold is ALWAYS a same-slug supersede:
  the write slug is the candidate's own slug regardless of any
  judge-proposed rename (R-RET rename proposals ride the payload as
  ADVISORY only and never become the write slug on a marker gate). An
  empty candidate slug under the marker refuses with
  ``pok_fold_no_target`` (no candidate ACTIVE row to fold from).
- The WRITE GATE may ask: a write that needs a confirmation
  returns {"action": "confirmation_required", "gate_id": ...,
  "question": ...} and NOTHING is written. Answer it with
  pok_gate_answer(gate_id, answer); a missing or unclassifiable
  answer never defaults to accept.
- If the LLM judge is UNAVAILABLE (timeout | truncated |
  unparsable | llm_error), the write is decided by the
  DETERMINISTIC admissibility checks instead of failing closed;
  the response then carries {"admission": "heuristic-fallback",
  "unavailable_reason": ..., "family": ..., "route": ...,
  "route_fired": false, "store": "pok"} — it is NOT an LLM
  acceptance, and the ledger records the same marker.
- The fallback takes the FAMILY FROM THE WRITE (the slug's own
  family key). An operating family is admitted into POK; a
  board/KV family is ROUTED — the fact lands on the board (or
  in the park receipt) and NEVER in POK, and the response says
  {"action": "routed", ..., "store": "board"|"park"}; a slug
  with no family, or an unmapped family, is refused with a
  typed code and nothing is written.
- Admission is refuse-never-evict: at <active_cap> active
  entries the call refuses naming the archive cure; a family
  member beyond ``limits.pok_family_max`` active entries
  refuses (pok_family_full).
- ``project_id`` (optional): the TARGET project for a
  NON-SCOPED caller (the front door) — an existing,
  non-default project id. Omit it when your instance is
  project-linked (the scope is then your own project; naming a
  DIFFERENT project refuses with ``pok_scope_conflict``). The
  system-default project refuses either way
  (``pok_default_project``).
""".replace("<active_cap>", str(active_cap))
    pok_upsert._slim_doc_target = True

    @register_tool_category(CATEGORY_NAME)
    @tool
    def pok_query(query: str = "", domain: str | None = None, project_id: str | None = None) -> dict:
        """Read THIS project's operating knowledge (one step).

        Use tool_help() for details. UNIVERSAL READ: ``audience`` tags gate ACTIVE injection only, never a read -- every agent on the project reads every entry.

        ``query``: natural-language ranking (BM25->vector fusion; ``pinned`` rows bypass the threshold and always load; empty = the pinned + floor baseline). ``domain``: optional filter (artifact | deploy | verify | environment | catalog | other). ``project_id``: optional TARGET project for a NON-SCOPED caller -- omit when project-linked (a DIFFERENT project refuses ``pok_scope_conflict``, the system-default ``pok_default_project``).
        """
        svc = _service()
        if svc is None:
            return _err(
                "pok_store_unavailable",
                "the POK store is unavailable on this boot — the tool "
                "refuses rather than reading blind",
            )
        project_id, project_name, refusal = _scope(
            project_id, tool_name="pok_query"
        )
        if refusal is not None:
            return refusal
        try:
            outcome = svc.query(
                project_id=project_id,
                query=query,
                domain=domain,
                agent_id=captured_agent_id,
                project_name=project_name,
            )
        except POKError as exc:
            return _err(exc.code, exc.message, **exc.details)
        except Exception as exc:  # noqa: BLE001
            logger.exception("pok_query store error")
            return _err("pok_store_error", f"POK store error: {type(exc).__name__}")
        entries = []
        for e in outcome.entries:
            item = {
                "id": e.id,
                "slug": e.slug,
                "domain": e.domain,
                "audience": e.audience,
                "body": e.body,
                "status": e.status,
                "disputed": e.disputed,
                "pinned": e.pinned,
                "source_tier": e.source_tier,
                "provenance": e.provenance,
                "created_by_agent": e.created_by_agent,
                "verify_count": e.verify_count,
                "access_count": e.access_count,
                "last_verified": e.last_verified,
            }
            chain = outcome.lineage.get(e.slug)
            if chain:
                # The lineage surface is where [CURATED] renders
                # (trust-tier addendum T-4 — query lineage only; the
                # ACTIVE-injection block carries NO in-block marker in
                # v1, the band position signals status). Universal read
                # across tiers: source_tier is visible to every agent,
                # it never filters a read.
                item["lineage"] = [
                    {
                        "id": r.id,
                        "status": r.status,
                        "superseded_by_id": r.superseded_by_id,
                        "body": r.body,
                        "source_tier": r.source_tier,
                        **(
                            {"marker": "[CURATED]"}
                            if r.source_tier == "curated"
                            else {}
                        ),
                    }
                    for r in chain
                ]
            entries.append(item)
        if outcome.bm25_only:
            logger.info(
                "[POK] query bm25_only=true (no query embedding) "
                "project=%s results=%d",
                project_id,
                len(entries),
            )
        result: dict[str, Any] = {
            "entries": entries,
            "count": len(entries),
            "bm25_only": outcome.bm25_only,
        }
        if outcome.embedding_lag_entries:
            result["embedding_lag"] = outcome.embedding_lag_entries
        return result
    pok_query._full_doc_ = """Read THIS project's operating knowledge (one step).

Use tool_help() for details. UNIVERSAL READ: returns entries
of ALL audiences to any agent on the project — the audience
tags gate ACTIVE injection only, never a read (injection is
curated; reading is free).

Behavior:
- ``query``: natural-language ranking (BM25→vector fusion on
  the shared selector; pinned rows bypass the threshold and
  always load). Empty query = the ranked baseline (pinned +
  floor).
- ``domain``: optional filter (artifact | deploy | verify |
  environment | catalog | other).
- Superseded lineages ride along per entry (``lineage``);
  ``embedding_lag`` names entries ranked BM25-only this call
  (their vector is still minting — never fatal).
- ``project_id`` (optional): the TARGET project for a
  NON-SCOPED caller (the front door) — an existing,
  non-default project id. Omit it when your instance is
  project-linked (the scope is then your own project; naming a
  DIFFERENT project refuses with ``pok_scope_conflict``). The
  system-default project refuses either way
  (``pok_default_project``).
"""
    pok_query._slim_doc_target = True

    @register_tool_category(CATEGORY_NAME)
    @tool
    def pok_gate_answer(
        gate_id: str, answer: str, body_choice: str | None = None, project_id: str | None = None
    ) -> dict:
        """Answer a pending POK write-gate confirmation.

        Use tool_help() for details. A write the gate could not settle returns a "confirmation required" payload carrying a ``gate_id``; pass it here with your ``answer`` IN WORDS -- it carries NO body (the pending entry stores the adjudicated body + inputs; the write is re-checked at answer time: scope, fence, budget, no-op, caps). The vocabulary is FROZEN: the LEADING VERB decides (confirm / approve / accept / agree / proceed / merge vs decline / reject / cancel / abort / stop / refuse / disagree; one optional leading "I " is skipped) and everything after it is ignored; verbless yes / ok confirms, no declines. ``body_choice`` (None | candidate | proposed) picks the confirmed body (full semantics in tool_help). Anything else is UNRECOGNIZED (``pok_gate_answer_unrecognized``) and never defaults to accept; a MISSING answer refuses (``pok_gate_answer_required``) and NOTHING is written. A CONFIRMING answer executes the pending write; a DECLINING answer writes nothing. The gate is OWNER-SCOPED and expires (``pok_gate_expired``; a second answer is an audited no-op ``pok_gate_already_answered``); a merge whose target is PINNED or CURATED is routed to a curator (leader / project-manager). ``project_id``: optional TARGET project for a NON-SCOPED caller -- omit when project-linked (a DIFFERENT project refuses ``pok_scope_conflict``, the system-default ``pok_default_project``).
        """
        svc = _service()
        if svc is None:
            return _err(
                "pok_store_unavailable",
                "the POK store is unavailable on this boot — the tool "
                "refuses rather than writing blind",
            )
        project_id, project_name, refusal = _scope(
            project_id, tool_name="pok_gate_answer"
        )
        if refusal is not None:
            return refusal
        # Validate body_choice BEFORE resolving the pending gate so an
        # invalid value does NOT consume/burn it.
        if body_choice is not None and body_choice not in ("candidate", "proposed"):
            append_ledger_row_best_effort(
                engine,
                POKWriteGateLedger(
                    project_id=project_id,
                    gate_id=f"{gate_id}#pok_gate_body_choice_invalid",
                    phase="ASK_ANSWERED",
                    verdict="ASK",
                    reason=(answer or "")[:200] or None,
                    judge_explanation=(
                        "the answer was refused (pok_gate_body_choice_invalid) "
                        "- nothing was written"
                    ),
                    answer_excerpt=(answer or "")[:200] or None,
                    answered_by=captured_agent_id or "unknown",
                    executed=False,
                    agent_id=captured_agent_id or "unknown",
                ),
            )
            return _err(
                "pok_gate_body_choice_invalid",
                "body_choice must be one of None, 'candidate', or 'proposed'",
                gate_id=gate_id,
            )
        pending, refusal_code = _PENDING_GATES.resolve(
            gate_id,
            agent_id=captured_agent_id,
            instance_id=current_instance_id,
            answer=answer,
        )
        if refusal_code is not None:
            if refusal_code in ("pok_gate_not_owner", "pok_gate_already_answered"):
                # AUDITED refusals (T8.7): the refusal itself is a
                # ledger event. The audit row carries a DISTINCT
                # gate_id (the original + a refusal suffix) so the
                # gate-chain's (project_id, gate_id, phase) uniqueness
                # is never violated by the audit of a refusal.
                append_ledger_row_best_effort(
                    engine,
                    POKWriteGateLedger(
                        project_id=project_id,
                        gate_id=f"{gate_id}#{refusal_code}",
                        phase="ASK_ANSWERED",
                        verdict="ASK",
                        reason=(answer or "")[:200] or None,
                        judge_explanation=(
                            "the answer was refused (%s) — nothing was "
                            "written" % refusal_code
                        ),
                        answer_excerpt=(answer or "")[:200] or None,
                        answered_by=captured_agent_id or "unknown",
                        executed=False,
                        agent_id=captured_agent_id or "unknown",
                    ),
                )
            return _err(
                refusal_code,
                _ANSWER_REFUSAL_MESSAGES.get(
                    refusal_code, "the pending gate could not be answered"
                ),
                gate_id=gate_id,
            )
        # pok-explicit-scope: pending gate project pin.
        if pending.project_id != project_id:
            return _err(
                "pok_gate_project_mismatch",
                "the pending gate was minted on a different project — "
                "refusing to cross project scope",
                gate_id=gate_id,
            )
        classification = classify_answer(answer)
        if classification is None:
            # UNCLASSIFIABLE — the Emperor's catch: a garbage answer
            # must never launder into a write.
            append_ledger_row_best_effort(
                engine,
                POKWriteGateLedger(
                    project_id=project_id,
                    gate_id=f"{gate_id}#pok_gate_answer_unrecognized",
                    phase="ASK_ANSWERED",
                    verdict="ASK",
                    reason=(answer or "")[:200] or None,
                    judge_explanation=(
                        "the answer could not be classified — nothing was "
                        "written"
                    ),
                    answer_excerpt=(answer or "")[:200] or None,
                    answered_by=captured_agent_id or "unknown",
                    executed=False,
                    agent_id=captured_agent_id or "unknown",
                ),
            )
            return _err(
                "pok_gate_answer_unrecognized",
                "the answer could not be classified as a confirmation or a "
                "decline — answer in plain words ('yes, confirmed' / "
                "'no, declined'); nothing was written",
                gate_id=gate_id,
            )
        # Marker gate + body_choice="proposed" is forbidden: the marker
        # guarantees losslessness, so accepting a judge rewrite requires
        # dropping the marker and using a plain upsert.
        if pending.intentional_supersede and body_choice == "proposed":
            append_ledger_row_best_effort(
                engine,
                POKWriteGateLedger(
                    project_id=project_id,
                    gate_id=f"{gate_id}#pok_fold_body_choice_forbidden",
                    phase="ASK_ANSWERED",
                    candidate_slug=pending.slug,
                    verdict="ASK",
                    reason=(answer or "")[:200] or None,
                    judge_explanation=(
                        "the answer was refused (pok_fold_body_choice_forbidden) "
                        "- nothing was written"
                    ),
                    answer_excerpt=(answer or "")[:200] or None,
                    answered_by=captured_agent_id or "unknown",
                    executed=False,
                    target_slug=pending.merge_target_slug,
                    merge_kind=pending.merge_kind,
                    agent_id=captured_agent_id or "unknown",
                ),
            )
            return _err(
                "pok_fold_body_choice_forbidden",
                "on an intentional-supersede (fold) gate the judge's proposed "
                "body cannot be selected — drop the marker and use a plain "
                "upsert to accept a judge rewrite",
                gate_id=gate_id,
            )
        # The ASK_ANSWERED row (post-answer adjudication) — written
        # BEFORE the execution so the chain reads mint → answer →
        # execution.
        append_ledger_row_best_effort(
            engine,
            POKWriteGateLedger(
                project_id=project_id,
                gate_id=pending.gate_id,
                phase="ASK_ANSWERED",
                candidate_slug=pending.slug,
                verdict="ASK",
                reason=(pending.reason or "")[:200] or None,
                judge_explanation=(
                    "the caller answered the gate (%s)" % classification
                ),
                answer_excerpt=(answer or "")[:200] or None,
                answered_by=captured_agent_id or "unknown",
                executed=False,
                target_slug=pending.merge_target_slug,
                merge_kind=pending.merge_kind,
                agent_id=captured_agent_id or "unknown",
            ),
        )
        _PENDING_GATES.consume(pending.gate_id)
        if classification == "decline":
            logger.info(
                "[POK] gate DECLINED gate_id=%s slug=%s by=%s — no write",
                pending.gate_id,
                pending.slug,
                captured_agent_id or "unknown",
            )
            return {
                "action": "declined",
                "gate_id": pending.gate_id,
                "slug": pending.slug,
                "written": False,
                "note": "the pending write was declined — nothing was written",
            }
        # ── CONFIRMED — execute the pending write ──
        # Tool-layer guard (answer path only): an intentional-supersede
        # (fold) gate that carries NO mint-time target baseline
        # (fold_target_body is None) cannot prove the fold is lossless
        # — the service's divergence check is guarded by
        # ``expected_target_body is not None`` and would be skipped
        # (fail-open). Mint time legitimately has no baseline yet, so
        # the guard lives HERE, where we KNOW we are answering, not in
        # the service precedence chain. Fail closed: refuse.
        if pending.intentional_supersede and pending.fold_target_body is None:
            _baseline_msg = (
                "the intentional-supersede gate has no mint-time target "
                "baseline, so losslessness cannot be proven — the pending "
                "gate is now spent; a fresh pok_upsert re-mints a new gate"
            )
            append_ledger_row_best_effort(
                engine,
                POKWriteGateLedger(
                    project_id=project_id,
                    gate_id=f"{pending.gate_id}#pok_fold_baseline_missing",
                    phase="ASK_ANSWERED",
                    candidate_slug=pending.slug,
                    target_slug=pending.merge_target_slug or pending.slug,
                    verdict="REJECT",
                    reason=(pending.reason or "")[:200] or None,
                    judge_explanation=(
                        "the write was refused (pok_fold_baseline_missing) "
                        "- nothing was written: %s" % _baseline_msg
                    ),
                    answer_excerpt=(answer or "")[:200] or None,
                    answered_by=captured_agent_id or "unknown",
                    executed=False,
                    agent_id=captured_agent_id or "unknown",
                ),
            )
            return _err(
                "pok_fold_baseline_missing",
                _baseline_msg,
                gate_id=gate_id,
            )
        execution_audit = {
            "phase": "ASK_EXECUTED",
            "gate_id": pending.gate_id,
            "verdict": "ASK",
            "judge_explanation": getattr(pending.verdict, "explanation", None),
            "confidence": getattr(pending.verdict, "confidence", None),
            # On a confirmed R-RET rename the SUPERSEDED prior is the
            # pre-rename slug (C-1) — the ledger row records which
            # active row the count-preserving supersede flipped.
            "target_slug": pending.merge_target_slug or pending.prior_slug,
            "merge_kind": pending.merge_kind,
        }
        target_slug = pending.merge_target_slug
        body = pending.body
        # Body selection (body_choice): an explicit choice wins; the
        # DEFAULT is the curator's VERBATIM body, EXCEPT an ordinary
        # merge ASK which keeps the LEGACY judge-proposal preference
        # (``proposed_body or body``). An intentional-supersede (fold)
        # gate NEVER substitutes the judge's rewrite.
        if body_choice == "candidate":
            body = pending.body
        elif body_choice == "proposed":
            body = pending.proposed_body or pending.body
        elif pending.merge_target_slug and not pending.intentional_supersede:
            body = pending.proposed_body or pending.body
        else:
            body = pending.body
        try:
            outcome = svc.upsert(
                project_id=project_id,
                slug=target_slug or pending.slug,
                body=body,
                reason=pending.reason,
                domain=pending.domain,
                provenance=pending.provenance,
                audience=pending.audience,
                source_tier=pending.source_tier,
                agent_id=captured_agent_id,
                project_name=project_name,
                gate_fn=None,  # the answer path does NOT re-enter the gate
                execution_audit=execution_audit,
                # R-RET COUNT-NEUTRALITY (Wave-2 code review C-1): a
                # confirmed RENAME resolves the prior under the
                # PRE-RENAME slug and takes the supersede leg — the
                # mis-slugged active row is superseded under the
                # renamed slug (count-preserving, counters carried),
                # never left behind while a second row is inserted.
                # None on every non-rename ASK (byte-unchanged).
                prior_slug=pending.prior_slug,
                intentional_supersede=pending.intentional_supersede,
                carries=list(pending.fold_carries) or None,
                expected_target_body=pending.fold_target_body,
            )
        except POKError as exc:
            if exc.code in _FOLD_REFUSAL_CODES:
                append_ledger_row_best_effort(
                    engine,
                    POKWriteGateLedger(
                        project_id=project_id,
                        gate_id=f"{pending.gate_id}#{exc.code}",
                        phase="ASK_ANSWERED",
                        candidate_slug=pending.slug,
                        target_slug=pending.merge_target_slug or pending.slug,
                        verdict="REJECT",
                        reason=(pending.reason or "")[:200] or None,
                        judge_explanation=(
                            "the write was refused (%s) - nothing was "
                            "written: %s" % (exc.code, exc.message)
                        ),
                        executed=False,
                        agent_id=captured_agent_id or "unknown",
                    ),
                )
            _fold_msg = exc.message
            # The service already appends the "gate is spent" suffix for
            # pok_fold_target_changed (POKError raised in pok_service with
            # code "pok_fold_target_changed") — only the codes that do NOT
            # carry it get the tool-layer suffix, so the caller sees it
            # EXACTLY ONCE.
            if exc.code in _FOLD_SPENT_SUFFIX_CODES:
                _fold_msg = (
                    exc.message
                    + " — " + POK_FOLD_GATE_SPENT_SUFFIX
                )
            return _err(exc.code, _fold_msg, **exc.details)
        except Exception as exc:  # noqa: BLE001 — M13
            logger.exception("pok_gate_answer store error")
            return _err(
                "pok_store_error", f"POK store error: {type(exc).__name__}"
            )
        entry = getattr(outcome, "entry", None)
        logger.info(
            "[POK] gate ANSWERED gate_id=%s slug=%s by=%s action=%s",
            pending.gate_id,
            target_slug or pending.slug,
            captured_agent_id or "unknown",
            getattr(outcome, "action", None),
        )
        return {
            "action": getattr(outcome, "action", "written"),
            "gate_id": pending.gate_id,
            "written": True,
            "id": entry.id if entry is not None else None,
            "slug": entry.slug if entry is not None else (target_slug or pending.slug),
            "domain": entry.domain if entry is not None else None,
            "audience": entry.audience if entry is not None else None,
            "source_tier": entry.source_tier if entry is not None else None,
            "status": entry.status if entry is not None else None,
            "created_by_agent": entry.created_by_agent if entry is not None else None,
            "superseded_id": getattr(outcome, "superseded_id", None),
        }
    pok_gate_answer._full_doc_ = """Answer a pending POK write-gate confirmation.

Use tool_help() for details. A write the gate could not settle
on its own returns a "confirmation required" payload carrying a
``gate_id``; pass that id here with your answer.

Behavior:
- ``gate_id``: the id from the confirmation-required payload.
- ``answer``: your answer IN WORDS (the answer carries NO body
  — the pending entry already stores the adjudicated body and
  every write input, and the write is re-checked at answer
  time: scope, fence, budget, no-op and the admission caps).
  The accepted vocabulary is FROZEN (case-insensitive, shared
  with the gate's classifier):

  * the LEADING VERB decides, and everything AFTER it is
    IGNORED (one optional leading "I " is skipped first) — a
    quoted negation later in the sentence never flips it.
    CONFIRM verbs: confirm / confirms / confirmed / confirming,
    approve / approves / approved, accept / accepts / accepted,
    agree / agrees / agreed, proceed, merge / merged.
    DECLINE verbs: decline / declines / declined / declining,
    reject / rejects / rejected, cancel / cancels / cancelled /
    canceled, abort / aborts / aborted, stop / stops / stopped,
    refuse / refuses / refused, disagree / disagrees /
    disagreed.
  * VERBLESS forms match the FIRST TOKEN ONLY: yes / y / ok /
    okay / approve / approved → CONFIRM; no / n → DECLINE.
  * anything else is UNRECOGNIZED
    (``pok_gate_answer_unrecognized``) — it NEVER defaults to
    accept.
- A CONFIRMING answer executes the pending write; a DECLINING
  answer writes nothing.
- MISSING or UNCLASSIFIABLE answers NEVER default to accept:
  they refuse with a typed code (``pok_gate_answer_required`` /
  ``pok_gate_answer_unrecognized``) and NOTHING is written.
- The gate is OWNER-SCOPED (the agent that made the pending
  write answers it) and expires (``pok_gate_expired``); a
  second answer is an audited no-op
  (``pok_gate_already_answered``).
- A merge whose target is PINNED or CURATED is routed to a
  curator (leader / project-manager).
- ``body_choice`` (None | "candidate" | "proposed") selects which
  body a CONFIRM persists. It is validated BEFORE the pending
  gate is resolved, so an invalid value refuses
  (``pok_gate_body_choice_invalid``) and leaves the gate
  answerable. The selection:
  * "candidate" → the pending (curator's) body.
  * "proposed" → the judge's proposed body (the pending body when
    there is none). REFUSED on an intentional-supersede (fold)
    gate with ``pok_fold_body_choice_forbidden``: the marker
    guarantees losslessness, so accepting a judge rewrite means
    dropping the marker and using a plain pok_upsert.
  * None (the default) → the pending body, EXCEPT an ordinary
    merge ASK keeps the LEGACY behaviour: ``proposed_body or
    body`` (a plain CONFIRM on an ordinary merge ASK still
    persists the JUDGE'S PROPOSAL). This legacy default is
    disclosed, not accidental. An intentional-supersede gate
    NEVER substitutes: it writes the curator's verbatim body.
  - An intentional-supersede (fold) gate whose mint-time target
    baseline is missing (``fold_target_body is None``) refuses with
    ``pok_fold_baseline_missing``: losslessness cannot be proven
    without a mint-time baseline, and the pending gate is spent.
  NOTE: ``body_choice="candidate"`` on an UNMARKED cross-slug
  merge REPLACES the target's body — the target's own facts leave
  the active set unless the candidate carries them.
- ``project_id`` (optional): the TARGET project for a
  NON-SCOPED caller (the front door) — an existing,
  non-default project id. Omit it when your instance is
  project-linked (the scope is then your own project; naming a
  DIFFERENT project refuses with ``pok_scope_conflict``). The
  system-default project refuses either way
  (``pok_default_project``).
"""
    pok_gate_answer._slim_doc_target = True

    @register_tool_category(CATEGORY_NAME)
    @tool
    def pok_curate(
        slug: str,
        pinned: bool | None = None,
        disputed: bool | None = None,
        archived: bool | None = None,
        audience: str | None = None,
        audience_agents: list[str] | None = None,
        source_tier: str | None = None,
        basis: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Curate THIS project's operating knowledge (leader / project-manager ONLY).

        Use tool_help() for details. ``slug`` resolves to THE ROW THAT OWNS IT (the active row, else the most recent archived, else the most recent superseded row -- which the service refuses). Flips (optional, combinable): ``pinned``: core tier, ALWAYS injected first, cap 2 per project (the 3rd pin refuses); ``disputed``: TRUE suppresses ACTIVE injection but stays READABLE via pok_query (re-adding the content under a new slug while disputed is refused); ``archived``: TRUE retires FORWARD-ONLY and REQUIRES a ruled ``basis``; ``audience`` / ``audience_agents``: reclassification (``audience_agents`` REPLACES the default set when non-empty); ``source_tier``: trust-tier reclassification both ways ('curated' = dev-curated immutable reference, rendered in the curated band, cap 2 per view). ``basis`` MUST be one of ``covered-by-surviving-row`` | ``relocated-to-routed-home`` | ``NOW-FALSE`` | ``gate-rejection``: a missing or unknown basis is REFUSED (consolidation happens ONLY under a ruled basis -- never on age, never on access counts alone). ``project_id``: optional TARGET project for a NON-SCOPED caller -- omit when project-linked (a DIFFERENT project refuses ``pok_scope_conflict``, the system-default ``pok_default_project``).
        """
        svc = _service()
        if svc is None:
            return _err(
                "pok_store_unavailable",
                "the POK store is unavailable on this boot — the tool "
                "refuses rather than curating blind",
            )
        project_id, project_name, refusal = _scope(
            project_id, tool_name="pok_curate"
        )
        if refusal is not None:
            return refusal
        # The in-body role gate is ALSO stated here (the service
        # enforces it from the same captured id; the explicit check
        # gives the tool surface its own typed echo).
        if not is_curator(captured_agent_id):
            return _err(
                "pok_curator_required",
                "pok_curate is leader / project-manager only — "
                f"attribution {captured_agent_id!r} is not a curator "
                "(attribution ≠ authorization)",
            )
        # RULED ARCHIVE BASIS (pok-write-gate Phase 1, T1.6): an
        # archive is permitted ONLY under a ruled basis. Validated
        # BEFORE the service call so a missing/unknown basis can never
        # archive a row. Consolidation happens ONLY under a ruled basis
        # — NEVER on age, NEVER on access counts alone
        # (design-amendments-v2 §9).
        if archived is True:
            if not basis or not str(basis).strip():
                return _err(
                    "pok_curate_basis_required",
                    "archiving requires a ruled basis — pass one of "
                    f"{', '.join(POK_ARCHIVE_BASES)}; an archive without "
                    "a basis is refused (consolidation happens only "
                    "under a ruled basis — never on age, never on "
                    "access counts alone)",
                    allowed=list(POK_ARCHIVE_BASES),
                )
            if basis not in POK_ARCHIVE_BASES:
                return _err(
                    "pok_curate_basis_invalid",
                    f"unknown archive basis {basis!r} — allowed bases "
                    f"are {', '.join(POK_ARCHIVE_BASES)}",
                    allowed=list(POK_ARCHIVE_BASES),
                )
        try:
            row = svc.curate(
                project_id=project_id,
                slug=slug,
                agent_id=captured_agent_id,
                pinned=pinned,
                disputed=disputed,
                archived=archived,
                audience=audience,
                audience_agents=audience_agents,
                source_tier=source_tier,
                project_name=project_name,
            )
        except POKError as exc:
            return _err(exc.code, exc.message, **exc.details)
        except Exception as exc:  # noqa: BLE001 — M13
            logger.exception("pok_curate store error")
            return _err("pok_store_error", f"POK store error: {type(exc).__name__}")
        # M12: curate() can return None — guard the dereference.
        if row is None:
            return _err("pok_not_found", f"entry {slug!r} vanished during curate")
        # ── THE RULED ARCHIVE BASIS IS LEDGERED (T8.17) ────────────────
        # The basis used to be validated + echoed but persisted ONLY in
        # the INFO log. It now lands as a LEDGER ROW on the SAME audit
        # surface as the verdict / execution rows, so the ledger alone
        # answers "on what ground was this row retired?" (SC#30).
        # D6 is UNCHANGED: ``pok_curate`` is still not gated — this is
        # a record, not a permission.
        if archived is True and basis:
            append_ledger_row_best_effort(
                engine,
                POKWriteGateLedger(
                    project_id=project_id,
                    gate_id=f"curate:{uuid.uuid4()}",
                    phase="ADMISSION",
                    candidate_slug=row.slug,
                    verdict=None,
                    reason=(
                        f"curator archived {row.slug!r} under the ruled "
                        f"basis {basis!r}"
                    ),
                    judge_explanation=(
                        "the curator's ruled archive basis — consolidation "
                        "happens ONLY under a ruled basis (never on age, "
                        "never on access counts alone)"
                    ),
                    basis=basis,
                    executed=True,
                    executed_by=captured_agent_id or "unknown",
                    agent_id=captured_agent_id or "unknown",
                ),
            )
        logger.info(
            "[POK] curate slug=%s project=%s by=%s "
            "pinned=%s disputed=%s archived=%s audience=%s audience_agents=%s "
            "tier=%s basis=%s",
            row.slug,
            project_id,
            captured_agent_id,
            row.pinned,
            row.disputed,
            row.status,
            row.audience,
            row.audience_agents,
            row.source_tier,
            basis if archived is True else None,
        )
        return {
            "action": "curated",
            "id": row.id,
            "slug": row.slug,
            "pinned": row.pinned,
            "disputed": row.disputed,
            "status": row.status,
            "audience": row.audience,
            "audience_agents": row.audience_agents,
            "source_tier": row.source_tier,
            "basis": basis if archived is True else None,
        }
    pok_curate._full_doc_ = """Curate THIS project's operating knowledge (leader /
project-manager ONLY).

The slug resolves to THE ROW THAT OWNS IT — the active row if
present, else the most recent archived row, else the most
recent superseded row (a dead ancestor the service layer then
refuses); a successor-generation slug still carries its
superseded ancestors under the same slug, but the ancestors
are never the curation target and are never mutated.

Use tool_help() for details. Flips (all optional, combinable):
- ``pinned``: core tier (ALWAYS injected first). Cap 2 per
  project — the 3rd pin refuses naming the current pins.
- ``disputed``: TRUE suppresses ACTIVE injection and marks
  the entry; it stays READABLE via pok_query. Re-adding the
  same content under a new slug while disputed is refused
  (laundering guard).
- ``archived``: TRUE retires the entry. FORWARD-ONLY — an
  archived entry cannot return (write a successor instead).
  **Archiving REQUIRES a ``basis``** — the ruled ground on
  which the row was retired (see below).
- ``audience`` / ``audience_agents``: reclassification /
  curator narrowing. ``audience_agents`` REPLACES the
  audience's default set when non-empty; pass [] to clear
  back to the default set.
- ``source_tier``: trust-tier reclassification, both
  directions ('agent' ↔ 'curated'). 'curated' marks a
  dev-curated immutable reference — it renders in the
  dedicated curated band (cap 2 per view) and requires
  curator authority to supersede.
- ``basis``: THE RULED ARCHIVE BASIS. REQUIRED whenever
  ``archived`` is TRUE, and it MUST be one of:
  ``covered-by-surviving-row`` (a surviving row already
  carries the fact), ``relocated-to-routed-home`` (the fact
  moved to another home), ``NOW-FALSE`` (the rule no longer
  holds), ``gate-rejection`` (the write gate rejected the
  row and the curator cites that rejection). An archive with
  a missing or unknown basis is REFUSED: consolidation
  happens ONLY under a ruled basis — NEVER on age, NEVER on
  access counts alone.
- ``project_id`` (optional): the TARGET project for a
  NON-SCOPED caller (the front door) — an existing,
  non-default project id. Omit it when your instance is
  project-linked (the scope is then your own project; naming a
  DIFFERENT project refuses with ``pok_scope_conflict``). The
  system-default project refuses either way
  (``pok_default_project``).
"""
    pok_curate._slim_doc_target = True

    @register_tool_category(CATEGORY_NAME)
    @tool
    def pok_census(project_id: str | None = None) -> dict:
        """Census THIS project's operating knowledge (leader / project-manager ONLY).

        Use tool_help() for details. Read-only -- the census NEVER writes a row: the per-store metrics, the retrieval legs the librarian trusts, the never-retrieved / never-verified populations, and the ``soft_max`` ceiling it derives with its drift and ``tightening`` state. ``snapshot_at`` is the measurement time every count is tied to (cite the snapshot, never a bare count). ``project_id``: optional TARGET project for a NON-SCOPED caller -- omit when project-linked (a DIFFERENT project refuses ``pok_scope_conflict``, the system-default ``pok_default_project``).
        """
        svc = _service()
        if svc is None:
            return _err(
                "pok_store_unavailable",
                "the POK store is unavailable on this boot — the tool "
                "refuses rather than reading blind",
            )
        project_id, project_name, refusal = _scope(
            project_id, tool_name="pok_census"
        )
        if refusal is not None:
            return refusal
        if not is_curator(captured_agent_id):
            return _err(
                "pok_curator_required",
                "pok_census is leader / project-manager only — "
                f"attribution {captured_agent_id!r} is not a curator "
                "(attribution ≠ authorization)",
            )
        try:
            from ..services.pok_librarian import (  # noqa: PLC0415 — cycle-neutral
                read_soft_max,
                read_store_metrics,
                tightening_decision,
            )

            repo = POKRepository(engine)
            store = read_store_metrics(repo, project_id)
            state = read_soft_max(engine, project_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("pok_census store error")
            return _err(
                "pok_census_error", f"POK census error: {type(exc).__name__}"
            )
        decision = tightening_decision(
            active_count=store.active_count,
            soft_max=state.value if state else None,
        )
        census = {
            "snapshot_at": store.measured_at,
            "project_id": project_id,
            "project_name": project_name,
            "active_count": store.active_count,
            "by_family": dict(sorted(store.by_family.items())),
            "by_author": dict(sorted(store.by_author.items())),
            "by_domain": dict(sorted(store.by_domain.items())),
            "tiers": {
                "pinned": sum(1 for e in store.entries if e.pinned),
                "disputed": sum(1 for e in store.entries if e.disputed),
                "curated": sum(1 for e in store.entries if e.is_curated),
            },
            "populations": {
                "never_retrieved": store.never_retrieved,
                "zero_verify": store.zero_verify,
                "no_family": store.no_family,
            },
            "retrieval": {
                "ledger_total": store.ledger_retrievals,
                "ledger_injection": store.ledger_injections,
                "ledger_query": store.ledger_queries,
                "working_set": store.working_set,
            },
            "verdicts": dict(sorted(store.verdicts.items())),
            "soft_max": state.value if state else None,
            "soft_max_inputs": dict(state.inputs) if state else None,
            "soft_max_drift": dict(state.drift) if state else None,
            "soft_max_computed_at": state.computed_at if state else None,
            "tightening": decision.to_payload(),
        }
        logger.info(
            "[POK] census project=%s active=%d snapshot=%s",
            project_id,
            store.active_count,
            store.measured_at,
        )
        return census
    pok_census._full_doc_ = """Census THIS project's operating knowledge (leader /
project-manager ONLY).

Use tool_help() for details. The census is the READ surface
the POK librarian maintains the store from: the per-store
metrics (shape, families, authors, tiers), the retrieval legs
the librarian TRUSTS (the ledger's retrieval counts, split
query-vs-injection), the never-retrieved / never-verified
populations, the soft max the librarian derives and its drift.

Behavior:
- Read-only: the census NEVER writes a row.
- ``snapshot_at``: the measurement time — every count is tied
  to it (cite the snapshot, never a bare count).
- ``soft_max``: the derived ceiling (or null when the
  librarian has not run yet) + ``tightening``: whether
  admission is currently tightened.
- The metric legs are labelled per-store (telemetry); the
  per-row metrics live in the ledger, not here.
- ``project_id`` (optional): the TARGET project for a
  NON-SCOPED caller (the front door) — an existing,
  non-default project id. Omit it when your instance is
  project-linked (the scope is then your own project; naming a
  DIFFERENT project refuses with ``pok_scope_conflict``). The
  system-default project refuses either way
  (``pok_default_project``).
"""
    pok_census._slim_doc_target = True

    @register_tool_category(CATEGORY_NAME)
    @tool
    def pok_reslug(
        old_slug: str,
        new_slug: str,
        reason: str,
        project_id: str | None = None,
    ) -> dict:
        """Rename one ACTIVE POK entry's slug IN PLACE (leader / project-manager ONLY).

        Use tool_help() for details. ``old_slug`` must resolve to an ACTIVE row (an archived row or a superseded ancestor is refused ``pok_reslug_not_active``); ``new_slug``: kebab-case [a-z0-9-]+, <=44 chars (``pok_slug_invalid`` / ``pok_slug_oversize``; identical to old_slug = ``pok_reslug_noop``; carried by ANY other row = ``pok_slug_collision``); ``reason``: REQUIRED (``pok_reason_required``), stored in the audit note. The row keeps its identity (id, body, digest, status, tier, pin, lineage counters): ONE transaction renames it and appends an EXECUTION ledger row. The rename must not breach admission -- a DIFFERENT family at/over ``limits.pok_family_max`` refuses ``pok_family_full``. After it the entry is findable by the NEW slug only, never by the old one (a curator lookup on the old slug raises ``pok_slug_renamed``, a bare ``pok_not_found`` when no rename note exists; the old slug is FREE for a fresh upsert). ``project_id``: optional TARGET project for a NON-SCOPED caller -- omit when project-linked (a DIFFERENT project refuses ``pok_scope_conflict``, the system-default ``pok_default_project``).
        """
        svc = _service()
        if svc is None:
            return _err(
                "pok_store_unavailable",
                "the POK store is unavailable on this boot — the tool "
                "refuses rather than renaming blind",
            )
        project_id, project_name, refusal = _scope(
            project_id, tool_name="pok_reslug"
        )
        if refusal is not None:
            return refusal
        # The in-body role gate is ALSO stated here (the service
        # enforces it from the same captured id; the explicit check
        # gives the tool surface its own typed echo).
        if not is_curator(captured_agent_id):
            return _err(
                "pok_curator_required",
                "pok_reslug is leader / project-manager only — "
                f"attribution {captured_agent_id!r} is not a curator "
                "(attribution ≠ authorization)",
            )
        # Reason precedence mirrors pok_upsert: store → scope → role →
        # REASON → (slug grammar / collision / family / write).
        if not reason or not reason.strip():
            return _err(
                "pok_reason_required",
                "a reason (the operational claim) is required — state "
                "why this slug is being renamed",
            )
        try:
            row = svc.reslug(
                project_id,
                old_slug,
                new_slug,
                reason,
                agent_id=captured_agent_id,
                project_name=project_name,
            )
        except POKError as exc:
            return _err(exc.code, exc.message, **exc.details)
        except Exception as exc:  # noqa: BLE001 — M13
            logger.exception("pok_reslug store error")
            return _err("pok_store_error", f"POK store error: {type(exc).__name__}")
        logger.info(
            "[POK] reslug old=%s new=%s project=%s by=%s id=%s",
            old_slug,
            new_slug,
            project_id,
            captured_agent_id,
            getattr(row, "id", None),
        )
        return {
            "action": "reslugged",
            "old_slug": old_slug,
            "new_slug": new_slug,
            "id": row.id,
            "slug": row.slug,
            "status": row.status,
        }
    pok_reslug._full_doc_ = """Rename one ACTIVE POK entry's slug IN PLACE (leader /
project-manager ONLY).

Use tool_help() for details. The row keeps its identity — id,
body, content digest, status, trust tier, pin and every lineage
counter are untouched; only its address changes, in ONE
transaction that also appends an append-only audit note
(``EXECUTION`` ledger row: old slug → new slug + your reason,
attributed to you, carrying the unchanged body digest as proof).

Behavior:
- ``old_slug``: the slug to rename. It must resolve to an ACTIVE
  row; an archived row (forward-only) or a superseded ancestor
  (curated through its successor) is refused with
  ``pok_reslug_not_active`` naming the status.
- ``new_slug``: kebab-case ``[a-z0-9-]+``, <=44 chars
  (``pok_slug_invalid`` / ``pok_slug_oversize``). Identical to
  ``old_slug`` → ``pok_reslug_noop``. Carried by ANY other row
  (active, archived or superseded) → ``pok_slug_collision``
  naming the slug: two lineages under one slug would make the
  owner ambiguous.
- ``reason``: REQUIRED (``pok_reason_required``) — the
  operational claim that justifies the rename; it is stored in
  the audit note.
- The rename must not breach admission: if ``new_slug`` belongs
  to a DIFFERENT family and that family is at/over
  ``limits.pok_family_max`` active entries, the call refuses with
  ``pok_family_full`` naming the bound and the family's members.
- OLD SLUG AFTER THE RENAME: the entry is findable by the NEW
  slug and NEVER by the old one. A curator lookup (pok_curate /
  pok_reslug) on the old slug raises ``pok_slug_renamed`` naming
  the new slug (chained renames are followed; a bare
  ``pok_not_found`` is the fallback when no rename note exists).
  The old slug is FREE: a pok_upsert under it creates a FRESH
  row, it does not revive the renamed one.
- ``project_id`` (optional): the TARGET project for a
  NON-SCOPED caller (the front door) — an existing, non-default
  project id. Omit it when your instance is project-linked (the
  scope is then your own project; naming a DIFFERENT project
  refuses with ``pok_scope_conflict``). The system-default
  project refuses either way (``pok_default_project``).

Success payload: {"action": "reslugged", "old_slug", "new_slug",
"id", "slug", "status": "active"}.
"""
    pok_reslug._slim_doc_target = True

    return [
        pok_upsert,
        pok_query,
        pok_curate,
        pok_gate_answer,
        pok_census,
        # LAST: the curator re-slug verb (2026-12-19 front-door ruling,
        # ADJ 2) — appended so every pre-existing positional index
        # (tools[0..4]) is unchanged.
        pok_reslug,
    ]
