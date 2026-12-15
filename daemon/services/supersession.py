"""The supersession fence module (chat-bound instance lifecycle — LIVE).

ONE canonical name (plan B-non-blocking-5; the ``supersession_guard.py``
variant is retired so the kill-switch pin ``P-new-2`` stays valid). This
module owns:

(a) the **fence predicate** (:func:`is_superseded`) — reads the
    DEDICATED ``instance_supersessions`` record by ROW EXISTENCE,
    whatever the status (plan §3.1/§8.5). A read failure raises
    :class:`SupersessionReadError` — "no record" and "read failed" are
    DIFFERENT OUTCOMES (ruling O-1); the read-error POSTURE
    (``fail_open`` default / ``fail_closed`` operator opt-in, plan
    §7.6) belongs to the CALLER (the Phase 3 gates), not to this
    predicate.
(b) the **Tier-2 write-ahead act** (:func:`run_supersession_act`) —
    order RECORD → terminate → release → settle (plan §9.3: the record
    is written BEFORE the terminate). The RECORD step writes the
    ``instance_supersessions`` tombstone AND the ``instance_ops_audit``
    act row in ONE Session, committed ONCE (the shared-session seam,
    plan §2.3 S5a — neither repository module opens its own session for
    this write).
(c) the **release-set invocation** (:func:`_make_default_release_resolver`)
    — delegates to the WIRED releasers in
    :mod:`daemon.services.supersession_release` (imported LAZILY, never
    at module import). Phase 5 replaced the Phase-1 ``seam(phase5)``
    registry entries with the real releaser functions, wired in the
    corrected order R5 → R13 → R2/R14 (plan §4.2).
(d) the **refusal envelope** (:func:`refusal`) — the house shape
    ``Error: <label> REFUSED — reason=<token>: <message>`` (precedent
    ``daemon/tools/instance_ops.py`` ``_refusal``), returned
    STRUCTURALLY — never recovered by a regex. The typed exception
    :class:`SupersededTargetRefused` (plan §3.4 spec 1) carries
    ``source_class``/``superseded_by``/``act_id``/``token`` so machine
    callers branch on the TYPE.
(e) the **counter-increment hooks** (M1–M5) — import-guarded, lazy
    emit seams (:func:`_emit_counter`). The counters REGISTER in
    Phase 7 (``w7.py`` / ``register_family_metric``; family F26); once
    the ``wiring`` package is imported the seams resolve the metric by
    name and emit — before that they are debug-logged no-ops. The
    placement of a call site here NEVER makes registration a
    side effect of this module's import.
(f) the **two managed-key reads** (Phase 2, plan §7.1/§7.6) —
    :func:`supersession_enabled` (the S0 act switch, fail-open to ON)
    and :func:`supersession_read_error_mode` (the read-error lever,
    fail-open to NEUTRAL). Both are LAZY (no import-time read), GUARDED
    (fail-open on any settings failure) and CONTEXT-SUPPLIED (Phase 4's
    ``/new`` choreography and Phase 3's gates pass the manager's
    service). Reachable ONLY from the supersession path: the fence
    predicate NEVER calls them (it reads the RECORD, never the switch).

(g) the **three gate helpers** (Phase 3, plan §3.2/§3.4) —
    :func:`refuse_if_superseded` (sync — the G1 enqueue prelude) and
    :func:`arefuse_if_superseded` (async — the G2 turn funnel and G3
    manager revive). Both perform the fence read, map a read failure
    through the Phase-2 lever, and RAISE :class:`SupersededTargetRefused`
    with the structural token on a hit. The audit-row write is
    TOOL/HTTP-ONLY (``audit=True``); the hot internal gates log via the
    P-LOG-BOUND coalescer (2 lines / 60 s per (instance, surface)) and
    write NO ledger row. The gates consult the RECORD, never a terminal
    set (§3.1.1).

WIRED IN THE DAEMON — the phase-1 "no fence, no behaviour change" state is
RETIRED. The fence predicate is LIVE: :func:`refuse_if_superseded` gates the
enqueue prelude (manager, instance tools, job-queue) and
:func:`arefuse_if_superseded` gates the turn funnel (instance/messaging/router
paths) and the manager revive; the ``/new`` supersession choreography is the
ACT's caller — ``daemon/sources/registry.py::_supersede_chat_binding`` imports
:func:`run_supersession_act` lazily and awaits it. The reconcile (Phase 6) and
the metric (family F26, ``wiring/w7.py``) + typed event-registry kinds
(``instance_superseded`` / ``instance_supersede_skipped``) are wired too.
Importing this module still pulls NO lifecycle/manager module (the wired
releasers resolve lazily, at act time; the settings reads resolve lazily, at
read time; the event bridge imports the registry lazily, at emit time).
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from sqlalchemy import Engine
from sqlmodel import Session

from daemon.repositories.instance_ops.repository import (
    ACTION_SUPERSEDE,
    OUTCOME_COMMITTED,
    OUTCOME_PENDING,
    InstanceOpsAuditRepository,
)
from daemon.repositories.supersession.models import (
    INSTANCE_SUPERSESSION_STATUSES,
    InstanceSupersession,
)
from daemon.repositories.supersession.repository import (
    STATUS_COMMITTED,
    STATUS_ERROR,
    STATUS_PENDING,
    InstanceSupersessionRepository,
    SupersessionReadError,
)

logger = logging.getLogger(__name__)

__all__ = [
    "ACTION_SUPERSEDE",
    "ACTION_SUPERSEDE_SKIP",
    "INSTANCE_SUPERSESSION_STATUSES",
    "M1_METRIC_NAME",
    "M2_METRIC_NAME",
    "M3_METRIC_NAME",
    "M4_METRIC_NAME",
    "M5_METRIC_NAME",
    "SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN",
    "READ_ERROR_MODE_FAIL_CLOSED",
    "READ_ERROR_MODE_FAIL_OPEN",
    "RELEASE_REGISTRY",
    "RELEASE_ORDER",
    "STATUS_COMMITTED",
    "STATUS_ERROR",
    "STATUS_PENDING",
    "SOURCE_CLASS_CHAT",
    "SOURCE_CLASS_MACHINE",
    "SUPERSEDED_SESSION_PRODUCT_STRING",
    "SUPERSEDED_TOKEN",
    "SUPERSESSION_ENABLED_KEY",
    "SUPERSESSION_OPENING_CONTEXT_KEY",
    "SUPERSESSION_READ_ERROR_MODE_KEY",
    "SUPERSESSION_READ_FAILED_TOKEN",
    "SupersededTargetRefused",
    "SupersessionActResult",
    "SupersessionReadError",
    "StandingDutyClassification",
    "classify_standing_duty",
    "emit_handles_released",
    "emit_not_released",
    "emit_refusal",
    "emit_standing_duty_skip",
    "emit_supersession_outcome",
    "is_superseded",
    "predecessor_is_fenced",
    "refusal",
    "run_standing_duty_skip",
    "arefuse_if_superseded",
    "refuse_if_superseded",
    "source_class_for",
    "run_supersession_act",
    "supersession_enabled",
    "supersession_read_error_mode",
]


# ─────────────────────────────────────────────────────────────────────
# Typed tokens + the house refusal envelope (plan §3.1/§3.4, item d)
# ─────────────────────────────────────────────────────────────────────

#: The ONE canonical ordinary-refusal token (hyphen family — the house
#: reason tokens are hyphenated; this is a refusal REASON, never a
#: registered observer-channel kind, so hyphens are legal here).
SUPERSEDED_TOKEN = "superseded-target-refused"

#: The read-error variant — NEVER used for an ordinary refusal (ruling
#: O-1: a fence-read outage is attributable and countable by token).
SUPERSESSION_READ_FAILED_TOKEN = "supersession-read-failed"

#: The source class carried inside the audited reason (plan §3.1
#: clarification 2): chat refusals vs machine/schedule refusals.
SOURCE_CLASS_CHAT = "chat"
SOURCE_CLASS_MACHINE = "machine"

#: The §2.10(b) product string — VERBATIM, decisions.md D-47. It is
#: user-visible text, NOT a technical constant, and it is maintained in
#: EXACTLY ONE place (this constant) so the plan's §2.10(b) copy and
#: the code can be diff-checked character-for-character. The wording
#: does NOT vary with the successor's existence (one string to
#: maintain); the successor id, when known, is appended by the
#: transport (§3.4) and is not part of the string.
SUPERSEDED_SESSION_PRODUCT_STRING = (
    "⚠ This session has been superseded — its instance was stopped and "
    "replaced, so your message was not delivered. Please send it again; "
    "it will reach the current session. If the problem persists, start a "
    "new session with `/new`."
)


class SupersededTargetRefused(Exception):
    """The typed supersession refusal (plan §3.4 spec 1).

    Raised at the gate sites (Phase 3 wires G1/G2/G3); machine callers
    branch on the TYPE, never on a string match, and the token is
    carried STRUCTURALLY (the house rule — never regex-recovered).
    """

    def __init__(
        self,
        message: str,
        *,
        token: str = SUPERSEDED_TOKEN,
        source_class: str,
        superseded_by: str | None = None,
        act_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.token = token
        self.source_class = source_class
        self.superseded_by = superseded_by
        self.act_id = act_id


def refusal(label: str, token: str, message: str) -> str:
    """The house refusal envelope (identical shape in both categories).

    Precedent: ``daemon/tools/instance_ops.py`` ``_refusal``. The token
    is returned STRUCTURALLY by the callers — this envelope is the
    RENDER, never a recovery input.
    """
    return f"Error: {label} REFUSED — reason={token}: {message}"


# ─────────────────────────────────────────────────────────────────────
# (a) The fence predicate (plan §3.1) — reads the RECORD, never the
# status, never any terminal-set membership.
# ─────────────────────────────────────────────────────────────────────

FenceRepoFactory = Callable[[Engine], InstanceSupersessionRepository]


async def is_superseded(
    instance_id: str,
    *,
    repo: InstanceSupersessionRepository | None = None,
    engine: Engine | None = None,
) -> bool:
    """TRUE iff the DEDICATED supersession record exists for the target.

    ROW EXISTENCE, whatever the status (plan §3.1): ``pending`` is the
    in-flight tombstone (the fence bites BEFORE the releases finish),
    ``committed`` is the settled act, and ``error`` STILL FENCES — a
    permanently-failing release handle does NOT unfence the predecessor.

    The fence reads the RECORD, never ``instances.status`` and never
    any terminal-set membership: adding or removing a member from any
    terminal set must NOT change whether a superseded instance is
    fenced (plan §3.1.1 invariant).

    Args:
        instance_id: the candidate predecessor instance id.
        repo: an explicit repository (takes precedence).
        engine: the daemon engine — used to build the repository when
            ``repo`` is not supplied. Exactly one of the two must be
            given (a missing one is a programmer error, not a read
            error — a plain ``ValueError``, never conflated with O-1).

    Raises:
        SupersessionReadError: the read itself failed (O-1). The
            CALLER's posture decides ``fail_open`` vs ``fail_closed``.
        ValueError: neither ``repo`` nor ``engine`` was supplied.
    """
    if repo is None:
        if engine is None:
            raise ValueError(
                "is_superseded: exactly one of repo= / engine= is required"
            )
        repo = InstanceSupersessionRepository(engine)
    record = repo.get_for_predecessor(predecessor_instance_id=instance_id)
    return record is not None


def predecessor_is_fenced(
    instance_id: str | None,
    *,
    engine: Engine | None,
) -> bool:
    """SYNC best-effort ROW-EXISTENCE read for the ADDITIVE exclusions.

    Phase 4b's STATUS/selective exclusions (boot auto-continue, retry
    re-drive, reuse-resolution, the fire supervisor, the zombie-reaper
    belt, the heartbeat claim, the park clear, the arming-site fence) are
    ADDITIVE — they reduce work, they are not the authoritative fence. So
    this helper is deliberately forgiving where :func:`refuse_if_superseded`
    is strict:

    * a ``None`` engine / empty id ⇒ ``False`` (not superseded);
    * a READ ERROR ⇒ ``False`` (fail open — the G1/G2/G3 gates still
      refuse the turn);
    * a NON-RECORD object (a fake/MagicMock engine leaking a MagicMock
      through the reader) ⇒ ``False`` (the O-1 unusable-read rule, applied
      as "not a hit" — never refuse every call on a mock engine).

    Only a REAL ``InstanceSupersession`` row resolves ``True``.
    """
    if engine is None or not instance_id:
        return False
    try:
        record = InstanceSupersessionRepository(engine).get_for_predecessor(
            predecessor_instance_id=instance_id
        )
    except Exception:  # noqa: BLE001 — additive exclusion: fail open
        return False
    return isinstance(record, InstanceSupersession)


# ─────────────────────────────────────────────────────────────────────
# (b) The Tier-2 write-ahead act (plan §9.3 / §2.3 S5a→S7)
# ─────────────────────────────────────────────────────────────────────

#: The terminate step of the act (the P-scoped teardown — Phase 5 owns
#: its implementation; Phase 4 wires the ``/new`` caller). Awaitable on
#: purpose: the terminate is a daemon service call.
SupersedeTerminateFn = Callable[[str], Awaitable[Any]]

#: The release-set resolver — returns ONE receipt entry per handle
#: (plan §4.5 shape). Phase 1's default resolver is built by
#: :func:`_make_default_release_resolver`; tests inject fakes.
ReleaseResolver = Callable[[str], Awaitable[list[dict[str, Any]]]]


@dataclass
class SupersessionActResult:
    """The committed act's ids + the released-handles receipt."""

    record_id: str
    audit_id: str
    released_handles: list[dict[str, Any]] = field(default_factory=list)
    settled_at: str = ""


