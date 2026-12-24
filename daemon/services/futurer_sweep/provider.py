"""THE PROVIDER — the riding block's content, plus its SELF-REGISTRATION.

``build_sweep_block(ctx)`` produces the CONTENT for the riding block
``futurer-sweep``.  It NEVER RAISES: any failure renders
``UNMEASURABLE(<reason>)`` IN PLACE — the spine's report path is
NEVER-RAISES, and a provider that raised would take the whole report down
with it.

THE OUTPUT SHAPE (plan §2.3)
-----------------------------

::

    {
      "state": "ADVISED" | "ADVISED-PARTIAL" | "PENDING" | "STALE"
             | "SUPPRESSED" | "UNARMED" | "UNAVAILABLE",
      "advisory_count":        {value, method, coverage, timestamp},
      "pending_count":         {value, method, coverage, timestamp},
      "provider_failure_count": {value, method, coverage, timestamp},
      "consult_liveness_count": {value, method, coverage, timestamp},
      "subjects": [
        {"subject": {"kind": ..., "id": ...},
         "digest": "<full 64-hex>",
         "advice": {near_future, far_future, quick_win, urgent, can_delay,
                    advantages_and_tradeoffs, pick, confidence},
         "home": {"board_item": ..., "pok_slug": ...},
         "recommendation": "act" | "defer" | "reject"}
      ],
      "source": {"branch": ..., "sha": ...}
    }

THE VALUE-SHAPE RULE — THE PLAN'S OWN TRAP
--------------------------------------------

EVERY numeric leaf lives INSIDE a value block; a bare number is a
forbidden shape (``value_shape.py:123-131`` raises ``ValueShapeError`` on
it).  So ``confidence`` is a STRING token (``"0.72"``), ``pick`` is a
string enum, the digests are strings, and every count is a value block
carrying ALL FOUR of ``{value, method, coverage, timestamp}``.

The branch validators are NOT importable in this live tree, so the
provider carries ITS OWN equivalent conformance check (mirroring the
vendored ``value_shape.py`` shapes) and asserts it on the block it is
about to return.  A block that fails conformance is NOT returned — the
provider renders the failure as ``UNMEASURABLE(<reason>)`` instead.

THE M2 SILENT-DROP GUARD
------------------------

A riding key the spine does not know is DISCARDED SILENTLY by
``render()``.  The provider therefore refuses to emit a block id the
vendored pack does not contain, so the sweep can never be wired into a key
the spine will drop.

**THE OWN-ID EXEMPTION — NAMED AND DELIBERATE.**  The pack's
``RIDING_BLOCK_IDS`` MUST NOT carry this provider's own ``BLOCK_ID``
(the self-reference guard, plan §7.1 M1): the spine adds ``futurer-sweep``
as a SPINE-owned block in leg L1 when it merges, and the provider
registers ITSELF by id (plan §2.2 T4).  Applying the M2 guard to the
provider's own id would therefore refuse the provider's own block — the
"renders zero not one" failure the plan exists to prevent.  So:

* the provider's OWN id is always emittable;
* ANY OTHER id must be in the vendored pack, or it is REFUSED;
* the guard is NOT blanket — an id the pack HAS is not refused.

THE SELF-REGISTRATION
---------------------

Importing this module registers the provider by id:

    register_riding_block(BLOCK_ID, build_sweep_block)

The SPINE never imports the provider — it resolves the block by STRING at
RENDER time (late-bound, so the pre-merge window is safe).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from daemon.services.futurer_sweep import contract_pack
from daemon.services.futurer_sweep.consult import CONSULT_QUEUE_UNREADABLE
from daemon.services.futurer_sweep.flags import sweep_enabled
from daemon.services.futurer_sweep.registry import register_riding_block
from daemon.services.futurer_sweep.subjects import (
    DISPOSITION_UNREADABLE,
    Subject,
    SubjectSource,
    coverage_string,
    select_subjects,
)
from daemon.services.futurer_sweep.writer import (
    ADVICE_PICKS,
    Advice,
    build_pok_slug,
    parse_advice,
)

__all__ = [
    "BLOCK_ID",
    "DISPATCH_METHOD",
    "SOURCE_BRANCH",
    "STATE_ADVISED",
    "STATE_ADVISED_PARTIAL",
    "STATE_PENDING",
    "STATE_STALE",
    "STATE_SUPPRESSED",
    "STATE_UNARMED",
    "STATE_UNAVAILABLE",
    "STATES",
    "SweepContext",
    "SubjectOutcome",
    "SubjectStateReader",
    "build_riding_block",
    "build_sweep_block",
    "derive_state",
    "is_emittable_block_id",
]


#: THIS provider's riding-block id.
BLOCK_ID = contract_pack.BLOCK_ID

#: THE DISPATCH ENTRY POINT — the sync method the provider calls on the
#: consult dispatcher.
#:
#: ⚠️ IT MUST BE A METHOD THE PRODUCTION ``ConsultDispatcher`` REALLY
#: HAS.  The dispatch path is the one the sweep cannot work without, and
#: a name that exists only in a test fake leaves the production path
#: DEAD (the call raises ``AttributeError``, the raise is swallowed, and
#: the sweep can never reach ``ADVISED`` while every test stays green).
#: The constant is the pin: the tests assert it against the REAL class.
DISPATCH_METHOD = "enqueue_nowait"

#: The branch the contract was vendored from.
SOURCE_BRANCH = "origin/feature/learning-engine"

#: The seven states (plan §5.3).
STATE_ADVISED = "ADVISED"
STATE_ADVISED_PARTIAL = "ADVISED-PARTIAL"
STATE_PENDING = "PENDING"
STATE_STALE = "STALE"
STATE_SUPPRESSED = "SUPPRESSED"
STATE_UNARMED = "UNARMED"
STATE_UNAVAILABLE = "UNAVAILABLE"

#: Every state, in the plan's order.
STATES: tuple[str, ...] = (
    STATE_ADVISED,
    STATE_ADVISED_PARTIAL,
    STATE_PENDING,
    STATE_STALE,
    STATE_SUPPRESSED,
    STATE_UNARMED,
    STATE_UNAVAILABLE,
)

#: The rendering of an absent section, in the spine's accepted form.
UNMEASURABLE_TEMPLATE = "UNMEASURABLE(%s)"

#: The typed refusal of the M2 guard.
UNKNOWN_BLOCK_ID = "UNKNOWN_BLOCK_ID"

#: The typed status a stalled consult records.
CONSULT_STALLED = "CONSULT_STALLED"


# ── the context + the state reader ─────────────────────────────────────────


@dataclass
class SubjectOutcome:
    """What is known about ONE subject at render time."""

    subject: Subject
    landed: bool = False
    pending: bool = False
    advice: dict[str, str] | None = None
    board_item_id: str | None = None


class SubjectStateReader(Protocol):
    """Reads the per-subject landing state (the persisted advice)."""

    def read(
        self, subjects: Sequence[Subject], *, batch_id: str
    ) -> list[SubjectOutcome]:  # pragma: no cover — protocol
        ...


@dataclass
class SweepContext:
    """The provider's inputs (plan §2.3)."""

    project_id: str = ""
    batch_id: str = ""
    timestamp: str = ""
    report_route: str = ""
    armed: bool = False
    subjects: Sequence[Subject] | None = None
    sources: Sequence[SubjectSource] | None = None
    state_reader: SubjectStateReader | None = None
    consult_dispatcher: Any | None = None
    consult_state_reader: Any | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# ── the conformance (the provider's own) ───────────────────────────────────

