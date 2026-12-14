"""P-scoped supersession teardown (chat-bound instance lifecycle Phase 4a).

Two primitives, both called from :func:`daemon.services.supersession.run_supersession_act`
in the normative order (plan §2.3):

* :func:`forward_pre_t_chat_rows` — **S5b-pre**: re-target the predecessor's
  pre-T queued CHAT rows to the successor BEFORE any ``message_queue``
  DELETE (B6 ruling; §4.1 R2 / P-17(B)). The forward is a POSITIVE
  chat-source rule + a machine allow-list + an UNCLASSIFIED default that
  fails closed (never forward on doubt). Re-targeting is an in-place
  ``instance_id`` UPDATE — the row's ``message_id``, ``enqueued_at`` and
  original order survive, and a second supersede cannot duplicate it.
* :func:`p_scoped_teardown` — **S5b**: cancel P's own in-flight turn using
  ONLY the three cancel primitives of ``pause_instance_cascade`` (plan
  §2.9), then write ``status=TERMINATED`` directly and run the P-scoped
  DB band (§2.6). The CHILD CASCADE is NOT run — ``terminate_instance``
  is deliberately NOT called (D8: dispatched work is not killed). The
  dependency-bus UP side is NOT fired (§4.4(a): a "P terminated" fire is
  a lie under supersession — P's children are still alive).

S14 (plan §2.9): each cancel primitive is wrapped so a raise propagates
BEFORE the status write — the tombstone stays ``pending`` (never
committed), the fence still bites (it reads the RECORD, not the status),
and the Phase-6 reconcile re-attempts the teardown. Nothing is swallowed
here; the caller/registry logs the failure loudly.

Layer discipline: NO edit to the ``instance_lifecycle.py`` terminate band
(``:5450-5862``) — the SQL below is a NEW, P-scoped composition of the
same statements; NO terminal-status set is read or edited (the fence reads
the supersession RECORD); NO child rows are touched except the transient
``instance_hierarchy`` link rows WHERE ``parent_id = P``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, text
from sqlmodel import Session, select

logger = logging.getLogger(__name__)

__all__ = [
    "BAND_INSTANCE_HIERARCHY",
    "BAND_JOB_LOCKS",
    "BAND_JOB_QUEUE_ITEMS",
    "BAND_MESSAGE_QUEUE",
    "BAND_STATEMENT_KEYS",
    "BAND_TASK",
    "MACHINE_SOURCE_ALLOWLIST",
    "MACHINE_SOURCE_PREFIXES",
    "band_statement_specs",
    "classify_queue_source",
    "forward_pre_t_chat_rows",
    "p_scoped_teardown",
    "release_band_effect",
    "run_band_statements",
]


#: Machine origins that are KNOWN (§4.1 R2's machine allow-list). The
#: scheduler stamps ``source="scheduler"``; the other names are the
#: house's machine wake lanes. ``role`` and ``type`` are NOT
#: discriminators (the scheduler stamps alarm fires as ``role=user``).
MACHINE_SOURCE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "scheduler",
        "nudge",
        "dependency-bus",
        "dependency_bus",
        "room",
        "job-event",
        "job_event",
        "report_injection",
        "machine",
        "api_gate_supersede",
    }
)

#: Unstamped machine lanes (§4.1 R2) — prefixes, matched explicitly.
MACHINE_SOURCE_PREFIXES: tuple[str, ...] = (
    "internal_chart_reuse:",
    "internal_comparator_reuse:",
    "internal_invoke_and_wait:",
)

#: The POSITIVE chat-source prefixes, mirrored from
#: :data:`daemon.constants.CHAT_SOURCE_PREFIXES` via ``is_chat_source``.
SOURCE_CLASS_CHAT = "chat"
SOURCE_CLASS_MACHINE = "machine"
SOURCE_CLASS_UNCLASSIFIED = "unclassified"


def classify_queue_source(source: str | None) -> str:
    """Classify a queued row's TRUE origin (§4.1 R2's three-way rule).

    POSITIVE chat rule first (``is_chat_source`` — a case-sensitive
    prefix match on ``telegram:`` / ``slack:`` / ``discord:``), then the
    MACHINE allow-list, then an UNCLASSIFIED default. The unclassified
    class FAILS CLOSED at the forward site: it is dropped + logged +
    counted, NEVER forwarded on doubt.
    """
    from daemon.constants import is_chat_source  # pure constants module

    if is_chat_source(source):
        return SOURCE_CLASS_CHAT
    if source in MACHINE_SOURCE_ALLOWLIST or (
        source and source.startswith(MACHINE_SOURCE_PREFIXES)
    ):
        return SOURCE_CLASS_MACHINE
    return SOURCE_CLASS_UNCLASSIFIED


def forward_pre_t_chat_rows(
    engine: Engine,
    *,
    predecessor_instance_id: str,
    successor_instance_id: str,
) -> int:
    """S5b-pre — re-target P's queued CHAT rows to S (B6, §4.1 R2).

    Runs BEFORE any ``message_queue`` DELETE. Chat-positive rows are
    moved in place (``UPDATE message_queue SET instance_id = :S``) with
    the ``forwarded_from_predecessor=<P>`` marker added to their
    ``message_metadata``; ``message_id``, ``enqueued_at`` and priority
    are untouched, so the original order is preserved and a second
    supersede cannot duplicate a row. Machine and unclassified rows are
    left for the P-scoped DELETE at S5b (drop + log + count happens in
    the release receipt there).

    Returns the number of forwarded rows — the caller writes it into
    ``instance_supersessions.forwarded_chat_rows`` at settle (S7).
    """
    from daemon.repositories.message_queue.models import MessageQueue

    forwarded = 0
    with Session(engine) as session:
        rows = list(
            session.exec(
                # Original order is the enqueue order (ties broken by
                # message_id so the traversal is deterministic).
                select(MessageQueue)
                .where(MessageQueue.instance_id == predecessor_instance_id)
                .order_by(
                    MessageQueue.enqueued_at.asc(),
                    MessageQueue.message_id.asc(),
                )
            ).all()
        )
        for row in rows:
            source_class = classify_queue_source(row.source)
            if source_class != SOURCE_CLASS_CHAT:
                # Machine / unclassified: the disposition is DROP (no
                # compensation) at the P-scoped teardown's DELETE. Never
                # forward on doubt.
                logger.info(
                    "supersession: queued row %s not forwarded "
                    "(source_class=%s) for predecessor %s...",
                    str(row.message_id)[:8],
                    source_class,
                    predecessor_instance_id[:8],
                )
                continue
            metadata = dict(row.message_metadata or {})
            metadata["forwarded_from_predecessor"] = predecessor_instance_id
            metadata["forwarded_at"] = datetime.now(timezone.utc).isoformat()
            row.message_metadata = metadata
            row.instance_id = successor_instance_id
            session.add(row)
            forwarded += 1
        if forwarded:
            session.commit()
    return forwarded


#: The P-scoped DB band's statement KEYS — the single set of names the
#: band and Phase 5's per-handle release functions share, so a receipt
#: count can never drift from the statement it claims to count.
BAND_JOB_QUEUE_ITEMS = "job_queue_items"
BAND_JOB_LOCKS = "job_locks"
BAND_MESSAGE_QUEUE = "message_queue"
BAND_TASK = "task"
BAND_INSTANCE_HIERARCHY = "instance_hierarchy"

BAND_STATEMENT_KEYS: tuple[str, ...] = (
    BAND_JOB_QUEUE_ITEMS,
    BAND_JOB_LOCKS,
    BAND_MESSAGE_QUEUE,
    BAND_TASK,
    BAND_INSTANCE_HIERARCHY,
)


def band_statement_specs(
    instance_id: str,
) -> list[tuple[str, str, dict[str, Any]]]:
    """The P-scoped band's (key, SQL, params) list — the ONE SQL source
    of truth.

    Both :func:`p_scoped_teardown` (one transaction, all statements) and
    Phase 5's per-handle release functions (one statement each, own
    transaction) render from THIS list, so the effects the release set
    calls can never diverge from the effects the teardown band runs (the
    Phase-5 acceptance "call the same effects", never a second copy of
    the SQL).

    All statements are idempotent re-runnable: the UPDATE only touches
    queued/active rows, the DELETEs are keyed deletes.
    """
    from daemon.repositories.job_queue.models import AdmissionState

    return [
        (
            BAND_JOB_QUEUE_ITEMS,
            "UPDATE job_queue_items "
            "SET admission_state = :done, terminal_reason = :reason "
            "WHERE instance_id = :iid "
            "  AND admission_state IN (:queued, :active)",
            {
                "iid": instance_id,
                "done": AdmissionState.DONE.value,
                "reason": "aborted",
                "queued": AdmissionState.QUEUED.value,
                "active": AdmissionState.ACTIVE.value,
            },
        ),
        (
            BAND_JOB_LOCKS,
            "DELETE FROM job_locks WHERE instance_id = :iid",
            {"iid": instance_id},
        ),
        # Chat rows were already re-targeted at S5b-pre; delete ONLY
        # machine/unclassified origins (§2.6). The three prefixes are
        # the positive chat rule mirrored from ``is_chat_source``.
        (
            BAND_MESSAGE_QUEUE,
            "DELETE FROM message_queue WHERE instance_id = :iid "
            "AND (source IS NULL OR "
            "     (source NOT LIKE 'telegram:%' "
            "      AND source NOT LIKE 'slack:%' "
            "      AND source NOT LIKE 'discord:%'))",
            {"iid": instance_id},
        ),
        (
            BAND_TASK,
            "DELETE FROM task WHERE instance_id = :iid",
            {"iid": instance_id},
        ),
        # LINK rows only — children survive (D8); instances.parent_id is
        # permanent so lineage survives the link deletion.
        (
            BAND_INSTANCE_HIERARCHY,
            "DELETE FROM instance_hierarchy WHERE parent_id = :iid",
            {"iid": instance_id},
        ),
    ]


def run_band_statements(session: Session, instance_id: str) -> dict[str, int]:
    """Run the P-scoped band statements on ``session``; return per-key counts.

    No commit — the CALLER owns the transaction (``p_scoped_teardown``
    commits the band WITH the status write; the release functions commit
    the single statement they own).
    """
    counts: dict[str, int] = {}
    for key, sql, params in band_statement_specs(instance_id):
        result = session.execute(text(sql), params)
        counts[key] = int(result.rowcount or 0)
    return counts


def release_band_effect(engine: Engine, instance_id: str, key: str) -> int:
    """Phase 5 — run ONE P-scoped band statement in its OWN transaction.

    The per-handle release entry point (R2 message_queue, R14 task /
    job_queue_items / job_locks / instance_hierarchy): the same SQL the
    terminate band runs, reached WITHOUT calling ``terminate_instance``
    and WITHOUT editing ``instance_lifecycle.py``'s band. Idempotent: a
    second run touches 0 rows.

    Raises ``KeyError`` for an unknown key (programmer error, never a
    silent no-op).
    """
    if key not in BAND_STATEMENT_KEYS:
        raise KeyError(f"unknown P-scoped band statement key {key!r}")
    with Session(engine) as session:
        counts = run_band_statements(session, instance_id)
        session.commit()
    return int(counts.get(key, 0))


def p_scoped_teardown(
    manager: Any,
    instance_id: str,
    *,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """S5b — cancel P's turn + write TERMINATED + the P-scoped DB band.

    NO ``terminate_instance`` call (it cascades to children — D8). NO
    dependency-bus UP fire (§4.4(a)). NO child rows touched except the
    transient ``instance_hierarchy`` links whose ``parent_id`` is P.

    Each cancel primitive is wrapped individually: a raise propagates
    BEFORE the status write, leaving the tombstone ``pending`` (S14).
    The status write is direct — the row NEVER rests at PAUSED (§2.9).
    """
    from daemon.cancellation import CancellationReason

    # ── The three cancel primitives (pause_instance_cascade's loop) ──
    request_registry = getattr(manager, "_request_registry", None)
    if request_registry is not None:
        try:
            request_registry.cancel_by_instance(
                instance_id, CancellationReason.USER_STOPPED
            )
        except Exception as exc:  # noqa: BLE001 — S14: propagate, never swallow
            logger.error(
                "supersession: cancel_by_instance failed for %s... (%s) — "
                "tombstone stays pending",
                instance_id[:8],
                type(exc).__name__,
            )
            raise

    graph_task = None
    graph_tasks = getattr(manager, "_graph_tasks", None)
    if isinstance(graph_tasks, dict):
        graph_task = graph_tasks.pop(instance_id, None)
        release_cache = getattr(manager, "release_context_usage_cache", None)
        if release_cache is not None:
            try:
                release_cache(instance_id)
            except Exception as exc:  # noqa: BLE001 — bookkeeping, not a cancel primitive
                logger.debug(
                    "supersession: context-cache release failed for %s... (%s)",
                    instance_id[:8],
                    type(exc).__name__,
                )
        for state_name in ("_gii_throttle", "_loop_breaker_state"):
            state = getattr(manager, state_name, None)
            if isinstance(state, dict):
                state.pop(instance_id, None)
        if graph_task is not None and not graph_task.done():
            try:
                graph_task.cancel()
            except Exception as exc:  # noqa: BLE001 — S14
                logger.error(
                    "supersession: graph-task cancel failed for %s... (%s) — "
                    "tombstone stays pending",
                    instance_id[:8],
                    type(exc).__name__,
                )
                raise

    clear_injection = getattr(manager, "clear_injection", None)
    if clear_injection is not None:
        try:
            clear_injection(instance_id)
        except Exception as exc:  # noqa: BLE001 — S14
            logger.error(
                "supersession: clear_injection failed for %s... (%s) — "
                "tombstone stays pending",
                instance_id[:8],
                type(exc).__name__,
            )
            raise

    # ── The P-scoped DB band (a NEW function; the terminate band is
    #    NOT edited). One transaction: the status write and all five
    #    deletes/updates commit together or not at all. The statements
    #    render from :func:`band_statement_specs` — the SAME source
    #    Phase 5's per-handle release functions use.
    # ─────────────────────────────────────────────────────────────────
    from daemon.repositories.instance.models import InstanceStatus

    db_engine = engine or getattr(manager, "_engine", None)
    if db_engine is None:
        raise RuntimeError(
            "p_scoped_teardown: no engine — the tombstone stays pending"
        )

    with Session(db_engine) as session:
        band_counts = run_band_statements(session, instance_id)
        # Direct TERMINATED write — the row NEVER rests at PAUSED (§2.9).
        # (``instance_id`` is the ``instances`` primary key.)
        session.execute(
            text(
                "UPDATE instances SET status = :status, "
                "last_activity_at = :now WHERE instance_id = :iid"
            ),
            {
                "status": InstanceStatus.TERMINATED.value,
                "now": datetime.now(timezone.utc).replace(tzinfo=None),
                "iid": instance_id,
            },
        )
        session.commit()

    return {
        "status": InstanceStatus.TERMINATED.value,
        "graph_task_cancelled": graph_task is not None,
        "machine_queue_rows_deleted": band_counts.get(BAND_MESSAGE_QUEUE, 0),
        "tasks_deleted": band_counts.get(BAND_TASK, 0),
        "job_queue_items_cancelled": band_counts.get(BAND_JOB_QUEUE_ITEMS, 0),
        "job_locks_deleted": band_counts.get(BAND_JOB_LOCKS, 0),
        "instance_hierarchy_links_deleted": band_counts.get(
            BAND_INSTANCE_HIERARCHY, 0
        ),
        "child_cascade": "skipped",
        "dependency_bus_up": "suppressed",
    }
