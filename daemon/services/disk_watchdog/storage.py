"""``disk_watchdog.storage`` — in-process persistence over the daemon's OWN engine.

K4(a) compliance surface: every read/write here goes through the
SQLModel ``Session(engine)`` the daemon already owns (``manager.engine``
— the shared engine every repository consumes). There is NO DSN, NO
``--allow-db``, NO subprocess census, NO second connection factory.
The static pin tests (``tests/unit/services/disk_watchdog/``) forbid
``subprocess`` and detector references under the whole package.

All rows are naive-UTC ISO-8601 TEXT timestamps (the models' TZ
posture). Every helper is bounded and never raises past its caller's
contract — callers wrap in their own containment.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


def now_iso() -> str:
    """Naive-UTC ISO-8601 stamp (the models' TZ posture)."""
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


def iso_days_ago(days: int) -> str:
    """Naive-UTC ISO-8601 stamp ``days`` in the past (a prune cutoff)."""
    from datetime import timedelta

    return (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    ).isoformat()


def prune_samples(engine: Any, *, older_than_iso: str) -> int:
    """S1 — delete sample rows older than ``older_than_iso``.

    The sample table is append-only by design; retention is the
    service's concern. Text ISO-8601 sorts lexicographically, which IS
    chronological, so the cutoff comparison is portable across SQLite
    and PostgreSQL. Returns the number of rows deleted (best-effort —
    callers contain their own failures).
    """
    from sqlmodel import Session, delete

    from daemon.models.disk_watchdog import DiskWatchdogSample

    with Session(engine) as session:
        result = session.exec(
            delete(DiskWatchdogSample).where(
                DiskWatchdogSample.ts < older_than_iso
            )
        )
        session.commit()
        return int(getattr(result, "rowcount", 0) or 0)


def insert_sample(engine: Any, row: Any) -> int | None:
    """Persist one ``DiskWatchdogSample``; return the row id (or None)."""
    from sqlmodel import Session

    with Session(engine) as session:
        session.add(row)
        session.commit()
        session.refresh(row)
        return row.id


def insert_alert(engine: Any, row: Any) -> int | None:
    """Persist one ``DiskWatchdogAlert``; return the row id (or None)."""
    from sqlmodel import Session

    with Session(engine) as session:
        session.add(row)
        session.commit()
        session.refresh(row)
        return row.id


def insert_anchor(engine: Any, row: Any) -> int | None:
    """Persist one ``DiskWatchdogLaneAnchor``; return the row id.

    THE RULE-6 ANCHOR: bound to the dispatch moment by the caller —
    on dispatch failure the caller MUST ``void_anchor`` so no live
    anchor survives a failed dispatch.
    """
    from sqlmodel import Session

    with Session(engine) as session:
        session.add(row)
        session.commit()
        session.refresh(row)
        return row.id


def update_anchor_lane_ref(engine: Any, anchor_id: int, lane_ref: str) -> None:
    """Stamp the REAL lane reference onto a RESERVED anchor (C1).

    The reservation (``insert_anchor`` with an empty ``lane_ref``) claims
    the rule-6 window BEFORE the enqueue await; this write records the
    lane that the enqueue actually produced. A missing row is a no-op —
    the never-mask-the-failure house rule: the caller's dispatch already
    succeeded and the stamp is the record, not the gate.
    """
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    with Session(engine) as session:
        found = session.get(DiskWatchdogLaneAnchor, anchor_id)
        if found is not None:
            found.lane_ref = str(lane_ref)
            session.add(found)
            session.commit()


def void_anchor(engine: Any, anchor_id: int) -> None:
    """Delete a JUST-INSERTED anchor after a failed dispatch.

    "On dispatch failure do not leave a live anchor" — the void is a
    hard DELETE of the row this process minted seconds ago (not a
    soft mark), so the rule-6 window read never sees a phantom lane.
    """
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    with Session(engine) as session:
        found = session.get(DiskWatchdogLaneAnchor, anchor_id)
        if found is not None:
            session.delete(found)
            session.commit()


def void_anchor_by_lane_ref(engine: Any, lane_ref: str) -> int:
    """Delete the rule-6 anchor row(s) whose ``lane_ref`` matches (M2).

    The SETTLE-TIME twin of :func:`void_anchor`: a completed lane that
    hard-stopped at its own STEP-0 self-check (0 B, before the census —
    ``stale_delivery`` / ``no_rm_batch``) must RELEASE its 24 h window
    instead of spending it. Unlike the dispatch-failure void this row
    was NOT necessarily minted seconds ago (the anchor may predate the
    settle by hours), so the match is by the lane's reference — the
    dispatch-moment identity every writer stamps
    (``update_anchor_lane_ref``) — and ALL matching rows go.

    A hard DELETE (not a soft mark), exactly like ``void_anchor``, so
    the rule-6 window read never sees a phantom lane. IDEMPOTENT by
    construction: a second call finds no row and returns 0. Returns the
    number of rows deleted (0 = nothing to release).
    """
    from sqlmodel import Session, delete

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    ref = str(lane_ref or "").strip()
    if not ref:
        return 0
    with Session(engine) as session:
        result = session.exec(
            delete(DiskWatchdogLaneAnchor).where(
                DiskWatchdogLaneAnchor.lane_ref == ref
            )
        )
        session.commit()
        return int(getattr(result, "rowcount", 0) or 0)


def latest_anchor(engine: Any, population: str) -> Any | None:
    """The most recent anchor for ``population`` — the rule-6 read.

    KIND-AGNOSTIC by ruling (fix-round 1): rule 6 is "AT MOST ONE
    reclaim lane per 24 h per population" — ANY kind's anchor on the
    same population opens the barred window (a live ``disk-cleanup``
    anchor bars a ``worktree-reclaim`` dispatch on ``host:/``). The
    anchor row still CARRIES its kind (the record), and rule 3's
    census stays KIND-FILTERED by explicit design — only the 24 h
    window here is population-only.
    """
    from sqlmodel import Session, select

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    with Session(engine) as session:
        stmt = (
            select(DiskWatchdogLaneAnchor)
            .where(DiskWatchdogLaneAnchor.population == population)
            .order_by(
                DiskWatchdogLaneAnchor.dispatched_at.desc(),
                # J: same-microsecond anchors — deterministic latest.
                DiskWatchdogLaneAnchor.id.desc(),
            )
            .limit(1)
        )
        return session.exec(stmt).first()


def set_backoff(engine: Any, population: str, until_ts: str) -> None:
    """K2: upsert the post-void retry backoff for one population."""
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogBackoff

    with Session(engine) as session:
        row = session.get(DiskWatchdogBackoff, population)
        if row is None:
            session.add(
                DiskWatchdogBackoff(population=population, until_ts=until_ts)
            )
        else:
            row.until_ts = until_ts
            session.add(row)
        session.commit()


def backoff_until(engine: Any, population: str) -> str | None:
    """K2: the until-ts of the post-void backoff (None = no backoff)."""
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogBackoff

    with Session(engine) as session:
        row = session.get(DiskWatchdogBackoff, population)
    return None if row is None else str(row.until_ts)


def load_recent_samples(
    engine: Any, mount: str, limit: int = 64
) -> list[Any]:
    """The most recent ``limit`` samples for one mount, oldest-first."""
    from sqlmodel import Session, select

    from daemon.models.disk_watchdog import DiskWatchdogSample

    with Session(engine) as session:
        stmt = (
            select(DiskWatchdogSample)
            .where(DiskWatchdogSample.mount == mount)
            .order_by(DiskWatchdogSample.ts.desc())
            .limit(int(limit))
        )
        rows = list(session.exec(stmt))
    rows.reverse()  # oldest-first for the evaluator's span arithmetic
    return rows


def active_watchers(engine: Any) -> list[Any]:
    """Every ``active`` watcher row (the alert fan-out roster)."""
    from sqlmodel import Session, select

    from daemon.models.disk_watchdog import DiskWatchdogWatcher

    with Session(engine) as session:
        stmt = select(DiskWatchdogWatcher).where(
            DiskWatchdogWatcher.active.is_(True)  # type: ignore[attr-defined]
        )
        return list(session.exec(stmt))


def set_watcher(
    engine: Any, instance_id: str, active: bool
) -> dict:
    """Subscribe/unsubscribe ONE instance; upsert on instance_id.

    Returns the row view ``{"instance_id", "active", "updated_at"}``.
    """
    from sqlmodel import Session, select

    from daemon.models.disk_watchdog import DiskWatchdogWatcher

    stamp = now_iso()
    with Session(engine) as session:
        stmt = select(DiskWatchdogWatcher).where(
            DiskWatchdogWatcher.instance_id == instance_id
        )
        row = session.exec(stmt).first()
        if row is None:
            row = DiskWatchdogWatcher(
                instance_id=instance_id,
                active=bool(active),
                created_at=stamp,
                updated_at=stamp,
            )
            session.add(row)
        else:
            row.active = bool(active)
            row.updated_at = stamp
            session.add(row)
        session.commit()
        session.refresh(row)
        return {
            "instance_id": row.instance_id,
            "active": bool(row.active),
            "updated_at": row.updated_at,
        }


#: The message_queue statuses that mean a dispatch is IN FLIGHT.
#: (daemon/repositories/message_queue/models.py — PENDING/READY are the
#: pre-pickup states, PROCESSING the running turn, RETRYING the backoff
#: between attempts; COMPLETED/FAILED are terminal and never in flight.)
MQ_LIVE_STATUSES: tuple[str, ...] = ("pending", "ready", "processing", "retrying")

#: The child-dispatch provenance marker (daemon/tools/instance.py et al:
#: ``source=f"internal_agent:{caller_instance_id}"``). A job-event ping
#: (``internal_agent:job_event:``) is NOT a dispatch.
_INTERNAL_AGENT_SOURCE = "internal_agent:"
_JOB_EVENT_SOURCE = "internal_agent:job_event:"


@dataclass(frozen=True)
class CensusCarrier:
    """ONE dispatch carrier the census read saw.

    A dispatch lives in BOTH ledgers — the parent-facing
    ``job_queue_items`` row and the child-facing ``message_queue`` row —
    so the census returns CARRIERS, not raw rows: the classifier pairs
    them (a child dispatch is attributed to the live job row its
    ``source`` names) and de-duplicates the mirrored dispatch.

    ``message`` is the text the token grammar parses (``job_queue_items.message``
    / ``message_queue.content`` — the FULL text, never a snippet:
    matching a truncated carrier is forbidden, defect 344c71bf).
    """

    carrier_id: str
    source_table: str  # "job_queue_items" | "message_queue"
    instance_id: str | None
    message: str
    #: message_queue only: the dispatching parent instance parsed from
    #``source = "internal_agent:<parent_instance_id>"`` (None otherwise).
    parent_instance_id: str | None = None
    #: The lane's kind CARRIED FORWARD from a CONSUMED child dispatch:
    #: set ONLY when the lane's OWN text carries no kind token AND no
    #: LIVE kinded child supplies one (a live kinded child keeps
    #: precedence — it is the classifier's existing rule 2). The carried
    #: kind is a NAME only: the CONSUMED child is NEVER a carrier (it is
    #: not in flight), so a consumed child of another kind can never
    #: masquerade as a live lane of that kind.
    kind_hint: str | None = None


def _parent_instance_from_source(source: Any) -> str | None:
    """The dispatching parent instance id carried by a message_queue source.

    ``internal_agent:<uuid>`` → the uuid; ``internal_agent:job_event:…``
    (a ping, not a dispatch) and every other shape → None.
    """
    if not isinstance(source, str) or not source.startswith(_INTERNAL_AGENT_SOURCE):
        return None
    rest = source[len(_INTERNAL_AGENT_SOURCE):]
    if rest.startswith("job_event:"):
        return None
    token = rest.split(":", 1)[0].strip()
    if len(token) == 36 and token.count("-") == 4:
        return token
    return None


def _live_instance_statuses() -> tuple[str, ...]:
    """The raw ``instances.status`` spellings that mean "the mission is LIVE".

    DERIVED — NEVER HAND-WRITTEN — from the daemon's own canonical
    mission vocabulary (``daemon.services.work_status._STATUS_CANONICAL_MAP``):
    the map keys whose canonical value is ``"processing"``. A new alias
    added to that map flows into the census automatically; the public
    entry point over the same map is ``canonicalize_status()``.

    "Instance liveness IS mission liveness": ``idle`` / ``waiting`` /
    ``waiting_children`` / ``queued`` / ``running`` all canonicalise to
    ``processing`` (the work is happening); ``paused`` canonicalises to
    ``paused`` and ``completed`` / ``failed`` / ``cancelled`` are
    terminal — none of them is a live lane.
    """
    from daemon.services.work_status import _STATUS_CANONICAL_MAP

    return tuple(
        sorted(
            raw
            for raw, canonical in _STATUS_CANONICAL_MAP.items()
            if canonical == "processing"
        )
    )


def _lane_id_from_child_source(source: Any, lane_ids: set[str]) -> str | None:
    """The lane instance id a CONSUMED child dispatch belongs to.

    The child dispatch shape is ``source = "internal_agent:<lane
    instance_id>"`` — the shape :func:`_parent_instance_from_source`
    parses. That parser only accepts a uuid-SHAPED token, so a lane
    instance id that is not uuid-shaped is matched on the exact
    ``internal_agent:<lane id>`` shape as well. A job-event ping
    (``internal_agent:job_event:…``) is never a dispatch.

    ``lane_ids`` is the SET of lane instance ids actually present as job
    carriers in this read — a child naming any other lane is not this
    lane's child.
    """
    parsed = _parent_instance_from_source(source)
    if parsed is not None and parsed in lane_ids:
        return parsed
    if isinstance(source, str) and source.startswith(_INTERNAL_AGENT_SOURCE):
        rest = source[len(_INTERNAL_AGENT_SOURCE):]
        if not rest.startswith("job_event:"):
            token = rest.split(":", 1)[0].strip()
            if token in lane_ids:
                return token
    return None


def census_live_kind_rows(engine: Any, limit: int = 500) -> list[Any]:
    """THE K4(a) IN-PROCESS CENSUS READ — both dispatch ledgers.

    Every LIVE/ACTIVE row across ALL PROJECTS (the cross-project ledger
    read — the daemon's own repositories + pool, never a DSN). The
    caller kind-filters by parsing each carrier's own commission final
    non-empty line and pairing the child dispatches with their job rows.

    Three populations, each BOUNDED to ``limit`` rows (default 500):

    1. the RECEIPT-ALIVE population — ``job_queue_items`` rows whose
       ``admission_state IN ('queued', 'active')`` and that are not
       soft-deleted, newest first. UNCHANGED: a queued/active row counts
       REGARDLESS of its instance's status, and a terminal-receipt row
       whose instance is DEAD is absent.
    2. the LIVENESS-EXTENDED population — ``job_queue_items`` rows whose
       ``admission_state`` is ALREADY TERMINAL ('done'/'dead'), that are
       not soft-deleted and that name an instance, INNER JOINED to
       ``instances`` and filtered to the LIVE status set. A receipt is
       bookkeeping; the MISSION is the truth — a job row whose receipt
       closed while its instance keeps working is STILL a live lane (the
       census counted "no lanes" while a mission was running). The LIVE
       status set is DERIVED from the daemon's own canonical mission
       vocabulary (``daemon.services.work_status._STATUS_CANONICAL_MAP``
       — the map keys whose canonical value is "processing"), so a new
       alias flows in automatically; NO status list is hand-written here.
       THE BOUND IS APPLIED AFTER THE LIVENESS FILTER: the bounded set
       is "live lanes", NEVER "the N most recent terminal rows" (a busy
       queue could otherwise push a live lane out of the window).
    3. the LIVE ``message_queue`` rows — status in ``MQ_LIVE_STATUSES``
       (pending/ready/processing/retrying), newest first.

    KIND CARRY-FORWARD: a lane whose OWN text carries no ``kind=``
    token, and whose kind-bearing child dispatch has ALREADY been
    CONSUMED (a terminal ``message_queue`` row), is still NAMEABLE: the
    lane's carrier carries the resolved kind in ``kind_hint``. The
    consumed child is a NAME SOURCE ONLY — it is NEVER returned as a
    carrier (a consumed ``worktree-reclaim`` child must never look like
    a LIVE ``worktree-reclaim`` lane). The hint is attached ONLY when
    the lane's own text carries no token AND no LIVE kinded child
    supplies one (a live kinded child keeps precedence). The probe is
    BOUNDED to ``limit`` rows (default 500, oldest first — the EARLIEST
    kinded child supplies the lane's kind) and considers at most
    ``limit`` lane instance ids — the ones actually present as job
    carriers in this read.

    THE GRAMMAR IS THE SOLE RESOLVER: the carried kind is resolved ONLY
    by ``extract_kind_token`` applied to the CHILD CARRIER'S OWN FINAL
    NON-EMPTY LINE — the SAME frozen grammar used everywhere else (no
    lstrip, full match ``^kind=[a-z][a-z-]*$``). A ``kind=`` mention
    that is MID-TEXT, BACKTICKED, or an AMENDMENT final line is NOT a
    token and names nothing. The DB-side ``content LIKE '%kind=%'`` is a
    NARROWING PRE-FILTER, NOT A RESOLVER (the same house pattern
    ``latest_reclaim_lane_anchor`` uses): it can never EXCLUDE a
    grammar-valid carrier (a valid carrier's final line IS
    ``kind=<token>``, so its text contains the literal ``kind=``), and it
    can never ADMIT a wrong kind (every admitted row is still resolved by
    the grammar — a row whose token is mid-text/backticked/amended
    resolves to None and is skipped).
    """
    from sqlmodel import Session, or_, select

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import (
        AdmissionState,
        JobItem,
    )
    from daemon.repositories.message_queue.models import MessageQueue

    from .fences import extract_kind_token

    carriers: list[CensusCarrier] = []
    with Session(engine) as session:
        job_stmt = (
            select(JobItem)
            .where(
                JobItem.admission_state.in_(
                    (
                        AdmissionState.QUEUED.value,
                        AdmissionState.ACTIVE.value,
                    )
                ),
                JobItem.deleted_at.is_(None),  # type: ignore[attr-defined]
            )
            .order_by(JobItem.created_at.desc())
            .limit(int(limit))
        )
        for row in session.exec(job_stmt):
            carriers.append(
                CensusCarrier(
                    carrier_id=f"job:{row.job_id}",
                    source_table="job_queue_items",
                    instance_id=row.instance_id,
                    message=row.message or "",
                )
            )
        # (2) the LIVENESS-EXTENDED population — a TERMINAL receipt whose
        # instance is still LIVE is still a live lane. The liveness
        # filter lives in the SAME query (INNER JOIN + status predicate),
        # never as a Python-side post-filter, and the bound is applied
        # AFTER it.
        live_stmt = (
            select(JobItem)
            .join(Instance, Instance.instance_id == JobItem.instance_id)
            .where(
                JobItem.admission_state.in_(
                    (
                        AdmissionState.DONE.value,
                        AdmissionState.DEAD.value,
                    )
                ),
                JobItem.deleted_at.is_(None),  # type: ignore[attr-defined]
                JobItem.instance_id.is_not(None),  # type: ignore[attr-defined]
                Instance.status.in_(_live_instance_statuses()),
            )
            .order_by(JobItem.created_at.desc())
            .limit(int(limit))
        )
        for row in session.exec(live_stmt):
            carriers.append(
                CensusCarrier(
                    carrier_id=f"job:{row.job_id}",
                    source_table="job_queue_items",
                    instance_id=row.instance_id,
                    message=row.message or "",
                )
            )
        mq_stmt = (
            select(MessageQueue)
            .where(MessageQueue.status.in_(MQ_LIVE_STATUSES))
            .order_by(MessageQueue.enqueued_at.desc())
            .limit(int(limit))
        )
        for row in session.exec(mq_stmt):
            carriers.append(
                CensusCarrier(
                    carrier_id=f"mq:{row.message_id}",
                    source_table="message_queue",
                    instance_id=row.instance_id,
                    message=row.content or "",
                    parent_instance_id=_parent_instance_from_source(row.source),
                )
            )

        # ── kind carry-forward ─────────────────────────────────────────
        # The consumed children are a NAME SOURCE ONLY: they are never
        # appended to ``carriers`` (they are not in flight).
        job_carriers = [
            c for c in carriers if c.source_table == "job_queue_items"
        ]
        mq_carriers = [c for c in carriers if c.source_table == "message_queue"]
        # a LIVE kinded child keeps precedence (the classifier's rule 2)
        live_kinded_parents = {
            c.parent_instance_id
            for c in mq_carriers
            if c.parent_instance_id and extract_kind_token(c.message)
        }
        candidates = [
            c
            for c in job_carriers
            if c.instance_id
            and not extract_kind_token(c.message)
            and c.instance_id not in live_kinded_parents
        ]
        if candidates:
            lane_ids: list[str] = []
            for c in candidates:
                if c.instance_id not in lane_ids:
                    lane_ids.append(c.instance_id)
            lane_ids = lane_ids[: int(limit)]
            lane_id_set = set(lane_ids)
            consumed_stmt = (
                select(MessageQueue)
                .where(
                    MessageQueue.source.in_(
                        [
                            f"{_INTERNAL_AGENT_SOURCE}{iid}"
                            for iid in lane_ids
                        ]
                    ),
                    # "consumed" == the exact complement of the LIVE set
                    or_(
                        MessageQueue.status.is_(None),
                        MessageQueue.status.not_in(MQ_LIVE_STATUSES),
                    ),
                    # NARROWING PRE-FILTER, NOT A RESOLVER: the grammar
                    # (``extract_kind_token`` on the child's own final
                    # non-empty line) decides every admitted row — a
                    # valid carrier's final line IS ``kind=<token>``, so
                    # this pre-filter can never exclude one, and it can
                    # never admit a wrong kind.
                    MessageQueue.content.like("%kind=%"),
                )
                .order_by(MessageQueue.enqueued_at.asc())
                .limit(int(limit))
            )
            kind_by_lane: dict[str, str] = {}
            for row in session.exec(consumed_stmt):
                parent = _lane_id_from_child_source(row.source, lane_id_set)
                if parent is None or parent in kind_by_lane:
                    continue
                kind = extract_kind_token(row.content)
                if kind:
                    kind_by_lane[parent] = kind
            if kind_by_lane:
                # ONLY the candidate lanes carry the hint: a sibling job
                # row that names the SAME instance but DOES carry its own
                # token keeps its own name (condition (i) is per lane).
                candidate_ids = {c.carrier_id for c in candidates}
                carriers = [
                    replace(c, kind_hint=kind_by_lane[c.instance_id])
                    if (
                        c.source_table == "job_queue_items"
                        and c.carrier_id in candidate_ids
                        and c.instance_id in kind_by_lane
                    )
                    else c
                    for c in carriers
                ]
    return carriers


def latest_reclaim_lane_anchor(
    engine: Any,
    population: str,
    *,
    kind: str,
    window_s: int,
    limit: int = 500,
) -> Any | None:
    """The newest TERMINAL ledger row for a ``kind`` lane (rule-6 R3).

    The sidestep this closes: ``latest_anchor`` reads only the watchdog's
    OWN anchor table, so a ``kind=disk-cleanup`` lane dispatched by any
    OTHER dispatcher (front door, another Ari, a system wake) writes no
    anchor row and the 24 h clock is sidestepped. This read is the
    dispatch-ledger source instead.

    Bounded + pre-filtered: ``job_queue_items`` rows with a TERMINAL
    ``admission_state`` (``done`` / ``dead``) and not soft-deleted, whose
    ``message`` carries ``kind=`` at all (a DB-side LIKE pre-filter),
    newest first, at most ``limit`` rows. Each row's final non-empty line
    is parsed with :func:`extract_kind_token` (lazy import to avoid the
    fences import cycle) and only an exact match for ``kind`` counts.

    ANCHOR TIME is the row's ``created_at`` (leader ruling 3: the job
    row's creation/dispatch timestamp, NEVER a terminal time) and the
    window compare is naive-UTC, exactly like the rule-6 window: a row
    whose ``created_at`` is older than ``window_s`` seconds is out.

    Failure posture: a read failure is LOGGED at warning and then
    RE-RAISED. The fence layer (``Fences.check_lane_window``) owns the
    fail-closed refusal (``"anchor read failed: ..."``); this helper
    does NOT swallow the error. Returns ``None`` ONLY when there is
    genuinely no matching row.
    """
    from datetime import datetime, timedelta

    from sqlmodel import Session, select

    from daemon.repositories.job_queue.models import JobItem

    from .fences import extract_kind_token

    cutoff = (
        datetime.fromisoformat(now_iso()) - timedelta(seconds=int(window_s))
    ).isoformat()
    try:
        with Session(engine) as session:
            stmt = (
                select(JobItem)
                .where(
                    JobItem.admission_state.in_(("done", "dead")),
                    JobItem.deleted_at.is_(None),  # type: ignore[attr-defined]
                    JobItem.message.like("%kind=%"),  # type: ignore[attr-defined]
                    JobItem.created_at >= cutoff,
                )
                .order_by(JobItem.created_at.desc())
                .limit(int(limit))
            )
            for row in session.exec(stmt):
                if extract_kind_token(row.message) == kind:
                    return row
    except Exception as exc:  # noqa: BLE001 — logged, then re-raised
        logger.warning(
            "[disk-watchdog] dispatch-ledger anchor read failed (%s: %s)",
            type(exc).__name__,
            exc,
        )
        raise
    return None


def read_lane_state(engine: Any, population: str) -> Any | None:
    """The ``disk_watchdog_lane_state`` row for ``population`` (or None).

    Returns a DETACHED, fully-populated instance: the values are copied
    out inside the session, so a caller can read every attribute after
    the session closes (never a lazy refresh on a closed session).
    """
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneState

    with Session(engine) as session:
        row = session.get(DiskWatchdogLaneState, population)
        if row is None:
            return None
        return DiskWatchdogLaneState(
            population=row.population,
            consecutive_noop_lanes=row.consecutive_noop_lanes,
            last_lane_ref=row.last_lane_ref,
            last_outcome=row.last_outcome,
            last_reclaimed_bytes=row.last_reclaimed_bytes,
            next_auto_dispatch_at=row.next_auto_dispatch_at,
            updated_at=row.updated_at,
        )


def write_lane_state(engine: Any, row: Any) -> None:
    """Upsert ONE ``disk_watchdog_lane_state`` row (PK = population).

    The caller's instance is only READ, never added to the session: the
    values are copied into a session-owned row, so a caller may reuse
    its object for a second write without a detached-refresh error.
    """
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneState

    with Session(engine) as session:
        found = session.get(DiskWatchdogLaneState, row.population)
        if found is None:
            found = DiskWatchdogLaneState(population=row.population)
        found.consecutive_noop_lanes = row.consecutive_noop_lanes
        found.last_lane_ref = row.last_lane_ref
        found.last_outcome = row.last_outcome
        found.last_reclaimed_bytes = row.last_reclaimed_bytes
        found.next_auto_dispatch_at = row.next_auto_dispatch_at
        found.updated_at = row.updated_at
        session.add(found)
        session.commit()


def insert_notice(engine: Any, row: Any) -> int | None:
    """Persist one ``DiskWatchdogNotice``; return the row id (or None)."""
    from sqlmodel import Session

    with Session(engine) as session:
        session.add(row)
        session.commit()
        session.refresh(row)
        return row.id


def latest_notice(
    engine: Any,
    *,
    kind: str,
    population: str = "",
    subject: str = "",
) -> Any | None:
    """The newest notice matching the NON-EMPTY filters (bounded scan).

    ``kind`` is always applied; ``population`` / ``subject`` only when
    non-empty (an empty filter is "no filter", never "match the empty
    string").
    """
    from sqlmodel import Session, select

    from daemon.models.disk_watchdog import DiskWatchdogNotice

    with Session(engine) as session:
        stmt = select(DiskWatchdogNotice).where(
            DiskWatchdogNotice.kind == kind
        )
        if population:
            stmt = stmt.where(DiskWatchdogNotice.population == population)
        if subject:
            stmt = stmt.where(DiskWatchdogNotice.subject == subject)
        stmt = stmt.order_by(DiskWatchdogNotice.notified_at.desc()).limit(100)
        return session.exec(stmt).first()