#: The value-block fields — the spine's four (``value_shape.py:44``).
_VALUE_FIELDS = ("value", "method", "coverage", "timestamp")

#: The credential shapes, mirrored from the vendored ``value_shape.py``
#: (``_SECRET_VALUE_PATTERNS``) — the provider carries its OWN copy
#: because the branch module is not importable here.  The vendored bytes
#: are watched by the M1a PACK-INTEGRITY leg, so a change to the branch's
#: shapes is caught there.
_SECRET_PATTERNS: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    ("provider-key-shape", re.compile(r"\bsk-[A-Za-z0-9_\-]{6,}")),
    ("github-token-shape", re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{16,}")),
    ("gitlab-token-shape", re.compile(r"(?<![A-Za-z0-9])glpat-[A-Za-z0-9_\-]{14,}")),
    ("slack-token-shape", re.compile(r"(?<![A-Za-z0-9])xox[baprs]-[A-Za-z0-9\-]{8,}")),
    ("aws-access-key-shape", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "jwt-shape",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{4,}\.[A-Za-z0-9_\-]{8,}"),
    ),
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "credential-bearing-uri",
        re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s:/@]+:[^\s/@]+@"),
    ),
    (
        "absolute-host-path",
        re.compile(
            r"(?<![\w.:])/(?:home|root|usr|var|etc|opt|mnt|srv|tmp|Users|Volumes)"
            r"(?:/[\w.\-+]+)+"
        ),
    ),
)

