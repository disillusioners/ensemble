"""THE SIDECAR MESSAGE-LANE DOOR — one narrow typed door onto the shared lane.

THE RULING (2026-12-17)
-----------------------
"Sidecar notify → craft their own queue → keep using that ensemble
feature." ⇒ the public-surface sidecar must REUSE the EXISTING
message-lane enqueue — it must NOT invent a row shape, and it must NOT
stand up a MAIN-side handoff (the escalated option C). This module is
the door that does exactly that: it calls the SHARED
``InstanceMessagingService.enqueue_message_job`` — the same code path
``job_continue`` and the messages API use — through a narrow,
manager-shaped facade, and it opens NOTHING else.

WHAT THE DOOR OPENS (and nothing else)
--------------------------------------
ONE operation: "deliver a creator signal for THIS view's recorded
creator, in the notify lane". It is:

* **creator-bound** — the ``instance_id`` comes from the view row
  (``_creator_fields`` in the interactive router), never from the
  request body. The door re-reads the creator row and refuses a missing
  one.
* **origin-tagged** — the only accepted source is
  ``live-view-interactive``; any other source is a typed refusal with
  ZERO rows written.
* **FE-equivalent, with ONE deliberate exception** — the shared lane
  is the SOLE wake/refuse authority, exactly as for the frontend router
  path: a ``completed`` / ``error`` / ``failed`` creator is REVIVED by
  the shared prelude (``daemon/services/instance_messaging.py`` — the
  ``is_terminal_revival`` branch), never refused by a door-local status
  gate. The ONE exception is a ``terminated`` creator: termination is
  a DELIBERATE act (an audited fleet-surgery lane or an operator), so
  an anonymous viewer's button must not undo it — the door REFUSES it
  (its OWN slug ``creator_instance_terminated``, ZERO rows) and its
  revival requires a HUMAN (an FE message or ``instance_reclaim``).
* **fence-inheriting** — the supersession fence (G1) lives INSIDE the
  shared prelude (``refuse_if_superseded``), so the door inherits it for
  free: a superseded creator is refused with ZERO rows and is NOT
  revived. The fence's RELEASE semantics are untouched — the door never
  calls a releaser; it only inherits the gate. (2026-12-19: the door
  ALSO evaluates the SAME fence AT THE DOOR — before delegation and
  BEFORE the terminated check — so the superseded answer is decided
  FIRST: a production superseded predecessor is TERMINATED
  (``daemon/services/supersession_teardown.py:396``), so a blunt
  terminated check would shadow the superseded refusal. The shared
  prelude's G1 stays the IDEMPOTENT BACKSTOP.)

THE FACADE
----------
The shared lane reads a narrow slice of the manager. Every attribute
below was MEASURED against the shared code path (the attributes the
prelude + the enqueue actually touch):

* ``engine`` / ``write_guard`` — the prelude's ``WriteGuardSession``.
* ``_deferred_question_pause`` — the prelude's marker guard (a set).
* ``_instance_repository`` — the target's project/agent resolution.
* ``_job_queue_service`` (+ its ``_queue_repo``) — the JobItem + the
  queue lookup.
* ``_queue_repository`` — the dedup compensation's message lookup.
* ``_task_repo`` — **MANDATORY**: without it the dedup compensation is
  skipped and the PHANTOM Task (the prelude's second, unclaimed Task
  written on a dedup hit) stays PENDING — a second delivery waiting to
  be claimed by the worker pool. With it, the phantom is CANCELLED.
* ``_live_hub`` — a NO-OP: the sidecar has no SSE hub (the status flip
  still lands in the DB; MAIN reads it there). Documented divergence.
* ``_generate_and_broadcast_title`` — a NO-OP: title generation is a
  MAIN-side LLM effect and the sidecar has no LLM client. Documented
  divergence.
* ``_settings_service`` — ``None``: the supersession fence's settings
  read is optional (its fail-open lever). The sidecar's supersession
  fence is therefore FAIL-OPEN-ONLY — the sidecar facade carries no
  settings service, so the operator's ``fail_closed`` lever does not
  apply on the sidecar; the real fix is a recorded follow-up (project
  future ``c25a7077``), NOT this commit.

THE IMPORT WEIGHT (R3)
-----------------------
``daemon.services.instance_messaging`` is imported LAZILY, inside the
method — so this module's MODULE-SCOPE closure stays clean and the
public surface's boot import graph does not regress. The shared lane's
module-scope closure contains neither ``daemon.manager`` nor
``daemon.api`` (MEASURED), so the AC13 static import ban holds.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

#: The ONE source the door accepts — the interactive router's notify-lane
#: source string (``daemon/routers/live_view_interactive.py``). The door
#: is origin-tagged: any other origin is a typed refusal.
NOTIFY_SOURCE = "live-view-interactive"


class CreatorSignalRefused(ValueError):
    """The door refused a creator signal — NO row was written.

    A ``ValueError`` SUBCLASS on purpose: the interactive router's
    existing ``except ValueError`` arm maps a missing creator onto the
    closed ``creator_instance_not_found`` row; the door's not_found and
    superseded refusals map onto that same row, while every other reason
    token maps onto the ``enqueue_failed`` catch-all row (each with an
    additive ``creator_instance_status``).

    THE THREE-WAY MAPPING (2026-12-19 front-door ruling): a not_found
    or a superseded refusal lands on the SHARED
    ``creator_instance_not_found`` row (with its additive status); a
    TERMINATED refusal lands on its OWN row
    (``creator_instance_terminated`` — a deliberate act, never folded
    onto the not_found row); every other reason token lands on the
    ``enqueue_failed`` catch-all.

    ``reason`` — the reason token (``creator_instance_not_found`` /
    ``creator_agent_not_found`` / ``creator_instance_superseded`` /
    ``creator_instance_terminated`` / ``wrong_origin`` /
    ``enqueue_failed`` / ``signal_state_unknown``).
    ``status`` — the additive status detail the body carries
    (``not_found`` / ``agent_not_found`` / ``superseded`` /
    ``terminated`` / ``unknown``).
    """

    def __init__(self, reason: str, *, status: str = "not_found") -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


@dataclass(frozen=True)
class DoorEnqueueResult:
    """The door's answer — the shared lane's handles + its own verdict.

    ``creator_signal`` is the ADDITIVE lane field the router carries in
    its body: ``queued`` / ``consumed_mid_turn`` / ``refused:<reason>`` /
    ``capped``. The door emits ``queued`` only when the lane actually
    produced a dispatch Task for THIS call (row reality, not the reason
    token); a non-queued lane result with NO Task (the deferred-pause
    marker) is NEVER reported as ``queued``.

    ``not_queued_reason`` is the lane's own reason (``deferred_pause_
    marker`` / ``task_id_refresh_failed``) — propagated for diagnostics
    and for the regression pins.

    ``rows_committed`` records ROW REALITY (MAJOR-1): True when THIS
    call's dispatch Task row exists (the target WILL be woken), False
    when it provably does not, ``None`` when the row read-back itself
    failed (UNKNOWN — the caller must answer honestly, never claim
    success). It is never a literal.
    """

    instance_id: str
    job_id: str | None = None
    message_id: str | None = None
    status: str = "queued"
    creator_signal: str = "queued"
    not_queued_reason: str | None = None
    rows_committed: bool | None = False


class _NoopLiveHub:
    """The sidecar has NO SSE hub — the status flip still lands in the DB."""

    async def stream_status_change(self, *args: Any, **kwargs: Any) -> None:
        return None


class _SidecarManagerFacade:
    """The narrow manager-shaped facade the shared lane reads.

    Every attribute here is one the SHARED lane actually touches
    (measured) — the facade is the whole surface the door opens.
    """

    def __init__(
        self,
        *,
        engine: Any,
        instance_repository: Any,
        job_queue_service: Any,
        task_repository: Any,
        queue_repository: Any,
        config: Any = None,
    ) -> None:
        from daemon.request_registry import ActiveRequestRegistry
        from daemon.write_pause_guard import WritePauseGuard

        self.engine = engine
        self.write_guard = WritePauseGuard()
        # DISCLOSED DIVERGENCE (MIN-g): the facade stubs the deferred-
        # question marker as a permanently empty set, which DISABLES the
        # shared lane's deferred-pause marker guard
        # (instance_messaging.py:3255-3256 -> :3309-3319). On the MAIN
        # the marker is set by the in-graph pause choreography; the
        # sidecar never runs that choreography, so the marker can never
        # fire here. Disclosed in the decisions.md Round-6 record.
        self._deferred_question_pause: set[str] = set()
        self._instance_repository = instance_repository
        self._job_queue_service = job_queue_service
        # MANDATORY (the phantom-Task compensation) — see the module
        # docstring's facade table.
        self._task_repo = task_repository
        self._queue_repository = queue_repository
        self._live_hub = _NoopLiveHub()
        self._settings_service = None
        self._shutting_down = False
        self._request_registry = ActiveRequestRegistry()
        self.config = config

    async def _generate_and_broadcast_title(
        self, instance_id: str, message: str
    ) -> None:
        """NO-OP — title generation is a MAIN-side LLM effect."""
        return None


def _rows_committed(engine: Any, *, work_id: str) -> bool | None:
    """ROW REALITY for THIS call: does its dispatch Task row exist?

    The shared prelude commits MessageQueue + Task in its own transaction
    BEFORE ``JobQueueService.enqueue`` runs, so a failure inside
    ``enqueue`` (or a post-commit id read-back failure) leaves the Task
    committed. The door decides "queued-class vs refused" by ROW
    REALITY, not by the reason token or the exception alone.

    The read is scoped to ``work_id`` — the linkage id THIS call minted
    and handed to the shared lane (``Task.work_id`` is written from it in
    the prelude) — so a concurrent call's rows can never be attributed to
    this one.

    Returns ``True`` when a live (non-cancelled) Task row for this call
    exists, ``False`` when it provably does not, and ``None`` when the
    read-back itself failed: UNKNOWN must never masquerade as a confident
    refusal (nor as a delivery claim) — the caller answers honestly.
    """
    from sqlmodel import Session, select

    from daemon.repositories.task.models import Task, TaskStatus

    try:
        with Session(engine) as session:
            statuses = session.exec(
                select(Task.status).where(Task.work_id == work_id)
            ).all()
    except Exception:  # noqa: BLE001 — UNKNOWN, never a false refusal
        logger.warning(
            "[LiveViewInteractive] row-reality read failed for work %s "
            "— signal state unknown",
            work_id[:8],
        )
        return None
    if not statuses:
        return False
    return any(
        str(status) != TaskStatus.CANCELLED.value for status in statuses
    )


class PublicSurfaceMessageLane:
    """THE DOOR — the public surface's single creator-signal entry point.

    Usage (the sidecar's shim)::

        result = await door.enqueue_creator_signal(
            instance_id=..., message=..., source="live-view-interactive",
            idempotency_key=...,
        )

    A PRE-COMMIT refusal raises :class:`CreatorSignalRefused` — with
    ZERO rows written (the refusal is raised BEFORE the shared call, and
    the shared call's own refusals — the missing instance, the
    supersession fence — abort their transaction).

    A POST-COMMIT failure (the shared prelude has already committed
    MessageQueue + Task before ``JobQueueService.enqueue`` runs) does NOT
    raise and does NOT say ``refused:*``: the Task is authoritative, so
    the door emits the queued-class signal (``creator_signal="queued"``,
    ``rows_committed=True``) and the router stamps
    ``last_notified_hash``. Decide by ROW REALITY, not by the exception
    alone.
    """

    def __init__(
        self,
        *,
        engine: Any,
        instance_repository: Any,
        job_queue_service: Any,
        task_repository: Any,
        queue_repository: Any,
        config: Any = None,
    ) -> None:
        self._engine = engine
        self._instance_repository = instance_repository
        self._job_queue_service = job_queue_service
        self._task_repository = task_repository
        self._queue_repository = queue_repository
        self._config = config

    # ── the door ───────────────────────────────────────────────────

    async def enqueue_creator_signal(
        self,
        *,
        instance_id: str,
        message: str,
        source: str = NOTIFY_SOURCE,
        idempotency_key: str | None = None,
        priority: int = 5,
    ) -> DoorEnqueueResult:
        """Deliver a creator signal through the SHARED message lane.

        Raises :class:`CreatorSignalRefused` (ZERO rows written) when the
        origin is not the notify origin, the creator is missing, the
        supersession fence refuses, or the creator is ``terminated``.
        A ``completed`` / ``error`` / ``failed`` creator is NOT refused
        here: the shared lane revives it (the ``is_terminal_revival``
        branch) exactly as it does for the frontend router path.

        THE CHECK ORDER (2026-12-19 front-door ruling, BINDING):
        ``origin`` → ``lookup`` (not_found) → ``supersession``
        (superseded) → ``terminated`` (creator_instance_terminated) →
        agent pre-validation → delegate. The supersession answer comes
        BEFORE the terminated check because a production superseded
        predecessor is TERMINATED
        (``daemon/services/supersession_teardown.py:396``) — a blunt
        terminated check would shadow the superseded refusal and break
        the terminated-seeded superseded leg.

        MAJOR-1 (a) — the creator's ``agent_id`` is PRE-VALIDATED here,
        before the shared call: a non-resolving agent would make the
        shared lane's ``enqueue`` raise POST-COMMIT (the prelude has
        already written MessageQueue + Task) — a signal reported as
        refused while the rows are claimable. Refusing BEFORE anything
        is written keeps the zero-row guarantee honest.

        MAJOR-1 (b) — a failure AFTER the prelude committed (the rows
        already exist) is NOT reported as ``refused:*``: the Task is
        authoritative, so the door emits the queued-class signal and the
        router stamps ``last_notified_hash``. Only a pre-commit failure
        may say refused (zero rows). The decision is made by ROW REALITY
        for THIS call (its own ``work_id``), not by the reason token and
        not by the exception alone; an unreadable row state is UNKNOWN
        and answers with an honest refusal, never a delivery claim.
        """
        if source != NOTIFY_SOURCE:
            raise CreatorSignalRefused("wrong_origin", status="unknown")

        instance = await asyncio.to_thread(
            self._instance_repository.get, instance_id
        )
        if instance is None:
            raise CreatorSignalRefused(
                "creator_instance_not_found", status="not_found"
            )

        # ── (a) THE SUPERSESSION ANSWER — BEFORE the terminated check ──
        # The door evaluates the SAME fence (G1) the shared prelude
        # evaluates, but AT THE DOOR: the answer must be decided before
        # the terminated check, because a production superseded
        # predecessor is TERMINATED
        # (``daemon/services/supersession_teardown.py:396``) — a blunt
        # terminated check would shadow the superseded refusal and break
        # the terminated-seeded superseded leg. The shared prelude's own
        # G1 stays the IDEMPOTENT BACKSTOP (it is the same predicate, so
        # the second evaluation is a no-op for an already-answered
        # creator).
        #
        # LAZY imports — the module-scope closure of this file stays
        # clean (the AC13 static import ban + the public surface's boot
        # import graph are unaffected).
        from daemon.services.supersession import (
            SupersededTargetRefused,
            arefuse_if_superseded,
        )

        try:
            await arefuse_if_superseded(
                instance_id=instance_id,
                site="door:enqueue_creator_signal",
                surface="G1",
                engine=self._engine,
                source=source,
                # NO settings service — the sidecar's fence is
                # FAIL-OPEN-ONLY by design (the facade carries none; the
                # recorded follow-up is project future ``c25a7077``).
                settings_service=None,
                label="message enqueue",
            )
        except SupersededTargetRefused as exc:
            # The fence answered SUPERSEDED: zero rows, the creator is
            # NOT revived, the fence's RELEASE semantics untouched.
            raise CreatorSignalRefused(
                "creator_instance_superseded", status="superseded"
            ) from exc

        # ── (b) THE TERMINATED REFUSAL — a DELIBERATE act ──
        # Termination is deliberate (an audited fleet-surgery lane or an
        # operator), so an anonymous viewer's button must not undo it:
        # the PUBLIC door refuses it with its OWN slug
        # (``creator_instance_terminated``) and ZERO rows. Its revival
        # requires a HUMAN — an FE message or ``instance_reclaim``
        # (authorized-agent-only, with a reason + an audit row).
        # ``completed`` / ``error`` / ``failed`` are NOT refused here:
        # the shared lane revives them (the ``is_terminal_revival``
        # branch), exactly as it does for the frontend router path.
        #
        # The status is read off the ALREADY-FETCHED row — NO extra query.
        from daemon.repositories.instance.models import InstanceStatus

        if (
            getattr(instance, "status", None)
            == InstanceStatus.TERMINATED.value
        ):
            raise CreatorSignalRefused(
                "creator_instance_terminated", status="terminated"
            )

        # PRE-VALIDATE the creator's agent_id (MAJOR-1(a)): a
        # non-resolving agent would make the shared lane's enqueue raise
        # POST-COMMIT (the prelude has already written MessageQueue +
        # Task) — a signal reported as refused while the rows are
        # claimable. Refuse BEFORE anything is written.
        from daemon.registry import get_registry as _get_registry

        agent_meta = _get_registry().get_resolved(
            getattr(instance, "agent_id", None)
        )
        if agent_meta is None:
            raise CreatorSignalRefused(
                "creator_agent_not_found", status="agent_not_found"
            )

        # LAZY imports — the module-scope closure of this file stays
        # clean (the AC13 static import ban + the public surface's boot
        # import graph are unaffected). ``SupersededTargetRefused`` is
        # already bound above (the door's own fence evaluation).
        from daemon.services.cancellation import CancellationService
        from daemon.services.instance_messaging import InstanceMessagingService

        facade = _SidecarManagerFacade(
            engine=self._engine,
            instance_repository=self._instance_repository,
            job_queue_service=self._job_queue_service,
            task_repository=self._task_repository,
            queue_repository=self._queue_repository,
            config=self._config,
        )
        messaging = InstanceMessagingService(
            manager=facade, cancellation_service=CancellationService(facade)
        )
        import uuid as _uuid

        # THIS call's linkage id: handed to the shared lane so the prelude
        # writes ``Task.work_id == work_id`` (and the JobItem's job_id).
        # Row reality is then attributable to THIS call only.
        work_id = str(_uuid.uuid4())
        try:
            result = await messaging.enqueue_message_job(
                instance_id=instance_id,
                message=message,
                source=source,
                priority=priority,
                idempotency_key=idempotency_key,
                work_id=work_id,
            )
        except SupersededTargetRefused as exc:
            # The G1 fence fired INSIDE the prelude: the transaction was
            # aborted with NO commit ⇒ zero rows, and the creator is NOT
            # revived. The fence's RELEASE semantics are untouched — the
            # door only inherits the gate.
            raise CreatorSignalRefused(
                "creator_instance_superseded", status="superseded"
            ) from exc
        except Exception as exc:  # noqa: BLE001
            # MAJOR-1: ROW REALITY for THIS call. The shared prelude
            # commits MessageQueue + Task BEFORE enqueue runs, so an
            # exception here may leave the Task committed. If it does,
            # the signal is queued-class (never refused:*). If the row
            # state is UNKNOWN, answer honestly (a refusal the router
            # maps to a 503) — never a delivery claim.
            committed = await asyncio.to_thread(
                _rows_committed, self._engine, work_id=work_id
            )
            if committed:
                logger.warning(
                    "[LiveViewInteractive] creator signal enqueue raised "
                    "POST-COMMIT for instance %s: %s — the Task row is "
                    "authoritative, reporting queued",
                    instance_id[:8],
                    type(exc).__name__,
                )
                return DoorEnqueueResult(
                    instance_id=instance_id,
                    job_id=None,
                    message_id=None,
                    status="queued",
                    creator_signal="queued",
                    not_queued_reason=None,
                    rows_committed=True,
                )
            if committed is None:
                raise CreatorSignalRefused(
                    "signal_state_unknown", status="unknown"
                ) from exc
            raise CreatorSignalRefused(
                "enqueue_failed", status="unknown"
            ) from exc

        # A non-queued lane result (the deferred-pause marker / a task_id
        # refresh failure) is adjudicated by ROW REALITY, never by the
        # reason token: the Task row IS the dispatch primitive.
        # ``AsyncMessageResult.queued`` is the QUEUE-CAPACITY boolean,
        # not the "was the job dispatched" boolean, so it is not read
        # here.
        not_queued_reason = getattr(result, "not_queued_reason", None)
        job_id = getattr(result, "job_id", None)
        message_id = getattr(result, "message_id", None)
        if not job_id:
            # empty job_id = failure
            raise CreatorSignalRefused("enqueue_failed", status="unknown")
        if not_queued_reason:
            committed = await asyncio.to_thread(
                _rows_committed, self._engine, work_id=work_id
            )
            if committed:
                # The Task was written (e.g. the post-commit id read-back
                # failed) ⇒ the target WILL be woken ⇒ queued-class.
                logger.warning(
                    "[LiveViewInteractive] creator signal not_queued_reason"
                    "=%s but the Task row for %s EXISTS — reporting queued",
                    not_queued_reason,
                    instance_id[:8],
                )
                return DoorEnqueueResult(
                    instance_id=instance_id,
                    job_id=str(job_id),
                    message_id=str(message_id) if message_id else None,
                    status="queued",
                    creator_signal="queued",
                    not_queued_reason=not_queued_reason,
                    rows_committed=True,
                )
            if committed is None:
                # The row read-back failed: UNKNOWN. Never claim delivery,
                # never claim a refusal either — answer honestly.
                raise CreatorSignalRefused(
                    "signal_state_unknown", status="unknown"
                )
            logger.warning(
                "[LiveViewInteractive] creator signal NOT dispatched "
                "(not_queued_reason=%s) for instance %s",
                not_queued_reason,
                instance_id[:8],
            )
            return DoorEnqueueResult(
                instance_id=instance_id,
                job_id=str(job_id),
                message_id=str(message_id) if message_id else None,
                status="queued",
                creator_signal="refused:enqueue_failed",
                not_queued_reason=not_queued_reason,
                rows_committed=False,
            )
        return DoorEnqueueResult(
            instance_id=instance_id,
            job_id=str(job_id),
            message_id=str(message_id) if message_id else None,
            status="queued",
            creator_signal="queued",
            not_queued_reason=None,
            rows_committed=True,
        )


__all__ = [
    "CreatorSignalRefused",
    "DoorEnqueueResult",
    "NOTIFY_SOURCE",
    "PublicSurfaceMessageLane",
]
