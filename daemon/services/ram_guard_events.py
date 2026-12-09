"""``ram_guard_events`` — the bus-backed emitter's home (OUTSIDE the package).

Contract: architecture-recommendation.md §4.5 (the durable event — the
owner, the emitter and the bridge), §7 (the module decomposition:
this module lives OUTSIDE ``daemon/services/ram_guard/``), §15 B7 (the
emitter interface), §15 B15 (the phase ownership), phase5-plan.md T7.

**Phase ownership (§15 B15):** Phase 2 created this file as the
implementation home and owns the HOOK (the call site in
``ram_guard/guard.py``) plus the payload producer
(``ram_guard/errors.build_ram_event_payload``); **Phase 5 owns this
module** — the event EMITTER, the non-blocking loop bridge and the
lifespan wiring.

Why the split exists at all: the ``ram_guard`` package is stdlib-only
(arch §7 — "``ram_guard`` imports NOTHING from ``daemon/``").  The
package therefore never imports the event bus, the manager's loop
accessor or ``MainLoopBridge``; it receives an INJECTED callable
(``RamBreachEmitter``) and calls it.  Keeping the implementation here
— outside the package — is what makes that import freeze structural
rather than a convention.

The contract this module implements (§15 B7, pinned char-for-character):

    RamBreachEmitter = Callable[[str, Mapping[str, Any]], bool]

The first argument is the ``instance_id``; the second is the event
payload — EXACTLY the §15 B3 key set, in order, produced by
``ram_guard.errors.build_ram_event_payload``.  ``True`` means the event
was scheduled for delivery; ``False`` means it was DROPPED.

**The bridge (§4.5 / phase5-plan T7) — NON-BLOCKING, never silent:**

* ``loop = manager._get_event_loop()`` — the HARDENED accessor
  (``manager.py:3097-3195``): the manager's stored loop when live, else
  the thread's live loop, else it RAISES ``RuntimeError`` — it NEVER
  creates one.
* ``coro = event_bus.create_event(instance_id=..., kind=EventKind.
  RAM_LIMIT_EXCEEDED, data=dict(payload))`` then
  ``fut = asyncio.run_coroutine_threadsafe(coro, loop)`` — scheduling
  is NON-BLOCKING; the emitter NEVER waits on the future (never
  ``.result(timeout=…)`` — the blocking precedent blocks a tick 8 s,
  40× the 200 ms poll interval, the 🔴 "the guard's own death is
  silent and fatal" failure mode).
* ``fut.add_done_callback(_log_ram_event_future_exception)`` — the
  callback LOGS a failed delivery; it never re-raises into the tick or
  the lane.
* **NOT ``MainLoopBridge``** — its loop is ``None`` on a
  no-worker-pool boot (``PoolOrchestrator.setup()`` returns early when
  ``USE_WORKER_POOL`` is false ⇒ every RAM event would be silently
  dropped forever).
* **Drop semantics are VISIBLE, never silent:** no live loop / loop
  closed / bus absent / daemon shutdown ⇒ the emitter returns
  ``False`` ⇒ the guard's hook counts ``ram_events_dropped++``
  (surfaced on ``GET /api/resources/ram-guard``) beside the
  ``WATCHING→KILLED`` transition log line (which the hook writes on
  EVERY kill, dropped or not). A drop is never raised, never retried.

The event kind is ``EventKind.RAM_LIMIT_EXCEEDED`` =
``"ram_limit_exceeded"`` — the SAME string as the envelope's ``code``
(§17.1).  The event is fired only for a KILL: refusals emit NO event
(§17.2).  ``instance_id=None`` ⇒ no call at all (the hook's defensive
guard — arch §4.5).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from daemon.repositories.event.models import EventKind
from daemon.services.event_registry import record as _event_registry_record
from daemon.services.ram_guard.events import DurableAppend, RamBreachEmitter

logger = logging.getLogger(__name__)

__all__: list[str] = [
    "make_durable_appender",
    "make_ram_breach_emitter",
    "seam_event_record",
]


def _log_ram_event_future_exception(fut: "asyncio.Future") -> None:
    """The done-callback: LOG a failed delivery; NEVER re-raise.

    Runs on the loop thread once the bus coroutine finishes.  A lost
    delivery here (loop closed mid-flight, bus failure) is logged
    loudly — the loss stays VISIBLE even though it can no longer be
    counted deterministically by the guard hook (which has already
    returned by the time the coroutine runs).
    """
    if fut.cancelled():
        return
    exc = fut.exception()
    if exc is not None:
        logger.warning(
            "ram-guard: RAM_LIMIT_EXCEEDED event delivery FAILED "
            "(the event was dropped): %s: %s",
            type(exc).__name__,
            exc,
        )


def make_ram_breach_emitter(
    *,
    manager: Any,
    event_bus: Any,
) -> RamBreachEmitter:
    """Build the bus-backed breach emitter (the composition root's seam).

    ``manager`` supplies the canonical loop via the hardened accessor
    ``manager._get_event_loop()`` (NEVER ``MainLoopBridge`` — its loop
    is ``None`` on a no-worker-pool boot); ``event_bus`` supplies the
    ``create_event`` coroutine (the manager's own ``EventBus`` at
    ``manager._event_bus``).  A ``None`` bus degrades to PERMANENT
    DROP-AT-EMIT (``False``) — visible on the endpoint's
    ``ram_events_dropped`` counter — never a raise into the lane.

    The returned callable is TOTAL: it returns ``True`` only when the
    bus coroutine was successfully SCHEDULED on a live loop; every
    failure mode returns ``False`` (the drop) and never raises.
    """

    def _emit(instance_id: str, payload: Mapping[str, Any]) -> bool:
        if not instance_id:
            return False  # defensive parity with the hook (arch §4.5)
        if event_bus is None:
            return False  # no bus ⇒ drop (visible via the counter)
        try:
            loop = manager._get_event_loop()
        except Exception as loop_exc:
            # No live loop / loop closed / shutdown — DROPPED, never
            # raised, never retried (test-plan N9). The hook counts it.
            logger.warning(
                "ram-guard: no live event loop — RAM_LIMIT_EXCEEDED "
                "event DROPPED (%s: %s)",
                type(loop_exc).__name__,
                loop_exc,
            )
            return False
        coro = None
        try:
            coro = event_bus.create_event(
                instance_id=instance_id,
                kind=EventKind.RAM_LIMIT_EXCEEDED,
                data=dict(payload),
            )
            fut = asyncio.run_coroutine_threadsafe(coro, loop)
        except Exception as sched_exc:
            # The drop is VISIBLE (the guard counts ram_events_dropped
            # and writes the transition log line) — never silent.  The
            # coroutine created by create_event must be CLOSED, not left
            # unawaited (that would leak a frame + a RuntimeWarning).
            if coro is not None:
                try:
                    coro.close()
                except Exception:  # noqa: BLE001 — never let close raise
                    pass
            logger.warning(
                "ram-guard: RAM_LIMIT_EXCEEDED event scheduling FAILED "
                "— the event was DROPPED (%s: %s)",
                type(sched_exc).__name__,
                sched_exc,
            )
            return False
        # NON-BLOCKING: schedule-and-forget. The callback logs a failed
        # delivery; nothing ever blocks the execution-lane thread here.
        fut.add_done_callback(_log_ram_event_future_exception)
        # Phase 5 event registry — class-2 bridge (T5.4): observe the
        # SCHEDULED durable emission (delivery outcome rides the done
        # callback; the create_event coroutine is already in flight) —
        # the phase dim distinguishes scheduled-from-committed.
        _event_registry_record("event_bus:ram_limit_exceeded",
                               instance_id=instance_id,
                               phase="scheduled")
        return True

    return _emit

# ── item 4d — the DURABLE containment-kill append (the kill ORDERING) ──────
#
# MARKED SEAM (2026-12-08 item 4e) — READ THIS BEFORE EDITING.
#
# This is the NARROW INTERNAL implementation that stands in for the shared
# durable-channel module's append API.  That module does NOT exist yet (the
# turn-budget lane owns it).  When it lands, this function body is REPLACED
# by a delegation to the seam's append API and NOTHING ELSE changes: the
# guard keeps calling the INJECTED callable, and the ORDER stays.
#
#   * ROTATION IS SEAM-OWNED.  This function NEVER truncates the log and
#     NEVER rotates it — it appends one line and fsyncs it.
#   * The import freeze (arch §7) forbids ``ram_guard`` from importing any
#     channel module, which is exactly why the append arrives here by
#     INJECTION and the package holds only the ``DurableAppend`` type.
#   * The record is METADATA ONLY — never an environment, never a command
#     line, never a payload.
#   * This function is TOTAL: it returns ``True`` only when the line was
#     appended AND fsynced; every failure returns ``False`` and never raises
#     (the guard's hook counts ``ram_containment_event_failures`` and STILL
#     KILLS — the ORDER is the guarantee, not the write's success).


#: The containment-kill kind in the SEAM's vocabulary — the seam's slug
#: grammar (``^[a-z][a-z0-9_]{0,63}$``) has NO hyphen, so the channel's
#: kind is the underscore form.
SEAM_KIND_CONTAINMENT_KILL = "containment_kill"


def seam_event_record(record: Mapping[str, Any]) -> dict:
    """The lane's containment-kill record → the SEAM's event schema.

    The shared channel's event record is an ALLOW-LIST (ten keys), so
    the lane's record is MAPPED onto it rather than extended: the seam
    then guarantees structurally that no environment, command line or
    payload field can be expressed — which is stronger than the lane's
    own convention.

    The mapping: ``limit_bytes`` → ``ceiling`` (the reservation IS the
    ceiling), ``reserved_bytes`` → ``budget``, and the surface/unit/
    tracking-id/reason travel in ``marker`` (a bounded string).
    """
    # The marker is a COLON-separated list, NOT ``key=value`` pairs: the
    # seam's shape check REFUSES a value that looks like an env
    # assignment (``KEY=VALUE``) — which is exactly the "no environment"
    # guarantee, working.
    marker_parts = []
    for label, key in (
        ("surface", "surface"),
        ("unit", "unit"),
        ("tracking", "tracking_id"),
        ("reason", "reason"),
    ):
        value = record.get(key)
        if value:
            marker_parts.append("%s:%s" % (label, value))
    marker = "|".join(marker_parts) or "containment-kill"
    return {
        "ts": str(record.get("ts") or ""),
        "kind": SEAM_KIND_CONTAINMENT_KILL,
        "event_id": uuid.uuid4().hex,
        "instance_id": str(record.get("instance_id") or "unknown"),
        "lane": str(record.get("lane") or "unknown"),
        "steps_used": 0,
        "budget": int(record.get("reserved_bytes") or 0),
        "ceiling": int(record.get("limit_bytes") or 0),
        "marker": marker[:256],
        "evidence": str(record.get("evidence") or "unknown")[:512],
    }


def make_durable_appender(*, path: Any = None, channel: Any = None) -> DurableAppend:
    """Build the file-backed durable appender (the composition root's seam).

    ``path`` is the channel's ``events.jsonl`` — ONE line per record,
    appended and ``fsync``ed, beside the budget snapshot so the whole
    durable surface lives in ONE install-tree directory.  ``None`` (or an
    empty value) degrades to PERMANENT ``False`` — visible on the
    ``ram_containment_event_failures`` counter, never a raise into the
    lane.

    The append is the publisher's fsync precedent applied to a log: open
    in append mode → write ONE line → ``flush`` → ``os.fsync`` the file.
    When the file is CREATED the PARENT DIRECTORY is fsynced too, so the
    new directory entry itself survives a power loss.
    """

    target: Optional[Path] = None
    if path:
        target = Path(path).expanduser()

    def _append(record: Mapping[str, Any]) -> bool:
        if channel is not None:
            # The SHARED CHANNEL's append API (fix cluster F1, item 4e):
            # ONE append + fsync, the seam owns the ROTATION, and the
            # seam's ALLOW-LIST makes "no env / no command line / no
            # payload" structural.  The lane never truncates and never
            # rotates the event log.
            try:
                result = channel.append_record(seam_event_record(record))
            except Exception:  # noqa: BLE001 — the append never raises into the lane
                logger.error(
                    "ram-guard: the shared channel REFUSED the "
                    "containment-kill record (an exception) — the kill "
                    "STILL proceeds; the ORDER is the guarantee"
                )
                return False
            if not bool(result):
                logger.error(
                    "ram-guard: the shared channel REFUSED the "
                    "containment-kill record (%s) — the kill STILL "
                    "proceeds; the ORDER is the guarantee",
                    getattr(result, "reason", "unknown"),
                )
                return False
            return True
        if target is None:
            return False
        try:
            payload = dict(record)
            # ``evidence`` is a path-or-ref the observer can follow; the
            # guard knows of no durable location, so the APPENDER stamps
            # the file the record lands in.
            if not payload.get("evidence"):
                payload["evidence"] = str(target)
            line = json.dumps(
                payload, separators=(",", ":"), sort_keys=False, default=str
            ) + "\n"
            parent = target.parent
            created = not target.exists()
            parent.mkdir(parents=True, exist_ok=True)
            with open(target, "a", encoding="utf-8") as stream:
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())
            if created:
                fd = None
                try:
                    fd = os.open(str(parent), os.O_RDONLY)
                    os.fsync(fd)
                finally:
                    if fd is not None:
                        os.close(fd)
            return True
        except OSError as exc:
            logger.error(
                "ram-guard: the durable containment-kill record was NOT "
                "appended to %s (%s) — the kill STILL proceeds; the ORDER "
                "is the guarantee, not the write's success",
                target,
                type(exc).__name__,
            )
            return False

    return _append