#: The generic opaque-token rule's minimum run length (the vendored
#: ``value_shape.py``'s ``OPAQUE_TOKEN_MIN_LEN``).
_OPAQUE_TOKEN_MIN_LEN = 32
_OPAQUE_TOKEN_RUN_RE = re.compile(
    r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{%d,}(?![A-Za-z0-9_\-])" % _OPAQUE_TOKEN_MIN_LEN
)


class ConformanceError(ValueError):
    """The produced block violates the value-shape or secret-free rule."""


def _walk_value_shape(node: Any, path: str, inside: bool) -> None:
    if isinstance(node, dict):
        has_any = any(field in node for field in _VALUE_FIELDS)
        has_all = all(field in node for field in _VALUE_FIELDS)
        if has_any and not has_all:
            raise ConformanceError(
                "mapping at %s carries value fields but is missing %s"
                % (path, [f for f in _VALUE_FIELDS if f not in node])
            )
        if has_all:
            method = node.get("method")
            if not isinstance(method, str) or not method.strip():
                raise ConformanceError(
                    "value block at %s has no read site in `method`" % path
                )
        for key, child in node.items():
            _walk_value_shape(child, "%s.%s" % (path, key), has_all)
        return
    if isinstance(node, (list, tuple)):
        for index, child in enumerate(node):
            _walk_value_shape(child, "%s[%d]" % (path, index), inside)
        return
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)) and not inside:
        raise ConformanceError(
            "bare number at %s — every numeric field is rendered as "
            "(value, method, coverage, timestamp)" % path
        )


def _opaque_token_hit(text: str) -> str | None:
    """The mixed-case opaque-token run in ``text``, or None."""
    for match in _OPAQUE_TOKEN_RUN_RE.finditer(text):
        run = match.group(0)
        if (
            any(char.isdigit() for char in run)
            and any(char.isupper() for char in run)
            and any(char.islower() for char in run)
        ):
            return run
    return None


def _walk_secret_free(node: Any, path: str) -> None:
    if isinstance(node, dict):
        for key, child in node.items():
            _walk_secret_free(child, "%s.%s" % (path, key))
        return
    if isinstance(node, (list, tuple)):
        for index, child in enumerate(node):
            _walk_secret_free(child, "%s[%d]" % (path, index))
        return
    if not isinstance(node, str):
        return
    for rule, pattern in _SECRET_PATTERNS:
        if pattern.search(node):
            raise ConformanceError(
                "%s matches the %s rule — the block carries names and digests "
                "only" % (path, rule)
            )
    if _opaque_token_hit(node) is not None:
        raise ConformanceError(
            "%s carries an opaque token — the block carries names and digests "
            "only" % path
        )


def assert_conformant(block: Any) -> None:
    """Assert the block obeys the VALUE-SHAPE and the SECRET-FREE rule."""
    _walk_value_shape(block, "$", False)
    _walk_secret_free(block, "$")


