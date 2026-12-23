"""``errors`` — the envelope producer and the event-payload allow-list.

Contract: architecture-recommendation.md §4.3 (the typed-error contract
+ the key set + the negative space), §4.5 (the durable event + its
payload key set), §15 B2 (the envelope key set), §15 B3 (the event
payload key set), §15 B10 (the message clause), phase2-plan.md T16 /
T17 / T23.

**One producer, two surfaces** (arch §8.1): the bash lane's return
string IS the envelope; the proc lane renders a ``ram_breach:`` line
+ a flat ``ram_killed: true`` from the same payload.

**The key sets are ORDERED and EXACT** — the allow-list is enforced AT
THE PRODUCER because the event bus persists ``data`` UNSANITIZED
(``event_bus.py:174-181``): a key that is not on the list is never
copied, and no code path may mutate the returned dict before it
reaches ``EventBus.create_event``.

**The negative space (§4.3 / T17).**  The envelope and the event
payload carry USAGE NUMBERS ONLY.  Forbidden in any form: command /
argv INCLUDING hashes (argv carries secrets; a hash is a brute-force
oracle and the sanitized form still leaks the ``--flag value``
residual) · env keys or values (a live child's ``/proc/<pid>/environ``
holds plaintext resolved secrets) · stdout/stderr · secret ids ·
per-member pid lists / RSS breakdowns · host paths / hostnames /
workdir · exception reprs.  ``message`` is FIXED TEXT with numeric
interpolation only.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Optional

from .verdict import LANE_BASH, LANE_PROC, SpawnRecord, STATE_KILLED

# ── The envelope key set (§15 B2 — ordered, exact) ─────────────────────────

#: The envelope key set, in order.  ``rearm_threshold_bytes`` sits
#: IMMEDIATELY AFTER ``limit_bytes`` so the configured ceiling and the
#: enforced trigger threshold read together (§15 B2).
ENVELOPE_KEYS: tuple[str, ...] = (
    "ok",
    "code",
    "surface",
    "reason",
    "limit_bytes",
    "rearm_threshold_bytes",
    "observed_peak_bytes",
    "peak_is_lower_bound",
    "poll_interval_ms",
    "metric",
    "trigger_metric",
    "confirmed_pss_bytes",
    "under_report_bound_bytes",
    "pid",
    "pgid",
    "tree_complete",
    "members_total",
    "members_killable",
    "members_unreachable",
    "grace_ms",
    "killed_at",
    "ram_breach_observed",
    "coincident_timeout",
    "timeout_seconds",
    # ── The 2026-12-08 tool-level keys (D4) — the 25 original keys keep
    # their relative order and the MESSAGE stays LAST (the house shape:
    # the 3-key prefix, then the numerics, then the message tail). ──
    "containment",
    "unit",
    "ceiling_source",
    "budget",
    # ── The measured-anchored ledger keys (v0.32.49, §5.1) — inserted
    # AFTER ``budget`` and BEFORE ``capability`` (the 2026-12-08 D4
    # group stays contiguous; the 3-key prefix and the message tail
    # stay in place).  30 → 36 keys. ──
    "ts",
    "ts_iso",
    "reservation_bytes",
    "measured_bytes",
    "admission_floor_bytes",
    "budget_kind",
    # ── addendum 3 — the refusal's capability classification + platform ──
    "capability",
    # ── C2 — the refusal's HOLDER view: WHO was holding the fleet when
    # this admission was refused (the TOP holders by paper, descending).
    # The kill envelope carries the SAME keys (empty — a kill has no
    # fleet-wide view); the shape stays uniform.  36 → 38 keys. ──
    "holders_total",
    "holders",
    "message",
)

# ── The event payload key set (§15 B3 — ordered, exact) ────────────────────

#: The envelope key set + EXACTLY four event-only keys: ``trigger``
#: (the fail-open discriminator), ``state`` (the transition),
#: ``tracking_id`` and ``breach_at``.
EVENT_ONLY_KEYS: tuple[str, ...] = (
    "trigger",
    "state",
    "tracking_id",
    "breach_at",
    # ── The 2026-12-08 addition — the work/job reference, so a kill can
    # be attributed to the work that caused it. ──
    "job_ref",
)

EVENT_PAYLOAD_KEYS: tuple[str, ...] = ENVELOPE_KEYS + EVENT_ONLY_KEYS

# ── The vocabulary ─────────────────────────────────────────────────────────

#: The envelope's code — the SAME string as ``EventKind
#: .RAM_LIMIT_EXCEEDED`` (§17.1).
RAM_LIMIT_EXCEEDED_CODE = "ram_limit_exceeded"

#: The surfaces.  Both strings are PINNED by the contract (arch §2 DQ6:
#: ``surface="bash.exec"|"proc.exec"``; plan-overview.md:481) — the
#: proc lane's surface is ``proc.exec``, NOT a tool-name variant.
SURFACE_BY_LANE: dict[str, str] = {
    LANE_BASH: "bash.exec",
    LANE_PROC: "proc.exec",
}

DEFAULT_SURFACE = SURFACE_BY_LANE[LANE_BASH]

#: The message clause (§15 B10 — AMENDED: "the resolved ceiling").
#: FIXED TEXT with numeric interpolation only — there is NO argv
#: interpolation path.  (The pinned string, verbatim:)
#: "The enforced trigger threshold was {threshold_mib} MiB (the resolved
#: ceiling is {limit_mib} MiB); when the summed-RSS metric over-counts
#: shared pages the threshold is re-armed above the ceiling and the kill
#: decision is always made on the shared-page total."
MESSAGE_TEMPLATE = (
    "The enforced trigger threshold was {threshold_mib} MiB (the resolved "
    "ceiling is {limit_mib} MiB); when the summed-RSS metric over-counts "
    "shared pages the threshold is re-armed above the ceiling and the kill "
    "decision is always made on the shared-page total."
)

#: Bytes per MiB.
MIB = 1024 * 1024

# ── The measured-anchored envelope vocabulary (v0.32.49, §5.1) ──────────────

#: The ceiling_source a BUDGET refusal carries: it describes the
#: REFUSAL (the fleet/lane budget refused the admission), not a
#: ceiling derivation — admissions keep ``"mem-available"``/the
#: explicit sources.
CEILING_SOURCE_FLEET_BUDGET = "fleet-budget"

#: The containment value a BUDGET refusal carries: NOTHING was armed.
#: ``"unavailable"`` stays reserved for the enforcer-absent refusal —
#: a different fact (a capability was required and is absent).
CONTAINMENT_NONE = "none"

#: Which term produced a budget refusal (§5.1 ``budget_kind``):
#: the MEASURED usage alone exhausted the fleet, or the PROJECTION
#: paper (margins + provisional) saturated it, or the ledger state was
#: INCONSISTENT.
BUDGET_KIND_MEASURED = "measured"
BUDGET_KIND_PROJECTION = "projection"
BUDGET_KIND_INCONSISTENT = "inconsistent"

#: The closed ``budget_kind`` vocabulary — pinned with the envelope.
BUDGET_KINDS: tuple[str, ...] = (
    BUDGET_KIND_MEASURED,
    BUDGET_KIND_PROJECTION,
    BUDGET_KIND_INCONSISTENT,
)

#: The refusal reasons that a BUDGET TERM produced — the ONLY refusals
#: that may carry a ``budget_kind``.  A refusal by ANY other reason
#: (the tripwire's ``unit-spawn-refused``, the enforcer-absent
#: ``containment-unavailable``) is NOT a budget decision: it must never
#: claim a budget term, or the envelope would read as "the projection
#: paper produced this refusal" — FALSE.
#:
#: The literals mirror ``reasons.py`` (``REASON_BUDGET_EXHAUSTED`` /
#: ``REASON_BUDGET_RESERVATION_SATURATED``) and ``budget.py``
#: (``REASON_BUDGET_INCONSISTENT``) — the same idiom as
#: ``PRE_SPAWN_REFUSAL_REASONS`` below.  They are NOT imported: this
#: module is the envelope producer and must not depend on the ledger.
BUDGET_REFUSAL_REASONS: frozenset = frozenset(
    {
        "budget-exhausted",
        "budget-reservation-saturated",
        "budget-inconsistent",
    }
)


def epoch_to_iso(epoch_seconds: float) -> str:
    """An epoch float → an ISO-8601 UTC string (the ``ts_iso`` shape).

    PUBLIC (v0.32.54): the guard's SPAWN log line publishes the SAME
    ``ts_iso`` shape as the kill envelope, so the two surfaces can never
    drift — one formatter, two publishers.
    """
    return (
        datetime.fromtimestamp(float(epoch_seconds), tz=timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


#: The historical private spelling — the SAME function (one
#: implementation, two names).
_epoch_to_iso = epoch_to_iso


def budget_int(budget: Optional[dict], key: str, default: int = 0) -> int:
    """An int out of the budget block (``None``/missing ⇒ the default).

    PUBLIC (v0.32.54): the spawn log line reads the budget block with
    the SAME reader the envelope uses.
    """
    try:
        value = (budget or {}).get(key)
    except AttributeError:
        return int(default)
    if value is None:
        return int(default)
    return int(value)


#: The historical private spelling — the SAME function.
_budget_int = budget_int


def _budget_str(budget: Optional[dict], key: str, default: str = "") -> str:
    """A str out of the budget block (``None``/missing ⇒ the default)."""
    try:
        value = (budget or {}).get(key)
    except AttributeError:
        return str(default)
    if value is None:
        return str(default)
    return str(value)


def budget_kind_of(budget: Optional[dict]) -> str:
    """The CLAMPED ``budget_kind`` out of a budget block.

    ``""`` when the block carries no kind, or a kind OUTSIDE the closed
    vocabulary (``BUDGET_KINDS``): a garbage kind is never published —
    the vocabulary is closed and the sentinel is the only other value.
    """
    kind = _budget_str(budget, "budget_kind", "")
    return kind if kind in BUDGET_KINDS else ""


def surface_for_lane(lane: Optional[str]) -> str:
    """The surface string for a lane."""
    if lane and lane in SURFACE_BY_LANE:
        return SURFACE_BY_LANE[lane]
    return DEFAULT_SURFACE


def _mib(value_bytes: int) -> int:
    """Bytes → MiB (rounded down) for the message clause."""
    return int(value_bytes) // MIB


def build_message(record: SpawnRecord) -> str:
    """The FIXED message clause with numeric interpolation only."""
    threshold = record.effective_threshold_bytes
    return MESSAGE_TEMPLATE.format(
        threshold_mib=_mib(threshold),
        limit_mib=_mib(record.ceiling_bytes),
    )


def build_ram_envelope_payload(
    record: SpawnRecord,
    *,
    code: str = RAM_LIMIT_EXCEEDED_CODE,
    surface: Optional[str] = None,
    ram_breach_observed: bool = False,
    coincident_timeout: bool = False,
    timeout_seconds: Optional[float] = None,
    message: Optional[str] = None,
) -> dict[str, Any]:
    """The envelope payload — EXACTLY the §15 B2 key set, in order.

    One producer, two surfaces: the bash lane returns this as the
    whole string; the proc lane renders lines from it.
    """
    stamp = (
        float(record.killed_at)
        if getattr(record, "killed_at", None) is not None
        else (
            float(record.breach_at)
            if getattr(record, "breach_at", None) is not None
            else time.time()
        )
    )
    payload: dict[str, Any] = {
        "ok": False,
        "code": code,
        "surface": surface if surface is not None else surface_for_lane(record.lane),
        "reason": record.reason,
        "limit_bytes": record.ceiling_bytes,
        "rearm_threshold_bytes": record.rearm_threshold_bytes,
        "observed_peak_bytes": record.observed_peak_bytes,
        "peak_is_lower_bound": record.peak_is_lower_bound,
        "poll_interval_ms": record.poll_interval_ms,
        "metric": record.metric,
        "trigger_metric": record.trigger_metric,
        "confirmed_pss_bytes": record.confirmed_pss_bytes,
        "under_report_bound_bytes": record.under_report_bound_bytes,
        "pid": record.pid,
        "pgid": record.pgid,
        "tree_complete": record.tree_complete,
        "members_total": record.members_total,
        "members_killable": record.members_killable,
        "members_unreachable": record.members_unreachable,
        "grace_ms": record.grace_ms,
        "killed_at": record.killed_at,
        "ram_breach_observed": ram_breach_observed,
        "coincident_timeout": coincident_timeout,
        "timeout_seconds": timeout_seconds,
        # ── D4 — the containment + budget facts ──
        "containment": getattr(record, "containment", "tracked"),
        "unit": getattr(record, "unit", None),
        "ceiling_source": getattr(record, "ceiling_source", ""),
        "budget": dict(getattr(record, "budget", {}) or {}),
        # ── The measured-anchored truth keys (v0.32.49, §5.1) ──
        # ``ts``: the breach time when the record has one, else the
        # build time — every payload is orderable.
        "ts": stamp,
        "ts_iso": _epoch_to_iso(stamp),
        "reservation_bytes": int(
            getattr(record, "reservation_bytes", 0) or 0
        ),
        # The record's OWN measured truth (the kill's observed peak).
        "measured_bytes": int(getattr(record, "observed_peak_bytes", 0) or 0),
        "admission_floor_bytes": _budget_int(
            getattr(record, "budget", None), "admission_floor_bytes", 0
        ),
        "budget_kind": BUDGET_KIND_MEASURED,
        "capability": getattr(record, "capability", ""),
        # ── C2 — the holder view ──
        # The KILL envelope has no fleet-wide holder view (the guard's
        # per-record projection is all it has) ⇒ the keys are present and
        # EMPTY.  The shape stays uniform across the two envelopes.
        "holders_total": 0,
        "holders": "",
        "message": message if message is not None else build_message(record),
    }
    assert tuple(payload.keys()) == ENVELOPE_KEYS, "envelope key set drifted"
    return payload


def format_ram_envelope(
    record: SpawnRecord,
    *,
    code: str = RAM_LIMIT_EXCEEDED_CODE,
    surface: Optional[str] = None,
    ram_breach_observed: bool = False,
    coincident_timeout: bool = False,
    timeout_seconds: Optional[float] = None,
    message: Optional[str] = None,
) -> str:
    """The envelope as the tool's return STRING (the bash surface).

    The 3-key house prefix (``ok``, ``code``, ``surface``) is
    byte-identical to ``_format_secret_envelope`` and the numerics
    precede ``message``.
    """
    payload = build_ram_envelope_payload(
        record,
        code=code,
        surface=surface,
        ram_breach_observed=ram_breach_observed,
        coincident_timeout=coincident_timeout,
        timeout_seconds=timeout_seconds,
        message=message,
    )
    return json.dumps(payload)


#: The containment value that means NOTHING WAS ARMED.
#:
#: A REFUSAL must NEVER read ``"tracked"``: the tracked lane is a
#: containment that was ACTUALLY in force, and a refusal arms NOTHING.
#: The refusal's value is an explicit nothing-armed label.
CONTAINMENT_UNAVAILABLE = "unavailable"

#: The pre-spawn refusal reasons (D1/D3) — the refusals that happen
#: BEFORE the execution exists, so there is no record to project.
#: The v0.32.49 measured-anchored ledger APPENDS the projection-bound
#: refusal (order-preserving).
PRE_SPAWN_REFUSAL_REASONS: frozenset = frozenset(
    {
        "unit-spawn-refused",
        "root-fs-scan-refused",
        "budget-exhausted",
        "budget-reservation-saturated",
        "containment-unavailable",
    }
)


def is_refusal_reason(reason: Optional[str]) -> bool:
    """Is this reason a REFUSAL (the execution never ran)?

    Two classes: the legacy ``refused:`` prefix and the 2026-12-08
    pre-spawn refusals.
    """
    if not reason:
        return False
    return str(reason).startswith("refused:") or str(reason) in PRE_SPAWN_REFUSAL_REASONS


def build_refusal_envelope(
    reason: str,
    *,
    surface: str = "bash.exec",
    ceiling_bytes: int = 0,
    ceiling_source: str = "",
    budget: Optional[dict] = None,
    containment: str = CONTAINMENT_UNAVAILABLE,
    unit: Optional[str] = None,
    capability_reason: str = "",
    capability: str = "",
    ts: Optional[float] = None,
    holders_total: int = 0,
    holders: str = "",
    hint: str = "",
) -> str:
    """The typed envelope for a PRE-SPAWN refusal — the same 38-key shape.

    A refusal before the execution exists has no :class:`SpawnRecord` to
    project, but the agent's parser must not have to learn a second
    shape: the key set and its order are IDENTICAL to the kill
    envelope's, with the zero/unknown values filled in.

    The budget-truth keys (§5.1) are filled from the ``budget`` block
    the admission's snapshot carried — ``reservation_bytes`` (the Σ
    ledger paper at decision time), ``measured_bytes`` (the Σ sampled
    usage), ``admission_floor_bytes`` (``F``) and ``budget_kind`` (which
    term produced the refusal).  ``rearm_threshold_bytes`` is **0** — a
    refusal arms no watch (it stopped being a copy of the zero ceiling).

    **``budget_kind`` NEVER MISATTRIBUTES (v0.32.54).**  The kind is
    published ONLY for a BUDGET refusal (``budget-exhausted`` /
    ``budget-reservation-saturated`` / ``budget-inconsistent``) whose
    block carries a kind INSIDE the closed vocabulary.  A refusal by any
    other reason (the tripwire's ``unit-spawn-refused``, the
    enforcer-absent ``containment-unavailable``) publishes ``""`` — a
    non-budget refusal NEVER claims a budget term, even though the block
    it carries is the ADMITTED snapshot (whose kind is ``projection``).
    """
    import time as _time

    stamp = float(ts) if ts is not None else _time.time()
    budget_block = dict(budget or {})
    # ── C3 (v0.32.54) — the refusal MUST NOT MISATTRIBUTE ──
    # The block handed to a NON-BUDGET refusal carries the ADMITTED
    # snapshot's kind (``projection`` since the admitted path is a
    # projection) — publishing it would read as "the projection term
    # produced this refusal", which is FALSE: the tripwire refused the
    # command, or the enforcer was absent.  So the kind is taken from
    # the block ONLY for a BUDGET refusal, and only when the block's
    # kind is IN the closed vocabulary.
    budget_kind = ""
    if str(reason) in BUDGET_REFUSAL_REASONS:
        candidate = _budget_str(budget_block, "budget_kind", "")
        if candidate in BUDGET_KINDS:
            budget_kind = candidate
    payload: dict[str, Any] = {
        "ok": False,
        "code": RAM_LIMIT_EXCEEDED_CODE,
        "surface": surface,
        "reason": reason,
        "limit_bytes": int(ceiling_bytes),
        # A refusal ARMS NO WATCH — 0, never a copy of the ceiling.
        "rearm_threshold_bytes": 0,
        "observed_peak_bytes": 0,
        "peak_is_lower_bound": True,
        "poll_interval_ms": 0,
        "metric": "",
        "trigger_metric": "",
        "confirmed_pss_bytes": None,
        "under_report_bound_bytes": 0,
        "pid": 0,
        "pgid": 0,
        "tree_complete": True,
        "members_total": 0,
        "members_killable": 0,
        "members_unreachable": 0,
        "grace_ms": 0,
        "killed_at": None,
        "ram_breach_observed": False,
        "coincident_timeout": False,
        "timeout_seconds": None,
        "containment": containment,
        "unit": unit,
        "ceiling_source": ceiling_source,
        "budget": budget_block,
        # ── The measured-anchored truth keys (§5.1) ──
        "ts": stamp,
        "ts_iso": _epoch_to_iso(stamp),
        "reservation_bytes": _budget_int(budget_block, "fleet_reserved_bytes", 0),
        "measured_bytes": _budget_int(budget_block, "fleet_measured_bytes", 0),
        "admission_floor_bytes": _budget_int(
            budget_block, "admission_floor_bytes", 0
        ),
        "budget_kind": budget_kind,
        "capability": capability or capability_reason,
        # ── C2 — the HOLDER view (who was holding the fleet) ──
        # ``holders_total`` is the fleet's holder COUNT at the decision;
        # ``holders`` carries the TOP holders by paper (descending) as ONE
        # token: ``tracking_id:lane:unit:reservation_bytes:measured_bytes``
        # ``:age_s`` per holder, comma-separated.
        "holders_total": int(holders_total or 0),
        "holders": str(holders or ""),
        # The MESSAGE is LAST — the house shape (the 3-key prefix, then
        # the numerics, then the message tail).
        "message": (
            f"The execution was REFUSED before it started (reason {reason})."
            + (
                f" Missing capability: {capability_reason}."
                if capability_reason
                else ""
            )
            + (
                " Nothing was armed (containment="
                f"{containment or CONTAINMENT_UNAVAILABLE})."
            )
            # The SCOPED ALTERNATIVE — what to run INSTEAD.  The key set
            # is unchanged (the hint rides the MESSAGE tail, so the
            # 38-key envelope shape and its ORDER are untouched).
            + (f" {hint.strip()}" if str(hint or "").strip() else "")
        ),
    }
    assert tuple(payload.keys()) == ENVELOPE_KEYS, "envelope key set drifted"
    return json.dumps(payload)


def build_ram_event_payload(record: SpawnRecord) -> dict[str, Any]:
    """The event payload — EXACTLY the §15 B3 key set, in order.

    The ONLY producer of the event payload: it projects the listed keys
    from the :class:`SpawnRecord` and nothing else.  A key that is not
    on the list is NEVER copied — the bus persists ``data`` unsanitized,
    so the allow-list MUST be enforced here, at the producer.
    """
    payload = build_ram_envelope_payload(record, ram_breach_observed=True)
    payload["trigger"] = record.trigger
    payload["state"] = record.state
    payload["tracking_id"] = record.tracking_id
    payload["breach_at"] = record.breach_at
    payload["job_ref"] = getattr(record, "job_ref", None)
    assert tuple(payload.keys()) == EVENT_PAYLOAD_KEYS, "event payload key set drifted"
    return payload


def format_ram_event_payload(record: SpawnRecord) -> str:
    """The event payload as JSON (the transition log line's body)."""
    return json.dumps(build_ram_event_payload(record))




# ── Proc-lane additive surface (arch §8.1, §15 B25) ────────────────────────
# The SECOND surface of the SAME producer: the bash lane returns the
# envelope; the proc lane renders these lines from the SAME payload
# (build_ram_envelope_payload).  B25-verbatim line templates live here so
# both lanes share ONE producer; the proc lane only calls this helper.
# The proc lane has no typed error surface — proc_run returns before any
# breach can exist (arch §4.3, §3.5 item 12).

#: The proc lane's resolved-kill line prefix (its name is pinned by the
#: plan as ``ram_breach:``).
PROC_BREACH_LINE_PREFIX = "ram_breach: "

#: The proc lane's flat kill-confirmed line.
PROC_KILLED_LINE = "ram_killed: true"

#: The B25-verbatim refusal lines (mirrored from the bash lane's
#: RAM_REFUSAL_LINE / RAM_BREACH_LINE — the names are pinned by B25).
PROC_REFUSAL_LINE = "ram_kill_refused: {reason}"
PROC_BREACH_OBSERVED_LINE = "ram_breach_observed: true"

#: The pending-surface peak line — name mirrors bash's RAM_PEAK_LINE
#: (bash.py:850) verbatim (dispatcher ruling 2026-11-11: the pending-
#: surface peak line must be named ``ram_observed_peak_bytes``).
PROC_PEAK_LINE = "ram_observed_peak_bytes: {peak_bytes}"

# The curated subset of envelope keys the proc ``ram_breach:`` line
# carries (arch §4.3 negative space: no argv / env / stdout / secret
# ids / host paths / per-member lists — the payload already enforces
# this).  ``rearm_threshold_bytes`` sits immediately after ``limit_bytes``
# ("beside" the configured ceiling), mirroring the envelope key order.
# ``coincident_timeout`` rides the line so the coincidence ruling is
# OBSERVABLE in this lane (its semantics are ``bool(timed_out)`` — the
# dispatcher ruling 2026-11-11: the coincidence is reported when the
# timeout arm ALSO fired, NOT when the guard "wins" the race).
PROC_BREACH_KEYS: tuple[str, ...] = (
    "limit_bytes",
    "rearm_threshold_bytes",
    "observed_peak_bytes",
    "confirmed_pss_bytes",
    "peak_is_lower_bound",
    "under_report_bound_bytes",
    "metric",
    "trigger_metric",
    "coincident_timeout",
)


def _fmt_proc_value(v: Any) -> str:
    """Render a payload value as a compact, content-free token."""
    if v is None:
        return "none"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def format_ram_proc_lines(record, *, timed_out: bool = False) -> list[str]:
    """The proc lane's additive surface lines for ``proc_status``.

    Returns a **list of lines** (each a string) to be APPENDED to the
    existing ``proc_status`` block — never replacing it.  Empty list when
    the record is None or carries no breach.  The proc_status block stays
    byte-identical to today for a non-RAM process (DQ6).

    States (checked in this order):
      - ``reason`` starts with ``refused:`` ⇒ the B25 refusal surface
        (``ram_kill_refused: <reason>``; ``ram_breach_observed: true`` is
        appended ONLY when a breach was actually observed) — a refusal
        is NEVER swallowed.
      - terminal ``KILLED`` (or a ``killed:`` reason) ⇒ a ``ram_breach:``
        line (projected from the SAME payload as the bash envelope) +
        the flat ``ram_killed: true``.
      - breach observed but the episode is NOT yet terminal (pending) ⇒
        ``ram_breach_observed: true`` + ``ram_observed_peak_bytes: <n>``
        (the pending-surface peak line mirrors bash verbatim).
      - otherwise ⇒ no RAM lines (byte-identical block).

    ``timed_out`` feeds the envelope's ``coincident_timeout`` flag, whose
    semantics are ``bool(timed_out)`` (dispatcher ruling 2026-11-11):
    the coincidence is reported when the timeout arm ALSO fired — NOT
    when the guard "wins" the race.
    """
    if record is None:
        return []
    reason = getattr(record, "reason", None)
    reason_str = reason if isinstance(reason, str) else ""
    if reason_str.startswith("refused:"):
        lines = [PROC_REFUSAL_LINE.format(reason=reason_str)]
        if breach_observed(record):
            lines.append(PROC_BREACH_OBSERVED_LINE)
        return lines
    state = getattr(record, "state", None)
    if state == STATE_KILLED or reason_str.startswith("killed:"):
        payload = build_ram_envelope_payload(
            record, coincident_timeout=bool(timed_out)
        )
        parts = [
            f"{k}={_fmt_proc_value(payload.get(k))}" for k in PROC_BREACH_KEYS
        ]
        return [
            PROC_BREACH_LINE_PREFIX + " ".join(parts),
            PROC_KILLED_LINE,
        ]
    # Pending: a breach was observed but the episode is not resolved yet —
    # the decision is reported as PENDING, never fabricated (§4.3).
    if (
        getattr(record, "breach_at", None) is not None
        and not getattr(record, "is_terminal", False)
    ):
        return [
            PROC_BREACH_OBSERVED_LINE,
            PROC_PEAK_LINE.format(peak_bytes=int(record.observed_peak_bytes)),
        ]
    return []



def breach_observed(record) -> bool:
    """Canonical predicate: was a breach actually OBSERVED?

    ``True`` iff ``record`` is not None and ``record.breach_at`` is not
    None.  Shared by the bash lane (``_ram_additive_surface``) and the
    proc lane (``format_ram_proc_lines``) so the two surfaces can never
    drift on the breach-observed question.
    """
    return bool(record is not None and getattr(record, "breach_at", None) is not None)



__all__ = [
    "DEFAULT_SURFACE",
    "ENVELOPE_KEYS",
    "EVENT_ONLY_KEYS",
    "EVENT_PAYLOAD_KEYS",
    "MESSAGE_TEMPLATE",
    "RAM_LIMIT_EXCEEDED_CODE",
    "SURFACE_BY_LANE",
    "breach_observed",
    "build_message",
    "build_ram_envelope_payload",
    "build_ram_event_payload",
    "format_ram_envelope",
    "format_ram_event_payload",
    "format_ram_proc_lines",
    "PROC_BREACH_KEYS",
    "PROC_BREACH_LINE_PREFIX",
    "PROC_BREACH_OBSERVED_LINE",
    "PROC_KILLED_LINE",
    "PROC_PEAK_LINE",
    "PROC_REFUSAL_LINE",
    "surface_for_lane",
]