class SupersessionReleaseError(Exception):
    """A release handle FAILED mid-act — the record stays ``pending``.

    Carries the receipt so the caller/operator can see WHICH handle
    failed without re-reading the row (plan §4.5: a ``failed`` entry
    leaves the tombstone at ``pending`` so the reconcile retries; plan
    §9.3: the act raises ⇒ the row stays pending).
    """

    def __init__(self, message: str, *, released_handles: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.released_handles = released_handles


async def run_supersession_act(
    *,
    predecessor_instance_id: str,
    successor_instance_id: str,
    binding_source_id: str,
    binding_external_user_id: str,
    engine: Engine,
    terminate_fn: SupersedeTerminateFn,
    release_resolver: ReleaseResolver | None = None,
    forwarded_chat_rows: int = 0,
    forward_fn: Callable[[], Awaitable[int]] | None = None,
    repoint_fn: Callable[[], Awaitable[bool]] | None = None,
    metadata_stamp: dict[str, Any] | None = None,
    settle_metadata_fn: Callable[[list[dict[str, Any]]], Awaitable[None]]
    | None = None,
    reason: str = "",
    actor_instance_id: str | None = None,
    actor_agent_id: str | None = None,
    before_snapshot: dict[str, Any] | None = None,
    supersession_repo: InstanceSupersessionRepository | None = None,
    ops_repo: InstanceOpsAuditRepository | None = None,
) -> SupersessionActResult:
    """Run the supersession act — RECORD → FORWARD → TEARDOWN → REPOINT
    → RELEASE → SETTLE.

    THE ORDER IS NORMATIVE AND IS SHAPE A (plan §2.3 — the Phase-4a
    corrected order; the earlier RECORD → terminate → release shape is
    superseded):

    1. **RECORD (S5a)** — INSERT the ``instance_supersessions`` tombstone
       (``status='pending'``) AND the ``instance_ops_audit`` act row
       (``action=instance_supersede``, ``outcome=pending``) in ONE
       Session, committed ONCE (the shared-session seam, §2.3 S5a). The
       successor's opening-context payload (``metadata_stamp`` — §2.8)
       is stamped onto S's ``instances.metadata`` IN THE SAME
       transaction. From this commit onward the predecessor is fenced,
       regardless of what happens to the teardown.
    2. **FORWARD (S5b-pre)** — re-target P's pre-T queued CHAT rows to S
       BEFORE any ``message_queue`` DELETE (B6 ruling). The forwarded
       count is added to ``forwarded_chat_rows`` and lands in the
       record at settle.
    3. **TEARDOWN (S5b)** — the caller's P-scoped teardown callable (a
       cancel + TERMINATED write + the machine-only queue DELETE; NOT
       ``terminate_instance`` — §2.6/D8). A teardown that raises
       propagates and BOTH rows stay ``pending`` (§2.9 S14: the fence
       still bites; the Phase-6 reconcile re-attempts).
    4. **REPOINT (S5c)** — the caller's in-place CAS re-point of the
       binding to S (``repoint_instance_mapping``, §2.2). A False
       (CAS lost AND the re-read shows a foreign target) raises — the
       loser re-reads, never overwrites.
    5. **RELEASE (S6)** — the release set, idempotent, ONE receipt
       entry per handle (§4.5), in the corrected order
       R5 → R13 → R2/R14 → … (:data:`RELEASE_ORDER`). A failing handle
       records ``"failed"`` and the act raises
       :class:`SupersessionReleaseError` — both rows stay ``pending``.
    6. **SETTLE (S7)** — the record ``pending → committed`` with the
       receipt AND the forwarded count, the ledger act row
       ``pending → committed`` with the ``after_snapshot`` mirror, and
       (optional) the successor's metadata receipt refresh.

    Raises:
        Exception: whatever ``terminate_fn`` / ``forward_fn`` /
            ``repoint_fn`` raises (propagated unchanged; both rows stay
            ``pending``).
        SupersessionReleaseError: any release handle failed (both rows
            stay ``pending``).
    """
    if supersession_repo is None:
        supersession_repo = InstanceSupersessionRepository(engine)
    if ops_repo is None:
        ops_repo = InstanceOpsAuditRepository(engine)

    # ── 1. RECORD — the tombstone + the act row + the S stamp, ONE
    #    commit (S5a). ─────────────────────────────────────────────────
    with Session(engine) as session:
        record_id = supersession_repo.write_ahead(
            session,
            predecessor_instance_id=predecessor_instance_id,
            successor_instance_id=successor_instance_id,
            binding_source_id=binding_source_id,
            binding_external_user_id=binding_external_user_id,
            forwarded_chat_rows=forwarded_chat_rows,
        )
        audit_id = ops_repo.write_audit_and_act(
            session,
            action=ACTION_SUPERSEDE,
            target=predecessor_instance_id,
            reason=reason,
            before=before_snapshot,
            outcome=OUTCOME_PENDING,
            actor_instance_id=actor_instance_id,
            actor_agent_id=actor_agent_id,
        )
        if metadata_stamp:
            # §2.8 — the opening-context payload is stamped onto S's
            # metadata in the SAME transaction as the tombstone.
            from daemon.repositories.instance.models import Instance

            s_row = session.get(Instance, successor_instance_id)
            if s_row is not None:
                stamped = dict(s_row.instance_metadata or {})
                stamped.update(metadata_stamp)
                s_row.instance_metadata = stamped
                session.add(s_row)
        session.commit()

    # From this commit onward P is fenced (the fence reads the RECORD).

    # ── 2. FORWARD (S5b-pre — BEFORE any message_queue DELETE, B6) ────
    forwarded_total = forwarded_chat_rows
    if forward_fn is not None:
        forwarded_total += int(await forward_fn())

    # ── 3. TEARDOWN (§9.3 — a teardown that throws leaves PENDING) ────
    await terminate_fn(predecessor_instance_id)

    # ── 4. REPOINT (S5c — the in-place CAS; loser re-reads) ───────────
    if repoint_fn is not None:
        repointed = bool(await repoint_fn())
        if not repointed:
            raise SupersessionReleaseError(
                "supersession CAS re-point lost for predecessor "
                f"{predecessor_instance_id}: the binding no longer names "
                "the expected predecessor and does not name the "
                "successor — refusing to overwrite",
                released_handles=[],
            )

    # ── 5. RELEASE (idempotent; one receipt entry per handle, in the
    #    corrected §4.2 order) ─────────────────────────────────────────
    if release_resolver is None:
        release_resolver = _make_default_release_resolver(
            engine, successor_instance_id=successor_instance_id
        )
    receipts = list(await release_resolver(predecessor_instance_id))

    # ── 6. SETTLE (S7 — the receipt + the ledger mirror + the S
    #    receipt refresh) ──────────────────────────────────────────────
    failed = [r for r in receipts if r.get("status") == "failed"]
    if failed:
        # Honest unknown outcome: do NOT settle; the reconcile retries
        # the idempotent release set on the next pass (plan §4.5/§9.10).
        raise SupersessionReleaseError(
            "supersession release set failed for predecessor "
            f"{predecessor_instance_id}: "
            + ", ".join(
                f"{r.get('handle')}({r.get('status')}: {r.get('note', '')})"
                for r in failed
            ),
            released_handles=receipts,
        )

    settled_at = datetime.now(timezone.utc).isoformat()
    supersession_repo.settle(
        id=record_id,
        status=STATUS_COMMITTED,
        released_handles=receipts,
        forwarded_chat_rows=forwarded_total,
        settled_at=settled_at,
    )
    ops_repo.settle_audit(
        audit_id,
        OUTCOME_COMMITTED,
        after={
            "successor_instance_id": successor_instance_id,
            "released_handles": receipts,
            "forwarded_chat_rows": forwarded_total,
            "binding_source_id": binding_source_id,
            "binding_external_user_id": binding_external_user_id,
            "settled_at": settled_at,
        },
    )
    if settle_metadata_fn is not None:
        try:
            await settle_metadata_fn(receipts)
        except Exception as exc:  # noqa: BLE001 — receipt refresh is advisory
            logger.warning(
                "supersession: successor metadata receipt refresh failed "
                "for %s... (%s)",
                successor_instance_id[:8],
                type(exc).__name__,
            )

    # ── (e) counter hooks — M1 (by outcome) + M2 (per handle kind) ───
    emit_supersession_outcome(OUTCOME_COMMITTED)
    for receipt in receipts:
        if receipt.get("status") == "released":
            emit_handles_released(
                str(receipt.get("handle")), int(receipt.get("count") or 0)
            )

    # ── the typed event (plan §6.4, P7) — the committed supersession,
    #    observed AFTER the settle commit (the class-1 bridge shape: no
    #    second write, no parallel probe). Lazy import + fail-safe: the
    #    registry's record() never raises, and the import stays off this
    #    module's import graph.
    try:
        from daemon.services.event_registry import record as _event_registry_record

        _event_registry_record(
            "instance_superseded",
            predecessor_instance_id=predecessor_instance_id,
            successor_instance_id=successor_instance_id,
            record_id=record_id,
        )
    except Exception:  # noqa: BLE001 — telemetry never breaks the act
        logger.debug("supersession: instance_superseded event skipped", exc_info=True)

    return SupersessionActResult(
        record_id=record_id,
        audit_id=audit_id,
        released_handles=receipts,
        settled_at=settled_at,
    )


# ─────────────────────────────────────────────────────────────────────
# (c) The release-set invocation — delegates to the WIRED releasers
# (imported LAZILY, never at module import). Every releaser is wired:
# Phase 5 replaced the Phase-1 ``seam(phase5)`` registry entries with the
# real functions, dispatched in the corrected order R5 → R13 → R2/R14
# (plan §4.2).
# ─────────────────────────────────────────────────────────────────────

#: The 17 handle kinds — the M2 label ceiling (plan §6.2; Phase 5 added
#: ``instance_metadata`` for the park tombstone clear, §9.4/O-15). The
#: value IS the receipt's ``storage`` column (§4.5): the durable home
#: the handle releases from. The RELEASER functions live in
#: :mod:`daemon.services.supersession_release` (``release_handle``);
#: each release attempt is recorded as ONE receipt entry per handle (plus
#: one per DECIDED non-release, §4.5). ``dependency_watchers_up`` is
#: SUPPRESSED by design (§4.4(a)) — never fired, recorded as such.
RELEASE_REGISTRY: dict[str, str] = {
    # R5 / R6 / R15 — the C1-bound schedule arms (NEVER the creator key).
    "schedule_configs": "source_configs",
    # R13 — the deferral carrier (source_configs.config JSON) + DEFERRED
    # execution rows.
    "schedule_executions": "schedule_executions + source_configs.config",
    # R2 — source-classed release (chat rows forwarded at S5b-pre; the
    # release deletes machine/unclassified rows, forwards survivors to S).
    "message_queue": "message_queue",
    # R14 — the instance's own queue rows (the terminate-band effects,
    # called — never edited).
    "task": "task",
    "job_queue_items": "job_queue_items",
    "job_locks": "job_locks",
    "instance_hierarchy": "instance_hierarchy",
    # R3 — the bus DOWN side (clear-only).
    "dependency_watchers_down": "dependency_watchers",
    # R1 — job/mission watches (NON-best-effort).
    "job_watchers": "job_watchers",
    # R12 — the quarantined watch rows (armed -> released; the GC re-arm
    # is guarded in job_queue_service.reconcile_stored_watches).
    "stored_watches": "stored_watches",
    # R9 — the open delivery obligations (PENDING/DEFERRED -> FAILED).
    "report_injections": "report_injections",
    # R7 / R16 — memberships left + the instance-global working_tags.
    "chatroom_members": "chatroom_members + instances.metadata[working_tags]",
    # R11 — open epochs -> superseded + open commissions -> superseded.
    "mission_records": "mission_records",
    "mission_commissions": "mission_commissions",
    # R8 — the park tombstone CLEARED (never released — §4.4(b)/(c)).
    "instance_metadata": "instances.metadata[question_paused]",
    # R4 — the bus UP side: SUPPRESSED (§4.4(a)).
    "dependency_watchers_up": "dependency_watchers",
    # R10 — re-pointed at S5c; listed for receipt completeness only.
    "instance_mappings": "instance_mappings",
}


#: The corrected release ORDER (plan §4.2 — NORMATIVE): DISARM FIRST
#: (R5), then clear the deferral carrier (R13), then delete the durable
#: delivery rows (R2 message_queue + R14 task), then the rest. A
#: fire landing between the durable-row delete and the disarm would
#: otherwise re-dirty the carrier and re-create a delivery for a fenced
#: target. On the ``/new`` path the ``message_queue`` half of R2 is a
#: NO-OP (the machine-origin rows were deleted by the P-scoped teardown
#: at S5b — the two steps do not both claim the same delete).
RELEASE_ORDER: tuple[str, ...] = (
    # 1. R5 — disarm first (never the creator key: C1 carrier only).
    "schedule_configs",
    # 2. R13 — clear the deferral carrier + the deferred executions.
    "schedule_executions",
    # 3. R2 + R14 — the stale durable delivery rows (machine-only on
    #    the /new path; the chat rows were forwarded at S5b-pre).
    "message_queue",
    "task",
    # 4. R3 — the bus DOWN side (clear-only; the UP side is SUPPRESSED).
    "dependency_watchers_down",
    # 5. R1 / R12 / R9 — the things that would wake I from outside.
    "job_watchers",
    "stored_watches",
    "report_injections",
    # 6. R7 / R11 — the record-side cleanup.
    "chatroom_members",
    "mission_records",
    "mission_commissions",
    # 6b. R8 — the park tombstone CLEARED (wake-free; never released).
    "instance_metadata",
    # The remaining band handles + the routing row (already re-pointed
    # at S5c — listed for receipt completeness only).
    "dependency_watchers_up",
    "job_queue_items",
    "job_locks",
    "instance_hierarchy",
    "instance_mappings",
)


def _ordered_release_handles() -> tuple[str, ...]:
    """RELEASE_ORDER validated as a PERMUTATION of RELEASE_REGISTRY.

    Guards against a registry/order drift (a handle present in one but
    not the other would be silently dropped from the receipt).
    """
    if set(RELEASE_ORDER) != set(RELEASE_REGISTRY):
        raise RuntimeError(
            "supersession: RELEASE_ORDER/RELEASE_REGISTRY drift — "
            f"order-only={sorted(set(RELEASE_ORDER) - set(RELEASE_REGISTRY))} "
            f"registry-only={sorted(set(RELEASE_REGISTRY) - set(RELEASE_ORDER))}"
        )
    return RELEASE_ORDER


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_receipt(
    handle: str,
    *,
    count: int,
    status: str,
    note: str = "",
    list_fn: str = "",
    release_fn: str = "",
    storage: str | None = None,
) -> dict[str, Any]:
    """One §4.5 receipt entry (nothing silently lost).

    The §4.5 shape: ``handle`` / ``storage`` / ``list_fn`` /
    ``release_fn`` / ``count`` / ``status`` / ``at`` (+ an optional
    ``note``).
    """
    entry: dict[str, Any] = {
        "handle": handle,
        "storage": storage or RELEASE_REGISTRY.get(handle, handle),
        "list_fn": list_fn,
        "release_fn": release_fn,
        "count": count,
        "status": status,
        "at": _utc_now_iso(),
    }
    if note:
        entry["note"] = note
    return entry


def _make_default_release_resolver(
    engine: Engine,
    successor_instance_id: str | None = None,
) -> ReleaseResolver:
    """Build the Phase-5 default release resolver over ``engine``.

    Every handle in :data:`RELEASE_ORDER` dispatches through
    :func:`daemon.services.supersession_release.release_handle` (LAZY
    import — importing this module pulls no repository/service). One
    receipt entry per handle, plus one per DECIDED non-release (R5's
    TOCTOU re-bound arms). A raising releaser is recorded ``failed`` and
    the act raises :class:`SupersessionReleaseError` — the tombstone
    stays ``pending`` for the reconcile (§4.5/§9.3).

    ``successor_instance_id`` is threaded into R2 so a surviving CHAT
    row is FORWARDED to S (P-17(B)) rather than dropped on the
    non-``/new`` surfaces / the reconcile re-run.
    """

    async def _resolve(predecessor_instance_id: str) -> list[dict[str, Any]]:
        from daemon.services.supersession_release import release_handle

        receipts: list[dict[str, Any]] = []
        for handle in _ordered_release_handles():
            try:
                outcomes = await release_handle(
                    handle,
                    predecessor_instance_id,
                    engine,
                    successor_instance_id=successor_instance_id,
                )
            except Exception as exc:  # noqa: BLE001 — recorded, then raised by the act
                receipts.append(
                    _normalize_receipt(
                        handle,
                        count=0,
                        status="failed",
                        note=f"{type(exc).__name__}: {exc}",
                    )
                )
                continue
            if not outcomes:
                receipts.append(
                    _normalize_receipt(
                        handle, count=0, status="already_absent"
                    )
                )
                continue
            for outcome in outcomes:
                receipts.append(
                    _normalize_receipt(
                        handle,
                        count=int(outcome.count),
                        status=outcome.status,
                        note=outcome.note,
                        list_fn=outcome.list_fn,
                        release_fn=outcome.release_fn,
                        storage=outcome.storage or None,
                    )
                )
        return receipts

    return _resolve


# ─────────────────────────────────────────────────────────────────────
# (e) The counter hooks M1–M4 — import-guarded, lazy emit seams.
# The counters REGISTER in Phase 7 (``w7.py`` via
# ``register_family_metric``); until then every emit is a debug-logged
# no-op. Metrics NEVER break the act.
# ─────────────────────────────────────────────────────────────────────

#: M1 — supersessions by outcome (the five ledger outcomes, §6.2).
M1_METRIC_NAME = "ensemble_instance_supersessions_total"
#: M2 — handles released BY KIND (§6.2 M2).
M2_METRIC_NAME = "ensemble_instance_supersede_handles_released_total"
#: M3 — refused revivals BY SURFACE (§6.2 M3; Phase 3's gate sites call
#: :func:`emit_refusal`).
M3_METRIC_NAME = "ensemble_instance_supersede_refusals_total"
#: M4 — standing-duty skips (§6.2 M4; the exported name; the durable
#: record token is ``supersede_skipped_standing_duty`` — name layering).
M4_METRIC_NAME = "ensemble_instance_supersede_skipped_total"
#: M5 (Phase 5) — DECIDED non-releases (R5's TOCTOU re-bound arms; §4.5).
#: The durable record token is ``supersede_not_released_rebound_to_other``
#: (the §6.2 M4 name-layering pattern). PROVISIONAL metric name — Phase 7
#: registers the family; until then every emit is a lazy no-op.
M5_METRIC_NAME = "ensemble_instance_supersede_not_released_total"
#: The M5 label VALUE the record uses for a re-bound arm (§4.5).
SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN = "supersede_not_released_rebound_to_other"
#: The M5 label VALUE the record uses for a SYSTEM-OWNED skip (the
#: Emperor's protection — the disk-watchdog merge composition,
#: 2026-12-15). The token is DEFINED in
#: ``daemon/services/supersession_release.py`` (the emitting module);
#: it is MIRRORED here (the §6.2 name-layering pattern, the same shape
#: as the rebound token above) so the M5 label VOCABULARY can carry it
#: without importing the release module at wiring-import time.
#:
#: WHY IT MUST BE IN THE VOCABULARY: the M5 ``reason`` label is a
#: CLOSED set (AM-2). A value outside it folds to the reserved
#: ``other`` and counts an invalid label — the skipped-protected
#: decision would be invisible in the counter (it would read as
#: ``other``), i.e. the counter would UNDER-report a decided
#: non-release. The vocabulary is the fix; this constant is the token
#: the emitter and the vocabulary share.
SUPERSEDE_SKIPPED_PROTECTED_TOKEN = "supersede_not_released_skipped_protected"


def _emit_counter(metric_name: str, value: int = 1, **labels: str) -> None:
    """Emit ONE write-time counter increment, lazily + fail-safe.

    Resolves the metric from the wiring registry at call time (the
    registration IS the import — the w1–w6 contract). Before Phase 7
    registers the family, the name is absent and this is a debug-logged
    no-op. NEVER raises: a metrics failure must not break the act.
    """
    try:
        from daemon.services.metrics_query.wiring import registry as _wiring

        for metric in _wiring.registered_family_metrics():
            if getattr(metric, "name", None) == metric_name:
                metric.inc(value, **labels)
                return
        logger.debug(
            "supersession: counter %s not registered yet (Phase 7); emit skipped",
            metric_name,
        )
    except Exception as exc:  # noqa: BLE001 — metrics NEVER break the act
        logger.debug(
            "supersession: counter %s emit skipped: %s: %s",
            metric_name,
            type(exc).__name__,
            exc,
        )


def emit_supersession_outcome(outcome: str) -> None:
    """M1 — one supersession act settled with ``outcome`` (§6.2)."""
    _emit_counter(M1_METRIC_NAME, 1, outcome=outcome)


def emit_handles_released(handle_kind: str, count: int) -> None:
    """M2 — ``count`` handles of ``handle_kind`` released (§6.2)."""
    if count <= 0:
        return
    _emit_counter(M2_METRIC_NAME, count, handle_kind=handle_kind)


def emit_refusal(surface: str) -> None:
    """M3 — one superseded-target refusal on ``surface`` (§6.2).

    Called by the Phase 3 gate sites (G1/G2/G3) when they refuse.
    """
    _emit_counter(M3_METRIC_NAME, 1, surface=surface)


def emit_standing_duty_skip() -> None:
    """M4 — one standing-duty skip (§6.2; the Phase 4 skip branch)."""
    _emit_counter(M4_METRIC_NAME, 1, reason="standing_duty")


def emit_not_released(handle_kind: str, reason: str) -> None:
    """M5 — one DECIDED non-release (Phase 5; §4.5's rebound counter).

    Emitted by the release set for an R5 TOCTOU re-bound arm (the token
    is :data:`SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN`). ``handle_kind`` is
    the M2 kind label so the two views line up. Phase 7 registers the
    family; until then this is the same lazy no-op as M1–M4.
    """
    _emit_counter(M5_METRIC_NAME, 1, handle_kind=handle_kind, reason=reason)


# ─────────────────────────────────────────────────────────────────────
# (f) PHASE 2 — the two managed-key reads: the S0 act switch (§7.1/§7.2)
# and the read-error lever (§7.6). Lazy + guarded + fail-open.
#
# STRUCTURAL REACHABILITY (plan §7.2 / AC-2): both reads live in THIS
# module (the supersession branch) and are reachable ONLY from the
# supersession path — the fence predicate :func:`is_superseded` NEVER
# calls them (it reads the RECORD, never the switch), and no module-level
# (import-time) settings read exists here. The settings service is
# CONTEXT-SUPPLIED (the Ruling-2 two-engine reality: the row read is
# necessarily context-supplied — settings_service.resolve's own
# docstring) — Phase 4's ``/new`` choreography passes the manager's
# service at S0; Phase 3's gates read the LEVER the same way. With no
# caller context the reads fail open to the shipped defaults, which is
# exactly the ABSENT-key resolution (no DB read, no behaviour change).
# ─────────────────────────────────────────────────────────────────────

#: The act switch's registry key (mirrors the ``MANAGED_KEYS`` row in
#: ``daemon/services/settings_service.py`` — whose presence with THIS
#: exact name is what the guideline register pin P-new-1 proves).
SUPERSESSION_ENABLED_KEY = "instance_supersession_enabled"

#: The read-error lever's registry key (the registry-row token is
#: P-new-3).
SUPERSESSION_READ_ERROR_MODE_KEY = "instance_supersession_read_error_mode"

#: The lever's two legal values (§7.6): the DEFAULT (NEUTRAL = today's
#: behaviour) and the audited operator OPT-IN (the deliberate inversion).
READ_ERROR_MODE_FAIL_OPEN = "fail_open"
READ_ERROR_MODE_FAIL_CLOSED = "fail_closed"


def _read_managed_overrides(
    settings_service: Any | None = None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """The ONE guarded settings read — fail-OPEN to ``None``.

    The wedge precedent (``waiting_children_watchdog.py:1137-1142``):
    ONE ``svc.get_overrides()`` call, ``None`` on ANY failure. An
    ``overrides`` mapping supplied by the caller (an act that already
    read the rows once) is used directly — the per-ACT memoisation §7.2
    asks for. NO import happens here: the service object is
    context-supplied, so importing this fence module pulls no settings
    module. An async service double is closed (never awaited) so it
    does not warn, exactly like the wedge leg.
    """
    if overrides is not None:
        return overrides if isinstance(overrides, dict) else None
    if settings_service is None:
        return None
    try:
        rows = settings_service.get_overrides()
    except Exception:  # noqa: BLE001 — fail-OPEN (today's behaviour)
        return None
    if isinstance(rows, dict):
        return rows
    close = getattr(rows, "close", None)
    if close is not None:
        try:
            close()
        except Exception as exc:  # noqa: BLE001 — never break the caller
            # Fail-open: a non-dict settings payload is discarded either
            # way; the close failure is logged (never raised) so the
            # swallow stays observable. Exception message only — no values.
            logger.debug(
                "supersession: settings rows close() failed (%s): %s",
                type(exc).__name__,
                exc,
            )
    return None


def supersession_enabled(
    settings_service: Any | None = None,
    *,
    overrides: dict[str, Any] | None = None,
) -> bool:
    """S0 — read the act kill-switch (plan §7.1/§7.2), fail-OPEN to ON.

    DEFAULT ON: the absence of the key means supersession is performed.
    OFF selects the LEGACY ``/new`` path WHOLESALE — the supersession
    machinery is bypassed entirely: the binding is deleted, the
    predecessor is terminated, the successor is minted — with NO
    supersession record, NO fence and NO release (OFF NEVER mints an
    orphan S). The switch gates the ACT only: an ALREADY-WRITTEN
    supersession record keeps fencing its target (the fence reads the
    RECORD, never the switch).

    Called at S0 — BEFORE the successor's mint — from the ``/new``
    supersession choreography (Phase 4) and NOWHERE ELSE. Per act: ONE
    settings read per supersession act (§7.2), never memoised beyond
    it, never read at import.

    Args:
        settings_service: the manager's shared ``SettingsService``
            (context-supplied — Ruling 2). ``None`` (no caller context)
            fails open to the DEFAULT.
        overrides: an already-read ``{key: value}`` mapping — used
            directly so ONE ``get_overrides()`` call can serve both
            this read and the lever read in the same act.

    Returns:
        ``True`` when the switch is absent/unreadable (fail-open = ON =
        today's default) or explicitly ``True``; ``False`` when the
        operator turned it OFF at any tier.
    """
    rows = _read_managed_overrides(settings_service, overrides)
    value = rows.get(SUPERSESSION_ENABLED_KEY) if isinstance(rows, dict) else None
    if value is None:
        return True
    try:
        return bool(value)
    except Exception:  # noqa: BLE001 — fail-OPEN (ON)
        return True


def supersession_read_error_mode(
    settings_service: Any | None = None,
    *,
    overrides: dict[str, Any] | None = None,
) -> str:
    """The read-error lever (plan §7.6), fail-OPEN to NEUTRAL.

    DEFAULT fail_open: the absence of the key means the fence fails open.
    NEUTRAL = today's behaviour: a DB read failure must NOT start
    refusing turns that used to run — the read error is logged, counted
    (:data:`SUPERSESSION_READ_FAILED_TOKEN`) and audited, and the turn
    proceeds. ``fail_closed`` is the AUDITED OPERATOR OPT-IN (D-52/O-1):
    the same read failure refuses the turn with the typed reason
    ``supersession-read-failed``, knowingly trading availability for the
    invariant. The lever is bounded to the superseded check ONLY — the
    act switch does NOT gate the fence (§7.2's asymmetry).

    Read lazily + guarded, the same way as :func:`supersession_enabled`
    (the wedge shape, per act). Anything other than the two legal
    values (including an unreadable row) resolves to ``fail_open`` —
    an unknown value NEVER enables the refusing posture (UNKNOWN may
    never authorise a refusal).

    Args:
        settings_service: the manager's shared ``SettingsService``
            (context-supplied). ``None`` fails open to the DEFAULT.
        overrides: an already-read ``{key: value}`` mapping.

    Returns:
        ``"fail_open"`` (the DEFAULT, NEUTRAL) or ``"fail_closed"``
        (the operator OPT-IN).
    """
    rows = _read_managed_overrides(settings_service, overrides)
    value = (
        rows.get(SUPERSESSION_READ_ERROR_MODE_KEY)
        if isinstance(rows, dict)
        else None
    )
    if value == READ_ERROR_MODE_FAIL_CLOSED:
        return READ_ERROR_MODE_FAIL_CLOSED
    return READ_ERROR_MODE_FAIL_OPEN


# ─────────────────────────────────────────────────────────────────────
# (g) PHASE 3 — the three gates (G1/G2/G3): fence-read → typed refusal
# ─────────────────────────────────────────────────────────────────────

#: P-LOG-BOUND (plan §10.2): at most TWO log lines per (instance, surface)
#: per 60 s tumbling window — one at the first refusal, one at the lazy
#: window close (emitted by the NEXT refusal after expiry). The M3 counter
#: increments on EVERY refusal. This store is process-local, for LOG
#: RATE-LIMITING ONLY — NEVER the fence's source of truth (the fence reads
#: the dedicated ``instance_supersessions`` record, §3.1).
REFUSAL_LOG_WINDOW_SECONDS: float = 60.0
REFUSAL_LOG_LINES_PER_WINDOW: int = 2

_refusal_log_windows: dict[tuple[str, str], dict[str, float | int]] = {}


def source_class_for(source: str | None) -> str:
    """The refusal's source class BY TRUE ORIGIN (plan §10.2 P-17).

    POSITIVE chat rule + machine default: a source stamped by an
    interactive-chat adapter (``telegram:``/``slack:``/``discord:``,
    the house's :func:`daemon.constants.is_chat_source`) is ``chat``;
    everything else — scheduler fires, nudges, dependency-bus, room
    routes, job events, machine re-sends, and UNCLASSIFIED origins — is
    ``machine`` (the unclassified default fails closed: never grant a
    chat translation on doubt). ``role`` is NOT a discriminator — the
    scheduler stamps alarm fires as ``role=user``.
    """
    from daemon.constants import is_chat_source  # pure constants module

    return SOURCE_CLASS_CHAT if is_chat_source(source) else SOURCE_CLASS_MACHINE


def _log_refusal_bounded(
    instance_id: str,
    surface: str,
    detail: str,
    *,
    clock: Callable[[], float] | None = None,
) -> None:
    """P-LOG-BOUND — coalesce refusal logs per (instance, surface).

    A tumbling 60 s window anchored at the first refusal of each window:
    the first refusal logs ONE line; refusals inside the window only
    increment the (module-local) count; the NEXT refusal after expiry
    logs the lazy window-close summary and becomes the first refusal of
    the next window. ⇒ at most 2 lines per window. The clock is
    monotonic and INJECTABLE (``clock``) so the bound is pin-testable
    without sleeping. This is a log rate-limit, never a decision input.
    """
    now = (clock or time.monotonic)()
    key = (instance_id, surface)
    state = _refusal_log_windows.get(key)
    if state is None or (now - float(state["anchor"])) >= REFUSAL_LOG_WINDOW_SECONDS:
        if state is not None:
            logger.warning(
                "supersession: refusal window closed — %s coalesced refusal(s) "
                "for instance %s... surface=%s",
                state["count"],
                instance_id[:8],
                surface,
            )
        _refusal_log_windows[key] = {"anchor": now, "count": 1}
        logger.warning(
            "supersession: refusing superseded target instance %s... "
            "surface=%s: %s",
            instance_id[:8],
            surface,
            detail,
        )
    else:
        state["count"] = int(state["count"]) + 1


def _write_refusal_audit(
    *,
    engine: Engine | None,
    action: str,
    target: str,
    reason: str,
    error_message: str,
    actor_instance_id: str | None = None,
) -> None:
    """Write EXACTLY ONE ``instance_ops_audit`` row (TOOL/HTTP only).

    Internal fan-out NEVER calls this (§3.4 item 5): the hot enqueue
    path, the turn funnel and the manager revive coalesce a log line
    instead. A failure here is logged loudly but NEVER masks the typed
    refusal — the refusal is the safety property, the ledger row is the
    audit of it.
    """
    if engine is None:
        logger.error(
            "supersession: refusal audit skipped — no engine (action=%s, "
            "target=%s)",
            action,
            target,
        )
        return
    try:
        InstanceOpsAuditRepository(engine).write_refusal(
            action=action,
            target=target,
            reason=reason,
            error_message=error_message,
            actor_instance_id=actor_instance_id,
        )
    except Exception as exc:  # noqa: BLE001 — never mask the refusal
        logger.error(
            "supersession: refusal audit write failed for %s (%s): %s: %s",
            target,
            action,
            type(exc).__name__,
            exc,
        )


def refuse_if_superseded(
    *,
    instance_id: str,
    site: str,
    surface: str,
    engine: Engine | None = None,
    repo: InstanceSupersessionRepository | None = None,
    source: str | None = None,
    source_class: str | None = None,
    label: str = "operation",
    settings_service: Any | None = None,
    overrides: dict[str, Any] | None = None,
    audit: bool = False,
    audit_action: str | None = None,
    actor_instance_id: str | None = None,
    clock: Callable[[], float] | None = None,
) -> None:
    """The SYNC gate helper — return ``None`` (proceed) or RAISE the typed refusal.

    Called by G1 (the sync ``asyncio.to_thread`` enqueue prelude). The
    async form :func:`arefuse_if_superseded` wraps this for G2/G3.

    The predicate reads the DEDICATED ``instance_supersessions`` record
    by ROW EXISTENCE (whatever the status) — NEVER ``instances.status``
    and NEVER a terminal-set membership (§3.1.1). A ``None`` read is
    the hot path: no log, no counter, no audit row — byte-identical to
    today for a non-superseded instance.

    A READ FAILURE (O-1) is distinct from "no record": it is logged,
    counted (the distinct ``supersession-read-failed`` token) and, under
    the operator's ``fail_closed`` OPT-IN, raises the typed refusal with
    THAT token — never ``superseded-target-refused``. The DEFAULT
    ``fail_open`` lets the operation proceed (NEUTRAL = today's
    behaviour). UNKNOWN lever values resolve ``fail_open`` (Phase 2).

    ``audit=True`` writes exactly ONE ``instance_ops_audit`` refusal row
    — TOOL/HTTP surfaces only. The three internal gates pass the default
    ``False``: a dropped record + a P-LOG-BOUND-coalesced log line, no
    ledger row.

    Args:
        site: the gate/entry-site name (carried in the log detail).
        surface: the M3 metric label (one entry surface per §6.2).
        source: the trigger's ``source`` string — source class by TRUE
            origin. ``source_class`` overrides it when the caller knows
            the origin (e.g. the manager's internal revive seam).
    """
    sc = source_class or source_class_for(source)
    reader = repo or InstanceSupersessionRepository(engine)

    try:
        record = reader.get_for_predecessor(predecessor_instance_id=instance_id)
        if record is not None and not isinstance(record, InstanceSupersession):
            # O-1: the predicate is ROW EXISTENCE — a read that does NOT
            # yield a real record row (or None) is an UNUSABLE READ, i.e.
            # a read failure, NEVER "superseded". (A fake/broken engine
            # can leak a non-row object through the reader; treating it
            # as a hit would refuse every turn on that engine — the
            # fail-open posture protects exactly that case.)
            raise SupersessionReadError(
                "fence read returned a non-record object for predecessor "
                f"{instance_id}: {type(record).__name__}"
            )
    except SupersessionReadError as exc:
        mode = supersession_read_error_mode(settings_service, overrides=overrides)
        detail = (
            f"{site}: fence read failed for instance {instance_id[:8]}... "
            f"({type(exc).__name__}: {exc})"
        )
        # Count EVERY read-error event under either mode — the distinct
        # token makes it attributable (§3.1 O-1 / §7.6). The M3 family
        # is unregistered until Phase 7, so this is a lazy no-op today.
        emit_refusal(surface)
        _log_refusal_bounded(
            instance_id, f"{surface}:read_failed", detail, clock=clock
        )
        if mode == READ_ERROR_MODE_FAIL_CLOSED:
            text = refusal(label, SUPERSESSION_READ_FAILED_TOKEN, detail)
            if audit:
                _write_refusal_audit(
                    engine=engine,
                    action=audit_action or f"{surface}_read_refusal",
                    target=instance_id,
                    reason=(
                        f"{SUPERSESSION_READ_FAILED_TOKEN} source_class={sc}"
                    ),
                    error_message=text,
                    actor_instance_id=actor_instance_id,
                )
            raise SupersededTargetRefused(
                text,
                token=SUPERSESSION_READ_FAILED_TOKEN,
                source_class=sc,
            ) from exc
        # DEFAULT fail_open: NEUTRAL — proceed. The log line IS the
        # read-error audit (no ledger row: §3.4 item 5).
        return None

    if record is None:
        # The hot path for every non-superseded instance — no side effect.
        return None

    successor = getattr(record, "successor_instance_id", None)
    reason = f"{SUPERSEDED_TOKEN} source_class={sc} site={site}"
    if successor:
        reason += f" superseded-by:{successor}"
    text = refusal(label, SUPERSEDED_TOKEN, reason)
    emit_refusal(surface)
    _log_refusal_bounded(instance_id, surface, reason, clock=clock)
    if audit:
        _write_refusal_audit(
            engine=engine,
            action=audit_action or f"{surface}_refusal",
            target=instance_id,
            reason=reason,
            error_message=text,
            actor_instance_id=actor_instance_id,
        )
    raise SupersededTargetRefused(
        text,
        token=SUPERSEDED_TOKEN,
        source_class=sc,
        superseded_by=successor,
        act_id=getattr(record, "id", None),
    )


async def arefuse_if_superseded(**kwargs: Any) -> None:
    """The ASYNC gate helper — the G2 turn funnel and G3 manager revive.

    The fence read is a blocking indexed point read; keep it off the
    event loop exactly as :meth:`Manager._revive_terminal_instance`
    already does for its instance-row read. The typed refusal propagates
    through the awaited thread unchanged — callers branch on the TYPE.
    """
    await asyncio.to_thread(refuse_if_superseded, **kwargs)


# ─────────────────────────────────────────────────────────────────────
# (h) PHASE 4a — the standing-duty classifier (plan §5) + the SKIP
# branch (§2.7). ADVISORY-ONLY: the classification drives the
# conservative direction (skip = do less) and the cost view; a missing
# list / DB error NEVER authorises dropping an arm
# (``not_released_classification_unknown``, §4.3).
#
# Documented deviation (recorded in IMPLEMENTATION-PROGRESS.md): the
# plan's §11.3 map does not name a home for the classifier and omits
# Phase 4 from this module's editors; it lives here because this is
# the ONE shared supersession guard module (the fence, the act and the
# refusal envelope are already here), and all imports are LAZY so
# importing this module still pulls no lifecycle/manager module.
# ─────────────────────────────────────────────────────────────────────

#: The SKIP branch's DISTINCT ledger action (B5 ruling — a live armed
#: instance must never be mistakable for a superseded one). NO
#: ``instance_supersessions`` row is written for this action.
ACTION_SUPERSEDE_SKIP = "instance_supersede_skip"

#: The S's-metadata key carrying the §2.8 opening-context payload (the
#: predecessor id, the former status, the detached/released arms and
#: the binding key). The context seam reads it FRESH at assembly time
#: (the POK model); the consumer writes the once-flag.
SUPERSESSION_OPENING_CONTEXT_KEY = "instance_supersession_opening_context"

#: The M4 reason token (the durable record token of §6.2 M4).
STANDING_DUTY_SKIP_REASON = "standing_duty"


@dataclass(frozen=True)
class StandingDutyClassification:
    """The §5 predicate's result — ADVISORY (never a destructive input).

    ``standing_duty`` is TRUE only when an ARMED **and LIVE** arm bound
    to the instance was found (the LIVE(A) conjunct is required —
    ``is_armed`` alone has three false positives: fired-but-unconsumed,
    wedged, errored). ``classification_unknown`` is TRUE when the
    predicate could NOT be evaluated (a missing list / DB error): the
    caller must then do NOTHING destructive, never "assume no arms".
    """

    standing_duty: bool
    arms: tuple[dict[str, Any], ...] = ()
    classification_unknown: bool = False
    reason: str = ""


def _parse_iso_utc(value: Any) -> datetime | None:
    """Parse an ISO-8601 config instant to an aware UTC datetime."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _arm_is_live(
    config: Any,
    *,
    now: datetime,
    lateness_cap: int | None,
) -> tuple[bool, str]:
    """LIVE(A) — the §5.1 liveness PROXY (a derived signal, not a fact).

    ``status ∈ {'running','starting'}`` (``error`` is NOT live) AND a
    re-fire carrier (a non-empty ``chain`` block OR ``schedule`` OR a
    future ``run_at`` OR ``interval_seconds``) AND NOT past the one-shot
    lateness cap. ``cap is None`` means UNLIMITED (the arm still fires).
    ``recurrence`` is deliberately NOT read — a self-re-arming one-shot
    stores ``recurrence='once'`` (§5.6.1).
    """
    cfg = config if isinstance(config, dict) else {}
    status_value = getattr(getattr(config, "status", None), "value", None)
    # ``cfg`` is a JSONB dict; the row's status lives on SourceConfig,
    # passed by the caller as ``cfg['__status__']`` (an internal key,
    # never persisted) so this helper stays a pure config predicate.
    status = status_value or cfg.get("__status__")
    if status not in ("running", "starting"):
        return False, f"status={status!r} not live"

    chain = cfg.get("chain")
    has_chain = isinstance(chain, dict) and bool(chain)
    has_cron = bool(cfg.get("schedule"))
    has_interval = bool(cfg.get("interval_seconds"))
    run_at = _parse_iso_utc(cfg.get("run_at"))
    future_one_shot = run_at is not None and run_at > now

    if not (has_chain or has_cron or has_interval or future_one_shot):
        return False, "no re-fire carrier"

    if run_at is not None and run_at <= now and lateness_cap is not None:
        age = (now - run_at).total_seconds()
        if age > lateness_cap:
            return False, f"past lateness cap ({int(age)}s > {lateness_cap}s)"
    return True, "live-proxy"


def classify_standing_duty(
    instance_id: str,
    *,
    engine: Engine | None = None,
    source_repo: Any | None = None,
    now: datetime | None = None,
    lateness_cap: int | None = None,
) -> StandingDutyClassification:
    """Evaluate STANDING_DUTY(I) (plan §5.1) — advisory-only.

    The only carrier is C1: ``instance_mappings`` rows whose
    ``mapping_metadata['bound_to_caller']`` is truthy and whose
    ``caller_instance_id == I``, keyed ``(source_id, source_id)``
    (the self-alarm binding shape, ``daemon/tools/self_alarm.py:968-982``).
    The C2 creator key is a NOTIFY carrier and C3 a per-fire watch —
    neither is a fire carrier (§5.2); they are Phase-5 release work.

    On ANY read failure the result is ``classification_unknown=True``
    with ``standing_duty=False``: the caller must not drop anything
    (§5.3). All imports are LAZY.
    """
    try:
        from daemon.services.scheduling_service import is_armed

        if source_repo is None:
            if engine is None:
                raise ValueError(
                    "classify_standing_duty: engine= or source_repo= required"
                )
            from daemon.repositories.source.repository import (
                SQLModelSourceRepository,
            )

            source_repo = SQLModelSourceRepository(engine)
        if lateness_cap is None:
            from daemon.config import SchedulingConfig

            lateness_cap = SchedulingConfig().one_shot_max_lateness_seconds
        now = now or datetime.now(timezone.utc)

        arms: list[dict[str, Any]] = []
        mappings = source_repo.list_instance_mappings_for_instance(instance_id)
        for mapping in mappings:
            metadata = getattr(mapping, "mapping_metadata", None) or {}
            if not metadata.get("bound_to_caller"):
                continue
            if metadata.get("caller_instance_id") != instance_id:
                # A re-bound arm (``_reuse_alarm``) now belongs to a
                # different LIVE caller — never claim it (B1 over-reach).
                continue
            source_id = getattr(mapping, "source_id", None)
            if not source_id or getattr(mapping, "external_user_id", None) != source_id:
                continue  # the C1 self-alarm key shape (sid, sid)
            config_row = source_repo.get_source_config(source_id)
            if config_row is None:
                continue
            if getattr(config_row, "source_type", None) not in ("scheduler", "schedule"):
                continue
            if not is_armed(config_row.enabled, config_row.status):
                continue
            config = dict(getattr(config_row, "config", None) or {})
            config["__status__"] = getattr(config_row.status, "value", config_row.status)
            live, live_reason = _arm_is_live(
                config, now=now, lateness_cap=lateness_cap
            )
            if not live:
                continue
            arms.append(
                {
                    "source_id": source_id,
                    "status": str(config_row.status),
                    "liveness": "proxy",
                    "live_reason": live_reason,
                    "binding_key": f"{source_id}:{source_id}",
                }
            )
        if arms:
            return StandingDutyClassification(
                standing_duty=True,
                arms=tuple(arms),
                reason=f"{len(arms)} armed+live bound arm(s)",
            )
        return StandingDutyClassification(
            standing_duty=False, reason="no armed+live bound arm"
        )
    except Exception as exc:  # noqa: BLE001 — ADVISORY: UNKNOWN, never "no arms"
        logger.warning(
            "supersession: standing-duty classification UNKNOWN for "
            "%s... (%s) — no destructive action authorised",
            instance_id[:8],
            type(exc).__name__,
        )
        return StandingDutyClassification(
            standing_duty=False,
            classification_unknown=True,
            reason=f"classification unknown: {type(exc).__name__}",
        )


def run_standing_duty_skip(
    *,
    predecessor_instance_id: str,
    arms: tuple[dict[str, Any], ...],
    binding_source_id: str,
    binding_external_user_id: str,
    engine: Engine,
    ops_repo: InstanceOpsAuditRepository | None = None,
    actor_instance_id: str | None = None,
    actor_agent_id: str | None = None,
) -> str:
    """The §2.7 SKIP branch's ONE mandatory artefact: the audit row.

    ``action=instance_supersede_skip`` (DISTINCT from the supersede
    act), target P, ``outcome=committed``, with before/after snapshots
    marking the skip. NO ``instance_supersessions`` row, NO releases,
    NO terminate — P stays ALIVE and ARMED as a detached standing duty.
    The M4 counter is emitted here; the successor's opening-context
    line is delivered by the §2.8 seam (it names P and its arms).
    """
    if ops_repo is None:
        ops_repo = InstanceOpsAuditRepository(engine)
    before = {
        "status": "live-armed",
        "binding": {
            "source_id": binding_source_id,
            "external_user_id": binding_external_user_id,
        },
        "arms": list(arms),
    }
    after = {
        "skipped": True,
        "reason": STANDING_DUTY_SKIP_REASON,
        "arms_detached": list(arms),
        "terminate": "skipped",
        "releases": "skipped",
        "at": _utc_now_iso(),
    }
    with Session(engine) as session:
        audit_id = ops_repo.write_audit_and_act(
            session,
            action=ACTION_SUPERSEDE_SKIP,
            target=predecessor_instance_id,
            reason=STANDING_DUTY_SKIP_REASON,
            before=before,
            after=after,
            outcome=OUTCOME_COMMITTED,
            actor_instance_id=actor_instance_id,
            actor_agent_id=actor_agent_id,
        )
        session.commit()
    emit_standing_duty_skip()
    # The typed event (plan §6.4, P7) — the DECIDED non-act, observed
    # AFTER the audit row commits. Lazy import + fail-safe (record()
    # never raises); underscore kind (the observer-channel grammar is
    # irrelevant here — this is the EVENT REGISTRY, §6.4).
    try:
        from daemon.services.event_registry import record as _event_registry_record

        _event_registry_record(
            "instance_supersede_skipped",
            predecessor_instance_id=predecessor_instance_id,
            binding_source_id=binding_source_id,
            arms=len(arms),
        )
    except Exception:  # noqa: BLE001 — telemetry never breaks the skip
        logger.debug(
            "supersession: instance_supersede_skipped event skipped",
            exc_info=True,
        )
    return audit_id