# ── the M2 guard ───────────────────────────────────────────────────────────


def is_emittable_block_id(block_id: str) -> bool:
    """May the provider emit content for ``block_id``?

    The provider's OWN id is always emittable (the self-reference exemption
    — see the module docstring).  ANY other id must be in the vendored
    pack, or it would be silently dropped by the spine's ``render()``.
    """
    if not block_id:
        return False
    if block_id == BLOCK_ID:
        return True
    return block_id in contract_pack.RIDING_BLOCK_IDS


def _refusal(block_id: str, reason: str) -> dict[str, Any]:
    """The refusal mapping — the M2 guard's answer, never a raise."""
    return {
        "state": STATE_UNAVAILABLE,
        "unmeasurable": UNMEASURABLE_TEMPLATE % reason,
        "refused_block_id": block_id,
        "advisory_count": _unmeasurable_block(reason, "provider_failures_in_batch"),
        "pending_count": _unmeasurable_block(reason, "consults_enqueued_in_batch"),
        "provider_failure_count": _unmeasurable_block(
            reason, "provider_failures_in_batch"
        ),
        "consult_liveness_count": _unmeasurable_block(
            reason, "consults_landed_in_batch"
        ),
        "subjects": [],
        "source": {"branch": SOURCE_BRANCH, "sha": contract_pack.SOURCE_SHA},
    }


# ── the state machine ──────────────────────────────────────────────────────


def derive_state(
    *,
    total: int,
    advisory: int,
    pending: int,
    armed: bool,
    stalled: bool = False,
) -> str:
    """The block's state — the plan's decision table, made explicit.

    ==========================  ===========================================
    condition                   state
    ==========================  ===========================================
    not armed                   ``UNARMED``
    no subjects at all          ``SUPPRESSED`` (nothing open to advise on)
    a consult older than one    ``STALE``
    report interval
    every subject advised       ``ADVISED``
    some subjects advised       ``ADVISED-PARTIAL``
    none advised, some pending  ``PENDING``
    none advised, none pending  ``SUPPRESSED`` (the digests are unchanged)
    ==========================  ===========================================
    """
    if not armed:
        return STATE_UNARMED
    if total <= 0:
        return STATE_SUPPRESSED
    if stalled:
        return STATE_STALE
    if advisory >= total:
        return STATE_ADVISED
    if advisory > 0:
        return STATE_ADVISED_PARTIAL
    if pending > 0:
        return STATE_PENDING
    return STATE_SUPPRESSED


# ── the value blocks ───────────────────────────────────────────────────────


def _value_block(
    value: Any, method: str, coverage: str, timestamp: str
) -> dict[str, Any]:
    """One value block — ALL FOUR fields, always."""
    return {
        "value": value,
        "method": method,
        "coverage": coverage,
        "timestamp": timestamp,
    }


def _unmeasurable_block(reason: str, method: str, timestamp: str = "") -> dict[str, Any]:
    """A value block for a measurement that could NOT be taken.

    The value carries the spine's accepted ``UNMEASURABLE(<reason>)`` form
    and the coverage names the reason — a fabricated number is the
    false-dark this lane exists to prevent.
    """
    return _value_block(
        UNMEASURABLE_TEMPLATE % reason,
        method,
        DISPOSITION_UNREADABLE if reason == DISPOSITION_UNREADABLE else reason,
        timestamp,
    )


def _advice_mapping(advice: Mapping[str, str] | None) -> dict[str, str]:
    """The eight advice parts — every value a STRING."""
    pick = (advice or {}).get("pick") or "defer"
    if pick not in ADVICE_PICKS:
        pick = "defer"
    out = {
        "near_future": str((advice or {}).get("near_future") or ""),
        "far_future": str((advice or {}).get("far_future") or ""),
        "quick_win": str((advice or {}).get("quick_win") or ""),
        "urgent": str((advice or {}).get("urgent") or ""),
        "can_delay": str((advice or {}).get("can_delay") or ""),
        "advantages_and_tradeoffs": str(
            (advice or {}).get("advantages_and_tradeoffs") or ""
        ),
        "pick": pick,
        "confidence": str((advice or {}).get("confidence") or "0.00"),
    }
    return out


# ── the block producer ─────────────────────────────────────────────────────


def build_sweep_block(ctx: SweepContext) -> Mapping[str, Any]:
    """The CONTENT for the riding block ``futurer-sweep``.  NEVER RAISES.

    Any failure renders ``UNMEASURABLE(<reason>)`` IN PLACE — the spine's
    report path is NEVER-RAISES and a provider that raised would take the
    whole report down with it.
    """
    try:
        return _build_sweep_block(ctx)
    except Exception as exc:  # noqa: BLE001 — a failure is DATA
        reason = "%s: %s" % (type(exc).__name__, exc)
        return _refusal(BLOCK_ID, reason)


def build_riding_block(block_id: str, ctx: SweepContext) -> Mapping[str, Any]:
    """The M2-guarded entry: emit for ``block_id``, or REFUSE.

    A block id the vendored pack does not contain would be SILENTLY
    DISCARDED by the spine's ``render()``, so the provider refuses it
    rather than producing content that disappears without a trace.
    """
    if not is_emittable_block_id(block_id):
        return _refusal(block_id, "%s(%s)" % (UNKNOWN_BLOCK_ID, block_id))
    return build_sweep_block(ctx)


def _build_sweep_block(ctx: SweepContext) -> Mapping[str, Any]:
    timestamp = str(ctx.timestamp or "")
    armed = bool(ctx.armed) or sweep_enabled()
    failures: list[str] = []

    if not armed:
        return _unmeasurable_state_block(
            STATE_UNARMED,
            "the futurer sweep is not armed",
            timestamp,
            failures,
        )

    # ── the subjects ─────────────────────────────────────────────────────
    selection = None
    subjects: list[Subject] = list(ctx.subjects or [])
    if not ctx.subjects:
        if ctx.sources:
            selection = select_subjects(ctx.sources)
            subjects = list(selection.subjects)
            if selection.disposition:
                failures.append(selection.disposition)
        else:
            failures.append("NO_SUBJECT_SOURCES")

    # ── the per-subject landing state ────────────────────────────────────
    outcomes: list[SubjectOutcome] = []
    if ctx.state_reader is not None and subjects:
        try:
            outcomes = list(ctx.state_reader.read(subjects, batch_id=ctx.batch_id))
        except Exception as exc:  # noqa: BLE001 — a failed read is DATA
            failures.append("STATE_READ_FAILED(%s)" % type(exc).__name__)
            outcomes = []
    elif subjects:
        # No state reader: nothing can be observed as landed, so every
        # subject is OUTSTANDING.  Claiming "advised" without evidence
        # would be the false-dark this lane exists to prevent.
        outcomes = [SubjectOutcome(subject=subject, pending=True) for subject in subjects]

    # ── the consult dispatch (never blocks the tick) ──────────────────────
    dispatch_outcome = None
    dispatch_status = ""
    dispatch_failed = False
    if ctx.consult_dispatcher is not None:
        # A hand-off that failed AFTER this block was rendered is
        # surfaced by the NEXT tick — never swallowed.
        background_error = getattr(ctx.consult_dispatcher, "last_dispatch_error", None)
        if callable(background_error):
            recorded = background_error()
            if recorded:
                failures.append("CONSULT_DISPATCH_BACKGROUND_FAILED(%s)" % recorded)
                dispatch_failed = True
    if ctx.consult_dispatcher is not None and subjects:
        dispatch_method = getattr(ctx.consult_dispatcher, DISPATCH_METHOD, None)
        if dispatch_method is None:
            # The dispatcher does not carry the sync entry point, so the
            # consult CANNOT be dispatched.  A NAMED unknown — never a
            # silent zero that would read as "nothing is pending".
            failures.append("CONSULT_DISPATCH_METHOD_MISSING(%s)" % DISPATCH_METHOD)
            dispatch_failed = True
        else:
            try:
                dispatch_outcome = dispatch_method(
                    subjects, batch_id=ctx.batch_id, timestamp=timestamp
                )
            except Exception as exc:  # noqa: BLE001 — a refused dispatch is DATA
                failures.append("CONSULT_DISPATCH_FAILED(%s)" % type(exc).__name__)
                dispatch_outcome = None
                dispatch_failed = True
            if dispatch_outcome is not None:
                dispatch_status = str(getattr(dispatch_outcome, "status", "") or "")
                if not getattr(dispatch_outcome, "enqueued", False) and not getattr(
                    dispatch_outcome, "scheduled", False
                ):
                    # The dispatch did NOT happen and did NOT raise: the
                    # dispatcher names WHY, and the block must say so
                    # instead of claiming "nothing is pending".
                    failures.append(
                        "CONSULT_NOT_ENQUEUED(%s)" % (dispatch_status or "UNKNOWN")
                    )
                    dispatch_failed = True

    # ── the counters ─────────────────────────────────────────────────────
    advisory = [outcome for outcome in outcomes if outcome.landed]
    pending = [outcome for outcome in outcomes if outcome.pending and not outcome.landed]
    advisory_count = len(advisory)
    pending_count = len(pending)

    # ── the consult liveness (the rot path) ──────────────────────────────
    consult_state = None
    consult_unknown_reason = None
    if ctx.consult_state_reader is not None:
        try:
            consult_state = ctx.consult_state_reader()
        except Exception as exc:  # noqa: BLE001 — a failed read is DATA
            failures.append("CONSULT_STATE_READ_FAILED(%s)" % type(exc).__name__)
            consult_state = None
    if consult_state is not None and not getattr(consult_state, "readable", True):
        # The queue could not be read: the counters are UNKNOWN, never
        # zero (M12).  The named unknown reaches the block.
        consult_unknown_reason = str(
            getattr(consult_state, "unknown_reason", "") or CONSULT_QUEUE_UNREADABLE
        )
        failures.append(consult_unknown_reason)

    enqueued = int(getattr(consult_state, "enqueued", 0) or 0)
    landed_consults = int(getattr(consult_state, "landed", 0) or 0)
    if consult_unknown_reason:
        liveness = None
        liveness_reason = consult_unknown_reason
    else:
        liveness = (float(landed_consults) / float(enqueued)) if enqueued else None
        liveness_reason = "the batch enqueued no consult"
    stalled = bool(getattr(consult_state, "stalled", False)) or bool(
        getattr(ctx, "extra", {}).get("stalled", False)
    )

    total = len(subjects)
    state = derive_state(
        total=total,
        advisory=advisory_count,
        pending=pending_count,
        stalled=stalled,
        armed=True,
    )
    if failures and state in (STATE_ADVISED, STATE_SUPPRESSED):
        state = STATE_ADVISED_PARTIAL if advisory_count else STATE_UNAVAILABLE
    if dispatch_failed and state in (STATE_PENDING, STATE_STALE):
        # The consult was NOT dispatched, so "advice pending" would be a
        # LIE — nothing is in flight.  The block says it could not
        # dispatch instead of claiming "advice is on its way".
        state = STATE_UNAVAILABLE
    if state == STATE_UNAVAILABLE:
        return _unavailable_block(
            "; ".join(failures) or "the sweep could not produce advice for this batch",
            timestamp,
            failures,
        )

    # ── the coverage ─────────────────────────────────────────────────────
    eligible = None
    if selection is not None:
        eligible = sum(
            read.eligible or 0 for read in selection.census if read.eligible is not None
        )
        if any(read.unreadable for read in selection.census):
            eligible = None
    coverage = coverage_string(total, eligible) if eligible is not None else None
    coverage_value = coverage if coverage is not None else DISPOSITION_UNREADABLE

    provider_failure_count = len(failures)

    block: dict[str, Any] = {
        "state": state,
        "advisory_count": _value_block(
            advisory_count, "consults_landed_in_batch", coverage_value, timestamp
        ),
        "pending_count": _value_block(
            pending_count, "consults_enqueued_in_batch", coverage_value, timestamp
        ),
        "provider_failure_count": _value_block(
            provider_failure_count, "provider_failures_in_batch", "1.00", timestamp
        ),
        "consult_liveness_count": (
            _value_block(
                round(liveness, 2), "consults_landed_in_batch", "1.00", timestamp
            )
            if liveness is not None
            else _unmeasurable_block(
                liveness_reason, "consults_landed_in_batch", timestamp
            )
        ),
        "subjects": [
            {
                "subject": {"kind": outcome.subject.kind, "id": outcome.subject.id},
                "digest": outcome.subject.digest,
                "advice": _advice_mapping(outcome.advice),
                "home": {
                    "board_item": outcome.board_item_id or outcome.subject.id,
                    "pok_slug": build_pok_slug(
                        outcome.subject.kind, outcome.subject.id
                    ),
                },
                "recommendation": _advice_mapping(outcome.advice)["pick"],
            }
            for outcome in advisory
        ],
        "source": {"branch": SOURCE_BRANCH, "sha": contract_pack.SOURCE_SHA},
    }
    if failures:
        block["failures"] = sorted(failures)
    if stalled:
        # The typed status a stalled consult carries — the rot path's
        # visible signal (plan §5.3).
        block["consult_status"] = CONSULT_STALLED
    if dispatch_status:
        # The dispatch's own typed status — e.g. the SCHEDULED hand-off,
        # whose landing is not yet known.  Visible, so a reader can tell
        # "a consult is on its way" from "nothing was dispatched".
        block["consult_dispatch_status"] = dispatch_status

    # ── the conformance gate ─────────────────────────────────────────────
    try:
        assert_conformant(block)
    except ConformanceError as exc:
        return _unavailable_block(
            "the produced block violates the report contract (%s)" % exc, timestamp, failures
        )
    return block


def _unmeasurable_state_block(
    state: str,
    reason: str,
    timestamp: str,
    failures: Sequence[str] = (),
) -> dict[str, Any]:
    """A block whose measurement could NOT be taken — the failure form.

    The state names WHY (UNARMED / UNAVAILABLE) and every counter renders
    the spine's accepted ``UNMEASURABLE(<reason>)`` form IN PLACE — an
    absent section is never omitted, because an omitted section reads as
    "not applicable", which is a different claim.
    """
    block: dict[str, Any] = {
        "state": state,
        "unmeasurable": UNMEASURABLE_TEMPLATE % reason,
        "advisory_count": _unmeasurable_block(reason, "consults_landed_in_batch", timestamp),
        "pending_count": _unmeasurable_block(
            reason, "consults_enqueued_in_batch", timestamp
        ),
        "provider_failure_count": _unmeasurable_block(
            reason, "provider_failures_in_batch", timestamp
        ),
        "consult_liveness_count": _unmeasurable_block(
            reason, "consults_landed_in_batch", timestamp
        ),
        "subjects": [],
        "source": {"branch": SOURCE_BRANCH, "sha": contract_pack.SOURCE_SHA},
    }
    if failures:
        block["failures"] = sorted(failures)
    return block


def _unavailable_block(
    reason: str, timestamp: str, failures: Sequence[str] = ()
) -> dict[str, Any]:
    """The UNMEASURABLE block — the failure form."""
    return _unmeasurable_state_block(
        STATE_UNAVAILABLE, reason, timestamp, failures
    )


# ── the SELF-REGISTRATION (plan §2.2 T4) ───────────────────────────────────

#: The provider registers ITSELF by id when this module is imported.  The
#: spine NEVER imports the provider — it resolves the block by STRING at
#: render time (late-bound ⇒ the pre-merge window is safe).
register_riding_block(BLOCK_ID, build_sweep_block)
